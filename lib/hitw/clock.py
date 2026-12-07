"""The one clock. Every time the kit stores or compares comes through here."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Optional

from . import brand

PIN = brand.ENV_PREFIX + "NOW"


def parse(text: object) -> Optional[datetime]:
    """An ISO time with an offset as a datetime, or None when it is anything else."""
    if not isinstance(text, str) or not text or len(text) > 40:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return None
    return value


def now() -> datetime:
    """The current time with its offset, to the second. A test pins it with the PIN variable."""
    pinned = parse(os.environ.get(PIN))
    if pinned is not None:
        return pinned.replace(microsecond=0)
    return datetime.now(timezone.utc).astimezone().replace(microsecond=0)


def iso(value: datetime) -> str:
    """The stored form of a time: ISO, to the second, with its offset."""
    return value.replace(microsecond=0).isoformat(timespec="seconds")


def stamp() -> str:
    """The current time in its stored form."""
    return iso(now())


def age_seconds(then: object, at: Optional[datetime] = None) -> Optional[int]:
    """Whole seconds from a stored time to `at` (now by default), never negative; None for an unreadable time."""
    start = then if isinstance(then, datetime) else parse(then)
    if start is None:
        return None
    end = at if at is not None else now()
    return max(0, int((end - start).total_seconds()))
