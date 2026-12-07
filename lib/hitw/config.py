"""A project's settings: the file that travels with the repository, and the one that stays on this machine.

Both may have come with a clone. Reading never raises: a bad entry is ignored and named in `problems`.
"""
from __future__ import annotations

import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import brand, paths, refs

VERSION = 1
PIECES = ("rules", "tasks", "ideas", "two_repos", "reporting", "dashboard", "roles")
DIR_KEYS = ("tasks", "handoffs", "ideas", "reading")
DEFAULT_DIRS = {"tasks": "tasks", "handoffs": "handoffs", "ideas": "ideas", "reading": "reading"}
DEFAULT_DOCS = ["tasks", "handoffs", "ideas", "reading", "docs"]
DEFAULT_GATES = ["a push", "spending money", "deleting data", "anything sent out under my name"]
DEFAULT_RULES_FILE = paths.RULES_FILES[0]
# The words setup adds to `asked` as each of its questions is answered: a piece's id, or one of its settings.
ASKED_WORDS = PIECES + ("transcripts", "permissions", "updates", "autocompact", "types")

# The words a task's `type:` may take when the file sets no `task_types`; a word is WORD, and a list holds at
# most MAX_TASK_TYPES of them.
DEFAULT_TASK_TYPES = ("build", "measure", "write", "review", "research", "ops")
MAX_TASK_TYPES = 10
WORD = re.compile(r"[a-z][a-z0-9-]{0,19}")
# A block of task ids kept for a task or for a purpose: `{"ids": "T40-T49", "for": "T12"}`.
RANGE_KEYS = ("ids", "for")
RANGE_WIDTH = 100
MAX_RANGES = 100
_RANGE_IDS = re.compile(r"(T[0-9]+)-(T[0-9]+)")
_LOWER_ID = re.compile(r"t[0-9]+")

MAX_BYTES = 262144
MAX_DOCS = 24
MAX_GATES = 24
MAX_GATE_CHARS = 200

# Every key a settings file may hold, by level; None marks a leaf.
KEYS: Dict[str, object] = {
    "v": None, "kit_version": None, "pieces": {name: None for name in PIECES},
    "dirs": {**{key: None for key in DIR_KEYS}, "docs": None}, "rules_file": None, "gates": None,
    "dashboard": {"mark": None, "accent": None}, "asked": None, "task_types": None, "ranges": None,
}
# A `dashboard.port` in this file is not read: the port is one of this machine's choices.
IGNORED_PORT = "dashboard.port"
# The word in the dashboard's header: one line, this many characters at most, none of these Unicode categories.
MARK_MAX = 40
_MARK_DROPS = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})
# The dashboard's accent colour, by name; the page's sheet holds a colour for each, under the same names.
ACCENTS = ("carmine", "vermillion", "ochre", "green", "teal", "indigo")
DEFAULT_ACCENT = "carmine"
# The settings of `config.json` a person changes by name, after setup: the header's word and the accent.
MARK, ACCENT = "mark", "accent"
PROJECT_SETTINGS = (MARK, ACCENT)
# Why a value of one of them is refused. Fixed words.
SETTING_UNKNOWN = "unknown-setting"
MARK_TOO_LONG = "too-long"
MARK_HIDDEN = "hidden-character"
ACCENT_UNKNOWN = "unknown-accent"

# Why an entry was ignored. Fixed words.
UNREADABLE = "unreadable"
NOT_AN_OBJECT = "not-an-object"
BAD_PATH = "bad-path"
BAD_VALUE = "bad-value"
UNKNOWN_KEY = "unknown-key"
# Why one entry of `ranges` was ignored.
RANGE_NOT_IDS = "not two task ids"
RANGE_WIDE = "wider than %d ids" % RANGE_WIDTH
RANGE_BAD_HOLDER = "a holder that is no task and no word"
# A file whose `v` is higher than VERSION: written by a newer kit. The kit never writes over it.
NEWER = "newer"
# How a key the kit cannot print is named in `problems`.
UNPRINTABLE_KEY = "?"
# What stands in for a value that holds a lone surrogate, so that every check below refuses it.
_HOSTILE = object()

