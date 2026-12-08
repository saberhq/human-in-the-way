"""The dashboard's answers: plain data built from a project's records, settings and Markdown files, and what the
readers hold in memory. Nothing here writes, listens or reads outside the folders the settings list."""
from __future__ import annotations

import dataclasses
import os
import posixpath
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .. import (clock, config, files, fold, handoffs, ideas, markdown, paths, refs, release, statusblock, store,
               tasks)
from . import readers

try:
    from .. import service
except ImportError:
    service = None

VERSION = 1
TEXT_MAX = 600
READ_TEXT_MAX = 120
PICTURE_MAX = 8 * 1048576
QUIET_SECONDS = fold.QUIET_SECONDS
DOCS_DEPTH = 4
DOCS_MAX = 500
DOCS_SCAN = 5000
# The text search: the length of `q`, how many files and lines a file it answers, how long a line's text is around
# the match and how much of it comes before, and the share of the server's five seconds it may read for.
SEARCH_MIN = 3
SEARCH_MAX = 100
SEARCH_FILES = 12
SEARCH_PER_FILE = 3
SNIP = 160
SNIP_BEFORE = 50
SEARCH_SECONDS = 3.0
# How much of a listed file is read for its title: its leading `# ` heading lies in it.
TITLE_BYTES = 16384

# The refusals an answer can give. Fixed words; the server maps each to its status.
BAD_REQUEST = "bad-request"
NOT_FOUND = "not-found"
UNKNOWN_ID = "unknown-id"
NOT_ALLOWED = "not-allowed"
TOO_LARGE = "too-large"
TOO_MANY = "too-many"

# Where a person's answer to a question goes now.
TO_ASKER = "asker"
TO_OWNER = "owner"
TO_NEXT_PICK_UP = "next-pick-up"
TO_NOBODY = "session-closed"

# Why a kit folder is not read. A fixed sentence, like the files' tools' own reasons.
NOT_LISTED = "the folder is not one of the listed folders"

# What a path names, once checked.
OK = "ok"
OUTSIDE = "outside"
MISSING = "missing"

KINDS = {"tasks": "task", "handoffs": "handoff", "ideas": "idea", "reading": "reading"}
# The piece each kit folder belongs to: the folder of a piece that is off is never a problem.
PIECE_OF = {"tasks": "tasks", "handoffs": "tasks", "ideas": "ideas", "reading": "ideas"}
PICTURE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                 ".webp": "image/webp"}
DONE_IDEAS = ideas.CLOSED

_SAFE = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~/")
_PERCENT = re.compile(rb"%([0-9A-Fa-f]{2})")
_POINTER = re.compile(r"[^\s`]+\.md(?:#[^\s`]*)?")
# A heading whose text holds inline markup: the reader's id for it is not worked out here.
_MARKUP = re.compile(r"[*_`\[\]<>&\\!]")


class Refusal(Exception):
    """An answer that cannot be given; `code` is one of the fixed words above."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def quote(text: str) -> str:
    """Percent-encode everything but letters, digits, `-._~` and `/`."""
    return "".join(chr(b) if b in _SAFE else "%%%02X" % b for b in text.encode("utf-8"))


def unquote(text: str) -> str:
    """Percent-decode once."""
    if "%" not in text:
        return text
    return _PERCENT.sub(lambda found: bytes([int(found.group(1), 16)]), text.encode("utf-8")).decode("utf-8", "replace")


def one_line(text: object) -> Optional[str]:
    """A text from a project's file as the page shows it: one line, no control character, 600 characters at most."""
    if text is None:
        return None
    return store.clean(text, TEXT_MAX)


def _has_dot_part(rel: str) -> bool:
    return any(part.startswith(".") for part in rel.split("/"))


def field(item, key: str) -> Optional[str]:
    """A task's front-matter field: its text, `""` when written empty, None when the file does not have it."""
    return getattr(item, key) if key in item.meta else None


def title(item) -> str:
    """A task's title: from its front matter, else its leading `# ` heading, else its file name."""
    return one_line(item.title) or one_line(item.heading) or one_line(item.path.rpartition("/")[2])


def lede(item) -> Optional[str]:
    return one_line(item.lede) or None


