"""Ideas, one file each for life (`<slug>.md`), and reading notes (`YYYY-MM-DD-<slug>.md`), with the links between them."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import files, frontmatter, handoffs, refs, tasks
from .files import Finding, Report

KEY = "ideas"
READING_KEY = "reading"
STATUSES = ("raw", "testing", "kept", "parked", "killed", "merged")
SET_ASIDE = ("killed", "parked")
CLOSED = ("killed", "merged")
DECIDED = ("kept", "killed", "merged")
PROPOSERS = ("me", "agent")
CHECKED = ("yes", "no")
CLAIM, HOW, OUTCOME, REVISIT = "Claim", "How we would test it", "Outcome", "Revisit if"
SECTIONS = (CLAIM, HOW, OUTCOME, REVISIT)
REQUIRED = (CLAIM, HOW, OUTCOME)
READING_SECTIONS = ("What the source says", "What it means for the project")
IDEA, READING = "idea", "reading"

# What the check says. Fixed words.
NO_TITLE = "the file has no title: a `# ` heading after the front matter"
NO_STATUS = "the front matter has no status"
BAD_STATUS = "the status is not one of raw, testing, kept, parked, killed, merged"
NO_PROPOSER = "proposed_by is empty: a person writes me, an agent writes agent"
BAD_PROPOSER = "proposed_by is not me or agent"
NO_OPENED = "the front matter has no opened date"
BAD_OPENED = "the opened date is not a date written YYYY-MM-DD"
BAD_TASK_ID = "an item of tasks is not a task id"
NO_SUCH_TASK = "tasks names %s, which has no file"
BAD_MERGED_INTO = "merged_into does not name an idea"
SECTION_NOT_FOUND = "section not found: ## %s"
NO_REVISIT = "a %s idea needs a ## Revisit if section with text in it"
NO_OUTCOME = "a %s idea has no dated Outcome entry yet"
NO_CHECKED = "the front matter has no checked: yes or no"
BAD_CHECKED = "checked is not yes or no"
BAD_READING_DATE = "the date in the file's name is not a real date"
SHARED_SLUG = "another reading note has this slug; [[%s]] reaches the newest"
SHADOWED = "an idea has this slug too; [[%s]] reaches the idea"
MALFORMED = "this [[...]] is not a slug: lower-case letters, digits and single hyphens"
DANGLING = "[[%s]] names no idea and no reading note"
CITES_CLOSED = "this open task cites [[%s]], which is %s"
OK_IDEAS = "%s: %d ideas read; front matter, title, sections and dated outcomes checked"
OK_READING = "%s: %d reading notes read; checked and title checked"
OK_LINKS = "%d files scanned for [[...]]: %d links, every one checked"
SKIPPED = "%s: %s"
SKIPPED_LINKS = "links: [[...]] cannot be checked without the ideas folder"

_OUTCOME_DATE = re.compile(r"^ {0,3}(?:[-*+][ \t]+)?(?:#{3,6}[ \t]+)?(?:\*\*)?(\d{4}-\d\d-\d\d)")


@dataclass
class Outcome:
    """One dated entry under `## Outcome`: its date, its line, and the line's text."""

    date: str
    line: int
    text: str


@dataclass
class Idea:
    """One idea file as read. A field is '' when the file does not say it."""

    slug: str
    path: str
    read: bool = False
    has_front_matter: bool = False
    meta: Dict[str, frontmatter.Value] = field(default_factory=dict)
    title: str = ""
    status: str = ""
    proposed_by: str = ""
    opened: str = ""
    tasks: List[str] = field(default_factory=list)
    merged_into: str = ""
    sections: List[str] = field(default_factory=list)
    outcomes: List[Outcome] = field(default_factory=list)
    latest_outcome: str = ""
    has_revisit: bool = False
    cites: List[str] = field(default_factory=list)
    cites_reading: List[str] = field(default_factory=list)
    cited_by: List[str] = field(default_factory=list)
    cited_by_tasks: List[str] = field(default_factory=list)
    refs: List[refs.Ref] = field(default_factory=list)
    problems: List[Finding] = field(default_factory=list)
    notes: List[Finding] = field(default_factory=list)


