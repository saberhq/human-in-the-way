"""Templates and piece files: the pieces fit their schema, every template fills cleanly, and the guard works."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hitw import config, files, handoffs, ideas, paths, statusblock, tasks
from tests import support
from tests.support import ProjectCase

TEMPLATES = support.ROOT / "templates"
PIECES = support.ROOT / "pieces"
ORDER = ("rules", "tasks", "ideas", "two_repos", "reporting", "dashboard", "roles")
CONDITIONS = ("git", "tasks", "ideas", "two_repos", "reporting", "roles")
RECORDS = ("ledger/gitignore.txt", "ledger/config.json", "ledger/manifest.json")
# Not a template: the sha256 of every released version of each template.
RELEASED = "released.json"
PLACEHOLDER = re.compile(r"\{\{([#/]?)([a-z_]+)\}\}")
SECTION_LINE = re.compile(r"^\{\{([#/])([a-z_]+)\}\}$")
RULE = re.compile(r"^(\d{1,2})\. ")
RULES_HEAD = "### The rules"
THREE_HEAD = "### The three lines"
FENCE = "```"
SHORT = "3f9a1c2e"

SAMPLE = {
    "reader": "I am a student who writes code for one long research project.\n"
              "Explain each term of the field the first time you use it.",
    "gates": "- a push\n- spending money\n- deleting data\n- anything sent out under my name",
    "tasks": "tasks", "handoffs": "handoffs", "ideas": "ideas", "reading": "reading",
    "private": "private", "rules_file": "CLAUDE.md", "date": "2026-03-02", "kit_version": "0.1.0",
    "id": "T12", "title": "Fill the gaps in the readings", "short_id": SHORT, "handoff_at": "400k",
}
ALL_ON = {name: True for name in CONDITIONS}


def template(rel):
    return (TEMPLATES / rel).read_text(encoding="utf-8")


def fill(text, values=SAMPLE, on=None, struck=()):
    """A template as setup writes it: sections kept or dropped, placeholders filled, a struck rule left out."""
    on = ALL_ON if on is None else on
    if text.startswith("<!-- template:"):
        text = text[text.index("-->") + 3:].lstrip("\n")
    out, keep, rule_open, in_rules = [], [True], True, False
    for line in text.split("\n"):
        section = SECTION_LINE.match(line)
        if section:
            if section.group(1) == "#":
                keep.append(keep[-1] and on.get(section.group(2), False))
            else:
                keep.pop()
            continue
        if not keep[-1]:
            continue
        if line.startswith("### "):
            in_rules = line == RULES_HEAD
        number = RULE.match(line) if in_rules else None
        if number:
            rule_open = int(number.group(1)) not in struck
        elif not line.startswith("   "):
            rule_open = True
        if rule_open:
            out.append(line)
    return PLACEHOLDER.sub(lambda m: values[m.group(2)], "\n".join(out))


def three_lines_part(block):
    """The section on the three lines, up to the block's end marker."""
    return block[block.index(THREE_HEAD):block.index("<!-- ledger:rules:end -->")]


def three_lines_example(block):
    """The example's lines as a reader copies them: between the fence lines, the fences left out."""
    lines = three_lines_part(block).split("\n")
    start = lines.index(FENCE)
    return lines[start + 1:lines.index(FENCE, start + 1)]


def as_written(lines, short=SHORT):
    """The example as a session writes it at the end of a reply: its own short id in place, flush left."""
    return "Files: results/summer-counts.csv\n\n" + "\n".join(lines).replace("<your short id>", short)


def rules_part(block):
    start = block.index(RULES_HEAD)
    return block[start:block.index("\n### ", start)]


def rule_numbers(block):
    return [int(m.group(1)) for m in (RULE.match(line) for line in rules_part(block).splitlines()) if m]


def git(cwd, *args, check=True):
    env = support.clean_env(GIT_CONFIG_NOSYSTEM="1", HOME=str(cwd))
    command = ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", "-c", "maintenance.auto=false",
               "-c", "gc.auto=0", "-c", "core.hooksPath=.git/hooks", "-c", "user.name=Test Person",
               "-c", "user.email=test@example.com"] + list(args)
    return subprocess.run(command, cwd=str(cwd), env=env, capture_output=True, text=True, check=check, timeout=30)


