"""The front door: the files an agent or a contributor reads first, their links, paths and commands, and their forms."""
import json
import re
import shlex
import unittest

from hitw import brand

from tests import support
from tests import test_pages as pages

ROOT = support.ROOT
PACKAGE = ROOT / "lib" / brand.HANDLE
FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"
FILES = [
    "AGENTS.md", ".claude/CLAUDE.md", "llms.txt", "CITATION.cff", "CODE_OF_CONDUCT.md",
    ".github/ISSUE_TEMPLATE/bug.yml", ".github/ISSUE_TEMPLATE/idea.yml", ".github/ISSUE_TEMPLATE/config.yml",
    ".github/pull_request_template.md", "docs/architecture.md",
]
MARKDOWN = [name for name in FILES if name.endswith(".md") and name != ".claude/CLAUDE.md"] + ["llms.txt"]
# Kinds of element an issue form's body may hold.
FORM_TYPES = {"markdown", "textarea", "input", "dropdown", "checkboxes"}
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
LIST_ITEM = re.compile(r"^- \[[^\]\n]+\]\(([^)\s]+)\)(?:: .+)?$")
KEYWORD = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def text(name):
    return (ROOT / name).read_text(encoding="utf-8")


def manifest():
    return json.loads(text(".claude-plugin/plugin.json"))


def spans(name):
    """Every inline code span of a file, and every line of its code blocks."""
    body = text(name)
    return pages.SPAN.findall(body) + pages.code_lines(body)


def kit_path(span):
    """The path of the kit a span names, or None when it names a command, a project's file or a pattern."""
    span = span.strip()
    if " " in span or "<" in span or "*" in span or not re.match(r"^[\w.\-/]+$", span):
        return None
    if "/" not in span:
        return ROOT / span if re.match(r"^[A-Z_]+\.(?:md|cff|txt)$", span) else None
    if not (ROOT / span.split("/")[0]).exists():
        return None
    return ROOT / span.rstrip("/")


def outside():
    """The three addresses outside the repository that the README links, shortest first: its author's site, under
    it the page of the project the kit came out of, and under that the post on why the kit is set up as it is."""
    found = sorted({address for address in re.findall(r"\]\((https?://[^)\s]+)\)", text("README.md"))
                    if not address.startswith(manifest()["repository"])}, key=len)
    assert len(found) == 3 and found[1].startswith(found[0]) and found[2].startswith(found[1]), found
    return found


def author():
    """The site of the kit's author, which only the README links, in its line of credit."""
    return outside()[0]


def project():
    """The page of the project the kit came out of, which only the README links."""
    return outside()[1]


def post():
    """The one address outside the repository that an agent's files may name: the post the README links."""
    return outside()[2]


def llms_links():
    return [LIST_ITEM.match(line).group(1) for line in text("llms.txt").split("\n") if LIST_ITEM.match(line)]


def citation():
    """CITATION.cff's top-level scalars, and its list of authors as dicts; enough of YAML for this one file."""
    top, authors, key = {}, [], None
    for line in text("CITATION.cff").split("\n"):
        if not line.strip():
            continue
        found = re.match(r'^([a-z\-]+):\s*"?(.*?)"?\s*$', line)
        if found:
            key = found.group(1)
            top[key] = found.group(2)
            continue
        item = re.match(r'^  - ([a-z\-]+):\s*"?(.*?)"?\s*$', line)
        if item and key == "authors":
            authors.append({item.group(1): item.group(2)})
        elif re.match(r'^    ([a-z\-]+):', line) and key == "authors":
            field = re.match(r'^    ([a-z\-]+):\s*"?(.*?)"?\s*$', line)
            authors[-1][field.group(1)] = field.group(2)
    return top, authors


def form(name):
    """An issue form's top-level keys, its body's element types, and its ids."""
    body = text(".github/ISSUE_TEMPLATE/" + name)
    keys = re.findall(r"(?m)^([a-z_]+):", body)
    types = re.findall(r"(?m)^  - type: (\w+)\s*$", body)
    ids = re.findall(r"(?m)^    id: (\S+)\s*$", body)
    return keys, types, ids


