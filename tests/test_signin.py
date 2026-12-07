"""The remembered sign-in's file: hashes only, marked, bound to the port, ended by the real clock."""
import json
import os
import stat
import time
from unittest import mock

from hitw import clock, config, paths
from hitw.dashboard import signin

from . import support


class File(support.ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = self.project()
        self.key = config.load_local(self.root).key
        self.ends = int(time.time()) + signin.SECONDS - 10

    def browsers(self, count):
        return [signin.Browser(signin.digest("cookie%d" % n), signin.digest("token%d" % n), self.ends)
                for n in range(count)]

    def test_what_is_written_reads_back_for_the_same_port_and_key_only(self):
        signin.write(self.root, self.key, 24817, self.browsers(2))
        self.assertEqual(signin.read(self.root, self.key, 24817), self.browsers(2))
        self.assertEqual(signin.read(self.root, self.key, 24818), [])
        self.assertEqual(signin.read(self.root, b"\0" * 32, 24817), [])
        self.assertEqual(signin.read(self.root, None, 24817), [])

    def test_the_file_is_the_users_alone_and_holds_no_secret(self):
        signin.write(self.root, self.key, 24817, self.browsers(1))
        stored = self.root / paths.LEDGER / paths.SIGNIN
        self.assertEqual(stat.S_IMODE(os.lstat(stored).st_mode), 0o600)
        text = stored.read_text()
        self.assertNotIn("cookie0", text)
        self.assertNotIn("token0", text)
        self.assertFalse((self.root / paths.LEDGER / paths.SIGNIN_NEW).exists())

    def test_at_most_four_are_kept_the_newest(self):
        signin.write(self.root, self.key, 24817, self.browsers(6))
        self.assertEqual(signin.read(self.root, self.key, 24817), self.browsers(6)[-signin.MOST:])

    def test_a_changed_entry_an_entry_past_its_time_or_beyond_30_days_reads_as_nobody(self):
        signin.write(self.root, self.key, 24817, self.browsers(1))
        stored = self.root / paths.LEDGER / paths.SIGNIN
        good = json.loads(stored.read_text())
        changed = json.loads(json.dumps(good))
        changed["browsers"][0]["token"] = signin.digest("other")
        stored.write_text(json.dumps(changed))
        self.assertEqual(signin.read(self.root, self.key, 24817), [])
        for ends in (int(time.time()) - 1, int(time.time()) + signin.SECONDS + 3600):
            signin.write(self.root, self.key, 24817, [signin.Browser("a" * 64, "b" * 64, ends)])
            self.assertEqual(signin.read(self.root, self.key, 24817), [], ends)

    def test_the_end_is_by_the_real_clock_not_the_pinnable_one(self):
        signin.write(self.root, self.key, 24817, self.browsers(1))
        with mock.patch.dict(os.environ, {clock.PIN: "2099-01-01T00:00:00+00:00"}):
            self.assertEqual(len(signin.read(self.root, self.key, 24817)), 1)
        with mock.patch.object(signin.time, "time", return_value=self.ends + 1):
            self.assertEqual(signin.read(self.root, self.key, 24817), [])

    def test_a_link_at_the_name_is_never_followed_and_delete_takes_plain_files_only(self):
        target = self.tmp / "elsewhere"
        target.write_text("unchanged")
        os.symlink(str(target), str(self.root / paths.LEDGER / paths.SIGNIN))
        self.assertEqual(signin.read(self.root, self.key, 24817), [])
        signin.write(self.root, self.key, 24817, self.browsers(1))
        self.assertEqual(target.read_text(), "unchanged")
        self.assertEqual(signin.delete(self.root, dry_run=True), [paths.SIGNIN])
        self.assertEqual(signin.delete(self.root), [paths.SIGNIN])
        self.assertFalse((self.root / paths.LEDGER / paths.SIGNIN).exists())

    def test_hashes_compare_whole(self):
        self.assertTrue(signin.same("abc", signin.digest("abc")))
        for given in ("abd", "", None, "abc "):
            self.assertFalse(signin.same(given, signin.digest("abc")), repr(given))
