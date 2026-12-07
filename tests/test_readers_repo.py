"""The repository cells: git with no discovery and every route by which a repository's own files could make it run a
program, fetch or write closed; each route is first shown to run a program under a plain `git status`, then shown to
run nothing under the readers. Every repository here is a scratch one."""
import os
import stat
import subprocess
import time
import unittest
from unittest import mock

from hitw import clock, store
from hitw.dashboard.readers import repo

from . import support

GIT = store._git()


@unittest.skipIf(GIT is None or (repo.version(GIT) or (0, 0))[:2] < repo.MIN_VERSION, "needs git 2.45 or later")
class Routes(support.ProjectCase):
    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / ".config"),
                                             "GIT_CONFIG_NOSYSTEM": "1", clock.PIN: support.PINNED})
        patch.start()
        self.addCleanup(patch.stop)
        self.marker = self.tmp / "ran"
        self.program = self.tmp / "program.sh"
        self.program.write_text("#!/bin/sh\ntouch '%s'\ncat\n" % self.marker)
        os.chmod(str(self.program), 0o700)
        self.root = self.tmp / "work"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.root / "a.txt").write_text("one\n")
        self.git("add", "a.txt")
        self.commit("first")

    def git(self, *args, check=True):
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_DATE="2026-03-12T10:00:00+00:00",
                   GIT_COMMITTER_DATE="2026-03-12T10:00:00+00:00")
        done = subprocess.run([GIT, "-c", "user.name=Made Up", "-c", "user.email=made-up@example.invalid",
                               "-c", "commit.gpgsign=false", "-C", str(self.root)] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if check:
            self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def commit(self, message):
        self.git("commit", "-q", "-m", message)

    def touch_tracked(self):
        later = time.time() + 5
        os.utime(str(self.root / "a.txt"), (later, later))

    def runs_under_plain_status(self):
        self.touch_tracked()
        self.git("status", "--porcelain", check=False)
        ran = self.marker.exists()
        if ran:
            self.marker.unlink()
        return ran

    def read_runs_nothing(self):
        self.touch_tracked()
        found = repo.answer(str(self.root))
        self.assertFalse(self.marker.exists(), "a program ran")
        return found

    def global_config(self, text):
        (self.home / ".gitconfig").write_text(text)

    def local_config(self, text):
        with open(str(self.root / ".git" / "config"), "a") as handle:
            handle.write(text)

    # ---- three routes by which a repository could make git run a program

    def test_a_tracked_attributes_file_naming_a_filter_of_the_global_settings(self):
        self.global_config('[filter "x"]\n\tclean = %s\n\tsmudge = %s\n' % (self.program, self.program))
        (self.root / ".gitattributes").write_text("*.txt filter=x\n")
        self.git("add", ".gitattributes")
        self.commit("attributes")
        self.assertTrue(self.runs_under_plain_status())
        found = self.read_runs_nothing()
        self.assertEqual(found["trees"]["public"]["branch"], "main")

    def test_a_promisor_remote_with_a_command_address_and_a_missing_tree(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.txt").write_text("two\n")
        self.git("add", "sub")
        self.commit("second")
        tree = self.git("rev-parse", "HEAD:sub").stdout.decode().strip()
        self.local_config('[core]\n\trepositoryformatversion = 1\n[extensions]\n\tpartialclone = origin\n'
                          '[remote "origin"]\n\turl = "ext::sh -c touch%% %s"\n\tpromisor = true\n'
                          '[protocol "ext"]\n\tallow = always\n' % self.marker)
        os.unlink(str(self.root / ".git" / "objects" / tree[:2] / tree[2:]))
        os.unlink(str(self.root / ".git" / "index"))
        self.assertTrue(self.runs_under_plain_status())
        self.read_runs_nothing()

    def test_a_project_folder_laid_out_as_a_bare_repository_is_not_taken_as_one(self):
        bare = self.tmp / "bare-layout"
        subprocess.run([GIT, "init", "-q", "--bare", str(bare)], check=True, stdout=subprocess.DEVNULL)
        with open(str(bare / "config"), "a") as handle:
            handle.write("[core]\n\tfsmonitor = %s\n" % self.program)
        with mock.patch.object(repo.subprocess, "run", side_effect=AssertionError("git ran")):
            self.assertIsNone(repo.answer(str(bare)))
        self.assertFalse(self.marker.exists())

    # ---- four more routes, through git's attributes and configuration

    def test_the_repositorys_own_attributes_file_naming_a_filter_of_its_settings(self):
        (self.root / ".git" / "info").mkdir(exist_ok=True)
        (self.root / ".git" / "info" / "attributes").write_text("*.txt filter=y\n")
        self.local_config('[filter "y"]\n\tclean = %s\n' % self.program)
        self.assertTrue(self.runs_under_plain_status())
        self.read_runs_nothing()

    def test_an_attributes_file_named_in_the_repositorys_settings(self):
        named = self.tmp / "attrs"
        named.write_text("*.txt filter=y\n")
        self.local_config('[core]\n\tattributesFile = %s\n[filter "y"]\n\tclean = %s\n' % (named, self.program))
        self.assertTrue(self.runs_under_plain_status())
        self.read_runs_nothing()

    def test_an_included_tracked_settings_file(self):
        (self.root / "attrs").write_text("*.txt filter=z\n")
        (self.root / "shared.cfg").write_text('[core]\n\tattributesFile = %s\n[filter "z"]\n\tclean = %s\n'
                                              % (self.root / "attrs", self.program))
        self.git("add", "shared.cfg", "attrs")
        self.commit("shared")
        self.local_config("[include]\n\tpath = ../shared.cfg\n")
        self.assertTrue(self.runs_under_plain_status())
        self.read_runs_nothing()

    def test_an_attributes_file_and_a_filter_in_the_global_settings(self):
        named = self.home / "attrs"
        named.write_text("*.txt filter=g\n")
        self.global_config('[core]\n\tattributesFile = %s\n[filter "g"]\n\tclean = %s\n' % (named, self.program))
        self.assertTrue(self.runs_under_plain_status())
        self.read_runs_nothing()

    # ---- the rest

    def test_programs_and_hooks_named_in_the_repositorys_settings_never_run(self):
        hooks = self.tmp / "hooks"
        hooks.mkdir()
        for name in ("post-index-change", "pre-commit", "post-checkout"):
            (hooks / name).write_text("#!/bin/sh\ntouch '%s'\n" % self.marker)
            os.chmod(str(hooks / name), 0o700)
        self.local_config("[core]\n\tfsmonitor = %s\n\thooksPath = %s\n\tpager = %s\n[log]\n\tshowSignature = true\n"
                          % (self.program, hooks, self.program))
        self.read_runs_nothing()

    def test_a_filter_name_with_an_equals_sign_leaves_the_cells_out(self):
        self.local_config('[filter "a=b"]\n\tclean = %s\n' % self.program)
        found = self.read_runs_nothing()
        self.assertEqual((found["trees"], found["left_out"]), ({}, repo.BAD_FILTER))

    def test_the_global_ignore_file_still_counts(self):
        (self.home / "ignore").write_text("hidden.txt\n")
        self.global_config("[core]\n\texcludesFile = %s\n" % (self.home / "ignore"))
        (self.root / "hidden.txt").write_text("x")
        (self.root / "shown.txt").write_text("x")
        tree = repo.answer(str(self.root))["trees"]["public"]
        self.assertEqual((tree["new"], tree["changed"]), (1, 0))

    def test_the_cells_say_what_a_repository_holds(self):
        (self.root / "a.txt").write_text("changed\n")
        (self.root / "new.txt").write_text("new\n")
        found = repo.answer(str(self.root))
        tree = found["trees"]["public"]
        self.assertEqual((tree["branch"], tree["ahead"], tree["changed"], tree["new"]), ("main", None, 1, 1))
        self.assertEqual(found["last_commit"]["subject"], "first")
        self.assertEqual(found["last_commit"]["time"], "2026-03-12T10:00:00+00:00")
        self.assertEqual(found["commits"], {"7d": {"public": 1}, "1m": {"public": 1}, "life": {"public": 1}})
        self.assertIsNone(found["left_out"])

    def test_the_life_window_counts_every_commit_and_the_month_only_its_own(self):
        root = self.tmp / "old"
        root.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env["GIT_CONFIG_NOSYSTEM"] = "1"

        def git(*args, when=None):
            if when:
                env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
            done = subprocess.run([GIT, "-c", "user.name=Made Up", "-c", "user.email=made-up@example.invalid",
                                   "-c", "commit.gpgsign=false", "-C", str(root)] + list(args), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)

        git("init", "-q", "-b", "main")
        for n, when in enumerate(("2025-01-02T10:00:00+00:00", "2025-06-02T10:00:00+00:00", "2026-03-01T10:00:00+00:00",
                                  "2026-03-12T10:00:00+00:00")):
            (root / "a.txt").write_text("%d\n" % n)
            git("add", "a.txt")
            git("commit", "-q", "-m", "change %d" % n, when=when)
        found = repo.answer(str(root))
        self.assertEqual(found["commits"], {"7d": {"public": 1}, "1m": {"public": 2}, "life": {"public": 4}})
        self.assertEqual(found["commits_7d"], {"public": 1})

    def test_a_git_folder_that_is_a_file_or_a_link_leaves_the_cells_out(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / ".git").write_text("gitdir: %s\n" % (self.root / ".git"))
        with mock.patch.object(repo.subprocess, "run", side_effect=AssertionError("git ran")):
            self.assertEqual(repo.answer(str(other))["left_out"], repo.GIT_IS_A_FILE)
            (other / ".git").unlink()
            os.symlink(str(self.root / ".git"), str(other / ".git"))
            self.assertIsNone(repo.answer(str(other)))


class OldGit(support.ProjectCase):
    def test_a_git_older_than_two_point_forty_five_leaves_the_cells_out_and_names_its_version(self):
        root = self.tmp / "work"
        (root / ".git").mkdir(parents=True)
        marker = self.tmp / "ran"
        fake = self.tmp / "git"
        fake.write_text('#!/bin/sh\nif [ "$1" = "--version" ]; then echo "git version 2.39.5"; exit 0; fi\n'
                        "touch '%s'\n" % marker)
        os.chmod(str(fake), stat.S_IRWXU)
        found = repo.answer(str(root), program=str(fake))
        self.assertEqual((found["trees"], found["left_out"], found["git"]), ({}, repo.OLD_GIT, "2.39"))
        self.assertFalse(marker.exists())

    def test_the_environment_drops_every_git_variable(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": "/elsewhere", "GIT_CONFIG_PARAMETERS": "'core.pager'='x'",
                                          "GIT_EXTERNAL_DIFF": "x"}):
            env = repo.environment()
        self.assertEqual(sorted(key for key in env if key.startswith("GIT_")),
                         ["GIT_NO_LAZY_FETCH", "GIT_OPTIONAL_LOCKS", "GIT_TERMINAL_PROMPT"])


if __name__ == "__main__":
    unittest.main()
