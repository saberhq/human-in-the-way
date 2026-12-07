"""What the kit reads and writes on this machine, and the checks that say whether it can work here."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from . import __released__, __version__, accounts, brand, config, manifest, paths, release, service, sessions, store
from .brief import shown_path

CLAUDE_SECONDS = 2.0
MAX_LINES = 20000
MAX_BYTES = 5 * 1024 * 1024
TOP_IDS = ("A999999", "T999999")
EVENTS = 7

# Every path the kit reads or writes, with what it is for. The security page lists the same.
PATHS: Tuple[Tuple[str, str], ...] = (
    (".ledger/", "the project's records folder; `init` makes it, mode 0700"),
    (".ledger/.gitignore", "keeps every record out of git but the three files that travel"),
    (".ledger/config.json", "travels with the repository: which pieces are on, the folders, what needs the person's "
                            "go, the word in the dashboard's header and its colour, the task types and the kept "
                            "blocks of task ids"),
    (".ledger/manifest.json", "travels with the repository: every file or block the kit added"),
    (".ledger/config.local.json", "this machine only, mode 0600: the kit turned on for this folder, the key that "
                                  "marks what the dashboard writes for the person, and this machine's choices (a "
                                  "fixed port, a remembered sign-in, reading Claude Code's files, shared_ok); the key "
                                  "is never printed or sent; `init` and `local set` write it"),
    (".ledger/prefs.local.json", "this machine only, mode 0600, marked with the turn-on's key: what the dashboard "
                                 "remembers between launches (the theme, the folds, the filters and the words left in "
                                 "them, the files pinned or last read and the heading last read in a file, the session "
                                 "picked); no question's or answer's text, no words typed into an answer or a name "
                                 "box"),
    (".ledger/signin.local.json", "this machine only, mode 0600, marked with the turn-on's key and bound to the "
                                  "port: while the sign-in is remembered, each signed-in browser's cookie and token "
                                  "as SHA-256 hashes and when each ends, 30 days after its sign-in; never a secret"),
    (".ledger/asks.jsonl", "the questions, their answers, closes and put-offs, appended only"),
    (".ledger/status.jsonl", "each session's state; between two tidies it only grows, and a tidy moves whole lines "
                             "of sessions long ended to its archive"),
    (".ledger/claims.jsonl", "who took a task and who handed it back, appended only"),
    (".ledger/sessions.jsonl", "each session's sighting, nickname, archive mark and, while `reads.claude_code` is on, "
                               "the path of its Claude Code record and of each helper's (a `file` line, marked), "
                               "appended only"),
    (".ledger/helpers.jsonl", "each helper's start and stop, with no text; between two tidies it only grows, and a "
                              "tidy moves whole lines of sessions long ended to its archive"),
    (".ledger/status.archive.jsonl", "the status lines a tidy moved, byte for byte; only added to, never read"),
    (".ledger/helpers.archive.jsonl", "the helper lines a tidy moved, byte for byte; only added to, never read"),
    (".ledger/status.jsonl.new", "present only while a tidy writes the live status file anew"),
    (".ledger/helpers.jsonl.new", "present only while a tidy writes the live helpers file anew"),
    (".ledger/.config.json.new", "present only while `remove`, `task reserve`, `settings set` or the dashboard's "
                                 "settings page replaces config.json in one step"),
    (".ledger/.config.local.json.new", "present only while `init`, `local set`, `settings set` or `remove "
                                       "dashboard` replaces config.local.json in one step"),
    (".ledger/.manifest.json.new", "present only while `remove` replaces manifest.json in one step"),
    (".ledger/.prefs.local.json.new", "present only while the dashboard replaces prefs.local.json in one step"),
    (".ledger/.signin.local.json.new", "present only while the dashboard replaces signin.local.json in one step"),
    (".ledger/lock", "the one file every writer of the record files locks"),
    (".ledger/hook.log", "the hooks' and the tool's fixed log words, 256 KB at most"),
    (".ledger/hook.log.1", "the hook log's one older copy"),
    (".ledger/dashboard.log", "the dashboard's fixed log words, 256 KB at most"),
    (".ledger/dashboard.log.1", "the dashboard log's one older copy"),
    (".ledger/run/", "while the dashboard runs: its port, launch and ready files; the requests left for it (stop, "
                     "open, signout, restart); the choices of its last start; under the service its count of starts, "
                     "the mark of an asked-for restart and the code of its last refusal; the pause mark; the busy "
                     "marks; `init` stops a running dashboard and empties it when it turns the kit on"),
    (".ledger/run/busy-<session id>", "empty: that session's last block found the records busy; its next prompt "
                                      "removes it"),
    ("<tasks folder>/T<n>.md", "task files: read by the tool, the hooks and the dashboard; `task new` writes one"),
    ("<handoffs folder>/*.md", "hand-offs: read; `handoff new` writes one"),
    ("<ideas folder>/*.md", "ideas: read"),
    ("<reading folder>/*.md", "reading notes: read"),
    ("<each docs folder>/**", "Markdown files and pictures the dashboard's Docs view shows: read only"),
    ("CLAUDE.md, AGENTS.md", "the rules file: setup writes a marked block into it, `remove` takes it out; a "
                             "`CLAUDE.md` setup made only for the import, `remove` deletes once it holds nothing but "
                             "white space"),
    (".gitignore", "setup may write a marked block into it, `remove` takes it out"),
    (".<name>.new beside the rules file or .gitignore", "present only while a marked block is written into that "
                                                        "file, which then replaces it in one step"),
    (".git/hooks/pre-commit", "the guard of the two-repository piece, placed by the person at setup; `remove` deletes it only "
                              "while it is byte for byte the kit's template, filled with this project's folder"),
    ("every path in .ledger/manifest.json", "read to check it; `remove` deletes a file only while it is byte for byte "
                                            "one of the kit's templates, or a file setup made for a block once it "
                                            "holds nothing but white space, and never a task, hand-off, idea or "
                                            "note"),
    ("<plugin folder>/hooks/hooks.json", "the hook table, read by `doctor`"),
    ("<plugin folder>/pieces/*.json", "what each piece adds and what its removal cannot undo, read"),
    ("<plugin folder>/templates/**", "the text setup writes into a project, read"),
    ("~/.claude/projects/<folder>/<session id>.jsonl",
     "Claude Code's own record of a session; read by the dashboard's server only while `reads.claude_code` is on, "
     "from the path the hook recorded, under the folder named `projects` that the hook's input names (Claude Code's "
     "is `~/.claude/projects`); never written, and nothing read is stored or handed to a session"),
    ("~/.claude/projects/<folder>/<session id>/subagents/…/agent-<id>.jsonl",
     "Claude Code's own record of a helper; read the same way, from the path the hook recorded at the helper's stop"),
    ("~/.claude.json", "Claude Code's settings; with CLAUDE_CONFIG_DIR set, the .claude.json inside the folder it "
                       "names, whatever folder that is, ~/.claude included; while `reads.claude_code` is on, and "
                       "only when the sessions' records sit in the `projects` folder that goes with it, the server "
                       "reads two keys of it, `cachedUsageUtilization` (the plan's usage as Claude Code last stored "
                       "it) and `oauthAccount.accountUuid` (the usage is shown only while it names that account), "
                       "and nothing else leaves the read"),
    ("<plugin folder>/.orphaned_at", "Claude Code's mark of an uninstalled or updated-away version: the service's "
                                     "line and its server look for it, and stop"),
    ("~/Library/LaunchAgents/%s<12 hex>.plist" % service.LABEL_PREFIX,
     "macOS, the always-on dashboard only: the login service's file, mode 0600; `dashboard service install` writes "
     "it, `dashboard service remove` and `remove dashboard` delete it while it is the kit's"),
    ("~/Library/Application Support/%s/services/<label>" % brand.HANDLE,
     "macOS, the always-on dashboard only: one line, the kit's folder the service runs; folder 0700, file 0600; "
     "the hook moves it forward to a newer installed kit; removed with the service, and the folder once empty"),
    ("/Library/Preferences/com.apple.loginwindow.plist", "macOS: read for whether the Guest account is on, when the "
                                                         "kit counts the other accounts"),
    ("/etc/passwd", "Linux: read to count the other accounts"),
)

# The kit's own names in `.ledger/`, printed as they are; any other name only when it fits the shown-path pattern.
OWN_NAMES = frozenset(path[len(".ledger/"):].rstrip("/") for path, _ in PATHS if path.startswith(".ledger/")) - {""}

READS_AND_WRITES = "What the kit reads and writes on this machine:"
CHECKS = "Checks:"

# Each check's line, after its kind (ok, note, skipped, problem).
PYTHON_OLD = 'python %s: the kit needs 3.9 or later'
PYTHON_OK = 'python %s (3.9 or later needed)'
CLAUDE_ABSENT = 'claude code: the program claude is in no absolute folder of the path'
CLAUDE_SLOW = 'claude code: no answer to --version within two seconds'
CLAUDE_BROKEN = 'claude code: the program could not be started'
CLAUDE_SILENT = 'claude code: --version gave no version'
CLAUDE_OK = 'claude code: --version says %s'
STORE_ON = 'store: on; git tracks no record file in .ledger/, or git is not in use here'
STORE_OFF = 'store: off (%s); `%s init` turns the kit on in this folder'
STORE_PAUSED = 'store: paused (%s). %s'
TRACKED = 'git tracks %s'
TRACKED_HIDDEN = 'git tracks record entries whose names the kit does not print: %d'
TURN_ON_ELSEWHERE = ('turn-on: .ledger/config.local.json was made for another folder, so the kit is off here and no '
                     'answer given on the dashboard reaches a session; run `%s init` here')
TURN_ON_DAMAGED = ('turn-on: .ledger/config.local.json is damaged, so the kit is off here and no answer given on the '
                   'dashboard reaches a session; run `%s init` here')
TURN_ON_OK = 'turn-on: made here, for this folder; it holds a key'
TURN_ON_NO_KEY = ('turn-on: made here, for this folder, with no key: nothing reads as written by the dashboard here '
                  'and no answer given on it reaches a session; `%s init` gives it one')
TURN_ON_NONE = 'turn-on: no .ledger/config.local.json on this machine'
MODES_NONE = 'modes: no .ledger/ here'
MODES_REFUSED = 'modes: .ledger/ is refused (%s)'
MODES_WRONG = 'modes: %s; `%s init` sets them'
MODES_OK = "modes: .ledger/ and its %d entries are the user's own, folder 0700, files 0600"
MODES_HIDDEN = "modes: entries of .ledger/ whose names the kit does not print, each a link, not yours or open to " \
               "others: %d; `%s init` sets the modes"
HOOKS_MISSING = "hooks: hooks/hooks.json in the plugin's folder is missing or unreadable"
HOOKS_COUNT = 'hooks: hooks/hooks.json present, %d events (%d expected)'
CONFIG_NONE = 'config.json: no .ledger/config.json here'
CONFIG_IGNORED = 'config.json: %s ignored (%s)'
CONFIG_OK = 'config.json: every path and value passed its check'
CONFIG_UNKNOWN = 'config.json: %s is not a key of the settings; the kit does not read it'
CONFIG_UNKNOWN_HIDDEN = 'config.json: keys the settings do not have, whose names the kit does not print: %d'
MANIFEST_UNREADABLE = 'manifest.json: cannot be read (%s)'
MANIFEST_NONE = 'manifest.json: no .ledger/manifest.json here'
MANIFEST_IGNORED = 'manifest.json: entry %d ignored (%s)'
MANIFEST_OK = 'manifest.json: %d entries, every path inside the project'
TOP_ID = 'ids: .ledger/%s line %d holds the last id there is; no id is left after it until that line is removed'
TOO_BIG = 'size: .ledger/%s holds %d lines, %.1f MB; a busy project may then lose a status line to a busy lock'
TIDY_LARGE = ('size: .ledger/status.jsonl is %.1f MB, past the %d MB a session\'s start tidies; `%s doctor --tidy` '
              'moves the lines of sessions long ended to its archive')
NOT_PLAIN = 'names: .ledger/%s is not a plain file, and every write the kit makes there stops at it; remove it'
SECOND_NAME = ('names: .ledger/%s is a plain file with a second name, and every write the kit makes there stops at '
               'it; remove it')
NOT_YOURS = 'names: .ledger/%s is not yours, and every write the kit makes there stops at it; remove it'
KIT_OK = 'kit: %s, released %s' % (__version__, __released__)
KIT_NOTE = 'kit: %s'
TOOL_OWN = 'tool: the first %s on the path is this plugin\'s own' % brand.HANDLE
TOOL_NONE = 'tool: no program named %s on the path; a session finds the plugin\'s own once the plugin is on' \
    % brand.HANDLE
TOOL_OTHER = ('tool: the first %s on the path is not this plugin\'s own, and setup\'s allowed lines run whatever '
              'program has that name without asking; keep no project folder on the path ahead of the plugin'
              % brand.HANDLE)
# A reader's word for a file or line that a newer kit wrote, and the sentence for it.
NEWER = "newer"
NEWER_FILE = ('%%s: written by a newer version of the kit, and this one writes nothing over it; to update the '
              'plugin, %s' % release.BY_HAND)
RECORDS_NEWER = 'records: .ledger/%s holds %d lines a newer version of the kit wrote, which this one skips'
CHOICES_LINE = 'choices: %s'
CHOICES_NONE = 'choices: none (a new port at each launch, no remembered sign-in, no file of Claude Code\'s read)'
ACCOUNTS_LINE = '%s'
PORT_IGNORED = ('config.json: dashboard.port is ignored: the port is a choice of this machine, `%s local set '
                'dashboard.port=<n>`' % brand.HANDLE)
SHARED_NOTE = ('choices: a fixed port or a remembered sign-in is set while this machine has %s and shared_ok is not '
               'on, so the dashboard starts on demand (a new port, no remembered sign-in) and the always-on one does '
               'not serve; `' + brand.HANDLE + ' local set shared_ok=yes` accepts the risk')
ORPHAN_LINE = 'service: %s belongs to a project folder that is gone; remove it by hand: %s; then %s'
TURN_ON_NEWER = ('turn-on: .ledger/config.local.json was written by a newer version of the kit, so this one stays off '
                 'here; to update the plugin, %s' % release.BY_HAND)


def _line(kind: str, text: str, limit: int = 300) -> str:
    return "%s · %s" % (kind, store.clean(text, limit))


def _ledger_name(name: str) -> Optional[str]:
    """A name in `.ledger/`, with or without that prefix, as it may be printed; None when it may not."""
    inner = name[len(paths.LEDGER) + 1:] if name.startswith(paths.LEDGER + "/") else name
    return name if inner in OWN_NAMES or shown_path(inner) else None


def _kit(root: Path) -> str:
    """The installed kit's version and date, or the release's states that hold here, as one line."""
    said = release.standing(config.load(root).kit_version).sentences()
    return _line("note", KIT_NOTE % " ".join(said), 1000) if said else _line("ok", KIT_OK)


def first_on_path(name: str) -> Optional[str]:
    """The program a shell would run for the bare name: the first executable plain file in PATH's folders, a
    relative or empty entry read from the current folder as the shell reads it. Nothing is run."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(folder or ".", name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return os.path.abspath(candidate)
    return None


