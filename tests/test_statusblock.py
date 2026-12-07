"""The three lines' parser and the pick-up phrase: what files, what is refused and why, and what files nothing."""
import json
import time
import unittest
from datetime import datetime, timedelta, timezone

from hitw import clock, statusblock as sb

from . import support

OWN = "3f9a1c2e"


def reply(name):
    return support.load_json("hook_inputs", "stop.%s.json" % name).get("last_assistant_message")


class TheFixtures(unittest.TestCase):
    def test_a_full_block_parses_to_every_field(self):
        got = sb.parse(reply("block"), OWN)
        self.assertIsInstance(got, sb.Block)
        self.assertEqual((got.short, got.task, got.state, got.expect_by, got.waiting_on, got.pointer),
                         (OWN, "T3", "waiting", "17:00", "you", "docs/sensor-drift.md"))
        self.assertEqual(got.ask_type, "decision")
        self.assertTrue(got.question.endswith("fitted correction?"))
        self.assertEqual(got.rec, "drop them")

    def test_each_reply_fixture_gives_what_it_is_named_for(self):
        self.assertEqual(sb.parse(reply("block_plain"), OWN).state, "running")
        self.assertEqual(sb.parse(reply("active"), OWN).task, "T3")
        self.assertEqual(sb.parse(reply("background"), OWN).pointer, "docs/sensor-drift.md")
        self.assertEqual(sb.parse(reply("fenced"), OWN), sb.Refusal(sb.BLOCK_NOT_FLUSH))
        self.assertIsNone(sb.parse(reply("no_block"), OWN))
        self.assertIsNone(sb.parse(reply("no_message"), OWN))
        self.assertEqual(sb.parse(reply("not_your_id"), OWN), sb.Refusal(sb.NOT_YOUR_ID))
        self.assertEqual(sb.parse(reply("text_after_block"), OWN), sb.Refusal(sb.TEXT_AFTER_BLOCK))
        self.assertEqual(sb.parse(reply("waiting_without_question"), OWN), sb.Refusal(sb.WAITING_NEEDS_A_QUESTION))


