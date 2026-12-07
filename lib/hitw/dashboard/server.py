"""The dashboard's server: on the loopback addresses only (127.0.0.1 and ::1), a signed-in page, the project's state as
JSON, and the Markdown files and pictures of the listed folders. `serve(project_root, port, open_browser, service)`
runs until it is stopped."""
from __future__ import annotations

import errno
import fcntl
import hmac
import json
import os
import re
import secrets
import select
import socket
import stat
import subprocess
import sys
import threading
import time
import unicodedata
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qsl

from .. import accounts, asks, brand, config, fold, paths, refs, service, sessions, settings, store
from . import prefs, signin, state

ADDRESS = "127.0.0.1"
ADDRESS6 = "::1"
PORT_LOW = 49152
PORT_HIGH = 65535
PORT_TRIES = 50
LAUNCH_SECONDS = 60
BODY_MAX = 16 * 1024
LINE_MAX = 4096
HEAD_MAX = 16 * 1024
HEAD_SECONDS = 2
BODY_SECONDS = 3
SOCKET_SECONDS = 5
MAX_CONNECTIONS = 32
MAX_WAITING = 128
STATIC_MAX = 1048576
POLL_SECONDS = 1.0
# How often a service's server looks at its own kit's folder for Claude Code's mark of an uninstalled version.
KIT_CHECK_SECONDS = 60.0
# A service's server stops for good after this many starts within this many seconds.
STARTS_MAX = 5
STARTS_SECONDS = 600
PICK_TRIES = 50
MAC_OPENER = "/usr/bin/open"
LINUX_OPENER = "/usr/bin/xdg-open"
OPEN_SECONDS = 10

PORT_FILE = paths.RUN_PORT
LAUNCH_FILE = paths.RUN_LAUNCH
STOP_FILE = paths.RUN_STOP
# The files the server removes when it stops.
OWN_FILES = (PORT_FILE, LAUNCH_FILE, STOP_FILE, paths.RUN_READY, paths.RUN_OPEN, paths.RUN_SIGNOUT)
STATIC = Path(__file__).resolve().parent / "static"

POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
          "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
