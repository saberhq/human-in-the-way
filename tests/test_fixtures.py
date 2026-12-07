"""The fixtures agree with each other: the demo's record files with their schema, and with the demo's outline."""
import json
import re
import unittest

from hitw import clock, paths

from . import support


class SchemaChecker(unittest.TestCase):
    def test_it_reports_each_kind_of_fault(self):
        schema = {
            "type": "object", "additionalProperties": False, "required": ["a"],
            "properties": {"a": {"type": "integer", "minimum": 1}, "b": {"enum": ["x"]},
                           "c": {"type": "array", "maxItems": 1, "items": {"type": "string", "pattern": "^k"}}},
        }
        self.assertEqual(support.check({"a": 1, "b": "x", "c": ["k1"]}, schema), [])
        self.assertEqual(len(support.check({"a": 0, "b": "y", "c": ["k", "z"], "d": 1}, schema)), 5)
        self.assertEqual(len(support.check({}, schema)), 1)
        self.assertEqual(len(support.check({"a": True}, schema)), 1)
        self.assertEqual(len(support.check([], schema)), 1)


class DemoRecords(unittest.TestCase):
    def test_every_file_is_there_and_every_line_fits(self):
        for name in paths.RECORDS:
            lines = support.load_jsonl("demo", "ledger", name)
            self.assertGreater(len(lines), 0, name)
            for line in lines:
                self.assertEqual(support.check_record(name, line), [], line)

    def test_a_line_with_a_missing_or_an_extra_key_does_not_fit(self):
        line = support.load_jsonl("demo", "ledger", "status.jsonl")[1]
        self.assertEqual(support.check_record("status.jsonl", line), [])
        short = {k: v for k, v in line.items() if k != "pointer"}
        self.assertNotEqual(support.check_record("status.jsonl", short), [])
        self.assertNotEqual(support.check_record("status.jsonl", dict(line, text="a reply's words")), [])
        self.assertNotEqual(support.check_record("status.jsonl", dict(line, event="nope")), [])

    def test_lines_are_in_time_order_and_none_is_later_than_the_pinned_clock(self):
        now = clock.parse(support.PINNED)
        for name in paths.RECORDS:
            times = [clock.parse(line["at"]) for line in support.load_jsonl("demo", "ledger", name)]
            self.assertNotIn(None, times, name)
            self.assertEqual(times, sorted(times), name)
            self.assertLessEqual(times[-1], now, name)

    def test_question_ids_run_from_one_without_a_gap(self):
        opened = [line["id"] for line in support.load_jsonl("demo", "ledger", "asks.jsonl") if line["event"] == "open"]
        self.assertEqual(opened, ["A%d" % n for n in range(1, len(opened) + 1)])

    def test_only_an_answer_given_on_the_page_has_no_session(self):
        for line in support.load_jsonl("demo", "ledger", "asks.jsonl"):
            self.assertEqual(line["session"] is None, line.get("by") == "human", line)


