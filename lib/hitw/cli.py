"""The command-line tool: what sessions call for questions, tasks and checks, and what a person runs to turn the kit
on, inspect it and remove a piece. It returns 0 when done, 1 when refused or failed, 2 for an unreadable command line.
"""
from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path
from typing import List, Optional, TextIO

from . import (__released__, __version__, accounts, asks, brand, claims, config, desk, doctor, files, fold, handoffs,
               ideas, manifest, paths, refs, release, service, sessions, settings, statusblock, store, tasks)
from .brief import shown_path
from .dashboard import signin

SESSION_VAR = "CLAUDE_CODE_SESSION_ID"
MAX_STDIN = 1048576
# How many levels of folders under `.ledger/run/` the turn-on empties.
RUN_DEPTH = 16
H = brand.HANDLE

# Every sentence the tool prints, fixed.
OFF = "The kit is not on in this folder. Run `%s init` in the project's folder to turn it on." % H
OFF_REFUSED = "The kit will not use .ledger/ here: it is a link, or not a folder of yours."
OFF_ELSEWHERE = ("The kit is off here: .ledger/config.local.json was made for another folder, so no answer given on "
                 "the dashboard reaches a session. Run `%s init` here to turn it on in this one." % H)
OFF_DAMAGED = ("The kit is off here: .ledger/config.local.json is damaged, so no answer given on the dashboard reaches "
               "a session. Run `%s init` here to turn it on again." % H)
BUSY = "The records are busy; nothing was written. Try again in a moment."
FAILED = "%s: the command failed. `%s doctor` checks this project and this machine." % (H, H)
UNREADABLE_LINE = "%s: the command line could not be read; the usage is above." % H
BAD_SID = "The session id in %s is not one the kit can store; nothing was done." % SESSION_VAR
VERSION = "%s %s, released %s" % (H, __version__, __released__)

INIT_REFUSED = "Nothing was done: .ledger here is a link, or not a folder of yours, and the kit leaves it alone."
INIT_ON = "The kit is on in this folder, on this machine."
INIT_AGAIN = "The kit was already on in this folder; nothing changed."
INIT_KEPT_CONFIG = "An existing .ledger/config.json was kept as it is; the pieces it turns on: %s."
INIT_KEPT_NONE = "An existing .ledger/config.json was kept as it is; it turns on no piece."
INIT_RECORDS = ("Nothing was turned on: the kit is not on in this folder, yet .ledger/ already holds records (%%s). "
                "If you moved or copied your own project here, paste the line below into a terminal of your own, "
                "outside Claude Code. If the project came from someone else, delete those files, then run `%s init`."
                % H)
# The line INIT_RECORDS points at: the project's folder, then the tool by its own absolute path.
KEEP_LINE = "    cd %s && %s init --keep-records"
NOT_PRINTED = '"(a path the kit does not print)"'
INIT_KEEP_SESSION = ("Nothing was turned on: --keep-records is for the person to run in a terminal of their own, "
                     "outside Claude Code; tell them so, and do not run it another way.")
INIT_BAD_PIECE = "Nothing was done: --pieces takes names from this list: %s." % ", ".join(config.PIECES)
INIT_NO_BRIEF = "A new session will be handed the brief when it starts."
# Said by `init` when its turn-on replaces one that did not hold here, or keeps the records.
INIT_EARLIER = ("Answers given on the dashboard before this turn-on are from now on shown as not written by the "
                "dashboard on this machine, and a question answered only by them counts as open again.")
INIT_DROPPED = "The choices of the earlier turn-on were dropped: %s."
INIT_SERVICE_OFF = ("The always-on dashboard stays off until its port is set again (`%s local set dashboard.port=<n>`) "
                    "or the service is removed (`%s dashboard service remove`)." % (H, H))
INIT_SERVICE_LEFT = ("An always-on dashboard is installed for this folder and was left as it is: `%s dashboard stop`, "
                     "then `%s dashboard`, restarts it; `%s dashboard service remove` removes it." % (H, H, H))
INIT_STOP_FAILED = ("Nothing was turned on: the running dashboard did not stop within %d seconds; run `%s dashboard "
                    "stop`, then `%s init` again.")
INIT_CHOICES = "This machine's choices were written; the turn-on and its key are as they were."
# How long `init` waits for a running dashboard to stop before it empties `.ledger/run/`.
INIT_STOP_SECONDS = 5

UNKNOWN_ASK = "Nothing was written: no question has that id."
ASK_SENTENCES = {
    statusblock.QUESTION_NEEDS_A_MARK: "Nothing was opened: a decision or review needs a question with a question mark.",
    statusblock.QUESTION_NEEDS_A_REC: "Nothing was opened: a decision or review needs --rec, what you would do.",
    statusblock.BAD_TASK: "Nothing was opened: --task must be a task id, T<n>.",
    statusblock.UNKNOWN_ASK_TYPE: "Nothing was opened: --type is decision, review or fyi.",
    asks.BAD_SESSION: "Nothing was written: this session's id cannot be given a short id in these records.",
    asks.NO_IDS_LEFT: "Nothing was opened: no question id is left. `%s doctor` names the line holding the last one." % H,
    asks.EMPTY_ANSWER: "Nothing was written: an answer needs words. `%s ask close` closes a question unanswered." % H,
    asks.UNKNOWN_ASK: UNKNOWN_ASK,
    asks.CLOSED: "Nothing was written: that question is closed.",
    asks.NO_KEY: ("Nothing was written: this folder's turn-on holds no key, so a relayed answer cannot count. The "
                  "person runs `%s init` here to turn the kit on again." % H),
}
OPENED = "Opened %s."
DUPLICATE = "%s is open already with the same words; nothing new was opened."
ANSWERED = "Recorded the person's answer to %s, as relayed by this session."
CLOSED = "Closed %s."
NOT_YOURS = "%s is %s's to close, not yours."
NOT_YOURS_OWNER = "%s is %s's to close, or its task owner %s's; not yours."
ANSWER_NOT_YOURS = ("Nothing was written: an answer to %s is relayed only by %s, the session that asked it; the "
                    "person gives theirs on the dashboard, or says it in that session's chat.")
ANSWER_NOT_YOURS_TERMINAL = ("Nothing was written: %s was asked with no session, so the person answers it on the "
                             "dashboard.")
ANSWER_NO_SESSION = ("Nothing was written: the person gives their answer on the dashboard, or says it in the chat of "
                     "the session that asked, which records it.")

