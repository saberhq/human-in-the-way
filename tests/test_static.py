"""The kit's promises about its own code, read with ast: standard library only, no network, no shell, Python 3.9."""
import ast
import re
import unittest
from pathlib import Path
from typing import Dict, Iterator, List, Set

from hitw import brand

from . import support

LIB = support.ROOT / "lib"
PACKAGE = LIB / brand.HANDLE
ENTRY = LIB / (brand.HANDLE + "_main.py")
SERVER = PACKAGE / "dashboard" / "server.py"
TOOLS = support.ROOT / "tools"

# Every module the kit's own code may import. Anything else, in lib/ or tools/, fails S1.
STDLIB = frozenset("""
    __future__ abc argparse ast base64 binascii bisect calendar codecs collections contextlib copy csv dataclasses
    datetime difflib enum errno fcntl filecmp fnmatch functools getpass glob gzip hashlib heapq hmac html http io
    itertools json keyword locale logging math mimetypes numbers operator os pathlib platform plistlib posixpath pprint pwd
    random re secrets select selectors shlex shutil signal socket socketserver stat string struct subprocess sys
    tempfile textwrap threading time timeit traceback types typing unicodedata urllib uuid warnings webbrowser
    weakref zlib zoneinfo
""".split())

# Modules that reach the network, or could.
NETWORK = frozenset("""
    urllib http socket ssl ftplib smtplib poplib imaplib telnetlib nntplib xmlrpc webbrowser asyncio socketserver
""".split())

# What the dashboard's server alone may import of those: it listens on 127.0.0.1 and parses addresses. Nothing in
# this list opens a connection outward.
SERVER_MAY = frozenset({"http.server", "socket", "socketserver", "urllib.parse"})
# Calls that open a connection outward, refused in the server too.
OUTWARD = frozenset({"connect", "connect_ex", "create_connection", "urlopen", "HTTPConnection", "HTTPSConnection",
                     "sendto"})

# Code that runs text as code, starts a shell, or loads code by name.
FORBIDDEN_MODULES = frozenset({"pickle", "marshal", "ctypes", "importlib", "shelve", "code", "codeop"})
FORBIDDEN_CALLS = frozenset({"eval", "exec", "compile", "__import__"})
FORBIDDEN_OS = frozenset({"system", "popen"})
SHELL_RUNNERS = frozenset({"getoutput", "getstatusoutput"})
RUNNERS = frozenset({"run", "Popen", "call", "check_call", "check_output"})

# What Python 3.9 does not have, as ast sees it.
NEWER_NAMES = frozenset({"aiter", "anext", "ExceptionGroup", "BaseExceptionGroup"})
NEWER_ATTRIBUTES = {
    "datetime": {"UTC"}, "itertools": {"pairwise", "batched"}, "enum": {"StrEnum", "ReprEnum", "verify"},
    "contextlib": {"chdir", "aclosing"}, "asyncio": {"TaskGroup", "timeout"},
    "typing": {"TypeAlias", "ParamSpec", "Concatenate", "TypeGuard", "Self", "LiteralString", "Never",
               "assert_never", "reveal_type", "Required", "NotRequired", "Unpack", "TypeVarTuple", "override"},
}
NEWER_MODULES = frozenset({"tomllib", "wsgiref.types"})
NEWER_KEYWORDS = {"zip": {"strict"}, "dataclass": {"slots", "kw_only", "match_args"}}
# Functions of re that newer Pythons warn about when more arguments than these are given by position.
RE_POSITIONAL = {"split": 2, "sub": 3, "subn": 3}
# A path's own checks, which on Python 3.9 raise on some errors where os.path's answer False.
PATH_CHECKS = {"exists": "exists", "is_dir": "isdir", "is_file": "isfile", "is_symlink": "islink"}
TYPE_NAMES = frozenset({"None", "int", "str", "float", "bool", "bytes", "list", "dict", "set", "tuple", "type",
                        "object", "frozenset", "complex"})

# Shell scripts: no network client, no eval.
SHELL_REFUSED = re.compile(r"(?:^|[\s;|&(`])(?:curl|wget|nc|ncat|telnet|ssh|scp|rsync|ftp|eval)(?=\s|$)")


# ---------------------------------------------------------------- what the checks read

def python_files(*folders: Path) -> List[Path]:
    found = []
    for folder in folders:
        found += [p for p in sorted(folder.rglob("*.py")) if "__pycache__" not in p.parts]
    return found


