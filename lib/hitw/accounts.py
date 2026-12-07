"""The other people's accounts on this machine, counted by the kit itself: on macOS from the directory's list of users
and the Guest account's switch, on Linux from `/etc/passwd`. Accounts of a directory service are not seen."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

# The programs and files read, by full path.
DSCL = "/usr/bin/dscl"
LOGINWINDOW = "/Library/Preferences/com.apple.loginwindow.plist"
USERS_FILE = "/etc/passwd"
DSCL_SECONDS = 5.0
READ_MAX = 4 * 1024 * 1024
# The lowest id of a person's account.
MAC_FIRST = 501
LINUX_FIRST = 1000
# Login shells that mean the account cannot log in.
NO_LOGIN = ("nologin", "false", "sync", "shutdown", "halt")
GUEST_KEY = "GuestEnabled"


@dataclass(frozen=True)
class Count:
    """The other accounts found: `others` is None when they could not be counted; `guest` is whether the Guest
    account is on (counted in `others`)."""

    others: Optional[int]
    guest: bool = False


def _mac_ids(text: str) -> Optional[list]:
    """The ids of `dscl . -list /Users UniqueID`'s lines, or None when a line is not a name and a number."""
    ids = []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if len(parts) < 2 or not parts[-1].lstrip("-").isdigit():
            return None
        ids.append(int(parts[-1]))
    return ids


def _guest_on() -> bool:
    try:
        with open(LOGINWINDOW, "rb") as handle:
            value = plistlib.loads(handle.read(READ_MAX))
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False
    return isinstance(value, dict) and value.get(GUEST_KEY) is True


def count_mac(uid: Optional[int] = None) -> Count:
    own = os.getuid() if uid is None else uid
    try:
        done = subprocess.run([DSCL, ".", "-list", "/Users", "UniqueID"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=DSCL_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return Count(None)
    ids = _mac_ids(done.stdout.decode("utf-8", "replace")) if done.returncode == 0 else None
    if not ids:
        return Count(None)
    guest = _guest_on()
    others = len({one for one in ids if one >= MAC_FIRST and one != own})
    return Count(others + (1 if guest else 0), guest)


def count_linux(uid: Optional[int] = None) -> Count:
    own = os.getuid() if uid is None else uid
    try:
        with open(USERS_FILE, "rb") as handle:
            text = handle.read(READ_MAX).decode("utf-8", "replace")
    except OSError:
        return Count(None)
    found = set()
    for line in text.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        number, shell = int(fields[2]), fields[6].strip()
        if number < LINUX_FIRST or number == own or not shell or shell.rsplit("/", 1)[-1] in NO_LOGIN:
            continue
        found.add(number)
    return Count(len(found))


def count(uid: Optional[int] = None) -> Count:
    """The other accounts of this machine."""
    if sys.platform == "darwin":
        return count_mac(uid)
    if sys.platform.startswith("linux"):
        return count_linux(uid)
    return Count(None)


def sentence(found: Count) -> str:
    """One line on what was found, with the limits of the count."""
    if found.others is None:
        return "other accounts: could not be counted, so the kit treats this machine as shared"
    guest = "; the Guest account is on and counted" if found.guest else ""
    return ("other accounts: %d%s (accounts of a directory service are not seen, and programs of system accounts "
            "can bind a port too)" % (found.others, guest))
