"""The plan's usage as Claude Code last stored it: one key, shown only for the file's own account, its age from the
time the key carries, nothing else of the file."""
import json
import os
import unittest
from datetime import datetime, timezone

from hitw import clock
from hitw.dashboard.readers import usage

from . import support

NOW = clock.parse(support.PINNED)
FETCHED = int(datetime(2026, 3, 12, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)


def stored(**more):
    value = {"fetchedAtMs": FETCHED, "utilization": {"five_hour": {"utilization": 40, "resets_at": "2026-03-12T16:00:00Z"},
                                                     "seven_day": {"utilization": 70.25,
                                                                   "resets_at": "2026-03-10T00:00:00Z"}}}
    value.update(more)
    return value


class Derive(unittest.TestCase):
    def test_the_age_comes_from_the_time_the_key_carries(self):
        got = usage.derive(stored(), NOW)
        self.assertEqual((got["as_of"], got["age_min"]), ("2026-03-12T15:00:00+00:00", 30))
        self.assertEqual(got["five_hour"], {"pct": 40.0, "resets": "2026-03-12T16:00:00+00:00"})

    def test_a_key_without_its_own_time_has_no_age(self):
        value = stored()
        del value["fetchedAtMs"]
        got = usage.derive(value, NOW)
        self.assertEqual((got["as_of"], got["age_min"]), (None, None))

    def test_a_window_past_its_reset_reads_zero(self):
        self.assertEqual(usage.derive(stored(), NOW)["seven_day"]["pct"], 0.0)

    def test_values_of_other_types_leave_the_cell_out(self):
        for value in (None, [], "x", {"utilization": []}, {"utilization": {"five_hour": {"utilization": "9"}}},
                      {"utilization": {"five_hour": {"utilization": float("nan")}}}):
            self.assertIsNone(usage.derive(value, NOW), value)
        got = usage.derive(stored(fetchedAtMs=True), NOW)
        self.assertIsNone(got["as_of"])


class OneKey(support.ProjectCase):
    def test_nothing_but_the_key_leaves_the_read(self):
        path = self.tmp / ".claude.json"
        path.write_text(json.dumps({"oauthAccount": {"emailAddress": "ACCOUNTWORD@example.invalid"},
                                    "userID": "ACCOUNTWORD", usage.KEY: stored()}))
        fd = os.open(str(path), os.O_RDONLY)
        try:
            got = usage.read(fd)
        finally:
            os.close(fd)
        self.assertIsNotNone(got)
        self.assertNotIn("ACCOUNTWORD", json.dumps(got))

    def read_file(self, whole: dict):
        path = self.tmp / ".claude.json"
        path.write_text(json.dumps(whole))
        fd = os.open(str(path), os.O_RDONLY)
        try:
            return usage.read(fd)
        finally:
            os.close(fd)

    def test_usage_naming_the_files_own_account_is_shown(self):
        got = self.read_file({usage.ACCOUNT: {usage.ACCOUNT_ID: "acct-1", "emailAddress": "ACCOUNTWORD@example.invalid"},
                              usage.KEY: stored(accountUuid="acct-1")})
        self.assertIsNotNone(got)
        self.assertNotIn("acct-1", json.dumps(got))
        self.assertNotIn("ACCOUNTWORD", json.dumps(got))

    def test_usage_naming_another_account_is_not_shown(self):
        self.assertIsNone(self.read_file({usage.ACCOUNT: {usage.ACCOUNT_ID: "acct-2"},
                                          usage.KEY: stored(accountUuid="acct-1")}))

    def test_usage_naming_an_account_in_a_file_without_one_is_not_shown(self):
        for whole in ({usage.KEY: stored(accountUuid="acct-1")},
                      {usage.ACCOUNT: {"emailAddress": "x"}, usage.KEY: stored(accountUuid="acct-1")},
                      {usage.ACCOUNT: "acct-1", usage.KEY: stored(accountUuid="acct-1")},
                      {usage.ACCOUNT: {usage.ACCOUNT_ID: "acct-1"}, usage.KEY: stored(accountUuid=7)}):
            self.assertIsNone(self.read_file(whole), whole)

    def test_usage_naming_no_account_is_shown_as_it_is(self):
        self.assertIsNotNone(self.read_file({usage.ACCOUNT: {usage.ACCOUNT_ID: "acct-2"}, usage.KEY: stored()}))
        self.assertIsNotNone(self.read_file({usage.KEY: stored()}))

    def test_a_file_that_is_not_json_reads_as_none(self):
        path = self.tmp / ".claude.json"
        for data in (b"", b"\xff\xfe", b"[" * 10000, b"[1]"):
            path.write_bytes(data)
            fd = os.open(str(path), os.O_RDONLY)
            try:
                self.assertIsNone(usage.read(fd))
            finally:
                os.close(fd)


if __name__ == "__main__":
    unittest.main()