BAD_TASK_ID = "Nothing was done: a task id is T<n>."
NO_TITLE = "Nothing was written: the title is empty."
WROTE = "Wrote %s."
WROTE_TASK = "Wrote %s: %s."
NOT_WRITTEN = "Nothing was written: %s."
NO_TASKS = "No task files in %s/."
NO_TASKS_OF_TYPE = "No task in %s/ has that type."
NO_TYPE = "—"
WROTE_RANGE = "Kept %s for %s in .ledger/config.json."
RANGE_NO_CONFIG = ("Nothing was written: .ledger/config.json is missing or cannot be read; `%s init` writes a new "
                   "one, and `%s doctor` says what is wrong with this one." % (H, H))
RANGE_NOT_A_LIST = "Nothing was written: `ranges` in .ledger/config.json is not a list; mend it by hand first."
RANGE_ROW = "%s · for %s · %d of %d ids left"
NO_RANGES = "No range of task ids is kept: `ranges` in .ledger/config.json holds none."
CLAIM_NEEDS_SESSION = "Nothing was claimed: a claim is made from a Claude Code session, which names itself."
NO_TASK_FILE = "Nothing was done: %s has no file in the tasks folder."
RETIRED_TASK = "Nothing was claimed: %s is retired."
CLAIMED = "Claimed %s."
CO_CLAIM = "%s is also held by %s: a co-claim, recorded and shown."
HELD_ALREADY = "This session holds %s already."
RETIRED_HELD = "%s is retired, and %s still holds a claim on it"
UNOWNED = "nobody holds it since its session ended; type: pick up %s"
BAD_SLUG = "Nothing was written: a slug is lower-case letters, digits and single hyphens."
NO_IDEAS = "No idea files in %s/."
READING_COUNT = "%d reading notes in %s/."

TIDIED = "Moved %d lines of sessions long ended from the live records to their archives."
TIDY_NOTHING = "Nothing to move: the live records hold no line the picture can do without."

NO_DASHBOARD = "The dashboard is not part of this copy of the kit yet."
STOP_ASKED = "Asked the dashboard to stop; it exits within a second."
STOP_SERVICE = ("Asked the always-on dashboard to stop; it stays stopped until the next login or the next `%s "
                "dashboard`." % H)
NOT_RUNNING = "The dashboard is not running in this project."
NOT_RUNNING_START = "The dashboard is not running in this project; `%s dashboard` starts it." % H
NO_ANSWER = ("The dashboard did not answer within %d seconds; it may be of an older kit: run `%s dashboard stop`, "
             "then `%s dashboard`.")
LINK_OPENED = "Your browser was asked to open a new sign-in link; it works once, within a minute."
LINK_FILE = "To sign in, open this file in your browser within a minute: %s"
SIGNED_OUT = "Every browser is signed out of the dashboard; `%s dashboard open` signs one in again." % H
KICK_DISABLED = ("The always-on dashboard is turned off in the system's Login Items (System Settings, General, Login "
                 "Items), so it did not start; turn it on there, or run `%s dashboard service remove`." % H)
KICK_FAILED = "The always-on dashboard could not be started; `%s dashboard service status` says what it found." % H
NOT_STARTED = "The always-on dashboard did not start within %d seconds; `%s dashboard service status` says more."
DASHBOARD_USAGE = "Nothing was done: `%s dashboard service` takes install, remove or status." % H
# How long the tool waits for the dashboard to answer a request, and for a service to be ready.
ANSWER_SECONDS = 3
READY_SECONDS = 15

LOCAL_OFF = "The kit is not turned on in this folder on this machine, so it holds no choices here. Run `%s init`." % H
LOCAL_HEAD = "This machine's choices for this folder:"
LOCAL_ROWS = {
    config.PORT: ("dashboard.port: %s", "dashboard.port: none (a new port at each launch)"),
    config.REMEMBER: ("dashboard.remember: yes (a browser stays signed in for up to %d days)",
                      "dashboard.remember: no (the sign-in ends when the server restarts)"),
    config.READS: ("reads.claude_code: yes (the dashboard reads Claude Code's files of this project's sessions)",
                   "reads.claude_code: no (no file of Claude Code's is opened)"),
    config.SHARED_OK: ("shared_ok: yes (a fixed port and a remembered sign-in are allowed while other accounts exist)",
                       "shared_ok: no"),
}
LOCAL_SERVICE = "service: %s"
LOCAL_SET = "Written. This machine's choices are now: %s."
LOCAL_SAME = "Nothing changed: those are the choices in force."

FILES_NOTHING = "Files nothing: the reply does not end with a status block."
REFUSED = "Refused, code %s: %s"
FILES_BLOCK = "Files a status block:"
NO_SHORT = "No short id to check against: run it from a session, or pass --as <short id>."
INPUT_TOO_LONG = "Nothing was read: the reply is longer than 1 MB."


class _Unreadable(Exception):
    pass


class _Exit(Exception):
    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


class _Parser(argparse.ArgumentParser):
    """argparse that raises instead of exiting, and prints where the call says."""

    stream: Optional[TextIO] = None

    def error(self, message):
        raise _Unreadable(self.format_usage())

    def exit(self, status=0, message=None):
        raise _Exit(status)

    def _print_message(self, message, file=None):
        if message:
            (_Parser.stream or sys.stdout).write(message)


class Call:
    """One run of the tool: where it runs, who calls it, and where it prints."""

    def __init__(self, cwd: Path, stdin: TextIO, out: TextIO, err: TextIO):
        self.cwd = cwd
        self.stdin = stdin
        self.out = out
        self.err = err
        raw = os.environ.get(SESSION_VAR) or None
        self.sid_given = raw is not None
        self.sid = raw if raw is not None and store.valid_sid(raw) else None
        self.root: Optional[Path] = None

    def say(self, *lines: str) -> int:
        for line in lines:
            self.out.write(line + "\n")
        return 0

    def refuse(self, line: str, code: int = 1) -> int:
        self.err.write(line + "\n")
        return code


# ---------------------------------------------------------------- the command line