HEADERS = (
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", POLICY),
    ("X-DNS-Prefetch-Control", "off"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
)
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
JSON_TYPE = "application/json; charset=utf-8"
JSON_BODIES = ("application/json", "application/json; charset=utf-8", "application/json;charset=utf-8")

# Every refusal: its fixed code and its status. The body is {"ok": false, "error": <code>} and nothing else.
NOT_SIGNED_IN = "not-signed-in"
BAD_HOST = "bad-host"
BAD_ORIGIN = "bad-origin"
NOT_FOUND = state.NOT_FOUND
BAD_METHOD = "bad-method"
TOO_LARGE = state.TOO_LARGE
BAD_REQUEST = state.BAD_REQUEST
UNKNOWN_ID = state.UNKNOWN_ID
NOT_ALLOWED = state.NOT_ALLOWED
PAUSED = "paused"
OFF = "off"
BUSY = "busy"
FAILED = "failed"
BAD_PREF = prefs.BAD_PREF
PREFS_FULL = prefs.PREFS_FULL
PREFS_NEWER = prefs.NEWER
# A session that holds an open decision or review is not archived.
HAS_OPEN_QUESTION = "has-open-question"
ERRORS = {
    NOT_SIGNED_IN: 401, BAD_HOST: 403, BAD_ORIGIN: 403, NOT_FOUND: 404, BAD_METHOD: 405, TOO_LARGE: 413,
    BAD_REQUEST: 400, UNKNOWN_ID: 404, NOT_ALLOWED: 403, PAUSED: 409, OFF: 409, BUSY: 503, FAILED: 500,
    BAD_PREF: 400, PREFS_FULL: 409, PREFS_NEWER: 409, HAS_OPEN_QUESTION: 409,
}

# What the server says in the person's terminal. Fixed lines.
OFF_LINE = "The dashboard did not start: the kit is not turned on in this folder. Run `%s init` here." % brand.HANDLE
RUNNING_LINE = "The dashboard did not start: one is already running for this project."
NO_PORT_LINE = "The dashboard did not start: no free port was found."
TAKEN_LINE = "The dashboard did not start: port %d is taken."
FIXED_LINE = ("A fixed port is weaker: a program that held it earlier may still act in your browser "
              "on that address.")
NO_RUN_LINE = "The dashboard did not start: it could not write its files in .ledger/run/."
TAKEN6_LINE = "The dashboard did not start: port %d is taken on ::1, where `localhost` may lead."
SHARED_START_LINE = ("This machine has %s and shared_ok is not on, so the dashboard starts on demand: a new port, "
                     "no remembered sign-in. `%s doctor` says why; `%s local set shared_ok=yes` accepts the risk.")
NO_SERVICE_PORT_LINE = "The dashboard did not start as a service: no fixed port is chosen here."
STARTED_LINE = ("The dashboard is at http://" + ADDRESS + ":%d/ until you press Ctrl-C or run `"
                + brand.HANDLE + " dashboard stop`.")
NO_KEY_LINE = ("This folder's turn-on holds no key, so the dashboard cannot write for you here: run `%s init` "
               "here to turn the kit on again." % brand.HANDLE)
OPEN_LINE = "To sign in, open this file in your browser within a minute: %s"
OPENED_LINE = "Your browser was asked to open the dashboard; the sign-in works once, within a minute."

# What a browser without the sign-in's cookie meets at the page's address: no script, no data.
SIGNED_OUT_PAGE = ("<!doctype html><html><head><meta charset=\"utf-8\"><title>%s</title></head><body><p>Not signed in. "
                   "In the project's folder, run <code>%s dashboard open</code>.</p></body></html>"
                   % (brand.NAME, brand.HANDLE))
NO_PAGE = ("<!doctype html><html><head><meta charset=\"utf-8\"><title>%s</title></head>"
           "<body><p>The dashboard's page is not installed yet.</p></body></html>") % brand.NAME
SIGNED_IN = ("<!doctype html><html><head><meta charset=\"utf-8\">"
             "<meta name=\"dashboard-token\" content=\"%s\" data-header=\"%s\">"
             "<meta name=\"dashboard-prefs\" content=\"%s\">"
             "<title>%s</title><script src=\"/static/auth.js\"></script></head>"
             "<body><p>Signing in.</p></body></html>")
LAUNCH = ("<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"referrer\" content=\"no-referrer\">"
          "<meta http-equiv=\"refresh\" content=\"0; url=%s\"><title>%s</title></head>"
          "<body><p><a href=\"%s\">Open the dashboard</a></p></body></html>")

# The answer to a browser's update check of a service worker's script: the worker removes itself.
UNREGISTER = b"self.registration.unregister();\n"
# What a browser that asks for /favicon.ico is given: the page's own small icon.
FAVICON = "icon-32.png"
NOTE_SEEN = "seen"
# Each read, and the query keys it takes.
READS = {
    "/api/state": set(), "/api/tasks": set(), "/api/task": {"id"}, "/api/ideas": set(), "/api/docs": set(),
    "/api/doc": {"path"}, "/api/asks": set(), "/api/ask": {"id"}, "/api/file": {"path", "k"},
    "/api/docsearch": {"q"}, "/api/prefs": set(),
}
# The reads the readers answer: their query's keys are theirs to check.
READER_READS = ("/api/session/log", "/api/session/files")
WRITES: Dict[str, Dict[str, type]] = {
    "/api/ask/answer": {"id": str, "text": str},
    "/api/ask/close": {"id": str, "text": str},
    "/api/session/name": {"session": str, "name": str},
    "/api/session/archive": {"session": str, "archived": bool},
    "/api/ask/defer": {"id": str, "hours": int},
    "/api/prefs": {"name": str, "value": str},
    "/api/settings": {"name": str, "value": str},
}
_STATIC_NAME = re.compile(r"[A-Za-z0-9-][A-Za-z0-9.-]{0,79}\.(?:html|js|css|svg|png)"
                          r"|fonts/[A-Za-z0-9-][A-Za-z0-9.-]{0,79}\.woff2")
_SHORT = re.compile(r"[0-9a-z]{8}(?:[0-9a-z]{4})?")
_ID_SHAPED = re.compile(r"[TtAa][0-9]+")
_LENGTH = re.compile(r"[0-9]{1,6}")


class _Refuse(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _TooLong(Exception):
    """A request's line or headers passed their cap."""


class _Capped:
    """A reader that refuses to give more than `left` bytes of lines: the headers' cap."""

    def __init__(self, raw, left: int):
        self.raw = raw
        self.left = left

    def readline(self, limit: int = -1) -> bytes:
        size = self.left + 1 if limit is None or limit < 0 else min(limit, self.left + 1)
        line = self.raw.readline(size)
        self.left -= len(line)
        if self.left < 0:
            raise _TooLong()
        return line

    def __getattr__(self, name: str):
        return getattr(self.raw, name)


# ---------------------------------------------------------------- the files in .ledger/run/

def _open_run(root: Path, make: bool) -> Optional[int]:
    """A descriptor on `.ledger/run/`, a real folder of the user's, made when asked; None otherwise."""
    return paths.open_run(root, make)


def _hold_port_file(run: int) -> Optional[int]:
    """The port file, opened and locked for the server's life; None while another server holds it.

    The file is never removed here: removing it would free a name another server still holds. Raises
    paths.Refused when the name is not a plain file of the user's.
    """
    for attempt in range(5):
        try:
            fd = paths.open_in(run, PORT_FILE, os.O_RDWR | os.O_CREAT)
            break
        except paths.Refused as why:
            if why.reason not in (paths.MISSING, paths.MANY_NAMES) or attempt == 4:
                raise
            time.sleep(0.01)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        named = os.stat(PORT_FILE, dir_fd=run, follow_symlinks=False)
        if named.st_ino == os.fstat(fd).st_ino:
            os.fchmod(fd, paths.FILE_MODE)
            return fd
    except OSError:
        pass
    os.close(fd)
    return None


def _write_run(run: int, name: str, text: str) -> None:
    """Write one of the server's own files, mode 0600, never through a link."""
    paths.write_new(run, name, text)


def _requested(run: int, name: str, since: float) -> bool:
    """True when a request file of that name, a plain file never followed, was left at or after `since` (seconds
    since the epoch)."""
    info = paths.present(run, name)
    return info is not None and stat.S_ISREG(info.st_mode) and info.st_mtime >= since - 1


def _count_start(run: int) -> bool:
    """Count this start of a service's server; False when it is one too many. A start that follows an asked-for
    restart is not counted."""
    at = int(time.time())
    try:
        data = paths.read_in(run, paths.RUN_STARTS, 4096)
    except paths.Refused:
        data = None
    times = [int(word) for word in (data or b"").decode("ascii", "replace").split() if word.isdigit()]
    times = [one for one in times if at - STARTS_SECONDS < one <= at]
    if paths.drop(run, paths.RUN_RESTARTED):
        return True
    times.append(at)
    try:
        paths.write_new(run, paths.RUN_STARTS, "".join("%d\n" % one for one in times[-(STARTS_MAX + 1):]))
    except (OSError, paths.Refused):
        pass
    return len(times) <= STARTS_MAX


def can_bind(port: int) -> bool:
    """True when the port can be bound on 127.0.0.1 and, where the machine has it, on ::1."""
    sockets = []
    try:
        for family, address in ((socket.AF_INET, ADDRESS), (socket.AF_INET6, ADDRESS6)):
            try:
                one = socket.socket(family, socket.SOCK_STREAM)
            except OSError:
                continue
            sockets.append(one)
            if family == socket.AF_INET6:
                one.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            try:
                one.bind((address, port))
            except OSError as error:
                if family == socket.AF_INET6 and error.errno != errno.EADDRINUSE:
                    continue
                return False
        return True
    finally:
        for one in sockets:
            one.close()


def pick_port() -> Optional[int]:
    """A port drawn at random from 20000 to 29999 that both loopback addresses can bind, or None."""
    for _ in range(PICK_TRIES):
        port = config.PICK_LOW + secrets.randbelow(config.PICK_HIGH - config.PICK_LOW + 1)
        if can_bind(port):
            return port
    return None


def shared_words(choices: Dict[str, object]) -> Optional[str]:
    """The other accounts as a phrase when a fixed port or a remembered sign-in is chosen, shared_ok is not, and the
    machine has others or they could not be counted; None when the choices stand."""
    if config.PORT not in choices and config.REMEMBER not in choices or choices.get(config.SHARED_OK) is True:
        return None
    others = accounts.count().others
    return None if others == 0 else config.accounts_words(others)


def opener() -> Optional[str]:
    """The system's own opener, by full path: macOS's, or Linux's where it exists; None elsewhere."""
    if sys.platform == "darwin":
        program = MAC_OPENER
    elif sys.platform.startswith("linux"):
        program = LINUX_OPENER
    else:
        return None
    return program if os.path.isfile(program) and os.access(program, os.X_OK) else None


def open_page(path: Path) -> bool:
    """Ask the system's opener to open a launch file, its link one argument and BROWSER not passed on; True when it
    said yes. Without an opener nothing runs and the caller prints the link."""
    program = opener()
    if program is None:
        return False
    env = {name: value for name, value in os.environ.items() if name != "BROWSER"}
    try:
        done = subprocess.run([program, path.as_uri()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, timeout=OPEN_SECONDS)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


# ---------------------------------------------------------------- the server

class _Taken(Exception):
    """The port is taken on ::1."""


class _Server(HTTPServer):
    """MAX_CONNECTIONS workers answer the accepted connections in the order they arrived; the rest wait their turn.
    It listens on 127.0.0.1, and on ::1 at the same port where the machine has that address."""

    # A restart on the same port binds while the last run's connections are still closing. Two servers never
    # listen on one port at once: the address of a socket that listens stays refused.
    allow_reuse_address = True
    request_queue_size = 64
    app: "Dashboard"

    def __init__(self, address, handler):
        super().__init__(address, handler)
        self.second: Optional[socket.socket] = None
        self.waiting: deque = deque()
        self.accepted: Dict[int, float] = {}
        self.turn = threading.Condition()
        self.closing = False
        try:
            self.second = self._bind_six(address[1])
        except BaseException:
            super().server_close()
            raise
        for _ in range(MAX_CONNECTIONS):
            threading.Thread(target=self._work, daemon=True).start()

    def _bind_six(self, port: int) -> Optional[socket.socket]:
        """A socket listening on ::1 at the port; None where the machine has no ::1. Raises _Taken."""
        try:
            six = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        except OSError:
            return None
        try:
            six.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            six.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            six.bind((ADDRESS6, port))
            six.listen(self.request_queue_size)
        except OSError as error:
            six.close()
            if error.errno == errno.EADDRINUSE:
                raise _Taken() from None
            return None
        return six

    def poll(self) -> None:
        """Accept what waits on either socket, waiting `timeout` seconds at most."""
        listening = [self.socket] + ([self.second] if self.second is not None else [])
        try:
            ready = select.select(listening, [], [], self.timeout)[0]
        except (OSError, ValueError):
            return
        for one in ready:
            try:
                request, client_address = one.accept()
            except OSError:
                continue
            self.process_request(request, client_address)

    def process_request(self, request, client_address) -> None:
        with self.turn:
            if len(self.waiting) >= MAX_WAITING:
                self.shutdown_request(request)
                return
            self.accepted[id(request)] = time.monotonic()
            self.waiting.append((request, client_address))
            self.turn.notify()

    def _work(self) -> None:
        while True:
            with self.turn:
                while not self.waiting and not self.closing:
                    self.turn.wait()
                if self.closing:
                    return
                request, client_address = self.waiting.popleft()
            try:
                self.finish_request(request, client_address)
            except Exception:
                self.handle_error(request, client_address)
            finally:
                with self.turn:
                    self.accepted.pop(id(request), None)
                self.shutdown_request(request)

    def server_close(self) -> None:
        if not hasattr(self, "turn"):
            super().server_close()
            return
        with self.turn:
            self.closing = True
            left = list(self.waiting)
            self.waiting.clear()
            self.turn.notify_all()
        for request, _ in left:
            self.shutdown_request(request)
        if self.second is not None:
            self.second.close()
        super().server_close()

    def handle_error(self, request, client_address) -> None:
        store.log(self.app.root, paths.DASHBOARD_LOG, "connection-error")


class Dashboard:
    """One running dashboard for one project. `start` binds and signs in; `run` answers until stopped."""

    def __init__(self, project_root: os.PathLike, port: Optional[int] = None, open_browser: bool = True,
                 as_service: bool = False):
        self.root = Path(project_root).resolve()
        self.wanted = port
        self.open_browser = open_browser
        self.as_service = as_service
        self.port = 0
        self.httpd: Optional[_Server] = None
        self.code = secrets.token_urlsafe(32)
        self.picture_key = secrets.token_urlsafe(32)
        self.started = time.monotonic()
        self.wall_started = time.time()
        self.code_at = self.started
        self.code_used = False
        self.signing = threading.Lock()
        self.stopping = threading.Event()
        self.launch_path: Optional[Path] = None
        self.launch_gone = False
        self.port_fd: Optional[int] = None
        self.choices: Dict[str, object] = {}
        self.remember = False
        self.key: Optional[bytes] = None
        # The signed-in browsers, oldest first, by the hashes of their cookie and token.
        self.browsers: List[signin.Browser] = []
        self.ready = False
        self.exit_code = 0

    # ------------------------------------------------------------ start and stop

    def _refuse_start(self, code: str, line: str) -> int:
        """A refusal at the start: under a service one log line and the code left in `.ledger/run/refused`, exit 0;
        otherwise the line, exit 1."""
        if not self.as_service:
            print(line)
            return 1
        store.log(self.root, paths.DASHBOARD_LOG, "refused-" + code)
        run = _open_run(self.root, make=True)
        if run is not None:
            try:
                _write_run(run, paths.RUN_REFUSED, code + "\n")
            except (OSError, paths.Refused):
                pass
            finally:
                os.close(run)
        return 0

    def start(self) -> int:
        """Check the gate, take a port, write the run files and sign in; 0 when it is ready to run (and 0 for a
        service's refusal, with `self.httpd` left None)."""
        gate = store.gate(self.root, check_git=True)
        if gate.state == store.OFF:
            return self._refuse_start(service.OFF, OFF_LINE)
        if gate.state == store.PAUSED and gate.sentence and not self.as_service:
            print(gate.sentence)
        local = config.load_local(self.root)
        self.choices = dict(local.choices)
        self.key = local.key
        shared = shared_words(self.choices)
        if shared is not None:
            if self.as_service:
                return self._refuse_start(service.SHARED, SHARED_START_LINE % (shared, brand.HANDLE, brand.HANDLE))
            store.log(self.root, paths.DASHBOARD_LOG, "shared-on-demand")
            print(SHARED_START_LINE % (shared, brand.HANDLE, brand.HANDLE))
            for name in (config.PORT, config.REMEMBER):
                self.choices.pop(name, None)
        run = _open_run(self.root, make=True)
        if run is None:
            return self._refuse_start(service.NO_RUN, NO_RUN_LINE)
        try:
            if self.as_service and not _count_start(run):
                os.close(run)
                run = None
                return self._refuse_start(service.STARTS, NO_RUN_LINE)
            try:
                self.port_fd = _hold_port_file(run)
            except paths.Refused:
                return self._refuse_start(service.NO_RUN, NO_RUN_LINE)
            if self.port_fd is None:
                return self._refuse_start(service.RUNNING, RUNNING_LINE)
            chosen = self.choices.get(config.PORT)
            wanted = self.wanted or (chosen if isinstance(chosen, int) else None)
            if self.as_service and not isinstance(chosen, int):
                self._release()
                return self._refuse_start(service.NO_PORT, NO_SERVICE_PORT_LINE)
            if wanted:
                if not self.as_service:
                    print(FIXED_LINE)
                ports = [wanted]
            else:
                ports = [PORT_LOW + secrets.randbelow(PORT_HIGH - PORT_LOW + 1) for _ in range(PORT_TRIES)]
            taken6 = False
            for port in ports:
                try:
                    self.httpd = _Server((ADDRESS, port), _Handler)
                except _Taken:
                    taken6 = True
                    continue
                except OSError:
                    continue
                self.port = port
                break
            if self.httpd is None:
                self._release()
                if not wanted:
                    return self._refuse_start(service.NO_FREE, NO_PORT_LINE)
                return self._refuse_start(service.TAKEN, (TAKEN6_LINE if taken6 else TAKEN_LINE) % wanted)
            if self.httpd.second is None:
                store.log(self.root, paths.DASHBOARD_LOG, "no-ipv6-loopback")
            self.httpd.app = self
            self.httpd.timeout = POLL_SECONDS / 2
            self.remember = bool(wanted and self.choices.get(config.REMEMBER) is True and self.key)
            if self.remember:
                self.browsers = signin.read(self.root, self.key, self.port)
            try:
                for name in (STOP_FILE, LAUNCH_FILE, paths.RUN_RESTART, paths.RUN_OPEN, paths.RUN_SIGNOUT,
                             paths.RUN_READY, paths.RUN_REFUSED):
                    paths.drop(run, name)
                os.ftruncate(self.port_fd, 0)
                os.pwrite(self.port_fd, ("%d\n" % self.port).encode("ascii"), 0)
                self._new_launch(run)
                self._note_choices(run)
            except (OSError, paths.Refused):
                self.httpd.server_close()
                self.httpd = None
                self._release()
                return self._refuse_start(service.NO_RUN, NO_RUN_LINE)
        finally:
            if run is not None:
                os.close(run)
        self.started = time.monotonic()
        self.code_at = self.started
        self.wall_started = time.time()
        store.log(self.root, paths.DASHBOARD_LOG, "started")
        self._start_readers()
        if self.as_service:
            return 0
        print(STARTED_LINE % self.port)
        if not _has_key(self.root):
            print(NO_KEY_LINE)
        if self.open_browser and open_page(self.launch_path):
            print(OPENED_LINE)
        else:
            print(OPEN_LINE % self.launch_path)
        sys.stdout.flush()
        return 0

    def _new_launch(self, run: int) -> None:
        """A fresh one-time code, and the launch file that carries it."""
        self.code = secrets.token_urlsafe(32)
        self.code_used = False
        self.code_at = time.monotonic()
        address = "http://%s:%d/auth?code=%s" % (ADDRESS, self.port, self.code)
        _write_run(run, LAUNCH_FILE, LAUNCH % (address, brand.NAME, address))
        self.launch_path = self.root / paths.LEDGER / paths.RUN / LAUNCH_FILE
        self.launch_gone = False

    def _note_choices(self, run: int) -> None:
        """One log line when the choices differ from those of the last start; then keep these."""
        now = json.dumps(self.choices, sort_keys=True)
        try:
            before = paths.read_in(run, paths.RUN_CHOICES, 4096)
        except paths.Refused:
            before = None
        if (before is None and self.choices) or (before is not None and before.decode("utf-8", "replace") != now):
            store.log(self.root, paths.DASHBOARD_LOG, "choices-changed")
        _write_run(run, paths.RUN_CHOICES, now)

    def _start_readers(self) -> None:
        try:
            from . import readers
            readers.start(self.root, dict(self.choices))
        except Exception as error:
            store.log_error(self.root, paths.DASHBOARD_LOG, error, "readers-failed")

    def _release(self) -> None:
        if self.port_fd is not None:
            os.close(self.port_fd)
            self.port_fd = None

    def drop_launch(self) -> None:
        """Remove the launch file, once: at the first sign-in, or when its minute has passed."""
        if self.launch_gone:
            return
        self.launch_gone = True
        run = _open_run(self.root, make=False)
        if run is not None:
            try:
                os.unlink(LAUNCH_FILE, dir_fd=run)
            except OSError:
                pass
            finally:
                os.close(run)

    def run(self) -> int:
        """Answer requests until `.ledger/run/stop` appears or the process is interrupted; the exit code."""
        checked = 0.0
        kit_checked = time.monotonic()
        try:
            while not self.stopping.is_set():
                self.httpd.poll()
                if not self.ready:
                    self._mark_ready()
                if time.monotonic() - checked >= POLL_SECONDS:
                    checked = time.monotonic()
                    if checked - self.code_at > LAUNCH_SECONDS:
                        self.drop_launch()
                    if self._requests():
                        break
                if self.as_service and time.monotonic() - kit_checked >= KIT_CHECK_SECONDS:
                    kit_checked = time.monotonic()
                    if self._kit_gone():
                        break
        except KeyboardInterrupt:
            pass
        finally:
            self.close()
        return self.exit_code

    def _mark_ready(self) -> None:
        run = _open_run(self.root, make=False)
        if run is None:
            return
        try:
            _write_run(run, paths.RUN_READY, "%d %d\n" % (os.getpid(), self.port))
            self.ready = True
        except (OSError, paths.Refused):
            pass
        finally:
            os.close(run)

    def _requests(self) -> bool:
        """Answer the request files of `.ledger/run/`; True when the server is to stop."""
        run = _open_run(self.root, make=False)
        if run is None:
            return False
        try:
            if paths.present(run, STOP_FILE) is not None:
                return True
            if self.as_service and _requested(run, paths.RUN_RESTART, self.wall_started):
                paths.drop(run, paths.RUN_RESTART)
                self._restart(run)
                return True
            if paths.present(run, paths.RUN_OPEN) is not None:
                paths.drop(run, paths.RUN_OPEN)
                with self.signing:
                    self._new_launch(run)
                store.log(self.root, paths.DASHBOARD_LOG, "launch-anew")
            if paths.present(run, paths.RUN_SIGNOUT) is not None:
                self.sign_out_all()
                paths.drop(run, paths.RUN_SIGNOUT)
        except (OSError, paths.Refused):
            pass
        finally:
            os.close(run)
        return False

    def _restart(self, run: int) -> None:
        """Leave the mark that keeps the next start out of the count, and exit with the restart code."""
        try:
            _write_run(run, paths.RUN_RESTARTED, "")
        except (OSError, paths.Refused):
            pass
        store.log(self.root, paths.DASHBOARD_LOG, "restart")
        self.exit_code = service.RESTART_CODE

    def _kit_gone(self) -> bool:
        """True when Claude Code marked the kit this server runs from as uninstalled: exit 0, or restart when the
        pointer already names another folder."""
        kit = paths.plugin_root()
        if not service.orphaned(kit):
            return False
        pointed = service.read_pointer(service.label(self.root))
        run = _open_run(self.root, make=False)
        if run is not None:
            try:
                if pointed and os.path.realpath(pointed) != str(kit):
                    self._restart(run)
                else:
                    _write_run(run, paths.RUN_REFUSED, service.ORPHAN + "\n")
                    store.log(self.root, paths.DASHBOARD_LOG, "refused-" + service.ORPHAN)
            except (OSError, paths.Refused):
                pass
            finally:
                os.close(run)
        return True

    def close(self) -> None:
        """Stop listening and remove the server's own files, and nothing else."""
        if self.httpd is not None:
            self.httpd.server_close()
        run = _open_run(self.root, make=False)
        if run is not None:
            try:
                for name in OWN_FILES:
                    paths.drop(run, name)
            finally:
                os.close(run)
        self._release()
        store.log(self.root, paths.DASHBOARD_LOG, "stopped")

    # ------------------------------------------------------------ who may ask

    def hosts(self) -> Tuple[str, str]:
        return ("%s:%d" % (ADDRESS, self.port), "localhost:%d" % self.port)

    def origins(self) -> Tuple[str, str]:
        return tuple("http://" + host for host in self.hosts())

    def cookie_name(self) -> str:
        return "%s-%d" % (brand.HANDLE, self.port)

    def sign_in(self, code: str) -> Optional[Tuple[str, str, Optional[int]]]:
        """Once per launch code, within LAUNCH_SECONDS of it: a new browser's cookie, token and end (None while the
        sign-in lasts as long as the server). The fifth browser drops the oldest."""
        with self.signing:
            fresh = not self.code_used and time.monotonic() - self.code_at <= LAUNCH_SECONDS
            if not (fresh and _same(code, self.code)):
                return None
            self.code_used = True
            cookie, token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            ends = int(signin.now()) + signin.SECONDS if self.remember else None
            self.browsers.append(signin.Browser(signin.digest(cookie), signin.digest(token), ends))
            self.browsers = self.browsers[-signin.MOST:]
            self._keep()
        return cookie, token, ends

    def sign_out_all(self) -> None:
        with self.signing:
            self.browsers = []
            if self.remember:
                signin.delete(self.root)
        store.log(self.root, paths.DASHBOARD_LOG, "signed-out")

    def _keep(self) -> None:
        """Write the remembered browsers, when the choice is on; a failure costs only the remembering."""
        if not self.remember:
            return
        try:
            signin.write(self.root, self.key, self.port, self.browsers)
        except Exception as error:
            store.log_error(self.root, paths.DASHBOARD_LOG, error, "signin-not-kept")

    def browser(self, cookies: List[str]) -> Optional[signin.Browser]:
        """The signed-in browser whose cookie one of these is, while its time lasts."""
        at = signin.now()
        with self.signing:
            for value in cookies:
                for one in self.browsers:
                    if one.live(at) and signin.same(value, one.cookie):
                        return one
        return None


def _same(given: Optional[str], secret: str) -> bool:
    if not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(given.encode("utf-8", "surrogateescape"), secret.encode("ascii"))


class _Handler(BaseHTTPRequestHandler):
    """One request: the host, the sign-in, then the route. Every answer carries the same four headers."""

    server_version = brand.HANDLE
    sys_version = ""
    timeout = SOCKET_SECONDS
    protocol_version = "HTTP/1.0"
    server: _Server

    def setup(self) -> None:
        super().setup()
        self.expired = False
        with self.server.turn:
            accepted = self.server.accepted.get(id(self.request), time.monotonic())
        self.deadline: Optional[threading.Timer] = None
        self._until(max(0.1, accepted + HEAD_SECONDS - time.monotonic()))

    def _until(self, seconds: float) -> None:
        """Shut the connection if reading is not done within `seconds`; the handler's own work is never cut."""
        self._done_reading()
        self.deadline = threading.Timer(seconds, self._expire)
        self.deadline.daemon = True
        self.deadline.start()

    def _done_reading(self) -> None:
        if self.deadline is not None:
            self.deadline.cancel()
            self.deadline = None

    def _expire(self) -> None:
        self.expired = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def finish(self) -> None:
        self._done_reading()
        super().finish()

    # ------------------------------------------------------------ reading the request, with caps

    def handle_one_request(self) -> None:
        self.command, self.requestline, self.request_version = None, "", "HTTP/1.0"
        try:
            self.raw_requestline = self.rfile.readline(LINE_MAX + 1)
            if not self.raw_requestline:
                self.close_connection = True
                return
            if len(self.raw_requestline) > LINE_MAX:
                self._refuse(TOO_LARGE)
                return
            raw = self.rfile
            self.rfile = _Capped(raw, HEAD_MAX)
            try:
                parsed = self.parse_request()
            finally:
                self.rfile = raw
            self._done_reading()
            if parsed and self.request_version == "HTTP/0.9":
                # A request without a version has no headers: some Pythons read the lines after it, others do not.
                self.headers = self.MessageClass()
            if parsed:
                self._serve()
        except _TooLong:
            self._refuse(TOO_LARGE)
        except socket.timeout:
            self.close_connection = True
        except OSError:
            self.close_connection = True

    def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
        if code in (414, 431):
            self._refuse(TOO_LARGE)
        elif code == 501:
            self._refuse(BAD_METHOD)
        else:
            self._refuse(BAD_REQUEST)

    def log_message(self, format: str, *args) -> None:
        return

    def log_request(self, code="-", size="-") -> None:
        return

    # ------------------------------------------------------------ answering

    def _send(self, status: int, body: bytes, kind: str, extra: Tuple[Tuple[str, str], ...] = ()) -> None:
        if self.request_version == "HTTP/0.9":
            self.request_version = "HTTP/1.0"
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in HEADERS + tuple(extra):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, value: dict, status: int = 200) -> None:
        # In ASCII escapes, so that no text from a file or a record can make an answer fail to encode.
        self._send(status, json.dumps(value, ensure_ascii=True).encode("ascii"), JSON_TYPE)

    def _refuse(self, code: str) -> None:
        store.log(self.server.app.root, paths.DASHBOARD_LOG, code)
        self._json({"ok": False, "error": code}, ERRORS[code])

    def _serve(self) -> None:
        if self.expired:
            self.close_connection = True
            return
        try:
            self._route(self.server.app)
        except _Refuse as why:
            self._refuse(why.code)
        except state.Refusal as why:
            self._refuse(why.code)
        except Exception as error:
            store.log_error(self.server.app.root, paths.DASHBOARD_LOG, error, FAILED)
            self._refuse(FAILED)

    def _route(self, app: Dashboard) -> None:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0] not in app.hosts():
            raise _Refuse(BAD_HOST)
        if self.headers.get("Service-Worker") == "script":
            return self._send(200, UNREGISTER, TYPES[".js"])
        path, _, query = self.path.partition("?")
        if path == "/auth":
            return self._auth(app, query)
        browser = self._browser(app)
        if browser is None:
            if path == "/" and self.command in ("GET", "HEAD"):
                store.log(app.root, paths.DASHBOARD_LOG, NOT_SIGNED_IN)
                return self._send(401, SIGNED_OUT_PAGE.encode("utf-8"), TYPES[".html"])
            raise _Refuse(NOT_SIGNED_IN)
        if path.startswith("/api/"):
            params = _params(query, None if path in READER_READS else READS.get(path, set()))
            if path == "/api/file":
                if not _same(params.get("k"), app.picture_key):
                    raise _Refuse(NOT_SIGNED_IN)
            elif not signin.same(self.headers.get(brand.TOKEN_HEADER), browser.token):
                raise _Refuse(NOT_SIGNED_IN)
            if path in READER_READS and self.command == "GET":
                return self._reader(app, path, params)
            if path in READS and self.command == "GET":
                return self._read(app, path, params)
            if path in WRITES and self.command == "POST":
                return self._write(app, path)
            known = path in READS or path in WRITES or path in READER_READS
            raise _Refuse(BAD_METHOD if known else NOT_FOUND)
        if self.command != "GET":
            raise _Refuse(BAD_METHOD)
        if path == "/":
            return self._static("index.html")
        if path == "/favicon.ico":
            return self._static(FAVICON)
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        raise _Refuse(NOT_FOUND)

    def _browser(self, app: Dashboard) -> Optional[signin.Browser]:
        """The signed-in browser this request's cookie names, or None."""
        wanted = app.cookie_name()
        values = []
        for header in self.headers.get_all("Cookie") or []:
            for part in header.split(";"):
                name, _, value = part.strip().partition("=")
                if name == wanted and value:
                    values.append(value)
        return app.browser(values) if values else None

    def _auth(self, app: Dashboard, query: str) -> None:
        if self.command != "GET":
            raise _Refuse(BAD_METHOD)
        try:
            params = _params(query, {"code"})
        except _Refuse:
            raise _Refuse(NOT_SIGNED_IN) from None
        if set(params) != {"code"}:
            raise _Refuse(NOT_SIGNED_IN)
        try:
            kept = prefs.hand_over(_remembered(app.root))
        except Exception as error:
            # What the dashboard remembers never costs the sign-in: the page then starts from its defaults.
            store.log_error(app.root, paths.DASHBOARD_LOG, error, prefs.DAMAGED)
            kept = prefs.hand_over({})
        signed = app.sign_in(params["code"])
        if signed is None:
            raise _Refuse(NOT_SIGNED_IN)
        cookie, token, ends = signed
        page = SIGNED_IN % (token, brand.TOKEN_HEADER, kept, brand.NAME)
        app.drop_launch()
        store.log(app.root, paths.DASHBOARD_LOG, "signed-in")
        cookie_line = "%s=%s; HttpOnly; SameSite=Strict; Path=/" % (app.cookie_name(), cookie)
        if ends is not None:
            cookie_line += "; Max-Age=%d" % max(0, ends - int(signin.now()))
        self._send(200, page.encode("utf-8"), TYPES[".html"], (("Set-Cookie", cookie_line),))

    def _static(self, name: str) -> None:
        if not _STATIC_NAME.fullmatch(name):
            raise _Refuse(NOT_FOUND)
        target = STATIC / name
        try:
            info = os.lstat(str(target))
        except OSError:
            info = None
        if info is None or not stat.S_ISREG(info.st_mode):
            if name == "index.html":
                return self._send(200, NO_PAGE.encode("utf-8"), TYPES[".html"])
            raise _Refuse(NOT_FOUND)
        body = state.read_capped(STATIC, target, STATIC_MAX)
        self._send(200, body, TYPES[os.path.splitext(name)[1]])

    # ------------------------------------------------------------ the reads

    def _read(self, app: Dashboard, path: str, params: Dict[str, str]) -> None:
        if path == "/api/prefs":
            return self._json(prefs.answer(_remembered(app.root)))
        project = state.Project(app.root, app.picture_key)
        if path == "/api/file":
            body, kind = state.picture(project, params.get("path"))
            return self._send(200, body, kind)
        answers = {
            "/api/state": lambda: state.answer_state(project),
            "/api/tasks": lambda: state.answer_tasks(project),
            "/api/task": lambda: state.answer_task(project, params.get("id")),
            "/api/ideas": lambda: state.answer_ideas(project),
            "/api/docs": lambda: state.answer_docs(project),
            "/api/doc": lambda: state.answer_doc(project, params.get("path")),
            "/api/asks": lambda: state.answer_asks(project),
            "/api/ask": lambda: state.answer_ask(project, params.get("id")),
            "/api/docsearch": lambda: state.answer_docsearch(project, params.get("q")),
        }
        self._json(answers[path]())

    def _reader(self, app: Dashboard, path: str, params: Dict[str, str]) -> None:
        """A session's log or files, from the readers: their answer's object, or one of the fixed error words."""
        try:
            from . import readers
            found = (readers.log if path == "/api/session/log" else readers.files)(app.root, params)
        except Exception as error:
            store.log_error(app.root, paths.DASHBOARD_LOG, error, FAILED)
            raise _Refuse(FAILED) from None
        if isinstance(found, dict):
            return self._json(found)
        raise _Refuse(found if found in ERRORS else FAILED)

    # ------------------------------------------------------------ the writes

    def _write(self, app: Dashboard, path: str) -> None:
        origins = self.headers.get_all("Origin") or []
        if len(origins) != 1 or origins[0] not in app.origins():
            raise _Refuse(BAD_ORIGIN)
        gate = store.gate(app.root).state
        if gate != store.ON:
            raise _Refuse(OFF if gate == store.OFF else PAUSED)
        if (self.headers.get("Content-Type") or "").strip().lower() not in JSON_BODIES:
            raise _Refuse(BAD_REQUEST)
        if self.headers.get("Transfer-Encoding"):
            raise _Refuse(BAD_REQUEST)
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not _LENGTH.fullmatch(lengths[0]):
            raise _Refuse(BAD_REQUEST)
        length = lengths[0]
        if int(length) > BODY_MAX:
            raise _Refuse(TOO_LARGE)
        self._until(BODY_SECONDS)
        raw = self.rfile.read(int(length))
        self._done_reading()
        if self.expired:
            raise _Refuse(FAILED)
        body = _body(raw, WRITES[path])
        try:
            with store.Ledger(app.root) as ledger:
                if not ledger.has_key:
                    # Nothing can be written for the person where the turn-on holds no key: it is turned on again.
                    raise _Refuse(OFF)
                with ledger.lock():
                    {
                        "/api/ask/answer": _answer,
                        "/api/ask/close": _close,
                        "/api/session/name": _name,
                        "/api/session/archive": _archive,
                        "/api/ask/defer": _defer,
                        "/api/prefs": _remember,
                        "/api/settings": _setting,
                    }[path](ledger, body)
        except store.Closed as why:
            raise _Refuse(OFF if why.gate.state == store.OFF else PAUSED) from None
        except paths.Refused:
            raise _Refuse(OFF) from None
        except store.Busy:
            raise _Refuse(BUSY) from None
        except store.NoKey:
            raise _Refuse(OFF) from None
        if path == "/api/settings":
            return self._json({"ok": True, "project": state.answer_project(state.Project(app.root, app.picture_key))})
        self._json({"ok": True})


def _params(query: str, allowed: Optional[set]) -> Dict[str, str]:
    """A query's values: each key once, from `allowed` only (any key when it is None)."""
    try:
        pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=bool(query), max_num_fields=4)
    except ValueError:
        raise _Refuse(BAD_REQUEST) from None
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys) or (allowed is not None and not set(keys) <= allowed):
        raise _Refuse(BAD_REQUEST)
    return dict(pairs)


