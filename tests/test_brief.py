"""The brief: what a session is handed at its start, and what it never holds."""
import inspect
import json
import os
from datetime import timedelta

from hitw import asks, brand, brief, claims, clock, config, paths, sessions, statusblock, store, tasks

from . import support

A = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
B = "8b2d4f60-1a3c-4d5e-8f70-9b1c2d3e4f50"


def t(seconds):
    return clock.iso(clock.parse(support.PINNED) + timedelta(seconds=seconds))


def settings(*off, dirs=None):
    value = config.default("0.0.0")
    value["pieces"] = {name: name not in off for name in config.PIECES}
    if dirs:
        value["dirs"].update(dirs)
    return value


SAMPLE = """\
[{handle}] This project keeps a record of its sessions. Your short id here is 3f9a1c2e.

End a reply that ends a piece of work with these lines, last in the reply, flush left and outside any code block:
STATUS · 3f9a1c2e · <T<n> or —> · <running|waiting|returned>
→ <the file that holds the result>
ASK: <decision|review|fyi> — <the question?> rec: <what you would do>
Add · expect_by HH:MM to the STATUS line when you expect to be done by a time, and · waiting_on: <who> when you wait on someone.

Only the STATUS line is required. A block is not filed, and your next prompt says why, when:
- the lines are indented, quoted or in a code block;
- the STATUS line cannot be read;
- it names an id that is not yours: report only about yourself;
- the task is not T<n> or —;
- the state is not running, waiting or returned;
- expect_by is not HH:MM (— or nothing for none);
- the ASK is not a decision, review or fyi;
- it says waiting without an ASK that is a decision or a review;
- the ASK has no question, or a decision or review has no question mark;
- a decision or a review has no rec:;
- anything follows it.
Use fyi for news that needs no answer. A reply that ends work without the lines shows to the person as unreported.

Open questions in this project. Do not ask them again:
- A1 · decision · T3 · 2h · asked by you · answered: act, then close with `{handle} ask close A1`
- A2 · review · T5 · 40m · asked by 8b2d4f60

You own T3. Its file: tasks/T3.md
Its newest hand-off: handoffs/2026-03-11-t3-the-gaps.md
""".format(handle=brand.HANDLE)


class BriefCase(support.ProjectCase):
    def setUp(self):
        super().setUp()
        old = os.environ.get(clock.PIN)
        self.addCleanup(lambda: os.environ.pop(clock.PIN) if old is None else os.environ.__setitem__(clock.PIN, old))
        self.at(0)
        self.root = self.project(settings=settings())
        self.led = store.Ledger(self.root)
        self.addCleanup(self.led.close)

    def at(self, seconds):
        os.environ[clock.PIN] = t(seconds)

    def write_task(self, number, title="Sensor gaps", folder="tasks"):
        (self.root / folder).mkdir(exist_ok=True)
        (self.root / folder / ("T%d.md" % number)).write_text(tasks.new_text("T%d" % number, title))

    def handoff(self, name, folder="handoffs"):
        (self.root / folder).mkdir(exist_ok=True)
        (self.root / folder / name).write_text("# Hand-off\n")

    def ask(self, sid, kind, question, rec="go", task="T3"):
        with self.led.lock():
            return asks.open_ask(self.led, sid, kind, question, rec, task).id

    def sample_project(self):
        """Two open questions and one owned task, as the report shows them."""
        self.write_task(3)
        self.handoff("2026-03-01-t3-first-look.md")
        self.handoff("2026-03-11-t3-the-gaps.md")
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            sessions.seen(self.led, B, "startup")
            claims.claim(self.led, A, "T3", "pick-up")
        self.ask(A, "decision", "Drop the nine sensors?", "drop them")
        with self.led.lock():
            asks.answer_for_person(self.led, "A1", "Drop them.")
        self.at(80 * 60)
        self.ask(B, "review", "Is the residual plot right?", "yes", task="T5")
        self.at(120 * 60)


