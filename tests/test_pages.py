"""The kit's pages: the README, the security page, the changelog, the guide for contributors and the pages of docs/."""
import json
import re
import shlex
import unittest
from pathlib import Path

from tests import support

from hitw import __released__, __version__, brand, cli, config, doctor

ROOT = support.ROOT
README = ROOT / "README.md"
SECURITY = ROOT / "SECURITY.md"
SETUP = ROOT / "SETUP.md"
DOCS = ROOT / "docs"
# The page that holds what a person types by hand: the install lines, the turn-on, the removal and update lines.
INSTALL = DOCS / "install.md"
TOP_PAGES = [README, SECURITY, ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md"]
# The page of each piece, by the piece's id.
PIECE_PAGES = {
    "rules": "rules.md", "tasks": "tasks-and-handoffs.md", "ideas": "ideas.md", "two_repos": "two-repositories.md",
    "reporting": "three-lines.md", "dashboard": "dashboard.md", "roles": "helpers-and-review.md",
}
# A page under docs/ that another package wrote, held to every rule here but the length.
LONGER = {"helpers-and-review.md", "architecture.md"}
# A page of a piece that may run past 60 lines, and its own limit.
LIMITS = {"dashboard.md": 100}
# A page under docs/ that belongs to no piece, and its own limit.
OTHER_PAGES = {"updating.md": 48, "why.md": 60, "install.md": 85}
MARKERS = ("POST-LINK", "SCREENSHOT")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SPAN = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6} +(.+?) *#*$", re.M)
PAGE_WORD = re.compile(r"\bthe page\b", re.I)
HOME_PATH = re.compile(r"/(?:Users|home)/[A-Za-z]|[A-Za-z]:\\Users\\")
YEAR = re.compile(r"(?<![\d.,])(?:19|20)\d\d(?![\d.,]\d)")
HIGH_ID = re.compile(r"\bT(?:9\d|[1-9]\d{2,})\b|\bA(?:9\d\d|[1-9]\d{3,})\b")
# The changelog's one dated line: its heading, the version and the release's date.
RELEASE_HEADING = re.compile(r"^## \d+\.\d+\.\d+ · \d{4}-\d\d-\d\d$")
TABLE_ROW = re.compile(r"^\| `([^`]+)` \| (.+?) \| (.+?) \| (.+?) \|$")


def text(path):
    return path.read_text(encoding="utf-8")


def pages():
    """Every page this package checks: the four at the root and each page under docs/."""
    return TOP_PAGES + sorted(DOCS.glob("*.md"))


def code_lines(body):
    """The lines of fenced blocks and the lines indented four spaces or more, stripped."""
    out, fence = [], None
    for line in body.split("\n"):
        opened = FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
            else:
                out.append(line.strip())
        elif opened:
            fence = opened.group(1)
        elif line.startswith("    ") and line.strip():
            out.append(line.strip())
    return out


def command_lines(body):
    """Every command line a page shows: a code line or an inline span that begins with the tool's handle, after an
    optional `! `, or with `claude plugin`."""
    starts = re.compile(r"^(?:! )?%s(?: |$)|^claude plugin " % re.escape(brand.HANDLE))
    found = [line for line in code_lines(body) if starts.match(line)]
    found += [span for span in SPAN.findall(body) if starts.match(span)]
    return found


def setup_lines():
    return {line.strip() for line in text(SETUP).split("\n") if line.strip()}


def removal_lines():
    """Claude Code's commands that uninstall and update the plugin, as the install page gives them, from the manifests."""
    plugin = json.loads(text(ROOT / ".claude-plugin" / "plugin.json"))["name"]
    market = json.loads(text(ROOT / ".claude-plugin" / "marketplace.json"))["name"]
    return {
        "claude plugin uninstall %s@%s --scope local" % (plugin, market),
        "claude plugin marketplace remove %s --scope local" % market,
        "claude plugin marketplace update %s" % market,
        "claude plugin update %s@%s --scope local" % (plugin, market),
    }


