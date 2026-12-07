"""The front-matter reader and writer: values, notes, lists, the whole block, and a title that reads back unchanged."""
import time
import unittest

from hitw import frontmatter as fm


class Values(unittest.TestCase):
    def value(self, raw):
        return fm.parse_value(raw)

    def test_quoted_and_bare_values(self):
        self.assertEqual(self.value('"a b"')[0], "a b")
        self.assertEqual(self.value("'it''s'")[0], "it's")
        self.assertEqual(self.value("open")[0], "open")
        self.assertEqual(self.value(""), ("", "", None, False))

    def test_a_hash_inside_quotes_is_text(self):
        value, note, problem, quoted = self.value('"T1 # not a note"')
        self.assertEqual((value, note, problem, quoted), ("T1 # not a note", "", None, True))

    def test_two_spaces_then_a_hash_split_a_value_from_its_note(self):
        self.assertEqual(self.value("killed  # why it stopped")[:3], ("killed", "why it stopped", None))
        self.assertEqual(self.value('"a"  # quoted, then a note')[:3], ("a", "quoted, then a note", None))
        self.assertEqual(self.value("[T3]  # one task")[:3], (["T3"], "one task", None))

    def test_one_space_then_a_hash_is_reported_because_editors_read_it_as_a_note(self):
        value, _, problem, _ = self.value("killed # why")
        self.assertEqual((value, problem), ("killed # why", fm.UNSAFE_BARE))

    def test_a_list_in_brackets(self):
        self.assertEqual(self.value("[T3, T5]")[0], ["T3", "T5"])
        self.assertEqual(self.value("[]")[0], [])
        self.assertEqual(self.value('["T3", T5 ]')[0], ["T3", "T5"])
        self.assertEqual(self.value("[T3, T5")[2], fm.OPEN_LIST)

    def test_an_unclosed_quote_and_text_after_a_quote_are_reported(self):
        self.assertEqual(self.value('"never closed')[2], fm.OPEN_QUOTE)
        self.assertEqual(self.value('"a" b')[2], fm.AFTER_QUOTE)

    def test_an_unquoted_colon_is_reported_and_still_read(self):
        value, _, problem, _ = self.value("Fit: the effect")
        self.assertEqual((value, problem), ("Fit: the effect", fm.UNSAFE_BARE))
        for raw in ("ends with:", "`code`", "* star", "- dash", "{x}", "> quote", "&anchor"):
            self.assertEqual(self.value(raw)[2], fm.UNSAFE_BARE, raw)


class Block(unittest.TestCase):
    def test_a_whole_block(self):
        text = '---\nid: T3\ntitle: "Clean: the readings"\ntasks: [T3, T5]\nhold:\n# a comment line\n\n---\n# Body\n'
        front = fm.parse(text)
        self.assertTrue(front.found)
        self.assertEqual(front.end, 8)
        self.assertEqual(front.values, {"id": "T3", "title": "Clean: the readings", "tasks": ["T3", "T5"], "hold": ""})
        self.assertEqual(front.quoted, ["title"])
        self.assertEqual(front.problems, [])
        self.assertEqual(front.items("tasks"), ["T3", "T5"])
        self.assertEqual(front.text("tasks"), "")

    def test_a_text_that_does_not_open_with_three_dashes_has_none(self):
        front = fm.parse("# Title\n---\nid: T1\n---\n")
        self.assertFalse(front.found)
        self.assertEqual(front.values, {})

    def test_an_unclosed_block_is_reported_on_its_first_line_and_holds_nothing(self):
        front = fm.parse("---\nid: T1\n# Title\n")
        self.assertEqual((front.found, front.end, front.values), (False, 0, {}))
        self.assertEqual(front.problems, [(1, fm.NOT_CLOSED)])

    def test_a_bad_line_and_a_repeated_key_are_named_by_line(self):
        front = fm.parse("---\nid: T1\njust words\nid: T2\nkey:value\n---\n")
        self.assertEqual(front.problems, [(3, fm.BAD_LINE), (4, fm.DUPLICATE), (5, fm.BAD_LINE)])
        self.assertEqual(front.values["id"], "T1")

    def test_a_title_with_every_awkward_sign_reads_back_unchanged(self):
        for title in ('Fit: the effect', 'the `canopy` share', 'say "cool"', 'a \\ b', 'C:\\new', 'T1 # first',
                      'all: `of` "them" \\ # here', "it's", '"', "\\", "ends with \\"):
            block = fm.dump([("title", title)])
            front = fm.parse(block)
            self.assertEqual(front.values["title"], title, block)
            self.assertEqual(front.problems, [], block)

    def test_a_title_is_always_quoted_and_a_safe_word_is_bare(self):
        block = fm.dump([("id", "T1"), ("title", "plain"), ("hold", ""), ("tasks", ["T3", "T5"])])
        self.assertEqual(block, '---\nid: T1\ntitle: "plain"\nhold:\ntasks: [T3, T5]\n---\n')

    def test_control_characters_in_a_written_value_become_spaces(self):
        front = fm.parse(fm.dump([("title", "two\nlines\tand a tab")]))
        self.assertEqual(front.values["title"], "two lines and a tab")

    def test_an_unsafe_bare_value_is_quoted_when_written(self):
        front = fm.parse(fm.dump([("hold", "a: b")]))
        self.assertEqual((front.values["hold"], front.problems), ("a: b", []))

    def test_a_key_line_needs_a_name_a_colon_and_then_white_space_or_nothing(self):
        front = fm.parse("---\nhold:\t  later  \nkey :x\n:x\n9key: x\nk-e_y:\n---\n")
        self.assertEqual(front.values, {"hold": "later", "k-e_y": ""})
        self.assertEqual(front.problems, [(3, fm.BAD_LINE), (4, fm.BAD_LINE), (5, fm.BAD_LINE)])

    def test_a_note_mark_needs_a_tab_or_two_spaces_before_it(self):
        self.assertEqual(fm.parse_value("a\t# tabbed")[:2], ("a", "tabbed"))
        self.assertEqual(fm.parse_value("a#b  # note")[:2], ("a#b", "note"))
        self.assertEqual(fm.parse_value("a" + " " * 50 + "b")[:2], ("a" + " " * 50 + "b", ""))


def seconds(call, arg, reps=200, tries=5):
    best = None
    for _ in range(tries):
        start = time.perf_counter()
        for _ in range(reps):
            call(arg)
        took = time.perf_counter() - start
        best = took if best is None else min(best, took)
    return best


class Growth(unittest.TestCase):
    def test_a_line_of_4000_spaces_which_took_over_20_ms_before_reads_in_linear_time(self):
        line = lambda n: "---\ntitle: a" + " " * n + "b\nhold: a" + " " * n + "#\n---\n"
        small, large = seconds(fm.parse, line(4000)), seconds(fm.parse, line(16000))
        self.assertLess(large, 12 * small)

    def test_a_bare_value_of_4000_spaces_which_took_over_20_ms_before_splits_in_linear_time(self):
        value = lambda n: "a" + " " * n + "b"
        small, large = seconds(fm.parse_value, value(4000)), seconds(fm.parse_value, value(16000))
        self.assertLess(large, 12 * small)


if __name__ == "__main__":
    unittest.main()
