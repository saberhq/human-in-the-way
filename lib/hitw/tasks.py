"""Tasks: one Markdown file per task, `T<n>.md`, in the folder the settings name; reading, the next id (outside the
kept ranges, or inside one), a new file, a range kept, the check."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from . import brand, clock, config, files, frontmatter, paths, refs
from .files import Finding, Report

KEY = "tasks"
KEYS = ("id", "title", "type", "status", "priority", "parent", "hold", "opened", "retired")
STATUSES = ("open", "retired")
PRIORITIES = ("p1", "p2", "p3")
SECTIONS = ("In plain words", "Goal", "Context", "Where", "Next step", "Log")
PLAIN, NEXT, LOG = SECTIONS[0], SECTIONS[4], SECTIONS[5]
LEDE_MAX = 4
LEDE_PLACEHOLDER = "What this task asks, and why it matters, in one to four lines."
MAX_TRIES = 50

# What the check says. Fixed words: they are shown to people and to sessions.
NO_ID = "the front matter has no id"
ID_DIFFERS = "the id in the front matter differs from the file's name"
SHARED_ID = "another file claims this id too; the next free id is %s"
SHARED_ID_FULL = "another file claims this id too, and no task id is left to give it"
NO_ID_LEFT = "no task id is left: the highest id used is the last one a task may have"
TOP_ID = "this file holds the last task id there is, so no new task can be given an id"
TOP_ID_RECORDS = "the records name the last task id there is, so no new task can be given an id"
NO_TITLE = "the front matter has no title"
NO_STATUS = "the front matter has no status"
BAD_STATUS = "the status is not open or retired"
NO_PRIORITY = "the front matter has no priority"
BAD_PRIORITY = "the priority is not p1, p2 or p3"
BAD_HOLD = "hold is not empty or one word"
NO_OPENED = "the front matter has no opened date"
BAD_OPENED = "the opened date is not a date written YYYY-MM-DD"
NO_RETIRED = "a retired task has no retired date"
BAD_RETIRED = "the retired date is not a date written YYYY-MM-DD"
OPEN_RETIRED = "an open task carries a retired date"
NO_LEDE = "the lede is missing: one to four lines under the title"
LONG_LEDE = "the lede runs past four lines"
PLACEHOLDER_LEDE = "the lede is still the new file's placeholder"
SECTION_NOT_FOUND = "section not found: ## %s"
NO_PLAIN = "no plain words yet"
NO_NEXT = "the next step is empty"
UNDATED_ENTRY = "this log entry does not start with a date written YYYY-MM-DD"
NO_SESSION = "this log entry does not end with a session's short id"
GONE = "%s is named in the records but has no file here (a task file is never deleted)"
NO_SUCH_TASK = "names %s, which has no file"
NEVER_USED = "names %s, an id never used"
OK_TASKS = "%s: %d task files read; front matter, lede, the six sections and the log checked"
OK_IDS = "%s: %d task ids, none claimed twice; the next free id is %s"
SKIPPED = "tasks: %s"
BAD_TYPE = "the type is not one of the project's task types, `task_types` in config.json"
BAD_PARENT = "the parent is not a task id, T<n>"
OWN_PARENT = "the task is its own parent"
NO_PARENT = "the parent %s is no task's id"
PARENT_LOOP = "the parents run in a loop: %s"
LOOP_SHOWN = 10
LOOP_MORE = "…"
OUT_OF_RANGE = "the id lies in the range %s, kept for %s, and the task's parent is not %s"
RANGES_OVERLAP = "the ranges %s and %s overlap"
CONFIG_IGNORED = "%s ignored (%s)"
CONFIG_PATH = "%s/%s" % (paths.LEDGER, paths.CONFIG)

# Why a new task or a range was not written. Fixed words.
NEW_BAD_TYPE = "the type is not one of the project's task types, `task_types` in config.json: %s"
NO_TYPES = "it lists none"
NEW_BAD_PARENT = "the parent is not a task id, T<n>"
NEW_NO_PARENT = "the parent %s is not a task: no file in the tasks folder has that id"
NEW_BAD_ID = "the id is not a task id, T<n>"
NEW_ID_TAKEN = "%s is taken: %s has it"
NEW_ID_KEPT = "%s lies in the range %s, kept for %s; a task there has %s as its parent"
NEW_ID_RECORDED = ("%s is named in the records though no file has it, and an id is never given twice; leave out --id "
                   "to take the next free id")
NEW_ID_PAST = ("%s lies past %s, the next free id, and --id never moves the counter: it fills a gap below it or a "
               "place in a kept range; leave out --id to take %s, or keep a range first with `%s task reserve`")
RANGE_FULL = "The range %s kept for %s is full, so the task took the next free id outside every range."
RANGES_FULL = "The ranges %s kept for %s are full, so the task took the next free id outside every range."
BAD_RANGE = "a range is two task ids joined by a hyphen, the first no higher than the last, as in T40-T49"
WIDE_RANGE = "the range holds %d ids, and a range holds %d at most"
BAD_HOLDER = ("a range is kept for a task id with a file in the tasks folder, or for a word of lower-case letters, "
              "digits and hyphens that starts with a letter, 20 characters at most, and is not a task id in lower case")
NO_HOLDER = "%s is not a task: no file in the tasks folder has that id"
RANGE_OVERLAPS = "the range overlaps %s, kept for %s"
RANGE_USED = "%s is already a task's id, and that task's parent is not %s"
RANGE_USED_WORD = "%s is already a task's id, and a range kept for a word holds no task yet written"
TOO_MANY_RANGES = "config.json holds %d ranges already, the most it may" % config.MAX_RANGES

_SHORT = re.compile(r"^[0-9a-z]{8}(?:[0-9a-z]{4})?$")
_ENTRY_DATE = re.compile(r"^(?:\*\*)?(\d{4}-\d\d-\d\d)")
_ITEM = re.compile(r"^ {0,3}[-*+][ \t]+(.*)$")
_WORD = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_SEPARATORS = "·|"


@dataclass
class LogEntry:
    """One entry of a task's log: its first line, its date, the session that wrote it, and its text."""

    line: int
    date: str
    session: str
    text: str


