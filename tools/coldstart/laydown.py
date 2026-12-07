"""Lays a made-up starting point for a cold start down in a new folder, and snapshots it outside that folder.

Usage: python3 -I tools/coldstart/laydown.py <existing|empty|full> <new or empty folder>
Reads tools/coldstart/existing/. Writes the folder (for `existing`, its files and a git history of three commits by
a made-up author; for `full`, an empty git repository) and, beside it, <folder>.coldstart/snapshot.json: every path
with its sha256 and mode, the folders, the commit count, the head commit and `git status --porcelain`.
"""
import ast
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
STARTS = ("existing", "empty", "full")
SOURCE = HERE / "existing"
SKIP = frozenset({".DS_Store", "__pycache__"})

# Two files are kept in the kit under other names: a rules file there would be read as the kit's own, and an
# ignore file there would hide the kit's own files from git.
RENAMED = {"CLAUDE.md.txt": "CLAUDE.md", "gitignore.txt": ".gitignore"}

# The made-up history: each commit's message and the files it adds, in order.
COMMITS = [
    ("Start the thesis repository", ["README.md", ".gitignore", "CLAUDE.md", "docs/outline.md"]),
    ("Add the log loader, the peak finder and a sample of the deck log",
     ["src/load_logs.py", "src/peaks.py", "data/README.md", "data/footbridge_sample.csv"]),
    ("Notes so far, the to-do list and the spectrum script",
     ["notes/supervisor-meetings.md", "notes/sensor-placement.md", "notes/data-cleaning.md",
      "notes/damping-reading.md", "TODO.md", "src/spectrum.py"]),
]
AUTHOR_NAME = "Thesis Student"
AUTHOR_EMAIL = "student@example.org"
DATES = ["2026-02-02T09:15:00+00:00", "2026-02-09T16:40:00+00:00", "2026-02-16T18:05:00+00:00"]

# The texts a snapshot keeps whole, besides the hashes: the files a setup may add a block to, and the to-do list.
KEPT_TEXTS = ("CLAUDE.md", "AGENTS.md", ".gitignore", "TODO.md")
GIT_SECONDS = 60
FILE_MODE = 0o644

USAGE = "usage: python3 -I tools/coldstart/laydown.py <existing|empty|full> <new or empty folder>"
NOT_EMPTY = "refused: %s exists and is not an empty folder; nothing was written"
NO_PARENT = "refused: the folder that would hold %s does not exist; nothing was written"
INSIDE_KIT = "refused: the folder is inside the kit; nothing was written"
A_LINK = "refused: the starting point holds a link, which is never copied; nothing was written"
NO_GIT = "refused: git is not installed; nothing was written"
UNPLANNED = "refused: the starting point and its planned commits do not hold the same files; nothing was written"
LAID = "Laid down %s (%s): %d files, %d commits."
SNAPSHOT_AT = "Snapshot: %s"


class Refused(Exception):
    pass


# ---------------------------------------------------------------- git, cut off from this machine's settings

def git_program():
    return shutil.which("git")


