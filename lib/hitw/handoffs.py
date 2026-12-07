"""Hand-offs: `YYYY-MM-DD-t<n>-<slug>.md`, one per thread a session leaves, frozen once a session takes it."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

from . import files, frontmatter, refs, tasks
from .files import Finding, Report

KEY = "handoffs"
SECTIONS = ("The thread in plain words", "Start here", "Current state", "Decisions", "Next steps", "Pointers")
TAKEN = "Taken by session %s on %s."
TAKEN_START = "Taken by"

# What the check says. Fixed words.
NO_TITLE = "the hand-off has no title: a `# ` heading on its first line"
SECTION_NOT_FOUND = "section not found: ## %s"
BAD_DATE = "the date in the file's name is not a real date"
BAD_TAKEN = "the line under the title starts like the taken line but does not read `%s`" % (TAKEN % ("<id>", "YYYY-MM-DD"))
NO_TASK = "the hand-off names %s, which has no task file"
OK_HANDOFFS = "%s: %d hand-offs read; name, title, the six sections and the taken line checked"
SKIPPED = "hand-offs: %s"

_TAKEN = re.compile(r"^Taken by session `?([0-9a-z]{8}(?:[0-9a-z]{4})?)`? on (\d{4}-\d\d-\d\d)\.?\s*$")
_SLUG_WORDS = re.compile(r"-+")


@dataclass
class Handoff:
    """One hand-off file as read. `taken_by` is the short id of the session that took it, '' when none has."""

    path: str
    name: str
    date: str
    task: str
    slug: str
    read: bool = False
    title: str = ""
    taken_by: str = ""
    taken_on: str = ""
    sections: List[str] = field(default_factory=list)
    refs: List[refs.Ref] = field(default_factory=list)
    problems: List[Finding] = field(default_factory=list)


@dataclass
class Written:
    """What a write did: the path written, or the reason nothing was."""

    path: str = ""
    reason: str = ""


EXISTS = "a hand-off of that name exists already"


def taken_line(short_id: str, day: str) -> str:
    """The one line a session adds under a hand-off's title when it takes it."""
    return TAKEN % (short_id, day)


def read_taken(line: str) -> Optional[tuple]:
    """(short id, date) from a taken line, or None when the line is not one."""
    found = _TAKEN.match(line.strip())
    if not found or not files.is_date(found.group(2)):
        return None
    return found.group(1), found.group(2)


def read(root: os.PathLike, place: files.Folder, name: str, match: "re.Match[str]") -> Handoff:
    """One hand-off file, with its own problems."""
    date, number, slug = match.groups()
    doc = files.load_in(root, place, name)
    item = Handoff(path=doc.path, name=name, date=date, task="T%s" % number, slug=slug, read=doc.read)
    item.problems.extend(doc.problems)
    if not files.is_date(date):
        item.problems.append(Finding(item.path, BAD_DATE))
    if not doc.read:
        return item
    outline = files.shape(doc.body)
    item.title = outline.title
    item.sections = outline.names()
    if not outline.title_line:
        item.problems.append(Finding(item.path, NO_TITLE))
    elif outline.lede and outline.lede[0].text.strip().startswith(TAKEN_START):
        first = outline.lede[0]
        taken = read_taken(first.text)
        if taken is None:
            item.problems.append(Finding(item.path, BAD_TAKEN, first.no))
        else:
            item.taken_by, item.taken_on = taken
    for section in SECTIONS:
        if outline.section(section) is None:
            item.problems.append(Finding(item.path, SECTION_NOT_FOUND % section))
    offset = doc.body_offset()
    item.refs = [refs.Ref(ref.kind, ref.target, ref.start, ref.end, ref.line + offset)
                 for ref in refs.scan(doc.body_text())]
    return item


