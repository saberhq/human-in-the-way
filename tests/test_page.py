"""The dashboard's page: its files keep the page's rules, and its scripts draw the fixtures in a stand-in document.

Each `tests/page/check_<name>.js` is one world: its first line, `// world: <script> <script> …`, names the scripts
of `static/` it runs on, in order; a name `page/<file>` is a file of `tests/page/` run in its place. Run alone as `python3 -I tests/test_page.py --script` to print the combined
script that the JavaScript engine runs.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
PAGE_TESTS = ROOT / "tests" / "page"
API = ROOT / "tests" / "fixtures" / "api"
JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")

SCRIPTS = ("kit.js", "core.js", "reader.js", "dbview.js", "docview.js", "home.js", "tasks.js", "ideas.js",
           "docs.js", "lookup.js", "settings.js", "start.js")
SHEETS = ("accents.css", "board.css", "dbview.css", "docview.css", "settings.css")
# Files the page names that the next packages write; until then the page loads and draws its frame without them.
PENDING = ()
FONTS = ("Geist-Regular.woff2", "Geist-Medium.woff2", "Geist-SemiBold.woff2", "GeistMono-Regular.woff2",
         "GeistMono-Medium.woff2")
READER = "reader.js"
FETCHER = "kit.js"
SERVED = re.compile(r"\.(?:html|js|css|svg|png|woff2)$")

FORBIDDEN_JS = re.compile(r"document\s*\.\s*write|\beval\s*\(|\bnew\s+Function\b|\bFunction\s*\(|"
                          r"set(?:Timeout|Interval)\s*\(\s*[\"'`]|javascript:|insertAdjacentHTML|outerHTML\s*=")
OUTSIDE = re.compile(r"https?:|[\"'(=]\s*//[^/\s]|@import", re.IGNORECASE)
SHEET_URL = re.compile(r"url\(\s*[\"']?([^\"')]*)")
MARKUP_STYLE = re.compile(r"<[a-zA-Z][^<>`]*\sstyle\s*=", re.IGNORECASE)
MARKUP_HANDLER = re.compile(r"<[a-zA-Z][^<>`]*\son[a-z]+\s*=", re.IGNORECASE)
MARKUP_TAG = re.compile(r"[\"'`][^\"'`]*<(?:script|style|iframe)\b", re.IGNORECASE)
NETWORK = re.compile(r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|\bWebSocket\b|\bEventSource\b")
SERVER_HTML = re.compile(r"\.html\b(?!\s*\()")
STORAGE_KEY = re.compile(r"localStorage\.(?:get|set|remove)Item\(\s*([^,)]+)")
WORLD = re.compile(r"^// world:((?:\s+(?:page/)?[\w.-]+\.js)+)\s*$")
LITERAL = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`")
# node has no `print`: the checks' lines go to its console instead.
PRINT = 'var print = typeof print === "function" ? print : function (line) { console.log(String(line)); };\n'
RUN_WORLDS = """
var PAGE_DONE = PAGE_WORLDS.reduce(function (done, world) {
  return done.then(function (failed) {
    return Promise.resolve().then(world).then(function (more) { return failed + more; }, function (error) {
      (typeof print === "function" ? print : console.log)("FAIL  a world of checks stopped: " + error);
      return failed + 1;
    });
  });
}, Promise.resolve(0));
"""


def static_folder() -> Path:
    found = sorted(ROOT.glob("lib/*/dashboard/static"))
    if len(found) != 1:
        raise AssertionError("expected one lib/<package>/dashboard/static, found %d" % len(found))
    return found[0]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def page() -> str:
    return read(static_folder() / "index.html")


def scripts() -> List[Path]:
    found = sorted(static_folder().glob("*.js"))
    if not found:
        raise AssertionError("found no script in static/")
    return found


def sheets() -> List[Path]:
    found = sorted(static_folder().glob("*.css"))
    if not found:
        raise AssertionError("found no sheet in static/")
    return found


def worlds() -> List[Tuple[Tuple[str, ...], str]]:
    """Each file of checks with the scripts its first line names."""
    found = []
    for path in sorted(PAGE_TESTS.glob("check_*.js")):
        first = read(path).splitlines()[0]
        match = WORLD.match(first)
        if not match:
            raise AssertionError("%s does not open with a `// world:` line" % path.name)
        found.append((tuple(match.group(1).split()), path.name))
    if not found:
        raise AssertionError("found no file of checks under %s" % PAGE_TESTS)
    return found


def source(name: str) -> Path:
    """A world's script: a file of static/, or of tests/page/ when named `page/<file>`."""
    return PAGE_TESTS / name[5:] if name.startswith("page/") else static_folder() / name


