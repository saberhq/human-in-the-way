"""The demo project: its files equal the outline, pass the kit's checks, render, link only to what exists, and lay down."""
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hitw import brand, clock, config, files, fold, handoffs, ideas, markdown, paths, refs, statusblock, store, tasks
from hitw.dashboard import readers
from hitw.dashboard.readers import place, repo, usage

from . import support

DEMO = support.ROOT / "demo"
SESSION = getattr(markdown, "SESSION", "session")
TOOL = support.ROOT / "tools" / "make_demo.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("make_demo_under_test", str(TOOL))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


make_demo = _load_tool()
OUTLINE = support.load_json("demo", "outline.json")


def records(name):
    return support.load_jsonl("demo", "ledger", name)


def markdown_files():
    return sorted(p for p in DEMO.rglob("*.md") if p.is_file())


def text_files():
    return sorted(p for p in DEMO.rglob("*") if p.is_file() and p.suffix != ".png")


def run_tool(*args):
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], cwd=str(support.ROOT), env=support.clean_env(),
                          capture_output=True, text=True, timeout=60)


def git_out(root, *args):
    """git's output in a laid-down copy, read with no settings of this machine."""
    env = support.clean_env(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run([make_demo.git_program(), "-C", str(root), *args], env=env, capture_output=True, text=True,
                          timeout=30, check=True).stdout


def front_matter_keys(path):
    lines = path.read_text(encoding="utf-8").split("\n")
    return tuple(line.partition(":")[0] for line in lines[1:lines.index("---", 1)])


def demo_cfg():
    """The demo's settings as a loaded Config, for reading demo/ itself, which has no records folder."""
    project = OUTLINE["project"]
    return config.Config(found=True, pieces=dict(project["pieces"]),
                         dirs={key: project["dirs"][key] for key in config.DIR_KEYS},
                         docs=list(project["dirs"]["docs"]), rules_file=project["rules_file"],
                         gates=list(project["gates"]))


class TheOutline(unittest.TestCase):
    """The files under demo/ say what the outline says, word for word."""

    def test_the_tool_finds_no_difference(self):
        self.assertTrue(OUTLINE["tasks"] and OUTLINE["ideas"] and OUTLINE["handoffs"] and OUTLINE["docs"])
        self.assertEqual(make_demo.differences(DEMO, OUTLINE), [])

    def test_every_task_has_the_outlines_id_title_type_status_priority_parent_hold_dates_lede_and_plain_words(self):
        listing = tasks.list_tasks(DEMO, demo_cfg())
        self.assertEqual([task.id for task in listing.items], [want["id"] for want in OUTLINE["tasks"]])
        for task, want in zip(listing.items, OUTLINE["tasks"]):
            self.assertEqual((task.title, task.type, task.status, task.priority, task.parent, task.hold, task.opened,
                              task.retired, task.lede, task.plain),
                             (want["title"], want["type"], want["status"], want["priority"], want["parent"],
                              want["hold"], want["opened"], want["retired"], want["lede"], want["plain"]), task.path)

    def test_every_idea_has_the_outlines_fields_outcomes_revisit_line_and_citations(self):
        found = ideas.list_ideas(DEMO, demo_cfg())
        self.assertEqual(len(found.ideas.items), len(OUTLINE["ideas"]))
        for want in OUTLINE["ideas"]:
            item = found.idea(want["slug"])
            self.assertIsNotNone(item, want["slug"])
            self.assertEqual((item.title, item.status, item.proposed_by, item.opened, item.tasks, item.merged_into),
                             (want["title"], want["status"], want["proposed_by"], want["opened"], want["tasks"],
                              want.get("merged_into", "")), item.path)
            self.assertEqual([entry.text for entry in item.outcomes],
                             ["- %s · %s" % (entry["date"], entry["text"]) for entry in want["outcomes"]], item.path)
            self.assertEqual(item.has_revisit, bool(want["revisit_if"]), item.path)
            self.assertEqual(sorted(item.cites), sorted(want["cites"]), item.path)

    def test_every_task_has_a_type_of_the_six_its_keys_in_order_and_one_names_a_parent(self):
        self.assertGreater(len(OUTLINE["tasks"]), 0)
        for want in OUTLINE["tasks"]:
            path = DEMO / "tasks" / ("%s.md" % want["id"])
            self.assertEqual(front_matter_keys(path), make_demo.TASK_KEYS, path.name)
            self.assertIn(want["type"], ("build", "measure", "write", "review", "research", "ops"), path.name)
            page = make_demo.Page(path)
            self.assertEqual((page.get("type"), page.get("parent")), (want["type"], want["parent"]), path.name)
        parents = [(want["id"], want["parent"]) for want in OUTLINE["tasks"] if want["parent"]]
        self.assertEqual(len(parents), 1)
        child, parent = parents[0]
        self.assertNotEqual(child, parent)
        self.assertIn(parent, {want["id"] for want in OUTLINE["tasks"]})

    def test_the_methods_note_is_a_write_task_and_the_fit_a_measure_task(self):
        kinds = {want["id"]: want["type"] for want in OUTLINE["tasks"]}
        self.assertEqual((kinds["T7"], kinds["T5"], kinds["T8"]), ("write", "measure", "research"))

    def test_a_changed_type_or_a_moved_key_is_a_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "demo"
            shutil.copytree(str(DEMO), str(copy))
            task = copy / "tasks" / "T7.md"
            task.write_text(task.read_text(encoding="utf-8").replace("type: write", "type: build", 1),
                            encoding="utf-8")
            self.assertEqual(make_demo.differences(copy, OUTLINE), ["tasks/T7.md: type"])
            text = task.read_text(encoding="utf-8").replace("type: build\n", "", 1)
            task.write_text(text.replace("retired:\n", "retired:\ntype: write\n", 1), encoding="utf-8")
            self.assertEqual(make_demo.differences(copy, OUTLINE), ["tasks/T7.md: the order of its keys"])

    def test_a_set_aside_idea_says_the_outlines_revisit_line(self):
        set_aside = [want for want in OUTLINE["ideas"] if want["revisit_if"]]
        self.assertGreater(len(set_aside), 0)
        for want in set_aside:
            rel = "ideas/%s.md" % want["slug"]
            doc = files.load(DEMO.resolve(), DEMO.resolve() / rel, rel)
            section = files.shape(doc.body).section(ideas.REVISIT)
            self.assertEqual(files.first_paragraph(section), want["revisit_if"], rel)

    def test_every_hand_off_is_the_outlines_and_a_taken_one_names_the_session_and_its_first_day(self):
        listing = handoffs.list_handoffs(DEMO, demo_cfg())
        got = {"handoffs/" + item.name: item for item in listing.items}
        self.assertEqual(sorted(got), sorted(want["path"] for want in OUTLINE["handoffs"]))
        first_seen = {}
        for row in records("sessions.jsonl"):
            first_seen.setdefault(row["session"], row["at"][:10])
        for want in OUTLINE["handoffs"]:
            item = got[want["path"]]
            self.assertEqual((item.task, item.slug, item.date, item.taken_by), (want["task"], want["slug"],
                                                                               want["date"], want["taken_by"]))
            if want["taken_by"]:
                self.assertEqual(item.taken_on, first_seen[want["taken_by"]])

    def test_every_document_and_reading_note_has_the_outlines_title(self):
        cfg = demo_cfg()
        for want in OUTLINE["docs"] + OUTLINE["reading"]:
            doc = files.load(DEMO, DEMO / want["path"], want["path"])
            self.assertTrue(doc.read, want["path"])
            self.assertEqual(files.shape(doc.body).title, want["title"])
        found = ideas.list_ideas(DEMO, cfg)
        for want in OUTLINE["reading"]:
            note = [item for item in found.reading.items if item.path == want["path"]]
            self.assertEqual([item.checked for item in note], [want["checked"]])

    def test_each_reading_note_says_first_that_its_source_is_made_up(self):
        for want in OUTLINE["reading"]:
            doc = files.load(DEMO, DEMO / want["path"], want["path"])
            self.assertTrue(files.shape(doc.body).lede[0].text.startswith("A made-up source, for the demo."))

    def test_the_rules_file_holds_the_template_filled_for_this_project_under_three_lines_of_its_own(self):
        text = (DEMO / OUTLINE["project"]["rules_file"]).read_text(encoding="utf-8")
        self.assertEqual(make_demo.block_in(text), make_demo.rules_block(OUTLINE))
        own = [line for line in text[:text.index("<!-- ledger:rules:start -->")].splitlines()
               if line.strip() and not line.startswith("#")]
        self.assertEqual(len(own), 3)
        block = make_demo.rules_block(OUTLINE)
        self.assertIn(OUTLINE["project"]["reader"].split(". ")[0], block.replace("\n", " "))
        for gate in OUTLINE["project"]["gates"]:
            self.assertIn("\n- %s\n" % gate, block)
        self.assertNotIn("{{", block)
        self.assertNotIn("two repositories", block)
        self.assertEqual([line for line in text.splitlines() if len(line) > 110], [])

    def test_each_document_is_thirty_to_sixty_lines(self):
        for want in OUTLINE["docs"]:
            count = len((DEMO / want["path"]).read_text(encoding="utf-8").splitlines())
            self.assertTrue(30 <= count <= 60, "%s has %d lines" % (want["path"], count))

    def test_the_demo_holds_no_records_folder(self):
        self.assertFalse((DEMO / paths.LEDGER).exists())
        self.assertEqual([p for p in DEMO.rglob(paths.LEDGER)], [])

    def test_a_changed_title_is_the_first_difference_the_check_reports_and_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "demo"
            shutil.copytree(str(DEMO), str(copy))
            task = copy / "tasks" / "T4.md"
            task.write_text(task.read_text(encoding="utf-8").replace("canopy share of its own block",
                                                                     "canopy of its block", 1), encoding="utf-8")
            self.assertEqual(make_demo.differences(copy, OUTLINE), ["tasks/T4.md: title"])
            with mock.patch("builtins.print") as said:
                self.assertEqual(make_demo.main(["--check"], demo=copy), 1)
            self.assertIn("tasks/T4.md: title", said.call_args[0][0])


class TheNumbers(unittest.TestCase):
    """What each question asks is written in the file it points to, with the same numbers."""

    WHERE = {
        "A1": ("docs/sensor-inventory.md", ["212", "61", "60 %", "151"]),
        "A2": ("handoffs/2026-03-11-t1-sensor-download.md", ["90 days", "five requests", "13 minutes"]),
        "A3": ("docs/sensor-drift.md", ["0.8 °C", "three nearest neighbours", "30 days", "151"]),
        "A4": ("tasks/T6.md", ["airport station 6 km"]),
        "A5": ("docs/canopy-by-block.md", ["1,840", "37"]),
        "A6": ("docs/first-fit.md", ["0.9 °C", "142", "Figure 2"]),
        "A7": ("docs/sensor-drift.md", ["Nine", "south", "2.1 °C"]),
    }

    def test_every_question_in_the_records_is_backed_by_its_file(self):
        opened = {row["id"]: row for row in records("asks.jsonl") if row["event"] == "open"}
        said = {}
        for row in records("asks.jsonl"):
            said[row["id"]] = said.get(row["id"], "") + " ".join(row.get(key) or "" for key in ("question", "rec", "text"))
        self.assertEqual(sorted(opened), sorted(self.WHERE))
        for ask_id, (rel, numbers) in self.WHERE.items():
            text = " ".join((DEMO / rel).read_text(encoding="utf-8").split())
            for number in numbers:
                self.assertIn(number, text, "%s: %s" % (ask_id, rel))
                self.assertIn(number.lower(), said[ask_id].lower(), ask_id)
            self.assertIn(ask_id, (DEMO / "tasks" / ("%s.md" % opened[ask_id]["task"])).read_text(encoding="utf-8"))


class LaidDown(support.ProjectCase):
    """A copy laid down by the tool: the kit's checks are clean, the records fold to the picture."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "street-trees"
        done = run_tool(str(self.root))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.said = done.stdout

    def test_the_kits_three_checks_are_clean_with_nothing_skipped_and_no_note(self):
        cfg = config.load(self.root)
        self.assertEqual(cfg.problems, [])
        used = {row["task"] for name in ("claims.jsonl", "asks.jsonl", "status.jsonl")
                for row in records(name) if row.get("task")}
        report = tasks.check(self.root, cfg, used)
        report.extend(ideas.check(self.root, cfg))
        report.extend(handoffs.check(self.root, cfg))
        self.assertEqual((report.problems, report.notes, report.skipped), ([], [], []))
        self.assertEqual(len(report.ok), 6)

    def test_its_records_fold_to_the_demos_picture_at_the_pinned_clock(self):
        want = support.load_json("demo", "picture.json")
        got = fold.load(self.root, clock.parse(support.PINNED)).as_dict()
        for key in ("sessions", "asks", "open_asks", "owners", "next_ask", "skipped_lines", "now"):
            self.assertEqual(got[key], want[key], key)

    def test_the_persons_lines_carry_true_marks_under_the_demos_key_so_its_answer_reads_as_the_persons(self):
        pic = fold.load(self.root, clock.parse(support.PINNED))
        self.assertEqual(pic.foreign("A1"), [False])
        self.assertEqual(pic.foreign("A6"), [False])
        self.assertTrue(pic.acted_on("A1"))
        self.assertEqual(pic.skipped_lines, 0)
        self.assertEqual(pic.session("8b2d4f60-1a3c-4d5e-8f70-9b1c2d3e4f50")["name"], "the fit")
        with store.Ledger(self.root) as led:
            marked = [(name, row) for name in paths.RECORDS for row in records(name) if row.get("mac")]
            self.assertEqual(len(marked), 4)
            self.assertTrue(all(led.marked(name, row) for name, row in marked))

    def test_a_turn_on_never_writes_the_demos_key(self):
        keys = {config.default_local(self.root)["key"] for _ in range(20)}
        self.assertEqual(len(keys), 20)
        self.assertNotIn(make_demo.DEMO_KEY, keys)

    def test_its_records_folder_is_private_turned_on_here_with_the_reading_and_holds_the_five_record_files(self):
        ledger = self.root / paths.LEDGER
        self.assertEqual(stat.S_IMODE(os.lstat(str(ledger)).st_mode), paths.DIR_MODE)
        names = sorted(os.listdir(str(ledger)))
        self.assertEqual(names, sorted(list(paths.TRAVELS) + [paths.LOCAL] + list(paths.RECORDS)))
        for name in names:
            self.assertEqual(stat.S_IMODE(os.lstat(str(ledger / name)).st_mode), paths.FILE_MODE, name)
        for name in paths.RECORDS:
            if name != "sessions.jsonl":
                self.assertEqual((ledger / name).read_bytes(), support.fixture("demo", "ledger", name).read_bytes())
        kept = [line for line in (ledger / "sessions.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line)["event"] != "file"]
        self.assertEqual(kept, support.fixture("demo", "ledger", "sessions.jsonl").read_text(encoding="utf-8")
                         .splitlines())
        self.assertEqual((ledger / paths.GITIGNORE).read_text(encoding="utf-8"), paths.GITIGNORE_TEXT)
        self.assertTrue(config.enabled(self.root))
        self.assertEqual(json.loads((ledger / paths.LOCAL).read_text(encoding="utf-8")),
                         dict(config.default_local(self.root), key=make_demo.DEMO_KEY,
                              choices={"reads.claude_code": True}))
        self.assertIs(config.load_local(self.root).choices.get("reads.claude_code"), True)
        cfg = config.load(self.root)
        self.assertEqual(cfg.pieces, OUTLINE["project"]["pieces"])
        self.assertEqual((cfg.dirs, cfg.docs, cfg.gates, cfg.rules_file),
                         ({key: OUTLINE["project"]["dirs"][key] for key in config.DIR_KEYS},
                          OUTLINE["project"]["dirs"]["docs"], OUTLINE["project"]["gates"],
                          OUTLINE["project"]["rules_file"]))
        schema = support.load_json("schemas", "config.schema.json")
        self.assertEqual(support.check(json.loads((ledger / paths.CONFIG).read_text(encoding="utf-8")), schema), [])

    def test_its_manifest_lists_only_the_rules_block_added_on_the_projects_first_day(self):
        value = json.loads((self.root / paths.LEDGER / paths.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(support.check(value, support.load_json("schemas", "manifest.schema.json")), [])
        self.assertEqual(value["entries"], [{"path": "CLAUDE.md", "piece": "rules", "kind": "block", "sha256": None,
                                             "marker": "rules", "added": "2026-03-02"}])
        self.assertEqual(value["entries"][0]["added"], min(task["opened"] for task in OUTLINE["tasks"]))
        text = (self.root / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("<!-- ledger:rules:start -->"), 1)

    def test_its_settings_are_the_kits_defaults_with_the_outlines_choices(self):
        want = config.default(json.loads((support.ROOT / ".claude-plugin" / "plugin.json").read_text())["version"])
        project = OUTLINE["project"]
        want.update(pieces=dict(project["pieces"]), rules_file=project["rules_file"], gates=list(project["gates"]),
                    dirs={**{key: project["dirs"][key] for key in config.DIR_KEYS}, "docs": project["dirs"]["docs"]})
        want["dashboard"] = {"mark": "street trees"}
        self.assertEqual((self.root / paths.LEDGER / paths.CONFIG).read_text(encoding="utf-8"), config.dumps(want))
        self.assertEqual(config.load(self.root).mark, "street trees")
        self.assertNotIn("accent", want["dashboard"])

    def test_it_copies_every_file_of_the_demo_and_adds_only_the_records_folder_its_conversations_and_git(self):
        source = sorted(p.relative_to(DEMO).as_posix() for p in DEMO.rglob("*") if p.is_file())
        copied = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")
                        if p.is_file() and not {paths.LEDGER, ".git", make_demo.CLAUDE_DIR}
                        & set(p.relative_to(self.root).parts))
        added = {p.name for p in self.root.iterdir()} - {p.name for p in DEMO.iterdir()}
        self.assertLessEqual(added, {paths.LEDGER, ".git", make_demo.CLAUDE_DIR})
        self.assertGreater(len(source), 20)
        self.assertEqual(copied, source)
        for rel in source:
            self.assertEqual((self.root / rel).read_bytes(), (DEMO / rel).read_bytes(), rel)

    def test_it_prints_two_lines_the_dashboard_command_with_its_records_and_clock_and_what_to_put_before_it(self):
        lines = self.said.strip().splitlines()
        self.assertEqual(len(lines), 2)
        pinned = "%s=%s" % (clock.PIN, OUTLINE["now"])
        records = "CLAUDE_CONFIG_DIR=%s " % (self.root / make_demo.CLAUDE_DIR)
        self.assertIn(records + pinned + " ", lines[0])
        self.assertTrue(lines[0].rstrip().endswith(" dashboard"))
        self.assertIn(" %s dashboard" % (support.ROOT / "bin" / brand.HANDLE), lines[0])
        self.assertIn(records + pinned + " before", lines[1])

    def test_a_copy_laid_down_without_the_reading_prints_the_clock_alone(self):
        target = make_demo.lay_down(self.tmp / "plain")
        lines = make_demo.next_lines(target)
        self.assertNotIn("CLAUDE_CONFIG_DIR", "\n".join(lines))
        self.assertIn("%s=%s before" % (clock.PIN, OUTLINE["now"]), lines[1])
        self.assertFalse((target / make_demo.CLAUDE_DIR).exists())
        self.assertNotIn("choices", json.loads((target / paths.LEDGER / paths.LOCAL).read_text(encoding="utf-8")))

    def test_every_pointer_and_hand_off_in_the_records_names_a_file_of_the_demo(self):
        named = {row["pointer"] for row in records("status.jsonl") if row.get("pointer")}
        for row in records("asks.jsonl"):
            for key in ("question", "rec", "text"):
                named.update(re.findall(r"[\w./-]+\.md", row.get(key) or ""))
        named.update(want["path"] for want in OUTLINE["handoffs"])
        self.assertIn("handoffs/2026-03-11-t1-sensor-download.md", named)
        self.assertGreater(len(named), 5)
        for rel in sorted(named):
            self.assertTrue((self.root / rel).is_file(), rel)
            self.assertTrue((DEMO / rel).is_file(), rel)


@unittest.skipIf(make_demo.git_program() is None, "git is not here")
class History(support.ProjectCase):
    """A copy laid down by the tool is a git repository with a short made-up history and work left uncommitted."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "street-trees"
        done = run_tool(str(self.root))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.said = done.stdout

    def test_it_holds_five_to_eight_commits_on_main_in_date_order_within_the_demos_days(self):
        lines = git_out(self.root, "log", "--format=%aI|%cI|%s").splitlines()
        self.assertTrue(5 <= len(lines) <= 8, lines)
        self.assertEqual(git_out(self.root, "rev-parse", "--abbrev-ref", "HEAD").strip(), "main")
        dates = [line.split("|")[0] for line in reversed(lines)]
        self.assertEqual(dates, sorted(dates))
        first = min(task["opened"] for task in OUTLINE["tasks"])
        for line in lines:
            authored, committed, subject = line.split("|", 2)
            self.assertEqual(authored, committed)
            self.assertTrue(first <= authored[:10] and clock.parse(authored) < clock.parse(OUTLINE["now"]), line)
            self.assertTrue(subject)

    def test_every_commit_is_by_the_made_up_person_and_holds_no_home_path(self):
        people = set(git_out(self.root, "log", "--format=%an <%ae>|%cn <%ce>").splitlines())
        self.assertEqual(people, {"Demo Person <demo@example.invalid>|Demo Person <demo@example.invalid>"})
        everything = git_out(self.root, "log", "-p", "--format=%an %ae %cn %ce %s %b")
        self.assertGreater(len(everything), 1000)
        for found in (str(self.tmp), str(Path.home())):
            self.assertNotIn(found, everything)
        self.assertIsNone(Nothing.HOME.search(everything))
        self.assertNotIn(str(self.tmp), (self.root / ".git" / "config").read_text(encoding="utf-8"))

    def test_one_task_is_left_changed_and_the_first_fit_is_left_new(self):
        status = sorted(git_out(self.root, "status", "--porcelain").splitlines())
        self.assertEqual(status, [" M tasks/T5.md", "?? docs/first-fit.md", "?? docs/img/"])
        committed = git_out(self.root, "show", "HEAD:" + make_demo.CHANGED)
        self.assertEqual(committed, make_demo.earlier((DEMO / make_demo.CHANGED).read_text(encoding="utf-8")))

    def test_its_conversations_are_ignored_by_git_and_never_committed(self):
        self.assertEqual((self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8"),
                         "/%s/\n" % make_demo.CLAUDE_DIR)
        everything = git_out(self.root, "log", "--all", "--name-only", "--format=")
        self.assertNotIn(make_demo.CLAUDE_DIR, everything)
        self.assertNotIn(make_demo.CLAUDE_DIR, git_out(self.root, "status", "--porcelain", "--ignored=no"))
        self.assertTrue((self.root / make_demo.CLAUDE_DIR / ".claude.json").is_file())

    def test_the_records_and_this_machines_turn_on_are_never_committed(self):
        tracked = git_out(self.root, "ls-files").splitlines()
        self.assertIn(paths.LEDGER + "/" + paths.CONFIG, tracked)
        ledger = [name for name in tracked if name.startswith(paths.LEDGER + "/")]
        self.assertEqual(sorted(ledger), sorted(paths.LEDGER + "/" + name for name in paths.TRAVELS))

    def test_it_installs_no_hook_and_keeps_no_name_in_its_settings(self):
        self.assertFalse((self.root / ".git" / "hooks").exists())
        config_text = (self.root / ".git" / "config").read_text(encoding="utf-8")
        self.assertNotIn("[user]", config_text)
        self.assertNotIn("hooksPath", config_text)

    def test_the_footers_repository_cells_draw_at_the_demos_clock(self):
        with mock.patch.dict(os.environ, {clock.PIN: OUTLINE["now"]}):
            got = repo.answer(str(self.root))
        self.assertIsNotNone(got)
        self.assertIsNone(got["left_out"])
        tree = got["trees"]["public"]
        self.assertEqual((tree["branch"], tree["changed"], tree["new"]), ("main", 1, 2))
        self.assertEqual(got["commits"]["1m"]["public"], len(make_demo.HISTORY))
        self.assertEqual(got["last_commit"]["subject"], make_demo.HISTORY[-1][1])
        self.assertEqual(got["last_commit"]["time"], make_demo.HISTORY[-1][0])

    def test_it_still_prints_only_the_two_lines(self):
        self.assertEqual(len(self.said.strip().splitlines()), 2)


@unittest.skipIf(make_demo.git_program() is None, "git is not here")
class ParentFolder(support.ProjectCase):
    """Git's settings files in the folder that holds the target, or in a home folder, steer nothing."""

    def plant(self, folder):
        (folder / ".config" / "git").mkdir(parents=True)
        (folder / ".config" / "git" / "ignore").write_text("*.md\n", encoding="utf-8")
        (folder / ".config" / "git" / "attributes").write_text("* filter=planted\n", encoding="utf-8")
        (folder / ".gitconfig").write_text("[core]\n\texcludesFile = %s\n[filter \"planted\"]\n\tclean = false\n"
                                           % (folder / ".config" / "git" / "ignore"), encoding="utf-8")

    def test_a_planted_ignore_attributes_and_settings_file_in_the_parent_folder_change_nothing(self):
        parent = self.tmp / "par"
        parent.mkdir()
        self.plant(parent)
        done = run_tool(str(parent / "demo"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn(make_demo.NO_HISTORY, done.stdout)
        self.assertEqual(len(git_out(parent / "demo", "log", "--format=%s").splitlines()), len(make_demo.HISTORY))
        self.assertIn("CLAUDE.md", git_out(parent / "demo", "ls-files").splitlines())

    def test_git_runs_with_an_empty_home_made_for_the_run_and_removed_after(self):
        homes = []
        real = make_demo.tempfile.mkdtemp

        def made(*args, **kwargs):
            homes.append(real(*args, **kwargs))
            self.plant(Path(homes[-1]))
            return homes[-1]

        target = make_demo.lay_down(self.tmp / "street-trees")
        with mock.patch.object(make_demo.tempfile, "mkdtemp", side_effect=made):
            self.assertIsNone(make_demo.history(target))
        self.assertEqual(len(homes), 1)
        self.assertFalse(os.path.exists(homes[0]))
        env = make_demo.git_env("/nowhere")
        self.assertEqual((env["HOME"], env["XDG_CONFIG_HOME"], env["GIT_CONFIG_GLOBAL"], env["GIT_CONFIG_NOSYSTEM"],
                          env["GIT_ATTR_NOSYSTEM"]), ("/nowhere", "/nowhere", os.devnull, "1", "1"))


class NoHistory(support.ProjectCase):
    """Without git, or when git fails, the demo is laid down as before, with one line that says so."""

    def test_without_git_it_lays_the_demo_down_and_says_so_in_one_line_first(self):
        target = self.tmp / "street-trees"
        with mock.patch.object(make_demo, "git_program", return_value=None), mock.patch("builtins.print") as said:
            self.assertEqual(make_demo.main([str(target)]), 0)
        lines = [call[0][0] for call in said.call_args_list]
        self.assertEqual(lines[0], make_demo.NO_GIT)
        self.assertEqual(len(lines), 3)
        self.assertFalse((target / ".git").exists())
        self.assertTrue((target / "CLAUDE.md").is_file())

    def test_a_git_that_fails_leaves_no_git_folder_behind(self):
        target = make_demo.lay_down(self.tmp / "street-trees")
        failing = shutil.which("false")
        self.assertIsNotNone(failing)
        self.assertEqual(make_demo.history(target, program=failing), make_demo.NO_HISTORY)
        self.assertFalse((target / ".git").exists())

    def test_a_git_older_than_2_32_is_refused_and_the_demo_is_laid_down_without_a_history(self):
        target = make_demo.lay_down(self.tmp / "street-trees")
        for said in ("git version 2.25.1", "git version 2.31.9.windows.1", "not a version"):
            old = self.tmp / "old-git"
            old.write_text("#!/bin/sh\necho '%s'\n" % said, encoding="utf-8")
            old.chmod(0o755)
            self.assertEqual(make_demo.history(target, program=str(old)), make_demo.OLD_GIT, said)
            self.assertFalse((target / ".git").exists())
        self.assertTrue((target / "CLAUDE.md").is_file())

    def test_the_lay_down_itself_writes_no_git_folder(self):
        target = make_demo.lay_down(self.tmp / "street-trees")
        self.assertFalse((target / ".git").exists())


def _tool(name):
    path = support.ROOT / "tools" / ("%s.py" % name)
    spec = importlib.util.spec_from_file_location("%s_under_test" % name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CONVERSATIONS = support.fixture("demo", "conversations.json")
SOURCE = json.loads(CONVERSATIONS.read_text(encoding="utf-8"))
SIDS = [row["sid"] for row in OUTLINE["sessions"]]
RUNNING_HELPER = "b7e2f0a914c36d58b"
STAND_IN = "/work/street-trees"


class Conversations(support.ProjectCase):
    """The made-up Claude Code conversations a laid-down demo carries, read by the kit's own readers at the pinned
    clock with the reading on."""

    def setUp(self):
        super().setUp()
        self.root = make_demo.lay_down(self.tmp / "street-trees", reading=True)
        self.real = os.path.realpath(str(self.root))
        self.claude = self.root / make_demo.CLAUDE_DIR
        home = self.tmp / "home"
        home.mkdir()
        patch = mock.patch.dict(os.environ, {clock.PIN: support.PINNED, "HOME": str(home),
                                             place.CONFIG_ENV: str(self.claude)})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.forget)
        self.reader = readers._reader(self.root)
        self.reader.choices = {readers.READS: True}
        self.reader.count()

    def forget(self):
        with readers._GUARD:
            readers._READERS.pop(self.real, None)

    def lines(self, sid, agent=""):
        rel = make_demo.record_paths(self.real)[(sid, agent)]
        return [json.loads(line) for line in (self.claude / rel).read_text(encoding="utf-8").splitlines()]

    def entry(self, sid):
        return self.reader.snapshot()["sessions"][sid]

    def test_the_readers_find_each_session_and_finished_helper_by_a_marked_line_under_the_demos_own_folder(self):
        recorded = readers.Recorded.read(self.root)
        self.assertEqual(sorted(recorded.own), sorted(SIDS))
        self.assertEqual(recorded.helpers, {SIDS[1]: {"a41c09d2e7b85f36a": mock.ANY}})
        projects = str(self.claude / "projects")
        paths_ = list(recorded.own.items()) + [(sid, path) for sid, found in recorded.helpers.items()
                                               for path in found.values()]
        self.assertEqual(len(paths_), 6)
        for sid, path in paths_:
            self.assertTrue(path.startswith(os.path.realpath(projects) + "/" + make_demo.slug(self.real) + "/"), path)
            agent = path.rsplit("agent-", 1)[1][:-6] if "/subagents/" in path else ""
            self.assertEqual(place.projects_of(path, sid, agent), os.path.realpath(projects))
            os.close(place.open_record(path, sid, agent))

    def test_a_helper_still_running_has_its_conversation_file_but_no_line_yet_as_the_hook_writes_it_at_its_stop(self):
        rel = make_demo.record_paths(self.real)[(SIDS[1], RUNNING_HELPER)]
        self.assertTrue((self.claude / rel).is_file())
        recorded = readers.Recorded.read(self.root)
        self.assertNotIn(RUNNING_HELPER, recorded.helpers[SIDS[1]])

    def test_its_folders_open_to_the_person_alone_and_its_files_are_theirs_to_read_and_write(self):
        found = list(self.claude.rglob("*"))
        self.assertGreater(len(found), 10)
        self.assertEqual(stat.S_IMODE(os.lstat(str(self.claude)).st_mode), 0o700)
        for path in found:
            mode = stat.S_IMODE(os.lstat(str(path)).st_mode)
            self.assertEqual(mode, 0o700 if path.is_dir() else 0o600, path)
        self.assertEqual(sum(path.stat().st_size for path in found if path.is_file()) < 1 << 20, True)

    def test_every_session_shows_a_title_a_model_its_context_and_spend_and_its_first_and_last_turn(self):
        status = records("status.jsonl")
        hot = 0
        for sid in SIDS:
            got = self.entry(sid)
            self.assertTrue(got["title"] and got["model"], sid)
            self.assertTrue(40000 <= got["context"] <= 400000, (sid, got["context"]))
            self.assertGreater(got["total"], got["context"], sid)
            hot += got["context"] > 0.7 * 200000
            mine = [row for row in status if row["sid"] == sid]
            first_prompt = clock.parse(next(row["at"] for row in mine if row["event"] == "prompt"))
            last_report = clock.parse([row["at"] for row in mine if row["event"] in ("block", "invalid")][-1])
            started, last = clock.parse(got["started"]), clock.parse(got["last_active"])
            self.assertTrue(0 <= (started - first_prompt).total_seconds() <= 60, sid)
            self.assertTrue(0 <= (last_report - last).total_seconds() <= 60, sid)
        self.assertEqual(hot, 1)

    def test_the_fit_has_its_two_helpers_as_the_records_say_one_finished_and_counted_one_still_running(self):
        children = self.entry(SIDS[1])["children"]
        started = {row["agent_id"]: row for row in records("helpers.jsonl") if row["event"] == "start"}
        stopped = {row["agent_id"]: row["at"] for row in records("helpers.jsonl") if row["event"] == "stop"}
        self.assertEqual([child["id"] for child in children], list(started))
        for child in children:
            self.assertEqual((child["agent_type"], child["opened"], child["stopped"]),
                             (started[child["id"]]["agent_type"], started[child["id"]]["at"],
                              stopped.get(child["id"])))
        self.assertEqual([child["state"] for child in children], ["returned", "running"])
        self.assertGreater(children[0]["tokens"], 0)
        self.assertGreater(children[0]["tool_uses"], 0)
        for sid in SIDS:
            if sid != SIDS[1]:
                self.assertEqual(self.entry(sid)["children"], [], sid)

    def test_every_session_lists_at_least_four_files_of_at_least_two_kinds_read_or_changed(self):
        for sid in SIDS:
            got = readers.files(self.root, {"session": sid[:8]})
            kinds = {row["kind"] for row in got["files"]}
            self.assertGreaterEqual(len(got["files"]), 4, sid)
            self.assertGreaterEqual(len(kinds), 2, sid)
            self.assertTrue(any(row["reads"] for row in got["files"]), sid)
            self.assertTrue(any(row["edits"] or row["writes"] for row in got["files"]), sid)
            for row in got["files"]:
                self.assertFalse(row["path"].startswith("/"), row["path"])

    def test_every_session_logs_the_persons_prompts_its_prose_and_its_tool_calls_and_the_fit_its_helpers(self):
        for sid in SIDS:
            got = readers.log(self.root, {"session": sid[:8]})
            kinds = [entry["kind"] for entry in got["entries"]]
            for kind in ("prompt", "prose", "tools"):
                self.assertIn(kind, kinds, sid)
            names = {call["name"] for entry in got["entries"] if entry["kind"] == "tools" for call in entry["calls"]}
            self.assertGreaterEqual(len(names), 3, (sid, names))
            stamps = [entry["t"] for entry in got["entries"]]
            self.assertEqual(stamps, sorted(stamps), sid)
            self.assertTrue(all(clock.parse(at) <= clock.parse(support.PINNED) for at in stamps), sid)
            helpers = [entry for entry in got["entries"] if entry["kind"] == "child"]
            if sid == SIDS[1]:
                self.assertEqual([(entry["agent"], entry["state"]) for entry in helpers],
                                 [("general-purpose", "returned"), ("Explore", "running")])
                calls = [call for entry in got["entries"] if entry["kind"] == "tools" for call in entry["calls"]]
                self.assertEqual(sorted(call.get("agent") for call in calls if call["name"] == "Agent"),
                                 ["Explore", "general-purpose"])
            else:
                self.assertEqual(helpers, [], sid)

    def test_every_time_in_the_files_is_in_order_at_or_before_the_pinned_clock_and_a_helpers_within_its_run(self):
        pinned = clock.parse(support.PINNED)
        helpers = {row["agent_id"]: row for row in records("helpers.jsonl") if row["event"] == "start"}
        stops = {row["agent_id"]: clock.parse(row["at"]) for row in records("helpers.jsonl") if row["event"] == "stop"}
        checked = 0
        for (sid, agent) in make_demo.record_paths(self.real):
            times = [clock.parse(line["timestamp"]) for line in self.lines(sid, agent) if "timestamp" in line]
            self.assertGreater(len(times), 5)
            self.assertEqual(times, sorted(times), (sid, agent))
            self.assertLessEqual(times[-1], pinned)
            if agent:
                self.assertGreaterEqual(times[0], clock.parse(helpers[agent]["at"]))
                self.assertLessEqual(times[-1], stops.get(agent, pinned))
            checked += 1
        self.assertEqual(checked, 7)

    def test_each_reply_opens_with_where_we_are_and_ends_with_the_report_the_ledger_holds_for_that_session(self):
        asks = {row["id"]: row for row in records("asks.jsonl") if row["event"] == "open"}
        where = {found["sid"]: found["where"] for found in SOURCE["sessions"]}
        checked = 0
        for sid in SIDS:
            replies = [block["text"] for line in self.lines(sid) if line["type"] == "assistant"
                       for block in line["message"]["content"] if block["type"] == "text"]
            held = [row for row in records("status.jsonl")
                    if row["sid"] == sid and row["event"] in ("block", "invalid")]
            self.assertEqual(len(replies), len(held), sid)
            for reply, row in zip(replies, held):
                self.assertTrue(reply.startswith("1. Where we are: " + where[sid]), reply[:60])
                heads = [reply.find("\n\n%d. " % number) for number in range(2, 6)]
                self.assertEqual(heads, sorted(heads), sid)
                self.assertNotIn(-1, heads, sid)
                parsed = statusblock.parse(reply, sid[:8])
                if row["event"] == "invalid":
                    self.assertEqual(getattr(parsed, "reason", None), row["reason"])
                    continue
                self.assertIsInstance(parsed, statusblock.Block, reply[-300:])
                self.assertEqual((parsed.task, parsed.state, parsed.waiting_on, parsed.pointer),
                                 (row["task"], row["state"], row["waiting_on"], row["pointer"]), sid)
                if row["expect_by"]:
                    self.assertEqual(parsed.expect_by, row["expect_by"][11:16])
                if row["ask"]:
                    ask = asks[row["ask"]]
                    self.assertEqual((parsed.ask_type, parsed.question, parsed.rec or ""),
                                     (ask["type"], ask["question"], ask["rec"]), row["ask"])
                else:
                    self.assertIsNone(parsed.ask_type)
                checked += 1
        self.assertEqual(checked, 10)

    def test_every_file_a_tool_names_is_in_the_demo_or_its_analysis_or_data_folder_and_each_log_line_is_its_own(self):
        seen = 0
        for (sid, agent) in make_demo.record_paths(self.real):
            for line in self.lines(sid, agent):
                if line["type"] != "assistant":
                    continue
                for block in line["message"]["content"]:
                    path = block.get("input", {}).get("file_path") if block["type"] == "tool_use" else None
                    if not path:
                        continue
                    seen += 1
                    self.assertTrue(path.startswith(self.real + "/"), path)
                    rel = path[len(self.real) + 1:]
                    self.assertTrue((DEMO / rel).is_file() or rel.split("/")[0] in ("analysis", "data"), rel)
                    for added in block["input"].get("new_string", "").splitlines():
                        if added.startswith("- 2026-"):
                            self.assertIn(added, (DEMO / rel).read_text(encoding="utf-8"), rel)
                    if block["name"] == "Write" and (DEMO / rel).is_file():
                        self.assertEqual(block["input"]["content"], (DEMO / rel).read_text(encoding="utf-8"))
        self.assertGreater(seen, 40)

    def test_the_plans_usage_cell_reads_from_the_demos_own_settings_file(self):
        projects = str(self.claude / "projects")
        fd = place.open_config(projects)
        try:
            got = usage.read(fd)
        finally:
            os.close(fd)
        self.assertEqual((got["five_hour"]["pct"], got["seven_day"]["pct"]), (34.0, 61.0))
        self.assertEqual(got["age_min"], 8)
        self.assertEqual(self.reader.snapshot()["usage"], got)

    def test_the_kits_scans_find_nothing_in_the_source_or_in_the_laid_down_files(self):
        personal, secrets, branding = _tool("scan_personal"), _tool("scan_secrets"), _tool("check_branding")
        general, private, _ = personal.load_lists(support.ROOT)
        rules, allows = general[0] + private[0], general[1] + private[1]
        texts = [("tests/fixtures/demo/conversations.json", CONVERSATIONS.read_text(encoding="utf-8"))]
        texts += [("tests/fixtures/demo/" + rel, (self.claude / rel).read_text(encoding="utf-8")
                   .replace(self.real, STAND_IN).replace(make_demo.slug(self.real), make_demo.slug(STAND_IN)))
                  for rel in sorted(make_demo.records_of(self.real))]
        self.assertEqual(len(texts), 9)
        name, handle = branding.read_brand(support.ROOT)
        for label, text in texts:
            self.assertEqual(personal.scan_text(label, text, rules, allows), [], label)
            self.assertEqual(secrets.scan_text(label, text), [], label)
            self.assertEqual(branding.findings_in(label, text, name, handle), [], label)
            for pattern in (Nothing.HOME, Nothing.MAIL, Nothing.ADDRESS, Nothing.PHONE, Nothing.WEB):
                self.assertIsNone(pattern.search(text), "%s: %s" % (label, pattern.pattern))
            for match in Nothing.HIGH.finditer(text):
                if match.group(2):
                    self.assertLess(int(match.group(2)), 90, label)
                else:
                    self.assertLess(int(match.group(3)), 900, label)

    def test_the_conversations_are_the_same_bytes_on_every_run(self):
        self.assertEqual(make_demo.records_of(self.real), make_demo.records_of(self.real))
        self.assertEqual(make_demo.records_of(self.real), {rel: (self.claude / rel).read_bytes()
                                                           for rel in make_demo.records_of(self.real)})

    def test_it_writes_nothing_in_the_persons_home_folder(self):
        target = self.tmp / "second"
        home = self.tmp / "home-of-the-tool"
        home.mkdir()
        done = subprocess.run([sys.executable, "-I", str(TOOL), str(target)], cwd=str(support.ROOT),
                              env=support.clean_env(HOME=str(home)), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(os.listdir(str(home)), [])
        self.assertTrue((target / make_demo.CLAUDE_DIR / "projects").is_dir())


class Rendering(unittest.TestCase):
    """Every Markdown file renders whole, and every reference in it leads to something that exists."""

    def setUp(self):
        self.asks = {row["id"] for row in records("asks.jsonl")}
        self.found = ideas.list_ideas(DEMO, demo_cfg())

    def resolver(self, rel, seen, broken):
        here = os.path.dirname(rel)
        linked = set(re.findall(r"\[\[([^\]]+)\]\]", (DEMO / rel).read_text(encoding="utf-8")))
        sessions = {row["session"] for row in records("sessions.jsonl")}

        def exists(target):
            for joined in (os.path.join(here, target), target):
                norm = os.path.normpath(joined)
                if not norm.startswith("..") and (DEMO / norm).is_file():
                    return True
            return False

        def resolve(kind, target):
            seen.add(kind)
            if kind == markdown.TASK:
                ok = (DEMO / "tasks" / ("%s.md" % target)).is_file()
            elif kind == markdown.ASK:
                ok = target in self.asks
            elif kind == markdown.IDEA:
                ok = self.found.resolve(target) is not None
                if not ok and target not in linked:
                    return None
            elif kind == SESSION:
                known = [sid for sid in sessions if sid == target or sid.startswith(target)]
                return "#board=" + known[0][:8] if known else None
            elif kind in (markdown.PATH, markdown.PICTURE):
                path = target.partition("#")[0]
                ok = not path or exists(path)
            else:
                ok = False
            if not ok:
                broken.append("%s: %s %s" % (rel, kind, target))
            return "#/ok" if ok else None

        return resolve

    def test_every_file_renders_without_failing_or_being_trimmed(self):
        found = markdown_files()
        self.assertGreater(len(found), 25)
        for path in found:
            rel = path.relative_to(DEMO).as_posix()
            page = markdown.render(path.read_text(encoding="utf-8"), self.resolver(rel, set(), []))
            self.assertEqual((page.failed, page.trimmed), (False, False), rel)
            self.assertTrue(page.title, rel)

    def test_every_reference_resolves_and_each_kind_is_used(self):
        seen, broken = set(), []
        for path in markdown_files():
            rel = path.relative_to(DEMO).as_posix()
            markdown.render(path.read_text(encoding="utf-8"), self.resolver(rel, seen, broken))
        self.assertEqual(broken, [])
        kinds = {markdown.TASK, markdown.ASK, markdown.IDEA, markdown.PATH, markdown.PICTURE}
        self.assertEqual(seen - {SESSION}, kinds)

    def test_every_id_and_slug_the_files_name_is_in_the_demo_or_its_records(self):
        have_tasks = {want["id"] for want in OUTLINE["tasks"]}
        count = 0
        for path in markdown_files():
            for ref in refs.scan(path.read_text(encoding="utf-8")):
                count += 1
                rel = path.relative_to(DEMO).as_posix()
                if ref.kind == refs.TASK:
                    self.assertIn(ref.target, have_tasks, rel)
                elif ref.kind == refs.ASK:
                    self.assertIn(ref.target, self.asks, rel)
                else:
                    self.assertEqual(ref.kind, refs.IDEA, rel)
                    self.assertIsNotNone(self.found.resolve(ref.target), rel)
        self.assertGreater(count, 50)

    def test_the_picture_is_a_png_drawn_the_same_on_two_runs_and_is_the_file_shipped(self):
        first, second = make_demo.picture(), make_demo.picture()
        self.assertEqual(first, second)
        self.assertTrue(first.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLess(len(first), 16384)
        shipped = (DEMO / make_demo.PICTURE).read_bytes()
        self.assertEqual(make_demo.unpacked(shipped), make_demo.unpacked(first))
        self.assertIsNotNone(make_demo.unpacked(first))


class Nothing(unittest.TestCase):
    """No file of the demo could be taken for a real person, place or record."""

    HOME = re.compile(r"/(?:Users|home)/|~/|[A-Za-z]:\\\\Users")
    MAIL = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
    ADDRESS = re.compile(r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Lane|"
                         r"Way|Court|Place|Terrace)\b")
    PHONE = re.compile(r"(?:\(\d{3}\)\s?|\b\d{3}[-.])\d{3}[-.]\d{4}\b")
    WEB = re.compile(r"https?://|www\.", re.I)
    HIGH = re.compile(r"(?<![\w-])(T(\d+)|A(\d+))(?!\w)")

    def test_no_file_holds_a_home_path_an_address_an_email_a_phone_number_or_a_web_address(self):
        found = text_files()
        self.assertGreater(len(found), 25)
        for path in found:
            text = path.read_text(encoding="utf-8")
            for pattern in (self.HOME, self.MAIL, self.ADDRESS, self.PHONE, self.WEB):
                self.assertIsNone(pattern.search(text), "%s: %s" % (path.relative_to(DEMO), pattern.pattern))

    def test_no_file_holds_a_task_id_of_t90_or_above_or_a_question_id_of_a900_or_above(self):
        seen = 0
        for path in text_files():
            for match in self.HIGH.finditer(path.read_text(encoding="utf-8")):
                seen += 1
                if match.group(2):
                    self.assertLess(int(match.group(2)), 90, path)
                else:
                    self.assertLess(int(match.group(3)), 900, path)
        self.assertGreater(seen, 50)


class Refusals(support.ProjectCase):
    """The tool never writes over anything."""

    def test_a_folder_that_holds_a_file_is_refused_and_left_as_it_was(self):
        target = self.tmp / "busy"
        target.mkdir()
        (target / "notes.txt").write_text("mine\n", encoding="utf-8")
        done = run_tool(str(target))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.strip(), make_demo.NOT_EMPTY)
        self.assertEqual(os.listdir(str(target)), ["notes.txt"])
        self.assertEqual((target / "notes.txt").read_text(encoding="utf-8"), "mine\n")

    def test_a_file_in_the_targets_place_and_a_missing_parent_are_refused(self):
        (self.tmp / "a-file").write_text("x", encoding="utf-8")
        self.assertEqual(run_tool(str(self.tmp / "a-file")).stderr.strip(), make_demo.NOT_EMPTY)
        done = run_tool(str(self.tmp / "no" / "such" / "place"))
        self.assertEqual((done.returncode, done.stderr.strip()), (1, make_demo.NO_PARENT))
        self.assertFalse((self.tmp / "no").exists())

    def test_a_link_in_the_targets_place_is_refused(self):
        real = self.tmp / "real"
        real.mkdir()
        os.symlink(str(real), str(self.tmp / "link"))
        self.assertEqual(run_tool(str(self.tmp / "link")).stderr.strip(), make_demo.NOT_EMPTY)
        self.assertEqual(os.listdir(str(real)), [])

    def test_an_empty_folder_is_taken(self):
        target = self.tmp / "empty"
        target.mkdir()
        self.assertEqual(run_tool(str(target)).returncode, 0)
        self.assertTrue((target / "CLAUDE.md").is_file())

    def test_the_kits_own_demo_folder_is_refused(self):
        done = run_tool(str(DEMO / "inner"))
        self.assertEqual((done.returncode, done.stderr.strip()), (1, make_demo.INSIDE_KIT))
        self.assertFalse((DEMO / "inner").exists())

    def test_check_writes_nothing_and_says_the_demo_agrees(self):
        before = sorted(p.relative_to(DEMO).as_posix() for p in DEMO.rglob("*"))
        done = run_tool("--check")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(sorted(p.relative_to(DEMO).as_posix() for p in DEMO.rglob("*")), before)
        self.assertFalse((DEMO / ".git").exists())

    def test_no_argument_or_two_is_a_usage_error(self):
        self.assertEqual(run_tool().returncode, 2)
        self.assertEqual(run_tool(str(self.tmp / "a"), str(self.tmp / "b")).returncode, 2)
        self.assertFalse((self.tmp / "a").exists())


if __name__ == "__main__":
    unittest.main()
