"""Runs the dashboard's readers over every record of Claude Code's under a folder as a crash test, and prints counts
and the class names of what was caught: never a word, a path's part or a number from a file.

Usage: python3 tools/try_readers.py <a projects folder>. Reads every `*.jsonl` under it, no link followed, and its
settings file when the folder is named `projects`; writes nothing.
"""
import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "lib"


def main(argv) -> int:
    # The kit's package is the folder of lib/ that holds brand.py, so the tool follows a rename of the kit.
    trial = sorted(LIB.glob("*/brand.py"))[0].parent / "dashboard" / "readers" / "trial.py"
    return subprocess.run([sys.executable, "-I", str(trial)] + list(argv)).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