@dataclass
class Task:
    """One task file as read. A field is '' when the file does not say it."""

    id: str
    number: int
    path: str
    read: bool = False
    has_front_matter: bool = False
    meta: Dict[str, frontmatter.Value] = field(default_factory=dict)
    title: str = ""
    type: str = ""
    status: str = ""
    priority: str = ""
    parent: str = ""
    hold: str = ""
    opened: str = ""
    retired: str = ""
    heading: str = ""
    lede: str = ""
    lede_lines: int = 0
    plain: Optional[str] = None
    sections: List[str] = field(default_factory=list)
    log: List[LogEntry] = field(default_factory=list)
    refs: List[refs.Ref] = field(default_factory=list)
    problems: List[Finding] = field(default_factory=list)
    notes: List[Finding] = field(default_factory=list)


@dataclass
class Written:
    """What a write did: the id and the path written, or the reason nothing was; `note` is one line to say too."""

    id: str = ""
    path: str = ""
    reason: str = ""
    note: str = ""


def _fields(text: str) -> List[str]:
    """A log entry's fields: its text cut at each `·` or `|` that has white space on both sides."""
    fields, start = [], 0
    for at, char in enumerate(text):
        if char in _SEPARATORS and 0 < at < len(text) - 1 and text[at - 1].isspace() and text[at + 1].isspace():
            fields.append(text[start:at].strip())
            start = at + 1
    fields.append(text[start:].strip())
    return fields


