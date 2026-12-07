"""The always-on dashboard: a login service of macOS that starts a project's dashboard at login and again after a
crash. Two files outside the project, the service's file under `~/Library/LaunchAgents` and a pointer naming the
kit's folder; `/bin/launchctl` loads and unloads it. On Linux the kit installs nothing and prints the one command."""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import shlex
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import accounts, brand, config, paths, release

# The one program started, by its full path. A test replaces it here; no setting or command line can.
LAUNCHCTL = "/bin/launchctl"
SHELL = "/bin/sh"
LABEL_PREFIX = brand.HANDLE + ".dashboard."
_LABEL = re.compile(re.escape(LABEL_PREFIX) + r"[0-9a-f]{12}")
ARG0 = brand.HANDLE + "-service"
ORPHANED = ".orphaned_at"
PLUGIN_JSON = (".claude-plugin", "plugin.json")
THROTTLE = 10
READY_SECONDS = 15.0
GONE_SECONDS = 10.0
KICK_SECONDS = 2.0
LAUNCHCTL_SECONDS = 10.0
POLL = 0.1
POINTER_MAX = 4096
PLIST_MAX = 65536
# The exit code of a server that was asked to restart; the start that follows it is not counted.
RESTART_CODE = 75

# Every fixed line the kit has shipped, oldest first. The newest is written; any of them is accepted as the kit's.
LINES: Tuple[str, ...] = (
    "set -f\n"
    "p=$1 f=$2\n"
    "case $p in /*) ;; *) exit 0 ;; esac\n"
    "case $f in /*) ;; *) exit 0 ;; esac\n"
    "[ -d \"$p/.ledger\" ] && [ ! -L \"$p/.ledger\" ] || exit 0\n"
    "[ -f \"$f\" ] && [ ! -L \"$f\" ] && [ -O \"$f\" ] || exit 0\n"
    "{ IFS= read -r k || [ -n \"$k\" ]; } < \"$f\" || exit 0\n"
    "case $k in /*) ;; *) exit 0 ;; esac\n"
    "[ -f \"$k/bin/{h}\" ] && [ ! -L \"$k/bin/{h}\" ] && [ -O \"$k/bin/{h}\" ] || exit 0\n"
    "[ ! -e \"$k/.orphaned_at\" ] || exit 0\n"
    "cd -P -- \"$p\" || exit 0\n"
    "exec /bin/sh \"$k/bin/{h}\" dashboard --service\n".replace("{h}", brand.HANDLE),
)

# Why a service's server did not serve: the fixed code it leaves in `.ledger/run/refused`, and its sentence.
OFF = "off"
NO_RUN = "no-run"
RUNNING = "running"
TAKEN = "taken"
NO_FREE = "no-free-port"
NO_PORT = "no-port"
STARTS = "too-many-starts"
ORPHAN = "kit-uninstalled"
SHARED = "shared-machine"
REFUSALS = {
    OFF: "the kit is not turned on in this folder on this machine",
    NO_RUN: "it could not write its files in .ledger/run/",
    RUNNING: "another dashboard was already running for this project",
    TAKEN: "its port was taken by another program",
    NO_FREE: "no free port was found",
    NO_PORT: "no fixed port is chosen here (`%s local set dashboard.port=pick`)" % brand.HANDLE,
    STARTS: "it stopped after 5 starts within 10 minutes",
    ORPHAN: "the kit's folder it ran from was uninstalled or updated away",
    SHARED: "this machine has other accounts, or they could not be counted, and shared_ok is not on (`%s doctor`)"
            % brand.HANDLE,
}
REFUSED_LINE = "The always-on dashboard is not serving: %s."

# What `follow` returns: fixed words the desk can say.
FOLLOW_NONE = "none"
FOLLOW_SAME = "same"
FOLLOW_MOVED = "moved"
FOLLOW_LEFT = "left"
FOLLOW_NOT_STARTED = "moved-not-started"

# What a kick-start returns.
KICKED = "kicked"
DISABLED = "disabled"
KICK_FAILED = "failed"

