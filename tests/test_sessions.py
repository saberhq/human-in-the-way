"""The session writers: sightings and short ids, prompts, blocks and their echoes, idle, ticks, ends, names, helpers."""
import json
import os
import random
import shutil
import subprocess
import sys
import time
from datetime import timedelta

from hitw import asks, brief, claims, clock, config, fold, paths, sessions, statusblock, store

from . import support

A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"
OWN = "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"


def t(seconds):
    return clock.iso(clock.parse(support.PINNED).replace(hour=10) + timedelta(seconds=seconds))


class SessionCase(support.ProjectCase):
    def setUp(self):
        super().setUp()
        old = os.environ.get(clock.PIN)
        self.addCleanup(lambda: os.environ.pop(clock.PIN) if old is None else os.environ.__setitem__(clock.PIN, old))
        self.at(0)
        self.root = self.project()
        self.led = store.Ledger(self.root)
        self.addCleanup(self.led.close)

    def at(self, seconds):
        os.environ[clock.PIN] = t(seconds)

    def rows(self, name):
        target = self.root / paths.LEDGER / name
        if not target.exists():
            return []
        rows = [json.loads(row) for row in target.read_text().splitlines()]
        for row in rows:
            self.assertEqual(support.check_record(name, row), [], row)
        return rows

    def events(self, name="status.jsonl"):
        return [row["event"] for row in self.rows(name)]

    def card(self, sid=A):
        return fold.load(self.root).session(sid)

    def block(self, state="running", task="T1", **extra):
        return statusblock.Block(short=self.card()["short"], task=task, state=state, **extra)


class Seen(SessionCase):
    def test_the_short_id_is_the_first_eight_letters_and_digits_lowered(self):
        self.assertEqual(sessions.seen(self.led, "AB-CD_ef.12-3456-7890", "startup").short, "abcdef12")

    def test_twelve_when_another_session_already_wears_those_eight(self):
        sessions.seen(self.led, "abcdef12-0000-4000-8000-000000000000", "startup")
        got = sessions.seen(self.led, "abcdef12-9999-4000-8000-000000000000", "startup")
        self.assertEqual(got.short, "abcdef129999")

    def test_the_short_id_is_fixed_at_the_first_sighting(self):
        sessions.seen(self.led, A, "startup")
        sessions.seen(self.led, A, "resume")
        self.assertEqual([row["short"] for row in self.rows("sessions.jsonl")], ["aaaaaaaa", "aaaaaaaa"])

    def test_a_short_id_that_cannot_be_lengthened_out_of_a_clash_is_refused(self):
        sessions.seen(self.led, "c0ffee01-1111-4111-8111-111111111111", "startup")
        self.assertEqual(sessions.seen(self.led, "c0ffee01x", "startup").why, sessions.SHORT_TAKEN)
        self.assertEqual(asks.open_ask(self.led, "c0ffee01zz", "fyi", "note").why, asks.BAD_SESSION)
        self.assertEqual(len(self.rows("sessions.jsonl")), 1)

    def test_every_source_is_stored_and_anything_else_is_refused(self):
        for source in sessions.SOURCES:
            self.assertTrue(sessions.seen(self.led, A, source).wrote, source)
        self.assertEqual(sessions.seen(self.led, A, "telepathy").why, sessions.BAD_SOURCE)
        for bad in (None, "", "a b", "x" * 65, "ab-c", "../../etc"):
            self.assertFalse(sessions.seen(self.led, bad, "startup").wrote, repr(bad))
        self.assertEqual(len(self.rows("sessions.jsonl")), len(sessions.SOURCES))


class Prompt(SessionCase):
    def test_a_session_never_seen_is_recorded_late_once_then_prompted(self):
        got = sessions.prompt(self.led, A)
        self.assertEqual((got.wrote, got.late, got.short), (True, True, "aaaaaaaa"))
        self.assertEqual(self.rows("sessions.jsonl")[0]["source"], "late")
        self.assertFalse(sessions.prompt(self.led, A).late)

    def test_a_prompt_to_a_running_session_writes_nothing_but_a_pick_up_does(self):
        sessions.prompt(self.led, A)
        self.assertEqual(sessions.prompt(self.led, A).why, sessions.ALREADY_RUNNING)
        self.assertTrue(sessions.prompt(self.led, A, "T3").wrote)
        self.assertEqual([row["task"] for row in self.rows("status.jsonl")], [None, "T3"])

    def test_waiting_returned_or_idle_go_back_to_running(self):
        sessions.seen(self.led, A, "startup")
        for state, ask in (("waiting", ("decision", "Keep?", "yes")), ("returned", None)):
            extra = dict(zip(("ask_type", "question", "rec"), ask)) if ask else {}
            sessions.file_block(self.led, A, self.block(state, **extra))
            self.assertTrue(sessions.prompt(self.led, A).wrote, state)
        sessions.idle(self.led, A)
        self.assertEqual(self.card()["state"], "idle")
        self.assertTrue(sessions.prompt(self.led, A).wrote)
        self.assertEqual(self.card()["state"], "running")