def install_lines():
    """The two lines setup shows that install the plugin."""
    return {line for line in setup_lines() if line.startswith(("claude plugin marketplace add ",
                                                               "claude plugin install "))}


def taken_by_the_parser(line):
    """Whether the tool's parser takes a command line, with or without its leading `! `."""
    words = shlex.split(line)
    if words[:1] == ["!"]:
        words = words[1:]
    if words[:1] != [brand.HANDLE]:
        return False
    try:
        cli.parser().parse_args(words[1:])
    except Exception:
        return False
    return True


def anchor(heading):
    """The fragment GitHub gives a heading: lower case, marks other than hyphens and underscores dropped, spaces to
    hyphens."""
    plain = re.sub(r"`|\*\*|\[|\]\([^)]*\)", "", heading).lower()
    return re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")


def anchors(path):
    return {anchor(found) for found in HEADING.findall(text(path))}


def links(path):
    """Every link of a page to a file of the repository, as (target path, fragment or None)."""
    out = []
    for target in LINK.findall(text(path)):
        if re.match(r"^[a-z]+:", target):
            continue
        file_part, _, fragment = target.partition("#")
        out.append(((path.parent / file_part).resolve() if file_part else path, fragment or None))
    return out


def security_table(body):
    """The rows of the security page's table of paths, as (path, what it holds, who writes it, travels)."""
    part = body.split("\n## Every path the kit reads or writes\n", 1)[1].split("\n## ", 1)[0]
    return [match.groups() for match in map(TABLE_ROW.match, part.split("\n")) if match]


class Paths(unittest.TestCase):

    def test_the_security_pages_table_equals_doctors_list_entry_for_entry(self):
        rows = security_table(text(SECURITY))
        self.assertGreater(len(rows), 30)
        self.assertEqual([(path, holds) for path, holds, _who, _travels in rows], list(doctor.PATHS))

    def test_each_row_says_who_writes_it_and_whether_it_travels(self):
        for path, _holds, who, travels in security_table(text(SECURITY)):
            self.assertTrue(who.strip() and travels.strip(), path)

    def test_the_comparison_fails_when_either_side_gains_or_loses_an_entry(self):
        body = text(SECURITY)
        rows = security_table(body)
        lost = body.replace("| `%s` |" % rows[3][0], "| `gone` |", 1)
        self.assertNotEqual([row[:2] for row in security_table(lost)], list(doctor.PATHS))
        gained = list(doctor.PATHS) + [(".ledger/new", "a new file")]
        self.assertNotEqual([row[:2] for row in rows], gained)
        self.assertNotEqual([row[:2] for row in rows[:-1]], list(doctor.PATHS))


