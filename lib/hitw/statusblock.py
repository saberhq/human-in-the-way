"""The three lines a session ends a reply with, and the pick-up phrase a person types: pure parsers, no clock, no file."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional, Union

from . import clock

STATES = ("running", "waiting", "returned")
ASK_TYPES = ("decision", "review", "fyi")
SET_BY_HOOKS = ("idle", "gone")

# Why a block was refused: the codes stored on an `invalid` line.
NOT_YOUR_ID = "not-your-id"
BAD_STATUS_LINE = "bad-status-line"
UNKNOWN_STATE = "unknown-state"
BAD_TASK = "bad-task"
BAD_EXPECT_BY = "bad-expect-by"
UNKNOWN_ASK_TYPE = "unknown-ask-type"
WAITING_NEEDS_A_QUESTION = "waiting-needs-a-question"
QUESTION_NEEDS_A_MARK = "question-needs-a-mark"
QUESTION_NEEDS_A_REC = "question-needs-a-rec"
TEXT_AFTER_BLOCK = "text-after-block"
NO_REPLY_TEXT = "no-reply-text"
BLOCK_NOT_FLUSH = "block-not-flush"

# The reasons `parse` refuses a block for; NO_REPLY_TEXT is the hook's own.
PARSER_REASONS = (
    BLOCK_NOT_FLUSH, BAD_STATUS_LINE, NOT_YOUR_ID, BAD_TASK, UNKNOWN_STATE, BAD_EXPECT_BY,
    UNKNOWN_ASK_TYPE, WAITING_NEEDS_A_QUESTION, QUESTION_NEEDS_A_MARK, QUESTION_NEEDS_A_REC, TEXT_AFTER_BLOCK,
)
REASONS = PARSER_REASONS + (NO_REPLY_TEXT,)

_NOT_FILED = "Your last status block was not filed: "
SENTENCES = {
    NOT_YOUR_ID: _NOT_FILED + "it named a short id that is not yours. Use the id your brief gave you.",
    BAD_STATUS_LINE: _NOT_FILED + "its STATUS line could not be read. "
                                  "The form is STATUS · <your id> · <T<n> or —> · <running, waiting or returned>.",
    UNKNOWN_STATE: _NOT_FILED + "the state must be one word: running, waiting or returned.",
    BAD_TASK: _NOT_FILED + "the task must be T<n>, or — for none.",
    BAD_EXPECT_BY: _NOT_FILED + "expect_by takes a time of day as HH:MM; give — or leave it out for no time.",
    UNKNOWN_ASK_TYPE: _NOT_FILED + "the ASK line must start with decision, review or fyi.",
    WAITING_NEEDS_A_QUESTION: _NOT_FILED + "waiting needs an ASK line with a decision or a review.",
    QUESTION_NEEDS_A_MARK: _NOT_FILED + "the ASK line needs a question, and a decision or review needs a question mark.",
    QUESTION_NEEDS_A_REC: _NOT_FILED + "a decision or review needs rec: and what you would do.",
    TEXT_AFTER_BLOCK: _NOT_FILED + "the block must be the last lines of the reply, with nothing after it.",
    BLOCK_NOT_FLUSH: _NOT_FILED + "it was indented, quoted or in a code block. Write the three lines flush left "
                                  "and outside any code block.",
    NO_REPLY_TEXT: "Your status blocks cannot be filed here: this Claude Code does not pass a reply's text to hooks. "
                   "Claude Code 2.1.47 or later does.",
}

# What a pick-up phrase turned out to be.
CLAIM = "claim"
QUESTION = "question"
CHOICE = "choice"
QUOTED = "quoted"

_NUMBER = r"[1-9][0-9]{0,5}"
_TASK = re.compile(r"T" + _NUMBER)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FLUSH = re.compile(r"^ {0,3}(?=\S)")
_STATUS = re.compile(r"^ {0,3}STATUS[ \t]*([·|].*)$")
_STATUS_COLON = re.compile(r"^ {0,3}STATUS[ \t]*:(.*)$")
_ARROW = re.compile(r"^ {0,3}(?:→|->)(.*)$")
_ASK = re.compile(r"^ {0,3}ASK\s*:(.*)$")
_SEP = re.compile(r"[·|]")
_EXPECT = re.compile(r"^expect[ _-]by\b\s*:?\s*(.*)$", re.IGNORECASE)
_HHMM = re.compile(r"([01]?[0-9]|2[0-3]):([0-5][0-9])")
_WAITING_ON = re.compile(r"^waiting[ _-]on\b\s*:?\s*(.*)$", re.IGNORECASE)
_NO_TASK = ("—", "–", "-")
# A value that means none: absent, empty, or a dash of any kind.
_NONE = ("", "—", "–", "-")
_QUOTE_MARK = re.compile(r"^[ \t]*(?:>[ \t]?)*")
_ASK_HEAD = re.compile(r"^\s*([A-Za-z]+)(?:\s*(?:—|–|-|:)\s*|\s+|$)(.*)$")
_REC = re.compile(r"\brec\s*:\s*", re.IGNORECASE)
_OPTIONS = re.compile(r"\boptions\s*:\s*", re.IGNORECASE)

_ELEMENT = re.compile(r"\s*<([A-Za-z][\w:-]*)(?:\s[^<>]*)?>")
MAX_ELEMENTS = 20
_PICK_UP = re.compile(r"^pick\s+up\s+T(%s)(?![\w-])(.*)$" % _NUMBER, re.IGNORECASE)
_EITHER = re.compile(r"^pick\s+up\s+(?:either|one\s+of)\b", re.IGNORECASE)
_A_CHOICE = re.compile(r"^\s*(?:/|,|\bor\b)\s*T[0-9]", re.IGNORECASE)
_QUOTES = "\"'“”‘’«»`>"


@dataclass(frozen=True)
class Block:
    """A block that passed every rule. `expect_by` is the time as written, `HH:MM`."""

    short: str
    task: Optional[str]
    state: str
    expect_by: Optional[str] = None
    waiting_on: Optional[str] = None
    pointer: Optional[str] = None
    ask_type: Optional[str] = None
    question: Optional[str] = None
    rec: Optional[str] = None
    options: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class Refusal:
    """A block that broke a rule; `reason` is one of REASONS."""

    reason: str

    @property
    def sentence(self) -> str:
        return SENTENCES[self.reason]


@dataclass(frozen=True)
class PickUp:
    """What the first line of a prompt says about taking a task: `kind` is CLAIM, QUESTION, CHOICE or QUOTED."""

    kind: str
    task: str


def _layout(lines: List[str]) -> List[bool]:
    """For each line, whether it may hold a block line: outside a fence, flush left, not in a quote.

    A quote runs on through every non-blank line after it, as Markdown reads it.
    """
    usable = []
    fence: Optional[str] = None
    quoted = False
    for line in lines:
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence) \
                    and not line[opened.end():].strip():
                fence = None
            usable.append(False)
            continue
        if opened:
            fence = opened.group(1)
            quoted = False
            usable.append(False)
            continue
        if line.lstrip(" ").startswith(">"):
            quoted = True
        elif not line.strip():
            quoted = False
        usable.append(bool(_FLUSH.match(line)) and not quoted)
    return usable


def _candidate(line: str) -> bool:
    """A line that means to be a STATUS line: `STATUS` then `·` or `|`, or `STATUS:` with a separator after it."""
    if _STATUS.match(line):
        return True
    colon = _STATUS_COLON.match(line)
    return colon is not None and ("·" in colon.group(1) or "|" in colon.group(1))


def parse(text: object, own_short_id: Optional[str]) -> Union[Block, Refusal, None]:
    """The block that ends a reply, a refusal with its reason, or None when the reply ends with no block."""
    if not isinstance(text, str) or not text.strip():
        return None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    usable = _layout(lines)
    start = None
    for index in range(len(lines) - 1, -1, -1):
        if usable[index] and _candidate(lines[index]):
            start = index
            break
    unflushed = _unflushed(lines, usable)
    if unflushed is not None and (start is None or unflushed > start):
        return Refusal(BLOCK_NOT_FLUSH)
    if start is None:
        return None

    pointer_line: Optional[str] = None
    ask_line: Optional[str] = None
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        arrow = _ARROW.match(line) if usable[index] else None
        ask = _ASK.match(line) if usable[index] else None
        if arrow and pointer_line is None:
            pointer_line = arrow.group(1)
        elif ask and ask_line is None:
            ask_line = ask.group(1)
        else:
            return Refusal(TEXT_AFTER_BLOCK)

    plain = _STATUS.match(lines[start])
    if plain is None:
        return Refusal(BAD_STATUS_LINE)
    found = _status_line(plain.group(1), own_short_id)
    if isinstance(found, Refusal):
        return found
    short, task, state, expect_by, waiting_on = found

    pointer = None
    if pointer_line is not None:
        pointer = pointer_line.strip() or None

    ask_type = question = rec = None
    options: List[str] = []
    if ask_line is not None:
        asked = _ask_line(ask_line)
        if isinstance(asked, Refusal):
            return asked
        ask_type, question, rec, options = asked
    if state == "waiting" and ask_type not in ("decision", "review"):
        return Refusal(WAITING_NEEDS_A_QUESTION)

    return Block(short, task, state, expect_by, waiting_on, pointer, ask_type, question, rec, options)


def _unflushed(lines: List[str], usable: List[bool]) -> Optional[int]:
    """Where a block would start that ends the reply as written, but indented, quoted or fenced: its STATUS line's
    index, read with each line's indent and quote marks taken off and fence lines dropped. None when the reply's
    last lines are no such block, or when that block stands flush left as it is."""
    flat = []
    for line in lines:
        bare = _QUOTE_MARK.sub("", line, count=1)
        flat.append("" if _FENCE.match(bare.lstrip()) else bare)
    for index in range(len(flat) - 1, -1, -1):
        line = flat[index]
        if not line.strip():
            continue
        if _candidate(line):
            return None if usable[index] else index
        if not (_ARROW.match(line) or _ASK.match(line)):
            return None
    return None


def _status_line(rest: str, own_short_id: Optional[str]):
    fields = [part.strip() for part in _SEP.split(rest)]
    fields = [part for part in fields if part]
    if len(fields) < 3:
        return Refusal(BAD_STATUS_LINE)
    short, task_field, state = fields[0], fields[1], fields[2]
    if not own_short_id or short != own_short_id:
        return Refusal(NOT_YOUR_ID)
    if task_field in _NO_TASK:
        task = None
    elif _TASK.fullmatch(task_field):
        task = task_field
    else:
        return Refusal(BAD_TASK)
    if state not in STATES:
        return Refusal(UNKNOWN_STATE)

    expect_by = waiting_on = None
    seen = set()
    for extra in fields[3:]:
        if extra in STATES or extra in SET_BY_HOOKS:
            return Refusal(UNKNOWN_STATE)
        expect = _EXPECT.match(extra)
        waiting = _WAITING_ON.match(extra)
        if expect and "expect" not in seen:
            seen.add("expect")
            value = expect.group(1).strip()
            time = _HHMM.fullmatch(value)
            if time:
                expect_by = "%02d:%s" % (int(time.group(1)), time.group(2))
            elif value not in _NONE:
                return Refusal(BAD_EXPECT_BY)
        elif waiting and "waiting" not in seen:
            seen.add("waiting")
            value = waiting.group(1).strip()
            waiting_on = None if value in _NONE else value
        else:
            return Refusal(BAD_STATUS_LINE)
    return short, task, state, expect_by, waiting_on


def _ask_line(rest: str):
    head = _ASK_HEAD.match(rest)
    if not head or head.group(1).lower() not in ASK_TYPES:
        return Refusal(UNKNOWN_ASK_TYPE)
    kind = head.group(1).lower()
    body = head.group(2).strip()
    rec = None
    options: List[str] = []
    marker = _REC.search(body)
    if marker:
        question = body[:marker.start()].strip()
        rec = body[marker.end():].strip()
        listed = _OPTIONS.search(rec)
        if listed:
            options = [item.strip() for item in rec[listed.end():].split(",") if item.strip()]
            rec = rec[:listed.start()].strip()
    else:
        question = body
    if not question:
        return Refusal(QUESTION_NEEDS_A_MARK)
    if kind != "fyi":
        if "?" not in question:
            return Refusal(QUESTION_NEEDS_A_MARK)
        if not rec:
            return Refusal(QUESTION_NEEDS_A_REC)
    return kind, question, rec or None, options


def expect_by_at(hhmm: str, now: datetime) -> str:
    """The stored form of `expect_by`: that time today in now's offset, or tomorrow when it has passed."""
    found = _HHMM.fullmatch(hhmm or "")
    if not found:
        raise ValueError("not a time of day")
    at = now.replace(hour=int(found.group(1)), minute=int(found.group(2)), second=0, microsecond=0)
    if at < now:
        at += timedelta(days=1)
    return clock.iso(at)


