"""References: what counts as a task, a question or an idea in running text, and what is only a word."""
import time
import unittest

from hitw import refs


def found(text):
    return [(ref.kind, ref.target) for ref in refs.find(text)]


def growth(work, make, size):
    """How many times longer the work takes on twice the input, from a size that takes 20 ms; linear work takes two."""
    def best(text):
        spent = []
        for _ in range(3):
            start = time.perf_counter()
            work(text)
            spent.append(time.perf_counter() - start)
        return min(spent)
    small = best(make(size))
    while small < 0.02:
        size *= 2
        small = best(make(size))
    big = make(2 * size)
    start = time.perf_counter()
    work(big)
    first = time.perf_counter() - start
    return first / small if first > 12 * small else min(first, best(big)) / small


class Ids(unittest.TestCase):
    def test_an_id_standing_alone_is_a_reference(self):
        self.assertEqual(found("see T12, then A7."), [("task", "T12"), ("ask", "A7")])
        self.assertEqual(found("(T1) T10; A2048: done"), [("task", "T1"), ("task", "T10"), ("ask", "A2048")])
        self.assertEqual(found("T12"), [("task", "T12")])
        self.assertEqual(found("**T3** and *A4*"), [("task", "T3"), ("ask", "A4")])

    def test_one_id_is_never_the_start_of_another(self):
        self.assertEqual(found("T1 T12 T10"), [("task", "T1"), ("task", "T12"), ("task", "T10")])
        self.assertEqual([ref.target for ref in refs.find("T12") if ref.target == "T1"], [])

    def test_an_id_inside_a_word_is_a_word(self):
        for text in ("NT12", "T12D", "R2x", "T12th", "HTTP2", "XT1", "T0", "T012", "A0", "T", "A", "t12", "a7",
                     "T12-based", "pre-T12", "T12_x", "T1234567"):
            self.assertEqual(found(text), [], text)

    def test_an_id_inside_a_path_or_a_file_name_is_part_of_the_path(self):
        for text in ("tasks/T12.md", "see tasks/T12.md for it", "./T12.md", "T12.md", "notes/A7.txt", "v1.T12"):
            self.assertEqual(found(text), [], text)

    def test_a_sentence_end_and_a_slash_between_two_ids_do_not_hide_them(self):
        self.assertEqual(found("It is in T12."), [("task", "T12")])
        self.assertEqual(found("T12/T13"), [("task", "T12"), ("task", "T13")])

    def test_the_checks_of_a_whole_id(self):
        self.assertTrue(refs.is_task("T12") and refs.is_ask("A1"))
        for bad in ("T0", "T01", "12", "t12", "T12 ", "A", None, 12, "T1234567"):
            self.assertFalse(refs.is_task(bad), repr(bad))
            self.assertFalse(refs.is_ask(bad), repr(bad))
        self.assertEqual(refs.number("T12"), 12)


class Ideas(unittest.TestCase):
    def test_a_slug_in_double_brackets_is_an_idea(self):
        self.assertEqual(found("as [[night-cooling-differs]] says"), [("idea", "night-cooling-differs")])
        self.assertEqual(found("[[a]] [[b2-c]]"), [("idea", "a"), ("idea", "b2-c")])

    def test_double_brackets_around_anything_else_are_malformed_and_reported(self):
        for inner in ("Night Cooling", "a/b", "a_b", "-a", "a-", "a--b", "", "x" * 90):
            self.assertEqual(found("[[%s]]" % inner), [("malformed", inner)], inner)

    def test_single_brackets_and_a_link_are_nothing(self):
        self.assertEqual(found("[slug] and [text](ideas/slug.md)"), [])

    def test_the_whole_slug_check(self):
        self.assertTrue(refs.is_slug("canopy-threshold"))
        for bad in ("Canopy", "a b", "", "a/b", None, "x" * 81):
            self.assertFalse(refs.is_slug(bad), repr(bad))


class FileNames(unittest.TestCase):
    def test_a_task_file(self):
        self.assertEqual(refs.TASK_FILE.match("T12.md").group(1), "12")
        for bad in ("T0.md", "t12.md", "T12.txt", "T12-old.md", "README.md", "TEMPLATE.md"):
            self.assertIsNone(refs.TASK_FILE.match(bad), bad)

    def test_a_handoff_file_names_its_date_its_task_and_its_slug(self):
        got = refs.HANDOFF_FILE.match("2026-03-11-t1-sensor-download.md")
        self.assertEqual(got.groups(), ("2026-03-11", "1", "sensor-download"))
        self.assertEqual(refs.HANDOFF_FILE.match("2026-03-11-t12-x.md").group(2), "12")
        for bad in ("2026-03-11-T1-x.md", "2026-03-11-t1.md", "2026-3-11-t1-x.md", "2026-03-11-t1-X.md",
                    "2026-03-11-t01-x.md", "notes.md"):
            self.assertIsNone(refs.HANDOFF_FILE.match(bad), bad)

    def test_an_idea_file_and_a_reading_note(self):
        self.assertEqual(refs.IDEA_FILE.match("canopy-threshold.md").group(1), "canopy-threshold")
        self.assertIsNone(refs.IDEA_FILE.match("README.md"))
        self.assertEqual(refs.READING_FILE.match("2026-03-03-urban-heat-review.md").groups(),
                         ("2026-03-03", "urban-heat-review"))


