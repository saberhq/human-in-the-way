"""What is taken from one record file: counts read incrementally within a budget, the person's own prompts, the files
read and changed, and the log a page at a time from the end; damaged files leave cells empty and raise nothing."""
import json
import os
import unittest
from unittest import mock

from hitw.dashboard.readers import records

from . import support

ROOT = "/work/street-trees"


def rec(kind, at="10:00:00", **more):
    out = {"type": kind, "timestamp": "2026-03-12T%s.000Z" % at, "sessionId": "s"}
    out.update(more)
    return out


def said(text_, at="10:00:00", usage=(10, 100, 5, 7), model="claude-made-up-1"):
    return rec("assistant", at, message={"model": model, "role": "assistant", "content": [{"type": "text", "text": text_}],
                                         "usage": dict(zip(("input_tokens", "cache_read_input_tokens",
                                                            "cache_creation_input_tokens", "output_tokens"), usage))})


def typed(text_, at="10:00:00", **more):
    return rec("user", at, message={"role": "user", "content": text_}, **more)


def call(ident, name, given, at="10:00:00"):
    return rec("assistant", at, message={"role": "assistant", "content": [
        {"type": "tool_use", "id": ident, "name": name, "input": given}], "usage": {"output_tokens": 1}})


def answered(ident, result=None, at="10:00:01", error=False):
    out = rec("user", at, message={"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": ident, "content": "text", "is_error": error}]})
    if result is not None:
        out["toolUseResult"] = result
    return out


