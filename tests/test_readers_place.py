"""Opening a recorded path: only the exact shapes, the projects folder found from the path, a walk from a descriptor
that follows no link and waits on no pipe, and the checks on the open file; Claude Code's settings file beside it."""
import os
import unittest
from pathlib import Path
from unittest import mock

from hitw.dashboard.readers import place

from . import support

SID = "8b2d4f60-1a3c-4d5e-8f70-9b1c2d3e4f50"
AGENT = "a41c09d2e7b85f36a"


class Shapes(unittest.TestCase):
    """Only the last parts of a recorded path are used, matched against exact shapes; only text is looked at."""

    def test_the_three_shapes_give_the_projects_folder_and_the_parts_below_it(self):
        self.assertEqual(place.shape("/h/.claude/projects/-h-p/%s.jsonl" % SID, SID, ""),
                         ("/h/.claude/projects", ("-h-p", SID + ".jsonl")))
        self.assertEqual(place.shape("/h/projects/-h-p/%s/subagents/agent-%s.jsonl" % (SID, AGENT), SID, AGENT),
                         ("/h/projects", ("-h-p", SID, "subagents", "agent-%s.jsonl" % AGENT)))
        self.assertEqual(place.shape("/projects/s/%s/subagents/workflows/wf_1/agent-%s.jsonl" % (SID, AGENT), SID,
                                     AGENT), ("/projects", ("s", SID, "subagents", "workflows", "wf_1",
                                                            "agent-%s.jsonl" % AGENT)))

    def test_every_other_shape_is_refused(self):
        refused = [
            ("/h/projects/-h-p/%s.jsonl" % SID, "8b2d4f60-ffff-4d5e-8f70-9b1c2d3e4f50", ""),
            ("/h/elsewhere/-h-p/%s.jsonl" % SID, SID, ""),
            ("/h/projects/%s.jsonl" % SID, SID, ""),
            ("h/projects/-h-p/%s.jsonl" % SID, SID, ""),
            ("/h/projects/../projects/-h-p/%s.jsonl" % SID, SID, ""),
            ("/h/projects/-h-p/./%s.jsonl" % SID, SID, ""),
            ("/h/projects//-h-p/%s.jsonl" % SID, SID, ""),
            ("/h/projects/.../%s.jsonl" % SID, SID, ""),
            ("/h/projects/a b/%s.jsonl" % SID, SID, ""),
            ("/h/projects/-h-p/%s.jsonl\x00" % SID, SID, ""),
            ("/h/projects/-h-p/%s/subagents/agent-%s.jsonl" % (SID, AGENT), SID, "b7e2f0a914c36d58b"),
            ("/h/projects/-h-p/%s/agent-%s.jsonl" % (SID, AGENT), SID, AGENT),
            ("/h/projects/-h-p/%s/subagents/x/agent-%s.jsonl" % (SID, AGENT), SID, AGENT),
            ("/h/projects/-h-p/%s/subagents/workflows/../agent-%s.jsonl" % (SID, AGENT), SID, AGENT),
            ("/h/projects/-h-p/other/subagents/agent-%s.jsonl" % AGENT, SID, AGENT),
            ("/h/projects/-h-p/%s/subagents/agent-../x.jsonl" % SID, SID, "../x"),
            (None, SID, ""), (7, SID, ""), ("", SID, ""),
        ]
        for path, sid, agent in refused:
            self.assertIsNone(place.shape(path, sid, agent), path)


class Walk(support.ProjectCase):
    """The walk from a descriptor on the projects folder, and the checks on the file it opens."""

    def setUp(self):
        super().setUp()
        self.projects = self.tmp / "cc" / "projects"
        self.folder = self.projects / "-h-p"
        self.helpers = self.folder / SID / "subagents"
        self.helpers.mkdir(parents=True)
        for folder in (self.tmp / "cc", self.projects, self.folder, self.folder / SID, self.helpers):
            os.chmod(str(folder), 0o700)
        self.own = self.folder / (SID + ".jsonl")
        self.own.write_text('{"type": "user"}\n')
        self.helper = self.helpers / ("agent-%s.jsonl" % AGENT)
        self.helper.write_text('{"type": "user"}\n')

    def opens(self, path, agent=""):
        fd = place.open_record(str(path), SID, agent)
        os.close(fd)
        return True

    def refused(self, path, reason, agent=""):
        with self.assertRaises(place.Refused) as caught:
            self.opens(path, agent)
        self.assertEqual(caught.exception.reason, reason, path)

    def test_a_session_and_a_helper_record_open(self):
        self.assertTrue(self.opens(self.own))
        self.assertTrue(self.opens(self.helper, AGENT))

    def test_a_link_swapped_in_at_each_part_is_refused(self):
        real = self.tmp / "real"
        parts = [self.projects, self.folder, self.folder / SID, self.helpers, self.helper]
        for part in parts:
            with self.subTest(part=str(part.relative_to(self.tmp))):
                moved = real / part.name
                real.mkdir(exist_ok=True)
                os.rename(str(part), str(moved))
                os.symlink(str(moved), str(part))
                try:
                    with self.assertRaises(place.Refused):
                        self.opens(self.helper, AGENT)
                finally:
                    os.unlink(str(part))
                    os.rename(str(moved), str(part))
        self.assertTrue(self.opens(self.helper, AGENT))

    def test_a_file_with_a_second_name_is_refused(self):
        os.link(str(self.own), str(self.tmp / "second"))
        self.refused(self.own, place.MANY_NAMES)

    def test_a_file_or_folder_of_another_owner_is_refused(self):
        with mock.patch.object(place, "owner", lambda: os.getuid() + 1):
            self.refused(self.own, place.NOT_YOURS)

    def test_a_pipe_is_refused_without_waiting(self):
        self.own.unlink()
        os.mkfifo(str(self.own))
        self.refused(self.own, place.NOT_A_FILE)

    def test_a_folder_in_place_of_the_file_is_refused(self):
        self.own.unlink()
        self.own.mkdir()
        self.refused(self.own, place.NOT_A_FILE)

    def test_a_projects_folder_others_can_write_is_refused(self):
        os.chmod(str(self.projects), 0o770)
        self.refused(self.own, place.OPEN_TO_OTHERS)

    def test_a_missing_record_is_refused(self):
        self.own.unlink()
        self.refused(self.own, place.MISSING)

    def test_a_path_of_another_shape_is_refused_before_anything_is_opened(self):
        with mock.patch.object(place, "_open", side_effect=AssertionError("opened")):
            self.refused(self.tmp / "elsewhere.jsonl", place.BAD_SHAPE)


