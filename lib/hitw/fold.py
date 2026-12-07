"""The current picture, folded in one place from the five record files. Nothing here writes.

Every text the picture returns is cleaned and cut again as it is read: a record file is input from anyone.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

from . import clock, paths, refs, statusblock, store

QUIET_SECONDS = 24 * 3600
# A session with no event for this long counts as ended: it holds no task and an answer no longer goes to it.
# Computed from its newest event and the picture's clock whenever it is asked; never stored.
SILENT_SECONDS = 30 * 24 * 3600
# A stored time more than this past the picture's clock is no event when the kit decides whether a session is silent.
AHEAD_SECONDS = 24 * 3600
# A session that ended this long ago (or ended by silence) may have its old lines moved by a tidy.
TIDY_SECONDS = 7 * 24 * 3600
# How far back from a session's last block a tidy looks for the lines that keep its picture as it is.
TIDY_SEARCH = 64
CARD_ORDER = {"waiting": 0, "running": 1, "idle": 2, "returned": 3, "gone": 4}
SOURCES = ("startup", "resume", "clear", "compact", "fork", "late")
_STATE_OF = {"prompt": "running", "idle": "idle", "end": "gone"}
_ID_IN_TEXT = re.compile(r'"id"\s*:\s*"(A[0-9]{1,12})"')
_SHORT = re.compile(r"[0-9a-z]{8}(?:[0-9a-z]{4})?")


def load(source, now: Optional[datetime] = None) -> "Picture":
    """The picture from an open Ledger, or from a project's root (an empty picture when its records are refused).

    Under a held lock the picture is folded once and kept: each line appended under that lock is folded into it
    (`Picture.apply`), and no file is read again. Passing `now` gives a fresh picture that is not kept.
    """
    if isinstance(source, store.Ledger):
        kept = source.kept()
        if now is None and kept is not None:
            kept.move_to(clock.now())
            return kept
        picture = Picture(source, now)
        if now is None:
            source.keep(picture)
        return picture
    try:
        ledger = store.Ledger(source)
    except paths.Refused:
        return Picture(None, now)
    with ledger:
        return Picture(ledger, now)


def _is_task(value: object) -> bool:
    return refs.is_task(value) and "\n" not in value


def _is_ask(value: object) -> bool:
    return refs.is_ask(value) and "\n" not in value


def _text(value: object, limit: int) -> str:
    return store.clean(value, limit) if isinstance(value, str) else ""


def _time(value: object) -> Optional[str]:
    moment = clock.parse(value)
    return clock.iso(moment) if moment is not None else None


def _not_before(a: Optional[str], b: Optional[str]) -> bool:
    """True when stored time `a` is at or after stored time `b`, compared as instants."""
    at, bt = clock.parse(a), clock.parse(b)
    return at is not None and (bt is None or at >= bt)


def _newest(times: Iterable[Optional[str]]) -> Optional[str]:
    best = None
    for value in times:
        moment = clock.parse(value)
        if moment is not None and (best is None or moment > clock.parse(best)):
            best = value
    return best


def is_mark(value: object) -> bool:
    """True for a mark's stored form: 64 lowercase hexadecimal characters."""
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


class _Session:
    def __init__(self, sid: str):
        self.sid = sid
        self.short: Optional[str] = None
        self.sources: List[str] = []
        self.name: Optional[str] = None
        self.toggle: Optional[Tuple[str, str]] = None
        self.state: Optional[str] = None
        self.said: Optional[str] = None
        self.task: Optional[str] = None
        self.handed_back = False
        self.since: Optional[str] = None
        self.pointer: Optional[str] = None
        self.expect_by: Optional[str] = None
        self.waiting_on: Optional[str] = None
        self.background = 0
        self.prompts = 0
        self.blocks = 0
        self.ended_at: Optional[str] = None
        self.activity: Optional[str] = None
        self.seen: List[str] = []
        self.times: List[str] = []
        self.invalid: Optional[dict] = None
        self.last_block: Optional[dict] = None
        self.prompt_since_block = False
        self.last_status: Optional[dict] = None
        self.told_invalid: set = set()
        self.helpers: Dict[str, str] = {}
        self.newest: Optional[datetime] = None
        self.newest_of = 0


