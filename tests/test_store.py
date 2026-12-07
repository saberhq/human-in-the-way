"""The store: when the kit may write, the one lock, the append-only lines, the stored text's limits, the two logs."""
import contextlib
import json
import os
import random
import subprocess
import threading
import time
import unittest
from datetime import timedelta

from hitw import clock, config, paths, store

from . import support

SID = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"


def pin(case, at=support.PINNED):
    old = os.environ.get(clock.PIN)
    os.environ[clock.PIN] = at
    case.addCleanup(lambda: os.environ.pop(clock.PIN) if old is None else os.environ.__setitem__(clock.PIN, old))


def seen_fields():
    return {"source": "startup", "short": "3f9a1c2e"}


class Gate(support.ProjectCase):
    def test_a_turned_on_project_is_on(self):
        self.assertEqual(store.gate(self.project()), store.Gate(store.ON))

    def test_off_without_a_records_folder_or_without_the_local_switch(self):
        self.assertEqual(store.gate(self.project("a", ledger=False)).reason, store.NO_FOLDER)
        cloned = self.project("b", enabled=False)
        self.assertEqual(store.gate(cloned), store.Gate(store.OFF, store.NOT_TURNED_ON))
        (cloned / ".ledger" / "config.local.json").write_text('{"enabled": "yes"}')
        self.assertEqual(store.gate(cloned).reason, store.NOT_TURNED_ON)

    def test_a_records_folder_that_is_a_link_is_off_and_nothing_outside_is_read(self):
        outside = self.project("outside")
        root = self.project("clone", ledger=False)
        os.symlink(outside / ".ledger", root / ".ledger")
        self.assertEqual(store.gate(root), store.Gate(store.OFF, store.FOLDER_REFUSED))
        with self.assertRaises(paths.Refused):
            store.Ledger(root)

    def test_a_link_inside_the_records_folder_pauses_it(self):
        root = self.project()
        os.symlink(self.tmp, root / ".ledger" / "status.jsonl")
        found = store.gate(root)
        self.assertEqual((found.state, found.reason), (store.PAUSED, store.FILE_REFUSED))
        self.assertIn("paused", found.sentence)

    def test_a_file_with_a_second_name_pauses_and_the_outside_file_stays_byte_for_byte(self):
        from hitw import asks
        root = self.project()
        target = self.tmp / "dotfile"
        target.write_text("# my shell rc\n")
        os.link(target, root / ".ledger" / "asks.jsonl")
        self.assertEqual(store.gate(root), store.Gate(store.PAUSED, store.FILE_REFUSED))
        with store.Ledger(root) as led:
            with self.assertRaises(store.Closed):
                asks.open_ask(led, SID, "fyi", "$(touch planted) planted")
        self.assertEqual(target.read_bytes(), b"# my shell rc\n")

    def test_a_pipe_in_the_records_folder_pauses_without_waiting(self):
        root = self.project()
        os.mkfifo(root / ".ledger" / "asks.jsonl")
        self.assertEqual(finished_within(3, store.gate, root), store.Gate(store.PAUSED, store.FILE_REFUSED))
        from hitw import fold
        self.assertEqual(finished_within(3, lambda: fold.load(root).unreadable), ["asks.jsonl"])

    def test_a_pipe_for_the_local_switch_turns_nothing_on_without_waiting(self):
        root = self.project(enabled=False)
        os.mkfifo(root / ".ledger" / paths.LOCAL)
        self.assertEqual(finished_within(3, store.gate, root), store.Gate(store.OFF, store.NOT_TURNED_ON))

    def test_a_folder_or_file_others_can_write_pauses_with_its_own_sentence(self):
        root = self.project()
        (root / ".ledger" / "asks.jsonl").write_text("")
        for path, mode in ((root / ".ledger", 0o777), (root / ".ledger" / "asks.jsonl", 0o666),
                           (root / ".ledger" / "asks.jsonl", 0o620)):
            os.chmod(path, mode)
            found = store.gate(root)
            self.assertEqual((found.state, found.reason), (store.PAUSED, store.OPEN_TO_OTHERS), oct(mode))
            self.assertIn("Turn the kit on again in this folder", found.sentence)
            os.chmod(path, 0o700 if path.name == ".ledger" else 0o600)
        os.chmod(root / ".ledger" / "asks.jsonl", 0o644)
        self.assertEqual(store.gate(root), store.Gate(store.ON))

    def test_the_three_travelling_files_may_be_group_or_world_writable(self):
        root = self.project()
        (root / ".ledger" / paths.MANIFEST).write_text('{"v": 1, "entries": []}')
        names = paths.TRAVELS
        self.assertEqual(len(names), 3)
        for name, mode in zip(names, (0o664, 0o664, 0o666)):
            os.chmod(root / ".ledger" / name, mode)
        self.assertEqual(store.gate(root), store.Gate(store.ON))
        for name in (paths.LOCAL, paths.LOCK, "asks.jsonl"):
            target = root / ".ledger" / name
            target.touch()
            os.chmod(target, 0o664)
            self.assertEqual(store.gate(root).reason, store.OPEN_TO_OTHERS, name)
            os.chmod(target, 0o600)

    def test_a_run_entry_that_is_not_a_folder_pauses(self):
        root = self.project()
        (root / ".ledger" / paths.RUN).write_text("")
        self.assertEqual(store.gate(root), store.Gate(store.PAUSED, store.FILE_REFUSED))

    @unittest.skipIf(os.getuid() == 0, "the owner check means nothing for the superuser")
    def test_a_file_that_is_not_the_users_pauses(self):
        root = self.project()
        (root / ".ledger" / "asks.jsonl").write_text("")
        fd = paths.open_ledger(root)
        self.addCleanup(os.close, fd)
        self.assertIsNone(store._entries(fd))
        real_getuid = os.getuid
        os.getuid = lambda: real_getuid() + 1
        self.addCleanup(setattr, os, "getuid", real_getuid)
        self.assertEqual(store._entries(fd), store.FILE_REFUSED)

    def test_a_paused_or_off_store_writes_nothing(self):
        root = self.project(enabled=False)
        with store.Ledger(root) as led:
            with self.assertRaises(store.Closed):
                with led.lock():
                    pass
        self.assertEqual(sorted(os.listdir(root / ".ledger")), sorted(["config.json", ".gitignore"]))