class DemoOutline(unittest.TestCase):
    def setUp(self):
        self.outline = support.load_json("demo", "outline.json")

    def test_it_is_pinned_to_the_tests_clock(self):
        self.assertEqual(self.outline["now"], support.PINNED)

    def test_its_settings_fit_the_schema_once_completed(self):
        project = self.outline["project"]
        settings = {
            "v": 1, "kit_version": "0.0.0", "pieces": project["pieces"], "dirs": project["dirs"],
            "rules_file": project["rules_file"], "gates": project["gates"],
        }
        self.assertEqual(support.check(settings, support.load_json("schemas", "config.schema.json")), [])

    def test_the_sizes_the_design_asks_for(self):
        self.assertEqual(len(self.outline["tasks"]), 8)
        self.assertEqual(len(self.outline["ideas"]), 10)
        self.assertEqual(len(self.outline["handoffs"]), 3)
        self.assertEqual(len(self.outline["sessions"]), 5)
        self.assertEqual({s["state"] for s in self.outline["sessions"]},
                         {"running", "waiting", "returned", "idle", "gone"})

    def test_tasks_ideas_and_handoffs_are_well_formed(self):
        ids = [task["id"] for task in self.outline["tasks"]]
        self.assertEqual(ids, ["T%d" % n for n in range(1, 9)])
        for task in self.outline["tasks"]:
            self.assertIn(task["status"], ("open", "retired"))
            self.assertIn(task["priority"], ("p1", "p2", "p3"))
            self.assertRegex(task["hold"], r"^[a-z-]*$")
            self.assertEqual(bool(task["retired"]), task["status"] == "retired")
            self.assertTrue(1 <= len(task["lede"].splitlines()) <= 4)
        statuses = {"raw", "testing", "kept", "parked", "killed", "merged"}
        self.assertEqual({idea["status"] for idea in self.outline["ideas"]}, statuses)
        for idea in self.outline["ideas"]:
            self.assertRegex(idea["slug"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
            self.assertIn(idea["proposed_by"], ("me", "agent"))
            self.assertTrue(set(idea["tasks"]) <= set(ids))
        for handoff in self.outline["handoffs"]:
            found = re.fullmatch(r"handoffs/\d{4}-\d\d-\d\d-t(\d+)-[a-z0-9-]+\.md", handoff["path"])
            self.assertIsNotNone(found, handoff["path"])
            self.assertEqual("T" + found.group(1), handoff["task"])

    def test_the_records_speak_of_the_outlines_sessions_and_tasks_only(self):
        shorts = {s["short"]: s["sid"] for s in self.outline["sessions"]}
        tasks = {task["id"] for task in self.outline["tasks"]}
        for name in paths.RECORDS:
            for line in support.load_jsonl("demo", "ledger", name):
                if line["session"] is not None:
                    self.assertEqual(shorts.get(line["session"]), line["sid"], line)
                if line.get("task") is not None:
                    self.assertIn(line["task"], tasks, line)

    def test_every_pointer_names_a_file_of_the_outline(self):
        known = {"tasks/%s.md" % task["id"] for task in self.outline["tasks"]}
        known |= {"ideas/%s.md" % idea["slug"] for idea in self.outline["ideas"]}
        for group in ("handoffs", "docs", "reading"):
            known |= {entry["path"] for entry in self.outline[group]}
        for line in support.load_jsonl("demo", "ledger", "status.jsonl"):
            if line.get("pointer"):
                self.assertIn(line["pointer"], known)


class ApiAnswers(unittest.TestCase):
    """The dashboard's expected answers agree with the demo's folded picture and with each other."""

    def setUp(self):
        self.state = support.load_json("api", "state.json")
        self.picture = support.load_json("demo", "picture.json")

    def test_every_answer_is_there(self):
        names = {path.name for path in support.fixture("api").glob("*.json")}
        self.assertEqual(names, {"state.json", "tasks.json", "task.T3.json", "ideas.json", "docs.json",
                                 "doc.sensor-drift.json", "asks.json", "ask.A1.json", "docsearch.json", "writes.json",
                                 "errors.json", "prefs.json", "state.reads.json", "session.log.json",
                                 "session.files.json"})

    def test_the_cards_are_the_pictures_sessions_in_the_same_order(self):
        self.assertEqual(self.state["now"], support.PINNED)
        self.assertEqual([card["short"] for card in self.state["sessions"]],
                         [session["short"] for session in self.picture["sessions"]])
        for card, session in zip(self.state["sessions"], self.picture["sessions"]):
            self.assertEqual(card["state"], session["state"])
            self.assertEqual(card["age_s"], clock.age_seconds(session["since"], clock.parse(support.PINNED)))

    def test_open_questions_split_into_what_needs_the_person_and_notes(self):
        listed = [row["id"] for row in self.state["needs_you"]] + [row["id"] for row in self.state["notes"]]
        self.assertEqual(listed, self.picture["open_asks"])
        self.assertTrue(all(row["type"] != "fyi" for row in self.state["needs_you"]))
        self.assertTrue(all(row["type"] == "fyi" and not row["blocking"] for row in self.state["notes"]))
        blocking = [row["blocking"] and not row["answered"] for row in self.state["needs_you"]]
        self.assertEqual(blocking, sorted(blocking, reverse=True), "blocking questions come first")

    def test_every_id_an_answer_names_exists(self):
        asks = {row["id"] for row in support.load_json("api", "asks.json")["asks"]}
        tasks = {row["id"] for row in support.load_json("api", "tasks.json")["tasks"]}
        ideas = {row["slug"] for row in support.load_json("api", "ideas.json")["ideas"]}
        self.assertEqual(len(asks), len(self.picture["asks"]))
        for card in self.state["sessions"]:
            self.assertTrue({chip["id"] for chip in card["asks"]} <= asks)
            self.assertIn(card["task"]["id"], tasks)
        for row in support.load_json("api", "tasks.json")["tasks"]:
            self.assertTrue(set(row["asks"]) <= asks and set(row["ideas"]) <= ideas, row["id"])
        for row in support.load_json("api", "ideas.json")["ideas"]:
            self.assertTrue(set(row["tasks"]) <= tasks and set(row["cites"]) | set(row["cited_by"]) <= ideas)

    def test_every_listed_file_is_under_a_folder_the_project_lists(self):
        folders = support.load_json("demo", "outline.json")["project"]["dirs"]["docs"]
        listing = support.load_json("api", "docs.json")["folders"]
        self.assertEqual([group["dir"] for group in listing], folders)
        labels = []
        for group in listing:
            self.assertGreater(len(group["files"]), 0, group["dir"])
            for entry in group["files"]:
                self.assertTrue(entry["path"].startswith(group["dir"] + "/"), entry["path"])
                labels.append(entry["label"])
        self.assertEqual(len(labels), len(set(labels)), "no two rows share a label")

    def test_a_put_off_question_counts_nowhere_and_the_closed_count_is_the_pictures(self):
        self.assertEqual(self.state["deferred"], [])
        self.assertEqual(self.state["closed"], sum(1 for ask in self.picture["asks"] if not ask["open"]))
        for row in support.load_json("api", "asks.json")["asks"] + [support.load_json("api", "ask.A1.json")["ask"]]:
            self.assertIn("deferred_until", row)
            self.assertTrue(all(set(answer) >= {"foreign", "told"} for answer in row["answers"]), row["id"])

    def test_every_search_hit_is_a_listed_file(self):
        listed = {row["path"] for group in support.load_json("api", "docs.json")["folders"] for row in group["files"]}
        found = support.load_json("api", "docsearch.json")
        self.assertGreater(len(found["hits"]), 0)
        self.assertTrue(all(hit["path"] in listed and 1 <= len(hit["snips"]) <= 3 for hit in found["hits"]))
        self.assertEqual(found["words"], [found["q"]])

    def test_the_header_word_is_the_folders_name_and_the_accent_the_default_where_the_project_sets_none(self):
        self.assertNotIn("mark", support.load_json("demo", "outline.json")["project"].get("dashboard", {}))
        self.assertEqual(list(self.state["project"]), ["title", "mark", "accent", "pieces"])
        self.assertEqual(self.state["project"]["mark"], self.state["project"]["title"])
        self.assertEqual(self.state["project"]["accent"], "carmine")

    def test_the_remembered_entries_are_an_empty_object_of_their_version_and_the_write_sets_one_name(self):
        self.assertEqual(support.load_json("api", "prefs.json"), {"v": 1, "prefs": {}})
        request = support.load_json("api", "writes.json")["/api/prefs"]["request"]
        self.assertEqual(list(request), ["name", "value"])
        self.assertTrue(re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", request["name"]))
        errors = support.load_json("api", "errors.json")
        self.assertEqual((errors["bad-pref"], errors["prefs-full"]), (400, 409))

    def test_a_refusal_is_a_code_and_a_status(self):
        errors = support.load_json("api", "errors.json")
        errors.pop("about")
        self.assertTrue(all(re.fullmatch(r"[a-z-]+", code) and 400 <= status < 600 for code, status in errors.items()))


class HookInputs(unittest.TestCase):
    def test_each_is_an_object_that_names_its_event_and_a_session(self):
        files = sorted(support.fixture("hook_inputs").glob("*.json"))
        self.assertGreaterEqual(len(files), 20)
        for path in files:
            body = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(body, dict, path.name)
            self.assertIn("hook_event_name", body, path.name)
            self.assertRegex(body["session_id"], r"^[0-9a-f-]{36}$", path.name)
            self.assertIn("transcript_path", body, path.name)

    def test_no_fixture_names_a_real_home_folder(self):
        for path in sorted(support.FIXTURES.rglob("*.json*")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"/(Users|home)/[A-Za-z]", path.name)


if __name__ == "__main__":
    unittest.main()