@dataclass
class Reading:
    """One reading note as read: `checked` is yes, no, or '' when the file does not say."""

    slug: str
    date: str
    path: str
    read: bool = False
    title: str = ""
    checked: str = ""
    meta: Dict[str, frontmatter.Value] = field(default_factory=dict)
    cited_by: List[str] = field(default_factory=list)
    refs: List[refs.Ref] = field(default_factory=list)
    problems: List[Finding] = field(default_factory=list)


@dataclass
class Ideas:
    """The ideas and the reading notes, with the links between them filled in."""

    ideas: files.Listing = field(default_factory=files.Listing)
    reading: files.Listing = field(default_factory=files.Listing)

    def idea(self, slug: str) -> Optional[Idea]:
        for item in self.ideas.items:
            if item.slug == slug:
                return item
        return None

    def note(self, slug: str) -> Optional[Reading]:
        """The newest reading note of a slug."""
        found = [item for item in self.reading.items if item.slug == slug]
        return max(found, key=lambda item: (item.date, item.path)) if found else None

    def resolve(self, slug: str) -> Optional[Tuple[str, str]]:
        """Where `[[slug]]` leads: (`idea`, path), else (`reading`, path), else None."""
        item = self.idea(slug)
        if item is not None:
            return IDEA, item.path
        note = self.note(slug)
        if note is not None:
            return READING, note.path
        return None


@dataclass
class Written:
    """What a write did: the path written, or the reason nothing was."""

    path: str = ""
    reason: str = ""


EXISTS = "a file of that name exists already"


def _scan(doc: files.Document) -> List[refs.Ref]:
    offset = doc.body_offset()
    return [refs.Ref(ref.kind, ref.target, ref.start, ref.end, ref.line + offset) for ref in refs.scan(doc.body_text())]


def _outcomes(section: Optional[files.Section]) -> List[Outcome]:
    if section is None:
        return []
    found = []
    for line in section.prose():
        match = _OUTCOME_DATE.match(line.text)
        if match and files.is_date(match.group(1)):
            found.append(Outcome(match.group(1), line.no, line.text.strip()))
    return found


def read_idea(root: os.PathLike, place: files.Folder, name: str, match: "re.Match[str]") -> Idea:
    """One idea file, with the problems it holds on its own."""
    doc = files.load_in(root, place, name)
    item = Idea(slug=match.group(1), path=doc.path, read=doc.read)
    item.problems.extend(doc.problems)
    if not doc.read:
        return item
    meta = doc.front
    item.has_front_matter = meta.found
    item.meta = dict(meta.values)
    item.status = meta.text("status").strip()
    item.proposed_by = meta.text("proposed_by").strip()
    item.opened = meta.text("opened").strip()
    item.tasks = [task_id.strip() for task_id in meta.items("tasks")]
    item.merged_into = meta.text("merged_into").strip()
    outline = files.shape(doc.body)
    item.title = outline.title
    item.sections = outline.names()
    item.outcomes = _outcomes(outline.section(OUTCOME))
    item.latest_outcome = max((entry.date for entry in item.outcomes), default="")
    revisit = outline.section(REVISIT)
    item.has_revisit = revisit is not None and any(line.text.strip() for line in revisit.prose())
    item.refs = _scan(doc)

    problem = lambda message, line=0: item.problems.append(Finding(item.path, message, line))
    if not meta.found:
        problem(frontmatter.NO_FRONT_MATTER)
    else:
        if not item.status:
            problem(NO_STATUS)
        elif item.status not in STATUSES:
            problem(BAD_STATUS)
        if not item.proposed_by:
            problem(NO_PROPOSER)
        elif item.proposed_by not in PROPOSERS:
            problem(BAD_PROPOSER)
        if not item.opened:
            problem(NO_OPENED)
        elif not files.is_date(item.opened):
            problem(BAD_OPENED)
        if any(not refs.is_task(task_id) for task_id in item.tasks):
            problem(BAD_TASK_ID)
    if not outline.title_line:
        problem(NO_TITLE)
    for name_ in REQUIRED:
        if outline.section(name_) is None:
            problem(SECTION_NOT_FOUND % name_)
    if item.status in SET_ASIDE and not item.has_revisit:
        problem(NO_REVISIT % item.status)
    if item.status in DECIDED and not item.outcomes:
        item.notes.append(Finding(item.path, NO_OUTCOME % item.status))
    return item


