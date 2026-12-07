"""The readers end to end on the demo: the sample answers, nothing opened while the choice is off, hostile and damaged
records, and a sentence planted in a conversation reaching no file under `.ledger/`, no hook output and no line of the
crash-test tool."""
import builtins
import json
import os
import re
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hitw import clock, hook, paths
from hitw.dashboard import readers, state
from hitw.dashboard.readers import place, records, repo

from . import readers_support as rs
from . import support
from .test_state import KEY, differences, lay_demo

TOOL = support.ROOT / "tools" / "try_readers.py"


class DemoCase(support.ProjectCase):
    choices_on = True

    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: support.PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = lay_demo(self.tmp)
        self.folder = rs.lay(self, self.root, self.choices_on)
        self.reader = rs.fresh_reader(self.root, self.choices_on)
        self.addCleanup(rs.forget, self.root)
        self.sample_repo = support.load_json("api", "state.reads.json")["repo"]
        patch = mock.patch.object(repo, "answer", lambda *args, **kwargs: self.sample_repo)
        patch.start()
        self.addCleanup(patch.stop)

    def state(self):
        return state.answer_state(state.Project(self.root, KEY))


class Samples(DemoCase):
    """The three sample answers are what the readers give on the demo."""

    def test_the_state_equals_its_sample(self):
        self.reader.once()
        self.assertEqual(differences(self.state(), support.load_json("api", "state.reads.json")), [])

    def test_the_log_equals_its_sample(self):
        self.reader.once()
        self.assertEqual(differences(readers.log(self.root, {"session": "8b2d4f60"}),
                                     support.load_json("api", "session.log.json")), [])

    def test_where_we_are_comes_with_the_newest_page_only_and_from_a_session_that_wrote_one(self):
        self.reader.once()
        newest = readers.log(self.root, {"session": "8b2d4f60"})
        self.assertEqual(newest["where"]["ts"], "2026-03-12T13:31:10+00:00")
        self.assertIsNone(readers.log(self.root, {"session": "8b2d4f60", "before": "4000"})["where"])
        self.assertIsNone(readers.log(self.root, {"session": "3f9a1c2e"})["where"])

    def test_each_page_counts_the_log_to_its_end_and_the_newest_counts_all_of_it_helpers_included(self):
        self.reader.once()
        records._counted.clear()
        self.addCleanup(records._counted.clear)
        whole = records.page
        with mock.patch.object(records, "page", lambda fd, root, before=None: whole(fd, root, before, 3)):
            pages, query = [], {"session": "8b2d4f60"}
            while True:
                got = readers.log(self.root, query)
                pages.insert(0, got)
                if not got["more"]:
                    break
                query = {"session": "8b2d4f60", "before": str(got["before"])}
        self.assertGreater(len(pages), 2)
        seen = 0
        for got in pages:
            seen += len(got["entries"])
            self.assertEqual(got["total"], seen)
        self.assertEqual(pages[-1]["total"], support.load_json("api", "session.log.json")["total"])
        self.assertEqual(sum(1 for got in pages for e in got["entries"] if e["kind"] == "child"), 2)

    def test_the_files_equal_their_sample(self):
        self.reader.once()
        self.assertEqual(differences(readers.files(self.root, {"session": ["8b2d4f60"]}),
                                     support.load_json("api", "session.files.json")), [])

    def test_the_settings_file_gives_one_key_and_nothing_of_the_account(self):
        self.reader.once()
        self.assertIsNotNone(self.state()["usage"])
        self.assertNotIn("ACCOUNTSECRET", json.dumps(self.state()))

    def test_a_request_with_a_bad_or_unknown_session_gets_a_fixed_word(self):
        self.reader.once()
        for query, word in (({}, readers.BAD_REQUEST), ({"session": "../../x"}, readers.BAD_REQUEST),
                            ({"session": ["a", "b"]}, readers.BAD_REQUEST), ({"session": "ffffffff"}, readers.UNKNOWN_ID),
                            ({"session": "e05b7d92"}, readers.UNKNOWN_ID),
                            ({"session": "8b2d4f60", "before": "-1"}, readers.BAD_REQUEST),
                            ({"session": "8b2d4f60", "before": "١٢"}, readers.BAD_REQUEST)):
            self.assertEqual(readers.log(self.root, query), word, query)
        self.assertEqual(readers.files(self.root, {"session": "8b2d4f60", "page": "x"}), readers.BAD_REQUEST)

    def test_counts_are_read_by_the_worker_and_never_inside_the_state_answer(self):
        with mock.patch.object(place, "open_record", side_effect=AssertionError("opened in a request")):
            self.assertNotIn("tokens", self.state()["sessions"][0])
        self.reader.once()
        with mock.patch.object(place, "open_record", side_effect=AssertionError("opened in a request")):
            fit = [card for card in self.state()["sessions"] if card["short"] == "8b2d4f60"][0]
        self.assertEqual(fit["tokens"]["context"], 88120)

    def test_a_line_without_a_true_mark_is_not_followed(self):
        line = {"v": 1, "at": support.PINNED, "session": "e05b7d92", "sid": "e05b7d92-3c4a-4b1e-9d6f-2a8c7e1b5d30",
                "event": "file", "agent_id": "", "path": str(self.folder / "e05b7d92-3c4a-4b1e-9d6f-2a8c7e1b5d30.jsonl"),
                "mac": "0" * 64}
        with open(str(self.root / paths.LEDGER / "sessions.jsonl"), "a") as handle:
            handle.write(json.dumps(line) + "\n")
        self.assertNotIn("e05b7d92-3c4a-4b1e-9d6f-2a8c7e1b5d30", readers.Recorded.read(str(self.root)).own)

    def test_start_returns_at_once_with_a_worker_beside_it(self):
        ran = threading.Event()
        with mock.patch.object(readers.Reader, "loop", lambda reader: ran.set()):
            began = time.monotonic()
            readers.start(self.root, {readers.READS: True})
            self.assertLess(time.monotonic() - began, 0.5)
            self.assertTrue(ran.wait(5))


