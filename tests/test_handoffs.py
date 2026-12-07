"""Hand-offs: which one a task's pick-up names, the taken line, a new hand-off, and the check."""
import os
import unittest
from unittest import mock

from hitw import clock, config, files, handoffs, refs, tasks
from tests.support import PINNED, ProjectCase


class HandoffCase(ProjectCase):
    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = self.project()
        self.cfg = config.load(self.root)
        self.folder = self.root / "handoffs"
        self.folder.mkdir()
        (self.root / "tasks").mkdir()
        for task_id in ("T1", "T2", "T12"):
            (self.root / "tasks" / ("%s.md" % task_id)).write_text(tasks.new_text(task_id, "x"), encoding="utf-8")

    def put(self, name, text=None):
        if text is None:
            match = refs.HANDOFF_FILE.match(name)
            text = handoffs.new_text("T" + match.group(2), match.group(3))
        (self.folder / name).write_text(text, encoding="utf-8")


class Newest(HandoffCase):
    def test_a_hand_off_for_t12_is_never_the_one_for_t1(self):
        self.put("2026-03-11-t12-later.md")
        self.put("2026-03-01-t1-early.md")
        self.assertEqual(handoffs.newest(self.root, self.cfg, "T1").name, "2026-03-01-t1-early.md")
        self.assertEqual(handoffs.newest(self.root, self.cfg, "T12").name, "2026-03-11-t12-later.md")
        self.assertIsNone(handoffs.newest(self.root, self.cfg, "T2"))

    def test_the_newest_is_chosen_by_the_date_in_the_name_then_by_name(self):
        self.put("2026-03-09-t1-zeta.md")
        self.put("2026-03-11-t1-alpha.md")
        self.put("2026-03-11-t1-beta.md")
        self.assertEqual(handoffs.newest(self.root, self.cfg, "T1").name, "2026-03-11-t1-beta.md")

    def test_a_bad_task_id_and_a_missing_folder_give_none(self):
        self.assertIsNone(handoffs.newest(self.root, self.cfg, "t1"))
        self.folder.rmdir()
        self.assertIsNone(handoffs.newest(self.root, self.cfg, "T1"))

    def test_the_list_is_oldest_first_and_skips_a_readme(self):
        self.put("2026-03-11-t1-b.md")
        self.put("2026-03-09-t2-a.md")
        self.put("README.md", "# Hand-offs\n")
        listing = handoffs.list_handoffs(self.root, self.cfg)
        self.assertEqual([(h.date, h.task, h.slug) for h in listing.items],
                         [("2026-03-09", "T2", "a"), ("2026-03-11", "T1", "b")])


class Taken(HandoffCase):
    def test_the_taken_line_under_the_title_is_read(self):
        text = handoffs.with_taken(handoffs.new_text("T1", "sensor-download"), "3f9a1c2e", "2026-03-10")
        self.assertIn("\n\nTaken by session 3f9a1c2e on 2026-03-10.\n\n", text)
        self.put("2026-03-09-t1-sensor-download.md", text)
        item = handoffs.newest(self.root, self.cfg, "T1")
        self.assertEqual((item.taken_by, item.taken_on, item.problems), ("3f9a1c2e", "2026-03-10", []))

    def test_a_hand_off_not_yet_taken_says_so(self):
        self.put("2026-03-09-t1-x.md")
        self.assertEqual(handoffs.newest(self.root, self.cfg, "T1").taken_by, "")

    def test_a_taken_hand_off_cannot_be_taken_again_nor_one_without_a_title(self):
        once = handoffs.with_taken(handoffs.new_text("T1", "x"), "3f9a1c2e", "2026-03-10")
        self.assertIsNone(handoffs.with_taken(once, "8b2d4f60", "2026-03-11"))
        self.assertIsNone(handoffs.with_taken("## Start here\n", "8b2d4f60", "2026-03-11"))

    def test_a_twelve_character_id_and_backticks_are_read(self):
        self.assertEqual(handoffs.read_taken("Taken by session `8b2d4f60a1b2` on 2026-03-11"),
                         ("8b2d4f60a1b2", "2026-03-11"))
        self.assertIsNone(handoffs.read_taken("Taken by someone on 2026-03-11."))

    def test_a_taken_line_that_cannot_be_read_is_a_problem(self):
        text = handoffs.new_text("T1", "x").replace("\n\n## The thread", "\n\nTaken by me yesterday.\n\n## The thread", 1)
        self.put("2026-03-09-t1-x.md", text)
        report = handoffs.check(self.root, self.cfg)
        self.assertEqual([(f.message, f.line) for f in report.problems], [(handoffs.BAD_TAKEN, 3)])


