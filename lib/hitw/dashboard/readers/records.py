"""What the dashboard takes from one of Claude Code's records: counts read incrementally, the files read and changed,
and the log a page at a time from the end; a key that is absent or of another type leaves its cell out."""
from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
from typing import Dict, List, Optional, Tuple

from ... import clock

BLOCK = 4 << 20
PASS_BYTES = 64 << 20
MAX_LINE = 16 << 20
PAGE = 40
PAGE_BYTES = 8 << 20
COUNT_BYTES = 32 << 20
COUNT_FILES = 16
COUNT_MARK = 64
FILES_MAX = 400
PENDING_MAX = 2000
TEXT_MAX = 20000
LINE_MAX = 120
CMD_MAX = 400
CALLS_MAX = 300
RANGES_MAX = 64
SPENT_IDS_MAX = 2000
ID_MAX = 200

FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit")
# Bytes that mark a line worth parsing; any other line is skipped unread.
_WANTED = (b'"assistant"', b'"user"', b'"custom-title"', b'"ai-title"', b'"system"')
# Text Claude Code wraps around what a person typed: reminders, command echoes, the editor's selection.
_WRAPPED = re.compile(r"<(system-reminder|command-name|command-message|command-args|local-command-stdout|"
                      r"local-command-stderr|local-command-caveat|ide_selection|ide_opened_file|user-prompt-submit-hook)"
                      r">[\s\S]*?</\1>")
_SURROGATE = re.compile("[\ud800-\udfff]")
_DROP_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})


def text(value: object, limit: int = TEXT_MAX) -> Optional[str]:
    """A string from a record, whole lines kept, lone surrogates and other control characters gone, cut to `limit`."""
    if not isinstance(value, str):
        return None
    value = _SURROGATE.sub("�", value)
    kept = "".join(ch for ch in value if ch in "\n\t" or unicodedata.category(ch) not in _DROP_CATEGORIES)
    kept = kept.strip()
    return kept[:limit] if kept else None


def _visible(value: object, limit: int = TEXT_MAX) -> Optional[str]:
    """Whether `text` would give a string: its first character that stays, or None."""
    if not isinstance(value, str):
        return None
    for ch in value:
        kind = unicodedata.category(ch)
        if kind == "Cs" or (kind not in _DROP_CATEGORIES and not ch.isspace()):
            return ch
    return None


def one_line(value: object, limit: int = LINE_MAX) -> Optional[str]:
    """A string from a record as one line of at most `limit` characters, cleaned as a nickname is."""
    if not isinstance(value, str):
        return None
    value = unicodedata.normalize("NFKC", _SURROGATE.sub("�", value))
    kept = " ".join("".join(" " if unicodedata.category(ch) in _DROP_CATEGORIES else ch for ch in value).split())
    if len(kept) > limit:
        kept = kept[:limit - 1].rstrip() + "…"
    return kept or None


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


def _time(value: object) -> Optional[str]:
    moment = clock.parse(value) if isinstance(value, str) and len(value) <= 64 else None
    return clock.iso(moment) if moment is not None else None


def load(raw: bytes) -> Optional[dict]:
    """One line as a record; None when it is not one."""
    try:
        record = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def _mark(fd: int, end: int) -> bytes:
    """The COUNT_MARK bytes just before `end`; another file under the same inode and size shows here."""
    size = min(COUNT_MARK, end)
    return os.pread(fd, size, end - size)


# ---------------------------------------------------------------- the counts

