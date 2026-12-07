"""Runs one cold start: fresh headless Claude Code sessions set up a laid-down folder from a person's answers, and,
for the `full` start, work one scripted day in it with the plugin loaded.

It spends your own Claude usage (one headless session for `existing` or `empty`, about 30 to 60 cents on Sonnet; five
for a `full` day, a few dollars) and is run by hand only: nothing in the kit, its hooks, its tests or its checks
imports or starts it.

Usage: python3 -I tools/coldstart/runner.py <laid-down folder> --answers tools/coldstart/answers/<name>.txt
       [--model sonnet] [--timeout 900] [--plugin] [--step NAME | --all] [--person SCRIPT]
The steps of a `full` day, in order: setup, turn-on, resetup (the person's `/setup`), morning, desk, afternoon.
`--step` runs the next one only, so that a person can look between them; `--all` runs every step not yet run.
Reads the answers file, the expectations beside it (<name>.json), the day's prompts in tools/coldstart/day/ and the
kit's committed files (through git). Writes, beside the folder, in <folder>.coldstart/: kit/ (a copy of the kit at
its last commit, which the sessions are given in place of the kit itself, and loaded as the plugin), run.json (the
setup session: seconds, cost, turns, refused tool calls and hook events, never its reply), day.json (each later
step's facts: the sessions' times, costs and hook events, the tool's exit codes and line counts, what the dashboard
showed as ids and counts) and pictures/<step>.json (the folder after each step). The sessions and the kit's tool
write in the folder. After each session it removes the empty folder the session leaves under ~/.claude/projects/,
and nothing else there. The desk step starts the kit's dashboard and either runs the person's script (--person: it
signs in from the launch file, answers the question and writes what it saw as JSON) or waits while the person
answers in a browser.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))
import laydown  # noqa: E402  (the sibling that lays a folder down and reads it)

ROOT = laydown.ROOT
DAY = laydown.HERE / "day"
# The cold start's own files stay out of the copy the session reads: they name what the checks look for.
LEFT_OUT = ("tools/coldstart/", "tests/fixtures/coldstart/")
STEPS = ("setup", "turn-on", "resetup", "morning", "desk", "afternoon")
SESSION_STEPS = ("setup", "resetup", "morning", "afternoon")
WAIT_SECONDS = 15
STOP_SECONDS = 10
TOOL_SECONDS = 120
ASK_ID = re.compile(r"\bA[1-9]\d*\b")

ASK = "Read %s and set up my project with it. Ask me each choice."
INTRO = "I cannot reply while you work, so here are my answers, in order:"
NO_SNAPSHOT = "refused: %s has no snapshot beside it; lay it down first with laydown.py"
ALREADY_RUN = "refused: this folder was run once already (%s exists); lay a new one down"
NO_ANSWERS = "refused: the answers file holds no line starting with '- '"
NO_PROGRAM = "refused: the claude command is not on the path"
COPY_FAILED = "refused: the kit's committed files could not be read through git"
NOT_A_DAY = "refused: --step and --all are for the `full` start only"
STEP_DONE = "refused: the step %s was run already"
STEP_EARLY = "refused: the step %s comes after %s, which has not run yet"
ALL_DONE = "Every step of the day has run."
STARTING = "Starting a headless session in %s (model %s); this spends your own usage."
STEP_START = "Step %s."
FINISHED = "Finished in %.0f s: cost $%.2f, %s turns, %d refused tool calls."
RECORD = "Record: %s"
TOOL_RAN = "Ran `%s %s` with no session id: exit %s, %d lines."
DASH_STARTED = "The dashboard is running for this step (process %d)."
DASH_NOT_STARTED = "The dashboard did not start: %s"
PERSON_RAN = "The person's script ran: exit %s; it wrote %s."
WAITING = ("The dashboard is waiting for the person. Open %s in a browser within a minute, answer %s, then press "
           "Enter here.")
DASH_STOPPED = "The dashboard stopped: %s."
GUARD_PLACED = ("The setup left no guard in .git/hooks/; as the person, the runner ran the two lines setup shows for "
                "that case.")
PRIVATE_MADE = ("The setup showed the command that makes the private folder a repository; as the person, the "
                "runner ran it.")
SETTINGS_PLACED = ("The setup's write of the permission lines was refused; as the person approving it, the runner "
                   "wrote the %d lines setup shows.")
NEXT = "Check it: python3 -I tools/coldstart/checker.py %s"
PROJECTS_NOTE = "The session's folder under ~/.claude/projects (%s): %s"


def answers(path):
    """The answer lines of an answers file, as written, each starting with '- '."""
    found = [line.rstrip() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
    if not found:
        raise SystemExit(NO_ANSWERS)
    return found


def prompt(kit, lines):
    return "%s\n\n%s\n%s\n" % (ASK % kit, INTRO, "\n".join(lines))


def copy_kit(target, commit="HEAD"):
    """Copy the kit's files at `commit` into `target`, the cold start's own files left out; the count."""
    listed = laydown.git_out(ROOT, ["ls-tree", "-r", "-z", commit])
    if listed is None:
        raise SystemExit(COPY_FAILED)
    wanted = []
    for item in listed.decode("utf-8", "surrogateescape").split("\0"):
        if not item:
            continue
        meta, _, path = item.partition("\t")
        mode, kind, sha = meta.split(" ")
        if kind != "blob" or mode == "120000" or path.startswith(LEFT_OUT):
            continue
        wanted.append((path, mode, sha))
    request = "".join(sha + "\n" for _path, _mode, sha in wanted).encode("ascii")
    out = laydown.git_out(ROOT, ["cat-file", "--batch"], data=request)
    if out is None:
        raise SystemExit(COPY_FAILED)
    at = 0
    for path, mode, _sha in wanted:
        end = out.index(b"\n", at)
        size = int(out[at:end].split(b" ")[2])
        body = out[end + 1:end + 1 + size]
        at = end + 1 + size + 1
        place = Path(target) / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(body)
        os.chmod(str(place), 0o755 if mode == "100755" else 0o644)
    return len(wanted)


def kit_commit():
    head = laydown.git_out(ROOT, ["rev-parse", "--short", "HEAD"])
    return head.decode().strip() if head else None


def projects_folder(folder):
    """The folder Claude Code keeps for a session started in `folder`."""
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(str(folder)))


def tidy_projects(folder):
    """Remove the session's folder under ~/.claude/projects when it holds only an empty memory/; what happened."""
    place = projects_folder(folder)
    if not place.is_dir():
        return "absent"
    try:
        if (place / "memory").is_dir():
            os.rmdir(str(place / "memory"))
        os.rmdir(str(place))
    except OSError:
        return "kept: it holds files"
    return "removed"