# Fixed lines the tool prints.
H = brand.HANDLE
INSTALLED = ("The always-on dashboard is installed and serving at http://127.0.0.1:%d/; it starts at each login and "
             "again after a crash. `" + H + " dashboard` opens it.")
NOTICE = "macOS may show a \"Background Items Added\" notice for it; that is this service."
NOT_MAC = ("On Linux the kit installs no service. Put this one command under your own service manager, started at "
           "login and again after an exit that is not 0; the kit has not run it here:")
NOT_HERE = "The kit installs a login service on macOS only."
NEEDS_ON = "Nothing was installed: the kit is not turned on in this folder. Run `%s init` here." % H
NEEDS_PORT = ("Nothing was installed: the always-on dashboard needs a fixed port. Run `%s local set "
              "dashboard.port=pick` first." % H)
STOP_FIRST = "Nothing was installed: a dashboard is running for this project; run `%s dashboard stop` first." % H
BAD_PATH = "Nothing was installed: the project's path holds a control character, which a service file cannot carry."
NOT_OURS = ("Nothing was changed: %s is not a service file the kit wrote for this folder, so the kit leaves it "
            "alone.")
FAILED = "The always-on dashboard did not start within %d seconds, so it was taken out again." % READY_SECONDS
FAILED_WHY = "It said: %s."
FAILED_LOAD = "launchctl did not load the service, so it was taken out again."
PRIVACY = ("If the project is under Documents, Desktop, Downloads or iCloud Drive, or on an external or network "
           "volume, macOS may ask whether the service may read it: if macOS asked, allow it and run install again.")
DRY = "A dry run: nothing was written or run. Install would write these two files and run these commands:"
REMOVED = "The always-on dashboard is removed: its service file and its pointer are deleted, and it is unloaded."
NOTHING = "No always-on dashboard is installed for this folder."
STILL_RUNNING = "The service is unloaded, but its process had not ended within %d seconds." % GONE_SECONDS

STATUS_ABSENT = "service: not installed for this folder"
STATUS_FOREIGN = "service: %s is there but is not a file the kit wrote for this folder"
STATUS_INSTALLED = "service: installed (%s)"
STATUS_LOADED = "service: loaded, %s"
STATUS_NOT_LOADED = "service: not loaded; it starts at the next login, or with `%s dashboard`" % H
STATUS_DISABLED = "service: turned off in the system's Login Items, so it does not start"
STATUS_SERVING = "service: serving on port %d"
STATUS_NOT_SERVING = "service: not serving"
STATUS_KIT = "service: runs the kit in %s"
STATUS_NO_KIT = "service: its pointer is missing, so it exits at once"


def home() -> Path:
    return Path(os.path.expanduser("~"))


def agents_dir() -> Path:
    return home() / "Library" / "LaunchAgents"


def pointers_dir() -> Path:
    return home() / "Library" / "Application Support" / brand.HANDLE / "services"