def _no_twice(pairs: List[tuple]) -> dict:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("a key twice")
    return dict(pairs)


def _body(raw: bytes, shape: Dict[str, type]) -> dict:
    """A write's body: a JSON object with exactly the keys of its shape, each of its type."""
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_twice)
    except (ValueError, RecursionError):
        raise _Refuse(BAD_REQUEST) from None
    if not isinstance(value, dict) or set(value) != set(shape) or paths.surrogate(value):
        raise _Refuse(BAD_REQUEST)
    if any(type(value[key]) is not kind for key, kind in shape.items()):
        raise _Refuse(BAD_REQUEST)
    return value


def _session(pic: fold.Picture, short: str) -> str:
    """The full id of a session the records know, from its short id."""
    if not _SHORT.fullmatch(short):
        raise _Refuse(BAD_REQUEST)
    for card in pic.sessions():
        if card["short"] == short:
            return card["sid"]
    raise _Refuse(UNKNOWN_ID)


def _remembered(root: Path) -> Dict[str, str]:
    """The stored entries that pass, under a true mark, while the records are on and the turn-on holds a key; none
    otherwise, and then the file is not opened."""
    if store.gate(root).state != store.ON:
        return {}
    key = config.load_local(root).key
    if key is None:
        return {}
    try:
        ledger = paths.open_ledger(root)
    except paths.Refused:
        return {}
    try:
        found, word = prefs.read(ledger, key)
    finally:
        os.close(ledger)
    if word:
        store.log(root, paths.DASHBOARD_LOG, word)
    return found


