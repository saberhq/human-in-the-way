"""A project's Markdown files: found in a configured folder, read with a 1 MB cap and never through a link that
leaves the project, outlined into title, lede and sections, and written new without ever replacing a file.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Pattern, Sequence, Tuple

from . import frontmatter, paths

MAX_BYTES = 1048576

# What the reader says about a file or a folder. Fixed words: they are shown to people and to sessions.
NOT_UTF8 = "the file is not valid UTF-8; the bytes that are not were replaced"
TOO_LARGE = "the file is larger than 1 MB and was not read"
UNREADABLE = "the file could not be read"
OUTSIDE = "the file is a link that leaves the project, or not a plain file, and was not read"
STRAY_NAME = "this file's name does not fit the folder's pattern, so it was not read"

NO_FOLDER = "no folder: the setting is unset or failed its check"
MISSING_FOLDER = "the folder does not exist"
UNREADABLE_FOLDER = "the folder could not be read"

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
_ASIDE = ("readme", "template", "index", "changelog")


@dataclass(frozen=True)
class Finding:
    """One thing a check found in one file: its path from the project's root, a fixed message, a line or 0."""

    path: str
    message: str
    line: int = 0

    def text(self) -> str:
        where = "%s:%d" % (self.path, self.line) if self.line else self.path
        return "%s · %s" % (where, self.message)


@dataclass
class Report:
    """What a check found: problems break a rule, notes are worth a look, `ok` says what was measured."""

    problems: List[Finding] = field(default_factory=list)
    notes: List[Finding] = field(default_factory=list)
    ok: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.problems

    def extend(self, other: "Report") -> None:
        self.problems.extend(other.problems)
        self.notes.extend(other.notes)
        self.ok.extend(other.ok)
        self.skipped.extend(other.skipped)

    def lines(self) -> List[str]:
        """The report as plain lines: problems, then notes, then skipped, then ok."""
        out = ["problem · " + found.text() for found in self.problems]
        out += ["note · " + found.text() for found in self.notes]
        out += ["skipped · " + text for text in self.skipped]
        out += ["ok · " + text for text in self.ok]
        return out


@dataclass(frozen=True)
class Line:
    """One line of a file's body, with its number in the file and whether it sits in fenced code."""

    no: int
    text: str
    fenced: bool = False


@dataclass
class Section:
    """A `## ` heading and the lines under it, up to the next heading of level one or two."""

    name: str
    line: int
    lines: List[Line] = field(default_factory=list)

    def prose(self) -> List[Line]:
        return [line for line in self.lines if not line.fenced]

    def empty(self) -> bool:
        return not any(line.text.strip() for line in self.lines)


@dataclass
class Document:
    """One file as read: its front matter, its body's lines, and what went wrong reading it."""

    path: str
    read: bool = False
    text: str = ""
    front: frontmatter.FrontMatter = field(default_factory=frontmatter.FrontMatter)
    body: List[Line] = field(default_factory=list)
    problems: List[Finding] = field(default_factory=list)

    def body_text(self) -> str:
        return "\n".join(line.text for line in self.body)

    def body_offset(self) -> int:
        """The file's line number just before the body's first line."""
        return self.body[0].no - 1 if self.body else 0


@dataclass
class Shape:
    """A body's outline: the leading `# ` heading, the lede under it, and the `## ` sections."""

    title: str = ""
    title_line: int = 0
    lede: List[Line] = field(default_factory=list)
    sections: List[Section] = field(default_factory=list)

    def names(self) -> List[str]:
        return [section.name for section in self.sections]

    def section(self, name: str) -> Optional[Section]:
        want = _norm(name)
        for section in self.sections:
            if _norm(section.name) == want:
                return section
        return None


@dataclass
class Folder:
    """One of the project's folders: the files whose names fit its pattern, and the ones that do not."""

    key: str
    rel: str = ""
    path: Optional[Path] = None
    reason: str = ""
    files: List[Tuple["re.Match[str]", str]] = field(default_factory=list)
    strays: List[str] = field(default_factory=list)
    confine: Optional[Tuple[Path, ...]] = None


