"""Tasks: reading a task file, the next id, a new task, and the check that names every broken rule."""
import os
import time
import unittest
from unittest import mock

from hitw import brand, clock, config, files, frontmatter as fm, tasks
from tests.support import PINNED, ProjectCase

GOOD = """---
id: {id}
title: "A good task"
status: open
priority: p2
hold:
opened: 2026-03-02
retired:
---

# {id} · A good task

One line of lede.

## In plain words

What it is, in plain words.
Second line of the same paragraph.

Another paragraph.

## Goal

## Context

## Where

## Next step

Do the next thing.

## Log

- 2026-03-09 · first pass · 3f9a1c2e
"""


class TaskCase(ProjectCase):
    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = self.project()
        self.cfg = config.load(self.root)
        self.folder = self.root / "tasks"
        self.folder.mkdir()

    def put(self, name, text):
        (self.folder / name).write_text(text, encoding="utf-8")

    def messages(self, findings, path=None):
        return [f.message for f in findings if path is None or f.path == path]


class Reading(TaskCase):
    def test_a_task_gives_its_fields_lede_plain_words_sections_and_log(self):
        self.put("T3.md", GOOD.format(id="T3"))
        task = tasks.get(self.root, self.cfg, "T3")
        self.assertEqual((task.id, task.number, task.path), ("T3", 3, "tasks/T3.md"))
        self.assertEqual((task.title, task.status, task.priority, task.hold, task.opened, task.retired),
                         ("A good task", "open", "p2", "", "2026-03-02", ""))
        self.assertEqual((task.lede, task.lede_lines), ("One line of lede.", 1))
        self.assertEqual(task.plain, "What it is, in plain words. Second line of the same paragraph.")
        self.assertEqual(task.sections, list(tasks.SECTIONS))
        self.assertEqual([(e.date, e.session) for e in task.log], [("2026-03-09", "3f9a1c2e")])
        self.assertEqual(task.problems, [])
        self.assertEqual(task.notes, [])

    def test_a_log_entry_wrapped_onto_an_indented_line_is_one_entry(self):
        text = GOOD.format(id="T1").replace(
            "- 2026-03-09 · first pass · 3f9a1c2e",
            "- 2026-03-09 · a long entry that wraps\n  onto a second line · 3f9a1c2e\n"
            "- **2026-03-10** · bold date · 8b2d4f60a1b2\n"
            "```\n- 2026-03-11 · inside a fence · 1d6a3b78\n```")
        self.put("T1.md", text)
        task = tasks.get(self.root, self.cfg, "T1")
        self.assertEqual([(e.date, e.session) for e in task.log],
                         [("2026-03-09", "3f9a1c2e"), ("2026-03-10", "8b2d4f60a1b2")])
        self.assertTrue(task.log[0].text.endswith("onto a second line · 3f9a1c2e"))

    def test_a_file_with_no_front_matter_is_still_listed_with_its_fields_unknown(self):
        self.put("T2.md", "# Just a heading\n\nA lede.\n")
        (task,) = tasks.list_tasks(self.root, self.cfg).items
        self.assertEqual((task.id, task.title, task.status, task.priority), ("T2", "", "", ""))
        self.assertIn(fm.NO_FRONT_MATTER, self.messages(task.problems))

    def test_a_readme_and_a_template_are_never_a_task(self):
        self.put("README.md", "# Tasks\n")
        self.put("TEMPLATE.md", GOOD.format(id="T77"))
        self.put("T1.md", GOOD.format(id="T1"))
        self.assertEqual([t.id for t in tasks.list_tasks(self.root, self.cfg).items], ["T1"])

    def test_tasks_are_listed_by_number_not_by_name(self):
        for task_id in ("T10", "T2", "T1"):
            self.put("%s.md" % task_id, GOOD.format(id=task_id))
        self.assertEqual([t.id for t in tasks.list_tasks(self.root, self.cfg).items], ["T1", "T2", "T10"])

    def test_one_task_is_matched_exactly_on_its_number(self):
        self.put("T12.md", GOOD.format(id="T12"))
        self.assertIsNone(tasks.get(self.root, self.cfg, "T1"))
        self.assertEqual(tasks.get(self.root, self.cfg, "T12").id, "T12")
        self.assertIsNone(tasks.get(self.root, self.cfg, "T012"))

    def test_without_plain_words_the_lede_is_still_there(self):
        self.put("T1.md", GOOD.format(id="T1").replace(
            "What it is, in plain words.\nSecond line of the same paragraph.\n\nAnother paragraph.\n", ""))
        task = tasks.get(self.root, self.cfg, "T1")
        self.assertIsNone(task.plain)
        self.assertEqual(task.lede, "One line of lede.")
        self.assertIn(tasks.NO_PLAIN, self.messages(task.notes))