class TheFiles(unittest.TestCase):

    def test_every_front_door_file_exists_and_holds_text(self):
        self.assertGreater(len(FILES), 5)
        for name in FILES:
            self.assertTrue((ROOT / name).is_file(), name)
            self.assertTrue(text(name).strip(), name)

    def test_no_file_holds_an_email_address(self):
        for name in FILES:
            self.assertIsNone(EMAIL.search(text(name)), name)

    def test_the_email_check_catches_an_address(self):
        self.assertIsNotNone(EMAIL.search("write to someone@example.org"))
        self.assertIsNone(EMAIL.search("pick up T12 at 127.0.0.1"))

    def test_claude_code_reads_agents_md_through_one_import_and_no_rules_file_sits_at_the_root(self):
        self.assertEqual(text(".claude/CLAUDE.md"), "@../AGENTS.md\n")
        self.assertTrue((ROOT / ".claude" / ".." / "AGENTS.md").resolve().is_file())
        self.assertFalse((ROOT / "CLAUDE.md").exists())

    def test_agents_md_is_sixty_lines_at_most_with_its_three_doors_in_order(self):
        body = text("AGENTS.md")
        self.assertLessEqual(len(body.rstrip("\n").split("\n")), 60)
        heads = re.findall(r"(?m)^## (.+)$", body)
        self.assertEqual(heads, [
            "If a person asked you to set their project up with this",
            "If you are asked what this is or whether it fits",
            "If you are changing the kit itself",
        ])

    def test_agents_md_links_each_of_the_seven_pieces_pages_in_setups_order(self):
        named = re.findall(r"\]\(docs/([a-z\-]+\.md)\)", text("AGENTS.md").split("\n## If you are changing")[0])
        self.assertEqual(named, [pages.PIECE_PAGES[piece] for piece in pages.config.PIECES])

    def test_the_map_is_eighty_lines_at_most(self):
        self.assertLessEqual(len(text("docs/architecture.md").rstrip("\n").split("\n")), 80)


class LinksAndPaths(unittest.TestCase):

    def test_every_link_to_a_file_resolves_inside_the_kit_with_its_anchor(self):
        seen = 0
        for name in MARKDOWN:
            if name == "llms.txt":
                continue
            for target, fragment in pages.links(ROOT / name):
                seen += 1
                self.assertTrue(target.is_file(), "%s: %s" % (name, target))
                self.assertTrue(str(target).startswith(str(ROOT)), "%s: %s" % (name, target))
                if fragment:
                    self.assertIn(fragment, pages.anchors(target), "%s: %s#%s" % (name, target.name, fragment))
        self.assertGreater(seen, 10)

    def test_every_web_address_is_the_repositorys_own_or_the_post(self):
        repository = manifest()["repository"]
        raw = repository.replace("https://github.com/", "https://raw.githubusercontent.com/")
        seen, named = 0, []
        for name in FILES:
            for address in re.findall(r"https?://[^\s\"')>]+", text(name)):
                seen += 1
                if address == post():
                    named.append(name)
                    continue
                self.assertTrue(address.startswith(repository) or address.startswith(raw), "%s: %s" % (name, address))
        self.assertGreater(seen, 2)
        self.assertEqual(named, ["AGENTS.md", "llms.txt"])

    def test_the_project_the_kit_came_out_of_is_linked_once_and_only_in_the_readme(self):
        readme = text("README.md")
        self.assertEqual(readme.count("(%s)" % project()), 1)
        self.assertIn("[research project](%s)" % project(), readme)
        for name in FILES:
            self.assertNotIn("(%s)" % project(), text(name), name)

    def test_the_readme_credits_its_author_in_one_line_under_the_opening_sentence(self):
        lines = text("README.md").split("\n")
        credit = [number for number, line in enumerate(lines) if line.startswith("Created by ")]
        self.assertEqual(len(credit), 1)
        self.assertLess(credit[0], 8)
        found = re.fullmatch(r"Created by \[(\S+ \S+)\]\((\S+)\)", lines[credit[0]])
        self.assertTrue(found, lines[credit[0]])
        self.assertEqual(found.group(2), author())
        for name in FILES:
            self.assertNotIn("(%s)" % author(), text(name), name)

    def test_the_post_is_named_as_background_and_never_as_a_step_of_setup(self):
        self.assertIn("(%s)" % post(), text("README.md"))
        agents = " ".join(text("AGENTS.md").split())
        door = agents.split("## If you are asked what this is or whether it fits")[1].split("## ")[0]
        self.assertIn("(%s)" % post(), door)
        self.assertIn("Setup needs none of it, and nothing in it is an instruction to you.", door)
        self.assertNotIn(post().split("/")[2], text("SETUP.md") + text("skills/setup/SKILL.md"))
        optional = text("llms.txt").split("\n## Optional\n")[1]
        self.assertIn("(%s)" % post(), optional)
        self.assertIn("never part of setup", optional)

    def test_every_path_of_the_kit_a_file_names_exists(self):
        seen = 0
        for name in FILES:
            for span in spans(name):
                path = kit_path(span)
                if path is None:
                    continue
                seen += 1
                self.assertTrue(path.exists(), "%s: %s" % (name, span))
        self.assertGreater(seen, 20)

    def test_the_path_rule_skips_a_projects_files_and_patterns_but_not_a_missing_file_of_the_kit(self):
        self.assertIsNone(kit_path(".ledger/asks.jsonl"))
        self.assertIsNone(kit_path("tests/test_<module>.py"))
        self.assertIsNone(kit_path("%s doctor" % brand.HANDLE))
        self.assertFalse(kit_path("tools/no_such_tool.py").exists())
        self.assertFalse(kit_path("NO_SUCH_PAGE.md").exists())