class Settings(support.ProjectCase):
    """`.claude.json`: inside `$CLAUDE_CONFIG_DIR` when it is set, whatever folder it names, else in the home folder."""

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(place.CONFIG_ENV, None)

    def make(self, parent: Path) -> Path:
        projects = parent / "projects"
        projects.mkdir(parents=True)
        os.chmod(str(projects), 0o700)
        return projects

    def read(self, projects) -> bytes:
        fd = place.open_config(str(projects))
        try:
            return os.read(fd, 100)
        finally:
            os.close(fd)

    def test_without_the_variable_the_file_in_the_home_folder_is_read(self):
        projects = self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("home")
        (self.home / ".claude" / ".claude.json").write_text("inside")
        self.assertEqual(self.read(projects), b"home")

    def test_without_the_variable_records_under_another_projects_folder_open_no_settings_file(self):
        projects = self.make(self.tmp / "config-dir")
        (self.tmp / "config-dir" / ".claude.json").write_text("inside")
        self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("home")
        with self.assertRaises(place.Refused) as caught:
            self.read(projects)
        self.assertEqual(caught.exception.reason, place.ELSEWHERE)

    def test_with_the_variable_records_under_the_home_folder_open_no_settings_file(self):
        projects = self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("home")
        self.make(self.tmp / "config-dir")
        (self.tmp / "config-dir" / ".claude.json").write_text("inside")
        os.environ[place.CONFIG_ENV] = str(self.tmp / "config-dir")
        with self.assertRaises(place.Refused) as caught:
            self.read(projects)
        self.assertEqual(caught.exception.reason, place.ELSEWHERE)

    def test_with_the_variable_the_file_inside_the_folder_it_names_is_read(self):
        projects = self.make(self.tmp / "config-dir")
        (self.tmp / "config-dir" / ".claude.json").write_text("inside")
        self.home.mkdir()
        (self.home / ".claude.json").write_text("home")
        os.environ[place.CONFIG_ENV] = str(self.tmp / "config-dir")
        self.assertEqual(self.read(projects), b"inside")

    def test_with_the_variable_naming_the_default_folder_a_stale_home_file_is_not_read(self):
        projects = self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("stale")
        (self.home / ".claude" / ".claude.json").write_text("inside")
        os.environ[place.CONFIG_ENV] = str(self.home / ".claude")
        self.assertEqual(self.read(projects), b"inside")

    def test_with_the_variable_set_and_no_file_inside_the_home_file_is_not_a_fallback(self):
        projects = self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("stale")
        os.environ[place.CONFIG_ENV] = str(self.home / ".claude")
        with self.assertRaises(place.Refused) as caught:
            self.read(projects)
        self.assertEqual(caught.exception.reason, place.MISSING)

    def test_a_relative_folder_in_the_variable_is_refused(self):
        projects = self.make(self.home / ".claude")
        (self.home / ".claude.json").write_text("home")
        os.environ[place.CONFIG_ENV] = "relative/folder"
        with self.assertRaises(place.Refused) as caught:
            self.read(projects)
        self.assertEqual(caught.exception.reason, place.BAD_SHAPE)

    def test_a_settings_file_that_is_a_link_or_a_pipe_is_refused(self):
        projects = self.make(self.tmp / "config-dir")
        os.environ[place.CONFIG_ENV] = str(self.tmp / "config-dir")
        target = self.tmp / "config-dir" / ".claude.json"
        os.symlink(str(self.tmp / "elsewhere.json"), str(target))
        (self.tmp / "elsewhere.json").write_text("{}")
        with self.assertRaises(place.Refused):
            self.read(projects)
        target.unlink()
        os.mkfifo(str(target))
        with self.assertRaises(place.Refused) as caught:
            self.read(projects)
        self.assertEqual(caught.exception.reason, place.NOT_A_FILE)

    def test_a_folder_not_named_projects_is_refused(self):
        other = self.tmp / "other"
        other.mkdir()
        with self.assertRaises(place.Refused) as caught:
            place.open_config(str(other))
        self.assertEqual(caught.exception.reason, place.NOT_PROJECTS)


if __name__ == "__main__":
    unittest.main()