class Counts:
    """What one record file holds, so far: its counts, and for a session's own file the files it read and changed."""

    def __init__(self, own: bool):
        self.own = own
        self.ident: Optional[Tuple[int, int]] = None
        self.seen = 0
        self.mark = b""
        self.skipping = False
        self.skipped_lines = 0
        self.context = 0
        self.total = 0
        self.spent = False
        self.model: Optional[str] = None
        self.title: Optional[str] = None
        self.ai_title: Optional[str] = None
        self.first: Optional[str] = None
        self.last: Optional[str] = None
        self.calls = 0
        self.failed = 0
        self.pending: Dict[str, dict] = {}
        self.files: Dict[str, dict] = {}
        self.spent_by_id: Dict[str, int] = {}

    def start_over(self, ident: Tuple[int, int]) -> None:
        self.__init__(self.own)
        self.ident = ident

    def feed(self, fd: int, root: str) -> None:
        """Read what the file gained since the last look: PASS_BYTES at most, a line over MAX_LINE skipped, a
        half-written last line left for the next look."""
        info = os.fstat(fd)
        ident = (info.st_dev, info.st_ino)
        if ident != self.ident or info.st_size < self.seen or _mark(fd, self.seen) != self.mark:
            self.start_over(ident)
        size, budget = info.st_size, PASS_BYTES
        while self.seen < size and budget > 0:
            chunk = os.pread(fd, min(BLOCK, size - self.seen, budget), self.seen)
            if not chunk:
                break
            budget -= len(chunk)
            if self.skipping:
                end = chunk.find(b"\n")
                self.seen += len(chunk) if end < 0 else end + 1
                self.skipping = end < 0
                continue
            cut = chunk.rfind(b"\n")
            if cut >= 0:
                for raw in chunk[:cut].split(b"\n"):
                    self.line(raw, root)
                self.seen += cut + 1
                continue
            line, used, whole = _long_line(fd, self.seen, size, chunk)
            budget -= used - len(chunk)
            if not whole and used <= MAX_LINE:
                break
            self.seen += used
            if line is None:
                self.skipped_lines += 1
                self.skipping = not whole
            else:
                self.line(line, root)
        self.mark = _mark(fd, self.seen)

    def line(self, raw: bytes, root: str) -> None:
        if not any(word in raw for word in _WANTED):
            return
        record = load(raw)
        if record is None:
            return
        kind = record.get("type")
        if kind == "custom-title":
            self.title = one_line(record.get("customTitle")) or self.title
            return
        if kind == "ai-title":
            self.ai_title = one_line(record.get("aiTitle")) or self.ai_title
            return
        if kind not in ("assistant", "user"):
            return
        at = _time(record.get("timestamp"))
        if at:
            self.first = self.first or at
            self.last = at
        message = _dict(record.get("message"))
        if kind == "assistant":
            self.assistant(message, root)
        else:
            self.results(record, message)

    def assistant(self, message: dict, root: str) -> None:
        usage = _dict(message.get("usage"))
        fresh, read, made, out = (_int(usage.get(key)) for key in
                                  ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
                                   "output_tokens"))
        if fresh + read + made and self.own:
            self.context = fresh + read + made
        self.spent = self.spent or bool(fresh + read + made + out)
        self.spend(message.get("id"), fresh + made + out)
        model = one_line(message.get("model"))
        if model:
            self.model = model
        for block in _list(message.get("content")):
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            self.calls += 1
            name = block.get("name")
            if not self.own or name not in FILE_TOOLS:
                continue
            target = shown_path(_dict(block.get("input")).get("file_path")
                                or _dict(block.get("input")).get("notebook_path"), root)
            ident = block.get("id")
            if target and isinstance(ident, str) and len(ident) <= 200:
                if len(self.pending) >= PENDING_MAX:
                    self.pending.pop(next(iter(self.pending)))
                self.pending[ident] = {"name": name, "path": target}

    def spend(self, ident: object, tokens: int) -> None:
        """Add a message's tokens once per message id, the last line for an id standing; a line without one adds."""
        if not isinstance(ident, str) or not ident or len(ident) > ID_MAX:
            self.total += tokens
            return
        self.total += tokens - self.spent_by_id.pop(ident, 0)
        if len(self.spent_by_id) >= SPENT_IDS_MAX:
            self.spent_by_id.pop(next(iter(self.spent_by_id)))
        self.spent_by_id[ident] = tokens

    def results(self, record: dict, message: dict) -> None:
        blocks = [b for b in _list(message.get("content")) if isinstance(b, dict) and b.get("type") == "tool_result"]
        result = _dict(record.get("toolUseResult")) if len(blocks) == 1 else {}
        for block in blocks:
            error = block.get("is_error") is True
            self.failed += error
            call = self.pending.pop(block.get("tool_use_id"), None) if isinstance(block.get("tool_use_id"), str) \
                else None
            if call is None or error:
                continue
            numbers = result_numbers(call["name"], result)
            self.touch(call, numbers, _time(record.get("timestamp")))

    def touch(self, call: dict, numbers: dict, at: Optional[str]) -> None:
        row = self.files.get(call["path"])
        if row is None:
            if len(self.files) >= FILES_MAX:
                return
            row = self.files[call["path"]] = {"path": call["path"], "reads": 0, "ranges": [], "total": None,
                                              "img": False, "edits": 0, "writes": 0, "plus": 0, "minus": 0,
                                              "last": None}
        row["last"] = at or row["last"]
        if call["name"] == "Read":
            row["reads"] += 1
            row["img"] = row["img"] or bool(numbers.get("img"))
            if numbers.get("lines"):
                start = numbers.get("start") or 1
                row["ranges"].append((start, start + numbers["lines"] - 1))
                if len(row["ranges"]) > RANGES_MAX:
                    row["ranges"] = merged(row["ranges"])
            if numbers.get("total"):
                row["total"] = numbers["total"]
        elif call["name"] == "Write":
            row["writes"] += 1
        else:
            row["edits"] += 1
        row["plus"] += numbers.get("plus", 0)
        row["minus"] += numbers.get("minus", 0)

    def counts(self) -> dict:
        return {"context": self.context if self.spent else None, "total": self.total if self.spent else None,
                "model": self.model,
                "title": self.title or self.ai_title, "first": self.first, "last": self.last,
                "calls": self.calls, "failed": self.failed}


