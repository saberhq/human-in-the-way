"""Ideas and reading notes: their fields, the links both ways, the references the check reports, and the demo's outline."""
import os
import unittest
from unittest import mock

from hitw import clock, config, files, frontmatter as fm, handoffs, ideas, refs, tasks
from tests.support import PINNED, ProjectCase, load_json

IDEA = """---
status: {status}
proposed_by: me
opened: 2026-03-03
tasks: [T1]
---

# Trees cool afternoons more than nights

## Claim

The claim, citing [[other-idea]] and [[a-review]].

## How we would test it

Split the day.

## Outcome

- 2026-03-05 · first look
- **2026-03-09** — second look

Not dated, just words.

## Revisit if

Look again after 2026-06-01 if the summer data arrive.
"""


class IdeaCase(ProjectCase):
    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = self.project()
        self.cfg = config.load(self.root)
        for name in ("tasks", "ideas", "reading", "handoffs"):
            (self.root / name).mkdir()
        self.task("T1")

    def task(self, task_id, status="open", **sections):
        retired = "2026-03-11" if status == "retired" else ""
        text = tasks.new_text(task_id, "x", lede="Lede.", status=status, retired=retired, sections=sections)
        (self.root / "tasks" / ("%s.md" % task_id)).write_text(text, encoding="utf-8")

    def idea(self, slug, text=None, status="testing"):
        text = text if text is not None else ideas.new_text(slug, "Title of " + slug, status=status, proposed_by="me",
                                                            outcomes=("2026-03-10 · seen",), revisit="If x.")
        (self.root / "ideas" / ("%s.md" % slug)).write_text(text, encoding="utf-8")

    def note(self, name, checked="yes"):
        (self.root / "reading" / name).write_text(ideas.new_reading_text("A review", checked), encoding="utf-8")

    def check(self):
        return ideas.check(self.root, self.cfg)


class Reading(IdeaCase):
    def test_an_idea_gives_its_fields_outcomes_and_revisit(self):
        self.idea("night-cooling", IDEA.format(status="parked"))
        self.idea("other-idea")
        self.note("2026-03-03-a-review.md")
        item = ideas.get(self.root, self.cfg, "night-cooling")
        self.assertEqual((item.title, item.status, item.proposed_by, item.opened, item.tasks),
                         ("Trees cool afternoons more than nights", "parked", "me", "2026-03-03", ["T1"]))
        self.assertEqual([o.date for o in item.outcomes], ["2026-03-05", "2026-03-09"])
        self.assertTrue(item.has_revisit)
        self.assertEqual((item.cites, item.cites_reading), (["other-idea"], ["a-review"]))
        self.assertEqual(item.problems, [])

    def test_the_latest_outcome_is_the_newest_dated_entry_never_a_date_under_revisit_if(self):
        self.idea("night-cooling", IDEA.format(status="testing"))
        self.assertEqual(ideas.get(self.root, self.cfg, "night-cooling").latest_outcome, "2026-03-09")

    def test_a_date_inside_fenced_code_is_not_an_outcome(self):
        self.idea("x", IDEA.format(status="testing").replace("- 2026-03-05 · first look", "```\n2026-04-01\n```"))
        self.assertEqual(ideas.get(self.root, self.cfg, "x").latest_outcome, "2026-03-09")

    def test_a_citation_shows_both_ways_and_from_the_tasks_that_cite_it(self):
        self.idea("a", ideas.new_text("a", "A", proposed_by="me", claim="Builds on [[b]]."))
        self.idea("b")
        self.task("T2", Context="See [[b]] and [[b]] again.")
        found = ideas.list_ideas(self.root, self.cfg)
        self.assertEqual((found.idea("a").cites, found.idea("b").cited_by), (["b"], ["a"]))
        self.assertEqual(found.idea("b").cited_by_tasks, ["T2"])
        self.assertEqual(found.idea("a").cited_by, [])

    def test_a_slug_reaches_an_idea_first_then_a_reading_note(self):
        self.idea("shared")
        self.note("2026-03-03-shared.md")
        self.note("2026-03-04-only-read.md")
        self.note("2026-03-08-only-read.md")
        found = ideas.list_ideas(self.root, self.cfg)
        self.assertEqual(found.resolve("shared"), ("idea", "ideas/shared.md"))
        self.assertEqual(found.resolve("only-read"), ("reading", "reading/2026-03-08-only-read.md"))
        self.assertIsNone(found.resolve("nothing"))

    def test_a_reading_note_gives_its_date_slug_title_and_checked(self):
        self.note("2026-03-07-low-cost-sensor-bias.md", checked="no")
        (self.root / "reading" / "README.md").write_text("# Reading\n", encoding="utf-8")
        (note,) = ideas.list_ideas(self.root, self.cfg).reading.items
        self.assertEqual((note.date, note.slug, note.title, note.checked, note.problems),
                         ("2026-03-07", "low-cost-sensor-bias", "A review", "no", []))