def label(root: os.PathLike) -> str:
    """The service's name, derived from the folder's real path: never stored, never read back."""
    real = os.path.realpath(os.fspath(root))
    return LABEL_PREFIX + hashlib.sha256(real.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def good_label(text: object) -> bool:
    return isinstance(text, str) and _LABEL.fullmatch(text) is not None


def plist_path(name: str) -> Path:
    if not good_label(name):
        raise ValueError("label")
    return agents_dir() / (name + ".plist")


def pointer_path(name: str) -> Path:
    if not good_label(name):
        raise ValueError("label")
    return pointers_dir() / name


def domain() -> str:
    return "gui/%d" % os.getuid()


def _plain_path(text: str) -> bool:
    """True for a path a service file can carry: no control character other than a tab or a newline."""
    return not any((ord(c) < 32 and c not in "\t\n") or ord(c) == 127 for c in text)


def content(root: os.PathLike, line: str = LINES[-1]) -> dict:
    """What the service file holds for this folder."""
    real = os.path.realpath(os.fspath(root))
    if not _plain_path(real):
        raise ValueError("path")
    name = label(real)
    return {
        "Label": name,
        "ProgramArguments": [SHELL, "-c", line, ARG0, real, str(pointer_path(name))],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": THROTTLE,
        "ProcessType": "Background",
    }


def plist_bytes(root: os.PathLike) -> bytes:
    return plistlib.dumps(content(root), fmt=plistlib.FMT_XML, sort_keys=True)


def is_ours(root: os.PathLike, data: bytes) -> bool:
    """True when a service file's parsed content is what the kit writes for this folder with any line it shipped."""
    try:
        found = plistlib.loads(data)
    except Exception:
        return False
    try:
        return any(found == content(root, line) for line in LINES)
    except ValueError:
        return False


def _read_plain(path: Path, limit: int) -> Optional[bytes]:
    """A plain file of the user's, never through a link; None otherwise."""
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            return None
        return paths.read_fd(fd, limit)
    finally:
        os.close(fd)


def _make_dir(path: Path) -> None:
    """Make a folder of the user's, 0700, with its missing parents; refuse one that is a link."""
    missing = []
    here = path
    while not os.path.lexists(str(here)):
        missing.append(here)
        here = here.parent
    for folder in reversed(missing):
        os.mkdir(str(folder), paths.DIR_MODE)
    if not paths.plain_dir(path):
        raise OSError("not a folder of the user's")


def _write_file(path: Path, data: bytes) -> None:
    """Replace a file in one step, mode 0600, never through a link."""
    _make_dir(path.parent)
    temp = path.parent / ("." + path.name + ".new")
    try:
        os.unlink(str(temp))
    except FileNotFoundError:
        pass
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                 paths.FILE_MODE)
    try:
        os.fchmod(fd, paths.FILE_MODE)
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)
    os.replace(str(temp), str(path))


def _unlink_plain(path: Path) -> bool:
    try:
        info = os.lstat(str(path))
    except OSError:
        return False
    if stat.S_ISDIR(info.st_mode):
        return False
    try:
        os.unlink(str(path))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- the pointer

def write_pointer(name: str, kit: os.PathLike) -> None:
    """Name the kit's folder the service runs: one line, an absolute path without a newline. Raises ValueError."""
    text = os.fspath(kit)
    if not os.path.isabs(text) or "\n" in text or "\r" in text or "\x00" in text:
        raise ValueError("kit path")
    _write_file(pointer_path(name), (text + "\n").encode("utf-8", "surrogateescape"))


def read_pointer(name: str) -> Optional[str]:
    """The kit's folder the pointer names, or None when it is missing or not one absolute line."""
    data = _read_plain(pointer_path(name), POINTER_MAX)
    if data is None or len(data) > POINTER_MAX:
        return None
    text = data.decode("utf-8", "surrogateescape").split("\n")[0]
    return text if os.path.isabs(text) else None


# ---------------------------------------------------------------- launchctl

def _launchctl(args: List[str], seconds: float = LAUNCHCTL_SECONDS) -> Tuple[int, str]:
    try:
        done = subprocess.run([LAUNCHCTL] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=seconds)
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def loaded(name: str) -> Optional[str]:
    """The service's state as launchctl prints it ("running" or "not running"), or None when it is not loaded."""
    code, said = _launchctl(["print", "%s/%s" % (domain(), name)])
    if code != 0:
        return None
    found = re.search(r"^\s*state = (.+)$", said, re.M)
    return found.group(1).strip() if found else "loaded"


def disabled(name: str) -> bool:
    """True when the service is switched off in the system's Login Items."""
    code, said = _launchctl(["print-disabled", domain()])
    if code != 0:
        return False
    for line in said.splitlines():
        found = re.match(r'\s*"([^"]+)"\s*=>\s*(\S+)', line)
        if found and found.group(1) == name:
            return found.group(2) in ("disabled", "true")
    return False