class Check(TaskCase):
    def test_each_broken_rule_is_named_with_the_file_path(self):
        self.put("T1.md", GOOD.format(id="T1").replace("priority: p2", "priority: p0"))
        self.put("T2.md", GOOD.format(id="T2").replace("status: open", "status: done"))
        self.put("T3.md", GOOD.format(id="T3").replace("One line of lede.\n", ""))
        self.put("T4.md", GOOD.format(id="T4").replace("One line of lede.", "one\ntwo\nthree\nfour\nfive"))
        self.put("T5.md", GOOD.format(id="T5").replace("## Goal\n", "").replace("## Where\n", ""))
        self.put("T6.md", GOOD.format(id="T6").replace("status: open", "status: retired"))
        self.put("T7.md", GOOD.format(id="T7").replace("retired:\n", "retired: 2026-03-11\n"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual(self.messages(report.problems, "tasks/T1.md"), [tasks.BAD_PRIORITY])
        self.assertEqual(self.messages(report.problems, "tasks/T2.md"), [tasks.BAD_STATUS])
        self.assertEqual(self.messages(report.problems, "tasks/T3.md"), [tasks.NO_LEDE])
        self.assertEqual(self.messages(report.problems, "tasks/T4.md"), [tasks.LONG_LEDE])
        self.assertEqual(self.messages(report.problems, "tasks/T5.md"),
                         [tasks.SECTION_NOT_FOUND % "Goal", tasks.SECTION_NOT_FOUND % "Where"])
        self.assertEqual(self.messages(report.problems, "tasks/T6.md"), [tasks.NO_RETIRED])
        self.assertEqual(self.messages(report.problems, "tasks/T7.md"), [tasks.OPEN_RETIRED])
        five = [f for f in report.problems if f.message == tasks.LONG_LEDE][0]
        self.assertEqual(five.line, 17)

    def test_a_required_section_that_is_missing_is_not_found_never_zero_entries(self):
        self.put("T1.md", GOOD.format(id="T1").split("## Log")[0])
        task = tasks.get(self.root, self.cfg, "T1")
        self.assertEqual(task.log, [])
        self.assertIn(tasks.SECTION_NOT_FOUND % "Log", self.messages(task.problems))

    def test_an_empty_log_is_not_a_problem(self):
        self.put("T1.md", GOOD.format(id="T1").replace("- 2026-03-09 · first pass · 3f9a1c2e\n", ""))
        self.assertTrue(tasks.check(self.root, self.cfg).clean)

    def test_an_unquoted_title_with_a_colon_is_named(self):
        self.put("T1.md", GOOD.format(id="T1").replace('title: "A good task"', "title: Fit: the effect"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual([(f.path, f.line, f.message) for f in report.problems],
                         [("tasks/T1.md", 3, fm.UNSAFE_BARE)])
        self.assertEqual(tasks.get(self.root, self.cfg, "T1").title, "Fit: the effect")

    def test_a_section_heading_inside_fenced_code_counts_for_nothing(self):
        self.put("T1.md", GOOD.format(id="T1").replace("## Goal\n", "```\n## Goal\n```\n"))
        self.assertIn(tasks.SECTION_NOT_FOUND % "Goal", self.messages(tasks.check(self.root, self.cfg).problems))

    def test_two_files_claiming_one_id_are_both_named_with_a_free_id(self):
        self.put("T2.md", GOOD.format(id="T2"))
        self.put("T3.md", GOOD.format(id="T3").replace("id: T3", "id: T2"))
        report = tasks.check(self.root, self.cfg)
        shared = [(f.path, f.message) for f in report.problems if f.message.startswith("another file")]
        self.assertEqual(shared, [("tasks/T2.md", tasks.SHARED_ID % "T4"), ("tasks/T3.md", tasks.SHARED_ID % "T4")])
        self.assertIn(tasks.ID_DIFFERS, self.messages(report.problems, "tasks/T3.md"))

    def test_an_undated_log_entry_is_a_problem_and_one_without_a_session_a_note(self):
        self.put("T1.md", GOOD.format(id="T1").replace(
            "- 2026-03-09 · first pass · 3f9a1c2e", "- first pass · 3f9a1c2e\n- 2026-03-10 · no id here"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual(self.messages(report.problems), [tasks.UNDATED_ENTRY])
        self.assertEqual(self.messages(report.notes), [tasks.NO_SESSION])

    def test_a_mention_far_past_the_highest_id_is_named_and_moves_nothing(self):
        self.put("T1.md", GOOD.format(id="T1").replace("Do the next thing.", "e.g. T900, or T1 itself."))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual([(f.message, f.line) for f in report.notes], [(tasks.NEVER_USED % "T900", 30)])
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T2")

    def test_the_own_path_in_a_task_is_not_a_reference(self):
        self.put("T12.md", GOOD.format(id="T12").replace("Do the next thing.", "Edit tasks/T12.md and T12.md."))
        task = tasks.get(self.root, self.cfg, "T12")
        self.assertEqual([ref.line for ref in task.refs], [11])
        self.assertEqual(tasks.check(self.root, self.cfg).notes, [])

    def test_an_id_in_the_records_with_no_file_is_reported(self):
        self.put("T1.md", GOOD.format(id="T1"))
        report = tasks.check(self.root, self.cfg, used=["T1", "T2", "not-an-id"])
        self.assertEqual([(f.path, f.message) for f in report.problems], [("tasks", tasks.GONE % "T2")])

    def test_ok_lines_say_what_was_measured_and_an_empty_folder_says_zero(self):
        report = tasks.check(self.root, self.cfg)
        self.assertTrue(report.clean)
        self.assertEqual(report.ok[0], tasks.OK_TASKS % ("tasks", 0))
        self.put("T1.md", GOOD.format(id="T1"))
        self.put("T2.md", GOOD.format(id="T2"))
        self.assertEqual(tasks.check(self.root, self.cfg).ok[0], tasks.OK_TASKS % ("tasks", 2))

    def test_a_stray_file_name_is_a_note(self):
        self.put("t5.md", GOOD.format(id="T5"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual([(f.path, f.message) for f in report.notes], [("tasks/t5.md", files.STRAY_NAME)])


class NoFolder(ProjectCase):
    def test_an_unset_folder_reads_nothing_and_the_check_says_skipped(self):
        settings = config.default("0.0.0")
        settings["dirs"]["tasks"] = "/etc"
        root = self.project(settings=settings)
        cfg = config.load(root)
        listing = tasks.list_tasks(root, cfg)
        self.assertEqual((listing.items, listing.reason), ([], files.NO_FOLDER))
        report = tasks.check(root, cfg)
        self.assertEqual((report.ok, report.skipped), ([], [tasks.SKIPPED % files.NO_FOLDER]))
        self.assertIsNone(tasks.get(root, cfg, "T1"))
        self.assertEqual(tasks.write_new(root, cfg, "x").reason, files.NO_FOLDER)

    def test_a_missing_folder_is_reported_and_made_by_the_first_new_task(self):
        root = self.project()
        cfg = config.load(root)
        self.assertEqual(tasks.check(root, cfg).skipped, [tasks.SKIPPED % files.MISSING_FOLDER])
        with mock.patch.dict(os.environ, {clock.PIN: PINNED}):
            written = tasks.write_new(root, cfg, "First")
        self.assertEqual((written.id, written.path), ("T1", "tasks/T1.md"))

    def test_a_task_file_that_links_out_of_the_project_is_not_read(self):
        root = self.project()
        cfg = config.load(root)
        (root / "tasks").mkdir()
        outside = self.tmp / "T1.md"
        outside.write_text(GOOD.format(id="T1"), encoding="utf-8")
        (root / "tasks" / "T1.md").symlink_to(outside)
        (task,) = tasks.list_tasks(root, cfg).items
        self.assertFalse(task.read)
        self.assertEqual([f.message for f in task.problems], [files.OUTSIDE])


class NewTasks(TaskCase):
    def test_the_next_id_counts_files_records_and_never_prose(self):
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T1")
        self.put("T1.md", GOOD.format(id="T1").replace("Do the next thing.", "see T40"))
        self.put("T7.md", GOOD.format(id="T7").replace("status: open", "status: retired")
                 .replace("retired:\n", "retired: 2026-03-11\n"))
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T8")
        self.assertEqual(tasks.next_id(self.root, self.cfg, used=["T3", "T11", "A90", "x"]), "T12")

    def test_a_new_task_passes_the_check_as_written(self):
        text = tasks.new_text("T1", 'Fit: the `effect` "here" \\ #1', priority="p1")
        self.put("T1.md", text)
        report = tasks.check(self.root, self.cfg)
        self.assertEqual(report.problems, [])
        task = tasks.get(self.root, self.cfg, "T1")
        self.assertEqual((task.title, task.priority, task.opened), ('Fit: the `effect` "here" \\ #1', "p1", "2026-03-12"))
        self.assertEqual(sorted(self.messages(report.notes)),
                         sorted([tasks.PLACEHOLDER_LEDE, tasks.NO_PLAIN, tasks.NO_NEXT]))

    def test_a_new_task_with_its_values_is_clean_with_no_notes(self):
        self.put("T1.md", tasks.new_text("T1", "Title", lede="Lede.", plain="Plain.",
                                          sections={"Next step": "Go.", "Log": "- 2026-03-12 · opened · 3f9a1c2e"}))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual((report.problems, report.notes), ([], []))
        self.assertEqual(tasks.get(self.root, self.cfg, "T1").plain, "Plain.")

    def test_a_bad_argument_to_a_new_task_raises(self):
        for kwargs in ({"priority": "p0"}, {"status": "done"}, {"hold": "two words"}, {"status": "retired"},
                       {"retired": "2026-03-11"}, {"opened": "March"}):
            with self.assertRaises(ValueError, msg=kwargs):
                tasks.new_text("T1", "Title", **kwargs)
        with self.assertRaises(ValueError):
            tasks.new_text("T0", "Title")
        with self.assertRaises(ValueError):
            tasks.new_text("T1", "  ")

    def test_writing_new_tasks_takes_the_next_id_and_never_replaces_a_file(self):
        first = tasks.write_new(self.root, self.cfg, "One", used=["T4"])
        second = tasks.write_new(self.root, self.cfg, "Two")
        self.assertEqual((first.id, second.id), ("T5", "T6"))
        (self.folder / "T8.md").symlink_to(self.tmp / "nowhere.md")
        self.put("T7.md", "taken by hand, no front matter\n")
        with mock.patch.object(tasks, "_taken", side_effect=lambda listing, used: {5, 6}):
            third = tasks.write_new(self.root, self.cfg, "Three")
        self.assertEqual(third.id, "T9")
        self.assertEqual((self.folder / "T7.md").read_text(encoding="utf-8"), "taken by hand, no front matter\n")
        self.assertFalse((self.tmp / "nowhere.md").exists())


class TopOfRange(TaskCase):
    def listed(self):
        return sorted(path.name for path in self.folder.iterdir())

    def test_a_file_holding_the_last_id_leaves_no_next_id_and_no_new_file(self):
        self.put("T999999.md", GOOD.format(id="T999999"))
        self.assertIsNone(tasks.next_id(self.root, self.cfg))
        written = tasks.write_new(self.root, self.cfg, "One more")
        self.assertEqual((written.id, written.path, written.reason), ("", "", tasks.NO_ID_LEFT))
        self.assertEqual(self.listed(), ["T999999.md"])

    def test_the_check_names_the_file_that_holds_the_last_id(self):
        self.put("T1.md", GOOD.format(id="T1"))
        self.put("T999999.md", GOOD.format(id="T999999"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual([(f.path, f.message) for f in report.problems], [("tasks/T999999.md", tasks.TOP_ID)])
        self.assertEqual(report.ok, [tasks.OK_TASKS % ("tasks", 2)])

    def test_the_last_id_in_the_records_leaves_no_next_id_and_the_check_names_the_records(self):
        self.put("T1.md", GOOD.format(id="T1"))
        self.assertIsNone(tasks.next_id(self.root, self.cfg, used=["T999999"]))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", used=["T999999"]).reason, tasks.NO_ID_LEFT)
        self.assertEqual(self.listed(), ["T1.md"])
        report = tasks.check(self.root, self.cfg, used=["T999999"])
        self.assertIn(("tasks", tasks.TOP_ID_RECORDS), [(f.path, f.message) for f in report.problems])

    def test_an_id_outside_the_range_never_moves_the_counter(self):
        self.put("T2.md", GOOD.format(id="T2"))
        self.put("T1000000.md", GOOD.format(id="T1000000"))
        self.assertEqual(tasks.next_id(self.root, self.cfg, used=["T1000000", "T9999999"]), "T3")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", used=["T1000000"]).id, "T3")

    def test_the_last_id_itself_is_still_given_out_once(self):
        self.put("T999998.md", GOOD.format(id="T999998"))
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T999999")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "Last").id, "T999999")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "After").reason, tasks.NO_ID_LEFT)

    def test_a_taken_name_at_the_top_stops_the_search_without_a_bad_id(self):
        (self.folder / "T999999.md").symlink_to(self.tmp / "nowhere.md")
        with mock.patch.object(tasks, "_taken", side_effect=lambda listing, used: {999998}):
            written = tasks.write_new(self.root, self.cfg, "x")
        self.assertEqual(written.reason, tasks.NO_ID_LEFT)
        self.assertFalse((self.tmp / "nowhere.md").exists())


def with_keys(text, **keys):
    """A task's text with `key: value` lines added after its priority."""
    lines = "".join("%s: %s\n" % (key, value) for key, value in keys.items())
    return text.replace("priority: p2\n", "priority: p2\n" + lines, 1)


class FamilyCase(TaskCase):
    def settings(self, **keys):
        """Write config.json with these keys added, and read it again."""
        value = dict(config.default("0.0.0"), **keys)
        (self.root / ".ledger" / "config.json").write_text(config.dumps(value), encoding="utf-8")
        self.cfg = config.load(self.root)

    def task(self, task_id, **keys):
        self.put("%s.md" % task_id, with_keys(GOOD.format(id=task_id), **keys))

    def found(self, report):
        return sorted((f.path, f.message) for f in report.problems)


class TypesAndParents(FamilyCase):
    def test_the_front_matter_keys_are_in_the_templates_order_and_a_new_task_writes_them(self):
        self.assertEqual(tasks.KEYS, ("id", "title", "type", "status", "priority", "parent", "hold", "opened",
                                      "retired"))
        self.put("T1.md", GOOD.format(id="T1"))
        self.put("T2.md", tasks.new_text("T2", "Two", type="measure", parent="T1"))
        heads = [line.split(":")[0] for line in (self.folder / "T2.md").read_text().split("---")[1].strip().split("\n")]
        self.assertEqual(tuple(heads), tasks.KEYS)
        found = tasks.get(self.root, self.cfg, "T2")
        self.assertEqual((found.type, found.parent), ("measure", "T1"))
        self.assertEqual(tasks.check(self.root, self.cfg).problems, [])

    def test_a_task_with_neither_key_is_as_valid_as_before(self):
        self.put("T1.md", GOOD.format(id="T1"))
        report = tasks.check(self.root, self.cfg)
        self.assertEqual((report.problems, report.notes), ([], []))
        self.assertEqual((tasks.get(self.root, self.cfg, "T1").type, tasks.get(self.root, self.cfg, "T1").parent),
                         ("", ""))

    def test_a_type_outside_the_projects_list_is_named(self):
        self.task("T1", type="build")
        self.task("T2", type="chore")
        self.task("T3", type="Not A Word")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [("tasks/T2.md", tasks.BAD_TYPE), ("tasks/T3.md", tasks.BAD_TYPE)])
        self.settings(task_types=["chore"])
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [("tasks/T1.md", tasks.BAD_TYPE), ("tasks/T3.md", tasks.BAD_TYPE)])

    def test_with_an_empty_list_of_types_any_type_is_named_and_an_empty_one_is_not(self):
        self.settings(task_types=[])
        self.task("T1", type="build")
        self.task("T2", type="")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)), [("tasks/T1.md", tasks.BAD_TYPE)])

    def test_a_parent_that_is_no_task_is_its_own_or_is_not_an_id_is_named(self):
        self.task("T1")
        self.task("T2", parent="T1")
        self.task("T3", parent="T77")
        self.task("T4", parent="T4")
        self.task("T5", parent="t1")
        self.task("T6", parent="T0")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [("tasks/T3.md", tasks.NO_PARENT % "T77"), ("tasks/T4.md", tasks.OWN_PARENT),
                          ("tasks/T5.md", tasks.BAD_PARENT), ("tasks/T6.md", tasks.BAD_PARENT)])

    def test_a_loop_of_parents_is_named_on_each_task_in_it_and_not_on_one_that_leads_into_it(self):
        self.task("T1", parent="T2")
        self.task("T2", parent="T3")
        self.task("T3", parent="T1")
        self.task("T4", parent="T1")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [("tasks/T1.md", tasks.PARENT_LOOP % "T1 → T2 → T3 → T1"),
                          ("tasks/T2.md", tasks.PARENT_LOOP % "T2 → T3 → T1 → T2"),
                          ("tasks/T3.md", tasks.PARENT_LOOP % "T3 → T1 → T2 → T3")])

    def test_a_chain_of_5000_parents_is_checked_in_under_a_second(self):
        listing = files.Listing(folder="tasks")
        listing.items = [tasks.Task(id="T%d" % n, number=n, path="tasks/T%d.md" % n, parent="T%d" % (n + 1))
                         for n in range(1, 5001)]
        started = time.monotonic()
        self.assertEqual(tasks._loops(listing), {})
        self.assertLess(time.monotonic() - started, 1.0)

    def test_a_loop_of_5000_parents_is_found_in_under_a_second_and_each_is_shown_short(self):
        listing = files.Listing(folder="tasks")
        listing.items = [tasks.Task(id="T%d" % n, number=n, path="tasks/T%d.md" % n, parent="T%d" % (n % 5000 + 1))
                         for n in range(1, 5001)]
        listing.items.append(tasks.Task(id="T5001", number=5001, path="tasks/T5001.md", parent="T1"))
        started = time.monotonic()
        loops = tasks._loops(listing)
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(len(loops), 5000)
        self.assertNotIn("T5001", loops)
        self.assertEqual(loops["T4999"], ["T4999", "T5000"] + ["T%d" % n for n in range(1, 9)] + [tasks.LOOP_MORE, "T4999"])

    def test_a_bad_type_or_parent_is_refused_by_the_new_files_text(self):
        for keys in ({"type": "Big"}, {"type": "a" * 21}, {"parent": "t1"}, {"parent": "T0"}, {"parent": "T1"}):
            with self.assertRaises(ValueError, msg=keys):
                tasks.new_text("T1", "Title", **keys)


class NewWithFamily(FamilyCase):
    def test_a_type_not_in_the_list_or_a_parent_with_no_file_writes_nothing(self):
        self.task("T1")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", type="chore").reason,
                         tasks.NEW_BAD_TYPE % ", ".join(config.DEFAULT_TASK_TYPES))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", parent="T12").reason, tasks.NEW_NO_PARENT % "T12")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", parent="t1").reason, tasks.NEW_BAD_PARENT)
        self.settings(task_types=[])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", type="build").reason,
                         tasks.NEW_BAD_TYPE % tasks.NO_TYPES)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["T1.md"])

    def test_a_type_and_a_parent_are_written(self):
        self.task("T1")
        written = tasks.write_new(self.root, self.cfg, "Two", type="write", parent="T1")
        self.assertEqual(written.id, "T2")
        found = tasks.get(self.root, self.cfg, "T2")
        self.assertEqual((found.type, found.parent), ("write", "T1"))

    def test_a_chosen_id_fills_a_gap_below_the_next_free_id_and_never_moves_the_counter(self):
        self.task("T1")
        self.task("T5")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T3").id, "T3")
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T6")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T6").id, "T6")

    def test_a_chosen_id_the_records_name_is_refused_though_its_file_was_moved_away(self):
        for n in range(1, 9):
            self.task("T%d" % n)
        os.rename(str(self.folder / "T6.md"), str(self.tmp / "T6.md"))
        written = tasks.write_new(self.root, self.cfg, "reuse six", used=["T6"], task_id="T6")
        self.assertEqual(written.reason, tasks.NEW_ID_RECORDED % "T6")
        self.assertFalse((self.folder / "T6.md").exists())
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", used=["T6", "T20"], task_id="T20").reason,
                         tasks.NEW_ID_RECORDED % "T20")

    def test_a_chosen_id_past_the_next_free_id_is_refused_and_names_what_to_do(self):
        for n in range(1, 17):
            self.task("T%d" % n)
        for chosen in ("T999999", "T500", "T18"):
            written = tasks.write_new(self.root, self.cfg, "typo", task_id=chosen)
            self.assertEqual(written.reason, tasks.NEW_ID_PAST % (chosen, "T17", "T17", brand.HANDLE), chosen)
        self.assertIn("task reserve", tasks.NEW_ID_PAST)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir() if p.name not in
                                ["T%d.md" % n for n in range(1, 17)]), [])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "next").id, "T17")

    def test_a_chosen_id_past_the_counter_is_taken_inside_a_kept_range(self):
        self.task("T1")
        self.settings(ranges=[{"ids": "T500-T509", "for": "spare"}])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T500").id, "T500")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T510").reason,
                         tasks.NEW_ID_PAST % ("T510", "T2", "T2", brand.HANDLE))
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T2")

    def test_a_chosen_id_a_file_has_is_refused_naming_the_file(self):
        self.task("T1")
        self.put("T9.md", GOOD.format(id="T3"))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T1").reason,
                         tasks.NEW_ID_TAKEN % ("T1", "tasks/T1.md"))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T3").reason,
                         tasks.NEW_ID_TAKEN % ("T3", "tasks/T9.md"))

    def test_a_chosen_id_that_is_no_task_id_is_refused(self):
        for bad in ("T0", "T1000000", "t12", "12", "T01"):
            self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id=bad).reason, tasks.NEW_BAD_ID, bad)
        self.assertEqual(list(self.folder.iterdir()), [])