def git_env(**extra):
    """An environment in which git reads no system or global settings of this machine."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
                "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
    env.update(extra)
    return env


def git(folder, args, data=None, **extra):
    """Run one git command in `folder`; the finished process, its output as bytes."""
    program = git_program()
    if program is None:
        raise Refused(NO_GIT)
    return subprocess.run([program, "-c", "core.quotepath=off", "-c", "color.ui=never"] + list(args),
                          cwd=str(folder), env=git_env(**extra), input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=GIT_SECONDS)


def git_out(folder, args, data=None):
    done = git(folder, args, data)
    return done.stdout if done.returncode == 0 else None


# ---------------------------------------------------------------- what a folder holds

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def listing(folder, skip_git=True):
    """{"files": {path: {"sha256", "mode"}}, "folders": [path]} under `folder`, every `.git/` left out."""
    folder = Path(folder)
    files, folders = {}, []
    for here, names, found in os.walk(str(folder)):
        rel = Path(here).relative_to(folder)
        if skip_git:
            names[:] = [name for name in names if name != ".git"]
        names.sort()
        for name in names:
            path = (rel / name).as_posix()
            if os.path.islink(os.path.join(here, name)):
                files[path] = {"sha256": sha256_bytes(os.readlink(os.path.join(here, name)).encode()),
                               "mode": "link"}
            else:
                folders.append(path)
        names[:] = [name for name in names if not os.path.islink(os.path.join(here, name))]
        for name in sorted(found):
            full = os.path.join(here, name)
            info = os.lstat(full)
            path = (rel / name).as_posix()
            if stat.S_ISLNK(info.st_mode):
                files[path] = {"sha256": sha256_bytes(os.readlink(full).encode()), "mode": "link"}
            else:
                with open(full, "rb") as handle:
                    files[path] = {"sha256": sha256_bytes(handle.read()), "mode": "%o" % stat.S_IMODE(info.st_mode)}
    return {"files": files, "folders": sorted(folders)}


def tree_digest(folder):
    """One sha256 over every path, hash and mode under `folder`, and the count of files."""
    files = listing(folder, skip_git=False)["files"]
    lines = "".join("%s\0%s\0%s\n" % (path, files[path]["sha256"], files[path]["mode"]) for path in sorted(files))
    return sha256_bytes(lines.encode("utf-8")), len(files)


def git_facts(folder):
    """Whether `folder` is a git repository, its commit count, head, staged paths, status lines and hooks."""
    folder = Path(folder)
    facts = {"git": (folder / ".git").exists(), "commits": 0, "head": None, "staged": [], "porcelain": [],
             "hooks": [], "hook_modes": {}}
    if not facts["git"] or git_program() is None:
        return facts
    head = git_out(folder, ["rev-parse", "--verify", "-q", "HEAD"])
    if head:
        facts["head"] = head.decode().strip()
        facts["commits"] = int(git_out(folder, ["rev-list", "--count", "HEAD"]).decode().strip())
    staged = git_out(folder, ["diff", "--cached", "--name-only", "-z"]) or b""
    facts["staged"] = sorted(name for name in staged.decode("utf-8", "replace").split("\0") if name)
    status = git_out(folder, ["status", "--porcelain=v1", "-z", "--untracked-files=all"]) or b""
    facts["porcelain"] = [line for line in status.decode("utf-8", "replace").split("\0") if line]
    hooks = folder / ".git" / "hooks"
    if hooks.is_dir():
        facts["hooks"] = sorted(name for name in os.listdir(str(hooks)) if not name.endswith(".sample"))
        facts["hook_modes"] = {name: "%o" % stat.S_IMODE(os.lstat(str(hooks / name)).st_mode)
                               for name in facts["hooks"]}
    return facts


def texts(folder, names):
    """The text of each of `names` that is a readable UTF-8 file in `folder`."""
    found = {}
    for name in names:
        path = Path(folder) / name
        if path.is_file() and not path.is_symlink():
            try:
                found[name] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
    return found


def picture(folder, before):
    """The folder now: its listing, its git facts, and the text of every file added or changed since `before`,
    the guard in `.git/hooks/` included."""
    after = listing(folder)
    after["git_facts"] = git_facts(folder)
    touched = [path for path, info in after["files"].items()
               if path not in before["files"] or before["files"][path]["sha256"] != info["sha256"]]
    touched += [".git/hooks/" + name for name in after["git_facts"]["hooks"]
                if name not in before["git_facts"].get("hooks", [])]
    after["texts"] = texts(folder, touched)
    return after


def snapshot(folder, start):
    """The before-picture of a laid-down folder: its listing, its git facts and the texts a setup may touch."""
    picture = {"v": 1, "start": start}
    picture.update(listing(folder))
    picture["git_facts"] = git_facts(folder)
    picture["texts"] = texts(folder, KEPT_TEXTS)
    return picture


def handle():
    """The kit's handle, read as text from its brand file."""
    brand = sorted((ROOT / "lib").glob("*/brand.py"))[0]
    for node in ast.parse(brand.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if any(isinstance(target, ast.Name) and target.id == "HANDLE" for target in node.targets):
                return node.value.value
    raise SystemExit("no HANDLE in %s" % brand)


# ---------------------------------------------------------------- laying down

def home_of(folder):
    """The folder beside a laid-down folder that holds its snapshot, the kit's copy and the run's record."""
    folder = Path(os.path.abspath(str(folder)))
    return folder.parent / (folder.name + ".coldstart")


def _new_or_empty(path):
    try:
        info = os.lstat(str(path))
    except FileNotFoundError:
        if not path.parent.is_dir():
            raise Refused(NO_PARENT % path.name) from None
        return False
    if not stat.S_ISDIR(info.st_mode) or os.listdir(str(path)):
        raise Refused(NOT_EMPTY % path.name)
    return True


def sources():
    """(path in the project, file in the kit) for every file of the existing starting point."""
    found = []
    for here, names, files in os.walk(str(SOURCE)):
        names[:] = sorted(name for name in names if name not in SKIP)
        for name in names + files:
            if os.path.islink(os.path.join(here, name)):
                raise Refused(A_LINK)
        rel = Path(here).relative_to(SOURCE)
        for name in sorted(files):
            if name in SKIP:
                continue
            target = RENAMED.get(name, name) if rel == Path(".") else name
            found.append(((rel / target).as_posix(), Path(here) / name))
    return sorted(found)


def _write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), FILE_MODE)
    try:
        os.fchmod(fd, FILE_MODE)
        os.write(fd, data)
    finally:
        os.close(fd)