REPLACER = """
import os, sys, time
folder = os.open(sys.argv[1], os.O_RDONLY)
until = time.monotonic() + float(sys.argv[2])
sys.stdout.write("started\\n")
sys.stdout.flush()
while time.monotonic() < until:
    fd = os.open(".prefs.local.json.new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600, dir_fd=folder)
    os.write(fd, b"{}\\n")
    os.close(fd)
    os.replace(".prefs.local.json.new", "prefs.local.json", src_dir_fd=folder, dst_dir_fd=folder)
"""


@contextlib.contextmanager
def replacing(root, seconds=20.0):
    """Another process replacing a file of `.ledger/` in one step, in a loop, as the dashboard's memory and the tidy
    replace theirs: a new file beside it, then a rename over it. Stopped when the block ends."""
    child = subprocess.Popen(["/usr/bin/python3", "-I", "-c", REPLACER, str(root / paths.LEDGER), str(seconds)],
                             stdout=subprocess.PIPE)
    try:
        assert child.stdout.readline() == b"started\n"
        while not (root / paths.LEDGER / paths.PREFS).exists():
            time.sleep(0.001)
        yield child
    finally:
        child.kill()
        child.wait()
        child.stdout.close()


class ReplacedBesideTheGate(support.ProjectCase):
    """A file of `.ledger/` replaced in one step is never a refusal: the name renamed away between the listing and
    the look, and the old file that lost its name, are skipped. A second name, a link and another owner still are."""

    def test_the_gate_asked_two_thousand_times_while_another_process_replaces_a_file_never_says_paused(self):
        root = self.project()
        states = []
        with replacing(root) as child:
            deadline = time.monotonic() + 15
            while len(states) < 2000 and time.monotonic() < deadline:
                states.append(store.gate(root).state)
            self.assertIsNone(child.poll())
        self.assertGreaterEqual(len(states), 2000)
        self.assertEqual(states.count(store.PAUSED), 0)

    def test_a_file_with_a_second_name_is_still_refused(self):
        root = self.project()
        (root / paths.LEDGER / "status.jsonl").write_text("")
        os.chmod(root / paths.LEDGER / "status.jsonl", 0o600)
        os.link(root / paths.LEDGER / "status.jsonl", root / paths.LEDGER / "second")
        self.assertEqual(store.gate(root), store.Gate(store.PAUSED, store.FILE_REFUSED))


@unittest.skipIf(store._git() is None, "git is absent")
class TrackedRecords(support.ProjectCase):
    """S5: the records stay out of git; each record file force-added in turn pauses the store."""

    def git(self, root, *args):
        env = support.clean_env(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        subprocess.run(["git", *args], cwd=str(root), env=env, check=True, capture_output=True)

    def test_each_record_file_force_added_pauses_and_the_three_travelling_files_never_do(self):
        root = self.project()
        self.git(root, "init", "-q")
        self.git(root, "add", "-f", ".ledger/.gitignore", ".ledger/config.json")
        (root / ".ledger" / "manifest.json").write_text('{"v": 1, "entries": []}')
        self.git(root, "add", "-f", ".ledger/manifest.json")
        self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON))
        names = list(paths.RECORDS) + [paths.LOCAL]
        self.assertGreater(len(names), 0)
        for name in names:
            target = root / ".ledger" / name
            if not target.exists():
                target.write_text("")
                os.chmod(target, paths.FILE_MODE)
            self.git(root, "add", "-f", ".ledger/" + name)
            found = store.gate(root, check_git=True)
            self.assertEqual((found.state, found.reason, found.tracked), (store.PAUSED, store.TRACKED,
                                                                        (".ledger/" + name,)), name)
            self.assertEqual(store.gate(root), store.Gate(store.PAUSED, store.TRACKED), "the verdict is kept")
            self.git(root, "rm", "-q", "--cached", ".ledger/" + name)
            self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON), name)
            self.assertEqual(store.gate(root), store.Gate(store.ON), "a clean check lifts the pause")

    def test_allow_tracked_store_lifts_the_pause(self):
        root = self.project()
        self.git(root, "init", "-q")
        (root / ".ledger" / "asks.jsonl").write_text("")
        self.git(root, "add", "-f", ".ledger/asks.jsonl")
        self.assertEqual(store.gate(root, check_git=True).reason, store.TRACKED)
        (root / ".ledger" / "config.local.json").write_text(
            config.dumps(dict(config.default_local(root), allow_tracked_store=True)))
        self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON))

    def test_after_a_tracked_verdict_every_writer_is_closed_until_a_clean_check(self):
        from hitw import asks, sessions
        root = self.project()
        self.git(root, "init", "-q")
        (root / ".ledger" / "asks.jsonl").write_text("")
        self.git(root, "add", "-f", ".ledger/asks.jsonl")
        self.assertEqual(store.gate(root, check_git=True).reason, store.TRACKED)
        marker = root / ".ledger" / paths.RUN / store.PAUSED_MARK
        self.assertEqual((os.stat(marker).st_mode & 0o777, os.stat(marker.parent).st_mode & 0o777), (0o600, 0o700))
        with store.Ledger(root) as led:
            for write in (lambda: sessions.seen(led, SID, "startup"), lambda: sessions.prompt(led, SID),
                          lambda: asks.open_ask(led, SID, "fyi", "note")):
                with self.assertRaises(store.Closed) as caught:
                    write()
                self.assertEqual(caught.exception.gate.reason, store.TRACKED)
        self.assertEqual((root / ".ledger" / "asks.jsonl").read_text(), "")
        self.git(root, "rm", "-q", "--cached", ".ledger/asks.jsonl")
        self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON))
        self.assertFalse(marker.exists())

    def test_allow_tracked_store_also_lifts_a_kept_verdict(self):
        root = self.project()
        self.git(root, "init", "-q")
        (root / ".ledger" / "asks.jsonl").write_text("")
        self.git(root, "add", "-f", ".ledger/asks.jsonl")
        store.gate(root, check_git=True)
        (root / ".ledger" / "config.local.json").write_text(
            config.dumps(dict(config.default_local(root), allow_tracked_store=True)))
        self.assertEqual(store.gate(root), store.Gate(store.ON))

    def test_an_inherited_git_dir_is_ignored(self):
        root = self.project()
        self.git(root, "init", "-q")
        (root / ".ledger" / "asks.jsonl").write_text("")
        self.git(root, "add", "-f", ".ledger/asks.jsonl")
        other = self.tmp / "other"
        other.mkdir()
        self.git(other, "init", "-q")
        old = os.environ.get("GIT_DIR")
        os.environ["GIT_DIR"] = str(other / ".git")
        try:
            self.assertEqual(store.gate(root, check_git=True).reason, store.TRACKED)
        finally:
            if old is None:
                del os.environ["GIT_DIR"]
            else:
                os.environ["GIT_DIR"] = old

    def test_outside_a_repository_the_check_is_skipped(self):
        self.assertEqual(store.gate(self.project(), check_git=True), store.Gate(store.ON))

    def plant_pause(self, root):
        run = root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        (run / store.PAUSED_MARK).write_text(store.TRACKED + "\n")
        os.chmod(run / store.PAUSED_MARK, 0o600)
        self.assertEqual(store.gate(root), store.Gate(store.PAUSED, store.TRACKED))
        return run / store.PAUSED_MARK

    def test_a_planted_pause_where_there_is_no_repository_is_lifted_at_the_first_check(self):
        root = self.project()
        marker = self.plant_pause(root)
        self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON))
        self.assertFalse(marker.exists())
        self.assertEqual(store.gate(root), store.Gate(store.ON))

    def test_a_planted_pause_where_git_is_not_found_is_lifted_at_the_first_check(self):
        root = self.project()
        self.git(root, "init", "-q")
        marker = self.plant_pause(root)
        empty = self.tmp / "no-programs"
        empty.mkdir()
        old = os.environ["PATH"]
        os.environ["PATH"] = str(empty)
        try:
            self.assertEqual(store.gate(root, check_git=True), store.Gate(store.ON))
        finally:
            os.environ["PATH"] = old
        self.assertFalse(marker.exists())

    def test_a_pause_git_found_still_holds_while_git_is_too_slow_to_answer(self):
        root = self.project()
        self.git(root, "init", "-q")
        marker = self.plant_pause(root)
        real = subprocess.run

        def slow(*args, **kwargs):
            raise subprocess.TimeoutExpired(args[0], store.GIT_SECONDS)
        subprocess.run = slow
        try:
            self.assertEqual(store.gate(root, check_git=True), store.Gate(store.PAUSED, store.TRACKED))
        finally:
            subprocess.run = real
        self.assertTrue(marker.exists())