def ready_worlds() -> List[Tuple[Tuple[str, ...], str]]:
    """The worlds whose scripts all exist; a world waiting on a script still to come runs once it lands."""
    return [(names, checks) for names, checks in worlds() if all(source(n).is_file() for n in names)]


def world(names, checks: str) -> str:
    """One function that builds a fresh stand-in document, runs the scripts in it, and returns the checks' promise."""
    body = [read(PAGE_TESTS / "dom.js")] + [read(source(name)) for name in names]
    body.append(read(PAGE_TESTS / checks))
    return "function () {\n%s\nreturn PAGE_DONE;\n}" % "\n".join(body)


def build_script() -> str:
    """FIXTURES and the page, then each world in turn, then the promise of all their checks, as one script."""
    fixtures = {path.name: json.loads(read(path)) for path in sorted(API.glob("*.json"))}
    if not fixtures:
        raise AssertionError("found no fixture under %s" % API)
    all_worlds = ",\n".join(world(names, checks) for names, checks in ready_worlds())
    return "%svar FIXTURES = %s;\nvar PAGE_HTML = %s;\nvar PAGE_WORLDS = [\n%s\n];\n%s" % (
        PRINT, json.dumps(fixtures, ensure_ascii=False), json.dumps(page(), ensure_ascii=False), all_worlds, RUN_WORLDS)


def engine() -> List[str]:
    node = shutil.which("node")
    if node:
        return [node]
    if JSC.exists():
        return [str(JSC)]
    return []


def literals(source: str) -> List[str]:
    return [next(group for group in match.groups() if group is not None) for match in LITERAL.finditer(source)]


