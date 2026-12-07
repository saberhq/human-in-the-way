"""The brief a session is handed at its start: its short id, the three lines' rules, the open questions, its task.

It holds fixed text with only ids, counts, ages and checked paths filled in: never a text a session or a file wrote.
"""
from __future__ import annotations

import os
import re
from typing import List, Optional

from . import brand, clock, config, fold, handoffs, refs, statusblock, store, tasks

LIMIT = 1800
MAX_PATH = 160
MAX_SLUG = 60

CLOSE_COMMAND = brand.HANDLE + " ask close %s"
LIST_COMMAND = brand.HANDLE + " asks"

HEAD = "[%s] This project keeps a record of its sessions. Your short id here is %%s." % brand.HANDLE
FORM = (
    "End a reply that ends a piece of work with these lines, last in the reply, flush left and outside any code "
    "block:\n"
    "STATUS · %s · <T<n> or —> · <running|waiting|returned>\n"
    "→ <the file that holds the result>\n"
    "ASK: <decision|review|fyi> — <the question?> rec: <what you would do>\n"
    "Add · expect_by HH:MM to the STATUS line when you expect to be done by a time, and · waiting_on: <who> when "
    "you wait on someone."
)
# Each reason the parser refuses a block for, as the brief names it.
REFUSALS = {
    statusblock.BLOCK_NOT_FLUSH: "the lines are indented, quoted or in a code block",
    statusblock.BAD_STATUS_LINE: "the STATUS line cannot be read",
    statusblock.NOT_YOUR_ID: "it names an id that is not yours: report only about yourself",
    statusblock.BAD_TASK: "the task is not T<n> or —",
    statusblock.UNKNOWN_STATE: "the state is not running, waiting or returned",
    statusblock.BAD_EXPECT_BY: "expect_by is not HH:MM (— or nothing for none)",
    statusblock.UNKNOWN_ASK_TYPE: "the ASK is not a decision, review or fyi",
    statusblock.WAITING_NEEDS_A_QUESTION: "it says waiting without an ASK that is a decision or a review",
    statusblock.QUESTION_NEEDS_A_MARK: "the ASK has no question, or a decision or review has no question mark",
    statusblock.QUESTION_NEEDS_A_REC: "a decision or a review has no rec:",
    statusblock.TEXT_AFTER_BLOCK: "anything follows it",
}
RULES = (
    "Only the STATUS line is required. A block is not filed, and your next prompt says why, when:\n"
    + ";\n".join("- " + REFUSALS[reason] for reason in statusblock.PARSER_REASONS) + ".\n"
    "Use fyi for news that needs no answer. A reply that ends work without the lines shows to the person "
    "as unreported."
)
QUESTIONS = "Open questions in this project. Do not ask them again:"
QUESTION = "- %s · %s · %s · %s · asked by %s"
YOU = "you"
TERMINAL = "the terminal"
ANSWERED = " · answered: act, then close with `%s`"
MORE = "- and %d more: `%s` lists them."
OWNED = "You own %s."
OWNED_FILE = "You own %s. Its file: %s"
HANDOFF = "Its newest hand-off: %s"

_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*")


def shown_path(rel: object) -> Optional[str]:
    """A path from the project's files as it may be printed: plain letters, digits, `._-/`, short; else None."""
    if not isinstance(rel, str) or len(rel) > MAX_PATH or not _PATH.fullmatch(rel) or ".." in rel.split("/"):
        return None
    return rel


def age(stamp: object, now=None) -> str:
    """A stored time's age in a few characters: 5m, 3h, 2d."""
    seconds = clock.age_seconds(stamp, now)
    if seconds is None:
        return "?"
    if seconds < 60:
        return "<1m"
    if seconds < 3600:
        return "%dm" % (seconds // 60)
    if seconds < 48 * 3600:
        return "%dh" % (seconds // 3600)
    return "%dd" % (seconds // 86400)


def task_path(root: os.PathLike, cfg: config.Config, task_id: str) -> Optional[str]:
    """The printable path of a task's file, or None when the tasks piece is off or the file is not there."""
    if not cfg.on("tasks"):
        return None
    found = tasks.get(root, cfg, task_id)
    return shown_path(found.path) if found is not None else None


def handoff_path(root: os.PathLike, cfg: config.Config, task_id: str) -> Optional[str]:
    """The printable path of a task's newest hand-off, or None."""
    if not cfg.on("tasks"):
        return None
    found = handoffs.newest(root, cfg, task_id)
    if found is None or len(found.slug) > MAX_SLUG:
        return None
    return shown_path(found.path)


def owned_task(pic: fold.Picture, sid: str) -> Optional[str]:
    """The task this session owns: the one it last named when it owns it, else its newest-numbered one."""
    card = pic.session(sid)
    if card is not None and card["task"] and pic.owner_sid(card["task"]) == sid:
        return card["task"]
    mine = [task for task in pic.owners() if pic.owner_sid(task) == sid]
    return mine[-1] if mine else None


def _question(pic: fold.Picture, ask: dict, sid: str) -> str:
    asker = pic.asker_sid(ask["id"])
    if asker == sid:
        who = YOU
    elif asker is None:
        who = TERMINAL
    else:
        who = ask["session"] or "?"
    line = QUESTION % (ask["id"], ask["type"], ask["task"] or "—", age(ask["opened"], pic.now), who)
    if pic.target(ask["id"]) == sid and pic.acted_on(ask["id"]):
        line += ANSWERED % (CLOSE_COMMAND % ask["id"])
    return line


def compose(root: os.PathLike, cfg: config.Config, pic: fold.Picture, sid: str) -> str:
    """The brief from a picture already folded; empty when the session cannot be given a short id."""
    short = pic.short_for(sid)
    if short is None:
        return ""
    head = [HEAD % short, FORM % short, RULES]

    tail: List[str] = []
    task = owned_task(pic, sid)
    if task is not None:
        path = task_path(root, cfg, task)
        tail.append(OWNED_FILE % (task, path) if path else OWNED % task)
        handoff = handoff_path(root, cfg, task)
        if handoff:
            tail.append(HANDOFF % handoff)

    asks = sorted(pic.open_asks(), key=lambda ask: refs.number(ask["id"]))
    shown: List[str] = []
    for ask in asks:
        trial = shown + [_question(pic, ask, sid)]
        if len(_assemble(head, trial, len(asks) - len(trial), tail)) > LIMIT:
            break
        shown = trial
    return _assemble(head, shown, len(asks) - len(shown), tail)


def _assemble(head: List[str], questions: List[str], more: int, tail: List[str]) -> str:
    parts = list(head)
    if questions or more:
        lines = [QUESTIONS] + questions
        if more:
            lines.append(MORE % (more, LIST_COMMAND))
        parts.append("\n".join(lines))
    if tail:
        parts.append("\n".join(tail))
    return "\n\n".join(parts) + "\n"


def text(root: os.PathLike, sid: str) -> str:
    """What a session is handed at its start; empty when the kit is off or paused here, or reporting is off."""
    try:
        if not store.valid_sid(sid) or not store.gate(root).on:
            return ""
        cfg = config.load(root)
        if not cfg.on("reporting"):
            return ""
        return compose(root, cfg, fold.load(root), sid)
    except Exception:
        return ""