def _first_line(prompt: str) -> str:
    """The prompt's first line after the elements in angle brackets at its very start (MAX_ELEMENTS at most)."""
    pos = 0
    for _ in range(MAX_ELEMENTS):
        opened = _ELEMENT.match(prompt, pos)
        if not opened:
            break
        closing = prompt.find("</%s>" % opened.group(1), opened.end())
        if closing < 0:
            break
        end = closing + len(opened.group(1)) + 3
        newline = prompt.find("\n", end)
        newline = len(prompt) if newline < 0 else newline
        if prompt[end:newline].strip():
            break
        pos = newline
    while pos < len(prompt) and prompt[pos].isspace():
        pos += 1
    newline = prompt.find("\n", pos)
    return prompt[pos:newline if newline >= 0 else len(prompt)].strip()


def pick_up(prompt: object) -> Optional[PickUp]:
    """What a prompt's first line says about picking up a task, or None when it says nothing."""
    if not isinstance(prompt, str):
        return None
    line = _first_line(prompt.replace("\r\n", "\n"))
    quoted = False
    if line and line[0] in _QUOTES:
        quoted = True
        line = line.lstrip(_QUOTES + " ")
    if _EITHER.match(line):
        listed = re.search(r"\bT(%s)(?![\w-])" % _NUMBER, line)
        return PickUp(QUOTED if quoted else CHOICE, "T" + listed.group(1)) if listed else None
    found = _PICK_UP.match(line)
    if not found:
        return None
    task = "T" + found.group(1)
    after = found.group(2)
    if quoted:
        return PickUp(QUOTED, task)
    if after.lstrip().startswith("?"):
        return PickUp(QUESTION, task)
    if _A_CHOICE.match(after):
        return PickUp(CHOICE, task)
    return PickUp(CLAIM, task)