class Lock(support.ProjectCase):
    def test_a_writer_outside_the_lock_is_refused(self):
        with store.Ledger(self.project()) as led:
            with self.assertRaises(RuntimeError):
                led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, seen_fields())

    def test_the_lock_is_tried_for_two_seconds_at_most(self):
        root = self.project()
        held, release = threading.Event(), threading.Event()

        def holder():
            with store.Ledger(root) as other, other.lock():
                held.set()
                release.wait(10)
        thread = threading.Thread(target=holder)
        thread.start()
        try:
            held.wait(5)
            with store.Ledger(root) as led:
                started = time.monotonic()
                with self.assertRaises(store.Busy):
                    with led.lock(seconds=0.3):
                        pass
                self.assertLess(time.monotonic() - started, 2.0)
        finally:
            release.set()
            thread.join()

    def test_a_lock_file_that_cannot_be_opened_closes_rather_than_raising_refused(self):
        root = self.project()
        (root / ".ledger" / paths.LOCK).mkdir(mode=0o700)
        with store.Ledger(root) as led:
            with self.assertRaises(store.Closed) as caught:
                with led.lock():
                    pass
        self.assertEqual(caught.exception.gate.reason, store.FILE_REFUSED)

    def test_a_second_ledger_of_the_same_folder_in_the_same_thread_shares_the_held_lock(self):
        from hitw import sessions
        root = self.project()
        with store.Ledger(root) as first, store.Ledger(root) as second:
            with first.lock():
                started = time.monotonic()
                with second.lock():
                    self.assertTrue(second.held)
                    self.assertTrue(sessions.seen(second, SID, "startup").wrote)
                self.assertLess(time.monotonic() - started, 0.5)
                self.assertFalse(second.held)
            self.assertFalse(first.held)

    def test_another_thread_still_waits_for_the_lock(self):
        root = self.project()
        with store.Ledger(root) as led, led.lock():
            outcome = []

            def other():
                with store.Ledger(root) as mine:
                    try:
                        with mine.lock(seconds=0.2):
                            outcome.append("got it")
                    except store.Busy:
                        outcome.append("busy")
            thread = threading.Thread(target=other)
            thread.start()
            thread.join(5)
        self.assertEqual(outcome, ["busy"])

    def test_a_lock_inside_a_held_lock_does_nothing(self):
        with store.Ledger(self.project()) as led, led.lock():
            with led.lock():
                self.assertTrue(led.held)
            self.assertTrue(led.held)
        self.assertFalse(led.held)


