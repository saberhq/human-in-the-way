"""The hook: one entry for every event Claude Code sends. It records what the event says and prints only fixed text,
ids and checked paths. It never raises; an error becomes one fixed token in `hook.log`.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import List, Mapping, Optional, Tuple

from . import brand, brief, claims, config, fold, paths, sessions, statusblock, store, tasks

try:
    from . import service
except ImportError:
    service = None

MAX_INPUT = 4 * 1024 * 1024
MAX_PROMPT_OUTPUT = 9000

# Each event's time limit in hooks/hooks.json, in seconds. The lock is waited for this less MARGIN, FLOOR at least.
LIMITS = {
    "SessionStart": 5, "UserPromptSubmit": 5, "Stop": 5, "Notification": 3,
    "SubagentStart": 3, "SubagentStop": 3, "SessionEnd": 1,
}
MARGIN = 1.5
FLOOR = 0.5
HELPER_EVENTS = ("SubagentStart", "SubagentStop")

# The tokens the hook writes to hook.log. Fixed words.
UNKNOWN_EVENT = "unknown-event"
TOO_LARGE = "input-too-large"
BAD_INPUT = "bad-input"
NO_SESSION_ID = "no-session-id"
BAD_SESSION_ID = "bad-session-id"
UNKNOWN_SOURCE = "unknown-source"
LOCK_BUSY = "lock-busy"
TIDY = "tidy"
REFUSED = "refused"
NO_REPLY_FIELD = "no-reply-field"

# What a writer declines as a matter of course: nothing worth a log line.
ROUTINE = (
    sessions.ALREADY_RUNNING, sessions.ECHO, sessions.SAME_COUNT, sessions.NOT_RUNNING, sessions.ALREADY_GONE,
    sessions.NO_START, sessions.ALREADY_STOPPED, sessions.UNKNOWN_SESSION, claims.ALREADY_HELD,
    sessions.ALREADY_RECORDED, sessions.NO_KEY,
)
# The choice under which the hook records where Claude Code keeps each session's record.
READS = getattr(config, "READS", "reads.claude_code")
FOLLOW = "follow"

# What a prompt may print. Fixed sentences: only ids, ages and checked paths are filled in.
HEAD = "[%s]" % brand.HANDLE
CLAIMED = "You hold %s now."
ALSO_HELD = "Another session holds %s too: %s."
TASK_FILE = "Its file: %s"
HANDOFF = "Its newest hand-off: %s"
OPEN_ON_TASK = "Open questions on %s, do not ask them again: %s."
NO_TASK_FILE = "%s has no task file here, so nothing was taken. `" + brand.HANDLE + " task list` shows the tasks."
CHOICE = ("That names a choice of tasks, so nothing was taken. To take one, start a prompt with "
          "`pick up T<n>` naming only that task.")
QUOTED = "That quotes the pick-up phrase, so nothing was taken. To take a task, start a prompt with `pick up T<n>`."
ANSWER_FRAME = "%s · the person's answer on the dashboard, recorded text:"
ANSWERED = "%s · answered: act, then close with `" + brief.CLOSE_COMMAND + "`"
BUSY = "Your last STATUS block was not filed: the records were busy. If it still holds, end your next reply with it."
# The prompt the /away skill schedules, word for word. On it the hook tells nothing that is told once: an answer, a
# refusal or a busy notice waits for the next prompt.
KEEP_ALIVE = "keep-alive: reply with the single word ok. No tools, and no three-line report."
# At a session's start, where .ledger/config.local.json is there but does not turn the kit on here with a key.
TURN_ON_LOST = (HEAD + " .ledger/config.local.json is here but %s: no answer the person gives on the dashboard can "
                "reach a session until they turn the kit on here again. Tell the person; do not turn it on yourself.")
LOST_WHY = {
    config.LOST_ELSEWHERE: "was made for another folder, so the kit is off here",
    config.LOST_DAMAGED: "is damaged, so the kit is off here",
    config.LOST_NO_KEY: "holds no key",
}
LOST_NEWER = "was written by a newer version of the kit, so the kit is off here"


def main(argv: List[str]) -> int:
    """Run one event: `argv[0]` is its name, its JSON is on standard input. Always returns 0."""
    started = time.monotonic()
    try:
        out = run(argv[0] if argv else "", _read_input(), os.environ, started)
        if out:
            sys.stdout.buffer.write(out.encode("utf-8"))
            sys.stdout.buffer.flush()
    except BaseException as error:
        log_failure(error)
    return 0


def log_failure(error: BaseException, environ: Optional[Mapping[str, str]] = None) -> None:
    """Write an error's class name, and nothing else of it, to the project's `hook.log`. Never raises."""
    try:
        root = paths.hook_root(environ)
        if root is not None:
            store.log_error(root, paths.HOOK_LOG, error)
    except BaseException:
        pass


def _read_input() -> bytes:
    try:
        return sys.stdin.buffer.read(MAX_INPUT + 1) or b""
    except Exception:
        return b""


def lock_seconds(event: str, started: Optional[float] = None) -> float:
    """How long this event waits for the lock: its time limit less MARGIN and the time spent so far."""
    spent = time.monotonic() - started if started is not None else 0.0
    return max(FLOOR, LIMITS.get(event, 1) - MARGIN - spent)


def run(event: str, raw: bytes, environ: Mapping[str, str], started: Optional[float] = None) -> str:
    """Record one event and return the text it prints, which is empty for most."""
    started = time.monotonic() if started is None else started
    root = paths.hook_root(environ)
    if root is None:
        return ""
    try:
        gate = store.gate(root, check_git=event == "SessionStart")
        if gate.state == store.OFF:
            return _turn_on_lost(root) if event == "SessionStart" else ""
        cfg = config.load(root)
        if event == "SessionStart" and gate.sentence and not cfg.found \
                and any(where == paths.CONFIG for _, where in cfg.problems):
            return gate.sentence + "\n"
        if not cfg.on("reporting") or (event in HELPER_EVENTS and not cfg.on("roles")):
            return ""
        if not gate.on:
            return gate.sentence + "\n" if event == "SessionStart" and gate.sentence else ""
    except Exception as error:
        log_failure(error, environ)
        return ""
    if event not in HANDLERS:
        store.log(root, paths.HOOK_LOG, UNKNOWN_EVENT)
        return ""
    try:
        payload = _payload(root, raw)
        if payload is None:
            return ""
        sid = payload.get("session_id")
        if sid is None or sid == "":
            store.log(root, paths.HOOK_LOG, NO_SESSION_ID)
            return ""
        if not store.valid_sid(sid):
            store.log(root, paths.HOOK_LOG, BAD_SESSION_ID)
            return ""
        with store.Ledger(root) as ledger:
            return HANDLERS[event](_Call(root, cfg, ledger, sid, payload, lock_seconds(event, started),
                                         started + LIMITS[event] - MARGIN))
    except store.Busy:
        store.log(root, paths.HOOK_LOG, LOCK_BUSY)
        if event == "Stop" and statusblock.parse(payload.get("last_assistant_message"), None) is not None:
            store.mark_busy(root, sid)
    except store.Closed:
        pass
    except paths.Refused:
        store.log(root, paths.HOOK_LOG, REFUSED)
    except Exception as error:
        store.log_error(root, paths.HOOK_LOG, error)
    return ""


def _turn_on_lost(root: os.PathLike) -> str:
    """TURN_ON_LOST for a turn-on file that is there but does not turn the kit on here; empty where there is no such
    file, or reporting is off."""
    local = config.load_local(root)
    why = config.lost(local)
    if why is None or not config.load(root).on("reporting"):
        return ""
    return TURN_ON_LOST % (LOST_NEWER if config.newer(local) else LOST_WHY[why]) + "\n"


def _payload(root: os.PathLike, raw: bytes) -> Optional[dict]:
    if len(raw) > MAX_INPUT:
        store.log(root, paths.HOOK_LOG, TOO_LARGE)
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        value = None
    if not isinstance(value, dict) or paths.surrogate(value):
        store.log(root, paths.HOOK_LOG, BAD_INPUT)
        return None
    return value


class _Call:
    """One event's project, settings, open records folder, session id, input, lock wait, and the `time.monotonic()`
    by which its work should be done."""

    def __init__(self, root, cfg, ledger, sid, payload, seconds, deadline):
        self.root, self.cfg, self.ledger = root, cfg, ledger
        self.sid, self.payload, self.seconds, self.deadline = sid, payload, seconds, deadline

    def lock(self):
        return self.ledger.lock(seconds=self.seconds)

    def reads(self) -> bool:
        """True while the dashboard piece is on and this machine's choice says it may read Claude Code's own files."""
        if not hasattr(self, "_reads"):
            self._reads = self.cfg.on("dashboard") and \
                getattr(config.load_local(self.root), "choices", {}).get(READS) is True
        return self._reads

    def record_file(self, agent_id: str = "", key: str = "transcript_path") -> None:
        """While the piece and the choice are on: record the path Claude Code handed over, never opening it."""
        if self.reads():
            self.note(sessions.record_file(self.ledger, self.sid, agent_id, self.payload.get(key)), "file")

    def note(self, result: object, where: str) -> None:
        """Log a writer's fixed word when it declined for a reason that is not routine."""
        why = getattr(result, "why", None)
        if not getattr(result, "wrote", True) and why and why not in ROUTINE:
            store.log(self.root, paths.HOOK_LOG, "%s-%s" % (where, why))


