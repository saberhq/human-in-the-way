"""Where things are, and the checks a path must pass before the kit touches it.

A project's records folder may have come with a clone, so nothing in it is trusted:
it is opened without following a link, and it must belong to the user who runs the kit.
"""
from __future__ import annotations

import errno
import fcntl
import os
import re
import stat
from pathlib import Path, PurePosixPath
from typing import Mapping, Optional

LEDGER = ".ledger"
GITIGNORE = ".gitignore"
CONFIG = "config.json"
MANIFEST = "manifest.json"
LOCAL = "config.local.json"
# What the dashboard remembers on this machine, and the name it is written under before it replaces the file.
PREFS = "prefs.local.json"
PREFS_NEW = ".prefs.local.json.new"
# The browsers a dashboard on a fixed port keeps signed in, and the name it is written under before it replaces it.
SIGNIN = "signin.local.json"
SIGNIN_NEW = ".signin.local.json.new"
LOCK = "lock"
HOOK_LOG = "hook.log"
DASHBOARD_LOG = "dashboard.log"
RUN = "run"
# Files of `.ledger/run/`: the server's own, and the requests the tool and the hook leave for it.
RUN_PORT = "port"
RUN_LAUNCH = "launch.html"
RUN_STOP = "stop"
RUN_READY = "ready"
RUN_REFUSED = "refused"
RUN_RESTART = "restart"
RUN_RESTARTED = "restarted"
RUN_STARTS = "starts"
RUN_OPEN = "open"
RUN_SIGNOUT = "signout"
RUN_CHOICES = "choices"

RECORDS = ("asks.jsonl", "status.jsonl", "claims.jsonl", "sessions.jsonl", "helpers.jsonl")
# Where a tidy moves the lines the picture no longer needs; nothing reads them back. NEW names a file being replaced.
ARCHIVES = {"status.jsonl": "status.archive.jsonl", "helpers.jsonl": "helpers.archive.jsonl"}
NEW = ".new"
BUSY = "busy-"
TRAVELS = (GITIGNORE, CONFIG, MANIFEST)
RULES_FILES = ("CLAUDE.md", "AGENTS.md")
GITIGNORE_TEXT = "*\n!.gitignore\n!config.json\n!manifest.json\n"

DIR_MODE = 0o700
FILE_MODE = 0o600
MAX_REL = 512

# Why the kit refused a folder or a file. Fixed words: they are shown to people and to sessions.
MISSING = "missing"
LINK = "a-link"
NOT_YOURS = "not-yours"
NOT_A_FOLDER = "not-a-folder"
NOT_A_FILE = "not-a-file"
BAD_NAME = "bad-name"
UNREADABLE = "unreadable"
MANY_NAMES = "many-names"
TOO_LARGE = "too-large"

# A code point JSON can carry as an escape and no text encoding can write: half of a UTF-16 pair, on its own.
_SURROGATE = re.compile("[\ud800-\udfff]")


class Refused(Exception):
    """The kit will not use this folder or file. `reason` is one of the fixed words above."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def surrogate(value: object) -> bool:
    """True when a string, or any key or string inside a dict or list at any depth, holds a code point from U+D800
    to U+DFFF: a value read from JSON the kit did not just write that nothing can encode or print."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if _SURROGATE.search(item):
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return False


def plugin_root() -> Path:
    """The plugin's own folder, found from this file."""
    return Path(__file__).resolve().parent.parent.parent


def _mine(info: os.stat_result) -> bool:
    return info.st_uid == os.getuid()


def plain_dir(path: os.PathLike) -> bool:
    """True for a real folder (never a link) that belongs to this user."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and _mine(info)


def plain_file(path: os.PathLike) -> bool:
    """True for a regular file (never a link) that belongs to this user."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and _mine(info)


