"""Fails when the kit's name or handle appears outside the few places that must carry it.

Usage: python3 -I tools/check_branding.py
Reads the name and the handle from lib/<handle>/brand.py without importing it, then every file git would commit;
writes nothing. Prints `path:line: the name|the handle` for each mention outside the allow-list and exits 1.
"""
import ast
import fnmatch
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import scan_secrets as reader  # noqa: E402  (the shared git reading)

# Where a mention is allowed in the whole file. `{handle}` stands for the current handle.
WHOLE_FILES = [
    ("lib/{handle}/brand.py", "the one place the name and the handle are set"),
    ("lib/{handle}_main.py", "the entry file runs before the package can be imported, so it names the package"),
    ("bin/{handle}", "the tool's launcher is named after the handle and says it in its messages"),
    ("hooks/run.sh", "the hook's launcher starts the entry file by its path"),
    (".claude-plugin/plugin.json", "the manifest carries the plugin's name and its address"),
    (".claude-plugin/marketplace.json", "the catalogue carries the plugin's name"),
    ("README.md", "a page: it names the kit and its commands"),
    ("SETUP.md", "a page: it names the kit and its commands"),
    ("SECURITY.md", "a page: it names the kit and its commands"),
    ("CHANGELOG.md", "a page: it names the kit and its commands"),
    ("CONTRIBUTING.md", "a page: it names the kit and its commands"),
    ("docs/*", "pages: they name the kit and its commands"),
    ("AGENTS.md", "a page for agents: it names the kit and its commands"),
    ("llms.txt", "the index for agents carries the kit's name and address"),
    ("CITATION.cff", "the citation carries the kit's name and address"),
    (".github/ISSUE_TEMPLATE/*", "the issue forms name the tool's commands and the repository's address"),
    ("skills/*", "a skill tells a session which command to type"),
    ("agents/*", "a helper's role tells it which command to type"),
    ("templates/*", "the text the interview writes into a project names the commands"),
    ("pieces/*", "a piece's description names the files and commands it adds"),
    ("demo/*", "the made-up project uses the tool as a reader's project would"),
    ("tests/fixtures/*", "fixtures stand for a reader's project and for the tool's own answers"),
]

# Where only some mentions of the handle are allowed, line by line.
LINE_RULES = [
    ("tests/*.py", [
        r"\bimport {handle}\b",                  # the tests import the package
        r"\bfrom {handle}(?:\.\w+)* import\b",
        r"\b{handle}\.\w",                       # an attribute of the package, such as its version
        r"""["']{handle}["']""",                 # the package's folder or module name
        r"\b{handle}_main\b",                    # the entry file's name
        r"\b{handle} [a-z]",                     # a command line as a person types it, or as a page shows it
    ], "a test imports the package, names its folder, or types the tool's command"),
]

# Paths that may carry the handle in their names.
PATHS = ["lib/{handle}/*", "lib/{handle}_main.py", "bin/{handle}"]

NO_FILES = "found no file to check: run it from inside the kit's repository"


class BrandError(Exception):
    pass


def read_brand(root):
    """(NAME, HANDLE) from the one lib/*/brand.py, read as text."""
    found = sorted(Path(root).glob("lib/*/brand.py"))
    if len(found) != 1:
        raise BrandError("expected one lib/<handle>/brand.py, found %d" % len(found))
    values = {}
    for node in ast.parse(found[0].read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    values[target.id] = node.value.value
    if not values.get("NAME") or not values.get("HANDLE"):
        raise BrandError("%s does not set NAME and HANDLE as plain strings" % found[0].relative_to(root))
    return values["NAME"], values["HANDLE"]


def mention_pattern(name, handle):
    """One expression that finds either word, ignoring case: group 1 the name, group 2 the handle."""
    return re.compile(r"(?<![A-Za-z0-9\-])(%s)(?![A-Za-z0-9\-])|(?<![A-Za-z0-9])(%s)(?![A-Za-z0-9])"
                      % (re.escape(name), re.escape(handle)), re.IGNORECASE)


def _fill(pattern, handle):
    return pattern.replace("{handle}", handle)


def allowance(path, handle):
    """'whole' when any mention is allowed in the file, a list of expressions when some are, None when none are."""
    for pattern, _reason in WHOLE_FILES:
        if fnmatch.fnmatchcase(path, _fill(pattern, handle)):
            return "whole"
    for pattern, expressions, _reason in LINE_RULES:
        if fnmatch.fnmatchcase(path, _fill(pattern, handle)):
            return [re.compile(_fill(e, re.escape(handle)), re.IGNORECASE) for e in expressions]
    return None


def path_allowed(path, handle):
    return any(fnmatch.fnmatchcase(path, _fill(pattern, handle)) for pattern in PATHS)


def findings_in(path, text, name, handle):
    """Mentions in one file that its allowance does not cover, as `path:line: what` lines."""
    allowed = allowance(path, handle)
    if allowed == "whole":
        return []
    pattern = mention_pattern(name, handle)
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        covered = []
        for expression in allowed or []:
            covered += [match.span() for match in expression.finditer(line)]
        for match in pattern.finditer(line):
            if match.group(2) and any(start <= match.start() < end for start, end in covered):
                continue
            found.append("%s:%d: %s" % (path, number, "the name" if match.group(1) else "the handle"))
    return found


def check(root):
    """All findings, and how many files were read."""
    name, handle = read_brand(root)
    pattern = mention_pattern(name, handle)
    found, count = [], 0
    for path in reader.committable_files(root):
        if pattern.search(path) and not path_allowed(path, handle):
            found.append("%s: the handle or the name is in its path" % path)
        full = Path(root) / path
        if full.is_symlink() or not full.is_file():
            continue
        data = full.read_bytes()
        count += 1
        if reader.is_binary(data):
            continue
        found += findings_in(path, data.decode("utf-8", "replace"), name, handle)
    return found, count


def main(argv=None):
    if argv:
        print("usage: python3 -I tools/check_branding.py", file=sys.stderr)
        return 2
    try:
        root = reader.repo_root()
        found, count = check(root)
    except reader.Skip as skip:
        print("check_branding: %s" % skip)
        return 0
    except (reader.GitFailed, BrandError, OSError, SyntaxError) as problem:
        print("check_branding: %s" % problem, file=sys.stderr)
        return 2
    if count == 0:
        print("check_branding: %s" % NO_FILES)
        return 1
    for line in found:
        print(line)
    print("check_branding: read %d files: %s" % (count, "%d found" % len(found) if found else "nothing found"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
