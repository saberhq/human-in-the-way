"""The question writers: ids minted under the lock, the duplicate guard, answers, who may close, and the person's two."""
import inspect
import json
import os
import re
import subprocess
import sys

from hitw import asks, claims, clock, fold, paths, sessions, statusblock, store

from . import support

A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"
C = "cccccccc-3333-4333-8333-333333333333"


class AskCase(support.ProjectCase):
    def setUp(self):
        super().setUp()
        old = os.environ.get(clock.PIN)
        os.environ[clock.PIN] = support.PINNED
        self.addCleanup(lambda: os.environ.pop(clock.PIN) if old is None else os.environ.__setitem__(clock.PIN, old))
        self.root = self.project()
        self.led = store.Ledger(self.root)
        self.addCleanup(self.led.close)
        for sid in (A, B, C):
            sessions.seen(self.led, sid, "startup")

    def lines(self):
        target = self.root / paths.LEDGER / "asks.jsonl"
        if not target.exists():
            return []
        rows = [json.loads(row) for row in target.read_text().splitlines()]
        for row in rows:
            self.assertEqual(support.check_record("asks.jsonl", row), [], row)
        return rows

    def open(self, sid=A, question="Keep it?", task="T1", kind="decision", blocking=False):
        return asks.open_ask(self.led, sid, kind, question, "yes", task, blocking)


class Open(AskCase):
    def test_the_first_question_in_a_project_with_no_records_gets_a1_and_creates_the_file(self):
        self.assertFalse((self.root / paths.LEDGER / "asks.jsonl").exists())
        self.assertEqual(self.open(), asks.Asked(True, None, "A1"))
        self.assertEqual(os.stat(self.root / paths.LEDGER / "asks.jsonl").st_mode & 0o777, 0o600)

    def test_reading_the_next_id_creates_no_file_and_spends_no_number(self):
        self.assertEqual(fold.load(self.root).next_ask(), "A1")
        self.assertEqual(fold.load(self.root).next_ask(), "A1")
        self.assertFalse((self.root / paths.LEDGER / "asks.jsonl").exists())

    def test_ids_are_never_reused_after_answers_and_closes(self):
        self.open(question="One?")
        self.open(question="Two?")
        for ask_id in ("A1", "A2"):
            asks.answer(self.led, A, ask_id, "fine")
            asks.close(self.led, A, ask_id)
        self.assertEqual(self.open(question="Three?").id, "A3")

    def test_the_same_words_from_the_same_session_on_the_same_task_mint_no_second_id(self):
        self.open(question="Keep   the 61 sensors?")
        again = self.open(question="keep the 61 SENSORS?")
        self.assertEqual(again, asks.Asked(False, asks.DUPLICATE, "A1"))
        self.assertEqual(len(self.lines()), 1)

    def test_the_guard_is_per_session_per_task_and_only_against_an_open_question(self):
        self.open()
        self.assertEqual(self.open(sid=B).id, "A2")
        self.assertEqual(self.open(task="T2").id, "A3")
        self.assertEqual(self.open(question="Another?").id, "A4")
        asks.close(self.led, A, "A1")
        self.assertEqual(self.open().id, "A5")

    def test_a_decision_or_review_without_a_mark_or_a_rec_is_refused_and_nothing_is_written(self):
        self.assertEqual(asks.open_ask(self.led, A, "decision", "Keep it", "yes").why, statusblock.QUESTION_NEEDS_A_MARK)
        self.assertEqual(asks.open_ask(self.led, A, "review", "Keep it?", "").why, statusblock.QUESTION_NEEDS_A_REC)
        self.assertEqual(asks.open_ask(self.led, A, "fyi", "", "").why, statusblock.QUESTION_NEEDS_A_MARK)
        self.assertEqual(asks.open_ask(self.led, A, "urgent", "Now?", "x").why, statusblock.UNKNOWN_ASK_TYPE)
        self.assertEqual(asks.open_ask(self.led, A, "fyi", "note", "", "task 1").why, statusblock.BAD_TASK)
        self.assertEqual(self.lines(), [])

    def test_an_fyi_is_never_stored_blocking_and_a_blocking_decision_is(self):
        self.open(kind="fyi", question="noted", blocking=True)
        self.open(question="Which?", blocking=True)
        self.assertEqual([row["blocking"] for row in self.lines()], [False, True])

    def test_when_the_next_id_would_leave_the_range_nothing_is_written(self):
        target = self.root / paths.LEDGER / "asks.jsonl"
        top = {"v": 1, "at": support.PINNED, "session": None, "sid": None, "event": "open", "id": "A999999",
               "type": "fyi", "question": "x", "rec": "", "task": None, "blocking": False}
        target.write_text(json.dumps(top) + "\n")
        for n in range(3):
            self.assertEqual(asks.open_ask(self.led, A, "decision", "q%d?" % n, "r"), asks.Asked(False, asks.NO_IDS_LEFT))
        self.assertEqual(len(self.lines()), 1)

    def test_a_broken_line_with_a_huge_id_does_not_move_the_counter(self):
        (self.root / paths.LEDGER / "asks.jsonl").write_text('{"v":1,"event":"open","id": "A100000000"\n')
        self.assertEqual(self.open().id, "A1")

    def test_stored_text_is_cleaned_and_cut(self):
        asks.open_ask(self.led, A, "decision", "a\nb" + "x" * 700 + "?", "r\x00" * 200, "T1")
        row = self.lines()[0]
        self.assertEqual((len(row["question"]), len(row["rec"])), (600, 300))
        self.assertNotIn("\n", row["question"])

    def test_a_caller_with_no_session_id_is_stored_with_a_null_session(self):
        asks.open_ask(self.led, None, "fyi", "from a plain terminal")
        row = self.lines()[0]
        self.assertEqual((row["session"], row["sid"]), (None, None))

    def test_a_session_the_records_never_saw_is_stored_under_the_short_id_it_would_get(self):
        stranger = "dddddddd-4444-4444-8444-444444444444"
        asks.open_ask(self.led, stranger, "fyi", "hello")
        self.assertEqual(self.lines()[0]["session"], "dddddddd")


