"""Readers of Claude Code's own files and of the project's repository for the dashboard's server: a worker keeps the
counts in memory, a session's log is read when asked, and nothing read is written anywhere."""
from __future__ import annotations

import os
import threading
import time
from typing import Dict, Mapping, Optional, Tuple

from ... import clock, config, fold, store
from . import place, records, repo, usage

READS = getattr(config, "READS", "reads.claude_code")
COUNT_SECONDS = 5.0
REPO_SECONDS = 60.0
FILES_PAGE = 200

# The server's fixed error words.
BAD_REQUEST = "bad-request"
UNKNOWN_ID = "unknown-id"
NOT_ALLOWED = "not-allowed"

_GUARD = threading.Lock()
_READERS: Dict[str, "Reader"] = {}


def _on(choices: object) -> bool:
    return isinstance(choices, Mapping) and choices.get(READS) is True


def _empty_entry() -> dict:
    return {"title": None, "model": None, "context": None, "total": None, "subagents": 0, "started": None,
            "last_active": None, "children": []}


class Recorded:
    """Where each session's records are, from `file` lines with a true mark; each helper's kind and times."""

    def __init__(self):
        self.own: Dict[str, str] = {}
        self.helpers: Dict[str, Dict[str, str]] = {}
        self.kinds: Dict[Tuple[str, str], dict] = {}

    @classmethod
    def read(cls, root: str) -> "Recorded":
        found = cls()
        try:
            ledger = store.Ledger(root)
        except Exception:
            return found
        try:
            for line in ledger.read("sessions.jsonl").records:
                sid, agent, path = line.get("sid"), line.get("agent_id"), line.get("path")
                if line.get("event") != "file" or not store.valid_sid(sid) or not isinstance(agent, str) \
                        or not isinstance(path, str) or not ledger.marked("sessions.jsonl", line):
                    continue
                if agent:
                    found.helpers.setdefault(sid, {})[agent] = path
                else:
                    found.own[sid] = path
            for line in ledger.read("helpers.jsonl").records:
                sid, agent = line.get("sid"), line.get("agent_id")
                if not store.valid_sid(sid) or not isinstance(agent, str) or not agent:
                    continue
                row = found.kinds.setdefault((sid, agent), {"kind": None, "opened": None, "stopped": None})
                if isinstance(line.get("agent_type"), str) and line["agent_type"]:
                    row["kind"] = line["agent_type"]
                row["opened" if line.get("event") == "start" else "stopped"] = line.get("at")
        finally:
            ledger.close()
        return found


class Reader:
    """One project's worker and what it holds in memory."""

    def __init__(self, root: str):
        self.root = root
        self.choices: Mapping = {}
        self.files: Dict[Tuple[str, str], records.Counts] = {}
        self.usage: Optional[dict] = None
        self.repo: Optional[dict] = None
        self.repo_at: Optional[float] = None
        self.recorded = Recorded()
        self.thread: Optional[threading.Thread] = None
        self.lock = threading.Lock()

    def reads(self) -> bool:
        """On only while both the choices the server started with and the turn-on file as it is now say so."""
        return _on(self.choices) and _on(getattr(config.load_local(self.root), "choices", {}))

    def loop(self) -> None:
        while True:
            try:
                self.once()
            except Exception as error:
                store.log_error(self.root, "dashboard.log", error, "readers")
            time.sleep(COUNT_SECONDS)

    def once(self) -> None:
        """One pass: the counts and the usage while the choice is on, the repository cells once a minute."""
        if self.reads():
            self.count()
        else:
            with self.lock:
                self.files, self.usage, self.recorded = {}, None, Recorded()
        if self.repo_at is None or time.monotonic() - self.repo_at >= REPO_SECONDS:
            self.repo_at = time.monotonic()
            found = repo.answer(self.root, _private(self.root))
            with self.lock:
                self.repo = found

    def count(self) -> None:
        recorded = Recorded.read(self.root)
        wanted = [(sid, "", path) for sid, path in recorded.own.items()]
        wanted += [(sid, agent, path) for sid, agents in recorded.helpers.items() for agent, path in agents.items()]
        kept: Dict[Tuple[str, str], records.Counts] = {}
        projects = None
        for sid, agent, path in wanted:
            counts = self.files.get((sid, agent)) or records.Counts(own=agent == "")
            try:
                fd = place.open_record(path, sid, agent)
            except place.Refused:
                continue
            try:
                counts.feed(fd, self.root)
            finally:
                os.close(fd)
            kept[(sid, agent)] = counts
            projects = projects or place.projects_of(path, sid, agent)
        found_usage = None
        if projects is not None:
            try:
                fd = place.open_config(projects)
            except place.Refused:
                fd = None
            if fd is not None:
                try:
                    found_usage = usage.read(fd)
                finally:
                    os.close(fd)
        with self.lock:
            self.files, self.usage, self.recorded = kept, found_usage, recorded

    def snapshot(self) -> dict:
        """What the state answer carries: per session its counts and helper rows, the usage, the repository."""
        with self.lock:
            sessions: Dict[str, dict] = {}
            for (sid, agent), counts in self.files.items():
                if not agent:
                    own = counts.counts()
                    sessions[sid] = dict(_empty_entry(), title=own["title"], model=own["model"],
                                         context=own["context"], total=own["total"], started=own["first"],
                                         last_active=own["last"])
            for (sid, agent), row in sorted(self.recorded.kinds.items()):
                if sid not in sessions:
                    continue
                entry, counts = sessions[sid], self.files.get((sid, agent))
                child = {"id": agent, "depth": 1, "via": "subagent", "agent_type": row["kind"],
                         "state": "returned" if row["stopped"] else "running",
                         "end": "finished" if row["stopped"] else None, "opened": row["opened"],
                         "stopped": row["stopped"], "model": None, "tokens": None, "tool_uses": None,
                         "failed": None, "duration_ms": None}
                if counts is not None:
                    seen = counts.counts()
                    child.update(model=seen["model"], tokens=seen["total"], tool_uses=seen["calls"],
                                 failed=seen["failed"])
                    first, last = clock.parse(seen["first"]), clock.parse(seen["last"])
                    if first and last:
                        child["duration_ms"] = int((last - first).total_seconds() * 1000)
                    entry["subagents"] += 1
                    if seen["total"] is not None:
                        entry["total"] = (entry["total"] or 0) + seen["total"]
                entry["children"].append(child)
            for entry in sessions.values():
                entry["children"].sort(key=lambda child: (child["opened"] or "", child["id"]))
            return {"sessions": sessions, "usage": self.usage, "repo": self.repo}