class Picture:
    """Everything the hook, the tool and the dashboard show, from one read of the five files."""

    def __init__(self, ledger: Optional[store.Ledger], now: Optional[datetime] = None):
        self.now = now or clock.now()
        # Whether a line carries a true mark under this machine's key; with no records folder, none does.
        self._marked = ledger.marked if ledger is not None else (lambda name, record: False)
        self.skipped_lines = 0
        self.unreadable: List[str] = []
        self._sessions: Dict[str, _Session] = {}
        self._asks: Dict[str, dict] = {}
        self._ask_sid: Dict[str, Optional[str]] = {}
        # The marks of the person's answers that a `told` line with a true mark names.
        self._told: set = set()
        # Beside each answer of a question: its mark when the mark is true, else None.
        self._answer_marks: Dict[str, List[Optional[str]]] = {}
        self._claims: List[dict] = []
        self._claim_last: Dict[str, Dict[str, Tuple[int, dict]]] = {}
        self._claim_newest: Dict[str, dict] = {}
        self._answer_sids: Dict[str, List[Optional[str]]] = {}
        # Each question's newest put-off with a true mark: (when it was written, the time it lasts until).
        self._defers: Dict[str, Tuple[datetime, str]] = {}
        self._orphans: set = set()
        self._highest_ask = 0
        files: Dict[str, store.Lines] = {}
        for name in paths.RECORDS:
            lines = ledger.read(name) if ledger is not None else store.Lines()
            if lines.refused:
                self.unreadable.append(name)
            self.skipped_lines += lines.skipped
            files[name] = lines
            if name == "asks.jsonl":
                for text in lines.skipped_text:
                    for found in _ID_IN_TEXT.finditer(text):
                        self._count_id(found.group(1))
        for name in ("sessions.jsonl", "status.jsonl", "helpers.jsonl", "claims.jsonl", "asks.jsonl"):
            self._fold(name, files[name].records)
        self._finish()

    # ------------------------------------------------------------ folding

    def apply(self, name: str, line: dict) -> bool:
        """Fold one line just appended to `name`, as a fresh fold of the files would. False when it cannot be done
        exactly here (the line names a session whose earlier lines in another file were folded before it existed, or
        a sessions-file line about a session with no sighting); the caller then folds again."""
        sid = line.get("sid")
        found = self._sessions.get(sid) if isinstance(sid, str) else None
        if name in ("sessions.jsonl", "status.jsonl") and found is None and sid in self._orphans:
            return False
        if name == "sessions.jsonl" and line.get("event") != "seen" and found is not None and not found.seen:
            return False
        self._fold(name, [line])
        if name == "sessions.jsonl" and line.get("event") == "seen":
            self._finish()
        else:
            self._finish({line.get("id")} | {ask_id for ask_id, asker in self._ask_sid.items() if asker == sid})
        return True

    def _fold(self, name: str, lines: List[dict]) -> None:
        {
            "sessions.jsonl": self._fold_sessions,
            "status.jsonl": self._fold_status,
            "helpers.jsonl": self._fold_helpers,
            "claims.jsonl": self._fold_claims,
            "asks.jsonl": self._fold_asks,
        }[name](lines)

    def _skip(self) -> None:
        self.skipped_lines += 1

    def _count_id(self, ask_id: str) -> None:
        """An id moves the counter only when it is one the kit could have written."""
        if _is_ask(ask_id):
            self._highest_ask = max(self._highest_ask, refs.number(ask_id))

    def _session_for(self, line: dict, create: bool) -> Optional[_Session]:
        sid = line.get("sid")
        if not store.valid_sid(sid):
            return None
        found = self._sessions.get(sid)
        if found is None and create:
            found = self._sessions[sid] = _Session(sid)
        return found

    def _fold_sessions(self, lines: List[dict]) -> None:
        for line in lines:
            event = line["event"]
            if event == "seen":
                short = line.get("short")
                if not isinstance(short, str) or not _SHORT.fullmatch(short) or line.get("source") not in SOURCES:
                    self._skip()
                    continue
                found = self._session_for(line, create=True)
                if found is None:
                    self._skip()
                    continue
                if found.short is None:
                    found.short = short
                found.sources.append(line["source"])
                found.seen.append(line["at"])
                found.times.append(line["at"])
                continue
            if event == "file":
                # Where Claude Code keeps a session's record: only the dashboard's readers use it.
                continue
            found = self._session_for(line, create=False)
            if found is None or not self._marked("sessions.jsonl", line):
                # A nickname or an archive mark is the dashboard's, written for the person: only a marked one counts.
                self._skip()
            elif event == "name":
                found.name = _text(line.get("name"), store.NAME) or None
            else:
                found.toggle = (event, line["at"])

    def _fold_status(self, lines: List[dict]) -> None:
        for line in lines:
            event = line["event"]
            if not _status_ok(line) or (event == "told" and line["about"] == "answer"
                                        and not (is_mark(line.get("answer")) and self._marked("status.jsonl", line))):
                self._skip()
                continue
            found = self._session_for(line, create=True)
            at = line["at"]
            found.times.append(at)
            found.last_status = line
            if event in ("prompt", "block", "idle", "end"):
                self._step(found, line)
            elif event == "tick":
                found.background = _count(line.get("background"))
            elif event == "invalid":
                found.invalid = {"reason": line["reason"], "at": at}
            elif event == "told":
                ref = line.get("ref")
                if line["about"] == "answer":
                    self._told.add(line["answer"])
                elif isinstance(ref, str):
                    found.told_invalid.add(ref)

    def _step(self, found: _Session, line: dict) -> None:
        event = line["event"]
        at = line["at"]
        task = line.get("task") if _is_task(line.get("task")) else None
        if event == "prompt":
            state = "running"
            if task is None:
                task = None if found.handed_back else found.task
            else:
                found.handed_back = False
            found.prompts += 1
            found.prompt_since_block = True
            found.activity = at
        elif event == "block":
            state = line["state"]
            if state == "returned":
                found.handed_back = True
            elif task is not None:
                found.handed_back = False
            found.blocks += 1
            found.said = state
            found.expect_by = _time(line.get("expect_by"))
            found.waiting_on = _text(line.get("waiting_on"), store.WAITING_ON) or None
            found.background = _count(line.get("background"))
            found.invalid = None
            found.last_block = line
            found.prompt_since_block = False
            found.activity = at
        else:
            state = _STATE_OF[event]
            task = found.task
        if task != found.task:
            found.pointer = None
        if event == "block":
            pointer = _text(line.get("pointer"), store.POINTER)
            if pointer:
                found.pointer = pointer
        if found.since is None or (state, task) != (found.state, found.task):
            found.since = at
        found.state, found.task = state, task
        found.ended_at = at if event == "end" else None

    def _orphan(self, sid: object) -> None:
        """Note a line whose session the records do not know yet: a later sighting of it means folding again."""
        if store.valid_sid(sid) and sid not in self._sessions:
            self._orphans.add(sid)

    def _fold_helpers(self, lines: List[dict]) -> None:
        for line in lines:
            found = self._session_for(line, create=False)
            agent = line.get("agent_id")
            if found is None or not isinstance(agent, str) or not agent:
                self._orphan(line.get("sid"))
                self._skip()
                continue
            found.times.append(line["at"])
            found.helpers[agent] = line["event"]

    def _fold_claims(self, lines: List[dict]) -> None:
        for line in lines:
            if not _is_task(line.get("task")) or not store.valid_sid(line.get("sid")):
                self._skip()
                continue
            self._claim_last.setdefault(line["task"], {})[line["sid"]] = (len(self._claims), line)
            self._claim_newest[line["task"]] = line
            self._claims.append(line)
            found = self._sessions.get(line["sid"])
            if found is not None:
                found.times.append(line["at"])
            else:
                self._orphan(line["sid"])

    def _fold_asks(self, lines: List[dict]) -> None:
        for line in lines:
            ask_id = line.get("id")
            sid = line.get("sid")
            if not _is_ask(ask_id) or not (sid is None or store.valid_sid(sid)):
                self._skip()
                continue
            self._count_id(ask_id)
            event = line["event"]
            found = self._asks.get(ask_id)
            if sid in self._sessions:
                self._sessions[sid].times.append(line["at"])
            else:
                self._orphan(sid)
            if event == "open":
                kind = line.get("type")
                question = _text(line.get("question"), store.QUESTION)
                task = line.get("task")
                if found is not None or kind not in statusblock.ASK_TYPES or not question \
                        or not (task is None or _is_task(task)):
                    self._skip()
                    continue
                self._ask_sid[ask_id] = sid
                self._asks[ask_id] = {
                    "id": ask_id, "type": kind,
                    "blocking": line.get("blocking") is True and kind != "fyi",
                    "question": question,
                    "rec": _text(line.get("rec"), store.REC),
                    "task": task,
                    "session": None,
                    "opened": line["at"],
                    "answers": [], "closed": None,
                    "open": True, "answered": False, "asker_gone": False, "goes_to": None,
                }
                continue
            if event == "defer":
                self._defer(found, line)
                continue
            by = line.get("by")
            text = _text(line.get("text"), store.ANSWER)
            if found is None or by not in ("human", "session") or not isinstance(line.get("text"), str):
                self._skip()
                continue
            true = self._marked("asks.jsonl", line)
            if event == "answer":
                if not text or found["closed"] is not None:
                    self._skip()
                    continue
                found["answers"].append({"at": line["at"], "by": by, "session": None,
                                         "relayed": line.get("relayed") is True, "text": text})
                self._answer_sids.setdefault(ask_id, []).append(sid)
                self._answer_marks.setdefault(ask_id, []).append(line["mac"] if true else None)
                found["answered"] = True
            elif by == "human" and not true:
                # A close marked as the person's that this machine's dashboard did not write.
                self._skip()
            elif found["closed"] is None:
                found["closed"] = {"at": line["at"], "by": by, "text": text}
                found["open"] = False

    def _defer(self, found: Optional[dict], line: dict) -> None:
        """Keep a question's newest put-off by the time it was written. Only the dashboard's own line, with a true
        mark, counts: a line that arrived any other way never hides a question from the person."""
        until = clock.parse(line.get("until"))
        if found is None or line.get("by") != "human" or until is None or not self._marked("asks.jsonl", line):
            self._skip()
            return
        at = clock.parse(line["at"])
        newest = self._defers.get(found["id"])
        if newest is None or at >= newest[0]:
            self._defers[found["id"]] = (at, clock.iso(until))

    def _finish(self, touched: Optional[set] = None) -> None:
        """What each question shows that depends on every file: who asked, who answered, whom an answer goes to.
        With `touched`, a closed question is looked at again only when it is named there: a line that is not a
        sighting changes nothing else of a closed question."""
        owners: Dict[str, Optional[str]] = {}
        for ask_id, ask in self._asks.items():
            if touched is not None and not ask["open"] and ask_id not in touched:
                continue
            sid = self._ask_sid[ask_id]
            ask["session"] = self.shown(sid)
            ask["asker_gone"] = not self._alive(sid)
            target = None
            if ask["open"]:
                if not ask["asker_gone"]:
                    target = sid
                elif ask["task"]:
                    if ask["task"] not in owners:
                        owners[ask["task"]] = self.owner_sid(ask["task"])
                    target = owners[ask["task"]]
            ask["goes_to"] = self.shown(target) if target else None
            for answer, writer in zip(ask["answers"], self._answer_sids.get(ask_id, ())):
                answer["session"] = self.shown(writer)

    # ------------------------------------------------------------ what a session is

    @staticmethod
    def _view(found: _Session) -> Tuple[str, Optional[str], Optional[str]]:
        """The session's state, since and end as shown: a session with no state yet is idle from its first
        sighting, and a sighting at or after its end opens it again."""
        if found.state is None:
            return "idle", (found.seen[0] if found.seen else found.since), None
        if found.ended_at is not None:
            revived = _newest(found.seen)
            if revived is not None and _not_before(revived, found.ended_at):
                return "idle", revived, None
        return found.state, found.since, found.ended_at

    def _latest(self, found: _Session) -> Optional[datetime]:
        """The session's newest event, kept and brought up to date as its times grow."""
        for value in found.times[found.newest_of:]:
            moment = clock.parse(value)
            if moment is not None and (found.newest is None or moment > found.newest):
                found.newest = moment
        found.newest_of = len(found.times)
        return found.newest

    def _newest_event(self, found: _Session, at: Optional[datetime] = None) -> Optional[datetime]:
        """The session's newest event no later than AHEAD_SECONDS past the picture's clock (or `at`); a later one is
        no event. None when it has none."""
        bound = (at or self.now) + timedelta(seconds=AHEAD_SECONDS)
        newest = self._latest(found)
        if newest is None or newest <= bound:
            return newest
        best = None
        for value in found.times:
            moment = clock.parse(value)
            if moment is not None and moment <= bound and (best is None or moment > best):
                best = moment
        return best

    def _silent(self, found: _Session, at: Optional[datetime] = None) -> bool:
        """True when the session's newest event (`_newest_event`) is over SILENT_SECONDS before the picture's clock
        (or `at`), or when it has no event that is not far ahead of the clock."""
        at = at or self.now
        if not found.times:
            return False
        recent = clock.parse(found.times[-1])
        if recent is not None and recent <= at + timedelta(seconds=AHEAD_SECONDS) \
                and (clock.age_seconds(recent, at) or 0) <= SILENT_SECONDS:
            return False
        newest = self._newest_event(found, at)
        return newest is None or (clock.age_seconds(newest, at) or 0) > SILENT_SECONDS

    def move_to(self, moment: datetime) -> None:
        """Set the picture's clock. What each question shows is worked out again when a session not ended by a
        line counts as ended by silence at one clock and not at the other: nothing the clock decides is kept."""
        before, self.now = self.now, moment
        if before == moment:
            return
        for found in self._sessions.values():
            if (found.ended_at is None or self._view(found)[2] is None) \
                    and self._silent(found, before) != self._silent(found, moment):
                self._finish()
                return

    def _alive(self, sid: Optional[str]) -> bool:
        found = self._sessions.get(sid) if sid else None
        return found is not None and self._view(found)[2] is None and not self._silent(found) \
            and not self._archived(found)

    def _archived(self, found: _Session) -> bool:
        return found.toggle is not None and found.toggle[0] == "archive" \
            and _not_before(found.toggle[1], found.activity)

    def _ended(self, sid: str) -> bool:
        """True for a session that ended, or that counts as ended after SILENT_SECONDS without an event."""
        found = self._sessions.get(sid)
        return found is not None and (self._view(found)[2] is not None or self._silent(found))

    def _card(self, found: _Session) -> dict:
        last = _newest(found.times)
        archived = self._archived(found)
        expect = clock.parse(found.expect_by)
        state, since, ended_at = self._view(found)
        live = state not in ("gone", "returned") and not archived
        return {
            "short": self.shown(found.sid),
            "sid": found.sid,
            "name": found.name,
            "archived": archived,
            "state": state,
            "said": found.said,
            "since": since,
            "last": last,
            "quiet": ended_at is None and (clock.age_seconds(last, self.now) or 0) > QUIET_SECONDS,
            "task": found.task,
            "held": found.task is not None and self.holds(found.sid, found.task),
            "pointer": found.pointer,
            "expect_by": found.expect_by,
            "overdue": bool(live and expect is not None and expect < self.now),
            "waiting_on": found.waiting_on,
            "background": found.background,
            "asks": [ask["id"] for ask in self.asks() if ask["open"] and self._ask_sid[ask["id"]] == found.sid],
            "helpers": {
                "running": sum(1 for event in found.helpers.values() if event == "start"),
                "done": sum(1 for event in found.helpers.values() if event == "stop"),
            },
            "refused": dict(found.invalid) if found.invalid else None,
            "prompts": found.prompts,
            "blocks": found.blocks,
        }

    def sessions(self) -> List[dict]:
        """One card per session, the ones that need the person first."""
        cards = [self._card(found) for found in self._sessions.values()]

        def order(card: dict):
            moment = clock.parse(card["last"])
            return (card["archived"], CARD_ORDER.get(card["state"], 9),
                    -(moment.timestamp() if moment else 0), card["short"] or "")
        return sorted(cards, key=order)

    def session(self, sid: Optional[str]) -> Optional[dict]:
        """One session's card, or None when the records do not know it."""
        found = self._sessions.get(sid) if sid else None
        return self._card(found) if found is not None else None

    def short_id(self, sid: Optional[str]) -> Optional[str]:
        """The short id a session was given at its first sighting, or None when it has none on record."""
        found = self._sessions.get(sid) if sid else None
        return found.short if found is not None else None

    def short_for(self, sid: Optional[str]) -> Optional[str]:
        """The session's short id, or the one its first sighting would give it: 8 characters, 12 when the 8 are
        taken. None for an id the kit will not store, or one whose short id would be taken either way."""
        known = self.short_id(sid)
        if known is not None or not store.valid_sid(sid):
            return known
        plain = re.sub(r"[^A-Za-z0-9]", "", sid).lower()
        if len(plain) < 8:
            return None
        taken = {found.short for found in self._sessions.values() if found.short and found.sid != sid}
        if plain[:8] not in {short[:8] for short in taken}:
            return plain[:8]
        if len(plain) >= 12 and plain[:12] not in taken:
            return plain[:12]
        return None

    def shown(self, sid: Optional[str]) -> Optional[str]:
        """The short id to show for a session: from its sighting, else the one a sighting would give it."""
        return self.short_for(sid) if sid else None

    def needs_brief(self, sid: str) -> bool:
        """True for a session that never had a brief: every sighting of it was late, and it had no prompt yet."""
        found = self._sessions.get(sid)
        return found is not None and bool(found.sources) and all(src == "late" for src in found.sources) \
            and found.prompts == 0

    def last_block(self, sid: str) -> Optional[dict]:
        """The session's newest block, as the fields a block stores, every text cleaned and cut; None when a
        prompt came after it."""
        found = self._sessions.get(sid)
        if found is None or found.prompt_since_block or found.last_block is None:
            return None
        line = found.last_block
        return {
            "at": line["at"],
            "state": line["state"],
            "task": line.get("task") if _is_task(line.get("task")) else None,
            "expect_by": _time(line.get("expect_by")),
            "waiting_on": _text(line.get("waiting_on"), store.WAITING_ON) or None,
            "pointer": _text(line.get("pointer"), store.POINTER) or None,
            "ask": line.get("ask") if _is_ask(line.get("ask")) else None,
            "background": _count(line.get("background")),
        }

    def last_status(self, sid: str) -> Optional[dict]:
        """The session's newest line of the status file: its `event`, `at`, and `reason` for a refusal."""
        found = self._sessions.get(sid)
        if found is None or found.last_status is None:
            return None
        line = found.last_status
        return {"event": line["event"], "at": line["at"],
                "reason": line.get("reason") if line["event"] == "invalid" else None}

    def helper(self, sid: str, agent_id: str) -> Optional[str]:
        """A helper's last event, `start` or `stop`, or None when it never started."""
        found = self._sessions.get(sid)
        return found.helpers.get(agent_id) if found is not None else None

    def untold_refusal(self, sid: str) -> Optional[dict]:
        """The session's refused block it was not told of yet: `reason`, `at` (also the `told` line's ref), `sentence`."""
        found = self._sessions.get(sid)
        if found is None or found.invalid is None or found.invalid["at"] in found.told_invalid:
            return None
        reason = found.invalid["reason"]
        return {"reason": reason, "at": found.invalid["at"], "sentence": statusblock.SENTENCES[reason]}

    def untold_answers(self, sid: str) -> List[dict]:
        """The person's answers this session should hear now, oldest first: `id`, `task`, `at`, `text`, and `mark`,
        which the `told` line names. Only an answer with a true mark; two lines with one mark are one answer."""
        # A program that runs as the person can read the key and mark any line: SECURITY.md states that limit.
        out = []
        listed = set()
        for ask in self.asks():
            untold = [(answer, mark) for answer, mark in zip(ask["answers"], self._answer_marks.get(ask["id"], ()))
                      if answer["by"] == "human" and mark is not None and mark not in self._told and mark not in listed]
            if not untold or self.target(ask["id"]) != sid:
                continue
            for answer, mark in untold:
                if mark in listed:
                    continue  # the same line twice in one question
                listed.add(mark)
                out.append({"id": ask["id"], "task": ask["task"], "at": answer["at"], "text": answer["text"],
                            "mark": mark})
        return out

    def target(self, ask_id: str) -> Optional[str]:
        """Whom the person's answer goes to: the asker while alive, else the task's owner, else nobody yet."""
        sid = self._ask_sid.get(ask_id)
        if self._alive(sid):
            return sid
        task = self._asks[ask_id]["task"]
        return self.owner_sid(task) if task else None

    # ------------------------------------------------------------ questions

    def asks(self) -> List[dict]:
        """Every question, in id order."""
        return [self._asks[key] for key in sorted(self._asks, key=refs.number)]

    def ask(self, ask_id: str) -> Optional[dict]:
        return self._asks.get(ask_id)

    def asker_sid(self, ask_id: str) -> Optional[str]:
        return self._ask_sid.get(ask_id)

    def open_asks(self) -> List[dict]:
        """The open questions in the order a person should read them: blocking, then the rest, then notes."""
        def order(ask: dict):
            group = 0 if ask["blocking"] else (1 if ask["type"] != "fyi" else 2)
            return group, refs.number(ask["id"])
        return sorted((ask for ask in self._asks.values() if ask["open"]), key=order)

    def open_asks_on(self, task: str) -> List[dict]:
        """The open questions of one task, in reading order."""
        return [ask for ask in self.open_asks() if ask["task"] == task]

    def acted_on(self, ask_id: str) -> bool:
        """True when the question holds an answer its asker should act on, with a true mark: the person's, or one
        the asker itself relayed through the tool. Another session's relay is not one, nor any answer without a true
        mark."""
        asker = self._ask_sid.get(ask_id)
        found = self._asks.get(ask_id)
        if found is None:
            return False
        return any(mark is not None and (answer["by"] == "human" or (answer["relayed"] and asker is not None
                                                                     and writer == asker))
                   for answer, writer, mark in zip(found["answers"], self._answer_sids.get(ask_id, ()),
                                                   self._answer_marks.get(ask_id, ())))

    def foreign(self, ask_id: str) -> List[bool]:
        """For each of the question's answers in order: True for one that carries no true mark, so that neither
        this machine's dashboard nor its tool wrote it: the person's and a session's relay alike."""
        found = self._asks.get(ask_id)
        if found is None:
            return []
        return [mark is None for _, mark in zip(found["answers"], self._answer_marks.get(ask_id, ()))]

    def told(self, ask_id: str) -> List[bool]:
        """For each of the question's answers in order: True when a `told` line with a true mark names its mark."""
        found = self._asks.get(ask_id)
        if found is None:
            return []
        return [mark is not None and mark in self._told
                for _, mark in zip(found["answers"], self._answer_marks.get(ask_id, ()))]

    def deferred_until(self, ask_id: str) -> Optional[str]:
        """The time an open question is put off until, while that time is ahead of the picture's clock; else None.
        Worked out from the clock whenever it is asked, so that the time passing brings the question back."""
        found = self._asks.get(ask_id)
        newest = self._defers.get(ask_id)
        if found is None or not found["open"] or newest is None:
            return None
        return newest[1] if clock.parse(newest[1]) > self.now else None

    def answered_open(self, sid: str) -> List[dict]:
        """The open decisions and reviews whose answers go to this session (`target`: its own, or its task's when
        the asker ended) that hold an answer to act on (`acted_on`)."""
        return [ask for ask in self.asks() if ask["open"] and ask["type"] != "fyi"
                and self.acted_on(ask["id"]) and self.target(ask["id"]) == sid]

    def open_duplicate(self, sid: Optional[str], task: Optional[str], question: str) -> Optional[str]:
        """The id of this session's open question on this task with the same words, if there is one."""
        wanted = _norm(question)
        for ask in self.asks():
            if ask["open"] and ask["task"] == task and self._ask_sid[ask["id"]] == sid \
                    and _norm(ask["question"]) == wanted:
                return ask["id"]
        return None

    def next_ask(self) -> Optional[str]:
        """The id the next question gets: the highest ever seen, on any line, plus one; None when none is left."""
        ask_id = "A%d" % (self._highest_ask + 1)
        return ask_id if _is_ask(ask_id) else None

    # ------------------------------------------------------------ claims

    def _live_claims(self, task: str) -> List[dict]:
        """Each session's claim on the task that has no release after it, from a session that has not ended."""
        last = self._claim_last.get(task, {}).values()
        live = [(index, line) for index, line in last if line["event"] == "claim" and not self._ended(line["sid"])]
        return [line for _, line in sorted(live, key=lambda pair: pair[0])]

    def owner_sid(self, task: Optional[str]) -> Optional[str]:
        live = self._live_claims(task) if task else []
        return live[-1]["sid"] if live else None

    def owner(self, task: Optional[str]) -> Optional[str]:
        """The short id of the task's owner: its newest live claim. None when nobody holds it."""
        return self.shown(self.owner_sid(task))

    def holders(self, task: str) -> List[str]:
        """The short ids of every live claim on the task beside the owner's, an archived session's left out."""
        owner = self.owner_sid(task)
        out = []
        for line in self._live_claims(task):
            found = self._sessions.get(line["sid"])
            short = self.shown(line["sid"])
            if line["sid"] != owner and short and not (found is not None and self._archived(found)):
                out.append(short)
        return out

    def holds(self, sid: str, task: str) -> bool:
        """True when this session has a live claim on the task."""
        return any(line["sid"] == sid for line in self._live_claims(task))

    def last_claim_event(self, task: str) -> Optional[dict]:
        """The newest claims line about the task, whoever wrote it."""
        return self._claim_newest.get(task)

    def owners(self, tasks: Optional[Iterable[str]] = None) -> Dict[str, Optional[str]]:
        """Each task's owner. Without a list: every task that has a claim line, in number order."""
        if tasks is None:
            tasks = sorted(self._claim_last, key=refs.number)
        return {task: self.owner(task) for task in tasks}

    # ------------------------------------------------------------ the whole picture

    def as_dict(self) -> dict:
        """The picture as plain data, in the shape of tests/fixtures/demo/picture.json."""
        return {
            "now": clock.iso(self.now),
            "sessions": self.sessions(),
            "asks": self.asks(),
            "open_asks": [ask["id"] for ask in self.open_asks()],
            "owners": self.owners(),
            "next_ask": self.next_ask(),
            "skipped_lines": self.skipped_lines,
        }


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _status_ok(line: dict) -> bool:
    """True for a status line the fold takes; the fold skips and counts any other."""
    event = line["event"]
    return store.valid_sid(line.get("sid")) \
        and not (event == "block" and line.get("state") not in statusblock.STATES) \
        and not (event == "invalid" and line.get("reason") not in statusblock.REASONS) \
        and not (event == "told" and line.get("about") not in ("invalid", "answer"))