class Project:
    """One request's view of a project: its settings, its picture, and its files, each read once when first asked."""

    def __init__(self, root: os.PathLike, picture_key: str = "", now=None):
        self.root = Path(root).resolve()
        self.key = picture_key
        self.cfg = config.load(self.root)
        self.pic = fold.load(self.root, now)
        self.now = self.pic.now
        self._tasks: Optional[files.Listing] = None
        self._ideas: Optional[ideas.Ideas] = None
        self._handoffs: Optional[files.Listing] = None
        self._groups: Optional[List[Tuple[str, Optional[Path], Optional[str]]]] = None
        self._kit: Optional[Tuple[config.Config, set]] = None
        self._names: Dict[Path, set] = {}

    # ------------------------------------------------------------ the files, read once

    def kit(self) -> Tuple[config.Config, set]:
        """The settings with every kit folder that is not a listed folder, or inside one, unset; and those keys.
        Every file the kit's listings read is then confined to the listed folders."""
        if self._kit is None:
            listed = [real for _, real in self.folders()]
            dirs, unlisted = dict(self.cfg.dirs), set()
            for key in KINDS:
                real = self.cfg.folder(self.root, key)
                if real is not None and (not self.plain(self.cfg.dirs[key], real)
                                         or not any(real == top or top in real.parents for top in listed)):
                    dirs[key] = None
                    unlisted.add(key)
            self._kit = (dataclasses.replace(self.cfg, dirs=dirs, confine=tuple(listed)), unlisted)
        return self._kit

    def plain(self, rel: str, real: Path) -> bool:
        """True when a folder setting names its folder with no link on the way."""
        return real == Path(os.path.normpath(str(self.root / rel.strip("/"))))

    def _gated(self, listing: files.Listing, key: str) -> files.Listing:
        """A kit folder's listing, with no item whose file is not inside a listed folder (a link that leaves)."""
        if not self.cfg.on(PIECE_OF[key]):
            listing.reason = None
        elif key in self.kit()[1]:
            listing.reason = NOT_LISTED
        listing.items = [item for item in listing.items if self.locate(item.path)[0] == OK]
        return listing

    def tasks(self) -> files.Listing:
        if self._tasks is None:
            self._tasks = self._gated(tasks.list_tasks(self.root, self.kit()[0]), "tasks")
        return self._tasks

    def task(self, task_id: Optional[str]):
        for item in self.tasks().items:
            if item.id == task_id:
                return item
        return None

    def ideas(self) -> ideas.Ideas:
        if self._ideas is None:
            found = ideas.list_ideas(self.root, self.kit()[0], self.tasks())
            self._gated(found.ideas, "ideas")
            self._gated(found.reading, "reading")
            self._ideas = found
        return self._ideas

    def handoffs(self) -> files.Listing:
        if self._handoffs is None:
            self._handoffs = self._gated(handoffs.list_handoffs(self.root, self.kit()[0]), "handoffs")
        return self._handoffs

    def groups(self) -> List[Tuple[str, Optional[Path], Optional[str]]]:
        """Each listed folder once: (path from the root, real path, None), or (path, None, a refusal code)."""
        if self._groups is None:
            found: List[Tuple[str, Optional[Path], Optional[str]]] = []
            for rel in self.cfg.docs:
                rel = rel.strip("/")
                real = paths.inside(self.root, rel)
                if real is None or _has_dot_part(rel) or not self.plain(rel, real):
                    found.append((rel, None, NOT_ALLOWED))
                elif not os.path.isdir(real):
                    found.append((rel, None, NOT_FOUND))
                elif all(real != seen for _, seen, _ in found):
                    found.append((rel, real, None))
            self._groups = found
        return self._groups

    def folders(self) -> List[Tuple[str, Path]]:
        """The listed folders that passed their check, as (path from the root, real path); none holds a dot part."""
        return [(rel, real) for rel, real, problem in self.groups() if problem is None]

    def exact(self, real: Path) -> bool:
        """True when every part of a path under the root is spelled as the name on disk, case included."""
        folder = self.root
        for part in real.relative_to(self.root).parts:
            if folder not in self._names:
                try:
                    self._names[folder] = set(os.listdir(str(folder)))
                except OSError:
                    self._names[folder] = set()
            if part not in self._names[folder]:
                return False
            folder = folder / part
        return True

    # ------------------------------------------------------------ which file a path names

    def locate(self, rel: object) -> Tuple[str, str, Optional[Path]]:
        """(OK, path, real path) for a file inside a listed folder; OUTSIDE is decided before MISSING."""
        if not isinstance(rel, str) or not rel or rel.startswith(("/", "~")) or "\\" in rel:
            return OUTSIDE, "", None
        parts = [part for part in rel.split("/") if part]
        if not parts or any(part.startswith(".") for part in parts):
            return OUTSIDE, "", None
        norm = "/".join(parts)
        real = paths.inside(self.root, norm)
        if real is None or _has_dot_part(real.relative_to(self.root).as_posix()):
            return OUTSIDE, norm, None
        if not any(folder in real.parents for _, folder in self.folders()):
            return OUTSIDE, norm, None
        if not os.path.isfile(real) or not self.exact(real):
            return MISSING, norm, None
        return OK, norm, real

    def kind_of(self, rel: str) -> str:
        """What a file is: task, handoff, idea, reading, or doc."""
        folder, _, name = rel.rpartition("/")
        patterns = {"tasks": refs.TASK_FILE, "handoffs": refs.HANDOFF_FILE, "ideas": refs.IDEA_FILE,
                    "reading": refs.READING_FILE}
        for key, kind in KINDS.items():
            setting = (self.cfg.dirs.get(key) or "").strip("/")
            if setting and folder == setting and patterns[key].match(name):
                return kind
        return "doc"

    def resolver(self, rel: str) -> Callable[[str, str], Optional[str]]:
        """The Markdown reader's resolver for the file at `rel`: its links are read from its folder, then the root."""
        here = posixpath.dirname(rel)

        def candidates(target: str) -> List[str]:
            out = []
            for joined in (posixpath.join(here, target), target):
                norm = posixpath.normpath(joined)
                if norm not in out:
                    out.append(norm)
            return out

        def pick(target: str, wanted: Callable[[str], bool]) -> Tuple[Optional[str], bool]:
            inside_missing = False
            for candidate in candidates(target):
                if candidate == ".." or candidate.startswith("../") or not wanted(candidate):
                    continue
                status, norm, _ = self.locate(candidate)
                if status == OK:
                    return norm, False
                inside_missing = inside_missing or status == MISSING
            return None, inside_missing

        known: List[Dict[str, str]] = []

        def sessions() -> Dict[str, str]:
            """Each session the records know, by its short id and by its full id, to its short id; read once."""
            if not known:
                ids: Dict[str, str] = {}
                for card in self.pic.sessions():
                    if card["short"] and refs.SHORT_ID.match(card["short"]):
                        ids[card["sid"]] = ids[card["short"]] = card["short"]
                known.append(ids)
            return known[0]

        def resolve(kind: str, target: str) -> Optional[str]:
            if kind == markdown.TASK:
                return "#/task/" + target if self.task(target) is not None else None
            if kind == markdown.ASK:
                return "#/ask/" + target if self.pic.ask(target) is not None else None
            if kind == markdown.IDEA:
                where = self.ideas().resolve(target)
                if where is None:
                    return None
                if where[0] == ideas.IDEA:
                    return "#/idea/" + target
                return "#/doc/" + quote(where[1])
            if kind == markdown.PATH:
                path, mark, fragment = target.partition("#")
                tail = "#" + quote(fragment) if mark else ""
                if not path:
                    return "#/doc/" + quote(rel) + tail
                found, broken = pick(unquote(path), lambda c: c.lower().endswith(".md"))
                if found is not None:
                    return "#/doc/" + quote(found) + tail
                return None if broken else markdown.PLAIN
            if kind == markdown.PICTURE:
                found, broken = pick(unquote(target), lambda c: posixpath.splitext(c)[1].lower() in PICTURE_TYPES)
                if found is not None:
                    return "/api/file?path=%s&k=%s" % (quote(found), quote(self.key))
                return None if broken else markdown.PLAIN
            if kind == markdown.SESSION:
                short = sessions().get(target)
                return markdown.SESSION_PREFIX + short if short else None
            return None

        return resolve

    def render(self, rel: str, real: Path) -> Tuple[Optional[markdown.Page], Optional[str]]:
        """One Markdown file read (1 MB at most) and rendered with its own resolver; or None and a refusal code."""
        doc = files.load_checked(self.root, real, rel)
        if not doc.read:
            messages = [found.message for found in doc.problems]
            if files.TOO_LARGE in messages:
                return None, TOO_LARGE
            return None, NOT_ALLOWED if files.OUTSIDE in messages else NOT_FOUND
        return markdown.render(doc.text, self.resolver(rel)), None

    def pointer(self, text: Optional[str]) -> Optional[dict]:
        """A session's pointer: a link when it names a Markdown file inside the listed folders, read from the root."""
        if not text:
            return None
        bare = text.strip().strip("`")
        href, broken = None, False
        if _POINTER.fullmatch(bare):
            path, mark, fragment = bare.partition("#")
            status, norm, _ = self.locate(posixpath.normpath(path))
            if status == OK:
                href = "#/doc/" + quote(norm) + ("#" + quote(markdown.anchor_for(fragment)) if mark else "")
            broken = status == MISSING
        return {"text": store.clean(text, store.POINTER), "href": href, "broken": broken}

    # ------------------------------------------------------------ the pieces every answer is built from

    def session_of(self, short: object) -> Optional[str]:
        """The full id of a session the records know by its short id."""
        if not isinstance(short, str) or not short:
            return None
        for card in self.pic.sessions():
            if card["short"] == short:
                return card["sid"]
        return None

    def name_of(self, sid: Optional[str]) -> Optional[str]:
        card = self.pic.session(sid) if sid else None
        return (store.clean(card["name"], store.NAME) or None) if card else None

    def question(self, ask: dict, deferred: bool = False) -> dict:
        """One question as the page shows it; with `deferred`, also the time it is put off until (null when not)."""
        sid = self.pic.asker_sid(ask["id"])
        foreign = self.pic.foreign(ask["id"])
        task = self.task(ask["task"]) if ask["task"] else None
        if not ask["asker_gone"]:
            route = TO_ASKER
        elif ask["task"] and self.pic.owner_sid(ask["task"]):
            route = TO_OWNER
        elif ask["task"]:
            route = TO_NEXT_PICK_UP
        else:
            route = TO_NOBODY
        shown = {
            "id": ask["id"],
            "type": ask["type"],
            "blocking": ask["blocking"],
            "question": ask["question"],
            "rec": ask["rec"],
            "task": ask["task"],
            "task_title": title(task) if task is not None else None,
            "session": ask["session"],
            "session_name": self.name_of(sid),
            "opened": ask["opened"],
            "age_s": clock.age_seconds(ask["opened"], self.now),
            "open": ask["open"],
            # Answered means one rule everywhere: the question holds an answer to act on (`acted_on`).
            "answered": self.pic.acted_on(ask["id"]),
            "answers": [dict(answer, foreign=marked, told=told)
                        for answer, marked, told in zip(ask["answers"], foreign, self.pic.told(ask["id"]))],
            "closed": dict(ask["closed"]) if ask["closed"] else None,
            "asker_gone": ask["asker_gone"],
            "route": route,
            "goes_to": ask["goes_to"],
        }
        if deferred:
            shown["deferred_until"] = self.pic.deferred_until(ask["id"])
        return shown

    def owner_fields(self, task_id: str) -> dict:
        sid = self.pic.owner_sid(task_id)
        card = self.pic.session(sid) if sid else None
        return {
            "owner": self.pic.owner(task_id),
            "owner_name": (store.clean(card["name"], store.NAME) or None) if card else None,
            "owner_state": card["state"] if card else None,
            "co_owners": self.pic.holders(task_id),
        }

    def card(self, found: dict) -> dict:
        """One session's card."""
        sid = found["sid"]
        owned = {task for task, owner in self.pic.owners().items() if owner and self.pic.owner_sid(task) == sid}
        asks = []
        for ask in self.pic.asks():
            own = self.pic.asker_sid(ask["id"]) == sid
            if ask["open"] and (own or (ask["task"] in owned)):
                asks.append({"id": ask["id"], "type": ask["type"], "blocking": ask["blocking"],
                             "answered": self.pic.acted_on(ask["id"]), "own": own,
                             "deferred_until": self.pic.deferred_until(ask["id"])})
        empty = found["prompts"] == 0
        live = found["state"] not in ("gone", "returned") and not found["archived"]
        asked = [a for a in asks if a["own"] and a["type"] != "fyi"]
        # A session waiting on its own questions only, every one of them put off, does not need the person until one
        # comes back.
        put_off = bool(asked) and all(a["deferred_until"] for a in asked)
        needs = not empty and (any(a["type"] != "fyi" and not a["answered"] and not a["deferred_until"] for a in asks)
                               or (live and found["state"] == "waiting" and not put_off))
        task = None
        if found["task"]:
            item = self.task(found["task"])
            task = {
                "id": found["task"],
                "held": found["held"],
                "exists": item is not None,
                "title": title(item) if item else None,
                "lede": lede(item) if item else None,
                "plain": one_line(item.plain) if item else None,
            }
        refused = None
        if found["refused"]:
            reason = found["refused"]["reason"]
            refused = {"reason": reason, "at": found["refused"]["at"], "text": statusblock.SENTENCES.get(reason)}
        return {
            "short": found["short"],
            "name": store.clean(found["name"], store.NAME) or None,
            "archived": found["archived"],
            "state": found["state"],
            "said": found["said"],
            "since": found["since"],
            "age_s": clock.age_seconds(found["since"], self.now) if found["since"] else None,
            "last": found["last"],
            "quiet": found["quiet"],
            "needs_you": needs,
            "unreported": found["blocks"] == 0,
            "empty": empty,
            "task": task,
            "pointer": self.pointer(found["pointer"]),
            "expect_by": found["expect_by"],
            "overdue": found["overdue"],
            "waiting_on": found["waiting_on"],
            "background": found["background"],
            "asks": asks,
            "helpers": dict(found["helpers"]),
            "refused": refused,
        }

    def stays_in_view(self, found: dict, card: dict) -> bool:
        """A card leaves the active view when archived, or after a day without an event unless something holds it."""
        if found["archived"]:
            return False
        quiet = (clock.age_seconds(found["last"], self.now) or 0) > QUIET_SECONDS if found["last"] else False
        holds = found["state"] == "waiting" or found["background"] > 0 \
            or any(ask["own"] and ask["type"] != "fyi" for ask in card["asks"])
        return not quiet or holds


