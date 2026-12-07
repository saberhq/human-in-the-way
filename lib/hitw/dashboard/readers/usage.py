"""The plan's usage as Claude Code last stored it: one key of its settings file, shown only while the account it names
is the file's own, with its age taken from the time the key carries itself. The kit never asks for a fresh reading."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Optional, Tuple

from ... import clock
from . import records

KEY = "cachedUsageUtilization"
ACCOUNT = "oauthAccount"
ACCOUNT_ID = "accountUuid"
READ_MAX = 64 << 20


def read(fd: int) -> Optional[dict]:
    """The usage cell from an open settings file; None when the key is absent, holds nothing to show, or names
    another account than the file's own."""
    chunks, left = [], READ_MAX
    while left > 0:
        chunk = os.read(fd, min(left, 1 << 20))
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    cache, account = _only_keys(b"".join(chunks))
    return derive(cache) if same_account(cache, account) else None


def _only_keys(data: bytes) -> Tuple[object, object]:
    """The usage key and the account's id beside it, parsed; nothing else of the file leaves this function."""
    try:
        whole = json.loads(data.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(whole, dict):
        return None, None
    held = whole.get(ACCOUNT)
    return whole.get(KEY), held.get(ACCOUNT_ID) if isinstance(held, dict) else None


def same_account(cache: object, account: object) -> bool:
    """True when the stored usage names no account, or names the one the file's own account id is."""
    named = cache.get(ACCOUNT_ID) if isinstance(cache, dict) else None
    if named is None:
        return True
    return isinstance(named, str) and isinstance(account, str) and named == account


def _pct(value: object) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return round(max(0.0, min(float(value), 1000.0)), 1)


def _window(value: object, now: datetime) -> Optional[dict]:
    if not isinstance(value, dict):
        return None
    pct = _pct(value.get("utilization", value.get("percent")))
    if pct is None:
        return None
    resets = clock.parse(value.get("resets_at")) if isinstance(value.get("resets_at"), str) else None
    return {"pct": 0.0 if resets is not None and resets <= now else pct,
            "resets": clock.iso(resets) if resets is not None else None}


def derive(cache: object, now: Optional[datetime] = None) -> Optional[dict]:
    """The footer's usage from the stored key's value."""
    if not isinstance(cache, dict) or not isinstance(cache.get("utilization"), dict):
        return None
    now = now or clock.now()
    held = cache["utilization"]
    fetched = cache.get("fetchedAtMs")
    at = None
    if isinstance(fetched, (int, float)) and not isinstance(fetched, bool) and 0 < fetched < 1e14:
        at = datetime.fromtimestamp(fetched / 1000, timezone.utc)
    out = {"as_of": clock.iso(at) if at else None,
           "age_min": max(0, round((now - at).total_seconds() / 60)) if at else None,
           "five_hour": _window(held.get("five_hour"), now), "seven_day": _window(held.get("seven_day"), now),
           "scoped": [], "extra": None, "surfaces": []}
    for limit in records._list(held.get("limits"))[:20]:
        name = records.one_line(records._dict(records._dict(records._dict(limit).get("scope")).get("model"))
                                .get("display_name"), 40)
        window = _window(limit, now) if name else None
        if window:
            out["scoped"].append(dict(name=name, **window))
    extra = held.get("extra_usage")
    if isinstance(extra, dict) and extra.get("is_enabled") is True:
        places = extra.get("decimal_places")
        places = places if isinstance(places, int) and not isinstance(places, bool) and 0 <= places <= 6 else 2
        limit, used = extra.get("monthly_limit"), extra.get("used_credits") or 0
        if _pct(limit) and _pct(used) is not None:
            out["extra"] = {"used": round(used / 10 ** places, 2), "limit": round(limit / 10 ** places, 2),
                            "currency": records.one_line(extra.get("currency"), 8),
                            "pct": _pct(extra.get("utilization")) or 0.0}
    breakdown = held.get("seven_day_breakdown")
    for row in records._list(records._dict(breakdown).get("rows"))[:20]:
        name, pct = records.one_line(records._dict(row).get("display_name"), 40), _pct(records._dict(row).get("percent"))
        if name and pct:
            out["surfaces"].append({"name": name, "pct": pct})
    return out if (out["five_hour"] or out["seven_day"]) else None
