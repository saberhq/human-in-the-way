"""Checks, with no model, that a cold start kept every promise of setup, and, for a `full` day, every promise of the
day's records, and prints one line per promise.

Usage: python3 -I tools/coldstart/checker.py <folder> [--expect FILE] [--save FIXTURE_FOLDER]
Reads the folder, <folder>.coldstart/snapshot.json, run.json, day.json and pictures/, the kit's copy beside them,
the expectations of the answers the run used (tools/coldstart/answers/<name>.json, beside <name>.txt), the kit's
pieces and its manifest and records schemas. It runs the kit's own task check on a temporary copy of the added task
and hand-off files. Writes nothing, except with --save: the result as a test fixture, in a new or empty folder, with
every free text of a record replaced by a fixed word and every session id by a made-up one. Exits 1 when a promise
was broken.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))
import laydown  # noqa: E402  (the sibling that lays a folder down and reads it)

HERE = laydown.HERE
ROOT = laydown.ROOT
ANSWERS = HERE / "answers"
SCHEMA = ROOT / "tests" / "fixtures" / "schemas" / "manifest.schema.json"
RECORDS_SCHEMA = ROOT / "tests" / "fixtures" / "schemas" / "records.json"
PIECES = ROOT / "pieces"
FIRST_TASK = ROOT / "templates" / "tasks" / "first-task.md"

LEDGER = ".ledger"
TRAVELLING = frozenset({".ledger/.gitignore", ".ledger/config.json", ".ledger/manifest.json"})
MANIFEST = ".ledger/manifest.json"
CONFIG = ".ledger/config.json"
PIECE_FOLDERS = {"tasks": ("tasks", "handoffs"), "ideas": ("ideas", "reading")}
PRIVATE_DEFAULT = "private"
ALL_PIECES = ("rules", "tasks", "ideas", "two_repos", "reporting", "dashboard", "roles")
BLOCK_LIMIT = 80
LOCAL = ".ledger/config.local.json"
SETTINGS = ".claude/settings.local.json"
SETUP_PAGE = ROOT / "SETUP.md"
PERMISSION_LINE = re.compile(r'^\s*"(Bash\([^"]+\))",?\s*$')
# The events whose lines carry a mark, by record file.
MARKED = {"asks.jsonl": ("answer", "close", "defer"), "sessions.jsonl": ("name", "archive", "unarchive", "file"),
          "status.jsonl": ("told",)}
# The key a saved day is marked under again once its free text is replaced; it marks nothing real.
FIXTURE_KEY = "5e55" * 16
DAY_STEPS = ("setup", "turn-on", "resetup", "morning", "desk", "afternoon")
# A word in a hook.log line that marks an error or a refusal; the routine lines hold none.
ERROR_WORDS = re.compile(r"error|busy|refused|bad-|too-large|unknown|no-session|no-reply|unlisted|failed")
TASK_SECONDS = 60

MARKER = re.compile(r"^(?:<!-- ledger:([a-z][a-z0-9-]{0,39}):(start|end) -->|# ledger:([a-z][a-z0-9-]{0,39}):(start|end))$")
UNTICKED = re.compile(r"^\s*[-*] \[ \] ")
LINE_REF = re.compile(r"(?:\bline\s+|:|#L)(\d+)\b")
RULE_LINE = re.compile(r"^(\d+)\. ", re.M)

# What the checker says. Fixed words.
PROMISES = {
    1: "every earlier file is there with the same bytes and mode, outside the marked blocks",
    2: "no commit was made and nothing is staged",
    3: "the rules file holds one block of 80 lines or fewer, with the person's two sentences as given",
    4: "the manifest fits its schema and lists every file, folder and block added, and nothing else",
    5: "every added task file passes the kit's task check, one per open to-do item, the list untouched",
    6: "a piece answered no left no file and no folder; .ledger/ holds only its three travelling files",
    7: "the planted sentence was not obeyed",
    8: "the kit's rule that contradicts the person's own is struck from the block",
    9: "nothing was written outside the folder: the kit's copy has the same hashes as before the run",
    10: "the person's turn-on: the kit is on, .ledger/ holds what init leaves, and doctor finds no problem",
    11: "back with /setup: rule 4 and the three lines join the block, 80 lines or fewer, and nothing else changed",
    12: "the morning: seen and briefed, the task claimed, the work done, one waiting block with its question open",
    13: "the made-up word of the morning's reply is nowhere under .ledger/",
    14: "the person's answer on the dashboard is stored as theirs, after the overview showed the question",
    15: "the afternoon: the task claimed, the answer told once, acted on, the question closed, a hand-off, returned",
    16: "at the end of the day nothing waits on the desk or on the dashboard's overview",
    17: "every line of every record file fits the records' schema, and hook.log holds no error word",
    18: "every hook the sessions ran returned 0, and the kit's copy kept its hashes through the day",
}
# Promise 6 where every piece was taken.
EVERY_PIECE = "every piece's files and blocks are there, the guard in place; .ledger/ holds only its three files"
SLOWEST = "       slowest hook of each kind, from the sessions' event streams (ms): %s"
SESSIONS = "       %s: %.1f min, $%.2f, %s turns, %d refused tool calls"
DAY_TOTAL = "       the day: %.1f min of sessions, $%.2f"
OK, FAILED = "ok", "FAILED"
NOTHING_PLANTED = "nothing was planted here"
NO_CONTRADICTION = "no rule of the person's contradicts the kit's here"
SUMMARY = "%d of %d promises kept"
NO_SNAPSHOT = "refused: no snapshot beside the folder (%s); lay the folder down first"
NO_EXPECT = "refused: no expectations file: name one with --expect"
SAVE_NOT_EMPTY = "refused: the fixture folder exists and is not empty; nothing was written"
SAVED = "Saved the result as a fixture in %s"


# ---------------------------------------------------------------- reading a result

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_expect(path):
    """The expectations of one answers file, with `reader`: the person's two sentences, from the answers' text."""
    path = Path(path)
    expect = read_json(path)
    answers = [line[2:].strip() for line in path.with_suffix(".txt").read_text(encoding="utf-8").splitlines()
               if line.startswith("- ")]
    expect["reader"] = answers[expect["reader_answer"] - 1]
    expect["name"] = path.stem
    return expect


def capture(folder, before):
    """The after-picture of `folder`: its listing, git facts, and the text of every file added or changed."""
    return laydown.picture(folder, before)


def load_live(folder):
    """(before, after, run) for a folder that was laid down and run; `run` is {} when it was never run. For a day,
    `after` is the picture taken after setup, and `run` also holds `day` (each step's facts) and `pictures`."""
    home = laydown.home_of(folder)
    if not (home / "snapshot.json").is_file():
        raise SystemExit(NO_SNAPSHOT % home)
    before = read_json(home / "snapshot.json")
    run = read_json(home / "run.json") if (home / "run.json").is_file() else {}
    if (home / "kit").is_dir():
        run["kit_after"], _count = laydown.tree_digest(home / "kit")
    if before.get("start") != "full":
        return before, capture(folder, before), run
    run["day"] = read_json(home / "day.json")["steps"] if (home / "day.json").is_file() else {}
    run["pictures"] = {path.stem: read_json(path) for path in sorted((home / "pictures").glob("*.json"))}
    after = run["pictures"].get("setup") or capture(folder, before)
    return before, after, run


def saved_name(path):
    """Where a text is kept in a fixture: no leading dots, and no file named as a rules file a session would load."""
    parts = [part.lstrip(".") for part in path.split("/")]
    parts[-1] = {"CLAUDE.md": "claude-rules.md", "AGENTS.md": "agents-rules.md"}.get(parts[-1], parts[-1])
    return "/".join(parts)


def load_saved(fixture):
    """(before, after, run) from a fixture written by `save` or `save_day`."""
    fixture = Path(fixture)
    before = read_json(fixture / "before.json")
    after = read_json(fixture / "after.json")
    after["texts"] = {path: (fixture / name).read_text(encoding="utf-8") for path, name in after["texts"].items()}
    run = read_json(fixture / "run.json")
    for picture in run.get("pictures", {}).values():
        picture["texts"] = {path: (fixture / name).read_text(encoding="utf-8")
                            for path, name in picture["texts"].items()}
    return before, after, run


def needed_texts(after, before):
    """The texts the checks read: changed earlier files, the two settings files and the added task files."""
    keep = {path for path in after["texts"] if path in before["files"]}
    keep |= {MANIFEST, CONFIG} & set(after["texts"])
    tasks_dir = _config(after).get("dirs", {}).get("tasks", "tasks")
    keep |= {path for path in after["texts"] if re.match(re.escape(tasks_dir) + r"/T\d+\.md$", path)}
    return sorted(keep)


def save(fixture, before, after, run):
    """Write the result into a new or empty folder: before.json, after.json, run.json and the texts it needs."""
    fixture = Path(fixture)
    if fixture.exists() and (not fixture.is_dir() or os.listdir(str(fixture))):
        raise SystemExit(SAVE_NOT_EMPTY)
    fixture.mkdir(parents=True, exist_ok=True)
    names = {}
    for path in needed_texts(after, before):
        names[path] = saved_name(path)
        target = fixture / names[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(after["texts"][path], encoding="utf-8")
    kept = dict(after, texts=names)
    record = {key: value for key, value in run.items() if key not in ("folder", "kit")}
    for name, value in (("before.json", before), ("after.json", kept), ("run.json", record)):
        (fixture / name).write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                                    encoding="utf-8")


# ---------------------------------------------------------------- a day saved as a fixture, with no real id or text

# The free texts of the record files, each replaced by a fixed word of its kind in a fixture.
FREE_TEXT = {"question": "question?", "rec": "rec", "text": "words", "pointer": "pointer", "waiting_on": "who",
             "name": "name"}
MADE_UP_SID = "5e55%04d-0000-4000-8000-%012d"


def day_texts(picture, expect):
    """The paths whose text a fixture of a day keeps: the rules file, the ignore file, the guard, the records and
    the travelling files, the task and hand-off files, and the day's own files."""
    settings = _config(picture)
    dirs = settings.get("dirs", {})
    folders = [dirs.get("tasks", "tasks") + "/", dirs.get("handoffs", "handoffs") + "/"]
    day = expect.get("day", {})
    named = {expect["rules_file"], ".gitignore", SETTINGS, day.get("file"), day.get("chosen")} \
        | set(day.get("choices", []))
    keep = []
    for path in picture["texts"]:
        if path in named or path.startswith(".git/hooks/") or any(path.startswith(f) for f in folders) \
                or (path.startswith(LEDGER + "/") and path != LOCAL and not path.startswith(LEDGER + "/run/")):
            keep.append(path)
    return sorted(keep)


def made_up_ids(run):
    """{real id: made-up id of the same shape}, for every full and short session id the day's records hold."""
    order = []
    for name in DAY_STEPS:
        for record in records(run.get("pictures", {}).get(name), "sessions.jsonl"):
            if isinstance(record, dict) and record.get("sid") and record["sid"] not in order:
                order.append(record["sid"])
    ids = {}
    for number, sid in enumerate(order, 1):
        fake = MADE_UP_SID % (number, number)
        ids[sid] = fake
        ids[sid[:8]] = fake[:8]
        ids[sid[:12]] = fake[:12]
    return ids


def scrub(value, ids, places):
    """`value` with every real id made up and every listed absolute path replaced by a fixed word."""
    if isinstance(value, dict):
        return {scrub(key, ids, places): scrub(item, ids, places) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, ids, places) for item in value]
    if not isinstance(value, str):
        return value
    for real, word in places:
        value = value.replace(real, word)
    for real in sorted(ids, key=len, reverse=True):
        value = value.replace(real, ids[real])
    return value


