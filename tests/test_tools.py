"""The repository's hygiene tools: the two scans, the branding check and the rename, each tried in a temporary repository."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Set

from hitw import brand

from . import support

TOOLS = support.ROOT / "tools"
# Set in the drill's child suites; it carries no brand, so that it reads the same before and after a rename.
DRILL = "KIT_RENAME_DRILL"
FAILED_TEST = re.compile(r"^(?:FAIL|ERROR): .*?\b(tests\.test_\w+)")
NO_GIT = "skipped: git is not installed"


def planted_secrets() -> Dict[str, str]:
    """One made-up secret of each kind the scan knows, built in pieces so that this file holds none whole."""
    return {
        "private key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        "cloud access key": "AKIA" + "Q7X2LM4N" * 2,
        "cloud API key": "AIza" + ("Sy" + "x7" * 17)[:35],
        "GitHub token": "ghp_" + "a1B2c3D4e5F6" * 3,
        "GitLab token": "glpat-" + "x1Y2z3W4v5U6t7S8r9Q0",
        "Slack token": "xoxb-" + "1234567890-" + "abcdefghijkl",
        "model provider API key": "sk-" + "ant-api03-" + "Zx9" * 10,
        "payment API key": "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc",
        "web token": "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0" + ".dozjgNryP4J3jVmNHl0w5N",
    }


SETTING = "hunter2-" + "Zq81xv"
SETTING_KIND = "password or token in a settings line"
PRIVATE_WORD = "quill" + "feather"
STRANGER_MAIL = "someone" + "@" + "mailhost.net"


def slug(kind: str) -> str:
    return kind.replace(" ", "-")


class Repo(support.ProjectCase):
    """A temporary git repository with its own home folder, so no setting of the person's reaches it."""

    def setUp(self):
        super().setUp()
        if shutil.which("git") is None:
            self.skipTest(NO_GIT)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q")

    def env(self, **extra: str) -> Dict[str, str]:
        return support.clean_env(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1", **extra)

    def git(self, *args: str, cwd: Path = None, **extra: str) -> str:
        command = ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=",
                   "-c", "user.name=Test Person", "-c", "user.email=test@example.com"] + list(args)
        done = subprocess.run(command, cwd=str(cwd or self.repo), env=self.env(**extra), capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write(self, path: str, text: str) -> Path:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def run_tool(self, name: str, *args: str, cwd: Path = None, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(TOOLS / name)] + list(args), cwd=str(cwd or self.repo),
                              env=self.env(**extra), capture_output=True, text=True, timeout=120)


# ---------------------------------------------------------------- the secrets scan