def _long_line(fd: int, start: int, size: int, head: bytes) -> Tuple[Optional[bytes], int, bool]:
    """A line longer than one block: its bytes (None past MAX_LINE), the bytes used, and whether its newline was
    found. Without a newline and under MAX_LINE it waits for the next look."""
    parts, used, at = [head], len(head), start + len(head)
    while at < size and used <= MAX_LINE:
        chunk = os.pread(fd, min(BLOCK, size - at), at)
        if not chunk:
            break
        end = chunk.find(b"\n")
        if end >= 0:
            used += end + 1
            return (b"".join(parts) + chunk[:end] if used - 1 <= MAX_LINE else None), used, True
        parts.append(chunk)
        used += len(chunk)
        at += len(chunk)
    return None, used, False


def merged(ranges: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        elif b >= a:
            out.append((a, b))
    return out


def result_numbers(name: str, result: dict) -> dict:
    """The few numbers a tool's result gives about its file: never its text."""
    out: dict = {}
    if name == "Read":
        found = _dict(result.get("file"))
        if _int(found.get("numLines")):
            out["lines"] = found["numLines"]
            out["start"] = _int(found.get("startLine")) or 1
            if _int(found.get("totalLines")):
                out["total"] = found["totalLines"]
        elif found:
            out["img"] = True
    elif name in FILE_TOOLS:
        plus = minus = 0
        for hunk in _list(result.get("structuredPatch"))[:10000]:
            for line in _list(_dict(hunk).get("lines"))[:100000]:
                if isinstance(line, str):
                    plus += line[:1] == "+"
                    minus += line[:1] == "-"
        if plus or minus:
            out["plus"], out["minus"] = plus, minus
        if name == "Write" and result.get("type") == "create":
            out["created"] = True
            content = result.get("content")
            out["lines"] = content.count("\n") + 1 if isinstance(content, str) else None
    elif name == "Bash":
        if result.get("interrupted") is True:
            out["interrupted"] = True
        if result.get("backgroundTaskId"):
            out["bg"] = True
    return out


def shown_path(value: object, root: str) -> Optional[str]:
    """A file's path from a record, as text to show: from the project's folder when it is inside it. Never opened."""
    found = one_line(value, 1024)
    if not found:
        return None
    prefix = root.rstrip("/") + "/"
    if found.startswith(prefix) and len(found) > len(prefix):
        return found[len(prefix):]
    return found


# ---------------------------------------------------------------- the person's prompts

def own_prompt(record: dict, clean=text) -> Optional[str]:
    """The text the person typed, or None for any other record of the same kind: a tool's result, a hook's text,
    another session's message, a helper's brief, a compaction's summary."""
    if record.get("type") != "user":
        return None
    for key in ("isMeta", "isCompactSummary", "isVisibleInTranscriptOnly"):
        if record.get(key) not in (None, False):
            return None
    for key in ("origin", "toolUseResult"):
        if key in record:
            return None
    content = _dict(record.get("message")).get("content")
    if isinstance(content, str):
        found = content
    elif isinstance(content, list) and content:
        if not all(isinstance(b, dict) and b.get("type") in ("text", "image") for b in content):
            return None
        found = "\n".join(b["text"] for b in content if b.get("type") == "text" and isinstance(b.get("text"), str))
    else:
        return None
    found = _WRAPPED.sub("", _SURROGATE.sub("�", found)).strip()
    if not found or found.startswith("<"):
        return None
    return clean(found)


def _compact_text(record: dict) -> Optional[str]:
    content = _dict(record.get("message")).get("content")
    if isinstance(content, list):
        content = "\n".join(b["text"] for b in content
                            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return text(_WRAPPED.sub("", content) if isinstance(content, str) else None, 60000)


# ---------------------------------------------------------------- the log

def call_view(block: dict, root: str) -> dict:
    """One tool call as its name and one line."""
    name = one_line(block.get("name"), 80) or "tool"
    given = _dict(block.get("input"))
    out: dict = {"name": name}
    if name in FILE_TOOLS:
        target = shown_path(given.get("file_path") or given.get("notebook_path"), root)
        if target:
            out["path"] = target
            out["note"] = one_line("/".join(target.split("/")[-2:]))
    elif name == "Bash":
        out["note"] = one_line(given.get("description")) or one_line(given.get("command"))
        command = one_line(given.get("command"), CMD_MAX)
        if command:
            out["cmd"] = command
    elif name in ("Grep", "Glob"):
        out["note"] = one_line(given.get("pattern"), 60)
    elif name in ("Agent", "Task"):
        out["note"] = one_line(given.get("description"))
        agent = one_line(given.get("subagent_type"), 80)
        if agent:
            out["agent"] = agent
    elif name in ("WebFetch", "WebSearch"):
        out["note"] = one_line(given.get("url") or given.get("query"), 80)
    else:
        out["note"] = one_line(given.get("description"))
    if not out.get("note"):
        out.pop("note", None)
    return out


class _Page:
    clean = staticmethod(text)

    def __init__(self, root: str):
        self.root = root
        self.entries: List[dict] = []
        self.run: Optional[dict] = None
        self.pending: Dict[str, dict] = {}
        self.compact: Optional[dict] = None

    def flush(self) -> None:
        if self.run is not None:
            self.entries.append(self.run)
            self.run = None

    def add(self, entry: dict) -> None:
        self.flush()
        self.entries.append(entry)

    def line(self, raw: bytes, offset: int) -> None:
        if not any(word in raw for word in _WANTED):
            return
        record = load(raw)
        if record is None:
            return
        at = _time(record.get("timestamp"))
        kind = record.get("type")
        message = _dict(record.get("message"))
        if kind == "assistant":
            for block in _list(message.get("content")):
                if not isinstance(block, dict):
                    continue
                found = self.clean(block.get("text")) if block.get("type") == "text" else None
                if found:
                    self.add({"t": at, "kind": "prose", "text": found, "more": len(found) >= TEXT_MAX,
                              "at": offset})
                elif block.get("type") == "tool_use":
                    if self.run is None:
                        self.run = {"t": at, "kind": "tools", "n": 0, "calls": [], "at": offset}
                    self.run["n"] += 1
                    call = call_view(block, self.root)
                    if len(self.run["calls"]) < CALLS_MAX:
                        self.run["calls"].append(call)
                    if isinstance(block.get("id"), str) and len(self.pending) < PENDING_MAX:
                        self.pending[block["id"]] = call
        elif kind == "system" and record.get("subtype") == "compact_boundary":
            meta = _dict(record.get("compactMetadata"))
            trigger = meta.get("trigger")
            self.compact = {"trigger": trigger if trigger in ("manual", "auto") else None,
                            "pre": _int(meta.get("preTokens")) or None, "post": _int(meta.get("postTokens")) or None}
        elif kind == "user" and record.get("isCompactSummary") is True:
            found = _compact_text(record)
            if found:
                entry = {"t": at, "kind": "compact", "text": found, "more": len(found) >= 60000, "at": offset}
                entry.update(self.compact or {"trigger": None, "pre": None, "post": None})
                self.compact = None
                self.add(entry)
        elif kind == "user":
            blocks = [b for b in _list(message.get("content")) if isinstance(b, dict) and b.get("type") == "tool_result"]
            result = _dict(record.get("toolUseResult")) if len(blocks) == 1 else {}
            for block in blocks:
                call = self.pending.pop(block.get("tool_use_id"), None) \
                    if isinstance(block.get("tool_use_id"), str) else None
                if call is None:
                    continue
                if block.get("is_error") is True:
                    call["error"] = True
                else:
                    call.update({key: value for key, value in result_numbers(call["name"], result).items()
                                 if value is not None})
            if blocks:
                return
            found = own_prompt(record, self.clean)
            if found:
                self.add({"t": at, "kind": "prompt", "text": found, "more": len(found) >= TEXT_MAX, "at": offset})


def page(fd: int, root: str, before: Optional[int] = None, limit: int = PAGE) -> dict:
    """Up to `limit` log entries ending at byte `before` (the file's end when None), read backward a window at a
    time, PAGE_BYTES at most. `before` in the answer is where the page begins, for the next page; None at the start."""
    size = os.fstat(fd).st_size
    end = size if before is None else max(0, min(before, size))
    step = 1 << 20
    while True:
        start = max(0, end - step)
        window = os.pread(fd, end - start, start)
        skip = 0
        if start > 0:
            first = window.find(b"\n")
            skip = len(window) if first < 0 else first + 1
        built = _Page(root)
        at = start + skip
        for raw in window[skip:].split(b"\n"):
            if raw:
                built.line(raw, at)
            at += len(raw) + 1
        built.flush()
        if len(built.entries) >= limit or start == 0 or end - start >= PAGE_BYTES:
            break
        step *= 2
    entries = built.entries[-limit:]
    if len(built.entries) > limit:
        cursor: Optional[int] = entries[0]["at"]
    elif start > 0:
        cursor = start + skip if skip < len(window) else start
    else:
        cursor = None
    for entry in entries:
        entry.pop("at", None)
    return {"entries": entries, "before": cursor, "more": cursor is not None and cursor > 0}


class _Count(_Page):
    """A page that keeps only how many entries it saw."""
    clean = staticmethod(_visible)

    def __init__(self, root: str):
        super().__init__(root)
        self.n = 0

    def flush(self) -> None:
        if self.run is not None:
            self.n += 1
            self.run = None

    def add(self, entry: dict) -> None:
        self.flush()
        self.n += 1


# Where each record was last counted to: (device, inode) -> (end, entries, the bytes just before end).
_counted: Dict[Tuple[int, int], Tuple[int, int, bytes]] = {}
_counting = threading.Lock()


def _count_range(fd: int, root: str, start: int, end: int) -> int:
    built, carry, at = _Count(root), b"", start
    while at < end:
        chunk = os.pread(fd, min(BLOCK, end - at), at)
        if not chunk:
            break
        at += len(chunk)
        lines = (carry + chunk).split(b"\n")
        carry = lines.pop()
        for raw in lines:
            if raw:
                built.line(raw, 0)
    if carry:
        built.line(carry, 0)
    built.flush()
    return built.n


def count(fd: int, root: str, end: Optional[int]) -> Optional[int]:
    """How many log entries the record holds before byte `end`, a line's start; None when those bytes pass
    COUNT_BYTES. A record counted before is counted on from where it was, while the bytes there are the same."""
    end = 0 if end is None else max(0, end)
    if end > COUNT_BYTES:
        return None
    info = os.fstat(fd)
    key = (info.st_dev, info.st_ino)
    with _counting:
        start, n, mark = _counted.get(key, (0, 0, b""))
        if start > end or _mark(fd, start) != mark:
            start, n = 0, 0
        n += _count_range(fd, root, start, end)
        _counted.pop(key, None)
        _counted[key] = (end, n, _mark(fd, end))
        while len(_counted) > COUNT_FILES:
            _counted.pop(next(iter(_counted)))
    return n


# ---------------------------------------------------------------- where we are

WHERE_BYTES = 8 << 20
WHERE_MAX = 4000
_WHERE_RAW = re.compile(rb"(?i)where we are")
# The section's heading: a Markdown heading, a bold line, or a numbered `1. Where we are:`; group 1 is any text after
# it on the same line.
_WHERE_HEADS = (
    re.compile(r"^ {0,3}#{1,6}[ \t]+(?:\d{1,2}[.)][ \t]*)?where we are[ \t]*:?[ \t#]*()$", re.I),
    re.compile(r"^ {0,3}(?:\*\*|__)(?:\d{1,2}[.)][ \t]*)?where we are[ \t]*[:.]?[ \t]*(?:\*\*|__)[ \t]*[:.]?[ \t]*(.*)$",
               re.I),
    re.compile(r"^ {0,3}\d{1,2}[.)][ \t]+(?:\*\*|__)?where we are(?:\*\*|__)?[ \t]*(?:[:—–-][ \t]*(.*))?$",
               re.I),
)
# What ends it: the next heading, bold label or numbered label, a fence, a rule, or the three-line report.
_WHERE_ENDS = re.compile(r"^ {0,3}(?:#{1,6}[ \t]|(?:\*\*|__)[^*_\n]{1,80}(?:\*\*|__)[ \t]*:?[ \t]*$|"
                         r"(?:\*\*|__)[^*_\n]{1,80}:(?:\*\*|__)|(?:\*\*|__)[^*_\n]{1,80}(?:\*\*|__):|"
                         r"\d{1,2}[.)][ \t]+(?:\*\*|__)?[A-Za-z][^:\n]{0,60}?(?:\*\*|__)?:|"
                         r"```|~~~|(?:-[ \t]*){3,}$|(?:\*[ \t]*){3,}$|STATUS[ \t]*[·|:])")


def where_section(found: str) -> Optional[str]:
    """The text of a reply's "Where we are" section, up to what ends it; None when the reply has none."""
    lines = found.split("\n")
    for at, line in enumerate(lines):
        head = next((m for m in (h.match(line) for h in _WHERE_HEADS) if m), None)
        if head is None:
            continue
        kept = [head.group(1) or ""]
        for rest in lines[at + 1:]:
            if _WHERE_ENDS.match(rest):
                break
            kept.append(rest.strip())
        section = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
        if section:
            return text(section, WHERE_MAX)
    return None


def where(fd: int) -> Optional[dict]:
    """The newest reply of the session that has a "Where we are" section, its text and time, read backward from the
    file's end, WHERE_BYTES at most; None when none was found."""
    end = os.fstat(fd).st_size
    floor = max(0, end - WHERE_BYTES)
    carry = b""
    while end > floor:
        start = max(floor, end - BLOCK)
        parts = (os.pread(fd, end - start, start) + carry).split(b"\n")
        carry = parts.pop(0) if start > floor else b""
        for raw in reversed(parts):
            if b'"assistant"' not in raw or not _WHERE_RAW.search(raw):
                continue
            record = load(raw)
            if record is None or record.get("type") != "assistant" or record.get("agentId"):
                continue
            for block in reversed(_list(_dict(record.get("message")).get("content"))):
                if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                    found = where_section(block["text"][:TEXT_MAX * 5])
                    if found:
                        return {"text": found, "ts": _time(record.get("timestamp"))}
        end = start
    return None
