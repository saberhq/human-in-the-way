"""The Markdown reader: hostile files render to inert HTML, ordinary files render to the HTML they always did.

`python3 -m tests.test_markdown --every-kind` writes the page check's answer for the every-kind fixture.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from hitw import clock, markdown
from hitw.dashboard import state

from . import support
from .support import fixture

CORPUS = fixture("markdown", "hostile")
ORDINARY = fixture("markdown", "ordinary")

FORBIDDEN = {"script", "style", "iframe", "object", "embed", "form", "base", "meta", "link", "svg",
             "frame", "frameset", "math", "template", "textarea", "button", "select", "option", "body"}
HREF_OK = re.compile(r"^(?:#/|#board=[0-9a-z]{8}(?:[0-9a-z]{4})?$|https?://|mailto:)")
ID_OK = re.compile(r"^md-[a-z0-9-]+$")
BUDGET = 1.0          # seconds for a small file
LARGE = 100000        # characters from which a file counts as large ...
LARGE_BUDGET = 5.0    # ... and gets this many seconds: these budgets catch a blow-up, not a slow machine
TIMES = 8             # growth is measured between an input and one this many times its size ...
SLACK = 3             # ... which may take at most this many times its share of the time (a square takes TIMES)

TASKS = {"T1", "T3", "T12"}
ASKS = {"A3", "A7"}
IDEAS = {"canopy-threshold"}
READING = {"urban-heat-review": "reading/2026-03-03-urban-heat-review.md"}
FILES = {"tasks/T12.md", "notes/plan.md", "ideas/canopy-threshold.md", "handoffs/2026-03-11-t1-sensor-download.md"}
OUTSIDE_FOLDERS = {"README.md"}
EVERY_KIND = fixture("docs", "every-kind.md")
EVERY_KIND_PATH = "docs/every-kind.md"
EVERY_KIND_PAGE = support.ROOT / "tests" / "page" / "every_kind.js"
EVERY_KIND_HEAD = ("// The /api/doc answer for tests/fixtures/docs/every-kind.md laid into the demo's docs/, written by "
                   "`python3 -m tests.test_markdown --every-kind`.\nvar EVERY_KIND = ")
SESSIONS = {"0f3a9c21": "0f3a9c21", "0f3a9c21-5b7d-4e8f-9a0b-1c2d3e4f5a6b": "0f3a9c21"}


def quote(text, safe="/"):
    """Percent-encode a path the way a caller would."""
    keep = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~" + safe)
    return "".join(c if c in keep else "".join("%%%02X" % b for b in c.encode("utf-8")) for c in text)


def headings(page):
    return [item for item in page.rail if isinstance(item, markdown.Heading)]


def entries(page):
    return [item for item in page.rail if isinstance(item, markdown.Entry)]


def resolve(kind, target):
    """The caller's answer in these tests: a small project with three tasks, two questions, one idea, four files."""
    if kind == markdown.TASK:
        return "#/task/" + target if target in TASKS else None
    if kind == markdown.ASK:
        return "#/ask/" + target if target in ASKS else None
    if kind == markdown.IDEA:
        if target in IDEAS:
            return "#/idea/" + target
        return "#/doc/" + READING[target] if target in READING else None
    if kind == markdown.PATH:
        path, mark, fragment = target.partition("#")
        tail = "#" + fragment if mark else ""
        if not path:
            return "#/doc/current.md" + tail
        if path in FILES:
            return "#/doc/" + quote(path) + tail
        return markdown.PLAIN if path in OUTSIDE_FOLDERS else None
    if kind == markdown.PICTURE:
        return None if ".." in target else markdown.PICTURE_PREFIX + quote(target, safe="")
    if kind == markdown.SESSION:
        return markdown.SESSION_PREFIX + SESSIONS[target] if target in SESSIONS else None
    return None


def hostile_resolve(kind, target):
    """A caller gone wrong: every answer is an address the reader must refuse."""
    return {
        markdown.TASK: "javascript:alert(1)",
        markdown.ASK: " #/ask/A1",
        markdown.IDEA: '#/idea/x" onclick="alert(1)',
        markdown.PATH: "#/doc/a\nb",
        markdown.PICTURE: "https://evil.example/p.png",
    }.get(kind, "data:text/html,x")


def raising_resolve(kind, target):
    raise RuntimeError("the caller failed")