class SecretsScan(Repo):
    def plant_every_kind(self) -> None:
        for kind, secret in planted_secrets().items():
            self.write("planted/%s.txt" % slug(kind), "value %s here\n" % secret)
        self.write("config.ini", "[db]\npassword = %s\n" % SETTING)
        self.write("notes.md", "export API_TOKEN=%s\n" % SETTING)
        self.write(".env", "MODE=1\n")

    def assert_every_kind_found(self, out: str, prefix: str = "") -> None:
        for kind in planted_secrets():
            self.assertRegex(out, re.compile(r"^%splanted/%s\.txt:1: %s$" % (prefix, slug(kind), re.escape(kind)),
                                             re.M))
        self.assertRegex(out, re.compile(r"^%sconfig\.ini:2: password or token in a settings line$" % prefix, re.M))
        self.assertRegex(out, re.compile(r"^%snotes\.md:1: password or token in a settings line$" % prefix, re.M))
        self.assertRegex(out, re.compile(r"^%s\.env: environment file$" % prefix, re.M))

    def assert_no_secret_shown(self, done: subprocess.CompletedProcess) -> None:
        for secret in list(planted_secrets().values()) + [SETTING]:
            self.assertNotIn(secret, done.stdout + done.stderr)

    def test_every_kind_is_found_in_the_files_git_would_commit_and_none_is_shown(self):
        self.plant_every_kind()
        done = self.run_tool("scan_secrets.py")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assert_every_kind_found(done.stdout)
        self.assert_no_secret_shown(done)

    def test_an_ignored_file_is_not_read_and_a_clean_tree_passes_saying_what_it_read(self):
        self.write(".gitignore", "private/\n")
        self.write("private/key.txt", planted_secrets()["GitHub token"] + "\n")
        self.write("readme.txt", "nothing here\n")
        done = self.run_tool("scan_secrets.py")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("read 2 files git would commit: nothing found", done.stdout)

    def test_the_staged_mode_reads_the_index_not_the_working_tree(self):
        self.plant_every_kind()
        self.git("add", "planted", "config.ini", "notes.md", ".env")
        for kind in planted_secrets():
            self.write("planted/%s.txt" % slug(kind), "cleaned\n")
        self.write("unstaged.txt", planted_secrets()["GitLab token"] + "\n")
        done = self.run_tool("scan_secrets.py", "--staged")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assert_every_kind_found(done.stdout)
        self.assertNotIn("unstaged.txt", done.stdout)
        self.assert_no_secret_shown(done)

    def test_a_secret_committed_and_then_removed_is_found_in_the_history(self):
        self.plant_every_kind()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "add notes")
        self.git("rm", "-q", "-r", "planted", "config.ini", "notes.md", ".env")
        self.git("commit", "-q", "-m", "remove notes")
        self.assertEqual(self.run_tool("scan_secrets.py").returncode, 0)
        done = self.run_tool("scan_secrets.py", "--history")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assert_every_kind_found(done.stdout, prefix=r"[0-9a-f]{4,}:")
        self.assert_no_secret_shown(done)

    def test_a_secret_in_a_commit_message_or_a_message_to_be_made_is_found(self):
        self.write("a.txt", "a\n")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "token " + planted_secrets()["Slack token"])
        done = self.run_tool("scan_secrets.py", "--history")
        self.assertRegex(done.stdout, r"(?m)^commit [0-9a-f]+ message:1: Slack token$")
        done = self.run_tool("scan_secrets.py", "--message", "key " + planted_secrets()["cloud access key"])
        self.assertEqual(done.returncode, 1)
        self.assertIn("message:1: cloud access key", done.stdout)
        self.assert_no_secret_shown(done)

    def test_placeholders_in_settings_and_values_computed_in_code_are_not_secrets(self):
        self.write("config.ini", "password = <your password>\ntoken = ${TOKEN}\napi_key = changeme\n")
        self.write("example.json", '{"token": {"type": "string"}, "password": null}\n')
        self.write(".env.example", "API_TOKEN=\n")
        self.write("code.py", "_TOKEN = re.compile(r'[a-z0-9-]{1,60}')\nAPI_TOKEN = os.environ.get('X')\n")
        done = self.run_tool("scan_secrets.py")
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_a_quoted_plain_name_is_not_a_secret(self):
        self.write("static/app.js", 'var TOK' + 'EN_KEY = "dashboard-token";\n')
        self.write("check.js", 'var TOK' + 'EN = "page-test-token";\n')
        self.write("settings.yaml", 'api_key: "api_key_name"\n')
        done = self.run_tool("scan_secrets.py")
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_a_value_with_a_digit_a_capital_or_no_joiner_is_still_a_secret(self):
        self.write("config.ini", 'password = "hunter2-' + 'rocks"\n')
        self.write("code.py", 'TOK' + 'EN = "Ab3dEf9h' + 'IjKl"\n')
        self.write("settings.yaml", "secret: correcthorse" + "battery\n")
        done = self.run_tool("scan_secrets.py")
        self.assertEqual(done.returncode, 1)
        found = sorted(line for line in done.stdout.splitlines() if not line.startswith("scan_secrets"))
        self.assertEqual(found, ["code.py:1: " + SETTING_KIND, "config.ini:1: " + SETTING_KIND,
                                 "settings.yaml:1: " + SETTING_KIND])

    def test_it_says_skipped_without_git_outside_a_repository_and_in_a_shallow_clone(self):
        done = self.run_tool("scan_secrets.py", PATH=str(self.tmp / "nothing"))
        self.assertEqual(done.returncode, 0)
        self.assertIn(NO_GIT, done.stdout)
        outside = self.tmp / "outside"
        outside.mkdir()
        done = self.run_tool("scan_secrets.py", cwd=outside)
        self.assertIn("skipped: this folder is not inside a git repository", done.stdout)
        self.write("a.txt", "a\n")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "one")
        self.write("a.txt", "b\n")
        self.git("commit", "-q", "-am", "two")
        self.git("clone", "-q", "--depth", "1", "file://" + str(self.repo), str(self.tmp / "shallow"), cwd=self.tmp)
        done = self.run_tool("scan_secrets.py", "--history", cwd=self.tmp / "shallow")
        self.assertIn("skipped: this is a shallow clone", done.stdout)

    def test_git_settings_inherited_from_a_hook_do_not_redirect_the_scan(self):
        self.write("a.txt", planted_secrets()["GitHub token"] + "\n")
        other = self.tmp / "other"
        other.mkdir()
        self.git("init", "-q", cwd=other)
        done = self.run_tool("scan_secrets.py", GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other),
                             GIT_INDEX_FILE=str(other / ".git" / "index"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("a.txt:1: GitHub token", done.stdout)


# ---------------------------------------------------------------- the personal-details scan

class PersonalScan(Repo):
    def private_list(self, text: str) -> None:
        self.write(".gitignore", ".scan-words.local\n")
        self.write(".scan-words.local", text)

    def test_a_word_of_the_private_list_is_found_and_never_shown(self):
        self.private_list("# made-up words\n%s\n" % PRIVATE_WORD)
        self.write("notes.txt", "line one\nmet %s today\n" % PRIVATE_WORD.capitalize())
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("notes.txt:2: .scan-words.local:2", done.stdout)
        self.assertNotIn(PRIVATE_WORD, done.stdout.lower())
        self.assertIn("with tools/scan_words.txt and .scan-words.local", done.stdout)

    def test_an_allow_line_lets_its_matches_through(self):
        self.private_list("%s\nallow:%s lane\n" % (PRIVATE_WORD, PRIVATE_WORD))
        self.write("map.txt", "turn at %s lane\n" % PRIVATE_WORD)
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.write("map.txt", "turn at %s lane, then %s\n" % (PRIVATE_WORD, PRIVATE_WORD))
        self.assertEqual(self.run_tool("scan_personal.py").returncode, 1)

    def test_the_general_list_finds_home_paths_and_addresses_but_allows_examples(self):
        self.write("a.txt", "mail %s\n" % STRANGER_MAIL)
        self.write("b.txt", "see /Use" + "rs/quill/notes\n")
        self.write("c.txt", "see /ho" + "me/quill/notes\n")
        self.write("ok.txt", "mail x@example.com or a@b.test\nsee /Users/<name>/notes and /home/$USER/x\n"
                             "Co-Authored-By: Claude <noreply@anthropic.com>\n")
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 1)
        found = {line.split(":")[0] for line in done.stdout.splitlines() if not line.startswith("scan_personal")}
        self.assertEqual(found, {"a.txt", "b.txt", "c.txt"})
        self.assertNotIn(STRANGER_MAIL, done.stdout)

    def test_the_general_list_finds_time_zones_machine_names_phone_numbers_and_postal_codes(self):
        samples = ["meet at 9 E" + "ST", "zone Europe/" + "Lisbon", "host quill-mini.lo" + "cal",
                   "on Quills-" + "MacBook-Pro", "call 312-" + "555-0199", "at 12 Quill " + "Street",
                   "Springfield, IL 62" + "704-1234", "London SW1A " + "1AA", "Leeds LS1 " + "4AP"]
        for number, sample in enumerate(samples):
            self.write("s%d.txt" % number, sample + "\n")
        done = self.run_tool("scan_personal.py")
        found = {line.split(":")[0] for line in done.stdout.splitlines() if not line.startswith("scan_personal")}
        self.assertEqual(found, {"s%d.txt" % n for n in range(len(samples))})

    def test_an_absent_private_list_is_said_out_loud(self):
        self.write("a.txt", "plain\n")
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 0)
        self.assertIn(".scan-words.local is absent", done.stdout)
        self.assertIn("read 1 files git would commit with tools/scan_words.txt: nothing found", done.stdout)

    def test_a_tracked_private_list_is_itself_a_finding(self):
        self.write(".scan-words.local", "%s\n" % PRIVATE_WORD)
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 1)
        self.assertIn(".scan-words.local: the private word list is in the files git would commit", done.stdout)

    def test_a_tracked_copy_of_the_private_list_under_another_ending_is_a_finding_too(self):
        self.write(".scan-words.local.bak", "x\\d{3}y\n")
        done = self.run_tool("scan_personal.py")
        self.assertEqual(done.returncode, 1)
        self.assertIn(".scan-words.local.bak: the private word list is in the files git would commit", done.stdout)

    def test_staged_and_message_modes(self):
        self.private_list("%s\n" % PRIVATE_WORD)
        self.write("a.txt", "%s\n" % PRIVATE_WORD)
        self.git("add", "a.txt")
        self.write("a.txt", "clean\n")
        done = self.run_tool("scan_personal.py", "--staged")
        self.assertIn("a.txt:1: .scan-words.local:1", done.stdout)
        done = self.run_tool("scan_personal.py", "--message", "fix: thanks %s" % PRIVATE_WORD)
        self.assertIn("message:1: .scan-words.local:1", done.stdout)
        self.assertEqual(done.returncode, 1)

    def test_the_history_mode_reads_removed_files_and_messages(self):
        self.private_list("%s\n" % PRIVATE_WORD)
        self.write("a.txt", "%s\n" % PRIVATE_WORD)
        self.git("add", "a.txt", ".gitignore")
        self.git("commit", "-q", "-m", "first")
        self.git("rm", "-q", "a.txt")
        self.git("commit", "-q", "-m", "about %s" % PRIVATE_WORD)
        self.assertEqual(self.run_tool("scan_personal.py").returncode, 0)
        done = self.run_tool("scan_personal.py", "--history")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"(?m)^[0-9a-f]+:a\.txt:1: \.scan-words\.local:1$")
        self.assertRegex(done.stdout, r"(?m)^commit [0-9a-f]+ message:1: \.scan-words\.local:1$")

    def commit_as(self, name: str, mail: str, text: str) -> None:
        self.write("a.txt", text)
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "change", GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=mail)

    def test_an_author_address_is_not_a_finding_under_the_general_list(self):
        self.commit_as("Some One", STRANGER_MAIL, "one\n")
        done = self.run_tool("scan_personal.py", "--history")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertNotRegex(done.stdout, r"(?m)^commit [0-9a-f]+ (author|committer):")

    def test_a_private_word_in_an_authors_name_is_a_finding(self):
        self.private_list("%s\n" % PRIVATE_WORD)
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore the list")
        self.commit_as("Ada " + PRIVATE_WORD.capitalize(), "ada@example.com", "one\n")
        done = self.run_tool("scan_personal.py", "--history")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertRegex(done.stdout, r"(?m)^commit [0-9a-f]+ author:1: \.scan-words\.local:1$")
        self.assertNotRegex(done.stdout, r"(?m)^commit [0-9a-f]+ committer:")

    def test_each_identity_is_listed_once_and_does_not_change_the_exit(self):
        self.commit_as("Some One", STRANGER_MAIL, "one\n")
        self.commit_as("Some One", STRANGER_MAIL, "two\n")
        self.commit_as("Other Person", "other@example.com", "three\n")
        done = self.run_tool("scan_personal.py", "--history")
        self.assertEqual(done.returncode, 0, done.stdout)
        lines = done.stdout.splitlines()
        heading = [n for n, line in enumerate(lines) if "for a person to read before a first push" in line]
        self.assertEqual(len(heading), 1)
        listed = [line.strip() for line in lines[heading[0] + 1:] if line.startswith("  ")]
        self.assertEqual(sorted(listed), sorted(["Some One <%s>" % STRANGER_MAIL, "Test Person <test@example.com>",
                                                 "Other Person <other@example.com>"]))

    def test_the_kit_itself_passes_both_scans(self):
        for name in ("scan_secrets.py", "scan_personal.py"):
            with self.subTest(tool=name):
                done = self.run_tool(name, cwd=support.ROOT)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertRegex(done.stdout, r"read [1-9]\d* files")


