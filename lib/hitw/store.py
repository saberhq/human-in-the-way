"""The records' gate, lock and files: whether the kit may write here, one writer at a time, append-only lines, and
the tidy's move of whole old lines into an archive that nothing reads back."""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from . import brand, clock, config, paths

LOCK_SECONDS = 2.0
GIT_SECONDS = 2.0
ECHO_SECONDS = 120
LOG_CAP = 256 * 1024
LINE_CAP = 8192
OLDER = ".1"

# How long each stored text may be, in characters.
QUESTION = 600
REC = 300
POINTER = 300
ANSWER = 2000
WAITING_ON = 80
NAME = 40
AGENT_ID = 64
AGENT_TYPE = 80
SID = 64
FILE_PATH = 1024
REF = 40

ON = "on"
OFF = "off"
PAUSED = "paused"

# Why the kit is off or paused here. Fixed words.
NO_FOLDER = "no-records-folder"
FOLDER_REFUSED = "folder-refused"
NOT_TURNED_ON = "not-turned-on"
FILE_REFUSED = "file-refused"
OPEN_TO_OTHERS = "open-to-others"
TRACKED = "tracked"

PAUSED_MARK = "paused"

# The version of the lines this kit writes and reads, and the word for a line a newer kit wrote.
VERSION = 1
NEWER = "newer"

# Why a tidy stopped before writing anything. Fixed words, each logged once per run.
ARCHIVE_NOT_A_FILE = "archive-not-a-file"
NEW_NOT_WRITABLE = "tidy-new-not-writable"
SHARED_WRITE = stat.S_IWGRP | stat.S_IWOTH

PAUSED_SENTENCES = {
    FILE_REFUSED: "The records are paused: a file in .ledger/ is a link or is not yours. Run `%s doctor`." % brand.HANDLE,
    TRACKED: "The records are paused: git tracks a record file in .ledger/. Run `%s doctor`." % brand.HANDLE,
    OPEN_TO_OTHERS: "The records are paused: other users of this machine can change .ledger/ or a file in it. "
                    "Turn the kit on again in this folder.",
}

# The keys of every event, in the order a line stores them after the common ones.
KEYS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "sessions.jsonl": {"seen": ("source", "short"), "name": ("name",), "archive": (), "unarchive": (),
                       "file": ("agent_id", "path")},
    "status.jsonl": {
        "prompt": ("state", "task"),
        "block": ("state", "task", "expect_by", "waiting_on", "pointer", "ask", "background"),
        "tick": ("background",),
        "invalid": ("reason",),
        "told": ("about", "ref", "answer"),
        "idle": ("state",),
        "end": ("state",),
    },
    "asks.jsonl": {
        "open": ("id", "type", "question", "rec", "task", "blocking"),
        "answer": ("id", "by", "text", "relayed"),
        "close": ("id", "by", "text"),
        "defer": ("id", "by", "until"),
    },
    "claims.jsonl": {"claim": ("task", "via"), "release": ("task", "via")},
    "helpers.jsonl": {"start": ("agent_id", "agent_type"), "stop": ("agent_id", "agent_type")},
}

# The lines that carry `mac`, last: the mark of a line written for the person (the dashboard's answers, closes,
# put-offs, nicknames and archive marks), of an answer the tool relays, of a `told` line about one of the person's
# answers, or of a `file` line (where Claude Code keeps a session's or a helper's record); null on any other.
MAC = "mac"
MARKED = frozenset({("asks.jsonl", "answer"), ("asks.jsonl", "close"), ("asks.jsonl", "defer"),
                    ("sessions.jsonl", "name"), ("sessions.jsonl", "archive"), ("sessions.jsonl", "unarchive"),
                    ("sessions.jsonl", "file"), ("status.jsonl", "told")})
_MAC_TEXT = re.compile(r"[0-9a-f]{64}")

_DROP = re.compile("[\x00-\x1f\x7f-\x9f​-‏ -‮⁠-⁩﻿]")
_SID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_TOKEN = re.compile(r"[a-z0-9-]{1,60}")
_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,60}")
UNLISTED = "unlisted-message"
_TEXT_KEYS = ("question", "rec", "pointer", "text", "waiting_on", "name", "agent_type")


