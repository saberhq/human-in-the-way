"""How a project's Markdown files are read: decoding, the size cap, links, a body's outline, folders, new files."""
import os
import subprocess
import sys
import threading
import time
import unittest

from hitw import config, files, frontmatter, refs
from tests.support import ProjectCase, ROOT


def project_config(case, **dirs):
    settings = config.default("0.0.0")
    settings["dirs"].update(dirs)
    root = case.project(settings=settings)
    return root, config.load(root)


class Decoding(unittest.TestCase):
    def test_a_byte_order_mark_does_not_hide_the_front_matter_or_the_heading(self):
        text, valid = files.decode(b"\xef\xbb\xbf---\nid: T1\n---\n# Title\r\n")
        self.assertTrue(valid)
        doc = files.from_text("x.md", text)
        self.assertEqual(doc.front.values, {"id": "T1"})
        self.assertEqual(files.shape(doc.body).title, "Title")

    def test_a_byte_order_mark_before_a_heading_alone(self):
        text, _ = files.decode(b"\xef\xbb\xbf# Title\n")
        self.assertEqual(files.shape(files.from_text("x.md", text).body).title, "Title")

    def test_invalid_utf8_is_reported_never_raised(self):
        text, valid = files.decode(b"# Ti\xfftle\n")
        self.assertFalse(valid)
        self.assertIn("\ufffd", text)

    def test_files_decode_as_utf8_whatever_the_locale(self):
        code = ("import sys; sys.path.insert(0, %r); from hitw import files as f; "
                "print(ascii(f.decode('# caf\\u00e9'.encode('utf-8'))[0]))" % str(ROOT / "lib"))
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C", "LC_ALL": "C"}
        done = subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.strip(), ascii("# caf\u00e9"), done.stderr)


class Bodies(unittest.TestCase):
    def test_an_unclosed_front_matter_is_a_finding_and_the_whole_text_is_body(self):
        doc = files.from_text("x.md", "---\nid: T1\n# Title\n")
        self.assertFalse(doc.front.found)
        self.assertEqual(doc.problems, [files.Finding("x.md", frontmatter.NOT_CLOSED, 1)])
        self.assertEqual((doc.body[0].no, doc.body[0].text), (1, "---"))


class Outline(unittest.TestCase):
    def outline(self, text):
        return files.shape(files.from_text("x.md", text).body)

    def test_title_lede_and_sections(self):
        got = self.outline("---\nid: T1\n---\n\n# T1 · Title\n\nLine one\nline two\n\n## Goal\n\ntext\n### deeper\n## Log\n")
        self.assertEqual((got.title, got.title_line), ("T1 · Title", 5))
        self.assertEqual([line.text for line in got.lede], ["Line one", "line two"])
        self.assertEqual(got.names(), ["Goal", "Log"])
        self.assertEqual([line.text for line in got.section("goal").lines if line.text], ["text", "### deeper"])

    def test_a_heading_inside_a_fence_is_not_a_section(self):
        got = self.outline("# T\n\nlede\n\n## Goal\n\n```\n## Log\n```\n\n~~~~\n## Where\n~~~~\n")
        self.assertEqual(got.names(), ["Goal"])

    def test_a_section_name_matches_whatever_its_case_and_spacing(self):
        got = self.outline("## In  Plain words\n")
        self.assertIsNotNone(got.section("In plain words"))

    def test_the_first_paragraph_skips_fenced_code_and_stops_at_a_blank_line(self):
        got = self.outline("## In plain words\n\n```\ncode\n```\nfirst line\nsecond line\n\nanother paragraph\n")
        self.assertEqual(files.first_paragraph(got.section("In plain words")), "first line second line")
        self.assertIsNone(files.first_paragraph(self.outline("## In plain words\n\n").section("In plain words")))
        self.assertIsNone(files.first_paragraph(None))

    def test_a_line_number_counts_the_front_matter(self):
        doc = files.from_text("x.md", "---\na: b\n---\nfirst\n")
        self.assertEqual((doc.body[0].no, doc.body_offset()), (4, 3))

    def test_dates(self):
        self.assertTrue(files.is_date("2026-03-02"))
        for bad in ("2026-02-30", "2026-3-2", "26-03-02", "", None, "2026-03-02x"):
            self.assertFalse(files.is_date(bad), bad)

    def test_what_counts_as_a_heading_and_its_text(self):
        cases = {
            "## Log": (2, "Log"), "## Log ##": (2, "Log"), "## a \t## \t": (2, "a"), "# C#": (1, "C#"),
            "# a #b": (1, "a #b"), "# ##": (1, "##"), "#": (1, ""), "   ### x": (3, "x"), "######\tsix": (6, "six"),
            "####### seven": None, "    # indented": None, "##x": None, "\t# tab": None, "text": None,
        }
        for text, want in cases.items():
            self.assertEqual(files.heading(files.Line(1, text)), want, text)
        self.assertIsNone(files.heading(files.Line(1, "## Log", True)))

    def test_a_heading_with_4000_spaces_which_took_over_20_ms_before_reads_in_linear_time(self):
        line = lambda n: files.Line(1, "## a" + " " * n + "b")
        small, large = seconds(files.heading, line(4000)), seconds(files.heading, line(16000))
        self.assertLess(large, 12 * small)