# ---------------------------------------------------------------- the answers

def answer_state(p: Project) -> dict:
    """`GET /api/state`: the sessions, the questions that need the person, the notes, the tasks in flight."""
    gate = store.gate(p.root)
    read = readers.snapshot(p.root)
    shown, more = [], []
    for found in p.pic.sessions():
        card = p.card(found)
        card.update(_read_cells(read["sessions"].get(found["sid"])))
        (shown if p.stays_in_view(found, card) else more).append((found, card))

    def order(pair):
        found, card = pair
        moment = clock.parse(found["last"])
        return (found["state"] == "gone", not card["needs_you"], -(moment.timestamp() if moment else 0),
                card["short"] or "")
    shown.sort(key=order)
    more.sort(key=order)
    open_asks = [ask for ask in p.pic.open_asks() if not p.pic.deferred_until(ask["id"])]
    deferred = [ask for ask in p.pic.open_asks() if p.pic.deferred_until(ask["id"])]
    return {
        "v": VERSION,
        "now": clock.iso(p.now),
        "project": answer_project(p),
        "store": {"state": gate.state, "reason": gate.reason, "skipped_lines": p.pic.skipped_lines},
        "kit": release.standing(p.cfg.kit_version, p.now).answer(),
        "sessions": [card for _, card in shown],
        "more_sessions": [card for _, card in more],
        "needs_you": [p.question(ask) for ask in open_asks if ask["type"] != "fyi"],
        "notes": [p.question(ask) for ask in open_asks if ask["type"] == "fyi"],
        "deferred": [p.question(ask, deferred=True) for ask in deferred],
        "closed": sum(1 for ask in p.pic.asks() if not ask["open"]),
        "in_flight": _in_flight(p),
        "task_types": tasks.types_of(p.cfg),
        "next_task_id": _next_task_id(p),
        "usage": read["usage"],
        "repo": read["repo"],
        "choices": _choices(p),
    }


