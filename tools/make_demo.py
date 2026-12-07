"""Lays a working copy of the demo project down in a new folder, or checks the demo's files against its outline.

Usage: python3 -I tools/make_demo.py <target folder>   |   python3 -I tools/make_demo.py --check
Reads demo/, tests/fixtures/demo/, templates/ and the kit's brand file. With a target it writes only that folder: a
copy of demo/ and its records folder, turned on for this machine with the reading of Claude Code's files on; made-up
Claude Code conversations under the target's .claude-demo/, which git ignores; and a git repository with a short
made-up history when git 2.32 or later is here (git runs with an empty home folder it makes and removes after). With
--check it writes nothing.
The files under demo/ are written by hand and are the source; `picture()` draws demo/docs/img/first-fit-residuals.png.
"""
import ast
import difflib
import hashlib
import hmac
import json
import os
import random
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import textwrap
import zlib
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
OUTLINE = ROOT / "tests" / "fixtures" / "demo" / "outline.json"
RECORDS = ROOT / "tests" / "fixtures" / "demo" / "ledger"
CONVERSATIONS = ROOT / "tests" / "fixtures" / "demo" / "conversations.json"
TEMPLATE = ROOT / "templates" / "rules" / "block.md"
LEDGER_TEMPLATES = ROOT / "templates" / "ledger"
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
PICTURE = "docs/img/first-fit-residuals.png"
SKIP = frozenset({".DS_Store", "__pycache__"})

# The records folder as the kit's turn-on leaves it.
LEDGER = ".ledger"
DIR_MODE = 0o700
FILE_MODE = 0o600
RECORD_FILES = ("asks.jsonl", "status.jsonl", "claims.jsonl", "sessions.jsonl", "helpers.jsonl")
# The demo's marking key, written into its `config.local.json`: the demo's record files carry marks made with it.
# A turn-on of the kit never writes it; it marks nothing outside the demo.
DEMO_KEY = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
# The demo's own Claude Code folder, named by CLAUDE_CONFIG_DIR when its dashboard is served, and the choice that
# lets the dashboard read it.
CLAUDE_DIR = ".claude-demo"
CLAUDE_ENV = "CLAUDE_CONFIG_DIR"
READS = "reads.claude_code"
# The header's word on the demo's dashboard.
MARK = "street trees"
DIR_KEYS = ("tasks", "handoffs", "ideas", "reading")
TASK_KEYS = ("id", "title", "type", "status", "priority", "parent", "hold", "opened", "retired")

# The demo's made-up history: (when, message, the paths it adds). The last commit takes every file not yet added,
# except those left for the working copy to show: one changed since its commit, and new files never added.
AUTHOR = ("Demo Person", "demo@example.invalid")
HISTORY = (
    ("2026-03-02T09:40:00+00:00", "Start the street-trees project: the rules file and the first two tasks",
     ("CLAUDE.md", ".ledger/.gitignore", ".ledger/config.json", ".ledger/manifest.json", "tasks/T1.md",
      "tasks/T2.md")),
    ("2026-03-05T16:20:00+00:00", "List the network's 212 sensors; open the cleaning and pairing tasks",
     ("docs/sensor-inventory.md", "reading/2026-03-03-urban-heat-review.md", "tasks/T3.md", "tasks/T4.md")),
    ("2026-03-07T11:05:00+00:00", "Write down the first ideas and the note on low-cost sensor bias",
     ("ideas", "reading/2026-03-07-low-cost-sensor-bias.md", "tasks/T5.md")),
    ("2026-03-09T17:45:00+00:00", "Hand off the canopy map and the drift rule; open the wind and methods tasks",
     ("handoffs/2026-03-09-t2-canopy-map.md", "handoffs/2026-03-09-t3-drift-rules.md", "tasks/T6.md",
      "tasks/T7.md")),
    ("2026-03-11T15:10:00+00:00", "Retire the satellite trial; plan the year's download",
     ("handoffs/2026-03-11-t1-sensor-download.md", "tasks/T8.md")),
    ("2026-03-12T11:40:00+00:00", "Canopy share for all 1,840 blocks; the drift rule written as section 2", None),
)
CHANGED = "tasks/T5.md"            # committed without its last log line
UNTRACKED = ("docs/first-fit.md", "docs/img")
# The times the files carry: each the time of the commit that adds it; the changed file and the new ones later that day.
CHANGED_AT = "2026-03-12T14:55:00+00:00"
UNTRACKED_AT = "2026-03-12T13:20:00+00:00"
GIT_SECONDS = 30
# The oldest git that obeys GIT_CONFIG_GLOBAL; an older one reads a settings file in HOME.
GIT_OLDEST = (2, 32)
_GIT_VERSION = re.compile(r"git version (\d+)\.(\d+)")

# What the tool says. Fixed words.
USAGE = "usage: python3 -I tools/make_demo.py <target folder> | --check"
NOT_EMPTY = "refused: the target exists and is not an empty folder; nothing was written"
NO_PARENT = "refused: the folder that would hold the target does not exist; nothing was written"
INSIDE_KIT = "refused: the target is inside the kit's own demo folder; nothing was written"
A_LINK = "refused: the demo folder holds a link, which is never copied; nothing was written"
OPEN = "Open its dashboard:  cd %s && %s %s dashboard"
CLOCK = "The demo's clock stands at %s: put %s=%s before every command you run on it."
CLOCK_AND_RECORDS = ("The demo's clock stands at %s and its Claude Code records are in %s: put %s before every "
                     "command you run on it.")