# The key of `config.local.json` that holds this machine's marking key, as 64 hexadecimal characters.
KEY = "key"
KEY_BYTES = 32
_KEY_TEXT = re.compile(r"[0-9a-f]{%d}" % (2 * KEY_BYTES))
# The key of `config.local.json` that holds this machine's choices, a flat map of the names below.
CHOICES_KEY = "choices"
LOCAL_KEYS = ("v", "enabled", "root", "inode", "allow_tracked_store", KEY, CHOICES_KEY)

# This machine's choices. Absent means: a new port at each launch; the sign-in ends when the server restarts; no
# file of Claude Code's is opened; a fixed port and a remembered sign-in are refused while other accounts exist.
PORT = "dashboard.port"
REMEMBER = "dashboard.remember"
READS = "reads.claude_code"
SHARED_OK = "shared_ok"
CHOICES = (PORT, REMEMBER, READS, SHARED_OK)
# The choices that belong to the dashboard, which removing its piece clears.
DASHBOARD_CHOICES = (PORT, REMEMBER, READS)
PORT_LOW = 1024
PORT_HIGH = 65535
# Where `pick` draws a port: below the range from which macOS and Linux hand out ports to outgoing connections.
PICK_LOW = 20000
PICK_HIGH = 29999

# Why a `config.local.json` that is there does not turn the kit on here with a key. Fixed words.
LOST_ELSEWHERE = "elsewhere"
LOST_DAMAGED = "damaged"
LOST_NO_KEY = "no-key"

Problem = Tuple[str, str]


@dataclass(frozen=True)
class Range:
    """A block of task ids, from `low` to `high` inclusive, kept for a task id or a word (`holder`)."""

    low: int
    high: int
    holder: str

    @property
    def ids(self) -> str:
        return "T%d-T%d" % (self.low, self.high)

    @property
    def for_task(self) -> bool:
        return refs.is_task(self.holder)

    def holds(self, number: int) -> bool:
        return self.low <= number <= self.high

    def overlaps(self, other: "Range") -> bool:
        return self.low <= other.high and other.low <= self.high


def parse_range(ids: object, holder: object) -> Optional[Range]:
    """A range from its two stored values, or None when either fails its pattern, the ids run backwards, or the
    range is wider than RANGE_WIDTH ids."""
    return read_range(ids, holder)[0]


def read_range(ids: object, holder: object) -> Tuple[Optional[Range], str]:
    """A range from its two stored values, or None with why not: RANGE_NOT_IDS (two task ids, the first no higher
    than the last), RANGE_WIDE or RANGE_BAD_HOLDER."""
    found = _RANGE_IDS.fullmatch(ids) if isinstance(ids, str) else None
    if found is None or not refs.is_task(found.group(1)) or not refs.is_task(found.group(2)):
        return None, RANGE_NOT_IDS
    low, high = refs.number(found.group(1)), refs.number(found.group(2))
    if low > high:
        return None, RANGE_NOT_IDS
    if high - low + 1 > RANGE_WIDTH:
        return None, RANGE_WIDE
    if not isinstance(holder, str) or not (refs.is_task(holder) or is_purpose(holder)):
        return None, RANGE_BAD_HOLDER
    return Range(low, high, holder), ""


def is_purpose(word: object) -> bool:
    """True for a word a range may be kept for: WORD, and not a task id written in lower case (`t12`)."""
    return isinstance(word, str) and WORD.fullmatch(word) is not None and _LOWER_ID.fullmatch(word) is None


def is_type(word: object) -> bool:
    """True for a word a task's type may be: WORD, whether or not the project lists it."""
    return isinstance(word, str) and WORD.fullmatch(word) is not None