def answer_project(p: Project) -> dict:
    """The state's `project`: the folder's name, the header's word, the accent's name and the pieces turned on."""
    return {"title": p.root.name, "mark": config.shown_mark(p.cfg, p.root), "accent": p.cfg.accent,
            "pieces": {name: p.cfg.on(name) for name in config.PIECES}}


# A session's context counts as nearly full from this many tokens: Claude Code's records do not say the window's size.
HOT_TOKENS = 700_000


def _read_cells(entry: Optional[dict]) -> dict:
    """A card's cells from Claude Code's own record of the session; none where nothing was read."""
    if not entry:
        return {}
    out: dict = {}
    for key in ("title", "model"):
        if entry.get(key):
            out[key] = store.clean(entry[key], READ_TEXT_MAX) or None
    if entry.get("total") is not None:
        out["tokens"] = {"context": entry.get("context") or 0, "total": entry.get("total") or 0,
                         "subagents": entry.get("subagents") or 0, "window": None, "used_pct": None,
                         "hot": (entry.get("context") or 0) >= HOT_TOKENS}
    for key in ("started", "last_active"):
        if entry.get(key):
            out[key] = entry[key]
    out["children"] = list(entry.get("children") or [])
    return out


def _choices(p: Project) -> dict:
    """This machine's choices, for the footer, and whether a service runs the dashboard."""
    held = getattr(config.load_local(p.root), "choices", {}) or {}
    names = getattr(config, "CHOICES", ("dashboard.port", "dashboard.remember", "reads.claude_code", "shared_ok"))
    out: dict = {name: (held.get(name) if name == "dashboard.port" else held.get(name) is True) for name in names}
    installed = getattr(service, "installed", None)
    try:
        out["service"] = bool(installed(p.root)) if installed is not None else False
    except Exception:
        out["service"] = False
    return out