def hook_root(environ: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """The project a hook runs for: the folder Claude Code was started in."""
    env = os.environ if environ is None else environ
    text = env.get("CLAUDE_PROJECT_DIR") or ""
    if not text or "\x00" in text or not os.path.isabs(text):
        return None
    path = Path(text)
    return path if os.path.isdir(path) else None


def find_root(start: Optional[os.PathLike] = None) -> Optional[Path]:
    """The nearest folder at or above `start` that holds a records folder of this user's.

    The command-line tool uses it: Claude Code does not name the project in the Bash tool.
    """
    try:
        here = Path(os.getcwd() if start is None else start).resolve()
    except OSError:
        return None
    for folder in (here, *here.parents):
        if plain_dir(folder / LEDGER):
            return folder
    return None


def tool_root(environ: Optional[Mapping[str, str]] = None, start: Optional[os.PathLike] = None) -> Optional[Path]:
    """The project the command-line tool works on, or None when no records folder is found."""
    named = hook_root(environ)
    if named is not None and plain_dir(named / LEDGER):
        return named
    return find_root(start)


def inside(root: os.PathLike, rel: object, allow_root: bool = False) -> Optional[Path]:
    """The real path of `rel` under the project, or None when `rel` breaks a rule.

    The rules for every path read from a project's own files: relative, no `..`,
    and still inside the project after links are followed. A path it cannot resolve is refused, never raised.
    """
    if not isinstance(rel, str) or not rel or len(rel) > MAX_REL or surrogate(rel):
        return None
    if "\\" in rel or rel.startswith("~") or any(ord(c) < 32 or ord(c) == 127 for c in rel):
        return None
    pure = PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts:
        return None
    try:
        base = Path(root).resolve(strict=True)
        full = (base / pure).resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None
    if full == base:
        return full if allow_root else None
    if base not in full.parents:
        return None
    return full


def _flags(extra: int) -> int:
    return extra | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def open_ledger(root: os.PathLike) -> int:
    """A descriptor on the project's records folder. Raises Refused; the caller closes it."""
    path = os.path.join(os.fspath(root), LEDGER)
    try:
        before = os.lstat(path)
    except FileNotFoundError:
        raise Refused(MISSING) from None
    except OSError:
        raise Refused(UNREADABLE) from None
    if stat.S_ISLNK(before.st_mode):
        raise Refused(LINK)
    if not stat.S_ISDIR(before.st_mode):
        raise Refused(NOT_A_FOLDER)
    try:
        fd = os.open(path, _flags(os.O_RDONLY | os.O_DIRECTORY))
    except OSError as err:
        raise Refused(LINK if err.errno in (errno.ELOOP, errno.ENOTDIR) else UNREADABLE) from None
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or not _mine(info):
        os.close(fd)
        raise Refused(NOT_YOURS if stat.S_ISDIR(info.st_mode) else NOT_A_FOLDER)
    return fd


def open_in(ledger_fd: int, name: str, flags: int = os.O_RDONLY, mode: int = FILE_MODE) -> int:
    """Open one file of the records folder by its name: never through a link, never waiting on a pipe,
    never a file with a second name elsewhere. Raises Refused."""
    if not name or "/" in name or "\x00" in name or name in (".", ".."):
        raise Refused(BAD_NAME)
    try:
        fd = os.open(name, _flags(flags | os.O_NONBLOCK), mode, dir_fd=ledger_fd)
    except FileNotFoundError:
        raise Refused(MISSING) from None
    except OSError as err:
        raise Refused(LINK if err.errno in (errno.ELOOP, errno.EMLINK) else UNREADABLE) from None
    info = os.fstat(fd)
    reason = None
    if not stat.S_ISREG(info.st_mode):
        reason = NOT_A_FILE
    elif not _mine(info):
        reason = NOT_YOURS
    elif info.st_nlink != 1:
        reason = MANY_NAMES
    if reason is not None:
        os.close(fd)
        raise Refused(reason)
    fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) & ~os.O_NONBLOCK)
    return fd