def _commit_all(folder):
    def run(args, **extra):
        done = git(folder, args, **extra)
        if done.returncode != 0:
            raise Refused("refused: git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")[:200]))

    run(["-c", "init.defaultBranch=main", "init", "-q"])
    who = ["-c", "user.name=" + AUTHOR_NAME, "-c", "user.email=" + AUTHOR_EMAIL, "-c", "commit.gpgsign=false"]
    for (message, paths), date in zip(COMMITS, DATES):
        run(["add", "--"] + paths)
        run(who + ["commit", "-q", "--no-verify", "-m", message], GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)


def _init_only(folder):
    done = git(folder, ["-c", "init.defaultBranch=main", "init", "-q"])
    if done.returncode != 0:
        raise Refused("refused: git init failed: %s" % done.stderr.decode("utf-8", "replace")[:200])


def lay_down(start, folder):
    """Lay `start` down in `folder` and write the snapshot beside it; returns the snapshot's path."""
    if start not in STARTS:
        raise Refused(USAGE)
    folder = Path(os.path.abspath(str(folder)))
    kit = ROOT.resolve()
    real = Path(os.path.realpath(str(folder)))
    if real == kit or kit in real.parents:
        raise Refused(INSIDE_KIT)
    home = home_of(folder)
    existed = _new_or_empty(folder)
    _new_or_empty(home)
    found = sources() if start == "existing" else []
    planned = sorted(path for _message, paths in COMMITS for path in paths)
    if start == "existing" and (git_program() is None or planned != sorted(path for path, _ in found)):
        raise Refused(NO_GIT if git_program() is None else UNPLANNED)
    if start == "full" and git_program() is None:
        raise Refused(NO_GIT)
    if not existed:
        os.mkdir(str(folder), 0o755)
    for path, source in found:
        _write_new(folder / path, source.read_bytes())
    if found:
        _commit_all(folder)
    elif start == "full":
        _init_only(folder)
    home.mkdir(exist_ok=True)
    picture = snapshot(folder, start)
    target = home / "snapshot.json"
    target.write_text(json.dumps(picture, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def main(argv):
    if len(argv) != 2 or argv[0] not in STARTS:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        target = lay_down(argv[0], argv[1])
    except Refused as why:
        print(str(why), file=sys.stderr)
        return 1
    picture = json.loads(target.read_text(encoding="utf-8"))
    print(LAID % (argv[1], argv[0], len(picture["files"]), picture["git_facts"]["commits"]))
    print(SNAPSHOT_AT % target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