class Scan(unittest.TestCase):
    def test_code_spans_and_fences_hold_mentions_not_references(self):
        text = "\n".join([
            "T1 opens it, `T2` is a mention, and ``[[not-this]]`` too.",
            "```",
            "T3 inside a fence, [[nor-this]]",
            "```",
            "   ~~~python",
            "T4",
            "   ~~~",
            "[[this-one]] and A5",
        ])
        got = [(ref.kind, ref.target, ref.line) for ref in refs.scan(text)]
        self.assertEqual(got, [("task", "T1", 1), ("idea", "this-one", 8), ("ask", "A5", 8)])

    def test_a_fence_closes_only_on_its_own_kind_and_length(self):
        text = "````\nT1\n```\nT2\n````\nT3"
        self.assertEqual([ref.target for ref in refs.scan(text)], ["T3"])

    def test_positions_point_at_the_reference_in_its_line(self):
        line = "x `T9` then T12"
        (ref,) = refs.scan(line)
        self.assertEqual(line[ref.start:ref.end], "T12")

    def test_an_unclosed_code_span_hides_nothing(self):
        self.assertEqual([ref.target for ref in refs.scan("a ` stray tick and T7")], ["T7"])

    def test_a_code_span_closes_only_on_a_run_of_its_own_length(self):
        self.assertEqual(refs.code_spans("a ``x ` y`` T1 `z`"), [(2, 11), (15, 18)])
        self.assertEqual([ref.target for ref in refs.scan("``T1` T2 ``T3``")], ["T3"])
        self.assertEqual([ref.target for ref in refs.scan("x ``` T1 `` T2")], ["T1", "T2"])

    def test_a_line_of_backticks_is_read_in_linear_time(self):
        self.assertEqual(refs.scan("a" + "`" * 300 + " T5"), [refs.Ref("task", "T5", 302, 304, 1)])
        self.assertLess(growth(refs.scan, lambda n: "a" + "`" * n, 100), 3 * 2)
        start = time.perf_counter()
        refs.scan(("a`" * 50000 + "\n") * 10)
        self.assertLess(time.perf_counter() - start, 5.0)


class Digits(unittest.TestCase):
    def test_an_id_and_a_file_date_take_ascii_digits_only(self):
        for text in ("T1٣", "A١٢", "T١"):
            self.assertEqual(found(text), [], text)
        self.assertFalse(refs.is_task("T1٣"))
        self.assertIsNone(refs.HANDOFF_FILE.match("٢٠٢٦-03-11-t1-x.md"))
        self.assertIsNone(refs.READING_FILE.match("2026-0٣-03-x.md"))


class WholeNames(unittest.TestCase):
    def test_a_whole_id_or_slug_with_a_trailing_newline_or_space_does_not_fit(self):
        for check, good in ((refs.is_task, "T3"), (refs.is_ask, "A7"), (refs.is_slug, "a-b")):
            self.assertTrue(check(good), good)
            for tail in ("\n", " "):
                self.assertFalse(check(good + tail), repr(good + tail))

    def test_a_file_name_with_a_trailing_newline_or_space_does_not_fit_and_a_good_one_keeps_its_groups(self):
        for pattern, good, groups in ((refs.TASK_FILE, "T12.md", ("12",)),
                                      (refs.HANDOFF_FILE, "2026-03-11-t1-sensor-download.md",
                                       ("2026-03-11", "1", "sensor-download")),
                                      (refs.IDEA_FILE, "canopy-threshold.md", ("canopy-threshold",)),
                                      (refs.READING_FILE, "2026-03-03-urban-heat-review.md",
                                       ("2026-03-03", "urban-heat-review"))):
            self.assertEqual(pattern.match(good).groups(), groups)
            for tail in ("\n", " "):
                self.assertIsNone(pattern.match(good + tail), repr(good + tail))



class Sessions(unittest.TestCase):
    def test_a_short_or_full_session_id_has_the_shape_of_one(self):
        for text in ("0f3a9c21", "0f3a9c21ab12", "0f3a9c21-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "run.2026_03-a"):
            self.assertTrue(refs.is_session(text), text)
        self.assertTrue(refs.SHORT_ID.match("0f3a9c21"))
        self.assertTrue(refs.SHORT_ID.match("0f3a9c21ab12"))

    def test_a_word_a_short_text_a_long_one_or_one_with_a_mark_or_a_space_is_not_a_session_id(self):
        for text in ("returned", "expect_by", "0f3a9c2", "a1" * 33, "0f3a9c21\n", "0f3a9c21 ", " 0f3a9c21",
                     "0f3a9c21\u200f", "-0f3a9c21", "0f3a/9c21", "0f3a9c21\"", "\u0660f3a9c21x", None, 12345678):
            self.assertFalse(refs.is_session(text), repr(text))
        for text in ("0F3A9C21", "0f3a9c2", "0f3a9c21a", "0f3a9c21-5b7d"):
            self.assertIsNone(refs.SHORT_ID.match(text), text)

    def test_running_text_never_yields_a_session_reference(self):
        self.assertEqual(found("seen by 0f3a9c21 and `0f3a9c21`"), [])
        self.assertEqual([ref.kind for ref in refs.scan("0f3a9c21 and T3")], ["task"])


if __name__ == "__main__":
    unittest.main()