def parser() -> _Parser:
    top = _Parser(prog=H, description="Questions, tasks and checks for the sessions of one project.")
    top.add_argument("--version", action="store_true",
                     help="print the version, its release date and what it says about updates, and stop")
    sub = top.add_subparsers(dest="command", metavar="<command>")

    p = sub.add_parser("init", help="turn the kit on in this folder, on this machine")
    p.add_argument("--pieces", default="", help="the pieces a new config.json turns on, comma-separated")
    p.add_argument("--keep-records", action="store_true",
                   help="turn on in a folder whose records came with it, when they are your own")
    p.add_argument("choices", nargs="*", metavar="name=value", help="this machine's choices, as `local set` takes them")
    p = sub.add_parser("local", help="show or set this machine's choices for this folder")
    local = p.add_subparsers(dest="action", metavar="<action>")
    local.add_parser("show", help="the choices, the other accounts counted and the service")
    q = local.add_parser("set", help="set choices: dashboard.port=pick|new|<n>, dashboard.remember=yes|no, "
                                      "reads.claude_code=yes|no, shared_ok=yes|no")
    q.add_argument("choices", nargs="+", metavar="name=value")
    p = sub.add_parser("settings", help="show every setting a person may change here, or set some")
    found = p.add_subparsers(dest="action", metavar="<action>")
    q = found.add_parser("set", help="set settings: mark=<word>, accent=<name>, and this machine's choices as "
                                     "`local set` takes them")
    q.add_argument("pairs", nargs="+", metavar="name=value")
    p = sub.add_parser("doctor", help="what the kit reads and writes here, and whether it can work")
    p.add_argument("--tidy", action="store_true",
                   help="instead, move the lines of sessions long ended to the archives, with no time limit")
    p = sub.add_parser("asks", help="the open questions, one line each")
    p.add_argument("--all", action="store_true", help="every question, closed ones included")

    p = sub.add_parser("ask", help="show, open, answer or close one question")
    ask = p.add_subparsers(dest="action", metavar="<action>")
    q = ask.add_parser("show", help="one question with its history")
    q.add_argument("id")
    q = ask.add_parser("open", help="open a question for the person")
    q.add_argument("--type", required=True, choices=statusblock.ASK_TYPES, help="decision, review or fyi")
    q.add_argument("--question", required=True, help="the question; a decision or review ends with ?")
    q.add_argument("--rec", default="", help="what you would do; needed for a decision or review")
    q.add_argument("--task", default=None, help="the task it is about, T<n>")
    q = ask.add_parser("answer", help="record the person's words, as relayed by the session that asked")
    q.add_argument("id")
    q.add_argument("text", nargs="+")
    q = ask.add_parser("close", help="close a question you opened, or one on a task you own")
    q.add_argument("id")
    q.add_argument("why", nargs="*")

    p = sub.add_parser("status", help="the sessions, one line each")
    p.add_argument("--all", action="store_true", help="ended sessions silent for a week too")
    sub.add_parser("desk", help="one screen of what needs the person")

    p = sub.add_parser("task", help="new, list, claim or check tasks, or keep a block of ids for one")
    task = p.add_subparsers(dest="action", metavar="<action>")
    q = task.add_parser("new", help="write a new task file with the next free id")
    q.add_argument("title")
    q.add_argument("--priority", default="p2", choices=tasks.PRIORITIES, help="p1, p2 or p3")
    q.add_argument("--type", default="", help="the task's type, one word from task_types in .ledger/config.json")
    q.add_argument("--parent", default="", help="the task this one is part of, T<n>; its range's next free id is taken")
    q.add_argument("--id", dest="task_id", default=None,
                   help="the id to give it, T<n>: a gap below the next free id that no file or record names, or "
                        "a place in a kept range, inside a task's range only with that task as --parent")
    q = task.add_parser("list", help="every task, one line each, with its type")
    q.add_argument("--type", default=None, help="only the tasks of this type")
    q = task.add_parser("reserve", help="keep a block of task ids for a task's children or for a purpose")
    q.add_argument("ids", metavar="T<a>-T<b>", help="the block, its first and last id, 100 ids at most")
    q.add_argument("--for", dest="holder", required=True,
                   help="the task whose children take these ids, T<n>, or a word that names the block's purpose")
    task.add_parser("ranges", help="the kept blocks of task ids, with how many ids each has left")
    q = task.add_parser("claim", help="this session takes a task")
    q.add_argument("id")
    task.add_parser("check", help="check every task and hand-off file")

    p = sub.add_parser("idea", help="list or check ideas")
    idea = p.add_subparsers(dest="action", metavar="<action>")
    idea.add_parser("list", help="every idea, one line each")
    idea.add_parser("check", help="check every idea and reading note")

    p = sub.add_parser("handoff", help="write a new hand-off")
    handoff = p.add_subparsers(dest="action", metavar="<action>")
    q = handoff.add_parser("new", help="a new hand-off for a task, dated today")
    q.add_argument("id")
    q.add_argument("slug")

    p = sub.add_parser("dashboard", help="serve the local page, or open, sign out, stop it, or manage its service")
    p.add_argument("action", nargs="?", choices=["stop", "open", "signout", "service"],
                   help="stop it; open a new sign-in link; sign every browser out; or its login service")
    p.add_argument("what", nargs="?", choices=["install", "remove", "status"], help="what to do with the service")
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    p.add_argument("--dry-run", action="store_true", help="with service install: print the files, write nothing")
    p.add_argument("--service", action="store_true", help="run as the login service: every refusal exits 0")

    sub.add_parser("manifest", help="every file and block the kit added, by piece")
    p = sub.add_parser("remove", help="take out what a piece added, where that is safe")
    p.add_argument("piece", choices=config.PIECES)
    p.add_argument("--dry-run", action="store_true", help="only say what would be removed")

    p = sub.add_parser("parse-status", help="what the hook would do with a reply on standard input")
    p.add_argument("--as", dest="short", default=None, help="the short id to check the block against")
    return top


def main(argv: List[str], cwd: Optional[os.PathLike] = None, stdin: Optional[TextIO] = None,
         out: Optional[TextIO] = None, err: Optional[TextIO] = None) -> int:
    call = Call(Path(cwd) if cwd is not None else Path(os.getcwd()), stdin or sys.stdin, out or sys.stdout,
                err or sys.stderr)
    top = parser()
    _Parser.stream = call.out
    try:
        args = top.parse_args(argv)
    except _Unreadable as usage:
        call.err.write(str(usage))
        return call.refuse(UNREADABLE_LINE, 2)
    except _Exit as done:
        return done.code
    finally:
        _Parser.stream = None
    if args.version:
        return call.say(*version_lines(call.cwd))
    if args.command is None or (args.command in ("ask", "task", "idea", "handoff", "local") and args.action is None):
        call.err.write(top.format_usage())
        return call.refuse(UNREADABLE_LINE, 2)
    try:
        return _dispatch(call, args)
    except KeyboardInterrupt:
        return 130
    except store.Busy:
        return call.refuse(BUSY)
    except store.Closed as closed:
        return call.refuse(closed.gate.sentence or OFF)
    except paths.Refused:
        return call.refuse(OFF_REFUSED)
    except manifest.Newer as found:
        return call.refuse(manifest.NEWER_FILE % found.name)
    except manifest.InTheWay as blocked:
        return call.refuse(manifest.IN_THE_WAY % blocked.name)
    except Exception as error:
        if call.root is not None:
            store.log_error(call.root, paths.HOOK_LOG, error, "tool-error")
        return call.refuse(FAILED)