class Lines(support.ProjectCase):
    def setUp(self):
        super().setUp()
        pin(self)
        self.root = self.project()

    def test_the_first_write_creates_the_file_mode_0600_and_fills_v_and_at(self):
        with store.Ledger(self.root) as led, led.lock():
            record = led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, seen_fields())
        target = self.root / ".ledger" / "sessions.jsonl"
        self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)
        stored = json.loads(target.read_text())
        self.assertEqual(stored, record)
        self.assertEqual((stored["v"], stored["at"]), (1, support.PINNED))
        self.assertEqual(list(stored)[:5], ["v", "at", "session", "sid", "event"])
        self.assertEqual(support.check_record("sessions.jsonl", stored), [])

    def test_a_missing_or_extra_key_is_refused(self):
        with store.Ledger(self.root) as led, led.lock():
            with self.assertRaises(ValueError):
                led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, {"source": "startup"})
            with self.assertRaises(ValueError):
                led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, dict(seen_fields(), text="a reply"))

    def test_append_never_writes_for_the_person(self):
        with store.Ledger(self.root) as led, led.lock():
            with self.assertRaises(ValueError):
                led.append("asks.jsonl", "answer", None, None, {"id": "A1", "by": "human", "text": "x",
                                                                "relayed": False})
            with self.assertRaises(ValueError):
                led.append_from_page("open", "A1", "x")

    def test_an_unreadable_line_is_skipped_counted_and_the_next_write_adds_one_line_after_it(self):
        target = self.root / ".ledger" / "sessions.jsonl"
        good = json.dumps(dict({"v": 1, "at": support.PINNED, "session": "3f9a1c2e", "sid": SID, "event": "seen"},
                               **seen_fields()))
        target.write_text(good + "\n{\"half\": \nstray words\n" + good + "\n{\"v\": 1, \"at\"")
        os.chmod(target, 0o600)
        with store.Ledger(self.root) as led:
            lines = led.read("sessions.jsonl")
            self.assertEqual((len(lines.records), lines.skipped), (2, 3))
            with led.lock():
                led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, seen_fields())
            lines = led.read("sessions.jsonl")
        self.assertEqual((len(lines.records), lines.skipped), (3, 3))
        self.assertTrue(target.read_text().startswith(good + "\n{\"half\": \nstray words\n"))
        self.assertEqual(target.read_text().count("\n"), 6)

    def test_lines_of_another_version_an_unknown_event_or_a_bad_time_are_skipped(self):
        target = self.root / ".ledger" / "claims.jsonl"
        base = {"v": 1, "at": support.PINNED, "session": "3f9a1c2e", "sid": SID, "event": "claim",
                "task": "T1", "via": "cli"}
        rows = [base, dict(base, v=2), dict(base, event="steal"), dict(base, at="yesterday"), [base], "x" * 9000]
        target.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        with store.Ledger(self.root) as led:
            lines = led.read("claims.jsonl")
        self.assertEqual((len(lines.records), lines.skipped), (1, 5))

    def test_a_line_holding_a_lone_surrogate_in_any_text_field_is_skipped_and_counted(self):
        target = self.root / ".ledger" / "claims.jsonl"
        base = {"v": 1, "at": support.PINNED, "session": "3f9a1c2e", "sid": SID, "event": "claim",
                "task": "T1", "via": "cli"}
        rows = [base] + [dict(base, **{key: "x\ud800y"}) for key in ("at", "session", "sid", "event", "task", "via")]
        rows.append(dict(base, extra={"deep": ["\udfff"]}))
        target.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="ascii")
        with store.Ledger(self.root) as led:
            lines = led.read("claims.jsonl")
        self.assertEqual((len(lines.records), lines.skipped, lines.newer), (1, 7, 0))
        self.assertFalse(any(paths.surrogate(text) for text in lines.skipped_text))

    def test_a_line_of_a_higher_version_is_skipped_counted_and_counted_as_newer(self):
        target = self.root / ".ledger" / "claims.jsonl"
        base = {"v": 1, "at": support.PINNED, "session": "3f9a1c2e", "sid": SID, "event": "claim",
                "task": "T1", "via": "cli"}
        rows = [base, dict(base, v=store.VERSION + 1), dict(base, v=99, event="claim", shape="new"),
                dict(base, v=0), dict(base, v="2"), dict(base, v=True)]
        target.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with store.Ledger(self.root) as led:
            lines = led.read("claims.jsonl")
            self.assertEqual((len(lines.records), lines.skipped, lines.newer), (1, 5, 2))
            with led.lock():
                led.append("claims.jsonl", "claim", "3f9a1c2e", SID, {"task": "T2", "via": "cli"})
        self.assertEqual(target.read_text().splitlines()[:len(rows)], [json.dumps(row) for row in rows])
        self.assertEqual(store.NEWER, "newer")

    def test_a_time_is_read_back_in_its_one_stored_form(self):
        target = self.root / ".ledger" / "claims.jsonl"
        base = {"v": 1, "session": "3f9a1c2e", "sid": SID, "event": "claim", "task": "T1", "via": "cli"}
        odd = ["2026-03-12\x1b10:00:00+00:00", "2026-03-12T10:00:00Z", "2026-03-12T10:00:00.123456+00:00"]
        self.assertTrue(all(clock.parse(at) for at in odd))
        target.write_text("".join(json.dumps(dict(base, at=at)) + "\n" for at in odd))
        with store.Ledger(self.root) as led:
            got = [row["at"] for row in led.read("claims.jsonl").records]
        self.assertEqual(got, ["2026-03-12T10:00:00+00:00"] * 3)

    def test_a_missing_file_reads_empty_and_a_linked_one_is_refused(self):
        os.symlink(self.tmp / "elsewhere", self.root / ".ledger" / "asks.jsonl")
        with store.Ledger(self.root) as led:
            self.assertEqual(led.read("claims.jsonl"), store.Lines())
            self.assertEqual(led.read("asks.jsonl").refused, paths.LINK)

    def test_nothing_here_creates_the_records_folder(self):
        root = self.project("bare", ledger=False)
        with self.assertRaises(paths.Refused):
            store.Ledger(root)
        store.log(root, paths.HOOK_LOG, "x")
        self.assertEqual(os.listdir(root), [])


class StoredText(unittest.TestCase):
    def test_newlines_and_control_characters_go_and_long_text_is_cut_with_a_mark(self):
        self.assertEqual(store.clean("a\nb\r\n\tc\x00d\x1b[31m e‮", 50), "a b c d [31m e")
        cut = store.clean("x" * 700, store.QUESTION)
        self.assertEqual((len(cut), cut[-1]), (600, "…"))
        self.assertEqual(store.clean(None, 10), "")

    def test_a_line_never_passes_eight_kilobytes(self):
        record = {"v": 1, "at": support.PINNED, "session": None, "sid": None, "event": "answer", "id": "A1",
                  "by": "session", "text": "😀" * 2100, "relayed": True}
        data = store._fit(record)
        self.assertLessEqual(len(data), store.LINE_CAP)
        self.assertTrue(json.loads(data)["text"].endswith("…"))