class Pieces(unittest.TestCase):
    def load(self):
        found = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in PIECES.glob("*.json")}
        self.assertTrue(found)
        return found

    def test_every_piece_file_fits_its_schema(self):
        schema = support.load_json("schemas", "piece.schema.json")
        for name, piece in self.load().items():
            self.assertEqual(support.check(piece, schema), [], name)
            self.assertEqual(piece["id"], name)

    def test_the_seven_pieces_each_appear_once_in_their_order(self):
        found = self.load()
        self.assertEqual(sorted(found), sorted(ORDER))
        self.assertEqual([found[name]["order"] for name in ORDER], list(range(1, 8)))

    def test_the_usual_set_and_the_plugin_set_are_the_designs(self):
        found = self.load()
        self.assertEqual({n for n in ORDER if found[n]["usual"]}, {"rules", "tasks", "ideas", "reporting", "dashboard"})
        self.assertEqual({n for n in ORDER if found[n]["needs_plugin"]}, {"reporting", "dashboard", "roles"})
        self.assertEqual({n for n in ORDER if found[n]["needs_git"]}, {"two_repos"})

    def test_every_from_names_a_template_that_exists(self):
        entries = [entry for piece in self.load().values() for entry in piece["adds"]]
        self.assertTrue(entries)
        for entry in entries:
            self.assertTrue((support.ROOT / entry["from"]).is_file(), entry["from"])
            self.assertEqual(entry["kind"] == "block", entry["marker"] is not None, entry["from"])

    def test_every_to_is_relative_and_names_only_the_projects_own_settings_in_braces(self):
        entries = [entry for piece in self.load().values() for entry in piece["adds"]]
        self.assertTrue(entries)
        for entry in entries:
            to = entry["to"]
            self.assertFalse(to.startswith("/") or ".." in to.split("/"), to)
            self.assertLessEqual(set(re.findall(r"\{([a-z_]+)\}", to)),
                                 {"tasks", "handoffs", "ideas", "reading", "private", "rules_file"}, to)

    def test_every_template_is_named_by_a_piece_or_is_a_readme_or_a_records_file(self):
        named = {entry["from"][len("templates/"):] for piece in self.load().values() for entry in piece["adds"]}
        found = [p.relative_to(TEMPLATES).as_posix() for p in TEMPLATES.rglob("*") if p.is_file()]
        self.assertTrue(found)
        for rel in found:
            self.assertTrue(rel in named or rel.endswith("README.md") or rel in RECORDS or rel == RELEASED, rel)
        for rel in RECORDS:
            self.assertIn("`%s`" % rel, template("README.md"))

    def test_a_block_template_carries_its_own_marker_lines(self):
        for piece in self.load().values():
            for entry in piece["adds"]:
                if entry["kind"] != "block":
                    continue
                text = fill(template(entry["from"][len("templates/"):]))
                sign = "#" if entry["to"].endswith(".gitignore") else "<!--"
                tail = "" if sign == "#" else " -->"
                lines = text.strip("\n").splitlines()
                self.assertEqual(lines[0], "%s ledger:%s:start%s" % (sign, entry["marker"], tail))
                self.assertEqual(lines[-1], "%s ledger:%s:end%s" % (sign, entry["marker"], tail))

    def test_removing_tasks_or_ideas_promises_no_deletion_of_the_persons_work(self):
        found = self.load()
        for name, kinds in (("tasks", "No task or hand-off is ever deleted"),
                            ("ideas", "No idea or reading note is ever deleted")):
            said = " ".join(found[name]["cannot_undo"])
            self.assertIn(kinds, said, name)
            self.assertIn("byte for byte", said, name)
            self.assertNotIn("removal takes", said, name)
        self.assertIn("the first task and the copies of a to-do list included",
                      " ".join(found["tasks"]["cannot_undo"]))

    def test_removing_the_dashboard_says_the_recorded_paths_stay(self):
        said = [line for line in self.load()["dashboard"]["cannot_undo"] if ".ledger/sessions.jsonl" in line]
        self.assertEqual(len(said), 1)
        for words in ("absolute path of a Claude Code record", "the home folder and the account name included",
                      "after the reading is turned off and after removal"):
            self.assertIn(words, said[0])

    def test_the_dashboard_piece_asks_no_port(self):
        piece = self.load()["dashboard"]
        self.assertEqual(piece["name"], "The dashboard")
        self.assertEqual([c["key"] for c in piece["choices"]], ["dirs.docs"])

    def test_the_roles_piece_points_at_the_helpers_page_which_exists(self):
        self.assertIn("docs/helpers-and-review.md", self.load()["roles"]["purpose"])
        self.assertTrue((support.ROOT / "docs" / "helpers-and-review.md").is_file())