def _tool() -> str:
    """Whether the bare name the allowed lines match runs this plugin's own tool."""
    found = first_on_path(brand.HANDLE)
    if found is None:
        return _line("skipped", TOOL_NONE)
    own = paths.plugin_root() / "bin" / brand.HANDLE
    same = os.path.realpath(found) == os.path.realpath(str(own))
    return _line("ok", TOOL_OWN) if same else _line("note", TOOL_OTHER)


def _python() -> str:
    found = "%d.%d.%d" % tuple(sys.version_info[:3])
    if sys.version_info[:2] < (3, 9):
        return _line("problem", PYTHON_OLD % found)
    return _line("ok", PYTHON_OK % found)


def find_program(name: str) -> Optional[str]:
    """The first executable plain file of this name in the absolute folders of PATH; a relative entry is skipped."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not os.path.isabs(folder):
            continue
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _claude() -> str:
    program = find_program("claude")
    if program is None:
        return _line("skipped", CLAUDE_ABSENT)
    try:
        done = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=CLAUDE_SECONDS)
    except subprocess.TimeoutExpired:
        return _line("skipped", CLAUDE_SLOW)
    except OSError:
        return _line("skipped", CLAUDE_BROKEN)
    said = done.stdout.decode("utf-8", "replace").strip().splitlines()
    if done.returncode != 0 or not said:
        return _line("skipped", CLAUDE_SILENT)
    return _line("ok", CLAUDE_OK % store.clean(said[0], 60))


def _store(root: Path) -> List[str]:
    gate = store.gate(root, check_git=True)
    if gate.state == store.ON:
        return [_line("ok", STORE_ON)]
    if gate.state == store.OFF:
        return [_line("note", STORE_OFF % (gate.reason, brand.HANDLE))]
    out = [_line("problem", STORE_PAUSED % (gate.reason, gate.sentence or ""))]
    shown = [_ledger_name(name) for name in gate.tracked]
    out += [_line("problem", TRACKED % name) for name in shown if name]
    hidden = shown.count(None)
    if hidden:
        out.append(_line("problem", TRACKED_HIDDEN % hidden))
    return out


def _turn_on(root: Path) -> str:
    local = config.load_local(root)
    if any(why == NEWER for why, _ in local.problems):
        return _line("problem", TURN_ON_NEWER, 1000)
    why = config.lost(local)
    if why is None:
        return _line("ok", TURN_ON_OK) if local.enabled else _line("note", TURN_ON_NONE)
    form = {config.LOST_ELSEWHERE: TURN_ON_ELSEWHERE, config.LOST_DAMAGED: TURN_ON_DAMAGED,
            config.LOST_NO_KEY: TURN_ON_NO_KEY}[why]
    return _line("problem", form % brand.HANDLE)


def _wrong_mode(info: os.stat_result) -> Tuple[Optional[str], bool]:
    """What is wrong with one entry of `.ledger/`, as a form taking its name (None when nothing is), and whether it
    is only a mode that `init` sets."""
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISLNK(info.st_mode):
        return "%s is a link", False
    if info.st_uid != os.getuid():
        return "%s is not yours", False
    if stat.S_ISREG(info.st_mode) and mode != paths.FILE_MODE:
        return "%%s is %o" % mode, True
    if stat.S_ISDIR(info.st_mode) and mode & store.SHARED_WRITE:
        return "%%s/ is %o" % mode, True
    return None, False


def _modes(root: Path) -> List[str]:
    """One line per entry of `.ledger/` whose mode is wrong. Before the turn-on a mode is a note, since `init` sets
    the modes; a link or an entry that is not the user's is a problem either way."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused as why:
        if why.reason == paths.MISSING:
            return [_line("skipped", MODES_NONE)]
        return [_line("problem", MODES_REFUSED % why.reason)]
    mode_kind = "problem" if config.load_local(root).enabled else "note"
    wrong: List[Tuple[str, str]] = []
    hidden: List[str] = []
    counted = 1
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) != paths.DIR_MODE:
            wrong.append((mode_kind, ".ledger/ is %o" % stat.S_IMODE(os.fstat(fd).st_mode)))
        with os.scandir(fd) as entries:
            for entry in entries:
                counted += 1
                form, only_mode = _wrong_mode(entry.stat(follow_symlinks=False))
                kind = mode_kind if only_mode else "problem"
                name = _ledger_name(entry.name)
                if form and name:
                    wrong.append((kind, form % name))
                elif form:
                    hidden.append(kind)
    except OSError:
        wrong.append(("problem", "the folder could not be listed"))
    finally:
        os.close(fd)
    out = [_line(kind, MODES_WRONG % (w, brand.HANDLE)) for kind, w in wrong]
    if hidden:
        kind = "problem" if "problem" in hidden else mode_kind
        out.append(_line(kind, MODES_HIDDEN % (len(hidden), brand.HANDLE)))
    return out or [_line("ok", MODES_OK % (counted - 1))]