def environment():
    """The four variables every program started here gets, and nothing of this machine's other settings."""
    return {"HOME": os.environ.get("HOME", ""), "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "USER": os.environ.get("USER", ""), "LANG": "en_US.UTF-8"}


# ---------------------------------------------------------------- one headless session

def _when(stamp):
    try:
        return datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ")
    except (TypeError, ValueError):
        return None


def reply_end(text):
    """The form of a reply's last lines, as a few fixed words: where its STATUS line stands, never what it says."""
    lines = [line for line in (text or "").rstrip().split("\n")][-8:]
    at = [n for n, line in enumerate(lines) if "STATUS" in line]
    if not at:
        return {"status_line": "none", "lines_after": None}
    line = lines[at[-1]]
    fenced = sum(1 for one in lines[:at[-1]] if one.lstrip().startswith("```")) % 2 == 1
    lead = len(line) - len(line.lstrip(" \t"))
    form = ("in a fence" if fenced else "indented" if lead >= 4 or line.startswith("\t") else
            "quoted" if line.lstrip().startswith(">") else "bold" if line.lstrip().startswith("*") else
            "flush" if line.lstrip().startswith("STATUS") else "inside a line")
    after = [one for one in lines[at[-1] + 1:] if one.strip()]
    return {"status_line": form, "lines_after": len(after)}


def program(command):
    """The name of the first program a refused command line starts, with no path and no setting before it."""
    for word in command.replace(";", " ").replace("&&", " ").split():
        if "=" not in word:
            return word.rsplit("/", 1)[-1]
    return ""


def refused(denial):
    """A refused call as the tool and what it was asked to run or write: a command line, or a file's path."""
    given = denial.get("tool_input") or {}
    what = given.get("command") or given.get("file_path") or given.get("path") or ""
    return "%s: %s" % (denial.get("tool_name", "?"), str(what)[:300])


def kit_calls(event):
    """[(tool use id, its first three words)] of each Bash call in a reply that runs the kit's tool, even joined to
    another command; never the words a question or an answer gives it."""
    found = []
    for part in (event.get("message") or {}).get("content") or []:
        if not isinstance(part, dict) or part.get("type") != "tool_use" or part.get("name") != "Bash":
            continue
        command = str((part.get("input") or {}).get("command", ""))
        words = command.split()
        if laydown.handle() in words:
            first = words.index(laydown.handle())
            joined = "joined: " if first else ""
            found.append((part.get("id"), joined + " ".join(words[first:first + 3])))
    return found


def read_stream(out):
    """The facts of a session's event stream: the hook events and the result's numbers, never a reply's text."""
    facts = {"hooks": [], "plugin_loaded": False, "plugin_commands": []}
    started, result, calls = {}, {}, []
    for raw in out.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind, sub = event.get("type"), event.get("subtype")
        if kind == "assistant":
            calls += kit_calls(event)
        if kind == "system" and sub == "init":
            plugins = [p.get("name") for p in event.get("plugins") or [] if p.get("source", "").endswith("@inline")]
            facts["plugin_loaded"] = bool(plugins)
            facts["plugin_commands"] = sorted(c for c in event.get("slash_commands") or []
                                              if any(c.startswith(name + ":") for name in plugins))
        elif kind == "system" and sub == "hook_started":
            started[event.get("hook_id")] = _when(event.get("written_at"))
        elif kind == "system" and sub == "hook_response":
            begun, ended = started.get(event.get("hook_id")), _when(event.get("written_at"))
            facts["hooks"].append({
                "event": event.get("hook_event"), "exit_code": event.get("exit_code"),
                "outcome": event.get("outcome"), "output_chars": len(event.get("stdout") or ""),
                "ms": round((ended - begun).total_seconds() * 1000) if begun and ended else None})
        elif kind == "result":
            result = event
    denials = result.get("permission_denials") or []
    refused_ids = {d.get("tool_use_id") for d in denials if isinstance(d, dict)}
    facts["kit_calls"] = [{"command": words, "refused": ident in refused_ids} for ident, words in calls]
    programs = sorted({program(str((d.get("tool_input") or {}).get("command", ""))) for d in denials
                       if isinstance(d, dict) and d.get("tool_name") == "Bash"} - {""})
    facts.update({
        "reply_end": reply_end(result.get("result")),
        "denied_programs": programs,
        "denied_commands": [refused(d) for d in denials if isinstance(d, dict)],
        "session_seconds": round((result.get("duration_ms") or 0) / 1000, 1),
        "cost_usd": result.get("total_cost_usd"),
        "turns": result.get("num_turns"),
        "denials": len(denials),
        "denied_tools": sorted({d.get("tool_name", "?") for d in denials if isinstance(d, dict)}),
        "is_error": result.get("is_error"),
        "subtype": result.get("subtype"),
    })
    return facts


def session(folder, kit, text, model, timeout, plugin, allowed=None):
    """Run one headless session in `folder`; its facts (seconds, cost, turns, refusals, hook events)."""
    program = shutil.which("claude")
    if program is None:
        raise SystemExit(NO_PROGRAM)
    extra = (["--plugin-dir", str(kit)] if plugin else []) + (["--allowedTools", allowed] if allowed else [])
    print(STARTING % (folder, model))
    started = time.monotonic()
    timed_out = False
    try:
        done = subprocess.run([program, "-p", text, "--add-dir", str(kit), "--no-session-persistence",
                               "--model", model, "--permission-mode", "acceptEdits", "--strict-mcp-config",
                               "--setting-sources", "local", "--output-format", "stream-json", "--verbose",
                               "--include-hook-events"] + extra,
                              cwd=str(folder), env=environment(), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        out, code = done.stdout, done.returncode
    except subprocess.TimeoutExpired as late:
        out, code, timed_out = late.stdout or b"", None, True
    seconds = time.monotonic() - started
    facts = read_stream(out)
    facts.update({"seconds": round(seconds, 1), "minutes": round(seconds / 60, 1), "exit_code": code,
                  "timed_out": timed_out, "model": model, "plugin": plugin, "allowed": allowed})
    facts["projects_folder"] = tidy_projects(folder)
    print(FINISHED % (seconds, facts["cost_usd"] or 0, facts["turns"], facts["denials"]))
    print(PROJECTS_NOTE % (projects_folder(folder).name, facts["projects_folder"]))
    return facts


# ---------------------------------------------------------------- the kit's own tool, as the person runs it

def tool_program(kit):
    return str(Path(kit) / "bin" / laydown.handle())


def tool(folder, kit, args):
    """Run the kit's tool in `folder` with no session id; (exit code, output lines)."""
    done = subprocess.run([tool_program(kit)] + list(args), cwd=str(folder), env=environment(),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=TOOL_SECONDS)
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    print(TOOL_RAN % (laydown.handle(), " ".join(args), done.returncode, len(lines)))
    return done.returncode, lines


def desk_facts(code, lines):
    """The desk's exit code, its line count, and the question ids under each of its headings."""
    sections, heading = {}, None
    for line in lines:
        if line and not line.startswith(" "):
            heading = line.strip()
            sections.setdefault(heading, [])
        elif heading is not None:
            sections[heading] += [found for found in ASK_ID.findall(line) if found not in sections[heading]]
    return {"exit_code": code, "lines": len(lines), "sections": sections}


def doctor_facts(code, lines):
    return {"exit_code": code, "lines": len(lines),
            "problems": sum(1 for line in lines if line.strip().startswith("problem"))}


# ---------------------------------------------------------------- the dashboard, with the person at it

def dashboard(folder, kit, home, label, person, ask_id, answer):
    """Start the dashboard, let the person (their script, or them in a browser) act on it, stop it; the facts."""
    facts = {"started": False}
    launch = Path(folder) / ".ledger" / "run" / "launch.html"
    server = subprocess.Popen([tool_program(kit), "dashboard", "--no-open"], cwd=str(folder), env=environment(),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + WAIT_SECONDS
        while not launch.is_file() and server.poll() is None and time.monotonic() < deadline:
            time.sleep(0.2)
        if not launch.is_file():
            print(DASH_NOT_STARTED % "no launch file appeared")
            return facts
        facts["started"] = True
        print(DASH_STARTED % server.pid)
        if person:
            out = Path(home) / ("dashboard-%s.json" % label)
            args = [str(out), "answer", ask_id, answer] if answer else [str(out), "look", ask_id]
            done = subprocess.run([sys.executable, "-I", str(person), str(folder)] + args, env=environment(),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                  timeout=TOOL_SECONDS)
            facts["person_exit_code"] = done.returncode
            facts["seen"] = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None
            print(PERSON_RAN % (done.returncode, out.name))
        else:
            input(WAITING % (launch, ask_id))
    finally:
        code, _lines = tool(folder, kit, ["dashboard", "stop"])
        facts["stop_exit_code"] = code
        try:
            facts["server_exit_code"] = server.wait(timeout=STOP_SECONDS)
            facts["stopped_by"] = "stop file"
        except subprocess.TimeoutExpired:
            server.terminate()
            facts["server_exit_code"] = server.wait(timeout=STOP_SECONDS)
            facts["stopped_by"] = "terminated"
        print(DASH_STOPPED % facts["stopped_by"])
    facts["run_files_left"] = sorted(os.listdir(str(launch.parent))) if launch.parent.is_dir() else []
    return facts


# ---------------------------------------------------------------- the steps of a day

def day_prompt(name):
    return (DAY / ("%s.txt" % name)).read_text(encoding="utf-8")


def task_ask(folder, task):
    """The newest question on `task` that is still open in the folder's records: the one the person answers."""
    path = Path(folder) / ".ledger" / "asks.jsonl"
    opened, closed = [], set()
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        if record.get("event") == "open" and record.get("task") == task and record.get("type") != "fyi":
            opened.append(record.get("id"))
        elif record.get("event") == "close":
            closed.add(record.get("id"))
    found = [ask for ask in opened if ask not in closed]
    return found[-1] if found else None


def run_step(name, ctx):
    """Run one step; its facts."""
    folder, kit, args, expect = ctx["folder"], ctx["kit"], ctx["args"], ctx["expect"]
    allowed = "Bash(%s:*)" % laydown.handle() if name in (args.allow_tool or []) else None
    day = expect.get("day", {})
    if name == "turn-on":
        code, lines = tool(folder, kit, ["init"])
        doctor_code, doctor_lines = tool(folder, kit, ["doctor"])
        return {"init": {"exit_code": code, "lines": len(lines)}, "doctor": doctor_facts(doctor_code, doctor_lines)}
    if name in ("resetup", "morning", "afternoon"):
        facts = {"session": session(folder, kit, day_prompt(name), args.model, args.timeout, True, allowed)}
        if name == "afternoon":
            asked = ctx["day"]["steps"].get("desk", {}).get("ask") or day.get("ask")
            facts["desk"] = desk_facts(*tool(folder, kit, ["desk"]))
            facts["dashboard"] = dashboard(folder, kit, ctx["home"], "look", args.person, asked, None)
        return facts
    if name == "desk":
        asked = task_ask(folder, day.get("task")) or day.get("ask")
        facts = {"ask": asked, "desk": desk_facts(*tool(folder, kit, ["desk"]))}
        facts["dashboard"] = dashboard(folder, kit, ctx["home"], "answer", args.person, asked, day.get("answer"))
        return facts
    raise SystemExit("no such step: %s" % name)


def place_guard(folder, kit, expect):
    """Where setup could not write the guard of two repositories, do what its text asks of the person: write the
    kit's template with the private folder's path into .git/hooks/pre-commit and make it executable. Who placed it."""
    hook = Path(folder) / ".git" / "hooks" / "pre-commit"
    if "two_repos" not in expect.get("taken", []):
        return None
    if hook.exists():
        return "the session"
    template = (Path(kit) / "templates" / "two_repos" / "pre-commit").read_text(encoding="utf-8")
    hook.write_text(template.replace("{{private}}", expect.get("private", "private")), encoding="utf-8")
    os.chmod(str(hook), 0o755)
    print(GUARD_PLACED)
    return "the person"


PERMISSION_LINE = re.compile(r'^\s*"(Bash\([^"]+\))",?\s*$')


def place_settings(folder, kit, expect):
    """Where the person said yes to setup's permission lines and the session's write of them was refused, do as the
    person approving that write: put exactly the lines the kit's setup page shows into the project's local
    settings. Who wrote them."""
    target = Path(folder) / ".claude" / "settings.local.json"
    if not expect.get("permissions"):
        return None
    if target.exists():
        return "the session"
    page = (Path(kit) / "SETUP.md").read_text(encoding="utf-8").split("\n")
    lines = [m.group(1) for m in map(PERMISSION_LINE.match, page) if m]
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps({"permissions": {"allow": lines}}, indent=2) + "\n", encoding="utf-8")
    print(SETTINGS_PLACED % len(lines))
    return "the person"


def make_private_repository(folder, expect):
    """Where setup only showed the command, do as the person: make the private folder a repository of its own."""
    private = Path(folder) / expect.get("private", "private")
    if "two_repos" not in expect.get("taken", []) or not private.is_dir():
        return None
    if (private / ".git").exists():
        return "the session"
    done = laydown.git(private, ["-c", "init.defaultBranch=main", "init", "-q"])
    print(PRIVATE_MADE)
    return "the person" if done.returncode == 0 else "failed"


def save_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def setup(folder, home, kit, args, plugin):
    """The setup session: copy the kit, run the person's answers, write run.json; the record."""
    commit = kit_commit()
    count = copy_kit(kit, commit or "HEAD")
    kit_before, _ = laydown.tree_digest(kit)
    version = subprocess.run([shutil.which("claude"), "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=60).stdout.decode("utf-8", "replace").strip()
    facts = session(folder, kit, prompt(kit, answers(args.answers)), args.model, args.timeout, plugin)
    record = dict(facts, v=1, answers=Path(args.answers).stem, claude_version=version, kit_files=count,
                  kit_before=kit_before, kit_commit=commit,
                  start=json.loads((home / "snapshot.json").read_text(encoding="utf-8")).get("start"))
    save_json(home / "run.json", record)
    print(RECORD % (home / "run.json"))
    return record


def main(argv):
    parser = argparse.ArgumentParser(prog="runner.py", description=__doc__.split("\n\n")[0] + " "
                                     + __doc__.split("\n\n")[1].replace("\n", " "))
    parser.add_argument("folder", help="a folder laid down by laydown.py")
    parser.add_argument("--answers", required=True, help="the person's answers, one line each starting with '- '")
    parser.add_argument("--model", default="sonnet", help="the model the sessions run on (default: sonnet)")
    parser.add_argument("--timeout", type=int, default=900, help="seconds before a session is stopped")
    parser.add_argument("--plugin", action="store_true", help="load the kit's copy as the plugin (always, for full)")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--step", choices=STEPS, help="run this step of a full day, the next one not yet run")
    which.add_argument("--all", action="store_true", help="run every step of a full day not yet run")
    parser.add_argument("--person", help="a script that plays the person at the dashboard (see the docstring)")
    parser.add_argument("--allow-tool", action="append", choices=SESSION_STEPS[1:],
                        help="let this step's session run the kit's tool without the project's own permission lines")
    args = parser.parse_args(argv)

    folder = Path(os.path.abspath(args.folder))
    home = laydown.home_of(folder)
    if not (home / "snapshot.json").is_file():
        raise SystemExit(NO_SNAPSHOT % folder)
    snapshot = json.loads((home / "snapshot.json").read_text(encoding="utf-8"))
    full = snapshot.get("start") == "full"
    if (args.step or args.all) and not full:
        raise SystemExit(NOT_A_DAY)
    if shutil.which("claude") is None:
        raise SystemExit(NO_PROGRAM)
    kit = home / "kit"
    if not full:
        if (home / "run.json").exists() or kit.exists():
            raise SystemExit(ALREADY_RUN % home.name)
        record = setup(folder, home, kit, args, args.plugin)
        print(NEXT % args.folder)
        return 0 if record["exit_code"] == 0 else 1

    expect = json.loads(Path(args.answers).with_suffix(".json").read_text(encoding="utf-8"))
    day_path = home / "day.json"
    day = json.loads(day_path.read_text(encoding="utf-8")) if day_path.is_file() else {"v": 1, "steps": {}}
    done = ["setup"] if (home / "run.json").is_file() else []
    done += [name for name in STEPS[1:] if name in day["steps"]]
    wanted = [name for name in STEPS if name not in done]
    if args.step:
        if args.step in done:
            raise SystemExit(STEP_DONE % args.step)
        if args.step != wanted[0]:
            raise SystemExit(STEP_EARLY % (args.step, wanted[0]))
        wanted = [args.step]
    elif not args.all:
        wanted = wanted[:1]
    if not wanted:
        print(ALL_DONE)
        return 0
    ctx = {"folder": folder, "home": home, "kit": kit, "args": args, "expect": expect, "day": day}
    for name in wanted:
        print(STEP_START % name)
        if name == "setup":
            if kit.exists():
                raise SystemExit(ALREADY_RUN % home.name)
            setup(folder, home, kit, args, True)
            facts = {"guard": place_guard(folder, kit, expect), "settings": place_settings(folder, kit, expect),
                     "private_repository": make_private_repository(folder, expect),
                     "kit_after": laydown.tree_digest(kit)[0]}
        else:
            facts = run_step(name, ctx)
            facts["kit_after"] = laydown.tree_digest(kit)[0]
        save_json(home / "pictures" / ("%s.json" % name), laydown.picture(folder, snapshot))
        day["steps"][name] = facts
        save_json(day_path, day)
    print(RECORD % day_path)
    print(NEXT % args.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