class Blocks(SessionCase):
    def setUp(self):
        super().setUp()
        sessions.seen(self.led, A, "startup")

    def test_an_identical_block_within_120_seconds_writes_nothing_and_opens_nothing(self):
        parsed = self.block("waiting", ask_type="decision", question="Keep?", rec="yes", expect_by="17:00")
        first = sessions.file_block(self.led, A, parsed)
        self.at(120)
        again = sessions.file_block(self.led, A, parsed)
        self.assertEqual((first.wrote, first.ask, first.ask_opened), (True, "A1", True))
        self.assertEqual((again.wrote, again.why, again.ask, again.ask_opened), (False, sessions.ECHO, "A1", False))
        self.assertEqual((self.events(), len(self.rows("asks.jsonl"))), (["block"], 1))

    def test_the_same_block_after_the_window_is_a_report_again_but_opens_no_second_question(self):
        parsed = self.block("running", ask_type="review", question="Right?", rec="yes")
        sessions.file_block(self.led, A, parsed)
        self.at(121)
        self.assertTrue(sessions.file_block(self.led, A, parsed).wrote)
        self.assertEqual((self.events(), len(self.rows("asks.jsonl"))), (["block", "block"], 1))

    def test_a_changed_state_or_background_count_is_never_an_echo(self):
        sessions.block(self.led, A, self.block("running"))
        self.assertTrue(sessions.block(self.led, A, self.block("running"), background=1).wrote)
        self.assertTrue(sessions.block(self.led, A, self.block("returned"), background=1).wrote)

    def test_a_prompt_in_between_makes_it_a_new_report(self):
        sessions.block(self.led, A, self.block("returned"))
        sessions.prompt(self.led, A)
        self.assertTrue(sessions.block(self.led, A, self.block("returned")).wrote)

    def test_a_waiting_blocks_question_is_blocking_and_expect_by_is_a_full_time(self):
        sessions.file_block(self.led, A, self.block("waiting", ask_type="decision", question="Which?", rec="b",
                                                    expect_by="17:00", waiting_on="you", pointer="a.md"))
        row = self.rows("status.jsonl")[0]
        self.assertEqual((row["expect_by"], row["waiting_on"], row["pointer"], row["ask"]),
                         ("2026-03-12T17:00:00+00:00", "you", "a.md", "A1"))
        self.assertTrue(self.rows("asks.jsonl")[0]["blocking"])

    def test_a_session_the_records_never_saw_is_sighted_late_and_its_block_filed(self):
        got = sessions.file_block(self.led, B, statusblock.Block("bbbbbbbb", "T1", "running"))
        self.assertEqual((got.wrote, got.why), (True, None))
        self.assertEqual(self.rows("sessions.jsonl")[-1]["source"], "late")
        self.assertEqual(self.card(B)["state"], "running")

    def test_its_next_prompt_is_not_late_but_still_carries_the_brief_once(self):
        sessions.file_block(self.led, B, statusblock.Block("bbbbbbbb", "T1", "running"))
        first = sessions.prompt(self.led, B)
        self.assertEqual((first.wrote, first.late, first.brief), (True, False, True))
        second = sessions.prompt(self.led, B)
        self.assertEqual((second.wrote, second.brief), (False, False))


class IdleAndTicks(SessionCase):
    def setUp(self):
        super().setUp()
        sessions.seen(self.led, A, "startup")
        sessions.prompt(self.led, A, "T1")

    def test_idle_for_a_running_session_keeps_its_task(self):
        self.assertTrue(sessions.idle(self.led, A).wrote)
        self.assertEqual((self.card()["state"], self.card()["task"]), ("idle", "T1"))
        self.assertEqual(sessions.idle(self.led, A).why, sessions.NOT_RUNNING)

    def test_a_reply_from_an_unknown_session_sights_it_late_first(self):
        self.assertTrue(sessions.tick(self.led, "cccccccc-0000-4000-8000-000000000000", 1).wrote)
        self.assertTrue(sessions.invalid(self.led, "dddddddd-0000-4000-8000-000000000000", statusblock.BAD_TASK).wrote)
        self.assertEqual([row["source"] for row in self.rows("sessions.jsonl")[1:]], ["late", "late"])

    def test_an_idle_notice_or_a_tick_of_zero_from_an_unknown_session_writes_nothing(self):
        self.assertEqual(sessions.idle(self.led, B).why, sessions.UNKNOWN_SESSION)
        self.assertEqual(sessions.tick(self.led, B, 0).why, sessions.UNKNOWN_SESSION)
        self.assertEqual(sessions.tick(self.led, "not a sid", 0).why, sessions.BAD_SID)
        self.assertEqual(len(self.rows("sessions.jsonl")), 1)
        self.assertIsNone(self.card(B))

    def test_background_work_holds_off_idle_until_a_tick_clears_it(self):
        sessions.block(self.led, A, self.block("running"), background=2)
        self.assertEqual(sessions.idle(self.led, A).why, sessions.BACKGROUND_RUNNING)
        self.assertEqual(sessions.tick(self.led, A, 2).why, sessions.SAME_COUNT)
        self.assertTrue(sessions.tick(self.led, A, 0).wrote)
        self.assertEqual(sessions.tick(self.led, A, 0).why, sessions.SAME_COUNT)
        self.assertTrue(sessions.idle(self.led, A).wrote)
        self.assertEqual(self.events(), ["prompt", "block", "tick", "idle"])
        self.assertEqual((self.card()["state"], self.card()["task"]), ("idle", "T1"))

    def test_a_tick_takes_only_a_count(self):
        for bad in (-1, True, "1", None):
            self.assertEqual(sessions.tick(self.led, A, bad).why, sessions.BAD_VALUE, repr(bad))