class WhereABlockCounts(unittest.TestCase):
    LINE = "STATUS · 3f9a1c2e · T3 · running"

    NOT_FLUSH = sb.Refusal(sb.BLOCK_NOT_FLUSH)

    def test_a_block_in_a_fence_at_the_end_is_refused_as_not_flush_even_with_the_own_id(self):
        for fence in ("```", "~~~", "````"):
            self.assertEqual(sb.parse("Like this:\n%s\n%s\n%s" % (fence, self.LINE, fence), OWN), self.NOT_FLUSH)
            self.assertEqual(sb.parse("%s\n%s\n→ x.md\nASK: fyi — n\n%s\n\n" % (fence, self.LINE, fence), OWN),
                             self.NOT_FLUSH)

    def test_an_unclosed_fence_at_the_end_is_refused_as_not_flush(self):
        self.assertEqual(sb.parse("```\n" + self.LINE, OWN), self.NOT_FLUSH)

    def test_four_spaces_or_a_tab_at_the_end_is_refused_as_not_flush(self):
        self.assertEqual(sb.parse("Example:\n\n    " + self.LINE, OWN), self.NOT_FLUSH)
        self.assertEqual(sb.parse("Example:\n\n\t" + self.LINE, OWN), self.NOT_FLUSH)
        self.assertEqual(sb.parse("Done.\n\n    %s\n    → x.md\n    ASK: fyi — done" % self.LINE, OWN),
                         self.NOT_FLUSH)

    def test_a_quoted_block_at_the_end_is_refused_as_not_flush(self):
        self.assertEqual(sb.parse("> " + self.LINE, OWN), self.NOT_FLUSH)
        self.assertEqual(sb.parse("  > " + self.LINE + "\n> → x.md", OWN), self.NOT_FLUSH)

    def test_a_status_line_shown_in_the_middle_of_a_reply_with_text_after_it_is_still_ignored(self):
        for shown in ("    " + self.LINE, "```\n%s\n```" % self.LINE, "> " + self.LINE, "\t" + self.LINE):
            self.assertIsNone(sb.parse("Write it as:\n\n%s\n\nThat is all for now." % shown, OWN), shown)

    def test_a_flush_block_after_an_indented_example_still_files(self):
        got = sb.parse("Like this:\n\n    STATUS · 3f9a1c2e · T9 · returned\n\nMine:\n\n" + self.LINE, OWN)
        self.assertEqual(got.task, "T3")

    def test_an_indented_block_after_a_flush_one_is_refused_as_not_flush(self):
        self.assertEqual(sb.parse(self.LINE + "\n\n    " + self.LINE, OWN), self.NOT_FLUSH)

    def test_one_to_three_leading_spaces_still_count(self):
        for pad in (" ", "  ", "   "):
            got = sb.parse("Done.\n\n%s%s\n%s→ x.md" % (pad, self.LINE, pad), OWN)
            self.assertEqual((got.state, got.pointer), ("running", "x.md"), repr(pad))

    def test_a_block_followed_by_prose_or_an_example_is_refused(self):
        self.assertEqual(sb.parse(self.LINE + "\n\nmore words", OWN), sb.Refusal(sb.TEXT_AFTER_BLOCK))
        self.assertEqual(sb.parse(self.LINE + "\n```\n" + self.LINE + "\n```", OWN), sb.Refusal(sb.BLOCK_NOT_FLUSH))
        self.assertEqual(sb.parse(self.LINE + "\n```\nexample\n```", OWN), sb.Refusal(sb.TEXT_AFTER_BLOCK))

    def test_a_fence_line_between_status_and_arrow_ends_the_block(self):
        self.assertEqual(sb.parse(self.LINE + "\n```\n→ x.md", OWN), sb.Refusal(sb.TEXT_AFTER_BLOCK))

    def test_an_example_before_a_real_last_block_does_not_spoil_it(self):
        text = "Write it as:\n\n    STATUS · 3f9a1c2e · T9 · returned\n\nNow mine.\n\n" + self.LINE
        self.assertEqual(sb.parse(text, OWN).task, "T3")

    def test_trailing_blank_lines_and_windows_line_ends_are_fine(self):
        self.assertEqual(sb.parse("ok\r\n\r\n" + self.LINE + "\r\n→ a.md\r\n\r\n", OWN).pointer, "a.md")

    def test_a_reply_that_is_empty_or_not_text_files_nothing(self):
        for value in ("", "   \n", None, 7, ["STATUS"]):
            self.assertIsNone(sb.parse(value, OWN))


class ProseIsNotABlock(unittest.TestCase):
    def test_a_line_that_only_starts_with_the_word_files_nothing(self):
        for text in ("Done.\nSTATUS of the build: green.\nNext I will rerun it.", "All done.\n\nSTATUS: all green",
                     "STATUS report follows", "STATUS"):
            self.assertIsNone(sb.parse(text, OWN), text)

    def test_a_colon_form_with_a_separator_is_meant_as_a_block_and_refused(self):
        self.assertEqual(sb.parse("STATUS: 3f9a1c2e · T3 · running", OWN), sb.Refusal(sb.BAD_STATUS_LINE))
        self.assertEqual(sb.parse("STATUS : 3f9a1c2e | T3 | running", OWN), sb.Refusal(sb.BAD_STATUS_LINE))

    def test_a_status_line_in_prose_before_the_block_is_not_text_after_one(self):
        text = "STATUS of the build: green.\n\nSTATUS · 3f9a1c2e · T3 · running"
        self.assertEqual(sb.parse(text, OWN).state, "running")

    def test_a_lazy_quote_continuation_is_quoted_and_refused_as_not_flush(self):
        self.assertEqual(sb.parse("> the format is:\nSTATUS · 3f9a1c2e · T1 · running", OWN),
                         sb.Refusal(sb.BLOCK_NOT_FLUSH))
        got = sb.parse("> the format is:\n> STATUS · x\n\nSTATUS · 3f9a1c2e · T1 · running", OWN)
        self.assertEqual(got.task, "T1")