def _private(root: str) -> Optional[str]:
    """The private repository's folder where the two-repository piece is on: the folder that holds the tasks."""
    cfg = config.load(root)
    if not cfg.on("two_repos"):
        return None
    tasks = cfg.dirs.get("tasks") or ""
    first = tasks.split("/")[0] if "/" in tasks else None
    return os.path.join(root, first) if first and first not in (".", "..") else None


def _reader(root: os.PathLike) -> Reader:
    key = os.path.realpath(os.fspath(root))
    with _GUARD:
        found = _READERS.get(key)
        if found is None:
            found = _READERS[key] = Reader(key)
        return found


def start(root: os.PathLike, choices: Optional[Mapping]) -> None:
    """Start the readers' worker for this project; returns at once."""
    reader = _reader(root)
    reader.choices = dict(choices or {})
    with _GUARD:
        if reader.thread is None:
            reader.thread = threading.Thread(target=reader.loop, name="readers", daemon=True)
            reader.thread.start()


def snapshot(root: os.PathLike) -> dict:
    """What the worker last read for this project: nothing until it has run."""
    key = os.path.realpath(os.fspath(root))
    with _GUARD:
        found = _READERS.get(key)
    if found is None:
        return {"sessions": {}, "usage": None, "repo": None}
    return found.snapshot()


def _query(query: object, name: str) -> Optional[str]:
    if not isinstance(query, Mapping):
        return None
    value = query.get(name)
    if isinstance(value, (list, tuple)):
        value = value[0] if len(value) == 1 else None
    return value if isinstance(value, str) else None


def _session(root: os.PathLike, query: object):
    """The reader, the session's id and where its records are, for a request; or the fixed error word."""
    short = _query(query, "session")
    if short is None or not 8 <= len(short) <= 12 or not short.isascii() or not short.isalnum():
        return BAD_REQUEST
    reader = _reader(root)
    if not reader.reads():
        return NOT_ALLOWED
    sid = next((found["sid"] for found in fold.load(reader.root).sessions() if found["short"] == short), None)
    recorded = Recorded.read(reader.root)
    if sid is None or sid not in recorded.own:
        return UNKNOWN_ID
    return reader, sid, short, recorded