def _in_flight(p: Project) -> List[dict]:
    """The open tasks a live claim holds, an open session names, or an open decision or review waits on."""
    named: Dict[str, List[str]] = {}
    for found in p.pic.sessions():
        live = found["state"] not in ("gone", "returned") and not found["archived"]
        if live and found["task"] and not found["held"]:
            named.setdefault(found["task"], []).append(found["short"])
    asking: Dict[str, int] = {}
    for ask in p.pic.open_asks():
        if ask["type"] != "fyi" and ask["task"]:
            # A question put off still keeps its task in flight, and is not counted as one that needs the person.
            counted = 0 if p.pic.deferred_until(ask["id"]) else 1
            asking[ask["task"]] = asking.get(ask["task"], 0) + counted
    ids = set(named) | set(asking) | {task for task, owner in p.pic.owners().items() if owner}
    out = []
    for task_id in sorted(ids, key=refs.number):
        item = p.task(task_id)
        if item is not None and item.status == "retired":
            continue
        out.append({
            "id": task_id,
            "title": title(item) if item else None,
            "type": task_type(item),
            "priority": field(item, "priority") if item else None,
            "parent": task_parent(item),
            "hold": field(item, "hold") if item else None,
            **p.owner_fields(task_id),
            "named_by": named.get(task_id, []),
            "asks": asking.get(task_id, 0),
        })
    return out


def task_type(item) -> Optional[str]:
    """A task's type when it is a well-formed word, listed or not; None otherwise."""
    found = getattr(item, "type", None)
    return found if config.is_type(found) else None


def task_parent(item) -> Optional[str]:
    """A task's parent when it is a well-formed task id, a file of it or not; None otherwise."""
    found = getattr(item, "parent", None)
    return found if refs.is_task(found) else None


def _task_row(p: Project, item) -> dict:
    return {
        "id": item.id,
        "title": title(item),
        "type": task_type(item),
        "status": field(item, "status"),
        "priority": field(item, "priority"),
        "parent": task_parent(item),
        "hold": field(item, "hold"),
        "opened": field(item, "opened"),
        "retired": field(item, "retired"),
        "lede": lede(item),
        "path": item.path,
        **p.owner_fields(item.id),
    }


def _ideas_of(p: Project, task_id: str) -> List[str]:
    return sorted(idea.slug for idea in p.ideas().ideas.items if task_id in idea.tasks)


def _next_task_id(p: Project) -> Optional[str]:
    """The id `task new` gives a task with no chosen id and no parent: past every kept range; None when none is left."""
    used = set()
    try:
        with store.Ledger(p.root) as ledger:
            for name in ("claims.jsonl", "asks.jsonl", "status.jsonl"):
                used.update(line["task"] for line in ledger.read(name).records if refs.is_task(line.get("task")))
    except paths.Refused:
        pass
    return tasks.next_id(p.root, p.cfg, used)


def _problems(found: list) -> List[str]:
    return [item.text() for item in found]


def answer_tasks(p: Project) -> dict:
    """`GET /api/tasks`: every task with its owner, its open questions, the ideas that name it, and its problems,
    those `task check` finds across tasks included."""
    listing = p.tasks()
    family = tasks.family(listing, p.cfg)
    rows = []
    for item in listing.items:
        row = _task_row(p, item)
        row["asks"] = [ask["id"] for ask in p.pic.asks() if ask["open"] and ask["task"] == item.id]
        row["ideas"] = _ideas_of(p, item.id)
        row["problems"] = _problems(item.problems + family.get(item.path, []))
        rows.append(row)
    return {"v": VERSION, "folder": listing.folder, "tasks": rows, "next_task_id": _next_task_id(p),
            "problems": [listing.reason] if listing.reason else []}


def _rail(page: markdown.Page) -> Tuple[List[dict], List[dict]]:
    headings, entries = [], []
    for item in page.as_dict()["rail"]:
        kind = item.pop("kind")
        (headings if kind == "heading" else entries).append(item)
    return headings, entries


def answer_task(p: Project, task_id: object) -> dict:
    """`GET /api/task?id=`: one task, its questions, hand-offs and claims, and its file rendered."""
    if not refs.is_task(task_id):
        raise Refusal(BAD_REQUEST)
    item = p.task(task_id)
    if item is None:
        raise Refusal(UNKNOWN_ID)
    row = _task_row(p, item)
    row["asks"] = [p.question(ask) for ask in p.pic.asks() if ask["task"] == task_id]
    row["ideas"] = _ideas_of(p, task_id)
    row["problems"] = _problems(item.problems + tasks.family(p.tasks(), p.cfg).get(item.path, []))
    row["plain"] = one_line(item.plain)
    row["handoffs"] = [{"path": h.path, "date": h.date, "slug": h.slug, "taken": bool(h.taken_by)}
                       for h in reversed(p.handoffs().items) if h.task == task_id]
    row["claims"] = _claims(p, task_id)
    status, rel, real = p.locate(item.path)
    if status == OK:
        row.update(_rendered(*p.render(rel, real)))
    else:
        row.update(_rendered(None, NOT_ALLOWED if status == OUTSIDE else NOT_FOUND))
    return {"v": VERSION, "task": row}


