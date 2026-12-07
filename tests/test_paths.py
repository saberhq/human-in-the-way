"""The path rules: what a project's own files may name, and how the records folder is opened."""
import fcntl
import json
import os
import threading
import unittest
import unittest.mock

from hitw import paths

from . import support


class Inside(support.ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = self.project(ledger=False)
        (self.root / "notes" / "deep").mkdir(parents=True)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def test_a_plain_relative_path_resolves_inside(self):
        self.assertEqual(paths.inside(self.root, "notes"), self.root / "notes")
        self.assertEqual(paths.inside(self.root, "notes/deep"), self.root / "notes" / "deep")
        self.assertEqual(paths.inside(self.root, "not-there-yet/x"), self.root / "not-there-yet" / "x")

    def test_everything_else_is_refused(self):
        refused = [
            "", ".", "/", "/etc", "/etc/passwd", "..", "../outside", "notes/../../outside", "notes/..",
            "~", "~/notes", "notes\\..\\x", "notes\x00", "notes\n", "a" * 600, None, 7, ["notes"], {"p": 1},
        ]
        for rel in refused:
            self.assertIsNone(paths.inside(self.root, rel), repr(rel))

    def test_the_root_itself_only_when_asked_for(self):
        self.assertIsNone(paths.inside(self.root, "notes/.."))
        self.assertEqual(paths.inside(self.root, ".", allow_root=True), self.root)

    def test_a_link_that_leaves_the_project_is_refused(self):
        os.symlink(self.outside, self.root / "escape")
        os.symlink(self.root / "notes", self.root / "alias")
        self.assertIsNone(paths.inside(self.root, "escape"))
        self.assertIsNone(paths.inside(self.root, "escape/file.md"))
        self.assertEqual(paths.inside(self.root, "alias/deep"), self.root / "notes" / "deep")

    def test_a_link_to_the_home_folder_is_refused(self):
        os.symlink(os.path.expanduser("~"), self.root / "home")
        self.assertIsNone(paths.inside(self.root, "home"))

    def test_a_root_that_does_not_exist_gives_nothing(self):
        self.assertIsNone(paths.inside(self.tmp / "nowhere", "notes"))

    def test_a_path_holding_a_lone_surrogate_is_refused_and_never_raises(self):
        for rel in ("no\ud800pe", "notes/\udfff", "\udc80", "notes/deep/\ud83d"):
            self.assertIsNone(paths.inside(self.root, rel), repr(rel))

    def test_a_path_it_cannot_resolve_is_refused_and_never_raises(self):
        with unittest.mock.patch("pathlib.Path.resolve", side_effect=ValueError("cannot")):
            self.assertIsNone(paths.inside(self.root, "notes"))
        with unittest.mock.patch("pathlib.Path.resolve", side_effect=UnicodeEncodeError("utf-8", "x", 0, 1, "no")):
            self.assertIsNone(paths.inside(self.root, "notes"))
        self.assertIsNone(paths.inside("no\ud800root", "notes"))


class Surrogates(unittest.TestCase):
    """The one check for a value read from JSON the kit did not just write."""

    def test_a_lone_surrogate_anywhere_in_a_value_is_found(self):
        for value in ("\ud800", "a\udfffb", ["ok", ["deep", "\udc00"]], {"k": {"k": "\ud800"}}, {"\ud800": 1},
                      ("x", "\udbff")):
            self.assertTrue(paths.surrogate(value), repr(value))

    def test_text_without_one_passes_a_pair_and_other_values_included(self):
        for value in ("", "plain", "\U0001f600", "é ° 中", None, 7, True, 1.5, [], {}, {"k": ["v", 1, None]},
                      json.loads('"\\ud83d\\ude00"')):
            self.assertFalse(paths.surrogate(value), repr(value))

    def test_a_value_nested_deeper_than_recursion_allows_is_still_checked(self):
        value = "\ud800"
        for _ in range(5000):
            value = [value]
        self.assertTrue(paths.surrogate(value))


class Roots(support.ProjectCase):
    def test_the_hook_takes_the_folder_claude_code_names(self):
        root = self.project()
        self.assertEqual(paths.hook_root({"CLAUDE_PROJECT_DIR": str(root)}), root)
        for bad in ({}, {"CLAUDE_PROJECT_DIR": ""}, {"CLAUDE_PROJECT_DIR": "relative/dir"},
                    {"CLAUDE_PROJECT_DIR": str(root / "missing")}, {"CLAUDE_PROJECT_DIR": "/x\x00y"}):
            self.assertIsNone(paths.hook_root(bad), bad)

    def test_the_tool_finds_the_nearest_records_folder_above_it(self):
        root = self.project()
        deep = root / "a" / "b"
        deep.mkdir(parents=True)
        self.assertEqual(paths.find_root(deep), root)
        self.assertEqual(paths.tool_root({}, deep), root)
        self.assertIsNone(paths.find_root(self.project("bare", ledger=False)))

    def test_a_records_folder_that_is_a_link_is_not_a_project(self):
        real = self.project("real")
        fake = self.project("fake", ledger=False)
        os.symlink(real / paths.LEDGER, fake / paths.LEDGER)
        self.assertIsNone(paths.find_root(fake))


class OpeningTheLedger(support.ProjectCase):
    def reason(self, call, *args):
        with self.assertRaises(paths.Refused) as caught:
            call(*args)
        return caught.exception.reason

    def test_a_real_folder_opens_and_its_files_read(self):
        root = self.project()
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        self.assertEqual(paths.read_in(fd, paths.GITIGNORE, 4096).decode(), paths.GITIGNORE_TEXT)
        self.assertIsNone(paths.read_in(fd, "asks.jsonl", 4096))
        self.assertEqual(paths.read_in(fd, paths.GITIGNORE, 3), b"*\n!")

    def test_a_missing_folder_a_link_and_a_file_are_each_refused_by_name(self):
        bare = self.project("bare", ledger=False)
        self.assertEqual(self.reason(paths.open_ledger, bare), paths.MISSING)

        real = self.project("real")
        linked = self.project("linked", ledger=False)
        os.symlink(real / paths.LEDGER, linked / paths.LEDGER)
        self.assertEqual(self.reason(paths.open_ledger, linked), paths.LINK)

        filed = self.project("filed", ledger=False)
        (filed / paths.LEDGER).write_text("not a folder")
        self.assertEqual(self.reason(paths.open_ledger, filed), paths.NOT_A_FOLDER)

    def test_a_file_that_is_a_link_is_never_followed(self):
        root = self.project()
        secret = self.tmp / "secret.txt"
        secret.write_text("outside the project")
        os.symlink(secret, root / paths.LEDGER / "asks.jsonl")
        os.symlink(root / paths.LEDGER / "nowhere", root / paths.LEDGER / "status.jsonl")
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        self.assertEqual(self.reason(paths.read_in, fd, "asks.jsonl", 4096), paths.LINK)
        self.assertEqual(self.reason(paths.read_in, fd, "status.jsonl", 4096), paths.LINK)
        self.assertEqual(self.reason(paths.open_in, fd, "asks.jsonl", os.O_WRONLY | os.O_APPEND), paths.LINK)
        self.assertEqual(secret.read_text(), "outside the project")

    def test_a_name_with_a_folder_in_it_is_refused(self):
        root = self.project()
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        for name in ("", ".", "..", "../x", "run/launch.html", "a\x00b"):
            self.assertEqual(self.reason(paths.open_in, fd, name), paths.BAD_NAME, repr(name))

    def test_a_folder_where_a_file_should_be_is_refused(self):
        root = self.project()
        (root / paths.LEDGER / "asks.jsonl").mkdir()
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        self.assertIn(self.reason(paths.open_in, fd, "asks.jsonl"), (paths.NOT_A_FILE, paths.UNREADABLE))

    def test_a_pipe_is_refused_without_waiting_for_a_writer(self):
        root = self.project()
        os.mkfifo(root / paths.LEDGER / "asks.jsonl")
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        found = []
        worker = threading.Thread(daemon=True, target=lambda: found.extend([
            self.reason(paths.read_in, fd, "asks.jsonl", 4096),
            self.reason(paths.open_in, fd, "asks.jsonl", os.O_RDWR | os.O_APPEND)]))
        worker.start()
        worker.join(3)
        self.assertEqual(found, [paths.NOT_A_FILE, paths.NOT_A_FILE], "still waiting on the pipe")

    def test_a_file_with_a_second_name_is_refused_and_the_other_name_untouched(self):
        root = self.project()
        target = self.tmp / "dotfile"
        target.write_text("# my shell rc\n")
        os.link(target, root / paths.LEDGER / "asks.jsonl")
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        self.assertEqual(self.reason(paths.open_in, fd, "asks.jsonl", os.O_WRONLY | os.O_APPEND), paths.MANY_NAMES)
        self.assertEqual(self.reason(paths.read_in, fd, "asks.jsonl", 4096), paths.MANY_NAMES)
        self.assertEqual(target.read_text(), "# my shell rc\n")

    def test_an_opened_file_is_left_blocking(self):
        root = self.project()
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        made = paths.open_in(fd, "asks.jsonl", os.O_WRONLY | os.O_CREAT)
        self.addCleanup(os.close, made)
        self.assertFalse(fcntl.fcntl(made, fcntl.F_GETFL) & os.O_NONBLOCK)

    def test_a_new_file_is_created_private(self):
        root = self.project()
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        made = paths.open_in(fd, "asks.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        os.close(made)
        mode = os.stat(root / paths.LEDGER / "asks.jsonl").st_mode & 0o777
        self.assertEqual(mode & 0o077, 0, oct(mode))

    @unittest.skipIf(os.getuid() == 0, "the owner check means nothing for the superuser")
    def test_a_folder_of_another_user_is_refused(self):
        root = self.project("mine", ledger=False)
        os.symlink("/", root / "slash")  # only to prove the next line does not depend on links
        real_getuid = os.getuid
        os.getuid = lambda: real_getuid() + 1  # this user is now somebody else
        self.addCleanup(setattr, os, "getuid", real_getuid)
        made = self.project("theirs")
        self.assertEqual(self.reason(paths.open_ledger, made), paths.NOT_YOURS)
        self.assertFalse(paths.plain_dir(made / paths.LEDGER))
        self.assertIsNone(paths.find_root(made))


class OpenChecked(support.ProjectCase):
    """The opener that walks a checked path part by part, so that a part turned into a link is never followed."""

    def setUp(self):
        super().setUp()
        self.root = self.project(ledger=False)
        (self.root / "docs" / "sub").mkdir(parents=True)
        (self.root / "docs" / "sub" / "x.md").write_text("inside\n", encoding="utf-8")
        self.away = self.tmp / "away"
        self.away.mkdir()
        (self.away / "x.md").write_text("outside\n", encoding="utf-8")

    def read(self, rel, limit=None):
        fd = paths.open_checked(self.root, rel, limit)
        try:
            return paths.read_fd(fd, 100)
        finally:
            os.close(fd)

    def refused(self, rel, limit=None):
        with self.assertRaises(paths.Refused) as caught:
            self.read(rel, limit)
        return caught.exception.reason

    def test_a_plain_file_is_opened_and_read(self):
        self.assertEqual(self.read("docs/sub/x.md"), b"inside\n")

    def test_a_parent_that_is_a_link_is_refused(self):
        os.symlink(str(self.away), str(self.root / "docs" / "linked"))
        self.assertEqual(self.refused("docs/linked/x.md"), paths.LINK)

    def test_a_last_part_that_is_a_link_is_refused(self):
        os.symlink(str(self.away / "x.md"), str(self.root / "docs" / "y.md"))
        self.assertEqual(self.refused("docs/y.md"), paths.LINK)

    def test_a_pipe_is_refused_at_once_and_a_folder_is_not_a_file(self):
        os.mkfifo(str(self.root / "docs" / "pipe.md"))
        self.assertEqual(self.refused("docs/pipe.md"), paths.NOT_A_FILE)
        self.assertEqual(self.refused("docs/sub"), paths.NOT_A_FILE)

    def test_a_file_past_the_limit_and_a_missing_one_are_refused(self):
        self.assertEqual(self.refused("docs/sub/x.md", limit=3), paths.TOO_LARGE)
        self.assertEqual(self.refused("docs/none.md"), paths.MISSING)
        self.assertEqual(self.refused("docs/none/x.md"), paths.MISSING)

    def test_a_path_that_climbs_or_is_absolute_is_refused(self):
        for rel in ("../away/x.md", "/etc/hosts", ""):
            self.assertEqual(self.refused(rel), paths.BAD_NAME, rel)


class PrefsNames(unittest.TestCase):
    """The dashboard's remembered entries: a file of this machine, never one that travels or one of the records."""

    def test_the_prefs_file_and_its_temporary_name_are_plain_names_of_the_records_folder(self):
        self.assertEqual((paths.PREFS, paths.PREFS_NEW), ("prefs.local.json", ".prefs.local.json.new"))
        for name in (paths.PREFS, paths.PREFS_NEW):
            self.assertNotIn("/", name)
            self.assertNotIn(name, paths.TRAVELS + paths.RECORDS)
            self.assertNotIn("!" + name, paths.GITIGNORE_TEXT.splitlines())


class RunFolder(support.ProjectCase):
    """`.ledger/run/`: opened without following a link, its files written anew, and a lock seen from outside."""

    def test_the_folder_is_made_when_asked_and_a_link_in_its_place_is_refused(self):
        root = self.project()
        self.assertIsNone(paths.open_run(root))
        fd = paths.open_run(root, make=True)
        self.assertIsNotNone(fd)
        os.close(fd)
        self.assertEqual(os.lstat(root / paths.LEDGER / paths.RUN).st_mode & 0o777, 0o700)
        other = self.project("other")
        target = self.tmp / "target"
        target.mkdir()
        os.symlink(str(target), str(other / paths.LEDGER / paths.RUN))
        self.assertIsNone(paths.open_run(other, make=True))

    def test_a_file_written_anew_replaces_a_link_and_never_writes_through_it(self):
        root = self.project()
        fd = paths.open_run(root, make=True)
        self.addCleanup(os.close, fd)
        target = self.tmp / "target"
        target.write_text("unchanged")
        os.symlink(str(target), str(root / paths.LEDGER / paths.RUN / "open"))
        paths.write_new(fd, "open", "")
        self.assertEqual(target.read_text(), "unchanged")
        self.assertTrue(os.path.isfile(root / paths.LEDGER / paths.RUN / "open"))
        self.assertEqual(os.lstat(root / paths.LEDGER / paths.RUN / "open").st_mode & 0o777, 0o600)
        self.assertIsNotNone(paths.present(fd, "open"))
        self.assertTrue(paths.drop(fd, "open"))
        self.assertIsNone(paths.present(fd, "open"))
        self.assertFalse(paths.drop(fd, "open"))

    def test_held_sees_another_holders_lock_only(self):
        import fcntl
        root = self.project()
        fd = paths.open_run(root, make=True)
        self.addCleanup(os.close, fd)
        self.assertFalse(paths.held(fd, paths.RUN_PORT))
        lock = os.open(str(root / paths.LEDGER / paths.RUN / paths.RUN_PORT), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, lock)
        self.assertFalse(paths.held(fd, paths.RUN_PORT))
        fcntl.flock(lock, fcntl.LOCK_EX)
        self.assertTrue(paths.held(fd, paths.RUN_PORT))



if __name__ == "__main__":
    unittest.main()