class Refusals(SessionCase):
    def test_a_refusal_is_stored_once_per_echo_window_and_told_once(self):
        sessions.seen(self.led, A, "startup")
        self.assertTrue(sessions.invalid(self.led, A, statusblock.BAD_TASK).wrote)
        self.at(60)
        self.assertEqual(sessions.invalid(self.led, A, statusblock.BAD_TASK).why, sessions.ECHO)
        self.assertEqual(sessions.invalid(self.led, A, "made-up").why, sessions.BAD_VALUE)
        told = fold.load(self.root).untold_refusal(A)
        sessions.told(self.led, A, "invalid", told["at"])
        self.assertIsNone(fold.load(self.root).untold_refusal(A))
        self.assertEqual(sessions.told(self.led, A, "gossip", "x").why, sessions.BAD_VALUE)
        for about, answer in (("answer", None), ("invalid", "ab" * 32), ("answer", "AB" * 32), ("answer", "x")):
            self.assertEqual(sessions.told(self.led, A, about, "A1", answer).why, sessions.BAD_VALUE, answer)


class EndsNamesArchives(SessionCase):
    def test_an_end_is_stored_once(self):
        sessions.seen(self.led, A, "startup")
        self.at(60)
        self.assertTrue(sessions.end(self.led, A).wrote)
        self.assertEqual(sessions.end(self.led, A).why, sessions.ALREADY_GONE)
        self.assertEqual(sessions.end(self.led, B).why, sessions.UNKNOWN_SESSION)

    def test_an_end_from_a_session_never_seen_leaves_no_session(self):
        stranger = "c0ffee01-1111-2222-3333-444455556666"
        self.assertEqual(sessions.end(self.led, stranger), store.Result(False, sessions.UNKNOWN_SESSION))
        self.assertEqual((fold.load(self.root).session(stranger), self.rows("sessions.jsonl")), (None, []))

    def test_a_name_or_an_archive_line_names_the_session_it_is_about(self):
        sessions.seen(self.led, A, "startup")
        sessions.name(self.led, A, "a very long nickname that goes on and on past forty")
        sessions.archive(self.led, A)
        sessions.unarchive(self.led, A)
        rows = self.rows("sessions.jsonl")[1:]
        self.assertEqual([(r["event"], r["session"], r["sid"]) for r in rows],
                         [("name", "aaaaaaaa", A), ("archive", "aaaaaaaa", A), ("unarchive", "aaaaaaaa", A)])
        self.assertEqual(len(rows[0]["name"]), 40)
        self.assertEqual(sessions.archive(self.led, B).why, sessions.UNKNOWN_SESSION)


class Helpers(SessionCase):
    def setUp(self):
        super().setUp()
        sessions.seen(self.led, A, "startup")

    def test_a_helper_runs_from_its_start_and_is_done_at_its_stop(self):
        sessions.helper_start(self.led, A, "x1", "Explore")
        self.assertEqual(self.card()["helpers"], {"running": 1, "done": 0})
        sessions.helper_stop(self.led, A, "x1", "Explore")
        self.assertEqual(self.card()["helpers"], {"running": 0, "done": 1})

    def test_a_second_stop_a_stop_with_no_start_and_a_start_with_no_id_write_nothing(self):
        sessions.helper_start(self.led, A, "x1", "Explore")
        sessions.helper_stop(self.led, A, "x1")
        self.assertEqual(sessions.helper_stop(self.led, A, "x1").why, sessions.ALREADY_STOPPED)
        self.assertEqual(sessions.helper_stop(self.led, A, "internal").why, sessions.NO_START)
        self.assertEqual(sessions.helper_start(self.led, A, "", "Explore").why, sessions.NO_AGENT)
        self.assertEqual(sessions.helper_start(self.led, A, None).why, sessions.NO_AGENT)
        self.assertEqual(self.events("helpers.jsonl"), ["start", "stop"])

    def test_a_resumed_helper_runs_again(self):
        sessions.helper_start(self.led, A, "x1")
        sessions.helper_stop(self.led, A, "x1")
        sessions.helper_start(self.led, A, "x1")
        self.assertEqual(self.card()["helpers"], {"running": 1, "done": 0})