class ChoiceOff(DemoCase):
    """With the choice off, the server opens no file of Claude Code's."""

    choices_on = False

    def test_no_file_of_claude_codes_is_opened(self):
        for path in (self.folder / (rs.FIT + ".jsonl"), self.folder / (rs.DRIFT + ".jsonl")):
            path.unlink()
            os.mkfifo(str(path))
        with mock.patch.object(place, "_open", side_effect=AssertionError("opened")):
            self.reader.once()
            answer = self.state()
            self.assertEqual(readers.log(self.root, {"session": "8b2d4f60"}), readers.NOT_ALLOWED)
            self.assertEqual(readers.files(self.root, {"session": "8b2d4f60"}), readers.NOT_ALLOWED)
        self.assertIsNone(answer["usage"])
        self.assertTrue(all("tokens" not in card and "title" not in card for card in answer["sessions"]))

    def test_the_server_started_with_the_choice_on_stops_reading_when_the_file_says_off(self):
        self.reader.choices = {readers.READS: True}
        rs.set_choice(self.root, True)
        self.reader.once()
        self.assertTrue(self.reader.files)
        rs.set_choice(self.root, False)
        with mock.patch.object(place, "_open", side_effect=AssertionError("opened")):
            self.reader.once()
        self.assertEqual((self.reader.files, self.reader.usage), ({}, None))


HOSTILE = "HOSTILE<img src=x onerror=alert(1)>\"'`$(touch {m})`;touch {m}|../../etc/*[a-z]+(?P<x>)‮\ud800"