# ---------------------------------------------------------------- the events

def _session_start(call: _Call) -> str:
    source = call.payload.get("source")
    if source not in sessions.SOURCES or source == "late":
        store.log(call.root, paths.HOOK_LOG, UNKNOWN_SOURCE)
        source = "startup"
    with call.lock():
        size = call.ledger.size(sessions.STATUS)
        tidying = sessions.TIDY_BYTES <= size <= sessions.TIDY_START_MAX
        if tidying:
            # Read once with each line's bytes, so that the fold and the tidy share the one read.
            call.ledger.read(sessions.STATUS, pieces=True)
            call.ledger.read(sessions.HELPERS, pieces=True)
        seen = sessions.seen(call.ledger, call.sid, source)
        call.note(seen, "seen")
        call.record_file()
        out = brief.compose(call.root, call.cfg, fold.load(call.ledger), call.sid) if seen.wrote else ""
        if not call.ledger.has_key:
            out = TURN_ON_LOST % LOST_WHY[config.LOST_NO_KEY] + "\n" + ("\n" + out if out else "")
        if tidying:
            try:
                sessions.tidy(call.ledger, sessions.TIDY_BYTES, call.deadline, sessions.TIDY_START_MAX)
            except Exception as error:
                store.log_error(call.root, paths.HOOK_LOG, error, TIDY)
    _follow(call)
    return out


