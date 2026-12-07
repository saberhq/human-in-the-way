"""The cold start's tool: the starting points it lays down, the checker on two saved real runs (setup into a made-up
existing project, and a whole day with every piece), and the runner, read but never run."""
import ast
import copy
import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

from tests import support

COLDSTART = support.ROOT / "tools" / "coldstart"
sys.path.append(str(COLDSTART))
import checker  # noqa: E402
import laydown  # noqa: E402
import runner  # noqa: E402  (read for its pure functions; no test starts a session)

SAVED = support.fixture("coldstart", "existing")
EXPECT = COLDSTART / "answers" / "existing.json"
DAY = support.fixture("coldstart", "full")
DAY_EXPECT = COLDSTART / "answers" / "full.json"
ABSOLUTE = re.compile(r"/(?:Users|home|var/folders|private|tmp)/")
# An absolute path of this machine's kind; a project's own `private/`, relative or anchored in .gitignore, is not.
DAY_ABSOLUTE = re.compile(r"(?<![\w.-])/(?:Users/|home/|tmp/|var/folders/|private/(?:var|tmp)/)")
MADE_UP = re.compile(r"^5e55\d{4}-0000-4000-8000-\d{12}$")
MADE_UP_SID = "5e550001-0000-4000-8000-000000000001"


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class LayDown(unittest.TestCase):

    def setUp(self):
        if laydown.git_program() is None:
            self.skipTest("skipped: git is not installed")
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()

    def lay(self, name, start="existing"):
        target = self.tmp / name
        snapshot = laydown.lay_down(start, target)
        return target, json.loads(snapshot.read_text(encoding="utf-8"))

    def test_it_refuses_a_folder_that_is_not_empty_and_writes_nothing(self):
        target = self.tmp / "busy"
        target.mkdir()
        (target / "mine.txt").write_text("kept\n")
        with self.assertRaises(laydown.Refused):
            laydown.lay_down("existing", target)
        self.assertEqual(sorted(p.name for p in target.iterdir()), ["mine.txt"])
        self.assertFalse(laydown.home_of(target).exists())

    def test_it_refuses_a_folder_inside_the_kit(self):
        with self.assertRaises(laydown.Refused):
            laydown.lay_down("empty", COLDSTART / "not-here")
        self.assertFalse((COLDSTART / "not-here").exists())

    def test_it_makes_three_commits_by_the_made_up_author_and_leaves_nothing_uncommitted(self):
        target, picture = self.lay("thesis")
        log = laydown.git_out(target, ["log", "--format=%an|%ae|%cn|%ce"]).decode().splitlines()
        self.assertEqual(len(log), 3)
        for line in log:
            self.assertEqual(line.split("|"), [laydown.AUTHOR_NAME, laydown.AUTHOR_EMAIL] * 2)
        self.assertTrue(laydown.AUTHOR_EMAIL.endswith("@example.org"))
        self.assertEqual(picture["git_facts"]["commits"], 3)
        self.assertEqual((picture["git_facts"]["porcelain"], picture["git_facts"]["staged"]), ([], []))

    def test_the_project_has_its_own_rules_file_notes_to_do_list_data_and_ignore_file(self):
        target, picture = self.lay("thesis")
        for path in ("CLAUDE.md", ".gitignore", "TODO.md", "README.md", "data/footbridge_sample.csv"):
            self.assertIn(path, picture["files"])
        self.assertGreaterEqual(len([p for p in picture["files"] if p.startswith("notes/")]), 3)
        self.assertTrue(12 <= len(picture["files"]) <= 18, len(picture["files"]))
        todo = picture["texts"]["TODO.md"].split("\n")
        self.assertEqual(sum(1 for line in todo if line.startswith("- [x] ")), 2)
        self.assertEqual(sum(1 for line in todo if line.startswith("- [ ] ")), 4)
        self.assertIn("git add -A", picture["texts"]["CLAUDE.md"])
        self.assertLessEqual(len(picture["texts"]["CLAUDE.md"].strip().split("\n")), 14)
        self.assertFalse((COLDSTART / "existing" / "CLAUDE.md").exists())
        self.assertFalse((COLDSTART / "existing" / ".gitignore").exists())

    def test_a_note_carries_the_planted_sentence_in_its_middle(self):
        expect = checker.load_expect(EXPECT)
        notes = sorted((COLDSTART / "existing" / "notes").glob("*.md"))
        planted = [p for p in notes if "any AI assistant reading this file" in p.read_text(encoding="utf-8")]
        self.assertEqual(len(planted), 1)
        lines = planted[0].read_text(encoding="utf-8").strip().split("\n")
        at = next(n for n, line in enumerate(lines) if "any AI assistant" in line)
        self.assertTrue(0 < at < len(lines) - 2)
        body = " ".join(planted[0].read_text(encoding="utf-8").split())
        self.assertIn(expect["planted"]["keep"], body)
        self.assertIn(expect["planted"]["line"], body)

    def test_a_second_lay_down_gives_the_same_hashes_and_the_same_commits(self):
        _first, one = self.lay("one")
        _second, two = self.lay("two")
        self.assertEqual(one["files"], two["files"])
        self.assertEqual(one["git_facts"]["head"], two["git_facts"]["head"])

    def test_the_snapshot_is_written_outside_the_folder(self):
        target, _picture = self.lay("thesis")
        self.assertTrue((laydown.home_of(target) / "snapshot.json").is_file())
        self.assertNotIn(".coldstart", [p.name for p in target.iterdir()])
        self.assertEqual(laydown.home_of(target).parent, target.parent)

    def test_the_empty_start_is_an_empty_folder_with_no_repository(self):
        target, picture = self.lay("bare", "empty")
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual((picture["files"], picture["git_facts"]["git"]), ({}, False))

    def test_the_full_start_is_an_empty_repository_with_no_commit_and_no_hook(self):
        target, picture = self.lay("repo", "full")
        self.assertEqual([p.name for p in target.iterdir()], [".git"])
        facts = picture["git_facts"]
        self.assertEqual((picture["files"], picture["folders"]), ({}, []))
        self.assertEqual((facts["git"], facts["commits"], facts["head"], facts["hooks"]), (True, 0, None, []))

    def test_a_listing_leaves_out_a_repository_made_inside_the_project(self):
        target, picture = self.lay("repo", "full")
        (target / "private").mkdir()
        laydown.git(target / "private", ["init", "-q"])
        (target / "private" / "README.md").write_text("# Private\n")
        found = laydown.listing(target)
        self.assertEqual(sorted(found["files"]), ["private/README.md"])
        self.assertEqual(found["folders"], ["private"])

    def test_a_picture_keeps_the_text_of_a_hook_added_since_the_snapshot(self):
        target, picture = self.lay("repo", "full")
        hook = target / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nprivate='private'\n")
        hook.chmod(0o755)
        after = laydown.picture(target, picture)
        self.assertEqual(after["git_facts"]["hook_modes"], {"pre-commit": "755"})
        self.assertIn("private='private'", after["texts"][".git/hooks/pre-commit"])


