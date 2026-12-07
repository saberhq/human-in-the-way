"""The readers run over every record of Claude Code's under a folder, as a crash test: counts and the class names of
what was caught are printed, never a word, a path's part or a number from a file. Started by tools/try_readers.py."""
import os
import stat
import sys
from collections import Counter

if __name__ == "__main__" and not __package__:
    # Run by its path: the package it sits in is found from the path, so its own relative imports work.
    _HERE = os.path.dirname(os.path.realpath(__file__))
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(_HERE))))
    __package__ = os.path.basename(os.path.dirname(os.path.dirname(_HERE))) + ".dashboard.readers"

from . import place, records, usage  # noqa: E402

USAGE = "usage: python3 tools/try_readers.py <a projects folder>"
PAGES_MAX = 100000
FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
ROOT_TEXT = "/nowhere"


def _records(folder: str):
    for here, folders, names in os.walk(folder, followlinks=False):
        folders.sort()
        for name in sorted(names):
            if name.endswith(".jsonl"):
                yield os.path.join(here, name), name.startswith("agent-")


def _whole(fd: int, counts: records.Counts) -> bool:
    """Feed until the file is read to its end, as the worker would over several passes."""
    size = os.fstat(fd).st_size
    while counts.seen < size:
        before = counts.seen
        counts.feed(fd, ROOT_TEXT)
        if counts.seen == before:
            return False
    return True


def run(folder: str) -> Counter:
    tally: Counter = Counter()
    for path, helper in _records(folder):
        tally["files"] += 1
        try:
            fd = os.open(path, FLAGS)
        except OSError as error:
            tally["caught " + type(error).__name__] += 1
            continue
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                tally["not a plain file"] += 1
                continue
            counts = records.Counts(own=not helper)
            tally["read to the end" if _whole(fd, counts) else "left a last line unread"] += 1
            seen = counts.counts()
            tally["with a model"] += bool(seen["model"])
            tally["with tokens"] += bool(seen["total"])
            tally["with a title"] += bool(seen["title"])
            tally["with times"] += bool(seen["first"])
            tally["lines over the limit"] += counts.skipped_lines
            tally["file rows"] += len(counts.files)
            before = None
            for _ in range(PAGES_MAX):
                got = records.page(fd, ROOT_TEXT, before)
                tally["log pages"] += 1
                for entry in got["entries"]:
                    tally["entries " + entry["kind"]] += 1
                if got["before"] is None or got["before"] == before:
                    break
                before = got["before"]
        except Exception as error:
            tally["caught " + type(error).__name__] += 1
        finally:
            os.close(fd)
    if os.path.basename(os.path.normpath(folder)) == place.PROJECTS:
        try:
            fd = place.open_config(os.path.normpath(folder))
            try:
                tally["settings file: usage read" if usage.read(fd) else "settings file: no usage"] += 1
            finally:
                os.close(fd)
        except place.Refused as why:
            tally["settings file refused: " + why.reason] += 1
        except Exception as error:
            tally["settings file caught " + type(error).__name__] += 1
    return tally


def main(argv) -> int:
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        print(USAGE)
        return 2
    for name, count in sorted(run(os.path.abspath(argv[0])).items()):
        print("%s: %d" % (name, count))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