# ---------------------------------------------------------------- the tidy's plan

def _session_view(sid: str, lines: List[dict], now: datetime) -> tuple:
    """Everything the fold keeps of one session's status lines, but its counts of prompts and blocks, which only
    say whether there were any."""
    probe = Picture(None, now)
    probe._fold_status(lines)
    found = probe._sessions.get(sid)
    if found is None:
        return ()
    return (found.state, found.said, found.task, found.handed_back, found.since, found.pointer, found.expect_by,
            found.waiting_on, found.background, found.ended_at, found.activity, found.invalid, found.last_block,
            found.prompt_since_block, found.last_status, frozenset(found.told_invalid), found.prompts > 0,
            found.blocks > 0, _newest(found.times))


def _kept_status(sid: str, lines: List[dict], now: datetime) -> Optional[List[int]]:
    """The positions, among one session's status lines, of the fewest lines that fold to the same view: every
    `told` line, and every line from a start near its last block. None when no start within reach does."""
    events = [line["event"] for line in lines]

    def last(match, before: int) -> Optional[int]:
        return next((i for i in range(before - 1, -1, -1) if match(lines[i])), None)

    def chosen(begin: int) -> List[int]:
        out = {i for i in range(begin) if events[i] == "told"} | set(range(begin, len(lines)))
        for event in ("prompt", "block"):
            if event not in events[begin:]:
                found = last(lambda line: line["event"] == event, begin)
                if found is not None:
                    out.add(found)
        return sorted(out)

    start = last(lambda line: line["event"] == "block", len(lines))
    if start is None:
        start = last(lambda line: line["event"] == "prompt" and _is_task(line.get("task")), len(lines))
    if start is None:
        start = last(lambda line: line["event"] == "prompt", len(lines)) or 0
    if len(chosen(start)) == len(lines):
        return list(range(len(lines)))
    whole = _session_view(sid, lines, now)
    for begin in range(start, max(-1, start - TIDY_SEARCH), -1):
        kept = chosen(begin)
        if _session_view(sid, [lines[i] for i in kept], now) == whole:
            return kept
    return None