def _rendered(page: Optional[markdown.Page], problem: Optional[str]) -> dict:
    """A file's rendering as an answer carries it; a file the reader refused gives no HTML and its code."""
    if page is None:
        return {"html": "", "headings": [], "entries": [], "plain_text": False, "trimmed": False, "problem": problem}
    headings, entries = _rail(page)
    return {"html": page.html, "headings": headings, "entries": entries, "plain_text": page.failed,
            "trimmed": page.trimmed, "problem": None}


def _claims(p: Project, task_id: str) -> List[dict]:
    """Every claim and release of one task, oldest first, each naming its session by its shown short id."""
    try:
        with store.Ledger(p.root) as ledger:
            lines = ledger.read("claims.jsonl").records
    except paths.Refused:
        return []
    out = []
    for line in lines:
        if line.get("task") != task_id or not store.valid_sid(line.get("sid")):
            continue
        via = line.get("via")
        out.append({"at": line["at"], "session": p.pic.shown(line["sid"]), "event": line["event"],
                    "via": via if via in ("pick-up", "cli", "reopen", "returned") else None})
    return out


def answer_ideas(p: Project) -> dict:
    """`GET /api/ideas`: every idea and reading note, with the links between ideas."""
    found = p.ideas()
    rows = [{
        "slug": idea.slug,
        "title": one_line(idea.title),
        "status": idea.status,
        "proposed_by": idea.proposed_by,
        "opened": idea.opened,
        "tasks": list(idea.tasks),
        "path": idea.path,
        "outcomes": len(idea.outcomes),
        "latest_outcome": idea.latest_outcome or None,
        "revisit_if": idea.has_revisit,
        "cites": list(idea.cites),
        "cited_by": list(idea.cited_by),
        "problems": _problems(idea.problems),
    } for idea in found.ideas.items]
    reading = [{"path": note.path, "title": one_line(note.title), "date": note.date, "checked": note.checked}
               for note in found.reading.items]
    reasons = [listing.reason for listing in (found.ideas, found.reading) if listing.reason]
    return {"v": VERSION, "folder": found.ideas.folder, "ideas": rows, "reading": reading, "problems": reasons}


def _title_of(p: Project, rel: str, real: Path) -> str:
    """A listed file's leading `# ` heading, from its first TITLE_BYTES and through the same checks as a whole read;
    its name when it has none."""
    name = rel.rpartition("/")[2]
    try:
        fd = paths.open_checked(p.root, real.relative_to(p.root).as_posix(), files.MAX_BYTES)
    except (paths.Refused, ValueError):
        return name
    try:
        raw = paths.read_fd(fd, TITLE_BYTES)
    except OSError:
        return name
    finally:
        os.close(fd)
    text, _ = files.decode(raw[:TITLE_BYTES])
    if len(raw) > TITLE_BYTES:
        text = text.rpartition("\n")[0]
    for line in files.from_text(rel, text).body:
        if line.text.strip():
            found = files.heading(line)
            return (one_line(found[1]) if found and found[0] == 1 else "") or name
    return name


def answer_docs(p: Project) -> dict:
    """`GET /api/docs`: the Markdown files of each listed folder, by folder."""
    groups = []
    room = [DOCS_MAX]
    scan = [DOCS_SCAN]
    for rel, real, problem in p.groups():
        if problem is not None:
            groups.append({"dir": rel, "files": [], "left_out": 0, "problem": problem})
            continue
        rows, left_out, problem = _docs_in(p, rel, real, room, scan)
        labels: Dict[str, int] = {}
        for row in rows:
            labels[row["label"]] = labels.get(row["label"], 0) + 1
        for row in rows:
            if labels[row["label"]] > 1:
                row["label"] = "%s · %s" % (row["label"], row["path"][len(rel) + 1:])
        groups.append({"dir": rel, "files": rows, "left_out": left_out, "problem": problem})
    return {"v": VERSION, "folders": groups}


def _row(path: str, label: str, kind: str, dim: bool) -> dict:
    return {"path": path, "label": label, "kind": kind, "dim": dim}


def _readme(name: str) -> bool:
    """True for a folder's README, the one aside the Docs list shows."""
    return name.endswith(".md") and name[:-3].lstrip("_").casefold() == "readme"