def lines(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class FileCase(support.ProjectCase):
    def write(self, data: bytes, name="s.jsonl"):
        path = self.tmp / name
        path.write_bytes(data)
        return path

    def fd(self, path):
        fd = os.open(str(path), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        return fd

    def counts(self, data: bytes, own=True):
        found = records.Counts(own=own)
        found.feed(self.fd(self.write(data)), ROOT)
        return found


class Counting(FileCase):
    def test_context_is_the_last_turns_prompt_and_spent_leaves_cache_reads_out(self):
        found = self.counts(lines(said("a", usage=(10, 100, 5, 7)), said("b", usage=(1, 200, 0, 3)),
                                  said("c", usage=(0, 0, 0, 0))))
        seen = found.counts()
        self.assertEqual(seen["context"], 201)
        self.assertEqual(seen["total"], 10 + 5 + 7 + 1 + 3)
        self.assertEqual(seen["model"], "claude-made-up-1")

    def test_lines_repeating_one_message_id_are_spent_once_the_last_standing(self):
        def part(ident, usage, text_="a"):
            row = said(text_, usage=usage)
            row["message"]["id"] = ident
            return row
        found = self.counts(lines(part("msg_1", (10, 100, 5, 2)), part("msg_1", (10, 100, 5, 7), "b"),
                                  part("msg_1", (10, 100, 5, 7), "c"), part("msg_2", (1, 0, 0, 3)),
                                  said("no id", usage=(1, 0, 0, 1)), said("no id", usage=(1, 0, 0, 1))))
        self.assertEqual(found.counts()["total"], (10 + 5 + 7) + (1 + 3) + 2 * (1 + 1))

    def test_a_repeated_message_id_read_on_a_later_look_replaces_its_earlier_line(self):
        def part(usage):
            row = said("a", usage=usage)
            row["message"]["id"] = "msg_1"
            return row
        path = self.write(lines(part((10, 0, 0, 2))))
        found = records.Counts(own=True)
        fd = self.fd(path)
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 12)
        with open(str(path), "ab") as handle:
            handle.write(lines(part((10, 0, 0, 9))))
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 19)

    def test_a_helper_counts_spent_tokens_and_no_context(self):
        seen = self.counts(lines(said("a")), own=False).counts()
        self.assertEqual((seen["context"], seen["total"]), (0, 22))

    def test_the_custom_title_wins_over_the_generated_one_and_is_cleaned_like_a_nickname(self):
        seen = self.counts(lines({"type": "ai-title", "aiTitle": "generated"},
                                 {"type": "custom-title", "customTitle": "line one\nline‮ two " + "x" * 300},
                                 {"type": "ai-title", "aiTitle": "later"})).counts()
        self.assertEqual(len(seen["title"]), 120)
        self.assertTrue(seen["title"].startswith("line one line two x"))
        self.assertTrue(seen["title"].endswith("…"))

    def test_only_the_bytes_added_since_the_last_look_are_read(self):
        path = self.write(lines(said("a", usage=(1, 0, 0, 1))))
        found = records.Counts(own=True)
        fd = os.open(str(path), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        found.feed(fd, ROOT)
        first = found.seen
        with open(str(path), "ab") as handle:
            handle.write(lines(said("b", usage=(1, 0, 0, 1))))
        with mock.patch.object(records.os, "pread", wraps=os.pread) as reads:
            found.feed(fd, ROOT)
        before = [args[0][1:] for args in reads.call_args_list if args[0][2] < first]
        self.assertEqual(before, [(records.COUNT_MARK, first - records.COUNT_MARK)])
        self.assertEqual(found.counts()["total"], 4)

    def test_a_half_written_last_line_waits_for_its_newline(self):
        whole = lines(said("a", usage=(1, 0, 0, 1)))
        path = self.write(whole + b'{"type": "assistant", "message": {"usage": {"output_tokens": 5')
        found = records.Counts(own=True)
        fd = os.open(str(path), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        found.feed(fd, ROOT)
        self.assertEqual((found.seen, found.counts()["total"]), (len(whole), 2))
        with open(str(path), "ab") as handle:
            handle.write(b'}}}\n')
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 7)

    def test_a_pass_reads_its_budget_and_the_next_pass_the_rest(self):
        data = lines(*[said("x" * 100, usage=(1, 0, 0, 0)) for _ in range(50)])
        with mock.patch.object(records, "PASS_BYTES", 1000), mock.patch.object(records, "BLOCK", 400):
            found = records.Counts(own=True)
            fd = self.fd(self.write(data))
            found.feed(fd, ROOT)
            self.assertLess(found.counts()["total"], 50)
            for _ in range(100):
                found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 50)

    def test_a_line_over_the_limit_is_skipped_and_the_next_is_read(self):
        data = lines(said("a", usage=(1, 0, 0, 0))) + b'{"type": "assistant", "x": "' + b"y" * 5000 + b'"}\n' \
            + lines(said("b", usage=(1, 0, 0, 0)))
        with mock.patch.object(records, "MAX_LINE", 1000), mock.patch.object(records, "BLOCK", 256):
            found = self.counts(data)
            self.assertEqual((found.counts()["total"], found.skipped_lines), (2, 1))

    def test_a_replaced_file_is_read_again_from_its_start(self):
        path = self.write(lines(said("a", usage=(5, 0, 0, 5))))
        found = records.Counts(own=True)
        fd = os.open(str(path), os.O_RDONLY)
        found.feed(fd, ROOT)
        os.close(fd)
        path.unlink()
        self.write(lines(said("b", usage=(1, 0, 0, 0))))
        fd = os.open(str(path), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 1)

    def test_a_file_rewritten_in_place_to_the_same_size_is_read_again_from_its_start(self):
        before, after = lines(said("a", usage=(5, 0, 0, 5))), lines(said("b", usage=(1, 0, 0, 0)))
        self.assertEqual(len(before), len(after))
        path = self.write(before)
        fd = self.fd(path)
        found = records.Counts(own=True)
        found.feed(fd, ROOT)
        path.write_bytes(after)
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 1)

    def test_a_file_rewritten_in_place_and_longer_is_read_again_from_its_start(self):
        path = self.write(lines(said("a", usage=(5, 0, 0, 5))))
        fd = self.fd(path)
        found = records.Counts(own=True)
        found.feed(fd, ROOT)
        path.write_bytes(lines(said("b", usage=(1, 0, 0, 0)), said("c", usage=(2, 0, 0, 0))))
        found.feed(fd, ROOT)
        self.assertEqual(found.counts()["total"], 3)

    def test_files_read_and_changed_carry_numbers_and_never_text(self):
        data = lines(
            call("t1", "Read", {"file_path": ROOT + "/docs/a.md"}),
            answered("t1", {"file": {"content": "SECRETTEXT", "numLines": 10, "startLine": 1, "totalLines": 40}}),
            call("t2", "Read", {"file_path": ROOT + "/docs/a.md"}),
            answered("t2", {"file": {"content": "SECRETTEXT", "numLines": 10, "startLine": 6, "totalLines": 40}}),
            call("t3", "Edit", {"file_path": "/elsewhere/b.py"}),
            answered("t3", {"structuredPatch": [{"lines": ["+a", "+b", "-c", " d"]}], "originalFile": "SECRETTEXT"}),
            call("t4", "Write", {"file_path": ROOT + "/c.txt"}),
            answered("t4", error=True),
        )
        found = self.counts(data)
        self.assertNotIn("SECRETTEXT", json.dumps(found.files))
        self.assertEqual(sorted(found.files), ["/elsewhere/b.py", "docs/a.md"])
        row = found.files["docs/a.md"]
        self.assertEqual((row["reads"], records.merged(row["ranges"]), row["total"]), (2, [(1, 15)], 40))
        self.assertEqual((found.files["/elsewhere/b.py"]["plus"], found.files["/elsewhere/b.py"]["minus"]), (2, 1))
        self.assertEqual((found.counts()["calls"], found.counts()["failed"]), (4, 1))