@dataclass
class Config:
    """What `config.json` says, after every entry passed its check."""

    found: bool = False
    kit_version: str = ""
    pieces: Dict[str, bool] = field(default_factory=lambda: {name: False for name in PIECES})
    dirs: Dict[str, Optional[str]] = field(default_factory=lambda: dict(DEFAULT_DIRS))
    docs: List[str] = field(default_factory=lambda: list(DEFAULT_DOCS))
    rules_file: str = DEFAULT_RULES_FILE
    gates: List[str] = field(default_factory=list)
    # The word for the dashboard's header, cleaned; "" when the file sets none.
    mark: str = ""
    # The dashboard's accent: a name of ACCENTS.
    accent: str = DEFAULT_ACCENT
    # The questions setup has asked here; None when the file holds no `asked`, as one written before it did not.
    asked: Optional[List[str]] = None
    # The words a task's `type:` may take, and the blocks of task ids kept, in the file's order.
    task_types: List[str] = field(default_factory=lambda: list(DEFAULT_TASK_TYPES))
    ranges: List[Range] = field(default_factory=list)
    problems: List[Problem] = field(default_factory=list)
    # When set (the dashboard sets it), a project's files are read only from inside these real folders.
    confine: Optional[Tuple[Path, ...]] = None

    def on(self, piece: str) -> bool:
        return bool(self.pieces.get(piece))

    def folder(self, root: os.PathLike, key: str) -> Optional[Path]:
        """The real path of one of the project's folders, or None when it is unset or failed its check."""
        return paths.inside(root, self.dirs.get(key))

    def doc_folders(self, root: os.PathLike) -> List[Path]:
        """The real paths of the folders the Docs view may read."""
        found = (paths.inside(root, rel) for rel in self.docs)
        return [path for path in found if path is not None]


@dataclass
class Local:
    """What `config.local.json` says: this machine's own switches."""

    found: bool = False
    enabled: bool = False
    elsewhere: bool = False
    allow_tracked_store: bool = False
    # The marking key while the turn-on is in force here; None when it is not, or holds no well-formed key.
    key: Optional[bytes] = field(default=None, repr=False)
    # This machine's choices that passed their check, while the turn-on is in force here; empty otherwise.
    choices: Dict[str, object] = field(default_factory=dict)
    # The choices the file holds, whether or not its turn-on is in force here.
    stored_choices: Dict[str, object] = field(default_factory=dict)
    problems: List[Problem] = field(default_factory=list)


def default(kit_version: str) -> dict:
    """The content of a new `config.json`, every piece off."""
    return {
        "v": VERSION,
        "kit_version": kit_version,
        "pieces": {name: False for name in PIECES},
        "dirs": {**DEFAULT_DIRS, "docs": list(DEFAULT_DOCS)},
        "rules_file": DEFAULT_RULES_FILE,
        "gates": list(DEFAULT_GATES),
        "task_types": list(DEFAULT_TASK_TYPES),
        "dashboard": {},
    }


def default_local(root: os.PathLike) -> dict:
    """The content of a new `config.local.json`: the kit turned on, on this machine, for this folder.

    It names the folder by its real path and by the inode number of its records folder, which must exist, and
    holds a new random key.
    """
    import secrets  # here, not at the top: only a turn-on needs it, and every hook event imports this module
    return {"v": VERSION, "enabled": True, "root": _real(root), "inode": _inode(root), "allow_tracked_store": False,
            KEY: secrets.token_bytes(KEY_BYTES).hex()}


def _real(root: os.PathLike) -> str:
    return str(Path(root).resolve())


def _inode(root: os.PathLike) -> Optional[int]:
    """The inode number of the project's records folder, or None when it is not a real folder."""
    try:
        info = os.lstat(os.path.join(os.fspath(root), paths.LEDGER))
    except OSError:
        return None
    return info.st_ino if stat.S_ISDIR(info.st_mode) else None


def _dotted(rel: object) -> bool:
    """True for a path with a part that begins with a dot."""
    return isinstance(rel, str) and any(part.startswith(".") for part in rel.split("/"))


