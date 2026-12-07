"""What the dashboard remembers between launches: `.ledger/prefs.local.json`, a few named strings of this machine,
marked with the turn-on's key. Only the dashboard's server reads or writes it; a value is never looked inside, logged
or printed."""
from __future__ import annotations

import html
import json
import os
import re
import stat
from typing import Dict, Optional, Tuple

from .. import paths, store

VERSION = 1
NAMES_MAX = 64
VALUE_MAX = 8192
BYTES_MAX = 65536
FILE_MAX = 131072
_NAME = re.compile(r"[a-z][a-z0-9._-]{0,63}")

MARK = "mark"
# Why a write is refused, and the one word the log takes when a stored file did not pass whole or carries no true
# mark. Fixed words.
BAD_PREF = "bad-pref"
PREFS_FULL = "prefs-full"
DAMAGED = "prefs-damaged"
UNMARKED = "prefs-unmarked"
# A file whose `v` is higher than VERSION: a newer kit wrote it. It is read as empty and never written over.
NEWER = "newer"
# A folder or anything else that is neither a file nor a link stands at the file's name or at its temporary name.
BLOCKED = "prefs-blocked"


class Refused(Exception):
    """A write that cannot be made; `code` is BAD_PREF, PREFS_FULL, NEWER or BLOCKED."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _size(text: str) -> Optional[int]:
    """The length of `text` as UTF-8, or None when it holds a lone surrogate and has no such form."""
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        return None


def good_name(name: object) -> bool:
    return isinstance(name, str) and _NAME.fullmatch(name) is not None


def good_value(value: object) -> bool:
    return isinstance(value, str) and len(value) <= VALUE_MAX and not paths.surrogate(value)


def _fits(prefs: Dict[str, str]) -> bool:
    return len(prefs) <= NAMES_MAX and sum(_size(k) + _size(v) for k, v in prefs.items()) <= BYTES_MAX


def _mark(key: bytes, prefs: dict) -> str:
    return store.make_mark(key, paths.PREFS, {"v": VERSION, "prefs": prefs})


def read(ledger_fd: int, key: Optional[bytes]) -> Tuple[Dict[str, str], Optional[str]]:
    """The stored entries that pass, in the file's order, and the log word when a file that is there failed in part
    or whole, or a newer kit wrote it (None otherwise). A file without a true mark under `key` holds nothing; with no
    key nothing is opened."""
    if not key:
        return {}, None
    try:
        raw = paths.read_in(ledger_fd, paths.PREFS, FILE_MAX + 1)
    except paths.Refused:
        return {}, DAMAGED
    if raw is None:
        return {}, None
    if len(raw) > FILE_MAX:
        return {}, DAMAGED
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return {}, DAMAGED
    version = value.get("v") if isinstance(value, dict) else None
    if isinstance(version, int) and not isinstance(version, bool) and version > VERSION:
        return {}, NEWER
    if not isinstance(value, dict) or set(value) != {"v", "prefs", MARK} or value["v"] != VERSION \
            or not isinstance(value["prefs"], dict):
        return {}, DAMAGED
    signed = {"v": VERSION, "prefs": value["prefs"], store.MAC: value[MARK]}
    if not store.true_mark(key, paths.PREFS, signed):
        return {}, UNMARKED
    kept: Dict[str, str] = {}
    used = 0
    for name, text in value["prefs"].items():
        if not good_name(name) or not good_value(text) or len(kept) >= NAMES_MAX:
            continue
        size = _size(name) + _size(text)
        if used + size > BYTES_MAX:
            continue
        kept[name] = text
        used += size
    return kept, (DAMAGED if len(kept) != len(value["prefs"]) else None)


def answer(prefs: Dict[str, str]) -> dict:
    return {"v": VERSION, "prefs": prefs}


def put(ledger_fd: int, key: bytes, name: object, value: object) -> Optional[str]:
    """Set one name, or remove it with an empty value, and replace the file in one step, marked under `key`. The
    caller holds the lock. Returns the read's fixed word when the stored file did not pass whole, so that the caller
    logs it; raises Refused, or paths.Refused when the new file cannot be opened as a plain file of the user's."""
    if not good_name(name) or not good_value(value):
        raise Refused(BAD_PREF)
    _not_blocked(ledger_fd)
    prefs, word = read(ledger_fd, key)
    if word == NEWER:
        raise Refused(NEWER)
    if value:
        prefs[name] = value
        if not _fits(prefs):
            raise Refused(PREFS_FULL)
    elif name in prefs:
        del prefs[name]
    else:
        return word
    stored = dict(answer(prefs), **{MARK: _mark(key, prefs)})
    text = json.dumps(stored, ensure_ascii=False, indent=1) + "\n"
    if len(text.encode("utf-8")) > FILE_MAX:
        # Past what `read` takes back the whole file would read as nothing.
        raise Refused(PREFS_FULL)
    _write(ledger_fd, text)
    return word


def _not_blocked(ledger_fd: int) -> None:
    """Refused(BLOCKED) when the file or its temporary name is held by anything but a plain file or a link."""
    for name in (paths.PREFS, paths.PREFS_NEW):
        try:
            info = os.stat(name, dir_fd=ledger_fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        except OSError:
            raise Refused(BLOCKED) from None
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            raise Refused(BLOCKED)


def _write(ledger_fd: int, text: str) -> None:
    try:
        os.unlink(paths.PREFS_NEW, dir_fd=ledger_fd)
    except FileNotFoundError:
        pass
    except OSError:
        raise Refused(BLOCKED) from None
    fd = paths.open_in(ledger_fd, paths.PREFS_NEW, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        os.fchmod(fd, paths.FILE_MODE)
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)
    try:
        os.replace(paths.PREFS_NEW, paths.PREFS, src_dir_fd=ledger_fd, dst_dir_fd=ledger_fd)
    except OSError:
        try:
            os.unlink(paths.PREFS_NEW, dir_fd=ledger_fd)
        except OSError:
            pass
        raise Refused(BLOCKED) from None


def hand_over(prefs: Dict[str, str]) -> str:
    """The entries as the sign-in page's attribute holds them: JSON in ASCII only, its markup characters escaped."""
    return html.escape(json.dumps(prefs, ensure_ascii=True), quote=True)