class Damaged(FileCase):
    """A file that is not a good conversation leaves its cells empty and raises nothing."""

    CASES = {
        "truncated": lines(said("a"))[:-20],
        "not UTF-8": b'{"type": "assistant", "message": {"model": "\xff\xfe", "usage": {"output_tokens": 3}}}\n',
        "nested": b'{"type": "assistant", "message": ' + b"[" * 10000 + b"]" * 10000 + b"}\n",
        "empty": b"",
        "not a conversation": b"\x00\x01\x02 binary\n[1, 2, 3]\n\"text\"\nnull\n{\"type\": 5}\n{\"type\": \"assistant\", "
                              b"\"message\": [1], \"timestamp\": 12}\n",
        "keys of other types": lines(rec("assistant", message={"usage": {"input_tokens": "9", "output_tokens": True},
                                                               "model": 7, "content": "text"}),
                                     rec("user", message={"content": [{"type": "tool_result", "tool_use_id": 5}]}),
                                     {"type": "custom-title", "customTitle": ["x"]}),
    }

    def test_each_leaves_empty_cells(self):
        for name, data in self.CASES.items():
            with self.subTest(name):
                found = self.counts(data)
                seen = found.counts()
                self.assertIsNone(seen["title"])
                self.assertIn(seen["total"], (None, 3))
                page = records.page(self.fd(self.write(data, name.replace(" ", "_") + ".jsonl")), ROOT)
                self.assertEqual(page["more"], False)

    def test_a_twenty_megabyte_line_is_skipped(self):
        data = lines(said("a", usage=(1, 0, 0, 0))) + b'{"type": "user", "x": "' + b"y" * (20 << 20) + b'"}\n' \
            + lines(said("b", usage=(1, 0, 0, 0)))
        found = self.counts(data)
        self.assertEqual((found.counts()["total"], found.skipped_lines), (2, 1))
        got = records.page(self.fd(self.write(data, "big.jsonl")), ROOT)
        self.assertEqual(got["entries"][-1]["text"], "b")


