"""Every file and block the kit added to a project: the manifest, the setup's writers, and removing a piece.

A manifest may have come with a clone, so removal deletes a file only while its bytes are one of the kit's templates.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Dict, FrozenSet, Iterator, List, Optional, Tuple

from . import clock, config, paths, service, store
from .brief import shown_path

VERSION = 1
KINDS = ("file", "block", "folder")
ADD_KINDS = ("file", "block")
MAX_BYTES = 1048576
MARKDOWN = (".md", ".markdown")
TEMPLATE_NAMES = ("README.md", "TEMPLATE.md")
FILL_WORDS = config.DIR_KEYS + ("private", "rules_file")
GUARD = ".git/hooks/pre-commit"
# What the dashboard remembers on this machine, and the browsers it keeps signed in: removing its piece deletes them.
MEMORY_NAMES = (paths.PREFS, paths.PREFS_NEW, paths.SIGNIN, paths.SIGNIN_NEW)
MEMORY = tuple(paths.LEDGER + "/" + name for name in MEMORY_NAMES)
# Paths of the kit's own adds that begin with a dot, printed as they are.
KIT_PATHS = (".gitignore", GUARD) + MEMORY
# Every released version of every template, by its path in the kit: the sha256 of its bytes.
RELEASED = "templates/released.json"
# The most fillings of an earlier template tried against one file; past it, only the file as it stands is tried.
UNFILL_MAX = 4096
SECTION_MAX = 8
_SECTION = re.compile(r"^\{\{([#/])([a-z_]+)\}\}$")
_MARKER_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"

# Why an entry, a path or a block was left alone. Fixed words.
BAD_ENTRY = "bad-entry"
OUTSIDE = "outside-the-project"
A_LINK = "a-link"
NOT_A_FILE = "not-a-plain-file"
NOT_YOURS = "not-yours"
MISSING = "missing"
NOT_TEMPLATE = "not-the-template"
NO_TEMPLATE = "no-template-here"
WORK = "persons-work"
KIT_PLACE = "git-or-records-folder"
TWO_NAMES = "more-than-one-name"
NOT_KIT_FOLDER = "not-a-kit-folder"
TOO_LARGE = "too-large"
UNREADABLE = "unreadable"
NOT_UTF8 = "not-utf-8"
MARKERS = "markers-not-once-in-order"
EXISTS = "exists"
NO_LEDGER = "no-records-folder"
BAD_PIECE = "bad-piece"
BAD_TEMPLATE = "bad-template"
NO_FOLDER = "folder-unset"
NOT_EMPTY = "not-empty"
NOT_A_FOLDER = "not-a-folder"
MADE_KEPT = "made-and-written-in"
BLOCK_LEFT = "a-block-left-in-it"
NOT_KIT_BLOCK = "not-a-block-of-this-piece"
BLOCK_CHANGED = "changed-since-setup"
NEWER = "newer"

# What the listing says of each recorded file and block. Fixed words: setup's text is written against them.
CURRENT = "current"
EARLIER = "earlier"
CHANGED = "changed"
STATES = (CURRENT, EARLIER, CHANGED, MISSING)

# Said when an entry the kit cannot remove sits where a travelling file of `.ledger/` is written anew.
IN_THE_WAY = "Nothing was written: .ledger/%s is in the way of the kit's write there; remove it, then run this again."
# Said when a file of `.ledger/` the kit would write anew was written by a newer kit.
NEWER_FILE = "Nothing was written: .ledger/%s was written by a newer version of the kit; update the kit here."


class InTheWay(Exception):
    """An entry at the name a one-step write uses, which the kit will not remove; `name` is that fixed name."""

    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


class Newer(Exception):
    """A file of `.ledger/` that a newer kit wrote, which this kit never writes over; `name` is its fixed name."""

    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


# What remove says when it cannot undo something whatever the piece.
NEVER_UNDONE = (
    "The plugin's own entry in Claude Code's settings stays until the person uninstalls the plugin.",
    "A transcript retention setting (cleanupPeriodDays) the person changed stays as it is.",
    "An auto-compact window (autoCompactWindow) the person set stays as it is.",
)


@dataclass(frozen=True)
class Entry:
    """One entry of the manifest that passed every check; `index` is its place in the file."""

    index: int
    path: str
    piece: str
    kind: str
    sha256: Optional[str]
    marker: Optional[str]
    added: str

    def as_dict(self) -> dict:
        return {"path": self.path, "piece": self.piece, "kind": self.kind, "sha256": self.sha256,
                "marker": self.marker, "added": self.added}


@dataclass
class Manifest:
    """The manifest as read: the entries that passed, and each ignored one by its index and a fixed reason."""

    found: bool = False
    entries: List[Entry] = field(default_factory=list)
    ignored: List[Tuple[int, str]] = field(default_factory=list)
    problem: Optional[str] = None


@dataclass(frozen=True)
class Add:
    """One thing a piece adds, with its project path filled in and checked; `source` is the template's real path."""

    kind: str
    path: str
    source: Path
    marker: Optional[str]


@dataclass
class Removal:
    """What removing a piece did, or would do with `dry_run`."""

    piece: str
    deleted: List[str] = field(default_factory=list)
    kept: List[str] = field(default_factory=list)
    unblocked: List[str] = field(default_factory=list)
    made_kept: List[str] = field(default_factory=list)
    folders: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    memory: List[str] = field(default_factory=list)
    left: List[Tuple[str, str]] = field(default_factory=list)
    ignored: List[Tuple[int, str]] = field(default_factory=list)
    turned_off: bool = False
    problem: Optional[str] = None
    rules_left: Optional[str] = None
    cannot_undo: List[str] = field(default_factory=list)
    # The dashboard's choices of this machine that were cleared (or would be), and what removing its service said.
    choices: List[str] = field(default_factory=list)
    service: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- markers and hashes

def is_marker(text: object) -> bool:
    return isinstance(text, str) and 0 < len(text) <= 40 and text[0].isalpha() and text[0].islower() \
        and all(c in _MARKER_CHARS for c in text)


def marker_lines(rel: str, marker: str) -> Tuple[str, str]:
    """A block's two marker lines: an HTML comment in a Markdown file, a `#` comment anywhere else."""
    if not is_marker(marker):
        raise ValueError("bad marker")
    if PurePosixPath(rel).suffix.lower() in MARKDOWN:
        return "<!-- ledger:%s:start -->" % marker, "<!-- ledger:%s:end -->" % marker
    return "# ledger:%s:start" % marker, "# ledger:%s:end" % marker


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