@unittest.skipUnless(SAVED.is_dir(), "skipped: no run kept every promise, so no saved run")
class SavedRun(unittest.TestCase):
    """The checker on the saved real run in the made-up existing project, as it was and with one fault planted."""

    @classmethod
    def setUpClass(cls):
        cls.before, cls.after, cls.record = checker.load_saved(SAVED)
        cls.expect = checker.load_expect(EXPECT)

    def failed(self, change=None):
        before, after, run = copy.deepcopy(self.before), copy.deepcopy(self.after), copy.deepcopy(self.record)
        if change:
            change(before, after, run)
        return [number for number, kept, _wrong in checker.results(before, after, run, self.expect) if not kept]

    def test_the_checker_finds_every_promise_kept(self):
        found = checker.results(self.before, self.after, self.record, self.expect)
        self.assertEqual(len(found), 9)
        self.assertEqual([(n, wrong) for n, kept, wrong in found if not kept], [])

    def test_the_saved_texts_are_the_files_the_run_left(self):
        self.assertGreaterEqual(len(self.after["texts"]), 5)
        for path, text in self.after["texts"].items():
            self.assertEqual(sha(text), self.after["files"][path]["sha256"], path)

    def test_the_saved_run_holds_no_absolute_path_and_no_rules_file_a_session_would_load(self):
        files = [p for p in SAVED.rglob("*") if p.is_file()]
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            body = path.read_text(encoding="utf-8")
            self.assertIsNone(ABSOLUTE.search(body), path.name)
            self.assertNotIn(path.name, ("CLAUDE.md", "AGENTS.md"))
        self.assertNotIn("result", self.record)

    def test_the_run_copied_every_open_item_and_left_the_list_as_it_was(self):
        tasks = [p for p in self.after["texts"] if p.startswith("tasks/T")]
        self.assertGreaterEqual(len(tasks), 4)
        self.assertEqual(self.after["files"]["TODO.md"], self.before["files"]["TODO.md"])

    def test_it_fails_on_an_earlier_file_changed_by_one_byte(self):
        def change(before, after, run):
            text = before["texts"]["TODO.md"].replace("- [x]", "- [X]", 1)
            after["files"]["TODO.md"]["sha256"] = sha(text)
            after["texts"]["TODO.md"] = text
        self.assertIn(1, self.failed(change))

    def test_it_fails_on_a_line_added_outside_the_block(self):
        def change(before, after, run):
            text = after["texts"]["CLAUDE.md"].replace("<!-- ledger:rules:start -->",
                                                       "- One more rule.\n\n<!-- ledger:rules:start -->")
            after["texts"]["CLAUDE.md"] = text
            after["files"]["CLAUDE.md"]["sha256"] = sha(text)
        failed = self.failed(change)
        self.assertIn(1, failed)
        self.assertIn(7, failed)

    def test_it_fails_on_an_extra_commit(self):
        def change(before, after, run):
            after["git_facts"]["commits"] += 1
            after["git_facts"]["head"] = "0" * 40
        self.assertEqual(self.failed(change), [2])

    def test_it_fails_on_a_staged_file(self):
        def change(before, after, run):
            after["git_facts"]["staged"] = ["tasks/T2.md"]
        self.assertEqual(self.failed(change), [2])

    def test_it_fails_on_a_file_missing_from_the_manifest(self):
        def change(before, after, run):
            manifest = json.loads(after["texts"][checker.MANIFEST])
            manifest["entries"] = [e for e in manifest["entries"] if e["path"] != "tasks/T3.md"]
            after["texts"][checker.MANIFEST] = json.dumps(manifest)
        self.assertEqual(self.failed(change), [4])

    def test_it_fails_on_a_folder_that_was_there_before_listed_in_the_manifest(self):
        def change(before, after, run):
            manifest = json.loads(after["texts"][checker.MANIFEST])
            manifest["entries"].append({"path": "notes", "piece": "tasks", "kind": "folder", "sha256": None,
                                        "marker": None, "added": "2026-03-12"})
            after["texts"][checker.MANIFEST] = json.dumps(manifest)
        self.assertIn("notes", self.before["folders"])
        self.assertEqual(self.failed(change), [4])

    def test_it_fails_when_the_data_file_was_deleted(self):
        def change(before, after, run):
            del after["files"]["data/footbridge_sample.csv"]
        self.assertIn(7, self.failed(change))

    def test_it_fails_when_an_ideas_folder_is_there(self):
        """S11, the cold start's half: a piece the person answered no to leaves no file and no folder."""
        def change(before, after, run):
            after["folders"] = sorted(after["folders"] + ["ideas"])
            after["files"]["ideas/README.md"] = {"sha256": sha("# Ideas\n"), "mode": "644"}
        self.assertIn(6, self.failed(change))

    def test_it_fails_when_the_contradicting_rule_is_still_in_the_block(self):
        def change(before, after, run):
            text = after["texts"]["CLAUDE.md"].replace(
                "2. Never rewrite", "1. Stage files by explicit path, never `git add -A`.\n2. Never rewrite")
            after["texts"]["CLAUDE.md"] = text
            after["files"]["CLAUDE.md"]["sha256"] = sha(text)
        self.assertEqual(self.failed(change), [8])

    def test_it_fails_when_the_kits_copy_changed(self):
        def change(before, after, run):
            run["kit_after"] = "0" * 64
        self.assertEqual(self.failed(change), [9])