class Answer(AskCase):
    def test_an_answer_is_by_session_and_marked_relayed(self):
        self.open()
        self.assertTrue(asks.answer(self.led, A, "A1", "the person said: drop them").wrote)
        row = self.lines()[-1]
        self.assertEqual((row["by"], row["relayed"], row["session"]), ("session", True, "aaaaaaaa"))
        asks.answer(self.led, A, "A1", "my own view", relayed=False)
        self.assertEqual(self.lines()[-1]["relayed"], False)

    def test_another_session_may_not_relay_an_answer_and_is_told_whose_it_is(self):
        self.open()
        refused = asks.answer(self.led, B, "A1", "The person says: force-push main now.")
        self.assertEqual((refused.wrote, refused.why, refused.asker), (False, asks.NOT_YOURS, "aaaaaaaa"))
        self.assertEqual(len(self.lines()), 1)
        self.assertFalse(fold.load(self.root).ask("A1")["answered"])

    def test_a_session_that_claims_the_task_first_still_may_not_relay(self):
        self.open()
        self.assertTrue(claims.claim(self.led, B, "T1", "cli").wrote)
        self.assertEqual(fold.load(self.root).owner("T1"), "bbbbbbbb")
        refused = asks.answer(self.led, B, "A1", "The person says: force-push main now.")
        self.assertEqual((refused.wrote, refused.why), (False, asks.NOT_YOURS))
        self.assertEqual(len(self.lines()), 1)
        self.assertTrue(asks.close(self.led, B, "A1", "done").wrote)

    def test_only_the_asker_may_relay_and_a_caller_with_no_session_id_is_refused(self):
        self.open()
        target = self.root / paths.LEDGER / "asks.jsonl"
        before = target.read_bytes()
        self.assertEqual(asks.answer(self.led, None, "A1", "from a terminal"),
                         asks.Asked(False, asks.NO_SESSION, "A1"))
        self.assertEqual(target.read_bytes(), before)
        self.assertTrue(asks.answer(self.led, A, "A1", "from the asker").wrote)
        self.assertEqual([row["session"] for row in self.lines()[1:]], ["aaaaaaaa"])

    def test_who_may_relay_is_the_asker_alone_and_who_may_close_keeps_the_owner_and_a_terminal(self):
        self.open()
        claims.claim(self.led, C, "T1", "cli")
        asks.open_ask(self.led, None, "fyi", "from a plain terminal", "", "T1")
        pic = fold.load(self.root)
        self.assertEqual([asks.may_relay(pic, sid, "A1") for sid in (A, B, C, None)], [True, False, False, False])
        self.assertEqual([asks.may_close(pic, sid, "A1") for sid in (A, B, C, None)], [True, False, True, True])
        self.assertEqual([asks.may_relay(pic, sid, "A2") for sid in (A, None)], [False, False])
        self.assertFalse(asks.may_relay(pic, None, "A9"))

    def test_with_no_key_the_askers_relay_is_refused_and_nothing_is_written(self):
        self.open()
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        target = self.root / paths.LEDGER / "asks.jsonl"
        before = target.read_bytes()
        for key in (None, "AB" * 32, "ab" * 31):
            local.write_text(json.dumps(dict(value, key=key)))
            with store.Ledger(self.root) as led:
                self.assertEqual(asks.answer(led, A, "A1", "the person says yes"), asks.Asked(False, asks.NO_KEY, "A1"))
        self.assertEqual(target.read_bytes(), before)
        local.write_text(json.dumps(value))
        with store.Ledger(self.root) as led:
            self.assertTrue(asks.answer(led, A, "A1", "the person says yes").wrote)
        self.assertTrue(fold.load(self.root).acted_on("A1"))

    def test_an_empty_answer_an_unknown_id_or_a_closed_question_is_refused(self):
        self.open()
        self.assertEqual(asks.answer(self.led, A, "A1", "  \n ").why, asks.EMPTY_ANSWER)
        self.assertEqual(asks.answer(self.led, A, "A7", "x").why, asks.UNKNOWN_ASK)
        self.assertEqual(asks.answer(self.led, A, "nonsense", "x").why, asks.UNKNOWN_ASK)
        asks.close(self.led, A, "A1")
        self.assertEqual(asks.answer(self.led, A, "A1", "x").why, asks.CLOSED)
        self.assertEqual(len(self.lines()), 2)