def seconds(call, arg, reps=200, tries=5):
    best = None
    for _ in range(tries):
        start = time.perf_counter()
        for _ in range(reps):
            call(arg)
        took = time.perf_counter() - start
        best = took if best is None else min(best, took)
    return best


class Files(ProjectCase):
    def test_a_file_larger_than_one_megabyte_is_reported_and_not_read(self):
        root, _ = project_config(self)
        big = root / "big.md"
        big.write_bytes(b"x" * (files.MAX_BYTES + 1))
        doc = files.load(root, big, "big.md")
        self.assertFalse(doc.read)
        self.assertEqual([p.message for p in doc.problems], [files.TOO_LARGE])
        exact = root / "exact.md"
        exact.write_bytes(b"x" * files.MAX_BYTES)
        self.assertTrue(files.load(root, exact, "exact.md").read)

    def test_a_link_that_leaves_the_project_is_not_read(self):
        root, _ = project_config(self)
        outside = self.tmp / "secret.md"
        outside.write_text("secret\n", encoding="utf-8")
        (root / "link.md").symlink_to(outside)
        doc = files.load(root, root / "link.md", "link.md")
        self.assertFalse(doc.read)
        self.assertEqual(doc.text, "")
        self.assertEqual([p.message for p in doc.problems], [files.OUTSIDE])

    def test_a_link_that_stays_inside_the_project_is_read(self):
        root, _ = project_config(self)
        (root / "real.md").write_text("# Real\n", encoding="utf-8")
        (root / "link.md").symlink_to(root / "real.md")
        self.assertTrue(files.load(root, root / "link.md", "link.md").read)

    def test_a_folder_swapped_for_a_link_while_reading_never_gives_the_outside_file(self):
        root, _ = project_config(self)
        race = root / "race"
        race.mkdir()
        (race / "x.md").write_text("# inside\n", encoding="utf-8")
        away = self.tmp / "away"
        away.mkdir()
        (away / "x.md").write_text("# OUTSIDE-MARKER\n", encoding="utf-8")
        held = root / "race-held"
        done = []

        def flip():
            while not done:
                os.rename(str(race), str(held))
                os.symlink(str(away), str(race))
                os.unlink(str(race))
                os.rename(str(held), str(race))
        thread = threading.Thread(target=flip)
        thread.start()
        try:
            texts = [files.load(root, root / "race" / "x.md", "race/x.md").text for _ in range(1000)]
        finally:
            done.append(True)
            thread.join()
        self.assertTrue(any("inside" in text for text in texts))
        self.assertEqual(len([text for text in texts if "OUTSIDE" in text]), 0)

    def test_a_confined_load_reads_only_inside_the_given_folders(self):
        root, _ = project_config(self)
        for folder in ("listed", "other"):
            (root / folder).mkdir()
            (root / folder / "x.md").write_text("# %s\n" % folder, encoding="utf-8")
        (root / "listed" / "y.md").symlink_to(root / "other" / "x.md")
        confine = ((root / "listed").resolve(),)
        self.assertTrue(files.load(root, root / "listed" / "x.md", "listed/x.md", confine).read)
        doc = files.load(root, root / "listed" / "y.md", "listed/y.md", confine)
        self.assertEqual((doc.read, [p.message for p in doc.problems]), (False, [files.OUTSIDE]))
        self.assertTrue(files.load(root, root / "listed" / "y.md", "listed/y.md").read)

    def test_a_checked_load_never_resolves_again(self):
        root, _ = project_config(self)
        (root / "a").mkdir()
        (root / "a" / "x.md").write_text("# a\n", encoding="utf-8")
        real = (root / "a" / "x.md").resolve()
        self.assertTrue(files.load_checked(root, real, "a/x.md").read)
        os.rename(str(root / "a"), str(root / "b"))
        os.symlink(str(root / "b"), str(root / "a"))
        doc = files.load_checked(root, real, "a/x.md")
        self.assertEqual((doc.read, [p.message for p in doc.problems]), (False, [files.OUTSIDE]))

    def test_invalid_utf8_in_a_file_is_a_finding(self):
        root, _ = project_config(self)
        (root / "bad.md").write_bytes(b"# Ti\xfftle\n")
        doc = files.load(root, root / "bad.md", "bad.md")
        self.assertTrue(doc.read)
        self.assertEqual(doc.problems[0], files.Finding("bad.md", files.NOT_UTF8))


