"""The kit's own Markdown reader: a project's text in, HTML that can only show text out, with the headings beside it.

`render(text, resolve_link)` escapes everything and writes only the tags and attributes listed in `ALLOWED`. A code
span whose whole text names a task, a question, a listed file, an idea or a session the caller knows is a link.
"""
from __future__ import annotations

import html
import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple, Union

from . import frontmatter, refs

# Every tag the reader writes, with every attribute it may carry. Nothing else is ever written.
ALLOWED: Dict[str, frozenset] = {
    "h1": frozenset({"id"}), "h2": frozenset({"id"}), "h3": frozenset({"id"}),
    "h4": frozenset({"id"}), "h5": frozenset({"id"}), "h6": frozenset({"id"}),
    "p": frozenset({"id"}),
    "em": frozenset(), "strong": frozenset(), "code": frozenset(), "br": frozenset(), "hr": frozenset(),
    "pre": frozenset({"class"}),
    "blockquote": frozenset(),
    "ul": frozenset(), "ol": frozenset({"start"}),
    "li": frozenset({"id", "class"}),
    "input": frozenset({"type", "disabled", "checked"}),
    "div": frozenset({"class", "tabindex", "role", "aria-label"}),
    "table": frozenset({"class"}), "thead": frozenset(), "tbody": frozenset(), "tr": frozenset(),
    "th": frozenset({"class", "scope"}), "td": frozenset({"class"}),
    "a": frozenset({"href", "class", "target", "rel", "title", "aria-label"}),
    "img": frozenset({"src", "alt", "title", "loading"}),
    "span": frozenset({"class"}),
}
VOID = frozenset({"br", "hr", "img", "input"})

# Every class the reader writes: a reference that resolved, one that did not, a heading's link to itself, an outside
# link, a task-list item, a table's wrapper, the front matter's table, a column's alignment, and the failed view.
CLASSES = frozenset({
    "d-ref", "d-broken", "d-self", "d-out", "d-task", "d-table", "d-front",
    "d-left", "d-center", "d-right", "d-failed",
})

TABLE_LABEL = "Table"
FRONT_LABEL = "File details"
SELF_LABEL = "Link to this heading"
SELF_MARK = "#"

# What `resolve_link(kind, target)` is asked: a task id, a question id, an idea's slug, a relative path (with its
# `#fragment` already turned into an anchor id), a picture's relative path, or a session's short or full id.
TASK = refs.TASK
ASK = refs.ASK
IDEA = refs.IDEA
PATH = "path"
PICTURE = "picture"
SESSION = refs.SESSION
# An answer that means "show it as plain text": not a link, and not marked broken. `None` means broken.
PLAIN = ""
# Every id the reader writes starts with this; the page's own code uses no id that does.
ID_PREFIX = "md-"
PAGE_PREFIX = "#/"
SESSION_PREFIX = "#board="
PICTURE_PREFIX = "/api/file?path="
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp")

Resolver = Callable[[str, str], Optional[str]]

MAX_DEPTH = 16            # quotes and lists nested deeper than this are shown as text
MAX_TOKENS = 20000        # an inline run with more marks than this is shown as plain text
MAX_PAGE_TOKENS = 200000  # past this many marks in one file, the rest of its inline text is shown as plain text
MAX_UNITS = 30000         # a file with more paragraphs, headings, items and cells than this is shown as plain text
MAX_LINK_SCAN = 200000    # characters spent looking for link targets in one inline run
MAX_DEST = 2048           # characters in one link target
MAX_ADDRESS = 4096        # characters in one address the caller returns
MAX_VISITS = 4           # lines visited across all nesting levels, as a multiple of the file's lines ...
MIN_VISITS = 30000       # ... and never fewer than this
MAX_START = 9999         # an ordered list's first number, past which it is left out
MAX_OPEN = 32            # link and picture openings held at once; past this the oldest is shown as text
MAX_RESOLVES = 2000      # different references asked of the caller in one file; past this one is shown as text
MAX_CODE_RESOLVES = 2000  # different code spans' names asked of the caller in one file; past this one stays code
MAX_LABEL = 1000         # characters of a dated entry's text read for its rail label
MAX_SLUG = 80            # characters of an id after its prefix
MAX_CODE_REF = 256       # characters of a code span read as a name; a longer one stays code
MAX_RAIL_TEXT = 120

_OUTSIDE, _MAIL, _RELATIVE, _REFUSED = "outside", "mail", "relative", "refused"
_UNASKED, _EACH = object(), object()   # this file's own address: not asked yet; or asked anew for each target

_LEAD = re.compile(r"[ \t]+")
_SPLIT = re.compile(r"\r\n|\r|\n")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_ATX = re.compile(r" {0,3}(#{1,6})(?=[ \t]|$)")
_QUOTE = re.compile(r" {0,3}> ?")
_BULLET = re.compile(r" {0,3}([-+*])(?=[ \t]|$)")
_ORDERED = re.compile(r" {0,3}([0-9]{1,9})([.)])(?=[ \t]|$)")
_TASKBOX = re.compile(r"\[([ xX])\](?=[ \t]|$)")
_DELIM_CELL = re.compile(r":?-+:?")
_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_DATED = re.compile(r"(\*\*)?([0-9]{4}-[0-9]{2}-[0-9]{2})(?![\w\-])")