def _hooks() -> str:
    table = paths.plugin_root() / "hooks" / "hooks.json"
    try:
        events = json.loads(table.read_text(encoding="utf-8")).get("hooks")
    except (OSError, ValueError, AttributeError):
        return _line("problem", HOOKS_MISSING)
    count = len(events) if isinstance(events, dict) else 0
    kind = "ok" if count == EVENTS else "problem"
    return _line(kind, HOOKS_COUNT % (count, EVENTS))


def _travelling(root: Path) -> List[str]:
    out = []
    cfg = config.load(root)
    if not cfg.found and not cfg.problems:
        out.append(_line("skipped", CONFIG_NONE))
    elif cfg.problems:
        unknown = [where for why, where in cfg.problems if why == config.UNKNOWN_KEY and where != config.IGNORED_PORT]
        if (config.UNKNOWN_KEY, config.IGNORED_PORT) in cfg.problems:
            out.append(_line("note", PORT_IGNORED))
        if any(why == NEWER for why, _ in cfg.problems):
            out.append(_line("note", NEWER_FILE % paths.CONFIG, 1000))
        out += [_line("problem", CONFIG_IGNORED % (where, why)) for why, where in cfg.problems
                if why not in (config.UNKNOWN_KEY, NEWER)]
        shown = [shown_path(where) for where in unknown]
        out += [_line("problem", CONFIG_UNKNOWN % where) for where in shown if where]
        if None in shown:
            out.append(_line("problem", CONFIG_UNKNOWN_HIDDEN % shown.count(None)))
    else:
        out.append(_line("ok", CONFIG_OK))
    found = manifest.read(root)
    newer = found.problem == NEWER or any(why == NEWER for _, why in found.ignored)
    if newer:
        out.append(_line("note", NEWER_FILE % paths.MANIFEST, 1000))
    others = [(index, why) for index, why in found.ignored if why != NEWER]
    if found.problem is not None:
        if found.problem not in (manifest.NO_LEDGER, NEWER):
            out.append(_line("problem", MANIFEST_UNREADABLE % found.problem))
    elif not found.found:
        out.append(_line("skipped", MANIFEST_NONE))
    elif others:
        out += [_line("problem", MANIFEST_IGNORED % (index, why)) for index, why in others]
    elif not newer:
        out.append(_line("ok", MANIFEST_OK % len(found.entries)))
    return out