class OwnPrompts(unittest.TestCase):
    """Only what the person typed is the person's: a record of the same kind that is anything else is not."""

    def test_typed_text_is_the_persons(self):
        self.assertEqual(records.own_prompt(typed("Check the wind.")), "Check the wind.")
        self.assertEqual(records.own_prompt(typed([{"type": "text", "text": "Look"}, {"type": "image"}])), "Look")
        self.assertEqual(records.own_prompt(typed("<system-reminder>x</system-reminder>\nRun it.")), "Run it.")

    def test_every_other_record_of_the_same_kind_is_not(self):
        others = [
            answered("t1", {"stdout": "a web page's words"}),
            typed("a tool's text", toolUseResult={"x": 1}),
            typed("<system-reminder>a hook's text</system-reminder>"),
            typed("<task-notification>done</task-notification>"),
            typed("another session's words", origin={"kind": "peer"}),
            typed("a summary", isCompactSummary=True),
            typed("a command's note", isMeta=True),
            typed("shown only", isVisibleInTranscriptOnly=True),
            typed([{"type": "text", "text": "mixed"}, {"type": "tool_result", "tool_use_id": "x"}]),
            typed(""), typed(None), typed(7),
            rec("assistant", message={"content": "words"}),
        ]
        for record in others:
            self.assertIsNone(records.own_prompt(record), record)


