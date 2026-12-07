"""The writers for sessions, their status lines and their helpers; `file_block` files one parsed block whole, and
`tidy` moves the lines of long-ended sessions that the picture no longer needs to an archive."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Collection, Optional

from . import asks, claims, clock, fold, paths, refs, statusblock, store

SESSIONS = "sessions.jsonl"
STATUS = "status.jsonl"
HELPERS = "helpers.jsonl"
SOURCES = ("startup", "resume", "clear", "compact", "fork", "late")
TOLD_ABOUT = ("invalid", "answer")
# A session's start tidies the records while status.jsonl is at least TIDY_BYTES (about 5,000 lines) and at most
# TIDY_START_MAX; a larger file is left to the tool. With a deadline, each stage is begun only when its cost fits in
# what is left: the plan at TIDY_BYTES_PER_SECOND, and each file's writing at WRITE_SECONDS plus its size at
# WRITE_BYTES_PER_SECOND, rates slower than a laptop's.
TIDY_BYTES = 1 << 20
TIDY_START_MAX = 8 << 20
TIDY_BYTES_PER_SECOND = 8 << 20
WRITE_BYTES_PER_SECOND = 32 << 20
WRITE_SECONDS = 0.25

# Why nothing was written. Fixed words.
BAD_SID = "bad-sid"
SHORT_TAKEN = "short-id-taken"
BAD_SOURCE = "bad-source"
BAD_TASK = "bad-task"
BAD_VALUE = "bad-value"
UNKNOWN_SESSION = "unknown-session"
ALREADY_RUNNING = "already-running"
ECHO = "echo"
SAME_COUNT = "same-count"
NOT_RUNNING = "not-running"
BACKGROUND_RUNNING = "background-running"
ALREADY_GONE = "already-gone"
NO_AGENT = "no-agent"
NO_START = "no-start"
ALREADY_STOPPED = "already-stopped"
BAD_PATH = "bad-path"
ALREADY_RECORDED = "already-recorded"
NO_KEY = "no-key"

# A recorded path: absolute, no control character, this long at most, ending in the record's own name.
_AGENT = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CONTROL = re.compile("[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Seen(store.Result):
    """What a sighting did; `short` is the session's short id."""

    short: Optional[str] = None


@dataclass(frozen=True)
class Prompted(store.Result):
    """What a prompt did. `late` is true when this prompt made the session's first sighting; `brief` is true when
    the session was never briefed (every sighting late, no prompt yet), so the hook prints the brief now."""

    short: Optional[str] = None
    late: bool = False
    brief: bool = False


@dataclass(frozen=True)
class Filed(store.Result):
    """What filing a block did: the status line (`wrote`), the question, and the claim."""

    ask: Optional[str] = None
    ask_opened: bool = False
    released: bool = False
    reopened: bool = False


def _known(pic: fold.Picture, sid: str) -> Optional[str]:
    return pic.short_id(sid) if store.valid_sid(sid) else None


def seen(ledger: store.Ledger, sid: str, source: str) -> Seen:
    """Record a session's start. Its short id is fixed at its first sighting and kept after."""
    if not store.valid_sid(sid):
        return Seen(False, BAD_SID)
    if source not in SOURCES:
        return Seen(False, BAD_SOURCE)
    with ledger.lock():
        short = fold.load(ledger).short_for(sid)
        if short is None:
            return Seen(False, SHORT_TAKEN if len(re.sub(r"[^A-Za-z0-9]", "", sid)) >= 8 else BAD_SID)
        ledger.append(SESSIONS, "seen", short, sid, {"source": source, "short": short})
        return Seen(True, None, short)


def _sighted(ledger: store.Ledger, sid: str) -> Optional[str]:
    """Inside the lock: record a session the records never saw as `late`. The fixed word when it cannot be."""
    if not store.valid_sid(sid):
        return BAD_SID
    if fold.load(ledger).short_id(sid) is not None:
        return None
    first = seen(ledger, sid, "late")
    return None if first.wrote else first.why