def _newer_lines(root: Path) -> List[str]:
    """A note for each record file holding lines a newer kit wrote."""
    try:
        with store.Ledger(root) as ledger:
            counts = [(name, ledger.read(name).newer) for name in paths.RECORDS]
    except (paths.Refused, OSError):
        return []
    return [_line("note", RECORDS_NEWER % (name, count)) for name, count in counts if count]


def _holds_top(record: object) -> bool:
    if not isinstance(record, dict):
        return False
    return any(record.get(key) in TOP_IDS for key in ("id", "ask", "task"))


def _records(root: Path) -> List[str]:
    """A line holding the top id of its range, and a record file too large for a busy lock."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return []
    out = []
    try:
        for name in paths.RECORDS:
            try:
                data = paths.read_in(fd, name, MAX_BYTES * 4)
            except paths.Refused:
                continue
            if data is None:
                continue
            lines = data.split(b"\n")
            count = len(lines) - (1 if lines and lines[-1] == b"" else 0)
            for number, raw in enumerate(lines, 1):
                if b"999999" not in raw:
                    continue
                try:
                    record = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError, RecursionError):
                    continue
                if _holds_top(record):
                    out.append(_line("problem", TOP_ID % (name, number)))
            if count > MAX_LINES or len(data) > MAX_BYTES:
                out.append(_line("note", TOO_BIG % (name, count, len(data) / 1048576.0)))
    finally:
        os.close(fd)
    return out


def _tidy_start_max() -> int:
    """The size of the live status file above which a session's start does not try the tidy, in bytes."""
    return sessions.TIDY_START_MAX


