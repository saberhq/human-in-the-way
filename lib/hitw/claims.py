"""The writers for claims: who took a task, who handed it back, and who owns it now."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from . import fold, refs, store

FILE = "claims.jsonl"
VIAS = ("pick-up", "cli")

# Why nothing was written. Fixed words.
BAD_TASK = "bad-task"
BAD_VIA = "bad-via"
UNKNOWN_SESSION = "unknown-session"
ALREADY_HELD = "already-held"
NOT_HELD = "not-held"
NOT_REOPENABLE = "not-reopenable"
RETIRED = "retired"


@dataclass(frozen=True)
class Claimed:
    """What a claim did. `others` are the short ids of other live claims on the task (a co-claim when not empty)."""

    wrote: bool
    why: Optional[str] = None
    others: List[str] = field(default_factory=list)


def claim(ledger: store.Ledger, sid: str, task: str, via: str = "cli") -> Claimed:
    """Record that this session takes the task. A second session's claim is recorded too, never refused."""
    if not refs.is_task(task):
        return Claimed(False, BAD_TASK)
    if via not in VIAS:
        return Claimed(False, BAD_VIA)
    with ledger.lock():
        pic = fold.load(ledger)
        short = pic.short_id(sid)
        if short is None:
            return Claimed(False, UNKNOWN_SESSION)
        others = [holder for holder in [pic.owner(task)] + pic.holders(task) if holder and holder != short]
        if pic.holds(sid, task):
            return Claimed(False, ALREADY_HELD, others)
        ledger.append(FILE, "claim", short, sid, {"task": task, "via": via})
        return Claimed(True, None, others)


def release(ledger: store.Ledger, sid: str, task: str) -> store.Result:
    """Hand the task back after a `returned` block: only this session's own live claim."""
    if not refs.is_task(task):
        return store.Result(False, BAD_TASK)
    with ledger.lock():
        pic = fold.load(ledger)
        if not pic.holds(sid, task):
            return store.Result(False, NOT_HELD)
        ledger.append(FILE, "release", pic.short_id(sid), sid, {"task": task, "via": "returned"})
        return store.Result(True)


def reopen(ledger: store.Ledger, sid: str, task: str, retired: bool = False) -> store.Result:
    """Take the task back when the last claims line about it is this session's own release and it is not retired."""
    if not refs.is_task(task):
        return store.Result(False, BAD_TASK)
    if retired:
        return store.Result(False, RETIRED)
    with ledger.lock():
        pic = fold.load(ledger)
        last = pic.last_claim_event(task)
        if last is None or last["event"] != "release" or last["sid"] != sid or pic.short_id(sid) is None:
            return store.Result(False, NOT_REOPENABLE)
        ledger.append(FILE, "claim", pic.short_id(sid), sid, {"task": task, "via": "reopen"})
        return store.Result(True)


def owner(source, task: str) -> Optional[str]:
    """The short id of the task's owner, from a Ledger or a project's root."""
    return fold.load(source).owner(task)
