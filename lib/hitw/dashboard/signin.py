"""The browsers a dashboard on a fixed port keeps signed in across its restarts: `.ledger/signin.local.json`, marked
with the turn-on's key and bound to the port. It holds, per browser, the SHA-256 of its cookie and of its token and the
time the pair ends, by the real clock; never a secret."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
import time
from dataclasses import dataclass
from typing import List, Optional

from .. import paths, store

VERSION = 1
# A remembered sign-in ends this long after it was made, and is not renewed by use.
DAYS = 30
SECONDS = DAYS * 86400
# How many browsers are signed in at once; a further sign-in drops the oldest.
MOST = 4
FILE_MAX = 8192
MARK = "mark"
_HEX = frozenset("0123456789abcdef")


@dataclass(frozen=True)
class Browser:
    """One signed-in browser: the SHA-256 of its cookie and of its token, as hexadecimal, and when it ends (seconds
    since the epoch by the real clock; None while it lasts only as long as the server)."""

    cookie: str
    token: str
    ends: Optional[int] = None

    def live(self, now: float) -> bool:
        return self.ends is None or now < self.ends


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", "surrogateescape")).hexdigest()


def same(given: Optional[str], stored: str) -> bool:
    """True when a secret a browser sent hashes to a stored hash."""
    if not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(digest(given), stored)


def now() -> float:
    """The real clock: a pinned test clock never extends a sign-in."""
    return time.time()


def _sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def _body(port: int, browsers: List[Browser]) -> dict:
    return {"v": VERSION, "port": port,
            "browsers": [{"cookie": b.cookie, "token": b.token, "ends": b.ends} for b in browsers]}


def read(root: os.PathLike, key: Optional[bytes], port: int) -> List[Browser]:
    """The remembered browsers still in their time, for this port, under a true mark; none otherwise."""
    if not key:
        return []
    try:
        ledger = paths.open_ledger(root)
    except paths.Refused:
        return []
    try:
        raw = paths.read_in(ledger, paths.SIGNIN, FILE_MAX + 1)
    except paths.Refused:
        return []
    finally:
        os.close(ledger)
    if raw is None or len(raw) > FILE_MAX:
        return []
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return []
    if not isinstance(value, dict) or set(value) != {"v", "port", "browsers", MARK}:
        return []
    if value["v"] != VERSION or value["port"] != port or isinstance(value["port"], bool):
        return []
    signed = dict(value)
    signed[store.MAC] = signed.pop(MARK)
    if not store.true_mark(key, paths.SIGNIN, signed):
        return []
    listed = value["browsers"]
    if not isinstance(listed, list):
        return []
    found = []
    at = now()
    for item in listed[:MOST]:
        if not isinstance(item, dict) or set(item) != {"cookie", "token", "ends"}:
            continue
        ends = item["ends"]
        if not (_sha(item["cookie"]) and _sha(item["token"])) or not isinstance(ends, int) or isinstance(ends, bool):
            continue
        if ends > at + SECONDS or ends <= at:
            continue
        found.append(Browser(item["cookie"], item["token"], ends))
    return found


def write(root: os.PathLike, key: bytes, port: int, browsers: List[Browser]) -> None:
    """Replace the file in one step, mode 0600, with the browsers that end; raises paths.Refused or OSError."""
    kept = [b for b in browsers if b.ends is not None][-MOST:]
    body = _body(port, kept)
    body[MARK] = store.make_mark(key, paths.SIGNIN, body)
    text = json.dumps(body, indent=1) + "\n"
    ledger = paths.open_ledger(root)
    try:
        paths.write_new(ledger, paths.SIGNIN_NEW, text)
        os.replace(paths.SIGNIN_NEW, paths.SIGNIN, src_dir_fd=ledger, dst_dir_fd=ledger)
    finally:
        os.close(ledger)


def delete(root: os.PathLike, dry_run: bool = False) -> List[str]:
    """Delete the file and its half-written copy, each only while it is a plain file; the names that went."""
    try:
        ledger = paths.open_ledger(root)
    except paths.Refused:
        return []
    gone = []
    try:
        for name in (paths.SIGNIN, paths.SIGNIN_NEW):
            info = paths.present(ledger, name)
            if info is None or not stat.S_ISREG(info.st_mode):
                continue
            if dry_run or paths.drop(ledger, name):
                gone.append(name)
    finally:
        os.close(ledger)
    return gone