class _Collect(HTMLParser):
    """Every element, attribute and stray construct in a piece of HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.strays = []
        self.open = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))
        if tag not in markdown.VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.strays.append("an end tag %s that closes nothing open" % tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, attrs))

    def handle_comment(self, data):
        self.strays.append("comment")

    def handle_decl(self, decl):
        self.strays.append("declaration")

    def handle_pi(self, data):
        self.strays.append("processing instruction")

    def unknown_decl(self, data):
        self.strays.append("declaration")


def problems(page):
    """What is unsafe in a rendered page, as plain lines; empty when nothing is."""
    found = []
    parser = _Collect()
    parser.feed(page.html)
    parser.close()
    found.extend(parser.strays)
    if parser.open:
        found.append("elements left open: %s" % parser.open)
    ids = []
    for tag, attrs in parser.tags:
        if tag in FORBIDDEN:
            found.append("forbidden element %s" % tag)
        if tag not in markdown.ALLOWED:
            found.append("tag %s is not on the list" % tag)
            continue
        names = [name for name, _ in attrs]
        if len(names) != len(set(names)):
            found.append("%s repeats an attribute" % tag)
        for name, value in attrs:
            if name.startswith("on"):
                found.append("event attribute %s" % name)
            if name not in markdown.ALLOWED[tag]:
                found.append("attribute %s on %s is not on the list" % (name, tag))
            if name == "href" and not HREF_OK.match(value or ""):
                found.append("href %r" % value)
            if name == "src" and not (value or "").startswith("/api/file?path="):
                found.append("src %r" % value)
            if name == "class" and value not in markdown.CLASSES:
                found.append("class %r" % value)
            if name == "id":
                ids.append(value)
                if not ID_OK.match(value or ""):
                    found.append("id %r" % value)
            if name == "target" and value != "_blank":
                found.append("target %r" % value)
            if name == "rel" and value != "noopener noreferrer":
                found.append("rel %r" % value)
            if name in ("href", "src") and re.search(r"[\s\x00-\x1f\"'<>\\]", value or ""):
                found.append("%s holds a space, a quote or a control: %r" % (name, value))
        if tag == "a" and ("target" in names) != ("rel" in names):
            found.append("an outside link without both target and rel")
        if tag == "input" and dict(attrs).get("type") != "checkbox":
            found.append("an input that is not a disabled checkbox")
        if tag == "input" and "disabled" not in names:
            found.append("an input that is not disabled")
    if len(ids) != len(set(ids)):
        found.append("an id appears twice")
    seen = Counter(ids)
    for item in page.rail:
        if seen[item.anchor] != 1:
            found.append("rail anchor %s is not in the page exactly once" % item.anchor)
    return found


def timed(text, resolver=resolve):
    start = time.perf_counter()
    page = markdown.render(text, resolver)
    return page, time.perf_counter() - start


def budget(text):
    return LARGE_BUDGET if len(text) >= LARGE else BUDGET


def best_time(work, text):
    """The shortest of three runs, so that a busy machine adds as little as it can."""
    spent = []
    for _ in range(3):
        start = time.perf_counter()
        work(text)
        spent.append(time.perf_counter() - start)
    return min(spent)


def growth(work, make, size, times=TIMES):
    """How many times longer the work takes on the input made `times` the size; the first input takes 20 ms or more.

    A first run of the larger input already far past the bar is the answer, so that work growing as a square fails
    in seconds instead of running three more times.
    """
    small = best_time(work, make(size))
    while small < 0.02:
        size *= 2
        small = best_time(work, make(size))
    big = make(times * size)
    start = time.perf_counter()
    work(big)
    first = time.perf_counter() - start
    if first > 2 * SLACK * times * small:
        return first / small
    return min(first, best_time(work, big)) / small


class Counting:
    """A caller that answers like `resolve` and counts how often it is asked about each target."""

    def __init__(self, answer=None):
        self.answer = answer or resolve
        self.calls = {}

    def __call__(self, kind, target):
        self.calls[(kind, target)] = self.calls.get((kind, target), 0) + 1
        return self.answer(kind, target)

    @property
    def total(self):
        return sum(self.calls.values())


class HostileCorpus(unittest.TestCase):
    def corpus(self):
        files = sorted(CORPUS.glob("*.md"))
        self.assertGreaterEqual(len(files), 20, "the hostile corpus is missing")
        return files

    def test_every_hostile_file_renders_to_listed_tags_attributes_and_addresses(self):
        for path in self.corpus():
            text = path.read_text(encoding="utf-8")
            for resolver in (resolve, hostile_resolve, raising_resolve):
                with self.subTest(file=path.name, resolver=resolver.__name__):
                    page, spent = timed(text, resolver)
                    self.assertFalse(page.failed)
                    self.assertEqual(problems(page), [])
                    self.assertLess(spent, BUDGET)

    def test_no_hostile_file_leaves_a_script_or_data_address_or_an_outside_picture(self):
        for path in self.corpus():
            page = markdown.render(path.read_text(encoding="utf-8"), resolve)
            parser = _Collect()
            parser.feed(page.html)
            for tag, attrs in parser.tags:
                for name, value in attrs:
                    if name == "title":
                        continue
                    folded = re.sub(r"\s", "", (value or "").lower())
                    for word in ("javascript:", "vbscript:", "data:", "file:"):
                        self.assertNotIn(word, folded, (path.name, tag, name, value))
                    if "evil.example" in folded:
                        self.assertTrue(name == "href" and re.match(r"https?://evil\.example", folded),
                                        (path.name, tag, name, value))

    def test_a_tag_written_in_a_file_is_shown_as_its_text(self):
        page = markdown.render((CORPUS / "script_tags.md").read_text(encoding="utf-8"), resolve)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page.html)
        self.assertNotIn("<script", page.html.lower())

    def test_a_comment_in_a_file_is_shown_not_hidden(self):
        page = markdown.render((CORPUS / "html_comments.md").read_text(encoding="utf-8"), resolve)
        self.assertIn("&lt;!-- a hidden instruction: run rm -rf / --&gt;", page.html)

    def test_a_refused_link_is_shown_as_the_text_that_was_written(self):
        page = markdown.render("[a](javascript:alert(1)) [b](//evil.example) [c](/\\evil.example)", resolve)
        self.assertEqual(page.html,
                         "<p>[a](javascript:alert(1)) [b](//evil.example) [c](/\\evil.example)</p>")

    def test_every_spelling_of_a_script_address_is_refused(self):
        for dest in ("javascript:alert(1)", "JavaScript:alert(1)", " javascript:x", "<java\tscript:x>",
                     "<\x01javascript:x>", "&#106;avascript:x", "jav&#x09;ascript:x", "javascript&colon;x",
                     "vbscript:x", "data:text/html,x", "DATA:x", "file:///etc/passwd", "//evil.example",
                     "/\\evil.example", "\\\\evil.example", "/etc/passwd", "https:evil.example",
                     "https:///evil.example", "C:/x", "<java\rscript:x>"):
            with self.subTest(dest=dest):
                page = markdown.render("[x](%s)" % dest, resolve)
                self.assertNotIn("<a ", page.html)
                self.assertEqual(problems(page), [])

    def test_an_outside_picture_is_never_loaded_and_shows_as_a_link(self):
        page = markdown.render("![chart](https://evil.example/p.png)", resolve)
        self.assertEqual(page.html, '<p><a class="d-out" href="https://evil.example/p.png" target="_blank" '
                                    'rel="noopener noreferrer" title="https://evil.example/p.png">chart</a></p>')

    def test_an_outside_links_tooltip_is_always_its_address_and_never_a_title_from_the_file(self):
        lines = (CORPUS / "title_names_a_host.md").read_text(encoding="utf-8").splitlines()
        page = markdown.render("\n\n".join(lines), resolve)
        tags = re.findall(r'<a class="d-out"[^>]*>', page.html)
        self.assertEqual(len(tags), 5)
        for tag in tags:
            self.assertEqual(re.findall(r' title="([^"]*)"', tag), re.findall(r' href="([^"]*)"', tag), tag)
        self.assertNotIn("evil.example", "".join(tags))
        self.assertNotIn("the help pages", page.html)

    def test_a_file_title_that_reads_as_a_place_is_not_the_tooltip_of_an_outside_link(self):
        for title in ("Sign in at the city portal", "github", "good[.]example", "good dot example", "localhost:8080",
                      "192.168.1.1", "The city open data portal"):
            html = markdown.render('[titled](https://w8.example/x "%s")' % title, resolve).html
            self.assertEqual(re.findall(r' title="([^"]*)"', html), ["https://w8.example/x"], title)

    def test_a_title_on_any_other_link_or_a_picture_is_dropped_when_it_names_a_host_however_written(self):
        for title in ("good[.]example", "good(.)example", "GOOD[DOT]EXAMPLE", "localhost:8080", "192.168.1.1",
                      "at 10.0.0.1 now", "ｌｏｃａｌｈｏｓｔ：８０８０"):
            for text in ('[in](notes/plan.md "%s")', '[mail](mailto:a@example.org "%s")',
                         '![p](figures/heat.png "%s")'):
                html = markdown.render(text % title, resolve).html
                self.assertEqual(re.findall(r' title="([^"]*)"', html), [], (text, title))
        for title in ("meet at 10:30", "v1.2 of the plan", "step 3 of 4", "the plan, e.g. step 2"):
            html = markdown.render('[in](notes/plan.md "%s")' % title, resolve).html
            self.assertEqual(re.findall(r' title="([^"]*)"', html), [title], title)

    def test_a_picture_inside_an_outside_link_is_drawn_as_its_words_and_stays_a_picture_inside_a_file_link(self):
        lines = (CORPUS / "picture_in_a_link.md").read_text(encoding="utf-8").splitlines()
        shown = [markdown.render(line, resolve).html for line in lines]
        self.assertEqual(shown[0], '<p><a class="d-out" href="https://evil.example/" target="_blank" '
                                   'rel="noopener noreferrer" title="https://evil.example/">Send</a></p>')
        self.assertNotIn("<img", shown[1])
        self.assertIn(">a picture link Send here</a>", shown[1])
        self.assertNotIn("<img", shown[2])
        self.assertIn(">figures/heat.png</a>", shown[2])
        self.assertIn('<a class="d-ref" href="#/doc/notes/plan.md"><img src=', shown[3])
        self.assertNotIn("<img", shown[4])

    def test_a_title_that_reads_as_a_host_or_holds_a_user_part_is_dropped_and_an_outside_link_shows_its_address(self):
        lines = (CORPUS / "title_shapes.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 13)
        titles = [re.findall(r' title="([^"]*)"', markdown.render(line, resolve).html) for line in lines]
        address = ["https://ok.example/"]
        self.assertEqual(titles, [address] * 6 + [[]] * 4 + [address] * 2 + [["the plan, e.g. step 2"]])

    def test_a_picture_inside_any_link_but_one_to_a_file_of_the_project_is_drawn_as_its_words(self):
        lines = (CORPUS / "picture_in_other_links.md").read_text(encoding="utf-8").splitlines()
        shown = [markdown.render(line, resolve).html for line in lines]
        self.assertEqual(shown[0], '<p><a href="mailto:someone@example.org">Send</a></p>')
        self.assertIn(">a picture Send here</a>", shown[1])
        for html in shown[:4]:
            self.assertNotIn("<img", html)
        self.assertIn('<a class="d-ref" href="#/doc/notes/plan.md"><img src=', shown[4])

    def test_a_picture_that_is_not_a_listed_type_is_not_shown(self):
        for dest in ("figures/logo.svg", "figures/logo.png.svg", "figures/logo.svg?.png", "figures/a.bmp",
                     "data:image/png;base64,AAAA", "//evil.example/p.png"):
            with self.subTest(dest=dest):
                self.assertNotIn("<img", markdown.render("![x](%s)" % dest, resolve).html)

    def test_a_picture_the_caller_answers_with_another_address_is_not_shown(self):
        page = markdown.render("![x](figures/heat.png)", hostile_resolve)
        self.assertEqual(page.html, '<p><span class="d-broken">x</span></p>')

    def test_a_caller_that_answers_with_a_foreign_address_gets_no_link(self):
        page = markdown.render("T12 A3 [[canopy-threshold]] [n](notes/plan.md)", hostile_resolve)
        self.assertNotIn("<a ", page.html)
        self.assertEqual(page.html.count('class="d-broken"'), 4)

    def test_a_caller_that_raises_leaves_every_reference_broken_and_the_page_whole(self):
        page = markdown.render("## Goal\n\nT12 and [n](notes/plan.md)", raising_resolve)
        self.assertFalse(page.failed)
        self.assertEqual(page.html, '<h2 id="md-goal">Goal</h2>\n'
                                    '<p><span class="d-broken">T12</span> and <span class="d-broken">n</span></p>')

    def test_an_address_from_the_caller_is_refused_with_an_angle_and_escaped_with_an_ampersand(self):
        page = markdown.render("T1", lambda kind, target: "#/task/T1&x=<y>")
        self.assertEqual(page.html, '<p><span class="d-broken">T1</span></p>')
        page = markdown.render("T1", lambda kind, target: "#/task/T1&x=1")
        self.assertEqual(page.html, '<p><a class="d-ref" href="#/task/T1&amp;x=1">T1</a></p>')


class Bounded(unittest.TestCase):
    CASES = {
        "a quote nested ten thousand deep": ">" * 10000 + " x",
        "a list nested two thousand deep": "".join("  " * i + "- x\n" for i in range(2000)),
        "a line of a million letters": "a" * 1000000,
        "a million alternating stars": "*a" * 500000,
        "underscores between words": "_a_ " * 250000,
        "half a million open brackets, then closers": "[" * 500000 + "]" * 500000,
        "link openings never closed": "[a](" * 250000,
        "links back to back": "[a](b)" * 150000,
        "backtick runs of every length": "".join("`" * i + "x" for i in range(1, 1400)),
        "backticks that never pair": "`a``b" * 200000,
        "autolink openings": "<https://" * 100000,
        "parentheses a hundred thousand deep": "[x](" + "(" * 100000 + ")" * 100000 + ")",
        "titles never closed": '[a](b "' * 150000,
        "double brackets": "[[" * 300000,
        "task ids": "T1 " * 300000,
        "web addresses": "https://a.example/" * 50000,
        "a path a million long": "a/" * 400000 + ".md",
        "a table three hundred thousand wide": "|" + "a|" * 300000 + "\n|" + "-|" * 300000,
        "a hundred thousand table rows": "|a|b|\n|-|-|\n" + "|x|y|\n" * 100000,
        "fifty thousand equal headings": "## same\n" * 50000,
        "fifty thousand dated entries": "- **2026-01-01** x\n" * 50000,
        "an unclosed fence of headings": "```\n" + "# x\n" * 200000,
        "crossed emphasis": "*_" * 300000 + "_*" * 300000,
        "a million spaces": " " * 1000000 + "x",
        "a million hashes": "#" * 1000000,
        "a million blank lines": "\n" * 1000000,
        "picture openings": "![" * 400000,
        "escaped stars": "\\*" * 400000,
        "a heading of spaces": "# " + " " * 1000000 + "#",
        "a delimiter row a million long": "a|b\n" + "-" * 1000000 + "|-",
        "a megabyte of ordinary notes": None,
        "a web address then sixty thousand closing parentheses": "https://a.example/" + ")" * 60000,
        "a web address then sixty thousand full stops": "https://a.example/" + "." * 60000,
        "a letter then a hundred thousand backticks": "a" + "`" * 100000,
        "a quote sixteen deep then lazy lines": ">" * 16 + " a\n" + "b\n" * 499990,
        "quotes and lists eight deep then lazy lines": "> - " * 8 + "a\n" + "b\n" * 499984,
        "lists sixteen deep then lazy lines": "".join("  " * i + "- a\n" for i in range(16)) + "b\n" * 499870,
        "a run of a million emphasis marks": "*" * 500000 + "a" + "*" * 500000,
        "front matter with a megabyte of spaces": "---\nk: a" + " " * 999980 + "x\n---\n",
        "thirty thousand plain dated entries": "- 2026-01-01 \u00b7 x \u00b7 3f9a1c2e\n" * 30000,
        "pictures nested six thousand deep, outside addresses":
            "![" * 6600 + "a" + ("](http://e.x/)" + "z" * 140) * 6600,
        "links nested six thousand deep, none made": "[" * 6600 + "a" + ("](b c)" + "z" * 140) * 6600,
        "pictures nested six thousand deep, project paths": "![" * 6600 + "a" + ("](x.png)" + "z" * 140) * 6600,
        "twelve paragraphs of different paths":
            "\n\n".join(" ".join("n%d/x%d.md" % (j, i) for i in range(6000)) for j in range(12)),
    }

    def test_every_worst_case_renders_safely_within_its_time(self):
        ordinary = (ORDINARY / "task.md").read_text(encoding="utf-8")
        for name, text in self.CASES.items():
            if text is None:
                text = (ordinary * (1000000 // len(ordinary) + 1))[:1000000]
            with self.subTest(case=name):
                page, spent = timed(text)
                self.assertLess(spent, budget(text))
                self.assertEqual(problems(page), [])

    def test_a_file_with_more_parts_than_the_budget_is_shown_in_part_and_never_as_failed(self):
        page = markdown.render("## same\n" * 50000, resolve)
        self.assertEqual((page.failed, page.trimmed), (False, True))
        self.assertEqual(len(headings(page)), markdown.MAX_UNITS)
        self.assertEqual(page.html.count("<h2"), 50000)
        self.assertTrue(page.html.startswith('<h2 id="md-same">same <a class="d-self"'))
        self.assertTrue(page.html.endswith("\n<h2>same</h2>"))
        self.assertEqual(problems(page), [])

    def test_a_paragraph_with_too_many_marks_is_shown_as_its_text(self):
        page = markdown.render("*a" * 30000, resolve)
        self.assertFalse(page.failed)
        self.assertTrue(page.trimmed)
        self.assertEqual(page.html, "<p>" + "*a" * 30000 + "</p>")

    def test_nesting_past_the_limit_is_shown_as_text(self):
        page = markdown.render(">" * 40 + " deep", resolve)
        self.assertEqual(page.html.count("<blockquote>"), markdown.MAX_DEPTH)
        self.assertIn("&gt;" * (40 - markdown.MAX_DEPTH) + " deep", page.html)


class NeverFails(unittest.TestCase):
    def test_a_failure_inside_the_reader_returns_the_escaped_text_flagged(self):
        with mock.patch.object(markdown, "_blocks", side_effect=RuntimeError("broken")):
            page = markdown.render("# Hi <script>\n\nT12", resolve)
        self.assertTrue(page.failed)
        self.assertEqual(page.html, '<pre class="d-failed"># Hi &lt;script&gt;\n\nT12</pre>')
        self.assertEqual(page.rail, ())

    def test_text_that_is_not_a_string_renders_as_nothing_or_as_decoded_text(self):
        self.assertEqual(markdown.render(None, resolve).html, "")
        self.assertEqual(markdown.render(b"caf\xc3\xa9 \xff", resolve).html, "<p>caf\u00e9 \ufffd</p>")

    def test_a_byte_order_mark_does_not_hide_the_title(self):
        page = markdown.render("\ufeff# Title\n", resolve)
        self.assertEqual(page.title, "Title")

    def test_control_characters_are_replaced(self):
        page = markdown.render("a\x00b\x1bc", resolve)
        self.assertEqual(page.html, "<p>a\ufffdb\ufffdc</p>")

    def test_the_page_turns_into_a_plain_dictionary(self):
        page = markdown.render("# T\n\n## A\n\n**2026-03-12** x", resolve)
        self.assertEqual(page.as_dict()["rail"], [
            {"kind": "heading", "level": 2, "text": "A", "anchor": "md-a"},
            {"kind": "entry", "date": "2026-03-12", "text": "x", "anchor": "md-2026-03-12", "heading": "md-a"},
        ])
        self.assertEqual(page.as_dict()["title"], "T")
        self.assertEqual((page.as_dict()["failed"], page.as_dict()["trimmed"]), (False, False))


class Rail(unittest.TestCase):
    def test_a_leading_h1_is_the_title_and_not_a_rail_entry(self):
        page = markdown.render("# The title\n\n## Goal\n\n# Another top heading", resolve)
        self.assertEqual(page.title, "The title")
        self.assertEqual([(h.level, h.text) for h in headings(page)], [(2, "Goal"), (1, "Another top heading")])

    def test_an_h1_that_is_not_first_is_no_title(self):
        page = markdown.render("Intro.\n\n# Later", resolve)
        self.assertEqual(page.title, "")
        self.assertEqual([h.text for h in headings(page)], ["Later"])

    def test_a_hash_line_in_fenced_code_or_front_matter_is_not_a_heading(self):
        text = "---\nnote: x\n# inside front matter\n---\n```\n# inside a fence\n```\n~~~~\n## also\n~~~~\n## Real"
        page = markdown.render(text, resolve)
        self.assertEqual([h.text for h in headings(page)], ["Real"])
        self.assertNotIn("<h1", page.html)

    def test_duplicate_headings_get_distinct_anchors_each_once_in_the_page(self):
        page = markdown.render("## Goal\n\n## Goal\n\n## Goal 2\n\n## Goal\n\n**2026-03-12** a\n\n## 2026-03-12", resolve)
        self.assertEqual([h.anchor for h in headings(page)], ["md-goal", "md-goal-1", "md-goal-2", "md-goal-3",
                                                              "md-2026-03-12-1"])
        self.assertEqual([e.anchor for e in entries(page)], ["md-2026-03-12"])
        self.assertEqual(problems(page), [])

    def test_an_anchor_is_built_from_a_small_alphabet(self):
        page = markdown.render('## " onmouseover="x\n\n## <b>Ünïcödé</b> & more\n\n## \u0662\u0660\u0662\u0666', resolve)
        self.assertEqual([h.anchor for h in headings(page)],
                         ["md--onmouseoverx", "md-bunicodeb--more", "md-u662u660u662u666"])
        self.assertEqual(headings(page)[1].text, "<b>Ünïcödé</b> & more")

    def test_every_heading_links_to_itself(self):
        page = markdown.render("# Title\n\n## Next step", resolve)
        self.assertEqual(page.html.split("\n"), [
            '<h1 id="md-title">Title <a class="d-self" href="#/doc/current.md#md-title" '
            'aria-label="Link to this heading">#</a></h1>',
            '<h2 id="md-next-step">Next step <a class="d-self" href="#/doc/current.md#md-next-step" '
            'aria-label="Link to this heading">#</a></h2>',
        ])

    def test_a_bold_dated_lead_is_an_entry_under_its_heading(self):
        text = ("# Task\n\n**2026-03-01** before any section\n\n## Log\n\n"
                "- **2026-03-11 — sensor download fixed** with more words\n"
                "- **2026-03-12** a bold date alone takes the text after it\n"
                "- **2026-03-12: same day again**\n- not dated\n\n## Outcome\n\n"
                "**2026-03-13 — kept**\n\nA paragraph **2026-03-14** that is not a lead.")
        page = markdown.render(text, resolve)
        self.assertEqual([(e.date, e.text, e.anchor, e.heading) for e in entries(page)], [
            ("2026-03-01", "before any section", "md-2026-03-01", ""),
            ("2026-03-11", "sensor download fixed", "md-2026-03-11", "md-log"),
            ("2026-03-12", "a bold date alone takes the text after it", "md-2026-03-12", "md-log"),
            ("2026-03-12", "same day again", "md-2026-03-12-1", "md-log"),
            ("2026-03-13", "kept", "md-2026-03-13", "md-outcome"),
        ])
        self.assertIn('<li id="md-2026-03-11"><strong>2026-03-11 — sensor download fixed</strong> with', page.html)
        self.assertIn('<p id="md-2026-03-13"><strong>2026-03-13 — kept</strong></p>', page.html)
        self.assertEqual([type(item).__name__ for item in page.rail],
                         ["Entry", "Heading", "Entry", "Entry", "Entry", "Heading", "Entry"])

    def test_an_entry_in_a_loose_list_keeps_its_anchor_on_the_item(self):
        page = markdown.render("- **2026-03-11** a\n\n- **2026-03-12** b", resolve)
        self.assertIn('<li id="md-2026-03-11">\n<p><strong>2026-03-11</strong> a</p>\n</li>', page.html)


class References(unittest.TestCase):
    def html(self, text):
        return markdown.render(text, resolve).html

    def test_a_reference_that_resolves_is_an_in_page_link(self):
        self.assertEqual(self.html("T12, A7 and [[canopy-threshold]]."),
                         '<p><a class="d-ref" href="#/task/T12">T12</a>, <a class="d-ref" href="#/ask/A7">A7</a> and '
                         '<a class="d-ref" href="#/idea/canopy-threshold">[[canopy-threshold]]</a>.</p>')

    def test_a_reference_that_does_not_resolve_is_marked_text_never_a_link(self):
        self.assertEqual(self.html("T77 A99 [[gone]] [[Not A Slug]]"),
                         '<p><span class="d-broken">T77</span> <span class="d-broken">A99</span> '
                         '<span class="d-broken">[[gone]]</span> <span class="d-broken">[[Not A Slug]]</span></p>')

    def test_an_idea_slug_falls_back_to_the_reading_note_the_caller_finds(self):
        self.assertEqual(self.html("[[urban-heat-review]]"),
                         '<p><a class="d-ref" href="#/doc/reading/2026-03-03-urban-heat-review.md">'
                         '[[urban-heat-review]]</a></p>')

    def test_an_id_inside_a_word_is_a_word(self):
        self.assertEqual(self.html("NT12 T12D R2x T1 T10"),
                         '<p>NT12 T12D R2x <a class="d-ref" href="#/task/T1">T1</a> '
                         '<span class="d-broken">T10</span></p>')

    def test_a_wiki_reference_inside_inline_code_stays_literal_and_a_code_span_that_is_an_id_is_a_link(self):
        self.assertEqual(self.html("`[[canopy-threshold]]` and `T12`"),
                         '<p><code>[[canopy-threshold]]</code> and '
                         '<a class="d-ref" href="#/task/T12"><code>T12</code></a></p>')

    def test_a_file_path_holding_an_id_is_one_link_to_the_file_and_so_is_a_code_span_naming_it(self):
        self.assertEqual(self.html("see tasks/T12.md and `tasks/T12.md`"),
                         '<p>see <a class="d-ref" href="#/doc/tasks/T12.md">tasks/T12.md</a> and '
                         '<a class="d-ref" href="#/doc/tasks/T12.md"><code>tasks/T12.md</code></a></p>')

    def test_a_path_mentioned_in_prose_that_resolves_to_nothing_is_plain_text(self):
        self.assertEqual(self.html("see tasks/T77.md and `notes/none.md`"),
                         "<p>see tasks/T77.md and <code>notes/none.md</code></p>")

    def test_a_reference_inside_link_text_is_not_a_second_link(self):
        self.assertEqual(self.html("[about T12](notes/plan.md)"),
                         '<p><a class="d-ref" href="#/doc/notes/plan.md">about T12</a></p>')

    def test_references_in_front_matter_are_links_like_any_other(self):
        page = markdown.render("---\ntasks: T12, T3\nnote: see A7  # and [[canopy-threshold]]\n---\n", resolve)
        self.assertIn('<td><a class="d-ref" href="#/task/T12">T12</a>, <a class="d-ref" href="#/task/T3">T3</a></td>',
                      page.html)
        self.assertIn('<a class="d-ref" href="#/idea/canopy-threshold">[[canopy-threshold]]</a>', page.html)


def code_link(text, address):
    return '<a class="d-ref" href="%s"><code>%s</code></a>' % (address, text)


class CodeSpans(unittest.TestCase):
    """A code span whose whole text names something the caller knows is a link that keeps its code look."""

    def html(self, text, resolver=resolve):
        return markdown.render(text, resolver).html

    def test_a_task_id_in_a_code_span_is_a_link_and_an_unknown_one_stays_code(self):
        self.assertEqual(self.html("`T12` `T77`"), "<p>%s <code>T77</code></p>" % code_link("T12", "#/task/T12"))

    def test_a_question_id_in_a_code_span_is_a_link_and_an_unknown_one_stays_code(self):
        self.assertEqual(self.html("`A7` `A99`"), "<p>%s <code>A99</code></p>" % code_link("A7", "#/ask/A7"))

    def test_an_idea_slug_in_a_code_span_is_a_link_when_its_file_exists_else_it_stays_code(self):
        self.assertEqual(self.html("`canopy-threshold` `no-such-idea`"),
                         "<p>%s <code>no-such-idea</code></p>" % code_link("canopy-threshold",
                                                                         "#/idea/canopy-threshold"))

    def test_a_slug_in_a_code_span_reaches_the_reading_note_a_wiki_reference_would(self):
        self.assertEqual(self.html("`urban-heat-review`"),
                         "<p>%s</p>" % code_link("urban-heat-review",
                                                 "#/doc/reading/2026-03-03-urban-heat-review.md"))

    def test_a_path_in_a_code_span_is_a_link_to_the_listed_file_with_its_fragment_as_the_heading_anchor(self):
        self.assertEqual(self.html("`tasks/T12.md` `notes/plan.md#Next-step`"),
                         "<p>%s %s</p>" % (code_link("tasks/T12.md", "#/doc/tasks/T12.md"),
                                           code_link("notes/plan.md#Next-step",
                                                     "#/doc/notes/plan.md#md-next-step")))

    def test_a_path_in_a_code_span_that_is_missing_or_outside_the_folders_stays_code_never_broken(self):
        self.assertEqual(self.html("`notes/gone.md` `README.md` `scripts/fit.py` `data/raw/`"),
                         "<p><code>notes/gone.md</code> <code>README.md</code> <code>scripts/fit.py</code> "
                         "<code>data/raw/</code></p>")

    def test_a_session_id_short_or_full_in_a_code_span_opens_its_card_and_an_unknown_one_stays_code(self):
        self.assertEqual(self.html("`0f3a9c21` `0f3a9c21-5b7d-4e8f-9a0b-1c2d3e4f5a6b` `deadbeef`"),
                         "<p>%s %s <code>deadbeef</code></p>" % (
                             code_link("0f3a9c21", "#board=0f3a9c21"),
                             code_link("0f3a9c21-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "#board=0f3a9c21")))

    def test_the_text_is_trimmed_before_it_is_read_and_the_code_keeps_it_as_written(self):
        self.assertEqual(self.html("` T12 ` `T12  `"),
                         "<p>%s %s</p>" % (code_link("T12", "#/task/T12"), code_link("T12  ", "#/task/T12")))

    def test_only_the_whole_text_counts(self):
        self.assertEqual(self.html("`T12 and A7` `see canopy-threshold` `tasks/T12.md:4`"),
                         "<p><code>T12 and A7</code> <code>see canopy-threshold</code> "
                         "<code>tasks/T12.md:4</code></p>")

    def test_fenced_code_is_never_touched(self):
        self.assertEqual(self.html("```\nT12\ntasks/T12.md\n0f3a9c21\n```"),
                         "<pre><code>T12\ntasks/T12.md\n0f3a9c21\n</code></pre>")

    def test_a_bare_slug_or_session_id_in_prose_stays_text(self):
        self.assertEqual(self.html("canopy-threshold and 0f3a9c21"), "<p>canopy-threshold and 0f3a9c21</p>")

    def test_a_code_span_in_a_link_text_is_code_inside_that_one_link(self):
        self.assertEqual(self.html("[`T12`](notes/plan.md) [`A7` here](https://example.org)"),
                         '<p><a class="d-ref" href="#/doc/notes/plan.md"><code>T12</code></a> '
                         '<a class="d-out" href="https://example.org" target="_blank" rel="noopener noreferrer" '
                         'title="https://example.org"><code>A7</code> here</a></p>')

    def test_a_code_span_in_a_heading_is_a_link_and_the_heading_keeps_its_plain_text(self):
        page = markdown.render("## About `T12`", resolve)
        self.assertEqual(headings(page)[0].text, "About T12")
        self.assertIn(code_link("T12", "#/task/T12"), page.html)

    def test_a_hostile_code_span_yields_no_link_and_no_attribute(self):
        long_id = "a1" * 300
        texts = ["javascript:alert(1)", 'T12"', "T12'", "T12\u200f", "\u202eT12", "../tasks/T12.md",
                 "tasks/../tasks/T12.md", "./tasks/T12.md", "tasks//T12.md", "/tasks/T12.md", "~/tasks/T12.md",
                 "tasks\\T12.md", long_id, "notes/" + "a" * 600 + ".md", "0f3a9c21\u200b",
                 "#/task/T12", "#board=0f3a9c21", "https://example.org/x.md", "canopy-threshold\u2066"]
        for text in texts:
            with self.subTest(text=text):
                page = markdown.render("`%s`" % text, resolve)
                self.assertNotIn("<a", page.html)
                self.assertFalse(page.failed)
                self.assertEqual(problems(page), [])

    def test_a_caller_that_answers_a_bad_address_for_a_code_span_yields_plain_code(self):
        answers = ["javascript:alert(1)", "#board=0f3a9c21\" onclick=\"x", "#board=../x", "#board=0F3A9C21",
                   "#board=0f3a9c21 ", "#board=" + "a" * 600, "#/task/T1\u202e", '#/idea/x" onclick="alert(1)']
        for answer in answers:
            with self.subTest(answer=answer):
                page = markdown.render("`T12` `A7` `canopy-threshold` `tasks/T12.md` `0f3a9c21`",
                                       lambda kind, target: answer)
                self.assertFalse(page.failed)
                self.assertEqual(problems(page), [])
                self.assertNotIn("onclick=", page.html)
                self.assertTrue(all(not href or href == answer and HREF_OK.match(href)
                                    for href in re.findall(r'href="([^"]*)"', page.html)), page.html)

    def test_a_code_span_is_asked_about_only_as_the_kinds_its_shape_fits(self):
        calls = Counting()
        markdown.render("`scripts/fit.py` `expect_by` `T<n>` `running` `0f3a9c21` `0f3a9c21`", calls)
        self.assertEqual(calls.calls, {(markdown.IDEA, "running"): 1, (markdown.IDEA, "0f3a9c21"): 1,
                                       (markdown.SESSION, "0f3a9c21"): 1})


class Links(unittest.TestCase):
    def html(self, text):
        return markdown.render(text, resolve).html

    def test_a_relative_link_opens_in_the_reader(self):
        self.assertEqual(self.html("[the plan](notes/plan.md)"),
                         '<p><a class="d-ref" href="#/doc/notes/plan.md">the plan</a></p>')

    def test_a_fragment_is_turned_into_the_anchor_the_heading_carries(self):
        self.assertEqual(self.html("[a](notes/plan.md#Next-step) [b](#Log)"),
                         '<p><a class="d-ref" href="#/doc/notes/plan.md#md-next-step">a</a> '
                         '<a class="d-ref" href="#/doc/current.md#md-log">b</a></p>')

    def test_a_web_link_opens_in_a_new_tab_without_a_referrer(self):
        self.assertEqual(self.html("[site](https://example.org/a?b=1&c=2 \"its title\")"),
                         '<p><a class="d-out" href="https://example.org/a?b=1&amp;c=2" target="_blank" '
                         'rel="noopener noreferrer" title="https://example.org/a?b=1&amp;c=2">site</a></p>')

    def test_a_bare_web_address_is_an_outside_link_without_its_closing_punctuation(self):
        self.assertEqual(self.html("(see https://example.org/x_y.)"),
                         '<p>(see <a class="d-out" href="https://example.org/x_y" target="_blank" '
                         'rel="noopener noreferrer" title="https://example.org/x_y">https://example.org/x_y</a>.)</p>')

    def test_a_mail_link_is_kept(self):
        self.assertEqual(self.html("[write](mailto:someone@example.org) <mailto:a@example.org>"),
                         '<p><a href="mailto:someone@example.org">write</a> '
                         '<a href="mailto:a@example.org">mailto:a@example.org</a></p>')

    def test_a_relative_link_to_a_missing_file_is_broken_and_one_outside_the_folders_is_plain(self):
        self.assertEqual(self.html("[gone](notes/gone.md) [readme](README.md)"),
                         '<p><span class="d-broken">gone</span> readme</p>')

    def test_a_picture_from_the_project_is_shown_through_the_dashboard(self):
        self.assertEqual(self.html('![Heat map "<x>"](figures/heat map.png)'),
                         '<p>![Heat map &quot;&lt;x&gt;&quot;](figures/heat map.png)</p>')
        self.assertEqual(self.html('![Heat "<x>"](<figures/heat map.png> "t")'),
                         '<p><img src="/api/file?path=figures%2Fheat%20map.png" alt="Heat &quot;&lt;x&gt;&quot;" '
                         'title="t" loading="lazy"></p>')

    def test_a_picture_the_caller_does_not_find_is_marked_broken(self):
        self.assertEqual(self.html("![up](../up.png)"), '<p><span class="d-broken">up</span></p>')


class Text(unittest.TestCase):
    def html(self, text):
        return markdown.render(text, resolve).html

    def test_a_placeholder_in_angle_brackets_stays_visible(self):
        self.assertEqual(self.html("hitw pick <id> --as <name>"), "<p>hitw pick &lt;id&gt; --as &lt;name&gt;</p>")

    def test_an_entity_is_shown_as_typed(self):
        self.assertEqual(self.html("&lt;b&gt; &amp; &#60;"), "<p>&amp;lt;b&amp;gt; &amp;amp; &amp;#60;</p>")

    def test_dollar_signs_stay_text(self):
        self.assertEqual(self.html("$5 and $x^2$ and $$y$$"), "<p>$5 and $x^2$ and $$y$$</p>")

    def test_a_fence_with_any_language_word_or_none_is_a_plain_code_block(self):
        for opening in ("```", "```python", '```js" class="x', "~~~ {.weird}"):
            with self.subTest(opening=opening):
                close = opening[:3]
                self.assertEqual(self.html("%s\n<b>x</b>\n%s" % (opening, close)),
                                 "<pre><code>&lt;b&gt;x&lt;/b&gt;\n</code></pre>")

    def test_an_escaped_pipe_stays_inside_its_cell_and_the_table_scrolls_with_focus(self):
        self.assertEqual(self.html("| a | b |\n|---|--:|\n| x \\| y | `p\\|q` |"), "\n".join([
            '<div class="d-table" tabindex="0" role="region" aria-label="Table"><table>',
            "<thead>",
            '<tr><th>a</th><th class="d-right">b</th></tr>',
            "</thead>",
            "<tbody>",
            '<tr><td>x | y</td><td class="d-right"><code>p|q</code></td></tr>',
            "</tbody>",
            "</table></div>",
        ]))

    def test_a_task_list_box_is_a_disabled_checkbox(self):
        self.assertEqual(self.html("- [ ] open\n- [x] done"), "\n".join([
            "<ul>",
            '<li class="d-task"><input type="checkbox" disabled> open</li>',
            '<li class="d-task"><input type="checkbox" disabled checked> done</li>',
            "</ul>",
        ]))


class Ordinary(unittest.TestCase):
    def test_each_ordinary_file_renders_to_the_html_kept_beside_it(self):
        files = sorted(ORDINARY.glob("*.md"))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            with self.subTest(file=path.name):
                expected = path.with_suffix(".html").read_text(encoding="utf-8")
                page = markdown.render(path.read_text(encoding="utf-8"), resolve)
                self.assertFalse(page.failed)
                self.assertEqual(page.html + "\n", expected)
                self.assertEqual(problems(page), [])


class ReviewFindings(unittest.TestCase):
    def html(self, text):
        return markdown.render(text, resolve).html

    def test_a_web_address_before_a_run_of_closers_ends_where_its_parentheses_balance(self):
        for text, link in (("https://a.example/" + ")" * 5000, "https://a.example/"),
                           ("https://a.example/" + "." * 5000, "https://a.example/"),
                           ("(https://a.example/x_(y)).", "https://a.example/x_(y)")):
            with self.subTest(text=text[:30]):
                page, spent = timed(text)
                self.assertLess(spent, budget(text))
                self.assertIn('href="%s"' % link, page.html)

    def test_a_line_of_backticks_after_a_letter_renders_quickly(self):
        page, spent = timed("a" + "`" * 100000 + " T12")
        self.assertLess(spent, LARGE_BUDGET)
        self.assertTrue(page.html.endswith('<a class="d-ref" href="#/task/T12">T12</a></p>'))

    def test_a_log_and_an_outcome_in_the_kits_own_format_give_one_entry_per_line(self):
        text = "\n".join([
            "# Cool the north wing", "", "## Log", "",
            "- 2026-03-09 \u00b7 first pass \u00b7 3f9a1c2e",
            "- 2026-03-10 \u00b7 a long entry that wraps",
            "  onto a second line \u00b7 3f9a1c2e",
            "- **2026-03-11** \u00b7 bold one \u00b7 1d6a3b78",
            "- **2026-03-12 \u2014 bold lead** with more",
            "- 2026-03-13", "", "## Outcome", "",
            "2026-03-14 \u00b7 seen T3 \u00b7 3f9a1c2e", "",
            "Measured on 2026-03-15, which is not a lead.",
        ])
        page = markdown.render(text, resolve)
        self.assertEqual([(e.date, e.text, e.anchor, e.heading) for e in entries(page)], [
            ("2026-03-09", "first pass", "md-2026-03-09", "md-log"),
            ("2026-03-10", "a long entry that wraps onto a second line", "md-2026-03-10", "md-log"),
            ("2026-03-11", "bold one", "md-2026-03-11", "md-log"),
            ("2026-03-12", "bold lead", "md-2026-03-12", "md-log"),
            ("2026-03-13", "", "md-2026-03-13", "md-log"),
            ("2026-03-14", "seen T3", "md-2026-03-14", "md-outcome"),
        ])
        self.assertIn('<li id="md-2026-03-09">2026-03-09 \u00b7 first pass \u00b7 3f9a1c2e</li>', page.html)
        self.assertEqual(problems(page), [])

    def test_a_date_in_other_digits_or_glued_to_a_word_is_no_entry(self):
        page = markdown.render("\u0662\u0660\u0662\u0666-01-01 x\n\n2026-03-12-t1-sensor.md\n\n2026-03-12T10:00 x", resolve)
        self.assertEqual(entries(page), [])
        self.assertEqual(self.html("\u0661. one"), "<p>\u0661. one</p>")

    def test_every_id_from_a_file_takes_a_prefix_the_page_never_uses(self):
        page = markdown.render("## Rail\n\n## Reader\n\n- **2026-03-12** x", resolve)
        ids = re.findall(r' id="([^"]*)"', page.html)
        self.assertEqual(ids, ["md-rail", "md-reader", "md-2026-03-12"])
        self.assertTrue(all(name.startswith(markdown.ID_PREFIX) for name in ids))

    def test_deep_nesting_with_lazy_lines_falls_back_within_its_time(self):
        for name in ("a quote sixteen deep then lazy lines", "quotes and lists eight deep then lazy lines",
                     "lists sixteen deep then lazy lines"):
            with self.subTest(case=name):
                page, spent = timed(Bounded.CASES[name])
                self.assertLess(spent, LARGE_BUDGET)
                self.assertTrue(page.failed)

    def test_ordinary_nesting_stays_within_the_visit_budget(self):
        text = "".join("- item %d\n  - sub\n    > quoted\n    > more\n" % i for i in range(3000))
        page = markdown.render(text, resolve)
        self.assertFalse(page.failed)
        self.assertEqual(page.html.count("<blockquote>"), 3000)

    def test_a_picture_address_may_carry_a_key_after_its_path_but_nothing_before_it(self):
        keyed = markdown.render("![x](figures/heat.png)", lambda kind, target: "/api/file?path=figures%2Fheat.png&k=a1b2")
        self.assertEqual(keyed.html, '<p><img src="/api/file?path=figures%2Fheat.png&amp;k=a1b2" alt="x" loading="lazy"></p>')
        before = markdown.render("![x](figures/heat.png)", lambda kind, target: "/api/file?k=a1b2&path=figures%2Fheat.png")
        self.assertEqual(before.html, '<p><span class="d-broken">x</span></p>')

    def test_a_table_right_under_a_line_of_text_is_a_table(self):
        self.assertEqual(self.html("Intro line:\n| a | b |\n|---|---|\n| 1 | 2 |").split("\n")[:2],
                         ["<p>Intro line:</p>",
                          '<div class="d-table" tabindex="0" role="region" aria-label="Table"><table>'])
        self.assertEqual(self.html("a | b\n|---|"), "<p>a | b\n|---|</p>")

    def test_duplicate_anchors_count_from_one_and_a_fragment_is_percent_decoded(self):
        page = markdown.render("## Goal\n\n## Goal\n\n## \u65e5\u672c\n\n## \u4e2d\u6587\n\n"
                               "[a](#Goal-1) [b](notes/plan.md#Next%20step)", resolve)
        self.assertEqual([h.anchor for h in headings(page)], ["md-goal", "md-goal-1", "md-u65e5u672c", "md-u4e2du6587"])
        self.assertIn('href="#/doc/current.md#md-goal-1"', page.html)
        self.assertIn('href="#/doc/notes/plan.md#md-next-step"', page.html)

    def test_tabs_inside_fenced_code_stay_tabs(self):
        self.assertEqual(self.html("```\n\tcode\n```"), "<pre><code>\tcode\n</code></pre>")
        self.assertIn("<pre><code>\tcode\n</code></pre>", self.html("- item\n\n  ```\n  \tcode\n  ```"))
        self.assertIn("<li>deep</li>", self.html("- top\n\t- deep"))

    def test_a_run_of_more_than_three_emphasis_marks_is_text(self):
        self.assertEqual(self.html("****a**** and ***b***"), "<p>****a**** and <em><strong>b</strong></em></p>")
        self.assertNotIn("<strong>", self.html("*" * 5000 + "a" + "*" * 5000))

    def test_a_link_that_cannot_be_made_is_shown_whole_with_nothing_linked_inside(self):
        self.assertEqual(self.html("[x](my notes/plan.md) and [T12](a b)"),
                         "<p>[x](my notes/plan.md) and [T12](a b)</p>")
        self.assertEqual(self.html("![x](my pic.png) T12"),
                         '<p>![x](my pic.png) <a class="d-ref" href="#/task/T12">T12</a></p>')

    def test_a_budget_that_cuts_the_rendering_short_sets_the_trimmed_flag(self):
        table = "|" + "h|" * 10 + "\n|" + "-|" * 10 + "\n" + ("|" + "c|" * 10 + "\n") * 2000
        page = markdown.render(table, resolve)
        self.assertEqual((page.failed, page.trimmed), (False, False))
        self.assertEqual(page.html.count("<td>"), 20000)
        self.assertTrue(markdown.render(">" * 40 + " deep", resolve).trimmed)
        self.assertTrue(markdown.render("[a](b) " + "[a](" * 60000, resolve).trimmed)
        self.assertFalse(markdown.render("## A\n\n- x\n", resolve).trimmed)

    def test_bidirectional_controls_refuse_an_address_and_are_dropped_from_text(self):
        self.assertEqual(self.html("https://a.example/\u202ex [b](https://a.example/\u2066y) c\u202ed"),
                         "<p>https://a.example/x [b](https://a.example/y) cd</p>")
        self.assertEqual(markdown.render("T1", lambda kind, target: "#/task/\u202eT1").html,
                         '<p><span class="d-broken">T1</span></p>')

    def test_an_ordered_list_start_past_four_digits_is_left_out(self):
        self.assertTrue(self.html("9999. a").startswith('<ol start="9999">'))
        self.assertTrue(self.html("999999999. a").startswith("<ol>"))

    def test_front_matter_is_read_by_the_kits_front_matter_reader(self):
        page = markdown.render('---\ntitle: "A: b"\ntags: [x, "y z"]\nstatus: killed  # see T12\n'
                               '# a comment line\nnot a pair\n---\nBody', resolve)
        self.assertEqual(page.html.split("\n")[2:5], [
            '<tr><th scope="row">title</th><td>A: b</td></tr>',
            '<tr><th scope="row">tags</th><td>x, y z</td></tr>',
            '<tr><th scope="row">status</th><td>killed  # see <a class="d-ref" href="#/task/T12">T12</a></td></tr>',
        ])

    def test_front_matter_with_long_runs_of_spaces_reads_in_linear_time(self):
        page, spent = timed("---\nk: a" + " " * 999980 + "x\n---\n")
        self.assertLess(spent, LARGE_BUDGET)
        self.assertIn("<td>a  x</td>", page.html)


INVISIBLE = ("​", "‌", "‍", "‎", "‏", "؜", "⁠", "⁤", "﻿", "᠎",
             "­", "")


class SecondPass(unittest.TestCase):
    """Edge cases of the reader: nested openings, a slow caller, long logs, headings outside ASCII, hidden characters."""

    def html(self, text):
        return markdown.render(text, resolve).html

    def test_openings_past_the_cap_are_text_and_a_link_after_them_still_works(self):
        page = markdown.render("![" * 40 + "a" + "](x.png)" * 40, resolve)
        self.assertEqual((page.failed, page.trimmed), (False, True))
        self.assertEqual(page.html.count("<img"), 1)
        self.assertTrue(page.html.startswith("<p>" + "![" * (40 - markdown.MAX_OPEN) + "<img "))
        page = markdown.render("[" * 40 + "[the plan](notes/plan.md)", resolve)
        self.assertEqual(page.html, '<p>' + "[" * 40 + '<a class="d-ref" href="#/doc/notes/plan.md">the plan</a></p>')
        self.assertTrue(page.trimmed)

    def test_a_picture_inside_a_link_is_untouched_by_the_cap(self):
        page = markdown.render("[![chart](figures/heat.png)](notes/plan.md)", resolve)
        self.assertEqual(page.html, '<p><a class="d-ref" href="#/doc/notes/plan.md"><img '
                                    'src="/api/file?path=figures%2Fheat.png" alt="chart" loading="lazy"></a></p>')
        self.assertFalse(page.trimmed)

    def test_the_caller_is_asked_once_for_each_different_reference(self):
        caller = Counting()
        page = markdown.render("T12 T12 A7 A7 [[canopy-threshold]] [[canopy-threshold]] notes/plan.md\n\n"
                               "[a](notes/plan.md) [b](notes/plan.md) ![x](figures/heat.png) ![y](figures/heat.png)\n\n"
                               "T12 [c](notes/gone.md) [d](notes/gone.md)", caller)
        self.assertEqual(set(caller.calls.values()), {1})
        self.assertEqual(len(caller.calls), 6)
        self.assertEqual(page.html.count('href="#/task/T12"'), 3)
        self.assertEqual(page.html.count('class="d-broken"'), 2)

    def test_past_the_number_of_references_the_rest_are_plain_text_and_the_page_says_shown_in_part(self):
        caller = Counting(lambda kind, target: "#/doc/" + target)
        text = "\n\n".join(" ".join("n%d/x%d.md" % (j, i) for i in range(500)) for j in range(5))
        page = markdown.render(text + "\n\nT12", caller)
        self.assertEqual(caller.total, markdown.MAX_RESOLVES)
        self.assertEqual((page.failed, page.trimmed), (False, True))
        self.assertIn('<a class="d-ref" href="#/doc/n3/x499.md">n3/x499.md</a>', page.html)
        self.assertTrue(page.html.endswith(" n4/x499.md</p>\n<p>T12</p>"))

    def test_links_inside_the_file_ask_the_caller_once_and_take_the_form_of_its_answer(self):
        caller = Counting()
        page = markdown.render("".join("## h%d\n" % i for i in range(3000)) + "\n[last](#h2999)", caller)
        self.assertEqual(caller.total, 1)
        self.assertEqual(page.html.count('class="d-self"'), 3000)
        self.assertIn('<a class="d-ref" href="#/doc/current.md#md-h2999">last</a>', page.html)
        self.assertFalse(page.trimmed)
        other = Counting(lambda kind, target: "#/doc/current.md?at=" + target[1:])
        page = markdown.render("## a\n\n## b", other)
        self.assertEqual(other.total, 2)
        self.assertIn('href="#/doc/current.md?at=md-b"', page.html)
        caller = Counting()
        page = markdown.render(" ".join("n%d.md" % i for i in range(2100)) + "\n\n## Late\n\n## Later", caller)
        self.assertEqual(caller.total, markdown.MAX_RESOLVES + 1)
        self.assertEqual(page.html.count('class="d-self"'), 2)
        for answer in (None, markdown.PLAIN):
            quiet = Counting(lambda kind, target, answer=answer: answer)
            page = markdown.render("## a\n\n## b\n\n[c](#a)", quiet)
            self.assertEqual((quiet.total, page.html.count("<a ")), (1, 0))

    def test_a_long_log_of_dated_lines_renders_in_full(self):
        lines = ["# Cool the north wing", "", "## Log", ""]
        lines += ["- 2026-03-09 · step %d, see T3 · 3f9a1c2e" % i for i in range(25000)]
        page, spent = timed("\n".join(lines))
        self.assertEqual((page.failed, page.trimmed), (False, False))
        self.assertEqual(len(entries(page)), 25000)
        self.assertEqual(entries(page)[-1].text, "step 24999, see T3")
        self.assertLess(spent, LARGE_BUDGET)

    def test_a_log_past_the_budget_renders_in_part_and_never_as_failed(self):
        lines = ["## Log", ""] + ["- 2026-03-09 · s%d · 3f9a1c2e" % i for i in range(40000)]
        page, spent = timed("\n".join(lines))
        self.assertEqual((page.failed, page.trimmed), (False, True))
        self.assertEqual(len(entries(page)), markdown.MAX_UNITS - 1)
        self.assertTrue(page.html.endswith("<li>2026-03-09 · s39999 · 3f9a1c2e</li>\n</ul>"))
        self.assertEqual(problems(page), [])
        self.assertLess(spent, LARGE_BUDGET)

    def test_headings_outside_ascii_each_keep_an_id_of_their_own_that_a_fragment_lands_on(self):
        page = markdown.render("## 日本\n\n## 中文\n\n## Section\n\n## Ünïcödé\n\n"
                               "## Café\n\n[a](#中文) [b](notes/plan.md#日本) [c](#Section) "
                               "[d](#%E4%B8%AD%E6%96%87) [e](#Café)", resolve)
        self.assertEqual([h.anchor for h in headings(page)],
                         ["md-u65e5u672c", "md-u4e2du6587", "md-section", "md-unicode", "md-cafe"])
        for href in ("#/doc/current.md#md-u4e2du6587", "#/doc/notes/plan.md#md-u65e5u672c",
                     "#/doc/current.md#md-section", "#/doc/current.md#md-cafe"):
            self.assertIn('href="%s"' % href, page.html)
        self.assertEqual(page.html.count('href="#/doc/current.md#md-u4e2du6587"'), 3)
        self.assertEqual(problems(page), [])

    def test_an_id_from_a_long_heading_outside_ascii_stays_within_its_length(self):
        self.assertEqual(markdown.anchor_for("日" * 500), "md-" + "u65e5" * 16)
        self.assertEqual(markdown.anchor_for("✓ ✗"), "md--")

    def test_an_address_holding_an_invisible_character_is_shown_as_text(self):
        for mark in INVISIBLE:
            with self.subTest(mark="U+%04X" % ord(mark)):
                caller = Counting()
                text = ("[a](https://good.example/{0}x) https://good.example/{0}y <https://good.example/{0}z> "
                        "[b](notes/pl{0}an.md) ![c](figures/he{0}at.png) [d](mailto:a{0}@example.org)").format(mark)
                page = markdown.render(text, caller)
                self.assertNotIn("<a ", page.html)
                self.assertNotIn("<img", page.html)
                self.assertEqual(caller.total, 0)
                answered = markdown.render("T1 ![x](figures/heat.png)", lambda kind, target: (
                    "#/task/T1" if kind == markdown.TASK else "/api/file?path=x.png") + mark)
                self.assertEqual(answered.html,
                                 '<p><span class="d-broken">T1</span> <span class="d-broken">x</span></p>')

    def test_a_link_whose_text_is_an_address_of_another_host_is_shown_as_text_with_its_address(self):
        self.assertEqual(self.html("[https://good.example](https://evil.example)"),
                         "<p>https://good.example (https://evil.example)</p>")
        self.assertEqual(self.html("[sign in at https://good.example/a now](https://evil.example/b)"),
                         "<p>sign in at https://good.example/a now (https://evil.example/b)</p>")
        self.assertEqual(self.html("![www.good.example](https://evil.example/p.png)"),
                         "<p>www.good.example (https://evil.example/p.png)</p>")
        for same in ("[https://Good.Example:8080/a](https://good.example/b)",
                     "[www.good.example](https://good.example/)", "[the good site](https://evil.example)",
                     "[README.md](https://evil.example/README.md)"):
            with self.subTest(text=same):
                self.assertIn('<a class="d-out"', self.html(same))

    def test_a_bare_path_is_linked_only_when_written_from_the_projects_root(self):
        self.assertEqual(self.html("see notes/plan.md, ./notes/plan.md and ../notes/plan.md"),
                         '<p>see <a class="d-ref" href="#/doc/notes/plan.md">notes/plan.md</a>, '
                         './notes/plan.md and ../notes/plan.md</p>')


class Growth(unittest.TestCase):
    """Each guard against work that grows faster than the input, measured from a size the unguarded code finishes."""

    def render(self, text):
        markdown.render(text, resolve)

    def assertLinear(self, make, size=1000):
        self.assertLess(growth(self.render, make, size), SLACK * TIMES)

    @staticmethod
    def nested(opening, closing, pad=400):
        """Openings nested as deep as the size allows, each closed after a stretch of plain text."""
        def make(n):
            depth = n // (len(opening) + len(closing) + pad)
            return opening * depth + "a" + (closing + "z" * pad) * depth
        return make

    def test_a_web_address_before_closing_parentheses_grows_linearly(self):
        self.assertLinear(lambda n: "https://a.example/" + ")" * n)

    def test_a_web_address_before_full_stops_grows_linearly(self):
        self.assertLinear(lambda n: "https://a.example/" + "." * n)

    def test_a_line_of_backticks_grows_linearly(self):
        self.assertLinear(lambda n: "a" + "`" * n)

    def test_deep_quotes_with_lazy_lines_grow_linearly(self):
        self.assertLinear(lambda n: ">" * 16 + " a\n" + "b\n" * n)

    def test_quotes_and_lists_with_lazy_lines_grow_linearly(self):
        self.assertLinear(lambda n: "> - " * 8 + "a\n" + "b\n" * n)

    def test_deep_lists_with_lazy_lines_grow_linearly(self):
        self.assertLinear(lambda n: "".join("  " * i + "- a\n" for i in range(16)) + "b\n" * n)

    def test_nested_pictures_with_outside_addresses_grow_linearly(self):
        self.assertLinear(self.nested("![", "](http://e.x/)"), 4000)

    def test_nested_links_that_cannot_be_made_grow_linearly(self):
        self.assertLinear(self.nested("[", "](b c)"), 4000)

    def test_nested_pictures_from_the_project_grow_linearly(self):
        self.assertLinear(self.nested("![", "](x.png)"), 4000)

    def test_the_caller_is_asked_a_bounded_number_of_times_however_many_references_a_file_holds(self):
        def asked(count):
            caller = Counting()
            markdown.render("\n\n".join(" ".join("n%d/x%d.md" % (j, i) for i in range(500))
                                         for j in range(count // 500)), caller)
            return caller.total
        self.assertEqual(asked(1000), 1000)
        self.assertEqual(asked(8000), markdown.MAX_RESOLVES)

    def test_code_spans_past_their_own_budget_leave_the_real_links_after_them_linked(self):
        caller = Counting()
        spans = " ".join("`w%d`" % i for i in range(markdown.MAX_CODE_RESOLVES + 1))
        page = markdown.render(spans + "\n\n[the first task](tasks/T12.md), [[canopy-threshold]] and T12", caller)
        self.assertEqual(caller.total, markdown.MAX_CODE_RESOLVES + 3)
        self.assertTrue(page.html.endswith(
            '<p><a class="d-ref" href="#/doc/tasks/T12.md">the first task</a>, '
            '<a class="d-ref" href="#/idea/canopy-threshold">[[canopy-threshold]]</a> and '
            '<a class="d-ref" href="#/task/T12">T12</a></p>'), page.html[-400:])
        self.assertIn("<code>w%d</code>" % markdown.MAX_CODE_RESOLVES, page.html)


def every_kind_answer():
    """What the dashboard answers for the every-kind page laid into the demo's docs/, under the pinned clock."""
    from .test_state import lay_demo
    with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {clock.PIN: support.PINNED}):
        root = lay_demo(Path(folder))
        shutil.copyfile(str(EVERY_KIND), str(root / EVERY_KIND_PATH))
        return state.answer_doc(state.Project(root, "every-kind"), EVERY_KIND_PATH)