class ThePageFiles(unittest.TestCase):
    def setUp(self):
        self.static = static_folder()

    def test_the_page_loads_its_scripts_in_order_deferred_and_its_three_sheets(self):
        html = page()
        loaded = re.findall(r'<script\b[^>]*\bsrc="/static/([\w.-]+)"', html)
        self.assertEqual(tuple(loaded), SCRIPTS)
        self.assertEqual(len(re.findall(r"<script\b[^>]*\bdefer\b", html)), len(SCRIPTS))
        named = re.findall(r'<link rel="stylesheet" href="/static/([\w.-]+)">', html)
        self.assertEqual(tuple(named), SHEETS)

    def test_every_script_and_sheet_the_page_names_exists_or_is_still_to_come(self):
        named = re.findall(r'(?:src|href)="/static/([\w./-]+)"', page())
        self.assertTrue(named, "the page names no file")
        missing = [name for name in named if not (self.static / name).is_file()]
        self.assertEqual([name for name in missing if name not in PENDING], [])

    def test_every_file_the_server_serves_is_named_by_the_page_a_sheet_or_the_sign_in(self):
        signing_in = read(static_folder().parent / "server.py")  # the sign-in page it writes names auth.js
        names = page() + "".join(read(path) for path in sheets()) + signing_in
        served = [path.relative_to(self.static).as_posix() for path in self.static.rglob("*")
                  if path.is_file() and SERVED.search(path.name) and path.name != "index.html"]
        self.assertTrue(served, "found no served file")
        self.assertEqual([name for name in served if name not in names], [])

    def test_the_fonts_and_their_licence_sit_in_fonts_and_the_sheet_names_each_once(self):
        css = read(self.static / "board.css")
        for name in FONTS:
            with self.subTest(font=name):
                self.assertTrue((self.static / "fonts" / name).is_file())
                self.assertEqual(len(re.findall(r'url\("fonts/%s"\) format\("woff2"\)' % re.escape(name), css)), 1)
        self.assertTrue((self.static / "fonts" / "OFL.txt").is_file())
        self.assertLess(css.index("@font-face"), css.index(":root"))

    def test_no_script_runs_text_writes_the_document_or_holds_a_script_address(self):
        found = []
        for path in scripts():
            for number, line in enumerate(read(path).splitlines(), 1):
                if FORBIDDEN_JS.search(line):
                    found.append("%s:%d" % (path.name, number))
        self.assertEqual(found, [])

    def test_the_check_catches_each_forbidden_call(self):
        for line in ("el.outerHTML = x;", "el.insertAdjacentHTML('a', x);", "document.write(x);", "eval(x);",
                     "new Function('x');", "setTimeout('x()', 1);", "setInterval(`x`, 1);", "a.href = 'javascript:x';"):
            with self.subTest(line=line):
                self.assertTrue(FORBIDDEN_JS.search(line))
        self.assertIsNone(FORBIDDEN_JS.search("el.textContent = x; window.setTimeout(run, 5000); evaluate(x);"))

    def test_nothing_is_loaded_from_outside_the_server(self):
        found = []
        for path in [self.static / "index.html"] + scripts() + sheets():
            for number, line in enumerate(read(path).splitlines(), 1):
                if OUTSIDE.search(line):
                    found.append("%s:%d: %s" % (path.name, number, line.strip()[:80]))
        self.assertEqual(found, [])

    def test_a_sheet_names_only_files_of_its_own_folder(self):
        urls = [url for path in sheets() for url in SHEET_URL.findall(strip_comments(read(path)))]
        self.assertTrue(urls, "found no url() in the sheets")
        self.assertEqual([url for url in urls if re.match(r"[a-z]+:|/", url, re.IGNORECASE)], [])

    def test_the_html_has_no_inline_script_style_or_handler(self):
        html = page()
        tags = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, flags=re.DOTALL | re.IGNORECASE)
        self.assertTrue(tags, "found no script tag")
        for attributes, body in tags:
            with self.subTest(script=attributes):
                self.assertRegex(attributes, r'\bsrc="/static/[\w.-]+\.js"')
                self.assertEqual(body.strip(), "")
        self.assertEqual(len(re.findall(r"<script\b", html, flags=re.IGNORECASE)), len(tags))
        self.assertNotRegex(html, r"(?i)\sstyle\s*=")
        self.assertNotRegex(html, r"(?i)<style\b")
        self.assertNotRegex(html, r"(?i)\son[a-z]+\s*=")
        self.assertNotRegex(html, r"(?i)javascript:")

    def test_no_markup_string_in_a_script_carries_a_style_a_handler_or_a_script(self):
        found = []
        for path in scripts():
            for number, line in enumerate(read(path).splitlines(), 1):
                if MARKUP_STYLE.search(line) or MARKUP_HANDLER.search(line) or MARKUP_TAG.search(line):
                    found.append("%s:%d" % (path.name, number))
        self.assertEqual(found, [])

    def test_the_markup_checks_catch_what_the_policy_would_drop(self):
        for line in ('`<i style="width:${w}%">`', "'<b onclick=\"x()\">'", '"<span class=a style=\'x\'>"',
                     "'<style>p{}</style>'", '`<script src="x">`'):
            with self.subTest(line=line):
                self.assertTrue(MARKUP_STYLE.search(line) or MARKUP_HANDLER.search(line) or MARKUP_TAG.search(line))
        self.assertFalse(MARKUP_STYLE.search("el.style.left = x + 'px';"))

    def test_only_kit_js_reaches_the_network(self):
        found = {path.name: len(NETWORK.findall(read(path))) for path in scripts()}
        self.assertEqual({name: n for name, n in found.items() if n}, {FETCHER: 1})

    def test_server_html_enters_only_through_the_reader(self):
        lines = [read(path).splitlines() for path in scripts()]
        self.assertTrue(lines)
        found = []
        for path in scripts():
            if path.name == READER:
                continue
            for number, line in enumerate(read(path).splitlines(), 1):
                if SERVER_HTML.search(line) and "App.reader(" not in line:
                    found.append("%s:%d" % (path.name, number))
        self.assertEqual(found, [])
        reader = [line for line in read(self.static / READER).splitlines() if "innerHTML" in line]
        self.assertEqual([line.strip() for line in reader], ["container.innerHTML = html;"])

    def test_no_file_of_the_page_uses_the_rendered_files_id_prefix(self):
        found = []
        for path in [self.static / "index.html"] + sheets() + [p for p in scripts() if p.name != READER]:
            if re.search(r"(?<![\w-])md-", read(path)):
                found.append(path.name)
        self.assertEqual(found, [])

    def test_every_key_the_dashboard_keeps_starts_with_the_kit_prefix(self):
        keys = []
        for path in scripts():
            if path.name in ("auth.js", FETCHER):
                continue
            keys += [(path.name, key.strip()) for key in STORAGE_KEY.findall(read(path))]
        self.assertTrue(keys, "found no stored key")
        self.assertEqual([k for k in keys if not re.match(r"(?:KIT_KEY\b|FOLD_KEY\b)", k[1])], [])

    def test_both_themes_define_the_same_colours(self):
        css = strip_comments(read(self.static / "board.css"))
        light = re.search(r":root\{([^}]*)\}", css)
        dark = re.search(r'\[data-theme="dark"\]\{([^}]*)\}', css)
        self.assertIsNotNone(light)
        self.assertIsNotNone(dark)
        names = lambda block: set(re.findall(r"(--[\w-]+)\s*:", block))
        self.assertTrue(names(dark.group(1)))
        self.assertLessEqual(names(dark.group(1)), names(light.group(1)))

    def test_no_sentence_a_person_reads_calls_the_dashboard_the_page_or_the_board(self):
        found = []
        own = [self.static / name for name in ("kit.js", "core.js", "start.js")]
        for path in own + [self.static / "index.html"]:
            source = read(path)
            words = literals(source) if path.suffix == ".js" else re.findall(r">([^<]+)<", source)
            self.assertTrue(words, path.name)
            found += ["%s: %s" % (path.name, text[:60]) for text in words
                      if " " in text.strip() and re.search(r"(?i)\bthe (?:page|board)\b", text)]
        self.assertEqual(found, [])

    def test_no_file_of_the_page_holds_a_real_day(self):
        found = []
        for path in [self.static / "index.html"] + sheets() + scripts() + sorted(PAGE_TESTS.glob("*.js")):
            found += ["%s: %s" % (path.name, day) for day in re.findall(r"\b20\d\d-\d\d-\d\d\b", read(path))
                      if not day.startswith("2026-03-")]
        self.assertEqual(found, [])

    def test_the_reader_knows_only_the_file_kinds_the_kit_lists(self):
        kinds = set(re.findall(r"(\w+):", re.search(r"const DOCS_ENT=\{([^}]*)\}", read(self.static / "docs.js")).group(1)))
        viewer = read(self.static / "docview.js")
        ent = re.search(r"const ENT_KIND=\{([^}]*)\}", viewer).group(1)
        numbered = re.search(r"const NUMBERED=new Set\(\[([^\]]*)\]\)", viewer).group(1)
        self.assertEqual(kinds, {"task", "handoff", "idea", "reading", "doc"})
        self.assertLessEqual(set(re.findall(r"(\w+):", ent)) | set(re.findall(r"'(\w+)'", ent)), kinds)
        self.assertLessEqual(set(re.findall(r"'(\w+)'", numbered)), kinds)

    def test_the_sheets_set_each_name_apart_from_the_text_around_it(self):
        isolated = set()
        for path in sheets():
            for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", strip_comments(read(path))):
                if re.search(r"unicode-bidi\s*:\s*isolate", body):
                    isolated |= {sel.strip() for sel in selectors.split(",")}
        for name in (".tok", ".sd", ".snm", ".sid", ".lk-t", ".lk-pt", ".ont", ".dv-nm", ".dv-path", ".dv-title"):
            with self.subTest(name=name):
                self.assertIn(name, isolated)

    def test_text_read_from_a_session_record_stays_inside_its_own_cell(self):
        rules = []
        for path in sheets():
            for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", strip_comments(read(path))):
                rules.append(({sel.strip() for sel in selectors.split(",")}, body))
        self.assertTrue(rules, "found no rule in the sheets")
        clipped = {
            # a title, a call, a log entry, a file's name, a helper's row, a working-on line, a footer cell, the feed
            ".names .ttl": r"overflow\s*:\s*hidden", ".tc>*": r"overflow\s*:\s*hidden", ".le .lx": r"overflow-wrap\s*:\s*anywhere",
            ".fdig .fn": r"overflow\s*:\s*hidden", ".kv dd.kids .kid>*": r"overflow\s*:\s*hidden",
            ".files2 .fl>div": r"overflow\s*:\s*hidden", ".le .keys .kf .fp": r"overflow\s*:\s*hidden",
            ".foot .fc.grow": r"overflow\s*:\s*hidden", ".logfeed": r"overflow\s*:\s*auto",
        }
        isolated = (".names .ttl", ".mdl", ".fdig .fp", ".tc .what", ".tc .tn", ".le .lx", ".kv dd.kids .kid .what",
                    ".foot .fv", ".foot .fk .sub")
        wanted = list(clipped.items()) + [(name, r"unicode-bidi\s*:\s*isolate") for name in isolated]
        for name, needed in wanted:
            with self.subTest(name=name, needs=needed):
                self.assertTrue(any(name in sels and re.search(needed, body) for sels, body in rules))

    def test_the_sign_in_script_is_not_loaded_by_the_dashboard(self):
        self.assertNotIn("/static/auth.js", page())
        self.assertTrue((self.static / "auth.js").is_file())

    def test_the_rest_of_the_old_front_end_is_gone(self):
        for name in ("style.css", "app.js", "landing.js"):
            with self.subTest(name=name):
                self.assertFalse((self.static / name).exists())

    def test_each_world_names_scripts_that_exist_or_are_still_to_come(self):
        for names, checks in worlds():
            with self.subTest(checks=checks):
                self.assertEqual([n for n in names if not source(n).is_file() and n not in PENDING], [])


class ThePageDraws(unittest.TestCase):
    def test_the_checks_pass_in_a_stand_in_document(self):
        command = engine()
        if not command:
            self.skipTest("skipped: no JavaScript engine")
        ready = ready_worlds()
        self.assertTrue(ready, "no world has all its scripts")
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "page-check.js"
            script.write_text(build_script(), encoding="utf-8")
            done = subprocess.run(command + [str(script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=120, cwd=folder)
        output = done.stdout.decode("utf-8", "replace")
        lines = [line for line in output.splitlines() if line.strip()]
        self.assertTrue(lines, "the engine printed nothing")
        self.assertEqual(done.returncode, 0, output)
        failures = [line for line in lines if line.startswith("FAIL")]
        self.assertEqual(failures, [], output)
        summaries = [line for line in lines if re.match(r"^(?:ok|failed) \d+$", line)]
        self.assertEqual(len(summaries), len(ready), output)
        self.assertTrue(all(line.startswith("ok ") for line in summaries), output)


if __name__ == "__main__":
    if "--script" in sys.argv[1:]:
        sys.stdout.write(build_script())
    else:
        unittest.main()
