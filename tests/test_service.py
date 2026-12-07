"""The always-on dashboard: the login service's file, its pointer, install, remove, status, follow, and the server
under --service, against a made-up home folder and a stand-in for launchctl that runs the program as launchd was
measured to."""
import contextlib
import fcntl
import io
import json
import os
import plistlib
import socket
import stat
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import hitw_main
from hitw import accounts, brand, cli, clock, config, paths, service
from hitw.dashboard import server

from . import support

# The stand-in for /bin/launchctl, written into each test's folder, its state beside it.
STAND_IN = "#!/usr/bin/python3 -I\n" + '"""A stand-in for /bin/launchctl in the kit\'s tests: it loads a service file, runs its program as launchd was measured\nto (at load; again after an exit that is not 0, after the throttle; never after an exit of 0), and answers\nbootstrap, bootout, kickstart, print and print-disabled. Its state lives beside it."""\nimport json\nimport os\nimport plistlib\nimport signal\nimport subprocess\nimport sys\nimport time\n\nHERE = os.path.dirname(os.path.abspath(__file__))\nJOBS = os.path.join(HERE, "jobs")\nCONFIG = os.path.join(HERE, "config.json")\nCALLS = os.path.join(HERE, "calls.log")\n\n\ndef config():\n    try:\n        with open(CONFIG) as handle:\n            return json.load(handle)\n    except (OSError, ValueError):\n        return {}\n\n\ndef job_file(label):\n    return os.path.join(JOBS, label + ".json")\n\n\ndef load(label):\n    try:\n        with open(job_file(label)) as handle:\n            return json.load(handle)\n    except (OSError, ValueError):\n        return None\n\n\ndef save(label, job):\n    os.makedirs(JOBS, exist_ok=True)\n    temp = job_file(label) + ".new"\n    with open(temp, "w") as handle:\n        json.dump(job, handle)\n    os.replace(temp, job_file(label))\n\n\ndef alive(pid):\n    if not pid:\n        return False\n    try:\n        os.kill(pid, 0)\n    except OSError:\n        return False\n    return True\n\n\ndef supervise(label):\n    job = load(label)\n    with open(job["plist"], "rb") as handle:\n        spec = plistlib.load(handle)\n    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": os.environ.get("HOME", "/")}\n    throttle = float(config().get("throttle", 0.3))\n    while True:\n        child = subprocess.Popen(spec["ProgramArguments"], cwd="/", env=env, stdin=subprocess.DEVNULL,\n                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n        job = load(label)\n        if job is None:\n            child.terminate()\n            return\n        job.update(child=child.pid, state="running", runs=job.get("runs", 0) + 1)\n        save(label, job)\n        code = child.wait()\n        job = load(label)\n        if job is None:\n            return\n        job.update(child=None, state="not running", last=code)\n        save(label, job)\n        if code == 0:\n            return\n        time.sleep(throttle)\n        if load(label) is None:\n            return\n\n\ndef start_supervisor(label):\n    proc = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "_supervise", label],\n                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,\n                            start_new_session=True)\n    job = load(label)\n    job["supervisor"] = proc.pid\n    job["state"] = "running"\n    save(label, job)\n\n\ndef stop(label):\n    job = load(label)\n    if job is None:\n        return False\n    os.unlink(job_file(label))\n    for key in ("supervisor", "child"):\n        pid = job.get(key)\n        if pid:\n            try:\n                os.kill(pid, signal.SIGTERM)\n            except OSError:\n                pass\n    return True\n\n\ndef main(argv):\n    with open(CALLS, "a") as handle:\n        handle.write(json.dumps(argv) + "\\n")\n    if not argv:\n        return 64\n    verb = argv[0]\n    if verb == "_supervise":\n        supervise(argv[1])\n        return 0\n    if verb == "_stop_all":\n        for name in os.listdir(JOBS) if os.path.isdir(JOBS) else []:\n            if name.endswith(".json"):\n                stop(name[:-5])\n        return 0\n    failing = config().get("fail", {}).get(verb)\n    if failing is not None:\n        return failing\n    if verb == "bootstrap":\n        with open(argv[2], "rb") as handle:\n            label = plistlib.load(handle)["Label"]\n        if load(label) is not None:\n            print("Bootstrap failed: 5: Input/output error")\n            return 5\n        save(label, {"plist": argv[2], "state": "loading", "runs": 0})\n        start_supervisor(label)\n        return 0\n    label = argv[1].rsplit("/", 1)[-1] if len(argv) > 1 else ""\n    if verb == "bootout":\n        return 0 if stop(label) else 3\n    if verb == "print-disabled":\n        print("disabled services = {")\n        for name in config().get("disabled", []):\n            print(\'\\t"%s" => disabled\' % name)\n        print("}")\n        return 0\n    if verb == "print":\n        job = load(label)\n        if job is None:\n            print(\'Could not find service "%s" in domain for user gui\' % label)\n            return 113\n        if job.get("state") == "running" and not alive(job.get("child")) and not alive(job.get("supervisor")):\n            job["state"] = "not running"\n        print("%s = {\\n\\tstate = %s\\n\\truns = %d\\n}" % (label, job.get("state"), job.get("runs", 0)))\n        return 0\n    if verb == "kickstart":\n        if label in config().get("disabled", []):\n            return 37\n        job = load(label)\n        if job is None:\n            return 113\n        if not alive(job.get("child")) and not alive(job.get("supervisor")):\n            start_supervisor(label)\n        return 0\n    return 64\n\n\nif __name__ == "__main__":\n    sys.exit(main(sys.argv[1:]))\n'