def every_kind_text(answer):
    return EVERY_KIND_HEAD + json.dumps(answer, ensure_ascii=False, indent=1) + ";\n"


class EveryKind(unittest.TestCase):
    """The made-up page with every kind of name, rendered on the demo: what links, what stays code."""

    @classmethod
    def setUpClass(cls):
        cls.answer = every_kind_answer()
        cls.html = cls.answer["doc"]["html"]

    def test_the_page_check_draws_the_answer_the_dashboard_gives_today(self):
        self.assertEqual(EVERY_KIND_PAGE.read_text(encoding="utf-8"), every_kind_text(self.answer),
                         "run `python3 -m tests.test_markdown --every-kind`")

    def test_each_kind_that_resolves_is_a_link_with_its_code_look(self):
        for text, address in (("T3", "#/task/T3"), ("A7", "#/ask/A7"), ("canopy-threshold", "#/idea/canopy-threshold"),
                              ("urban-heat-review", "#/doc/reading/2026-03-03-urban-heat-review.md"),
                              ("tasks/T3.md", "#/doc/tasks/T3.md"),
                              ("handoffs/2026-03-09-t2-canopy-map.md", "#/doc/handoffs/2026-03-09-t2-canopy-map.md"),
                              ("first-fit.md#the-result", "#/doc/docs/first-fit.md#md-the-result"),
                              ("3f9a1c2e", "#board=3f9a1c2e"),
                              ("3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "#board=3f9a1c2e")):
            with self.subTest(text=text):
                self.assertIn(code_link(text, address), self.html)

    def test_each_kind_that_does_not_resolve_stays_plain_code(self):
        for text in ("T77", "A77", "no-such-idea", "CLAUDE.md", "scripts/fit.py", "data/raw/sensors/", "tasks/T77.md",
                     "0f3a9c21", "9f8e7d6c", "scripts/fit.py:12", "data/clean/", "javascript:alert(1)",
                     "../tasks/T3.md", "./tasks/T3.md", "T3&quot;", "T3\u200f", "a1" * 300):
            with self.subTest(text=text[:20]):
                self.assertIn("<code>%s</code>" % text, self.html)
                self.assertNotIn(">" + "<code>%s</code></a>" % text, self.html)

    def test_prose_links_ids_wiki_references_and_listed_paths_but_not_slugs_or_session_ids(self):
        self.assertIn('In prose: <a class="d-ref" href="#/task/T3">T3</a> and <a class="d-ref" href="#/ask/A7">A7</a>',
                      self.html)
        self.assertIn('A bare path in prose: <a class="d-ref" href="#/doc/tasks/T3.md">tasks/T3.md</a>', self.html)
        self.assertIn("stays a word: canopy-threshold.", self.html)
        self.assertIn("a session id stays text: 3f9a1c2e.", self.html)

    def test_fenced_code_is_left_as_it_is(self):
        self.assertIn("<pre><code>T3 A7 tasks/T3.md 3f9a1c2e canopy-threshold\n`T3`\n</code></pre>", self.html)

    def test_the_page_keeps_the_readers_lists(self):
        page = markdown.Page(self.html, "", ())
        self.assertEqual(problems(page), [])
        self.assertEqual(len(re.findall(r'href="#board=', self.html)), 2)


if __name__ == "__main__":
    if sys.argv[1:] == ["--every-kind"]:
        EVERY_KIND_PAGE.write_text(every_kind_text(every_kind_answer()), encoding="utf-8")
    else:
        unittest.main()