class Busy(Exception):
    """The lock was not had within LOCK_SECONDS."""


class NoKey(Exception):
    """A line was to be marked where the turn-on in force holds no key."""


class Stuck(Exception):
    """A tidy cannot write its files here; `token` is the fixed word it logs."""

    def __init__(self, token: str):
        super().__init__(token)
        self.token = token


class Closed(Exception):
    """The kit is off or paused in this project; `gate` says why."""

    def __init__(self, gate: "Gate"):
        super().__init__(gate.reason or gate.state)
        self.gate = gate


@dataclass(frozen=True)
class Gate:
    """Whether the kit may record here: `state` is ON, OFF or PAUSED, with a fixed `reason` when it is not on."""

    state: str
    reason: Optional[str] = None
    tracked: Tuple[str, ...] = ()

    @property
    def on(self) -> bool:
        return self.state == ON

    @property
    def sentence(self) -> Optional[str]:
        """The one fixed line a paused store says; None when on or off."""
        return PAUSED_SENTENCES.get(self.reason) if self.state == PAUSED else None


@dataclass
class Lines:
    """One record file's readable lines, and what was skipped. `pieces`, when asked for, holds every stored line's
    bytes beside its record (None for a skipped one); `stamp` is the file's inode and size when it was read."""

    records: List[dict] = field(default_factory=list)
    skipped: int = 0
    skipped_text: List[str] = field(default_factory=list)
    refused: Optional[str] = None
    pieces: Optional[List[Tuple[bytes, Optional[dict]]]] = None
    stamp: Optional[Tuple[int, int]] = None
    # Of the skipped lines, those a newer kit wrote: `v` higher than VERSION.
    newer: int = 0


@dataclass(frozen=True)
class Result:
    """What a writer did: `wrote` is true when a line was stored; `why` is a fixed word when it was not."""

    wrote: bool
    why: Optional[str] = None


def clean(text: object, limit: int) -> str:
    """Stored text: control characters and newlines turned to spaces, runs of space shortened, cut with `…`."""
    if text is None:
        return ""
    kept = " ".join(_DROP.sub(" ", str(text)).split())
    if len(kept) > limit:
        kept = kept[:limit - 1].rstrip() + "…"
    return kept


def valid_sid(sid: object) -> bool:
    """True for a session id the kit will store."""
    return isinstance(sid, str) and _SID.fullmatch(sid) is not None


# ---------------------------------------------------------------- the mark

def _signed(name: str, record: dict) -> bytes:
    """What a mark covers: the file's name, a newline, and the record without its mark as sorted, spaceless ASCII JSON."""
    body = {key: value for key, value in record.items() if key != MAC}
    return (name + "\n" + json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)).encode("ascii")


def make_mark(key: bytes, name: str, record: dict) -> str:
    """The mark of one record of `name` under the key: HMAC-SHA256, as hexadecimal."""
    return hmac.new(key, _signed(name, record), hashlib.sha256).hexdigest()


def true_mark(key: Optional[bytes], name: str, record: dict) -> bool:
    """True when the record carries a mark that this key made for it in this file."""
    mac = record.get(MAC)
    if not key or not isinstance(mac, str) or not _MAC_TEXT.fullmatch(mac):
        return False
    try:
        wanted = make_mark(key, name, record)
    except (TypeError, ValueError, RecursionError):
        return False
    return hmac.compare_digest(wanted, mac)


# ---------------------------------------------------------------- the gate