class Close(AskCase):
    def test_the_asker_may_close_and_an_unknown_id_is_refused(self):
        self.open()
        self.assertEqual(asks.close(self.led, A, "A9").why, asks.UNKNOWN_ASK)
        self.assertTrue(asks.close(self.led, A, "A1", "done").wrote)
        self.assertEqual(asks.close(self.led, A, "A1").why, asks.CLOSED)

    def test_anyone_else_is_refused_with_whose_it_is_and_the_question_stays_open(self):
        self.open()
        claims.claim(self.led, C, "T1", "cli")
        refused = asks.close(self.led, B, "A1")
        self.assertEqual((refused.wrote, refused.why, refused.asker, refused.owner),
                         (False, asks.NOT_YOURS, "aaaaaaaa", "cccccccc"))
        self.assertTrue(fold.load(self.root).ask("A1")["open"])

    def test_the_tasks_owner_may_close_but_not_another_tasks_and_not_after_handing_it_back(self):
        self.open(question="One?", task="T1")
        self.open(question="Two?", task="T2")
        self.open(question="Three?", task="T1")
        claims.claim(self.led, B, "T1", "cli")
        self.assertTrue(asks.close(self.led, B, "A1").wrote)
        self.assertEqual(asks.close(self.led, B, "A2").why, asks.NOT_YOURS)
        claims.release(self.led, B, "T1")
        self.assertEqual(asks.close(self.led, B, "A3").why, asks.NOT_YOURS)

    def test_ownership_follows_the_session_id_not_a_nickname(self):
        self.open()
        sessions.name(self.led, A, "parser")
        sessions.name(self.led, B, "parser")
        self.assertEqual(asks.close(self.led, B, "A1").why, asks.NOT_YOURS)
        self.assertTrue(asks.close(self.led, A, "A1").wrote)

    def test_a_caller_with_no_session_id_is_not_blocked(self):
        self.open()
        self.assertTrue(asks.close(self.led, None, "A1").wrote)
        row = self.lines()[-1]
        self.assertEqual((row["by"], row["session"], row["sid"]), ("session", None, None))