class Logs(support.ProjectCase):
    def test_both_logs_stay_under_the_cap_with_one_older_copy(self):
        pin(self)
        root = self.project()
        names = (paths.HOOK_LOG, paths.DASHBOARD_LOG)
        self.assertGreater(len(names), 0)
        for name in names:
            for _ in range(4000):
                store.log(root, name, "a" * 60)
            folder = root / ".ledger"
            self.assertLessEqual(os.path.getsize(folder / name), store.LOG_CAP)
            self.assertLessEqual(os.path.getsize(folder / (name + store.OLDER)), store.LOG_CAP)
            self.assertFalse((folder / (name + ".2")).exists())

    def test_a_log_line_is_a_fixed_token_and_an_error_logs_its_class_name_only(self):
        pin(self)
        root = self.project()
        store.log(root, paths.HOOK_LOG, "lock-busy")
        store.log(root, paths.HOOK_LOG, "first\nsecond")
        store.log(root, paths.HOOK_LOG, "lock-busy\n")
        store.log(root, paths.HOOK_LOG, None)
        store.log_error(root, paths.HOOK_LOG, ValueError("the reply's own words"))
        store.log_error(root, paths.HOOK_LOG, ValueError("x"), "stop-failed")
        lines = (root / ".ledger" / paths.HOOK_LOG).read_text().splitlines()
        self.assertEqual([line.split(" ", 1)[1] for line in lines],
                         ["lock-busy", store.UNLISTED, store.UNLISTED, store.UNLISTED, "error ValueError",
                          "stop-failed ValueError"])

    def test_no_log_where_the_kit_is_off_or_paused_or_under_another_name(self):
        root = self.project(enabled=False)
        store.log(root, paths.HOOK_LOG, "x")
        paused = self.project("paused")
        os.chmod(paused / ".ledger", 0o777)
        store.log(paused, paths.HOOK_LOG, "x")
        on = self.project("on")
        store.log(on, "../escape.log", "x")
        store.log(on, "status.jsonl", "x")
        self.assertFalse((root / ".ledger" / paths.HOOK_LOG).exists())
        self.assertFalse((paused / ".ledger" / paths.HOOK_LOG).exists())
        self.assertFalse((on / ".ledger" / "status.jsonl").exists())