def _log(section: Optional[files.Section]) -> List[LogEntry]:
    entries: List[LogEntry] = []
    parts: List[List] = []
    if section is None:
        return entries
    for line in section.prose():
        text = line.text
        if not text.strip():
            continue
        item = _ITEM.match(text)
        if item or _ENTRY_DATE.match(text):
            parts.append([line.no, (item.group(1) if item else text).strip()])
        elif parts:
            parts[-1][1] += " " + text.strip()
    for number, text in parts:
        found = _ENTRY_DATE.match(text)
        date = found.group(1) if found and files.is_date(found.group(1)) else ""
        fields = _fields(text)
        last = fields[-1].strip("`").rstrip(".").strip("`")
        session = last if len(fields) > 1 and _SHORT.match(last) else ""
        entries.append(LogEntry(number, date, session, text))
    return entries


def _judge(task: Task, doc: files.Document, outline: files.Shape) -> None:
    path = task.path
    problem = lambda message, line=0: task.problems.append(Finding(path, message, line))
    note = lambda message, line=0: task.notes.append(Finding(path, message, line))
    if not task.has_front_matter:
        problem(frontmatter.NO_FRONT_MATTER)
    else:
        meta = doc.front
        if "id" not in meta.values:
            problem(NO_ID)
        elif meta.text("id") != task.id:
            problem(ID_DIFFERS)
        if not task.title:
            problem(NO_TITLE)
        if "status" not in meta.values or not task.status:
            problem(NO_STATUS)
        elif task.status not in STATUSES:
            problem(BAD_STATUS)
        if not task.priority:
            problem(NO_PRIORITY)
        elif task.priority not in PRIORITIES:
            problem(BAD_PRIORITY)
        if task.hold and not _WORD.match(task.hold):
            problem(BAD_HOLD)
        if task.parent and not refs.is_task(task.parent):
            problem(BAD_PARENT)
        elif task.parent and task.parent == task.id:
            problem(OWN_PARENT)
        if not task.opened:
            problem(NO_OPENED)
        elif not files.is_date(task.opened):
            problem(BAD_OPENED)
        if task.status == "retired" and not task.retired:
            problem(NO_RETIRED)
        elif task.retired and not files.is_date(task.retired):
            problem(BAD_RETIRED)
        elif task.status == "open" and task.retired:
            problem(OPEN_RETIRED)
    if task.lede_lines == 0:
        problem(NO_LEDE)
    elif task.lede_lines > LEDE_MAX:
        problem(LONG_LEDE, outline.lede[LEDE_MAX].no)
    elif task.lede == LEDE_PLACEHOLDER:
        note(PLACEHOLDER_LEDE, outline.lede[0].no)
    for name in SECTIONS:
        if outline.section(name) is None:
            problem(SECTION_NOT_FOUND % name)
    plain = outline.section(PLAIN)
    if plain is not None and task.plain is None:
        note(NO_PLAIN, plain.line)
    following = outline.section(NEXT)
    if following is not None and following.empty():
        note(NO_NEXT, following.line)
    for entry in task.log:
        if not entry.date:
            problem(UNDATED_ENTRY, entry.line)
        elif not entry.session:
            note(NO_SESSION, entry.line)


def read(root: os.PathLike, place: files.Folder, name: str, match: "re.Match[str]") -> Task:
    """One task file of the tasks folder, with its own problems and notes."""
    number = int(match.group(1))
    doc = files.load_in(root, place, name)
    task = Task(id="T%d" % number, number=number, path=doc.path, read=doc.read)
    task.problems.extend(doc.problems)
    if not doc.read:
        return task
    meta = doc.front
    task.has_front_matter = meta.found
    task.meta = dict(meta.values)
    for key in KEYS[1:]:
        setattr(task, key, meta.text(key).strip())
    outline = files.shape(doc.body)
    task.heading = outline.title
    task.lede = " ".join(line.text.strip() for line in outline.lede)
    task.lede_lines = len(outline.lede)
    task.plain = files.first_paragraph(outline.section(PLAIN))
    task.sections = outline.names()
    task.log = _log(outline.section(LOG))
    offset = doc.body_offset()
    task.refs = [refs.Ref(ref.kind, ref.target, ref.start, ref.end, ref.line + offset)
                 for ref in refs.scan(doc.body_text())]
    _judge(task, doc, outline)
    return task