# ---------------------------------------------------------------- paths inside the project

def _real_root(root: os.PathLike) -> Path:
    return Path(root).resolve()


def place(root: os.PathLike, rel: object) -> Tuple[Optional[Path], Optional[str]]:
    """The full path of `rel` when it passes the checks and no part of it is a link; else None and a fixed word."""
    full = paths.inside(root, rel)
    if full is None:
        return None, OUTSIDE
    if full != _real_root(root) / PurePosixPath(str(rel)):
        return None, A_LINK
    return full, None


def _read_plain(full: Path) -> Tuple[Optional[bytes], Optional[str]]:
    """A plain file's bytes, opened without following a link; None and a fixed word otherwise."""
    try:
        info = os.lstat(full)
    except FileNotFoundError:
        return None, MISSING
    except OSError:
        return None, UNREADABLE
    if stat.S_ISLNK(info.st_mode):
        return None, A_LINK
    if not stat.S_ISREG(info.st_mode):
        return None, NOT_A_FILE
    if info.st_uid != os.getuid():
        return None, NOT_YOURS
    if info.st_nlink > 1:
        return None, TWO_NAMES
    if info.st_size > MAX_BYTES:
        return None, TOO_LARGE
    try:
        fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None, UNREADABLE
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, NOT_A_FILE
        chunks, left = [], MAX_BYTES + 1
        while left > 0:
            chunk = os.read(fd, min(left, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    return (None, TOO_LARGE) if len(data) > MAX_BYTES else (data, None)


def _replace(full: Path, data: bytes, mode: int) -> None:
    """Write a file's new bytes beside it, then move them over it in one step."""
    temp = full.with_name(".%s.new" % full.name)
    try:
        os.unlink(temp)
    except FileNotFoundError:
        pass
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), mode)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fchmod(fd, mode)
    finally:
        os.close(fd)
    os.replace(temp, full)


# ---------------------------------------------------------------- the manifest file

def _check_entry(root: os.PathLike, index: int, item: object) -> Tuple[Optional[Entry], Optional[str]]:
    keys = {"path", "piece", "kind", "sha256", "marker", "added"}
    if not isinstance(item, dict) or set(item) != keys or paths.surrogate(item):
        return None, BAD_ENTRY
    kind, marker, sha, added = item["kind"], item["marker"], item["sha256"], item["added"]
    if item["piece"] not in config.PIECES or kind not in KINDS:
        return None, BAD_ENTRY
    if not (sha is None or _is_sha(sha)) or not (marker is None or is_marker(marker)):
        return None, BAD_ENTRY
    if (kind == "block") != (marker is not None) or (kind == "folder" and sha is not None):
        return None, BAD_ENTRY
    if not isinstance(added, str) or len(added) < 10 or len(added) > 40:
        return None, BAD_ENTRY
    if paths.inside(root, item["path"]) is None:
        return None, OUTSIDE
    return Entry(index, item["path"], item["piece"], kind, sha, marker, added), None


def read(root: os.PathLike) -> Manifest:
    """`.ledger/manifest.json`, every entry checked; never raises."""
    found = Manifest()
    try:
        fd = paths.open_ledger(root)
    except paths.Refused as why:
        found.problem = NO_LEDGER if why.reason == paths.MISSING else why.reason
        return found
    try:
        raw = paths.read_in(fd, paths.MANIFEST, MAX_BYTES + 1)
    except paths.Refused as why:
        found.problem = why.reason
        return found
    finally:
        os.close(fd)
    if raw is None:
        return found
    found.found = True
    try:
        value = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_BYTES else None
    except (ValueError, RecursionError):
        value = None
    if _later(value):
        found.problem = NEWER
        return found
    if not isinstance(value, dict) or value.get("v") != VERSION or not isinstance(value.get("entries"), list):
        found.problem = UNREADABLE
        return found
    for index, item in enumerate(value["entries"]):
        entry, why = _check_entry(root, index, item)
        if entry is None:
            found.ignored.append((index, why))
        else:
            found.entries.append(entry)
    return found