def _number(value: object) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def dumps(value: dict) -> str:
    """The stored form of a settings file; in ASCII escapes when a value holds a code point UTF-8 cannot write."""
    return json.dumps(value, indent=2, ensure_ascii=paths.surrogate(value)) + "\n"


def newer(found: object) -> bool:
    """True when a Config or a Local was read from a file a newer kit wrote."""
    return any(why == NEWER for why, _ in getattr(found, "problems", ()))


def _masked(value: object, depth: int = 3) -> object:
    """A copy of a value read from JSON in which every string holding a lone surrogate, down to the depth the
    settings are read at, is _HOSTILE. Deeper values are kept as they are: no check reads them as text."""
    if isinstance(value, str):
        return _HOSTILE if paths.surrogate(value) else value
    if depth <= 0:
        return value
    if isinstance(value, dict):
        return {key: _masked(inner, depth - 1) for key, inner in value.items()}
    if isinstance(value, list):
        return [_masked(inner, depth - 1) for inner in value]
    return value


def _later(raw: dict) -> bool:
    """True when the file says it is of a version higher than this kit's."""
    version = _number(raw.get("v"))
    return version is not None and version > VERSION


def _read(root: os.PathLike, name: str) -> Tuple[Optional[dict], List[Problem]]:
    """One settings file as a dict; (None, []) when the folder or the file is absent."""
    try:
        ledger = paths.open_ledger(root)
    except paths.Refused as why:
        return None, ([] if why.reason == paths.MISSING else [(why.reason, paths.LEDGER)])
    try:
        raw = paths.read_in(ledger, name, MAX_BYTES + 1)
    except paths.Refused as why:
        return None, [(why.reason, name)]
    finally:
        os.close(ledger)
    if raw is None:
        return None, []
    if len(raw) > MAX_BYTES:
        return None, [(UNREADABLE, name)]
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, [(UNREADABLE, name)]
    if not isinstance(value, dict):
        return None, [(NOT_AN_OBJECT, name)]
    return value, []


def _clean(text: str, limit: int) -> str:
    kept = "".join(" " if c in "\r\n\t" else c for c in text if c in "\r\n\t" or (ord(c) >= 32 and ord(c) != 127))
    return " ".join(kept.split())[:limit]


def clean_mark(text: str) -> str:
    """One line: NFKC, then control, format, surrogate, private-use and line or paragraph separator characters
    dropped, white space trimmed and made single, MARK_MAX characters at most."""
    folded = unicodedata.normalize("NFKC", text)
    kept = "".join(c for c in folded if unicodedata.category(c) not in _MARK_DROPS)
    return " ".join(kept.split())[:MARK_MAX].rstrip()


def unknown_keys(value: object, known: object = KEYS, place: str = "") -> List[str]:
    """The dotted place of every key the settings may not hold, at any level, in the file's order."""
    if not isinstance(value, dict) or not isinstance(known, dict):
        return []
    out: List[str] = []
    for key, inner in value.items():
        name = UNPRINTABLE_KEY if paths.surrogate(key) else str(key)
        where = place + "." + name if place else name
        if key not in known:
            out.append(where)
        else:
            out += unknown_keys(inner, known[key], where)
    return out