def version_lines(cwd: Path) -> List[str]:
    """The version and its date, then a line for each of the release's states that holds for the project here."""
    try:
        root = paths.tool_root(start=cwd)
        recorded = config.load(root).kit_version if root is not None else None
        return [VERSION] + release.standing(recorded).sentences()
    except Exception:
        return [VERSION]


def _dispatch(call: Call, args: argparse.Namespace) -> int:
    command = args.command
    if command == "init":
        return cmd_init(call, args)
    if command == "doctor" and args.tidy:
        return cmd_tidy(call)
    if command == "doctor":
        root = paths.tool_root(start=call.cwd) or call.cwd.resolve()
        lines, problem = doctor.report(root)
        call.say(*lines)
        return 1 if problem else 0
    if command == "parse-status":
        return cmd_parse_status(call, args)
    if command == "local":
        return cmd_local(call, args)
    if command == "settings":
        return cmd_settings(call, args)
    if command == "dashboard" and (args.service or args.action == "service"):
        return cmd_service(call, args)
    refusal = _open(call)
    if refusal is not None:
        return refusal
    handler = {
        "asks": cmd_asks, "ask": cmd_ask, "status": cmd_status, "desk": cmd_desk, "task": cmd_task,
        "idea": cmd_idea, "handoff": cmd_handoff, "dashboard": cmd_dashboard, "manifest": cmd_manifest,
        "remove": cmd_remove,
    }[command]
    return handler(call, args)


def _open(call: Call) -> Optional[int]:
    """Find the project and ask its gate, with git; the refusal's exit code, or None when the kit is on."""
    if call.sid_given and call.sid is None:
        return call.refuse(BAD_SID)
    root = paths.tool_root(start=call.cwd)
    if root is None:
        return call.refuse(OFF)
    gate = store.gate(root, check_git=True)
    if gate.state == store.OFF:
        if gate.reason == store.FOLDER_REFUSED:
            return call.refuse(OFF_REFUSED)
        why = config.lost(config.load_local(root))
        return call.refuse({config.LOST_ELSEWHERE: OFF_ELSEWHERE, config.LOST_DAMAGED: OFF_DAMAGED}.get(why, OFF))
    if gate.state == store.PAUSED:
        return call.refuse(gate.sentence or OFF)
    call.root = root
    return None


# ---------------------------------------------------------------- init