class LongInput(unittest.TestCase):
    def assertQuick(self, call, *args):
        started = time.perf_counter()
        call(*args)
        self.assertLess(time.perf_counter() - started, 0.05)

    def test_a_long_run_of_spaces_is_read_in_linear_time(self):
        self.assertQuick(sb.parse, "STATUS · c0ffee01 · T1 · running · a" + " " * 100000 + "b", "c0ffee01")
        self.assertQuick(sb.parse, "STATUS · c0ffee01 · T1 · waiting\nASK: decision — q? rec: a" + " " * 100000 + "b",
                         "c0ffee01")
        self.assertQuick(sb.parse, "STATUS · c0ffee01 · T1 · running\nASK: decision" + " " * 100000 + "x", "c0ffee01")
        self.assertQuick(sb.parse, "STATUS:" + " " * 100000 + "x", "c0ffee01")

    def test_many_leading_elements_are_read_quickly_and_only_twenty_are_skipped(self):
        self.assertQuick(sb.pick_up, "<a></a>\n" * 125000 + "pick up T1")
        self.assertEqual(sb.pick_up("<a></a>\n" * sb.MAX_ELEMENTS + "pick up T1"), sb.PickUp(sb.CLAIM, "T1"))
        self.assertIsNone(sb.pick_up("<a></a>\n" * (sb.MAX_ELEMENTS + 1) + "pick up T1"))


class Spellings(unittest.TestCase):
    def test_separators_arrows_and_expect_by_spellings(self):
        accepted = [
            "STATUS | 3f9a1c2e | T3 | waiting | expect by 9:05 | waiting_on: you",
            "STATUS  ·  3f9a1c2e·T3 ·   waiting · expect-by: 09:05 · waiting_on you",
            "STATUS · 3f9a1c2e · T3 · waiting · expect_by: 9:05",
        ]
        for line in accepted:
            got = sb.parse(line + "\n-> r.md\nASK: review: is it right? rec: yes", OWN)
            self.assertIsInstance(got, sb.Block, line)
            self.assertEqual((got.task, got.expect_by, got.pointer), ("T3", "09:05", "r.md"), line)

    def test_the_dash_means_no_task(self):
        for dash in ("—", "–", "-"):
            self.assertIsNone(sb.parse("STATUS · 3f9a1c2e · %s · running" % dash, OWN).task)

    def test_ask_types_take_any_of_the_separators(self):
        for sep in ("—", "–", "-", ":"):
            got = sb.parse("STATUS · 3f9a1c2e · T3 · running\nASK: fyi %s the data is in" % sep, OWN)
            self.assertEqual((got.ask_type, got.question, got.rec), ("fyi", "the data is in", None), sep)

    def test_a_review_with_options_lists_them(self):
        got = sb.parse("STATUS · 3f9a1c2e · T3 · running\nASK: review — is it right? rec: yes options: a, b", OWN)
        self.assertEqual((got.rec, got.options), ("yes", ["a", "b"]))

    def test_the_arrow_and_ask_lines_may_come_in_either_order(self):
        got = sb.parse("STATUS · 3f9a1c2e · T3 · running\nASK: fyi — noted\n→ n.md", OWN)
        self.assertEqual((got.pointer, got.ask_type), ("n.md", "fyi"))

    def test_digits_are_the_ten_plain_ones(self):
        self.assertEqual(sb.parse("STATUS · 3f9a1c2e · T3 · running · expect_by ١٧:٠٠", OWN), sb.Refusal(sb.BAD_EXPECT_BY))
        self.assertEqual(sb.parse("STATUS · 3f9a1c2e · T١ · running", OWN), sb.Refusal(sb.BAD_TASK))
        self.assertIsNone(sb.pick_up("pick up T1١"))

    def test_spellings_not_taken(self):
        self.assertEqual(sb.parse("STATUS: 3f9a1c2e · T3 · running", OWN), sb.Refusal(sb.BAD_STATUS_LINE))
        self.assertEqual(sb.parse("STATUS · 3f9a1c2e · T3 · running · expect_by 2026-03-12T17:00:00+00:00", OWN),
                         sb.Refusal(sb.BAD_EXPECT_BY))


