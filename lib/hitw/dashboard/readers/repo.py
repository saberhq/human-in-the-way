"""The footer's repository cells, from git run with no discovery and every route by which a repository's own files
could make it run a program, fetch or write closed; where that cannot be had, the cells are left out."""
from __future__ import annotations

import os
import re
import stat
import subprocess
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from ... import clock, store
from . import records

SECONDS = 10
MIN_VERSION = (2, 45)
EMPTY_TREE = {"sha1": "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
              "sha256": "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321"}
SUBJECT_MAX = 200
OUTPUT_MAX = 16 << 20

# Why the cells are left out. Fixed words.
NO_GIT = "no-git"
OLD_GIT = "old-git"
NO_REPOSITORY = "no-repository"
GIT_IS_A_FILE = "git-is-a-file"
NOT_YOURS = "not-yours"
BAD_FILTER = "bad-filter"
FAILED = "failed"

_VERSION = re.compile(r"git version (\d+)\.(\d+)")
_FILTER = re.compile(r"filter\.(.+)\.(clean|smudge|process)")
_SHA = re.compile(r"[0-9a-f]{4,64}")


def environment() -> Dict[str, str]:
    """The person's environment with every GIT_ variable removed, then the three that keep git quiet and local."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C"})
    return env


def _run(command: List[str]) -> Optional[bytes]:
    try:
        done = subprocess.run([*command], env=environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=SECONDS, close_fds=True, cwd="/")
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or len(done.stdout) > OUTPUT_MAX:
        return None
    return done.stdout


def version(program: str) -> Optional[Tuple[int, int, str]]:
    """git's version as (major, minor, text); None when it does not say."""
    out = _run([program, "--version"])
    found = _VERSION.search(out.decode("ascii", "replace")) if out else None
    if not found:
        return None
    return int(found.group(1)), int(found.group(2)), "%s.%s" % (found.group(1), found.group(2))


def git_folder(root: str) -> Optional[str]:
    """Why `<root>/.git` cannot be used, or None: it must be a folder of the person's, looked at without following a
    link."""
    try:
        info = os.lstat(os.path.join(root, ".git"))
    except FileNotFoundError:
        return NO_REPOSITORY
    except OSError:
        return NO_REPOSITORY
    if stat.S_ISREG(info.st_mode):
        return GIT_IS_A_FILE
    if not stat.S_ISDIR(info.st_mode):
        return NO_REPOSITORY
    if info.st_uid != os.getuid():
        return NOT_YOURS
    return None


class Git:
    """git for one repository, with the fixed arguments before every command."""

    def __init__(self, program: str, root: str):
        self.program = program
        self.root = root
        self.tree: Optional[str] = None
        self.blank: List[str] = []

    def base(self) -> List[str]:
        out = [self.program, "--git-dir=" + os.path.join(self.root, ".git"), "--work-tree=" + self.root,
               "--no-optional-locks", "--no-pager"]
        if self.tree:
            out.append("--attr-source=" + self.tree)
        for setting in ("core.fsmonitor=false", "core.hooksPath=/dev/null", "log.showSignature=false",
                        "safe.bareRepository=explicit", "protocol.ext.allow=never", "core.attributesFile=/dev/null"):
            out += ["-c", setting]
        return out

    def run(self, *args: str) -> Optional[str]:
        out = _run(self.base() + self.blank + list(args))
        return out.decode("utf-8", "replace") if out is not None else None

    def prepare(self) -> Optional[str]:
        """Find the empty tree's id for this repository's object format, and blank every filter it names; the fixed
        word when that cannot be done."""
        found = self.run("rev-parse", "--show-object-format")
        tree = EMPTY_TREE.get((found or "").strip())
        if tree is None:
            return FAILED
        self.tree = tree
        listed = _run(self.base() + ["config", "--null", "--get-regexp", r"^filter\..*\.(clean|smudge|process)$"])
        names = []
        for entry in (listed or b"").split(b"\0"):
            key = entry.split(b"\n", 1)[0].decode("utf-8", "replace")
            match = _FILTER.fullmatch(key)
            if not key:
                continue
            if match is None:
                return BAD_FILTER
            name = match.group(1)
            if "=" in name or any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
                return BAD_FILTER
            if name not in names:
                names.append(name)
        for name in names:
            for part in ("clean=", "smudge=", "process=", "required=false"):
                self.blank += ["-c", "filter.%s.%s" % (name, part)]
        return None


