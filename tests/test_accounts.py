"""The other accounts of this machine, counted from made-up output of the directory's list and a made-up passwd."""
import os
import plistlib
import unittest
from unittest import mock

from hitw import accounts

from . import support


class Mac(support.ProjectCase):
    def dscl(self, text, code=0):
        program = self.tmp / "dscl"
        program.write_text("#!/bin/sh\ncat <<'END'\n%sEND\nexit %d\n" % (text, code))
        os.chmod(program, 0o700)
        patch = mock.patch.object(accounts, "DSCL", str(program))
        patch.start()
        self.addCleanup(patch.stop)

    def guest(self, on):
        prefs = self.tmp / "loginwindow.plist"
        prefs.write_bytes(plistlib.dumps({accounts.GUEST_KEY: on}, fmt=plistlib.FMT_BINARY))
        patch = mock.patch.object(accounts, "LOGINWINDOW", str(prefs))
        patch.start()
        self.addCleanup(patch.stop)

    LIST = "_daemon 1\nnobody -2\nroot 0\nperson 501\nwork 502\n_sys 200\nlater 503\n"

    def test_people_are_ids_of_501_and_more_other_than_ones_own(self):
        self.dscl(self.LIST)
        self.guest(False)
        self.assertEqual(accounts.count_mac(uid=501), accounts.Count(2, False))
        self.assertEqual(accounts.count_mac(uid=777), accounts.Count(3, False))

    def test_the_guest_account_on_is_counted(self):
        self.dscl("person 501\n")
        self.guest(True)
        self.assertEqual(accounts.count_mac(uid=501), accounts.Count(1, True))

    def test_an_unreadable_list_or_a_failed_program_means_could_not_count(self):
        self.guest(False)
        for text, code in (("", 0), ("person 501\n", 1), ("person five\n", 0)):
            self.dscl(text, code)
            self.assertEqual(accounts.count_mac(uid=501).others, None, (text, code))
        with mock.patch.object(accounts, "DSCL", str(self.tmp / "missing")):
            self.assertIsNone(accounts.count_mac(uid=501).others)

    def test_the_program_is_run_by_its_full_path_with_no_shell(self):
        self.assertEqual(accounts.DSCL, "/usr/bin/dscl")
        with mock.patch.object(accounts.subprocess, "run", side_effect=OSError) as run:
            accounts.count_mac(uid=501)
        self.assertEqual(run.call_args[0][0], ["/usr/bin/dscl", ".", "-list", "/Users", "UniqueID"])
        self.assertNotIn("shell", run.call_args[1])


class Linux(support.ProjectCase):
    def test_people_are_ids_of_1000_and_more_with_a_login_shell(self):
        passwd = self.tmp / "passwd"
        passwd.write_text("root:x:0:0::/root:/bin/bash\nnobody:x:65534:65534::/:/usr/sbin/nologin\n"
                          "me:x:1000:1000::/srv/me:/bin/bash\nother:x:1001:1001::/srv/o:/bin/zsh\n"
                          "svc:x:1002:1002::/:/bin/false\nbroken line\nnoshell:x:1003:1003::/:\n")
        with mock.patch.object(accounts, "USERS_FILE", str(passwd)):
            self.assertEqual(accounts.count_linux(uid=1000), accounts.Count(1))
            self.assertEqual(accounts.count_linux(uid=0), accounts.Count(2))
        with mock.patch.object(accounts, "USERS_FILE", str(self.tmp / "missing")):
            self.assertIsNone(accounts.count_linux(uid=1000).others)


class Sentence(unittest.TestCase):
    def test_it_says_the_limits_of_the_count(self):
        said = accounts.sentence(accounts.Count(1, True))
        self.assertIn("directory service are not seen", said)
        self.assertIn("system accounts", said)
        self.assertIn("Guest", said)
        self.assertIn("treats this machine as shared", accounts.sentence(accounts.Count(None)))


if __name__ == "__main__":
    unittest.main()