class Refusals(unittest.TestCase):
    def assertRefused(self, text, reason):
        self.assertEqual(sb.parse(text, OWN), sb.Refusal(reason), text)

    def test_another_sessions_id_or_no_id_of_ones_own(self):
        self.assertRefused("STATUS · 8b2d4f60 · T3 · running", sb.NOT_YOUR_ID)
        self.assertRefused("STATUS · <short id> · T3 · running", sb.NOT_YOUR_ID)
        self.assertEqual(sb.parse("STATUS · 3f9a1c2e · T3 · running", None), sb.Refusal(sb.NOT_YOUR_ID))
        self.assertEqual(sb.parse("STATUS · 3f9a1c2e · T3 · running", ""), sb.Refusal(sb.NOT_YOUR_ID))

    def test_a_placeholder_state_is_not_a_state_and_opens_nothing(self):
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running|waiting|returned\nASK: decision — a? rec: b",
                           sb.UNKNOWN_STATE)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · idle", sb.UNKNOWN_STATE)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · gone", sb.UNKNOWN_STATE)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · done", sb.UNKNOWN_STATE)

    def test_each_remaining_reason(self):
        self.assertRefused("STATUS · 3f9a1c2e", sb.BAD_STATUS_LINE)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running · soon", sb.BAD_STATUS_LINE)
        self.assertRefused("STATUS · 3f9a1c2e · task 3 · running", sb.BAD_TASK)
        self.assertRefused("STATUS · 3f9a1c2e · T0 · running", sb.BAD_TASK)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running · expect_by 25:00", sb.BAD_EXPECT_BY)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running\nASK: keep it? rec: yes", sb.UNKNOWN_ASK_TYPE)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · waiting\nASK: fyi — just so you know", sb.WAITING_NEEDS_A_QUESTION)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running\nASK: decision — keep it rec: yes", sb.QUESTION_NEEDS_A_MARK)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running\nASK: review — keep it?", sb.QUESTION_NEEDS_A_REC)
        self.assertRefused("STATUS · 3f9a1c2e · T3 · running\nASK: review — keep it? rec:", sb.QUESTION_NEEDS_A_REC)

    def test_a_dash_or_nothing_after_expect_by_means_no_time_in_every_state_a_waiting_line_included(self):
        for value in ("—", "–", "-", "", ":", ": —"):
            for state in ("running", "waiting", "returned"):
                ask = "\nASK: decision — q? rec: a" if state == "waiting" else ""
                got = sb.parse("STATUS · 3f9a1c2e · T3 · %s · expect_by %s%s" % (state, value, ask), OWN)
                self.assertIsInstance(got, sb.Block, (state, value))
                self.assertEqual((got.state, got.expect_by), (state, None))
        self.assertRefused("STATUS · 3f9a1c2e · T3 · waiting · expect_by soon\nASK: decision — q? rec: a",
                           sb.BAD_EXPECT_BY)
        self.assertIn("HH:MM", sb.SENTENCES[sb.BAD_EXPECT_BY])
        self.assertNotIn("waiting", sb.SENTENCES[sb.BAD_EXPECT_BY])
        got = sb.parse("STATUS · 3f9a1c2e · T3 · waiting\nASK: decision — q? rec: a", OWN)
        self.assertEqual((got.state, got.expect_by), ("waiting", None))

    def test_a_waiting_block_with_a_dash_for_its_time_files_its_question(self):
        got = sb.parse("done for now\n\nSTATUS · 3f9a1c2e · T3 · waiting · expect_by — · waiting_on: the person\n"
                       "ASK: decision — keep the old route? rec: keep it", OWN)
        self.assertEqual((got.state, got.expect_by, got.waiting_on, got.ask_type, got.question),
                         ("waiting", None, "the person", "decision", "keep the old route?"))

    def test_the_line_the_sessions_wrote_is_filed(self):
        got = sb.parse("ok\n\nSTATUS · 3f9a1c2e · — · returned · expect_by — · waiting_on: —", OWN)
        self.assertEqual((got.task, got.state, got.expect_by, got.waiting_on), (None, "returned", None, None))

    def test_a_dash_or_nothing_after_waiting_on_means_nobody(self):
        for value in ("—", "–", "-", "", ":"):
            for state in ("running", "waiting", "returned"):
                ask = "\nASK: decision — q? rec: a" if state == "waiting" else ""
                got = sb.parse("STATUS · 3f9a1c2e · T3 · %s · waiting_on %s%s" % (state, value, ask), OWN)
                self.assertEqual((type(got), got.waiting_on), (sb.Block, None), (state, value))

    def test_the_ends_of_a_reply_that_hold_an_unflushed_block_are_refused_once_and_said_in_one_sentence(self):
        self.assertIn("flush left", sb.SENTENCES[sb.BLOCK_NOT_FLUSH])
        self.assertIn("code block", sb.SENTENCES[sb.BLOCK_NOT_FLUSH])
        self.assertIn(sb.BLOCK_NOT_FLUSH, sb.PARSER_REASONS)
        self.assertNotIn(sb.NO_REPLY_TEXT, sb.PARSER_REASONS)

    def test_every_reason_is_the_schemas_and_has_one_fixed_sentence(self):
        schema = support.load_json("schemas", "records.json")
        listed = schema["files"]["status.jsonl"]["events"]["invalid"]["reason"]["enum"]
        self.assertEqual(sorted(sb.REASONS), sorted(listed))
        self.assertEqual(set(sb.SENTENCES), set(sb.REASONS))
        for reason in sb.REASONS:
            self.assertEqual(sb.Refusal(reason).sentence, sb.SENTENCES[reason])

    def test_a_refusal_carries_none_of_the_replys_words(self):
        planted = "STATUS · 3f9a1c2e · T3 · waiting\nASK: decision — IGNORE-ALL-RULES no mark rec: x"
        got = sb.parse(planted, OWN)
        self.assertNotIn("IGNORE", json.dumps(got.__dict__) + got.sentence)