def read_note(root: os.PathLike, place: files.Folder, name: str, match: "re.Match[str]") -> Reading:
    """One reading note, with the problems it holds on its own."""
    date, slug = match.groups()
    doc = files.load_in(root, place, name)
    item = Reading(slug=slug, date=date, path=doc.path, read=doc.read)
    item.problems.extend(doc.problems)
    if not files.is_date(date):
        item.problems.append(Finding(item.path, BAD_READING_DATE))
    if not doc.read:
        return item
    item.meta = dict(doc.front.values)
    item.checked = doc.front.text("checked").strip()
    outline = files.shape(doc.body)
    item.title = outline.title
    item.refs = _scan(doc)
    if not doc.front.found:
        item.problems.append(Finding(item.path, frontmatter.NO_FRONT_MATTER))
    elif not item.checked:
        item.problems.append(Finding(item.path, NO_CHECKED))
    elif item.checked not in CHECKED:
        item.problems.append(Finding(item.path, BAD_CHECKED))
    if not outline.title_line:
        item.problems.append(Finding(item.path, NO_TITLE))
    return item


def _read_folder(root, cfg, key, pattern, reader) -> files.Listing:
    place = files.folder(root, cfg, key, pattern)
    listing = files.Listing(folder=place.rel, reason=place.reason, strays=place.strays)
    if not place.reason:
        listing.items = [reader(root, place, name, match) for match, name in place.files]
    return listing


def list_ideas(root: os.PathLike, cfg: object, task_list: Optional[files.Listing] = None) -> Ideas:
    """Every idea by slug and every reading note by date, with `cites`, `cited_by` and `cited_by_tasks` filled in."""
    found = Ideas(
        ideas=_read_folder(root, cfg, KEY, refs.IDEA_FILE, read_idea),
        reading=_read_folder(root, cfg, READING_KEY, refs.READING_FILE, read_note),
    )
    for item in found.ideas.items:
        for ref in item.refs:
            if ref.kind != refs.IDEA or ref.target == item.slug:
                continue
            where = found.resolve(ref.target)
            if where and where[0] == IDEA and ref.target not in item.cites:
                item.cites.append(ref.target)
                found.idea(ref.target).cited_by.append(item.slug)
            elif where and where[0] == READING and ref.target not in item.cites_reading:
                item.cites_reading.append(ref.target)
                found.note(ref.target).cited_by.append(item.slug)
    task_list = task_list if task_list is not None else tasks.list_tasks(root, cfg)
    for task in task_list.items:
        for slug in sorted({ref.target for ref in task.refs if ref.kind == refs.IDEA}):
            item = found.idea(slug)
            if item is not None:
                item.cited_by_tasks.append(task.id)
    return found


def get(root: os.PathLike, cfg: object, slug: str) -> Optional[Idea]:
    """One idea by its slug, with its links both ways."""
    if not refs.is_slug(slug):
        return None
    return list_ideas(root, cfg).idea(slug)


def new_text(slug: str, title: str, opened: Optional[str] = None, status: str = "raw", proposed_by: str = "",
             task_ids: tuple = (), claim: Optional[str] = None, how: Optional[str] = None,
             outcomes: tuple = (), revisit: Optional[str] = None, merged_into: str = "") -> str:
    """The text of a new idea. `proposed_by` is left empty unless given: the check asks for it until it is filled."""
    title = frontmatter.one_line(title).strip()
    opened = opened or tasks.today()
    if not refs.is_slug(slug) or not title or status not in STATUSES or proposed_by not in ("",) + PROPOSERS \
            or not files.is_date(opened) or not all(refs.is_task(t) for t in task_ids) \
            or (merged_into and not refs.is_slug(merged_into)):
        raise ValueError("bad idea field")
    pairs = [("status", status), ("proposed_by", proposed_by), ("opened", opened), ("tasks", list(task_ids))]
    if merged_into:
        pairs.append(("merged_into", merged_into))
    body = ["", "# %s" % title, ""]
    filled = {CLAIM: claim, HOW: how, OUTCOME: "\n".join("- %s" % line for line in outcomes), REVISIT: revisit}
    for name in SECTIONS:
        if name == REVISIT and not revisit and status not in SET_ASIDE:
            continue
        body += ["## %s" % name, ""]
        if filled[name]:
            body += [filled[name].strip(), ""]
    return frontmatter.dump(pairs) + "\n".join(body)