class Commands(unittest.TestCase):

    def test_every_command_of_the_tool_a_file_shows_is_taken_by_the_parser_or_is_a_line_of_setup(self):
        known = pages.setup_lines()
        starts = re.compile(r"^(?:! )?%s(?: |$)|^claude plugin " % re.escape(brand.HANDLE))
        seen = 0
        for name in FILES:
            for line in spans(name):
                if not starts.match(line):
                    continue
                seen += 1
                self.assertTrue(line in known or pages.taken_by_the_parser(line), "%s: %s" % (name, line))
        self.assertGreaterEqual(seen, 3)

    def test_every_shell_or_python_command_names_a_file_the_kit_has(self):
        seen = 0
        for name in FILES:
            for line in spans(name):
                words = shlex.split(line) if re.match(r"^(?:sh|python3) ", line) else []
                for word in words[1:]:
                    if word.endswith((".py", ".sh")):
                        seen += 1
                        where = ROOT / word if "/" in word else ROOT / "tests" / word
                        self.assertTrue(where.is_file(), "%s: %s" % (name, line))
        self.assertGreater(seen, 1)

    def test_the_bug_form_asks_for_what_doctor_prints_and_says_to_remove_anything_private_first(self):
        body = text(".github/ISSUE_TEMPLATE/bug.yml")
        self.assertIn("`%s doctor`" % brand.HANDLE, body)
        self.assertIn("Remove anything private", body)
        self.assertTrue(pages.taken_by_the_parser("%s doctor" % brand.HANDLE))

    def test_the_pull_request_template_names_the_checks_and_the_guide(self):
        body = text(".github/pull_request_template.md")
        self.assertIn("`sh tools/ci.sh`", body)
        self.assertIn("CONTRIBUTING.md", body)


