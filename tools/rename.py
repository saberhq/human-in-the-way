"""Renames the kit: its name and its handle, in the files that may carry them and in the paths named after the handle.

Usage: python3 -I tools/rename.py --name NEW --handle NEW [--write]
Reads every file git would commit; without --write it only lists what it would change. With --write it rewrites
those files and moves those paths in the working tree. It never touches .git/ and never stages anything.
"""
import argparse
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import check_branding as branding  # noqa: E402
import scan_secrets as reader  # noqa: E402  (the shared git reading)

NAME_SHAPE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
HANDLE_SHAPE = re.compile(r"^[a-z][a-z0-9]*$")

BAD_NAME = "a name is lower-case letters, digits and single hyphens between them: %r is not"
BAD_HANDLE = "a handle is lower-case letters and digits, starting with a letter: %r is not"
SAME = "the new name and handle are the ones the kit already has"
TAKEN = "cannot move %s: %s already exists"
AFTER_WRITE = "git sees each move as a file removed and a file added: look at git status, then stage them"


def case_like(word, target):
    """`target` in the case of `word`: all capitals, a capital first, or as given."""
    if word.isupper():
        return target.upper()
    if word[:1].isupper():
        return target[:1].upper() + target[1:]
    return target


def replacer(old_name, old_handle, new_name, new_handle):
    """A function that rewrites a text in one pass, and the count of words it changed."""
    pattern = branding.mention_pattern(old_name, old_handle)

    def rewrite(text):
        return pattern.subn(lambda m: case_like(m.group(0), new_name if m.group(1) else new_handle), text)

    return rewrite


def plan(root, new_name, new_handle):
    """(edits, moves): edits as [(path, new text, count)], moves as [(old path, new path)], deepest first."""
    old_name, old_handle = branding.read_brand(root)
    if (old_name, old_handle) == (new_name, new_handle):
        raise ValueError(SAME)
    rewrite = replacer(old_name, old_handle, new_name, new_handle)
    files = [p for p in reader.committable_files(root) if ".git" not in Path(p).parts]
    edits = []
    for path in files:
        full = Path(root) / path
        if full.is_symlink() or not full.is_file() or branding.allowance(path, old_handle) is None:
            continue
        data = full.read_bytes()
        if reader.is_binary(data):
            continue
        text, count = rewrite(data.decode("utf-8"))
        if count:
            edits.append((path, text, count))
    nodes = set()
    for path in files:
        parts = Path(path).parts
        nodes.update(Path(*parts[:end]) for end in range(1, len(parts) + 1))
    moves = []
    for node in sorted(nodes, key=lambda n: (-len(n.parts), str(n))):
        new_last, count = rewrite(node.name)
        if count:
            moves.append((node.as_posix(), (node.parent / new_last).as_posix()))
    return edits, moves


def write(root, edits, moves):
    for old, new in moves:
        if (Path(root) / Path(old).parent / Path(new).name).exists():
            raise FileExistsError(TAKEN % (old, new))
    for path, text, _count in edits:
        full = Path(root) / path
        mode = full.stat().st_mode
        full.write_text(text, encoding="utf-8")
        os.chmod(full, mode)
    for old, new in moves:
        source = Path(root) / old
        os.rename(source, source.parent / Path(new).name)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rename the kit; a dry run unless --write is given.")
    parser.add_argument("--name", required=True, help="the new name: lower-case letters, digits and hyphens")
    parser.add_argument("--handle", required=True, help="the new handle: lower-case letters and digits")
    parser.add_argument("--write", action="store_true", help="make the changes instead of listing them")
    args = parser.parse_args(argv)
    if not NAME_SHAPE.match(args.name):
        print("rename: " + BAD_NAME % args.name, file=sys.stderr)
        return 2
    if not HANDLE_SHAPE.match(args.handle):
        print("rename: " + BAD_HANDLE % args.handle, file=sys.stderr)
        return 2
    try:
        root = reader.repo_root()
        edits, moves = plan(root, args.name, args.handle)
        if args.write:
            write(root, edits, moves)
    except reader.Skip as skip:
        print("rename: %s" % skip)
        return 1
    except (reader.GitFailed, branding.BrandError, ValueError, OSError) as problem:
        print("rename: %s" % problem, file=sys.stderr)
        return 2
    verb = ("rewrote", "moved") if args.write else ("would rewrite", "would move")
    for path, _text, count in edits:
        print("%s %s (%d)" % (verb[0], path, count))
    for old, new in moves:
        print("%s %s -> %s" % (verb[1], old, new))
    print("rename: %s %d files and %s %d paths" % (verb[0], len(edits), verb[1].split()[-1], len(moves)))
    if args.write and moves:
        print("rename: " + AFTER_WRITE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