def _follow(call: _Call) -> None:
    """Point this project's always-on dashboard at this kit, where the service module says it should."""
    follow = getattr(service, "follow", None)
    if follow is None:
        return
    try:
        follow(call.root, paths.plugin_root())
    except Exception as error:
        store.log_error(call.root, paths.HOOK_LOG, error, FOLLOW)


def _pick_up(call: _Call, prompt: object) -> Tuple[Optional[str], Optional[str]]:
    """The task a prompt claims, or the fixed line for a pick-up that claims nothing."""
    found = statusblock.pick_up(prompt)
    if found is None or found.kind == statusblock.QUESTION:
        return None, None
    if found.kind == statusblock.CHOICE:
        return None, CHOICE
    if found.kind == statusblock.QUOTED:
        return None, QUOTED
    if call.cfg.on("tasks") and tasks.get(call.root, call.cfg, found.task) is None:
        return None, NO_TASK_FILE % found.task
    return found.task, None


def _user_prompt(call: _Call) -> str:
    task, said = _pick_up(call, call.payload.get("prompt"))
    found = (brief.task_path(call.root, call.cfg, task), brief.handoff_path(call.root, call.cfg, task)) \
        if task else (None, None)
    out: List[str] = [said] if said else []
    with call.lock():
        prompted = sessions.prompt(call.ledger, call.sid, task)
        call.note(prompted, "prompt")
        if prompted.short is None:
            return ""
        call.record_file()
        if task is not None:
            claimed = claims.claim(call.ledger, call.sid, task, "pick-up")
            call.note(claimed, "claim")
            if claimed.wrote:
                out.extend(_claimed(call, task, claimed.others, found))
        pic = fold.load(call.ledger)
        if prompted.brief:
            out.append(brief.compose(call.root, call.cfg, pic, call.sid).rstrip("\n"))
        if not is_keep_alive(call.payload.get("prompt")):
            _tell_once(call, pic, out)
    if not out:
        return ""
    if not out[0].startswith(HEAD):
        out.insert(0, HEAD)
    return "\n".join(out) + "\n"


def is_keep_alive(prompt: object) -> bool:
    return isinstance(prompt, str) and prompt.strip() == KEEP_ALIVE