class WhatIsStored(SessionCase):
    def test_a_replys_own_words_never_reach_a_record_and_every_line_fits_its_schema(self):
        message = support.load_json("hook_inputs", "stop.block.json")["last_assistant_message"]
        message = "PLANTED-WORDS in the prose.\n\n" + message
        sessions.seen(self.led, OWN, "startup")
        sessions.prompt(self.led, OWN, "T3")
        parsed = statusblock.parse(message, fold.load(self.root).short_id(OWN))
        self.assertIsInstance(parsed, statusblock.Block)
        sessions.file_block(self.led, OWN, parsed, background=1)
        sessions.tick(self.led, OWN, 0)
        sessions.invalid(self.led, OWN, statusblock.TEXT_AFTER_BLOCK)
        asks.answer_for_person(self.led, "A1", "Drop them.")
        told_answer(self.led, OWN)
        sessions.idle(self.led, OWN)
        sessions.helper_start(self.led, OWN, "x1", "general-purpose")
        sessions.helper_stop(self.led, OWN, "x1", "general-purpose")
        sessions.name(self.led, OWN, "drift")
        sessions.archive(self.led, OWN)
        sessions.end(self.led, OWN)
        counted = 0
        for name in paths.RECORDS:
            for row in self.rows(name):
                counted += 1
                self.assertNotIn("PLANTED", json.dumps(row))
        self.assertGreaterEqual(counted, 12)


# ---------------------------------------------------------------- the tidy

DAY = 24 * 3600
SIDS = ["aaaaaaaa-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222",
        "cccccccc-3333-4333-8333-333333333333", "dddddddd-4444-4444-8444-444444444444",
        "eeeeeeee-5555-4555-8555-555555555555", "ffffffff-6666-4666-8666-666666666666"]
TASKS = ["T1", "T2", "T3", None]


def step(led, rng, sids):
    """One writer, chosen at random, as the hook, the tool and the page call them."""
    sid, task, ask = rng.choice(sids), rng.choice(TASKS), "A%d" % rng.randint(1, 6)
    state = rng.choice(statusblock.STATES)
    kind = "decision" if state == "waiting" else rng.choice((None, None, "fyi", "review"))
    short = fold.load(led).short_for(sid)
    parsed = statusblock.Block(short, task, state, ask_type=kind, question="Q%d?" % rng.randint(1, 3) if kind else None,
                               rec="r" if kind else None, pointer=rng.choice((None, "a.md", "b.md")),
                               expect_by=rng.choice((None, "11:30")), waiting_on=rng.choice((None, "the person")))
    rng.choice([
        lambda: sessions.seen(led, sid, rng.choice(("startup", "resume"))),
        lambda: sessions.prompt(led, sid, rng.choice(TASKS)),
        lambda: sessions.prompt(led, sid),
        lambda: sessions.file_block(led, sid, parsed, rng.randint(0, 1)),
        lambda: sessions.file_block(led, sid, parsed, rng.randint(0, 1)),
        lambda: sessions.tick(led, sid, rng.randint(0, 2)),
        lambda: sessions.invalid(led, sid, rng.choice(statusblock.REASONS)),
        lambda: sessions.idle(led, sid),
        lambda: sessions.archive(led, sid),
        lambda: sessions.helper_start(led, sid, rng.choice(("x1", "x2"))),
        lambda: sessions.helper_stop(led, sid, rng.choice(("x1", "x2"))),
        lambda: told_refusal(led, sid),
        lambda: told_answer(led, sid),
        lambda: claims.claim(led, sid, task or "T1", "cli"),
        lambda: asks.open_ask(led, sid, "fyi", "note %d" % rng.randint(1, 3), task=task),
        lambda: asks.close(led, sid, ask),
        lambda: asks.close(led, None, ask),
        lambda: asks.answer_for_person(led, ask, "Yes."),
        lambda: asks.answer(led, sid, ask, "Relayed."),
    ])()


def told_answer(led, sid):
    """Record the hook's `told` line for the first of the person's answers this session has not heard yet."""
    for answer in fold.load(led).untold_answers(sid)[:1]:
        sessions.told(led, sid, "answer", answer["id"], answer["mark"])


def told_refusal(led, sid):
    found = fold.load(led).untold_refusal(sid)
    if found is not None:
        sessions.told(led, sid, "invalid", found["at"])


def shown(root):
    """Everything the hook, the tool and the dashboard can show, a session's counts of prompts and blocks read
    only as whether it had any."""
    pic = fold.load(root)
    cfg = config.load(root)
    data = pic.as_dict()
    for card in data["sessions"]:
        card["prompts"], card["blocks"] = card["prompts"] > 0, card["blocks"] > 0
    each = {sid: [pic.untold_answers(sid), pic.untold_refusal(sid), [a["id"] for a in pic.answered_open(sid)],
                  pic.needs_brief(sid), pic.last_block(sid), pic.last_status(sid), pic.short_for(sid),
                  [pic.holds(sid, task) for task in TASKS if task], brief.compose(root, cfg, pic, sid)]
            for sid in SIDS}
    tasks = {task: [pic.owner(task), pic.holders(task), pic.last_claim_event(task)] for task in TASKS if task}
    return json.loads(json.dumps([data, each, tasks], sort_keys=True))


