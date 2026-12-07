"""The writers for questions: open, answer, close and put off. Three separate functions write for the person, for the
dashboard only: the answer, the close and the put-off."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from . import clock, fold, refs, statusblock, store

FILE = "asks.jsonl"
# The longest the person may put a question off, in hours (30 days).
DEFER_HOURS = 720

# Why nothing was written. Fixed words.
DUPLICATE = "duplicate"
UNKNOWN_ASK = "unknown-ask"
CLOSED = "closed"
NOT_YOURS = "not-yours"
EMPTY_ANSWER = "empty-answer"
BAD_SESSION = "bad-session"
NO_IDS_LEFT = "no-ids-left"
NO_SESSION = "no-session"
NO_KEY = "no-key"
BAD_HOURS = "bad-hours"


@dataclass(frozen=True)
class Asked:
    """What a question writer did. `id` names the question; on NOT_YOURS, `asker` and `owner` say whose it is."""

    wrote: bool
    why: Optional[str] = None
    id: Optional[str] = None
    asker: Optional[str] = None
    owner: Optional[str] = None


def _caller(pic: fold.Picture, sid: Optional[str]):
    """The short id to store for a caller; a caller with no session id stores none."""
    if sid is None:
        return True, None
    short = pic.short_for(sid)
    return short is not None, short


def open_ask(ledger: store.Ledger, sid: Optional[str], kind: str, question: str, rec: str = "",
             task: Optional[str] = None, blocking: bool = False) -> Asked:
    """Open a question; the id is minted under the lock. The same open words from the same session on the same task
    give back the open id and write nothing."""
    if kind not in statusblock.ASK_TYPES:
        return Asked(False, statusblock.UNKNOWN_ASK_TYPE)
    marked = "?" in (question or "")
    question = store.clean(question, store.QUESTION)
    rec = store.clean(rec, store.REC)
    if not question or (kind != "fyi" and not marked):
        return Asked(False, statusblock.QUESTION_NEEDS_A_MARK)
    if kind != "fyi" and not rec:
        return Asked(False, statusblock.QUESTION_NEEDS_A_REC)
    if task is not None and not refs.is_task(task):
        return Asked(False, statusblock.BAD_TASK)
    with ledger.lock():
        pic = fold.load(ledger)
        ok, short = _caller(pic, sid)
        if not ok:
            return Asked(False, BAD_SESSION)
        same = pic.open_duplicate(sid, task, question)
        if same is not None:
            return Asked(False, DUPLICATE, same)
        ask_id = pic.next_ask()
        if ask_id is None:
            return Asked(False, NO_IDS_LEFT)
        ledger.append(FILE, "open", short, sid, {
            "id": ask_id, "type": kind, "question": question, "rec": rec, "task": task,
            "blocking": bool(blocking) and kind != "fyi",
        })
        return Asked(True, None, ask_id)


def answer(ledger: store.Ledger, sid: Optional[str], ask_id: str, text: str, relayed: bool = True) -> Asked:
    """Record an answer from the session that asked (`may_relay`); `relayed` marks the person's words passed on from
    its chat. A caller with no session id is refused: the person answers on the dashboard. Where the turn-on holds no
    key nothing is written, since an unmarked relay never counts."""
    text = store.clean(text, store.ANSWER)
    if not text:
        return Asked(False, EMPTY_ANSWER, ask_id)
    with ledger.lock():
        pic = fold.load(ledger)
        found = pic.ask(ask_id) if refs.is_ask(ask_id) else None
        if found is None:
            return Asked(False, UNKNOWN_ASK, ask_id)
        if not found["open"]:
            return Asked(False, CLOSED, ask_id)
        if sid is None:
            return Asked(False, NO_SESSION, ask_id)
        if not may_relay(pic, sid, ask_id):
            return Asked(False, NOT_YOURS, ask_id, found["session"])
        ok, short = _caller(pic, sid)
        if not ok:
            return Asked(False, BAD_SESSION, ask_id)
        if not ledger.has_key:
            return Asked(False, NO_KEY, ask_id)
        # Marked, so that a relay is the asker's own only when this machine's tool wrote it.
        ledger.append(FILE, "answer", short, sid,
                      {"id": ask_id, "by": "session", "text": text, "relayed": bool(relayed)}, mark=True)
        return Asked(True, None, ask_id)


def may_relay(pic: fold.Picture, sid: Optional[str], ask_id: str) -> bool:
    """True for the session that asked, and only for it: who may record an answer."""
    if pic.ask(ask_id) is None or sid is None:
        return False
    return sid == pic.asker_sid(ask_id)


def may_close(pic: fold.Picture, sid: Optional[str], ask_id: str) -> bool:
    """True for the asker, the owner of the question's task, and a caller with no session id: who may close."""
    found = pic.ask(ask_id)
    if found is None:
        return False
    if sid is None:
        return True
    return sid == pic.asker_sid(ask_id) or (found["task"] is not None and sid == pic.owner_sid(found["task"]))