def list_tasks(root: os.PathLike, cfg: object) -> files.Listing:
    """Every task of the project, by number. `reason` says why none were read."""
    place = files.folder(root, cfg, KEY, refs.TASK_FILE)
    listing = files.Listing(folder=place.rel, reason=place.reason, strays=place.strays)
    if place.reason:
        return listing
    listing.items = sorted((read(root, place, name, match) for match, name in place.files),
                           key=lambda task: task.number)
    return listing


def get(root: os.PathLike, cfg: object, task_id: str) -> Optional[Task]:
    """One task by its id, or None when it has no file or the folder cannot be read."""
    if not refs.is_task(task_id):
        return None
    place = files.folder(root, cfg, KEY, refs.TASK_FILE)
    if place.reason:
        return None
    for match, name in place.files:
        if match.group(1) == task_id[1:]:
            return read(root, place, name, match)
    return None


def _taken(listing: files.Listing, used: Iterable[str]) -> Set[int]:
    """Every task id number used: the files' names, the ids their front matter writes, and the records' ids."""
    numbers = {task.number for task in listing.items}
    numbers |= {refs.number(task.meta["id"]) for task in listing.items if refs.is_task(task.meta.get("id"))}
    numbers |= {refs.number(task_id) for task_id in used if refs.is_task(task_id)}
    return numbers


def _highest(listing: files.Listing, used: Iterable[str]) -> int:
    return max(_taken(listing, used) | {0})


def _after(number: int) -> Optional[str]:
    """The id after `number`, or None when it would leave the range a task id may take."""
    task_id = "T%d" % (number + 1)
    return task_id if refs.is_task(task_id) else None


def ranges_of(cfg: object) -> List[config.Range]:
    return list(getattr(cfg, "ranges", None) or [])


def types_of(cfg: object) -> List[str]:
    found = getattr(cfg, "task_types", None)
    return list(config.DEFAULT_TASK_TYPES) if found is None else list(found)


def _outside(taken: Set[int], kept: List[config.Range]) -> Optional[str]:
    """The highest id used outside every range plus one, past any range it falls in; None when no id is left."""
    number = max({n for n in taken if not any(r.holds(n) for r in kept)} | {0}) + 1
    while True:
        holding = next((r for r in kept if r.holds(number)), None)
        if holding is None:
            break
        number = holding.high + 1
    task_id = "T%d" % number
    return task_id if refs.is_task(task_id) else None


def _inside(taken: Set[int], kept: config.Range) -> Optional[str]:
    """The highest id used inside a range plus one, or its first id; None when the range is full."""
    number = max({n for n in taken if kept.holds(n)} | {kept.low - 1}) + 1
    return "T%d" % number if number <= kept.high else None


def ids_left(taken: Set[int], kept: config.Range) -> int:
    return kept.high - max({n for n in taken if kept.holds(n)} | {kept.low - 1})


def next_id(root: os.PathLike, cfg: object, used: Iterable[str] = ()) -> Optional[str]:
    """The highest task id used outside every kept range plus one, past the ranges; None when no id is left.

    It counts the files' names and ids, and the record files' ids in `used`; an id outside the range counts for nothing.
    """
    return _outside(_taken(list_tasks(root, cfg), list(used)), ranges_of(cfg))


def today() -> str:
    return clock.now().date().isoformat()