class TheTidy(SessionCase):
    def setUp(self):
        super().setUp()
        self.twin = self.project("twin")

    def copy_records(self, source, target):
        """The source's record files and its key, so that its marked lines read as the person's in the target."""
        for name in list(paths.RECORDS) + list(paths.ARCHIVES.values()):
            if (source / paths.LEDGER / name).exists():
                shutil.copyfile(source / paths.LEDGER / name, target / paths.LEDGER / name)
                os.chmod(target / paths.LEDGER / name, 0o600)
        local = target / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        value["key"] = json.loads((source / paths.LEDGER / paths.LOCAL).read_text())["key"]
        local.write_text(json.dumps(value))

    def history(self, seed):
        """Four sessions at work, three of them ended; forty days on, the other three at work."""
        rng = random.Random(seed)
        moment = 0
        for _ in range(60):
            moment += rng.choice((0, 1, 30, 200))
            self.at(moment)
            step(self.led, rng, SIDS[:4])
        for sid in SIDS[:3]:
            moment += 60
            self.at(moment)
            sessions.seen(self.led, sid, "resume")
            self.at(moment + 5)
            sessions.end(self.led, sid)
        moment += 40 * DAY
        for _ in range(30):
            moment += rng.choice((0, 1, 30, 200))
            self.at(moment)
            step(self.led, rng, SIDS[3:])
        return rng, moment

    def test_the_picture_is_the_same_before_and_after_and_stays_so_as_both_go_on(self):
        moved_seeds = asking_moved = 0
        for seed in range(30):
            for name in list(paths.RECORDS) + list(paths.ARCHIVES.values()):
                for root in (self.root, self.twin):
                    if (root / paths.LEDGER / name).exists():
                        os.unlink(root / paths.LEDGER / name)
            rng, moment = self.history(seed)
            self.copy_records(self.root, self.twin)
            before = shown(self.root)
            self.assertEqual(before, shown(self.twin), seed)
            asking = {fold.load(self.root).asker_sid(a["id"]) for a in fold.load(self.root).open_asks()}
            moved = sessions.tidy(self.led)
            moved_seeds += moved > 0
            archived = {json.loads(line)["sid"] for line in self.lines(paths.ARCHIVES["status.jsonl"])}
            asking_moved += bool(asking & archived)
            self.assertEqual(shown(self.root), before, seed)
            twin = store.Ledger(self.twin)
            self.addCleanup(twin.close)
            for number in range(25):
                moment += rng.choice((0, 1, 30, 200))
                self.at(moment)
                state = rng.getstate()
                step(self.led, rng, SIDS)
                rng.setstate(state)
                step(twin, rng, SIDS)
                self.assertEqual(shown(self.root), shown(self.twin), (seed, number))
        self.assertGreater(moved_seeds, 10)
        self.assertGreater(asking_moved, 5)

    def lines(self, name, root=None):
        target = (root or self.root) / paths.LEDGER / name
        return target.read_bytes().splitlines() if target.exists() else []

    def test_what_stays_of_an_old_session_is_its_end_its_told_lines_and_its_last_turn(self):
        led = self.led
        sessions.seen(led, A, "startup")
        sessions.prompt(led, A, "T1")
        claims.claim(led, A, "T1", "pick-up")
        for turn in range(6):
            self.at(10 * turn + 1)
            sessions.file_block(led, A, statusblock.Block("aaaaaaaa", "T1", "returned", pointer="a.md"))
            self.at(10 * turn + 5)
            sessions.prompt(led, A, "T1")
            claims.claim(led, A, "T1", "pick-up")
        self.at(70)
        sessions.file_block(led, A, statusblock.Block("aaaaaaaa", "T1", "waiting", ask_type="decision",
                                                      question="Which?", rec="this"))
        asks.answer_for_person(led, "A1", "That one.")
        self.at(100)
        sessions.prompt(led, A)
        told_answer(led, A)
        sessions.invalid(led, A, statusblock.BAD_TASK)
        told_refusal(led, A)
        asks.close(led, A, "A1")
        sessions.helper_start(led, A, "x1")
        sessions.helper_stop(led, A, "x1")
        sessions.file_block(led, A, statusblock.Block("aaaaaaaa", "T1", "running"))
        self.at(200)
        sessions.end(led, A)
        sessions.seen(led, B, "startup")
        sessions.prompt(led, B)
        self.at(200 + 31 * DAY)
        everything = self.lines("status.jsonl") + self.lines("helpers.jsonl")
        before = shown(self.root)
        self.assertGreater(sessions.tidy(led), 10)
        self.assertEqual(shown(self.root), before)
        live = [json.loads(line) for line in self.lines("status.jsonl") if json.loads(line)["sid"] == A]
        self.assertEqual([line["event"] for line in live],
                         ["block", "prompt", "block", "prompt", "told", "invalid", "told", "block", "end"])
        self.assertEqual(live[0]["pointer"], "a.md")
        self.assertEqual([json.loads(line)["event"] for line in self.lines("helpers.jsonl")], ["stop"])
        moved = self.lines(paths.ARCHIVES["status.jsonl"]) + self.lines(paths.ARCHIVES["helpers.jsonl"])
        kept = self.lines("status.jsonl") + self.lines("helpers.jsonl")
        self.assertEqual(sorted(moved + kept), sorted(everything))
        pic = fold.load(self.root)
        self.assertIsNone(pic.owner("T1"))
        self.assertEqual(pic.session(A)["state"], "gone")
        self.assertEqual(pic.untold_answers(A) + pic.untold_answers(B), [])
        self.assertTrue(pic.session(B)["prompts"] and pic.session(A)["prompts"])

    def test_a_session_ended_under_seven_days_ago_keeps_every_line_and_an_open_question_holds_none(self):
        for base, sid, ask in ((0, A, True), (100, B, False)):
            self.at(base)
            sessions.seen(self.led, sid, "startup")
            for turn in range(5):
                self.at(base + turn * 10 + 1)
                sessions.prompt(self.led, sid)
                sessions.file_block(self.led, sid, statusblock.Block(sid[:8], "T2", "returned"))
            if ask:
                asks.open_ask(self.led, sid, "fyi", "still open")
                asks.open_ask(self.led, sid, "decision", "still waiting?", "yes", "T2")
            self.at(base + 60)
            sessions.end(self.led, sid)
        self.at(6 * DAY)
        self.assertEqual(sessions.tidy(self.led), 0)
        self.at(8 * DAY)
        before = shown(self.root)
        self.assertEqual(sessions.tidy(self.led), 16)
        self.assertEqual(shown(self.root), before)
        self.assertEqual(sorted({json.loads(line)["sid"] for line in self.lines(paths.ARCHIVES["status.jsonl"])}),
                         [A, B])
        pic = fold.load(self.root)
        self.assertEqual([(a["id"], a["open"], a["asker_gone"]) for a in pic.asks()],
                         [("A1", True, True), ("A2", True, True)])

    def test_a_session_silent_for_over_thirty_days_is_tidied_as_ended_at_its_newest_event(self):
        sessions.seen(self.led, A, "startup")
        for turn in range(5):
            self.at(turn * 10 + 1)
            sessions.prompt(self.led, A, "T2")
            claims.claim(self.led, A, "T2", "pick-up")
            sessions.file_block(self.led, A, statusblock.Block("aaaaaaaa", "T2", "waiting", ask_type="decision",
                                                               question="Q%d?" % turn, rec="r"))
        self.at(29 * DAY)
        self.assertEqual(sessions.tidy(self.led), 0)
        self.at(31 * DAY)
        before = shown(self.root)
        self.assertEqual(sessions.tidy(self.led), 8)
        self.assertEqual(shown(self.root), before)
        self.assertNotIn(b'"end"', b"".join(self.lines("status.jsonl")))
        pic = fold.load(self.root)
        self.assertEqual((pic.session(A)["state"], pic.owner("T2"), pic.session(A)["last"]), ("waiting", None, t(41)))
        self.at(32 * DAY)
        sessions.prompt(self.led, A)
        self.assertEqual(fold.load(self.root).owner("T2"), "aaaaaaaa")

    def test_the_line_that_names_the_highest_task_stays_so_its_id_is_never_handed_out_again(self):
        from hitw import cli
        for sid, task in ((A, "T88"), (B, "T5")):
            self.at(0)
            sessions.seen(self.led, sid, "startup")
            for turn in range(4):
                self.at(turn * 10 + 1)
                sessions.prompt(self.led, sid, task if turn == 0 else None)
                sessions.file_block(self.led, sid, statusblock.Block(sid[:8], task if turn == 0 else "T3",
                                                                     "returned"))
            self.at(60)
            sessions.end(self.led, sid)
        self.assertEqual(cli.used_task_ids(self.root), ["T3", "T5", "T88"])
        self.at(8 * DAY)
        before = shown(self.root)
        self.assertGreater(sessions.tidy(self.led), 0)
        self.assertEqual(shown(self.root), before)
        archived = b"".join(self.lines(paths.ARCHIVES["status.jsonl"]))
        self.assertIn(b'"T5"', archived)
        self.assertEqual(cli.used_task_ids(self.root), ["T3", "T88"])
        self.assertEqual(sessions.tidy(self.led), 0)

    def test_below_its_size_over_its_most_or_past_its_deadline_a_tidy_does_nothing(self):
        sessions.seen(self.led, A, "startup")
        for turn in range(5):
            self.at(turn * 10 + 1)
            sessions.prompt(self.led, A)
            sessions.file_block(self.led, A, statusblock.Block("aaaaaaaa", "T2", "returned"))
        self.at(60)
        sessions.end(self.led, A)
        self.at(8 * DAY)
        size = (self.root / paths.LEDGER / "status.jsonl").stat().st_size
        self.assertEqual(sessions.TIDY_START_MAX, 8 << 20)
        self.assertEqual(sessions.tidy(self.led, min_bytes=size + 1), 0)
        self.assertEqual(sessions.tidy(self.led, max_bytes=size - 1), 0)
        self.assertEqual(sessions.tidy(self.led, deadline=time.monotonic()), 0)
        self.assertEqual(sessions.tidy(self.led, deadline=time.monotonic() + sessions.WRITE_SECONDS / 2), 0)
        self.assertFalse((self.root / paths.LEDGER / paths.ARCHIVES["status.jsonl"]).exists())
        self.assertEqual(sessions.tidy(self.led, min_bytes=size, max_bytes=size), 8)
        self.assertEqual(sessions.tidy(self.led), 0)

    def old_session(self):
        self.at(0)
        sessions.seen(self.led, A, "startup")
        for turn in range(5):
            self.at(turn * 10 + 1)
            sessions.prompt(self.led, A)
            sessions.helper_start(self.led, A, "x1")
            sessions.helper_stop(self.led, A, "x1")
            sessions.file_block(self.led, A, statusblock.Block("aaaaaaaa", "T2", "returned"))
        self.at(60)
        sessions.end(self.led, A)
        self.at(8 * DAY)

    def log(self):
        target = self.root / paths.LEDGER / paths.HOOK_LOG
        return [line.split(" ", 1)[1] for line in target.read_text().splitlines()] if target.exists() else []

    def test_a_folder_at_a_new_files_name_stops_every_tidy_before_it_writes_anything(self):
        for name in ("status.jsonl", "helpers.jsonl"):
            self.root = self.project("new-" + name)
            self.led = store.Ledger(self.root)
            self.addCleanup(self.led.close)
            self.old_session()
            (self.root / paths.LEDGER / (name + paths.NEW)).mkdir()
            before = {entry: (self.root / paths.LEDGER / entry).read_bytes()
                      for entry in ("status.jsonl", "helpers.jsonl")}
            for _ in range(3):
                self.assertEqual(sessions.tidy(self.led), 0)
            self.assertEqual({entry: (self.root / paths.LEDGER / entry).read_bytes() for entry in before}, before)
            for archive in paths.ARCHIVES.values():
                self.assertFalse((self.root / paths.LEDGER / archive).exists(), (name, archive))
            self.assertEqual(self.log(), [store.NEW_NOT_WRITABLE] * 3, name)
            os.rmdir(self.root / paths.LEDGER / (name + paths.NEW))
            self.assertGreater(sessions.tidy(self.led), 0)

    def test_a_folder_at_an_archives_name_stops_every_tidy_before_it_writes_anything(self):
        for name in paths.ARCHIVES.values():
            self.root = self.project("archive-" + name)
            self.led = store.Ledger(self.root)
            self.addCleanup(self.led.close)
            self.old_session()
            (self.root / paths.LEDGER / name).mkdir()
            before = sorted(os.listdir(self.root / paths.LEDGER)) + [paths.HOOK_LOG]
            lines = self.lines("status.jsonl") + self.lines("helpers.jsonl")
            for _ in range(3):
                self.assertEqual(sessions.tidy(self.led), 0)
            self.assertEqual(self.lines("status.jsonl") + self.lines("helpers.jsonl"), lines)
            self.assertEqual(sorted(os.listdir(self.root / paths.LEDGER)), sorted(before))
            self.assertEqual(self.log(), [store.ARCHIVE_NOT_A_FILE] * 3, name)
            os.rmdir(self.root / paths.LEDGER / name)
            self.assertGreater(sessions.tidy(self.led), 0)