def read_in(ledger_fd: int, name: str, limit: int) -> Optional[bytes]:
    """The bytes of one file of the records folder, `limit` at most; None when it is absent."""
    try:
        fd = open_in(ledger_fd, name)
    except Refused as why:
        if why.reason == MISSING:
            return None
        raise
    try:
        chunks = []
        left = limit
        while left > 0:
            chunk = os.read(fd, min(left, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def open_checked(base: os.PathLike, rel: str, limit: Optional[int] = None) -> int:
    """Open the file at `rel` under the folder `base` part by part, never through a link, and return its descriptor.

    `base` and `rel` name a path already checked and resolved: a part that has become a link since, a file that is
    not a plain file of this user's, or one larger than `limit` bytes, is refused. The caller closes the descriptor.
    """
    parts = [part for part in PurePosixPath(rel).parts if part not in ("", ".")]
    if not parts or ".." in parts or PurePosixPath(rel).is_absolute():
        raise Refused(BAD_NAME)
    folder_flags = _flags(os.O_RDONLY | os.O_DIRECTORY | os.O_NONBLOCK)
    try:
        fd = os.open(os.fspath(base), folder_flags)
    except OSError:
        raise Refused(UNREADABLE) from None
    try:
        for part in parts[:-1]:
            try:
                inner = os.open(part, folder_flags, dir_fd=fd)
            except FileNotFoundError:
                raise Refused(MISSING) from None
            except OSError as err:
                raise Refused(LINK if err.errno in (errno.ELOOP, errno.ENOTDIR) else UNREADABLE) from None
            os.close(fd)
            fd = inner
        try:
            last = os.open(parts[-1], _flags(os.O_RDONLY | os.O_NONBLOCK), dir_fd=fd)
        except FileNotFoundError:
            raise Refused(MISSING) from None
        except OSError as err:
            raise Refused(LINK if err.errno in (errno.ELOOP, errno.ENOTDIR) else UNREADABLE) from None
    finally:
        os.close(fd)
    info = os.fstat(last)
    reason = None
    if not stat.S_ISREG(info.st_mode):
        reason = NOT_A_FILE
    elif not _mine(info):
        reason = NOT_YOURS
    elif limit is not None and info.st_size > limit:
        reason = TOO_LARGE
    if reason is not None:
        os.close(last)
        raise Refused(reason)
    fcntl.fcntl(last, fcntl.F_SETFL, fcntl.fcntl(last, fcntl.F_GETFL) & ~os.O_NONBLOCK)
    return last


def open_run(root: os.PathLike, make: bool = False) -> Optional[int]:
    """A descriptor on `.ledger/run/`, a real folder of the user's, made when asked; None otherwise. The caller
    closes it."""
    try:
        ledger = open_ledger(root)
    except Refused:
        return None
    try:
        if make:
            try:
                os.mkdir(RUN, DIR_MODE, dir_fd=ledger)
            except FileExistsError:
                pass
        fd = os.open(RUN, _flags(os.O_RDONLY | os.O_DIRECTORY), dir_fd=ledger)
    except OSError:
        return None
    finally:
        os.close(ledger)
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or not _mine(info):
        os.close(fd)
        return None
    if info.st_mode & 0o077:
        os.fchmod(fd, DIR_MODE)
    return fd


def present(dir_fd: int, name: str) -> Optional[os.stat_result]:
    """What stands at `name` in an open folder, never through a link; None when nothing does."""
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError:
        return None


def drop(dir_fd: int, name: str) -> bool:
    """Remove the file or link at `name` in an open folder; True when one went."""
    try:
        os.unlink(name, dir_fd=dir_fd)
        return True
    except OSError:
        return False


def write_new(dir_fd: int, name: str, text: str) -> None:
    """Write `name` anew in an open folder, mode 0600, never through a link: what stood there is removed first.
    Raises Refused or OSError."""
    drop(dir_fd, name)
    fd = open_in(dir_fd, name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        os.fchmod(fd, FILE_MODE)
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def held(dir_fd: int, name: str) -> bool:
    """True when another process holds the lock of the plain file `name` in an open folder."""
    try:
        fd = open_in(dir_fd, name, os.O_RDONLY)
    except Refused:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)
    return False


def read_fd(fd: int, limit: int) -> bytes:
    """Up to `limit` + 1 bytes from an open descriptor, so that a caller can tell a file past its limit."""
    chunks, left = [], limit + 1
    while left > 0:
        chunk = os.read(fd, min(left, 1 << 20))
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)