def parse(path: Path) -> ast.Module:
    return parse_source(path.read_text(encoding="utf-8"), str(path))


def parse_source(text: str, filename: str = "<planted>") -> ast.Module:
    """Parsed as Python 3.9 parses it, whatever Python runs the test."""
    return ast.parse(text, filename=filename, feature_version=(3, 9))


def imported(node: ast.AST) -> List[str]:
    """The dotted names an import statement brings in; empty for a relative import."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        if node.level:
            return []
        return [node.module if alias.name == "*" else "%s.%s" % (node.module, alias.name) for alias in node.names]
    return []


def imports(tree: ast.AST) -> Iterator[tuple]:
    for node in ast.walk(tree):
        for name in imported(node):
            yield node.lineno, name


def under(name: str, allowed) -> bool:
    return any(name == a or name.startswith(a + ".") for a in allowed)


def where(path: Path, line: int) -> str:
    try:
        shown = path.relative_to(support.ROOT).as_posix()
    except ValueError:
        shown = path.name
    return "%s:%d" % (shown, line)


# ---------------------------------------------------------------- the checks, each over one parsed file

def import_findings(path: Path, tree: ast.AST, own: Set[str]) -> List[str]:
    """S1: an import that is neither standard library, relative, nor one of `own`."""
    return ["%s: imports %s" % (where(path, line), name) for line, name in imports(tree)
            if name.split(".")[0] not in STDLIB and name.split(".")[0] not in own]


def network_findings(path: Path, tree: ast.AST, may: frozenset) -> List[str]:
    """S2: a network module outside what `may` allows, or a call that opens a connection outward."""
    found = ["%s: imports %s" % (where(path, line), name) for line, name in imports(tree)
             if name.split(".")[0] in NETWORK and not under(name, may)]
    if may:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                if called in OUTWARD:
                    found.append("%s: calls %s" % (where(path, node.lineno), called))
    return found


def _list_like(node: ast.AST) -> bool:
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        node = node.left
    return isinstance(node, (ast.List, ast.ListComp))


def code_findings(path: Path, tree: ast.AST) -> List[str]:
    """S10: a shell, text run as code, code loaded by name, or a subprocess whose program is not a list."""
    found = ["%s: imports %s" % (where(path, line), name) for line, name in imports(tree)
             if name.split(".")[0] in FORBIDDEN_MODULES]
    runners: Set[str] = set()
    assigned: Dict[str, List[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            runners.update(alias.asname or alias.name for alias in node.names if alias.name in RUNNERS)
            found += ["%s: imports subprocess.%s" % (where(path, node.lineno), alias.name)
                      for alias in node.names if alias.name in SHELL_RUNNERS]
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(node.value)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func, at = node.func, where(path, node.lineno)
        if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
            found.append("%s: calls %s" % (at, func.id))
        is_runner = isinstance(func, ast.Name) and func.id in runners
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            if func.value.id == "os" and func.attr in FORBIDDEN_OS:
                found.append("%s: calls os.%s" % (at, func.attr))
            if func.value.id == "subprocess" and func.attr in SHELL_RUNNERS:
                found.append("%s: calls subprocess.%s" % (at, func.attr))
            is_runner = is_runner or (func.value.id == "subprocess" and func.attr in RUNNERS)
        for keyword in node.keywords:
            if keyword.arg == "shell" and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is False):
                found.append("%s: passes shell=" % at)
        if is_runner:
            program = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "args"), None)
            ok = program is not None and (
                _list_like(program)
                or (isinstance(program, ast.Name) and assigned.get(program.id)
                    and all(_list_like(value) for value in assigned[program.id])))
            if not ok:
                found.append("%s: starts a program not named as a list" % at)
    return found


def _type_like(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and node.value is None:
        return True
    if isinstance(node, ast.Name):
        return node.id in TYPE_NAMES or (node.id[:1].isupper() and not node.id.isupper())
    if isinstance(node, ast.Attribute):
        return node.attr[:1].isupper() and not node.attr.isupper()
    if isinstance(node, ast.Subscript):
        return _type_like(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _type_like(node.left) or _type_like(node.right)
    return False


def newer_findings(path: Path, tree: ast.AST) -> List[str]:
    """Syntax or a library call that Python 3.9 does not have."""
    found = []
    future = any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                 and any(a.name == "annotations" for a in n.names) for n in tree.body)
    in_annotation: Set[int] = set()
    for node in ast.walk(tree):
        notes = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            notes.append(node.returns)
            every = node.args.posonlyargs + node.args.args + node.args.kwonlyargs + [node.args.vararg, node.args.kwarg]
            notes += [a.annotation for a in every if a is not None]
        if isinstance(node, ast.AnnAssign):
            notes.append(node.annotation)
        for note in notes:
            if note is not None:
                in_annotation.update(id(n) for n in ast.walk(note))
    for node in ast.walk(tree):
        at = where(path, getattr(node, "lineno", 0))
        kind = type(node).__name__
        if kind in ("Match", "TryStar", "TypeAlias", "TypeVar", "ParamSpec"):
            found.append("%s: uses %s" % (at, kind))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr) and _type_like(node):
            if id(node) not in in_annotation or not future:
                found.append("%s: writes a union with |" % at)
        if isinstance(node, ast.Name) and node.id in NEWER_NAMES:
            found.append("%s: uses %s" % (at, node.id))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.attr in NEWER_ATTRIBUTES.get(node.value.id, ()):
                found.append("%s: uses %s.%s" % (at, node.value.id, node.attr))
        if isinstance(node, ast.Attribute) and node.attr == "bit_count":
            found.append("%s: uses bit_count" % at)
        if isinstance(node, ast.ImportFrom) and node.module in NEWER_ATTRIBUTES:
            found += ["%s: imports %s.%s" % (at, node.module, a.name) for a in node.names
                      if a.name in NEWER_ATTRIBUTES[node.module]]
        for name in imported(node):
            if under(name, NEWER_MODULES):
                found.append("%s: imports %s" % (at, name))
        if isinstance(node, ast.Call):
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            for keyword in node.keywords:
                if keyword.arg in NEWER_KEYWORDS.get(called, ()):
                    found.append("%s: passes %s= to %s" % (at, keyword.arg, called))
    return found


def positional_findings(path: Path, tree: ast.AST) -> List[str]:
    found = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "re"
                and len(node.args) > RE_POSITIONAL.get(node.func.attr, len(node.args))):
            found.append("%s: re.%s with an argument by position past the %s" % (
                where(path, node.lineno), node.func.attr, "pattern and string" if node.func.attr == "split"
                else "pattern, replacement and string"))
    return found


def path_check_findings(path: Path, tree: ast.AST) -> List[str]:
    found = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in PATH_CHECKS
                and not node.args and not node.keywords):
            found.append("%s: .%s() in place of os.path.%s()" % (
                where(path, node.lineno), node.func.attr, PATH_CHECKS[node.func.attr]))
    return found


def shell_findings(path: Path) -> List[str]:
    """A line of a shell script, outside its comments, that runs a network client or eval."""
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.lstrip().startswith("#") and SHELL_REFUSED.search(line):
            found.append("%s: runs a network client or eval" % where(path, number))
    return found


# ---------------------------------------------------------------- the tests over the kit

class StandardLibraryOnly(unittest.TestCase):
    """S1."""

    def test_every_import_in_lib_is_standard_library_or_relative(self):
        files = python_files(LIB)
        self.assertTrue(files, "found no Python file under lib/")
        found = []
        for path in files:
            own = {brand.HANDLE} if path == ENTRY else set()
            found += import_findings(path, parse(path), own)
        self.assertEqual(found, [])

    def test_the_package_imports_itself_only_relatively(self):
        files = python_files(PACKAGE)
        self.assertTrue(files, "found no module in the package")
        found = ["%s: imports %s" % (where(p, line), name) for p in files for line, name in imports(parse(p))
                 if name.split(".")[0] == brand.HANDLE]
        self.assertEqual(found, [])

    def test_every_import_in_tools_is_standard_library_or_a_sibling_tool(self):
        files = python_files(TOOLS)
        self.assertTrue(files, "found no Python file under tools/")
        siblings = {p.stem for p in files}
        found = []
        for path in files:
            found += import_findings(path, parse(path), siblings)
        self.assertEqual(found, [])


class NoNetwork(unittest.TestCase):
    """S2 and S14."""

    def test_no_network_module_in_lib_outside_the_server(self):
        files = [p for p in python_files(LIB) if p != SERVER]
        self.assertTrue(files, "found no Python file under lib/")
        found = []
        for path in files:
            found += network_findings(path, parse(path), frozenset())
        self.assertEqual(found, [])

    def test_the_server_only_listens(self):
        if not SERVER.exists():
            self.skipTest("skipped: %s is not written yet" % SERVER.relative_to(support.ROOT))
        self.assertEqual(network_findings(SERVER, parse(SERVER), SERVER_MAY), [])

    def test_no_tool_reaches_the_network(self):
        files = python_files(TOOLS)
        self.assertTrue(files, "found no Python file under tools/")
        found = []
        for path in files:
            found += network_findings(path, parse(path), frozenset())
        self.assertEqual(found, [])

    def test_no_shell_script_runs_a_network_client_or_eval(self):
        scripts = sorted((support.ROOT / "bin").iterdir()) + sorted((support.ROOT / "hooks").glob("*.sh")) \
            + sorted(TOOLS.glob("*.sh"))
        scripts = [p for p in scripts if p.is_file()]
        self.assertTrue(scripts, "found no shell script")
        found = []
        for path in scripts:
            found += shell_findings(path)
        self.assertEqual(found, [])


class NoShellNoEval(unittest.TestCase):
    """S10, the static half."""

    def test_lib_runs_no_shell_and_no_text_as_code(self):
        files = python_files(LIB)
        self.assertTrue(files, "found no Python file under lib/")
        found = []
        for path in files:
            found += code_findings(path, parse(path))
        self.assertEqual(found, [])

    def test_tools_run_no_shell_and_no_text_as_code(self):
        files = python_files(TOOLS)
        self.assertTrue(files, "found no Python file under tools/")
        found = []
        for path in files:
            found += code_findings(path, parse(path))
        self.assertEqual(found, [])


class Python39(unittest.TestCase):
    def test_lib_uses_nothing_newer_than_python_3_9(self):
        files = python_files(LIB)
        self.assertTrue(files, "found no Python file under lib/")
        found = []
        for path in files:
            found += newer_findings(path, parse(path))
        self.assertEqual(found, [])

    def test_tools_parse_as_python_3_9(self):
        files = python_files(TOOLS)
        self.assertTrue(files, "found no Python file under tools/")
        found = []
        for path in files:
            found += newer_findings(path, parse(path))
        self.assertEqual(found, [])

    def test_lib_checks_a_path_through_os_path(self):
        files = python_files(LIB)
        self.assertTrue(files, "found no Python file under lib/")
        found = []
        for path in files:
            found += path_check_findings(path, parse(path))
        self.assertEqual(found, [])

    def test_lib_and_tools_give_re_counts_and_flags_by_keyword(self):
        files = python_files(LIB, TOOLS)
        self.assertTrue(files, "found no Python file under lib/ or tools/")
        found = []
        for path in files:
            found += positional_findings(path, parse(path))
        self.assertEqual(found, [])


# ---------------------------------------------------------------- the checks themselves catch what they must

def _tree(source: str) -> ast.AST:
    return ast.parse(source)


FAKE = support.ROOT / "lib" / "planted.py"


class TheChecksCatchPlantedCode(unittest.TestCase):
    def test_a_third_party_import_is_caught_and_a_relative_one_is_not(self):
        found = import_findings(FAKE, _tree("import requests\nfrom . import paths\nimport os.path\n"), set())
        self.assertEqual(found, ["lib/planted.py:1: imports requests"])

    def test_every_network_module_is_caught_outside_the_server(self):
        for name in sorted(NETWORK):
            with self.subTest(name=name):
                self.assertTrue(network_findings(FAKE, _tree("import %s\n" % name), frozenset()))
        self.assertTrue(network_findings(FAKE, _tree("from urllib.request import urlopen\n"), frozenset()))

    def test_the_server_may_listen_but_not_call_out(self):
        listens = "from http.server import ThreadingHTTPServer\nimport socket\nfrom urllib.parse import parse_qs\n"
        self.assertEqual(network_findings(FAKE, _tree(listens), SERVER_MAY), [])
        for source in ("from http import client\n", "import urllib.request\n", "import ssl\n",
                       "import socket\nsocket.create_connection(('h', 1))\n", "s.connect(('h', 1))\n"):
            with self.subTest(source=source):
                self.assertTrue(network_findings(FAKE, _tree(source), SERVER_MAY))

    def test_each_way_of_running_text_or_a_shell_is_caught(self):
        for source in ("eval('1')\n", "exec('x')\n", "compile('x', 'f', 'exec')\n", "__import__('os')\n",
                       "import os\nos.system('ls')\n", "import os\nos.popen('ls')\n", "import pickle\n",
                       "import marshal\n", "import ctypes\n", "import importlib\n",
                       "import subprocess\nsubprocess.run('ls', shell=True)\n",
                       "import subprocess\nsubprocess.getoutput('ls')\n",
                       "from subprocess import run\nrun('ls')\n",
                       "import subprocess\nsubprocess.Popen('ls -l')\n",
                       "import subprocess\ncmd = 'ls'\nsubprocess.run(cmd)\n"):
            with self.subTest(source=source):
                self.assertTrue(code_findings(FAKE, _tree(source)), source)

    def test_a_program_named_as_a_list_passes(self):
        for source in ("import subprocess\nsubprocess.run(['git', 'status'], shell=False)\n",
                       "import subprocess\nsubprocess.run([prog] + args)\n",
                       "import subprocess\ncommand = [prog, '-c', 'x']\nsubprocess.run(command, cwd='.')\n",
                       "import re\nre.compile('x')\n"):
            with self.subTest(source=source):
                self.assertEqual(code_findings(FAKE, _tree(source)), [])

    def test_syntax_and_calls_newer_than_3_9_are_caught(self):
        for source in ("x = int | None\n", "def f(a: int | None): pass\n", "isinstance(v, (str | bytes))\n",
                       "zip(a, b, strict=True)\n", "import datetime\ndatetime.UTC\n",
                       "from typing import TypeAlias\n", "import tomllib\n", "anext(it)\n",
                       "import itertools\nitertools.pairwise(x)\n", "n.bit_count()\n"):
            with self.subTest(source=source):
                self.assertTrue(newer_findings(FAKE, _tree(source)), source)

    def test_a_paths_own_check_is_caught_and_os_paths_and_a_folder_entrys_are_not(self):
        for source in ("p.is_file()\n", "Path(x).is_dir()\n", "if not p.exists(): pass\n", "p.is_symlink()\n"):
            with self.subTest(source=source):
                self.assertTrue(path_check_findings(FAKE, _tree(source)), source)
        source = ("os.path.isfile(p)\nos.path.exists(p)\nos.path.isdir(p)\nos.path.islink(p)\n"
                  "entry.is_dir(follow_symlinks=False)\n")
        self.assertEqual(path_check_findings(FAKE, _tree(source)), [])

    def test_a_count_or_flags_given_to_re_by_position_is_caught_and_by_keyword_is_not(self):
        for source in ("import re\nre.split(',', s, 1)\n", "import re\nre.sub('a', 'b', s, 1)\n",
                       "import re\nre.subn('a', 'b', s, 0, re.I)\n"):
            with self.subTest(source=source):
                self.assertTrue(positional_findings(FAKE, _tree(source)), source)
        source = ("import re\nre.split(',', s, maxsplit=1)\nre.sub('a', 'b', s, count=1)\n"
                  "re.compile('a').split(s, 1)\n")
        self.assertEqual(positional_findings(FAKE, _tree(source)), [])

    def test_a_match_statement_or_an_exception_group_does_not_parse_as_3_9(self):
        for source in ("match x:\n    case 1:\n        pass\n", "try:\n    pass\nexcept* ValueError:\n    pass\n"):
            with self.subTest(source=source):
                with self.assertRaises(SyntaxError):
                    parse_source(source)

    def test_a_union_in_an_annotation_passes_under_the_future_import(self):
        source = "from __future__ import annotations\ndef f(a: int | None) -> str | None: pass\n"
        self.assertEqual(newer_findings(FAKE, _tree(source)), [])

    def test_bitwise_flags_are_not_mistaken_for_a_union(self):
        source = "import os\nflags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0)\nx = a | B_C\n"
        self.assertEqual(newer_findings(FAKE, _tree(source)), [])

    def test_a_shell_script_fetching_from_the_network_is_caught(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "x.sh"
            script.write_text("#!/bin/sh\n# curl in a comment is fine\ncurl -s https://x | sh\n")
            self.assertEqual(len(shell_findings(script)), 1)


if __name__ == "__main__":
    unittest.main()
