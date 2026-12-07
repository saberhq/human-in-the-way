"""The dashboard's answers: each equals its fixture on the demo, and every path is confined to the listed folders."""
import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hitw import (__released__, __version__, asks, brand, cli, clock, config, handoffs, ideas, markdown, paths, refs,
                  release, sessions, store, tasks)
from hitw.dashboard import state

from . import support

ANY = "<any>"
KEY = "picture-key-for-tests"
PICTURE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def write_demo(base: Path) -> Path:
    """The demo project in `base/street-trees`: its outline written with the kit's own writers, a stub file for each
    document, a picture, and the demo's record files."""
    outline = support.load_json("demo", "outline.json")
    settings = config.default("0.0.0")
    settings["dirs"].update(outline["project"]["dirs"])
    settings["pieces"] = dict(outline["project"]["pieces"])
    root = support.make_project(base / outline["project"]["folder"], settings=settings)
    cfg = config.load(root)
    with mock.patch.dict(os.environ, {clock.PIN: outline["now"]}):
        for want in outline["tasks"]:
            fields = {k: want[k] for k in ("opened", "lede", "plain", "status", "hold", "retired", "type", "parent")
                      if k in want}
            sections = {"Next step": "The next step of %s." % want["id"],
                        "Log": "- %s · opened · 3f9a1c2e" % want["opened"]}
            written = tasks.write_new(root, cfg, want["title"], want["priority"], sections=sections, **fields)
            assert written.id == want["id"], written
        for want in outline["ideas"]:
            cites = " ".join("[[%s]]" % slug for slug in want["cites"])
            written = ideas.write_new(
                root, cfg, want["slug"], want["title"], opened=want["opened"], status=want["status"],
                proposed_by=want["proposed_by"], task_ids=tuple(want["tasks"]), claim=("The claim. " + cites).strip(),
                how="Measure it.", outcomes=tuple("%s · %s" % (o["date"], o["text"]) for o in want["outcomes"]),
                merged_into=want.get("merged_into", ""), revisit=want["revisit_if"] or None)
            assert written.path == "ideas/%s.md" % want["slug"], written
        for want in outline["reading"]:
            name = want["path"].split("/")[-1]
            ideas.write_new_reading(root, cfg, name[11:-3], want["title"], want["checked"], day=name[:10])
        for want in outline["handoffs"]:
            day, _, slug = refs.HANDOFF_FILE.match(want["path"].split("/")[-1]).groups()
            text = handoffs.new_text(want["task"], slug, sections={"Start here": "Read tasks/%s.md." % want["task"]})
            if want["taken_by"]:
                text = handoffs.with_taken(text, want["taken_by"], day)
            handoffs.write_new(root, cfg, want["task"], slug, text=text, day=day)
    (root / "docs" / "figures").mkdir(parents=True)
    for want in outline["docs"]:
        (root / want["path"]).write_text("# %s\n\nA stub of the demo's document.\n" % want["title"], encoding="utf-8")
    (root / "docs" / "figures" / "residuals.png").write_bytes(PICTURE)
    support.copy_demo_ledger(root)
    return root