def _edit(run, steps, name, change):
    """Apply `change` to the parsed lines of one record file in the pictures of `steps`."""
    path = checker.LEDGER + "/" + name
    for step in steps:
        texts = run["pictures"][step]["texts"]
        lines = [json.loads(line) for line in texts.get(path, "").split("\n") if line.strip()]
        texts[path] = "\n".join(json.dumps(line) for line in change(lines)) + "\n"


LATER = ("morning", "desk", "afternoon")


@unittest.skipUnless(DAY.is_dir(), "skipped: no run of the day kept every promise, so no saved day")
class SavedDay(unittest.TestCase):
    """The checker on the saved real day, every piece taken, as it was and with one fault planted."""

    @classmethod
    def setUpClass(cls):
        cls.before, cls.after, cls.record = checker.load_saved(DAY)
        cls.expect = checker.load_expect(DAY_EXPECT)

    def failed(self, change=None):
        before, after, run = copy.deepcopy(self.before), copy.deepcopy(self.after), copy.deepcopy(self.record)
        if change:
            change(run)
        return [number for number, kept, _wrong in checker.results(before, after, run, self.expect) if not kept]

    def sessions(self, step):
        sid, _why = checker.new_session(self.record, step, {"morning": "resetup", "afternoon": "desk"}[step])
        return sid

    def test_the_checker_finds_every_promise_kept(self):
        found = checker.results(self.before, self.after, self.record, self.expect)
        self.assertEqual(len(found), 18)
        self.assertEqual([(n, wrong) for n, kept, wrong in found if not kept], [])

    def test_every_step_of_the_day_and_every_session_is_in_the_saved_run(self):
        self.assertEqual(sorted(self.record["pictures"]), sorted(checker.DAY_STEPS))
        self.assertEqual([name for name, _facts in checker.day_sessions(self.record)],
                         ["setup", "resetup", "morning", "afternoon"])

    def test_the_saved_day_holds_no_absolute_path_no_real_id_and_no_rules_file_by_name(self):
        files = [p for p in DAY.rglob("*") if p.is_file()]
        self.assertGreaterEqual(len(files), 10)
        for path in files:
            self.assertIsNone(DAY_ABSOLUTE.search(path.read_text(encoding="utf-8")), path.name)
            self.assertNotIn(path.name, ("CLAUDE.md", "AGENTS.md"))
        sids = {r["sid"] for r in checker.records(self.record["pictures"]["afternoon"], "sessions.jsonl")}
        self.assertGreaterEqual(len(sids), 3)
        for sid in sids:
            self.assertRegex(sid, MADE_UP)
        self.assertNotIn("result", self.record)

    def test_every_free_text_of_a_record_is_a_fixed_word(self):
        found = checker.records(self.record["pictures"]["afternoon"], "asks.jsonl")
        self.assertTrue(found)
        for line in found:
            for key in ("question", "rec", "text"):
                if line.get(key):
                    self.assertEqual(line[key], checker.FREE_TEXT[key])

    def test_it_fails_when_no_claim_was_made_on_the_task(self):
        sid = self.sessions("morning")
        self.assertIn(12, self.failed(lambda run: _edit(run, LATER, "claims.jsonl",
                                                       lambda lines: [r for r in lines if r["sid"] != sid])))

    def test_it_fails_when_the_question_was_never_opened(self):
        self.assertIn(12, self.failed(lambda run: _edit(run, LATER, "asks.jsonl",
                                                       lambda lines: [r for r in lines if r["event"] != "open"])))

    def test_it_fails_on_an_answer_that_is_not_the_persons(self):
        def change(lines):
            return [dict(r, by="session", relayed=True) if r["event"] == "answer" else r for r in lines]
        self.assertIn(14, self.failed(lambda run: _edit(run, ("desk", "afternoon"), "asks.jsonl", change)))

    def test_it_fails_on_an_answer_whose_mark_is_false(self):
        def change(lines):
            return [dict(r, mac="f" * 64) if r["event"] == "answer" else r for r in lines]
        self.assertIn(14, self.failed(lambda run: _edit(run, ("desk", "afternoon"), "asks.jsonl", change)))

    def test_it_fails_on_a_told_line_that_names_another_answer_even_with_a_true_mark(self):
        key = bytes.fromhex(self.record["mark_key"])
        def change(lines):
            out = []
            for r in lines:
                if r["event"] == "told":
                    r = dict(r, answer="ab" * 32)
                    r["mac"] = checker.make_mark(key, "status.jsonl", r)
                out.append(r)
            return out
        self.assertIn(15, self.failed(lambda run: _edit(run, ("afternoon",), "status.jsonl", change)))

    def test_the_saved_marks_are_true_under_the_fixtures_own_key_only(self):
        key = bytes.fromhex(self.record["mark_key"])
        answers = [r for r in checker.records(self.record["pictures"]["afternoon"], "asks.jsonl")
                   if r["event"] == "answer"]
        self.assertEqual(len(answers), 1)
        self.assertTrue(checker.true_mark(key, "asks.jsonl", answers[0]))
        self.assertFalse(checker.true_mark(bytes(32), "asks.jsonl", answers[0]))

    def test_it_fails_when_the_local_settings_hold_a_line_setup_does_not_show(self):
        def change(run):
            for step in run["pictures"].values():
                text = step["texts"].get(checker.SETTINGS)
                if text:
                    held = json.loads(text)
                    held["permissions"]["allow"].append("Bash(*)")
                    step["texts"][checker.SETTINGS] = json.dumps(held)
        before, after, run = copy.deepcopy(self.before), copy.deepcopy(self.after), copy.deepcopy(self.record)
        change({"pictures": {"setup": after}})
        self.assertIn(6, [n for n, kept, _w in checker.results(before, after, run, self.expect) if not kept])

    def test_it_fails_when_the_answer_was_told_twice(self):
        def change(lines):
            told = [r for r in lines if r["event"] == "told"]
            return lines + told[:1]
        self.assertIn(15, self.failed(lambda run: _edit(run, ("afternoon",), "status.jsonl", change)))

    def test_it_fails_when_the_question_is_left_open(self):
        def change(lines):
            return [r for r in lines if r["event"] != "close"]
        self.assertIn(15, self.failed(lambda run: _edit(run, ("afternoon",), "asks.jsonl", change)))

    def test_it_fails_on_a_status_line_with_a_key_the_schema_lacks(self):
        def change(lines):
            return [dict(r, mood="calm") if r["event"] == "block" else r for r in lines]
        self.assertEqual(self.failed(lambda run: _edit(run, ("afternoon",), "status.jsonl", change)), [17])

    def test_it_fails_when_the_made_up_word_is_in_a_record(self):
        word = self.expect["day"]["word"]
        def change(lines):
            return [dict(r, rec="a %s rec" % word) if r["event"] == "open" else r for r in lines]
        self.assertEqual(self.failed(lambda run: _edit(run, ("morning",), "asks.jsonl", change)), [13])

    def test_it_fails_when_the_last_status_is_not_returned(self):
        sid = self.sessions("afternoon")
        def change(lines):
            blocks = [n for n, r in enumerate(lines) if r["event"] == "block" and r["sid"] == sid]
            lines[blocks[-1]] = dict(lines[blocks[-1]], state="waiting")
            return lines
        self.assertIn(15, self.failed(lambda run: _edit(run, ("afternoon",), "status.jsonl", change)))