class NewHandoffs(HandoffCase):
    def test_a_new_hand_off_is_dated_today_passes_the_check_and_never_replaces_one(self):
        written = handoffs.write_new(self.root, self.cfg, "T12", "canopy-map")
        self.assertEqual(written.path, "handoffs/2026-03-12-t12-canopy-map.md")
        report = handoffs.check(self.root, self.cfg)
        self.assertEqual(report.problems, [])
        self.assertEqual(report.ok, [handoffs.OK_HANDOFFS % ("handoffs", 1)])
        again = handoffs.write_new(self.root, self.cfg, "T12", "canopy-map", text="other\n")
        self.assertEqual(again.reason, handoffs.EXISTS)
        self.assertTrue((self.folder / "2026-03-12-t12-canopy-map.md").read_text(encoding="utf-8").startswith("# "))

    def test_sections_are_filled_from_the_values_given(self):
        text = handoffs.new_text("T1", "x", title="The download", sections={"Start here": "Read tasks/T1.md."})
        self.assertTrue(text.startswith("# Hand-off for T1: The download\n"))
        self.assertIn("## Start here\n\nRead tasks/T1.md.\n", text)

    def test_a_bad_name_raises(self):
        for args in (("T0", "x"), ("T1", "Bad Slug"), ("T1", "a/b")):
            with self.assertRaises(ValueError, msg=args):
                handoffs.file_name(*args)


class Check(HandoffCase):
    def test_missing_sections_a_missing_title_and_a_bad_date_are_named(self):
        self.put("2026-02-30-t1-x.md", "No title here.\n\n## Start here\n")
        report = handoffs.check(self.root, self.cfg)
        got = [f.message for f in report.problems]
        self.assertIn(handoffs.BAD_DATE, got)
        self.assertIn(handoffs.NO_TITLE, got)
        missing = [s for s in handoffs.SECTIONS if s != "Start here"]
        self.assertEqual([m for m in got if m.startswith("section")],
                         [handoffs.SECTION_NOT_FOUND % s for s in missing])
        self.assertTrue(all(f.path == "handoffs/2026-02-30-t1-x.md" for f in report.problems))

    def test_a_hand_off_naming_a_task_with_no_file_is_a_problem(self):
        self.put("2026-03-09-t7-x.md")
        report = handoffs.check(self.root, self.cfg)
        self.assertEqual([f.message for f in report.problems], [handoffs.NO_TASK % "T7"])

    def test_a_stray_name_is_a_note(self):
        self.put("2026-03-09-T1-x.md", "# x\n")
        report = handoffs.check(self.root, self.cfg)
        self.assertEqual([(f.path, f.message) for f in report.notes], [("handoffs/2026-03-09-T1-x.md", files.STRAY_NAME)])

    def test_with_no_folder_the_check_is_skipped_out_loud(self):
        self.folder.rmdir()
        report = handoffs.check(self.root, self.cfg)
        self.assertEqual((report.ok, report.skipped), ([], [handoffs.SKIPPED % files.MISSING_FOLDER]))


if __name__ == "__main__":
    unittest.main()