AGREES = "demo/ agrees with its outline: %d tasks, %d ideas, %d hand-offs, %d reading notes, %d documents."
DIFFERS = "demo/ differs from its outline: %s"
NO_GIT = "git was not found, so the demo is laid down without a history."
NO_HISTORY = "git could not write the demo's history, so the demo is laid down without one."
OLD_GIT = "git here is older than 2.32 or does not say its version, so the demo is laid down without a history."


def handle():
    """The kit's short handle, read as text from its one brand file, so that this tool never spells it."""
    brand = sorted((ROOT / "lib").glob("*/brand.py"))[0]
    for node in ast.parse(brand.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if any(isinstance(target, ast.Name) and target.id == "HANDLE" for target in node.targets):
                return node.value.value
    raise SystemExit("no HANDLE in %s" % brand)


def clock_variable():
    """The environment variable that pins the kit's clock."""
    return handle().upper() + "_NOW"


def outline():
    return json.loads(OUTLINE.read_text(encoding="utf-8"))


def kit_version():
    return json.loads(PLUGIN.read_text(encoding="utf-8"))["version"]


def dumps(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def settings(plan, version=None, mark=None):
    """The demo's `config.json`: templates/ledger/config.json with the outline's pieces, folders, file and gates, and
    the header's word when `mark` is given."""
    project = plan["project"]
    text = (LEDGER_TEMPLATES / "config.json").read_text(encoding="utf-8")
    value = json.loads(text.replace("{{kit_version}}", version or kit_version()))
    value["pieces"] = {name: bool(project["pieces"].get(name)) for name in value["pieces"]}
    value["dirs"] = {**{key: project["dirs"][key] for key in DIR_KEYS}, "docs": list(project["dirs"]["docs"])}
    value["rules_file"] = project["rules_file"]
    value["gates"] = list(project["gates"])
    if mark:
        value["dashboard"] = dict(value.get("dashboard") or {}, mark=mark)
    return value


def manifest(plan):
    """The demo's `manifest.json`: the one thing setup added to it, the rules block, on the project's first day."""
    value = json.loads((LEDGER_TEMPLATES / "manifest.json").read_text(encoding="utf-8"))
    first = min(task["opened"] for task in plan["tasks"])
    value["entries"] = [{"path": plan["project"]["rules_file"], "piece": "rules", "kind": "block", "sha256": None,
                         "marker": "rules", "added": first}]
    return value


def turned_on(target, reading=False):
    """The demo's `config.local.json`: on, for this folder by its real path and its records folder's inode, with
    the demo's own key, and with `reading` the choice that lets the dashboard read Claude Code's files."""
    inode = os.lstat(str(Path(target) / LEDGER)).st_ino
    value = {"v": 1, "enabled": True, "root": str(Path(target).resolve()), "inode": inode,
             "allow_tracked_store": False, "key": DEMO_KEY}
    if reading:
        value["choices"] = {READS: True}
    return value


# ---------------------------------------------------------------- the rules block

def rules_block(plan):
    """`templates/rules/block.md` filled for the demo: its pieces, git on, the outline's reader and gates."""
    project = plan["project"]
    on = dict(project["pieces"], git=True)
    dirs = project["dirs"]
    values = {
        "reader": textwrap.fill(project["reader"], 100, break_long_words=False, break_on_hyphens=False),
        "gates": "\n".join("- " + gate for gate in project["gates"]),
        "tasks": dirs["tasks"], "handoffs": dirs["handoffs"], "ideas": dirs["ideas"], "reading": dirs["reading"],
        "rules_file": project["rules_file"], "handoff_at": project.get("handoff_at", "400k"),
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    if text.startswith("<!-- template:"):
        text = text[text.index("-->") + 3:].lstrip("\n")
    kept, keep = [], [True]
    for line in text.split("\n"):
        if line.startswith("{{#") and line.endswith("}}"):
            keep.append(keep[-1] and bool(on.get(line[3:-2])))
        elif line.startswith("{{/") and line.endswith("}}"):
            keep.pop()
        elif keep[-1]:
            kept.append(line)
    out = "\n".join(kept)
    for key, value in values.items():
        out = out.replace("{{%s}}" % key, value)
    return out.rstrip("\n") + "\n"


def block_in(text, marker="rules"):
    """The block between a file's two marker lines, the marker lines included; None when it has none."""
    start, end = "<!-- ledger:%s:start -->" % marker, "<!-- ledger:%s:end -->" % marker
    if start not in text or end not in text:
        return None
    return text[text.index(start):text.index(end) + len(end)] + "\n"


# ---------------------------------------------------------------- the picture

WIDTH, HEIGHT = 480, 300
LEFT, RIGHT, TOP, BOTTOM = 44, 464, 18, 270
X_MAX = 70.0                 # canopy share, in percentage points
Y_LOW, Y_HIGH = -1.5, 2.5    # residual, in degrees Celsius
GROUND = (255, 255, 255)
AXIS = (80, 84, 92)
ZERO = (200, 204, 210)
DOT = (46, 98, 168)
WALL = (214, 118, 32)


def points():
    """The made-up residuals of the first fit: 133 sensors, then the nine on south-facing walls."""
    draw = random.Random(20260312)
    plain = [(65 * draw.random() ** 1.4, 0.55 * (sum(draw.random() for _ in range(4)) - 2)) for _ in range(133)]
    walls = [(5 + 30 * draw.random(), 0.6 + 1.5 * draw.random()) for _ in range(9)]
    return plain, walls


def _place(x, y):
    return (LEFT + (RIGHT - LEFT) * x / X_MAX, BOTTOM - (BOTTOM - TOP) * (y - Y_LOW) / (Y_HIGH - Y_LOW))


def picture():
    """The PNG bytes of figure 2: residual against canopy share, the same bytes on every run."""
    grid = [[GROUND] * WIDTH for _ in range(HEIGHT)]

    def put(px, py, colour):
        if 0 <= px < WIDTH and 0 <= py < HEIGHT:
            grid[py][px] = colour

    zero = round(_place(0, 0)[1])
    for px in range(LEFT, RIGHT + 1):
        put(px, zero, ZERO)
    for px in range(LEFT, RIGHT + 1):
        put(px, BOTTOM, AXIS)
    for py in range(TOP, BOTTOM + 1):
        put(LEFT, py, AXIS)
    for tick in range(0, int(X_MAX) + 1, 10):
        px = round(_place(tick, 0)[0])
        for py in range(BOTTOM, BOTTOM + 5):
            put(px, py, AXIS)
    for step in range(int((Y_HIGH - Y_LOW) * 2) + 1):
        py = round(_place(0, Y_LOW + step / 2)[1])
        for px in range(LEFT - 5, LEFT):
            put(px, py, AXIS)
    plain, walls = points()
    for group, colour, radius in ((plain, DOT, 3.0), (walls, WALL, 3.6)):
        for x, y in group:
            cx, cy = _place(x, y)
            for py in range(int(cy - radius), int(cy + radius) + 2):
                for px in range(int(cx - radius), int(cx + radius) + 2):
                    if (px + 0.5 - cx) ** 2 + (py + 0.5 - cy) ** 2 <= radius ** 2:
                        put(px, py, colour)
    raw = b"".join(b"\x00" + bytes(value for colour in row for value in colour) for row in grid)
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def unpacked(data):
    """A PNG's header and its pixel rows, uncompressed: what stays the same when another zlib packs the rows."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    at, header, rows = 8, b"", b""
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            rows += body
        at += 12 + size
    try:
        return header, zlib.decompress(rows)
    except zlib.error:
        return None


# ---------------------------------------------------------------- the check

_LINK = re.compile(r"\[\[([a-z0-9]+(?:-[a-z0-9]+)*)\]\]")
_TAKEN = re.compile(r"^Taken by session ([0-9a-z]{8}) on (\d{4}-\d\d-\d\d)\.$")
_DATED = re.compile(r"^- (\d{4}-\d\d-\d\d) · ")


class Page:
    """One Markdown file read plainly: its front matter, title, lede and `## ` sections."""

    def __init__(self, path):
        self.meta, self.title, self.lede, self.sections = {}, "", [], {}
        lines = path.read_text(encoding="utf-8").split("\n") if path.is_file() else []
        if lines and lines[0] == "---" and "---" in lines[1:]:
            end = lines.index("---", 1)
            for line in lines[1:end]:
                key, _, value = line.partition(":")
                self.meta[key.strip()] = self._value(value.split("  #")[0].strip())
            lines = lines[end + 1:]
        current = None
        for line in lines:
            if line.startswith("# ") and not self.title and current is None:
                self.title = line[2:].strip()
            elif line.startswith("## "):
                current = line[3:].strip()
                self.sections[current] = []
            elif current is not None:
                self.sections[current].append(line)
            elif self.title and line.strip():
                self.lede.append(line.strip())

    @staticmethod
    def _value(text):
        if len(text) > 1 and text[0] == text[-1] == '"':
            return text[1:-1]
        if text.startswith("[") and text.endswith("]"):
            return [item.strip() for item in text[1:-1].split(",") if item.strip()]
        return text

    def get(self, key):
        return self.meta.get(key, "")

    def paragraph(self, name):
        """The first paragraph of a section, its lines joined by spaces; '' when it has none."""
        out = []
        for line in self.sections.get(name, []):
            if line.strip():
                out.append(line.strip())
            elif out:
                break
        return " ".join(out)

    def body(self):
        return "\n".join(self.lede + [line for lines in self.sections.values() for line in lines])


def differences(root=DEMO, plan=None):
    """Every way the files under `root` differ from the outline, as plain lines; empty when none does."""
    plan = plan or outline()
    root = Path(root)
    dirs = plan["project"]["dirs"]
    found = []
    differ = found.append

    rules = root / plan["project"]["rules_file"]
    if block_in(rules.read_text(encoding="utf-8") if rules.is_file() else "") != rules_block(plan):
        differ("%s: the rules block is not the template filled for this project" % plan["project"]["rules_file"])
    if (root / LEDGER).exists():
        differ("demo/ holds a records folder")

    names = sorted(p.name for p in (root / dirs["tasks"]).glob("T*.md"))
    if names != sorted("%s.md" % want["id"] for want in plan["tasks"]):
        differ("tasks: the files are %s" % ", ".join(names))
    for want in plan["tasks"]:
        rel = "%s/%s.md" % (dirs["tasks"], want["id"])
        page = Page(root / rel)
        got = {key: page.get(key) for key in TASK_KEYS}
        got.update(lede=" ".join(page.lede), plain=page.paragraph("In plain words"))
        for key in TASK_KEYS + ("lede", "plain"):
            if got[key] != want[key]:
                differ("%s: %s" % (rel, key))
        if tuple(page.meta) != TASK_KEYS:
            differ("%s: the order of its keys" % rel)
        if page.title != "%s · %s" % (want["id"], want["title"]):
            differ("%s: heading" % rel)

    slugs = sorted(p.stem for p in (root / dirs["ideas"]).glob("*.md"))
    if slugs != sorted(want["slug"] for want in plan["ideas"]):
        differ("ideas: the files are not the outline's ten")
    for want in plan["ideas"]:
        rel = "%s/%s.md" % (dirs["ideas"], want["slug"])
        page = Page(root / rel)
        got = {"title": page.title, "status": page.get("status"), "proposed_by": page.get("proposed_by"),
               "opened": page.get("opened"), "tasks": page.get("tasks") or [], "merged_into": page.get("merged_into")}
        for key in ("title", "status", "proposed_by", "opened", "tasks"):
            if got[key] != want[key]:
                differ("%s: %s" % (rel, key))
        if got["merged_into"] != want.get("merged_into", ""):
            differ("%s: merged_into" % rel)
        dated = [line.strip() for line in page.sections.get("Outcome", []) if _DATED.match(line.strip())]
        if dated != ["- %s · %s" % (entry["date"], entry["text"]) for entry in want["outcomes"]]:
            differ("%s: outcomes" % rel)
        if page.paragraph("Revisit if") != want["revisit_if"]:
            differ("%s: revisit if" % rel)
        cites = {slug for slug in _LINK.findall(page.body()) if slug in slugs and slug != want["slug"]}
        if sorted(cites) != sorted(want["cites"]):
            differ("%s: the ideas it cites" % rel)

    hand = sorted("%s/%s" % (dirs["handoffs"], p.name) for p in (root / dirs["handoffs"]).glob("*.md"))
    if hand != sorted(want["path"] for want in plan["handoffs"]):
        differ("handoffs: the files are not the outline's three")
    for want in plan["handoffs"]:
        page = Page(root / want["path"])
        taken = _TAKEN.match(page.lede[0]) if page.lede else None
        if not page.title.startswith("Hand-off for %s: " % want["task"]) or \
                (taken.group(1) if taken else "") != want["taken_by"]:
            differ("%s: title or taker" % want["path"])

    notes = sorted("%s/%s" % (dirs["reading"], p.name) for p in (root / dirs["reading"]).glob("*.md"))
    if notes != sorted(want["path"] for want in plan["reading"]):
        differ("reading: the files are not the outline's two")
    for want in plan["reading"] + plan["docs"]:
        page = Page(root / want["path"])
        if page.title != want["title"] or page.get("checked") != want.get("checked", ""):
            differ("%s: title or checked" % want["path"])

    docs = sorted(p.relative_to(root).as_posix() for p in (root / "docs").glob("*.md"))
    if docs != sorted(want["path"] for want in plan["docs"]):
        differ("docs: the files are %s" % ", ".join(docs))

    drawn = root / PICTURE
    if not drawn.is_file() or unpacked(drawn.read_bytes()) != unpacked(picture()):
        differ("%s: not the picture picture() draws" % PICTURE)
    return found


# ---------------------------------------------------------------- the conversations

TOOL_SECONDS = 1          # a tool's result follows its call by this much, unless the step says `took`
COLD_SECONDS = 300        # after this long without a message the prompt cache is written again, whole
FRESH = 3                 # the input tokens of a message that are neither read from the cache nor written to it
SAYS = ("read", "write", "edit", "bash", "grep", "agent", "say", "reply")
UPDATED = "The file %s has been updated successfully."
CREATED = "File created successfully at: %s"
LAUNCHED = "Async agent launched successfully.\nagentId: %s"
NO_ROWS = "(the demo keeps no data files)"


def conversations():
    return json.loads(CONVERSATIONS.read_text(encoding="utf-8"))


def slug(real):
    """The name Claude Code gives a project's folder under `projects/`: its real path, every other character a dash."""
    name = re.sub(r"[^A-Za-z0-9]", "-", real)
    if len(name) > 200:
        name = name[:200] + "-" + hashlib.sha256(real.encode("utf-8")).hexdigest()[:8]
    return name


def record_paths(real, source=None):
    """Where each record sits under the demo's Claude Code folder: {(sid, agent): relative path}, agent "" for a
    session's own."""
    source = source or conversations()
    base = "projects/" + slug(real)
    out = {(s["sid"], ""): "%s/%s.jsonl" % (base, s["sid"]) for s in source["sessions"]}
    for h in source["helpers"]:
        out[(h["sid"], h["agent"])] = "%s/%s/subagents/agent-%s.jsonl" % (base, h["sid"], h["agent"])
    return out


def moments(steps):
    """Each step's time, from its `at` on its `day` or the day of the step before it."""
    out, day = [], None
    for step in steps:
        day = step.get("day", day)
        out.append(datetime.fromisoformat("%sT%s+00:00" % (day, step["at"])))
    return out


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def reply_text(where, reply):
    """A reply in the five parts of the rules block, its three-line report last."""
    parts = ["1. Where we are: %s\n\n   %s" % (where, reply["where"]),
             "2. What this step found: %s" % reply["found"],
             "3. What I need from you: %s" % reply["need"],
             "4. Next steps:\n" + "\n".join("   - " + line for line in reply["next"]),
             "5. Files:\n" + "\n".join("   - " + line for line in reply["files"]),
             "\n".join(reply["status"])]
    return "\n\n".join(parts)


def contexts(steps, first, last):
    """The context of each message, growing from `first` to `last`; a read weighs three, any other message one."""
    weights = [3 if step.get("read") else 1 for step in steps if any(key in step for key in SAYS)]
    total, running, out = sum(weights), 0, []
    for weight in weights:
        running += weight
        out.append(first + (last - first) * running // total)
    return out


def patch(old, new, start):
    """A structured patch of one edit: the lines the two share, the lines taken out and the lines put in."""
    a, b = old.rstrip("\n").split("\n"), new.rstrip("\n").split("\n")
    lines = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            lines += [" " + line for line in a[i1:i2]]
        else:
            lines += ["-" + line for line in a[i1:i2]] + ["+" + line for line in b[j1:j2]]
    return [{"oldStart": start, "oldLines": len(a), "newStart": start, "newLines": len(b), "lines": lines}]


class Talk:
    """One record as Claude Code writes it: a session's own, or one helper's."""

    def __init__(self, real, version, sid, agent, model, known):
        self.real, self.version, self.sid, self.agent, self.model = real, version, sid, agent, model
        self.known = known
        self.lines, self.parent, self.count = [], None, 0
        self.context, self.last, self.total, self.calls = 0, None, 0, 0

    def ident(self):
        """A counter under the record's own short id: plain to read, and the same on every run."""
        self.count += 1
        return "%s%06d" % ((self.agent or self.sid)[:8], self.count)

    def put(self, line):
        self.lines.append(json.dumps(line, ensure_ascii=False, separators=(",", ":")))

    def base(self, kind, moment):
        line = {"parentUuid": self.parent, "userType": "external", "cwd": self.real, "sessionId": self.sid,
                "version": self.version, "gitBranch": "main"}
        if self.agent:
            line["agentId"] = self.agent
        line.update(type=kind, uuid="%s-0000-4000-8000-%012d" % (self.ident()[:8], self.count),
                    timestamp=stamp(moment))
        self.parent = line["uuid"]
        return line

    def user(self, moment, content, result=None):
        line = self.base("user", moment)
        line["message"] = {"role": "user", "content": content}
        if result is not None:
            line["toolUseResult"] = result
        self.put(line)

    def assistant(self, moment, context, block, stop, out):
        cold = self.last is None or (moment - self.last).total_seconds() > COLD_SECONDS
        read = 0 if cold else self.context
        made = context - read - FRESH
        self.context, self.last = context, moment
        self.total += FRESH + made + out
        line = self.base("assistant", moment)
        line["message"] = {"model": self.model, "id": "msg_" + self.ident(), "type": "message",
                           "role": "assistant", "content": [block], "stop_reason": stop, "stop_sequence": None,
                           "usage": {"input_tokens": FRESH, "cache_creation_input_tokens": made,
                                     "cache_read_input_tokens": read,
                                     "cache_creation": {"ephemeral_5m_input_tokens": made,
                                                        "ephemeral_1h_input_tokens": 0},
                                     "output_tokens": out, "service_tier": "standard"}}
        self.put(line)

    def call(self, moment, context, name, given):
        """A tool call; returns its id."""
        ident = "toolu_" + self.ident()
        self.calls += 1
        self.assistant(moment, context, {"type": "tool_use", "id": ident, "name": name, "input": given}, "tool_use",
                       len(json.dumps(given)) // 4 + 30)
        return ident

    def result(self, moment, ident, content, result):
        self.user(moment, [{"tool_use_id": ident, "type": "tool_result", "content": content, "is_error": False}],
                  result)

    def text(self, moment, context, said):
        self.assistant(moment, context, {"type": "text", "text": said}, "end_turn", len(said) // 4 + 40)

    def where(self, rel):
        return self.real + "/" + rel


def _demo_text(rel):
    path = DEMO / rel
    return path.read_text(encoding="utf-8") if path.is_file() else None


def numbered(text, start, count):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return "\n".join("%6d\t%s" % (start + n, line) for n, line in enumerate(lines[start - 1:start - 1 + count]))


def play(talk, steps, first, last, brief=None, helpers=None, where=""):
    """Write a record's lines from its steps."""
    times = moments(steps)
    sized = iter(contexts(steps, first, last))
    for step, moment in zip(steps, times):
        took = moment + timedelta(seconds=step.get("took", TOOL_SECONDS))
        if "prompt" in step:
            talk.user(moment, step["prompt"])
        elif step.get("start"):
            talk.user(moment, brief)
        elif "read" in step:
            rel = step["read"]
            given = {"file_path": talk.where(rel)}
            body = talk.known.get(rel) or _demo_text(rel)
            whole = len(body.rstrip("\n").split("\n")) if body is not None else step["total"]
            start = step.get("offset", 1)
            count = step.get("lines", whole)
            if "offset" in step or "lines" in step:
                given.update(offset=start, limit=count)
            ident = talk.call(moment, next(sized), "Read", given)
            content = numbered(body, start, count) if body is not None else NO_ROWS
            shown = "\n".join(body.split("\n")[start - 1:start - 1 + count]) if body is not None else ""
            talk.result(took, ident, content, {"type": "text", "file": {
                "filePath": given["file_path"], "content": shown, "numLines": count, "startLine": start,
                "totalLines": step.get("total", whole)}})
        elif "write" in step:
            rel = step["write"]
            body = _demo_text(rel) if step.get("demo") else step["text"]
            talk.known[rel] = body
            ident = talk.call(moment, next(sized), "Write", {"file_path": talk.where(rel), "content": body})
            talk.result(took, ident, CREATED % talk.where(rel), {"type": "create", "filePath": talk.where(rel),
                                                                 "content": body, "structuredPatch": [],
                                                                 "originalFile": None})
        elif "edit" in step:
            rel, old, new = step["edit"], step["old"], step["new"]
            body = talk.known.get(rel) or _demo_text(rel) or ""
            at = body.find(old) if old in body else body.find(new.split("\n")[0])
            start = body[:at].count("\n") + 1 if at >= 0 else 1
            if rel in talk.known and old in talk.known[rel]:
                talk.known[rel] = talk.known[rel].replace(old, new, 1)
            given = {"file_path": talk.where(rel), "old_string": old, "new_string": new}
            ident = talk.call(moment, next(sized), "Edit", given)
            talk.result(took, ident, UPDATED % talk.where(rel), {
                "filePath": talk.where(rel), "oldString": old, "newString": new, "originalFile": None,
                "structuredPatch": patch(old, new, start), "userModified": False, "replaceAll": False})
        elif "bash" in step:
            command = step["bash"].replace("{handle}", handle())
            ident = talk.call(moment, next(sized), "Bash", {"command": command, "description": step["about"]})
            talk.result(took, ident, step["out"], {"stdout": step["out"], "stderr": "", "interrupted": False,
                                                   "isImage": False})
        elif "grep" in step:
            found = [talk.where(rel) for rel in step["out"].split("\n") if rel]
            ident = talk.call(moment, next(sized), "Grep", {"pattern": step["grep"], "path": talk.where(step["path"]),
                                                            "output_mode": "files_with_matches"})
            talk.result(took, ident, "Found %d file%s\n%s" % (len(found), "" if len(found) == 1 else "s",
                                                             "\n".join(found)),
                        {"mode": "files_with_matches", "filenames": found, "numFiles": len(found)})
        elif "agent" in step:
            given = {"description": step["about"], "prompt": step["brief"], "subagent_type": step["type"]}
            if step.get("background"):
                given["run_in_background"] = True
            ident = talk.call(moment, next(sized), "Agent", given)
            if step.get("background"):
                talk.result(took, ident, LAUNCHED % step["agent"], {
                    "isAsync": True, "status": "async_launched", "agentId": step["agent"],
                    "description": step["about"], "prompt": step["brief"]})
            else:
                done = datetime.fromisoformat("%sT%s+00:00" % (moment.date().isoformat(), step["done"]))
                helper = (helpers or {}).get(step["agent"])
                talk.result(done, ident, [{"type": "text", "text": step["result"]}], {
                    "status": "completed", "prompt": step["brief"], "agentId": step["agent"],
                    "content": [{"type": "text", "text": step["result"]}],
                    "totalDurationMs": int((done - moment).total_seconds() * 1000),
                    "totalTokens": helper.total if helper else 0,
                    "totalToolUseCount": helper.calls if helper else 0})
        elif "say" in step:
            talk.text(moment, next(sized), step["say"])
        elif "reply" in step:
            talk.text(moment, next(sized), reply_text(where, step["reply"]))
    return talk


def records_of(real, source=None):
    """Every record of the demo's sessions and helpers, with `real` the target's real path: {relative path: bytes}
    under the demo's Claude Code folder, its settings file `.claude.json` included."""
    source = source or conversations()
    places = record_paths(real, source)
    briefs = {step["agent"]: step["brief"] for s in source["sessions"] for step in s["steps"] if "agent" in step}
    known = {}

    def sessions(helpers):
        talks = {}
        for found in source["sessions"]:
            talk = Talk(real, source["version"], found["sid"], "", found["model"], known)
            kind, title = found["title"]
            name = "customTitle" if kind == "custom" else "aiTitle"
            talk.put({"type": "custom-title" if kind == "custom" else "ai-title", name: title,
                      "sessionId": found["sid"]})
            talks[places[(found["sid"], "")]] = play(talk, found["steps"], *found["context"], helpers=helpers,
                                                     where=found["where"])
        return talks

    sessions({})
    helpers, out = {}, {}
    for found in source["helpers"]:
        talk = Talk(real, source["version"], found["sid"], found["agent"], found["model"], known)
        helpers[found["agent"]] = out[places[(found["sid"], found["agent"])]] = \
            play(talk, found["steps"], *found["context"], brief=briefs[found["agent"]])
    out.update(sessions(helpers))
    written = {rel: ("\n".join(talk.lines) + "\n").encode("utf-8") for rel, talk in out.items()}
    written[".claude.json"] = dumps(settings_file(source["usage"])).encode("utf-8")
    return written


def settings_file(usage):
    """The demo's `.claude.json`: only the plan's usage as Claude Code stores it."""
    fetched = datetime.fromisoformat(usage["fetched"].replace("Z", "+00:00"))
    return {"cachedUsageUtilization": {"fetchedAtMs": int(fetched.timestamp() * 1000), "utilization": {
        "five_hour": usage["five_hour"], "seven_day": usage["seven_day"]}}}


def file_lines(real, source=None):
    """The `file` lines the hook would have written for the demo, marked under the demo's key: a session's when it
    started, a helper's when it stopped; a helper still running has none yet."""
    source = source or conversations()
    places = record_paths(real, source)
    first = {}
    for row in _rows("sessions.jsonl"):
        if row.get("event") == "seen":
            first.setdefault(row["sid"], row["at"])
    stopped = {(row["sid"], row["agent_id"]): row["at"] for row in _rows("helpers.jsonl") if row["event"] == "stop"}
    wanted = [(first[s["sid"]], s["sid"], "") for s in source["sessions"]]
    wanted += [(stopped[(h["sid"], h["agent"])], h["sid"], h["agent"]) for h in source["helpers"]
               if (h["sid"], h["agent"]) in stopped]
    out = []
    for at, sid, agent in wanted:
        record = {"v": 1, "at": at, "session": sid[:8], "sid": sid, "event": "file", "agent_id": agent,
                  "path": "%s/%s/%s" % (real, CLAUDE_DIR, places[(sid, agent)])}
        record["mac"] = mark("sessions.jsonl", record)
        out.append(record)
    return out


def _rows(name):
    return [json.loads(line) for line in (RECORDS / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def mark(name, record):
    """The mark the kit checks on a line written for the person or where a record is: HMAC-SHA256 under the demo's
    key, over the file's name and the line without its mark as sorted, spaceless ASCII JSON."""
    body = {key: value for key, value in record.items() if key != "mac"}
    signed = name + "\n" + json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hmac.new(bytes.fromhex(DEMO_KEY), signed.encode("ascii"), hashlib.sha256).hexdigest()


def with_lines(data, extra):
    """A record file's bytes with more lines, each after the last line whose time is not later than its own."""
    lines = [line for line in data.decode("utf-8").split("\n") if line.strip()]
    for record in extra:
        when = datetime.fromisoformat(record["at"])
        at = len(lines)
        while at > 0 and datetime.fromisoformat(json.loads(lines[at - 1])["at"]) > when:
            at -= 1
        lines.insert(at, json.dumps(record, ensure_ascii=False))
    return ("\n".join(lines) + "\n").encode("utf-8")


# ---------------------------------------------------------------- laying it down

class Refused(Exception):
    pass


def _write_new(path, data, mode=0o644):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
    try:
        os.fchmod(fd, mode)
        os.write(fd, data)
    finally:
        os.close(fd)


def _target(target):
    """The target as an absolute path, made when absent; raises Refused unless it is new or an empty folder."""
    target = Path(os.path.abspath(target))
    demo = DEMO.resolve()
    if target.resolve() == demo or demo in target.resolve().parents:
        raise Refused(INSIDE_KIT)
    try:
        info = os.lstat(str(target))
    except FileNotFoundError:
        if not target.parent.is_dir():
            raise Refused(NO_PARENT) from None
        os.mkdir(str(target), 0o755)
        return target
    if not stat.S_ISDIR(info.st_mode) or os.listdir(str(target)):
        raise Refused(NOT_EMPTY)
    return target


def _sources():
    """Every folder and file under demo/, relative to it; raises Refused on a link."""
    folders, found = [], []
    for here, names, files_ in os.walk(str(DEMO)):
        names[:] = sorted(name for name in names if name not in SKIP and name != LEDGER)
        rel = Path(here).relative_to(DEMO)
        for name in names + files_:
            if os.path.islink(os.path.join(here, name)):
                raise Refused(A_LINK)
        folders += [rel / name for name in names]
        found += [rel / name for name in sorted(files_) if name not in SKIP]
    return folders, found


def lay_down(target, reading=False):
    """Copy demo/ into `target` and write its records folder as the kit's own turn-on would. With `reading`, also the
    header's word, the choice that lets the dashboard read Claude Code's files, the made-up conversations under
    `target/.claude-demo/` and the `file` lines that say where they are. Returns the path."""
    folders, found = _sources()
    target = _target(target)
    for rel in folders:
        os.mkdir(str(target / rel), 0o755)
    for rel in found:
        _write_new(target / rel, (DEMO / rel).read_bytes())

    ledger = target / LEDGER
    os.mkdir(str(ledger), DIR_MODE)
    os.chmod(str(ledger), DIR_MODE)
    plan = outline()
    written = [(".gitignore", (LEDGER_TEMPLATES / "gitignore.txt").read_bytes()),
               ("config.json", dumps(settings(plan, mark=MARK if reading else None)).encode("utf-8")),
               ("manifest.json", dumps(manifest(plan)).encode("utf-8")),
               ("config.local.json", dumps(turned_on(target, reading)).encode("utf-8"))]
    written += [(name, (RECORDS / name).read_bytes()) for name in RECORD_FILES if (RECORDS / name).is_file()]
    real = os.path.realpath(str(target))
    if reading:
        written = [(name, with_lines(data, file_lines(real)) if name == "sessions.jsonl" else data)
                   for name, data in written]
    for name, data in written:
        _write_new(ledger / name, data, FILE_MODE)
    if reading:
        lay_records(target, records_of(real))
    date_files(target)
    return target


def date_files(target):
    """Give each of the demo's own files the time its story says it was last written, so ages read true."""
    seconds = lambda at: datetime.fromisoformat(at).timestamp()
    under = lambda rel, paths: any(rel == path or rel.startswith(path + "/") for path in paths)
    for path in sorted(Path(target).rglob("*")):
        rel = path.relative_to(target).as_posix()
        if not path.is_file() or path.is_symlink() or rel.split("/")[0] in (LEDGER, CLAUDE_DIR, ".git"):
            continue
        if rel == CHANGED:
            at = CHANGED_AT
        elif under(rel, UNTRACKED):
            at = UNTRACKED_AT
        else:
            at = next((when for when, _, wanted in HISTORY if wanted is None or under(rel, wanted)), HISTORY[-1][0])
        os.utime(str(path), (seconds(at), seconds(at)), follow_symlinks=False)


def lay_records(target, found):
    """Write the conversations under `target/.claude-demo/`: folders only the person can open, files only they can
    read and write."""
    base = target / CLAUDE_DIR
    for rel, data in sorted(found.items()):
        folder = base
        for part in ("",) + Path(rel).parts[:-1]:
            folder = folder / part if part else folder
            if not folder.is_dir():
                os.mkdir(str(folder), DIR_MODE)
                os.chmod(str(folder), DIR_MODE)
        _write_new(base / rel, data, FILE_MODE)


# ---------------------------------------------------------------- the history

def git_program():
    """The git program, or None where git is absent or is the macOS placeholder that offers to install it."""
    found = shutil.which("git")
    if found is None or not os.path.isabs(found):
        return None
    if sys.platform == "darwin" and os.path.realpath(found) == "/usr/bin/git":
        homes = [os.environ.get("DEVELOPER_DIR", ""), "/Library/Developer/CommandLineTools",
                 "/Applications/Xcode.app/Contents/Developer"]
        if not any(home and os.path.exists(os.path.join(home, "usr", "bin", "git")) for home in homes):
            return None
    return found


def git_env(home, when=None):
    """An environment in which git reads no settings of this machine and writes as the demo's made-up author;
    `home` is an empty folder made for the run."""
    env = {key: value for key, value in os.environ.items()
           if key in ("PATH", "TMPDIR", "DEVELOPER_DIR", "SYSTEMROOT")}
    env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(home), "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
                "GIT_AUTHOR_NAME": AUTHOR[0], "GIT_AUTHOR_EMAIL": AUTHOR[1],
                "GIT_COMMITTER_NAME": AUTHOR[0], "GIT_COMMITTER_EMAIL": AUTHOR[1]})
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return env


def earlier(text):
    """A task file as it stood one entry before: its last log line taken out."""
    lines = text.split("\n")
    last = max(index for index, line in enumerate(lines) if line.startswith("- "))
    return "\n".join(lines[:last] + lines[last + 1:])


def history(target, program=None):
    """Make `target` a git repository with the demo's made-up history; None when done, else the fixed note, with
    nothing of git left behind. Git runs with an empty home folder made for the run and removed after."""
    program = program or git_program()
    if program is None:
        return NO_GIT
    home = tempfile.mkdtemp()
    try:
        return _history(Path(target), program, home)
    finally:
        shutil.rmtree(home, ignore_errors=True)


def git_version(program, home):
    """git's (major, minor) as `git --version` says it, (0, 0) when it says none, or None when it fails to run."""
    try:
        done = subprocess.run([program, "--version"], env=git_env(home), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=GIT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    found = _GIT_VERSION.match(done.stdout.decode("utf-8", "replace").strip())
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


def _history(target, program, home):
    version = git_version(program, home)
    if version is None:
        return NO_HISTORY
    if version < GIT_OLDEST:
        return OLD_GIT
    base = [program, "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
            "-c", "core.fsmonitor=false", "-c", "init.defaultBranch=main", "-c", "core.attributesFile=" + os.devnull,
            "-c", "core.excludesFile=" + os.devnull]

    def git(args, when=None, data=None):
        done = subprocess.run([*base, *args], cwd=str(target), env=git_env(home, when), input=data,
                              stdin=None if data is not None else subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=GIT_SECONDS)
        if done.returncode != 0:
            raise OSError(args[0])
        return done.stdout.decode("utf-8", "replace").strip()

    every = sorted(p.relative_to(target).as_posix() for p in target.rglob("*")
                   if p.is_file() and not p.is_symlink() and p.relative_to(target).parts[0] != CLAUDE_DIR)
    left = [rel for rel in every if any(rel == path or rel.startswith(path + "/") for path in UNTRACKED)]
    added = set(left)
    try:
        git(["init", "-q", "--template=", "."])
        if (target / CLAUDE_DIR).is_dir():
            os.makedirs(str(target / ".git" / "info"), exist_ok=True)
            (target / ".git" / "info" / "exclude").write_text("/%s/\n" % CLAUDE_DIR, encoding="utf-8")
        for when, message, wanted in HISTORY:
            if wanted is None:
                paths = [rel for rel in every if rel not in added and not rel.startswith(LEDGER + "/")]
            else:
                paths = [rel for rel in every if any(rel == path or rel.startswith(path + "/") for path in wanted)]
            added.update(paths)
            plain = [rel for rel in paths if rel != CHANGED]
            if plain:
                git(["add", "--"] + plain)
            if CHANGED in paths:
                text = earlier((target / CHANGED).read_text(encoding="utf-8")).encode("utf-8")
                sha = git(["hash-object", "-w", "--stdin"], data=text)
                git(["update-index", "--add", "--cacheinfo", "100644,%s,%s" % (sha, CHANGED)])
            git(["commit", "-q", "--no-verify", "-m", message], when=when)
    except (OSError, subprocess.SubprocessError):
        shutil.rmtree(str(target / ".git"), ignore_errors=True)
        return NO_HISTORY
    return None


def next_lines(target):
    """The two lines a person needs next: how to open the dashboard, and what to put before every command, the
    clock and, where the demo has them, where its Claude Code records are."""
    now = outline()["now"]
    pin = clock_variable()
    tool = shlex.quote(str(ROOT / "bin" / handle()))
    records = Path(target) / CLAUDE_DIR
    if not records.is_dir():
        return [OPEN % (shlex.quote(str(target)), "%s=%s" % (pin, now), tool), CLOCK % (now, pin, now)]
    env = "%s=%s %s=%s" % (CLAUDE_ENV, shlex.quote(str(records)), pin, now)
    return [OPEN % (shlex.quote(str(target)), env, tool), CLOCK_AND_RECORDS % (now, shlex.quote(str(records)), env)]


def main(argv, demo=None):
    if argv == ["--check"]:
        plan = outline()
        found = differences(demo or DEMO, plan)
        if found:
            print(DIFFERS % found[0])
            return 1
        print(AGREES % (len(plan["tasks"]), len(plan["ideas"]), len(plan["handoffs"]), len(plan["reading"]),
                        len(plan["docs"])))
        return 0
    if len(argv) != 1 or argv[0].startswith("-"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        target = lay_down(argv[0], reading=True)
    except Refused as why:
        print(str(why), file=sys.stderr)
        return 1
    note = history(target)
    if note:
        print(note)
    for line in next_lines(target):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