def tidy_plan(pic: Picture, status: List[Optional[dict]], helpers: List[Optional[dict]],
              deadline: Optional[float] = None) -> Tuple[set, set]:
    """The positions of the lines of status.jsonl and helpers.jsonl (records as read, None for a skipped line) that
    a tidy may move to the archive, with `pic` folded from the same files. Nothing when `deadline` (a
    `time.monotonic()` value) passes before the plan is done.

    Only lines of a session that ended over TIDY_SECONDS ago move (one silent for SILENT_SECONDS ended at its newest
    event), and of those only the lines its picture does not need: its `end` and `told` lines, the lines from near
    its last block on, and each helper's last line always stay. A session whose picture would change in any other
    way keeps every line. The line that names the highest task id stays, so that no id is handed out again.
    """
    old = set()
    for sid, found in pic._sessions.items():
        ended = pic._view(found)[2] or (pic._newest_event(found) if pic._silent(found) else None)
        age = clock.age_seconds(ended, pic.now) if ended is not None else None
        if age is not None and age > TIDY_SECONDS:
            old.add(sid)
    mine: Dict[str, List[int]] = {}
    for index, line in enumerate(status):
        if line is not None and line.get("sid") in old and _status_ok(line):
            mine.setdefault(line["sid"], []).append(index)
    theirs: Dict[str, Dict[str, List[int]]] = {}
    for index, line in enumerate(helpers):
        agent = line.get("agent_id") if line is not None else None
        if agent and isinstance(agent, str) and line.get("sid") in old:
            theirs.setdefault(line["sid"], {}).setdefault(agent, []).append(index)
    moved_status, moved_helpers = set(), set()
    for sid, positions in mine.items():
        if deadline is not None and time.monotonic() > deadline:
            return set(), set()
        kept = _kept_status(sid, [status[i] for i in positions], pic.now)
        if kept is None:
            continue
        kept_status = {positions[i] for i in kept}
        going_helpers = {i for agent in theirs.get(sid, {}).values() for i in agent[:-1]}
        before = [status[i]["at"] for i in positions] + [helpers[i]["at"] for a in theirs.get(sid, {}).values() for i in a]
        after = [status[i]["at"] for i in kept_status] + [helpers[a[-1]]["at"] for a in theirs.get(sid, {}).values()]
        if clock.parse(_newest(before)) != clock.parse(_newest(after)):
            continue
        moved_status |= set(positions) - kept_status
        moved_helpers |= going_helpers
    _keep_highest_task(pic, status, mine, moved_status)
    return moved_status, moved_helpers


def _keep_highest_task(pic: Picture, status: List[Optional[dict]], mine: Dict[str, List[int]], moved: set) -> None:
    """Take out of `moved` one status line naming the highest task id, when every such line was to move; its
    session then keeps every line unless that one line can stay beside its kept ones with the same view."""
    named = [i for i, line in enumerate(status) if line is not None and refs.is_task(line.get("task"))]
    if not named:
        return
    high = max(refs.number(status[i]["task"]) for i in named)
    holders = [i for i in named if refs.number(status[i]["task"]) == high]
    if any(i not in moved for i in holders):
        return
    keep = holders[-1]
    positions = mine[status[keep]["sid"]]
    staying = sorted({i for i in positions if i not in moved} | {keep})
    sid = status[keep]["sid"]
    if _session_view(sid, [status[i] for i in staying], pic.now) == \
            _session_view(sid, [status[i] for i in positions], pic.now):
        moved.discard(keep)
    else:
        moved.difference_update(positions)