# ---------------------------------------------------------------- the branding check and the rename

SAMPLE_BRAND = 'NAME = "lantern-kit"\nHANDLE = "lkit"\nENV_PREFIX = HANDLE.upper() + "_"\n'
# The drill's new name and handle, built in pieces so that the renamed copy's own check finds none in this file.
DRILL_NAME, DRILL_HANDLE = "sample" + "-kit", "s" + "kit"


class Branding(Repo):
    def sample_kit(self) -> None:
        self.write("lib/lkit/brand.py", SAMPLE_BRAND)
        self.write("lib/lkit/__init__.py", "")
        self.write("lib/lkit/mod.py", "from . import brand\nSAID = brand.HANDLE + ' pick'\n")
        self.write("lib/lkit_main.py", "from lkit import mod\n")
        self.write("bin/lkit", "#!/bin/sh\necho 'lkit: one line'\n")
        self.write("README.md", "# lantern-kit\n\nRun `lkit pick`. Lkit and LKIT are the same word.\n")
        self.write("tests/test_mod.py", "import lkit\nfrom lkit import mod\nfolder = 'lkit'\n")
        self.write("docs/notes.md", "Run `lkit pick`.\n")
        self.write("tools/thing.py", "print('nothing named')\n")

    def test_the_real_tree_passes(self):
        done = self.run_tool("check_branding.py", cwd=support.ROOT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r"read [1-9]\d* files: nothing found")

    def test_a_kit_naming_itself_only_where_allowed_passes(self):
        self.sample_kit()
        done = self.run_tool("check_branding.py")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_planted_mention_fails_naming_file_and_line(self):
        self.sample_kit()
        self.write("lib/lkit/mod.py", "SAID = 'run lkit pick'\n")
        self.write("tests/test_mod.py", "import lkit\nNAME = 'Lantern-Kit'\n")
        self.write("tools/thing.py", "print('LKIT_HOME')\n")
        done = self.run_tool("check_branding.py")
        self.assertEqual(done.returncode, 1)
        found = [line for line in done.stdout.splitlines() if not line.startswith("check_branding")]
        self.assertEqual(sorted(found), ["lib/lkit/mod.py:1: the handle", "tests/test_mod.py:2: the name",
                                         "tools/thing.py:1: the handle"])

    def test_a_path_named_after_the_handle_outside_its_places_fails(self):
        self.sample_kit()
        self.write("docs/lkit-notes.md", "notes\n")
        done = self.run_tool("check_branding.py")
        self.assertEqual(done.returncode, 1)
        self.assertIn("docs/lkit-notes.md: the handle or the name is in its path", done.stdout)

    def test_no_file_to_check_is_a_failure_not_a_pass(self):
        self.write("lib/lkit/brand.py", SAMPLE_BRAND)
        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "exclude").write_text("*\n")
        done = self.run_tool("check_branding.py")
        self.assertEqual(done.returncode, 1)
        self.assertIn("found no file to check", done.stdout)