class Folders(ProjectCase):
    def test_a_readme_and_a_template_are_skipped_and_a_stray_is_named(self):
        root, cfg = project_config(self)
        folder = root / "tasks"
        folder.mkdir()
        for name in ("T1.md", "README.md", "TEMPLATE.md", "_template.md", "T0-template.md", "t2.md", ".T3.md",
                     "notes.txt"):
            (folder / name).write_text("x\n", encoding="utf-8")
        place = files.folder(root, cfg, "tasks", refs.TASK_FILE)
        self.assertEqual(place.reason, "")
        self.assertEqual([name for _, name in place.files], ["T1.md"])
        self.assertEqual(place.strays, ["tasks/t2.md"])

    def test_an_unset_folder_and_a_missing_one_each_give_their_reason(self):
        root, cfg = project_config(self, tasks="../elsewhere")
        self.assertIsNone(cfg.folder(root, "tasks"))
        self.assertEqual(files.folder(root, cfg, "tasks", refs.TASK_FILE).reason, files.NO_FOLDER)
        self.assertEqual(files.folder(root, cfg, "ideas", refs.IDEA_FILE).reason, files.MISSING_FOLDER)

    def test_a_new_file_never_replaces_one_and_never_writes_through_a_link(self):
        root, cfg = project_config(self)
        path, reason = files.ensure_folder(root, cfg, "ideas")
        self.assertEqual((path, reason), (root / "ideas", ""))
        place = files.folder(root, cfg, "ideas", refs.IDEA_FILE)
        self.assertTrue(files.write_new(root, place, "a.md", "first\n"))
        self.assertFalse(files.write_new(root, place, "a.md", "second\n"))
        self.assertEqual((root / "ideas" / "a.md").read_text(encoding="utf-8"), "first\n")
        target = self.tmp / "outside.md"
        (root / "ideas" / "b.md").symlink_to(target)
        self.assertFalse(files.write_new(root, place, "b.md", "x\n"))
        self.assertFalse(target.exists())
        self.assertFalse(files.write_new(root, place, "../c.md", "x\n"))


class Reports(unittest.TestCase):
    def test_lines_come_problems_first_and_say_skipped_out_loud(self):
        report = files.Report()
        report.ok.append("tasks: 2 read")
        report.skipped.append("ideas: no folder")
        report.notes.append(files.Finding("a.md", "look", 3))
        report.problems.append(files.Finding("b.md", "broken"))
        self.assertFalse(report.clean)
        self.assertEqual(report.lines(), ["problem · b.md · broken", "note · a.md:3 · look",
                                          "skipped · ideas: no folder", "ok · tasks: 2 read"])


if __name__ == "__main__":
    unittest.main()