def load(root: os.PathLike) -> Config:
    """The project's travelling settings. A missing file gives the defaults with every piece off."""
    cfg = Config()
    raw, cfg.problems = _read(root, paths.CONFIG)
    if raw is None:
        return cfg
    cfg.found = True
    given = raw
    raw = _masked(raw)
    if isinstance(given.get("dashboard"), dict) and isinstance(given["dashboard"].get("mark"), str):
        # The header word is cleaned of its surrogates as of every hidden character, and stands.
        raw["dashboard"]["mark"] = given["dashboard"]["mark"]
    if _later(raw):
        cfg.problems.append((NEWER, "v"))
    elif raw.get("v") is _HOSTILE:
        cfg.problems.append((BAD_VALUE, "v"))
    cfg.problems += [(UNKNOWN_KEY, where) for where in unknown_keys(raw)]

    version = raw.get("kit_version")
    if isinstance(version, str):
        cfg.kit_version = _clean(version, 40)
    elif version is _HOSTILE:
        cfg.problems.append((BAD_VALUE, "kit_version"))

    pieces = raw.get("pieces")
    if isinstance(pieces, dict):
        for name in PIECES:
            if name in pieces:
                if isinstance(pieces[name], bool):
                    cfg.pieces[name] = pieces[name]
                else:
                    cfg.problems.append((BAD_VALUE, "pieces." + name))
    elif pieces is not None:
        cfg.problems.append((BAD_VALUE, "pieces"))

    dirs = raw.get("dirs")
    if isinstance(dirs, dict):
        for key in DIR_KEYS:
            if key in dirs:
                if paths.inside(root, dirs[key]) is not None and not _dotted(dirs[key]):
                    cfg.dirs[key] = dirs[key]
                else:
                    cfg.dirs[key] = None
                    cfg.problems.append((BAD_PATH, "dirs." + key))
        if "docs" in dirs:
            listed = dirs["docs"]
            cfg.docs = []
            if isinstance(listed, list) and len(listed) <= MAX_DOCS:
                for index, rel in enumerate(listed):
                    if paths.inside(root, rel) is not None and not _dotted(rel):
                        cfg.docs.append(rel)
                    else:
                        cfg.problems.append((BAD_PATH, "dirs.docs[%d]" % index))
            else:
                cfg.problems.append((BAD_VALUE, "dirs.docs"))
    elif dirs is not None:
        cfg.problems.append((BAD_VALUE, "dirs"))

    rules_file = raw.get("rules_file")
    if rules_file in paths.RULES_FILES:
        cfg.rules_file = rules_file
    elif rules_file is not None:
        cfg.problems.append((BAD_VALUE, "rules_file"))

    gates = raw.get("gates")
    if isinstance(gates, list) and len(gates) <= MAX_GATES and all(isinstance(g, str) for g in gates):
        cfg.gates = [g for g in (_clean(g, MAX_GATE_CHARS) for g in gates) if g]
    elif gates is not None:
        cfg.problems.append((BAD_VALUE, "gates"))

    dashboard = raw.get("dashboard")
    if dashboard is _HOSTILE:
        cfg.problems.append((BAD_VALUE, "dashboard"))
    if isinstance(dashboard, dict) and "mark" in dashboard:
        if isinstance(dashboard["mark"], str):
            cfg.mark = clean_mark(dashboard["mark"])
        else:
            cfg.problems.append((BAD_VALUE, "dashboard.mark"))
    if isinstance(dashboard, dict) and "accent" in dashboard:
        if dashboard["accent"] in ACCENTS:
            cfg.accent = dashboard["accent"]
        else:
            cfg.problems.append((BAD_VALUE, "dashboard.accent"))

    asked = raw.get("asked")
    if isinstance(asked, list) and len(asked) <= len(ASKED_WORDS):
        cfg.asked = []
        for index, word in enumerate(asked):
            if word in ASKED_WORDS and word not in cfg.asked:
                cfg.asked.append(word)
            else:
                cfg.problems.append((BAD_VALUE, "asked[%d]" % index))
    elif asked is not None:
        cfg.problems.append((BAD_VALUE, "asked"))

    _task_settings(cfg, raw)
    return cfg


