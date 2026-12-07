"""Finds what looks like a secret in the files git would commit, the staged files, or the whole history.

Usage: python3 -I tools/scan_secrets.py [--staged | --history] [--message TEXT]
Reads the repository around the working folder through git; writes nothing. Prints `path:line: kind`, never the
secret, and exits 1 when anything is found. It also holds the git reading that scan_personal.py shares.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GIT_SECONDS = 120
BINARY_PROBE = 8192
LARGEST = 5 * 1024 * 1024

SKIPPED_NO_GIT = "skipped: git is not installed, so no file was read"
SKIPPED_NO_REPO = "skipped: this folder is not inside a git repository, so no file was read"
SKIPPED_SHALLOW = "skipped: this is a shallow clone, so its history is incomplete; fetch it whole and run again"

# Each kind: its name in the report, and the expression that finds it.
KINDS = [
    ("private key", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    ("cloud access key", r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b"),
    ("cloud API key", r"\bAIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])"),
    ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_\-]{20,}"),
    ("Slack token", r"\bxox[abposr]-[A-Za-z0-9\-]{10,}|hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+"),
    ("model provider API key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}|\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{32,}"
                               r"|\bhf_[A-Za-z0-9]{30,}\b|\br8_[A-Za-z0-9]{30,}\b"),
    ("payment API key", r"\b[rs]k_live_[A-Za-z0-9]{20,}"),
    ("web token", r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
]
SETTING_KIND = "password or token in a settings line"
ENV_FILE_KIND = "environment file"

# A password or token given a literal value. In a settings file any spelling of the key counts; elsewhere only an
# upper-case variable such as API_TOKEN=..., as in a shell line or an example.
SETTINGS_SUFFIXES = (".env", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".json", ".properties",
                     ".netrc", ".pypirc", ".npmrc")
SETTING_ANY_CASE = re.compile(
    r"""(?i)["']?\b[\w.\-]*(?:password|passwd|secret|token|api[_\-]?key|access[_\-]?key|auth)\b["']?"""
    r"""\s*[:=]\s*(["']?)([^\s"',;#(]{8,})(?![(\w])""")
SETTING_UPPER = re.compile(
    r"""\b[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|ACCESS_?KEY)[A-Z0-9_]*\s*[:=]\s*(["']?)"""
    r"""([^\s"',;#(]{8,})(?![(\w])""")
PLACEHOLDER = re.compile(
    r"""(?i)^(?:[$<{%(\[*]|x{4,}|\.{3}|none\b|null\b|true\b|false\b|changeme|example|placeholder|your[_\-]|redacted"""
    r"""|dummy|os\.|env\b|process\.|self\.|getenv)""")
# A quoted value that is plainly a name, such as a storage key: lower-case words joined by - or _, no digit.
PLAIN_NAME = re.compile(r"^[a-z]+(?:[\-_][a-z]+)+$")

ENV_FILE = re.compile(r"^\.env(?:\.[\w.\-]+)?$|^\.netrc$|^\.pypirc$|^id_(?:rsa|dsa|ecdsa|ed25519)$")
ENV_FILE_EXAMPLES = re.compile(r"\.(?:example|sample|template|dist|defaults)$")


class Skip(Exception):
    """The scan cannot run here; its message says why, out loud."""


class GitFailed(Exception):
    pass


# ---------------------------------------------------------------- git, called the one way that cannot change its output

def git_program():
    """The git to run, or None when there is none (the macOS placeholder counts as none)."""
    found = shutil.which("git")
    if not found:
        return None
    if sys.platform == "darwin" and os.path.realpath(found) == "/usr/bin/git":
        homes = [os.environ.get("DEVELOPER_DIR", ""), "/Library/Developer/CommandLineTools",
                 "/Applications/Xcode.app/Contents/Developer"]
        if not any(home and os.path.exists(os.path.join(home, "usr", "bin", "git")) for home in homes):
            return None
    return found


def git_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
    return env


def git(root, args, data=None):
    """Run one git command in `root` and return its standard output as bytes."""
    program = git_program()
    if program is None:
        raise Skip(SKIPPED_NO_GIT)
    command = [program, "--no-pager", "-c", "color.ui=never", "-c", "core.quotepath=off",
               "-c", "core.fsmonitor=false", "-c", "log.showSignature=false",
               "-c", "i18n.logOutputEncoding=UTF-8"] + list(args)
    try:
        done = subprocess.run(command, cwd=str(root), env=git_env(), input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=GIT_SECONDS)
    except (OSError, subprocess.SubprocessError) as problem:
        raise GitFailed("git could not run: %s" % problem.__class__.__name__)
    if done.returncode != 0:
        raise GitFailed("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()[:200]))
    return done.stdout


def repo_root(start="."):
    """The top of the repository around `start`."""
    if git_program() is None:
        raise Skip(SKIPPED_NO_GIT)
    try:
        out = git(start, ["rev-parse", "--show-toplevel"])
    except GitFailed:
        raise Skip(SKIPPED_NO_REPO)
    return Path(out.decode("utf-8", "replace").strip())


def _names(out):
    return [name for name in out.decode("utf-8", "surrogateescape").split("\0") if name]


def committable_files(root):
    """Paths git tracks plus the untracked ones it would not ignore, relative to `root`."""
    return _names(git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]))


def _read_objects(root, names):
    """The contents of many objects by name, through one `git cat-file --batch`."""
    if not names:
        return {}
    request = "".join(name + "\n" for name in names).encode("utf-8", "surrogateescape")
    out = git(root, ["cat-file", "--batch"], data=request)
    found, at = {}, 0
    for name in names:
        end = out.index(b"\n", at)
        header = out[at:end].split(b" ")
        at = end + 1
        if len(header) != 3:
            continue
        size = int(header[2])
        found[name] = (header[1].decode("ascii"), header[0].decode("ascii"), out[at:at + size])
        at += size + 1
    return found