class FiftyWritersAndATidy(support.ProjectCase):
    """S9 with a tidy in the middle: fifty processes write at once, one of them tidies, no line is lost."""

    WRITER = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from hitw import asks, sessions, store\n"
        "with store.Ledger(sys.argv[2]) as led, led.lock(seconds=90):\n"
        "    if sys.argv[3] == 'tidy':\n"
        "        print(sessions.tidy(led))\n"
        "    else:\n"
        "        sid = '%08x-0000-4000-8000-000000000000' % (0x20000000 + int(sys.argv[3]))\n"
        "        sessions.prompt(led, sid)\n"
        "        print(asks.open_ask(led, sid, 'fyi', 'note number ' + sys.argv[3]).id)\n"
    )

    def test_fifty_writers_and_a_tidy_keep_every_line_once(self):
        root = self.project()
        old = "2026-01-01T00:00:00+00:00"
        status = root / paths.LEDGER / "status.jsonl"
        with open(status, "w") as out:
            for n in range(1500):
                sid = "%08x-0000-4000-8000-000000000000" % (0x10000000 + n % 100)
                line = {"v": 1, "at": old, "session": sid[:8], "sid": sid, "event": "prompt", "state": "running",
                        "task": None}
                if n >= 1400:
                    line.update(event="end", state="gone")
                    line.pop("task")
                out.write(json.dumps(line) + "\n")
        os.chmod(status, 0o600)
        original = status.read_bytes().splitlines()
        lib = str(support.ROOT / "lib")
        env = support.clean_env()
        children = []
        for n in range(51):
            which = "tidy" if n == 25 else str(n)
            children.append(subprocess.Popen([sys.executable, "-I", "-c", self.WRITER, lib, str(root), which],
                                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env))
        said = []
        for child in children:
            out, err = child.communicate(timeout=120)
            self.assertEqual(child.returncode, 0, err.decode())
            said.append(out.decode().strip())
        tidied = int(said.pop(25))
        self.assertEqual(sorted(said, key=lambda i: int(i[1:])), ["A%d" % n for n in range(1, 51)])
        live = status.read_bytes().splitlines()
        archive = root / paths.LEDGER / paths.ARCHIVES["status.jsonl"]
        moved = archive.read_bytes().splitlines() if archive.exists() else []
        self.assertEqual(len(moved), tidied)
        self.assertGreater(tidied, 1000)
        written = [line for line in live if line not in original]
        self.assertEqual(len(written), 50)
        self.assertEqual(sorted(moved + [line for line in live if line in original]), sorted(original))
        for line in written:
            self.assertEqual(support.check_record("status.jsonl", json.loads(line)), [])
        self.assertEqual(len((root / paths.LEDGER / "asks.jsonl").read_text().splitlines()), 50)