def _remember(ledger: store.Ledger, body: dict) -> None:
    """Keep one of the page's own entries, or remove it with an empty value. It is not a record and carries no mark."""
    try:
        key = config.load_local(ledger.root).key
        if key is None:
            raise _Refuse(OFF)
        word = prefs.put(ledger.fd, key, body["name"], body["value"])
    except prefs.Refused as why:
        if why.code == prefs.BLOCKED:
            store.log(ledger.root, paths.DASHBOARD_LOG, prefs.BLOCKED)
            raise _Refuse(FAILED) from None
        raise _Refuse(why.code) from None
    if word:
        store.log(ledger.root, paths.DASHBOARD_LOG, word)


def _setting(ledger: store.Ledger, body: dict) -> None:
    """The header's word or the accent, checked before anything is written; an unchanged value writes nothing."""
    if config.setting_problem(body["name"], body["value"]):
        raise _Refuse(BAD_REQUEST)
    _, why = settings.put(ledger.root, {body["name"]: body["value"]})
    if why:
        raise _Refuse(NOT_ALLOWED)


def _has_key(root: Path) -> bool:
    """True when the turn-on in force here holds a key."""
    try:
        with store.Ledger(root) as ledger:
            return ledger.has_key
    except paths.Refused:
        return False


def _asked(result: asks.Asked) -> None:
    if result.wrote:
        return
    if result.why == asks.UNKNOWN_ASK:
        raise _Refuse(UNKNOWN_ID)
    if result.why == asks.CLOSED:
        raise _Refuse(NOT_ALLOWED)
    raise _Refuse(BAD_REQUEST)