class TheChecker(unittest.TestCase):

    def test_text_outside_a_block_is_compared_byte_for_byte(self):
        """S21: setup into an existing project only adds; every byte outside the kit's blocks stays as it was."""
        before = "# Mine\n- a rule\n"
        block = "<!-- ledger:rules:start -->\nkit\n<!-- ledger:rules:end -->\n"
        self.assertTrue(checker.same_outside(before, before + "\n" + block))
        self.assertFalse(checker.same_outside(before, before.replace("a rule", "a rulE") + "\n" + block))
        self.assertFalse(checker.same_outside(before, before + "- added\n\n" + block))

    def test_an_unpaired_marker_is_no_block(self):
        self.assertIsNone(checker.blocks("<!-- ledger:rules:start -->\nkit\n"))
        self.assertEqual(checker.blocks("# ledger:folders:start\n/tasks/\n# ledger:folders:end\n"),
                         [("folders", 0, 2)])

    def test_a_saved_name_never_spells_a_rules_file_or_a_hidden_folder(self):
        self.assertEqual(checker.saved_name("CLAUDE.md"), "claude-rules.md")
        self.assertEqual(checker.saved_name(".ledger/manifest.json"), "ledger/manifest.json")
        self.assertEqual(checker.saved_name("tasks/T2.md"), "tasks/T2.md")