def _git() -> Optional[str]:
    """The git program, or None where git is absent or is the macOS placeholder."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(folder or ".", "git")
        if os.path.isabs(candidate) and os.access(candidate, os.X_OK) and not os.path.isdir(candidate):
            break
    else:
        return None
    if sys.platform == "darwin" and os.path.realpath(candidate) == "/usr/bin/git":
        homes = [os.environ.get("DEVELOPER_DIR", ""), "/Library/Developer/CommandLineTools",
                 "/Applications/Xcode.app/Contents/Developer"]
        if not any(home and os.path.exists(os.path.join(home, "usr", "bin", "git")) for home in homes):
            return None
    return candidate


def tracked_files(root: os.PathLike) -> Optional[List[str]]:
    """The files git tracks under the records folder, or None when git is absent, slow or not in use here."""
    return _ls_files(root)[0]


def _ls_files(root: os.PathLike) -> Tuple[Optional[List[str]], bool]:
    """What `tracked_files` returns, and True when git cannot be asked here at all: it is absent, or it answers
    that this is no repository it can read."""
    program = _git()
    if program is None:
        return None, True
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
    command = [program, "-c", "color.ui=never", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off",
               "ls-files", "-z", "--", paths.LEDGER]
    try:
        done = subprocess.run(command, cwd=os.fspath(root), env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=GIT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None, False
    if done.returncode != 0:
        return None, True
    return [name for name in done.stdout.decode("utf-8", "replace").split("\0") if name], False


def _entries(ledger_fd: int) -> Optional[str]:
    """Why the records folder may not be used, or None. Every entry must be a plain file with one name or a folder,
    the user's own, and neither it nor the folder may be writable by others. The three files that travel are left
    out of the last check: git writes them with the person's own umask, and their content is read as a stranger's."""
    mine = os.getuid()
    open_to_others = bool(os.fstat(ledger_fd).st_mode & SHARED_WRITE)
    try:
        with os.scandir(ledger_fd) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    # A name renamed away between the listing and this look: a file being replaced in one step.
                    continue
                if info.st_uid != mine:
                    return FILE_REFUSED
                if stat.S_ISREG(info.st_mode):
                    if info.st_nlink == 0:
                        # The old file a one-step replace has just taken the name from.
                        continue
                    if info.st_nlink != 1 or entry.name == paths.RUN:
                        return FILE_REFUSED
                elif not stat.S_ISDIR(info.st_mode):
                    return FILE_REFUSED
                if entry.name not in paths.TRAVELS:
                    open_to_others = open_to_others or bool(info.st_mode & SHARED_WRITE)
    except OSError:
        return FILE_REFUSED
    return OPEN_TO_OTHERS if open_to_others else None


def _run_folder(ledger_fd: int, make: bool) -> Optional[int]:
    """A descriptor on `.ledger/run/`, a real folder of the user's; None when it is absent or is anything else."""
    if make:
        try:
            os.mkdir(paths.RUN, paths.DIR_MODE, dir_fd=ledger_fd)
        except FileExistsError:
            pass
    try:
        fd = os.open(paths.RUN, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                     dir_fd=ledger_fd)
    except OSError:
        return None
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        os.close(fd)
        return None
    return fd


def _marked(ledger_fd: int) -> bool:
    run = _run_folder(ledger_fd, make=False)
    if run is None:
        return False
    try:
        os.stat(PAUSED_MARK, dir_fd=run, follow_symlinks=False)
        return True
    except OSError:
        return False
    finally:
        os.close(run)