def _question(ledger: store.Ledger, ask_id: str) -> dict:
    found = fold.load(ledger).ask(ask_id) if refs.is_ask(ask_id) else None
    if found is None:
        raise _Refuse(UNKNOWN_ID if refs.is_ask(ask_id) else BAD_REQUEST)
    return found


def _answer(ledger: store.Ledger, body: dict) -> None:
    """The person's answer to a decision or a review."""
    if _question(ledger, body["id"])["type"] == "fyi":
        raise _Refuse(NOT_ALLOWED)
    _asked(asks.answer_for_person(ledger, body["id"], body["text"]))


def _close(ledger: store.Ledger, body: dict) -> None:
    """The person closes a question."""
    _question(ledger, body["id"])
    _asked(asks.close_for_person(ledger, body["id"], body["text"]))


def _defer(ledger: store.Ledger, body: dict) -> None:
    """The person puts an open question off for some hours, or wakes it with 0."""
    _question(ledger, body["id"])
    _asked(asks.defer_for_person(ledger, body["id"], body["hours"]))


def _name(ledger: store.Ledger, body: dict) -> None:
    """A session's nickname; an empty one clears it, and one shaped like a task or question id is refused."""
    sid = _session(fold.load(ledger), body["session"])
    if _ID_SHAPED.fullmatch(_plain(body["name"])):
        raise _Refuse(NOT_ALLOWED)
    if not sessions.name(ledger, sid, body["name"]).wrote:
        raise _Refuse(UNKNOWN_ID)