class Placeholders(unittest.TestCase):
    def listed(self):
        text = template("README.md")
        table = text[text.index("## Placeholders"):text.index("## Sections")]
        return set(re.findall(r"^\| `\{\{([a-z_]+)\}\}` \|", table, re.M))

    def test_every_placeholder_used_is_on_the_list(self):
        listed = self.listed()
        used = set()
        for path in TEMPLATES.rglob("*"):
            if path.is_file() and path != TEMPLATES / "README.md":
                for kind, name in PLACEHOLDER.findall(path.read_text(encoding="utf-8")):
                    self.assertIn(name, CONDITIONS if kind else listed, path)
                    used.add(name)
        self.assertTrue(used)
        self.assertEqual(listed, set(SAMPLE))

    def test_sections_stand_on_lines_of_their_own_close_in_order_and_sit_where_the_readme_says(self):
        holders = set()
        for path in TEMPLATES.rglob("*"):
            if not path.is_file() or path == TEMPLATES / "README.md":
                continue
            stack = []
            for line in path.read_text(encoding="utf-8").splitlines():
                if "{{#" in line or "{{/" in line:
                    holders.add(path.relative_to(TEMPLATES).as_posix())
                    found = SECTION_LINE.match(line)
                    self.assertIsNotNone(found, line)
                    if found.group(1) == "#":
                        stack.append(found.group(2))
                    else:
                        self.assertEqual(stack.pop(), found.group(2))
            self.assertEqual(stack, [], path)
        self.assertEqual(holders, {"rules/block.md", "tasks/gitignore-folders.txt"})
        readme = " ".join(template("README.md").split())
        self.assertIn("Sections appear only in `rules/block.md` and `tasks/gitignore-folders.txt`.", readme)

    def test_id_and_title_appear_only_in_a_template_file(self):
        for path in TEMPLATES.rglob("*"):
            if path.is_file() and path.name != "TEMPLATE.md" and path != TEMPLATES / "README.md":
                names = {name for _, name in PLACEHOLDER.findall(path.read_text(encoding="utf-8"))}
                self.assertFalse(names & {"id", "title"}, path)


class Released(unittest.TestCase):
    """A newer kit recognises what an older one wrote: every template's bytes are listed as a released version."""

    def test_every_templates_bytes_now_are_listed_among_its_released_versions(self):
        listed = json.loads((TEMPLATES / RELEASED).read_text(encoding="utf-8"))
        self.assertEqual(listed["v"], 1)
        found = [p for p in TEMPLATES.rglob("*") if p.is_file() and p != TEMPLATES / "README.md"
                 and p.name != RELEASED]
        self.assertGreater(len(found), 10)
        for path in found:
            rel = path.relative_to(support.ROOT).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertIn(digest, listed["templates"].get(rel, []),
                          "%s: its bytes are not in templates/released.json; add this sha256 to its list" % rel)

    def test_each_listed_version_is_a_sha256_and_none_is_listed_twice(self):
        listed = json.loads((TEMPLATES / RELEASED).read_text(encoding="utf-8"))["templates"]
        self.assertTrue(listed)
        for rel, shas in listed.items():
            self.assertTrue(rel.startswith("templates/"), rel)
            self.assertEqual(len(shas), len(set(shas)), rel)
            self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", sha) for sha in shas), rel)