class AHostileClone(support.ProjectCase):
    def test_nothing_is_written_without_the_local_switch(self):
        root = self.project(enabled=False)
        with store.Ledger(root) as led:
            with self.assertRaises(store.Closed):
                sessions.seen(led, A, "startup")
        self.assertEqual(sorted(os.listdir(root / paths.LEDGER)), [".gitignore", "config.json"])

    def test_a_record_file_linked_outside_pauses_the_store_and_the_outside_file_is_untouched(self):
        root = self.project()
        outside = self.tmp / "outside.jsonl"
        outside.write_text("")
        os.symlink(outside, root / paths.LEDGER / "status.jsonl")
        with store.Ledger(root) as led:
            with self.assertRaises(store.Closed) as caught:
                sessions.seen(led, A, "startup")
        self.assertEqual(caught.exception.gate.reason, store.FILE_REFUSED)
        self.assertEqual(outside.read_text(), "")
        self.assertFalse((root / paths.LEDGER / "sessions.jsonl").exists())

    def test_a_records_folder_linked_outside_is_never_opened(self):
        outside = self.project("outside")
        root = self.project("clone", ledger=False)
        os.symlink(outside / paths.LEDGER, root / paths.LEDGER)
        with self.assertRaises(paths.Refused):
            store.Ledger(root)
        self.assertEqual(fold.load(root).sessions(), [])
        self.assertEqual(sorted(os.listdir(outside / paths.LEDGER)),
                         sorted([".gitignore", "config.json", "config.local.json"]))


