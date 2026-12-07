"""The kit's own reader and writer for the flat `key: value` block at the top of a project's Markdown file.

It never raises on a block a person wrote: what it cannot read, it reports with the line's number.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple, Union

DELIMITER = "---"
MAX_FRONT_LINES = 200

Value = Union[str, List[str]]

# What the reader says about a block. Fixed words: they are shown to people and to sessions.
NOT_CLOSED = "the front matter has no closing --- line"
BAD_LINE = "this front-matter line is not `key: value`"
DUPLICATE = "this key appears twice in the front matter"
OPEN_QUOTE = "a quoted value has no closing quote"
AFTER_QUOTE = "text follows a quoted value"
OPEN_LIST = "a list has no closing ]"
UNSAFE_BARE = ("an unquoted value holds `: ` or ` #`, or starts with a sign editors read otherwise, "
               "so editors read it differently: quote it")
NO_FRONT_MATTER = "the file has no front matter"

_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*\Z")
_SAFE_BARE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/+-]*(?: [A-Za-z0-9._/+-]+)*$")
_UNSAFE_START = tuple("\"'[]{}>|*&!%@`,?#-")


@dataclass
class FrontMatter:
    """The block at a file's top. `end` is the line number of its closing line, 0 when there is none."""

    found: bool = False
    values: Dict[str, Value] = field(default_factory=dict)
    notes: Dict[str, str] = field(default_factory=dict)
    quoted: List[str] = field(default_factory=list)
    end: int = 0
    problems: List[Tuple[int, str]] = field(default_factory=list)

    def text(self, key: str) -> str:
        """A value as one string: '' when absent or a list."""
        value = self.values.get(key)
        return value if isinstance(value, str) else ""

    def items(self, key: str) -> List[str]:
        """A value as a list: a bare string becomes a list of one."""
        value = self.values.get(key)
        if isinstance(value, list):
            return list(value)
        return [value] if value else []


def _quoted(raw: str, mark: str) -> Tuple[Optional[str], int]:
    """The text inside a quoted value and the index after its closing mark; (None, 0) when it never closes."""
    out = []
    i = 1
    while i < len(raw):
        c = raw[i]
        if mark == '"' and c == "\\" and i + 1 < len(raw) and raw[i + 1] in '\\"':
            out.append(raw[i + 1])
            i += 2
            continue
        if c == mark:
            if mark == "'" and raw[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(c)
        i += 1
    return None, 0


def _tail(rest: str) -> Tuple[str, bool]:
    """What may follow a quoted value or a list: nothing, or spaces and a `# note`. Returns the note and whether it fits."""
    if not rest.strip():
        return "", True
    found = re.match(r"^[ \t]+#(.*)$", rest)
    if found:
        return found.group(1).strip(), True
    return "", False


def _unsafe(value: str) -> bool:
    return ": " in value or value.endswith(":") or " #" in value or value.startswith(_UNSAFE_START)


def _note_mark(raw: str) -> int:
    """The index of the first `#` that follows a tab or two spaces, or -1."""
    at = raw.find("#")
    while at >= 0:
        if raw[at - 1:at] == "\t" or (at >= 2 and raw[at - 2:at] == "  "):
            return at
        at = raw.find("#", at + 1)
    return -1


def parse_value(raw: str) -> Tuple[Value, str, Optional[str], bool]:
    """One value as written after `key: `. Returns the value, its note, a problem or None, and whether it was quoted."""
    if raw == "":
        return "", "", None, False
    if raw[0] in "\"'":
        inner, after = _quoted(raw, raw[0])
        if inner is None:
            return raw[1:], "", OPEN_QUOTE, True
        note, fits = _tail(raw[after:])
        return inner, note, (None if fits else AFTER_QUOTE), True
    if raw[0] == "[":
        close = raw.find("]")
        if close < 0:
            return [], "", OPEN_LIST, False
        note, fits = _tail(raw[close + 1:])
        items = []
        for part in raw[1:close].split(","):
            part = part.strip()
            if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
                part = part[1:-1]
            if part:
                items.append(part)
        return items, note, (None if fits else AFTER_QUOTE), False
    if raw.startswith("#"):
        return "", raw[1:].strip(), None, False
    note = ""
    at = _note_mark(raw)
    if at >= 0:
        note = raw[at + 1:].strip()
        raw = raw[:at]
    value = raw.strip()
    return value, note, (UNSAFE_BARE if _unsafe(value) else None), False


def parse(text: str) -> FrontMatter:
    """The front matter at the top of a decoded text. A text that does not open with `---` has none."""
    front = FrontMatter()
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != DELIMITER:
        return front
    for index in range(1, min(len(lines), MAX_FRONT_LINES + 1)):
        if lines[index].rstrip() in (DELIMITER, "..."):
            front.end = index + 1
            break
    if not front.end:
        front.problems.append((1, NOT_CLOSED))
        return front
    front.found = True
    for index in range(1, front.end - 1):
        line = lines[index]
        number = index + 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, colon, rest = line.partition(":")
        if not colon or not _KEY.match(key) or (rest and rest[0] not in " \t"):
            front.problems.append((number, BAD_LINE))
            continue
        value, note, problem, quoted = parse_value(rest.strip(" \t"))
        if problem:
            front.problems.append((number, problem))
        if key in front.values:
            front.problems.append((number, DUPLICATE))
            continue
        front.values[key] = value
        if note:
            front.notes[key] = note
        if quoted:
            front.quoted.append(key)
    return front


def one_line(text: object) -> str:
    """A value with every control character turned into a space, so it fits on one line."""
    return "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in str(text))


def quote(text: object) -> str:
    """A value in double quotes that reads back unchanged."""
    return '"%s"' % one_line(text).replace("\\", "\\\\").replace('"', '\\"')


def _written(value: str, force_quote: bool) -> str:
    if force_quote or not _SAFE_BARE.match(value):
        return quote(value)
    return value


def dump(pairs: Sequence[Tuple[str, Value]], quoted: Sequence[str] = ("title",)) -> str:
    """A front-matter block, `---` to `---`, with a newline after each line. Keys in `quoted` are always quoted."""
    out = [DELIMITER]
    for key, value in pairs:
        if isinstance(value, (list, tuple)):
            out.append("%s: [%s]" % (key, ", ".join(_written(one_line(item), False) for item in value)))
        elif value == "" or value is None:
            out.append("%s:" % key)
        else:
            out.append("%s: %s" % (key, _written(one_line(value), key in quoted)))
    out.append(DELIMITER)
    return "\n".join(out) + "\n"