def _clear(fd: int, temp: str) -> None:
    """Remove what sits at `temp` in the records folder: a file or a link (never followed), or an empty folder.
    Anything else raises InTheWay."""
    try:
        info = os.stat(temp, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    try:
        if stat.S_ISDIR(info.st_mode):
            os.rmdir(temp, dir_fd=fd)
        elif stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            os.unlink(temp, dir_fd=fd)
        else:
            raise InTheWay(temp)
    except OSError:
        raise InTheWay(temp) from None


def _later(value: object) -> bool:
    """True for a stored object whose `v` is higher than the version this kit writes."""
    version = value.get("v") if isinstance(value, dict) else None
    return isinstance(version, int) and not isinstance(version, bool) and version > VERSION


def _newer_there(fd: int, name: str) -> bool:
    """True when the file at `name` in the records folder says a newer kit wrote it."""
    try:
        raw = paths.read_in(fd, name, MAX_BYTES + 1)
        return raw is not None and len(raw) <= MAX_BYTES and _later(json.loads(raw.decode("utf-8")))
    except (paths.Refused, ValueError, RecursionError):
        return False


def write_ledger_file(root: os.PathLike, name: str, text: str) -> None:
    """Replace one travelling file of `.ledger/` in one step, never through a link, and never one a newer kit wrote.
    Raises InTheWay or Newer."""
    fd = paths.open_ledger(root)
    temp = ".%s.new" % name
    try:
        if _newer_there(fd, name):
            raise Newer(name)
        _clear(fd, temp)
        out = paths.open_in(fd, temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        try:
            data = text.encode("utf-8")
            while data:
                data = data[os.write(out, data):]
        finally:
            os.close(out)
        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        os.close(fd)


def _raw_entries(root: os.PathLike) -> Optional[list]:
    """The manifest's entries exactly as stored, ignored ones included; None when the file cannot be used."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return None
    try:
        raw = paths.read_in(fd, paths.MANIFEST, MAX_BYTES + 1)
    except paths.Refused:
        return None
    finally:
        os.close(fd)
    if raw is None:
        return []
    try:
        value = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_BYTES else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or value.get("v") != VERSION or not isinstance(value.get("entries"), list):
        return None
    return value["entries"]


def _save(root: os.PathLike, entries: list) -> None:
    write_ledger_file(root, paths.MANIFEST, config.dumps({"v": VERSION, "entries": entries}))


# ---------------------------------------------------------------- what the setup calls

def _today(day: Optional[str]) -> str:
    return day or clock.now().date().isoformat()


def _record(root: os.PathLike, item: dict) -> Optional[str]:
    """Add one entry to the manifest, replacing one with the same path, kind and marker. None when recorded."""
    entries = _raw_entries(root)
    if entries is None:
        return UNREADABLE
    kept = [old for old in entries if not (isinstance(old, dict) and old.get("path") == item["path"]
                                           and old.get("kind") == item["kind"]
                                           and old.get("marker") == item["marker"])]
    _save(root, kept + [item])
    return None


def _real_folder(full: Path) -> bool:
    try:
        info = os.lstat(full)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()


def make_folder(root: os.PathLike, rel: str, piece: str, day: Optional[str] = None) -> Optional[str]:
    """Make a folder inside the project and every missing folder above it, recording each one it makes in the
    manifest, the outermost first. A folder that was there already is not recorded. None when done."""
    if piece not in config.PIECES:
        return BAD_ENTRY
    full, why = place(root, rel)
    if full is None:
        return why
    folder = _real_root(root)
    parts = PurePosixPath(rel).parts
    for depth, part in enumerate(parts, 1):
        folder = folder / part
        if os.path.lexists(folder):
            if not _real_folder(folder):
                return NOT_A_FOLDER
            continue
        os.mkdir(folder, 0o755)
        why = add_folder(root, "/".join(parts[:depth]), piece, day)
        if why is not None:
            return why
    return None


def add_folder(root: os.PathLike, rel: str, piece: str, day: Optional[str] = None) -> Optional[str]:
    """Record a folder the setup made itself, so that removing the piece may take it once it is empty."""
    if piece not in config.PIECES:
        return BAD_ENTRY
    full, why = place(root, rel)
    if full is None:
        return why
    if not _real_folder(full):
        return NOT_A_FOLDER
    rel = PurePosixPath(rel).as_posix()
    return _record(root, {"path": rel, "piece": piece, "kind": "folder", "sha256": None, "marker": None,
                          "added": _today(day)})


def write_file(root: os.PathLike, rel: str, text: str, piece: str, mode: int = 0o644,
               day: Optional[str] = None) -> Optional[str]:
    """Write a new file inside the project; never over an existing one. Each folder it makes for the file is
    recorded under `piece`; the file itself is recorded with `add_entry`. None when written."""
    full, why = place(root, rel)
    if full is None:
        return why
    if os.path.lexists(full):
        return EXISTS
    parent = PurePosixPath(rel).parent
    if parent.parts:
        why = make_folder(root, parent.as_posix(), piece, day)
        if why is not None:
            return why
    try:
        fd = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), mode)
    except FileExistsError:
        return EXISTS
    try:
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)
    return None


def _split_lines(text: str) -> List[str]:
    return text.split("\n")


def _block_text(rel: str, marker: str, text: str) -> str:
    """The block as it is stored: the text's own marker lines and what lies between them, or the text wrapped in
    its two marker lines when it carries none."""
    start, end = marker_lines(rel, marker)
    lines = text.rstrip("\n").split("\n")
    found = _find(lines, start, end)
    if found is not None:
        return "\n".join(lines[found[0]:found[1] + 1]) + "\n"
    return "\n".join([start] + lines + [end]) + "\n"


def _find(lines: List[str], start: str, end: str) -> Optional[Tuple[int, int]]:
    """The indexes of a block's two marker lines, when each is there exactly once and in order."""
    starts = [i for i, line in enumerate(lines) if line.rstrip("\r") == start]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r") == end]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        return None
    return starts[0], ends[0]


def write_block(root: os.PathLike, rel: str, marker: str, text: str, piece: str,
                day: Optional[str] = None) -> Optional[str]:
    """Write a block between its marker lines; not a byte outside them changes. None when written.

    A file without the block gets it at its end after one blank line, and a missing file is made. A file that
    holds the marker lines exactly once and in order has only what lies between them replaced. A folder made for
    a missing file is recorded under `piece`.
    """
    full, why = place(root, rel)
    if full is None:
        return why
    block = _block_text(rel, marker, text)
    start, end = marker_lines(rel, marker)
    data, why = _read_plain(full)
    if why == MISSING:
        return write_file(root, rel, block, piece, day=day)
    if data is None:
        return why
    try:
        old = data.decode("utf-8")
    except UnicodeDecodeError:
        return NOT_UTF8
    lines = _split_lines(old)
    if any(line.rstrip("\r") in (start, end) for line in lines):
        found = _find(lines, start, end)
        if found is None:
            return MARKERS
        first, last = found
        new = "\n".join(lines[:first] + block.rstrip("\n").split("\n") + lines[last + 1:])
    elif not old:
        new = block
    else:
        new = old + ("" if old.endswith("\n") else "\n") + "\n" + block
    _replace(full, new.encode("utf-8"), stat.S_IMODE(os.lstat(full).st_mode))
    return None


def _block_of(text: str, rel: str, marker: str) -> Optional[str]:
    """A block's text as it stands in a file's text, marker lines included; None when it cannot be found once."""
    lines = _split_lines(text)
    found = _find(lines, *marker_lines(rel, marker))
    if found is None:
        return None
    return "\n".join(lines[found[0]:found[1] + 1]) + "\n"


def block_sha(root: os.PathLike, rel: str, marker: str) -> Optional[str]:
    """The sha256 of a block as it stands, marker lines included; None when it cannot be found once."""
    full, _ = place(root, rel)
    data = _read_plain(full)[0] if full is not None else None
    if data is None:
        return None
    try:
        block = _block_of(data.decode("utf-8"), rel, marker)
    except UnicodeDecodeError:
        return None
    return None if block is None else sha256(block.encode("utf-8"))


def add_entry(root: os.PathLike, rel: str, piece: str, kind: str = "file", marker: Optional[str] = None,
              day: Optional[str] = None) -> Optional[str]:
    """Record one file, block or folder in the manifest, a file or block with the sha256 it has now. None when
    recorded. An entry already there for the same path, kind and marker is replaced, so recording twice leaves one.
    """
    if kind == "folder" and marker is None:
        return add_folder(root, rel, piece, day)
    if piece not in config.PIECES or kind not in ADD_KINDS or (kind == "block") != (marker is not None):
        return BAD_ENTRY
    full, why = place(root, rel)
    if full is None:
        return why
    if kind == "file":
        data, why = _read_plain(full)
        if data is None:
            return why
        digest = sha256(data)
    else:
        digest = block_sha(root, rel, marker)
        if digest is None:
            return MARKERS
    return _record(root, {"path": rel, "piece": piece, "kind": kind, "sha256": digest, "marker": marker,
                          "added": _today(day)})


# ---------------------------------------------------------------- the pieces' own files

def piece_file(piece: str) -> Optional[dict]:
    """A piece's description from the kit's `pieces/` folder, or None."""
    if piece not in config.PIECES:
        return None
    try:
        value = json.loads((paths.plugin_root() / "pieces" / (piece + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get("id") == piece else None


def adds(root: os.PathLike, piece: str, cfg: config.Config,
         private: Optional[str] = None) -> Tuple[List[Add], List[Tuple[str, str]]]:
    """What a piece adds, its project paths filled from the settings and checked; and each add left out, why.

    `{tasks}` and the other folder words come from `cfg`, `{private}` from the argument.
    """
    found = piece_file(piece)
    if found is None:
        return [], [(piece, BAD_PIECE)]
    words: Dict[str, Optional[str]] = {key: cfg.dirs.get(key) for key in config.DIR_KEYS}
    words["rules_file"] = cfg.rules_file
    words["private"] = private
    templates = (paths.plugin_root() / "templates").resolve()
    out: List[Add] = []
    left: List[Tuple[str, str]] = []
    for item in found.get("adds") or []:
        target = str(item.get("to", ""))
        filled = target
        for key, value in words.items():
            token = "{%s}" % key
            if token in filled:
                if not value:
                    filled = ""
                    break
                filled = filled.replace(token, value)
        if not filled or "{" in filled:
            left.append((target, NO_FOLDER))
            continue
        if paths.inside(root, filled) is None:
            left.append((target, OUTSIDE))
            continue
        source = (paths.plugin_root() / str(item.get("from", ""))).resolve()
        if templates not in source.parents or not os.path.isfile(source):
            left.append((target, BAD_TEMPLATE))
            continue
        marker = item.get("marker")
        if item.get("kind") not in ADD_KINDS or (item.get("kind") == "block") != is_marker(marker):
            left.append((target, BAD_ENTRY))
            continue
        out.append(Add(item["kind"], filled, source, marker if item["kind"] == "block" else None))
    return out, left


def cannot_undo(piece: str) -> List[str]:
    """What removing the piece leaves, from its own file, then what no removal undoes."""
    found = piece_file(piece) or {}
    lines = [line for line in found.get("cannot_undo") or [] if isinstance(line, str)]
    said = " ".join(lines)
    return lines + [line for line in NEVER_UNDONE if line.rstrip(".") not in said]


def words(cfg: config.Config, private: Optional[str] = None) -> Dict[str, Optional[str]]:
    """The values a template's placeholders are filled with: the project's folders, its rules file, the private one."""
    found: Dict[str, Optional[str]] = {}
    for key in config.DIR_KEYS:
        value = cfg.dirs.get(key)
        found[key] = PurePosixPath(value).as_posix() if value else None
    found["private"] = PurePosixPath(private).as_posix() if private else None
    found["rules_file"] = cfg.rules_file
    return found


def filled(add: Add, values: Dict[str, Optional[str]]) -> Optional[str]:
    """A file template's text as setup writes it: a `TEMPLATE.md` as it stands, any other file with its folder
    placeholders filled. None when the template cannot be read or a placeholder is left unfilled."""
    try:
        text = add.source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if PurePosixPath(add.path).name == "TEMPLATE.md":
        return text
    return _fill(text, values)


def _fill(text: str, values: Dict[str, Optional[str]]) -> Optional[str]:
    """A template's folder placeholders filled; None when one is left unfilled."""
    for key in FILL_WORDS:
        token = "{{%s}}" % key
        if token in text:
            if not values.get(key):
                return None
            text = text.replace(token, values[key])
    return None if "{{" in text else text


# ---------------------------------------------------------------- what the kit writes now, and wrote in a release

def _sections(text: str, on: Dict[str, bool]) -> Optional[str]:
    """The text with each section kept or left out as `on` says; None when its section lines do not pair."""
    out: List[str] = []
    shown = [True]
    for line in text.split("\n"):
        found = _SECTION.match(line)
        if found is None:
            if all(shown):
                out.append(line)
        elif found.group(1) == "#":
            shown.append(on.get(found.group(2), False))
        elif len(shown) > 1:
            shown.pop()
        else:
            return None
    return "\n".join(out) if len(shown) == 1 else None


def block_renderings(add: Add, values: Dict[str, Optional[str]]) -> List[str]:
    """Every text, marker lines included, the kit would write for a block now: one for each way its sections can be
    set. Empty when the settings cannot fill a placeholder of it, as the person's own words in the rules block."""
    try:
        text = add.source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    names = sorted({found.group(2) for found in map(_SECTION.match, text.split("\n")) if found})
    if len(names) > SECTION_MAX:
        return []
    out: List[str] = []
    for setting in itertools.product((True, False), repeat=len(names)):
        body = _sections(text, dict(zip(names, setting)))
        body = _fill(body, values) if body is not None else None
        if body is not None and add.marker is not None:
            block = _block_text(add.path, add.marker, body)
            if block not in out:
                out.append(block)
    return out


def released() -> Dict[str, FrozenSet[str]]:
    """For each template, by its path in the kit, the sha256 of every released version of its bytes."""
    try:
        value = json.loads((paths.plugin_root() / RELEASED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = value.get("templates") if isinstance(value, dict) else None
    if not isinstance(found, dict):
        return {}
    return {path: frozenset(sha for sha in shas if _is_sha(sha))
            for path, shas in found.items() if isinstance(shas, list)}


def _unfillings(text: str, values: Dict[str, Optional[str]]) -> Iterator[str]:
    """The text as it stands, then each way of putting a placeholder back where a value of the settings stands in it;
    only the first when there are more than UNFILL_MAX ways."""
    yield text
    spots: List[Tuple[int, int, str]] = []
    for key in FILL_WORDS:
        value = values.get(key)
        start = text.find(value) if value else -1
        while start >= 0:
            spots.append((start, start + len(value), key))
            start = text.find(value, start + len(value))
    if not spots or 2 ** len(spots) > UNFILL_MAX:
        return
    spots.sort()
    for mask in range(1, 2 ** len(spots)):
        chosen = [spot for index, spot in enumerate(spots) if mask >> index & 1]
        if any(one[1] > two[0] for one, two in zip(chosen, chosen[1:])):
            continue
        out, at = [], 0
        for start, end, key in chosen:
            out += [text[at:start], "{{%s}}" % key]
            at = end
        yield "".join(out + [text[at:]])


# ---------------------------------------------------------------- removing a piece

def _kit_place(rel: str) -> bool:
    """True for a path under `.ledger/`, or under `.git/` other than the guard."""
    parts = PurePosixPath(rel).parts
    return bool(parts) and (parts[0] == paths.LEDGER or (parts[0] == ".git" and rel != GUARD))


def _inside(rel: str, folder: Optional[str]) -> bool:
    """True when `rel` is the folder or lies inside it; both are paths from the project's root."""
    if not folder:
        return False
    outer = PurePosixPath(folder).parts
    return bool(outer) and PurePosixPath(rel).parts[:len(outer)] == outer


def _private_folder(piece: str, entries: List[Entry]) -> Optional[str]:
    """The private folder, read from where the piece's `{private}/…` file was recorded; None unless one is found."""
    found = piece_file(piece) or {}
    seen = set()
    for item in found.get("adds") or []:
        target = str(item.get("to", ""))
        if not target.startswith("{private}/") or "{" in target[len("{private}/"):]:
            continue
        rest = "/" + target[len("{private}/"):]
        seen.update(e.path[:-len(rest)] for e in entries if e.kind == "file" and e.path.endswith(rest))
    seen = {folder for folder in seen if folder and not any(part.startswith(".") for part in folder.split("/"))}
    return seen.pop() if len(seen) == 1 else None


@dataclass
class _Piece:
    """What removal compares a piece's entries with: its file templates by path, filled, and each one's path in the
    kit; its folders; each block it writes, by path and marker, with the texts the kit would write for it; the
    settings' values; and the released versions of the kit's templates."""

    templates: Dict[str, Optional[str]]
    work: List[str]
    folders: List[str]
    blocks: Dict[Tuple[str, str], List[str]] = field(default_factory=dict)
    sources: Dict[str, str] = field(default_factory=dict)
    values: Dict[str, Optional[str]] = field(default_factory=dict)
    released: Dict[str, FrozenSet[str]] = field(default_factory=dict)


def _kit_rel(source: Path) -> str:
    try:
        return source.relative_to(paths.plugin_root()).as_posix()
    except ValueError:
        return ""


def _piece(root: os.PathLike, piece: str, entries: List[Entry], cfg: config.Config) -> _Piece:
    private = _private_folder(piece, entries)
    made, _ = adds(root, piece, cfg, private=private)
    values = words(cfg, private)
    kit = _Piece({}, [], [], values=values, released=released())
    for add in made:
        rel = PurePosixPath(add.path).as_posix()
        if add.kind == "block":
            kit.blocks[(rel, add.marker)] = block_renderings(add, values)
            continue
        kit.templates[rel] = filled(add, values)
        kit.sources[rel] = _kit_rel(add.source)
        parent = PurePosixPath(rel).parent.as_posix()
        if parent != "." and not _kit_place(parent) and not _kit_place(rel):
            kit.folders.append(parent)
    kit.work = [values[key] for key in config.DIR_KEYS if values[key]]
    return kit


def _made_for_blocks(entry: Entry, kit: _Piece) -> bool:
    """True for a file entry at a path the piece writes a block into: a file setup made to hold the block."""
    return entry.kind == "file" and PurePosixPath(entry.path).as_posix() in {rel for rel, _ in kit.blocks}


def _template_match(kit: _Piece, rel: str, data: bytes) -> Optional[str]:
    """CURRENT when a file's bytes are the piece's template for `rel` as setup fills it now; EARLIER when they are a
    released version of that template, filled with these settings (a `TEMPLATE.md` as it stands); None otherwise."""
    want = kit.templates.get(rel)
    if want is not None and data == want.encode("utf-8"):
        return CURRENT
    known = kit.released.get(kit.sources.get(rel, ""), frozenset())
    try:
        text = data.decode("utf-8") if known else ""
    except UnicodeDecodeError:
        return None
    if not text:
        return None
    if PurePosixPath(rel).name == "TEMPLATE.md":
        tries: Iterator[str] = iter([text])
    elif "{{" in text:
        return None
    else:
        tries = _unfillings(text, kit.values)
    return EARLIER if any(sha256(one.encode("utf-8")) in known for one in tries) else None


def _block_match(block: str, entry: Entry, kit: _Piece, rel: str) -> Optional[str]:
    """CURRENT when a block, marker lines included, is one the kit would write there now; EARLIER when it has the
    sha256 the manifest recorded for it; None otherwise. Only a block the piece writes, at its path and marker."""
    renderings = kit.blocks.get((rel, entry.marker))
    if renderings is None:
        return None
    if block in renderings:
        return CURRENT
    if entry.sha256 is not None and sha256(block.encode("utf-8")) == entry.sha256:
        return EARLIER
    return None


def _file_verdict(root: os.PathLike, entry: Entry, kit: _Piece) -> Tuple[Optional[str], Optional[str]]:
    """The path a file entry stands for, and why it may not be deleted; None as the reason when it may."""
    full, why = place(root, entry.path)
    if full is None:
        return None, why
    rel = full.relative_to(_real_root(root)).as_posix()
    if _kit_place(rel):
        return rel, KIT_PLACE
    if PurePosixPath(rel).name not in TEMPLATE_NAMES and any(_inside(rel, folder) for folder in kit.work):
        return rel, WORK
    data, why = _read_plain(full)
    if data is None:
        return rel, why
    if rel not in kit.templates:
        return rel, NO_TEMPLATE
    if _template_match(kit, rel, data) is None:
        return rel, NOT_TEMPLATE
    return rel, None


def _remove_block_text(text: str, start: str, end: str) -> Optional[str]:
    """The text without the block and the one blank line before it; None when the markers are not once and in order."""
    lines = _split_lines(text)
    found = _find(lines, start, end)
    if found is None:
        return None
    first, last = found
    before, after = lines[:first], lines[last + 1:]
    if len(before) >= 2 and before[-1] == "":
        before = before[:-1]
    return "\n".join(before + after)


def _turn_off(root: os.PathLike, piece: str) -> bool:
    """Set the piece to false in `config.json`, every other key as it was. False when the file cannot be used."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return False
    try:
        raw = paths.read_in(fd, paths.CONFIG, config.MAX_BYTES + 1)
    except paths.Refused:
        return False
    finally:
        os.close(fd)
    if raw is None or len(raw) > config.MAX_BYTES:
        return False
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return False
    if not isinstance(value, dict) or not isinstance(value.get("pieces"), dict) or _later(value):
        return False
    if value["pieces"].get(piece) is not False:
        value["pieces"][piece] = False
        write_ledger_file(root, paths.CONFIG, config.dumps(value))
    return True


def _remove_folder(root: os.PathLike, rel: str, taken: set, dry_run: bool, kit: _Piece) -> Optional[str]:
    """Delete a recorded folder of the piece's own that is empty once `taken` is gone; never a link. None when it
    went (or would)."""
    full, why = place(root, rel)
    if full is None or full == _real_root(root):
        return why or NOT_A_FOLDER
    real = full.relative_to(_real_root(root)).as_posix()
    if _kit_place(real) or not any(_inside(real, folder) for folder in kit.folders):
        return NOT_KIT_FOLDER
    try:
        info = os.lstat(full)
    except FileNotFoundError:
        return MISSING
    except OSError:
        return UNREADABLE
    if not stat.S_ISDIR(info.st_mode):
        return NOT_A_FOLDER
    if info.st_uid != os.getuid():
        return NOT_YOURS
    try:
        with os.scandir(full) as found:
            left = [entry.name for entry in found if full / entry.name not in taken]
    except OSError:
        return UNREADABLE
    if left:
        return NOT_EMPTY
    if not dry_run:
        try:
            os.rmdir(full)
        except OSError:
            return NOT_EMPTY
    taken.add(full)
    return None


def _remove_made(root: os.PathLike, entry: Entry, pending: Dict[str, str], dry_run: bool, done: Removal,
                 gone: List[int]) -> None:
    """A file setup made to hold a block goes when nothing but white space is left in it once the piece's blocks are
    out; one that holds anything else stays, and leaves the manifest."""
    full, why = place(root, entry.path)
    if full is not None and _kit_place(full.relative_to(_real_root(root)).as_posix()):
        full, why = None, KIT_PLACE
    data, why = _read_plain(full) if full is not None else (None, why)
    if data is None:
        if why == MISSING:
            done.missing.append(entry.path)
            gone.append(entry.index)
        else:
            done.left.append((entry.path, why))
        return
    try:
        text = pending.get(entry.path, data.decode("utf-8"))
    except UnicodeDecodeError:
        done.left.append((entry.path, NOT_UTF8))
        return
    if text.strip():
        if any(path == entry.path for path, _ in done.left):
            done.left.append((entry.path, BLOCK_LEFT))
            return
        done.made_kept.append(entry.path)
    else:
        if not dry_run:
            os.unlink(full)
        done.deleted.append(entry.path)
    gone.append(entry.index)


def _forget(root: os.PathLike, dry_run: bool) -> List[str]:
    """Delete what the dashboard remembers on this machine, and its file half written, each only while it is a plain
    file; the paths that went (or would)."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return []
    gone: List[str] = []
    try:
        for name, shown in zip(MEMORY_NAMES, MEMORY):
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    continue
                if not dry_run:
                    os.unlink(name, dir_fd=fd)
            except OSError:
                continue
            gone.append(shown)
    finally:
        os.close(fd)
    return gone


def _clear_choices(root: os.PathLike, dry_run: bool) -> List[str]:
    """Take the dashboard's choices out of this machine's turn-on, the turn-on and its key kept; the names."""
    local = config.load_local(root)
    gone = [name for name in config.DASHBOARD_CHOICES if name in local.choices]
    if gone and not dry_run:
        kept = {name: value for name, value in local.choices.items() if name not in gone}
        raw = config.raw_local(root) or {}
        write_ledger_file(root, paths.LOCAL, config.dumps(config.with_choices(raw, kept)))
    return gone


def _has_rules(piece: str) -> bool:
    """True when the rules block holds a section that only this piece turns on."""
    try:
        text = (paths.plugin_root() / "templates" / "rules" / "block.md").read_text(encoding="utf-8")
    except OSError:
        return False
    return "{{#%s}}" % piece in text


def remove(root: os.PathLike, piece: str, dry_run: bool = False) -> Removal:
    """Take out what the manifest says the piece added, where that is safe; with `dry_run`, only say what it would.

    A file goes only while it is byte for byte one of the piece's templates, filled, as this kit or a released one
    wrote it; a task, hand-off, idea or note stays and leaves the manifest; a block goes only from a place the piece
    writes one, with the piece's marker, while it is the kit's text now or has the sha256 recorded for it; a folder
    goes only when it is one of the piece's folders, or inside one, and empty. Removing the dashboard deletes what it
    remembers on this machine.
    """
    done = Removal(piece)
    if piece not in config.PIECES:
        done.problem = BAD_PIECE
        return done
    found = read(root)
    if found.problem is not None:
        done.problem = found.problem
        return done
    done.ignored = list(found.ignored)
    cfg = config.load(root)
    mine = [e for e in found.entries if e.piece == piece]
    kit = _piece(root, piece, mine, cfg)
    gone: List[int] = []
    taken: set = set()
    pending: Dict[str, str] = {}
    for entry in (e for e in mine if e.kind == "file" and not _made_for_blocks(e, kit)):
        rel, why = _file_verdict(root, entry, kit)
        if why == WORK:
            done.kept.append(entry.path)
            gone.append(entry.index)
        elif why == MISSING:
            done.missing.append(entry.path)
            gone.append(entry.index)
        elif why is not None:
            done.left.append((entry.path, why))
        else:
            full = _real_root(root) / rel
            if not dry_run:
                os.unlink(full)
            taken.add(full)
            done.deleted.append(entry.path)
            gone.append(entry.index)
    for entry in (e for e in mine if e.kind == "block"):
        full, why = place(root, entry.path)
        rel = full.relative_to(_real_root(root)).as_posix() if full is not None else None
        if rel is not None and _kit_place(rel):
            full, why = None, KIT_PLACE
        data, why = _read_plain(full) if full is not None else (None, why)
        if data is None:
            if why == MISSING:
                gone.append(entry.index)
                done.missing.append(entry.path)
            else:
                done.left.append((entry.path, why))
            continue
        if (rel, entry.marker) not in kit.blocks:
            done.left.append((entry.path, NOT_KIT_BLOCK))
            continue
        try:
            text = pending.get(entry.path, data.decode("utf-8"))
        except UnicodeDecodeError:
            done.left.append((entry.path, NOT_UTF8))
            continue
        new = _remove_block_text(text, *marker_lines(entry.path, entry.marker))
        if new is None:
            done.left.append((entry.path, MARKERS))
            continue
        if _block_match(_block_of(text, entry.path, entry.marker), entry, kit, rel) is None:
            done.left.append((entry.path, BLOCK_CHANGED))
            continue
        if not dry_run:
            _replace(full, new.encode("utf-8"), stat.S_IMODE(os.lstat(full).st_mode))
        pending[entry.path] = new
        done.unblocked.append(entry.path)
        gone.append(entry.index)
    for entry in (e for e in mine if _made_for_blocks(e, kit)):
        _remove_made(root, entry, pending, dry_run, done, gone)
    folders = sorted((e for e in mine if e.kind == "folder"), key=lambda e: -len(PurePosixPath(e.path).parts))
    for entry in folders:
        why = _remove_folder(root, entry.path, taken, dry_run, kit)
        if why is None:
            done.folders.append(entry.path)
            gone.append(entry.index)
        elif why == MISSING:
            done.missing.append(entry.path)
            gone.append(entry.index)
        else:
            done.left.append((entry.path, why))
    if piece == "dashboard":
        done.memory = _forget(root, dry_run)
        if service.plist_there(root) or os.path.lexists(str(service.pointer_path(service.label(root)))):
            done.service = service.remove(root, dry_run)[0]
        done.choices = _clear_choices(root, dry_run)
    if not dry_run:
        entries = _raw_entries(root)
        if entries is not None and gone:
            _save(root, [item for index, item in enumerate(entries) if index not in gone])
        done.turned_off = _turn_off(root, piece)
    if piece != "rules" and _has_rules(piece) and block_sha(root, cfg.rules_file, "rules") is not None:
        done.rules_left = cfg.rules_file
    done.cannot_undo = cannot_undo(piece)
    return done


# ---------------------------------------------------------------- what the tool prints

WORDS = {
    BAD_ENTRY: "not an entry the kit writes",
    OUTSIDE: "outside the project",
    A_LINK: "a link, left alone",
    NOT_A_FILE: "not a plain file, left alone",
    NOT_YOURS: "not yours, left alone",
    MISSING: "missing",
    NOT_TEMPLATE: "not byte for byte the kit's template, left alone",
    NO_TEMPLATE: "not a file this piece adds there, left alone",
    WORK: "a task, hand-off, idea or note: kept, and its manifest entry taken out",
    KIT_PLACE: "inside .git/ or .ledger/, left alone",
    TWO_NAMES: "a file with more than one name, left alone",
    NOT_KIT_FOLDER: "not one of this piece's folders, left alone",
    TOO_LARGE: "larger than 1 MB, left alone",
    UNREADABLE: "unreadable, left alone",
    NOT_UTF8: "not UTF-8 text, left alone",
    MARKERS: "its marker lines are not there once each and in order, left alone",
    NO_LEDGER: "no records folder",
    BAD_PIECE: "not a piece of the kit",
    NOT_EMPTY: "not empty, left alone",
    NOT_A_FOLDER: "not a folder of yours, left alone",
    MADE_KEPT: "made by setup for the kit's block, but it holds other text: kept, and its manifest entry taken out",
    BLOCK_LEFT: "a block of the piece is still in it, left alone",
    NOT_KIT_BLOCK: "not a block this piece writes, left alone",
    BLOCK_CHANGED: "changed since setup, left alone",
    NEWER: "written by a newer version of the kit",
}
NO_MANIFEST = "No manifest here: .ledger/manifest.json does not exist."
EMPTY = "The manifest lists nothing."
CANNOT_READ = "The manifest cannot be read: %s."
NOT_A_PIECE = "Nothing was removed: that is not a piece of the kit."
IGNORED = "ignored · entry %d · %s"
TURNED_OFF = "The piece is now off in .ledger/config.json."
NOT_TURNED_OFF = "The piece could not be turned off: .ledger/config.json cannot be read as the kit writes it."
WOULD = "Would remove the piece %s (a dry run: nothing was changed)."
REMOVING = "Removed the piece %s."
CANNOT_UNDO = "What this cannot undo:"
HIDDEN = "entries whose names the kit does not print: %d"
RULES_LEFT = ("The rules block in %s still holds this piece's rules; a session can take them out as SETUP.md says "
              "in its section \"Removing a piece\".")
AS_TEMPLATE = CURRENT
MADE_NOTE = "made by setup for the kit's block"
# The state of a file setup made for a block that holds nothing else.
MADE_STATE = CURRENT + " · " + MADE_NOTE
WORK_LISTED = "a task, hand-off, idea or note, which removal never deletes"
MEMORY_NOTE = "what the dashboard remembers on this machine"
CHOICES_CLEARED = "This machine's choices for the dashboard are cleared: %s."
CHOICES_WOULD = "This machine's choices for the dashboard would be cleared: %s."

PROBLEM_WORDS = {
    UNREADABLE: "it is not a manifest as the kit writes it",
    NO_LEDGER: "there is no records folder here",
    NEWER: "it was written by a newer version of the kit",
}
PROBLEM_OTHER = "it is a link, or not a plain file of yours"


def _problem(reason: str) -> str:
    return PROBLEM_WORDS.get(reason, PROBLEM_OTHER)


def _word(reason: Optional[str]) -> str:
    return WORDS.get(reason or "", reason or "")


def printable(rel: object) -> Optional[str]:
    """A manifest path as it may be printed: one of the kit's own dotted paths, or one that fits the shown-path
    pattern; None otherwise."""
    return rel if rel in KIT_PATHS else shown_path(rel)


def _rows(rows: List[Tuple[str, str, str]]) -> List[str]:
    """Rows of (head, path, tail), each printed with its path when it may be; the others counted, one line per head
    and tail."""
    out: List[str] = []
    hidden: Dict[Tuple[str, str], int] = {}
    for head, rel, tail in rows:
        shown = printable(rel)
        if shown is not None:
            out.append(" · ".join(part for part in (head, shown, tail) if part))
        else:
            hidden[(head, tail)] = hidden.get((head, tail), 0) + 1
    for (head, tail), count in hidden.items():
        out.append(" · ".join(part for part in (head, HIDDEN % count, tail) if part))
    return out


def _with(state: str, why: Optional[str] = None) -> str:
    return "%s · %s" % (state, _word(why)) if why else state


def _state(root: os.PathLike, entry: Entry, kit: _Piece) -> str:
    """A folder's state; for a file or a block one of STATES, with what else holds for it after it."""
    full, why = place(root, entry.path)
    if entry.kind == "folder":
        if full is None:
            return _word(why)
        if not os.path.lexists(full):
            return _word(MISSING)
        if not _real_folder(full):
            return _word(NOT_A_FOLDER)
        try:
            with os.scandir(full) as found:
                return "holds files" if any(True for _ in found) else "empty"
        except OSError:
            return _word(UNREADABLE)
    if full is None:
        return _with(CHANGED, why)
    if entry.kind == "block":
        return _block_state(root, full, entry, kit)
    if _made_for_blocks(entry, kit):
        return _made_state(full, entry, kit)
    rel, why = _file_verdict(root, entry, kit)
    if why in (None, WORK):
        data, missing = _read_plain(full)
        if data is None:
            return MISSING if missing == MISSING else _with(CHANGED, missing)
        state = _template_match(kit, rel, data) or CHANGED
        return "%s · %s" % (state, WORK_LISTED) if why == WORK else state
    if why in (MISSING, NOT_TEMPLATE):
        return MISSING if why == MISSING else CHANGED
    return _with(CHANGED, why)


def _block_state(root: os.PathLike, full: Path, entry: Entry, kit: _Piece) -> str:
    rel = full.relative_to(_real_root(root)).as_posix()
    if _kit_place(rel):
        return _with(CHANGED, KIT_PLACE)
    data, why = _read_plain(full)
    if data is None:
        return MISSING if why == MISSING else _with(CHANGED, why)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return _with(CHANGED, NOT_UTF8)
    ends = marker_lines(entry.path, entry.marker)
    if not any(line.rstrip("\r") in ends for line in _split_lines(text)):
        return MISSING
    block = _block_of(text, entry.path, entry.marker)
    if block is None:
        return _with(CHANGED, MARKERS)
    if (rel, entry.marker) not in kit.blocks:
        return _with(CHANGED, NOT_KIT_BLOCK)
    return _block_match(block, entry, kit, rel) or CHANGED


def _made_state(full: Path, entry: Entry, kit: _Piece) -> str:
    """CURRENT while a file setup made for the piece's blocks holds nothing else but white space."""
    data, why = _read_plain(full)
    if data is None:
        return MISSING if why == MISSING else _with(CHANGED, why)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return _with(CHANGED, NOT_UTF8)
    rel = PurePosixPath(entry.path).as_posix()
    for path, marker in kit.blocks:
        new = _remove_block_text(text, *marker_lines(path, marker)) if path == rel else None
        if new is not None:
            text = new
    return "%s · %s" % (CURRENT if not text.strip() else CHANGED, MADE_NOTE)


def listing(root: os.PathLike) -> List[str]:
    """The manifest's entries by piece, each with its state now, then the ignored ones by index."""
    found = read(root)
    if found.problem is not None:
        return [CANNOT_READ % _problem(found.problem)]
    if not found.found:
        return [NO_MANIFEST]
    cfg = config.load(root)
    rows: List[Tuple[str, str, str]] = []
    for piece in config.PIECES:
        mine = [e for e in found.entries if e.piece == piece]
        kit = _piece(root, piece, mine, cfg) if mine else _Piece({}, [], [])
        for entry in mine:
            kind = "block %s" % entry.marker if entry.kind == "block" else entry.kind
            rows.append(("%s · %s" % (piece, kind), entry.path, _state(root, entry, kit)))
    out = _rows(rows)
    out += [IGNORED % (index, _word(why)) for index, why in found.ignored]
    return out or [EMPTY]


def removal_lines(done: Removal, dry_run: bool = False) -> List[str]:
    """What a removal did, ending with what it cannot undo."""
    if done.problem == BAD_PIECE:
        return [NOT_A_PIECE]
    if done.problem is not None:
        return [CANNOT_READ % _problem(done.problem)]
    rows = [("deleted", rel, "") for rel in done.deleted]
    rows += [("kept", rel, _word(WORK)) for rel in done.kept]
    rows += [("kept", rel, _word(MADE_KEPT)) for rel in done.made_kept]
    rows += [("block removed", rel, "") for rel in done.unblocked]
    rows += [("folder removed", rel, "") for rel in done.folders]
    rows += [("already gone", rel, "") for rel in done.missing]
    rows += [("deleted", rel, MEMORY_NOTE) for rel in done.memory]
    rows += [("left", rel, _word(why)) for rel, why in done.left]
    out = [(WOULD if dry_run else REMOVING) % done.piece] + _rows(rows)
    out += [IGNORED % (index, _word(why)) for index, why in done.ignored]
    if not dry_run:
        out.append(TURNED_OFF if done.turned_off else NOT_TURNED_OFF)
    out += done.service
    if done.choices:
        out.append((CHOICES_WOULD if dry_run else CHOICES_CLEARED) % ", ".join(done.choices))
    if done.rules_left:
        out.append(RULES_LEFT % done.rules_left)
    out.append(CANNOT_UNDO)
    out += ["- " + line for line in done.cannot_undo]
    return out