@dataclass
class Listing:
    """A folder's items, or the reason nothing was read (`reason`, one of the fixed folder words)."""

    folder: str = ""
    items: list = field(default_factory=list)
    reason: str = ""
    strays: List[str] = field(default_factory=list)


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def decode(raw: bytes) -> Tuple[str, bool]:
    """Bytes as text: UTF-8 whatever the locale, a byte-order mark dropped, line ends made `\\n`. Returns (text, was valid)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        text, valid = raw.decode("utf-8"), True
    except UnicodeDecodeError:
        text, valid = raw.decode("utf-8", errors="replace"), False
    return text.replace("\r\n", "\n").replace("\r", "\n"), valid


def is_date(text: object) -> bool:
    """True for a real calendar date written `YYYY-MM-DD`."""
    if not isinstance(text, str) or not _DATE.match(text):
        return False
    from datetime import date
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def body_lines(lines: Sequence[str], first_no: int) -> List[Line]:
    """Lines numbered from `first_no`, each marked when it sits in fenced code (its fence lines included)."""
    out: List[Line] = []
    fence: Optional[str] = None
    for offset, text in enumerate(lines):
        number = first_no + offset
        opened = _FENCE.match(text)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence) \
                    and not text[opened.end():].strip():
                fence = None
            out.append(Line(number, text, True))
            continue
        if opened:
            fence = opened.group(1)
            out.append(Line(number, text, True))
            continue
        out.append(Line(number, text, False))
    return out


def from_text(rel: str, text: str) -> Document:
    """A document from text already decoded: its front matter and its numbered body."""
    doc = Document(path=rel, read=True, text=text)
    doc.front = frontmatter.parse(text)
    doc.problems.extend(Finding(rel, message, number) for number, message in doc.front.problems)
    lines = text.split("\n")
    if text.endswith("\n"):
        lines = lines[:-1]
    start = doc.front.end if doc.front.found else 0
    doc.body = body_lines(lines[start:], start + 1)
    return doc


def _real_file(root: Path, full: Path) -> Optional[Path]:
    """The real path of a file under the project, or None when it is a link that leaves it or not a plain file."""
    try:
        rel = os.path.relpath(str(full), str(root))
    except ValueError:
        return None
    real = paths.inside(root, Path(rel).as_posix())
    if real is None or not os.path.isfile(real):
        return None
    return real


def _confined(base: Path, real: Path, confine: Optional[Tuple[Path, ...]]) -> bool:
    """True when no confinement is asked, or the real path sits in one of the folders and holds no dot part."""
    if confine is None:
        return True
    shown = real.relative_to(base).parts
    return any(folder in real.parents for folder in confine) and not any(p.startswith(".") for p in shown)


def load(root: os.PathLike, full: os.PathLike, rel: str, confine: Optional[Tuple[Path, ...]] = None) -> Document:
    """One file under the project as a document; `rel` is the path it is reported by. The path is resolved once,
    checked (inside the project, and inside `confine` when given), and that very path is what is opened."""
    base = Path(root).resolve()
    real = _real_file(base, Path(full))
    if real is None or not _confined(base, real, confine):
        return Document(path=rel, problems=[Finding(rel, OUTSIDE)])
    return load_checked(base, real, rel)


def load_checked(root: os.PathLike, real: Path, rel: str) -> Document:
    """A file whose real path the caller has resolved and checked, opened part by part along that path, so that a
    part turned into a link since is refused rather than followed. Nothing is resolved again."""
    base = Path(root).resolve()
    try:
        real.relative_to(base)
    except ValueError:
        return Document(path=rel, problems=[Finding(rel, OUTSIDE)])
    try:
        fd = paths.open_checked(base, real.relative_to(base).as_posix(), MAX_BYTES)
    except paths.Refused as why:
        found = {paths.TOO_LARGE: TOO_LARGE, paths.LINK: OUTSIDE, paths.NOT_A_FILE: OUTSIDE}.get(why.reason, UNREADABLE)
        return Document(path=rel, problems=[Finding(rel, found)])
    try:
        raw = paths.read_fd(fd, MAX_BYTES)
    except OSError:
        return Document(path=rel, problems=[Finding(rel, UNREADABLE)])
    finally:
        os.close(fd)
    if len(raw) > MAX_BYTES:
        return Document(path=rel, problems=[Finding(rel, TOO_LARGE)])
    text, valid = decode(raw)
    doc = from_text(rel, text)
    if not valid:
        doc.problems.insert(0, Finding(rel, NOT_UTF8))
    return doc


def heading(line: Line) -> Optional[Tuple[int, str]]:
    """A heading's level and text, or None when the line is not a heading or sits in fenced code."""
    if line.fenced:
        return None
    text = line.text
    indent = len(text) - len(text.lstrip(" "))
    if indent > 3:
        return None
    rest = text[indent:]
    level = len(rest) - len(rest.lstrip("#"))
    if not 1 <= level <= 6:
        return None
    rest = rest[level:]
    if rest and rest[0] not in " \t":
        return None
    rest = rest.strip(" \t")
    bare = rest.rstrip("#")
    if bare != rest and bare.endswith((" ", "\t")):
        rest = bare
    return level, rest.strip()