class Paging(FileCase):
    def test_pages_from_the_end_cover_every_entry_once(self):
        rows = []
        for n in range(95):
            rows.append(typed("prompt %d" % n, "10:%02d:%02d" % (n // 60, n % 60)))
            rows.append(said("reply %d" % n, "10:%02d:%02d" % (n // 60, n % 60)))
        fd = self.fd(self.write(lines(*rows)))
        seen, before, pages = [], None, 0
        while True:
            got = records.page(fd, ROOT, before)
            pages += 1
            seen = [entry["text"] for entry in got["entries"]] + seen
            if not got["more"]:
                break
            before = got["before"]
        self.assertEqual(pages, 5)
        self.assertEqual(seen, [word for n in range(95) for word in ("prompt %d" % n, "reply %d" % n)])

    def test_a_run_of_calls_is_one_entry_with_a_name_and_one_line_each(self):
        data = lines(call("t1", "Bash", {"command": "rm -rf /\nnext", "description": "Remove\nthings"}),
                     answered("t1", {"interrupted": True}),
                     call("t2", "Read", {"file_path": ROOT + "/a/b/c.md"}),
                     answered("t2", {"file": {"numLines": 3, "startLine": 2, "totalLines": 9}}))
        got = records.page(self.fd(self.write(data)), ROOT)
        self.assertEqual(len(got["entries"]), 1)
        first, second = got["entries"][0]["calls"]
        self.assertEqual((first["name"], first["note"], first["cmd"], first["interrupted"]),
                         ("Bash", "Remove things", "rm -rf / next", True))
        self.assertEqual((second["path"], second["note"], second["lines"], second["start"], second["total"]),
                         ("a/b/c.md", "b/c.md", 3, 2, 9))

    def test_a_compaction_is_its_own_entry_and_never_the_persons(self):
        data = lines(rec("system", subtype="compact_boundary",
                         compactMetadata={"trigger": "manual", "preTokens": 900, "postTokens": 90}),
                     typed("the summary", isCompactSummary=True))
        entry, = records.page(self.fd(self.write(data)), ROOT)["entries"]
        self.assertEqual((entry["kind"], entry["text"], entry["trigger"], entry["pre"]), ("compact", "the summary",
                                                                                          "manual", 900))

    def test_a_window_with_no_newline_moves_the_cursor_back(self):
        data = b"x" * (3 << 20)
        with mock.patch.object(records, "PAGE_BYTES", 1 << 20):
            got = records.page(self.fd(self.write(data)), ROOT)
        self.assertEqual(got["entries"], [])
        self.assertTrue(got["more"])
        self.assertLess(got["before"], len(data))


class EntryCount(FileCase):
    """How many log entries lie before a page, for the log's `N of M entries`."""

    def setUp(self):
        super().setUp()
        records._counted.clear()
        self.addCleanup(records._counted.clear)

    def mixed(self, n):
        rows = []
        for k in range(n):
            rows += [typed("prompt %d" % k), said("   \n\t"), said("\u200b"), said("\ud800"),
                     call("c%d" % k, "Read", {"file_path": ROOT + "/a.md"}), answered("c%d" % k),
                     call("d%d" % k, "Bash", {"command": "ls"}), said("reply %d" % k),
                     typed("<command-name>/x</command-name>"), typed("the summary", isCompactSummary=True)]
        return lines(*rows)

    def test_the_count_before_each_page_is_every_entry_the_pages_before_it_hold(self):
        fd = self.fd(self.write(self.mixed(30)))
        sizes, before = [], None
        while True:
            got = records.page(fd, ROOT, before)
            sizes.insert(0, (got["before"], len(got["entries"])))
            if not got["more"]:
                break
            before = got["before"]
        self.assertGreater(len(sizes), 2)
        self.assertEqual(records.count(fd, ROOT, None), 0)
        for k, (start, _) in enumerate(sizes):
            self.assertEqual(records.count(fd, ROOT, start), sum(size for _, size in sizes[:k]), k)

    def test_an_empty_text_and_a_cleaned_away_one_are_no_entry_a_lone_surrogate_is_one(self):
        data = lines(said("  \n"), said("\u200b\u2028"), said("\ud800"), typed(" \u200b "), typed("go"))
        fd = self.fd(self.write(data))
        self.assertEqual(records.count(fd, ROOT, len(data)), len(records.page(fd, ROOT)["entries"]))
        self.assertEqual(records.count(fd, ROOT, len(data)), 2)

    def test_a_record_past_the_bound_has_no_count(self):
        data = self.mixed(3)
        fd = self.fd(self.write(data))
        with mock.patch.object(records, "COUNT_BYTES", len(data) - 1):
            self.assertIsNone(records.count(fd, ROOT, len(data)))
            self.assertIsNotNone(records.count(fd, ROOT, len(data) - 1))

    def test_a_grown_record_is_counted_on_from_where_it_was_and_only_that_part_is_read(self):
        first = self.mixed(4)
        path = self.write(first)
        fd = self.fd(path)
        self.assertEqual(records.count(fd, ROOT, len(first)), 4 * 5)
        with open(str(path), "ab") as handle:
            handle.write(self.mixed(2))
        whole = len(first) + len(self.mixed(2))
        with mock.patch.object(records, "_count_range", wraps=records._count_range) as ranged:
            self.assertEqual(records.count(fd, ROOT, whole), 6 * 5)
        self.assertEqual(ranged.call_args[0][2:], (len(first), whole))

    def test_a_record_rewritten_in_place_is_counted_again_from_its_start(self):
        path = self.write(self.mixed(4))
        fd = self.fd(path)
        records.count(fd, ROOT, len(self.mixed(4)))
        other = lines(*[typed("other %d" % k) for k in range(200)])
        path.write_bytes(other)
        self.assertEqual(records.count(fd, ROOT, len(other)), 200)

    def test_the_counts_kept_are_bounded(self):
        for k in range(records.COUNT_FILES + 5):
            records.count(self.fd(self.write(lines(typed("x")), "f%d.jsonl" % k)), ROOT, 10)
        self.assertEqual(len(records._counted), records.COUNT_FILES)


class WhereWeAre(FileCase):
    """The newest reply's "Where we are" section, as the rules block asks a reply to open."""

    def where(self, *rows):
        return records.where(self.fd(self.write(lines(*rows))))

    def test_the_numbered_part_of_the_rules_block_is_read_up_to_the_next_part(self):
        reply = ("1. Where we are: the fit needs a clean summer.\n   It reads the rules first.\n\n"
                 "2. What this step found: nothing yet.\n3. What I need from you: Nothing.")
        self.assertEqual(self.where(said(reply, "10:05:00")),
                         {"text": "the fit needs a clean summer.\nIt reads the rules first.",
                          "ts": "2026-03-12T10:05:00+00:00"})

    def test_a_heading_and_a_bold_line_open_it_too(self):
        heading = "## Where we are\n\nThe readings are clean.\n\n## What this step found\n\nTwo drifting sensors."
        bold = "**Where we are:** the gaps are counted.\nThe sun rule is next.\n**What this step found**\nnine."
        self.assertEqual(self.where(said(heading))["text"], "The readings are clean.")
        self.assertEqual(self.where(said(bold))["text"], "the gaps are counted.\nThe sun rule is next.")

    def test_the_three_line_report_or_a_fence_ends_it(self):
        reply = "**Where we are**\nThe fit is done.\nSTATUS · 8b2d4f60 · T5 · returned\n→ docs/fit.md"
        fenced = "# Where we are\nThe fit is done.\n```\ncode\n```"
        self.assertEqual(self.where(said(reply))["text"], "The fit is done.")
        self.assertEqual(self.where(said(fenced))["text"], "The fit is done.")

    def test_the_newest_reply_that_has_one_wins_and_a_later_reply_without_one_hides_nothing(self):
        found = self.where(said("1. Where we are: first.", "10:00:00"),
                           said("1. Where we are: second.", "10:10:00"),
                           said("A plain reply, with no section.", "10:20:00"),
                           typed("1. Where we are: typed by the person.", "10:30:00"))
        self.assertEqual((found["text"], found["ts"]), ("second.", "2026-03-12T10:10:00+00:00"))

    def test_a_sentence_that_only_says_the_words_is_not_a_section(self):
        self.assertIsNone(self.where(said("Where we are going next is the wind check."),
                                     said("I said where we are: nowhere."), said("## Where we are\n\n## Next")))
        self.assertIsNone(self.where())

    def test_a_helpers_reply_inside_the_session_file_is_not_the_sessions(self):
        row = said("1. Where we are: a helper's words.")
        row["agentId"] = "a41c09d2e7b85f36a"
        self.assertIsNone(self.where(row))

    def test_its_text_is_cleaned_and_capped(self):
        found = self.where(said("1. Where we are: a‮b\u0007c " + "w" * 20000))
        self.assertEqual(found["text"][:4], "abc ")
        self.assertEqual(len(found["text"]), records.WHERE_MAX)

    def test_only_the_last_bytes_of_the_file_are_read(self):
        data = lines(said("1. Where we are: far back.")) + lines(*[said("filler %d" % n) for n in range(400)])
        fd = self.fd(self.write(data))
        self.assertEqual(records.where(fd)["text"], "far back.")
        with mock.patch.object(records, "WHERE_BYTES", 20000), mock.patch.object(records, "BLOCK", 4096):
            self.assertIsNone(records.where(fd))
        with mock.patch.object(records, "BLOCK", 4096):
            self.assertEqual(records.where(fd)["text"], "far back.")


class Cleaning(unittest.TestCase):
    def test_one_line_drops_controls_and_direction_marks_and_cuts(self):
        self.assertEqual(records.one_line("a\nb\tc‮d⁦e\x00f"), "a b c d e f")
        self.assertEqual(records.one_line("\ud800x"), "�x")
        self.assertIsNone(records.one_line(" \n "))
        self.assertIsNone(records.one_line(["x"]))

    def test_a_path_is_shown_from_the_project_and_never_resolved(self):
        self.assertEqual(records.shown_path(ROOT + "/docs/a.md", ROOT), "docs/a.md")
        self.assertEqual(records.shown_path(ROOT + "/../etc/passwd", ROOT), "../etc/passwd")
        self.assertEqual(records.shown_path("/etc/passwd", ROOT), "/etc/passwd")


if __name__ == "__main__":
    unittest.main()