def _create_in(fd: int, name: str, text: str) -> bool:
    """Write a new file of the records folder; leave anything of that name, a link included. True when written."""
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
        return False
    except FileNotFoundError:
        pass
    out = paths.open_in(fd, name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        data = text.encode("utf-8")
        while data:
            data = data[os.write(out, data):]
    finally:
        os.close(out)
    return True


def _empty_folder(parent: int, name: str, depth: int) -> None:
    """Remove every entry of the folder `name` under the open folder `parent`, never through a link; folders inside
    it are emptied first, `depth` levels down at most."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), dir_fd=parent)
    except OSError:
        return
    try:
        with os.scandir(fd) as entries:
            found = [(entry.name, entry.is_dir(follow_symlinks=False)) for entry in entries]
        for inner, is_folder in found:
            try:
                if is_folder:
                    if depth > 0:
                        _empty_folder(fd, inner, depth - 1)
                    os.rmdir(inner, dir_fd=fd)
                else:
                    os.unlink(inner, dir_fd=fd)
            except OSError:
                pass
    finally:
        os.close(fd)


def _empty_run(root: Path) -> None:
    """Leave `.ledger/run/` empty, whatever was in it; a `run` that is not a folder is removed."""
    fd = paths.open_ledger(root)
    try:
        try:
            info = os.stat(paths.RUN, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        if stat.S_ISDIR(info.st_mode):
            _empty_folder(fd, paths.RUN, RUN_DEPTH)
        else:
            os.unlink(paths.RUN, dir_fd=fd)
    finally:
        os.close(fd)


def _printed(path: Path) -> str:
    """An absolute path as the paste line holds it: each part plain letters, digits and `._-`, never `.` or `..`,
    which no shell reads as anything but a path; NOT_PRINTED otherwise."""
    text = str(path)
    parts = text.split("/")
    if parts[0] != "" or shown_path("/".join(part.lstrip(".-") for part in parts[1:])) is None:
        return NOT_PRINTED
    return text


def keep_line(root: Path) -> str:
    """The line the person pastes into a terminal of their own to keep the records that came with the folder."""
    return KEEP_LINE % (_printed(root), _printed(paths.plugin_root() / "bin" / H))


def _set_modes(root: Path) -> bool:
    """Folder 0700, each of the user's own plain files 0600, each of the user's own folders 0700; never a link.
    True when a mode changed."""
    changed = False
    fd = paths.open_ledger(root)
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) != paths.DIR_MODE:
            os.fchmod(fd, paths.DIR_MODE)
            changed = True
        with os.scandir(fd) as entries:
            names = [(entry.name, entry.stat(follow_symlinks=False)) for entry in entries]
        for name, info in names:
            if info.st_uid != os.getuid() or stat.S_ISLNK(info.st_mode):
                continue
            if stat.S_ISREG(info.st_mode):
                want = paths.FILE_MODE
                try:
                    one = paths.open_in(fd, name)
                except paths.Refused:
                    continue
            elif stat.S_ISDIR(info.st_mode):
                want = paths.DIR_MODE
                try:
                    one = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                                  dir_fd=fd)
                except OSError:
                    continue
            else:
                continue
            try:
                held = os.fstat(one)
                if held.st_uid == os.getuid() and stat.S_IMODE(held.st_mode) != want:
                    os.fchmod(one, want)
                    changed = True
            finally:
                os.close(one)
    finally:
        os.close(fd)
    return changed


def records_held(root: Path) -> List[str]:
    """The record files of `.ledger/` that exist and are not empty, by their fixed names."""
    fd = paths.open_ledger(root)
    held = []
    try:
        for name in paths.RECORDS:
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if info.st_size > 0 or not stat.S_ISREG(info.st_mode):
                held.append(name)
    finally:
        os.close(fd)
    return held


def _settle(root: Path, old: dict, pairs: List[str]) -> config.Settled:
    """The final set of choices for `init` and `local set`, checked as one."""
    wanted, refused = config.parse_pairs(pairs)
    if refused:
        return config.Settled(dict(old), refused=refused)
    weaker = any(name in (config.PORT, config.REMEMBER) and value != config.NO for name, value in wanted.items())
    others = accounts.count().others if weaker or config.PORT in old or config.REMEMBER in old else 0
    return config.settle(old, wanted, others, service.installed(root), pick=_picker())


def _picker():
    """The function that draws a free port on both loopback addresses, or None where the server is not there."""
    try:
        from .dashboard import server
        return server.pick_port
    except Exception:
        return None


def _write_choices(root: Path, choices: dict) -> None:
    """Replace `config.local.json` in one step with these choices, every other key as it was."""
    raw = config.raw_local(root) or {}
    manifest.write_ledger_file(root, paths.LOCAL, config.dumps(config.with_choices(raw, choices)))


def _stop_running(root: Path) -> bool:
    """Ask a running dashboard to stop and wait for it; True when none runs any more."""
    if not service.running(root):
        return True
    service.request(root, paths.RUN_STOP)
    return service.wait(lambda: not service.running(root), INIT_STOP_SECONDS)


def cmd_init(call: Call, args: argparse.Namespace) -> int:
    if args.keep_records and call.sid_given:
        return call.refuse(INIT_KEEP_SESSION)
    chosen = [name.strip() for name in args.pieces.split(",") if name.strip()]
    if any(name not in config.PIECES for name in chosen):
        return call.refuse(INIT_BAD_PIECE, 2)
    root = call.cwd.resolve()
    folder = root / paths.LEDGER
    try:
        info: Optional[os.stat_result] = os.lstat(folder)
    except FileNotFoundError:
        info = None
    if info is not None and (stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode)
                             or info.st_uid != os.getuid()):
        return call.refuse(INIT_REFUSED)
    if info is not None and not args.keep_records and not config.load_local(root).enabled:
        try:
            held = records_held(root)
        except paths.Refused:
            return call.refuse(INIT_REFUSED)
        if held:
            call.refuse(INIT_RECORDS % ", ".join(".ledger/" + name for name in held))
            call.say(keep_line(root))
            return 1
    found = config.load_local(root) if info is not None else config.Local()
    kept = dict(found.choices) if found.enabled else {}
    settled = _settle(root, kept, args.choices) if args.choices else config.Settled(kept)
    if settled.refused:
        return call.refuse(settled.refused)
    if info is not None and not found.enabled and not _stop_running(root):
        return call.refuse(INIT_STOP_FAILED % (INIT_STOP_SECONDS, H, H))
    was_on = store.gate(root).on
    changed = info is None
    if info is None:
        os.mkdir(folder, paths.DIR_MODE)
    try:
        fd = paths.open_ledger(root)
    except paths.Refused:
        return call.refuse(INIT_REFUSED)
    said: List[str] = []
    try:
        changed |= _create_in(fd, paths.GITIGNORE, paths.GITIGNORE_TEXT)
        settings = config.default(__version__)
        for name in chosen:
            settings["pieces"][name] = True
        wrote_config = _create_in(fd, paths.CONFIG, config.dumps(settings))
        changed |= wrote_config
    finally:
        os.close(fd)
    if not wrote_config:
        on = [name for name in config.PIECES if config.load(root).on(name)]
        said.append(INIT_KEPT_CONFIG % ", ".join(on) if on else INIT_KEPT_NONE)
    if not found.enabled or found.key is None:
        local = config.default_local(root)
        if found.enabled:
            # A turn-on in force with no key gains one and keeps its switch.
            local["allow_tracked_store"] = found.allow_tracked_store
        else:
            # The turn-on and its new key, and nothing more: lines that came with the folder are not this machine's.
            _empty_run(root)
            if found.stored_choices:
                said.append(INIT_DROPPED % ", ".join(found.stored_choices))
                if config.PORT in found.stored_choices and service.installed(root):
                    said.append(INIT_SERVICE_OFF)
        manifest.write_ledger_file(root, paths.LOCAL, config.dumps(config.with_choices(local, settled.choices)))
        changed = True
        if config.lost(found) is not None or args.keep_records:
            # A line marked under an earlier key no longer reads as true.
            said.append(INIT_EARLIER)
    elif args.choices and settled.choices != kept:
        _write_choices(root, settled.choices)
        said.append(INIT_CHOICES)
        changed = True
    said += settled.said
    if service.installed(root) and INIT_SERVICE_OFF not in said:
        said.append(INIT_SERVICE_LEFT)
    changed |= _set_modes(root)
    call.root = root
    gate = store.gate(root, check_git=True)
    if not gate.on:
        call.say(*said)
        return call.refuse(gate.sentence or OFF)
    call.say(INIT_AGAIN if was_on and not changed else INIT_ON, *said)
    if call.sid is not None:
        with store.Ledger(root) as ledger:
            with ledger.lock():
                if fold.load(ledger).short_id(call.sid) is None:
                    sessions.seen(ledger, call.sid, "late")
        handed = _brief(root, call.sid)
        if handed:
            call.say(handed)
    return 0


# ---------------------------------------------------------------- this machine's choices

def cmd_local(call: Call, args: argparse.Namespace) -> int:
    root = paths.tool_root(start=call.cwd)
    local = config.load_local(root) if root is not None else config.Local()
    if root is None or not local.enabled:
        return call.refuse(LOCAL_OFF)
    if args.action == "set":
        settled = _settle(root, local.choices, args.choices)
        if settled.refused:
            return call.refuse(settled.refused)
        if settled.choices == local.choices:
            return call.say(LOCAL_SAME)
        return call.say(*_set_choices(root, settled))
    return call.say(*local_lines(root, local.choices))


def _set_choices(root: Path, settled: config.Settled) -> List[str]:
    """Write a settled set of choices; the lines that say so."""
    _write_choices(root, settled.choices)
    shown = ", ".join("%s=%s" % (name, _shown(value)) for name, value in settled.choices.items()) or "none"
    return [LOCAL_SET % shown] + settled.said


def cmd_settings(call: Call, args: argparse.Namespace) -> int:
    """Show the project's settings, this machine's choices and the kit's version; or set some of them, checked as
    one before anything is written."""
    root = paths.tool_root(start=call.cwd)
    if root is None:
        return call.refuse(OFF)
    local = config.load_local(root)
    if args.action != "set":
        cfg = config.load(root)
        shown = local_lines(root, local.choices)[1:] if local.enabled else []
        machine = settings.machine_lines(shown) if local.enabled else [settings.MACHINE_HEAD, "  " + LOCAL_OFF]
        return call.say(*(settings.project_lines(root, cfg) + machine + settings.kit_lines(cfg)))
    project, machine, refused = settings.split(args.pairs)
    if refused:
        return call.refuse(refused)
    settled = None
    if machine:
        if not local.enabled:
            return call.refuse(LOCAL_OFF)
        settled = _settle(root, local.choices, machine)
        if settled.refused:
            return call.refuse(settled.refused)
    said: List[str] = []
    if project:
        call.root = root
        changed, why = settings.put(root, project)
        if why:
            return call.refuse(settings.REFUSED[why])
        if changed:
            said.append(settings.written(project, changed))
    if settled is not None and settled.choices != local.choices:
        said += _set_choices(root, settled)
    return call.say(*(said or [settings.SAME]))


def _shown(value: object) -> str:
    return "yes" if value is True else str(value)


def local_lines(root: Path, choices: dict) -> List[str]:
    """What `local show` prints: each choice, the other accounts counted, and the service. Never the key."""
    out = [LOCAL_HEAD]
    for name in config.CHOICES:
        on, off = LOCAL_ROWS[name]
        if name not in choices:
            out.append("  " + off)
        elif name == config.PORT:
            out.append("  " + on % choices[name])
        elif name == config.REMEMBER:
            out.append("  " + on % signin.DAYS)
        else:
            out.append("  " + on)
    out.append(accounts.sentence(accounts.count()))
    out += service.status(root)
    return out


def _brief(root: Path, sid: str) -> str:
    """The brief for a session that called `init`, empty when reporting is off; one fixed line when the brief's
    module cannot be used."""
    try:
        from . import brief
        text = brief.text(root, sid)
    except Exception:
        return INIT_NO_BRIEF
    return text.rstrip("\n") if isinstance(text, str) else INIT_NO_BRIEF


def cmd_tidy(call: Call) -> int:
    """Tidy the records with no limit of time, where any writing command may run."""
    refusal = _open(call)
    if refusal is not None:
        return refusal
    with store.Ledger(call.root) as ledger:
        moved = sessions.tidy(ledger)
    return call.say(TIDIED % moved if moved else TIDY_NOTHING)


# ---------------------------------------------------------------- questions

def cmd_asks(call: Call, args: argparse.Namespace) -> int:
    return call.say(*desk.ask_lines(fold.load(call.root), args.all, call.sid))


def _ask_refused(call: Call, done: asks.Asked, answering: bool = False) -> int:
    if done.why == asks.NO_SESSION:
        return call.refuse(ANSWER_NO_SESSION)
    if done.why == asks.NOT_YOURS and answering:
        if done.asker is None:
            return call.refuse(ANSWER_NOT_YOURS_TERMINAL % done.id)
        return call.refuse(ANSWER_NOT_YOURS % (done.id, done.asker))
    if done.why == asks.NOT_YOURS:
        asker = done.asker or "the person"
        if done.owner and done.owner != asker:
            return call.refuse(NOT_YOURS_OWNER % (done.id, asker, done.owner))
        return call.refuse(NOT_YOURS % (done.id, asker))
    return call.refuse(ASK_SENTENCES.get(done.why, FAILED))


def cmd_ask(call: Call, args: argparse.Namespace) -> int:
    if args.action == "show":
        pic = fold.load(call.root)
        found = pic.ask(args.id) if refs.is_ask(args.id) else None
        if found is None:
            return call.refuse(UNKNOWN_ASK)
        return call.say(*desk.ask_detail(pic, found, call.sid))
    with store.Ledger(call.root) as ledger:
        if args.action == "open":
            done = asks.open_ask(ledger, call.sid, args.type, args.question, args.rec, args.task, False)
            if done.why == asks.DUPLICATE:
                return call.say(DUPLICATE % done.id)
            return call.say(OPENED % done.id) if done.wrote else _ask_refused(call, done)
        if not refs.is_ask(args.id):
            return call.refuse(UNKNOWN_ASK)
        if args.action == "answer":
            done = asks.answer(ledger, call.sid, args.id, " ".join(args.text), relayed=True)
            return call.say(ANSWERED % args.id) if done.wrote else _ask_refused(call, done, answering=True)
        done = asks.close(ledger, call.sid, args.id, " ".join(args.why))
        return call.say(CLOSED % args.id) if done.wrote else _ask_refused(call, done)


# ---------------------------------------------------------------- sessions and the desk

def cmd_status(call: Call, args: argparse.Namespace) -> int:
    return call.say(*desk.status_lines(fold.load(call.root), args.all, call.sid))


def cmd_desk(call: Call, args: argparse.Namespace) -> int:
    return call.say(*desk.for_project(call.root, call.sid))


# ---------------------------------------------------------------- tasks, ideas and hand-offs

def used_task_ids(root: Path) -> List[str]:
    """Every task id the record files hold."""
    found = set()
    with store.Ledger(root) as ledger:
        for name in ("claims.jsonl", "asks.jsonl", "status.jsonl"):
            for record in ledger.read(name).records:
                if refs.is_task(record.get("task")):
                    found.add(record["task"])
    return sorted(found, key=refs.number)


def _task_file_missing(call: Call, cfg: config.Config, task_id: str) -> Optional[int]:
    """A refusal when the tasks folder can be read and holds no file for the task; None otherwise."""
    listing = tasks.list_tasks(call.root, cfg)
    if listing.reason:
        return None
    found = next((task for task in listing.items if task.id == task_id), None)
    return call.refuse(NO_TASK_FILE % task_id) if found is None else None


def cmd_task(call: Call, args: argparse.Namespace) -> int:
    cfg = config.load(call.root)
    if args.action == "new":
        try:
            written = tasks.write_new(call.root, cfg, args.title, args.priority, used=used_task_ids(call.root),
                                      task_id=args.task_id, type=args.type, parent=args.parent)
        except ValueError:
            return call.refuse(NO_TITLE)
        if written.reason:
            return call.refuse(NOT_WRITTEN % written.reason.rstrip("."))
        call.say(WROTE_TASK % (written.id, written.path))
        return call.say(written.note) if written.note else 0
    if args.action == "list":
        return _task_list(call, cfg, args.type)
    if args.action == "reserve":
        return _task_reserve(call, args.ids, args.holder)
    if args.action == "ranges":
        kept = tasks.ranges(call.root, cfg, used_task_ids(call.root))
        if not kept:
            return call.say(NO_RANGES)
        return call.say(*[RANGE_ROW % (found.ids, found.holder, left, found.high - found.low + 1)
                          for found, left in kept])
    if args.action == "claim":
        return _task_claim(call, cfg, args.id)
    report = tasks.check(call.root, cfg, used_task_ids(call.root))
    report.extend(handoffs.check(call.root, cfg))
    listing = tasks.list_tasks(call.root, cfg)
    pic = fold.load(call.root)
    for task in listing.items:
        if task.status == "retired":
            holders = [h for h in [pic.owner(task.id)] + pic.holders(task.id) if h]
            if holders:
                report.notes.append(files.Finding(task.path, RETIRED_HELD % (task.id, ", ".join(holders))))
    call.say(*report.lines())
    return 0 if report.clean else 1


def _task_reserve(call: Call, ids: str, holder: str) -> int:
    """Read, check and write the settings inside the records' lock, so that two reserves at once keep both."""
    with store.Ledger(call.root) as ledger:
        with ledger.lock():
            raw, _ = config.raw_config(call.root)
            if raw is None:
                return call.refuse(RANGE_NO_CONFIG)
            if raw.get("ranges") is not None and not isinstance(raw.get("ranges"), list):
                return call.refuse(RANGE_NOT_A_LIST)
            kept, reason = tasks.reserve(call.root, config.load(call.root), ids, holder)
            if kept is None:
                return call.refuse(NOT_WRITTEN % reason.rstrip("."))
            manifest.write_ledger_file(call.root, paths.CONFIG, config.dumps(config.with_range(raw, kept)))
    return call.say(WROTE_RANGE % (kept.ids, kept.holder))


def _task_list(call: Call, cfg: config.Config, kind: Optional[str] = None) -> int:
    listing = tasks.list_tasks(call.root, cfg)
    if listing.reason:
        return call.say("skipped · tasks: %s" % listing.reason)
    if not listing.items:
        return call.say(NO_TASKS % listing.folder)
    shown = [task for task in listing.items if kind is None or task.type == kind]
    if not shown:
        return call.say(NO_TASKS_OF_TYPE % listing.folder)
    pic = fold.load(call.root)
    if call.sid is not None:
        call.say(desk.MATERIAL)
    for task in shown:
        owner = pic.owner(task.id)
        if owner:
            others = pic.holders(task.id)
            who = "held by %s" % owner + (", also %s" % ", ".join(others) if others else "")
        else:
            last = pic.last_claim_event(task.id)
            ended = last is not None and last["event"] == "claim" and task.status != "retired"
            who = UNOWNED % task.id if ended else "nobody holds it"
        kind_shown = task.type if config.is_type(task.type) else NO_TYPE
        call.say(desk.fit(" · ".join([task.id, task.status or "?", task.priority or "?", kind_shown, who,
                                      task.title or ""])))
    return 0


def _task_claim(call: Call, cfg: config.Config, task_id: str) -> int:
    if not refs.is_task(task_id):
        return call.refuse(BAD_TASK_ID)
    if call.sid is None:
        return call.refuse(CLAIM_NEEDS_SESSION)
    missing = _task_file_missing(call, cfg, task_id)
    if missing is not None:
        return missing
    found = tasks.get(call.root, cfg, task_id)
    if found is not None and found.status == "retired":
        return call.refuse(RETIRED_TASK % task_id)
    with store.Ledger(call.root) as ledger:
        with ledger.lock():
            if fold.load(ledger).short_id(call.sid) is None:
                seen = sessions.seen(ledger, call.sid, "late")
                if not seen.wrote:
                    return call.refuse(ASK_SENTENCES[asks.BAD_SESSION])
            done = claims.claim(ledger, call.sid, task_id, "cli")
    if done.why == claims.ALREADY_HELD:
        return call.say(HELD_ALREADY % task_id)
    if not done.wrote:
        return call.refuse(FAILED)
    call.say(CLAIMED % task_id)
    if done.others:
        call.say(CO_CLAIM % (task_id, ", ".join(done.others)))
    return 0


def cmd_idea(call: Call, args: argparse.Namespace) -> int:
    cfg = config.load(call.root)
    if args.action == "check":
        report = ideas.check(call.root, cfg)
        call.say(*report.lines())
        return 0 if report.clean else 1
    found = ideas.list_ideas(call.root, cfg)
    if found.ideas.reason:
        return call.say("skipped · ideas: %s" % found.ideas.reason)
    if not found.ideas.items:
        call.say(NO_IDEAS % found.ideas.folder)
    elif call.sid is not None:
        call.say(desk.MATERIAL)
    for item in found.ideas.items:
        call.say(desk.fit(" · ".join([item.slug, item.status or "?", "proposed by %s" % (item.proposed_by or "—"),
                                      item.title or ""])))
    if not found.reading.reason:
        call.say(READING_COUNT % (len(found.reading.items), found.reading.folder))
    return 0


def cmd_handoff(call: Call, args: argparse.Namespace) -> int:
    if not refs.is_task(args.id):
        return call.refuse(BAD_TASK_ID)
    if not refs.is_slug(args.slug):
        return call.refuse(BAD_SLUG)
    cfg = config.load(call.root)
    missing = _task_file_missing(call, cfg, args.id)
    if missing is not None:
        return missing
    written = handoffs.write_new(call.root, cfg, args.id, args.slug)
    if written.reason:
        return call.refuse(NOT_WRITTEN % written.reason.rstrip("."))
    return call.say(WROTE % written.path)


# ---------------------------------------------------------------- the dashboard

def cmd_dashboard(call: Call, args: argparse.Namespace) -> int:
    if args.what is not None or args.dry_run:
        call.err.write(parser().format_usage())
        return call.refuse(UNREADABLE_LINE, 2)
    if args.action == "stop":
        return _dashboard_stop(call)
    if args.action == "signout":
        return _dashboard_signout(call)
    if args.action == "open" or service.running(call.root):
        return _dashboard_open(call, args)
    if service.installed(call.root):
        return _dashboard_kick(call, args)
    try:
        from .dashboard import server
        serve = server.serve
    except Exception:
        return call.refuse(NO_DASHBOARD)
    done = serve(call.root, None, not args.no_open)
    return done if isinstance(done, int) and not isinstance(done, bool) else 0


def cmd_service(call: Call, args: argparse.Namespace) -> int:
    """`dashboard --service`, run by the login service, and `dashboard service install|remove|status`, typed by the
    person; neither needs the kit to be on first."""
    if args.service:
        return _serve_as_service(call, args)
    if args.what is None:
        return call.refuse(DASHBOARD_USAGE, 2)
    root = paths.tool_root(start=call.cwd) or call.cwd.resolve()
    call.root = root if paths.plain_dir(root / paths.LEDGER) else None
    if args.what == "status":
        return call.say(*service.status(root))
    if args.what == "remove":
        lines, done = service.remove(root, args.dry_run)
        call.say(*lines)
        return 0 if done else 1
    lines, done = service.install(root, args.dry_run)
    if done:
        return call.say(*lines)
    call.err.write("\n".join(lines) + "\n")
    return 1


def _serve_as_service(call: Call, args: argparse.Namespace) -> int:
    """The login service's run: every refusal exits 0, an asked-for restart exits with its own code, and an
    unexpected failure exits 1 so that launchd starts it again."""
    if args.action is not None or args.what is not None:
        return 0
    root = paths.tool_root(start=call.cwd)
    if root is None:
        return 0
    try:
        from .dashboard import server
    except Exception:
        return 0
    call.root = root
    done = server.serve(root, None, False, as_service=True)
    return done if isinstance(done, int) and not isinstance(done, bool) else 0


def _run_dir(call: Call) -> Optional[int]:
    return paths.open_run(call.root)


def _launch_stamp(run: int) -> Optional[tuple]:
    info = paths.present(run, paths.RUN_LAUNCH)
    return (info.st_ino, info.st_mtime_ns) if info is not None and stat.S_ISREG(info.st_mode) else None


def _dashboard_open(call: Call, args: argparse.Namespace) -> int:
    """Ask the running dashboard for a fresh one-time link, and open the launch file newer than the request."""
    run = _run_dir(call)
    if run is None or not paths.held(run, paths.RUN_PORT):
        if run is not None:
            os.close(run)
        if service.installed(call.root):
            return _dashboard_kick(call, args)
        return call.say(NOT_RUNNING_START)
    try:
        before = _launch_stamp(run)
        paths.write_new(run, paths.RUN_OPEN, "")
        asked = paths.present(run, paths.RUN_OPEN)
        since = asked.st_mtime_ns if asked is not None else 0
        found = service.wait(lambda: (_launch_stamp(run) or (0, -1)) != (before or (0, -1))
                             and (_launch_stamp(run) or (0, -1))[1] >= since, ANSWER_SECONDS)
    finally:
        os.close(run)
    if not found:
        return call.refuse(NO_ANSWER % (ANSWER_SECONDS, H, H))
    launch = call.root / paths.LEDGER / paths.RUN / paths.RUN_LAUNCH
    if not args.no_open:
        try:
            from .dashboard import server
            if server.open_page(launch):
                return call.say(LINK_OPENED)
        except Exception:
            pass
    return call.say(LINK_FILE % launch)


def _dashboard_signout(call: Call) -> int:
    run = _run_dir(call)
    if run is None or not paths.held(run, paths.RUN_PORT):
        if run is not None:
            os.close(run)
        return call.say(NOT_RUNNING)
    try:
        paths.write_new(run, paths.RUN_SIGNOUT, "")
        done = service.wait(lambda: paths.present(run, paths.RUN_SIGNOUT) is None, ANSWER_SECONDS)
    finally:
        os.close(run)
    return call.say(SIGNED_OUT) if done else call.refuse(NO_ANSWER % (ANSWER_SECONDS, H, H))


def _dashboard_kick(call: Call, args: argparse.Namespace) -> int:
    """Start this folder's login service: move its pointer where that is safe, start it, wait for it to serve,
    then open a sign-in link. A refusal it left is said with its sentence."""
    service.follow(call.root, paths.plugin_root())
    service.clear_run(call.root, paths.RUN_STARTS, paths.RUN_REFUSED)
    kicked = service.kickstart(call.root)
    if kicked == service.DISABLED:
        return call.refuse(KICK_DISABLED)
    if kicked != service.KICKED:
        return call.refuse(KICK_FAILED)
    service.wait(lambda: service.ready_port(call.root) is not None or service.refused_code(call.root) is not None,
                 READY_SECONDS)
    if service.ready_port(call.root) is None:
        said = service.refused_line(call.root)
        return call.refuse(said or NOT_STARTED % (READY_SECONDS, H))
    return _dashboard_open(call, args)


def _dashboard_stop(call: Call) -> int:
    """Leave `.ledger/run/stop` for the server to find; no signal goes to any process."""
    fd = paths.open_ledger(call.root)
    try:
        try:
            run = os.open(paths.RUN, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                          dir_fd=fd)
        except OSError:
            return call.say(NOT_RUNNING)
        try:
            if os.fstat(run).st_uid != os.getuid():
                return call.refuse(OFF_REFUSED)
            out = paths.open_in(run, "stop", os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
            try:
                os.write(out, b"stop\n")
            finally:
                os.close(out)
        finally:
            os.close(run)
    finally:
        os.close(fd)
    return call.say(STOP_SERVICE if service.installed(call.root) else STOP_ASKED)


# ---------------------------------------------------------------- the manifest

def cmd_manifest(call: Call, args: argparse.Namespace) -> int:
    call.say(*manifest.listing(call.root))
    return 1 if manifest.read(call.root).problem else 0


def cmd_remove(call: Call, args: argparse.Namespace) -> int:
    done = manifest.remove(call.root, args.piece, dry_run=args.dry_run)
    call.say(*manifest.removal_lines(done, args.dry_run))
    return 1 if done.problem else 0


# ---------------------------------------------------------------- parse-status

def _own_short(call: Call, given: Optional[str]) -> Optional[str]:
    if given is not None:
        return given
    if call.sid is None:
        return None
    root = paths.tool_root(start=call.cwd)
    pic = fold.load(root) if root is not None and store.gate(root).on else fold.Picture(None)
    return pic.short_for(call.sid)


def cmd_parse_status(call: Call, args: argparse.Namespace) -> int:
    if args.short is not None and not (len(args.short) in (8, 12) and args.short.isalnum()
                                       and args.short == args.short.lower()):
        call.err.write(parser().format_usage())
        return call.refuse(UNREADABLE_LINE, 2)
    text = call.stdin.read(MAX_STDIN + 1)
    if len(text) > MAX_STDIN:
        return call.refuse(INPUT_TOO_LONG)
    own = _own_short(call, args.short)
    if own is None:
        call.say(NO_SHORT)
    found = statusblock.parse(text, own)
    if found is None:
        return call.say(FILES_NOTHING)
    if isinstance(found, statusblock.Refusal):
        return call.say(REFUSED % (found.reason, found.sentence))
    call.say(FILES_BLOCK)
    for key in ("short", "task", "state", "expect_by", "waiting_on", "pointer", "ask_type", "question", "rec"):
        value = getattr(found, key)
        call.say("  %s: %s" % (key, store.clean(value, 600) if value else "—"))
    if found.options:
        call.say("  options: %s" % ", ".join(store.clean(item, 80) for item in found.options))
    return 0