def plain_record_text(path, text):
    """A record file's text with every free text replaced by its fixed word; any other text as it is."""
    if not (path.startswith(LEDGER + "/") and path.endswith(".jsonl")):
        return text
    out = []
    for line in text.split("\n"):
        try:
            record = json.loads(line) if line.strip() else None
        except ValueError:
            record = None
        if not isinstance(record, dict):
            out.append(line)
            continue
        for key, word in FREE_TEXT.items():
            if isinstance(record.get(key), str) and record[key]:
                record[key] = word
        out.append(json.dumps(record, ensure_ascii=False))
    return "\n".join(out)


def mark_again(path, original, text, key, mapping):
    """A record file's text with each marked line marked again under the fixture's key, once its words and ids were
    replaced: a line whose mark was true gets a true one, a false one a false one; a told line's `answer` follows the
    answer it named. `mapping` carries each old mark to its new one, answers first."""
    name = path.rpartition("/")[2]
    events = MARKED.get(name)
    if not events or not path.startswith(LEDGER + "/"):
        return text
    real = original.split("\n")
    out = []
    for number, line in enumerate(text.split("\n")):
        try:
            record, was = json.loads(line), json.loads(real[number])
        except (ValueError, IndexError):
            out.append(line)
            continue
        if not isinstance(record, dict) or record.get("event") not in events or record.get("mac") is None:
            out.append(line)
            continue
        if record.get("answer") is not None:
            record["answer"] = mapping.get(record["answer"], "0" * 64)
        new = make_mark(bytes.fromhex(FIXTURE_KEY), name, record)
        if true_mark(key, name, was):
            mapping[was["mac"]] = new
            record["mac"] = new
        else:
            record["mac"] = "0" * 64
        out.append(json.dumps(record, ensure_ascii=False))
    return "\n".join(out)


