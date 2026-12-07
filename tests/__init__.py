"""The kit's tests. Run from the repository's root:

    python3 -I -m unittest discover -s tests -t .
"""
import sys
from pathlib import Path

_LIB = str(Path(__file__).resolve().parent.parent / "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