def new_text(task_id: str, title: str, priority: str = "p2", opened: Optional[str] = None,
             lede: Optional[str] = None, plain: Optional[str] = None, status: str = "open",
             hold: str = "", retired: str = "", sections: Optional[Dict[str, str]] = None,
             type: str = "", parent: str = "") -> str:
    """The text of a new task file, which passes the check as written. Raises ValueError on a bad argument.

    `sections` maps a section's name to its text; `plain` is the text of `## In plain words`.
    """
    filled = dict(sections or {})
    if plain:
        filled[PLAIN] = plain
    title = frontmatter.one_line(title).strip()
    opened = opened or today()
    if not refs.is_task(task_id) or not title or priority not in PRIORITIES or status not in STATUSES \
            or (hold and not _WORD.match(hold)) or not files.is_date(opened) \
            or (retired and not files.is_date(retired)) or ((status == "retired") != bool(retired)) \
            or (type and not config.is_type(type)) or (parent and (not refs.is_task(parent) or parent == task_id)):
        raise ValueError("bad task field")
    head = frontmatter.dump([("id", task_id), ("title", title), ("type", type), ("status", status),
                             ("priority", priority), ("parent", parent), ("hold", hold), ("opened", opened),
                             ("retired", retired)])
    lede_text = frontmatter.one_line(lede).strip() if lede else LEDE_PLACEHOLDER
    body = ["", "# %s · %s" % (task_id, title), "", lede_text, ""]
    for name in SECTIONS:
        body.append("## %s" % name)
        body.append("")
        if filled.get(name):
            body += [filled[name].strip(), ""]
    return head + "\n".join(body)


def _holder_of(listing: files.Listing, number: int) -> Optional[Task]:
    """The task whose file's name or written id is this number."""
    for task in listing.items:
        if task.number == number or task.meta.get("id") == "T%d" % number:
            return task
    return None


def _refusal(listing: files.Listing, cfg: object, task_id: Optional[str], kind: str, parent: str,
             used: Iterable[str] = ()) -> Optional[str]:
    """Why a new task with these fields may not be written; None when it may. `used` holds the records' task ids."""
    types = types_of(cfg)
    if kind and kind not in types:
        return NEW_BAD_TYPE % (", ".join(types) if types else NO_TYPES)
    if parent and not refs.is_task(parent):
        return NEW_BAD_PARENT
    if parent and not any(task.id == parent for task in listing.items):
        return NEW_NO_PARENT % parent
    if task_id is None:
        return None
    if not refs.is_task(task_id):
        return NEW_BAD_ID
    number = refs.number(task_id)
    holder = _holder_of(listing, number)
    if holder is not None:
        return NEW_ID_TAKEN % (task_id, holder.path)
    taken = _taken(listing, used)
    if number in taken:
        return NEW_ID_RECORDED % task_id
    kept = ranges_of(cfg)
    for found in kept:
        if found.holds(number) and found.for_task and found.holder != parent:
            return NEW_ID_KEPT % (task_id, found.ids, found.holder, found.holder)
    free = _outside(taken, kept)
    if free is not None and number > refs.number(free) and not any(found.holds(number) for found in kept):
        return NEW_ID_PAST % (task_id, free, free, brand.HANDLE)
    return None


def write_new(root: os.PathLike, cfg: object, title: str, priority: str = "p2", used: Iterable[str] = (),
              task_id: Optional[str] = None, **fields: str) -> Written:
    """Write a new task, never replacing a file: with `task_id` when it is a gap never used or a place in a kept
    range, else with the next free id inside a range kept for its parent, else outside every range. `fields` go to
    `new_text`."""
    used = list(used)
    listing = list_tasks(root, cfg)
    parent = fields.get("parent") or ""
    reason = None if listing.reason else _refusal(listing, cfg, task_id, fields.get("type") or "", parent, used)
    if reason is not None:
        return Written(reason=reason)
    path, reason = files.ensure_folder(root, cfg, KEY)
    if path is None:
        return Written(reason=reason)
    place = files.folder(root, cfg, KEY, refs.TASK_FILE)
    if place.reason:
        return Written(reason=place.reason)
    listing = list_tasks(root, cfg)
    reason = _refusal(listing, cfg, task_id, fields.get("type") or "", parent, used)
    if reason is not None:
        return Written(reason=reason)
    if task_id is not None:
        name = "%s.md" % task_id
        if files.write_new(root, place, name, new_text(task_id, title, priority, **fields)):
            return Written(id=task_id, path="%s/%s" % (place.rel, name))
        return Written(reason=NEW_ID_TAKEN % (task_id, "%s/%s" % (place.rel, name)))
    taken = _taken(listing, used)
    kept = ranges_of(cfg)
    held = [r for r in kept if parent and r.holder == parent]
    note = ""
    for _ in range(MAX_TRIES):
        chosen = next((found for found in (_inside(taken, r) for r in held) if found), None)
        if chosen is None and held and not note:
            note = (RANGE_FULL if len(held) == 1 else RANGES_FULL) % (", ".join(r.ids for r in held), parent)
        chosen = chosen or _outside(taken, kept)
        if chosen is None:
            return Written(reason=NO_ID_LEFT)
        name = "%s.md" % chosen
        if files.write_new(root, place, name, new_text(chosen, title, priority, **fields)):
            return Written(id=chosen, path="%s/%s" % (place.rel, name), note=note)
        taken.add(refs.number(chosen))
    return Written(reason=files.UNREADABLE_FOLDER)


