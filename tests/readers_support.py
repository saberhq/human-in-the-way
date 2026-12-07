"""Lays the demo down with made-up records of Claude Code's under a scratch folder, and the reading choice on."""
import json
import os
import shutil
from pathlib import Path
from unittest import mock

from hitw import config, paths, sessions, store
from hitw.dashboard import readers
from hitw.dashboard.readers import place

from . import support

MADE_UP_ROOT = "/work/street-trees"
SLUG = "-work-street-trees"
FIT = "8b2d4f60-1a3c-4d5e-8f70-9b1c2d3e4f50"
DRIFT = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
HELPER = "a41c09d2e7b85f36a"
RUNNING_HELPER = "b7e2f0a914c36d58b"


def copy_records(source: Path, target: Path, root: Path) -> None:
    """Copy a folder of made-up records, the made-up project path in them replaced by the real one."""
    for folder, _, names in os.walk(str(source)):
        for name in names:
            src = Path(folder) / name
            dst = target / src.relative_to(source)
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = src.read_bytes().replace(MADE_UP_ROOT.encode(), str(root).encode())
            dst.write_bytes(data)
    for folder, dirs, _ in os.walk(str(target)):
        os.chmod(folder, 0o700)


# The choices of the sample answer `state.reads.json`: a fixed port, a remembered sign-in, the reading on.
SAMPLE_CHOICES = {"dashboard.port": 24817, "dashboard.remember": True}


def set_choice(root: Path, on: bool = True) -> None:
    """Write the sample's choices into the project's turn-on file, the reading on or off."""
    local = root / paths.LEDGER / paths.LOCAL
    value = json.loads(local.read_text(encoding="utf-8"))
    value["choices"] = dict(SAMPLE_CHOICES)
    if on:
        value["choices"][readers.READS] = True
    local.write_text(config.dumps(value), encoding="utf-8")
    os.chmod(local, paths.FILE_MODE)


def record(root: Path, sid: str, agent: str, path: str) -> store.Result:
    with store.Ledger(root) as ledger:
        with ledger.lock():
            return sessions.record_file(ledger, sid, agent, path)


def lay(case, root: Path, choices_on: bool = True) -> Path:
    """Under `case.tmp`: Claude Code's folder `cc` with the demo's made-up records, named by CLAUDE_CONFIG_DIR, and a
    home without one, HOME set to it for the test; the demo's sessions' paths recorded. Returns the projects folder's session folder."""
    cc = case.tmp / "cc"
    copy_records(support.fixture("conversations", "demo"), cc, root)
    os.chmod(str(cc), 0o700)
    home = case.tmp / "home"
    home.mkdir(exist_ok=True)
    patch = mock.patch.dict(os.environ, {"HOME": str(home), place.CONFIG_ENV: str(cc)})
    patch.start()
    case.addCleanup(patch.stop)
    set_choice(root, True)
    folder = cc / "projects" / SLUG
    record(root, FIT, "", str(folder / (FIT + ".jsonl")))
    record(root, DRIFT, "", str(folder / (DRIFT + ".jsonl")))
    record(root, FIT, HELPER, str(folder / FIT / "subagents" / ("agent-%s.jsonl" % HELPER)))
    set_choice(root, choices_on)
    return folder


def fresh_reader(root: Path, choices_on: bool = True) -> readers.Reader:
    """A reader for this project held where the state answer finds it, without its worker thread."""
    reader = readers._reader(root)
    reader.choices = {readers.READS: True} if choices_on else {}
    reader.files, reader.usage, reader.repo, reader.repo_at = {}, None, None, None
    reader.recorded = readers.Recorded()
    return reader


def forget(root: Path) -> None:
    with readers._GUARD:
        readers._READERS.pop(os.path.realpath(str(root)), None)