class Ranges(FamilyCase):
    def test_the_next_id_skips_every_range(self):
        for n in range(1, 9):
            self.task("T%d" % n)
        self.settings(ranges=[{"ids": "T9-T12", "for": "T1"}, {"ids": "T13-T20", "for": "starter"}])
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T21")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x").id, "T21")

    def test_a_range_beside_a_task_inside_it_held_by_nobody(self):
        for n in range(1, 9):
            self.task("T%d" % n)
        self.task("T10")
        self.settings(ranges=[{"ids": "T9-T12", "for": "T4"}])
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T13")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [("tasks/T10.md", tasks.OUT_OF_RANGE % ("T9-T12", "T4", "T4"))])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", parent="T4").id, "T11")
        self.assertEqual(tasks.reserve(self.root, self.cfg, "T9-T12", "T5"),
                         (None, tasks.RANGE_OVERLAPS % ("T9-T12", "T4")))
        self.settings()
        self.assertEqual(tasks.reserve(self.root, self.cfg, "T9-T12", "T4"),
                         (None, tasks.RANGE_USED % ("T10", "T4")))
        self.assertEqual(tasks.reserve(self.root, self.cfg, "T9-T12", "spare"), (None, tasks.RANGE_USED_WORD % "T10"))

    def test_a_block_held_by_a_word_takes_any_task(self):
        self.task("T1")
        self.task("T5")
        self.settings(ranges=[{"ids": "T5-T9", "for": "starter"}])
        self.assertEqual(tasks.check(self.root, self.cfg).problems, [])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T6").id, "T6")
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T2")

    def test_a_child_takes_the_next_free_id_inside_its_parents_range(self):
        self.task("T12")
        self.settings(ranges=[{"ids": "T40-T42", "for": "T12"}])
        ids = [tasks.write_new(self.root, self.cfg, "c", parent="T12").id for _ in range(3)]
        self.assertEqual(ids, ["T40", "T41", "T42"])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "other").id, "T13")
        full = tasks.write_new(self.root, self.cfg, "c", parent="T12")
        self.assertEqual((full.id, full.note), ("T14", tasks.RANGE_FULL % ("T40-T42", "T12")))
        self.assertEqual(tasks.check(self.root, self.cfg).problems, [])

    def test_when_every_range_a_parent_holds_is_full_the_note_names_each_of_them(self):
        self.task("T12")
        self.settings(ranges=[{"ids": "T40-T40", "for": "T12"}, {"ids": "T50-T51", "for": "T12"}])
        ids = [tasks.write_new(self.root, self.cfg, "c", parent="T12").id for _ in range(3)]
        self.assertEqual(ids, ["T40", "T50", "T51"])
        full = tasks.write_new(self.root, self.cfg, "c", parent="T12")
        self.assertEqual((full.id, full.note), ("T13", tasks.RANGES_FULL % ("T40-T40, T50-T51", "T12")))

    def test_a_range_with_a_key_beyond_its_two_still_keeps_its_ids_and_the_check_names_the_key(self):
        self.task("T1")
        self.settings(ranges=[{"ids": "T2-T9", "for": "spare", "note": "from a later kit"}])
        self.assertEqual(tasks.next_id(self.root, self.cfg), "T10")
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [(".ledger/config.json", tasks.CONFIG_IGNORED % ("ranges[0].note", config.UNKNOWN_KEY))])
        self.assertEqual(tasks.reserve(self.root, self.cfg, "T5-T6", "T1"), (None, tasks.RANGE_OVERLAPS % ("T2-T9",
                                                                                                          "spare")))

    def test_a_chosen_id_inside_a_range_needs_the_holder_as_parent(self):
        self.task("T12")
        self.task("T3")
        self.settings(ranges=[{"ids": "T40-T49", "for": "T12"}])
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T45").reason,
                         tasks.NEW_ID_KEPT % ("T45", "T40-T49", "T12", "T12"))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T45", parent="T3").reason,
                         tasks.NEW_ID_KEPT % ("T45", "T40-T49", "T12", "T12"))
        self.assertEqual(tasks.write_new(self.root, self.cfg, "x", task_id="T45", parent="T12").id, "T45")
        self.assertEqual(tasks.write_new(self.root, self.cfg, "c", parent="T12").id, "T46")

    def test_overlapping_ranges_are_named_on_the_settings_file(self):
        self.settings(ranges=[{"ids": "T40-T49", "for": "T12"}, {"ids": "T49-T50", "for": "spare"},
                              {"ids": "T60-T61", "for": "spare"}])
        self.put("T12.md", GOOD.format(id="T12"))
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [(".ledger/config.json", tasks.RANGES_OVERLAP % ("T40-T49", "T49-T50"))])

    def test_a_bad_type_list_or_range_in_the_settings_is_named_by_the_check(self):
        self.settings(task_types=["ok", "Bad"], ranges=[{"ids": "T0-T9", "for": "T1"}], gates=7)
        self.put("T1.md", GOOD.format(id="T1"))
        self.assertEqual(self.found(tasks.check(self.root, self.cfg)),
                         [(".ledger/config.json", tasks.CONFIG_IGNORED % ("ranges[0]", config.RANGE_NOT_IDS)),
                          (".ledger/config.json", tasks.CONFIG_IGNORED % ("task_types[1]", config.BAD_VALUE))])

    def test_a_reserve_is_refused_for_each_broken_rule(self):
        self.task("T12")
        self.task("T45", parent="T12")
        self.task("T46")
        self.settings(ranges=[{"ids": "T60-T69", "for": "T12"}])
        cases = {
            ("T40-T49", "T77"): tasks.NO_HOLDER % "T77",
            ("T40-T49", "t12"): tasks.BAD_HOLDER,
            ("T40-T49", "T0"): tasks.BAD_HOLDER,
            ("T40-T49", "Big"): tasks.BAD_HOLDER,
            ("T40", "T12"): tasks.BAD_RANGE,
            ("T49-T40", "T12"): tasks.BAD_RANGE,
            ("T0-T9", "T12"): tasks.BAD_RANGE,
            ("t40-t49", "T12"): tasks.BAD_RANGE,
            ("T999999-T1000000", "T12"): tasks.BAD_RANGE,
            ("T1-T%d" % 101, "T12"): tasks.WIDE_RANGE % (101, 100),
            ("T65-T70", "T12"): tasks.RANGE_OVERLAPS % ("T60-T69", "T12"),
            ("T40-T49", "T12"): tasks.RANGE_USED % ("T46", "T12"),
        }
        for (ids, holder), reason in cases.items():
            self.assertEqual(tasks.reserve(self.root, self.cfg, ids, holder), (None, reason), (ids, holder))
        kept, reason = tasks.reserve(self.root, self.cfg, "T40-T45", "T12")
        self.assertEqual((kept, reason), (config.Range(40, 45, "T12"), ""))
        self.assertEqual(tasks.reserve(self.root, self.cfg, "T70-T79", "starter")[0], config.Range(70, 79, "starter"))

    def test_the_ranges_say_how_many_ids_each_has_left(self):
        self.task("T12")
        self.task("T41", parent="T12")
        self.settings(ranges=[{"ids": "T40-T49", "for": "T12"}, {"ids": "T50-T50", "for": "spare"}])
        self.assertEqual([(r.ids, left) for r, left in tasks.ranges(self.root, self.cfg, used=["T50"])],
                         [("T40-T49", 8), ("T50-T50", 0)])


class LogFields(unittest.TestCase):
    def test_a_separator_needs_white_space_on_both_sides(self):
        self.assertEqual(tasks._fields("2026-03-09 · first pass | more\t·\t3f9a1c2e"),
                         ["2026-03-09", "first pass", "more", "3f9a1c2e"])
        self.assertEqual(tasks._fields("a·b |c d| e"), ["a·b |c d| e"])
        self.assertEqual(tasks._fields("· a ·"), ["· a ·"])

    def test_a_log_entry_with_4000_spaces_which_took_over_20_ms_before_splits_in_linear_time(self):
        text = lambda n: "2026-03-09 a" + " " * n + "b"
        small, large = seconds(tasks._fields, text(4000)), seconds(tasks._fields, text(16000))
        self.assertLess(large, 12 * small)


def seconds(call, arg, reps=20, tries=5):
    best = None
    for _ in range(tries):
        start = time.perf_counter()
        for _ in range(reps):
            call(arg)
        took = time.perf_counter() - start
        best = took if best is None else min(best, took)
    return best


if __name__ == "__main__":
    unittest.main()