def reserve(root: os.PathLike, cfg: object, ids: str, holder: str) -> Tuple[Optional[config.Range], str]:
    """A new range kept for `holder` (a task id or a word), or None with the reason it may not be kept."""
    found = config.parse_range(ids, "x")
    if found is None:
        parts = ids.split("-") if isinstance(ids, str) else []
        if len(parts) == 2 and all(refs.is_task(part) for part in parts) \
                and refs.number(parts[0]) <= refs.number(parts[1]):
            return None, WIDE_RANGE % (refs.number(parts[1]) - refs.number(parts[0]) + 1, config.RANGE_WIDTH)
        return None, BAD_RANGE
    listing = list_tasks(root, cfg)
    if refs.is_task(holder):
        if not any(task.id == holder for task in listing.items):
            return None, NO_HOLDER % holder
    elif not config.is_purpose(holder):
        return None, BAD_HOLDER
    wanted = config.Range(found.low, found.high, holder)
    kept = ranges_of(cfg)
    if len(kept) >= config.MAX_RANGES:
        return None, TOO_MANY_RANGES
    for other in kept:
        if other.overlaps(wanted):
            return None, RANGE_OVERLAPS % (other.ids, other.holder)
    for task in listing.items:
        numbers = {task.number}
        if refs.is_task(task.meta.get("id")):
            numbers.add(refs.number(task.meta["id"]))
        inside = sorted(n for n in numbers if wanted.holds(n))
        if inside and not (wanted.for_task and task.parent == holder):
            return None, (RANGE_USED % ("T%d" % inside[0], holder) if wanted.for_task
                          else RANGE_USED_WORD % ("T%d" % inside[0]))
    return wanted, ""


def ranges(root: os.PathLike, cfg: object, used: Iterable[str] = ()) -> List[Tuple[config.Range, int]]:
    """Every kept range in the settings' order, with how many of its ids are left to give."""
    taken = _taken(list_tasks(root, cfg), list(used))
    return [(kept, ids_left(taken, kept)) for kept in ranges_of(cfg)]


def _loops(listing: files.Listing) -> Dict[str, List[str]]:
    """For each task on a loop of parents, the loop from it back to it, at most LOOP_SHOWN ids before `…`.

    One walk up from each task not yet seen, marking each task it passes; a walk that meets its own mark has found
    a loop, and one that meets a finished task stops there. Each task is walked once."""
    have = {task.id for task in listing.items}
    up = {task.id: task.parent for task in listing.items
          if refs.is_task(task.parent) and task.parent != task.id and task.parent in have}
    walking, done = 1, 2
    mark: Dict[str, int] = {}
    out: Dict[str, List[str]] = {}
    for start in up:
        if start in mark:
            continue
        path, at = [], start
        while at in up and at not in mark:
            mark[at] = walking
            path.append(at)
            at = up[at]
        if mark.get(at) == walking:
            ring = path[path.index(at):]
            shown = min(len(ring), LOOP_SHOWN)
            for index, task_id in enumerate(ring):
                turned = ring[index:index + shown] + ring[:max(0, index + shown - len(ring))]
                out[task_id] = turned + ([LOOP_MORE] if len(ring) > LOOP_SHOWN else []) + [task_id]
        for task_id in path:
            mark[task_id] = done
    return out