def tree_digest(root: Path, inside_git: bool = False) -> Dict[str, str]:
    """Each file's path and the hash of its bytes, under `root` or only under its .git/."""
    found = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and (relative.parts[0] == ".git") == inside_git:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


class Rename(Branding):
    def test_a_bad_name_or_handle_is_refused_and_nothing_changes(self):
        self.sample_kit()
        before = tree_digest(self.repo)
        for args in (["--name", "Bad_Name", "--handle", "newt"], ["--name", "new-kit", "--handle", "with-hyphen"],
                     ["--name", "new-kit", "--handle", "9lives"], ["--name", "-new", "--handle", "newt"],
                     ["--name", "lantern-kit", "--handle", "lkit", "--write"]):
            with self.subTest(args=args):
                done = self.run_tool("rename.py", *args)
                self.assertEqual(done.returncode, 2, done.stdout)
        self.assertEqual(tree_digest(self.repo), before)

    def test_a_dry_run_lists_every_change_and_makes_none(self):
        self.sample_kit()
        before = tree_digest(self.repo)
        done = self.run_tool("rename.py", "--name", "new-kit", "--handle", "newt")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("would rewrite README.md (4)", done.stdout)
        self.assertIn("would move bin/lkit -> bin/newt", done.stdout)
        self.assertIn("would move lib/lkit -> lib/newt", done.stdout)
        self.assertIn("would move lib/lkit_main.py -> lib/newt_main.py", done.stdout)
        self.assertNotIn("lib/lkit/mod.py (", done.stdout)
        self.assertEqual(tree_digest(self.repo), before)

    def test_write_moves_the_paths_rewrites_allowed_files_keeps_case_and_leaves_git_alone(self):
        self.sample_kit()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "sample")
        git_before = tree_digest(self.repo, inside_git=True)
        done = self.run_tool("rename.py", "--name", "new-kit", "--handle", "newt", "--write")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(tree_digest(self.repo, inside_git=True), git_before)
        for gone in ("bin/lkit", "lib/lkit", "lib/lkit_main.py"):
            self.assertFalse((self.repo / gone).exists(), gone)
        self.assertEqual((self.repo / "lib/newt/brand.py").read_text(),
                         'NAME = "new-kit"\nHANDLE = "newt"\nENV_PREFIX = HANDLE.upper() + "_"\n')
        self.assertEqual((self.repo / "README.md").read_text(),
                         "# new-kit\n\nRun `newt pick`. Newt and NEWT are the same word.\n")
        self.assertEqual((self.repo / "lib/newt_main.py").read_text(), "from newt import mod\n")
        self.assertEqual((self.repo / "tests/test_mod.py").read_text(),
                         "import newt\nfrom newt import mod\nfolder = 'newt'\n")
        self.assertEqual((self.repo / "lib/newt/mod.py").read_text(),
                         "from . import brand\nSAID = brand.HANDLE + ' pick'\n")

    def test_write_refuses_when_a_target_exists_and_changes_nothing(self):
        self.sample_kit()
        self.write("bin/newt", "already here\n")
        before = tree_digest(self.repo)
        done = self.run_tool("rename.py", "--name", "new-kit", "--handle", "newt", "--write")
        self.assertEqual(done.returncode, 2)
        self.assertIn("already exists", done.stderr)
        self.assertEqual(tree_digest(self.repo), before)


