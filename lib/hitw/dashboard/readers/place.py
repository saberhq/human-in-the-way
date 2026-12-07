"""Where Claude Code keeps a session's record, and how one is opened: a recorded path of an exact shape, walked from a
descriptor on its projects folder one part at a time, never through a link and never waiting on a pipe."""
from __future__ import annotations

import errno
import fcntl
import os
import re
import stat
from typing import Optional, Tuple

PROJECTS = "projects"
SUBAGENTS = "subagents"
WORKFLOWS = "workflows"
CONFIG_FILE = ".claude.json"
CONFIG_ENV = "CLAUDE_CONFIG_DIR"
CONFIG_MAX = 64 << 20

_SLUG = re.compile(r"[A-Za-z0-9._-]{1,255}")
_WORKFLOW = re.compile(r"[A-Za-z0-9._-]{1,128}")
_AGENT = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

# Why a record was not opened. Fixed words.
BAD_SHAPE = "bad-shape"
NOT_PROJECTS = "not-projects"
ELSEWHERE = "elsewhere"
OPEN_TO_OTHERS = "open-to-others"
NOT_YOURS = "not-yours"
LINK = "a-link"
MISSING = "missing"
NOT_A_FILE = "not-a-file"
MANY_NAMES = "many-names"
UNREADABLE = "unreadable"
TOO_LARGE = "too-large"


class Refused(Exception):
    """A record that is not opened; `reason` is one fixed word."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def owner() -> int:
    """The person's user id: every folder walked and every file opened must be theirs."""
    return os.getuid()


def _plain_part(part: str, pattern) -> bool:
    return pattern.fullmatch(part) is not None and part.strip(".") != ""


def shape(path: object, sid: str, agent: str) -> Optional[Tuple[str, Tuple[str, ...]]]:
    """The projects folder and the parts below it, when `path` has one of the exact shapes for this session's record
    (`agent` "") or this helper's; None otherwise. Only text is looked at."""
    if not isinstance(path, str) or not path.startswith("/") or "\x00" in path or not _SID.fullmatch(sid or ""):
        return None
    parts = path.split("/")[1:]
    if any(part in ("", ".", "..") for part in parts):
        return None
    if agent == "":
        if parts[-1:] != [sid + ".jsonl"]:
            return None
        below = 2
    else:
        if not _AGENT.fullmatch(agent) or parts[-1:] != ["agent-%s.jsonl" % agent]:
            return None
        if parts[-3:-1] == [sid, SUBAGENTS]:
            below = 4
        elif len(parts) >= 6 and parts[-5:-2] == [sid, SUBAGENTS, WORKFLOWS] and _plain_part(parts[-2], _WORKFLOW):
            below = 6
        else:
            return None
    if len(parts) < below + 1 or parts[-below - 1] != PROJECTS or not _plain_part(parts[-below], _SLUG):
        return None
    return "/" + "/".join(parts[:-below]), tuple(parts[-below:])


_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


def _open(name: str, flags: int, dir_fd: Optional[int]) -> int:
    try:
        return os.open(name, flags, dir_fd=dir_fd)
    except FileNotFoundError:
        raise Refused(MISSING) from None
    except OSError as err:
        raise Refused(LINK if err.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK) else UNREADABLE) from None


def _folder(fd: int) -> int:
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != owner():
        os.close(fd)
        raise Refused(NOT_YOURS)
    return fd


def _file(fd: int, limit: Optional[int] = None) -> int:
    info = os.fstat(fd)
    reason = None
    if not stat.S_ISREG(info.st_mode):
        reason = NOT_A_FILE
    elif info.st_uid != owner():
        reason = NOT_YOURS
    elif info.st_nlink != 1:
        reason = MANY_NAMES
    elif limit is not None and info.st_size > limit:
        reason = TOO_LARGE
    if reason is not None:
        os.close(fd)
        raise Refused(reason)
    fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) & ~os.O_NONBLOCK)
    return fd


def open_projects(projects: str) -> int:
    """A descriptor on Claude Code's projects folder: named `projects`, the person's, not writable by others."""
    if os.path.basename(projects) != PROJECTS:
        raise Refused(NOT_PROJECTS)
    fd = _folder(_open(projects, _DIR_FLAGS, None))
    if os.fstat(fd).st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        os.close(fd)
        raise Refused(OPEN_TO_OTHERS)
    return fd


def open_record(path: object, sid: str, agent: str = "") -> int:
    """A descriptor on a recorded session's (`agent` "") or helper's record. Raises Refused; the caller closes it."""
    found = shape(path, sid, agent)
    if found is None:
        raise Refused(BAD_SHAPE)
    projects, parts = found
    fd = open_projects(projects)
    try:
        for part in parts[:-1]:
            inner = _folder(_open(part, _DIR_FLAGS, fd))
            os.close(fd)
            fd = inner
        return _file(_open(parts[-1], _FILE_FLAGS, fd))
    finally:
        os.close(fd)


def projects_of(path: object, sid: str, agent: str = "") -> Optional[str]:
    """The projects folder a recorded path names, when its shape is exact."""
    found = shape(path, sid, agent)
    return found[0] if found else None


def config_folder() -> str:
    """The folder that holds Claude Code's settings file: `$CLAUDE_CONFIG_DIR` when it is set, else the home folder."""
    named = os.environ.get(CONFIG_ENV, "")
    folder = os.path.expanduser(named) if named else os.path.expanduser("~")
    if not os.path.isabs(folder) or "\x00" in folder:
        raise Refused(BAD_SHAPE)
    return folder


def own_projects() -> str:
    """The projects folder that goes with the settings file: `$CLAUDE_CONFIG_DIR/projects` when that is set, else
    `~/.claude/projects`."""
    folder = config_folder()
    return os.path.join(folder, PROJECTS) if os.environ.get(CONFIG_ENV, "") else os.path.join(folder, ".claude", PROJECTS)


def open_config(projects: str) -> int:
    """A descriptor on Claude Code's settings file, once the projects folder passes its checks and is the one that
    goes with that file: `$CLAUDE_CONFIG_DIR/.claude.json` when that is set, whatever folder it names, else
    `~/.claude.json`. Records kept under another folder say nothing about this file's account. Raises Refused."""
    fd = open_projects(projects)
    try:
        try:
            own = os.path.samestat(os.fstat(fd), os.stat(own_projects()))
        except OSError:
            own = False
    finally:
        os.close(fd)
    if not own:
        raise Refused(ELSEWHERE)
    base = _folder(_open(config_folder(), _DIR_FLAGS & ~os.O_NOFOLLOW, None))
    try:
        return _file(_open(CONFIG_FILE, _FILE_FLAGS, base), CONFIG_MAX)
    finally:
        os.close(base)