def log(root: os.PathLike, query: object) -> object:
    """`GET /api/session/log?session=<short id>[&before=<n>]`: up to a page of the session's log, newest last; the
    answer's `before` asks for the page before it. `where` is the newest reply's "Where we are" section, on the newest
    page only. `total` counts the entries up to the page's end, helpers' lines included; None past `records.count`'s
    bound."""
    found = _session(root, query)
    if isinstance(found, str):
        return found
    reader, sid, short, recorded = found
    before_text = _query(query, "before")
    before = None
    if before_text is not None:
        if not before_text.isascii() or not before_text.isdigit() or len(before_text) > 15:
            return BAD_REQUEST
        before = int(before_text)
    try:
        fd = place.open_record(recorded.own[sid], sid)
    except place.Refused:
        return UNKNOWN_ID
    try:
        got = records.page(fd, reader.root, before)
        found_where = records.where(fd) if before is None else None
        earlier = records.count(fd, reader.root, got["before"])
    finally:
        os.close(fd)
    entries = got["entries"]
    if entries:
        entries = _with_helpers(reader, sid, short, entries, got["before"] is None, before is None)
        if earlier is not None and got["before"] is not None:
            first = _moment(got["entries"][0])
            earlier += sum(1 for child in reader.snapshot()["sessions"].get(sid, {}).get("children", [])
                           if _moment({"t": child["opened"]}) < first)
    return {"session": short, "as_of": clock.iso(clock.now()), "entries": entries, "more": got["more"],
            "before": got["before"], "total": None if earlier is None else earlier + len(entries), "where": found_where}


def _moment(entry: dict) -> float:
    found = clock.parse(entry.get("t"))
    return found.timestamp() if found else 0.0


def _with_helpers(reader: Reader, sid: str, short: str, entries: list, oldest: bool, newest: bool) -> list:
    """The page with one line per helper of the session, where it started, when that falls within the page."""
    first, last = _moment(entries[0]), _moment(entries[-1])
    lines = []
    for child in reader.snapshot()["sessions"].get(sid, {}).get("children", []):
        opened = _moment({"t": child["opened"]})
        if (oldest or opened >= first) and (newest or opened <= last):
            lines.append({"t": child["opened"], "kind": "child", "sid": short, "id": child["id"], "via": "subagent",
                          "agent": child["agent_type"], "what": child["id"], "n": child["tool_uses"] or 0,
                          "failed": child["failed"] or 0, "state": child["state"], "end": child["end"],
                          "calls": []})
    return sorted(entries + lines, key=_moment)


def files(root: os.PathLike, query: object) -> object:
    """`GET /api/session/files?session=<short id>[&page=<n>]`: the files the session read and changed, newest first,
    as the worker last counted them."""
    found = _session(root, query)
    if isinstance(found, str):
        return found
    reader, sid, short, _ = found
    page_text = _query(query, "page") or "0"
    if not page_text.isascii() or not page_text.isdigit() or len(page_text) > 6:
        return BAD_REQUEST
    number = int(page_text)
    with reader.lock:
        counts = reader.files.get((sid, ""))
        rows = [dict(row, ranges=list(row["ranges"])) for row in (counts.files.values() if counts else [])]
    rows.sort(key=lambda row: (_moment({"t": row["last"]}), row["path"]), reverse=True)
    shown = rows[number * FILES_PAGE:(number + 1) * FILES_PAGE]
    listed = _listed(reader.root) if shown else {}
    out = []
    for row in shown:
        covered = sum(b - a + 1 for a, b in records.merged(row["ranges"])) if row["ranges"] else None
        out.append({"path": row["path"], "kind": listed.get(row["path"]) or _kind(row["path"]),
                    "doc": row["path"] if row["path"] in listed else None, "reads": row["reads"],
                    "covered": covered, "total": row["total"], "img": row["img"], "edits": row["edits"],
                    "writes": row["writes"], "plus": row["plus"], "minus": row["minus"], "shell": 0,
                    "last": row["last"]})
    return {"session": short, "files": out, "more": len(rows) > (number + 1) * FILES_PAGE}


_CODE = (".py", ".js", ".ts", ".tsx", ".jsx", ".sh", ".r", ".rs", ".go", ".java", ".c", ".h", ".cpp", ".rb", ".css",
         ".html", ".sql", ".toml", ".yaml", ".yml", ".ipynb")
_DATA = (".csv", ".tsv", ".json", ".jsonl", ".parquet", ".xlsx", ".gz", ".zip")


def _kind(path: str) -> str:
    lowered = path.lower()
    if lowered.endswith(_CODE):
        return "code"
    if lowered.endswith(_DATA):
        return "data"
    return "file"


def _listed(root: str) -> Dict[str, str]:
    """The Docs view's own list of files and their kinds: a path from a record opens in Docs only when it is here,
    so no path from a record is ever used to reach a file."""
    from .. import state
    try:
        answer = state.answer_docs(state.Project(root))
    except Exception:
        return {}
    return {row["path"]: row["kind"] for group in answer.get("folders", []) for row in group.get("files", [])}