def _plain(name: str) -> str:
    """A nickname as it reads: compatibility forms folded (a full-width T is a T), format characters dropped."""
    folded = unicodedata.normalize("NFKC", name)
    return store.clean("".join(c for c in folded if unicodedata.category(c) != "Cf"), store.NAME)


def _archive(ledger: store.Ledger, body: dict) -> None:
    """Archive a session and close its open notes as seen, or bring it back; no decision or review is touched, and a
    session that asked one still open and not answered under a true mark is not archived."""
    pic = fold.load(ledger)
    sid = _session(pic, body["session"])
    if not body["archived"]:
        if not sessions.unarchive(ledger, sid).wrote:
            raise _Refuse(UNKNOWN_ID)
        return
    if any(ask["open"] and ask["type"] != "fyi" and pic.asker_sid(ask["id"]) == sid and not pic.acted_on(ask["id"])
           for ask in pic.asks()):
        raise _Refuse(HAS_OPEN_QUESTION)
    if not sessions.archive(ledger, sid).wrote:
        raise _Refuse(UNKNOWN_ID)
    for ask in pic.asks():
        if ask["open"] and ask["type"] == "fyi" and pic.asker_sid(ask["id"]) == sid:
            asks.close_for_person(ledger, ask["id"], NOTE_SEEN)


def serve(project_root: os.PathLike, port: Optional[int] = None, open_browser: bool = True,
          as_service: bool = False) -> int:
    """Run the dashboard for one project until it is stopped; the exit code. Under a service every refusal exits 0
    and an asked-for restart exits with service.RESTART_CODE."""
    dashboard = Dashboard(project_root, port, open_browser and not as_service, as_service)
    code = dashboard.start()
    if code or dashboard.httpd is None:
        return code
    return dashboard.run()