def shape(body: Sequence[Line]) -> Shape:
    """The leading `# ` heading, the lede (the non-blank lines before the first `## `), and the sections."""
    out = Shape()
    current: Optional[Section] = None
    for line in body:
        found = heading(line)
        if found and found[0] <= 2:
            level, text = found
            if level == 1 and current is None and not out.title_line and not out.lede:
                out.title, out.title_line = text, line.no
                continue
            if level == 2:
                current = Section(text, line.no)
                out.sections.append(current)
                continue
            if current is not None:
                current = None
                continue
        if current is not None:
            current.lines.append(line)
        elif line.text.strip() and not found and not out.sections:
            out.lede.append(line)
    return out


def first_paragraph(section: Optional[Section]) -> Optional[str]:
    """The first paragraph of prose in a section, its lines joined by spaces; None when it has none."""
    if section is None:
        return None
    gathered: List[str] = []
    for line in section.lines:
        if line.fenced or heading(line):
            if gathered:
                break
            continue
        if not line.text.strip():
            if gathered:
                break
            continue
        gathered.append(line.text.strip())
    return " ".join(gathered) if gathered else None


def is_aside(name: str) -> bool:
    """True for a folder's README, index or template, which is never one of the folder's items."""
    stem = name.rsplit(".", 1)[0].lstrip("_").casefold()
    return stem in _ASIDE or "template" in stem


def folder(root: os.PathLike, cfg: object, key: str, pattern: Pattern[str]) -> Folder:
    """The Markdown files of one configured folder whose names fit `pattern`, sorted by name.

    `cfg` is a loaded `config.Config`. Hidden files, a README and a template are skipped silently;
    any other `.md` file is listed as a stray.
    """
    out = Folder(key)
    rel = cfg.dirs.get(key)
    path = cfg.folder(root, key)
    if path is None or not rel:
        out.reason = NO_FOLDER
        return out
    out.rel, out.path = rel.rstrip("/"), path
    out.confine = getattr(cfg, "confine", None)
    if not os.path.isdir(path):
        out.reason = MISSING_FOLDER
        return out
    try:
        names = sorted(os.listdir(str(path)))
    except OSError:
        out.reason = UNREADABLE_FOLDER
        return out
    for name in names:
        if name.startswith(".") or not name.endswith(".md") or is_aside(name):
            continue
        match = pattern.match(name)
        if match:
            out.files.append((match, name))
        else:
            out.strays.append("%s/%s" % (out.rel, name))
    return out


def load_in(root: os.PathLike, place: Folder, name: str) -> Document:
    """One file of a folder found by `folder`."""
    return load(root, place.path / name, "%s/%s" % (place.rel, name), place.confine)


def write_new(root: os.PathLike, place: Folder, name: str, text: str) -> bool:
    """Write a new file into a folder; False, and nothing written, when a file or link of that name exists."""
    if place.path is None or "/" in name or name.startswith("."):
        return False
    target = place.path / name
    try:
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                     | getattr(os, "O_CLOEXEC", 0), 0o644)
    except FileExistsError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError:
        try:
            os.unlink(str(target))
        except OSError:
            pass
        raise
    return True


def ensure_folder(root: os.PathLike, cfg: object, key: str) -> Tuple[Optional[Path], str]:
    """A configured folder, made when it does not exist yet; (None, reason) when it cannot be."""
    path = cfg.folder(root, key)
    if path is None:
        return None, NO_FOLDER
    if not os.path.exists(path):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None, UNREADABLE_FOLDER
        path = cfg.folder(root, key)
        if path is None:
            return None, NO_FOLDER
    if not os.path.isdir(path):
        return None, MISSING_FOLDER
    return path, ""