# ---------------------------------------------------------------- the rename drill

def failed_test_files(output: str) -> Set[str]:
    return {match.group(1) for match in map(FAILED_TEST.match, output.splitlines()) if match}


class RenameDrill(Repo):
    """Rename a copy of the kit and run the copy's whole suite."""

    def suite(self, root: Path) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env[DRILL] = "1"
        return subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                              cwd=str(root), env=env, capture_output=True, text=True, timeout=900)

    def test_a_renamed_copy_passes_its_own_suite_and_keeps_no_old_word(self):
        if os.environ.get(DRILL):
            self.skipTest("skipped: this suite is itself running inside a rename drill")
        listed = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=support.ROOT)
        files = [name for name in listed.split("\0") if name]
        self.assertTrue(files, "found no file of the kit to copy")
        copy = self.tmp / "kit"
        for name in files:
            source = support.ROOT / name
            if source.is_file() and not source.is_symlink():
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(source), str(copy / name))
        self.git("init", "-q", cwd=copy)
        self.git("add", "-A", cwd=copy)

        done = self.run_tool("rename.py", "--name", DRILL_NAME, "--handle", DRILL_HANDLE, "--write", cwd=copy)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for path in ("bin/%s", "lib/%s/brand.py", "lib/%s_main.py"):
            path = path % DRILL_HANDLE
            self.assertTrue((copy / path).is_file(), path)
        self.git("add", "-A", cwd=copy)

        original = self.run_tool("check_branding.py", cwd=support.ROOT)
        flagged = {line.split(":")[0] for line in original.stdout.splitlines() if not line.startswith("check_")}
        renamed = self.run_tool("check_branding.py", cwd=copy)
        self.assertEqual(renamed.returncode, original.returncode, renamed.stdout)

        old = re.compile(r"(?<![A-Za-z0-9\-])%s(?![A-Za-z0-9\-])|(?<![A-Za-z0-9])%s(?![A-Za-z0-9])"
                         % (re.escape(brand.NAME), re.escape(brand.HANDLE)), re.IGNORECASE)
        left = []
        for path in sorted(copy.rglob("*")):
            relative = path.relative_to(copy).as_posix()
            if ".git" in path.relative_to(copy).parts or not path.is_file() or relative in flagged:
                continue
            if old.search(relative) or old.search(path.read_bytes().decode("utf-8", "replace")):
                left.append(relative)
        self.assertEqual(left, [], "the old name or handle is left in the renamed copy")

        in_copy = self.suite(copy)
        self.assertRegex(in_copy.stderr, r"Ran [1-9]\d* tests", in_copy.stderr[-2000:])
        failed_copy = failed_test_files(in_copy.stderr)
        if failed_copy:
            failed_here = failed_test_files(self.suite(support.ROOT).stderr)
            sys.stderr.write("\nrename drill: test files failing in the renamed copy: %s; in the kit as it is: %s\n"
                             % (", ".join(sorted(failed_copy)), ", ".join(sorted(failed_here)) or "none"))
            self.assertEqual(failed_copy - failed_here, set(), in_copy.stderr[-4000:])