def _task_settings(cfg: Config, raw: dict) -> None:
    """`task_types` and `ranges`: a bad word or range is left out and named; a bad list keeps the default."""
    types = raw.get("task_types")
    if isinstance(types, list) and len(types) <= MAX_TASK_TYPES:
        cfg.task_types = []
        for index, word in enumerate(types):
            if is_type(word) and word not in cfg.task_types:
                cfg.task_types.append(word)
            else:
                cfg.problems.append((BAD_VALUE, "task_types[%d]" % index))
    elif types is not None:
        cfg.problems.append((BAD_VALUE, "task_types"))

    ranges = raw.get("ranges")
    if isinstance(ranges, list) and len(ranges) <= MAX_RANGES:
        for index, entry in enumerate(ranges):
            place = "ranges[%d]" % index
            if not isinstance(entry, dict) or not all(key in entry for key in RANGE_KEYS):
                cfg.problems.append((BAD_VALUE, place))
                continue
            cfg.problems += [(UNKNOWN_KEY, where) for where in
                             unknown_keys(entry, {key: None for key in RANGE_KEYS}, place)]
            kept, why = read_range(entry["ids"], entry["for"])
            if kept is None:
                cfg.problems.append((why, place))
            else:
                cfg.ranges.append(kept)
    elif ranges is not None:
        cfg.problems.append((BAD_VALUE, "ranges"))


def raw_config(root: os.PathLike) -> Tuple[Optional[dict], List[Problem]]:
    """`config.json` as stored, or None with the reason when it is absent or cannot be read as an object."""
    return _read(root, paths.CONFIG)


def with_range(raw: dict, kept: Range) -> dict:
    """The settings as stored with one range added at the end of `ranges`, every other key as it was."""
    out = dict(raw)
    out["ranges"] = list(raw.get("ranges") or []) + [{"ids": kept.ids, "for": kept.holder}]
    return out


def shown_mark(cfg: Config, root: os.PathLike) -> str:
    """The header's word: the file's, else the project folder's name cleaned as a mark, else the kit's name."""
    return cfg.mark or clean_mark(Path(root).name) or brand.NAME


def setting_problem(name: object, value: object) -> Optional[str]:
    """Why a value cannot be written for a project setting (SETTING_UNKNOWN, MARK_TOO_LONG, MARK_HIDDEN or
    ACCENT_UNKNOWN), or None. A mark is one line of at most MARK_MAX characters with no hidden character; an empty
    one unsets it."""
    if name not in PROJECT_SETTINGS:
        return SETTING_UNKNOWN
    if name == ACCENT:
        return None if value in ACCENTS else ACCENT_UNKNOWN
    if not isinstance(value, str) or paths.surrogate(value):
        return MARK_HIDDEN
    word = value.strip(" ")
    folded = unicodedata.normalize("NFKC", word)
    if any(unicodedata.category(c) in _MARK_DROPS for c in word + folded):
        return MARK_HIDDEN
    if len(folded) > MARK_MAX:
        return MARK_TOO_LONG
    return None


def stored_setting(name: str, value: str) -> Optional[str]:
    """What a checked value is stored as: a mark cleaned as the header shows it, None for an empty mark (the key goes)."""
    if name == MARK:
        return clean_mark(value) or None
    return value


def setting_unchanged(cfg: Config, name: str, value: str) -> bool:
    """True when writing a checked value would change nothing the kit reads, and the stored entry has no problem."""
    if any(where in ("dashboard", "dashboard." + name) for _, where in cfg.problems):
        return False
    if name == MARK:
        return cfg.mark == clean_mark(value)
    return cfg.accent == value


def with_setting(raw: dict, name: str, value: Optional[str]) -> dict:
    """The settings as stored with one key of `dashboard` set, or taken out for None, every other key as it was."""
    out = dict(raw)
    inner = dict(raw.get("dashboard") or {})
    if value is None:
        inner.pop(name, None)
    else:
        inner[name] = value
    out["dashboard"] = inner
    return out