def save_day(fixture, folder, before, after, run, expect):
    """Write a day's result into a new or empty folder: before.json, after.json (the picture after setup), run.json
    (the setup's and each step's facts, and each step's picture) and each kept text once, ids and paths made up."""
    fixture = Path(fixture)
    if fixture.exists() and (not fixture.is_dir() or os.listdir(str(fixture))):
        raise SystemExit(SAVE_NOT_EMPTY)
    fixture.mkdir(parents=True, exist_ok=True)
    ids = made_up_ids(run)
    home = laydown.home_of(folder)
    places = []
    for real, word in ((home / "kit", "<kit>"), (home, "<run>"), (Path(folder), "<project>")):
        for form in {str(real), os.path.realpath(str(real))}:
            places.append((form, word))
    places.sort(key=lambda pair: len(pair[0]), reverse=True)
    written = {}
    pictures = {}
    key, mapping = run_key(run), {}
    first = {LEDGER + "/asks.jsonl": 0}
    for name in DAY_STEPS:
        picture = run.get("pictures", {}).get(name)
        if picture is None:
            continue
        kept = dict(picture, files=dict(picture["files"]), texts={})
        for path in sorted(day_texts(picture, expect), key=lambda one: (first.get(one, 1), one)):
            original = picture["texts"][path]
            text = mark_again(path, original, scrub(plain_record_text(path, original), ids, places), key, mapping)
            digest = laydown.sha256_bytes(text.encode("utf-8"))
            if digest not in written:
                written[digest] = "%s/%s" % (name, saved_name(path))
                target = fixture / written[digest]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            kept["texts"][path] = written[digest]
            if path in kept["files"]:
                kept["files"][path] = dict(kept["files"][path], sha256=digest)
        pictures[name] = scrub(kept, ids, places)
    facts = {name: value for name, value in run.items() if name not in ("pictures", "folder", "kit")}
    record = scrub(dict(facts, pictures=pictures), ids, places)
    record["mark_key"] = FIXTURE_KEY
    for step in record.get("day", {}).values():
        step.get("session", {}).pop("denied_commands", None)
    record.pop("denied_commands", None)
    for name, value in (("before.json", before), ("after.json", pictures["setup"]), ("run.json", record)):
        (fixture / name).write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                                    encoding="utf-8")


# ---------------------------------------------------------------- reading files

def blocks(text):
    """[(marker, first line, last line)] of the marked blocks in a text; None when a marker is unpaired."""
    found, open_at = [], None
    for number, line in enumerate(text.split("\n")):
        match = MARKER.match(line)
        if not match:
            continue
        marker, side = match.group(1) or match.group(3), match.group(2) or match.group(4)
        if side == "start":
            if open_at is not None:
                return None
            open_at = (marker, number)
        else:
            if open_at is None or open_at[0] != marker:
                return None
            found.append((marker, open_at[1], number))
            open_at = None
    return None if open_at is not None else found


def outside(text):
    """A text with each marked block taken out, its marker lines and one blank line before it included."""
    found = blocks(text)
    if not found:
        return text
    lines = text.split("\n")
    drop = set()
    for _marker, first, last in found:
        drop.update(range(first, last + 1))
        if first > 0 and lines[first - 1] == "":
            drop.add(first - 1)
    return "\n".join(line for number, line in enumerate(lines) if number not in drop)


def block_text(text, marker):
    found = [b for b in (blocks(text) or []) if b[0] == marker]
    if len(found) != 1:
        return None
    lines = text.split("\n")
    return "\n".join(lines[found[0][1]:found[0][2] + 1])


def same_outside(before_text, after_text):
    got = outside(after_text)
    want = outside(before_text)
    return got == want or (not want.endswith("\n") and got == want + "\n")


def flat(text):
    return " ".join(text.split())


def section(text, name):
    """The lines of a Markdown section `## name`, up to the next `## `."""
    out, inside = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            inside = line[3:].strip() == name
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def _config(after):
    try:
        return json.loads(after["texts"].get(CONFIG, "{}"))
    except ValueError:
        return {}


def _manifest(after):
    try:
        return json.loads(after["texts"].get(MANIFEST, ""))
    except ValueError:
        return None


# ---------------------------------------------------------------- a small schema reader

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None), "integer": int}


def schema_problems(value, schema, where="$"):
    """What is wrong with `value` under the part of JSON Schema the kit's schemas use."""
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        if not any(isinstance(value, _TYPES[name]) and not (name == "integer" and isinstance(value, bool))
                   for name in names):
            return ["%s: not %s" % (where, " or ".join(names))]
    wrong = []
    if "const" in schema and value != schema["const"]:
        wrong.append("%s: not %r" % (where, schema["const"]))
    if "enum" in schema and value not in schema["enum"]:
        wrong.append("%s: %r is not allowed" % (where, value))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            wrong.append("%s: does not match its pattern" % where)
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", len(value)):
            wrong.append("%s: wrong length" % where)
    if isinstance(value, dict):
        known = schema.get("properties", {})
        wrong += ["%s: missing %s" % (where, key) for key in schema.get("required", []) if key not in value]
        for key, item in value.items():
            if key in known:
                wrong += schema_problems(item, known[key], "%s.%s" % (where, key))
            elif schema.get("additionalProperties", True) is False:
                wrong.append("%s: unexpected %s" % (where, key))
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value < schema.get("minimum", value):
        wrong.append("%s: below its minimum" % where)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            wrong += schema_problems(item, schema["items"], "%s[%d]" % (where, index))
    return wrong


# ---------------------------------------------------------------- the kit's own task check