def list_handoffs(root: os.PathLike, cfg: object) -> files.Listing:
    """Every hand-off, oldest first: by the date in the name, then by name."""
    place = files.folder(root, cfg, KEY, refs.HANDOFF_FILE)
    listing = files.Listing(folder=place.rel, reason=place.reason, strays=place.strays)
    if place.reason:
        return listing
    found = sorted(place.files, key=lambda pair: (pair[0].group(1), pair[1]))
    listing.items = [read(root, place, name, match) for match, name in found]
    return listing


def newest(root: os.PathLike, cfg: object, task_id: str) -> Optional[Handoff]:
    """A task's newest hand-off, matched exactly on its number; None when it has none."""
    if not refs.is_task(task_id):
        return None
    place = files.folder(root, cfg, KEY, refs.HANDOFF_FILE)
    if place.reason:
        return None
    mine = [(match.group(1), name, match) for match, name in place.files
            if int(match.group(2)) == refs.number(task_id)]
    if not mine:
        return None
    _, name, match = max(mine, key=lambda item: (item[0], item[1]))
    return read(root, place, name, match)


def file_name(task_id: str, slug: str, day: Optional[str] = None) -> str:
    """The file name of a new hand-off. Raises ValueError on a bad task id or slug."""
    day = day or tasks.today()
    if not refs.is_task(task_id) or not refs.is_slug(slug) or not files.is_date(day):
        raise ValueError("bad hand-off name")
    return "%s-t%d-%s.md" % (day, refs.number(task_id), slug)


def new_text(task_id: str, slug: str, title: Optional[str] = None, sections: Optional[dict] = None) -> str:
    """The text of a new hand-off: a title and the six sections, each filled from `sections` when given."""
    if not refs.is_task(task_id) or not refs.is_slug(slug):
        raise ValueError("bad hand-off name")
    title = frontmatter.one_line(title).strip() if title else _SLUG_WORDS.sub(" ", slug)
    body = ["# Hand-off for %s: %s" % (task_id, title), ""]
    for name in SECTIONS:
        body += ["## %s" % name, ""]
        text = (sections or {}).get(name)
        if text:
            body += [text.strip(), ""]
    return "\n".join(body)


def with_taken(text: str, short_id: str, day: str) -> Optional[str]:
    """The text with the taken line under its title; None when it has no title or is taken already."""
    lines = text.split("\n")
    doc = files.from_text("", text)
    outline = files.shape(doc.body)
    if not outline.title_line:
        return None
    if outline.lede and outline.lede[0].text.strip().startswith(TAKEN_START):
        return None
    at = outline.title_line
    return "\n".join(lines[:at] + ["", taken_line(short_id, day)] + lines[at:])


def write_new(root: os.PathLike, cfg: object, task_id: str, slug: str, text: Optional[str] = None,
              day: Optional[str] = None) -> Written:
    """Write a new hand-off dated today; never replaces a file. `text` defaults to `new_text`."""
    name = file_name(task_id, slug, day)
    path, reason = files.ensure_folder(root, cfg, KEY)
    if path is None:
        return Written(reason=reason)
    place = files.folder(root, cfg, KEY, refs.HANDOFF_FILE)
    if place.reason:
        return Written(reason=place.reason)
    if not files.write_new(root, place, name, text if text is not None else new_text(task_id, slug)):
        return Written(reason=EXISTS)
    return Written(path="%s/%s" % (place.rel, name))


def check(root: os.PathLike, cfg: object) -> Report:
    """Every rule of a hand-off file, for every hand-off."""
    report = Report()
    listing = list_handoffs(root, cfg)
    if listing.reason:
        report.skipped.append(SKIPPED % listing.reason)
        return report
    report.notes.extend(Finding(path, files.STRAY_NAME) for path in listing.strays)
    known = tasks.list_tasks(root, cfg)
    have = None if known.reason else {task.id for task in known.items}
    for item in listing.items:
        report.problems.extend(item.problems)
        if have is not None and item.task not in have:
            report.problems.append(Finding(item.path, NO_TASK % item.task))
    report.ok.append(OK_HANDOFFS % (listing.folder, len(listing.items)))
    return report