def kickstart(root: os.PathLike, explain: bool = True) -> str:
    """Start this folder's service now, KICK_SECONDS at most; KICKED, or with `explain` DISABLED (switched off in
    Login Items) or KICK_FAILED, and without it KICK_FAILED."""
    name = label(root)
    code, _ = _launchctl(["kickstart", "%s/%s" % (domain(), name)], KICK_SECONDS)
    if code == 0:
        return KICKED
    return DISABLED if explain and disabled(name) else KICK_FAILED


# ---------------------------------------------------------------- the run files

def _run(root: os.PathLike, make: bool = False) -> Optional[int]:
    return paths.open_run(root, make)


def running(root: os.PathLike) -> bool:
    """True while a dashboard of this project holds its port file's lock."""
    run = _run(root)
    if run is None:
        return False
    try:
        return paths.held(run, paths.RUN_PORT)
    finally:
        os.close(run)


def ready_port(root: os.PathLike) -> Optional[int]:
    """The port in `.ledger/run/ready` while the process that wrote it holds the port file's lock; None otherwise."""
    run = _run(root)
    if run is None:
        return None
    try:
        if not paths.held(run, paths.RUN_PORT):
            return None
        try:
            data = paths.read_in(run, paths.RUN_READY, 64)
        except paths.Refused:
            return None
    finally:
        os.close(run)
    parts = (data or b"").decode("ascii", "replace").split()
    return int(parts[1]) if len(parts) == 2 and parts[1].isdigit() else None


def refused_code(root: os.PathLike) -> Optional[str]:
    """The fixed code a service's server left when it refused, when it is one the kit knows."""
    run = _run(root)
    if run is None:
        return None
    try:
        data = paths.read_in(run, paths.RUN_REFUSED, 64)
    except paths.Refused:
        return None
    finally:
        os.close(run)
    code = (data or b"").decode("ascii", "replace").strip()
    return code if code in REFUSALS else None


def refused_line(root: os.PathLike) -> Optional[str]:
    code = refused_code(root)
    return REFUSED_LINE % REFUSALS[code] if code else None


def clear_run(root: os.PathLike, *names: str) -> None:
    run = _run(root)
    if run is None:
        return
    try:
        for name in names:
            paths.drop(run, name)
    finally:
        os.close(run)


def request(root: os.PathLike, name: str) -> bool:
    """Leave a request file of a fixed name in `.ledger/run/`, never through a link; True when it was left."""
    run = _run(root, make=True)
    if run is None:
        return False
    try:
        paths.write_new(run, name, "")
        return True
    except (OSError, paths.Refused):
        return False
    finally:
        os.close(run)