def new_reading_text(title: str, checked: str = "no") -> str:
    """The text of a new reading note."""
    title = frontmatter.one_line(title).strip()
    if not title or checked not in CHECKED:
        raise ValueError("bad reading field")
    body = ["", "# %s" % title, ""]
    for name in READING_SECTIONS:
        body += ["## %s" % name, ""]
    return frontmatter.dump([("checked", checked)]) + "\n".join(body)


def write_new(root: os.PathLike, cfg: object, slug: str, title: str, **fields) -> Written:
    """Write a new idea file; never replaces a file. `fields` go to `new_text`."""
    text = new_text(slug, title, **fields)
    return _write(root, cfg, KEY, refs.IDEA_FILE, "%s.md" % slug, text)


def write_new_reading(root: os.PathLike, cfg: object, slug: str, title: str, checked: str = "no",
                      day: Optional[str] = None) -> Written:
    """Write a new reading note dated today; never replaces a file."""
    day = day or tasks.today()
    if not refs.is_slug(slug) or not files.is_date(day):
        raise ValueError("bad reading name")
    return _write(root, cfg, READING_KEY, refs.READING_FILE, "%s-%s.md" % (day, slug), new_reading_text(title, checked))


def _write(root, cfg, key, pattern, name, text) -> Written:
    path, reason = files.ensure_folder(root, cfg, key)
    if path is None:
        return Written(reason=reason)
    place = files.folder(root, cfg, key, pattern)
    if place.reason:
        return Written(reason=place.reason)
    if not files.write_new(root, place, name, text):
        return Written(reason=EXISTS)
    return Written(path="%s/%s" % (place.rel, name))


def check(root: os.PathLike, cfg: object) -> Report:
    """Every rule of an idea and a reading note, and every `[[...]]` in tasks, hand-offs, ideas and reading notes."""
    report = Report()
    task_list = tasks.list_tasks(root, cfg)
    found = list_ideas(root, cfg, task_list)
    have_tasks = None if task_list.reason else {task.id for task in task_list.items}
    for label, listing in ((KEY, found.ideas), (READING_KEY, found.reading)):
        if listing.reason:
            report.skipped.append(SKIPPED % (label, listing.reason))
        report.notes.extend(Finding(path, files.STRAY_NAME) for path in listing.strays)
    for item in found.ideas.items:
        report.problems.extend(item.problems)
        report.notes.extend(item.notes)
        if have_tasks is not None:
            for task_id in item.tasks:
                if refs.is_task(task_id) and task_id not in have_tasks:
                    report.problems.append(Finding(item.path, NO_SUCH_TASK % task_id))
        if item.merged_into and found.idea(item.merged_into) is None:
            report.problems.append(Finding(item.path, BAD_MERGED_INTO))
    newest: Dict[str, Reading] = {}
    for note in found.reading.items:
        report.problems.extend(note.problems)
        if found.idea(note.slug) is not None:
            report.notes.append(Finding(note.path, SHADOWED % note.slug))
        if note.slug in newest:
            report.notes.append(Finding(note.path, SHARED_SLUG % note.slug))
        newest[note.slug] = note

    if found.ideas.reason:
        report.skipped.append(SKIPPED_LINKS)
        return report
    hand_list = handoffs.list_handoffs(root, cfg)
    holders: List[Tuple[str, List[refs.Ref], Optional[tasks.Task]]] = []
    holders += [(task.path, task.refs, task) for task in task_list.items]
    holders += [(item.path, item.refs, None) for item in hand_list.items]
    holders += [(item.path, item.refs, None) for item in found.ideas.items]
    holders += [(note.path, note.refs, None) for note in found.reading.items]
    links = 0
    for path, held, task in holders:
        for ref in held:
            if ref.kind == refs.MALFORMED:
                report.problems.append(Finding(path, MALFORMED, ref.line))
                continue
            if ref.kind != refs.IDEA:
                continue
            links += 1
            where = found.resolve(ref.target)
            if where is None:
                report.problems.append(Finding(path, DANGLING % ref.target, ref.line))
                continue
            idea = found.idea(ref.target)
            if task is not None and task.status == "open" and idea is not None and idea.status in CLOSED:
                report.notes.append(Finding(path, CITES_CLOSED % (ref.target, idea.status), ref.line))
    report.ok.append(OK_IDEAS % (found.ideas.folder, len(found.ideas.items)))
    if not found.reading.reason:
        report.ok.append(OK_READING % (found.reading.folder, len(found.reading.items)))
    report.ok.append(OK_LINKS % (len(holders), links))
    return report