def _tidy(root: Path) -> List[str]:
    """A status file too large for a session's start to tidy, and an entry that is not a plain file at a name a
    tidy or a one-step write uses."""
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return []
    out = []
    try:
        names = list(paths.ARCHIVES.values()) + [live + paths.NEW for live in paths.ARCHIVES]
        names += [".%s%s" % (name, paths.NEW) for name in (paths.CONFIG, paths.LOCAL, paths.MANIFEST)]
        names += [paths.PREFS, paths.PREFS_NEW]
        for name in names:
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                out.append(_line("problem", NOT_PLAIN % name))
            elif info.st_nlink != 1:
                out.append(_line("problem", SECOND_NAME % name))
            elif info.st_uid != os.getuid():
                out.append(_line("problem", NOT_YOURS % name))
        try:
            info = os.stat(sessions.STATUS, dir_fd=fd, follow_symlinks=False)
        except OSError:
            info = None
        limit = _tidy_start_max()
        if info is not None and stat.S_ISREG(info.st_mode) and info.st_size > limit:
            out.append(_line("note", TIDY_LARGE % (info.st_size / 1048576.0, limit >> 20, brand.HANDLE)))
    finally:
        os.close(fd)
    return out


def _choices(root: Path) -> List[str]:
    """This machine's choices, the other accounts counted, the service's state and the orphaned services."""
    local = config.load_local(root)
    shown = ", ".join("%s=%s" % (name, "yes" if value is True else value) for name, value in local.choices.items())
    out = [_line("ok", CHOICES_LINE % shown) if shown else _line("ok", CHOICES_NONE)]
    if local.choices or config.load(root).on("dashboard"):
        found = accounts.count()
        out.append(_line("note" if found.others != 0 else "ok", ACCOUNTS_LINE % accounts.sentence(found)))
        weaker = config.PORT in local.choices or config.REMEMBER in local.choices
        if weaker and found.others != 0 and config.SHARED_OK not in local.choices:
            out.append(_line("note", SHARED_NOTE % config.accounts_words(found.others), 600))
    state = service.status(root)
    kind = "problem" if any(line in (service.STATUS_DISABLED, service.STATUS_NO_KIT) for line in state) else "ok"
    out += [_line(kind if line != service.STATUS_ABSENT else "ok", line, 1000) for line in state]
    for name, plist, pointer in service.orphans():
        first, second = service.by_hand(name, plist, pointer)
        out.append(_line("problem", ORPHAN_LINE % (plist, first, second), 2000))
    return out


def report(root: Path) -> Tuple[List[str], bool]:
    """Doctor's whole output, and whether it found a problem."""
    out = [READS_AND_WRITES]
    out += ["  %s — %s" % (path, why) for path, why in PATHS]
    checks = [_python(), _claude()]
    checks += _store(root)
    checks.append(_turn_on(root))
    checks += _modes(root)
    checks += [_hooks(), _tool(), _kit(root)]
    checks += _travelling(root)
    checks += _choices(root)
    checks += _records(root)
    checks += _newer_lines(root)
    checks += _tidy(root)
    out.append(CHECKS)
    out += ["  " + line for line in checks]
    return out, any(line.startswith("problem") for line in checks)
