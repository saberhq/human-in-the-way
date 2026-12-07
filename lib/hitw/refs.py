"""The three references a project's text may carry: a task `T12`, a question `A12`, an idea `[[slug]]`; and the shape
of a session's id, which only a code span may name."""
from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

TASK = "task"
ASK = "ask"
IDEA = "idea"
MALFORMED = "malformed"
SESSION = "session"

_NUMBER = r"[1-9][0-9]{0,5}"
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"

TASK_ID = re.compile(r"^T%s\Z" % _NUMBER)
ASK_ID = re.compile(r"^A%s\Z" % _NUMBER)
SLUG = re.compile(r"^%s\Z" % _SLUG)
# A session's id as the records keep it: its short id (8 characters, 12 when the 8 are taken) or the full id.
SHORT_ID = re.compile(r"^[0-9a-z]{8}(?:[0-9a-z]{4})?\Z")
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,63}\Z")

TASK_FILE = re.compile(r"^T(%s)\.md\Z" % _NUMBER)
HANDOFF_FILE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})-t(%s)-(%s)\.md\Z" % (_NUMBER, _SLUG))
IDEA_FILE = re.compile(r"^(%s)\.md\Z" % _SLUG)
READING_FILE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})-(%s)\.md\Z" % _SLUG)

# An id counts only when it stands alone: not inside a word, a file name or a path.
_ALONE_BEFORE = r"(?<![\w.\-])(?<![A-Za-z_.]/)"
_ALONE_AFTER = r"(?![\w\-]|\.\w)"
_FIND = re.compile(
    r"\[\[(?P<wiki>[^\[\]\n]{0,120})\]\]"
    r"|%s(?P<id>[TA]%s)%s" % (_ALONE_BEFORE, _NUMBER, _ALONE_AFTER)
)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_TICKS = re.compile(r"`+")


@dataclass(frozen=True)
class Ref:
    """One reference found in a text: its kind, what it names, and where it stands."""

    kind: str
    target: str
    start: int
    end: int
    line: int = 0


def is_task(text: object) -> bool:
    return isinstance(text, str) and TASK_ID.match(text) is not None


def is_ask(text: object) -> bool:
    return isinstance(text, str) and ASK_ID.match(text) is not None


def is_slug(text: object) -> bool:
    return isinstance(text, str) and len(text) <= 80 and SLUG.match(text) is not None


def is_session(text: object) -> bool:
    """Whether a text has the shape of a session's short or full id: 8 to 64 characters, one of them a digit."""
    return isinstance(text, str) and SESSION_ID.match(text) is not None and any(c in "0123456789" for c in text)


def number(ref_id: str) -> int:
    """The number in a task's or a question's id."""
    return int(ref_id[1:])


def find(text: str, line: int = 0) -> Iterator[Ref]:
    """Every reference in a piece of plain text, in order. The caller keeps code out of it."""
    for found in _FIND.finditer(text):
        if found.group("id"):
            ref_id = found.group("id")
            yield Ref(TASK if ref_id[0] == "T" else ASK, ref_id, found.start("id"), found.end("id"), line)
        else:
            inner = found.group("wiki")
            kind = IDEA if is_slug(inner) else MALFORMED
            yield Ref(kind, inner, found.start(), found.end(), line)


def code_spans(line: str) -> List[Tuple[int, int]]:
    """Where the inline code spans of one line start and end: a run of backticks up to the next run of the same length."""
    runs = [(run.start(), run.end()) for run in _TICKS.finditer(line)]
    by_length: dict = {}
    for start, end in runs:
        by_length.setdefault(end - start, []).append(start)
    spans: List[Tuple[int, int]] = []
    at = 0
    for start, end in runs:
        if start < at:
            continue
        starts = by_length[end - start]
        index = bisect_left(starts, end)
        if index < len(starts):
            at = starts[index] + end - start
            spans.append((start, at))
    return spans


def outside_code(line: str) -> List[Tuple[int, str]]:
    """The stretches of one line that are not inside an inline code span, each with its offset."""
    pieces = []
    at = 0
    for start, end in code_spans(line):
        if start > at:
            pieces.append((at, line[at:start]))
        at = end
    if at < len(line):
        pieces.append((at, line[at:]))
    return pieces


def scan(text: str) -> List[Ref]:
    """Every reference in a Markdown text, with its line number; fenced code and code spans are skipped."""
    refs: List[Ref] = []
    fence: Optional[str] = None
    for number_, line in enumerate(text.splitlines(), 1):
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence) \
                    and not line[opened.end():].strip():
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        for offset, piece in outside_code(line):
            for ref in find(piece, number_):
                refs.append(Ref(ref.kind, ref.target, ref.start + offset, ref.end + offset, number_))
    return refs
