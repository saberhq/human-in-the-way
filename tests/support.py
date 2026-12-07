"""What the tests share: where the kit is, a temporary project, the pinned clock, the fixtures and their schemas."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional

from hitw import brand, clock, config, paths

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
TOOL = ROOT / "bin" / brand.HANDLE
HOOK = ROOT / "hooks" / "run.sh"

# The demo's clock: every fixture under tests/fixtures/demo and tests/fixtures/api is true at this moment.
PINNED = "2026-03-12T15:30:00+00:00"


def fixture(*parts: str) -> Path:
    return FIXTURES.joinpath(*parts)


def load_json(*parts: str) -> Any:
    return json.loads(fixture(*parts).read_text(encoding="utf-8"))


def load_jsonl(*parts: str) -> List[dict]:
    lines = fixture(*parts).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def clean_env(**extra: str) -> Dict[str, str]:
    """A small environment for a child process: the clock pinned, nothing of the caller's Python."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/"),
        "LANG": "en_US.UTF-8",
        clock.PIN: PINNED,
    }
    env.update(extra)
    return env


def make_project(root: Path, enabled: bool = True, settings: Optional[dict] = None, ledger: bool = True) -> Path:
    """A project folder as `init` leaves it: the records folder, its ignore file and the two settings files."""
    root.mkdir(parents=True, exist_ok=True)
    if not ledger:
        return root
    folder = root / paths.LEDGER
    folder.mkdir(mode=paths.DIR_MODE)
    os.chmod(folder, paths.DIR_MODE)
    written = {
        paths.GITIGNORE: paths.GITIGNORE_TEXT,
        paths.CONFIG: config.dumps(settings if settings is not None else config.default("0.0.0")),
    }
    if enabled:
        written[paths.LOCAL] = config.dumps(config.default_local(root))
    for name, text in written.items():
        target = folder / name
        target.write_text(text, encoding="utf-8")
        os.chmod(target, paths.FILE_MODE)
    return root


def demo_key() -> str:
    """The demo's marking key, read as text from tools/make_demo.py, which writes it into the demo's turn-on."""
    tree = ast.parse((ROOT / "tools" / "make_demo.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "DEMO_KEY" for t in node.targets):
            return node.value.value
    raise AssertionError("no DEMO_KEY in tools/make_demo.py")


def copy_demo_ledger(root: Path) -> None:
    """Put the demo's record files into a project made by `make_project`, and the demo's key into its turn-on, so
    that the demo's marked lines read as the person's."""
    for name in paths.RECORDS:
        source = fixture("demo", "ledger", name)
        if source.exists():
            target = root / paths.LEDGER / name
            shutil.copyfile(source, target)
            os.chmod(target, paths.FILE_MODE)
    local = root / paths.LEDGER / paths.LOCAL
    if local.exists():
        value = json.loads(local.read_text(encoding="utf-8"))
        value[config.KEY] = demo_key()
        local.write_text(config.dumps(value), encoding="utf-8")
        os.chmod(local, paths.FILE_MODE)


def run_tool(args: List[str], cwd: Path, env: Optional[Dict[str, str]] = None, text_in: str = "") -> subprocess.CompletedProcess:
    """Run the command-line tool as a session's Bash tool would."""
    return subprocess.run(
        [str(TOOL), *args], cwd=str(cwd), env=env or clean_env(), input=text_in,
        capture_output=True, text=True, timeout=30,
    )


def run_hook(event: str, payload: Any, project: Path, env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    """Run one hook event as Claude Code would: the project as the working folder, the event's JSON on standard input."""
    child = dict(env or clean_env())
    child.setdefault("CLAUDE_PROJECT_DIR", str(project))
    child.setdefault("CLAUDE_PLUGIN_ROOT", str(ROOT))
    body = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        ["sh", str(HOOK), event], cwd=str(project), env=child, input=body,
        capture_output=True, text=True, timeout=30,
    )


class ProjectCase(unittest.TestCase):
    """A test with a temporary folder, removed afterwards. `self.tmp` is its real path."""

    def setUp(self) -> None:
        self._holder = tempfile.TemporaryDirectory()
        self.addCleanup(self._holder.cleanup)
        self.tmp = Path(self._holder.name).resolve()

    def project(self, name: str = "project", **kwargs: Any) -> Path:
        return make_project(self.tmp / name, **kwargs)


# ---------------------------------------------------------------- the schemas under tests/fixtures/schemas

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool, "null": type(None),
    "integer": int, "number": (int, float),
}


def _is(value: Any, name: str) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[name])


def check(value: Any, schema: dict, where: str = "$") -> List[str]:
    """What is wrong with `value` under a schema, as a list of plain lines; empty when nothing is.

    The schemas use a small part of JSON Schema: type, enum, const, pattern, minLength, maxLength,
    minimum, maximum, properties, required, additionalProperties, items, minItems, maxItems.
    """
    wrong: List[str] = []
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        if not any(_is(value, name) for name in names):
            return ["%s: expected %s, found %s" % (where, " or ".join(names), type(value).__name__)]
    if "const" in schema and value != schema["const"]:
        wrong.append("%s: expected %r" % (where, schema["const"]))
    if "enum" in schema and value not in schema["enum"]:
        wrong.append("%s: %r is not one of %r" % (where, value, schema["enum"]))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            wrong.append("%s: %r does not match %s" % (where, value, schema["pattern"]))
        if len(value) < schema.get("minLength", 0):
            wrong.append("%s: shorter than %d" % (where, schema["minLength"]))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            wrong.append("%s: longer than %d" % (where, schema["maxLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            wrong.append("%s: below %r" % (where, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            wrong.append("%s: above %r" % (where, schema["maximum"]))
    if isinstance(value, dict):
        known = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                wrong.append("%s: missing %r" % (where, key))
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in known:
                wrong.extend(check(item, known[key], "%s.%s" % (where, key)))
            elif extra is False:
                wrong.append("%s: unexpected %r" % (where, key))
            elif isinstance(extra, dict):
                wrong.extend(check(item, extra, "%s.%s" % (where, key)))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            wrong.append("%s: fewer than %d items" % (where, schema["minItems"]))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            wrong.append("%s: more than %d items" % (where, schema["maxItems"]))
        if "items" in schema:
            for index, item in enumerate(value):
                wrong.extend(check(item, schema["items"], "%s[%d]" % (where, index)))
    return wrong


def check_record(file_name: str, record: Any) -> List[str]:
    """What is wrong with one stored line of a record file, under tests/fixtures/schemas/records.json."""
    spec = load_json("schemas", "records.json")
    if not isinstance(record, dict):
        return ["%s: a line is not an object" % file_name]
    events = spec["files"][file_name]["events"]
    event = record.get("event")
    if event not in events:
        return ["%s: unknown event %r" % (file_name, event)]
    shape = {
        "type": "object",
        "additionalProperties": False,
        "properties": {**spec["common"], "event": {"const": event}, **events[event]},
    }
    shape["required"] = list(shape["properties"])
    return check(record, shape, "%s:%s" % (file_name, event))