def close(ledger: store.Ledger, sid: Optional[str], ask_id: str, text: str = "") -> Asked:
    """Close a question, from its asker or its task's owner; anyone else is told whose it is."""
    text = store.clean(text, store.ANSWER)
    with ledger.lock():
        pic = fold.load(ledger)
        found = pic.ask(ask_id) if refs.is_ask(ask_id) else None
        if found is None:
            return Asked(False, UNKNOWN_ASK, ask_id)
        if not found["open"]:
            return Asked(False, CLOSED, ask_id)
        if not may_close(pic, sid, ask_id):
            return Asked(False, NOT_YOURS, ask_id, found["session"], pic.owner(found["task"]))
        ok, short = _caller(pic, sid)
        if not ok:
            return Asked(False, BAD_SESSION, ask_id)
        ledger.append(FILE, "close", short, sid, {"id": ask_id, "by": "session", "text": text})
        return Asked(True, None, ask_id)


def answer_for_person(ledger: store.Ledger, ask_id: str, text: str) -> Asked:
    """The dashboard's signed-in page only: the person's own answer."""
    text = store.clean(text, store.ANSWER)
    if not text:
        return Asked(False, EMPTY_ANSWER, ask_id)
    with ledger.lock():
        found = fold.load(ledger).ask(ask_id) if refs.is_ask(ask_id) else None
        if found is None:
            return Asked(False, UNKNOWN_ASK, ask_id)
        if not found["open"]:
            return Asked(False, CLOSED, ask_id)
        ledger.append_from_page("answer", ask_id, text)
        return Asked(True, None, ask_id)


def defer_for_person(ledger: store.Ledger, ask_id: str, hours: int) -> Asked:
    """The dashboard's signed-in page only: the person puts an open question off for `hours` (0 wakes it)."""
    if type(hours) is not int or not 0 <= hours <= DEFER_HOURS:
        return Asked(False, BAD_HOURS, ask_id)
    with ledger.lock():
        found = fold.load(ledger).ask(ask_id) if refs.is_ask(ask_id) else None
        if found is None:
            return Asked(False, UNKNOWN_ASK, ask_id)
        if not found["open"]:
            return Asked(False, CLOSED, ask_id)
        ledger.append_from_page("defer", ask_id, clock.iso(clock.now() + timedelta(hours=hours)))
        return Asked(True, None, ask_id)


def close_for_person(ledger: store.Ledger, ask_id: str, text: str = "") -> Asked:
    """The dashboard's signed-in page only: the person closes a question."""
    text = store.clean(text, store.ANSWER)
    with ledger.lock():
        found = fold.load(ledger).ask(ask_id) if refs.is_ask(ask_id) else None
        if found is None:
            return Asked(False, UNKNOWN_ASK, ask_id)
        if not found["open"]:
            return Asked(False, CLOSED, ask_id)
        ledger.append_from_page("close", ask_id, text)
        return Asked(True, None, ask_id)