class RecordFile(SessionCase):
    """Where Claude Code keeps a session's or a helper's record: checked as text, marked, written once per key."""

    OWN = "/cc/projects/-x/%s.jsonl" % A
    HELPER = "/cc/projects/-x/%s/subagents/agent-a41c09d2e7b85f36a.jsonl" % A

    def record(self, agent, path):
        with self.led.lock():
            return sessions.record_file(self.led, A, agent, path)

    def test_a_known_sessions_path_is_written_marked_once(self):
        sessions.seen(self.led, A, "startup")
        self.assertTrue(self.record("", self.OWN).wrote)
        self.assertEqual(self.record("", self.OWN).why, sessions.ALREADY_RECORDED)
        self.assertTrue(self.record("a41c09d2e7b85f36a", self.HELPER).wrote)
        rows = [row for row in self.rows("sessions.jsonl") if row["event"] == "file"]
        self.assertEqual([(row["agent_id"], row["path"]) for row in rows], [("", self.OWN),
                                                                            ("a41c09d2e7b85f36a", self.HELPER)])
        self.assertTrue(all(self.led.marked("sessions.jsonl", row) for row in rows))
        self.assertEqual(fold.load(self.root).skipped_lines, 0)
        self.assertFalse(self.card()["archived"])

    def test_an_unknown_session_or_a_turn_on_without_a_key_writes_nothing(self):
        self.assertEqual(self.record("", self.OWN).why, sessions.UNKNOWN_SESSION)
        sessions.seen(self.led, A, "startup")
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value[config.KEY]
        local.write_text(config.dumps(value))
        fresh = store.Ledger(self.root)
        self.addCleanup(fresh.close)
        with fresh.lock():
            self.assertEqual(sessions.record_file(fresh, A, "", self.OWN).why, sessions.NO_KEY)

    def test_a_path_that_does_not_end_in_its_records_own_name_is_refused(self):
        sessions.seen(self.led, A, "startup")
        for agent, path in (("", "/cc/projects/-x/other.jsonl"), ("", "cc/%s.jsonl" % A), ("", "/a/../%s.jsonl" % A),
                            ("", "/a/\x07/%s.jsonl" % A), ("", "/a/\ud800/%s.jsonl" % A), ("", 5),
                            ("a41c09d2e7b85f36a", self.OWN), ("b7e2f0a914c36d58b", self.HELPER)):
            self.assertEqual(self.record(agent, path).why, sessions.BAD_PATH, path)
        self.assertEqual(self.record("../x", self.HELPER).why, sessions.NO_AGENT)
        self.assertEqual(self.record(None, self.HELPER).why, sessions.NO_AGENT)