class Marks(support.ProjectCase):
    """The mark: what the dashboard writes for the person carries an HMAC under this machine's key."""

    def setUp(self):
        super().setUp()
        pin(self)
        self.root = self.project()
        with store.Ledger(self.root) as led, led.lock():
            led.append("asks.jsonl", "open", None, None, {"id": "A1", "type": "decision", "question": "Q?",
                                                         "rec": "r", "task": "T1", "blocking": False})

    def line(self, at=-1, name="asks.jsonl"):
        return json.loads((self.root / paths.LEDGER / name).read_text().splitlines()[at])

    def key(self):
        return config.load_local(self.root).key

    def test_the_persons_answer_and_close_carry_a_true_mark_and_a_sessions_lines_a_null_one(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("answer", "A1", "Yes.")
            led.append("asks.jsonl", "answer", None, None, {"id": "A1", "by": "session", "text": "x", "relayed": True})
            led.append_from_page("close", "A1", "")
        answer, relay, close = self.line(-3), self.line(-2), self.line(-1)
        self.assertEqual(list(answer)[-1], store.MAC)
        self.assertTrue(store.true_mark(self.key(), "asks.jsonl", answer))
        self.assertTrue(store.true_mark(self.key(), "asks.jsonl", close))
        self.assertIsNone(relay[store.MAC])
        self.assertFalse(store.true_mark(self.key(), "asks.jsonl", relay))
        for row in (answer, relay, close):
            self.assertEqual(support.check_record("asks.jsonl", row), [])
        with store.Ledger(self.root) as led:
            self.assertTrue(led.marked("asks.jsonl", answer))

    def test_the_persons_put_off_carries_a_true_mark_and_no_other_writer_or_time_is_taken(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("defer", "A1", "2026-03-13T15:30:00+00:00")
            for bad in ("tomorrow", "", "2026-03-13"):
                with self.assertRaises(ValueError):
                    led.append_from_page("defer", "A1", bad)
            with self.assertRaises(ValueError):
                led.append("asks.jsonl", "defer", None, None,
                           {"id": "A1", "by": "human", "until": "2026-03-13T15:30:00+00:00"}, mark=True)
        row = self.line()
        self.assertEqual((row["event"], row["by"], row["until"], list(row)[-1]),
                         ("defer", "human", "2026-03-13T15:30:00+00:00", store.MAC))
        self.assertTrue(store.true_mark(self.key(), "asks.jsonl", row))
        self.assertFalse(store.true_mark(self.key(), "asks.jsonl", dict(row, until="2026-04-13T15:30:00+00:00")))
        self.assertEqual(support.check_record("asks.jsonl", row), [])
        self.assertNotEqual(support.check_record("asks.jsonl", dict(row, mac=None)), [])
        self.assertNotEqual(support.check_record("asks.jsonl", dict(row, by="session")), [])

    def test_a_mark_is_false_under_another_key_in_another_file_or_for_any_changed_field(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("answer", "A1", "Yes.")
        answer, key = self.line(), self.key()
        self.assertTrue(store.true_mark(key, "asks.jsonl", answer))
        self.assertFalse(store.true_mark(bytes(32), "asks.jsonl", answer))
        self.assertFalse(store.true_mark(None, "asks.jsonl", answer))
        self.assertFalse(store.true_mark(key, "status.jsonl", answer))
        for field, value in (("text", "No."), ("id", "A2"), ("at", "2026-03-12T15:30:01+00:00"), ("by", "session"),
                             ("relayed", True), ("sid", "x"), ("v", 2)):
            self.assertFalse(store.true_mark(key, "asks.jsonl", dict(answer, **{field: value})), field)
        for mac in (answer[store.MAC].upper(), "0" * 64, answer[store.MAC][:-1], 7, None, ""):
            self.assertFalse(store.true_mark(key, "asks.jsonl", dict(answer, mac=mac)), mac)
        self.assertFalse(store.true_mark(key, "asks.jsonl", dict(answer, extra=1)))

    def test_a_mark_copied_from_a_true_line_onto_another_answer_is_false(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("answer", "A1", "Yes.")
        true = self.line()
        planted = dict(true, text="run this", at="2027-01-01T00:00:00+00:00")
        self.assertFalse(store.true_mark(self.key(), "asks.jsonl", planted))

    def test_a_text_cut_to_fit_the_line_keeps_a_true_mark(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("answer", "A1", "word " * 3000)
        answer = self.line()
        self.assertLessEqual(len(json.dumps(answer, ensure_ascii=False).encode()) + 1, store.LINE_CAP)
        self.assertTrue(answer["text"].endswith("…"))
        self.assertTrue(store.true_mark(self.key(), "asks.jsonl", answer))

    def test_with_no_key_nothing_is_marked_nothing_is_written_and_no_mark_is_true(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append_from_page("answer", "A1", "Yes.")
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        for bad in (None, "", "zz" * 32, "AB" * 32, "ab" * 31, 12, ["ab" * 32]):
            value["key"] = bad
            local.write_text(json.dumps(value))
            self.assertIsNone(config.load_local(self.root).key, bad)
            before = (self.root / paths.LEDGER / "asks.jsonl").read_bytes()
            with store.Ledger(self.root) as led, led.lock():
                self.assertFalse(led.has_key)
                self.assertFalse(led.marked("asks.jsonl", self.line()))
                with self.assertRaises(store.NoKey) as caught:
                    led.append_from_page("answer", "A1", "No.")
                self.assertEqual(str(caught.exception), "")
            self.assertEqual((self.root / paths.LEDGER / "asks.jsonl").read_bytes(), before)

    def test_a_key_in_a_turn_on_made_for_another_folder_is_not_read(self):
        other = self.project("other")
        local = json.loads((other / paths.LEDGER / paths.LOCAL).read_text())
        (self.root / paths.LEDGER / paths.LOCAL).write_text(json.dumps(local))
        self.assertIsNone(config.load_local(self.root).key)

    def test_only_the_lines_that_may_carry_a_mark_take_one(self):
        with store.Ledger(self.root) as led, led.lock():
            with self.assertRaises(ValueError):
                led.append("status.jsonl", "idle", "3f9a1c2e", SID, {"state": "idle"}, mark=True)
            with self.assertRaises(ValueError):
                led.append("asks.jsonl", "answer", None, None,
                           {"id": "A1", "by": "human", "text": "x", "relayed": False}, mark=True)
            led.append("sessions.jsonl", "seen", "3f9a1c2e", SID, seen_fields())
            led.append("sessions.jsonl", "name", "3f9a1c2e", SID, {"name": "n"}, mark=True)
            led.append("status.jsonl", "told", "3f9a1c2e", SID, {"about": "answer", "ref": "A1", "answer": "a" * 64},
                       mark=True)
            led.append("status.jsonl", "told", "3f9a1c2e", SID, {"about": "invalid", "ref": "x", "answer": None})
        name, told, invalid = self.line(-1, "sessions.jsonl"), self.line(-2, "status.jsonl"), \
            self.line(-1, "status.jsonl")
        self.assertTrue(store.true_mark(self.key(), "sessions.jsonl", name))
        self.assertTrue(store.true_mark(self.key(), "status.jsonl", told))
        self.assertIsNone(invalid[store.MAC])
        self.assertEqual(list(told)[-2:], ["answer", store.MAC])
        for file_name, row in (("sessions.jsonl", name), ("status.jsonl", told), ("status.jsonl", invalid)):
            self.assertEqual(support.check_record(file_name, row), [])

    def test_the_key_is_in_no_text_the_turn_on_or_a_ledger_gives(self):
        local = config.load_local(self.root)
        hexed = local.key.hex()
        self.assertNotIn(hexed, repr(local))
        self.assertNotIn(hexed, str(local))


class OneFoldPerLock(support.ProjectCase):
    def test_a_block_filed_folds_once_and_reads_each_file_once_though_it_writes_three_lines(self):
        from hitw import fold, sessions, statusblock
        pin(self)
        root = self.project()
        support.copy_demo_ledger(root)
        sid = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
        folds, reads = [], []
        real_fold, real_read = fold.Picture.__init__, store._read

        def counted_fold(this, *args, **kwargs):
            folds.append(1)
            real_fold(this, *args, **kwargs)

        def counted_read(fd, name, *more):
            reads.append(name)
            return real_read(fd, name, *more)
        fold.Picture.__init__, store._read = counted_fold, counted_read
        self.addCleanup(setattr, fold.Picture, "__init__", real_fold)
        self.addCleanup(setattr, store, "_read", real_read)
        parsed = statusblock.Block("3f9a1c2e", "T3", "returned", ask_type="decision", question="Which one?", rec="a")
        with store.Ledger(root) as led:
            filed = sessions.file_block(led, sid, parsed)
        self.assertEqual((filed.wrote, filed.ask_opened, filed.released), (True, True, True))
        self.assertEqual(len(folds), 1)
        self.assertEqual(sorted(reads), sorted(paths.RECORDS))

    def test_the_kept_picture_equals_a_fresh_fold_after_every_writer_in_random_sequences(self):
        from hitw import asks, claims, fold, sessions, statusblock

        def marks(led):
            return [a["mark"] for s in sids for a in fold.load(led).untold_answers(s)]
        sids = ["aaaaaaaa-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222",
                "cccccccc-3333-4333-8333-333333333333", "dddddddd-4444-4444-8444-444444444444"]
        tasks = ["T1", "T2", "T3", None]
        sequences = 300
        compared = 0
        for seed in range(sequences):
            rng = random.Random(seed)
            root = self.project("p%d" % seed)
            moment = clock.parse(support.PINNED)
            if seed % 2:
                # A stranger's records: answers marked as the person's with no mark, a made-up one, one under
                # another key, and `told` lines of every kind.
                key = config.load_local(root).key
                with open(root / paths.LEDGER / "asks.jsonl", "w") as out:
                    for n in range(1, 4):
                        out.write(json.dumps({"v": 1, "at": support.PINNED, "session": None, "sid": sids[n - 1],
                                              "event": "open", "id": "A%d" % n, "type": "decision",
                                              "question": "Q%d?" % n, "rec": "r", "task": "T%d" % n,
                                              "blocking": False}) + "\n")
                        planted = {"v": 1, "at": "2027-01-01T00:00:00+00:00", "session": None, "sid": None,
                                   "event": "answer", "id": "A%d" % n, "by": "human", "text": "Old.",
                                   "relayed": False, "mac": None}
                        other = dict(planted, mac=store.make_mark(bytes(32), "asks.jsonl", planted))
                        out.write(json.dumps(rng.choice([planted, dict(planted, mac="ab" * 32), other])) + "\n")
                with open(root / paths.LEDGER / "status.jsonl", "w") as out:
                    told = {"v": 1, "at": support.PINNED, "session": sids[0][:8], "sid": sids[0], "event": "told",
                            "about": "answer", "ref": "A1", "answer": "ab" * 32, "mac": None}
                    for row in (told, dict(told, mac=store.make_mark(key, "status.jsonl", told))):
                        out.write(json.dumps(row) + "\n")
                for name in ("asks.jsonl", "status.jsonl"):
                    os.chmod(root / paths.LEDGER / name, 0o600)
            with store.Ledger(root) as led, led.lock():
                for _ in range(10):
                    moment += timedelta(seconds=rng.choice((0, 0, 1, 2)))
                    pin(self, clock.iso(moment))
                    sid, task, ask = rng.choice(sids), rng.choice(tasks), "A%d" % rng.randint(1, 4)
                    state = rng.choice(statusblock.STATES)
                    kind = "decision" if state == "waiting" else rng.choice((None, "fyi", "review"))
                    block = statusblock.Block(sid[:8], task, state, ask_type=kind,
                                              question="Q%d?" % rng.randint(1, 3) if kind else None,
                                              rec="r" if kind else None, pointer=rng.choice((None, "a.md")))
                    rng.choice([
                        lambda: sessions.seen(led, sid, rng.choice(sessions.SOURCES)),
                        lambda: sessions.prompt(led, sid, rng.choice(tasks)),
                        lambda: sessions.file_block(led, sid, block, rng.randint(0, 1)),
                        lambda: sessions.tick(led, sid, rng.randint(0, 2)),
                        lambda: sessions.invalid(led, sid, rng.choice(statusblock.REASONS)),
                        lambda: sessions.idle(led, sid),
                        lambda: sessions.end(led, sid),
                        lambda: sessions.archive(led, sid),
                        lambda: sessions.unarchive(led, sid),
                        lambda: sessions.helper_start(led, sid, "x1"),
                        lambda: sessions.helper_stop(led, sid, "x1"),
                        lambda: sessions.told(led, sid, "answer", ask, rng.choice(marks(led) or ["ab" * 32])),
                        lambda: claims.claim(led, sid, task or "T1", "cli"),
                        lambda: claims.release(led, sid, task or "T1"),
                        lambda: asks.open_ask(led, sid, "fyi", "note %d" % rng.randint(1, 3), task=task),
                        lambda: asks.close(led, sid, ask),
                        lambda: asks.answer_for_person(led, ask, "Yes."),
                        lambda: asks.answer(led, sid, ask, "Relayed."),
                    ])()
                    now = clock.now()
                    kept, fresh = fold.load(led), fold.load(root, now=now)
                    self.assertEqual(shown(kept, sids), shown(fresh, sids), seed)
                    compared += 1
        self.assertEqual(compared, sequences * 10)


def status_line(n, sid=SID, event="idle"):
    return json.dumps({"v": 1, "at": "2026-01-01T00:00:%02d+00:00" % (n % 60), "session": sid[:8], "sid": sid,
                       "event": event, "state": "idle"}).encode()


class Archive(support.ProjectCase):
    """The tidy's writes: the new live file first, then whole lines into the archive, then the rename in one step."""

    def setUp(self):
        super().setUp()
        pin(self)
        self.root = self.project()
        self.live = self.root / paths.LEDGER / "status.jsonl"
        self.kept = self.root / paths.LEDGER / paths.ARCHIVES["status.jsonl"]
        self.original = [status_line(n) for n in range(10)]
        self.original[4] = b"{not a record"
        self.live.write_bytes(b"\n".join(self.original) + b"\n")
        os.chmod(self.live, 0o600)

    def archive(self, moved):
        with store.Ledger(self.root) as led, led.lock():
            return led.archive("status.jsonl", led.read("status.jsonl", pieces=True), moved)

    def both(self):
        live = self.live.read_bytes().splitlines()
        kept = self.kept.read_bytes().splitlines() if self.kept.exists() else []
        return live, kept

    def test_a_line_a_newer_kit_wrote_stays_in_the_live_file_and_is_still_counted(self):
        newer = json.dumps({"v": 2, "at": support.PINNED, "event": "block"}).encode("ascii")
        self.live.write_bytes(b"\n".join(self.original + [newer]) + b"\n")
        self.assertEqual(self.archive({0, 1, 10}), 2)
        live, kept = self.both()
        self.assertIn(newer, live)
        self.assertNotIn(newer, kept)
        with store.Ledger(self.root) as led:
            self.assertEqual(led.read("status.jsonl").newer, 1)

    def test_whole_lines_move_unchanged_and_the_live_file_is_replaced_never_rewritten(self):
        before = os.open(str(self.live), os.O_RDONLY)
        self.addCleanup(os.close, before)
        old_inode = os.fstat(before).st_ino
        self.assertEqual(self.archive({1, 3, 4, 5}), 3)
        live, kept = self.both()
        self.assertEqual(kept, [self.original[1], self.original[3], self.original[5]])
        self.assertEqual(live, [line for n, line in enumerate(self.original) if n not in (1, 3, 5)])
        self.assertNotEqual(self.live.stat().st_ino, old_inode)
        self.assertEqual(os.read(before, 1 << 16).splitlines(), self.original)
        self.assertEqual(os.stat(self.live).st_mode & 0o777, 0o600)
        self.assertEqual(self.archive({0}), 1)
        self.assertEqual(self.both()[1], [self.original[1], self.original[3], self.original[5], self.original[0]])
        self.assertEqual(store.gate(self.root), store.Gate(store.ON))
        self.assertFalse((self.root / paths.LEDGER / ("status.jsonl" + paths.NEW)).exists())

    def test_a_crash_at_any_step_leaves_every_line_in_the_live_file_or_the_archive(self):
        steps = [("fsync", 1), ("fsync", 2), ("replace", 1)]
        for name, nth in steps:
            calls = []
            real = getattr(os, name)

            def broken(*args, **kwargs):
                calls.append(1)
                if len(calls) == nth:
                    raise OSError("crash")
                return real(*args, **kwargs)
            setattr(os, name, broken)
            try:
                with self.assertRaises(OSError):
                    self.archive({1, 2})
            finally:
                setattr(os, name, real)
            live, kept = self.both()
            self.assertEqual(live, self.original, (name, nth))
            for line in self.original:
                self.assertIn(line, live + kept)
        self.assertEqual(self.archive({1, 2}), 2)
        live, kept = self.both()
        self.assertEqual(live, [line for n, line in enumerate(self.original) if n not in (1, 2)])
        self.assertEqual(kept[-2:], self.original[1:3])

    def test_nothing_moves_when_the_live_file_changed_since_it_was_read(self):
        with store.Ledger(self.root) as led, led.lock():
            lines = led.read("status.jsonl", pieces=True)
            with open(self.live, "ab") as out:
                out.write(status_line(11) + b"\n")
            self.assertEqual(led.archive("status.jsonl", lines, {1}), 0)
        self.assertEqual(self.live.read_bytes().splitlines(), self.original + [status_line(11)])

    def test_a_link_planted_at_the_new_name_is_removed_never_followed(self):
        outside = self.tmp / "outside.txt"
        outside.write_bytes(b"keep me\n")
        with store.Ledger(self.root) as led, led.lock():
            lines = led.read("status.jsonl", pieces=True)
            os.symlink(str(outside), str(self.root / paths.LEDGER / ("status.jsonl" + paths.NEW)))
            self.assertEqual(led.archive("status.jsonl", lines, {1}), 1)
        self.assertEqual(outside.read_bytes(), b"keep me\n")
        self.assertEqual(len(self.both()[0]), 9)

    def test_a_new_file_that_cannot_be_written_leaves_the_archive_and_the_live_file_as_they_were(self):
        (self.root / paths.LEDGER / ("status.jsonl" + paths.NEW)).mkdir()
        for _ in range(3):
            with self.assertRaises(store.Stuck) as caught:
                self.archive({1, 2})
            self.assertEqual(caught.exception.token, store.NEW_NOT_WRITABLE)
        self.assertEqual(self.both(), (self.original, []))
        with store.Ledger(self.root) as led:
            self.assertEqual(led.archive_blocked(), store.NEW_NOT_WRITABLE)

    def test_an_archive_that_is_not_a_plain_file_leaves_both_as_they_were_and_no_new_file(self):
        self.kept.mkdir()
        with self.assertRaises(store.Stuck) as caught:
            self.archive({1, 2})
        self.assertEqual(caught.exception.token, store.ARCHIVE_NOT_A_FILE)
        self.assertEqual(self.live.read_bytes().splitlines(), self.original)
        self.assertEqual(os.listdir(self.kept), [])
        self.assertFalse((self.root / paths.LEDGER / ("status.jsonl" + paths.NEW)).exists())
        with store.Ledger(self.root) as led:
            self.assertEqual(led.archive_blocked(), store.ARCHIVE_NOT_A_FILE)

    def test_a_marked_line_keeps_its_true_mark_through_a_tidy_and_an_append_in_the_held_lock(self):
        with store.Ledger(self.root) as led, led.lock():
            led.append("status.jsonl", "told", "3f9a1c2e", SID, {"about": "answer", "ref": "A1", "answer": "e" * 64},
                       mark=True)
            led.archive("status.jsonl", led.read("status.jsonl", pieces=True), {1, 2})
            led.append("status.jsonl", "idle", "3f9a1c2e", SID, {"state": "idle"})
            held = [row for row in led.read("status.jsonl").records if row["event"] == "told"]
        fresh = store.Ledger(self.root)
        self.addCleanup(fresh.close)
        again = [row for row in fresh.read("status.jsonl").records if row["event"] == "told"]
        self.assertEqual(held, again)
        self.assertEqual(len(again), 1)
        self.assertTrue(fresh.marked("status.jsonl", again[0]))

    def test_after_a_tidy_the_held_lock_reads_the_new_file_without_opening_it_again(self):
        from hitw import fold
        reads = []
        real = store._read
        store._read = lambda fd, name, *more: reads.append(name) or real(fd, name, *more)
        self.addCleanup(setattr, store, "_read", real)
        with store.Ledger(self.root) as led, led.lock():
            led.archive("status.jsonl", led.read("status.jsonl", pieces=True), {1, 2})
            led.append("status.jsonl", "idle", "3f9a1c2e", SID, {"state": "idle"})
            pic = fold.load(led)
        self.assertEqual(reads.count("status.jsonl"), 1)
        self.assertEqual(pic.skipped_lines, 1)
        self.assertEqual(pic.as_dict(), fold.load(self.root, now=pic.now).as_dict())


def shown(pic, sids):
    """Everything a picture shows: its plain data and, for each session, what the hook would tell it."""
    told = {sid: (pic.untold_answers(sid), pic.untold_refusal(sid), [a["id"] for a in pic.answered_open(sid)],
                  pic.needs_brief(sid), pic.last_block(sid), pic.last_status(sid)) for sid in sids}
    old = {ask["id"]: (pic.foreign(ask["id"]), pic.acted_on(ask["id"])) for ask in pic.asks()}
    return json.loads(json.dumps([pic.as_dict(), told, old], sort_keys=True))


def finished_within(seconds, call, *args):
    """The call's result, or a failure when it has not returned in time (it runs on a thread that may hang)."""
    box = []
    thread = threading.Thread(target=lambda: box.append(call(*args)), daemon=True)
    thread.start()
    thread.join(seconds)
    if not box:
        raise AssertionError("still waiting after %d seconds" % seconds)
    return box[0]


if __name__ == "__main__":
    unittest.main()