def icon_tool():
    """tools/make_icon.py as a module, without running its writes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_icon_for_tests", str(TOOLS / "make_icon.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


class Icons(unittest.TestCase):
    """The kit's icon: one drawing, written at each size by tools/make_icon.py, the same bytes on every run."""

    @classmethod
    def setUpClass(cls):
        cls.tool = icon_tool()

    def test_each_icon_file_the_kit_ships_is_the_tools_drawing_byte_for_byte(self):
        made = self.tool.outputs()
        self.assertEqual(sorted(path.name for path, _ in made), ["icon-180.png", "icon-32.png", "icon.png", "icon.svg"])
        for path, data in made:
            self.assertEqual(path.read_bytes(), data, path.name)

    def test_the_dashboards_icons_are_pngs_of_32_and_180_pixels_beside_the_svg(self):
        static = self.tool.static_folder()
        for name, size in (("icon-32.png", 32), ("icon-180.png", 180)):
            data = (static / name).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", name)
            self.assertEqual(data[12:16], b"IHDR", name)
            self.assertEqual((int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")), (size, size))
        self.assertTrue((static / "icon.svg").read_text(encoding="utf-8").startswith("<svg "))

    def test_two_runs_draw_the_same_bytes(self):
        self.assertEqual(self.tool.png(32), icon_tool().png(32))
        self.assertEqual(self.tool.svg(), icon_tool().svg())


if __name__ == "__main__":
    unittest.main()