def _mark(ledger_fd: int, paused: bool) -> None:
    """Leave or lift the durable pause that git's verdict sets."""
    run = _run_folder(ledger_fd, make=paused)
    if run is None:
        return
    try:
        if paused:
            fd = paths.open_in(run, PAUSED_MARK, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
            try:
                os.write(fd, (TRACKED + "\n").encode("ascii"))
            finally:
                os.close(fd)
        else:
            os.unlink(PAUSED_MARK, dir_fd=run)
    except (OSError, paths.Refused):
        pass
    finally:
        os.close(run)


def gate(root: os.PathLike, check_git: bool = False) -> Gate:
    """Whether the kit is on, off or paused here. `check_git` starts git once (two seconds at most).

    A tracked record found by git leaves `.ledger/run/paused`, so that every later gate stays paused without git;
    the next check that finds nothing tracked lifts it, and so does a check where git cannot be asked at all.
    """
    try:
        fd = paths.open_ledger(root)
    except paths.Refused as why:
        return Gate(OFF, NO_FOLDER if why.reason == paths.MISSING else FOLDER_REFUSED)
    try:
        local = config.load_local(root)
        if not local.enabled:
            return Gate(OFF, NOT_TURNED_ON)
        problem = _entries(fd)
        if problem is not None:
            return Gate(PAUSED, problem)
        if local.allow_tracked_store:
            return Gate(ON)
        if check_git:
            listed, unaskable = _ls_files(root)
            if listed is not None:
                allowed = {paths.LEDGER + "/" + name for name in paths.TRAVELS}
                extra = tuple(sorted(name for name in listed if name not in allowed))
                _mark(fd, paused=bool(extra))
                return Gate(PAUSED, TRACKED, extra) if extra else Gate(ON)
            if unaskable:
                _mark(fd, paused=False)
                return Gate(ON)
        return Gate(PAUSED, TRACKED) if _marked(fd) else Gate(ON)
    finally:
        os.close(fd)


# ---------------------------------------------------------------- the folder, its lock and its files

class _Hold:
    """One held lock, shared by every Ledger of the same folder in the same thread."""

    def __init__(self, lock_fd: int):
        self.lock_fd = lock_fd
        self.cache: Dict[str, Lines] = {}
        self.picture = None


_HOLDS: Dict[Tuple[str, int], _Hold] = {}


class Ledger:
    """The project's records folder, opened without following a link. Use it in a `with` block.

    Within one thread, every Ledger of the same folder shares one held lock, so a writer handed a second Ledger
    inside a held lock does not wait on itself.
    """

    def __init__(self, root: os.PathLike):
        self.root = Path(root)
        self.fd = paths.open_ledger(root)
        self._real = os.path.realpath(os.fspath(root))
        self._hold: Optional[_Hold] = None
        self._key: Optional[bytes] = None
        self._key_read = False

    @property
    def held(self) -> bool:
        return self._hold is not None

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def lock(self, seconds: float = LOCK_SECONDS) -> Iterator["Ledger"]:
        """Hold the one lock while the block runs; inside a held lock this does nothing.

        Raises Busy when the lock is not had in time, and Closed when the kit is off or paused here,
        including when the lock file itself is refused.
        """
        key = (self._real, threading.get_ident())
        shared = _HOLDS.get(key)
        if shared is not None:
            previous, self._hold = self._hold, shared
            try:
                yield self
            finally:
                self._hold = previous
            return
        found = gate(self.root)
        if not found.on:
            raise Closed(found)
        try:
            lock_fd = paths.open_in(self.fd, paths.LOCK, os.O_RDWR | os.O_CREAT)
        except paths.Refused:
            raise Closed(Gate(PAUSED, FILE_REFUSED)) from None
        try:
            deadline = time.monotonic() + seconds
            while True:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise Busy() from None
                    time.sleep(0.01)
            self._hold = _HOLDS[key] = _Hold(lock_fd)
            try:
                yield self
            finally:
                del _HOLDS[key]
                self._hold = None
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)

    def _the_key(self) -> Optional[bytes]:
        """The turn-on's key, read once for this Ledger."""
        if not self._key_read:
            self._key, self._key_read = config.load_local(self.root).key, True
        return self._key

    @property
    def has_key(self) -> bool:
        """True when the turn-on in force here holds a key, so that lines can be marked and checked."""
        return self._the_key() is not None

    def marked(self, name: str, record: dict) -> bool:
        """True when a stored record of `name` carries a true mark under this machine's key."""
        return true_mark(self._the_key(), name, record)

    def kept(self):
        """The picture kept under the held lock, every line appended since folded into it; None outside the lock."""
        return self._hold.picture if self._hold is not None else None

    def keep(self, picture) -> None:
        """Keep a picture for the rest of the held lock. It must have `apply(name, record) -> bool`."""
        if self._hold is not None:
            self._hold.picture = picture

    def read(self, name: str, pieces: bool = False) -> Lines:
        """One record file's lines, read once per held lock. A missing file reads as empty; a refused one as empty
        with `refused` set. `pieces` also keeps each line's bytes."""
        cache = self._hold.cache if self._hold is not None else None
        if cache is not None and name in cache and (cache[name].pieces is not None or not pieces):
            return cache[name]
        lines = _read(self.fd, name, pieces)
        if cache is not None:
            cache[name] = lines
        return lines

    def size(self, name: str) -> int:
        """A record file's size in bytes; 0 when it is absent."""
        found = _stamp(self.fd, name)
        return found[1] if found else 0

    def take_busy(self, sid: str) -> bool:
        """True once after `mark_busy` for this session: the mark is removed as it is read."""
        if not valid_sid(sid):
            return False
        run = _run_folder(self.fd, make=False)
        if run is None:
            return False
        try:
            os.unlink(paths.BUSY + sid, dir_fd=run)
            return True
        except OSError:
            return False
        finally:
            os.close(run)

    def append(self, name: str, event: str, session: Optional[str], sid: Optional[str], fields: dict,
               mark: bool = False) -> dict:
        """Store one line, `v` and `at` filled in. Only inside a held lock; never a line written for the person.
        `mark` marks a line of MARKED under this machine's key (NoKey where there is none)."""
        if fields.get("by") == "human":
            raise ValueError("only the page writes for the person")
        return self._append(name, event, session, sid, fields, mark)

    def append_from_page(self, event: str, ask_id: str, text: str) -> dict:
        """Store the person's own answer, close or put-off, as the dashboard's signed-in page sends it, marked. For a
        put-off (`defer`), `text` is the stored time it lasts until."""
        if event == "answer":
            fields = {"id": ask_id, "by": "human", "text": text, "relayed": False}
        elif event == "close":
            fields = {"id": ask_id, "by": "human", "text": text}
        elif event == "defer" and clock.parse(text) is not None:
            fields = {"id": ask_id, "by": "human", "until": text}
        else:
            raise ValueError("the page writes answers, closes and put-offs only")
        return self._append("asks.jsonl", event, None, None, fields, True)

    def _append(self, name: str, event: str, session: Optional[str], sid: Optional[str], fields: dict,
                mark: bool = False) -> dict:
        if self._hold is None:
            raise RuntimeError("a record is written only inside the lock")
        keys = KEYS[name][event]
        if set(fields) != set(keys):
            raise ValueError("the keys of %s %s" % (name, event))
        carries = (name, event) in MARKED
        if mark and not carries:
            raise ValueError("a %s %s line carries no mark" % (name, event))
        key = self._the_key() if mark else None
        if mark and key is None:
            raise NoKey()
        record = {"v": VERSION, "at": clock.stamp(), "session": session, "sid": sid, "event": event}
        record.update((key_, fields[key_]) for key_ in keys)
        if carries:
            # A stand-in of the mark's length, so that the line is cut to fit with its mark in place.
            record[MAC] = "0" * 64 if mark else None
        data = _fit(record)
        if mark:
            record[MAC] = make_mark(key, name, record)
            data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        fd = paths.open_in(self.fd, name, os.O_RDWR | os.O_APPEND | os.O_CREAT)
        try:
            _write_line(fd, data)
            info = os.fstat(fd)
        finally:
            os.close(fd)
        self._hold_line(name, data, (info.st_ino, info.st_size))
        return record

    def _hold_line(self, name: str, data: bytes, stamp: Tuple[int, int]) -> None:
        """Add a line just stored to the held lock's copy of its file and to the kept picture, as a reader would
        find it; drop both when it cannot be done exactly."""
        hold = self._hold
        line = data.rstrip(b"\n")
        stored = _parse(line, KEYS[name])
        cached = hold.cache.get(name)
        if stored is None or cached is None or cached.refused:
            hold.cache.pop(name, None)
            hold.picture = None
            return
        cached.records.append(stored)
        if cached.pieces is not None:
            cached.pieces.append((line, stored))
        cached.stamp = stamp
        if hold.picture is not None and not hold.picture.apply(name, stored):
            hold.picture = None

    def archive_blocked(self) -> Optional[str]:
        """The fixed word that stops a tidy before it writes anything: an entry at an archive's name, or at a name
        the tidy writes its new file under, that is not a plain file of the user's. None when all are free."""
        for name, kept in paths.ARCHIVES.items():
            for entry, word in ((kept, ARCHIVE_NOT_A_FILE), (name + paths.NEW, NEW_NOT_WRITABLE)):
                try:
                    info = os.stat(entry, dir_fd=self.fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError:
                    return word
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
                    return word
        return None

    def archive(self, name: str, lines: Lines, moved: set) -> int:
        """Move the lines at the positions `moved` of `lines.pieces` to the file's archive, unchanged, and replace the
        live file with the rest in one step. Only inside the held lock. Returns the number of lines moved.

        The new live file is written and flushed first, then the archive, then the new file takes the live one's
        name: a crash at any moment leaves every line in the live file, the archive, or both, and a new file or an
        archive that cannot be written leaves both as they were (Stuck). Nothing moves when the live file changed
        since it was read.
        """
        if self._hold is None:
            raise RuntimeError("a record is written only inside the lock")
        if not moved or lines.pieces is None or lines.refused:
            return 0
        if _stamp(self.fd, name) != lines.stamp:
            return 0
        moved = {index for index in moved if 0 <= index < len(lines.pieces) and lines.pieces[index][1] is not None}
        going = [line for index, (line, _) in enumerate(lines.pieces) if index in moved]
        staying = [(line, rec) for index, (line, rec) in enumerate(lines.pieces) if index not in moved]
        if not going:
            return 0
        fresh = name + paths.NEW
        try:
            os.unlink(fresh, dir_fd=self.fd)
        except FileNotFoundError:
            pass
        except OSError:
            raise Stuck(NEW_NOT_WRITABLE) from None
        try:
            fd = paths.open_in(self.fd, fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        except (OSError, paths.Refused):
            raise Stuck(NEW_NOT_WRITABLE) from None
        try:
            try:
                _write_line(fd, b"".join(line + b"\n" for line, _ in staying))
                os.fsync(fd)
            finally:
                os.close(fd)
            if _stamp(self.fd, name) != lines.stamp:
                self._drop(fresh)
                return 0
            try:
                fd = paths.open_in(self.fd, paths.ARCHIVES[name], os.O_RDWR | os.O_APPEND | os.O_CREAT)
            except (OSError, paths.Refused):
                raise Stuck(ARCHIVE_NOT_A_FILE) from None
            try:
                _write_line(fd, b"".join(line + b"\n" for line in going))
                os.fsync(fd)
            finally:
                os.close(fd)
        except BaseException:
            self._drop(fresh)
            raise
        os.replace(fresh, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        try:
            os.fsync(self.fd)
        except OSError:
            pass
        kept = Lines(records=[rec for _, rec in staying if rec is not None], skipped=lines.skipped,
                     skipped_text=list(lines.skipped_text), pieces=staying, stamp=_stamp(self.fd, name),
                     newer=lines.newer)
        self._hold.cache[name] = kept
        self._hold.picture = None
        return len(going)

    def _drop(self, entry: str) -> None:
        try:
            os.unlink(entry, dir_fd=self.fd)
        except OSError:
            pass


def _fit(record: dict) -> bytes:
    """The line's bytes, its longest texts cut further when it would pass LINE_CAP."""
    while True:
        data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        if len(data) <= LINE_CAP:
            return data
        longest = max((key for key in _TEXT_KEYS if isinstance(record.get(key), str)),
                      key=lambda key: len(record[key]), default=None)
        if longest is None or len(record[longest]) < 2:
            raise ValueError("a line too long to store")
        text = record[longest]
        record[longest] = text[:len(text) * 3 // 4].rstrip() + "…"


def mark_busy(root: os.PathLike, sid: str) -> None:
    """Leave `.ledger/run/busy-<sid>`, an empty file: this session's last block found the lock busy. Never raises."""
    if not valid_sid(sid):
        return
    try:
        if not gate(root).on:
            return
        ledger_fd = paths.open_ledger(root)
    except Exception:
        return
    try:
        run = _run_folder(ledger_fd, make=True)
        if run is not None:
            try:
                os.close(paths.open_in(run, paths.BUSY + sid, os.O_WRONLY | os.O_CREAT))
            except (OSError, paths.Refused):
                pass
            finally:
                os.close(run)
    except OSError:
        pass
    finally:
        os.close(ledger_fd)


def _write_line(fd: int, data: bytes) -> None:
    """Append bytes to an open file, first ending a last line that has no newline."""
    size = os.fstat(fd).st_size
    if data and size and os.pread(fd, 1, size - 1) != b"\n":
        data = b"\n" + data
    while data:
        data = data[os.write(fd, data):]


def _stamp(ledger_fd: int, name: str) -> Optional[Tuple[int, int]]:
    """A record file's inode and size; None when it is absent."""
    try:
        info = os.stat(name, dir_fd=ledger_fd, follow_symlinks=False)
    except OSError:
        return None
    return info.st_ino, info.st_size


def _load(raw: bytes) -> Optional[dict]:
    """One stored line as JSON; None when it is longer than LINE_CAP, is not an object, or holds a lone surrogate."""
    if len(raw) > LINE_CAP:
        return None
    try:
        record = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) and not paths.surrogate(record) else None


def _parse(raw: bytes, events) -> Optional[dict]:
    """One stored line as its record, its time in the one stored form; None for a line the fold skips."""
    record = _load(raw)
    at = clock.parse(record.get("at")) if record is not None else None
    if at is None or type(record.get("v")) is not int or record["v"] != VERSION or record.get("event") not in events:
        return None
    record["at"] = clock.iso(at)
    return record


def _newer(raw: bytes) -> bool:
    """True for a line whose `v` says a newer kit wrote it."""
    record = _load(raw)
    version = record.get("v") if record is not None else None
    return isinstance(version, int) and not isinstance(version, bool) and version > VERSION


def _read(ledger_fd: int, name: str, pieces: bool = False) -> Lines:
    try:
        fd = paths.open_in(ledger_fd, name)
    except paths.Refused as why:
        return Lines(pieces=[] if pieces else None) if why.reason == paths.MISSING else Lines(refused=why.reason)
    try:
        info = os.fstat(fd)
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(fd)
    events = KEYS[name]
    lines = Lines(pieces=[] if pieces else None, stamp=(info.st_ino, sum(len(chunk) for chunk in chunks)))
    for raw in b"".join(chunks).split(b"\n"):
        if not raw:
            continue
        record = _parse(raw, events) if raw.strip() else None
        if record is not None:
            lines.records.append(record)
        elif raw.strip():
            lines.skipped += 1
            lines.newer += _newer(raw)
            lines.skipped_text.append(raw[:LINE_CAP].decode("utf-8", "replace"))
        if pieces:
            lines.pieces.append((raw, record))
    return lines


# ---------------------------------------------------------------- the two logs

def log(root: os.PathLike, name: str, token: str) -> None:
    """Add one fixed token (`[a-z0-9-]`, 60 at most) to `hook.log` or `dashboard.log`; never a reply's text.

    Writes only where the gate is on, keeps each log under LOG_CAP with one older copy, and never raises.
    """
    _log(root, name, _token(token))


def log_error(root: os.PathLike, name: str, error: BaseException, token: str = "error") -> None:
    """Log a fixed token and an error's class name, never its message."""
    kind = type(error).__name__
    _log(root, name, "%s %s" % (_token(token), kind if _CLASS.fullmatch(kind) else "Exception"))


def _token(token: object) -> str:
    return token if isinstance(token, str) and _TOKEN.fullmatch(token) else UNLISTED


def _log(root: os.PathLike, name: str, text: str) -> None:
    if name not in (paths.HOOK_LOG, paths.DASHBOARD_LOG):
        return
    try:
        if not gate(root).on:
            return
        ledger_fd = paths.open_ledger(root)
    except Exception:
        return
    try:
        line = ("%s %s\n" % (clock.stamp(), text)).encode("ascii")
        try:
            size = os.stat(name, dir_fd=ledger_fd, follow_symlinks=False).st_size
        except FileNotFoundError:
            size = 0
        if size + len(line) > LOG_CAP:
            os.replace(name, name + OLDER, src_dir_fd=ledger_fd, dst_dir_fd=ledger_fd)
        fd = paths.open_in(ledger_fd, name, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except Exception:
        pass
    finally:
        os.close(ledger_fd)