def load_local(root: os.PathLike) -> Local:
    """This machine's switches.

    The kit is on only when the file says `"enabled": true` and names this very folder: its `root`, and the
    `inode` of its records folder. A file that arrived with a clone or an archive names the folder it was made
    in, so it turns nothing on here. A device number, which a disk mounted again may change, is not read.
    """
    local = Local()
    raw, local.problems = _read(root, paths.LOCAL)
    if raw is None:
        return local
    local.found = True
    if _later(raw):
        # A turn-on a newer kit wrote may mean more than this kit can read: the kit stays off here.
        local.problems.append((NEWER, paths.LOCAL))
        return local
    raw = _masked(raw)
    local.problems += [(BAD_VALUE, key) for key, value in raw.items() if value is _HOSTILE and key in LOCAL_KEYS]
    turned_on = raw.get("enabled") is True
    here = _inode(root)
    local.elsewhere = turned_on and (raw.get("root") != _real(root) or here is None or _number(raw.get("inode")) != here)
    local.enabled = turned_on and not local.elsewhere
    local.allow_tracked_store = raw.get("allow_tracked_store") is True
    text = raw.get(KEY)
    if local.enabled and isinstance(text, str) and _KEY_TEXT.fullmatch(text):
        local.key = bytes.fromhex(text)
    local.stored_choices, bad = read_choices(raw.get(CHOICES_KEY))
    local.problems += [(BAD_VALUE, CHOICES_KEY + ("." + name if name else "")) for name in bad]
    if local.enabled:
        local.choices = dict(local.stored_choices)
    return local


def good_choice(name: str, value: object) -> bool:
    """True for a value a stored choice may hold: a port from PORT_LOW to PORT_HIGH, or the JSON value true."""
    if name == PORT:
        number = _number(value)
        return number is not None and PORT_LOW <= number <= PORT_HIGH
    return name in CHOICES and value is True


def read_choices(raw: object) -> Tuple[Dict[str, object], List[str]]:
    """The stored choices that pass, in the order of CHOICES, and the names of those that do not ("" for a value
    that is not a map)."""
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, [""]
    kept = {name: raw[name] for name in CHOICES if name in raw and good_choice(name, raw[name])}
    bad = [name for name in CHOICES if name in raw and name not in kept]
    bad += ["?" for name in raw if name not in CHOICES]
    return kept, bad


def raw_local(root: os.PathLike) -> Optional[dict]:
    """`config.local.json` as stored, or None when it is absent or cannot be read as an object."""
    raw, _ = _read(root, paths.LOCAL)
    return raw


def with_choices(raw: dict, choices: Dict[str, object]) -> dict:
    """A turn-on's content with its choices replaced, every other key as it was; no `choices` key when there are
    none."""
    out = {key: value for key, value in raw.items() if key != CHOICES_KEY}
    kept = {name: choices[name] for name in CHOICES if name in choices}
    if kept:
        out[CHOICES_KEY] = kept
    return out


def lost(local: Local) -> Optional[str]:
    """Why a turn-on file that is there does not turn the kit on here with a key (LOST_*); None when there is no
    such file, or it does."""
    if any(where == paths.LOCAL for _, where in local.problems):
        return LOST_DAMAGED
    if not local.found:
        return None
    if local.elsewhere:
        return LOST_ELSEWHERE
    if not local.enabled:
        return LOST_DAMAGED
    return LOST_NO_KEY if local.key is None else None


def enabled(root: os.PathLike) -> bool:
    """True when this machine's owner turned the kit on in this project."""
    return load_local(root).enabled


# ---------------------------------------------------------------- setting this machine's choices

# How a choice is typed on the command line, and the value words each takes.
YES, NO = "yes", "no"
PICK, NEW = "pick", "new"

# What setting choices says. Fixed lines.
CHOICE_UNKNOWN = "Nothing was written: a choice is name=value, and the names are %s." % ", ".join(CHOICES)
CHOICE_BAD_PORT = ("Nothing was written: dashboard.port takes pick, new, or a number from %d to %d."
                   % (PORT_LOW, PORT_HIGH))
CHOICE_BAD_YES_NO = "Nothing was written: %s takes yes or no."
CHOICE_TWICE = "Nothing was written: %s is named twice."
CHOICE_NO_PICK = ("Nothing was written: no port from %d to %d could be bound on both 127.0.0.1 and ::1."
                  % (PICK_LOW, PICK_HIGH))