class FilledFiles(ProjectCase):
    """The templates written into a temporary project, as the person's agent writes them, then checked."""

    def setUp(self):
        super().setUp()
        self.root = self.project()
        self.cfg = config.load(self.root)

    def put(self, rel, text):
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def put_folders(self):
        for folder in ("tasks", "handoffs", "ideas", "reading"):
            self.put("%s/README.md" % folder, fill(template("%s/README.md" % folder)))
            self.put("%s/TEMPLATE.md" % folder, template("%s/TEMPLATE.md" % folder))

    def test_a_filled_task_template_is_what_the_kit_writes(self):
        self.assertEqual(fill(template("tasks/TEMPLATE.md")),
                         tasks.new_text("T12", SAMPLE["title"], opened=SAMPLE["date"]))

    def test_a_filled_hand_off_template_is_what_the_kit_writes(self):
        self.assertEqual(fill(template("handoffs/TEMPLATE.md")),
                         handoffs.new_text("T12", "gap-filling", title=SAMPLE["title"]))

    def test_a_filled_reading_template_is_what_the_kit_writes(self):
        self.assertEqual(fill(template("reading/TEMPLATE.md")), ideas.new_reading_text(SAMPLE["title"]))

    def test_a_filled_idea_template_is_what_the_kit_writes_with_one_note_on_proposed_by(self):
        written = fill(template("ideas/TEMPLATE.md"))
        plain = re.sub(r"(?m)^(proposed_by:)  #.*$", r"\1", written)
        self.assertNotEqual(plain, written)
        self.assertEqual(plain, ideas.new_text("gap-filling", SAMPLE["title"], opened=SAMPLE["date"]))

    def test_tasks_and_hand_offs_from_the_templates_pass_their_checks(self):
        self.put_folders()
        self.put("tasks/T1.md", fill(template("tasks/first-task.md")))
        self.put("tasks/T12.md", fill(template("tasks/TEMPLATE.md")))
        self.put("handoffs/%s" % handoffs.file_name("T12", "gap-filling", SAMPLE["date"]),
                 fill(template("handoffs/TEMPLATE.md")))
        task_report = tasks.check(self.root, self.cfg)
        self.assertEqual(task_report.problems, [])
        self.assertIn(tasks.OK_TASKS % ("tasks", 2), task_report.ok)
        hand_report = handoffs.check(self.root, self.cfg)
        self.assertEqual(hand_report.problems, [])
        self.assertEqual([n.path for n in task_report.notes + hand_report.notes if n.message == files.STRAY_NAME], [])

    def test_the_first_task_has_plain_words_and_a_next_step_for_the_person(self):
        self.put("tasks/T1.md", fill(template("tasks/first-task.md")))
        task = tasks.get(self.root, self.cfg, "T1")
        self.assertEqual(task.problems, [])
        self.assertIn("first task", task.plain)
        self.assertEqual((task.priority, task.status, task.opened), ("p1", "open", SAMPLE["date"]))
        self.assertNotIn(tasks.NO_NEXT, [note.message for note in task.notes])
        self.assertEqual([(entry.date, entry.session) for entry in task.log], [(SAMPLE["date"], SHORT)])
        self.assertNotIn(tasks.NO_SESSION, [note.message for note in task.notes])

    def test_an_idea_from_the_template_has_one_problem_the_empty_proposed_by_and_a_reading_note_none(self):
        # An empty proposed_by is a problem on purpose: filling it is a deliberate act.
        self.put_folders()
        self.put("ideas/gap-filling.md", fill(template("ideas/TEMPLATE.md")))
        self.put("reading/%s-gap-filling-survey.md" % SAMPLE["date"], fill(template("reading/TEMPLATE.md")))
        report = ideas.check(self.root, self.cfg)
        self.assertEqual([(p.path, p.message) for p in report.problems],
                         [("ideas/gap-filling.md", ideas.NO_PROPOSER)])

    def test_an_idea_with_proposed_by_filled_passes_the_check(self):
        self.put_folders()
        self.put("ideas/gap-filling.md", fill(template("ideas/TEMPLATE.md")).replace("proposed_by:", "proposed_by: me", 1))
        self.assertEqual(ideas.check(self.root, self.cfg).problems, [])

    def test_the_folder_readmes_stay_under_forty_lines_and_hold_no_placeholder_once_filled(self):
        for folder in ("tasks", "handoffs", "ideas", "reading"):
            text = fill(template("%s/README.md" % folder))
            self.assertLess(len(text.splitlines()), 40, folder)
            self.assertNotIn("{{", text, folder)