class Check(IdeaCase):
    def test_a_new_idea_leaves_proposed_by_empty_and_the_check_says_so_until_it_is_filled(self):
        text = ideas.new_text("new-thought", "A new thought")
        self.assertIn("\nproposed_by:\n", text)
        self.idea("new-thought", text)
        self.assertEqual([f.message for f in self.check().problems], [ideas.NO_PROPOSER])
        self.idea("new-thought", text.replace("proposed_by:", "proposed_by: agent"))
        self.assertTrue(self.check().clean)

    def test_a_killed_or_parked_idea_needs_revisit_if_with_text(self):
        bare = ideas.new_text("a", "A", proposed_by="me", status="killed", outcomes=("2026-03-10 · no",))
        self.idea("a", bare)
        self.idea("b", IDEA.format(status="parked").replace("## Revisit if\n\nLook again after 2026-06-01 if the "
                                                             "summer data arrive.\n", "")
                  .replace("[[other-idea]] and [[a-review]]", "nothing"))
        report = self.check()
        self.assertEqual([(f.path, f.message) for f in report.problems],
                         [("ideas/a.md", ideas.NO_REVISIT % "killed"), ("ideas/b.md", ideas.NO_REVISIT % "parked")])

    def test_sections_status_and_dates_are_named(self):
        self.idea("x", "---\nstatus: done\nproposed_by: someone\nopened: soon\ntasks: [T1, x]\n---\n\n## Claim\n")
        got = [f.message for f in self.check().problems]
        self.assertEqual(got, [ideas.BAD_STATUS, ideas.BAD_PROPOSER, ideas.BAD_OPENED, ideas.BAD_TASK_ID,
                               ideas.NO_TITLE, ideas.SECTION_NOT_FOUND % ideas.HOW,
                               ideas.SECTION_NOT_FOUND % ideas.OUTCOME])

    def test_an_idea_naming_a_task_with_no_file_is_a_problem(self):
        self.idea("x", ideas.new_text("x", "X", proposed_by="me", task_ids=("T1", "T9")))
        self.assertEqual([f.message for f in self.check().problems], [ideas.NO_SUCH_TASK % "T9"])

    def test_a_dangling_link_is_named_with_the_file_that_holds_it(self):
        self.task("T2", Goal="Test [[no-such-idea]].")
        handoffs.write_new(self.root, self.cfg, "T1", "x", text=handoffs.new_text(
            "T1", "x", sections={"Pointers": "[[gone-too]]"}))
        self.idea("a", ideas.new_text("a", "A", proposed_by="me", claim="[[missing]]"))
        report = self.check()
        self.assertEqual(sorted((f.path, f.message) for f in report.problems), sorted([
            ("tasks/T2.md", ideas.DANGLING % "no-such-idea"),
            ("handoffs/2026-03-12-t1-x.md", ideas.DANGLING % "gone-too"),
            ("ideas/a.md", ideas.DANGLING % "missing"),
        ]))
        self.assertTrue(all(f.line for f in report.problems))

    def test_a_malformed_link_is_reported_never_silently_dropped(self):
        self.task("T2", Goal="See [[Night Cooling]] and [[a/b]].")
        report = self.check()
        self.assertEqual([(f.path, f.message) for f in report.problems],
                         [("tasks/T2.md", ideas.MALFORMED)] * 2)

    def test_a_link_inside_code_counts_for_nothing(self):
        self.task("T2", Goal="`[[nothing-here]]`\n\n```\n[[nor-here]]\n```")
        self.assertTrue(self.check().clean)

    def test_an_open_task_citing_a_killed_or_merged_idea_is_a_note_and_a_retired_one_is_nothing(self):
        self.idea("dead", status="killed")
        self.idea("folded", ideas.new_text("folded", "F", proposed_by="me", status="merged", merged_into="dead",
                                           outcomes=("2026-03-10 · merged into [[dead]]",)))
        self.task("T2", Goal="Was [[dead]], then [[folded]].")
        self.task("T3", status="retired", Goal="Was [[dead]].")
        report = self.check()
        self.assertEqual(report.problems, [])
        self.assertEqual([(f.path, f.message) for f in report.notes],
                         [("tasks/T2.md", ideas.CITES_CLOSED % ("dead", "killed")),
                          ("tasks/T2.md", ideas.CITES_CLOSED % ("folded", "merged"))])

    def test_merged_into_must_name_an_idea(self):
        self.idea("folded", ideas.new_text("folded", "F", proposed_by="me", status="merged", merged_into="nowhere",
                                           outcomes=("2026-03-10 · merged",)))
        self.assertEqual([f.message for f in self.check().problems], [ideas.BAD_MERGED_INTO])

    def test_a_reading_note_needs_checked_yes_or_no(self):
        (self.root / "reading" / "2026-03-03-a.md").write_text("---\nchecked: maybe\n---\n# A\n", encoding="utf-8")
        (self.root / "reading" / "2026-03-04-b.md").write_text("# B\n", encoding="utf-8")
        report = self.check()
        self.assertEqual([(f.path, f.message) for f in report.problems],
                         [("reading/2026-03-03-a.md", ideas.BAD_CHECKED),
                          ("reading/2026-03-04-b.md", fm.NO_FRONT_MATTER)])

    def test_ok_lines_count_what_was_read_and_missing_folders_are_skipped_out_loud(self):
        self.idea("a")
        report = self.check()
        self.assertEqual(report.ok, [ideas.OK_IDEAS % ("ideas", 1), ideas.OK_READING % ("reading", 0),
                                     ideas.OK_LINKS % (2, 0)])
        (self.root / "ideas" / "a.md").unlink()
        (self.root / "ideas").rmdir()
        (self.root / "reading").rmdir()
        report = self.check()
        self.assertEqual(report.ok, [])
        self.assertEqual(report.skipped, [ideas.SKIPPED % ("ideas", files.MISSING_FOLDER),
                                          ideas.SKIPPED % ("reading", files.MISSING_FOLDER), ideas.SKIPPED_LINKS])

    def test_a_new_idea_never_replaces_one(self):
        self.assertEqual(ideas.write_new(self.root, self.cfg, "a", "A").path, "ideas/a.md")
        self.assertEqual(ideas.write_new(self.root, self.cfg, "a", "Other").reason, ideas.EXISTS)
        self.assertIn('\n# A\n', (self.root / "ideas" / "a.md").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            ideas.new_text("Bad Slug", "x")


class DemoOutline(ProjectCase):
    """Every task, idea, hand-off and reading note of the demo's outline, written with the kit's own new-file texts."""

    def test_the_outline_written_with_the_new_file_texts_reads_back_and_checks_clean(self):
        outline = load_json("demo", "outline.json")
        self.assertTrue(outline["tasks"] and outline["ideas"] and outline["handoffs"] and outline["reading"])
        settings = config.default("0.0.0")
        settings["dirs"].update(outline["project"]["dirs"])
        root = self.project(settings=settings)
        cfg = config.load(root)
        with mock.patch.dict(os.environ, {clock.PIN: outline["now"]}):
            self.write_outline(root, cfg, outline)
            listing = tasks.list_tasks(root, cfg)
            found = ideas.list_ideas(root, cfg)
            report = tasks.check(root, cfg)
            report.extend(ideas.check(root, cfg))
            report.extend(handoffs.check(root, cfg))

        self.assertEqual(report.problems, [])
        self.assertEqual([(f.path, f.message) for f in report.notes],
                         [("tasks/T6.md", ideas.CITES_CLOSED % ("paved-share-instead", "merged"))])
        self.assertEqual(report.skipped, [])
        for task, want in zip(listing.items, outline["tasks"]):
            self.assertEqual((task.id, task.title, task.status, task.priority, task.hold, task.opened, task.retired,
                              task.lede, task.plain),
                             (want["id"], want["title"], want["status"], want["priority"], want["hold"],
                              want["opened"], want["retired"], want["lede"], want["plain"]))
        self.assertEqual(len(listing.items), len(outline["tasks"]))
        for want in outline["ideas"]:
            item = found.idea(want["slug"])
            self.assertEqual((item.title, item.status, item.proposed_by, item.opened, item.tasks),
                             (want["title"], want["status"], want["proposed_by"], want["opened"], want["tasks"]))
        self.assertEqual(found.idea("night-cooling-differs").cites_reading, ["urban-heat-review"])
        self.assertEqual(found.idea("irrigated-lawns-confound").cited_by, ["paved-share-instead"])
        for want in outline["handoffs"]:
            item = handoffs.newest(root, cfg, want["task"])
            self.assertEqual((cfg.dirs["handoffs"] + "/" + item.name, item.taken_by), (want["path"], want["taken_by"]))
        for want in outline["reading"]:
            note = found.note(want["path"].split("/")[-1][11:-3])
            self.assertEqual((note.path, note.title, note.checked), (want["path"], want["title"], want["checked"]))

    def write_outline(self, root, cfg, outline):
        for want in outline["tasks"]:
            fields = {k: want[k] for k in ("opened", "lede", "plain", "status", "hold", "retired")}
            sections = {"Next step": "The next step of %s." % want["id"],
                        "Log": "- %s · opened · 3f9a1c2e" % want["opened"]}
            if want["id"] == "T5":
                sections["Context"] = "The idea behind it: [[night-cooling-differs]]."
            if want["id"] == "T6":
                sections["Context"] = "Grew out of [[paved-share-instead]]."
            written = tasks.write_new(root, cfg, want["title"], want["priority"], sections=sections, **fields)
            self.assertEqual(written.id, want["id"])
        for want in outline["ideas"]:
            claim = "See [[urban-heat-review]]." if want["slug"] == "night-cooling-differs" else "The claim."
            decided = want["status"] in ideas.DECIDED
            outcome = ("2026-03-11 · merged into [[%s]]" % want["merged_into"]) if want.get("merged_into") else \
                "2026-03-11 · decided"
            written = ideas.write_new(
                root, cfg, want["slug"], want["title"], opened=want["opened"], status=want["status"],
                proposed_by=want["proposed_by"], task_ids=tuple(want["tasks"]), claim=claim, how="Measure it.",
                outcomes=(outcome,) if decided else (), merged_into=want.get("merged_into", ""),
                revisit="If new data arrive." if want["status"] in ideas.SET_ASIDE else None)
            self.assertEqual(written.path, "ideas/%s.md" % want["slug"])
        for want in outline["reading"]:
            name = want["path"].split("/")[-1]
            written = ideas.write_new_reading(root, cfg, name[11:-3], want["title"], want["checked"], day=name[:10])
            self.assertEqual(written.path, want["path"])
        for want in outline["handoffs"]:
            match = refs.HANDOFF_FILE.match(want["path"].split("/")[-1])
            day, _, slug = match.groups()
            text = handoffs.new_text(want["task"], slug, sections={"Start here": "Read tasks/%s.md." % want["task"]})
            if want["taken_by"]:
                text = handoffs.with_taken(text, want["taken_by"], day)
            written = handoffs.write_new(root, cfg, want["task"], slug, text=text, day=day)
            self.assertEqual(written.path, want["path"])


if __name__ == "__main__":
    unittest.main()