def _walk(rel: str, real: Path, scan: List[int], changed: Optional[Dict[str, float]] = None,
          spent: Callable[[], bool] = lambda: False,
          abouts: Optional[List[str]] = None) -> Tuple[List[str], List[str], int, bool]:
    """A listed folder's Markdown files: (those directly in it, those in its subfolders four folders deep at most,
    how many lie deeper, whether the walk stopped early). Links are not followed, no name that begins with a dot is
    entered, and every folder entry read counts against `scan`, shared by all the groups of one answer. `changed`,
    when given, gets each Markdown file's time of last change on disk (seconds), by its path from the root. The walk
    also stops once `spent()` says its time is up. `abouts`, when given, gets each README at a listed depth."""
    top: List[str] = []
    below: List[str] = []
    deeper = 0
    stack = [(real, rel, 1)]
    cut = False
    while stack and not cut:
        folder, shown, depth = stack.pop()
        entries = []
        try:
            with os.scandir(str(folder)) as found:
                for entry in found:
                    if scan[0] <= 0 or spent():
                        cut = True
                        break
                    scan[0] -= 1
                    entries.append(entry)
        except OSError:
            continue
        for entry in sorted(entries, key=lambda item: item.name):
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append((Path(entry.path), shown + "/" + entry.name, depth + 1))
            elif entry.name.endswith(".md") and (not files.is_aside(entry.name) or
                                                 (abouts is not None and _readme(entry.name))):
                if changed is not None:
                    try:
                        changed[shown + "/" + entry.name] = entry.stat(follow_symlinks=False).st_mtime
                    except OSError:
                        pass
                if depth - 1 > DOCS_DEPTH:
                    deeper += 1
                elif abouts is not None and files.is_aside(entry.name):
                    abouts.append(shown + "/" + entry.name)
                elif depth == 1:
                    top.append(shown + "/" + entry.name)
                else:
                    below.append(shown + "/" + entry.name)
    return sorted(top), sorted(below), deeper, cut or bool(stack)


def _docs_in(p: Project, rel: str, real: Path, room: List[int], scan: List[int], titled: bool = True,
             spent: Callable[[], bool] = lambda: False) -> Tuple[List[dict], int, Optional[str]]:
    """One listed folder's rows. A file that is not a task, hand-off, idea or note is labelled by its title, or by
    its name when `titled` is off."""
    kind = next((KINDS[key] for key in KINDS if (p.cfg.dirs.get(key) or "").strip("/") == rel), "doc")
    rows: List[dict] = []
    strays: List[str] = []
    if kind == "task":
        listing = p.tasks()
        rows = [_row(t.path, "%s · %s" % (t.id, title(t)), kind, t.status == "retired")
                for t in listing.items]
        strays = listing.strays
    elif kind == "handoff":
        listing = p.handoffs()
        for h in sorted(listing.items, key=lambda h: h.name, reverse=True):
            task = p.task(h.task)
            rows.append(_row(h.path, "%s · %s · %s" % (h.date, h.task, h.slug), kind,
                             task is not None and task.status == "retired"))
        strays = listing.strays
    elif kind == "idea":
        listing = p.ideas().ideas
        rows = [_row(i.path, one_line(i.title) or i.slug, kind, i.status in DONE_IDEAS) for i in listing.items]
        strays = listing.strays
    elif kind == "reading":
        listing = p.ideas().reading
        rows = [_row(n.path, one_line(n.title) or n.path.rpartition("/")[2], kind, False)
                for n in sorted(listing.items, key=lambda n: n.path, reverse=True)]
        strays = listing.strays
    times: Dict[str, float] = {}
    abouts: List[str] = []
    top, below, left_out, cut = _walk(rel, real, scan, times, spent, abouts)
    if kind == "doc":
        strays = top
    kept = []
    for row in rows:
        if room[0] <= 0:
            left_out += 1
        elif _in_folder(p, row["path"], real):
            room[0] -= 1
            kept.append(row)
    for path in list(strays) + below + sorted(abouts):
        if room[0] <= 0:
            left_out += 1
        elif _in_folder(p, path, real):
            room[0] -= 1
            label = _title_of(p, path, p.locate(path)[2]) if titled else path.rpartition("/")[2]
            kept.append(_row(path, label, "doc", False))
    for row in kept:
        row["changed"] = _changed(p, times.get(row["path"]))
    return kept, left_out, TOO_MANY if cut else None


def _changed(p: Project, seconds: Optional[float]) -> Optional[str]:
    """A file's time of last change in the stored form, with the offset of the answer's clock; None when unknown."""
    if seconds is None:
        return None
    try:
        return clock.iso(datetime.fromtimestamp(int(seconds), p.now.tzinfo))
    except (OverflowError, OSError, ValueError):
        return None


def _in_folder(p: Project, path: str, real: Path) -> bool:
    """True for a file that passes the path check and, after links, still sits in this listed folder."""
    status, norm, found = p.locate(path)
    return status == OK and norm == path and real in found.parents


def answer_doc(p: Project, rel: object) -> dict:
    """`GET /api/doc?path=`: one Markdown file of a listed folder, rendered."""
    if not isinstance(rel, str) or not rel:
        raise Refusal(BAD_REQUEST)
    if not rel.lower().endswith(".md") or "template" in rel.rpartition("/")[2].lower():
        raise Refusal(NOT_ALLOWED)
    status, norm, real = p.locate(rel)
    if status == OUTSIDE:
        raise Refusal(NOT_ALLOWED)
    if status == MISSING:
        raise Refusal(NOT_FOUND)
    page, problem = p.render(norm, real)
    rendered = _rendered(page, problem)
    return {"v": VERSION, "doc": {
        "path": norm,
        "kind": p.kind_of(norm),
        "title": (page.title if page is not None else "") or norm.rpartition("/")[2],
        **rendered,
        "lines": _line_count(p, norm, real) if page is not None else None,
    }}


def _line_count(p: Project, rel: str, real: Path) -> Optional[int]:
    """How many lines a file holds, the last one counted whether or not a line break ends it; None if unread."""
    doc = files.load_checked(p.root, real, rel)
    if not doc.read:
        return None
    return doc.text.count("\n") + (1 if doc.text and not doc.text.endswith("\n") else 0)