class RulesBlock(unittest.TestCase):
    def block(self, on=None, struck=()):
        return fill(template("rules/block.md"), on=on, struck=struck)

    def test_with_everything_on_the_block_is_eighty_lines_or_fewer_none_past_a_hundred_characters(self):
        lines = self.block().rstrip("\n").split("\n")
        self.assertLessEqual(len(lines), 80)
        self.assertEqual([line for line in lines if len(line) > 100], [])
        self.assertEqual(lines[0], "<!-- ledger:rules:start -->")
        self.assertEqual(lines[-1], "<!-- ledger:rules:end -->")
        self.assertNotIn("{{", self.block())

    def test_with_everything_on_the_fifteen_rules_appear_in_order(self):
        self.assertEqual(rule_numbers(self.block()), list(range(1, 16)))

    def test_the_parts_come_in_the_designs_order(self):
        block = self.block()
        heads = ["### Who you are writing for", "### What needs my go", "### The rules", "### Replying to me",
                 "### The three lines"]
        self.assertEqual(sorted(heads, key=block.index), heads)
        reply = block[block.index("### Replying to me"):block.index("### The three lines")].strip().splitlines()
        self.assertLessEqual(len(reply) - 2, 6)
        starts = [line.split(" ", 1)[0] for line in reply[2:] if not line.startswith(" ")]
        self.assertEqual(starts, ["1.", "2.", "3.", "4.", "5."])
        self.assertEqual(len(three_lines_example(block)), 3)

    def test_with_a_piece_off_its_rules_are_absent_and_the_rest_keep_their_numbers(self):
        owned = {"git": {1, 2}, "tasks": {3, 10}, "reporting": {4}, "ideas": {12}, "two_repos": {15}}
        for name, numbers in owned.items():
            on = dict(ALL_ON, **{name: False})
            self.assertEqual(rule_numbers(self.block(on)), [n for n in range(1, 16) if n not in numbers], name)

    def test_the_example_as_a_reader_copies_it_is_a_block_the_hook_files(self):
        found = statusblock.parse(as_written(three_lines_example(self.block())), SHORT)
        self.assertIsInstance(found, statusblock.Block)
        self.assertEqual((found.short, found.task, found.state), (SHORT, "T12", "waiting"))
        self.assertEqual((found.expect_by, found.waiting_on), ("17:00", "me"))
        self.assertEqual(found.ask_type, "decision")
        self.assertTrue(found.question.endswith("?"))
        self.assertTrue(found.rec)

    def test_the_example_with_its_optional_parts_left_out_still_files(self):
        status, pointer, _ask = three_lines_example(self.block())
        bare = status.split(" · expect_by")[0]
        for lines in ([bare.replace("waiting", "returned"), pointer],
                      [bare.replace("waiting", "returned").replace("T12", "—")],
                      [status.replace(" · waiting_on: me", "").replace("waiting", "running"), pointer]):
            found = statusblock.parse(as_written(lines), SHORT)
            self.assertIsInstance(found, statusblock.Block, lines)

    def test_the_example_fenced_or_indented_as_shown_files_nothing(self):
        lines = three_lines_example(self.block())
        fenced = as_written([FENCE] + lines + [FENCE])
        indented = as_written(["    " + line for line in lines])
        refused = statusblock.Refusal(statusblock.BLOCK_NOT_FLUSH)
        self.assertEqual(statusblock.parse(fenced, SHORT), refused)
        self.assertEqual(statusblock.parse(indented, SHORT), refused)
        self.assertIsNone(statusblock.parse(fenced + "\nThat is the form.", SHORT))
        self.assertIsNone(statusblock.parse(indented + "\nThat is the form.", SHORT))

    def test_the_section_says_flush_left_outside_a_code_block_and_what_to_leave_out(self):
        part = " ".join(three_lines_part(self.block()).split())
        for words in ("the reply's last lines, flush left and outside any code block",
                      "the fence below only sets the example off",
                      "Leave out `expect_by` and `waiting_on:` when there is no time and nobody to wait on"):
            self.assertIn(words, part)
        self.assertNotIn("\n    STATUS", three_lines_part(self.block()))

    def test_with_reporting_off_the_three_lines_are_absent(self):
        block = self.block(dict(ALL_ON, reporting=False))
        self.assertNotIn("### The three lines", block)
        self.assertNotIn("STATUS ·", block)

    def test_with_roles_off_rules_six_and_eleven_stay_without_their_pointers(self):
        block = self.block(dict(ALL_ON, roles=False))
        self.assertIn(6, rule_numbers(block))
        self.assertIn(11, rule_numbers(block))
        self.assertNotIn("helper does", block)
        self.assertNotIn("web tools", block)
        self.assertLess(len(block.splitlines()), len(self.block().splitlines()))

    def test_a_struck_rule_leaves_with_its_continuation_lines(self):
        block = self.block(struck=(6, 11))
        self.assertEqual(rule_numbers(block), [n for n in range(1, 16) if n not in (6, 11)])
        self.assertNotIn("already catch the error", block)
        self.assertNotIn("web tools", block)
        self.assertIn("7. Name a session", block)

    def test_with_every_piece_off_the_block_still_reads(self):
        block = self.block({name: False for name in CONDITIONS})
        self.assertEqual(rule_numbers(block), [5, 6, 7, 8, 9, 11, 13, 14])
        self.assertNotIn("{{", block)

    def test_the_comment_at_the_top_names_every_condition_used(self):
        text = template("rules/block.md")
        head = text[:text.index("-->")]
        for name in {name for kind, name in PLACEHOLDER.findall(text) if kind}:
            self.assertIn(name, head)

    def rule_10(self, at):
        block = fill(template("rules/block.md"), values=dict(SAMPLE, handoff_at=at))
        part = rules_part(block)
        start = part.index("\n10. ")
        return block, " ".join(part[start:part.index("\n11. ")].split())

    def test_rule_10_offers_the_hand_off_at_400k_beside_a_700k_window(self):
        block, rule = self.rule_10("400k")
        self.assertIn("leaves a short hand-off in `handoffs/`, frozen once taken, and offers one at its next pause "
                      "once its context passes 400k tokens", rule)
        self.assertIn("(`/context` shows it, as does the dashboard's card when I let it read Claude Code's files), "
                      "before Claude Code summarizes it.", rule)
        self.assertEqual(rule.count(" — "), 1)
        self.assertTrue(rule.split(" — ")[1].startswith("decisions lost between one session and the next"))
        self.assertNotIn("{{", block)
        self.assertEqual([line for line in block.split("\n") if len(line) > 100], [])

    def test_rule_10_offers_the_hand_off_at_300k_with_claude_codes_default_window(self):
        block, rule = self.rule_10("300k")
        self.assertIn("once its context passes 300k tokens", rule)
        self.assertNotIn("400k", block)
        self.assertNotIn("{{", block)

    def test_rule_10_offers_the_hand_off_at_150k_on_a_model_that_stops_at_200k(self):
        block, rule = self.rule_10("150k")
        self.assertIn("once its context passes 150k tokens", rule)
        self.assertNotIn("400k", block)
        self.assertEqual([line for line in block.split("\n") if len(line) > 100], [])

    def test_the_hand_off_point_sits_only_in_rule_10_and_leaves_with_the_tasks_piece(self):
        text = template("rules/block.md")
        self.assertEqual(text.count("{{handoff_at}}"), 1)
        tasks_part = text.split("{{#tasks}}")[2].split("{{/tasks}}")[0]
        self.assertIn("{{handoff_at}}", tasks_part)
        block = self.block(dict(ALL_ON, tasks=False))
        self.assertNotIn("context passes", block)
        self.assertNotIn("summarizes", block)

    def test_the_readme_lists_the_hand_off_point_and_the_words_setup_records(self):
        readme = " ".join(template("README.md").split())
        self.assertIn("| `{{handoff_at}}` | `400k` when the person's auto-compact window is 700k or more (W of step 5 "
                      "of `SETUP.md`, after the answer), else three quarters of W rounded down to 50k: `300k` at 400k, "
                      "`150k` at 200k |", readme)
        for words in ("`autocompact` (step 5's window)", "`transcripts` (step 11)", "`permissions` (the plugin's lines)",
                      "`updates`"):
            self.assertIn(words, readme)

    def test_the_import_block_names_agents_md(self):
        self.assertIn("@AGENTS.md", template("rules/import.md").splitlines())