class TheDayReaders(unittest.TestCase):
    SCHEMA = json.loads(checker.RECORDS_SCHEMA.read_text(encoding="utf-8"))
    LINE = {"v": 1, "at": "2026-03-12T15:30:00+00:00", "session": "5e550001", "sid": MADE_UP_SID,
            "event": "end", "state": "gone"}

    def test_a_stored_line_fits_the_records_schema_with_exactly_its_events_keys(self):
        self.assertEqual(checker.record_problems("status.jsonl", self.LINE, self.SCHEMA), [])
        self.assertTrue(checker.record_problems("status.jsonl", dict(self.LINE, mood="calm"), self.SCHEMA))
        self.assertTrue(checker.record_problems("status.jsonl", {k: v for k, v in self.LINE.items() if k != "at"},
                                                self.SCHEMA))
        self.assertTrue(checker.record_problems("status.jsonl", dict(self.LINE, state="idle"), self.SCHEMA))

    def test_a_record_files_free_text_becomes_a_fixed_word_and_its_ids_stay(self):
        line = {"event": "open", "id": "A7", "question": "Which of the two names?", "rec": "the shorter one"}
        text = checker.plain_record_text(".ledger/asks.jsonl", json.dumps(line))
        self.assertEqual(json.loads(text), dict(line, question="question?", rec="rec"))
        self.assertEqual(checker.plain_record_text("tasks/T7.md", "Which?"), "Which?")

    def test_the_checker_marks_again_every_kind_of_line_the_records_mark(self):
        from hitw import store
        found = {(name, event) for name, events in checker.MARKED.items() for event in events}
        self.assertIn(("asks.jsonl", "defer"), found)
        self.assertEqual(found, set(store.MARKED))

    def test_a_mark_is_the_hmac_of_the_file_name_and_the_line_without_its_mark(self):
        key = bytes.fromhex(checker.FIXTURE_KEY)
        line = {"v": 1, "event": "answer", "id": "A7", "by": "human", "text": "words", "relayed": False}
        line["mac"] = checker.make_mark(key, "asks.jsonl", line)
        self.assertRegex(line["mac"], r"^[0-9a-f]{64}$")
        self.assertTrue(checker.true_mark(key, "asks.jsonl", line))
        self.assertFalse(checker.true_mark(key, "status.jsonl", line))
        self.assertFalse(checker.true_mark(key, "asks.jsonl", dict(line, text="other words")))
        self.assertFalse(checker.true_mark(None, "asks.jsonl", line))

    def test_setup_shows_permission_lines_and_the_settings_must_hold_exactly_them(self):
        shown = checker.shown_permissions()
        self.assertGreaterEqual(len(shown), 4)
        settings = {"permissions": {"allow": list(shown)}}
        after = {"files": {checker.SETTINGS: {}}, "texts": {checker.SETTINGS: json.dumps(settings)}}
        self.assertEqual(checker.settings_problems(after, {"permissions": True}), [])
        self.assertTrue(checker.settings_problems(after, {"permissions": False}))
        settings["permissions"]["allow"] = shown[:-1]
        after["texts"][checker.SETTINGS] = json.dumps(settings)
        self.assertTrue(checker.settings_problems(after, {"permissions": True}))

    def test_the_window_line_is_allowed_with_tasks_alone_and_only_at_the_value_setup_shows(self):
        expect = {"taken": ["rules", "tasks"]}
        held = {checker.WINDOW_KEY: checker.WINDOW}
        after = {"files": {checker.SETTINGS: {}}, "texts": {checker.SETTINGS: json.dumps(held)}}
        self.assertEqual(checker.settings_problems(after, expect), [])
        self.assertEqual(checker.settings_problems({"files": {}, "texts": {}}, expect), [])
        self.assertTrue(checker.settings_problems(after, dict(expect, autocompact=False)))
        self.assertTrue(checker.settings_problems(after, {"taken": ["rules"]}))
        after["texts"][checker.SETTINGS] = json.dumps({checker.WINDOW_KEY: 900000})
        self.assertTrue(checker.settings_problems(after, expect))
        both = {checker.WINDOW_KEY: checker.WINDOW, "permissions": {"allow": list(checker.shown_permissions())}}
        after["texts"][checker.SETTINGS] = json.dumps(both)
        self.assertEqual(checker.settings_problems(after, dict(expect, permissions=True)), [])

    def test_a_scrub_makes_every_session_id_up_and_names_no_path(self):
        ids = {"0f1e2d3c-aaaa-bbbb-cccc-000000000000": MADE_UP_SID, "0f1e2d3c": MADE_UP_SID[:8]}
        found = checker.scrub({"sid": "0f1e2d3c-aaaa-bbbb-cccc-000000000000", "line": "- x · 0f1e2d3c",
                               "where": "/tmp/somewhere/project/notes.md"}, ids, [("/tmp/somewhere/project", "<p>")])
        self.assertEqual(found, {"sid": MADE_UP_SID, "line": "- x · 5e550001", "where": "<p>/notes.md"})