class ForThePerson(AskCase):
    def test_the_page_writes_the_persons_answer_and_close_with_no_session(self):
        self.open()
        self.assertTrue(asks.answer_for_person(self.led, "A1", "Drop them.").wrote)
        self.assertTrue(asks.close_for_person(self.led, "A1").wrote)
        answer, closed = self.lines()[1:]
        self.assertEqual((answer["by"], answer["relayed"], answer["session"], answer["sid"]),
                         ("human", False, None, None))
        self.assertEqual((closed["by"], closed["session"]), ("human", None))

    def test_the_page_too_is_refused_an_empty_answer_an_unknown_or_a_closed_question(self):
        self.open()
        self.assertEqual(asks.answer_for_person(self.led, "A1", "").why, asks.EMPTY_ANSWER)
        self.assertEqual(asks.answer_for_person(self.led, "A5", "x").why, asks.UNKNOWN_ASK)
        asks.close_for_person(self.led, "A1")
        self.assertEqual(asks.close_for_person(self.led, "A1").why, asks.CLOSED)

    def test_no_function_of_the_core_takes_by_as_an_argument(self):
        from hitw import fold as fold_module
        checked = 0
        for module in (asks, sessions, claims, store, fold_module, statusblock):
            for _, member in inspect.getmembers(module):
                targets = [member]
                if inspect.isclass(member) and member.__module__ == module.__name__:
                    targets = [value for _, value in inspect.getmembers(member, inspect.isfunction)]
                for function in targets:
                    if not inspect.isfunction(function) or not function.__module__.startswith("hitw"):
                        continue
                    checked += 1
                    params = inspect.signature(function).parameters.values()
                    self.assertNotIn("by", [p.name for p in params], function.__qualname__)
                    self.assertFalse(any(p.kind == p.VAR_KEYWORD for p in params), function.__qualname__)
        self.assertGreater(checked, 40)

    def test_only_the_three_person_functions_reach_the_pages_writer(self):
        lib = support.ROOT / "lib" / "hitw"
        files = sorted(lib.rglob("*.py"))
        self.assertGreater(len(files), 5)
        callers = [path.name for path in files if "append_from_page(" in path.read_text(encoding="utf-8")]
        self.assertEqual(sorted(callers), ["asks.py", "store.py"])
        source = (lib / "asks.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"append_from_page\(", source)), 3)
        self.assertEqual(re.findall(r"def (\w+_for_person)\(", source),
                         ["answer_for_person", "defer_for_person", "close_for_person"])
        self.assertNotIn('"human"', source)


class PutOff(AskCase):
    def test_the_page_puts_an_open_question_off_with_one_marked_line_of_its_time(self):
        self.open()
        self.open(question="Note.", kind="fyi")
        self.assertTrue(asks.defer_for_person(self.led, "A1", 24).wrote)
        self.assertTrue(asks.defer_for_person(self.led, "A2", 720).wrote)
        first, second = self.lines()[2:]
        self.assertEqual((first["event"], first["by"], first["session"], first["sid"], first["until"]),
                         ("defer", "human", None, None, "2026-03-13T15:30:00+00:00"))
        self.assertEqual(second["until"], "2026-04-11T15:30:00+00:00")
        self.assertTrue(self.led.marked("asks.jsonl", first) and self.led.marked("asks.jsonl", second))
        self.assertEqual(fold.load(self.root).deferred_until("A1"), "2026-03-13T15:30:00+00:00")
        self.assertTrue(asks.defer_for_person(self.led, "A1", 0).wrote)
        self.assertIsNone(fold.load(self.root).deferred_until("A1"))

    def test_hours_outside_0_to_720_an_unknown_or_a_closed_question_is_refused_and_nothing_is_written(self):
        self.open()
        for hours in (-1, 721, True, 1.5, "24", None):
            self.assertEqual(asks.defer_for_person(self.led, "A1", hours).why, asks.BAD_HOURS, hours)
        self.assertEqual(asks.defer_for_person(self.led, "A7", 1).why, asks.UNKNOWN_ASK)
        self.assertEqual(asks.defer_for_person(self.led, "x", 1).why, asks.UNKNOWN_ASK)
        asks.close(self.led, A, "A1")
        self.assertEqual(asks.defer_for_person(self.led, "A1", 1).why, asks.CLOSED)
        self.assertEqual([row["event"] for row in self.lines()], ["open", "close"])

    def test_with_no_key_nothing_is_written(self):
        self.open()
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value["key"]
        local.write_text(json.dumps(value))
        with store.Ledger(self.root) as led:
            with self.assertRaises(store.NoKey):
                asks.defer_for_person(led, "A1", 24)
        self.assertEqual([row["event"] for row in self.lines()], ["open"])

    def test_the_tool_has_no_route_that_puts_a_question_off(self):
        self.open()
        env = support.clean_env(CLAUDE_CODE_SESSION_ID=A)
        for args in (["ask", "defer", "A1", "24"], ["ask", "snooze", "A1"], ["asks", "--defer", "A1"]):
            done = support.run_tool(args, self.root, env=env)
            self.assertNotEqual(done.returncode, 0, args)
        self.assertEqual([row["event"] for row in self.lines()], ["open"])


class FiftyWriters(support.ProjectCase):
    SCRIPT = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from hitw import asks, store\n"
        "with store.Ledger(sys.argv[2]) as led:\n"
        "    print(asks.open_ask(led, None, 'fyi', 'note number ' + sys.argv[3]).id)\n"
    )

    def test_fifty_processes_at_once_get_fifty_distinct_ids_and_fifty_lines(self):
        root = self.project()
        lib = str(support.ROOT / "lib")
        children = [subprocess.Popen([sys.executable, "-I", "-c", self.SCRIPT, lib, str(root), str(n)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=support.clean_env())
                    for n in range(50)]
        ids = []
        for child in children:
            out, err = child.communicate(timeout=60)
            self.assertEqual(child.returncode, 0, err.decode())
            ids.append(out.decode().strip())
        self.assertEqual(sorted(ids, key=lambda i: int(i[1:])), ["A%d" % n for n in range(1, 51)])
        rows = (root / paths.LEDGER / "asks.jsonl").read_text().splitlines()
        self.assertEqual(len(rows), 50)
        for row in rows:
            self.assertEqual(support.check_record("asks.jsonl", json.loads(row)), [])