class FoldersBlock(unittest.TestCase):
    """The ignore block for task, hand-off and idea folders that stay out of the repository."""

    CHOSEN = dict(SAMPLE, tasks="work/tasks", handoffs="work/handoffs", ideas="notes/ideas", reading="notes/reading")

    def ignored(self, on):
        text = fill(template("tasks/gitignore-folders.txt"), values=self.CHOSEN, on=on)
        return [line for line in text.splitlines() if line and not line.startswith("#")], text

    def test_the_block_names_exactly_the_chosen_folders(self):
        lines, text = self.ignored(ALL_ON)
        self.assertEqual(lines, ["/work/tasks/", "/work/handoffs/", "/notes/ideas/", "/notes/reading/"])
        self.assertEqual(text.splitlines()[0], "# ledger:folders:start")
        self.assertEqual(text.splitlines()[-1], "# ledger:folders:end")

    def test_with_ideas_off_the_block_names_only_the_task_and_hand_off_folders(self):
        lines, _ = self.ignored(dict(ALL_ON, ideas=False))
        self.assertEqual(lines, ["/work/tasks/", "/work/handoffs/"])

    def test_the_tasks_piece_asks_with_the_folders_travelling_by_default_and_names_the_block(self):
        piece = json.loads((PIECES / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(support.check(piece, support.load_json("schemas", "piece.schema.json")), [])
        choice = [c for c in piece["choices"] if c["key"] == "folders_travel"]
        self.assertEqual([c["default"] for c in choice], [True])
        self.assertIn({"kind": "block", "to": ".gitignore", "from": "templates/tasks/gitignore-folders.txt",
                       "marker": "folders"}, piece["adds"])

    def test_the_readme_says_the_block_is_written_only_on_the_other_answer(self):
        readme = " ".join(template("README.md").split())
        self.assertIn("the `folders` block: written only when the person answers the tasks piece's "
                      "`folders_travel` with no", readme)

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_git_ignores_the_chosen_folders_and_nothing_else(self):
        _, text = self.ignored(ALL_ON)
        with tempfile.TemporaryDirectory() as holder:
            root = Path(holder)
            git(root, "init", "-q")
            (root / ".gitignore").write_text(text, encoding="utf-8")
            for rel in ("work/tasks/T1.md", "notes/reading/a.md", "work/code.py", "tasks/T1.md"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x\n", encoding="utf-8")
            result = git(root, "check-ignore", "work/tasks/T1.md", "notes/reading/a.md", "work/code.py",
                         "tasks/T1.md", check=False)
            self.assertEqual(result.stdout.split(), ["work/tasks/T1.md", "notes/reading/a.md"])


class ReadmeConditions(unittest.TestCase):
    def readme(self):
        return " ".join(template("README.md").split())

    def test_the_first_task_is_written_only_when_nothing_was_copied(self):
        self.assertIn("`tasks/first-task.md`: only when nothing was copied from a to-do list", self.readme())
        self.assertIn("the copies are written first, numbered after the highest `T<n>` anywhere in the project",
                      self.readme())

    def test_a_claude_md_made_for_the_import_is_recorded_as_a_file_of_the_rules_piece(self):
        self.assertIn("When you make `CLAUDE.md` for it, record it as a `file` of `rules` too, beside its block",
                      self.readme())

    def test_the_settings_file_gains_what_was_asked_and_the_docs_folders_follow_the_folders_chosen(self):
        self.assertIn("Add `\"asked\": []` and append to it each question as it is answered, yes or no", self.readme())
        self.assertIn("`dirs.docs` to those of steps 5 and 6 of `SETUP.md`, plus `docs` if it exists", self.readme())

    def test_without_the_plugin_a_sessions_short_id_comes_from_its_environment(self):
        text = " ".join(template("tasks/README.md").split())
        self.assertIn("the first eight characters of `$CLAUDE_CODE_SESSION_ID`, and an agent that has no such id "
                      "writes the name it was given", text)

    def test_each_folder_made_is_recorded_outermost_first_and_one_there_before_never(self):
        self.assertIn("Record each folder you made too, one entry per level, the outermost first", self.readme())
        self.assertIn("never record a folder that was there before", self.readme())

    def test_rule_four_waits_for_the_turn_on(self):
        self.assertIn("`reporting` is on only once the piece is taken and the kit is turned on here", self.readme())
        head = template("rules/block.md").split("-->")[0]
        self.assertIn("once the kit is turned on here", head)

    def test_the_guards_path_is_written_from_the_repositorys_root(self):
        self.assertIn("the private folder's path from the repository's root", self.readme())
        self.assertIn("from this repository's root", template("two_repos/pre-commit"))


class Records(unittest.TestCase):
    def test_the_ignore_file_is_the_kits(self):
        self.assertEqual(template("ledger/gitignore.txt"), paths.GITIGNORE_TEXT)

    def test_the_settings_file_fits_its_schema_and_is_the_kits_default(self):
        text = fill(template("ledger/config.json"))
        value = json.loads(text)
        self.assertEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])
        self.assertEqual(text, config.dumps(config.default(SAMPLE["kit_version"])))

    def test_the_manifest_fits_its_schema_and_is_empty(self):
        value = json.loads(template("ledger/manifest.json"))
        self.assertEqual(support.check(value, support.load_json("schemas", "manifest.schema.json")), [])
        self.assertEqual(value["entries"], [])

    def test_the_readmes_example_entry_fits_the_manifest_schema(self):
        text = template("README.md")
        found = re.search(r"`(\{\"path\": .*?\})`", text.replace("\n   ", " "), re.S)
        self.assertIsNotNone(found)
        entry = json.loads(found.group(1).replace("YYYY-MM-DD", SAMPLE["date"]))
        value = {"v": 1, "entries": [entry]}
        self.assertEqual(support.check(value, support.load_json("schemas", "manifest.schema.json")), [])


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Guard(ProjectCase):
    def setUp(self):
        super().setUp()
        self.public = self.tmp / "public"
        self.public.mkdir()
        git(self.public, "init", "-q")
        (self.public / ".gitignore").write_text(fill(template("two_repos/gitignore-block.txt")), encoding="utf-8")
        hook = self.public / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(fill(template("two_repos/pre-commit")), encoding="utf-8")
        os.chmod(hook, 0o755)
        self.private = self.public / "private"
        self.private.mkdir()
        git(self.private, "init", "-q")
        (self.private / "plans.md").write_text("a plan\n", encoding="utf-8")
        git(self.private, "add", "plans.md")
        git(self.private, "commit", "-q", "-m", "a plan")
        (self.public / "code.py").write_text("x = 1\n", encoding="utf-8")

    def test_the_guard_is_valid_sh_and_short(self):
        text = fill(template("two_repos/pre-commit"))
        self.assertLess(len(text.splitlines()), 25)
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        result = subprocess.run(["sh", "-n"], input=text, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_commit_that_stages_the_private_repository_is_refused(self):
        git(self.public, "add", "-f", "private")
        result = git(self.public, "commit", "-q", "-m", "everything", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit refused", result.stderr)
        self.assertEqual(git(self.public, "rev-list", "--all").stdout, "")

    def test_a_commit_that_stages_a_file_under_a_plain_private_folder_is_refused(self):
        shutil.rmtree(self.private / ".git")
        git(self.public, "add", "-f", "private/plans.md", "code.py")
        result = git(self.public, "commit", "-q", "-m", "everything", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit refused", result.stderr)

    def test_a_commit_of_other_files_goes_through_and_the_private_folder_stays_ignored(self):
        git(self.public, "add", "code.py", ".gitignore")
        result = git(self.public, "commit", "-q", "-m", "code", check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("private", git(self.public, "status", "--porcelain").stdout)

    def test_the_guards_lines_above_the_first_exit_of_the_persons_own_hook_refuse_and_after_it_never_run(self):
        lines = fill(template("two_repos/pre-commit")).rstrip("\n").split("\n")
        self.assertEqual((lines[0], lines[-1]), ("#!/bin/sh", "exit 0"))
        middle = "\n".join(lines[1:-1]) + "\n"
        own = "#!/bin/sh\necho checked >/dev/null\n"
        hook = self.public / ".git" / "hooks" / "pre-commit"
        shutil.rmtree(self.private / ".git")
        git(self.public, "add", "-f", "private/plans.md")
        for text, refused in ((own + middle + "exit 0\n", True), (own + "exit 0\n" + middle, False)):
            hook.write_text(text, encoding="utf-8")
            result = git(self.public, "commit", "-q", "-m", "x", check=False)
            self.assertEqual(result.returncode != 0, refused, text)
        readme = " ".join(template("README.md").split())
        self.assertIn("without its first line and its last `exit`, above the first `exit`", readme)

    def test_no_verify_skips_the_guard_as_the_private_readme_says(self):
        self.assertIn("--no-verify", template("two_repos/private-README.md"))
        git(self.public, "add", "-f", "private")
        result = git(self.public, "commit", "-q", "--no-verify", "-m", "skipped", check=False)
        self.assertEqual(result.returncode, 0, result.stderr)


class NothingReal(unittest.TestCase):
    """No word about a real project, person or date, no home path, no id past the small range the examples use."""

    def texts(self):
        found = [p for folder in (TEMPLATES, PIECES) for p in folder.rglob("*") if p.is_file()]
        self.assertTrue(found)
        return [(p.relative_to(support.ROOT).as_posix(), p.read_text(encoding="utf-8")) for p in found]

    def test_no_date_no_home_path_and_no_high_id(self):
        shapes = [re.compile(r"\b\d{4}-\d\d-\d\d\b"), re.compile(r"/(?:Users|home)/"), re.compile(r"~/"),
                  re.compile(r"\b[TA](?:9\d|[1-9]\d{2,})\b")]
        for rel, text in self.texts():
            for shape in shapes:
                self.assertIsNone(shape.search(text), "%s: %s" % (rel, shape.pattern))

    def test_the_personal_word_lists_find_nothing(self):
        sys.path.insert(0, str(support.ROOT / "tools"))
        try:
            import scan_personal
        finally:
            sys.path.pop(0)
        (general, private, _used) = scan_personal.load_lists(support.ROOT)
        rules = general[0] + private[0]
        allows = general[1] + private[1]
        self.assertTrue(rules)
        for rel, text in self.texts():
            for number, line in enumerate(text.splitlines(), 1):
                for allow in allows:
                    line = allow.sub("", line)
                for where, expression in rules:
                    self.assertIsNone(expression.search(line), "%s:%d: %s" % (rel, number, where))