REMEMBER_NEEDS_PORT = ("Nothing was written: a remembered sign-in needs a fixed port; add dashboard.port=pick, or a "
                       "number.")
PORT_HELD_BY_SERVICE = ("Nothing was written: the always-on dashboard needs its fixed port; run `%s dashboard service "
                        "remove` first.")
SHARED_REFUSED = ("Nothing was written: this machine has %s, and on a machine with other accounts a fixed port or a "
                  "remembered sign-in lets a program of theirs act in your browser at that address. Only on "
                  "demand is offered here; add shared_ok=yes to accept that.")
REMEMBER_DROPPED = "The remembered sign-in is off too: it needs a fixed port."
PORT_CHANGED = "Every browser signs in again: the dashboard's address changed."
PORT_CHANGED_SERVICE = ("The always-on dashboard keeps its old port until it starts again: run `%s dashboard stop`, "
                        "then `%s dashboard`.")


def accounts_words(others: Optional[int]) -> str:
    """The other accounts as a phrase: a count, or that they could not be counted."""
    if others is None:
        return "accounts the kit could not count"
    return "1 other account" if others == 1 else "%d other accounts" % others


@dataclass
class Settled:
    """The final set of choices, the lines to say, and the refusal when nothing is to be written."""

    choices: Dict[str, object]
    said: List[str] = field(default_factory=list)
    refused: Optional[str] = None


def parse_pairs(pairs: List[str]) -> Tuple[Dict[str, str], Optional[str]]:
    """`name=value` words as a map, or the refusal."""
    found: Dict[str, str] = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or name not in CHOICES:
            return {}, CHOICE_UNKNOWN
        if name in found:
            return {}, CHOICE_TWICE % name
        if name == PORT:
            if value not in (PICK, NEW) and not (value.isdigit() and value.isascii() and len(value) <= 5
                                                 and PORT_LOW <= int(value) <= PORT_HIGH):
                return {}, CHOICE_BAD_PORT
        elif value not in (YES, NO):
            return {}, CHOICE_BAD_YES_NO % name
        found[name] = value
    return found, None


def settle(old: Dict[str, object], wanted: Dict[str, str], others: Optional[int], service: bool,
           pick=None) -> Settled:
    """The one check of a final set of choices, for `init` and `local set` alike.

    `old` is the set in force, `wanted` the parsed words, `others` the count of other accounts (None when it could
    not be made), `service` whether a login service is installed for this folder, `pick` a function that draws a
    free port or returns None.
    """
    final = dict(old)
    said: List[str] = []
    for name, value in wanted.items():
        if name == PORT:
            if value == NEW:
                final.pop(PORT, None)
            elif value == PICK:
                port = pick() if pick is not None else None
                if port is None:
                    return Settled(dict(old), refused=CHOICE_NO_PICK)
                final[PORT] = port
            else:
                final[PORT] = int(value)
        elif value == YES:
            final[name] = True
        else:
            final.pop(name, None)
    cleared = PORT in old and PORT not in final
    if cleared and service:
        return Settled(dict(old), refused=PORT_HELD_BY_SERVICE % brand.HANDLE)
    if REMEMBER in final and PORT not in final:
        if cleared and wanted.get(REMEMBER) != YES:
            del final[REMEMBER]
            said.append(REMEMBER_DROPPED)
        else:
            return Settled(dict(old), refused=REMEMBER_NEEDS_PORT)
    weaker = PORT in final or REMEMBER in final
    if weaker and others != 0 and SHARED_OK not in final:
        return Settled(dict(old), refused=SHARED_REFUSED % accounts_words(others))
    if old.get(PORT) != final.get(PORT):
        said.append(PORT_CHANGED)
        if service and PORT in final:
            said.append(PORT_CHANGED_SERVICE % (brand.HANDLE, brand.HANDLE))
    ordered = {name: final[name] for name in CHOICES if name in final}
    return Settled(ordered, said)