_SPECIAL = re.compile(r"[\\`*_\[\]!<\n]")
_HINT = re.compile(r"[\\`*_\[\]!<\n]|[TA][1-9]|://|\.md")
_TICKS = re.compile(r"`+")
_STARS = re.compile(r"\*+")
_UNDERS = re.compile(r"_+")
_WS = re.compile(r"[ \t]*(?:\n[ \t]*)?")
_DEST = re.compile(r"(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*")
_ANGLE_DEST = re.compile(r"<(?:[^<>\n\\]|\\.)*>")
_TITLE = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|\(((?:[^()\\]|\\.)*)\)', re.S)
_AUTOLINK = re.compile(r"<((?:https?|mailto):[^\s<>]*)>", re.I)
_URL = re.compile(r"(?<![\w/])https?://[^\s<>\"'`\\\[\]]+", re.I)
_PATH = re.compile(r"(?<![\w./\-])\w[\w./\-]*\.md(?:#[\w\-]+)?(?![\w\-#])")
_ESCAPABLE = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_UNESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
_SCHEME = re.compile(r"[a-z][a-z0-9+.\-]{0,31}:")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u0085\u2028\u2029\u202a-\u202e\u2066-\u2069]")
_BAD_URL = re.compile(r"[\s\\<>\"'`\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_BIDI = dict.fromkeys(list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A)))
_PERCENT = re.compile(rb"%([0-9A-Fa-f]{2})")
_SPACE_RUN = re.compile(r"[ \t]{3,}")
_SEPARATORS = " \t:,;.-\u2013\u2014\u00b7"
_STARTS = frozenset("`~-*_#>+=|0123456789")
_HREF_OK = re.compile(r"(?:#/|#board=[0-9a-z]{8}(?:[0-9a-z]{4})?\Z|https?://[^/]|mailto:.)")
_SESSION_HREF = re.compile(r"#board=[0-9a-z]{8}(?:[0-9a-z]{4})?\Z")
_CODE_PATH = re.compile(r"\w[\w./\-]*\.md(?:#[\w\-]+)?")
_TAGS = re.compile(r"<[^>]*>")
_SLUG_KEEP = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
_WEB_TEXT = re.compile(r"(?:https?://|www\.)", re.I)
# A word that reads as a host, once its look-alike characters are folded: a scheme's ":/", a dotted name, four
# numbers joined by dots, or a name with a port.
_HOST_WORD = re.compile(r"[:\uff1a\ua789][/\\\u2044\u2215\u29f8]|(?:[^\W_][\w-]*[.\u3002\uff0e\uff61])+[^\W\d_]{2,}"
                        r"|\d{1,3}(?:[.\u3002\uff0e\uff61]\d{1,3}){3}|[^\W\d_][\w.-]*[:\uff1a\ua789]\d{2,5}(?!\d)")
# A dot written inside brackets, as an address is often written so that it does not become a link.
_BRACKETED_DOT = re.compile(r"[\[({]\s*(?:\.|dot)\s*[\])}]")
_HOST_END = re.compile(r"[/?#\\]")
_CLEAN = dict.fromkeys([c for c in range(32) if c not in (9, 10, 13)] + [127], 0xFFFD)


class _Busy(Exception):
    """An inline run is too large to format; it is shown as text."""


class _TooLarge(Exception):
    """A file nests so deep that reading its blocks visits too many lines; it is shown as plain text."""


@dataclass(frozen=True)
class Heading:
    """A heading of the rail: its level, its text, and the id of its element."""

    level: int
    text: str
    anchor: str


@dataclass(frozen=True)
class Entry:
    """A dated entry of the rail: its date, its text, its element's id, and the anchor of the heading above it."""

    date: str
    text: str
    anchor: str
    heading: str


@dataclass(frozen=True)
class Page:
    """What `render` returns: the HTML, the file's title, the rail in document order, and two flags.

    `title` and every text in the rail are plain text, to be set with `textContent`, never inserted as HTML.
    `failed` is true when the HTML is the whole file as escaped text; `trimmed` is true when a budget shortened
    the rendering of a file that did not fail.
    """

    html: str
    title: str
    rail: Tuple[Union[Heading, Entry], ...]
    failed: bool = False
    trimmed: bool = False

    def as_dict(self) -> dict:
        rail = []
        for item in self.rail:
            if isinstance(item, Heading):
                rail.append({"kind": "heading", "level": item.level, "text": item.text, "anchor": item.anchor})
            else:
                rail.append({"kind": "entry", "date": item.date, "text": item.text, "anchor": item.anchor,
                             "heading": item.heading})
        return {"html": self.html, "title": self.title, "rail": rail, "failed": self.failed, "trimmed": self.trimmed}


def render(text: object, resolve_link: Resolver) -> Page:
    """Render a Markdown text to safe HTML and its rail; never raises."""
    clean = _clean(text)
    try:
        return _Renderer(resolve_link).page(clean)
    except Exception:
        return failed(clean)


def failed(text: str) -> Page:
    """The text as escaped plain text in a `pre`, flagged as failed."""
    return Page(_tag("pre", {"class": "d-failed"}, _esc(text)), "", (), True)


def anchor_for(fragment: str) -> str:
    """The element id the reader gives a heading or a fragment with this text, in `[a-z0-9-]` after the prefix.

    Accents are dropped (`Ünï` is `uni`); any other letter or digit outside ASCII is written as `u` and its
    code point in hex (`日` is `u65e5`), so each such heading keeps an id of its own that a fragment can name.
    """
    text = fragment if fragment.isascii() else unicodedata.normalize("NFKD", fragment[:4 * MAX_SLUG])
    pieces, size = [], 0
    for char in text.lower():
        if char in _SLUG_KEEP:
            piece = char
        elif char in " _-":
            piece = "-"
        elif char.isascii() or unicodedata.category(char)[0] not in "LN":
            continue
        else:
            piece = "u%x" % ord(char)
        size += len(piece)
        if size > MAX_SLUG:
            break
        pieces.append(piece)
    return ID_PREFIX + ("".join(pieces) or "section")


# ---------------------------------------------------------------- small helpers

def _clean(text: object) -> str:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    if not isinstance(text, str):
        return ""
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.translate(_CLEAN)


def _esc(text: str) -> str:
    return html.escape(text.translate(_BIDI), quote=True)


def _tag(name: str, attrs: Optional[dict] = None, inner: Optional[str] = None) -> str:
    """One element, refused unless its tag, attributes, classes and addresses are on the lists above."""
    allowed = ALLOWED[name]
    parts = [name]
    for key, value in (attrs or {}).items():
        if key not in allowed:
            raise ValueError("attribute not allowed")
        if value is True:
            parts.append(key)
            continue
        value = str(value)
        if key == "class" and value not in CLASSES:
            raise ValueError("class not allowed")
        if key == "href" and (not _HREF_OK.match(value) or _invisible(value)):
            raise ValueError("address not allowed")
        if key == "src" and (not value.startswith(PICTURE_PREFIX) or _invisible(value)):
            raise ValueError("picture address not allowed")
        parts.append('%s="%s"' % (key, _esc(value)))
    opened = "<%s>" % " ".join(parts)
    if name in VOID:
        return opened
    return opened + (inner or "") + "</%s>" % name


def _text_of(fragment: str) -> str:
    return html.unescape(_TAGS.sub("", fragment))


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_RAIL_TEXT else text[:MAX_RAIL_TEXT - 1].rstrip() + "\u2026"


def _unescape(text: str) -> str:
    return _UNESCAPE.sub(r"\1", text)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _dedent(line: str, columns: int) -> str:
    """The line without its first `columns` columns of indentation; a tab is split only where it must be."""
    column, index = 0, 0
    while index < len(line) and column < columns:
        if line[index] == " ":
            column += 1
        elif line[index] == "\t":
            width = 4 - column % 4
            if column + width > columns:
                return " " * (column + width - columns) + line[index + 1:]
            column += width
        else:
            break
        index += 1
    return line[index:]


def _expand_lead(line: str) -> str:
    if "\t" not in line:
        return line
    lead = _LEAD.match(line)
    if lead and "\t" in lead.group():
        return lead.group().expandtabs(4) + line[lead.end():]
    return line


def _invisible(text: str) -> bool:
    """Whether a text holds a control, format, separator or other character that cannot be seen."""
    if _CONTROL.search(text):
        return True
    return not text.isascii() and any(
        char > "\x7f" and unicodedata.category(char)[0] in "CZ" for char in text)


def _host(address: str) -> str:
    """The host an address or address-shaped text names, lower case, without a port or a leading `www.`."""
    rest = address.split("://", 1)[1] if "://" in address else address
    host = _HOST_END.split(rest, 1)[0].rpartition("@")[2]
    host = host.partition("]")[0] if host.startswith("[") else host.partition(":")[0]
    host = host.lower().rstrip(".,;:!?)'\"")
    return host[4:] if host.startswith("www.") else host


def _names_other_host(text: str, address: str) -> bool:
    """Whether a link's text holds a web address that names a host other than the link's own."""
    host = _host(address)
    return any(_WEB_TEXT.match(word) and _host(word) != host for word in text.split())


def _title_for(title: Optional[str]) -> Optional[str]:
    """A title for a link or picture that is not an outside link, or None when it names a host or holds an `@`."""
    if not title:
        return None
    for word in _BRACKETED_DOT.sub(".", unicodedata.normalize("NFKC", title).casefold()).split():
        if "@" in word or _HOST_WORD.search(word):
            return None
    return title


def _classify(dest: str) -> Tuple[str, str]:
    """What a link's target is: an outside web address, a mail address, a relative path, or refused."""
    target = dest.strip()
    if not target or _invisible(target):
        return _REFUSED, ""
    low = target.lower()
    if low.startswith(("//", "/\\", "\\")):
        return _REFUSED, ""
    scheme = _SCHEME.match(low)
    if scheme:
        name = scheme.group()[:-1]
        rest = target[len(name):]
        if _BAD_URL.search(target):
            return _REFUSED, ""
        if name in ("http", "https") and rest.startswith("://") and len(rest) > 3 and rest[3] not in "/?#":
            return _OUTSIDE, name + rest
        mailbox = rest[1:].split("?", 1)[0]
        if name == "mailto" and "@" in mailbox and ":" not in mailbox:
            return _MAIL, name + rest
        return _REFUSED, ""
    if target.startswith("/"):
        return _REFUSED, ""
    head = re.split(r"[/?#]", target, maxsplit=1)[0]
    if ":" in head:
        return _REFUSED, ""
    return _RELATIVE, target


def _checked(address: object, prefix: str) -> Optional[str]:
    """An address from the caller when it has the right prefix, a bounded length and nothing hidden; else None."""
    if isinstance(address, str) and address.startswith(prefix) and len(address) <= MAX_ADDRESS \
            and not _BAD_URL.search(address) and not _invisible(address):
        return address
    return None


def _percent_decoded(text: str) -> str:
    if "%" not in text:
        return text
    raw = _PERCENT.sub(lambda found: bytes([int(found.group(1), 16)]), text.encode("utf-8"))
    return raw.decode("utf-8", "replace")


def _with_anchor(target: str) -> str:
    path, mark, fragment = target.partition("#")
    return path + "#" + anchor_for(_percent_decoded(fragment)) if mark else path


def _is_picture(target: str) -> bool:
    return re.split(r"[?#]", target, maxsplit=1)[0].lower().endswith(PICTURE_TYPES)


def _kind_of(char: str) -> str:
    if not char or char.isspace():
        return "space"
    if char in _ESCAPABLE or unicodedata.category(char)[0] in "PS":
        return "punct"
    return "other"


# ---------------------------------------------------------------- blocks

def _list_marker(line: str):
    """A list item's start: (the list's key, its start number, the content's indent, the first line's content)."""
    found = _BULLET.match(line)
    if found:
        key, start = ("ul", found.group(1)), None
    else:
        found = _ORDERED.match(line)
        if not found:
            return None
        key, start = ("ol", found.group(2)), int(found.group(1))
    end = found.end()
    rest = line[end:]
    spaces = len(rest) - len(rest.lstrip(" "))
    if not rest.strip():
        return key, start, end + 1, ""
    if spaces > 4:
        return key, start, end + 1, rest[1:]
    return key, start, end + spaces, rest[spaces:]


def _is_rule(line: str) -> bool:
    text = line.strip()
    if len(text) < 3 or text[0] not in "-*_" or _indent(line) > 3:
        return False
    compact = text.replace(" ", "").replace("\t", "")
    return len(compact) >= 3 and compact == text[0] * len(compact)


def _fence(line: str):
    found = _FENCE.match(line)
    if not found or (found.group(1)[0] == "`" and "`" in found.group(2)):
        return None
    return found


def _starts_block(line: str, depth: int) -> bool:
    """Whether a line ends a paragraph: a fence, a rule, a heading, and below the depth limit a quote or a list item."""
    head = line.lstrip(" ")[:1]
    if not head or head not in _STARTS:
        return False
    if _fence(line) or _is_rule(line) or _ATX.match(line):
        return True
    if depth >= MAX_DEPTH:
        return False
    if _QUOTE.match(line):
        return True
    marker = _list_marker(line)
    return bool(marker) and bool(marker[3].strip()) and marker[1] in (None, 1)


def _delim_row(line: str) -> Optional[List[str]]:
    text = line.strip()
    if "|" not in text:
        return None
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    aligns = []
    for part in text.split("|"):
        part = part.strip()
        if not _DELIM_CELL.fullmatch(part):
            return None
        left, right = part.startswith(":"), part.endswith(":")
        aligns.append("d-center" if left and right else "d-right" if right else "d-left" if left else "")
    return aligns


def _cells(line: str) -> List[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [cell.strip().replace("\\|", "|") for cell in _CELL_SPLIT.split(text)]


def _table_at(lines: List[str], index: int) -> Optional[List[str]]:
    """The column alignments when a table starts at this line: a row of cells, then a matching delimiter row."""
    if "|" not in lines[index] or index + 1 >= len(lines):
        return None
    aligns = _delim_row(lines[index + 1])
    if aligns is None or len(_cells(lines[index])) != len(aligns):
        return None
    return aligns


class _Visits:
    """How many more lines the block reader may visit, across all nesting levels, before the file is shown as text."""

    def __init__(self, lines: int) -> None:
        self.left = max(MIN_VISITS, MAX_VISITS * lines)
        self.trimmed = False

    def take(self, count: int) -> None:
        self.left -= count
        if self.left < 0:
            raise _TooLarge()


def _blocks(lines: List[str], depth: int, visits: _Visits) -> Tuple[list, bool]:
    """The blocks of a run of lines, and whether a blank line stood between two of them.

    Structure is read from each line with its leading tabs expanded; fenced code and list bodies keep their tabs.
    """
    visits.take(len(lines))
    blocks: list = []
    blank_between = False
    seen_blank = False
    i, n = 0, len(lines)
    while i < n:
        line = _expand_lead(lines[i])
        if not line.strip():
            seen_blank = bool(blocks)
            i += 1
            continue
        if seen_blank:
            blank_between = True
        seen_blank = False

        fence = _fence(line)
        if fence:
            mark, indent = fence.group(1), _indent(line)
            body, j = [], i + 1
            while j < n:
                close = _FENCE.match(_expand_lead(lines[j]))
                if close and close.group(1)[0] == mark[0] and len(close.group(1)) >= len(mark) \
                        and not close.group(2).strip():
                    break
                body.append(_dedent(lines[j], indent))
                j += 1
            blocks.append(("code", "\n".join(body)))
            i = j + 1
            continue

        if _is_rule(line):
            blocks.append(("rule",))
            i += 1
            continue

        heading = _ATX.match(line)
        if heading:
            content = line[heading.end():].strip()
            bare = content.rstrip("#")
            if not bare or bare[-1] in " \t":
                content = bare.rstrip()
            blocks.append(("heading", len(heading.group(1)), content))
            i += 1
            continue

        if depth >= MAX_DEPTH and (_QUOTE.match(line) or _list_marker(line)):
            visits.trimmed = True

        if depth < MAX_DEPTH and _QUOTE.match(line):
            body, j, last_blank = [], i, True
            while j < n:
                view = _expand_lead(lines[j])
                quoted = _QUOTE.match(view)
                if quoted:
                    body.append(view[quoted.end():])
                    last_blank = not body[-1].strip()
                elif not last_blank and view.strip() and not _starts_block(view, depth):
                    body.append(lines[j])
                else:
                    break
                j += 1
            blocks.append(("quote", _blocks(body, depth + 1, visits)[0]))
            i = j
            continue

        marker = _list_marker(line) if depth < MAX_DEPTH else None
        if marker:
            key, start = marker[0], marker[1]
            items, loose, j, trail = [], False, i, 0
            while j < n:
                marker = _list_marker(_expand_lead(lines[j]))
                if not marker or marker[0] != key:
                    break
                if items and trail:
                    loose = True
                indent, body, k = marker[2], [marker[3]], j + 1
                last_blank = not marker[3].strip()
                while k < n:
                    view = _expand_lead(lines[k])
                    text = view.lstrip(" ")
                    if not text.strip():
                        body.append("")
                        last_blank = True
                    elif len(view) - len(text) >= indent:
                        body.append(_dedent(lines[k], indent))
                        last_blank = False
                    elif not last_blank and (text[0] not in _STARTS
                                             or not (_starts_block(view, depth) or _list_marker(view))):
                        body.append(text)
                    else:
                        break
                    k += 1
                trail = 0
                while len(body) > 1 and not body[-1].strip():
                    body.pop()
                    trail += 1
                state = None
                box = _TASKBOX.match(body[0])
                if box:
                    state = box.group(1) != " "
                    body[0] = body[0][box.end():].lstrip(" \t")
                children, inner_blank = _blocks(body, depth + 1, visits)
                loose = loose or inner_blank
                items.append((state, children))
                j = k
            blocks.append(("list", key[0] == "ol", start, not loose, items))
            seen_blank = trail > 0
            i = j
            continue

        aligns = _table_at(lines, i)
        if aligns is not None:
            head = _cells(line)
            rows, j = [], i + 2
            while j < n and lines[j].strip() and "|" in lines[j] and not _starts_block(_expand_lead(lines[j]), depth):
                rows.append(_cells(lines[j]))
                j += 1
            blocks.append(("table", aligns, head, rows))
            i = j
            continue

        body, j = [line.lstrip(" \t")], i + 1
        while j < n:
            view = _expand_lead(lines[j])
            text = view.lstrip(" \t")
            if not text.strip() or (text[0] in _STARTS and _starts_block(view, depth)) or \
                    ("|" in text and _table_at(lines, j) is not None):
                break
            body.append(text)
            j += 1
        body[-1] = body[-1].rstrip()
        blocks.append(("para", "\n".join(body)))
        i = j
    return blocks, blank_between


# ---------------------------------------------------------------- the page

class _Anchors:
    """Element ids, each given once."""

    def __init__(self) -> None:
        self.used: set = set()
        self.next: Dict[str, int] = {}

    def take(self, base: str) -> str:
        if base not in self.used:
            self.used.add(base)
            return base
        number = self.next.get(base, 1)
        while "%s-%d" % (base, number) in self.used:
            number += 1
        self.next[base] = number + 1
        name = "%s-%d" % (base, number)
        self.used.add(name)
        return name


class _Renderer:
    def __init__(self, resolve_link: Resolver) -> None:
        self.resolve_link = resolve_link
        self.anchors = _Anchors()
        self.rail: List[Union[Heading, Entry]] = []
        self.under = ""
        self.title = ""
        self.title_block = None
        self.units = 0
        self.steps = 0
        self.trimmed = False
        self.answers: Dict[Tuple[str, str], Optional[str]] = {}
        self.asked = 0
        self.code_asked = 0
        self.here: object = _UNASKED

    def resolve(self, kind: str, target: str, prefix: str, code: bool = False) -> Optional[str]:
        """The caller's address for a target, asked once per different target and for at most MAX_RESOLVES of them.

        Past that number a target is shown as plain text. A code span's name (`code`) counts against
        MAX_CODE_RESOLVES instead. A target inside this file (`#md-…`) is asked once, and the others take the form
        of that answer.
        """
        key = (kind, target)
        if key in self.answers:
            return self.answers[key]
        inside = kind == PATH and target.startswith("#")
        spent, budget = (self.code_asked, MAX_CODE_RESOLVES) if code else (self.asked, MAX_RESOLVES)
        if inside and self.here is not _UNASKED and self.here is not _EACH:
            got = self.here if not self.here else _checked(str(self.here) + target, prefix)
        elif spent >= budget and not (inside and self.here is _UNASKED):
            self.trimmed = True
            return PLAIN
        else:
            if code:
                self.code_asked += 1
            else:
                self.asked += 1
            got = self.ask(kind, target, prefix)
            if inside and self.here is _UNASKED:
                self.here = got if not got else got[:-len(target)] if got.endswith(target) else _EACH
        self.answers[key] = got
        return got

    def ask(self, kind: str, target: str, prefix: str) -> Optional[str]:
        """One question to the caller: an address with the right prefix, PLAIN, or None."""
        try:
            got = self.resolve_link(kind, target)
        except Exception:
            return None
        return PLAIN if got == PLAIN else _checked(got, prefix)

    def code_link(self, text: str) -> Optional[str]:
        """The address a code span's whole text names, or None: a code span that names nothing stays code."""
        text = text.strip()
        if not text or len(text) > MAX_CODE_REF or _invisible(text):
            return None
        if refs.is_task(text):
            return self.resolve(TASK, text, PAGE_PREFIX, code=True) or None
        if refs.is_ask(text):
            return self.resolve(ASK, text, PAGE_PREFIX, code=True) or None
        if _CODE_PATH.fullmatch(text):
            if any(part in ("", ".", "..") for part in text.partition("#")[0].split("/")):
                return None
            return self.resolve(PATH, _with_anchor(text), PAGE_PREFIX, code=True) or None
        address = self.resolve(IDEA, text, PAGE_PREFIX, code=True) if refs.is_slug(text) else None
        if not address and refs.is_session(text):
            address = self.resolve(SESSION, text, SESSION_PREFIX, code=True)
            if address and not _SESSION_HREF.match(address):
                return None
        return address or None

    def page(self, text: str) -> Page:
        lines = _SPLIT.split(text)
        # Runs of spaces are cut to two before the front matter is read: shown text is the same, and the reader's
        # line pattern stays linear.
        head = [_SPACE_RUN.sub(lambda run: run.group()[:2], line) for line in lines[:frontmatter.MAX_FRONT_LINES + 1]]
        front = frontmatter.parse("\n".join(head))
        visits = _Visits(len(lines))
        blocks, _ = _blocks(lines[front.end:] if front.found else lines, 0, visits)
        if blocks and blocks[0][0] == "heading" and blocks[0][1] == 1:
            self.title_block = blocks[0]
        parts = []
        if front.found and front.values:
            parts.append(self.front(front))
        parts.extend(self.block(block) for block in blocks)
        html_text = "\n".join(part for part in parts if part)
        return Page(html_text, self.title, tuple(self.rail), False, self.trimmed or visits.trimmed)

    @property
    def spent(self) -> bool:
        """Whether the file's parts are past the budget: the rest is shown as plain text, without ids."""
        return self.units >= MAX_UNITS

    def inline(self, src: str) -> str:
        """One part's inline text, counted against the file's parts."""
        if self.spent:
            self.trimmed = True
            return _esc(src)
        self.units += 1
        return self.format(src)

    def format(self, src: str) -> str:
        if not _HINT.search(src):
            return _esc(src)
        if self.steps > MAX_PAGE_TOKENS:
            self.trimmed = True
            return _esc(src)
        try:
            return _Inline(self, src).run()
        except _Busy:
            self.trimmed = True
            return _esc(src)

    def front(self, front: frontmatter.FrontMatter) -> str:
        rows = []
        for key, value in front.values.items():
            text = ", ".join(value) if isinstance(value, list) else value
            if key in front.notes:
                text += "  # " + front.notes[key]
            rows.append(_tag("tr", {}, _tag("th", {"scope": "row"}, _esc(key)) + _tag("td", {}, self.inline(text))))
        body = "\n".join(rows)
        table = _tag("table", {"class": "d-front"}, "\n" + _tag("tbody", {}, "\n" + body + "\n") + "\n")
        return self.wrapper(table, FRONT_LABEL)

    def wrapper(self, table: str, label: str) -> str:
        attrs = {"class": "d-table", "tabindex": "0", "role": "region", "aria-label": label}
        return _tag("div", attrs, table)

    def entry(self, src: str) -> Optional[str]:
        """Register a paragraph that opens with a date, bold or plain, as a rail entry; its anchor, or None.

        The label is the text after the date (inside the bold when there is any, else after it), up to the next ` · `.
        """
        found = _DATED.match(src)
        if not found or self.spent:
            return None
        rest = src[found.end():found.end() + MAX_LABEL].replace("\n", " ")
        if found.group(1):
            inside, closed, after = rest.partition("**")
            rest = inside if inside.strip(_SEPARATORS) or not closed else after
        label = rest.lstrip(_SEPARATORS).split(" \u00b7 ", 1)[0]
        # The label is a short slice of its own paragraph, so its formatting is not charged to the file's budget.
        steps = self.steps
        text = _short(_text_of(self.format(label)).strip().rstrip(_SEPARATORS)) if label else ""
        self.steps = steps
        anchor = self.anchors.take(ID_PREFIX + found.group(2))
        self.rail.append(Entry(found.group(2), text, anchor, self.under))
        return anchor

    def block(self, block: tuple) -> str:
        kind = block[0]
        if kind == "heading":
            return self.heading(block)
        if kind == "para":
            anchor = self.entry(block[1])
            return _tag("p", {"id": anchor} if anchor else {}, self.inline(block[1]))
        if kind == "code":
            body = block[1] + "\n" if block[1] else ""
            return _tag("pre", {}, _tag("code", {}, _esc(body)))
        if kind == "rule":
            return _tag("hr")
        if kind == "quote":
            inner = "\n".join(self.block(child) for child in block[1])
            return _tag("blockquote", {}, "\n" + inner + "\n" if inner else "")
        if kind == "list":
            return self.list(block)
        if kind == "table":
            return self.table(block)
        raise ValueError("unknown block")

    def heading(self, block: tuple) -> str:
        level, src = block[1], block[2]
        if self.spent:
            return _tag("h%d" % level, {}, self.inline(src))
        inner = self.inline(src)
        text = _text_of(inner).strip()
        anchor = self.anchors.take(anchor_for(text))
        if block is self.title_block:
            self.title = text
        else:
            self.rail.append(Heading(level, text, anchor))
            self.under = anchor
        address = self.resolve(PATH, "#" + anchor, PAGE_PREFIX)
        if address:
            link = _tag("a", {"class": "d-self", "href": address, "aria-label": SELF_LABEL}, SELF_MARK)
            inner = (inner + " " if inner else "") + link
        return _tag("h%d" % level, {"id": anchor}, inner)

    def list(self, block: tuple) -> str:
        ordered, start, tight, items = block[1], block[2], block[3], block[4]
        rows = [self.item(state, children, tight) for state, children in items]
        attrs = {"start": str(start)} if ordered and 1 != start <= MAX_START else {}
        return _tag("ol" if ordered else "ul", attrs, "\n" + "\n".join(rows) + "\n")

    def item(self, state: Optional[bool], children: list, tight: bool) -> str:
        attrs: dict = {}
        if state is not None:
            attrs["class"] = "d-task"
        if children and children[0][0] == "para":
            anchor = self.entry(children[0][1])
            if anchor:
                attrs["id"] = anchor
        box = ""
        if state is not None:
            box = _tag("input", dict({"type": "checkbox", "disabled": True}, **({"checked": True} if state else {})))
        parts = []
        for index, child in enumerate(children):
            if child[0] == "para":
                inner = self.inline(child[1])
                if index == 0 and box:
                    inner, box = box + " " + inner, ""
                parts.append(inner if tight else _tag("p", {}, inner))
            else:
                parts.append(self.block(child))
        if box:
            parts.insert(0, box)
        if tight:
            return _tag("li", attrs, "\n".join(parts))
        return _tag("li", attrs, "\n" + "\n".join(parts) + "\n" if parts else "")

    def table(self, block: tuple) -> str:
        aligns, head, rows = block[1], block[2], block[3]

        def row(cells: List[str], cell_tag: str) -> str:
            cells = (cells + [""] * len(aligns))[:len(aligns)]
            return _tag("tr", {}, "".join(
                _tag(cell_tag, {"class": align} if align else {}, self.inline(cell))
                for cell, align in zip(cells, aligns)))

        parts = ["", _tag("thead", {}, "\n" + row(head, "th") + "\n")]
        if rows:
            parts.append(_tag("tbody", {}, "\n" + "\n".join(row(cells, "td") for cells in rows) + "\n"))
        return self.wrapper(_tag("table", {}, "\n".join(parts) + "\n"), TABLE_LABEL)


# ---------------------------------------------------------------- inline text

@dataclass
class _Done:
    html: str
    plain: str
    alt: Optional[str] = None


@dataclass
class _Delim:
    char: str
    count: int
    opens: bool
    closes: bool
    open_tags: list
    close_tags: list


@dataclass
class _Bracket:
    image: bool
    at: int
    index: int
    serial: int

    @property
    def text(self) -> str:
        return "![" if self.image else "["


def _finish(pieces: list, plain: bool) -> str:
    """Pair the emphasis marks of a run of pieces and join it into HTML."""
    stacks: Dict[str, List[int]] = {"*": [], "_": []}
    for index, piece in enumerate(pieces):
        if not isinstance(piece, _Delim):
            continue
        stack = stacks[piece.char]
        if piece.closes:
            while piece.count and stack:
                opener = pieces[stack[-1]]
                use = 2 if opener.count >= 2 and piece.count >= 2 else 1
                opener.count -= use
                piece.count -= use
                opener.open_tags.append(use)
                piece.close_tags.append(use)
                other = stacks["_" if piece.char == "*" else "*"]
                while other and other[-1] > stack[-1]:
                    other.pop()
                if not opener.count:
                    stack.pop()
        if piece.count and piece.opens:
            stack.append(index)
    out = []
    for piece in pieces:
        if isinstance(piece, str):
            out.append(piece)
        elif isinstance(piece, _Done):
            out.append(piece.plain if plain else piece.html)
        elif isinstance(piece, _Bracket):
            out.append(_esc(piece.text))
        else:
            out.extend("</strong>" if use == 2 else "</em>" for use in piece.close_tags)
            out.append(piece.char * piece.count)
            out.extend("<strong>" if use == 2 else "<em>" for use in reversed(piece.open_tags))
    return "".join(out)


class _Inline:
    """One run of inline text: code spans, emphasis, links, pictures, references, escapes."""

    def __init__(self, page: _Renderer, src: str) -> None:
        self.page = page
        self.s = src
        self.n = len(src)
        self.pieces: list = []
        self.brackets: List[_Bracket] = []
        self.serial = 0
        self.cutoff = 0
        self.scanned = 0
        ticks: Dict[int, List[int]] = {}
        for run in _TICKS.finditer(src):
            ticks.setdefault(run.end() - run.start(), []).append(run.start())
        self.ticks = ticks

    def run(self) -> str:
        s, n = self.s, self.n
        atoms = self.atoms()
        pos, k, steps, special = 0, 0, 0, -1
        # Atoms are found in the raw text before any special is read, and the loop takes whichever starts first.
        # An atom swallows any special inside it (a `[[...]]` may hold a backtick or a bracket, which stay text), and
        # an atom that starts inside something a special consumed (a code span, a link's target) is skipped,
        # because it starts before `pos`.
        while pos < n:
            steps += 1
            if steps > MAX_TOKENS:
                self.page.steps += steps
                raise _Busy()
            while k < len(atoms) and atoms[k][0] < pos:
                k += 1
            if special < pos:
                found = _SPECIAL.search(s, pos)
                special = found.start() if found else n
            stop = special
            if k < len(atoms) and atoms[k][0] < stop:
                stop = atoms[k][0]
            if stop > pos:
                self.pieces.append(_esc(s[pos:stop]))
                pos = stop
            elif k < len(atoms) and atoms[k][0] == pos:
                pos = self.atom(atoms[k])
                k += 1
            else:
                pos = self.special(pos)
        self.page.steps += steps
        return _finish(self.pieces, False)

    def atoms(self) -> list:
        """References, web addresses and file paths in the text, as (start, end, kind, what), none overlapping."""
        found = []
        for ref in refs.find(self.s):
            found.append((ref.start, ref.end, "ref", ref))
            if len(found) > MAX_TOKENS:
                self.page.steps += MAX_TOKENS
                raise _Busy()
        for url in _URL.finditer(self.s):
            text = url.group()
            end, opens, closes = len(text), text.count("("), text.count(")")
            while text[end - 1] in ".,:;!?*_~)":
                if text[end - 1] == ")":
                    if opens >= closes:
                        break
                    closes -= 1
                end -= 1
            if text.find("://") + 3 < end <= MAX_DEST:
                found.append((url.start(), url.start() + end, "url", text[:end]))
        found.extend((path.start(), path.end(), "path", path.group()) for path in _PATH.finditer(self.s))
        found.sort(key=lambda atom: (atom[0], -atom[1]))
        kept, end = [], -1
        for atom in found:
            if atom[0] >= end:
                kept.append(atom)
                end = atom[1]
        return kept

    def atom(self, atom: tuple) -> int:
        start, end, kind, what = atom
        text = _esc(self.s[start:end])
        if kind == "ref":
            if what.kind == refs.MALFORMED:
                self.pieces.append(_Done(_tag("span", {"class": "d-broken"}, text), text))
                return end
            address = self.page.resolve(what.kind, what.target, PAGE_PREFIX)
            self.pieces.append(_Done(self.reference(address, text), text))
        elif kind == "url":
            sort, address = _classify(what)
            link = self.outside(address, text) if sort == _OUTSIDE else text
            self.pieces.append(_Done(link, text))
        else:
            address = self.page.resolve(PATH, _with_anchor(what), PAGE_PREFIX)
            link = _tag("a", {"class": "d-ref", "href": address}, text) if address else text
            self.pieces.append(_Done(link, text))
        return end

    @staticmethod
    def reference(address: Optional[str], text: str) -> str:
        if address:
            return _tag("a", {"class": "d-ref", "href": address}, text)
        if address == PLAIN:
            return text
        return _tag("span", {"class": "d-broken"}, text)

    @staticmethod
    def outside(address: str, inner: str) -> str:
        """An outside link; its tooltip is always its address, never a title from the file."""
        attrs = {"class": "d-out", "href": address, "target": "_blank", "rel": "noopener noreferrer",
                 "title": address}
        return _tag("a", attrs, inner)

    def special(self, pos: int) -> int:
        s, char = self.s, self.s[pos]
        if char == "\\":
            following = s[pos + 1] if pos + 1 < self.n else ""
            if following in _ESCAPABLE and following:
                self.pieces.append(_esc(following))
                return pos + 2
            if following == "\n":
                self.pieces.append(_tag("br") + "\n")
                return pos + 2
            self.pieces.append("\\")
            return pos + 1
        if char == "\n":
            if s[max(0, pos - 2):pos] == "  " and self.pieces and isinstance(self.pieces[-1], str):
                self.pieces[-1] = self.pieces[-1].rstrip(" ")
                self.pieces.append(_tag("br") + "\n")
            else:
                self.pieces.append("\n")
            return pos + 1
        if char == "`":
            return self.code(pos)
        if char in "*_":
            return self.delim(pos)
        if char == "!":
            if pos + 1 < self.n and s[pos + 1] == "[":
                self.open_bracket(pos, True)
                return pos + 2
            self.pieces.append("!")
            return pos + 1
        if char == "[":
            self.open_bracket(pos, False)
            return pos + 1
        if char == "]":
            return self.close_bracket(pos)
        return self.angle(pos)

    def code(self, pos: int) -> int:
        length = _TICKS.match(self.s, pos).end() - pos
        starts = self.ticks.get(length, [])
        index = bisect_left(starts, pos + length)
        if index >= len(starts):
            self.pieces.append("`" * length)
            return pos + length
        close = starts[index]
        body = self.s[pos + length:close].replace("\n", " ")
        if len(body) >= 2 and body[0] == " " and body[-1] == " " and body.strip():
            body = body[1:-1]
        code = _tag("code", {}, _esc(body))
        address = self.page.code_link(body)
        linked = _tag("a", {"class": "d-ref", "href": address}, code) if address else code
        # Inside a link's text the code span is the code alone, so that no link holds another.
        self.pieces.append(_Done(linked, code))
        return close + length

    def delim(self, pos: int) -> int:
        char = self.s[pos]
        end = (_STARS if char == "*" else _UNDERS).match(self.s, pos).end()
        if end - pos > 3:
            self.pieces.append(char * (end - pos))
            return end
        before = _kind_of(self.s[pos - 1] if pos else "")
        after = _kind_of(self.s[end] if end < self.n else "")
        left = after != "space" and (after != "punct" or before in ("space", "punct"))
        right = before != "space" and (before != "punct" or after in ("space", "punct"))
        if char == "*":
            opens, closes = left, right
        else:
            opens = left and (not right or before == "punct")
            closes = right and (not left or after == "punct")
        self.pieces.append(_Delim(char, end - pos, opens, closes, [], []))
        return end

    def open_bracket(self, pos: int, image: bool) -> None:
        # A closing works on everything since its opening, so the openings held at once are capped.
        if len(self.brackets) >= MAX_OPEN:
            self.brackets.pop(0)
            self.page.trimmed = True
        bracket = _Bracket(image, pos, len(self.pieces), self.serial)
        self.serial += 1
        self.brackets.append(bracket)
        self.pieces.append(bracket)

    def close_bracket(self, pos: int) -> int:
        if not self.brackets:
            self.pieces.append("]")
            return pos + 1
        bracket = self.brackets.pop()
        active = bracket.image or bracket.serial >= self.cutoff
        tail = self.tail(pos + 1) if active else None
        if tail is None:
            close = self.unmade(pos + 1) if active else -1
            if close < 0:
                self.pieces.append("]")
                return pos + 1
            del self.pieces[bracket.index:]
            source = _esc(self.s[bracket.at:close])
            self.pieces.append(_Done(source, source))
            return close
        dest, title, end = tail
        inner = self.pieces[bracket.index + 1:]
        del self.pieces[bracket.index:]
        source = _esc(self.s[bracket.at:end])
        if bracket.image:
            label = _unescape(self.s[bracket.at + 2:pos]).replace("\n", " ")
            self.pieces.append(self.picture(dest, title, label, source))
        else:
            if _classify(dest)[0] != _RELATIVE:
                inner = [_Done(piece.alt, piece.alt) if isinstance(piece, _Done) and piece.alt is not None else piece
                         for piece in inner]
            self.pieces.append(self.link(dest, title, _finish(inner, True), source))
            self.cutoff = self.serial
        return end

    def unmade(self, pos: int) -> int:
        """Where a `(...)` after a link's text ends when it is not a valid target, so it shows as text; else -1."""
        if pos >= self.n or self.s[pos] != "(" or self.scanned > MAX_LINK_SCAN:
            return -1
        close = self.s.find(")", pos, pos + MAX_DEST)
        self.scanned += (close if close >= 0 else min(self.n, pos + MAX_DEST)) - pos
        return close + 1 if close >= 0 else -1

    def tail(self, pos: int) -> Optional[Tuple[str, Optional[str], int]]:
        """A link's `(target "title")` starting at pos: the target, the title and the end, or None."""
        s, n = self.s, self.n
        if pos >= n or s[pos] != "(":
            return None
        if self.scanned > MAX_LINK_SCAN:
            self.page.trimmed = True
            return None
        at = _WS.match(s, pos + 1).end()
        if at < n and s[at] == "<":
            found = _ANGLE_DEST.match(s, at)
            if not found:
                return None
            dest, at = found.group()[1:-1], found.end()
        else:
            found = _DEST.match(s, at)
            dest, at = found.group(), found.end()
        self.scanned += at - pos
        if len(dest) > MAX_DEST:
            return None
        spaced = _WS.match(s, at).end()
        title = None
        if spaced > at and spaced < n and s[spaced] in "\"'(":
            found = _TITLE.match(s, spaced)
            if not found:
                return None
            self.scanned += found.end() - spaced
            title = next(group for group in found.groups() if group is not None)
            spaced = _WS.match(s, found.end()).end()
        if spaced < n and s[spaced] == ")":
            return _unescape(dest), (_unescape(title) if title else None), spaced + 1
        return None

    def named(self, address: str, inner: str) -> _Done:
        """An outside link; or, when its text holds an address of another host, its text and its address as text."""
        if _names_other_host(_text_of(inner), address):
            shown = "%s (%s)" % (inner, _esc(address))
            return _Done(shown, shown)
        return _Done(self.outside(address, inner), inner)

    def link(self, dest: str, title: Optional[str], inner: str, source: str) -> _Done:
        sort, address = _classify(dest)
        if sort == _OUTSIDE:
            return self.named(address, inner)
        title = _title_for(title)
        if sort == _MAIL:
            attrs = {"href": address}
            if title:
                attrs["title"] = title
            return _Done(_tag("a", attrs, inner), inner)
        if sort == _RELATIVE:
            address = self.page.resolve(PATH, _with_anchor(address), PAGE_PREFIX)
            if address:
                attrs = {"class": "d-ref", "href": address}
                if title:
                    attrs["title"] = title
                return _Done(_tag("a", attrs, inner), inner)
            if address == PLAIN:
                return _Done(inner, inner)
            return _Done(_tag("span", {"class": "d-broken"}, inner), inner)
        return _Done(source, source)

    def picture(self, dest: str, title: Optional[str], label: str, source: str) -> _Done:
        sort, address = _classify(dest)
        if sort == _OUTSIDE:
            return self.named(address, _esc(label or address))
        if sort == _RELATIVE and _is_picture(address):
            path = re.split(r"#", address, maxsplit=1)[0]
            found = self.page.resolve(PICTURE, path, PICTURE_PREFIX)
            if found:
                attrs = {"src": found, "alt": label}
                title = _title_for(title)
                if title:
                    attrs["title"] = title
                attrs["loading"] = "lazy"
                image = _tag("img", attrs)
                return _Done(image, image, _esc(label or path))
            shown = _esc(label or path)
            if found == PLAIN:
                return _Done(shown, shown)
            return _Done(_tag("span", {"class": "d-broken"}, shown), shown)
        return _Done(source, source)

    def angle(self, pos: int) -> int:
        found = _AUTOLINK.match(self.s, pos)
        if found:
            sort, address = _classify(found.group(1))
            text = _esc(found.group(1))
            if sort == _OUTSIDE:
                self.pieces.append(_Done(self.outside(address, text), text))
                return found.end()
            if sort == _MAIL:
                self.pieces.append(_Done(_tag("a", {"href": address}, text), text))
                return found.end()
        self.pieces.append("&lt;")
        return pos + 1
