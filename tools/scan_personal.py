"""Finds personal details in the files git would commit, the staged files, or the whole history.

Usage: python3 -I tools/scan_personal.py [--staged | --history] [--message TEXT]
Reads tools/scan_words.txt and, when it exists, the git-ignored .scan-words.local at the repository's root; writes
nothing. Prints `path:line: list:line` for each finding, never the matched text, and exits 1 when anything is found.
With --history it also lists each author and committer once; only the private list judges those.
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import scan_secrets as reader  # noqa: E402  (the shared git reading)

GENERAL = HERE / "scan_words.txt"
PRIVATE = ".scan-words.local"
ALLOW = "allow:"

SAID_NO_PRIVATE = "%s is absent at the repository's root: the private words were not checked" % PRIVATE
SAID_TRACKED_PRIVATE = "the private word list is in the files git would commit"
SAID_IDENTITIES = "the authors and committers in the history, each once, for a person to read before a first push:"


class ListError(Exception):
    pass


def load_list(path, label):
    """The rules and the allowances of one word list: ([(where, expression)], [expression])."""
    rules, allows = [], []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        allowed = line.startswith(ALLOW)
        text = line[len(ALLOW):].strip() if allowed else line
        try:
            expression = re.compile(text, re.IGNORECASE)
        except re.error as problem:
            raise ListError("%s:%d: not a valid expression (%s)" % (label, number, problem))
        if allowed:
            allows.append(expression)
        else:
            rules.append(("%s:%d" % (label, number), expression))
    return rules, allows


def load_lists(root):
    """The general list, the private one (empty when absent), and the labels of the lists that were read."""
    general = load_list(GENERAL, "tools/" + GENERAL.name)
    used = ["tools/" + GENERAL.name]
    private = ([], [])
    if (Path(root) / PRIVATE).is_file():
        private = load_list(Path(root) / PRIVATE, PRIVATE)
        used.append(PRIVATE)
    return general, private, used


def rules_hit(line, rules, allows):
    """The rules one line breaks, after the allowed matches are taken out of it."""
    for allow in allows:
        line = allow.sub(" ", line)
    return [where for where, expression in rules if expression.search(line)]


def scan_text(label, text, rules, allows, comments_only=False):
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if comments_only and not line.lstrip().startswith("#"):
            continue
        for where in rules_hit(line, rules, allows):
            found.append("%s:%d: %s" % (label, number, where))
    return found


def scan(root, mode, message=None):
    """All findings for one mode, how many texts were read, the lists used, and the history's identities."""
    general_list, private_list, used = load_lists(root)
    rules, allows = general_list[0] + private_list[0], general_list[1] + private_list[1]
    try:
        general = GENERAL.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        general = None
    found, count, identities = [], 0, []
    for key, path, text in reader.texts(root, mode):
        count += 1
        if Path(path).name.startswith(PRIVATE):   # a copy of it under another ending too
            found.append("%s: %s" % (path, SAID_TRACKED_PRIVATE))
            continue
        hits = ["%s: in its path: %s" % (path, where) for where in rules_hit(path, rules, allows)]
        # A word list's expressions are not text; its comments are.
        hits += scan_text(path, text, rules, allows, comments_only=(path == general))
        if hits and mode == "history":
            label = reader.where_blob(root, key, path)
            hits = [label + hit[len(path):] for hit in hits]
        found.extend(hits)
    if mode == "history":
        for short, fields in reader.commits(root):
            count += 1
            # An author's address is public by nature: only the private list judges these two lines.
            for field in ("author", "committer"):
                found.extend(scan_text("commit %s %s" % (short, field), fields[field], *private_list))
                if fields[field] not in identities:
                    identities.append(fields[field])
            found.extend(scan_text("commit %s message" % short, fields["message"], rules, allows))
    if message is not None:
        found.extend(scan_text("message", message, rules, allows))
    return found, count, used, identities


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find personal details; print where, never what.")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--staged", action="store_true", help="read what is staged for the next commit")
    which.add_argument("--history", action="store_true",
                       help="read every file and message of every commit; check and list its authors and committers")
    parser.add_argument("--message", help="also read this text (a commit message about to be made)")
    args = parser.parse_args(argv)
    mode = "staged" if args.staged else "history" if args.history else "files"
    try:
        root = reader.repo_root()
        found, count, used, identities = scan(root, mode, args.message)
    except reader.Skip as skip:
        print("scan_personal: %s" % skip)
        return 0
    except (reader.GitFailed, ListError, OSError) as problem:
        print("scan_personal: %s" % problem, file=sys.stderr)
        return 2
    for line in found:
        print(line)
    if identities:
        print("scan_personal: " + SAID_IDENTITIES)
        for identity in identities:
            print("  " + identity)
    if PRIVATE not in used:
        print("scan_personal: %s" % SAID_NO_PRIVATE)
    what = {"files": "files git would commit", "staged": "staged files",
            "history": "blobs and commits in the history"}[mode]
    extra = " and one message" if args.message is not None else ""
    verdict = "%d found" % len(found) if found else "nothing found"
    print("scan_personal: read %d %s%s with %s: %s" % (count, what, extra, " and ".join(used), verdict))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