def wait(test: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while True:
        if test():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(POLL)


# ---------------------------------------------------------------- what is installed

def installed(root: os.PathLike) -> bool:
    """True when this folder's service file is there and is the kit's."""
    if sys.platform != "darwin":
        return False
    try:
        data = _read_plain(plist_path(label(root)), PLIST_MAX)
    except ValueError:
        return False
    return data is not None and is_ours(root, data)


def plist_there(root: os.PathLike) -> bool:
    """True when anything stands at this folder's service file's path."""
    return os.path.lexists(str(plist_path(label(root))))


def kit_version(kit: os.PathLike) -> Optional[release.Version]:
    """The version a kit's folder carries in its plugin.json, or None."""
    data = _read_plain(Path(kit).joinpath(*PLUGIN_JSON), 65536)
    try:
        value = json.loads((data or b"").decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return release.parse(value.get("version")) if isinstance(value, dict) else None


def orphaned(kit: os.PathLike) -> bool:
    """True when Claude Code marked the kit's folder as updated away or uninstalled."""
    return os.path.lexists(os.path.join(os.fspath(kit), ORPHANED))


def _in_cache(folder: Path) -> bool:
    """True for a version folder of an installed plugin: `<...>/cache/<marketplace>/<plugin>/<version>`."""
    return len(folder.parts) > 4 and folder.parent.parent.parent.name == "cache"


def follow(root: os.PathLike, own_kit: os.PathLike) -> str:
    """At a session's start: move this project's pointer forward to the hook's own kit where that is safe, ask the
    running server to restart, and start the service. Returns a FOLLOW_ word; never raises."""
    try:
        if sys.platform != "darwin":
            return FOLLOW_NONE
        name = label(root)
        pointed = read_pointer(name)
        if pointed is None:
            return FOLLOW_NONE
        own = Path(os.path.realpath(os.fspath(own_kit)))
        there = Path(pointed)
        if own == there or os.path.realpath(pointed) == str(own):
            return FOLLOW_SAME
        if not (_in_cache(own) and own.parent == there.parent):
            return FOLLOW_LEFT
        newer = kit_version(own)
        before = kit_version(there) if os.path.isdir(pointed) else None
        gone = not os.path.isdir(pointed) or orphaned(there)
        if newer is None or orphaned(own) or (before is not None and newer < before):
            return FOLLOW_LEFT
        if not (gone or (before is not None and newer > before)):
            return FOLLOW_LEFT
        write_pointer(name, own)
        request(root, paths.RUN_RESTART)
        return FOLLOW_MOVED if kickstart(root, explain=False) == KICKED else FOLLOW_NOT_STARTED
    except Exception:
        return FOLLOW_NONE


# ---------------------------------------------------------------- install, remove, status

def _linux_command(root: Path) -> str:
    kit = paths.plugin_root() / "bin" / brand.HANDLE
    return "cd %s && exec %s dashboard --service" % (shlex.quote(str(root)), shlex.quote(str(kit)))


def _hint(root: Path) -> bool:
    real = str(root)
    under = [home() / name for name in ("Documents", "Desktop", "Downloads")]
    under.append(home() / "Library" / "Mobile Documents")
    return real.startswith("/Volumes/") or any(real == str(f) or real.startswith(str(f) + "/") for f in under)


def check(root: Path) -> Optional[str]:
    """Why the service cannot be installed for this folder now, or None."""
    local = config.load_local(root)
    if not local.enabled:
        return NEEDS_ON
    if config.PORT not in local.choices:
        return NEEDS_PORT
    settled = config.settle(local.choices, {}, accounts.count().others, False)
    if settled.refused:
        return settled.refused
    if running(root) and not installed(root):
        return STOP_FIRST
    return None


def install(root: os.PathLike, dry_run: bool = False) -> Tuple[List[str], bool]:
    """Install and load this folder's service, and prove that it serves; the lines to say and whether it did."""
    root = Path(os.path.realpath(os.fspath(root)))
    if sys.platform.startswith("linux"):
        return [NOT_MAC, "    " + _linux_command(root)], True
    if sys.platform != "darwin":
        return [NOT_HERE], False
    why = check(root)
    if why:
        return [why], False
    name = label(root)
    try:
        data = plist_bytes(root)
    except ValueError:
        return [BAD_PATH], False
    target, pointer = plist_path(name), pointer_path(name)
    existing = _read_plain(target, PLIST_MAX)
    if os.path.lexists(str(target)) and (existing is None or not is_ours(root, existing)):
        return [NOT_OURS % target], False
    kit = str(paths.plugin_root())
    if dry_run:
        return [DRY, "  %s:" % target] + ["    " + line for line in data.decode("utf-8").splitlines()] + [
            "  %s:" % pointer, "    " + kit,
            "  %s bootout %s/%s" % (LAUNCHCTL, domain(), name),
            "  %s bootstrap %s %s" % (LAUNCHCTL, domain(), target)], True
    write_pointer(name, kit)
    _write_file(target, data)
    _launchctl(["bootout", "%s/%s" % (domain(), name)])
    wait(lambda: not running(root), GONE_SECONDS)
    clear_run(root, paths.RUN_READY, paths.RUN_REFUSED, paths.RUN_STARTS, paths.RUN_RESTART)
    code, _ = _launchctl(["bootstrap", domain(), str(target)])
    port = None
    if code == 0:
        wait(lambda: ready_port(root) is not None or refused_code(root) is not None, READY_SECONDS)
        port = ready_port(root)
    if port is not None:
        return [INSTALLED % port, NOTICE], True
    why = refused_code(root)
    _take_out(root, name)
    out = [FAILED if code == 0 else FAILED_LOAD]
    if why:
        out.append(FAILED_WHY % REFUSALS[why])
    if _hint(root):
        out.append(PRIVACY)
    return out, False


def _take_out(root: Path, name: str) -> bool:
    """Unload, wait for the process to go, and delete the service file and the pointer; True when it went in time."""
    _launchctl(["bootout", "%s/%s" % (domain(), name)])
    gone = wait(lambda: not running(root), GONE_SECONDS)
    _unlink_plain(plist_path(name))
    _unlink_plain(pointer_path(name))
    for folder in (pointers_dir(), pointers_dir().parent):
        try:
            os.rmdir(str(folder))
        except OSError:
            break
    return gone


def remove(root: os.PathLike, dry_run: bool = False) -> Tuple[List[str], bool]:
    """Unload and delete this folder's service, only while its file is the kit's; the lines and whether it was
    removed or absent."""
    root = Path(os.path.realpath(os.fspath(root)))
    if sys.platform != "darwin":
        return [NOTHING], True
    name = label(root)
    target = plist_path(name)
    if not os.path.lexists(str(target)):
        if os.path.lexists(str(pointer_path(name))) and not dry_run:
            _take_out(root, name)
        return [NOTHING], True
    data = _read_plain(target, PLIST_MAX)
    if data is None or not is_ours(root, data):
        return [NOT_OURS % target], False
    if dry_run:
        return ["Would remove the always-on dashboard: %s and %s." % (target, pointer_path(name))], True
    gone = _take_out(root, name)
    return [REMOVED] + ([] if gone else [STILL_RUNNING]), True


def status(root: os.PathLike) -> List[str]:
    """What `service status`, `doctor` and the desk say of this folder's service."""
    root = Path(os.path.realpath(os.fspath(root)))
    if sys.platform != "darwin":
        return [STATUS_ABSENT]
    name = label(root)
    target = plist_path(name)
    if not os.path.lexists(str(target)):
        return [STATUS_ABSENT]
    data = _read_plain(target, PLIST_MAX)
    if data is None or not is_ours(root, data):
        return [STATUS_FOREIGN % target]
    out = [STATUS_INSTALLED % target]
    state = loaded(name)
    out.append(STATUS_LOADED % state if state else STATUS_NOT_LOADED)
    if disabled(name):
        out.append(STATUS_DISABLED)
    port = ready_port(root)
    out.append(STATUS_SERVING % port if port else STATUS_NOT_SERVING)
    said = refused_line(root)
    if said and not port:
        out.append("service: " + said[0].lower() + said[1:])
    kit = read_pointer(name)
    out.append(STATUS_KIT % kit if kit else STATUS_NO_KIT)
    return out


def orphans() -> List[Tuple[str, Path, Path]]:
    """Every service file of the kit whose project folder is gone: its label, its file and its pointer."""
    if sys.platform != "darwin":
        return []
    try:
        names = sorted(os.listdir(str(agents_dir())))
    except OSError:
        return []
    found = []
    for entry in names:
        name = entry[:-len(".plist")] if entry.endswith(".plist") else ""
        if not good_label(name):
            continue
        data = _read_plain(agents_dir() / entry, PLIST_MAX)
        try:
            args = plistlib.loads(data or b"").get("ProgramArguments")
        except Exception:
            continue
        project = args[4] if isinstance(args, list) and len(args) > 4 and isinstance(args[4], str) else None
        if project is None or not os.path.isdir(os.path.join(project, paths.LEDGER)):
            found.append((name, agents_dir() / entry, pointer_path(name)))
    return found


def by_hand(name: str, plist: Path, pointer: Path) -> List[str]:
    """The two lines that remove a service by hand."""
    return ["%s bootout %s/%s" % (LAUNCHCTL, domain(), name),
            "rm -f %s %s" % (shlex.quote(str(plist)), shlex.quote(str(pointer)))]