def prompt(ledger: store.Ledger, sid: str, task: Optional[str] = None) -> Prompted:
    """Record a prompt. `task` is the task a pick-up claims, else None. A session already running and not picking
    up writes nothing, unless it never had a prompt; a session never seen is first recorded as `late`."""
    if task is not None and not refs.is_task(task):
        return Prompted(False, BAD_TASK)
    with ledger.lock():
        late = _known(fold.load(ledger), sid) is None
        why = _sighted(ledger, sid)
        if why is not None:
            return Prompted(False, why)
        pic = fold.load(ledger)
        short = pic.short_id(sid)
        brief = pic.needs_brief(sid)
        card = pic.session(sid)
        if task is None and card["state"] == "running" and card["prompts"] > 0:
            return Prompted(False, ALREADY_RUNNING, short, late, brief)
        ledger.append(STATUS, "prompt", short, sid, {"state": "running", "task": task})
        return Prompted(True, None, short, late, brief)


def block(ledger: store.Ledger, sid: str, parsed: statusblock.Block, ask: Optional[str] = None,
          background: int = 0) -> store.Result:
    """Store a block's status line, unless it repeats the session's last block in every field within 120 seconds."""
    with ledger.lock():
        pic = fold.load(ledger)
        short = _known(pic, sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        fields = {
            "state": parsed.state,
            "task": parsed.task,
            "expect_by": statusblock.expect_by_at(parsed.expect_by, clock.now()) if parsed.expect_by else None,
            "waiting_on": store.clean(parsed.waiting_on, store.WAITING_ON) or None,
            "pointer": store.clean(parsed.pointer, store.POINTER) or None,
            "ask": ask,
            "background": max(0, int(background)),
        }
        last = pic.last_block(sid)
        if last is not None and all(last.get(key) == value for key, value in fields.items()):
            age = clock.age_seconds(last["at"])
            if age is not None and age <= store.ECHO_SECONDS:
                return store.Result(False, ECHO)
        ledger.append(STATUS, "block", short, sid, fields)
        return store.Result(True)


def file_block(ledger: store.Ledger, sid: str, parsed: statusblock.Block, background: int = 0,
               retired: Collection[str] = ()) -> Filed:
    """File one accepted block as a single step: open its question, store its status line, change its claim.

    A `returned` block releases this session's own claim (on the task it last named when the block says —);
    a `running` or `waiting` block naming a task this session itself handed back takes it again, unless retired.
    A session the records never saw is first recorded as `late`.
    """
    with ledger.lock():
        why = _sighted(ledger, sid)
        if why is not None:
            return Filed(False, why)
        pic = fold.load(ledger)
        before = pic.session(sid)["task"]
        ask_id, opened = None, False
        if parsed.ask_type:
            asked = asks.open_ask(ledger, sid, parsed.ask_type, parsed.question or "", parsed.rec or "",
                                  parsed.task, parsed.state == "waiting")
            ask_id, opened = asked.id, asked.wrote
        status = block(ledger, sid, parsed, ask_id, background)
        released = reopened = False
        if parsed.state == "returned":
            task = parsed.task or before
            if task:
                released = claims.release(ledger, sid, task).wrote
        elif parsed.task:
            reopened = claims.reopen(ledger, sid, parsed.task, parsed.task in retired).wrote
        return Filed(status.wrote, status.why, ask_id, opened, released, reopened)


def tick(ledger: store.Ledger, sid: str, background: int) -> store.Result:
    """At a reply with no block: store the background count only when it changed. A session never seen is
    recorded as `late` first, only when the count is above zero (otherwise nothing changed)."""
    if not isinstance(background, int) or isinstance(background, bool) or background < 0:
        return store.Result(False, BAD_VALUE)
    with ledger.lock():
        if background == 0 and _known(fold.load(ledger), sid) is None:
            return store.Result(False, UNKNOWN_SESSION if store.valid_sid(sid) else BAD_SID)
        why = _sighted(ledger, sid)
        if why is not None:
            return store.Result(False, why)
        pic = fold.load(ledger)
        short = pic.short_id(sid)
        if pic.session(sid)["background"] == background:
            return store.Result(False, SAME_COUNT)
        ledger.append(STATUS, "tick", short, sid, {"background": background})
        return store.Result(True)


def invalid(ledger: store.Ledger, sid: str, reason: str) -> store.Result:
    """Store why a block was refused; the same refusal again within 120 seconds is an echo."""
    if reason not in statusblock.REASONS:
        return store.Result(False, BAD_VALUE)
    with ledger.lock():
        why = _sighted(ledger, sid)
        if why is not None:
            return store.Result(False, why)
        pic = fold.load(ledger)
        short = pic.short_id(sid)
        last = pic.last_status(sid)
        if last is not None and last["event"] == "invalid" and last.get("reason") == reason:
            age = clock.age_seconds(last["at"])
            if age is not None and age <= store.ECHO_SECONDS:
                return store.Result(False, ECHO)
        ledger.append(STATUS, "invalid", short, sid, {"reason": reason})
        return store.Result(True)


def told(ledger: store.Ledger, sid: str, about: str, ref: str, answer: Optional[str] = None) -> store.Result:
    """Store that a refusal (`ref` its `at`) or the person's answer (`ref` the question's id, `answer` the answer's
    mark) was shown to the session. A line about an answer is marked, so that it names exactly that answer."""
    ref = store.clean(ref, store.REF)
    if about not in TOLD_ABOUT or not ref or (about == "answer") != (answer is not None) \
            or not (answer is None or fold.is_mark(answer)):
        return store.Result(False, BAD_VALUE)
    with ledger.lock():
        short = _known(fold.load(ledger), sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        ledger.append(STATUS, "told", short, sid, {"about": about, "ref": ref, "answer": answer},
                      mark=answer is not None)
        return store.Result(True)


def idle(ledger: store.Ledger, sid: str) -> store.Result:
    """Store `idle` for a running session, unless its last reply left background work running.
    A session the records never saw writes nothing."""
    with ledger.lock():
        pic = fold.load(ledger)
        short = _known(pic, sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        card = pic.session(sid)
        if card["state"] != "running":
            return store.Result(False, NOT_RUNNING)
        if card["background"] > 0:
            return store.Result(False, BACKGROUND_RUNNING)
        ledger.append(STATUS, "idle", short, sid, {"state": "idle"})
        return store.Result(True)


def end(ledger: store.Ledger, sid: str) -> store.Result:
    """Store a session's end. A session the records never saw writes nothing: there is nothing to end."""
    with ledger.lock():
        pic = fold.load(ledger)
        short = _known(pic, sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        if pic.session(sid)["state"] == "gone":
            return store.Result(False, ALREADY_GONE)
        ledger.append(STATUS, "end", short, sid, {"state": "gone"})
        return store.Result(True)


def _about(ledger: store.Ledger, sid: str, event: str, fields: dict) -> store.Result:
    """A line the dashboard writes for the person about a known session, marked under this machine's key."""
    with ledger.lock():
        short = _known(fold.load(ledger), sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        ledger.append(SESSIONS, event, short, sid, fields, mark=True)
        return store.Result(True)


def name(ledger: store.Ledger, sid: str, nickname: str) -> store.Result:
    """The dashboard only: give a known session a nickname; an empty one clears it."""
    return _about(ledger, sid, "name", {"name": store.clean(nickname, store.NAME)})


def archive(ledger: store.Ledger, sid: str) -> store.Result:
    """The dashboard only: archive a known session; its next prompt or block brings it back."""
    return _about(ledger, sid, "archive", {})


def unarchive(ledger: store.Ledger, sid: str) -> store.Result:
    """The dashboard only: bring an archived session back."""
    return _about(ledger, sid, "unarchive", {})


def tidy(ledger: store.Ledger, min_bytes: int = 0, deadline: Optional[float] = None,
         max_bytes: Optional[int] = None) -> int:
    """Move the status and helper lines the picture no longer needs to their archives (`fold.tidy_plan`), as one
    step under the lock, and return how many moved. It does nothing while status.jsonl is under `min_bytes` or over
    `max_bytes`, and gives up before a stage whose cost would pass `deadline` (a `time.monotonic()` value). An entry
    it cannot write through stops it before it writes, with one fixed word in hook.log. It prints nothing."""
    with ledger.lock():
        size = ledger.size(STATUS)
        if size < min_bytes or (max_bytes is not None and size > max_bytes) \
                or not _fits(deadline, size / TIDY_BYTES_PER_SECOND):
            return 0
        blocked = ledger.archive_blocked()
        if blocked is not None:
            store.log(ledger.root, paths.HOOK_LOG, blocked)
            return 0
        status = ledger.read(STATUS, pieces=True)
        helpers = ledger.read(HELPERS, pieces=True)
        if status.refused or helpers.refused:
            return 0
        moving_status, moving_helpers = fold.tidy_plan(fold.load(ledger), [rec for _, rec in status.pieces],
                                                       [rec for _, rec in helpers.pieces], deadline)
        status_cost = _writing(status) if moving_status else 0.0
        helpers_cost = _writing(helpers) if moving_helpers else 0.0
        if not (moving_status or moving_helpers) or not _fits(deadline, status_cost + helpers_cost):
            return 0
        moved = 0
        try:
            moved += ledger.archive(HELPERS, helpers, moving_helpers)
            if _fits(deadline, status_cost):
                moved += ledger.archive(STATUS, status, moving_status)
        except store.Stuck as stuck:
            store.log(ledger.root, paths.HOOK_LOG, stuck.token)
        return moved


def _fits(deadline: Optional[float], seconds: float) -> bool:
    return deadline is None or time.monotonic() + seconds <= deadline


def _writing(lines: store.Lines) -> float:
    """What writing one file's tidy may cost: its new file, its archive's new lines, their flushes and the rename."""
    return WRITE_SECONDS + (lines.stamp[1] if lines.stamp else 0) / WRITE_BYTES_PER_SECOND


def helper_start(ledger: store.Ledger, sid: str, agent_id: object, agent_type: object = "") -> store.Result:
    """Record a helper's start under its parent session; a start with no agent id is ignored."""
    agent = store.clean(agent_id, store.AGENT_ID) if isinstance(agent_id, str) else ""
    if not agent:
        return store.Result(False, NO_AGENT)
    kind = store.clean(agent_type, store.AGENT_TYPE) if isinstance(agent_type, str) else ""
    with ledger.lock():
        short = _known(fold.load(ledger), sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        ledger.append(HELPERS, "start", short, sid, {"agent_id": agent, "agent_type": kind})
        return store.Result(True)


def helper_stop(ledger: store.Ledger, sid: str, agent_id: object, agent_type: object = "") -> store.Result:
    """Record a helper's stop; one with no recorded start, or a second stop, writes nothing."""
    agent = store.clean(agent_id, store.AGENT_ID) if isinstance(agent_id, str) else ""
    if not agent:
        return store.Result(False, NO_AGENT)
    kind = store.clean(agent_type, store.AGENT_TYPE) if isinstance(agent_type, str) else ""
    with ledger.lock():
        pic = fold.load(ledger)
        short = _known(pic, sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        last = pic.helper(sid, agent)
        if last is None:
            return store.Result(False, NO_START)
        if last == "stop":
            return store.Result(False, ALREADY_STOPPED)
        ledger.append(HELPERS, "stop", short, sid, {"agent_id": agent, "agent_type": kind})
        return store.Result(True)


def record_file(ledger: store.Ledger, sid: str, agent_id: object, path: object) -> store.Result:
    """Record, marked, where Claude Code keeps a session's record (`agent_id` "") or one helper's, unless a line with a
    true mark already says so. The path is checked as text only; nothing opens it."""
    agent = agent_id if isinstance(agent_id, str) else None
    if agent is None or (agent and not _AGENT.fullmatch(agent)):
        return store.Result(False, NO_AGENT)
    if not _path_shape(path, sid, agent):
        return store.Result(False, BAD_PATH)
    with ledger.lock():
        if not ledger.has_key:
            return store.Result(False, NO_KEY)
        short = _known(fold.load(ledger), sid)
        if short is None:
            return store.Result(False, UNKNOWN_SESSION)
        for line in ledger.read(SESSIONS).records:
            if line.get("event") == "file" and line.get("sid") == sid and line.get("agent_id") == agent \
                    and ledger.marked(SESSIONS, line):
                return store.Result(False, ALREADY_RECORDED)
        ledger.append(SESSIONS, "file", short, sid, {"agent_id": agent, "path": path}, mark=True)
        return store.Result(True)


def _path_shape(path: object, sid: str, agent: str) -> bool:
    if not isinstance(path, str) or not path.startswith("/") or len(path) > store.FILE_PATH \
            or _CONTROL.search(path) or paths.surrogate(path) or "/../" in path or "/./" in path:
        return False
    return path.rsplit("/", 1)[-1] == ("agent-%s.jsonl" % agent if agent else "%s.jsonl" % sid)