def cells(root: str, program: Optional[str] = None, label: str = "public") -> Tuple[Optional[dict], Optional[str],
                                                                                      Optional[str]]:
    """One repository's tree cell, its counts for 7 and 30 days and for its whole history, and the fixed word when the
    cells are left out, with git's version where it was read: (tree, why, version)."""
    program = program or store._git()
    if program is None:
        return None, NO_GIT, None
    why = git_folder(root)
    if why is not None:
        return None, why, None
    found = version(program)
    if found is None:
        return None, NO_GIT, None
    if found[:2] < MIN_VERSION:
        return None, OLD_GIT, found[2]
    git = Git(program, root)
    why = git.prepare()
    if why is not None:
        return None, why, found[2]
    status = git.run("status", "--porcelain=v1", "-z", "--ignore-submodules=all")
    if status is None:
        return None, FAILED, found[2]
    changed = new = 0
    entries = status.split("\0")
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 3:
            continue
        if entry.startswith("??"):
            new += 1
        else:
            changed += 1
            if entry[0] in "RC":
                index += 1
    branch = records.one_line(git.run("rev-parse", "--abbrev-ref", "HEAD"), 120)
    ahead = (git.run("rev-list", "--count", "@{upstream}..HEAD") or "").strip()
    now = clock.now()
    counts = {}
    for window, days in (("7d", 7), ("1m", 30), ("life", None)):
        since = [] if days is None else ["--since=" + clock.iso(now - timedelta(days=days))]
        counted = (git.run("rev-list", "--count", *since, "HEAD") or "").strip()
        counts[window] = int(counted) if counted.isdigit() else 0
    last = None
    head = git.run("log", "-1", "--no-show-signature", "--no-mailmap", "--format=%cI%x1f%h%x1f%s")
    if head:
        when, sha, subject = (head.rstrip("\n").split("\x1f") + ["", ""])[:3]
        moment = clock.parse(when)
        if moment is not None and _SHA.fullmatch(sha):
            last = {"time": clock.iso(moment), "repo": label, "sha": sha,
                    "subject": records.one_line(subject, SUBJECT_MAX) or ""}
    tree = {"branch": branch, "ahead": int(ahead) if ahead.isdigit() else None,
            "changed": changed, "new": new, "last": last, "commits": counts}
    return tree, None, found[2]


def answer(root: str, private: Optional[str] = None, program: Optional[str] = None) -> Optional[dict]:
    """The state's `repo`: None where there is no repository here; else the cells, or the fixed word saying why they
    are left out."""
    trees, why, seen = {}, None, None
    for label, folder in (("public", root), ("private", private)):
        if folder is None:
            continue
        tree, reason, found = cells(folder, program, label)
        seen = seen or found
        if tree is not None:
            trees[label] = tree
        elif label == "public":
            why = reason
    if not trees and why == NO_REPOSITORY:
        return None
    commits: Dict[str, Dict[str, int]] = {"7d": {}, "1m": {}, "life": {}}
    for label, tree in trees.items():
        for window, count in tree.pop("commits").items():
            commits[window][label] = count
    lasts = [tree["last"] for tree in trees.values() if tree["last"]]
    last = max(lasts, key=lambda one: clock.parse(one["time"])) if lasts else None
    return {"trees": trees, "commits": commits, "commits_7d": dict(commits["7d"]), "last_commit": last,
            "left_out": why, "git": seen}