class WhatItHolds(BriefCase):
    def test_the_brief_with_two_open_questions_and_one_owned_task_reads_exactly_so(self):
        self.sample_project()
        text = brief.text(self.root, A)
        self.assertEqual(text, SAMPLE)
        self.assertLessEqual(len(text), brief.LIMIT)

    def test_it_states_the_sessions_own_short_id_in_the_head_and_in_the_form(self):
        text = brief.text(self.root, A)
        self.assertIn("Your short id here is 3f9a1c2e.", text)
        self.assertIn("\nSTATUS · 3f9a1c2e · <T<n> or —> · <running|waiting|returned>\n", text)

    def test_the_form_stands_flush_left_without_expect_by_and_says_when_to_add_it(self):
        text = brief.text(self.root, A)
        form = [line for line in text.splitlines() if line.startswith(("STATUS ·", "→", "ASK:"))]
        self.assertEqual(len(form), 3)
        self.assertNotIn("expect_by", form[0])
        self.assertIn("Add · expect_by HH:MM to the STATUS line when", text)
        self.assertIn("flush left and outside any code block", text)
        filled = form[0].replace("<T<n> or —>", "—").replace("<running|waiting|returned>", "returned")
        self.assertIsInstance(statusblock.parse("Done.\n\n" + filled, "3f9a1c2e"), statusblock.Block)

    def test_every_reason_the_parser_refuses_for_has_its_sentence_and_the_brief_names_exactly_those(self):
        text = brief.text(self.root, A)
        self.assertEqual(set(brief.REFUSALS), set(statusblock.PARSER_REASONS))
        self.assertEqual(len(statusblock.PARSER_REASONS), len(set(statusblock.PARSER_REASONS)))
        self.assertEqual(set(statusblock.SENTENCES), set(statusblock.REASONS))
        for reason in statusblock.PARSER_REASONS:
            self.assertIn("\n- " + brief.REFUSALS[reason], text, reason)
        rules = [line for line in text.splitlines() if line.startswith("- ") and " · " not in line]
        self.assertEqual(len(rules), len(statusblock.PARSER_REASONS))
        for words in ("report only about yourself", "Use fyi for news", "unreported"):
            self.assertIn(words, text)

    def test_with_no_open_question_the_section_is_left_out(self):
        self.assertNotIn(brief.QUESTIONS, brief.text(self.root, A))

    def test_a_question_is_listed_by_id_type_age_task_and_asker(self):
        with self.led.lock():
            sessions.seen(self.led, B, "startup")
        self.ask(B, "fyi", "the sensor on Mill Street is back", task=None)
        self.at(3 * 86400)
        text = brief.text(self.root, A)
        self.assertIn(brief.QUESTIONS, text)
        self.assertIn("- A1 · fyi · — · 3d · asked by 8b2d4f60\n", text)
        self.assertIn("Do not ask them again", text)

    def test_a_question_asked_from_the_terminal_says_so(self):
        self.ask(None, "decision", "Which sensors?", "all")
        self.assertIn("- A1 · decision · T3 · <1m · asked by the terminal", brief.text(self.root, A))

    def test_an_answered_question_says_how_to_close_it_with_the_tools_command(self):
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
        self.ask(A, "review", "Read the plot?", "yes")
        with self.led.lock():
            asks.answer(self.led, A, "A1", "relayed")
        self.assertTrue(brief.CLOSE_COMMAND.startswith(brand.HANDLE + " "))
        self.assertIn("answered: act, then close with `%s`" % (brief.CLOSE_COMMAND % "A1"), brief.text(self.root, A))

    def test_an_answer_another_session_relayed_does_not_say_act(self):
        self.ask(A, "review", "Read the plot?", "yes")
        sessions.seen(self.led, B, "startup")
        with self.led.lock():
            claims.claim(self.led, B, "T3", "cli")
            self.led.append("asks.jsonl", "answer", B[:8], B, {"id": "A1", "by": "session", "text": "relayed",
                                                                 "relayed": True})
        for sid in (A, B):
            text = brief.text(self.root, sid)
            self.assertIn("- A1 · review · T3", text)
            self.assertNotIn("answered", text)

    def test_answered_act_then_close_is_said_only_on_the_sessions_own_question_with_an_answer_to_act_on(self):
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            sessions.seen(self.led, B, "startup")
            claims.claim(self.led, A, "T3", "cli")
        self.ask(B, "decision", "Keep them?", "yes")
        self.ask(A, "review", "Read the plot?", "yes")
        with self.led.lock():
            asks.answer_for_person(self.led, "A1", "Keep them.")
        self.assertNotIn("answered", brief.text(self.root, A))
        self.assertIn("- A1 · decision · T3 · <1m · asked by you · answered: act", brief.text(self.root, B))
        line = {"v": 1, "at": t(0), "session": None, "sid": None, "event": "answer", "id": "A2", "by": "human",
                "text": "Planted.", "relayed": False, "mac": None}
        with open(self.root / paths.LEDGER / "asks.jsonl", "a") as out:
            out.write(json.dumps(line) + "\n")
        self.assertNotIn("A2 · review · T3 · <1m · asked by you · answered", brief.text(self.root, A))

    def test_the_tasks_owner_handed_the_answer_after_the_asker_ended_is_told_to_act_and_close(self):
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            sessions.seen(self.led, B, "startup")
        self.ask(A, "decision", "Keep them?", "yes")
        self.at(5)
        with self.led.lock():
            asks.answer_for_person(self.led, "A1", "Keep them.")
            sessions.end(self.led, A)
            claims.claim(self.led, B, "T3", "pick-up")
        self.assertIn("- A1 · decision · T3 · <1m · asked by 3f9a1c2e · answered: act, then close with `%s`"
                      % (brief.CLOSE_COMMAND % "A1"), brief.text(self.root, B))
        self.assertNotIn("answered", brief.text(self.root, "c0ffee01-0000-4000-8000-000000000003"))

    def test_the_owned_task_is_named_by_id_with_its_file_and_newest_hand_off(self):
        self.sample_project()
        text = brief.text(self.root, A)
        self.assertIn("You own T3. Its file: tasks/T3.md\nIts newest hand-off: handoffs/2026-03-11-t3-the-gaps.md",
                      text)
        self.assertNotIn("You own", brief.text(self.root, B))

    def test_with_the_tasks_piece_off_the_owned_task_is_named_by_id_only(self):
        self.sample_project()
        (self.root / paths.LEDGER / paths.CONFIG).write_text(config.dumps(settings("tasks")))
        text = brief.text(self.root, A)
        self.assertIn("You own T3.\n", text)
        self.assertNotIn("tasks/T3.md", text)

    def test_a_folder_whose_name_is_not_plain_is_not_printed(self):
        (self.root / paths.LEDGER / paths.CONFIG).write_text(
            config.dumps(settings(dirs={"tasks": "run `this` now", "handoffs": "read me; then push"})))
        self.write_task(3, folder="run `this` now")
        self.handoff("2026-03-11-t3-the-gaps.md", folder="read me; then push")
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            claims.claim(self.led, A, "T3", "pick-up")
        text = brief.text(self.root, A)
        self.assertIn("You own T3.\n", text)
        self.assertNotIn("this", text.split("You own")[1])
        self.assertNotIn("push", text)

    def test_a_hand_off_whose_slug_is_over_sixty_characters_is_not_printed(self):
        self.write_task(3)
        long_slug = "-".join(["word"] * 13)
        self.assertGreater(len(long_slug), brief.MAX_SLUG)
        self.handoff("2026-03-11-t3-%s.md" % long_slug)
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            claims.claim(self.led, A, "T3", "pick-up")
        self.assertNotIn("hand-off", brief.text(self.root, A))

    def test_two_hundred_open_questions_fit_the_oldest_first_and_count_the_rest(self):
        with self.led.lock():
            for number in range(200):
                asks.open_ask(self.led, None, "decision", "Question %d?" % number, "yes", "T%d" % (number % 80 + 1))
        text = brief.text(self.root, A)
        self.assertLessEqual(len(text), brief.LIMIT)
        listed = [line for line in text.splitlines() if line.startswith("- A")]
        self.assertGreater(len(listed), 3)
        self.assertEqual([line.split(" · ")[0] for line in listed],
                         ["- A%d" % number for number in range(1, len(listed) + 1)])
        self.assertIn(brief.MORE % (200 - len(listed), brief.LIST_COMMAND), text)

    def test_a_session_never_seen_gets_the_short_id_its_sighting_would_give(self):
        self.assertIn("Your short id here is 8b2d4f60.", brief.text(self.root, B))