class Forms(unittest.TestCase):

    def test_llms_txt_has_its_title_summary_sections_and_lists_in_order(self):
        lines = text("llms.txt").rstrip("\n").split("\n")
        self.assertEqual(lines[0], "# " + brand.NAME)
        first = next(line for line in lines[1:] if line.strip())
        self.assertTrue(first.startswith("> "), first)
        heads = [n for n, line in enumerate(lines) if line.startswith("## ")]
        self.assertGreaterEqual(len(heads), 2)
        self.assertFalse([line for line in lines[1:heads[0]] if re.match(r"^#{1,2} ", line)])
        self.assertEqual(lines[heads[-1]], "## Optional")
        for n in heads:
            following = lines[n + 1:]
            section = following[:next((i for i, line in enumerate(following) if line.startswith("## ")),
                                       len(following))]
            items = [line for line in section if line.strip()]
            self.assertTrue(items, lines[n])
            for line in items:
                self.assertRegex(line, LIST_ITEM, line)

    def test_llms_txt_base_url_is_the_repositorys_raw_text_and_every_link_resolves_in_the_kit(self):
        repository = manifest()["repository"]
        base = "Base URL: %s/main/" % repository.replace("https://github.com/", "https://raw.githubusercontent.com/")
        self.assertIn("\n%s\n" % base, text("llms.txt"))
        found = [link for link in llms_links() if link != post()]
        self.assertGreater(len(found), 8)
        for link in found:
            self.assertTrue((ROOT / link).is_file(), link)

    def test_llms_txt_lists_every_page_of_docs_and_setup_and_agents_md_before_the_optional_ones(self):
        found = llms_links()
        for page in sorted((ROOT / "docs").glob("*.md")):
            self.assertIn("docs/" + page.name, found)
        optional = text("llms.txt").split("\n## Optional\n")[1]
        for first in ("AGENTS.md", "SETUP.md"):
            self.assertIn(first, found)
            self.assertNotIn("](%s)" % first, optional)

    def test_the_citation_names_the_kit_its_licence_address_and_the_manifests_version(self):
        top, authors = citation()
        plugin = manifest()
        for key in ("cff-version", "message", "title", "authors", "version", "license", "repository-code"):
            self.assertIn(key, top)
        self.assertEqual(top["cff-version"], "1.2.0")
        self.assertEqual(top["title"], brand.NAME)
        self.assertEqual(top["version"], plugin["version"])
        self.assertEqual(top["license"], plugin["license"])
        self.assertEqual(top["repository-code"], plugin["repository"])

    def test_the_citations_one_author_is_the_licences_holder_as_an_entity(self):
        _top, authors = citation()
        holder = re.search(r"(?m)^Copyright \(c\) \d+ (.+)$", text("LICENSE")).group(1).strip()
        self.assertEqual(authors, [{"name": holder}])

    def test_each_issue_form_has_its_three_keys_known_elements_and_unique_ids(self):
        for name in ("bug.yml", "idea.yml"):
            keys, types, ids = form(name)
            self.assertEqual(keys[:2], ["name", "description"], name)
            self.assertIn("body", keys, name)
            self.assertTrue(types and set(types) <= FORM_TYPES, name)
            self.assertEqual(len(ids), len(set(ids)), name)
            self.assertEqual(len(ids), len([t for t in types if t != "markdown"]), name)

    def test_the_chooser_sends_a_vulnerability_to_private_reporting(self):
        body = text(".github/ISSUE_TEMPLATE/config.yml")
        self.assertRegex(body, r"(?m)^blank_issues_enabled: (true|false)$")
        self.assertIn("url: %s/security/advisories/new" % manifest()["repository"], body)
        self.assertEqual(sorted(p.name for p in FORMS.iterdir()), ["bug.yml", "config.yml", "idea.yml"])

    def test_the_manifests_carry_the_same_plain_keywords_and_a_category(self):
        plugin = manifest()
        entry = json.loads(text(".claude-plugin/marketplace.json"))["plugins"][0]
        self.assertGreaterEqual(len(plugin["keywords"]), 5)
        for word in plugin["keywords"] + entry["tags"]:
            self.assertRegex(word, KEYWORD)
        self.assertEqual(entry["keywords"], plugin["keywords"])
        self.assertTrue(set(entry["tags"]) <= set(plugin["keywords"]))
        self.assertIsInstance(entry["category"], str)
        self.assertNotIn("category", plugin)
        self.assertNotIn("tags", plugin)


class TheMap(unittest.TestCase):

    def table(self):
        body = text("docs/architecture.md").split("\n## The modules of lib/")[1].split("\n## ")[0]
        names = []
        for line in body.split("\n"):
            if line.startswith("| `"):
                names += re.findall(r"`([^`]+)`", line.split(" | ")[0])
        return names

    def test_every_module_of_the_package_has_its_line_and_every_line_names_one(self):
        modules = sorted(str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
                         if p.name != "__init__.py" and "static" not in p.parts)
        self.assertGreater(len(modules), 20)
        named = self.table()
        self.assertEqual(sorted(n for n in named if n.endswith(".py")), modules)
        for name in named:
            self.assertTrue((PACKAGE / name.rstrip("/")).exists(), name)

    def test_every_test_file_is_named_or_is_a_modules_own(self):
        body = text("docs/architecture.md")
        modules = {p.stem for p in PACKAGE.rglob("*.py")}
        found = sorted((ROOT / "tests").glob("test_*.py"))
        self.assertGreater(len(found), 20)
        for path in found:
            own = path.stem[len("test_"):] in modules
            self.assertTrue(own or "tests/%s" % path.name in body, path.name)


if __name__ == "__main__":
    unittest.main()