def family(listing: files.Listing, cfg: object) -> Dict[str, List[Finding]]:
    """Each task's problems that read the settings or more than one task, by its path: a type not in the list, a
    parent with no file, a loop of parents, an id in a range kept for another task."""
    types = types_of(cfg)
    have = {task.id for task in listing.items}
    loops = _loops(listing)
    kept = ranges_of(cfg)
    out: Dict[str, List[Finding]] = {}
    for task in listing.items:
        found: List[Finding] = []
        if task.type and task.type not in types:
            found.append(Finding(task.path, BAD_TYPE))
        if refs.is_task(task.parent) and task.parent != task.id and task.parent not in have:
            found.append(Finding(task.path, NO_PARENT % task.parent))
        if task.id in loops:
            found.append(Finding(task.path, PARENT_LOOP % " → ".join(loops[task.id])))
        for block in kept:
            if block.for_task and block.holds(task.number) and task.parent != block.holder:
                found.append(Finding(task.path, OUT_OF_RANGE % (block.ids, block.holder, block.holder)))
        if found:
            out.setdefault(task.path, []).extend(found)
    return out


def _family(report: Report, listing: files.Listing, cfg: object) -> None:
    """Types, parents and ranges: the rules that read the settings or more than one task."""
    for found in family(listing, cfg).values():
        report.problems.extend(found)
    kept = ranges_of(cfg)
    for index, first in enumerate(kept):
        for second in kept[index + 1:]:
            if first.overlaps(second):
                report.problems.append(Finding(CONFIG_PATH, RANGES_OVERLAP % (first.ids, second.ids)))
    for why, where in getattr(cfg, "problems", None) or []:
        if where.split("[")[0] in ("task_types", "ranges"):
            report.problems.append(Finding(CONFIG_PATH, CONFIG_IGNORED % (where, why)))


def check(root: os.PathLike, cfg: object, used: Iterable[str] = ()) -> Report:
    """Every rule of a task file, for every task; `used` holds the task ids the record files name."""
    used = sorted({task_id for task_id in used if refs.is_task(task_id)}, key=refs.number)
    report = Report()
    listing = list_tasks(root, cfg)
    if listing.reason:
        report.skipped.append(SKIPPED % listing.reason)
        return report
    report.notes.extend(Finding(path, files.STRAY_NAME) for path in listing.strays)
    claimed: Dict[str, List[Task]] = {}
    for task in listing.items:
        report.problems.extend(task.problems)
        report.notes.extend(task.notes)
        meta_id = task.meta.get("id")
        claimed.setdefault(meta_id if refs.is_task(meta_id) else task.id, []).append(task)
        if refs.is_task(meta_id) and meta_id != task.id:
            claimed.setdefault(task.id, []).append(task)
    _family(report, listing, cfg)
    highest = _highest(listing, used)
    free = _outside(_taken(listing, used), ranges_of(cfg))
    shared = False
    for task_id, holders in claimed.items():
        if len({task.path for task in holders}) > 1:
            shared = True
            for task in holders:
                report.problems.append(Finding(task.path, SHARED_ID % free if free else SHARED_ID_FULL))
    if free is None:
        tops = [task.path for task in listing.items
                if task.number == highest or task.meta.get("id") == "T%d" % highest]
        for path in tops or [listing.folder]:
            report.problems.append(Finding(path, TOP_ID if tops else TOP_ID_RECORDS))
    have = {task.id for task in listing.items}
    for task_id in used:
        if task_id not in have:
            report.problems.append(Finding(listing.folder, GONE % task_id))
    for task in listing.items:
        for ref in task.refs:
            if ref.kind != refs.TASK or ref.target in have or ref.target == task.id:
                continue
            message = NEVER_USED if refs.number(ref.target) > highest else NO_SUCH_TASK
            report.notes.append(Finding(task.path, message % ref.target, ref.line))
    report.ok.append(OK_TASKS % (listing.folder, len(listing.items)))
    if not shared and free:
        report.ok.append(OK_IDS % (listing.folder, len(claimed), free))
    return report