MAC = sys.platform == "darwin"


def free_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def until(test, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.05)
    return test()


def set_choices(root: Path, choices: dict) -> None:
    raw = config.raw_local(root)
    target = root / paths.LEDGER / paths.LOCAL
    target.write_text(config.dumps(config.with_choices(raw, choices)), encoding="utf-8")
    os.chmod(target, paths.FILE_MODE)


class HomeCase(support.ProjectCase):
    """A made-up home folder, a stand-in launchctl and no other account."""

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        (self.home / "Library").mkdir(parents=True)
        self.state = self.tmp / "launchd"
        self.state.mkdir()
        self.launchctl = self.state / "launchctl"
        self.launchctl.write_text(STAND_IN, encoding="utf-8")
        os.chmod(self.launchctl, 0o700)
        for patch in (mock.patch.dict(os.environ, {"HOME": str(self.home), clock.PIN: support.PINNED}),
                      mock.patch.object(service, "LAUNCHCTL", str(self.launchctl)),
                      mock.patch.object(accounts, "count", return_value=accounts.Count(0))):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.stop_all)

    def stop_all(self):
        subprocess.run([sys.executable, "-I", str(self.launchctl), "_stop_all"], timeout=30)
        time.sleep(0.3)

    def configure(self, **values):
        (self.state / "config.json").write_text(json.dumps(values), encoding="utf-8")

    def calls(self):
        path = self.state / "calls.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def chosen(self, name="project", **choices):
        root = self.project(name)
        self.port = free_port()
        set_choices(root, dict({config.PORT: self.port}, **choices))
        return root

    def tool(self, args, root):
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(args, cwd=root, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def cache(self, *versions):
        kits = []
        for version in versions:
            kit = self.tmp / "plugins" / "cache" / "market" / brand.NAME / version
            (kit / ".claude-plugin").mkdir(parents=True)
            (kit / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": version}))
            kits.append(kit)
        return kits


@unittest.skipUnless(MAC, "the service is macOS's")
class TheFile(HomeCase):
    def test_the_label_is_derived_from_the_real_path_and_has_one_shape(self):
        root = self.project()
        link = self.tmp / "link"
        os.symlink(str(root), str(link))
        self.assertEqual(service.label(root), service.label(link))
        self.assertRegex(service.label(root), r"^%s\.dashboard\.[0-9a-f]{12}$" % brand.HANDLE)
        self.assertNotEqual(service.label(root), service.label(self.project("other")))
        for bad in ("hitw.dashboard.../x", "hitw.dashboard.ABCDEF012345", "hitw.dashboard.0123"):
            with self.assertRaises(ValueError):
                service.plist_path(bad)

    def test_the_file_runs_one_fixed_shell_line_with_no_working_folder_and_no_output_file(self):
        root = self.project()
        found = plistlib.loads(service.plist_bytes(root))
        args = found["ProgramArguments"]
        self.assertEqual(args[:3], ["/bin/sh", "-c", service.LINES[-1]])
        self.assertEqual(args[3:], [service.ARG0, str(root), str(service.pointer_path(service.label(root)))])
        self.assertEqual((found["RunAtLoad"], found["KeepAlive"], found["ThrottleInterval"]),
                         (True, {"SuccessfulExit": False}, 10))
        for absent in ("WorkingDirectory", "StandardOutPath", "StandardErrorPath", "EnvironmentVariables"):
            self.assertNotIn(absent, found)

    def test_the_file_is_the_same_bytes_whatever_the_kits_folder(self):
        root = self.project()
        first = service.plist_bytes(root)
        with mock.patch.object(paths, "plugin_root", return_value=self.tmp / "elsewhere"):
            self.assertEqual(service.plist_bytes(root), first)

    def test_a_path_with_a_control_character_is_refused_and_one_with_amp_lt_a_tab_or_a_newline_is_carried(self):
        with self.assertRaises(ValueError):
            service.content(self.tmp / "bad\x01name")
        for name in ("a&b", "a<b>", "new\nline", "tab\tbed"):
            folder = self.tmp / name
            folder.mkdir()
            data = service.plist_bytes(folder)
            self.assertTrue(service.is_ours(folder, data), repr(name))
            self.assertEqual(plistlib.loads(data)["ProgramArguments"][4], str(folder))

    def test_every_shipped_line_is_accepted_by_its_parsed_content_not_its_bytes(self):
        root = self.project()
        older = "exit 0\n"
        written = plistlib.dumps(service.content(root, older), fmt=plistlib.FMT_BINARY)
        self.assertFalse(service.is_ours(root, written))
        with mock.patch.object(service, "LINES", (older, service.LINES[-1])):
            self.assertTrue(service.is_ours(root, written))
            self.assertEqual(plistlib.loads(service.plist_bytes(root))["ProgramArguments"][2], service.LINES[-1])
        self.assertFalse(service.is_ours(self.project("other"), service.plist_bytes(root)))
        self.assertFalse(service.is_ours(root, b"not a plist"))

    def test_the_pointer_is_one_absolute_line_and_its_folders_are_the_users_alone(self):
        name = service.label(self.project())
        for bad in ("relative/kit", "/kit\nsecond", "/kit\rx"):
            with self.assertRaises(ValueError):
                service.write_pointer(name, bad)
        service.write_pointer(name, "/some kit/with 'quotes'")
        pointer = service.pointer_path(name)
        self.assertEqual(pointer.read_bytes(), b"/some kit/with 'quotes'\n")
        self.assertEqual(stat.S_IMODE(os.lstat(pointer).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.lstat(pointer.parent).st_mode), 0o700)
        self.assertEqual(service.read_pointer(name), "/some kit/with 'quotes'")


@unittest.skipUnless(MAC, "the line runs under macOS's /bin/sh")
class TheLine(HomeCase):
    """The fixed line, run by /bin/sh with a stub kit: what it runs, and when it exits 0 without running anything."""

    def stub_kit(self, name="kit"):
        kit = self.tmp / name
        (kit / "bin").mkdir(parents=True)
        out = self.tmp / ("ran-" + name)
        (kit / "bin" / brand.HANDLE).write_text('printf "%%s|%%s|%%s\\n" "$PWD" "$1" "$2" > %s\n'
                                                 % json.dumps(str(out)), encoding="utf-8")
        return kit, out

    def run_line(self, project, pointer):
        args = ["/bin/sh", "-c", service.LINES[-1], service.ARG0, str(project), str(pointer)]
        return subprocess.run(args, cwd="/", env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)

    def pointer(self, data):
        pointer = self.tmp / "pointer"
        pointer.write_bytes(data)
        return pointer

    def test_it_runs_the_kit_in_the_project_with_spaces_quotes_a_newline_a_dash_part_and_an_amp(self):
        kit, out = self.stub_kit()
        for name in ("with space", "quo'te\"s", "new\nline", "-n", "a&b"):
            project = support.make_project(self.tmp / "p" / name)
            done = self.run_line(project, self.pointer((str(kit) + "\n").encode()))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(out.read_text(), "%s|dashboard|--service\n" % project, repr(name))
            out.unlink()

    def test_it_exits_0_and_runs_nothing_without_a_project_a_pointer_a_kit_or_with_a_marked_kit(self):
        kit, out = self.stub_kit()
        project = support.make_project(self.tmp / "project")
        good = self.pointer((str(kit) + "\n").encode())
        cases = {"a disk not mounted": (self.tmp / "Volumes" / "gone" / "project", good),
                 "no records folder": (self.tmp, good), "no pointer": (project, self.tmp / "nothing")}
        for label, (where, pointer) in cases.items():
            done = self.run_line(where, pointer)
            self.assertEqual((done.returncode, out.exists()), (0, False), label)
        relative = self.tmp / "relative"
        relative.write_bytes(b"kit\n")
        self.assertEqual((self.run_line(project, relative).returncode, out.exists()), (0, False))
        (kit / service.ORPHANED).write_text("1\n")
        self.assertEqual((self.run_line(project, good).returncode, out.exists()), (0, False))
        (kit / service.ORPHANED).unlink()
        real = kit / "bin" / brand.HANDLE
        os.rename(str(real), str(kit / "bin" / "real"))
        os.symlink(str(kit / "bin" / "real"), str(real))
        self.assertEqual((self.run_line(project, good).returncode, out.exists()), (0, False))

    def test_a_pointer_of_two_lines_runs_its_first(self):
        kit, out = self.stub_kit()
        other, other_out = self.stub_kit("other")
        project = support.make_project(self.tmp / "project")
        self.run_line(project, self.pointer(("%s\n%s\n" % (kit, other)).encode()))
        self.assertTrue(out.exists())
        self.assertFalse(other_out.exists())


@unittest.skipUnless(MAC, "the service is macOS's")
class Install(HomeCase):
    def test_install_needs_the_kit_on_a_fixed_port_and_a_valid_set(self):
        off = self.project("off", enabled=False)
        self.assertEqual(service.install(off), ([service.NEEDS_ON], False))
        root = self.project()
        self.assertEqual(service.install(root), ([service.NEEDS_PORT], False))
        set_choices(root, {config.PORT: free_port()})
        with mock.patch.object(accounts, "count", return_value=accounts.Count(2)):
            lines, done = service.install(root)
        self.assertFalse(done)
        self.assertIn("2 other accounts", lines[0])
        self.assertEqual(self.calls(), [])
        self.assertFalse(service.agents_dir().exists())

    def test_a_dry_run_prints_both_files_and_the_commands_and_writes_nothing(self):
        root = self.chosen()
        lines, done = service.install(root, dry_run=True)
        self.assertTrue(done)
        text = "\n".join(lines)
        name = service.label(root)
        self.assertIn(str(service.plist_path(name)), text)
        self.assertIn(str(service.pointer_path(name)), text)
        self.assertIn("bootstrap gui/%d" % os.getuid(), text)
        self.assertIn("<key>ProgramArguments</key>", text)
        self.assertEqual(self.calls(), [])
        self.assertFalse(service.agents_dir().exists())
        self.assertFalse(service.pointers_dir().exists())

    def test_install_loads_waits_for_ready_and_status_says_so_and_remove_takes_all_out(self):
        root = self.chosen()
        lines, done = service.install(root)
        self.assertTrue(done, lines)
        self.assertEqual(lines[0], service.INSTALLED % self.port)
        name = service.label(root)
        self.assertEqual(stat.S_IMODE(os.lstat(service.plist_path(name)).st_mode), 0o600)
        self.assertEqual(service.read_pointer(name), str(paths.plugin_root()))
        self.assertTrue(service.installed(root))
        said = service.status(root)
        self.assertIn(service.STATUS_SERVING % self.port, said)
        self.assertIn(service.STATUS_KIT % paths.plugin_root(), said)
        self.assertIn(service.STATUS_LOADED % "running", said)
        for address, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
            probe = socket.socket(family)
            with self.assertRaises(OSError):
                probe.bind((address, self.port))
            probe.close()
        lines, done = service.remove(root)
        self.assertEqual((lines, done), ([service.REMOVED], True))
        self.assertFalse(service.plist_path(name).exists())
        self.assertFalse(service.pointers_dir().exists())
        self.assertFalse(service.pointers_dir().parent.exists())
        self.assertFalse(service.running(root))
        self.assertEqual(service.status(root), [service.STATUS_ABSENT])

    def test_a_service_that_refuses_is_taken_out_again_and_install_says_why(self):
        root = self.chosen()
        holder = socket.socket()
        holder.bind(("127.0.0.1", self.port))
        holder.listen(1)
        self.addCleanup(holder.close)
        lines, done = service.install(root)
        self.assertFalse(done)
        self.assertEqual(lines[:2], [service.FAILED, service.FAILED_WHY % service.REFUSALS[service.TAKEN]])
        self.assertFalse(service.plist_path(service.label(root)).exists())
        self.assertFalse(service.pointer_path(service.label(root)).exists())
        self.assertIn(["bootout", "gui/%d/%s" % (os.getuid(), service.label(root))], self.calls()[-3:])

    def test_a_failed_load_under_documents_names_the_privacy_prompt(self):
        root = support.make_project(self.home / "Documents" / "project")
        set_choices(root, {config.PORT: free_port()})
        self.configure(fail={"bootstrap": 5})
        self.assertEqual(service.install(root), ([service.FAILED_LOAD, service.PRIVACY], False))
        self.assertFalse(service.plist_path(service.label(root)).exists())

    def test_a_file_at_the_services_path_that_is_not_the_kits_is_never_overwritten_or_removed(self):
        root = self.chosen()
        target = service.plist_path(service.label(root))
        target.parent.mkdir(parents=True)
        target.write_bytes(b"someone else's\n")
        self.assertEqual(service.install(root), ([service.NOT_OURS % target], False))
        self.assertEqual(service.remove(root), ([service.NOT_OURS % target], False))
        self.assertEqual(target.read_bytes(), b"someone else's\n")
        self.assertEqual(self.calls(), [])
        self.assertEqual(service.status(root), [service.STATUS_FOREIGN % target])

    def test_on_linux_install_prints_the_one_command_and_runs_nothing(self):
        root = self.chosen()
        with mock.patch.object(service.sys, "platform", "linux"):
            lines, done = service.install(root)
        self.assertTrue(done)
        self.assertEqual(lines[0], service.NOT_MAC)
        self.assertIn("dashboard --service", lines[1])
        self.assertEqual(self.calls(), [])
        self.assertFalse(service.agents_dir().exists())


@unittest.skipUnless(MAC, "the service is macOS's")
class CriticsCases(HomeCase):
    """Eight edge cases of the service, with the stand-in where the real thing is launchd."""

    def pointed(self, root, kit):
        service.write_pointer(service.label(root), kit)

    def service_server(self, root, kit):
        dash = server.Dashboard(root, None, open_browser=False, as_service=True)
        with mock.patch.object(paths, "plugin_root", return_value=kit):
            self.assertEqual(dash.start(), 0)
        self.assertIsNotNone(dash.httpd)
        dash.httpd.timeout = 0.02
        return dash

    def test_1_an_old_window_after_an_update_never_points_the_service_back(self):
        root = self.project()
        old, new = self.cache("0.1.0", "0.2.0")
        self.pointed(root, new)
        self.assertEqual(service.follow(root, old), service.FOLLOW_LEFT)
        (old / service.ORPHANED).write_text("1\n")
        self.assertEqual(service.follow(root, old), service.FOLLOW_LEFT)
        self.assertEqual(service.read_pointer(service.label(root)), str(new))
        self.assertEqual(self.calls(), [])

    def test_1_a_newer_kit_beside_the_pointed_one_moves_it_asks_a_restart_and_kick_starts(self):
        root = self.project()
        old, new = self.cache("0.1.0", "0.2.0")
        self.pointed(root, old)
        word = service.follow(root, new)
        self.assertIn(word, (service.FOLLOW_MOVED, service.FOLLOW_NOT_STARTED))
        self.assertEqual(service.read_pointer(service.label(root)), str(new))
        self.assertTrue((root / paths.LEDGER / paths.RUN / paths.RUN_RESTART).is_file())
        self.assertEqual(self.calls()[0][0], "kickstart")
        self.assertEqual(service.follow(root, new), service.FOLLOW_SAME)

    def test_1_a_pointed_kit_that_is_gone_or_marked_is_followed_but_never_backwards(self):
        root = self.project()
        first, second = self.cache("0.2.0", "0.2.1")
        (second / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": "0.2.0"}))
        self.pointed(root, first)
        self.assertEqual(service.follow(root, second), service.FOLLOW_LEFT)
        (first / service.ORPHANED).write_text("1\n")
        self.assertNotEqual(service.follow(root, second), service.FOLLOW_LEFT)
        self.assertEqual(service.read_pointer(service.label(root)), str(second))
        (older,) = self.cache("0.1.0")
        (second / service.ORPHANED).write_text("1\n")
        self.assertEqual(service.follow(root, older), service.FOLLOW_LEFT)

    def test_2_a_session_started_with_plugin_dir_never_moves_the_pointer(self):
        root = self.project()
        (installed,) = self.cache("0.1.0")
        working = self.tmp / "code" / brand.NAME
        (working / ".claude-plugin").mkdir(parents=True)
        (working / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": "9.0.0"}))
        self.pointed(root, installed)
        self.assertEqual(service.follow(root, working), service.FOLLOW_LEFT)
        other_market = self.tmp / "plugins" / "cache" / "elsewhere" / brand.NAME / "9.0.0"
        (other_market / ".claude-plugin").mkdir(parents=True)
        (other_market / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": "9.0.0"}))
        self.assertEqual(service.follow(root, other_market), service.FOLLOW_LEFT)
        self.assertEqual(service.read_pointer(service.label(root)), str(installed))

    def test_2_a_project_without_a_service_is_left_alone(self):
        root = self.project()
        self.assertEqual(service.follow(root, self.cache("0.1.0")[0]), service.FOLLOW_NONE)
        self.assertFalse(service.pointers_dir().exists())

    def test_3_an_uninstalled_kit_stops_its_server_at_its_next_look_with_exit_0(self):
        root = self.chosen()
        (kit,) = self.cache("0.1.0")
        self.pointed(root, kit)
        dash = self.service_server(root, kit)
        (kit / service.ORPHANED).write_text("1\n")
        with mock.patch.object(server, "KIT_CHECK_SECONDS", 0.05), \
                mock.patch.object(paths, "plugin_root", return_value=kit):
            self.assertEqual(dash.run(), 0)
        self.assertEqual(service.refused_code(root), service.ORPHAN)

    def test_3_an_uninstalled_kit_whose_pointer_moved_on_restarts_instead(self):
        root = self.chosen()
        old, new = self.cache("0.1.0", "0.2.0")
        self.pointed(root, new)
        dash = self.service_server(root, old)
        (old / service.ORPHANED).write_text("1\n")
        with mock.patch.object(server, "KIT_CHECK_SECONDS", 0.05), \
                mock.patch.object(paths, "plugin_root", return_value=old):
            self.assertEqual(dash.run(), service.RESTART_CODE)
        self.assertTrue((root / paths.LEDGER / paths.RUN / paths.RUN_RESTARTED).exists())

    def test_4_a_stale_restart_at_login_is_deleted_and_a_new_one_is_honoured_once(self):
        root = self.chosen()
        run = root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        (run / paths.RUN_RESTART).write_text("")
        dash = self.service_server(root, paths.plugin_root())
        self.assertFalse((run / paths.RUN_RESTART).exists())
        os.symlink(str(self.tmp / "elsewhere"), str(run / paths.RUN_RESTART))
        done = []
        thread = threading.Thread(target=lambda: done.append(dash.run()), daemon=True)
        thread.start()
        time.sleep(1.5)
        self.assertTrue(thread.is_alive(), "a link named restart was honoured")
        os.unlink(str(run / paths.RUN_RESTART))
        (run / paths.RUN_RESTART).write_text("")
        thread.join(10)
        self.assertEqual(done, [service.RESTART_CODE])
        self.assertTrue((run / paths.RUN_RESTARTED).exists())
        counted = (run / paths.RUN_STARTS).read_text()
        second = self.service_server(root, paths.plugin_root())
        second.close()
        self.assertFalse((run / paths.RUN_RESTARTED).exists())
        self.assertEqual((run / paths.RUN_STARTS).read_text(), counted)

    def test_5_without_python_the_launcher_exits_0_under_the_service_and_1_otherwise(self):
        root = self.chosen()
        empty = self.tmp / "empty-path"
        empty.mkdir()
        for args, code in ((["dashboard", "--service"], 0), (["dashboard"], 1)):
            done = subprocess.run(["/bin/sh", str(support.TOOL)] + args, cwd=str(root),
                                  env={"PATH": str(empty), "HOME": str(self.home)}, capture_output=True, timeout=30)
            self.assertEqual(done.returncode, code, args)

    def test_5_too_old_a_python_or_a_failed_import_exits_0_under_the_service(self):
        with mock.patch.object(hitw_main, "NEEDS", (99, 0)), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(hitw_main.main(["dashboard", "--service"]), 0)
            self.assertEqual(hitw_main.main(["dashboard"]), 1)
        import hitw
        loaded = hitw.cli
        del hitw.cli
        try:
            with mock.patch.dict(sys.modules, {"hitw.cli": None}):
                self.assertEqual(hitw_main.main(["dashboard", "--service"]), 0)
                with self.assertRaises(ImportError):
                    hitw_main.main(["dashboard"])
        finally:
            hitw.cli = loaded

    def test_6_a_kick_start_after_the_port_was_taken_says_why(self):
        root = self.chosen()
        self.assertTrue(service.install(root)[1])
        self.assertEqual(self.tool(["dashboard", "stop"], root), (0, cli.STOP_SERVICE + "\n", ""))
        self.assertTrue(until(lambda: not service.running(root)))
        holder = socket.socket()
        holder.bind(("127.0.0.1", self.port))
        holder.listen(1)
        self.addCleanup(holder.close)
        code, out, err = self.tool(["dashboard", "--no-open"], root)
        line = service.REFUSED_LINE % service.REFUSALS[service.TAKEN]
        self.assertEqual((code, err), (1, line + "\n"))
        self.assertIn("service: " + line[0].lower() + line[1:], service.status(root))

    def test_6_a_service_off_in_login_items_is_said_at_once(self):
        root = self.chosen()
        self.assertTrue(service.install(root)[1])
        self.tool(["dashboard", "stop"], root)
        self.assertTrue(until(lambda: not service.running(root)))
        self.configure(disabled=[service.label(root)])
        began = time.monotonic()
        self.assertEqual(self.tool(["dashboard", "--no-open"], root), (1, "", cli.KICK_DISABLED + "\n"))
        self.assertLess(time.monotonic() - began, 5)
        self.assertIn(service.STATUS_DISABLED, service.status(root))

    def test_7_an_init_whose_stop_is_not_honoured_in_time_refuses_and_empties_nothing(self):
        root = self.project()
        run = root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        held = os.open(str(run / paths.RUN_PORT), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, held)
        fcntl.flock(held, fcntl.LOCK_EX)
        (run / "keep").write_text("")
        local = root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        value["root"] = "/elsewhere"
        local.write_text(json.dumps(value))
        with mock.patch.object(cli, "INIT_STOP_SECONDS", 0.3):
            code, out, err = self.tool(["init"], root)
        self.assertEqual((code, err), (1, cli.INIT_STOP_FAILED % (0.3, brand.HANDLE, brand.HANDLE) + "\n"))
        self.assertTrue((run / "keep").exists())
        self.assertTrue((run / paths.RUN_STOP).exists())
        self.assertEqual(json.loads(local.read_text())["root"], "/elsewhere")

    def test_8_a_project_path_holding_an_amp_is_installed_and_serves(self):
        root = self.chosen("a&b project")
        lines, done = service.install(root)
        self.assertTrue(done, lines)
        self.assertEqual(service.ready_port(root), self.port)
        self.assertTrue(service.remove(root)[1])


@unittest.skipUnless(MAC, "the service is macOS's")
class UnderTheService(HomeCase):
    def test_a_crash_is_started_again_and_a_clean_stop_is_not(self):
        root = self.chosen()
        self.assertTrue(service.install(root)[1])
        ready = root / paths.LEDGER / paths.RUN / paths.RUN_READY
        pid = ready.read_text().split()[0]
        os.kill(int(pid), 9)
        self.assertTrue(until(lambda: service.ready_port(root) == self.port and ready.read_text().split()[0] != pid))
        self.tool(["dashboard", "stop"], root)
        self.assertTrue(until(lambda: not service.running(root)))
        time.sleep(1.0)
        self.assertFalse(service.running(root))
        self.assertEqual(service.loaded(service.label(root)), "not running")

    def test_the_tool_gives_a_new_link_while_it_serves_and_starts_it_again_after_a_stop(self):
        root = self.chosen()
        self.assertTrue(service.install(root)[1])
        launch = root / paths.LEDGER / paths.RUN / paths.RUN_LAUNCH
        before = launch.read_text() if launch.exists() else ""
        code, out, err = self.tool(["dashboard", "--no-open"], root)
        self.assertEqual((code, out), (0, cli.LINK_FILE % launch + "\n"), err)
        self.assertNotEqual(launch.read_text(), before)
        self.assertEqual(self.tool(["dashboard", "stop"], root), (0, cli.STOP_SERVICE + "\n", ""))
        self.assertTrue(until(lambda: not service.running(root)))
        code, out, err = self.tool(["dashboard", "--no-open"], root)
        self.assertEqual(code, 0, err)
        self.assertEqual(service.ready_port(root), self.port)

    def test_starts_are_counted_and_the_sixth_within_ten_minutes_refuses(self):
        root = self.chosen()
        for _ in range(server.STARTS_MAX):
            dash = server.Dashboard(root, None, open_browser=False, as_service=True)
            self.assertEqual(dash.start(), 0)
            self.assertIsNotNone(dash.httpd)
            dash.close()
        dash = server.Dashboard(root, None, open_browser=False, as_service=True)
        self.assertEqual(dash.start(), 0)
        self.assertIsNone(dash.httpd)
        self.assertEqual(service.refused_code(root), service.STARTS)

    def test_each_refusal_under_the_service_exits_0_leaves_its_code_and_prints_nothing(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            root = self.project()
            self.assertEqual(server.serve(root, None, False, as_service=True), 0)
            self.assertEqual(service.refused_code(root), service.NO_PORT)
            off = self.project("off", enabled=False)
            self.assertEqual(server.serve(off, None, False, as_service=True), 0)
            self.assertEqual(service.refused_code(off), service.OFF)
            busy = self.chosen("busy")
            first = server.Dashboard(busy, None, open_browser=False, as_service=True)
            self.assertEqual(first.start(), 0)
            self.addCleanup(first.close)
            self.assertEqual(server.serve(busy, None, False, as_service=True), 0)
            self.assertEqual(service.refused_code(busy), service.RUNNING)
        self.assertEqual(out.getvalue(), "")

    def test_an_unexpected_failure_under_the_service_exits_not_0(self):
        root = self.chosen()
        with mock.patch.object(server, "serve", side_effect=RuntimeError("x")):
            self.assertEqual(self.tool(["dashboard", "--service"], root)[0], 1)

    def test_doctor_lists_a_service_whose_project_is_gone_with_the_two_lines_that_remove_it(self):
        root = self.chosen()
        name = service.label(root)
        target = service.plist_path(name)
        target.parent.mkdir(parents=True)
        target.write_bytes(service.plist_bytes(root))
        self.assertEqual(service.orphans(), [])
        for entry in sorted(root.rglob("*"), reverse=True):
            entry.rmdir() if entry.is_dir() else entry.unlink()
        root.rmdir()
        self.assertEqual(service.orphans(), [(name, target, service.pointer_path(name))])
        first, second = service.by_hand(name, target, service.pointer_path(name))
        self.assertEqual(first, "%s bootout gui/%d/%s" % (service.LAUNCHCTL, os.getuid(), name))
        self.assertIn(str(target), second)


if __name__ == "__main__":
    unittest.main()