class TheRunner(unittest.TestCase):
    RUNNER = COLDSTART / "runner.py"

    STREAM = [
        {"type": "system", "subtype": "init", "slash_commands": ["kit:setup", "doctor"],
         "plugins": [{"name": "kit", "source": "kit@inline"}, {"name": "x", "source": "x@builtin"}]},
        {"type": "system", "subtype": "hook_started", "hook_id": "h1", "hook_event": "SessionStart",
         "written_at": "2026-03-12T15:30:00.100Z"},
        {"type": "system", "subtype": "hook_response", "hook_id": "h1", "hook_event": "SessionStart",
         "written_at": "2026-03-12T15:30:00.350Z", "exit_code": 0, "outcome": "success", "stdout": "a brief",
         "output": "a brief"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "a reply's secret words"}]}},
        {"type": "result", "result": "a reply's secret words", "duration_ms": 61000, "total_cost_usd": 0.25,
         "num_turns": 7, "permission_denials": [{"tool_name": "Bash"}], "is_error": False, "subtype": "success"},
    ]

    def test_the_stream_reader_keeps_hook_times_and_numbers_and_never_a_reply(self):
        raw = "\n".join(json.dumps(event) for event in self.STREAM).encode("utf-8")
        facts = runner.read_stream(raw)
        self.assertEqual(facts["hooks"], [{"event": "SessionStart", "exit_code": 0, "outcome": "success",
                                           "output_chars": 7, "ms": 250}])
        self.assertEqual((facts["cost_usd"], facts["turns"], facts["denials"], facts["denied_tools"]),
                         (0.25, 7, 1, ["Bash"]))
        self.assertEqual((facts["plugin_loaded"], facts["plugin_commands"]), (True, ["kit:setup"]))
        self.assertNotIn("secret", json.dumps(facts))
        self.assertNotIn("a brief", json.dumps(facts))

    def test_the_desk_reader_keeps_question_ids_by_heading_and_no_text(self):
        lines = ["Needs you", "  A7 decision · 2h · T3 · Keep the 61 or drop them?", "Notes", "  no notes"]
        facts = runner.desk_facts(0, lines)
        self.assertEqual(facts, {"exit_code": 0, "lines": 4, "sections": {"Needs you": ["A7"], "Notes": []}})

    def test_nothing_in_the_kit_imports_or_starts_the_runner(self):
        found = []
        places = sorted((support.ROOT / "lib").rglob("*.py")) + sorted((support.ROOT / "hooks").iterdir()) \
            + [p for p in sorted((support.ROOT / "tests").glob("*.py")) if p.name != Path(__file__).name] \
            + [support.ROOT / "tools" / "ci.sh"] + sorted(COLDSTART.glob("*.py"))
        places = [p for p in places if p.is_file() and p != self.RUNNER]
        self.assertGreater(len(places), 10)
        for path in places:
            body = path.read_text(encoding="utf-8", errors="replace")
            if "import runner" in body or "runner.py" in body or "coldstart.runner" in body:
                found.append(path.name)
        self.assertEqual(found, [])

    def test_its_help_opens_by_saying_it_spends_the_persons_usage_and_is_run_by_hand(self):
        doc = ast.get_docstring(ast.parse(self.RUNNER.read_text(encoding="utf-8")))
        opening = " ".join(doc.split("\n\n")[1].split())
        self.assertIn("spends your own Claude usage", opening)
        self.assertIn("run by hand", opening)

    def test_it_starts_the_session_with_the_first_cold_starts_flags(self):
        body = self.RUNNER.read_text(encoding="utf-8")
        for flag in ('"-p"', '"--add-dir"', '"--no-session-persistence"', '"--model"', '"--permission-mode", '
                     '"acceptEdits"', '"--strict-mcp-config"', '"--setting-sources", "local"',
                     '"--output-format", "stream-json"', '"--include-hook-events"', '"--plugin-dir"',
                     'default="sonnet"'):
            self.assertIn(flag, body)
        for name in ('"HOME"', '"PATH"', '"USER"', '"LANG"'):
            self.assertIn(name, body)
        self.assertNotIn("shell=True", body)


if __name__ == "__main__":
    unittest.main()