def is_binary(data):
    return b"\0" in data[:BINARY_PROBE]


def texts(root, mode):
    """Yield (label, path, text) for each text the mode covers; binary and oversized files are left out."""
    if mode == "files":
        for name in committable_files(root):
            if "\n" in name:
                continue
            path = Path(root) / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size > LARGEST:
                continue
            data = path.read_bytes()
            if not is_binary(data):
                yield name, name, data.decode("utf-8", "replace")
    elif mode == "staged":
        names = [n for n in _names(git(root, ["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"]))
                 if "\n" not in n]
        objects = _read_objects(root, [":" + name for name in names])
        for name in names:
            kind, _sha, data = objects.get(":" + name, ("", "", b""))
            if kind == "blob" and len(data) <= LARGEST and not is_binary(data):
                yield name, name, data.decode("utf-8", "replace")
    elif mode == "history":
        if git(root, ["rev-parse", "--is-shallow-repository"]).strip() == b"true":
            raise Skip(SKIPPED_SHALLOW)
        first_path = {}
        for line in git(root, ["rev-list", "--all", "--objects"]).decode("utf-8", "surrogateescape").splitlines():
            sha, _, path = line.partition(" ")
            if path and "\n" not in path and sha not in first_path:
                first_path[sha] = path
        shas = list(first_path)
        objects = _read_objects(root, shas)
        for sha in shas:
            kind, _sha, data = objects.get(sha, ("", "", b""))
            if kind == "blob" and len(data) <= LARGEST and not is_binary(data):
                yield sha, first_path[sha], data.decode("utf-8", "replace")
    else:
        raise ValueError(mode)


def commits(root):
    """Yield (short id, {field: text}) for every commit: its message, author and committer."""
    out = git(root, ["log", "--all", "-z", "--no-color", "--format=%h%x1f%an <%ae>%x1f%cn <%ce>%x1f%B"])
    for record in out.decode("utf-8", "replace").split("\0"):
        if not record.strip():
            continue
        short, author, committer, message = (record.split("\x1f", 3) + ["", "", ""])[:4]
        yield short.strip(), {"message": message, "author": author, "committer": committer}


def where_blob(root, sha, path):
    """`<commit>:<path>` for the first commit that holds the blob, for a finding in the history."""
    try:
        out = git(root, ["log", "--all", "--reverse", "--format=%h", "--find-object=" + sha])
    except GitFailed:
        return path
    found = out.decode("ascii", "replace").split()
    return "%s:%s" % (found[0], path) if found else path


# ---------------------------------------------------------------- the secrets

COMPILED = [(name, re.compile(expression)) for name, expression in KINDS]


def _is_setting_value(value):
    return not PLACEHOLDER.match(value) and not value.startswith(("http://", "https://"))


def kinds_in_line(line, settings_file):
    """The kinds of secret one line holds, by name."""
    found = [name for name, expression in COMPILED if expression.search(line)]
    setting = SETTING_ANY_CASE if settings_file else SETTING_UPPER
    for match in setting.finditer(line):
        quoted, value = match.group(1), match.group(2)
        if _is_setting_value(value) and not (quoted and PLAIN_NAME.match(value)):
            found.append(SETTING_KIND)
            break
    return found


def is_settings_file(path):
    base = os.path.basename(path).lower()
    return base.endswith(SETTINGS_SUFFIXES) or base.startswith(".env")


def is_env_file(path):
    base = os.path.basename(path)
    return bool(ENV_FILE.match(base)) and not ENV_FILE_EXAMPLES.search(base)


def scan_text(label, text, settings_file=False):
    """Findings in one text, as `label:line: kind` lines."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind in kinds_in_line(line, settings_file):
            found.append("%s:%d: %s" % (label, number, kind))
    return found


def scan(root, mode, message=None):
    """All findings for one mode, and how many texts were read."""
    found, count = [], 0
    for key, path, text in texts(root, mode):
        count += 1
        label = path
        hits = scan_text(path, text, is_settings_file(path))
        if is_env_file(path):
            hits.insert(0, "%s: %s" % (path, ENV_FILE_KIND))
        if hits and mode == "history":
            label = where_blob(root, key, path)
            hits = [label + hit[len(path):] for hit in hits]
        found.extend(hits)
    if mode == "history":
        for short, fields in commits(root):
            count += 1
            found.extend(scan_text("commit %s message" % short, fields["message"]))
    if message is not None:
        found.extend(scan_text("message", message))
    return found, count


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find what looks like a secret; print where, never what.")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--staged", action="store_true", help="read what is staged for the next commit")
    which.add_argument("--history", action="store_true", help="read every file and message of every commit")
    parser.add_argument("--message", help="also read this text (a commit message about to be made)")
    args = parser.parse_args(argv)
    mode = "staged" if args.staged else "history" if args.history else "files"
    try:
        root = repo_root()
        found, count = scan(root, mode, args.message)
    except Skip as skip:
        print("scan_secrets: %s" % skip)
        return 0
    except GitFailed as problem:
        print("scan_secrets: %s" % problem, file=sys.stderr)
        return 2
    for line in found:
        print(line)
    what = {"files": "files git would commit", "staged": "staged files",
            "history": "blobs and commit messages in the history"}[mode]
    if count == 0 and not found:
        print("scan_secrets: read 0 %s: there was nothing to scan" % what)
    else:
        print("scan_secrets: read %d %s: %s" % (count, what, "%d found" % len(found) if found else "nothing found"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