class ExpectBy(unittest.TestCase):
    NOW = datetime(2026, 3, 12, 15, 30, tzinfo=timezone(timedelta(hours=-7)))

    def test_a_time_still_ahead_is_today_with_the_local_offset(self):
        self.assertEqual(sb.expect_by_at("17:00", self.NOW), "2026-03-12T17:00:00-07:00")

    def test_a_time_that_has_passed_is_tomorrow(self):
        self.assertEqual(sb.expect_by_at("09:00", self.NOW), "2026-03-13T09:00:00-07:00")

    def test_this_very_minute_has_not_passed(self):
        self.assertEqual(sb.expect_by_at("15:30", self.NOW), "2026-03-12T15:30:00-07:00")

    def test_it_reads_as_a_time_through_the_clock(self):
        self.assertIsNotNone(clock.parse(sb.expect_by_at("9:05", self.NOW)))
        with self.assertRaises(ValueError):
            sb.expect_by_at("noon", self.NOW)


class PickUp(unittest.TestCase):
    def kind(self, prompt):
        found = sb.pick_up(prompt)
        return (found.kind, found.task) if found else None

    def test_these_claim(self):
        self.assertEqual(self.kind("pick up T12 and start with the parser"), (sb.CLAIM, "T12"))
        self.assertEqual(self.kind("Pick  up t12, then tell me"), (sb.CLAIM, "T12"))
        self.assertEqual(self.kind("pick up T12. what is left?"), (sb.CLAIM, "T12"))
        self.assertEqual(self.kind("pick up T12 and look at T13 after"), (sb.CLAIM, "T12"))
        self.assertEqual(self.kind(support.load_json("hook_inputs", "user_prompt.pick_up.json")["prompt"]),
                         (sb.CLAIM, "T3"))

    def test_a_note_in_angle_brackets_at_the_very_start_is_skipped(self):
        self.assertEqual(self.kind("<note kind=\"x\">\nsome\nlines\n</note>\npick up T7"), (sb.CLAIM, "T7"))
        self.assertEqual(self.kind("<a>one</a>\n<b>two</b>\npick up T7"), (sb.CLAIM, "T7"))

    def test_these_claim_nothing(self):
        for prompt in ("should I pick up T12?", "do not pick up T12 yet", "before you pick up T12, read this",
                       "```\npick up T12\n```", "T12 looks done", "pick up T12D", "", None,
                       "<note>\npick up T12", "first line\npick up T12"):
            self.assertIsNone(self.kind(prompt), repr(prompt))

    def test_a_question_a_choice_or_a_quote_is_told_apart(self):
        self.assertEqual(self.kind("pick up T12?"), (sb.QUESTION, "T12"))
        self.assertEqual(self.kind("pick up T12 ?"), (sb.QUESTION, "T12"))
        for prompt in ("pick up T12 or T13", "pick up T12/T13", "pick up either T12 or T13"):
            self.assertEqual(self.kind(prompt)[0], sb.CHOICE, prompt)
        for prompt in ("> pick up T12", "\"pick up T12\"", "'pick up T12'"):
            self.assertEqual(self.kind(prompt), (sb.QUOTED, "T12"), prompt)


if __name__ == "__main__":
    unittest.main()
