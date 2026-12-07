"""The ground: the manifests, the hook table, the two launchers and the one entry file."""
import contextlib
import io
import json
import os
import re
import subprocess
import unittest

import hitw
from hitw import brand

from . import support


class Manifests(unittest.TestCase):
    def setUp(self):
        self.plugin = json.loads((support.ROOT / ".claude-plugin" / "plugin.json").read_text())
        self.market = json.loads((support.ROOT / ".claude-plugin" / "marketplace.json").read_text())

    def test_one_name_and_one_version(self):
        self.assertEqual(self.plugin["name"], brand.NAME)
        self.assertEqual(self.plugin["version"], hitw.__version__)
        self.assertEqual(self.market["name"], brand.NAME)
        self.assertEqual([entry["name"] for entry in self.market["plugins"]], [brand.NAME])
        self.assertEqual(self.market["plugins"][0]["source"], "./")

    def test_the_plugin_declares_that_it_reaches_no_host(self):
        self.assertEqual(self.plugin["network"], {"hosts": []})

    def test_no_rules_file_at_the_root(self):
        self.assertFalse((support.ROOT / "CLAUDE.md").exists())

    def test_the_manifest_names_the_icon_file(self):
        self.assertEqual(self.plugin["icon"], ".claude-plugin/icon.png")
        self.assertTrue((support.ROOT / self.plugin["icon"]).is_file())

    def test_the_icon_is_a_square_png_of_an_accepted_size(self):
        data = (support.ROOT / ".claude-plugin" / "icon.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        self.assertEqual(width, height)
        self.assertTrue(512 <= width <= 2048)


class HookTable(unittest.TestCase):
    EVENTS = {
        "SessionStart": 5, "UserPromptSubmit": 5, "Stop": 5, "Notification": 3,
        "SubagentStart": 3, "SubagentStop": 3, "SessionEnd": 1,
    }

    def setUp(self):
        self.table = json.loads((support.ROOT / "hooks" / "hooks.json").read_text())["hooks"]

    def test_every_event_has_one_command_with_its_timeout(self):
        self.assertEqual(set(self.table), set(self.EVENTS))
        for event, seconds in self.EVENTS.items():
            handlers = [h for group in self.table[event] for h in group["hooks"]]
            self.assertEqual(len(handlers), 1, event)
            self.assertEqual(handlers[0]["type"], "command")
            self.assertEqual(handlers[0]["timeout"], seconds, event)
            self.assertEqual(
                handlers[0]["command"], '/bin/sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" ' + event, event
            )

    def test_every_command_starts_the_shell_by_its_absolute_path_never_a_bare_sh(self):
        commands = [h["command"] for groups in self.table.values() for group in groups for h in group["hooks"]]
        self.assertEqual(len(commands), len(self.EVENTS))
        for command in commands:
            self.assertTrue(command.startswith('/bin/sh "${CLAUDE_PLUGIN_ROOT}/'), command)
        self.assertTrue(os.access("/bin/sh", os.X_OK))

    def test_the_only_variable_is_the_plugin_root(self):
        text = (support.ROOT / "hooks" / "hooks.json").read_text()
        self.assertEqual(set(re.findall(r"\$\{?(\w+)", text)), {"CLAUDE_PLUGIN_ROOT"})

    def test_the_idle_notice_is_the_only_notification_asked_for(self):
        self.assertEqual([group.get("matcher") for group in self.table["Notification"]], ["idle_prompt"])


class Launchers(support.ProjectCase):
    def test_the_tool_answers_its_version(self):
        done = support.run_tool(["--version"], self.tmp)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith("%s %s" % (brand.HANDLE, hitw.__version__)), done.stdout)

    def test_the_tool_works_through_a_link_from_another_folder(self):
        link = self.tmp / "bin-link"
        os.symlink(support.TOOL, link)
        done = subprocess.run([str(link), "--version"], cwd=str(self.tmp), env=support.clean_env(),
                              capture_output=True, text=True, timeout=30)
        self.assertTrue(done.stdout.startswith("%s %s" % (brand.HANDLE, hitw.__version__)), done.stdout)

    def test_a_hook_exits_zero_and_says_nothing_on_any_input(self):
        project = self.project(enabled=False)
        for body in ("", "not json", "[]", "null", '{"session_id": null}', "{" * 5000):
            for event in ("SessionStart", "Stop", "NoSuchEvent", ""):
                done = support.run_hook(event, body, project)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), (event, body[:20]))

    def test_a_hook_exits_zero_when_python_is_missing(self):
        project = self.project(enabled=False)
        env = support.clean_env(PATH=str(self.tmp / "empty"))
        done = subprocess.run(["/bin/sh", str(support.HOOK), "Stop"], cwd=str(project), env=env, input="{}",
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_the_tool_says_one_line_and_fails_when_python_is_missing(self):
        env = support.clean_env(PATH=str(self.tmp / "empty"))
        done = subprocess.run(["/bin/sh", str(support.TOOL), "--version"], cwd=str(self.tmp), env=env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, "")
        self.assertEqual(len(done.stderr.splitlines()), 1)

    def test_nothing_of_the_project_or_of_pythonpath_runs_as_the_kit(self):
        """A cloned project may hold a `json.py` or a package with the kit's own name."""
        marker = self.tmp / "ran"
        trap = "open(%r, 'a').write('x')\n" % str(marker)
        project = self.project(enabled=True)
        elsewhere = self.tmp / "elsewhere"
        for folder in (project, elsewhere):
            (folder / brand.HANDLE).mkdir(parents=True)
            (folder / brand.HANDLE / "__init__.py").write_text(trap)
            for name in ("json.py", "os.py", "sitecustomize.py", "usercustomize.py"):
                (folder / name).write_text(trap)
        env = support.clean_env(PYTHONPATH=str(elsewhere), PYTHONSTARTUP=str(elsewhere / "json.py"))
        tool = support.run_tool(["--version"], project, env=env)
        self.assertTrue(tool.stdout.startswith("%s %s" % (brand.HANDLE, hitw.__version__)), tool.stdout)
        hook = support.run_hook("SessionStart", support.load_json("hook_inputs", "session_start.startup.json"),
                                project, env=env)
        self.assertEqual(hook.returncode, 0)
        self.assertFalse(marker.exists(), "a file of the project or of PYTHONPATH was imported")

    def test_both_launchers_start_python_in_isolated_mode_and_never_as_a_module(self):
        for path in (support.TOOL, support.HOOK):
            text = path.read_text()
            starts = [line for line in text.splitlines() if "hitw_main.py" in line and not line.lstrip().startswith("#")]
            self.assertEqual(len(starts), 1, path.name)
            self.assertIn('"$py" -I "$root/lib/', starts[0])
            self.assertNotRegex(text, r"python3?\s+-m\b")


class EntryFile(unittest.TestCase):
    def test_it_holds_no_syntax_newer_than_python_3_0_needs(self):
        """An old Python must reach the version check instead of a syntax error."""
        text = (support.ROOT / "lib" / "hitw_main.py").read_text()
        for newer in ("f\"", "f'", ":=", "from __future__", "->", "async ", "match "):
            self.assertNotIn(newer, text, newer)

    def test_a_hook_under_an_old_python_is_silent_and_the_tool_says_so(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("entry_under_test", support.ROOT / "lib" / "hitw_main.py")
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        entry.NEEDS = (99, 0)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.assertEqual(entry.main(["hook", "Stop"]), 0)
            self.assertEqual(said.getvalue(), "")
            self.assertEqual(entry.main(["--version"]), 1)
        self.assertEqual(len(said.getvalue().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