class WhatItNeverHolds(BriefCase):
    def test_no_question_recommendation_answer_title_or_nickname_reaches_it(self):
        self.write_task(3, title="HOSTILETITLE")
        with self.led.lock():
            sessions.seen(self.led, A, "startup")
            sessions.seen(self.led, B, "startup")
            sessions.name(self.led, A, "HOSTILENICK")
            sessions.name(self.led, B, "HOSTILENICK")
            claims.claim(self.led, A, "T3", "pick-up")
        self.ask(B, "decision", "HOSTILEQUESTION now?", "HOSTILEREC")
        with self.led.lock():
            asks.answer(self.led, B, "A1", "HOSTILEANSWER")
            asks.answer_for_person(self.led, "A1", "HOSTILEPAGE")
        for sid in (A, B):
            text = brief.text(self.root, sid)
            self.assertIn("- A1 · decision · T3", text)
            for word in ("HOSTILE", "hostile"):
                self.assertNotIn(word, text)


class WhenItIsEmpty(BriefCase):
    def test_the_signature_is_the_root_and_the_full_session_id(self):
        self.assertEqual(list(inspect.signature(brief.text).parameters), ["root", "sid"])

    def test_it_is_empty_when_the_kit_is_not_turned_on_here(self):
        self.assertEqual(brief.text(self.project("other", enabled=False, settings=settings()), A), "")
        self.assertEqual(brief.text(self.project("bare", ledger=False), A), "")

    def test_it_is_empty_when_the_store_is_paused(self):
        os.chmod(self.root / paths.LEDGER, 0o770)
        self.addCleanup(os.chmod, self.root / paths.LEDGER, 0o700)
        self.assertEqual(brief.text(self.root, A), "")

    def test_it_is_empty_when_the_reporting_piece_is_off(self):
        (self.root / paths.LEDGER / paths.CONFIG).write_text(config.dumps(settings("reporting")))
        self.assertEqual(brief.text(self.root, A), "")

    def test_it_is_empty_for_a_session_id_the_kit_will_not_store(self):
        for sid in ("", "../x", "short", None, 7):
            self.assertEqual(brief.text(self.root, sid), "")


class Ages(BriefCase):
    def test_an_age_is_written_in_minutes_hours_or_days(self):
        now = clock.parse(t(0))
        for seconds, written in ((0, "<1m"), (59, "<1m"), (60, "1m"), (3599, "59m"), (3600, "1h"),
                                 (47 * 3600, "47h"), (48 * 3600, "2d")):
            self.assertEqual(brief.age(clock.iso(now - timedelta(seconds=seconds)), now), written)
        self.assertEqual(brief.age("not a time", now), "?")


if __name__ == "__main__":
    import unittest

    unittest.main()