def answer_docsearch(p: Project, q: object, timer: Callable[[], float] = time.monotonic) -> dict:
    """`GET /api/docsearch?q=`: the files `/api/docs` lists whose text holds `q`, as plain text and in any case, in
    the order of that list. Never a pattern. The clock is read through the listing's walk and between files: once
    SEARCH_SECONDS are spent nothing more is read, and `more` says more may exist."""
    if not isinstance(q, str) or not SEARCH_MIN <= len(q.strip()) <= SEARCH_MAX:
        raise Refusal(BAD_REQUEST)
    q = q.strip()
    wanted = q.lower()
    stop = timer() + SEARCH_SECONDS

    def spent() -> bool:
        return timer() > stop

    hits, files_hit, lines_hit = [], 0, 0
    rows, stopped = _listed(p, spent)
    for row in rows:
        if spent():
            stopped = True
            break
        found, count = _search_file(p, row["path"], wanted)
        if not count:
            continue
        files_hit += 1
        lines_hit += count
        if len(hits) < SEARCH_FILES:
            title = _title_of(p, row["path"], p.locate(row["path"])[2]) if row["kind"] == "doc" else row["label"]
            hits.append({"path": row["path"], "kind": row["kind"], "title": title, "n": count, "snips": found})
    return {"v": VERSION, "q": q, "words": [q], "hits": hits, "files": files_hit, "lines": lines_hit,
            "more": stopped or files_hit > len(hits)}


def _listed(p: Project, spent: Callable[[], bool]) -> Tuple[List[dict], bool]:
    """The rows `/api/docs` lists, in its order, with no title read; and whether the time ran out while listing."""
    rows: List[dict] = []
    room, scan = [DOCS_MAX], [DOCS_SCAN]
    for rel, real, problem in p.groups():
        if spent():
            return rows, True
        if problem is None:
            rows += _docs_in(p, rel, real, room, scan, titled=False, spent=spent)[0]
    return rows, spent()


def _search_file(p: Project, rel: str, wanted: str) -> Tuple[List[dict], int]:
    """The first SEARCH_PER_FILE lines of one listed file that hold `wanted` (lower case), each with its number, its
    text cut around the match and the id of the heading above it when the reader's id for that heading is plain to
    work out (else None); and how many lines hold it in all."""
    if not rel.lower().endswith(".md") or "template" in rel.rpartition("/")[2].lower():
        return [], 0
    status, norm, real = p.locate(rel)
    if status != OK or norm != rel:
        return [], 0
    doc = files.load_checked(p.root, real, rel)
    if not doc.read:
        return [], 0
    first = doc.body[0].no if doc.body else 0
    taken: Dict[str, int] = {}
    out, under, count = [], None, 0
    for number, line in enumerate(doc.text.split("\n"), 1):
        if len(out) < SEARCH_PER_FILE and 0 <= number - first < len(doc.body):
            found = files.heading(doc.body[number - first])
            if found is not None:
                base = markdown.anchor_for(found[1])
                seen = taken.get(base, 0)
                taken[base] = seen + 1
                under = None if _MARKUP.search(found[1]) else (base if seen == 0 else "%s-%d" % (base, seen))
        at = line.lower().find(wanted)
        if at < 0:
            continue
        count += 1
        if len(out) >= SEARCH_PER_FILE:
            continue
        if len(line.lower()) != len(line):
            at = 0
        start = max(0, at - SNIP_BEFORE)
        piece = store.clean(line[start:start + SNIP], SNIP)
        text = ("…" if start else "") + piece + ("…" if start + SNIP < len(line.rstrip()) else "")
        out.append({"line": number, "text": text, "h": under})
    return out, count


def answer_asks(p: Project) -> dict:
    """`GET /api/asks`: every question, the closed ones included, newest first."""
    return {"v": VERSION, "asks": [p.question(ask, deferred=True) for ask in reversed(p.pic.asks())]}


def answer_ask(p: Project, ask_id: object) -> dict:
    """`GET /api/ask?id=`: one question with its history."""
    if not refs.is_ask(ask_id):
        raise Refusal(BAD_REQUEST)
    found = p.pic.ask(ask_id)
    if found is None:
        raise Refusal(UNKNOWN_ID)
    return {"v": VERSION, "ask": p.question(found, deferred=True)}


def picture(p: Project, rel: object) -> Tuple[bytes, str]:
    """`GET /api/file?path=`: a picture of a listed folder, as (bytes, content type). Raises Refusal."""
    if not isinstance(rel, str) or not rel:
        raise Refusal(BAD_REQUEST)
    kind = PICTURE_TYPES.get(posixpath.splitext(rel)[1].lower())
    if kind is None:
        raise Refusal(NOT_ALLOWED)
    status, _, real = p.locate(rel)
    if status == OUTSIDE:
        raise Refusal(NOT_ALLOWED)
    if status == MISSING:
        raise Refusal(NOT_FOUND)
    return read_capped(p.root, real, PICTURE_MAX), kind


def read_capped(base: Path, real: Path, cap: int) -> bytes:
    """The bytes of a checked file under `base`, opened part by part and never through a link. Raises Refusal."""
    try:
        fd = paths.open_checked(base, real.relative_to(base).as_posix(), cap)
    except paths.Refused as why:
        raise Refusal({paths.TOO_LARGE: TOO_LARGE, paths.LINK: NOT_ALLOWED}.get(why.reason, NOT_FOUND)) from None
    except ValueError:
        raise Refusal(NOT_ALLOWED) from None
    try:
        data = paths.read_fd(fd, cap)
    finally:
        os.close(fd)
    if len(data) > cap:
        raise Refusal(TOO_LARGE)
    return data