def _tell_once(call: _Call, pic: object, out: List[str]) -> None:
    """Add to `out` what waits to be told once: a busy notice, a refusal, the person's answers, then the answered
    questions still open."""
    if call.ledger.take_busy(call.sid):
        out.append(BUSY)

    refusal = pic.untold_refusal(call.sid)
    if refusal is not None:
        out.append(refusal["sentence"])
        call.note(sessions.told(call.ledger, call.sid, "invalid", refusal["at"]), "told")

    size = len(HEAD) + 1 + sum(len(line) + 1 for line in out)
    for answer in pic.untold_answers(call.sid):
        given = ANSWER_FRAME % answer["id"] + "\n" + answer["text"]
        # Past the deadline Claude Code may drop what this prints: the answer waits for the next prompt.
        if size + len(given) + 1 > MAX_PROMPT_OUTPUT or time.monotonic() > call.deadline:
            break
        out.append(given)
        size += len(given) + 1
        call.note(sessions.told(call.ledger, call.sid, "answer", answer["id"], answer["mark"]), "told")

    for ask in fold.load(call.ledger).answered_open(call.sid):
        line = ANSWERED % (ask["id"], ask["id"])
        if size + len(line) + 1 > MAX_PROMPT_OUTPUT:
            break
        out.append(line)
        size += len(line) + 1


def _claimed(call: _Call, task: str, others: List[str], found: Tuple[Optional[str], Optional[str]]) -> List[str]:
    lines = [CLAIMED % task]
    if others:
        lines.append(ALSO_HELD % (task, ", ".join(others)))
    task_file, handoff = found
    if task_file:
        lines.append(TASK_FILE % task_file)
    if handoff:
        lines.append(HANDOFF % handoff)
    pic = fold.load(call.ledger)
    listed = ["%s %s %s" % (ask["id"], ask["type"], brief.age(ask["opened"], pic.now))
              for ask in pic.open_asks_on(task)]
    if listed:
        lines.append(OPEN_ON_TASK % (task, ", ".join(listed)))
    return lines


def _stop(call: _Call) -> str:
    background = call.payload.get("background_tasks")
    count = len(background) if isinstance(background, list) else 0
    reply = call.payload.get("last_assistant_message")
    with call.lock():
        call.record_file()
        pic = fold.load(call.ledger)
        if not isinstance(reply, str):
            store.log(call.root, paths.HOOK_LOG, NO_REPLY_FIELD)
            card = pic.session(call.sid)
            if not (card and (card["refused"] or {}).get("reason") == statusblock.NO_REPLY_TEXT):
                call.note(sessions.invalid(call.ledger, call.sid, statusblock.NO_REPLY_TEXT), "invalid")
            return ""
        parsed = statusblock.parse(reply, pic.short_for(call.sid))
        if isinstance(parsed, statusblock.Block):
            call.note(sessions.file_block(call.ledger, call.sid, parsed, count, _retired(call, parsed)), "block")
        elif isinstance(parsed, statusblock.Refusal):
            call.note(sessions.invalid(call.ledger, call.sid, parsed.reason), "invalid")
        else:
            call.note(sessions.tick(call.ledger, call.sid, count), "tick")
    return ""


def _retired(call: _Call, parsed: statusblock.Block) -> set:
    """The block's task when its file says it is retired: the only task this block could take back."""
    if not parsed.task or parsed.state == "returned" or not call.cfg.on("tasks"):
        return set()
    found = tasks.get(call.root, call.cfg, parsed.task)
    return {parsed.task} if found is not None and found.status == "retired" else set()


def _notification(call: _Call) -> str:
    if call.payload.get("notification_type") != "idle_prompt":
        return ""
    with call.lock():
        result = sessions.idle(call.ledger, call.sid)
        if not result.wrote and result.why == sessions.BACKGROUND_RUNNING:
            store.log(call.root, paths.HOOK_LOG, "idle-" + result.why)
    return ""


def _helper(write, where: str):
    def handle(call: _Call) -> str:
        with call.lock():
            result = write(call.ledger, call.sid, call.payload.get("agent_id"), call.payload.get("agent_type"))
            call.note(result, where)
            agent = call.payload.get("agent_id")
            if write is sessions.helper_stop and isinstance(agent, str) and agent:
                call.record_file(agent, "agent_transcript_path")
        return ""
    return handle


def _session_end(call: _Call) -> str:
    with call.lock():
        call.note(sessions.end(call.ledger, call.sid), "end")
    return ""


HANDLERS = {
    "SessionStart": _session_start,
    "UserPromptSubmit": _user_prompt,
    "Stop": _stop,
    "Notification": _notification,
    "SubagentStart": _helper(sessions.helper_start, "helper"),
    "SubagentStop": _helper(sessions.helper_stop, "helper"),
    "SessionEnd": _session_end,
}