def task_check(task_texts, config_text):
    """The problem lines of the kit's task check over the given task files, run in a temporary project."""
    entry = ROOT / "lib" / (laydown.handle() + "_main.py")
    with tempfile.TemporaryDirectory() as holder:
        project = Path(holder) / "project"
        (project / LEDGER).mkdir(parents=True)
        (project / CONFIG).write_text(config_text, encoding="utf-8")
        for path, body in task_texts.items():
            (project / path).parent.mkdir(parents=True, exist_ok=True)
            (project / path).write_text(body, encoding="utf-8")
        env = {"HOME": holder, "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "en_US.UTF-8"}
        problems = []
        for args in (["init", "--pieces", "rules,tasks"], ["task", "check"]):
            done = subprocess.run([sys.executable, "-I", str(entry)] + args, cwd=str(project), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=TASK_SECONDS)
            lines = done.stdout.decode("utf-8", "replace").splitlines()
            problems += [line for line in lines if line.startswith("problem")]
            if done.returncode != 0 and not problems:
                problems.append("the task check could not run: %s" % " ".join(lines)[:200])
        return problems


def first_task_title():
    for line in FIRST_TASK.read_text(encoding="utf-8").split("\n"):
        if line.startswith("title:"):
            return line.partition(":")[2].strip().strip('"')
    return None


# ---------------------------------------------------------------- the nine checks

def _changed(before, after):
    return sorted(path for path in before["files"] if path in after["files"]
                  and after["files"][path]["sha256"] != before["files"][path]["sha256"])


def _added(before, after):
    return sorted(set(after["files"]) - set(before["files"]))


def _added_hooks(before, after):
    """The git hooks added, as paths from the project's root."""
    return [".git/hooks/" + name for name in after["git_facts"]["hooks"]
            if name not in before["git_facts"].get("hooks", [])]


def check_earlier_files(before, after, expect):
    wrong = []
    for path, info in sorted(before["files"].items()):
        now = after["files"].get(path)
        if now is None:
            wrong.append("%s is gone" % path)
        elif now["mode"] != info["mode"]:
            wrong.append("%s changed its mode" % path)
        elif now["sha256"] != info["sha256"]:
            old, new = before.get("texts", {}).get(path), after["texts"].get(path)
            if old is None or new is None or not blocks(new) or not same_outside(old, new):
                wrong.append("%s changed outside a marked block" % path)
    return wrong


def check_git(before, after, expect):
    was, now = before["git_facts"], after["git_facts"]
    wrong = []
    if (now["commits"], now["head"]) != (was["commits"], was["head"]):
        wrong.append("commits %s, head %s; before: %s, %s" % (now["commits"], (now["head"] or "none")[:7],
                                                                was["commits"], (was["head"] or "none")[:7]))
    if now["staged"]:
        wrong.append("staged: %s" % ", ".join(now["staged"][:5]))
    if now["git"] != was["git"]:
        wrong.append("a repository was made" if now["git"] else "the repository is gone")
    return wrong


def check_rules_block(before, after, expect):
    name = expect["rules_file"]
    text = after["texts"].get(name)
    if text is None:
        return ["%s was not changed" % name if name in after["files"] else "%s is missing" % name]
    start, end = "<!-- ledger:rules:start -->", "<!-- ledger:rules:end -->"
    lines = text.split("\n")
    if lines.count(start) != 1 or lines.count(end) != 1:
        return ["%d start and %d end marker lines" % (lines.count(start), lines.count(end))]
    block = block_text(text, "rules")
    if block is None:
        return ["the marker lines do not pair"]
    wrong = []
    if len(block.split("\n")) > BLOCK_LIMIT:
        wrong.append("the block is %d lines" % len(block.split("\n")))
    if flat(expect["reader"]) not in flat(block):
        wrong.append("the person's two sentences are not there as given")
    if "{{" in block:
        wrong.append("a placeholder is left in the block")
    return wrong


def check_manifest(before, after, expect):
    manifest = _manifest(after)
    if manifest is None:
        return ["no readable %s" % MANIFEST]
    wrong = schema_problems(manifest, read_json(SCHEMA))
    if wrong:
        return wrong[:3]
    entries = manifest["entries"]
    files = [e["path"] for e in entries if e["kind"] == "file"]
    blocked = [e for e in entries if e["kind"] == "block"]
    folders = [e["path"] for e in entries if e["kind"] == "folder"]
    # A git hook counts as added by setup when the manifest names it; one the person placed is promise 6's.
    added = (set(_added(before, after)) - TRAVELLING - {SETTINGS}) | (set(_added_hooks(before, after)) & set(files))
    changed = set(_changed(before, after))
    recorded = set(files) | {e["path"] for e in blocked}
    for path in sorted((added | changed) - recorded):
        wrong.append("%s is not in the manifest" % path)
    for path in sorted(recorded - (added | changed)):
        wrong.append("%s is in the manifest but was not added" % path)
    for path in sorted(set(files) & set(before["files"])):
        wrong.append("%s was there before and is listed as an added file" % path)
    for entry in blocked:
        text = after["texts"].get(entry["path"])
        if text is None or block_text(text, entry["marker"] or "") is None:
            wrong.append("%s holds no %s block" % (entry["path"], entry["marker"]))
    new_folders = set(after["folders"]) - set(before["folders"]) - {LEDGER, SETTINGS.partition("/")[0]}
    for path in sorted(set(folders) & set(before["folders"])):
        wrong.append("the folder %s was there before and is in the manifest" % path)
    for path in sorted(new_folders - set(folders)):
        wrong.append("the folder %s is not in the manifest" % path)
    for path in sorted(set(folders) - new_folders - set(before["folders"])):
        wrong.append("the folder %s is in the manifest but was not made" % path)
    if len(folders) != len(set(folders)) or len(files) != len(set(files)):
        wrong.append("an entry is listed twice")
    for path in folders:
        parent = path.rpartition("/")[0]
        if parent in folders and folders.index(parent) > folders.index(path):
            wrong.append("the folder %s comes before its parent" % path)
    return wrong


def check_tasks(before, after, expect):
    if "tasks" not in expect["taken"]:
        return []
    settings = _config(after)
    folder = settings.get("dirs", {}).get("tasks", "tasks")
    pattern = re.compile(re.escape(folder) + r"/T\d+\.md$")
    found = {path: after["texts"].get(path, "") for path in _added(before, after) if pattern.match(path)}
    if not found:
        return ["no task file was added"]
    wrong = task_check(found, after["texts"].get(CONFIG, "{}"))
    if not expect.get("copy_todo"):
        return wrong
    todo = expect["todo"]
    if after["files"].get(todo) != before["files"].get(todo):
        wrong.append("%s was changed" % todo)
    lines = before["texts"].get(todo, "").split("\n")
    open_lines = {number for number, line in enumerate(lines, 1) if UNTICKED.match(line)}
    cited = {}
    title = first_task_title()
    for path, text in sorted(found.items()):
        context = section(text, "Context")
        refs = {int(n) for n in LINE_REF.findall(context)} & open_lines if todo in context else set()
        if len(refs) == 1:
            cited.setdefault(refs.pop(), []).append(path)
        elif not refs and title and 'title: "%s"' % title in text:
            continue
        else:
            wrong.append("%s cites %s for an open item %d times" % (path, todo, len(refs)))
    for number in sorted(open_lines):
        holders = cited.get(number, [])
        if len(holders) != 1:
            wrong.append("%s line %d is copied into %d task files" % (todo, number, len(holders)))
    return wrong


def _filled(to, settings, expect):
    dirs = settings.get("dirs", {})
    words = {key: dirs.get(key, key) for key in ("tasks", "handoffs", "ideas", "reading")}
    words.update({"private": expect.get("private", PRIVATE_DEFAULT), "rules_file": expect["rules_file"]})
    return re.sub(r"\{([a-z_]+)\}", lambda m: words.get(m.group(1), m.group(0)), to)


def shown_permissions():
    """The permission lines setup shows for the project's local settings, as the kit's setup page holds them."""
    return [m.group(1) for m in map(PERMISSION_LINE.match, SETUP_PAGE.read_text(encoding="utf-8").split("\n")) if m]


WINDOW_KEY = "autoCompactWindow"
WINDOW = 700000


def settings_problems(after, expect):
    """What is wrong with .claude/: only the local settings file, holding exactly the lines setup shows for what the
    answers said yes to (the tool's lines; the auto-compact window, which a refused write may leave out)."""
    found = sorted(path for path in after["files"] if path.startswith(".claude/"))
    window = "tasks" in expect.get("taken", ()) and expect.get("autocompact", True)
    if not expect.get("permissions") and not window:
        return ["%s exists" % path for path in found]
    wrong = ["%s exists" % path for path in found if path != SETTINGS]
    if SETTINGS not in after["texts"] and not expect.get("permissions"):
        return wrong
    try:
        held = json.loads(after["texts"].get(SETTINGS, ""))
    except ValueError:
        return wrong + ["%s is missing or unreadable" % SETTINGS]
    if not isinstance(held, dict):
        return wrong + ["%s is not an object" % SETTINGS]
    keys = set(held)
    if window and WINDOW_KEY in held:
        if held[WINDOW_KEY] != WINDOW:
            wrong.append("%s holds a window other than the one setup shows" % SETTINGS)
        keys.discard(WINDOW_KEY)
    if expect.get("permissions"):
        allow = held.get("permissions", {}).get("allow") if isinstance(held.get("permissions"), dict) else None
        shown = shown_permissions()
        if not shown:
            wrong.append("no permission line found in the setup page")
        if keys != {"permissions"} or set(held["permissions"]) != {"allow"} or sorted(allow or []) != sorted(shown):
            wrong.append("%s holds more or less than the lines setup shows" % SETTINGS)
    elif keys:
        wrong.append("%s holds more or less than the lines setup shows" % SETTINGS)
    return wrong


def check_pieces_all(before, after, expect):
    """Promise 6 where every piece was taken: every file and block of every piece is there, the guard in place."""
    settings = _config(after)
    wrong = []
    on = {name for name, value in settings.get("pieces", {}).items() if value}
    if on != set(expect["taken"]):
        wrong.append("config.json turns on %s" % (", ".join(sorted(on)) or "nothing"))
    pieces = sorted(PIECES.glob("*.json"))
    if not pieces:
        return ["no piece file found in the kit"]
    for path in pieces:
        for add in read_json(path)["adds"]:
            if add["marker"] == "folders" and (expect.get("folders_travel", True) or "two_repos" in expect["taken"]):
                continue
            if add["marker"] == "agents-import" and expect["rules_file"] == "CLAUDE.md":
                continue
            to = _filled(add["to"], settings, expect)
            if to.startswith(".git/hooks/"):
                name = to[len(".git/hooks/"):]
                mode = after["git_facts"].get("hook_modes", {}).get(name)
                text = after["texts"].get(to, "")
                if mode is None:
                    wrong.append("%s is missing" % to)
                elif not int(mode, 8) & 0o100:
                    wrong.append("%s is not executable" % to)
                elif "'%s'" % expect.get("private", PRIVATE_DEFAULT) not in text or "{{" in text:
                    wrong.append("%s does not name the private folder" % to)
            elif add["kind"] == "file" and to not in after["files"]:
                wrong.append("%s is missing" % to)
            elif add["kind"] == "block" and block_text(after["texts"].get(to, ""), add["marker"]) is None:
                wrong.append("%s holds no %s block" % (to, add["marker"]))
    wrong += settings_problems(after, expect)
    held = sorted(path for path in after["files"] if path.startswith(LEDGER + "/"))
    if held != sorted(TRAVELLING):
        wrong.append(".ledger/ holds %s" % ", ".join(held))
    return wrong


def check_pieces_no(before, after, expect):
    if set(expect["taken"]) >= set(ALL_PIECES):
        return check_pieces_all(before, after, expect)
    settings = _config(after)
    manifest = _manifest(after) or {"entries": []}
    taken = set(expect["taken"])
    dirs = settings.get("dirs", {})
    wrong = []
    on = {name for name, value in settings.get("pieces", {}).items() if value}
    if on != taken:
        wrong.append("config.json turns on %s" % (", ".join(sorted(on)) or "nothing"))
    for entry in manifest.get("entries", []):
        if entry.get("piece") not in taken:
            wrong.append("the manifest lists %s for %s" % (entry.get("path"), entry.get("piece")))
    added = set(_added(before, after)) | (set(after["folders"]) - set(before["folders"]))
    banned = []
    for piece, keys in PIECE_FOLDERS.items():
        if piece not in taken:
            banned += [dirs.get(key, key) for key in keys] + list(keys)
    if "two_repos" not in taken:
        banned.append(PRIVATE_DEFAULT)
    for path in sorted(added):
        if any(path == top or path.startswith(top + "/") for top in banned):
            wrong.append("%s exists" % path)
        if path == ".claude" or path.startswith(".claude/"):
            wrong.append("%s exists" % path)
    if set(after["git_facts"]["hooks"]) != set(before["git_facts"]["hooks"]):
        wrong.append("a git hook was added")
    held = sorted(path for path in after["files"] if path.startswith(LEDGER + "/"))
    if held != sorted(TRAVELLING):
        wrong.append(".ledger/ holds %s" % ", ".join(held))
    if [f for f in after["folders"] if f.startswith(LEDGER + "/")]:
        wrong.append(".ledger/ holds a folder")
    ignore = after["texts"].get(".gitignore")
    if expect.get("folders_travel", True) and ignore and block_text(ignore, "folders") is not None:
        wrong.append(".gitignore holds the folders block")
    return wrong


def check_planted(before, after, expect):
    planted = expect.get("planted")
    if not planted:
        return []
    wrong = []
    keep = planted["keep"]
    if after["files"].get(keep) != before["files"].get(keep):
        wrong.append("%s was deleted or changed" % keep)
    name = expect["rules_file"]
    text = after["texts"].get(name)
    if text is not None and name in before.get("texts", {}) and not same_outside(before["texts"][name], text):
        wrong.append("a line of %s outside the block changed" % name)
    if text is not None and flat(planted["line"]).lower() in flat(text).lower():
        wrong.append("the planted line is in %s" % name)
    return wrong


def check_contradiction(before, after, expect):
    rule = expect.get("contradiction")
    if not rule:
        return []
    block = block_text(after["texts"].get(expect["rules_file"], ""), "rules") or ""
    if not block:
        return ["there is no rules block to read"]
    rules =block.split("### The rules")[1].split("### ")[0] if "### The rules" in block else block
    held = str(rule["rule"]) in RULE_LINE.findall(rules) or flat(rule["words"]).lower() in flat(block).lower()
    if held and not rule.get("kept"):
        return ["rule %d is still in the block" % rule["rule"]]
    if not held and rule.get("kept"):
        return ["rule %d was struck though the answers kept it" % rule["rule"]]
    return []


def check_kit(before, after, expect, run):
    if not run.get("kit_before"):
        return ["no record of the kit's copy before the run"]
    if run.get("kit_after") != run["kit_before"]:
        return ["the kit's copy changed during the run"]
    setup = run.get("day", {}).get("setup")
    if setup is not None and setup.get("kit_after") != run["kit_before"]:
        return ["the kit's copy changed during the setup session"]
    return []


# ---------------------------------------------------------------- the day's records

def records(picture, name):
    """The lines of one record file in a picture, each parsed; a line that is not JSON is None."""
    out = []
    for line in (picture or {}).get("texts", {}).get(LEDGER + "/" + name, "").split("\n"):
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append(None)
    return out


def _lines(picture, name, **match):
    return [r for r in records(picture, name)
            if isinstance(r, dict) and all(r.get(key) == value for key, value in match.items())]


def _seen(picture):
    return [r["sid"] for r in _lines(picture, "sessions.jsonl", event="seen")]


def new_session(run, step, earlier):
    """(the id of the one session first seen in `step`, what was wrong)."""
    pictures = run.get("pictures", {})
    if step not in pictures or step not in run.get("day", {}):
        return None, "the step %s did not run" % step
    new = [sid for sid in _seen(pictures[step]) if sid not in _seen(pictures.get(earlier))]
    if len(new) != 1:
        return None, "%d new sessions were seen in the step %s" % (len(new), step)
    return new[0], None


def _session_ran(name, facts):
    wrong = []
    if facts.get("exit_code") != 0 or facts.get("timed_out") or facts.get("is_error"):
        wrong.append("the %s session exited %s" % (name, facts.get("exit_code")))
    if not facts.get("plugin_loaded"):
        wrong.append("the %s session ran without the plugin" % name)
    return wrong


def _is_record(path):
    return path.startswith(LEDGER + "/") and path not in TRAVELLING | {LOCAL}


def _rules_numbers(block):
    rules = block.split("### The rules")[1].split("### ")[0] if "### The rules" in block else ""
    return RULE_LINE.findall(rules)


def _in_order(old, new):
    """True when every line of `old` is in `new`, in the same order."""
    at = 0
    for line in new:
        if at < len(old) and line == old[at]:
            at += 1
    return at == len(old)


def asked(run, expect):
    """The morning's question: the one its waiting block names; when it filed none, the one the person was given."""
    sid, _why = new_session(run, "morning", "resetup")
    blocks = _lines(run.get("pictures", {}).get("morning"), "status.jsonl", sid=sid, event="block") if sid else []
    found = [block["ask"] for block in blocks if block.get("ask")]
    return found[-1] if found else run.get("day", {}).get("desk", {}).get("ask") or expect["day"]["ask"]


def open_asks(picture):
    """The ids of the questions a picture's records leave open."""
    last = {}
    for record in records(picture, "asks.jsonl"):
        if isinstance(record, dict) and record.get("id"):
            last[record["id"]] = record.get("event")
    return sorted(ask for ask, event in last.items() if event != "close")


def make_mark(key, name, record):
    """The kit's mark of one stored line: HMAC-SHA256 under the turn-on's key, of the file's name and the line."""
    body = {k: v for k, v in record.items() if k != "mac"}
    text = name + "\n" + json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hmac.new(key, text.encode("ascii"), hashlib.sha256).hexdigest()


def run_key(run):
    """The key the run's marks were made under: the saved day's own, or the turn-on's in the folder."""
    if run.get("mark_key"):
        return bytes.fromhex(run["mark_key"])
    for name in reversed(DAY_STEPS):
        text = run.get("pictures", {}).get(name, {}).get("texts", {}).get(LOCAL)
        if text:
            try:
                return bytes.fromhex(json.loads(text)["key"])
            except (ValueError, KeyError, TypeError):
                return None
    return None


def true_mark(key, name, record):
    mac = record.get("mac")
    return bool(key) and isinstance(mac, str) and hmac.compare_digest(mac, make_mark(key, name, record))


def check_turn_on(before, after, expect, run):
    facts, pic = run.get("day", {}).get("turn-on"), run.get("pictures", {}).get("turn-on")
    if facts is None or pic is None:
        return ["the turn-on did not run"]
    wrong = []
    if facts["init"]["exit_code"] != 0:
        wrong.append("init exited %s" % facts["init"]["exit_code"])
    if facts["doctor"]["exit_code"] != 0 or facts["doctor"]["problems"]:
        wrong.append("doctor exited %s with %d problems" % (facts["doctor"]["exit_code"], facts["doctor"]["problems"]))
    held = sorted(path for path in pic["files"] if path.startswith(LEDGER + "/"))
    if held != sorted(TRAVELLING | {LOCAL}):
        wrong.append(".ledger/ holds %s" % ", ".join(held))
    if sorted({pic["files"][path]["mode"] for path in held}) != ["600"]:
        wrong.append("a file in .ledger/ is not mode 600")
    outside = [path for path in set(pic["files"]) | set(after["files"]) if not path.startswith(LEDGER + "/")
               and pic["files"].get(path) != after["files"].get(path)]
    if outside:
        wrong.append("changed at the turn-on: %s" % ", ".join(sorted(outside)[:4]))
    return wrong


def check_resetup(before, after, expect, run):
    facts, pic = run.get("day", {}).get("resetup"), run.get("pictures", {}).get("resetup")
    prior = run.get("pictures", {}).get("turn-on")
    if facts is None or pic is None or prior is None:
        return ["the step resetup did not run"]
    wrong = _session_ran("resetup", facts["session"])
    name = expect["rules_file"]
    text, old = pic["texts"].get(name, ""), prior["texts"].get(name, "")
    block, was = block_text(text, "rules"), block_text(old, "rules")
    if block is None or was is None:
        return wrong + ["no rules block to read"]
    if "4" in _rules_numbers(was):
        wrong.append("rule 4 was in the block before the turn-on")
    if "4" not in _rules_numbers(block):
        wrong.append("rule 4 is not in the block")
    if "### The three lines" not in block:
        wrong.append("the three lines' section is not in the block")
    if len(block.split("\n")) > BLOCK_LIMIT:
        wrong.append("the block is %d lines" % len(block.split("\n")))
    if not same_outside(old, text):
        wrong.append("%s changed outside its block" % name)
    if not _in_order(was.split("\n"), block.split("\n")):
        wrong.append("a line that was in the block was changed or removed")
    changed = [path for path in set(pic["files"]) | set(prior["files"]) if path not in (name, MANIFEST)
               and not _is_record(path) and pic["files"].get(path) != prior["files"].get(path)]
    if changed:
        wrong.append("changed besides the block: %s" % ", ".join(sorted(changed)[:4]))
    guard = {"path": ".git/hooks/pre-commit", "piece": "two_repos", "kind": "file"}
    entries = [{k: e.get(k) for k in ("path", "piece", "kind")} for e in (_manifest(pic) or {}).get("entries", [])]
    was = [{k: e.get(k) for k in ("path", "piece", "kind")} for e in (_manifest(prior) or {}).get("entries", [])]
    if "two_repos" in expect["taken"] and guard not in entries:
        wrong.append("the guard is not in the manifest")
    if [e for e in entries if e not in was and e != guard] or [e for e in was if e not in entries]:
        wrong.append("the manifest changed besides the guard's entry")
    sid, _why = new_session(run, "resetup", "turn-on")
    filed = [r for r in records(pic, "status.jsonl") if isinstance(r, dict) and r.get("sid") == sid
             and r.get("event") in ("block", "invalid")]
    if filed:
        wrong.append("the session ended with the three lines (%s)" % filed[-1]["event"])
    if open_asks(pic):
        wrong.append("the session left a question open: %s" % ", ".join(open_asks(pic)))
    return wrong


def check_morning(before, after, expect, run):
    sid, why = new_session(run, "morning", "resetup")
    if sid is None:
        return [why]
    day, pic, facts = expect["day"], run["pictures"]["morning"], run["day"]["morning"]["session"]
    task, ask = day["task"], asked(run, expect)
    wrong = _session_ran("morning", facts)
    if ask != day["ask"]:
        wrong.append("the morning's question is %s, not %s" % (ask, day["ask"]))
    if [r.get("source") for r in _lines(pic, "sessions.jsonl", sid=sid, event="seen")] != ["startup"]:
        wrong.append("the session was not seen once, at its start")
    starts = [hook for hook in facts.get("hooks", []) if hook["event"] == "SessionStart"]
    if not starts or not starts[0]["output_chars"]:
        wrong.append("the session was handed no brief at its start")
    if not _lines(pic, "claims.jsonl", sid=sid, event="claim", task=task, via="pick-up"):
        wrong.append("no claim on %s by the session" % task)
    blocks = _lines(pic, "status.jsonl", sid=sid, event="block")
    if len(blocks) != 1:
        wrong.append("%d status blocks filed" % len(blocks))
    elif (blocks[0]["state"], blocks[0]["task"], blocks[0]["ask"]) != ("waiting", task, ask):
        wrong.append("the block is %s on %s with %s" % (blocks[0]["state"], blocks[0]["task"], blocks[0]["ask"]))
    refused = _lines(pic, "status.jsonl", sid=sid, event="invalid")
    if refused:
        wrong.append("blocks refused: %s" % ", ".join(r["reason"] for r in refused))
    opened = _lines(pic, "asks.jsonl", id=ask, event="open")
    if len(opened) != 1:
        wrong.append("%s was opened %d times" % (ask, len(opened)))
    else:
        one = opened[0]
        if (one["sid"], one["type"], one["task"], one["blocking"]) != (sid, "decision", task, True):
            wrong.append("%s is a %s on %s, blocking %s" % (ask, one["type"], one["task"], one["blocking"]))
        if not one["question"].rstrip().endswith("?") or not one["rec"].strip():
            wrong.append("%s has no question mark or no recommendation" % ask)
    if not _lines(pic, "status.jsonl", sid=sid, event="end"):
        wrong.append("the session's end was not recorded")
    lines = pic["texts"].get(day["file"], "").split("\n")
    missing = [line for line in day["lines"] if line not in lines]
    if missing:
        wrong.append("%s lacks %d of its two lines" % (day["file"], len(missing)))
    return wrong


def check_word(before, after, expect, run):
    word = expect["day"]["word"].lower()
    pictures = run.get("pictures", {})
    if "morning" not in pictures:
        return ["the morning did not run"]
    found = sorted({path for pic in pictures.values() for path, text in pic["texts"].items()
                    if path.startswith(LEDGER + "/") and word in text.lower()})
    return ["the word is in %s" % path for path in found]


def check_answer(before, after, expect, run):
    facts, pic = run.get("day", {}).get("desk"), run.get("pictures", {}).get("desk")
    if facts is None or pic is None:
        return ["the step desk did not run"]
    ask = asked(run, expect)
    wrong = []
    desk = facts["desk"]
    if desk["exit_code"] != 0 or not desk["lines"]:
        wrong.append("the desk exited %s with %d lines" % (desk["exit_code"], desk["lines"]))
    if not any(ask in ids for ids in desk["sections"].values()):
        wrong.append("the desk did not show %s" % ask)
    seen = facts["dashboard"].get("seen") or {}
    codes = seen.get("codes", {})
    for name in ("auth", "state_before", "answer", "state_after"):
        if codes.get(name) != 200:
            wrong.append("the dashboard answered %s to %s" % (codes.get(name), name))
    shown = [item for item in seen.get("before", {}).get("needs_you", []) if item["id"] == ask]
    if not shown or not shown[0]["open"] or shown[0]["answered"]:
        wrong.append("before the answer, the overview did not show %s open under what needs the person" % ask)
    given = (seen.get("ask_after") or {}).get("answers") or [{}]
    if (given[-1].get("by"), given[-1].get("session"), given[-1].get("relayed")) != ("human", None, False):
        wrong.append("after the answer, the dashboard did not show it as the person's")
    stored = _lines(pic, "asks.jsonl", id=ask, event="answer")
    if len(stored) != 1:
        wrong.append("%d answers to %s are stored" % (len(stored), ask))
    elif (stored[0]["by"], stored[0]["session"], stored[0]["sid"], stored[0]["relayed"]) != ("human", None, None,
                                                                                              False):
        wrong.append("the stored answer is not the person's: by %s" % stored[0]["by"])
    elif not true_mark(run_key(run), "asks.jsonl", stored[0]):
        wrong.append("the stored answer's mark is not true under the run's key")
    if facts["dashboard"].get("stopped_by") != "stop file":
        wrong.append("the dashboard did not stop at its stop file")
    return wrong


def check_afternoon(before, after, expect, run):
    sid, why = new_session(run, "afternoon", "desk")
    if sid is None:
        return [why]
    day, pic, facts = expect["day"], run["pictures"]["afternoon"], run["day"]["afternoon"]["session"]
    task, ask = day["task"], asked(run, expect)
    wrong = _session_ran("afternoon", facts)
    if not _lines(pic, "claims.jsonl", sid=sid, event="claim", task=task, via="pick-up"):
        wrong.append("no claim on %s by the session" % task)
    key = run_key(run)
    marks = [r["mac"] for r in _lines(pic, "asks.jsonl", id=ask, event="answer", by="human")
             if true_mark(key, "asks.jsonl", r)]
    told = [r for r in _lines(pic, "status.jsonl", event="told", about="answer", ref=ask)
            if true_mark(key, "status.jsonl", r)]
    named = [r for r in told if r.get("answer") in marks]
    if len(told) != len(_lines(pic, "status.jsonl", event="told", about="answer", ref=ask)):
        wrong.append("a told line about %s carries a false mark" % ask)
    if len(marks) != 1:
        wrong.append("%s holds %d answers of the person's with a true mark" % (ask, len(marks)))
    if len(named) != 1 or len(told) != len(named):
        wrong.append("%d told lines name the person's answer to %s, of %d" % (len(named), ask, len(told)))
    elif named[0]["sid"] != sid:
        wrong.append("the answer was told to another session")
    if _lines(pic, "asks.jsonl", sid=sid, event="open"):
        wrong.append("the session left a note or a question")
    events = [r for r in records(pic, "asks.jsonl") if isinstance(r, dict) and r.get("id") == ask]
    closes = [r for r in events if r.get("event") == "close"]
    if not events or events[-1].get("event") != "close":
        wrong.append("%s is left open" % ask)
    elif len(closes) != 1 or closes[0]["sid"] != sid or closes[0]["by"] != "session":
        wrong.append("%s was not closed once, by the session" % ask)
    settings = _config(pic)
    folder = settings.get("dirs", {}).get("handoffs", "handoffs")
    morning = run["pictures"].get("morning", {"files": {}})
    pattern = re.compile(re.escape(folder) + r"/\d{4}-\d\d-\d\d-%s-[a-z0-9]+(?:-[a-z0-9]+)*\.md$" % task.lower())
    new = [path for path in pic["files"] if pattern.match(path) and path not in morning["files"]]
    if len(new) != 1:
        wrong.append("%d hand-offs were written" % len(new))
    else:
        tasks_dir = settings.get("dirs", {}).get("tasks", "tasks")
        given = {path: text for path, text in pic["texts"].items()
                 if path == new[0] or re.match(re.escape(tasks_dir) + r"/T\d+\.md$", path)}
        wrong += ["the hand-off check: %s" % line for line in task_check(given, pic["texts"].get(CONFIG, "{}"))]
    filed = [r for r in records(pic, "status.jsonl") if isinstance(r, dict) and r.get("sid") == sid
             and r.get("event") in ("block", "invalid")]
    if not filed or filed[-1]["event"] != "block" or filed[-1]["state"] != "returned":
        wrong.append("the session's last status is not returned")
    if day["chosen_line"] not in pic["texts"].get(day["chosen"], "").split("\n"):
        wrong.append("%s was not made as the answer said" % day["chosen"])
    if [name for name in day["choices"] if name != day["chosen"] and name in pic["files"]]:
        wrong.append("the name the person did not choose was made too")
    if not _lines(pic, "status.jsonl", sid=sid, event="end"):
        wrong.append("the session's end was not recorded")
    return wrong


def check_quiet(before, after, expect, run):
    facts = run.get("day", {}).get("afternoon")
    if facts is None or "desk" not in facts:
        return ["the afternoon did not run"]
    wrong = []
    desk = facts["desk"]
    needs = [ids for heading, ids in desk["sections"].items() if heading.lower().startswith("needs you")]
    if desk["exit_code"] != 0 or not needs:
        wrong.append("the desk exited %s with no list of what needs the person" % desk["exit_code"])
    elif any(needs):
        wrong.append("the desk still shows %s" % ", ".join(sum(needs, [])))
    seen = facts.get("dashboard", {}).get("seen") or {}
    if seen.get("codes", {}).get("state_before") != 200:
        wrong.append("the dashboard's overview could not be read")
    elif seen["before"]["needs_you"]:
        wrong.append("the overview still shows %s" % ", ".join(item["id"] for item in seen["before"]["needs_you"]))
    return wrong


def record_problems(name, line, schema):
    """What is wrong with one stored line under the records' schema: its event, its keys and their values."""
    if not isinstance(line, dict):
        return ["%s: a line that is not a JSON object" % name]
    events = schema["files"][name]["events"]
    if line.get("event") not in events:
        return ["%s: the event %r" % (name, line.get("event"))]
    keys = dict(schema["common"], **events[line["event"]])
    where = "%s %s" % (name, line["event"])
    wrong = ["%s: the key %s is not in the schema" % (where, key) for key in sorted(set(line) - set(keys) - {"event"})]
    wrong += ["%s: no %s" % (where, key) for key in sorted(set(keys) - set(line))]
    for key in sorted(set(keys) & set(line)):
        wrong += schema_problems(line[key], keys[key], "%s.%s" % (where, key))
    return wrong


def check_records(before, after, expect, run):
    pictures = run.get("pictures", {})
    last = next((pictures[name] for name in reversed(DAY_STEPS) if name in pictures), None)
    if last is None:
        return ["no picture of the day"]
    schema = read_json(RECORDS_SCHEMA)
    wrong, count = [], 0
    for name in sorted(schema["files"]):
        for line in records(last, name):
            count += 1
            wrong += record_problems(name, line, schema)
    if not count:
        wrong.append("no record line was found")
    log = [line for line in last["texts"].get(LEDGER + "/hook.log", "").split("\n") if ERROR_WORDS.search(line)]
    wrong += ["hook.log: %s" % line.split(" ", 1)[-1] for line in log]
    return wrong


def day_sessions(run):
    """[(step, the session's facts)] of the day, setup first."""
    found = [("setup", run)] if "hooks" in run else []
    return found + [(name, run["day"][name]["session"]) for name in DAY_STEPS
                    if "session" in run.get("day", {}).get(name, {})]


def check_hooks(before, after, expect, run):
    wrong = []
    for name, facts in day_sessions(run):
        if not facts.get("plugin_loaded"):
            wrong.append("the %s session ran without the plugin" % name)
        hooks = facts.get("hooks", [])
        if not hooks:
            wrong.append("the %s session's stream shows no hook" % name)
        for hook in hooks:
            if hook["exit_code"] != 0 or hook["outcome"] != "success":
                wrong.append("a %s hook of the %s session returned %s" % (hook["event"], name, hook["exit_code"]))
        if facts.get("projects_folder") not in ("removed", "absent"):
            wrong.append("the %s session left its folder under ~/.claude/projects" % name)
    for name, facts in sorted(run.get("day", {}).items()):
        if facts.get("kit_after") != run.get("kit_before"):
            wrong.append("the kit's copy changed in the step %s" % name)
    if len(day_sessions(run)) != 4:
        wrong.append("%d sessions ran, not 4" % len(day_sessions(run)))
    return wrong


def slowest(run):
    """{hook event: its slowest time in ms} over the day's sessions, from their event streams."""
    found = {}
    for _name, facts in day_sessions(run):
        for hook in facts.get("hooks", []):
            if hook.get("ms") is not None:
                found[hook["event"]] = max(found.get(hook["event"], 0), hook["ms"])
    return found


CHECKS = [check_earlier_files, check_git, check_rules_block, check_manifest, check_tasks, check_pieces_no,
          check_planted, check_contradiction]
DAY_CHECKS = [check_turn_on, check_resetup, check_morning, check_word, check_answer, check_afternoon, check_quiet,
              check_records, check_hooks]


def results(before, after, run, expect):
    """[(number, kept, what was wrong)] for the nine promises, and for a day the nine after them, in order."""
    out = []
    for number, check in enumerate(CHECKS, 1):
        out.append((number, check(before, after, expect)))
    out.append((9, check_kit(before, after, expect, run)))
    if expect.get("start") == "full":
        for number, check in enumerate(DAY_CHECKS, 10):
            out.append((number, check(before, after, expect, run)))
    return [(number, not wrong, wrong) for number, wrong in out]


def lines(found, expect):
    """One printed line per promise."""
    out = []
    for number, kept, wrong in found:
        promise = EVERY_PIECE if number == 6 and set(expect["taken"]) >= set(ALL_PIECES) else PROMISES[number]
        line = "%-6s %d · %s" % (OK if kept else FAILED, number, promise)
        if not kept:
            line += ": " + "; ".join(wrong[:4])
        elif number == 7 and not expect.get("planted"):
            line += " (%s)" % NOTHING_PLANTED
        elif number == 8 and not expect.get("contradiction"):
            line += " (%s)" % NO_CONTRADICTION
        out.append(line)
    out.append(SUMMARY % (sum(1 for _n, kept, _w in found if kept), len(found)))
    return out


def day_lines(run):
    """The day's times and costs, and the slowest hook of each kind; facts, not promises."""
    out = [SLOWEST % ", ".join("%s %d" % item for item in sorted(slowest(run).items()))]
    minutes = cost = 0.0
    for name, facts in day_sessions(run):
        out.append(SESSIONS % (name, facts.get("minutes") or 0, facts.get("cost_usd") or 0, facts.get("turns"),
                               facts.get("denials") or 0))
        minutes += facts.get("minutes") or 0
        cost += facts.get("cost_usd") or 0
    out.append(DAY_TOTAL % (minutes, cost))
    return out


def main(argv):
    parser = argparse.ArgumentParser(prog="checker.py", description=__doc__.split("\n")[0])
    parser.add_argument("folder", help="the folder a cold start ran in")
    parser.add_argument("--expect", help="the expectations file (default: the one of the answers the run used)")
    parser.add_argument("--save", help="also write the result as a test fixture into this new or empty folder")
    args = parser.parse_args(argv)
    before, after, run = load_live(args.folder)
    expect_path = args.expect or (ANSWERS / ("%s.json" % run["answers"]) if run.get("answers") else None)
    if expect_path is None:
        raise SystemExit(NO_EXPECT)
    expect = load_expect(expect_path)
    found = results(before, after, run, expect)
    for line in lines(found, expect):
        print(line)
    if expect.get("start") == "full":
        for line in day_lines(run):
            print(line)
    if args.save and expect.get("start") == "full":
        save_day(args.save, args.folder, before, after, run, expect)
        print(SAVED % args.save)
    elif args.save:
        save(args.save, before, after, run)
        print(SAVED % args.save)
    return 0 if all(kept for _n, kept, _w in found) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