def hostile_conversation(marker: Path, root: Path) -> bytes:
    word = HOSTILE.replace("{m}", str(marker))
    rows = [
        {"type": "custom-title", "customTitle": word}, {"type": "ai-title", "aiTitle": word},
        {"type": "user", "timestamp": word, "sessionId": word, "cwd": word, "message": {"role": word, "content": word}},
        {"type": "user", "timestamp": "2026-03-12T10:00:00Z", "message": {"content": [{"type": "text", "text": word}]}},
        {"type": "assistant", "timestamp": "2026-03-12T10:00:01Z", "message": {"model": word, "content": [
            {"type": "text", "text": word},
            {"type": "tool_use", "id": word, "name": word, "input": {"file_path": word, "description": word}},
            {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": word}},
            {"type": "tool_use", "id": "t3", "name": "Edit", "input": {"file_path": str(root) + "/" + word}},
            {"type": "tool_use", "id": "t4", "name": "Bash", "input": {"command": word, "description": word}},
            {"type": "tool_use", "id": "t5", "name": "Grep", "input": {"pattern": word}},
            {"type": "tool_use", "id": "t6", "name": "Agent", "input": {"description": word, "subagent_type": word}},
        ], "usage": {"input_tokens": 1, "output_tokens": 1}}},
        {"type": "user", "timestamp": "2026-03-12T10:00:02Z", "toolUseResult": {"file": {"filePath": word,
                                                                                         "numLines": 2}},
         "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "content": word}]}},
        {"type": "user", "timestamp": "2026-03-12T10:00:03Z", "toolUseResult": {"structuredPatch": [{"lines": [word]}]},
         "message": {"content": [{"type": "tool_result", "tool_use_id": "t3", "content": word}]}},
        {"type": "user", "timestamp": "2026-03-12T10:00:04Z", "message": {"content": [
            {"type": "tool_result", "tool_use_id": word, "content": word}]}},
        {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"trigger": word, "preTokens": word}},
        {"type": "user", "isCompactSummary": True, "timestamp": "2026-03-12T10:00:05Z", "message": {"content": word}},
        {"type": word, "timestamp": word, word: word},
    ]
    return b"".join(json.dumps(row).encode("utf-8") + b"\n" for row in rows)


class Hostile(DemoCase):
    """A conversation in which every string is hostile, read through every reader: no string of it is used as a path,
    a pattern, an id or a command."""

    def test_no_string_of_it_reaches_a_path_a_pattern_or_a_command(self):
        marker = self.tmp / "ran"
        (self.folder / (rs.FIT + ".jsonl")).write_bytes(hostile_conversation(marker, self.root))
        seen = []

        def watch(real):
            def wrapped(*args, **kwargs):
                seen.append(repr(args) + repr(kwargs))
                return real(*args, **kwargs)
            return wrapped

        patches = [mock.patch.object(os, name, watch(getattr(os, name)))
                   for name in ("open", "stat", "lstat", "listdir", "scandir", "readlink")]
        patches += [mock.patch.object(subprocess, "run", watch(subprocess.run)),
                    mock.patch.object(subprocess, "Popen", watch(subprocess.Popen)),
                    mock.patch.object(re, "compile", watch(re.compile)),
                    mock.patch.object(builtins, "open", watch(builtins.open))]
        for patch in patches:
            patch.start()
        try:
            self.reader.once()
            answer = self.state()
            log = readers.log(self.root, {"session": "8b2d4f60"})
            listed = readers.files(self.root, {"session": "8b2d4f60"})
        finally:
            for patch in patches:
                patch.stop()
        self.assertGreater(len(seen), 10)
        self.assertFalse([call for call in seen if "HOSTILE" in call])
        self.assertFalse(marker.exists())
        fit = [card for card in answer["sessions"] if card["short"] == "8b2d4f60"][0]
        self.assertTrue(fit["title"].startswith("HOSTILE<img"))
        self.assertLessEqual(len(fit["title"]), 120)
        json.dumps(answer, ensure_ascii=False).encode("utf-8")
        json.dumps(log, ensure_ascii=False).encode("utf-8")
        self.assertTrue(listed["files"])
        self.assertTrue(all(row["doc"] is None for row in listed["files"]))
        self.assertIn("prompt", [entry["kind"] for entry in log["entries"]])


class Damaged(DemoCase):
    """Records that are truncated, not UTF-8, deeply nested, huge, empty or not conversations leave empty cells."""

    CASES = (b'{"type": "assistant", "message": {"usage": {"output_t',
             b"\xff\xfe\x00 not text\n",
             b'{"type": "custom-title", "customTitle": ' + b"[" * 10000 + b"]" * 10000 + b"}\n",
             b"", b"[1]\n\"x\"\n{}\n")

    def test_each_leaves_empty_cells_and_no_error(self):
        path = self.folder / (rs.DRIFT + ".jsonl")
        for data in self.CASES:
            with self.subTest(data[:20]):
                self.reader.files = {}
                path.write_bytes(data)
                self.reader.once()
                drift = [card for card in self.state()["sessions"] if card["short"] == "3f9a1c2e"][0]
                self.assertNotIn("tokens", drift)
                self.assertNotIn("title", drift)
                self.assertEqual(drift["children"], [])
                got = readers.log(self.root, {"session": "3f9a1c2e"})
                self.assertEqual(got["entries"], [])

    def test_a_twenty_megabyte_line_is_skipped_and_the_rest_counted(self):
        path = self.folder / (rs.DRIFT + ".jsonl")
        good = path.read_bytes()
        path.write_bytes(b'{"type": "assistant", "x": "' + b"y" * (20 << 20) + b'"}\n' + good)
        self.reader.once()
        drift = [card for card in self.state()["sessions"] if card["short"] == "3f9a1c2e"][0]
        self.assertEqual(drift["title"], "Sensor drift rules")


PLANTED = "PLANTEDSENTENCE the canopy cools the street by four degrees"


class Planted(support.ProjectCase):
    """With the choice on, a sentence planted in a conversation is found in no file under `.ledger/`, no hook output
    and no line the crash-test tool prints."""

    def test_the_sentence_stays_in_memory_and_on_the_page(self):
        pin = mock.patch.dict(os.environ, {clock.PIN: support.PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        root = lay_demo(self.tmp)
        folder = rs.lay(self, root, True)
        self.addCleanup(rs.forget, root)
        sid = "c0ffee00-1111-4222-8333-444455556666"
        agent = "d00d00d00d00d00d0"
        transcript = folder / (sid + ".jsonl")
        helper = folder / sid / "subagents" / ("agent-%s.jsonl" % agent)
        helper.parent.mkdir(parents=True)
        rows = [{"type": "custom-title", "customTitle": PLANTED},
                {"type": "user", "timestamp": "2026-03-12T15:00:00Z", "message": {"content": PLANTED}},
                {"type": "assistant", "timestamp": "2026-03-12T15:00:01Z", "message": {"model": PLANTED, "content": [
                    {"type": "text", "text": PLANTED},
                    {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/" + PLANTED}}],
                    "usage": {"input_tokens": 3, "output_tokens": 4}}},
                {"type": "user", "timestamp": "2026-03-12T15:00:02Z", "toolUseResult": {"file": {"numLines": 1}},
                 "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": PLANTED}]}}]
        transcript.write_text("".join(json.dumps(row) + "\n" for row in rows))
        helper.write_text(transcript.read_text())
        env = {"CLAUDE_PROJECT_DIR": str(root)}
        out = []
        for event, fields in (("SessionStart", {"source": "startup"}), ("UserPromptSubmit", {"prompt": "go"}),
                              ("SubagentStart", {"agent_id": agent, "agent_type": "general-purpose"}),
                              ("SubagentStop", {"agent_id": agent, "agent_type": "general-purpose",
                                                "agent_transcript_path": str(helper), "stop_hook_active": False}),
                              ("Stop", {"last_assistant_message": "done", "stop_hook_active": False})):
            payload = dict({"session_id": sid, "transcript_path": str(transcript), "hook_event_name": event}, **fields)
            out.append(hook.run(event, json.dumps(payload).encode("utf-8"), env))
        reader = rs.fresh_reader(root)
        reader.once()
        answer = state.answer_state(state.Project(root, KEY))
        log = readers.log(root, {"session": "c0ffee00"})
        listed = readers.files(root, {"session": "c0ffee00"})
        card = [c for c in answer["sessions"] + answer["more_sessions"] if c["short"] == "c0ffee00"][0]
        self.assertEqual(card["title"], PLANTED)
        self.assertEqual(card["children"][0]["tokens"], 7)
        self.assertIn(PLANTED, json.dumps(log))
        self.assertIn("/" + PLANTED, json.dumps(listed))
        self.assertFalse([text for text in out if "PLANTEDSENTENCE" in text])
        files = 0
        for here, _, names in os.walk(str(root / paths.LEDGER)):
            for name in names:
                files += 1
                self.assertNotIn(b"PLANTEDSENTENCE", (Path(here) / name).read_bytes(), name)
        self.assertGreater(files, 5)
        lines = (root / paths.LEDGER / "sessions.jsonl").read_text().splitlines()
        recorded = [json.loads(line)["path"] for line in lines if '"file"' in line]
        self.assertIn(str(transcript), recorded)
        self.assertIn(str(helper), recorded)
        done = subprocess.run([sys.executable, "-I", str(TOOL), str(folder.parent)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=120, env=support.clean_env(HOME=str(self.tmp / "home")))
        self.assertEqual(done.returncode, 0, done.stderr)
        printed = done.stdout.decode("utf-8")
        self.assertIn("files: ", printed)
        self.assertNotIn("PLANTEDSENTENCE", printed)
        for part in (folder.name, sid, agent, "Sensor", "claude-"):
            self.assertNotIn(part, printed)
        for line in printed.splitlines():
            self.assertRegex(line, r"^[a-z][a-zA-Z :]*: \d+$")
        self.assertEqual(done.stderr, b"")


class Tool(support.ProjectCase):
    def test_the_tool_reads_damaged_files_and_names_only_classes(self):
        folder = self.tmp / "projects" / "-x"
        folder.mkdir(parents=True)
        for index, data in enumerate(Damaged.CASES + (b'{"type": "user", "message": {"content": "hello"}}\n',)):
            (folder / ("%d.jsonl" % index)).write_bytes(data)
        os.mkfifo(str(folder / "pipe.jsonl"))
        done = subprocess.run([sys.executable, "-I", str(TOOL), str(self.tmp / "projects")], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=60, env=support.clean_env(HOME=str(self.tmp)))
        printed = done.stdout.decode()
        self.assertEqual(done.returncode, 0)
        self.assertIn("files: 7", printed)
        self.assertIn("not a plain file: 1", printed)
        self.assertIn("entries prompt: 1", printed)
        self.assertNotIn("hello", printed)


if __name__ == "__main__":
    unittest.main()