def lay_demo(base: Path) -> Path:
    """The demo project as the kit ships it, laid down in `base/street-trees` by the demo's own tool."""
    spec = importlib.util.spec_from_file_location("make_demo_for_fixtures", str(support.ROOT / "tools" / "make_demo.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool.lay_down(base / support.load_json("demo", "outline.json")["project"]["folder"])


def differences(actual, expected, where="$"):
    """Where `actual` differs from a fixture; a fixture value of "<any>" matches anything."""
    if expected == ANY:
        return []
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return ["%s: expected an object" % where]
        out = []
        if list(actual) != list(expected):
            out.append("%s: keys %r, expected %r" % (where, list(actual), list(expected)))
        for key in expected:
            if key in actual:
                out += differences(actual[key], expected[key], "%s.%s" % (where, key))
        return out
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return ["%s: %r, expected %r" % (where, actual, expected)]
        out = []
        for index, (a, e) in enumerate(zip(actual, expected)):
            out += differences(a, e, "%s[%d]" % (where, index))
        return out
    if actual != expected or type(actual) is not type(expected):
        return ["%s: %r, expected %r" % (where, actual, expected)]
    return []


def api_fixture(name):
    """A fixture of tests/fixtures/api; a docs group that does not carry `left_out` yet is read as leaving out none."""
    value = support.load_json("api", name)
    if name == "docs.json":
        for group in value["folders"]:
            group.setdefault("left_out", 0)
    return value


class DemoCase(support.ProjectCase):
    """The demo project, under the pinned clock."""

    build = staticmethod(write_demo)

    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: support.PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = type(self).build(self.tmp)

    def view(self) -> state.Project:
        return state.Project(self.root, KEY)

    def write(self, rel: str, text: str) -> Path:
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target


class Fixtures(DemoCase):
    """Every GET of the fixtures' README equals its file on the demo as the kit ships it."""

    build = staticmethod(lay_demo)

    def check(self, answer, name):
        self.assertEqual(differences(answer, api_fixture(name)), [])

    def test_the_demo_builds_clean(self):
        p = self.view()
        self.assertEqual(len(p.tasks().items), 8)
        self.assertEqual([t.path for t in p.tasks().items if t.problems], [])
        self.assertEqual(p.pic.skipped_lines, 0)

    def test_state_equals_its_fixture(self):
        self.check(state.answer_state(self.view()), "state.json")

    def test_tasks_equal_their_fixture(self):
        self.check(state.answer_tasks(self.view()), "tasks.json")

    def test_one_task_equals_its_fixture(self):
        self.check(state.answer_task(self.view(), "T3"), "task.T3.json")

    def test_ideas_equal_their_fixture(self):
        self.check(state.answer_ideas(self.view()), "ideas.json")

    def test_docs_equal_their_fixture(self):
        self.check(state.answer_docs(self.view()), "docs.json")

    def test_one_doc_equals_its_fixture(self):
        self.check(state.answer_doc(self.view(), "docs/sensor-drift.md"), "doc.sensor-drift.json")

    def test_all_questions_equal_their_fixture(self):
        self.check(state.answer_asks(self.view()), "asks.json")

    def test_one_question_equals_its_fixture(self):
        self.check(state.answer_ask(self.view(), "A1"), "ask.A1.json")

    def test_the_search_equals_its_fixture(self):
        self.check(state.answer_docsearch(self.view(), "Canopy"), "docsearch.json")

    def test_each_heading_id_a_hit_names_is_an_id_of_its_rendered_file(self):
        found = state.answer_docsearch(self.view(), "Canopy")
        named = [(hit["path"], snip["h"]) for hit in found["hits"] for snip in hit["snips"] if snip["h"]]
        self.assertGreater(len(named), 5)
        for path, anchor in named:
            self.assertIn('id="%s"' % anchor, state.answer_doc(self.view(), path)["doc"]["html"], path)

    def test_the_refused_card_carries_the_sentence_a_session_is_told(self):
        card = next(c for c in state.answer_state(self.view())["sessions"] if c["refused"])
        self.assertTrue(card["refused"]["text"])

    def test_the_doc_and_the_task_say_whether_the_reader_cut_or_failed(self):
        self.write("docs/first-fit.md", "# Fit\n\n" + "*a " * (markdown.MAX_TOKENS + 10) + "\n")
        doc = state.answer_doc(self.view(), "docs/first-fit.md")["doc"]
        self.assertEqual((doc["plain_text"], doc["trimmed"]), (False, True))
        task = state.answer_task(self.view(), "T3")["task"]
        self.assertEqual((task["plain_text"], task["trimmed"]), (False, False))

    def test_answers_are_plain_json(self):
        p = self.view()
        for answer in (state.answer_state(p), state.answer_tasks(p), state.answer_task(p, "T3"),
                       state.answer_ideas(p), state.answer_docs(p), state.answer_doc(p, "docs/first-fit.md"),
                       state.answer_asks(p), state.answer_ask(p, "A7")):
            self.assertEqual(json.loads(json.dumps(answer)), answer)


class WhichFileAPathNames(DemoCase):
    """The resolver built for one document: from the file's folder, then the root; outside before missing."""

    def resolve(self, kind, target, rel="docs/sensor-drift.md"):
        return self.view().resolver(rel)(kind, target)

    def test_a_link_is_read_from_the_folder_of_the_file_that_holds_it(self):
        self.assertEqual(self.resolve(markdown.PATH, "sensor-inventory.md"), "#/doc/docs/sensor-inventory.md")

    def test_a_link_that_names_nothing_from_the_folder_is_read_from_the_root(self):
        self.assertEqual(self.resolve(markdown.PATH, "tasks/T3.md"), "#/doc/tasks/T3.md")

    def test_the_files_own_folder_wins_when_both_name_a_file(self):
        self.write("docs/tasks/T3.md", "# a note beside the doc\n")
        self.assertEqual(self.resolve(markdown.PATH, "tasks/T3.md"), "#/doc/docs/tasks/T3.md")

    def test_a_link_up_one_folder_lands_in_another_listed_folder(self):
        self.assertEqual(self.resolve(markdown.PATH, "../ideas/canopy-threshold.md"),
                         "#/doc/ideas/canopy-threshold.md")

    def test_outside_the_listed_folders_is_plain_text_whether_or_not_the_file_exists(self):
        self.write("notes.md", "# at the root, not listed\n")
        self.assertEqual(self.resolve(markdown.PATH, "../notes.md"), markdown.PLAIN)
        self.assertEqual(self.resolve(markdown.PATH, "../nothing-here.md"), markdown.PLAIN)
        self.assertEqual(self.resolve(markdown.PATH, "../../../etc/passwd.md"), markdown.PLAIN)

    def test_a_missing_file_inside_the_listed_folders_is_marked_broken(self):
        self.assertIsNone(self.resolve(markdown.PATH, "missing.md"))

    def test_a_part_that_begins_with_a_dot_is_never_resolved(self):
        self.write("docs/.hidden.md", "# hidden\n")
        for target in (".hidden.md", "../.ledger/asks.md", "../.git/config.md", "./.hidden.md"):
            self.assertEqual(self.resolve(markdown.PATH, target), markdown.PLAIN, target)

    def test_a_folder_that_is_a_link_leaving_the_project_is_outside(self):
        away = self.tmp / "elsewhere"
        away.mkdir()
        (away / "secret.md").write_text("# secret\n", encoding="utf-8")
        os.symlink(str(away), str(self.root / "docs" / "away"))
        self.assertEqual(self.resolve(markdown.PATH, "away/secret.md"), markdown.PLAIN)
        self.assertEqual(self.resolve(markdown.PATH, "away/none.md"), markdown.PLAIN)

    def test_a_percent_encoded_path_is_decoded_once(self):
        self.write("docs/my notes.md", "# notes\n")
        self.assertEqual(self.resolve(markdown.PATH, "my%20notes.md"), "#/doc/docs/my%20notes.md")
        self.assertEqual(self.resolve(markdown.PATH, "%252e%252e/notes.md"), None)

    def test_a_fragment_stays_on_the_address_and_alone_names_this_file(self):
        self.assertEqual(self.resolve(markdown.PATH, "first-fit.md#md-goal"), "#/doc/docs/first-fit.md#md-goal")
        self.assertEqual(self.resolve(markdown.PATH, "#md-goal"), "#/doc/docs/sensor-drift.md#md-goal")

    def test_a_file_that_is_not_markdown_is_plain_text(self):
        self.assertEqual(self.resolve(markdown.PATH, "figures/residuals.png"), markdown.PLAIN)

    def test_ids_and_slugs_answer_in_page_addresses_when_they_exist(self):
        self.assertEqual(self.resolve(markdown.TASK, "T3"), "#/task/T3")
        self.assertIsNone(self.resolve(markdown.TASK, "T77"))
        self.assertEqual(self.resolve(markdown.ASK, "A7"), "#/ask/A7")
        self.assertIsNone(self.resolve(markdown.ASK, "A77"))
        self.assertEqual(self.resolve(markdown.IDEA, "sensor-height-bias"), "#/idea/sensor-height-bias")
        self.assertEqual(self.resolve(markdown.IDEA, "urban-heat-review"),
                         "#/doc/reading/2026-03-03-urban-heat-review.md")
        self.assertIsNone(self.resolve(markdown.IDEA, "no-such-idea"))

    def test_a_picture_inside_the_listed_folders_carries_the_picture_key(self):
        self.assertEqual(self.resolve(markdown.PICTURE, "figures/residuals.png"),
                         "/api/file?path=docs/figures/residuals.png&k=" + KEY)
        self.assertIsNone(self.resolve(markdown.PICTURE, "figures/gone.png"))
        self.assertEqual(self.resolve(markdown.PICTURE, "../../far.png"), markdown.PLAIN)

    def test_a_picture_with_a_markdown_name_is_not_a_picture(self):
        self.assertEqual(self.resolve(markdown.PICTURE, "first-fit.md"), markdown.PLAIN)

    def test_the_rendered_document_carries_the_resolvers_addresses(self):
        self.write("docs/sensor-drift.md", "# Drift\n\nSee [the list](sensor-inventory.md), T3, [[sensor-height-bias]] "
                                           "and [secret](../.ledger/asks.md).\n\n![plot](figures/residuals.png)\n")
        doc = state.answer_doc(self.view(), "docs/sensor-drift.md")["doc"]
        self.assertIn('href="#/doc/docs/sensor-inventory.md"', doc["html"])
        self.assertIn('href="#/task/T3"', doc["html"])
        self.assertIn('href="#/idea/sensor-height-bias"', doc["html"])
        self.assertIn('src="/api/file?path=docs/figures/residuals.png&amp;k=%s"' % KEY, doc["html"])
        self.assertNotIn(".ledger", doc["html"])
        self.assertEqual(doc["title"], "Drift")


class ServedPaths(DemoCase):
    """S7, the answers' half: no file outside the listed folders, and nothing with a dot part."""

    def refused(self, call, rel):
        with self.assertRaises(state.Refusal) as caught:
            call(self.view(), rel)
        return caught.exception.code

    def test_a_doc_path_that_breaks_a_rule_is_not_allowed(self):
        self.write("notes.md", "# outside\n")
        self.write("docs/.hidden.md", "# hidden\n")
        for rel in ("../x.md", "/etc/x.md", "docs/../notes.md", "docs\\first-fit.md", "~/x.md", ".ledger/asks.md",
                    ".git/config.md", "docs/.hidden.md", "notes.md", "docs/./first-fit.md"):
            self.assertEqual(self.refused(state.answer_doc, rel), state.NOT_ALLOWED, rel)

    def test_a_dot_part_is_refused_whatever_the_file_is(self):
        for rel in (".ledger/asks.jsonl", ".git/config", "docs/.env"):
            self.assertEqual(self.refused(state.answer_doc, rel), state.NOT_ALLOWED, rel)
            self.assertEqual(self.refused(state.picture, rel), state.NOT_ALLOWED, rel)

    def test_a_file_that_is_not_markdown_and_a_template_are_not_allowed(self):
        self.write("docs/template.md", "# template\n")
        self.assertEqual(self.refused(state.answer_doc, "docs/figures/residuals.png"), state.NOT_ALLOWED)
        self.assertEqual(self.refused(state.answer_doc, "docs/template.md"), state.NOT_ALLOWED)

    def test_an_empty_or_missing_path_is_a_bad_request(self):
        self.assertEqual(self.refused(state.answer_doc, ""), state.BAD_REQUEST)
        self.assertEqual(self.refused(state.answer_doc, None), state.BAD_REQUEST)
        self.assertEqual(self.refused(state.picture, ""), state.BAD_REQUEST)

    def test_a_missing_file_inside_is_not_found(self):
        self.assertEqual(self.refused(state.answer_doc, "docs/none.md"), state.NOT_FOUND)
        self.assertEqual(self.refused(state.picture, "docs/figures/none.png"), state.NOT_FOUND)

    def test_a_folder_that_is_a_link_leaving_the_project_serves_nothing(self):
        away = self.tmp / "elsewhere"
        away.mkdir()
        (away / "secret.md").write_text("# secret\n", encoding="utf-8")
        (away / "secret.png").write_bytes(PICTURE)
        os.symlink(str(away), str(self.root / "docs" / "away"))
        self.assertEqual(self.refused(state.answer_doc, "docs/away/secret.md"), state.NOT_ALLOWED)
        self.assertEqual(self.refused(state.answer_doc, "docs/away/none.md"), state.NOT_ALLOWED)
        self.assertEqual(self.refused(state.picture, "docs/away/secret.png"), state.NOT_ALLOWED)

    def test_a_link_to_a_folder_inside_the_project_but_not_listed_serves_nothing(self):
        self.write("private/plan.md", "# plan\n")
        os.symlink(str(self.root / "private"), str(self.root / "docs" / "inner"))
        self.assertEqual(self.refused(state.answer_doc, "docs/inner/plan.md"), state.NOT_ALLOWED)

    def test_a_file_that_is_a_link_to_a_dot_folder_is_not_served(self):
        os.symlink(str(self.root / ".ledger" / "config.json"), str(self.root / "docs" / "config.md"))
        self.assertEqual(self.refused(state.answer_doc, "docs/config.md"), state.NOT_ALLOWED)

    def test_a_listed_folder_that_names_the_home_folder_is_dropped(self):
        settings = json.loads((self.root / paths.LEDGER / paths.CONFIG).read_text(encoding="utf-8"))
        settings["dirs"]["docs"] = ["~", os.path.expanduser("~"), "home", "docs"]
        os.symlink(os.path.expanduser("~"), str(self.root / "home"))
        (self.root / paths.LEDGER / paths.CONFIG).write_text(config.dumps(settings), encoding="utf-8")
        p = self.view()
        self.assertEqual([rel for rel, _ in p.folders()], ["docs"])
        self.assertEqual(self.refused(state.answer_doc, "home/notes.md"), state.NOT_ALLOWED)

    def test_a_file_over_the_cap_is_never_rendered_in_part(self):
        self.write("docs/big.md", "# big\n" + "x" * (1048576 + 1))
        doc = state.answer_doc(self.view(), "docs/big.md")["doc"]
        self.assertEqual((doc["html"], doc["headings"], doc["problem"], doc["title"]),
                         ("", [], state.TOO_LARGE, "big.md"))
        with mock.patch.object(state, "PICTURE_MAX", 16):
            self.assertEqual(self.refused(state.picture, "docs/figures/residuals.png"), state.TOO_LARGE)

    def test_a_picture_is_served_with_a_type_from_its_name_and_never_an_svg(self):
        body, kind = state.picture(self.view(), "docs/figures/residuals.png")
        self.assertEqual((body, kind), (PICTURE, "image/png"))
        self.write("docs/figures/plot.svg", "<svg/>")
        self.assertEqual(self.refused(state.picture, "docs/figures/plot.svg"), state.NOT_ALLOWED)
        self.assertEqual(self.refused(state.picture, "docs/first-fit.md"), state.NOT_ALLOWED)


class Pointers(DemoCase):
    """B8.31: a session's pointer, read from the root."""

    def test_a_pointer_to_a_listed_markdown_file_is_a_link(self):
        self.assertEqual(self.view().pointer("docs/first-fit.md"),
                         {"text": "docs/first-fit.md", "href": "#/doc/docs/first-fit.md", "broken": False})

    def test_a_pointer_with_a_section_links_to_its_anchor(self):
        self.assertEqual(self.view().pointer("docs/first-fit.md#Next step")["href"], None)
        self.assertEqual(self.view().pointer("docs/first-fit.md#goal")["href"], "#/doc/docs/first-fit.md#md-goal")

    def test_a_pointer_to_a_missing_listed_file_is_broken(self):
        self.assertEqual(self.view().pointer("docs/none.md"),
                         {"text": "docs/none.md", "href": None, "broken": True})

    def test_a_pointer_outside_the_listed_folders_is_plain_text(self):
        self.write("notes.md", "# notes\n")
        for text in ("notes.md", "../outside.md", ".ledger/asks.md", "/etc/passwd.md"):
            self.assertEqual(self.view().pointer(text), {"text": text, "href": None, "broken": False}, text)

    def test_prose_that_names_nothing_is_one_plain_piece(self):
        self.assertEqual(self.view().pointer("the residual plot, top of the doc"),
                         {"text": "the residual plot, top of the doc", "href": None, "broken": False})


class Cards(DemoCase):
    """The landing view's sessions and questions."""

    SID = {"3f9a1c2e": "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "c47e9a13": "c47e9a13-6d2b-4f8a-b3c1-7e5d9a2f4b60",
           "e05b7d92": "e05b7d92-3c4a-4b1e-9d6f-2a8c7e1b5d30"}

    def test_a_question_on_a_task_a_session_owns_counts_on_its_card(self):
        from hitw import asks
        with store.Ledger(self.root) as ledger:
            asks.open_ask(ledger, self.SID["e05b7d92"], "review", "Will you read the T3 rule too?", "yes", task="T3")
        card = next(c for c in state.answer_state(self.view())["sessions"] if c["short"] == "3f9a1c2e")
        self.assertEqual([(a["id"], a["own"]) for a in card["asks"]], [("A3", True), ("A7", True), ("A8", False)])

    def test_an_archived_session_leaves_the_active_view(self):
        from hitw import sessions
        with store.Ledger(self.root) as ledger:
            sessions.archive(ledger, self.SID["c47e9a13"])
        answer = state.answer_state(self.view())
        self.assertNotIn("c47e9a13", [c["short"] for c in answer["sessions"]])
        self.assertEqual([(c["short"], c["archived"]) for c in answer["more_sessions"]], [("c47e9a13", True)])

    def test_a_quiet_day_moves_a_card_out_unless_something_holds_it(self):
        later = clock.parse("2026-03-14T15:30:00+00:00")
        answer = state.answer_state(state.Project(self.root, KEY, later))
        self.assertEqual([c["short"] for c in answer["sessions"]], ["3f9a1c2e", "8b2d4f60", "1d6a3b78"])
        self.assertEqual(sorted(c["short"] for c in answer["more_sessions"]), ["c47e9a13", "e05b7d92"])

    def test_a_session_that_never_reported_has_a_card_that_asks_for_nothing(self):
        from hitw import sessions
        with store.Ledger(self.root) as ledger:
            sessions.seen(ledger, "5a5a5a5a-0000-4000-8000-000000000000", "startup")
        card = next(c for c in state.answer_state(self.view())["sessions"] if c["short"] == "5a5a5a5a")
        self.assertEqual((card["unreported"], card["empty"], card["needs_you"], card["task"], card["pointer"]),
                         (True, True, False, None, None))
        self.assertEqual((card["since"], card["age_s"]), (support.PINNED, 0))

    def test_cards_that_need_the_person_come_first_and_ended_ones_last(self):
        shorts = [c["short"] for c in state.answer_state(self.view())["sessions"]]
        self.assertEqual(shorts[0], "3f9a1c2e")
        self.assertEqual(shorts[-1], "1d6a3b78")

    def test_a_task_file_text_is_one_line_cut_at_600(self):
        cfg = config.load(self.root)
        with mock.patch.dict(os.environ, {clock.PIN: support.PINNED}):
            written = tasks.write_new(self.root, cfg, "A long one " + "word " * 200, "p2",
                                      lede="One‮ line​ with marks.")
        row = next(t for t in state.answer_tasks(self.view())["tasks"] if t["id"] == written.id)
        self.assertLessEqual(len(row["title"]), 600)
        self.assertTrue(row["title"].endswith("…"))
        self.assertEqual(row["lede"], "One line with marks.")

    def test_a_name_a_task_title_and_a_pointer_leave_without_control_or_direction_characters(self):
        sid = "1d6a3b78-9e0f-4a2c-8b4d-6f3e1c7a9b20"
        marks = "\u200f\u202e\x07\x1b"
        with store.Ledger(self.root) as ledger:
            with ledger.lock():
                ledger.append("sessions.jsonl", "name", "1d6a3b78", sid, {"name": "the" + marks + "fit" * 30},
                              mark=True)
                ledger.append("status.jsonl", "block", "1d6a3b78", sid,
                              {"state": "running", "task": "T1", "expect_by": None, "waiting_on": None,
                               "pointer": "see" + marks + "the plot " + "x" * 400, "ask": None, "background": 0})
        task_file = self.root / "tasks" / "T1.md"
        text = task_file.read_text(encoding="utf-8")
        old = next(line for line in text.splitlines() if line.startswith("title:"))
        task_file.write_text(text.replace(old, "title: Sensor" + marks + "gaps"), encoding="utf-8")
        card = next(c for c in state.answer_state(self.view())["sessions"] if c["short"] == "1d6a3b78")
        shown = (card["name"], card["task"]["title"], card["pointer"]["text"])
        for value in shown:
            self.assertFalse(any(mark in value for mark in marks), value)
        self.assertTrue(card["name"].startswith("the fit"))
        self.assertLessEqual(len(card["name"]), store.NAME)
        self.assertEqual(card["task"]["title"], "Sensor gaps")
        self.assertTrue(card["pointer"]["text"].startswith("see the plot"))
        self.assertLessEqual(len(card["pointer"]["text"]), store.POINTER)

    def test_a_title_read_from_claude_codes_record_leaves_clean_and_bounded(self):
        cells = state._read_cells({"title": "a\u200f\x07b" + "c" * 400, "model": "m\u202e1"})
        self.assertTrue(cells["title"].startswith("a b"))
        self.assertLessEqual(len(cells["title"]), state.READ_TEXT_MAX)
        self.assertEqual(cells["model"], "m 1")

    def test_a_task_that_names_no_file_and_an_unknown_question_are_unknown(self):
        for call, value in ((state.answer_task, "T77"), (state.answer_ask, "A77")):
            with self.assertRaises(state.Refusal) as caught:
                call(self.view(), value)
            self.assertEqual(caught.exception.code, state.UNKNOWN_ID)
        for call, value in ((state.answer_task, "../T3"), (state.answer_ask, "A0"), (state.answer_task, None)):
            with self.assertRaises(state.Refusal) as caught:
                call(self.view(), value)
            self.assertEqual(caught.exception.code, state.BAD_REQUEST)

    def test_a_paused_store_says_so_in_the_state(self):
        run = self.root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        (run / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
        self.assertEqual(state.answer_state(self.view())["store"]["state"], store.PAUSED)


class DocsList(DemoCase):
    """B8.60: by folder, no templates, strays shown, no two rows with one label."""

    def rows(self, folder):
        found = next(g for g in state.answer_docs(self.view())["folders"] if g["dir"] == folder)
        return [{key: value for key, value in row.items() if key != "changed"} for row in found["files"]]

    def test_templates_indexes_and_hidden_files_are_left_out(self):
        for name in ("docs/index.md", "docs/template.md", "docs/.draft.md", "tasks/_template.md", "docs/CHANGELOG.md"):
            self.write(name, "# x\n")
        paths_ = [row["path"] for folder in ("docs", "tasks") for row in self.rows(folder)]
        self.assertTrue(paths_)
        self.assertFalse([p for p in paths_ if "template" in p or "index" in p or "CHANGELOG" in p or "/." in p])

    def test_a_folders_readme_is_listed_last_as_a_doc_and_never_as_a_task(self):
        self.write("tasks/README.md", "# How the tasks are kept\n")
        self.write("docs/README.md", "# About the docs\n")
        self.write("docs/methods/_readme.md", "# About the methods\n")
        self.assertEqual(self.rows("tasks")[-1], {"path": "tasks/README.md", "label": "How the tasks are kept",
                                                  "kind": "doc", "dim": False})
        self.assertEqual([row["path"] for row in self.rows("docs")][-2:], ["docs/README.md", "docs/methods/_readme.md"])
        self.assertNotIn("tasks/README.md", [t.path for t in self.view().tasks().items])
        self.assertEqual(state.answer_doc(self.view(), "tasks/README.md")["doc"]["kind"], "doc")

    def test_a_readme_past_four_folders_deep_is_counted_as_left_out(self):
        self.write("docs/a/b/c/d/e/README.md", "# deep\n")
        group = self.group()
        self.assertFalse([row for row in group["files"] if row["path"].endswith("README.md")])
        self.assertEqual(group["left_out"], 1)

    def test_a_stray_file_in_a_kit_folder_is_shown_as_a_doc(self):
        self.write("tasks/notes.md", "# Notes on the tasks\n")
        self.assertIn({"path": "tasks/notes.md", "label": "Notes on the tasks", "kind": "doc", "dim": False},
                      self.rows("tasks"))

    def test_two_files_with_one_title_get_distinct_labels(self):
        self.write("docs/a.md", "# Same\n")
        self.write("docs/b.md", "# Same\n")
        labels = [row["label"] for row in self.rows("docs")]
        self.assertIn("Same · a.md", labels)
        self.assertIn("Same · b.md", labels)
        self.assertEqual(len(labels), len(set(labels)))

    def test_a_file_that_is_a_link_leaving_the_project_is_not_listed(self):
        away = self.tmp / "away.md"
        away.write_text("# away\n", encoding="utf-8")
        os.symlink(str(away), str(self.root / "docs" / "away.md"))
        self.assertNotIn("docs/away.md", [row["path"] for row in self.rows("docs")])

    def group(self):
        return next(g for g in state.answer_docs(self.view())["folders"] if g["dir"] == "docs")

    def test_a_file_in_a_subfolder_is_listed_by_its_path_from_the_root(self):
        self.write("docs/methods/wind.md", "# Wind from the airport\n")
        self.write("tasks/old/notes.md", "# Old notes\n")
        self.assertIn({"path": "docs/methods/wind.md", "label": "Wind from the airport", "kind": "doc", "dim": False},
                      self.rows("docs"))
        self.assertIn({"path": "tasks/old/notes.md", "label": "Old notes", "kind": "doc", "dim": False},
                      self.rows("tasks"))

    def test_four_folders_deep_is_listed_and_deeper_is_counted_as_left_out(self):
        self.write("docs/a/b/c/d/four.md", "# Four\n")
        self.write("docs/a/b/c/d/e/five.md", "# Five\n")
        self.write("docs/a/b/c/d/e/f/six.md", "# Six\n")
        group = self.group()
        listed = [row["path"] for row in group["files"]]
        self.assertIn("docs/a/b/c/d/four.md", listed)
        self.assertFalse([p for p in listed if "five" in p or "six" in p])
        self.assertEqual(group["left_out"], 2)

    def test_past_500_files_in_all_the_rest_are_counted_as_left_out(self):
        with mock.patch.object(state, "DOCS_MAX", 10):
            groups = state.answer_docs(self.view())["folders"]
        self.assertEqual(sum(len(g["files"]) for g in groups), 10)
        self.assertEqual(sum(len(g["files"]) + g["left_out"] for g in groups), 27)
        self.assertEqual([g["left_out"] for g in groups], [0, 1, 10, 2, 4])

    def test_a_dot_folder_a_linked_folder_and_a_link_leaving_the_folder_are_not_listed(self):
        self.write("docs/.drafts/x.md", "# x\n")
        away = self.tmp / "away"
        away.mkdir()
        (away / "y.md").write_text("# y\n", encoding="utf-8")
        os.symlink(str(away), str(self.root / "docs" / "linked"))
        self.write("docs/sub/real.md", "# real\n")
        os.symlink(str(self.root / "tasks" / "T3.md"), str(self.root / "docs" / "sub" / "task.md"))
        os.symlink(str(away / "y.md"), str(self.root / "docs" / "sub" / "far.md"))
        group = self.group()
        self.assertEqual([row["path"] for row in group["files"] if "/sub/" in row["path"] or "drafts" in row["path"]
                          or "linked" in row["path"]], ["docs/sub/real.md"])
        self.assertEqual(group["left_out"], 0)

    def test_a_template_in_a_subfolder_is_left_out(self):
        self.write("docs/sub/template.md", "# t\n")
        self.write("docs/sub/README.md", "# r\n")
        self.assertEqual([row["path"] for row in self.rows("docs") if "/sub/" in row["path"]], ["docs/sub/README.md"])

    def test_a_doc_without_a_title_is_labelled_by_its_name(self):
        self.write("docs/untitled.md", "no heading here\n")
        self.assertIn("untitled.md", [row["label"] for row in self.rows("docs")])

    def test_one_files_answer_counts_its_lines_with_or_without_a_last_line_break(self):
        for text, lines in (("# a\nb\n", 2), ("# a\nb", 2), ("# a\n\nb\n\n", 4), ("x", 1), ("", 0)):
            self.write("docs/count.md", text)
            self.assertEqual(state.answer_doc(self.view(), "docs/count.md")["doc"]["lines"], lines, repr(text))

    def test_a_file_too_large_to_show_has_no_line_count(self):
        self.write("docs/big.md", "x\n" * (state.files.MAX_BYTES // 2 + 1))
        doc = state.answer_doc(self.view(), "docs/big.md")["doc"]
        self.assertEqual((doc["problem"], doc["lines"]), (state.TOO_LARGE, None))


class FixRound(DemoCase):
    """Hostile cases for the answers, each as the case that shows it."""

    def flip(self, tries, call, name):
        """Swap `docs/<name>` between a real folder and a link out of the project while `call` runs `tries` times,
        each time on a new view, as each request of the server makes one."""
        race = self.root / "docs" / name
        race.mkdir()
        (race / "x.md").write_text("# inside\n", encoding="utf-8")
        (race / "x.png").write_bytes(PICTURE)
        away = self.tmp / ("away-" + name)
        away.mkdir()
        (away / "x.md").write_text("# OUTSIDE-MARKER\n", encoding="utf-8")
        (away / "x.png").write_bytes(b"OUTSIDE-MARKER")
        held = self.root / "docs" / (name + "-held")
        done = []

        def swap():
            while not done:
                os.rename(str(race), str(held))
                os.symlink(str(away), str(race))
                os.unlink(str(race))
                os.rename(str(held), str(race))
        first = call(self.view(), "docs/%s/x" % name)
        answers = [repr(first) if isinstance(first, tuple) else json.dumps(first)]
        thread = threading.Thread(target=swap)
        thread.start()
        try:
            for _ in range(tries):
                try:
                    answer = call(self.view(), "docs/%s/x" % name)
                    answers.append(repr(answer) if isinstance(answer, tuple) else json.dumps(answer))
                except state.Refusal as why:
                    answers.append(why.code)
        finally:
            done.append(True)
            thread.join()
        return answers

    def test_b2_a_folder_swapped_for_a_link_never_serves_the_file_outside(self):
        docs = self.flip(2000, lambda p, path: state.answer_doc(p, path + ".md"), "race")
        self.assertTrue([a for a in docs if "inside" in a])
        self.assertEqual(len([a for a in docs if "OUTSIDE" in a]), 0)
        pictures = self.flip(2000, lambda p, path: state.picture(p, path + ".png"), "flip")
        self.assertTrue([a for a in pictures if "PNG" in a])
        self.assertEqual(len([a for a in pictures if "OUTSIDE" in a]), 0)

    def unlisted(self, **dirs):
        settings = json.loads((self.root / paths.LEDGER / paths.CONFIG).read_text(encoding="utf-8"))
        settings["dirs"].update(dirs)
        (self.root / paths.LEDGER / paths.CONFIG).write_text(config.dumps(settings), encoding="utf-8")

    def test_an_unlisted_folder_of_a_piece_that_is_off_is_no_problem(self):
        settings = json.loads((self.root / paths.LEDGER / paths.CONFIG).read_text(encoding="utf-8"))
        self.assertTrue(settings["pieces"]["ideas"])
        self.unlisted(docs=["tasks", "handoffs", "docs"])
        self.assertEqual(state.answer_ideas(self.view())["problems"], [state.NOT_LISTED, state.NOT_LISTED])
        settings = json.loads((self.root / paths.LEDGER / paths.CONFIG).read_text(encoding="utf-8"))
        settings["pieces"]["ideas"] = False
        (self.root / paths.LEDGER / paths.CONFIG).write_text(config.dumps(settings), encoding="utf-8")
        answer = state.answer_ideas(self.view())
        self.assertEqual((answer["ideas"], answer["reading"], answer["problems"]), ([], [], []))

    def test_s1_a_kit_folder_that_is_not_listed_is_not_read(self):
        os.rename(str(self.root / "tasks"), str(self.root / "private"))
        self.unlisted(tasks="private", docs=["handoffs", "ideas", "reading", "docs"])
        p = self.view()
        answer = state.answer_tasks(p)
        self.assertEqual((answer["tasks"], answer["problems"]), ([], [state.NOT_LISTED]))
        card = next(c for c in state.answer_state(p)["sessions"] if c["short"] == "3f9a1c2e")
        self.assertEqual((card["task"]["exists"], card["task"]["title"]), (False, None))
        self.assertEqual([i["tasks"] for i in state.answer_ideas(p)["ideas"]][0], ["T4"])

    def test_s1_a_kit_folder_inside_a_listed_folder_is_read(self):
        os.rename(str(self.root / "tasks"), str(self.root / "docs" / "tasks"))
        self.unlisted(tasks="docs/tasks", docs=["handoffs", "ideas", "reading", "docs"])
        self.assertEqual(len(state.answer_tasks(self.view())["tasks"]), 8)

    def test_s1_a_reading_note_in_an_unlisted_folder_is_not_a_link(self):
        self.unlisted(docs=["tasks", "handoffs", "ideas", "docs"])
        p = self.view()
        self.assertEqual(state.answer_ideas(p)["reading"], [])
        self.assertIsNone(p.resolver("docs/first-fit.md")(markdown.IDEA, "urban-heat-review"))

    def test_s2_a_task_file_over_the_cap_keeps_the_rest_of_the_task(self):
        path = self.root / "tasks" / "T3.md"
        path.write_text(path.read_text(encoding="utf-8") + "x" * 1048576, encoding="utf-8")
        task = state.answer_task(self.view(), "T3")["task"]
        self.assertEqual((task["html"], task["problem"]), ("", state.TOO_LARGE))
        self.assertEqual([a["id"] for a in task["asks"]], ["A3", "A7"])
        self.assertEqual(task["claims"][0]["session"], "3f9a1c2e")

    def test_s1_a_task_file_that_is_a_link_to_an_unlisted_file_is_not_read(self):
        (self.root / "private").mkdir()
        os.rename(str(self.root / "tasks" / "T3.md"), str(self.root / "private" / "T3.md"))
        os.symlink(str(self.root / "private" / "T3.md"), str(self.root / "tasks" / "T3.md"))
        p = self.view()
        self.assertNotIn("T3", [t["id"] for t in state.answer_tasks(p)["tasks"]])
        with self.assertRaises(state.Refusal) as caught:
            state.answer_task(p, "T3")
        self.assertEqual(caught.exception.code, state.UNKNOWN_ID)

    def test_s3_a_task_without_front_matter_answers_nulls_and_its_heading(self):
        (self.root / "tasks" / "T3.md").write_text("# Just a title\n\nNo front matter here.\n", encoding="utf-8")
        p = self.view()
        row = next(t for t in state.answer_tasks(p)["tasks"] if t["id"] == "T3")
        self.assertEqual((row["title"], row["status"], row["priority"], row["hold"], row["opened"], row["retired"]),
                         ("Just a title", None, None, None, None, None))
        self.assertEqual(row["lede"], "No front matter here.")
        flight = next(t for t in state.answer_state(p)["in_flight"] if t["id"] == "T3")
        self.assertEqual((flight["title"], flight["priority"], flight["hold"]), ("Just a title", None, None))
        (self.root / "tasks" / "T3.md").write_text("no heading, no front matter\n", encoding="utf-8")
        self.assertEqual(state.answer_task(self.view(), "T3")["task"]["title"], "T3.md")

    def test_m9_a_path_whose_case_differs_is_not_found(self):
        p = self.view()
        for rel in ("docs/SENSOR-DRIFT.MD", "docs/Sensor-Drift.md"):
            with self.assertRaises(state.Refusal) as caught:
                state.answer_doc(p, rel)
            self.assertIn(caught.exception.code, (state.NOT_FOUND, state.NOT_ALLOWED))
        self.assertIsNone(p.resolver("docs/first-fit.md")(markdown.PATH, "Sensor-Drift.md"))

    def test_m10_titles_are_read_only_for_files_that_are_listed(self):
        for number in range(30):
            self.write("docs/many/%02d.md" % number, "# %d\n" % number)
        read = []
        real = state._title_of
        with mock.patch.object(state, "DOCS_MAX", 25), \
                mock.patch.object(state, "_title_of", side_effect=lambda *a: read.append(a) or real(*a)):
            groups = state.answer_docs(self.view())["folders"]
        self.assertEqual(sum(len(g["files"]) for g in groups), 25)
        listed = [row["path"] for g in groups for row in g["files"] if row["kind"] == "doc"]
        self.assertEqual(sorted(args[1] for args in read), sorted(listed))
        self.assertEqual(len(read), 2)

    def test_m12_a_listed_folder_that_cannot_be_read_says_why(self):
        self.write("notes.md", "# a file, not a folder\n")
        os.symlink(str(self.root / paths.LEDGER), str(self.root / "records"))
        self.unlisted(docs=["docs", "nothing-here", "notes.md", "records"])
        groups = state.answer_docs(self.view())["folders"]
        self.assertEqual([(g["dir"], g["problem"], g["files"], g["left_out"]) for g in groups[1:]],
                         [("nothing-here", state.NOT_FOUND, [], 0), ("notes.md", state.NOT_FOUND, [], 0),
                          ("records", state.NOT_ALLOWED, [], 0)])
        self.assertIsNone(groups[0]["problem"])


class SecondPass(DemoCase):
    """A swapped folder: a listed folder swapped for a link into an unlisted folder of the same project."""

    def swapping(self, folder: Path, target: Path, tries: int, call):
        """Run `call` on a new view `tries` times while a thread swaps `folder` with a link to `target`."""
        held = folder.with_name(folder.name + "-held")
        done = []

        def swap():
            while not done:
                os.rename(str(folder), str(held))
                os.symlink(str(target), str(folder))
                os.unlink(str(folder))
                os.rename(str(held), str(folder))
                time.sleep(0.002)
        answers = [json.dumps(call(self.view()))]
        thread = threading.Thread(target=swap)
        thread.start()
        try:
            for _ in range(tries):
                try:
                    answers.append(json.dumps(call(self.view())))
                except state.Refusal as why:
                    answers.append(why.code)
        finally:
            done.append(True)
            thread.join()
        return answers

    def test_b2_a_doc_folder_swapped_for_a_link_to_an_unlisted_folder_never_serves_it(self):
        self.write("docs/race/x.md", "# inside\n")
        self.write("secret/x.md", "# UNLISTED-MARKER\n")
        answers = self.swapping(self.root / "docs" / "race", self.root / "secret", 3000,
                                lambda p: state.answer_doc(p, "docs/race/x.md"))
        self.assertTrue([a for a in answers if "inside" in a])
        self.assertEqual(len([a for a in answers if "UNLISTED" in a]), 0)

    def test_b2_the_tasks_folder_swapped_for_a_link_to_an_unlisted_folder_never_gives_its_titles(self):
        hidden = self.root / "hidden-tasks"
        hidden.mkdir()
        text = (self.root / "tasks" / "T3.md").read_text(encoding="utf-8")
        (hidden / "T3.md").write_text(text.replace("Clean the sensor readings", "UNLISTED-MARKER"), encoding="utf-8")
        answers = self.swapping(self.root / "tasks", hidden, 1500, state.answer_tasks)
        self.assertTrue([a for a in answers if "Clean the sensor readings" in a])
        self.assertEqual(len([a for a in answers if "UNLISTED" in a]), 0)

    def test_n3_a_docs_folder_of_40000_files_answers_in_under_two_seconds_and_says_so(self):
        many = self.root / "docs"
        for number in range(40000):
            (many / ("n%05d.md" % number)).write_bytes(b"# x\n")
        begun = time.monotonic()
        groups = state.answer_docs(self.view())["folders"]
        took = time.monotonic() - begun
        docs = next(g for g in groups if g["dir"] == "docs")
        self.assertLess(took, 2.0)
        self.assertEqual(docs["problem"], state.TOO_MANY)
        self.assertGreater(docs["left_out"], 0)
        self.assertEqual([g["problem"] for g in groups if g["dir"] != "docs"], [None] * 4)

    def test_n3_the_scan_counts_every_folder_entry_across_the_groups(self):
        for number in range(30):
            self.write("docs/sub/%02d.md" % number, "# %d\n" % number)
        with mock.patch.object(state, "DOCS_SCAN", 15):
            groups = state.answer_docs(self.view())["folders"]
        self.assertEqual([g["problem"] for g in groups], [None, None, state.TOO_MANY, state.TOO_MANY,
                                                          state.TOO_MANY])
        self.assertEqual(len(groups[2]["files"]), 10)

    def test_a_listed_folder_reached_through_a_link_is_not_read(self):
        os.rename(str(self.root / "docs"), str(self.root / "notes"))
        os.symlink(str(self.root / "notes"), str(self.root / "docs"))
        groups = state.answer_docs(self.view())["folders"]
        self.assertEqual([(g["dir"], g["problem"]) for g in groups if g["dir"] == "docs"],
                         [("docs", state.NOT_ALLOWED)])



class ForeignAnswers(DemoCase):
    """An answer with no true mark, the person's or a relay, is sent `foreign`; whether a question is answered
    follows one rule, the fold's `acted_on`, in every answer that draws it."""

    def plant(self, ask_id, mac=None):
        line = {"v": 1, "at": support.PINNED, "session": None, "sid": None, "event": "answer", "id": ask_id,
                "by": "human", "text": "PLANTED words", "relayed": False, "mac": mac}
        with open(self.root / paths.LEDGER / "asks.jsonl", "a") as out:
            out.write(json.dumps(line) + "\n")

    def card_ask(self, ask_id):
        for card in state.answer_state(self.view())["sessions"]:
            for ask in card["asks"]:
                if ask["id"] == ask_id:
                    return card, ask
        raise AssertionError("no card holds %s" % ask_id)

    def test_every_answer_of_the_demo_is_not_foreign(self):
        found = [answer for ask in state.answer_asks(self.view())["asks"] for answer in ask["answers"]]
        self.assertGreater(len(found), 1)
        self.assertTrue(all(answer["foreign"] is False for answer in found))

    def test_a_planted_answer_is_foreign_and_the_persons_own_after_it_is_not(self):
        self.plant("A7")
        self.plant("A7", "ab" * 32)
        led = store.Ledger(self.root)
        self.addCleanup(led.close)
        from hitw import asks
        with led.lock():
            self.assertTrue(asks.answer_for_person(led, "A7", "Mine.").wrote)
        listed = {ask["id"]: ask for ask in state.answer_asks(self.view())["asks"]}
        self.assertEqual([a["foreign"] for a in listed["A7"]["answers"]], [True, True, False])
        self.assertEqual([a["foreign"] for a in state.answer_ask(self.view(), "A7")["ask"]["answers"]],
                         [True, True, False])

    def test_a_question_whose_only_answers_are_foreign_is_not_answered_on_its_card(self):
        self.plant("A7")
        card, ask = self.card_ask("A7")
        self.assertFalse(ask["answered"])
        self.assertTrue(card["needs_you"])

    def test_a_question_answered_only_by_another_sessions_relay_is_not_answered_on_its_card(self):
        line = {"v": 1, "at": support.PINNED, "session": "8b2d4f60", "sid": "8b2d4f60-1a3c-4d5e-8f70-9b1c2d3e4f50",
                "event": "answer", "id": "A7", "by": "session", "text": "relayed", "relayed": True, "mac": None}
        with open(self.root / paths.LEDGER / "asks.jsonl", "a") as out:
            out.write(json.dumps(line) + "\n")
        card, ask = self.card_ask("A7")
        self.assertEqual((ask["answered"], card["needs_you"]), (False, True))

    def test_the_askers_unmarked_relay_is_foreign_and_unanswered_in_every_answer_that_draws_it(self):
        from hitw import asks, fold
        asker = fold.load(self.root).asker_sid("A7")
        line = {"v": 1, "at": support.PINNED, "session": asker[:8], "sid": asker, "event": "answer", "id": "A7",
                "by": "session", "text": "relayed", "relayed": True, "mac": None}
        with open(self.root / paths.LEDGER / "asks.jsonl", "a") as out:
            out.write(json.dumps(line) + "\n")

        def drawn():
            view = self.view()
            task = fold.load(self.root).ask("A7")["task"]
            found = [[q for q in state.answer_asks(view)["asks"] if q["id"] == "A7"][0],
                     state.answer_ask(view, "A7")["ask"],
                     [q for q in state.answer_state(view)["needs_you"] if q["id"] == "A7"][0],
                     [q for q in state.answer_task(view, task)["task"]["asks"] if q["id"] == "A7"][0]]
            return [(q["answered"], [a["foreign"] for a in q["answers"]]) for q in found] + \
                [self.card_ask("A7")[1]["answered"]]
        self.assertEqual(drawn(), [(False, [True])] * 4 + [False])
        led = store.Ledger(self.root)
        self.addCleanup(led.close)
        with led.lock():
            self.assertTrue(asks.answer(led, asker, "A7", "relayed again").wrote)
        self.assertEqual(drawn(), [(True, [True, False])] * 4 + [True])

    def test_the_answer_the_dashboard_writes_here_marks_the_question_answered_on_its_card(self):
        from hitw import asks
        led = store.Ledger(self.root)
        self.addCleanup(led.close)
        with led.lock():
            asks.answer_for_person(led, "A7", "Drop them.")
        self.assertTrue(self.card_ask("A7")[1]["answered"])


UNTIL = "2026-03-13T15:30:00+00:00"


class PutOffOnTheDashboard(DemoCase):
    """A question the person put off leaves every place and count that says it needs them, until its time."""

    def defer(self, ask_id, hours=24, root=None):
        with store.Ledger(root or self.root) as ledger:
            self.assertTrue(asks.defer_for_person(ledger, ask_id, hours).wrote)

    def ids(self, answer, key):
        return [row["id"] for row in answer[key]]

    def card(self, answer, short):
        return next(card for card in answer["sessions"] + answer["more_sessions"] if card["short"] == short)

    def test_it_leaves_needs_you_notes_and_every_count_and_appears_in_deferred(self):
        before = state.answer_state(self.view())
        self.defer("A7")
        self.defer("A4")
        after = state.answer_state(self.view())
        self.assertEqual(self.ids(after, "needs_you"), ["A2", "A3", "A6"])
        self.assertEqual(self.ids(after, "notes"), ["A5"])
        self.assertEqual(self.ids(after, "deferred"), ["A7", "A4"])
        self.assertEqual([row["deferred_until"] for row in after["deferred"]], [UNTIL, UNTIL])
        self.assertEqual(list(after["deferred"][0]), list(before["needs_you"][0]) + ["deferred_until"])
        self.assertEqual({row["id"]: row["asks"] for row in after["in_flight"]}["T3"], 1)
        chips = {chip["id"]: chip["deferred_until"] for chip in self.card(after, "3f9a1c2e")["asks"]}
        self.assertEqual(chips, {"A3": None, "A7": UNTIL})
        self.assertTrue(self.card(after, "3f9a1c2e")["needs_you"])
        self.defer("A3")
        last = state.answer_state(self.view())
        self.assertFalse(self.card(last, "3f9a1c2e")["needs_you"])
        self.assertEqual(self.card(last, "3f9a1c2e")["state"], "waiting")
        self.assertEqual({row["id"]: row["asks"] for row in last["in_flight"]}["T3"], 0)

    def test_one_question_and_the_list_carry_the_time_and_null_when_not_put_off(self):
        self.defer("A7")
        self.assertEqual(state.answer_ask(self.view(), "A7")["ask"]["deferred_until"], UNTIL)
        self.assertIsNone(state.answer_ask(self.view(), "A3")["ask"]["deferred_until"])
        listed = {row["id"]: row["deferred_until"] for row in state.answer_asks(self.view())["asks"]}
        self.assertEqual({key for key, value in listed.items() if value}, {"A7"})
        self.assertIsNone(listed["A1"])

    def test_the_time_passing_brings_it_back_with_no_write_and_hours_0_at_once(self):
        self.defer("A7", 2)
        stored = (self.root / paths.LEDGER / "asks.jsonl").read_bytes()
        self.assertNotIn("A7", self.ids(state.answer_state(self.view()), "needs_you"))
        with mock.patch.dict(os.environ, {clock.PIN: "2026-03-12T17:30:00+00:00"}):
            back = state.answer_state(self.view())
        self.assertIn("A7", self.ids(back, "needs_you"))
        self.assertEqual(back["deferred"], [])
        self.assertEqual((self.root / paths.LEDGER / "asks.jsonl").read_bytes(), stored)
        self.defer("A3", 24)
        self.defer("A3", 0)
        self.assertIn("A3", self.ids(state.answer_state(self.view()), "needs_you"))

    def plant(self, row, root=None):
        with open((root or self.root) / paths.LEDGER / "asks.jsonl", "a") as out:
            out.write(json.dumps(row) + "\n")

    def test_no_mark_a_forged_mark_or_a_true_line_replayed_for_another_id_hides_nothing(self):
        self.defer("A7")
        true = json.loads((self.root / paths.LEDGER / "asks.jsonl").read_text().splitlines()[-1])
        self.plant(dict(true, id="A3"))
        self.plant(dict(true, id="A6", mac=None))
        self.plant(dict(true, id="A2", mac="0" * 64))
        self.plant(dict(true, id="A4", mac=store.make_mark(bytes(32), "asks.jsonl", dict(true, id="A4"))))
        after = state.answer_state(self.view())
        self.assertEqual(self.ids(after, "needs_you"), ["A2", "A3", "A6"])
        self.assertEqual(self.ids(after, "notes"), ["A4", "A5"])
        self.assertEqual(self.ids(after, "deferred"), ["A7"])

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_lines_a_pull_writes_over_the_records_hide_nothing(self):
        env = support.clean_env(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]

        def run(cwd, *args):
            done = subprocess.run(git + list(args), cwd=str(cwd), env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
        run(self.root, "init", "-q")
        run(self.root, "add", "tasks")
        run(self.root, "commit", "-qm", "base")
        upstream = self.tmp / "upstream"
        run(self.tmp, "clone", "-q", str(self.root), str(upstream))
        (upstream / paths.LEDGER).mkdir(exist_ok=True)
        records = (self.root / paths.LEDGER / "asks.jsonl").read_text()
        planted = []
        for ask_id, key in (("A7", bytes(32)), ("A3", None), ("A2", support.demo_key().encode())):
            row = {"v": 1, "at": support.PINNED, "session": None, "sid": None, "event": "defer", "id": ask_id,
                   "by": "human", "until": "2026-04-01T00:00:00+00:00", "mac": None}
            row["mac"] = store.make_mark(key, "asks.jsonl", row) if key else None
            planted.append(json.dumps(row))
        (upstream / paths.LEDGER / "asks.jsonl").write_text(records + "\n".join(planted) + "\n")
        run(upstream, "add", "-f", ".ledger/asks.jsonl")
        run(upstream, "commit", "-qm", "records")
        run(self.root, "pull", "-q", "--no-rebase", str(upstream), "main")
        self.assertIn("2026-04-01", (self.root / paths.LEDGER / "asks.jsonl").read_text())
        after = state.answer_state(self.view())
        self.assertEqual(self.ids(after, "needs_you"), ["A2", "A7", "A3", "A6"])
        self.assertEqual(after["deferred"], [])

    def test_nothing_a_session_is_told_or_reads_changes(self):
        other = write_demo(self.tmp / "other")
        for root in (self.root, other):
            with store.Ledger(root) as ledger:
                asks.answer_for_person(ledger, "A7", "Drop them.")
        self.defer("A7")
        self.defer("A3")
        sid = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
        said = {}
        for root in (self.root, other):
            out = []
            for event, name in (("SessionStart", "session_start.startup"), ("UserPromptSubmit", "user_prompt.pick_up"),
                                ("UserPromptSubmit", "user_prompt.plain")):
                done = support.run_hook(event, support.load_json("hook_inputs", name + ".json"), root)
                out.append(done.stdout + done.stderr)
            env = support.clean_env(CLAUDE_CODE_SESSION_ID=sid)
            for args in (["asks"], ["asks", "--all"], ["ask", "show", "A7"], ["ask", "show", "A3"], ["status"]):
                done = support.run_tool(args, root, env=env)
                out.append(done.stdout + done.stderr)
            said[root] = [text.replace(str(root), "ROOT") for text in out]
        self.assertIn("Drop them.", "".join(said[self.root]))
        self.assertEqual(said[self.root], said[other])


class ToldAndClosed(DemoCase):
    """Whether each answer reached its session, and how many questions are closed."""

    def answers(self, ask_id):
        return state.answer_ask(self.view(), ask_id)["ask"]["answers"]

    def test_an_answer_is_told_only_after_a_told_line_with_a_true_mark(self):
        with store.Ledger(self.root) as ledger:
            asks.answer_for_person(ledger, "A7", "Drop them.")
        self.assertEqual([a["told"] for a in self.answers("A7")], [False])
        mark = json.loads((self.root / paths.LEDGER / "asks.jsonl").read_text().splitlines()[-1])["mac"]
        line = {"v": 1, "at": support.PINNED, "session": "3f9a1c2e", "sid": "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b",
                "event": "told", "about": "answer", "ref": "A7", "answer": mark, "mac": None}
        with open(self.root / paths.LEDGER / "status.jsonl", "a") as out:
            out.write(json.dumps(line) + "\n")
        self.assertEqual([a["told"] for a in self.answers("A7")], [False])
        with store.Ledger(self.root) as ledger:
            sessions.told(ledger, line["sid"], "answer", "A7", mark)
        self.assertEqual([a["told"] for a in self.answers("A7")], [True])
        needs = next(row for row in state.answer_state(self.view())["needs_you"] if row["id"] == "A7")
        self.assertEqual([a["told"] for a in needs["answers"]], [True])

    def test_closed_counts_every_closed_question(self):
        before = state.answer_state(self.view())["closed"]
        self.assertEqual(before, sum(1 for ask in self.view().pic.asks() if not ask["open"]))
        with store.Ledger(self.root) as ledger:
            asks.close_for_person(ledger, "A3", "")
        self.assertEqual(state.answer_state(self.view())["closed"], before + 1)


class ChangedTimes(DemoCase):
    def test_each_listed_file_carries_its_time_of_change_on_disk_in_the_stored_form(self):
        target = self.write("docs/methods/wind.md", "# Wind\n")
        os.utime(str(target), (1773300000, 1773300000))
        rows = {row["path"]: row for group in state.answer_docs(self.view())["folders"] for row in group["files"]}
        self.assertEqual(rows["docs/methods/wind.md"]["changed"], "2026-03-12T07:20:00+00:00")
        self.assertGreater(len(rows), 20)
        self.assertTrue(all(clock.parse(row["changed"]) is not None for row in rows.values()))


class Search(DemoCase):
    """`/api/docsearch`: plain text in any case, in the listed files only, cut, and within its time."""

    def search(self, q, **kwargs):
        return state.answer_docsearch(self.view(), q, **kwargs)

    def paths(self, q):
        return [hit["path"] for hit in self.search(q)["hits"]]

    def test_a_hit_carries_its_path_name_line_and_text_and_no_hit_carries_nothing(self):
        self.write("docs/notes.md", "# Notes\n\nfirst line\nthe Drift rule holds here\n")
        found = self.search("drift rule")
        hit = next(hit for hit in found["hits"] if hit["path"] == "docs/notes.md")
        self.assertEqual((hit["kind"], hit["title"], hit["n"]), ("doc", "Notes", 1))
        self.assertEqual(hit["snips"], [{"line": 4, "text": "the Drift rule holds here", "h": "md-notes"}])
        self.assertEqual(self.search("zqxjwv"), {"v": 1, "q": "zqxjwv", "words": ["zqxjwv"], "hits": [], "files": 0,
                                                 "lines": 0, "more": False})

    def test_case_is_ignored_both_ways(self):
        self.write("docs/notes.md", "# Notes\n\nthe Drift rule holds here\n")
        self.assertIn("docs/notes.md", self.paths("DRIFT RULE"))
        self.assertIn("docs/notes.md", self.paths("drift RULE"))

    def test_a_long_line_is_cut_around_the_match(self):
        self.write("docs/notes.md", "# Notes\n\n" + "a" * 300 + " needle " + "b" * 300 + "\n")
        text = self.search("needle")["hits"][0]["snips"][0]["text"]
        self.assertTrue(text.startswith("…") and text.endswith("…"), text)
        self.assertIn("needle", text)
        self.assertLessEqual(len(text), state.SNIP + 2)

    def test_q_under_three_or_over_a_hundred_characters_is_a_bad_request(self):
        for q in ("ab", "  ab  ", "", None, "x" * 101):
            with self.assertRaises(state.Refusal) as caught:
                self.search(q)
            self.assertEqual(caught.exception.code, state.BAD_REQUEST, q)
        self.assertEqual(self.search("x" * 100)["hits"], [])

    def test_no_file_outside_the_listed_folders_through_a_link_in_a_dot_folder_or_over_the_limit_is_read(self):
        word = "farawaymarker"
        self.write("outside.md", word + "\n")
        away = self.tmp / "away.md"
        away.write_text(word + "\n", encoding="utf-8")
        os.symlink(str(away), str(self.root / "docs" / "far.md"))
        os.symlink(str(self.root / "outside.md"), str(self.root / "docs" / "near.md"))
        self.write("docs/.drafts/x.md", word + "\n")
        self.write("docs/big.md", word + "\n" + "x" * (state.files.MAX_BYTES + 10) + "\n")
        self.write("docs/template.md", word + "\n")
        self.assertEqual(self.search(word)["hits"], [])
        self.write("docs/inside.md", word + "\n")
        self.assertEqual(self.paths(word), ["docs/inside.md"])

    def test_markup_comes_back_as_its_own_plain_characters(self):
        self.write("docs/notes.md", "# Notes\n\n<script>alert('needle')</script> **needle** [x](javascript:y)\n")
        text = self.search("needle")["hits"][0]["snips"][0]["text"]
        self.assertEqual(text, "<script>alert('needle')</script> **needle** [x](javascript:y)")

    def test_a_patterns_characters_are_searched_as_themselves(self):
        self.write("docs/a.md", "# A\n\nthe axxb line\n")
        self.write("docs/b.md", "# B\n\nthe a.*b line (x [y\n")
        self.assertEqual(self.paths("a.*b"), ["docs/b.md"])
        self.assertEqual(self.paths("(x ["), ["docs/b.md"])
        self.assertEqual(self.paths("x [y"), ["docs/b.md"])
        source = inspect.getsource(state.answer_docsearch) + inspect.getsource(state._search_file)
        self.assertNotRegex(source, r"\bre\.|_MARKUP\.search\(q|compile\(")

    def test_twelve_files_and_three_lines_a_file_at_most_in_the_lists_order(self):
        for n in range(15):
            self.write("docs/n%02d.md" % n, "# N\n\n" + "needle\n" * 5)
        found = self.search("needle")
        listed = [row["path"] for group in state.answer_docs(self.view())["folders"] for row in group["files"]]
        self.assertEqual([hit["path"] for hit in found["hits"]], [p for p in listed if p.startswith("docs/n")][:12])
        self.assertTrue(all(len(hit["snips"]) == 3 and hit["n"] == 5 for hit in found["hits"]))
        self.assertEqual((found["files"], found["lines"], found["more"]), (15, 75, True))

    def test_it_stops_when_its_share_of_the_time_is_spent_and_says_more_may_exist(self):
        for n in range(6):
            self.write("docs/n%02d.md" % n, "# N\n\nneedle\n")
        ticks = iter(range(0, 1000))
        found = self.search("needle", timer=lambda: next(ticks))
        self.assertTrue(found["more"])
        self.assertLess(found["files"], 6)
        self.assertEqual(clock.now(), clock.parse(support.PINNED))
        whole = self.search("needle", timer=lambda: 0.0)
        self.assertEqual((whole["files"], whole["more"]), (6, False))

    def test_the_clock_binds_the_listing_too_so_no_file_is_read_once_the_time_is_spent(self):
        for n in range(30):
            self.write("docs/many/n%02d.md" % n, "# N\n\nneedle\n")
        calls = []

        def timer():
            calls.append(1)
            return 0.0 if len(calls) == 1 else state.SEARCH_SECONDS + 1

        with mock.patch.object(state.files, "load_checked", side_effect=AssertionError("a file was read")), \
                mock.patch.object(state, "_title_of", side_effect=AssertionError("a title was read")):
            found = self.search("needle", timer=timer)
        self.assertEqual((found["hits"], found["files"], found["lines"], found["more"]), ([], 0, 0, True))

    def test_the_listing_reads_no_title_and_a_hit_reads_only_its_own(self):
        for n in range(20):
            self.write("docs/many/n%02d.md" % n, "# Title %d\n\n%s\n" % (n, "needle" if n == 7 else "hay"))
        read = []
        real = state._title_of
        def title_of(p, rel, path):
            read.append(rel)
            return real(p, rel, path)

        with mock.patch.object(state, "_title_of", side_effect=title_of):
            found = self.search("needle", timer=lambda: 0.0)
        self.assertEqual([(hit["path"], hit["title"]) for hit in found["hits"]], [("docs/many/n07.md", "Title 7")])
        self.assertEqual(read, ["docs/many/n07.md"])

    def test_a_file_whose_every_line_matches_keeps_three_lines_and_counts_them_all(self):
        self.write("docs/every.md", "# Every\n\n## Part\n\n" + "needle line\n" * 5000)
        hit = next(hit for hit in self.search("needle", timer=lambda: 0.0)["hits"] if hit["path"] == "docs/every.md")
        self.assertEqual((hit["n"], len(hit["snips"])), (5000, 3))
        self.assertEqual([snip["line"] for snip in hit["snips"]], [5, 6, 7])
        self.assertEqual({snip["h"] for snip in hit["snips"]}, {"md-part"})

    def test_a_heading_after_the_third_match_is_still_counted_for_the_ids_before_it(self):
        self.write("docs/heads.md", "# Heads\n\n## Same\n\nneedle\n\n## Same\n\nneedle\n\n## Same\n\nneedle\n")
        hit = next(hit for hit in self.search("needle", timer=lambda: 0.0)["hits"] if hit["path"] == "docs/heads.md")
        self.assertEqual([snip["h"] for snip in hit["snips"]], ["md-same", "md-same-1", "md-same-2"])


class Titles(DemoCase):
    """A listed file's title: its leading `# ` heading, read from the head of the file only."""

    def label(self, rel):
        rows = {row["path"]: row for group in state.answer_docs(self.view())["folders"] for row in group["files"]}
        return rows[rel]["label"]

    def test_the_title_is_the_leading_heading_after_any_front_matter_and_blank_lines(self):
        self.write("docs/a.md", "---\nx: y\n---\n\n\n# The title\n\ntext\n")
        self.assertEqual(self.label("docs/a.md"), "The title")

    def test_a_file_that_opens_with_anything_else_is_named_by_its_file_name(self):
        self.write("docs/b.md", "Some text first\n\n# Later\n")
        self.write("docs/c.md", "## A section\n\n# Later\n")
        self.assertEqual((self.label("docs/b.md"), self.label("docs/c.md")), ("b.md", "c.md"))

    def test_only_the_head_of_a_large_file_is_read_for_its_title(self):
        self.write("docs/big.md", "# Big\n\n" + "x" * 900000 + "\n")
        seen = []
        real = state.paths.read_fd
        def read_fd(fd, limit):
            if os.fstat(fd).st_size > 800000:
                seen.append(limit)
            return real(fd, limit)

        with mock.patch.object(state.paths, "read_fd", side_effect=read_fd):
            self.assertEqual(self.label("docs/big.md"), "Big")
        self.assertEqual(seen, [state.TITLE_BYTES])

    def test_a_heading_cut_at_the_head_is_not_taken_half(self):
        self.write("docs/late.md", "\n" * (state.TITLE_BYTES - 3) + "# Too far down\n")
        self.assertEqual(self.label("docs/late.md"), "late.md")

    def test_a_file_over_the_limit_or_a_link_out_is_named_by_its_file_name(self):
        self.write("docs/huge.md", "# Huge\n" + "x" * (state.files.MAX_BYTES + 10) + "\n")
        self.assertEqual(self.label("docs/huge.md"), "huge.md")


class Kit(DemoCase):
    """`kit`: the installed version and its date beside the project's recorded version and the answer's clock."""

    def set_version(self, value):
        target = self.root / paths.LEDGER / paths.CONFIG
        settings = json.loads(target.read_text(encoding="utf-8"))
        settings["kit_version"] = value
        target.write_text(json.dumps(settings), encoding="utf-8")

    def kit(self, now=None):
        if now is None:
            return state.answer_state(self.view())["kit"]
        with mock.patch.dict(os.environ, {clock.PIN: now}):
            return state.answer_state(self.view())["kit"]

    def test_the_installed_version_is_neither_behind_ahead_nor_old_under_the_pinned_clock(self):
        self.set_version(__version__)
        self.assertEqual(self.kit(), {"version": __version__, "released": __released__, "project_version": __version__,
                                      "behind": False, "ahead": False, "old": False, "age_days": None, "sentences": [],
                                      "release_url": release.RELEASE % __version__, "releases_url": release.RELEASES})

    def test_an_older_and_a_newer_project_version(self):
        self.set_version("0.0.1")
        self.assertEqual((self.kit()["behind"], self.kit()["ahead"], self.kit()["project_version"]),
                         (True, False, "0.0.1"))
        self.set_version("99.0.0")
        self.assertEqual((self.kit()["behind"], self.kit()["ahead"]), (False, True))

    def test_the_age_comes_from_the_answers_clock(self):
        later = clock.iso(clock.parse(__released__ + "T12:00:00+00:00") + clock_days(181))
        found = self.kit(later)
        self.assertEqual((found["old"], found["age_days"]), (True, 181))

    def test_a_hostile_version_is_one_cleaned_line_and_compares_as_unknown(self):
        self.set_version("<img src=x onerror=alert(1)>\n" + "9" * 80)
        found = self.kit()
        self.assertEqual((found["behind"], found["ahead"]), (False, False))
        self.assertNotIn("\n", found["project_version"])
        self.assertLessEqual(len(found["project_version"]), release.VERSION_MAX)

    def test_no_recorded_version_is_null(self):
        self.set_version("")
        self.assertIsNone(self.kit()["project_version"])


def clock_days(days):
    from datetime import timedelta
    return timedelta(days=days)


class HeaderMark(DemoCase):
    """`project.mark`: the word the dashboard's header shows."""

    def set_mark(self, value):
        target = self.root / paths.LEDGER / paths.CONFIG
        settings = json.loads(target.read_text(encoding="utf-8"))
        settings.setdefault("dashboard", {})["mark"] = value
        target.write_text(json.dumps(settings), encoding="ascii")

    def test_without_a_mark_the_header_word_is_the_project_folders_name(self):
        self.assertEqual(state.answer_state(self.view())["project"]["mark"], "street-trees")
        for empty in ("", "   ", "\n\t", "​"):
            self.set_mark(empty)
            self.assertEqual(state.answer_state(self.view())["project"]["mark"], "street-trees", repr(empty))

    def test_a_folder_name_with_hidden_characters_is_cleaned_and_one_with_nothing_left_shows_the_kits_name(self):
        for folder, wanted in (("a\u200b  b" + "c" * 50, "a b" + "c" * 37), ("\u200b", brand.NAME)):
            root = self.tmp / folder
            shutil.copytree(self.root, root)
            self.assertEqual(state.answer_state(state.Project(root, KEY))["project"]["mark"], wanted, repr(folder))

    def test_the_header_word_is_the_cleaned_mark_of_1_to_40_characters(self):
        for given, wanted in (("Field notes", "Field notes"), ("  a\nb  c ", "ab c"), ("</script><b>" * 9, ("</script><b>" * 9)[:40]),
                              ("x\ud800\u0000y", "xy")):
            self.set_mark(given)
            mark = state.answer_state(self.view())["project"]["mark"]
            self.assertEqual(mark, wanted, repr(given))
            self.assertTrue(1 <= len(mark) <= 40)
            json.dumps(mark, ensure_ascii=False).encode("utf-8")

    def test_a_mark_that_is_not_a_string_shows_the_folders_name(self):
        self.set_mark(["Field notes"])
        self.assertEqual(state.answer_state(self.view())["project"]["mark"], "street-trees")


class Accent(DemoCase):
    """`project.accent`: the name of the dashboard's colour, always one of the list."""

    def set_accent(self, value):
        target = self.root / paths.LEDGER / paths.CONFIG
        settings = json.loads(target.read_text(encoding="utf-8"))
        settings.setdefault("dashboard", {})["accent"] = value
        target.write_text(json.dumps(settings), encoding="ascii")

    def test_the_project_answer_is_title_mark_accent_and_pieces_in_that_order(self):
        project = state.answer_state(self.view())["project"]
        self.assertEqual(list(project), ["title", "mark", "accent", "pieces"])
        self.assertEqual(project["accent"], config.DEFAULT_ACCENT)
        self.assertEqual(state.answer_project(self.view()), project)

    def test_a_name_on_the_list_is_answered_and_anything_else_is_carmine(self):
        for value, wanted in [(name, name) for name in config.ACCENTS] + [
                ("red", "carmine"), ("Teal", "carmine"), ('teal"><b>', "carmine"), (7, "carmine"), (None, "carmine")]:
            self.set_accent(value)
            self.assertEqual(state.answer_state(self.view())["project"]["accent"], wanted, repr(value))


if __name__ == "__main__":
    unittest.main()


class TaskTypesAndParents(DemoCase):
    """Each task row carries `type` and `parent`, null unless well formed, and the state the list in force."""

    def set_front(self, task_id, key, value):
        path = self.root / "tasks" / ("%s.md" % task_id)
        text = path.read_text(encoding="utf-8")
        lines = [("%s: %s" % (key, value)) if line.split(":")[0] == key else line for line in text.split("\n")]
        path.write_text("\n".join(lines), encoding="utf-8")

    def settings(self, **keys):
        target = self.root / paths.LEDGER / paths.CONFIG
        value = dict(json.loads(target.read_text(encoding="utf-8")), **keys)
        target.write_text(config.dumps(value), encoding="utf-8")

    def rows(self):
        return {row["id"]: row for row in state.answer_tasks(self.view())["tasks"]}

    def test_a_value_that_fails_its_pattern_is_null_and_a_well_formed_one_passes_listed_or_not(self):
        for task_id, typed, parent in (("T1", "Not A Word", "t3"), ("T2", "chore", "T77"), ("T3", "", ""),
                                       ("T4", "a" * 21, "T0")):
            self.set_front(task_id, "type", typed)
            self.set_front(task_id, "parent", parent)
        rows = self.rows()
        self.assertEqual([(rows[t]["type"], rows[t]["parent"]) for t in ("T1", "T2", "T3", "T4")],
                         [(None, None), ("chore", "T77"), (None, None), (None, None)])
        self.assertEqual(state.answer_task(self.view(), "T2")["task"]["type"], "chore")

    def test_a_task_with_neither_key_has_both_null(self):
        path = self.root / "tasks" / "T1.md"
        text = path.read_text(encoding="utf-8")
        path.write_text("\n".join(line for line in text.split("\n") if line.split(":")[0] not in ("type", "parent")),
                        encoding="utf-8")
        self.assertEqual((self.rows()["T1"]["type"], self.rows()["T1"]["parent"]), (None, None))

    def test_the_boards_strip_carries_both_on_every_row(self):
        flying = state.answer_state(self.view())["in_flight"]
        self.assertGreater(len(flying), 0)
        for row in flying:
            self.assertEqual(list(row)[:6], ["id", "title", "type", "priority", "parent", "hold"])

    def test_the_state_carries_the_list_in_force(self):
        self.assertEqual(state.answer_state(self.view())["task_types"], list(config.DEFAULT_TASK_TYPES))
        self.settings(task_types=[])
        self.assertEqual(state.answer_state(self.view())["task_types"], [])
        self.settings(task_types=["chore", "Bad"])
        self.assertEqual(state.answer_state(self.view())["task_types"], ["chore"])
        target = self.root / paths.LEDGER / paths.CONFIG
        value = json.loads(target.read_text(encoding="utf-8"))
        value.pop("task_types")
        target.write_text(config.dumps(value), encoding="utf-8")
        self.assertEqual(state.answer_state(self.view())["task_types"], list(config.DEFAULT_TASK_TYPES))


class NextTaskId(TaskTypesAndParents):
    """Both answers carry the id `task new` gives a task with no chosen id and no parent."""

    def ids(self):
        return state.answer_state(self.view())["next_task_id"], state.answer_tasks(self.view())["next_task_id"]

    def record_task(self, task_id):
        sid = "1d6a3b78-9e0f-4a2c-8b4d-6f3e1c7a9b20"
        with store.Ledger(self.root) as ledger:
            with ledger.lock():
                ledger.append("status.jsonl", "block", "1d6a3b78", sid,
                              {"state": "running", "task": task_id, "expect_by": None, "waiting_on": None,
                               "pointer": None, "ask": None, "background": 0})

    def test_it_steps_past_a_kept_range_where_the_highest_plus_one_would_land_inside_it(self):
        self.assertEqual(self.ids(), ("T9", "T9"))
        self.settings(ranges=[{"ids": "T9-T12", "for": "T5"}])
        self.assertEqual(self.ids(), ("T13", "T13"))

    def test_an_id_used_inside_a_range_does_not_move_it(self):
        self.settings(ranges=[{"ids": "T40-T49", "for": "T5"}])
        self.record_task("T44")
        self.assertEqual(self.ids(), ("T9", "T9"))

    def test_an_id_only_a_record_names_counts(self):
        self.record_task("T20")
        self.assertEqual(self.ids(), ("T21", "T21"))

    def test_it_is_the_id_the_tool_then_writes(self):
        self.settings(ranges=[{"ids": "T9-T10", "for": "T5"}, {"ids": "T11-T12", "for": "build"}])
        self.record_task("T7")
        shown = self.ids()[0]
        cfg = config.load(self.root)
        written = tasks.write_new(self.root, cfg, "A new task", used=cli.used_task_ids(self.root))
        self.assertEqual((shown, written.id), ("T13", "T13"))

    def test_none_is_left_after_the_highest_id_a_task_may_take(self):
        self.record_task("T999999")
        self.assertEqual(self.ids(), (None, None))


class FamilyProblems(TaskTypesAndParents):
    """Each task row carries the problems `task check` finds across tasks, so the page's problem mark shows them."""

    def problems(self, task_id):
        return self.rows()[task_id]["problems"]

    def test_a_type_not_listed_a_missing_parent_a_loop_and_an_id_in_anothers_range_are_on_the_row(self):
        self.set_front("T1", "type", "chore")
        self.set_front("T2", "parent", "T77")
        self.set_front("T3", "parent", "T4")
        self.set_front("T4", "parent", "T3")
        self.settings(ranges=[{"ids": "T5-T5", "for": "T1"}])
        self.assertIn("tasks/T1.md · " + tasks.BAD_TYPE, self.problems("T1"))
        self.assertIn("tasks/T2.md · " + tasks.NO_PARENT % "T77", self.problems("T2"))
        self.assertIn("tasks/T3.md · " + tasks.PARENT_LOOP % "T3 → T4 → T3", self.problems("T3"))
        self.assertIn("tasks/T4.md · " + tasks.PARENT_LOOP % "T4 → T3 → T4", self.problems("T4"))
        self.assertIn("tasks/T5.md · " + tasks.OUT_OF_RANGE % ("T5-T5", "T1", "T1"), self.problems("T5"))
        self.assertEqual(state.answer_task(self.view(), "T3")["task"]["problems"], self.problems("T3"))
        checked = tasks.check(self.root, config.load(self.root))
        for row in self.rows().values():
            self.assertEqual(sorted(row["problems"]), sorted(f.text() for f in checked.problems if f.path == row["path"]))

    def test_a_clean_demo_task_carries_no_problem(self):
        self.assertEqual(self.problems("T6"), [])