class Commands(unittest.TestCase):

    def test_every_command_line_a_page_shows_is_taken_by_the_parser_or_is_a_line_of_setup(self):
        known = setup_lines() | removal_lines()
        seen = 0
        for path in pages():
            for line in command_lines(text(path)):
                seen += 1
                self.assertTrue(line in known or taken_by_the_parser(line), "%s: %s" % (path.name, line))
        self.assertGreater(seen, 8)

    def test_the_install_lines_and_the_turn_on_are_setups_own(self):
        body = text(INSTALL)
        plugin_lines = [line for line in code_lines(body) if line.startswith("claude plugin ")]
        self.assertEqual(len(plugin_lines), 2)
        for line in plugin_lines + ["! %s init" % brand.HANDLE]:
            self.assertIn(line, setup_lines())
            self.assertIn(line, code_lines(body))

    def test_the_install_page_gives_the_uninstall_and_update_lines_for_the_manifests_names(self):
        body = text(INSTALL)
        self.assertFalse([line for line in command_lines(text(README)) if line.startswith("claude plugin ")])
        shown = {line for line in command_lines(body) if line.startswith("claude plugin ")} - install_lines()
        self.assertEqual(len(install_lines()), 2)
        self.assertEqual(shown, removal_lines())
        part = " ".join(body.split("\n## Taking it out again\n", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("the eight `Bash(%s …)` lines in `.claude/settings.local.json`" % brand.HANDLE, part)
        self.assertIn("`cleanupPeriodDays` in `~/.claude/settings.json`", part)
        self.assertIn("then start Claude Code again", part)

    def test_a_line_the_parser_refuses_and_setup_lacks_is_caught(self):
        for line in ("%s remove everything" % brand.HANDLE, "%s ask answer" % brand.HANDLE,
                     "claude plugin uninstall x"):
            self.assertFalse(line in setup_lines() or taken_by_the_parser(line), line)
        self.assertTrue(taken_by_the_parser("! %s doctor --tidy" % brand.HANDLE))

    def test_the_sentence_to_the_agent_names_the_repository_the_manifest_names(self):
        plugin = json.loads(text(ROOT / ".claude-plugin" / "plugin.json"))
        sentence = "Read %s and set up my project with it. Ask me each choice." % plugin["homepage"]
        self.assertIn(sentence, code_lines(text(README)))


class Promises(unittest.TestCase):
    """What the pages say about Claude Code, held to one statement each."""

    def test_the_readme_gives_one_version_floor_for_the_plugin(self):
        body = " ".join(text(README).split())
        self.assertIn("The plugin (pieces 5 to 7) needs version 2.1.328 or later", body)
        found = set(re.findall(r"\b2\.1\.\d+\b", body))
        self.assertEqual(found, {"2.1.328", "2.1.332"})

    def test_a_prompt_before_each_call_is_promised_only_in_claude_codes_default_mode_once_per_page(self):
        for path in (INSTALL, SETUP):
            body = " ".join(text(path).split())
            self.assertEqual(body.count("In Claude Code's default mode"), 1, path.name)
            self.assertEqual(len(re.findall(r"In a mode where (?:you|the person) told Claude Code not to ask, it does "
                                            r"not|in a mode where the person told Claude Code not to ask, it does not",
                                            body)), 1, path.name)
            self.assertIsNone(re.search(r"\bstill ask\b", body), path.name)

    def test_the_long_name_of_setup_is_given_once(self):
        long_name = "/%s:setup" % json.loads(text(ROOT / ".claude-plugin" / "plugin.json"))["name"]
        self.assertEqual(sum(text(path).count(long_name) for path in pages() + [SETUP]), 1)
        self.assertIn(long_name, text(INSTALL))

    def test_the_web_helpers_start_without_the_rules_files_and_the_pages_say_what_they_still_see(self):
        found = 0
        for name in ("researcher", "verifier"):
            body = text(ROOT / "agents" / ("%s.md" % name))
            head = body.split("\n---\n", 1)[0]
            self.assertIn("\ntools: WebSearch, WebFetch\n", head + "\n")
            self.assertIn("\nomitClaudeMd: true", head)
            self.assertNotIn("never both", body)
            self.assertIn("snapshot of the repository", body)
            found += 1
        self.assertEqual(found, 2)
        page = " ".join(text(DOCS / "helpers-and-review.md").split())
        self.assertNotIn("never both", page)
        self.assertIn("nothing turns that off", page)
        self.assertIn("a web helper sees them", page)

    def test_the_front_doors_lines_are_on_the_pages(self):
        self.assertIn("[AGENTS.md](AGENTS.md); [llms.txt](llms.txt) lists the files to read", " ".join(
            text(README).split()))
        self.assertIn("To cite the kit, use [CITATION.cff](CITATION.cff).", text(README))
        self.assertIn("[docs/architecture.md](docs/architecture.md)", text(ROOT / "CONTRIBUTING.md"))
        self.assertIn("A report about conduct takes the same route", " ".join(text(SECURITY).split()))


class Links(unittest.TestCase):

    def test_every_link_to_a_file_of_the_repository_resolves_with_its_anchor(self):
        seen = 0
        for path in pages():
            for target, fragment in links(path):
                seen += 1
                self.assertTrue(target.is_file(), "%s: %s" % (path.name, target))
                self.assertTrue(str(target).startswith(str(ROOT)), "%s: %s" % (path.name, target))
                if fragment:
                    self.assertIn(fragment, anchors(target), "%s: %s#%s" % (path.name, target.name, fragment))
        self.assertGreater(seen, 15)

    def test_the_anchor_rule_matches_githubs_for_the_headings_used_here(self):
        self.assertEqual(anchor("How an answer reaches a session"), "how-an-answer-reaches-a-session")
        self.assertEqual(anchor("The grammar, as the hook reads it"), "the-grammar-as-the-hook-reads-it")
        self.assertEqual(anchor("Step 0 · Look, then say what you found"), "step-0--look-then-say-what-you-found")

    def test_the_seven_pieces_appear_in_setups_order_each_linking_to_its_page(self):
        order = [piece["id"] for piece in sorted((json.loads(text(p)) for p in (ROOT / "pieces").glob("*.json")),
                                                 key=lambda piece: piece["order"])]
        self.assertEqual(order, list(config.PIECES))
        body = text(README)
        table = [line for line in body.split("\n") if re.match(r"^\| [1-7] \|", line)]
        self.assertEqual(len(table), 7)
        named = [re.search(r"\(docs/([a-z-]+\.md)\)", line).group(1) for line in table]
        self.assertEqual(named, [PIECE_PAGES[piece] for piece in config.PIECES])
        for page in named:
            self.assertTrue((DOCS / page).is_file(), page)


class Wording(unittest.TestCase):

    def test_no_page_says_the_page_or_holds_a_home_path_a_year_or_a_high_id(self):
        found = pages()
        self.assertGreaterEqual(len(found), 11)
        for path in found:
            for n, line in enumerate(text(path).split("\n"), 1):
                where = "%s:%d" % (path.name, n)
                self.assertIsNone(PAGE_WORD.search(line), where)
                self.assertIsNone(HOME_PATH.search(line), where)
                self.assertIsNone(YEAR.search(RELEASE_HEADING.sub("", line)), where)
                self.assertIsNone(HIGH_ID.search(line), where)

    def test_the_word_checks_catch_what_they_are_for(self):
        for line, pattern in (("open the page", PAGE_WORD), ("/Us" "ers/someone/x", HOME_PATH), ("in 2031", YEAR),
                              ("T%d" % 90, HIGH_ID), ("A%d" % 900, HIGH_ID), ("T%d" % 1234, HIGH_ID)):
            self.assertIsNotNone(pattern.search(line), line)
        for line, pattern in (("a web page", PAGE_WORD), ("~/.claude/settings.json", HOME_PATH),
                              ("version 2.1.2077", YEAR), ("14,000 lines", YEAR), ("port 49152", YEAR),
                              ("T89", HIGH_ID), ("A899", HIGH_ID)):
            self.assertIsNone(pattern.search(line), line)

    def test_the_readme_is_120_lines_or_fewer_and_each_page_of_docs_60_or_fewer_or_its_own_limit(self):
        self.assertLessEqual(len(text(README).rstrip("\n").split("\n")), 120)
        written = [p for p in sorted(DOCS.glob("*.md")) if p.name not in LONGER]
        wanted = (set(PIECE_PAGES.values()) | set(OTHER_PAGES)) - LONGER
        self.assertEqual(sorted(p.name for p in written), sorted(wanted))
        self.assertLessEqual(set(LIMITS), {p.name for p in written})
        for path in written:
            limit = LIMITS.get(path.name, OTHER_PAGES.get(path.name, 60))
            self.assertLessEqual(len(text(path).rstrip("\n").split("\n")), limit, path.name)

    def test_no_release_marker_is_left_and_the_readme_shows_the_dashboard_and_links_the_post(self):
        for marker in MARKERS:
            for path in pages():
                self.assertNotIn("\n%s\n" % marker, text(path), "%s: %s" % (path.name, marker))
        for name in ("dashboard-dark.png", "dashboard-light.png"):
            self.assertIn("docs/images/" + name, text(README))
            self.assertEqual((ROOT / "docs" / "images" / name).read_bytes()[:8], b"\x89PNG\r\n\x1a\n", name)
        self.assertRegex(text(README), r"\]\(https://[a-z.]+/[a-z/-]*posts/[a-z-]+/\)")

    def test_the_readme_opens_with_the_wordmark_for_both_themes_drawn_as_outlines(self):
        first = text(README).split("\n")[0]
        self.assertTrue(first.startswith("<picture>") and first.endswith("</picture>"), first)
        self.assertIn('media="(prefers-color-scheme: dark)" srcset="docs/images/wordmark-dark.svg"', first)
        self.assertIn('src="docs/images/wordmark-light.svg"', first)
        self.assertRegex(first, r'<img alt="[a-z-]+" ')
        marks = [text(ROOT / "docs" / "images" / name) for name in ("wordmark-dark.svg", "wordmark-light.svg")]
        for mark in marks:
            self.assertTrue(mark.startswith('<svg xmlns="http://www.w3.org/2000/svg" '))
            for part in ("<text", "font-family", "<style", "<script", "<image", "href"):
                self.assertNotIn(part, mark)
        self.assertNotEqual(marks[0], marks[1])

    def test_the_changelog_holds_one_entry_headed_by_the_version_and_its_date_of_thirteen_lines_at_most(self):
        body = text(ROOT / "CHANGELOG.md")
        entries = re.findall(r"(?m)^## (.+)$", body)
        self.assertEqual(entries, ["%s · %s" % (__version__, __released__)])
        lines = [line for line in body.split("## " + entries[0], 1)[1].split("\n") if line.strip()]
        self.assertLessEqual(len(lines), 13)

    def test_the_guide_for_contributors_is_60_lines_or_fewer(self):
        self.assertLessEqual(len(text(ROOT / "CONTRIBUTING.md").rstrip("\n").split("\n")), 60)

    def test_the_guide_for_contributors_gives_the_releases_three_steps(self):
        part = " ".join(text(ROOT / "CONTRIBUTING.md").split("\n## Making a release\n", 1)[1].split("\n## ")[0].split())
        for words in ("`__version__` in `lib/%s/__init__.py`" % brand.HANDLE, "`.claude-plugin/plugin.json`",
                      "`__released__`", "`## <version> · <date>`", "`tests/test_release.py`",
                      "`templates/released.json`"):
            self.assertIn(words, part)


def flat(path):
    return " ".join(text(path).split())


class PlatformAndPrivacy(unittest.TestCase):
    """What the pages say about running Claude Code's commands, its sandbox, its idle notice, the setup's window
    check, the usage cell, a reply's text in the log and the paths the records keep."""

    def test_each_uninstall_and_update_line_is_said_to_run_in_the_projects_folder(self):
        part = " ".join(text(INSTALL).split("\n## Taking it out again\n", 1)[1].split("\n## ")[0].split())
        self.assertIn("- The plugin, in the project's folder: `claude plugin uninstall", part)
        self.assertIn("Out of every project on this machine at once: `claude plugin marketplace remove", part)
        self.assertIn("- Updating ([how](updating.md)), in the project's folder: `claude plugin marketplace update",
                      part)
        self.assertIn("In your own terminal, in the project's folder: the first refreshes", flat(DOCS / "updating.md"))
        setup = " ".join(text(SETUP).split("Either way, show the update by hand", 1)[1].split())
        self.assertTrue(setup.startswith(", in their terminal here:"), setup[:40])

    def test_the_sandbox_is_named_where_the_dashboard_is_started(self):
        for path in (DOCS / "dashboard.md", ROOT / "skills" / "dashboard" / "SKILL.md"):
            body = flat(path)
            self.assertIn("sandbox, when on, stops it", body, path.name)
            self.assertIn("in their own terminal" if path.name == "SKILL.md" else "in your own terminal", body)
            self.assertIn("`command -v %s`" % brand.HANDLE, body, path.name)

    def test_the_tool_is_typed_after_a_bang_in_a_session_or_by_its_full_path_in_a_terminal(self):
        body = flat(DOCS / "dashboard.md")
        self.assertNotIn("in a session or in a terminal", body)
        self.assertIn("after `!` in a session, or in a terminal by the tool's full path (`command -v %s` in a "
                      "session)" % brand.HANDLE, body)

    def test_the_idle_notice_is_said_to_come_at_a_prompt_and_not_at_a_permission_prompt(self):
        row = [line for line in text(DOCS / "three-lines.md").split("\n") if line.startswith("| Notification |")]
        self.assertEqual(len(row), 1)
        self.assertIn("`idle_prompt`", row[0])
        self.assertIn("a session waiting at a permission prompt stays running", row[0])
        hooks = json.loads(text(ROOT / "hooks" / "hooks.json"))["hooks"]["Notification"]
        self.assertEqual([entry["matcher"] for entry in hooks], ["idle_prompt"])

    def test_the_security_page_says_who_reads_the_window_and_how(self):
        body = flat(SECURITY)
        for words in ("when it is Claude Code itself in this project, runs "
                      "`cd <the project> && claude -p \"/autocompact\" --no-session-persistence`",
                      "Any other agent runs nothing: it reads `autoCompactWindow` from the project's "
                      "`.claude/settings.local.json`, else its `.claude/settings.json`, else the person's "
                      "`~/.claude/settings.json`",
                      "A first line that does not begin `Auto-compact window` counts as no answer"):
            self.assertIn(words, body)
        self.assertNotIn("which makes no model call", body)

    def test_a_replys_text_is_said_to_keep_only_its_bold_and_code_spans(self):
        body = flat(SECURITY)
        self.assertIn("of a reply's text, only its bold and code spans are kept as marks", body)
        self.assertNotIn("a reply's Markdown goes through the reader", body)

    def test_a_program_running_as_the_person_can_put_words_under_you(self):
        part = " ".join(text(SECURITY).split("**No protection against the same user.**", 1)[1].split("\n- ")[0].split())
        self.assertIn("run the hook itself and record, for a session, a path to a file it wrote", part)
        self.assertIn("drawn in that session's log as the person's (`you ›`), within the dashboard and nowhere else",
                      part)

    def test_the_recorded_paths_are_said_to_stay_after_the_reading_and_the_piece_go(self):
        body = flat(SECURITY)
        self.assertIn("each `file` line in `.ledger/sessions.jsonl` keeps the absolute path of a Claude Code record, "
                      "the home folder and the account name included", body)
        self.assertIn("It stays after the reading is turned off and after the dashboard piece is removed", body)

    def test_the_usage_cell_is_said_to_show_the_months_extra_spend_where_stored(self):
        self.assertIn("the plan's usage from `~/.claude.json` and, when Claude Code stored it, the month's extra "
                      "spend", flat(DOCS / "dashboard.md"))
        self.assertIn("The plan's usage, and the month's extra spend when Claude Code stored it", flat(SECURITY))
        self.assertIn("the month's extra spend", " ".join(text(SETUP).split("## Step 9")[1].split("## Step 10")[0].split()))
        self.assertIn("the month's extra spend", flat(ROOT / "skills" / "dashboard" / "SKILL.md"))

    def test_the_pages_say_the_window_check_reads_the_number_and_the_hand_off_follows_it(self):
        for name in ("rules.md", "tasks-and-handoffs.md"):
            body = flat(DOCS / name)
            self.assertIn("Where Claude Code would summarize near 400k", body, name)
            self.assertIn("Claude Code itself recommends its auto setting for cost", body, name)
            self.assertIn("(300k at 400k, 150k on a model that stops at 200k)", body, name)


if __name__ == "__main__":
    unittest.main()
