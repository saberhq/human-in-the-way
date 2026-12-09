"""The dashboard's server: it answers its own signed-in page on 127.0.0.1 and nothing else, and stops cleanly."""
import ast
import contextlib
import errno
import fcntl
import html
import shutil
import subprocess
import http.client
import io
import json
import os
import re
import socket
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hitw import accounts, brand, clock, config, fold, paths, service, store
from hitw.dashboard import prefs as prefs_module, server, signin, state

from . import support
from .test_state import api_fixture, differences, lay_demo, write_demo

SID = {"3f9a1c2e": "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "c47e9a13": "c47e9a13-6d2b-4f8a-b3c1-7e5d9a2f4b60",
       "e05b7d92": "e05b7d92-3c4a-4b1e-9d6f-2a8c7e1b5d30"}
FIXED = ("Cache-Control", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy", "X-DNS-Prefetch-Control",
         "Cross-Origin-Resource-Policy")
JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")


def free_port() -> int:
    probe = socket.socket()
    probe.bind((server.ADDRESS, 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class Reply:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body

    def json(self):
        return json.loads(self.body.decode("utf-8"))

    def header(self, name):
        return self.headers.get(name)


class ServerCase(support.ProjectCase):
    """A dashboard on the demo, started on a free port in a thread, and stopped afterwards."""

    build = staticmethod(write_demo)

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.dict(os.environ, {clock.PIN: support.PINNED}),
                      mock.patch.object(accounts, "count", return_value=accounts.Count(0))):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = type(self).build(self.tmp)
        self.dash = self.start(self.root)
        self.cookie = self.token = None

    def start(self, root, port=None):
        dash = server.Dashboard(root, port or free_port(), open_browser=False)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dash.start(), 0)
        dash.httpd.timeout = 0.02
        thread = threading.Thread(target=dash.run, daemon=True)
        thread.start()
        dash.thread = thread

        def stop():
            dash.stopping.set()
            thread.join(5)
        self.addCleanup(stop)
        return dash

    @property
    def run_dir(self) -> Path:
        return self.root / paths.LEDGER / paths.RUN

    def host(self):
        return "127.0.0.1:%d" % self.dash.port

    def request(self, method, path, headers=None, body=None, host=None, dash=None):
        dash = dash or self.dash
        conn = http.client.HTTPConnection(server.ADDRESS, dash.port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            sent = {"Host": "127.0.0.1:%d" % dash.port} if host is None else ({} if host is False else {"Host": host})
            sent.update(headers or {})
            for name, value in sent.items():
                if value is None:
                    continue
                for one in (value if isinstance(value, list) else [value]):
                    conn.putheader(name, one)
            if body is not None and "Content-Length" not in sent:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            reply = conn.getresponse()
            return Reply(reply.status, reply.headers, reply.read())
        finally:
            conn.close()

    def launch_address(self, dash=None):
        dash = dash or self.dash
        text = (dash.root / paths.LEDGER / paths.RUN / server.LAUNCH_FILE).read_text(encoding="utf-8")
        found = re.search(r'url=http://127\.0\.0\.1:\d+(/auth\?code=[^"]+)"', text)
        return found.group(1) if found else None

    def sign_in(self):
        self.address = self.launch_address()
        reply = self.request("GET", self.address)
        self.assertEqual(reply.status, 200)
        self.cookie = reply.header("Set-Cookie").split(";")[0]
        self.token = re.search(r'name="dashboard-token" content="([^"]+)"', reply.body.decode("utf-8")).group(1)
        return reply

    def signed(self, extra=None):
        out = {"Cookie": self.cookie, brand.TOKEN_HEADER: self.token}
        out.update(extra or {})
        return out

    def get(self, path, **kwargs):
        if self.cookie is None:
            self.sign_in()
        return self.request("GET", path, self.signed(kwargs.pop("headers", None)), **kwargs)

    def post(self, path, value, headers=None, raw=None):
        if self.cookie is None:
            self.sign_in()
        sent = self.signed({"Content-Type": "application/json", "Origin": "http://" + self.host()})
        sent.update(headers or {})
        sent = {k: v for k, v in sent.items() if v is not None}
        body = raw if raw is not None else json.dumps(value).encode("utf-8")
        return self.request("POST", path, sent, body)

    def refused(self, reply, code):
        self.assertEqual((reply.status, reply.json()), (server.ERRORS[code], {"ok": False, "error": code}))

    def picture(self):
        return fold.load(self.root)


class Serving(ServerCase):
    """Where it listens, the run files, and how it stops."""

    def test_it_binds_the_loopback_address_only(self):
        self.assertEqual(self.dash.httpd.server_address[0], "127.0.0.1")

    def test_the_line_it_prints_at_its_start_names_ctrl_c_and_the_tools_own_stop(self):
        self.assertIn("Ctrl-C", server.STARTED_LINE)
        self.assertIn("`%s dashboard stop`" % brand.HANDLE, server.STARTED_LINE)
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value["key"]
        local.write_text(json.dumps(value))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(server.Dashboard(self.tmp / "none", free_port(), open_browser=False).start(), 1)
        other = support.make_project(self.tmp / "keyless")
        local = other / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value["key"]
        local.write_text(json.dumps(value))
        dash = server.Dashboard(other, free_port(), open_browser=False)
        with contextlib.redirect_stdout(printed):
            self.assertEqual(dash.start(), 0)
        dash.httpd.server_close()
        dash._release()
        self.assertIn(server.NO_KEY_LINE, printed.getvalue())

    def test_the_launch_file_is_the_users_alone_and_holds_the_code(self):
        launch = self.run_dir / server.LAUNCH_FILE
        self.assertEqual(os.lstat(launch).st_mode & 0o777, 0o600)
        self.assertIn(self.dash.code, launch.read_text(encoding="utf-8"))
        self.assertEqual((self.run_dir / server.PORT_FILE).read_text(encoding="utf-8").strip(), str(self.dash.port))

    def test_the_stop_file_removes_the_servers_own_files_and_nothing_else(self):
        (self.run_dir / "other").write_text("not the server's\n", encoding="utf-8")
        (self.run_dir / server.STOP_FILE).write_text("", encoding="utf-8")
        self.dash.thread.join(5)
        self.assertFalse(self.dash.thread.is_alive())
        self.assertEqual(sorted(os.listdir(self.run_dir)), [paths.RUN_CHOICES, "other"])

    def test_a_second_server_for_the_project_does_not_start(self):
        second = server.Dashboard(self.root, free_port(), open_browser=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(second.start(), 1)
        self.assertEqual(out.getvalue().strip(), server.RUNNING_LINE)
        self.assertEqual((self.run_dir / server.PORT_FILE).read_text(encoding="utf-8").strip(), str(self.dash.port))

    def test_a_port_file_whose_port_no_longer_answers_does_not_stop_a_new_server(self):
        other = support.make_project(self.tmp / "other", settings=config.default("0.0.0"))
        run = other / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        (run / server.PORT_FILE).write_text("%d\n" % free_port(), encoding="utf-8")
        (run / server.STOP_FILE).write_text("", encoding="utf-8")
        dash = self.start(other)
        self.assertTrue(dash.thread.is_alive())
        self.assertFalse((run / server.STOP_FILE).exists())

    def test_a_taken_fixed_port_stops_the_start_with_one_line(self):
        other = support.make_project(self.tmp / "other", settings=config.default("0.0.0"))
        holder = socket.socket()
        holder.bind((server.ADDRESS, 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        taken = holder.getsockname()[1]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.Dashboard(other, taken, open_browser=False).start()
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue().splitlines(), [server.FIXED_LINE, server.TAKEN_LINE % taken])

    def test_a_project_where_the_kit_is_off_does_not_start(self):
        other = support.make_project(self.tmp / "other", enabled=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(server.Dashboard(other, free_port(), open_browser=False).start(), 1)
        self.assertEqual(out.getvalue().strip(), server.OFF_LINE)
        self.assertFalse((other / paths.LEDGER / paths.RUN).exists())

    def test_an_old_launch_file_that_is_a_link_is_replaced_not_written_through(self):
        other = support.make_project(self.tmp / "other", settings=config.default("0.0.0"))
        run = other / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        target = self.tmp / "target.txt"
        target.write_text("unchanged\n", encoding="utf-8")
        os.symlink(str(target), str(run / server.LAUNCH_FILE))
        self.start(other)
        self.assertEqual(target.read_text(encoding="utf-8"), "unchanged\n")
        self.assertFalse((run / server.LAUNCH_FILE).is_symlink())

    def test_serve_runs_until_stopped_and_returns_zero(self):
        other = support.make_project(self.tmp / "other", settings=config.default("0.0.0"))
        done = []
        with contextlib.redirect_stdout(io.StringIO()):
            thread = threading.Thread(target=lambda: done.append(server.serve(other, free_port(), False)), daemon=True)
            thread.start()
            for _ in range(100):
                if (other / paths.LEDGER / paths.RUN / server.LAUNCH_FILE).exists():
                    break
                time.sleep(0.02)
            (other / paths.LEDGER / paths.RUN / server.STOP_FILE).write_text("", encoding="utf-8")
            thread.join(5)
        self.assertEqual(done, [0])

    def test_the_tools_stop_ends_a_server_started_by_serve(self):
        other = support.make_project(self.tmp / "other", settings=config.default("0.0.0"))
        run = other / paths.LEDGER / paths.RUN
        done = []
        with contextlib.redirect_stdout(io.StringIO()):
            thread = threading.Thread(target=lambda: done.append(server.serve(other, free_port(), False)), daemon=True)
            thread.start()
            for _ in range(250):
                if (run / server.LAUNCH_FILE).exists():
                    break
                time.sleep(0.02)
            stopped = support.run_tool(["dashboard", "stop"], other)
            thread.join(10)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertFalse(thread.is_alive())
        self.assertEqual(done, [0])
        self.assertEqual(os.listdir(run), [paths.RUN_CHOICES])

    def test_a_paused_store_starts_reads_and_refuses_every_write(self):
        (self.run_dir / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
        self.assertEqual(self.get("/api/state").status, 200)
        self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "Drop them."}), server.PAUSED)
        self.assertTrue((self.run_dir / store.PAUSED_MARK).exists())


class SigningIn(ServerCase):
    """S6: the launch code, the cookie and the header token."""

    def test_the_sign_in_sets_a_strict_cookie_and_hands_the_token_once(self):
        reply = self.sign_in()
        cookie = reply.header("Set-Cookie")
        self.assertRegex(cookie, r"^%s-%d=[A-Za-z0-9_-]{43}; HttpOnly; SameSite=Strict; Path=/$"
                         % (brand.HANDLE, self.dash.port))
        self.assertEqual(signin.digest(cookie.split(";")[0].split("=")[1]), self.dash.browsers[-1].cookie)
        page = reply.body.decode("utf-8")
        self.assertIn('<script src="/static/auth.js"></script>', page)
        self.assertIn('data-header="%s"' % brand.TOKEN_HEADER, page)
        self.refused(self.request("GET", self.address), server.NOT_SIGNED_IN)
        for path in ("/api/state", "/api/tasks", "/api/asks", "/"):
            self.assertNotIn(self.token.encode("ascii"), self.get(path).body)

    def test_a_late_launch_code_is_refused(self):
        self.dash.code_at -= server.LAUNCH_SECONDS + 1
        self.refused(self.request("GET", self.launch_address()), server.NOT_SIGNED_IN)

    def test_a_guessed_code_and_a_code_with_another_argument_are_refused(self):
        self.refused(self.request("GET", "/auth?code=" + "A" * len(self.dash.code)), server.NOT_SIGNED_IN)
        self.refused(self.request("GET", "/auth"), server.NOT_SIGNED_IN)
        self.refused(self.request("GET", self.launch_address() + "&next=/x"), server.NOT_SIGNED_IN)
        self.refused(self.request("GET", self.launch_address() + "&code=x"), server.NOT_SIGNED_IN)
        self.refused(self.request("POST", self.launch_address(), body=b""), server.BAD_METHOD)
        self.assertEqual(self.sign_in().status, 200)

    def test_no_cookie_opens_nothing(self):
        self.sign_in()
        for path in ("/api/state", "/static/auth.js", "/api/nothing", "/elsewhere", "/api/session/log"):
            self.refused(self.request("GET", path, {brand.TOKEN_HEADER: self.token}), server.NOT_SIGNED_IN)

    def test_without_the_cookie_the_page_is_a_fixed_sentence_with_no_script_and_no_data(self):
        self.sign_in()
        for headers in ({}, {"Cookie": "%s-%d=%s" % (brand.HANDLE, self.dash.port, "x" * 43)}):
            reply = self.request("GET", "/", headers)
            self.assertEqual((reply.status, reply.header("Content-Type")), (401, "text/html; charset=utf-8"))
            self.assertEqual(reply.body.decode("utf-8"), server.SIGNED_OUT_PAGE)
            self.assertIn("%s dashboard open" % brand.HANDLE, server.SIGNED_OUT_PAGE)
            for absent in ("<script", "dashboard-token", "/api/", "<meta name"):
                self.assertNotIn(absent, server.SIGNED_OUT_PAGE)
            for name in FIXED:
                self.assertIsNotNone(reply.header(name), name)

    def test_the_cookie_without_the_token_and_the_token_without_the_cookie_open_nothing(self):
        self.sign_in()
        self.refused(self.request("GET", "/api/state", {"Cookie": self.cookie}), server.NOT_SIGNED_IN)
        self.refused(self.request("GET", "/api/state", {brand.TOKEN_HEADER: self.token}), server.NOT_SIGNED_IN)

    def test_a_wrong_token_or_cookie_of_the_right_length_opens_nothing(self):
        self.sign_in()
        wrong = "x" * len(self.token)
        self.refused(self.request("GET", "/api/state", {"Cookie": self.cookie, brand.TOKEN_HEADER: wrong}),
                     server.NOT_SIGNED_IN)
        name = self.cookie.split("=")[0]
        self.refused(self.request("GET", "/api/state", {"Cookie": name + "=" + wrong, brand.TOKEN_HEADER: self.token}),
                     server.NOT_SIGNED_IN)
        other = "%s-%d=%s" % (brand.HANDLE, self.dash.port + 1, self.cookie.split("=", 1)[1])
        self.refused(self.request("GET", "/api/state", {"Cookie": other, brand.TOKEN_HEADER: self.token}),
                     server.NOT_SIGNED_IN)
        self.refused(self.request("GET", "/api/state", {"Cookie": self.cookie, brand.TOKEN_HEADER: "é" * 4}),
                     server.NOT_SIGNED_IN)

    def test_the_page_needs_the_cookie_only(self):
        self.sign_in()
        reply = self.request("GET", "/static/auth.js", {"Cookie": self.cookie})
        self.assertEqual((reply.status, reply.header("Content-Type")), (200, "text/javascript; charset=utf-8"))

    def test_a_signed_in_unknown_api_path_is_not_found(self):
        self.refused(self.get("/api/nothing"), server.NOT_FOUND)
        self.refused(self.get("/nothing"), server.NOT_FOUND)


class Hosts(ServerCase):
    """B8.1: only 127.0.0.1:<port> and localhost:<port>."""

    def test_a_foreign_host_is_refused_before_anything_else(self):
        port = self.dash.port
        for host in ("evil.example", "evil.example:%d" % port, "127.0.0.1.evil.example:%d" % port,
                     "localhost.evil.example:%d" % port, "127.0.0.1:%d" % (port + 1), "127.0.0.1:%d.evil" % port,
                     "127.0.0.1", ":%d" % port, "", "127.0.0.1 :%d" % port, "[::1]:%d" % port):
            self.refused(self.request("GET", self.launch_address(), host=host), server.BAD_HOST)
        self.refused(self.request("GET", self.launch_address(), host=False), server.BAD_HOST)
        self.refused(self.request("GET", self.launch_address(),
                                  headers={"Host": ["127.0.0.1:%d" % port, "evil.example"]}, host=False),
                     server.BAD_HOST)
        self.assertEqual(self.request("GET", self.launch_address(), host="localhost:%d" % port).status, 200)


class Writes(ServerCase):
    """The seven writes of writes.json, and every way a write is refused."""

    def test_each_write_of_the_fixture_answers_ok(self):
        writes = support.load_json("api", "writes.json")
        routes = [key for key in writes if key.startswith("/")]
        self.assertEqual(len(routes), 7)
        for route in routes:
            reply = self.post(route, writes[route]["request"])
            self.assertEqual((reply.status, reply.json()), (200, writes[route]["answer"]), route)
        pic = self.picture()
        self.assertEqual([(a["by"], a["text"]) for a in pic.ask("A7")["answers"]], [("human", "Drop them.")])
        self.assertEqual((pic.ask("A5")["open"], pic.ask("A5")["closed"]["by"]), (False, "human"))
        self.assertEqual(pic.session(SID["3f9a1c2e"])["name"], "cleaning")
        self.assertTrue(pic.session(SID["c47e9a13"])["archived"])
        self.assertEqual(pic.deferred_until("A7"), "2026-03-13T15:30:00+00:00")
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {"theme": "dark"}})

    def test_putting_off_is_refused_as_the_other_writes_are(self):
        for body in ({"id": "A7", "hours": -1}, {"id": "A7", "hours": 721}, {"id": "A7", "hours": True},
                     {"id": "A7", "hours": 1.5}, {"id": "A7", "hours": "24"}, {"id": "A7"},
                     {"id": "A7", "hours": 1, "by": "human"}, {"id": "x", "hours": 1}):
            self.refused(self.post("/api/ask/defer", body), server.BAD_REQUEST)
        self.refused(self.post("/api/ask/defer", {"id": "A77", "hours": 1}), server.UNKNOWN_ID)
        self.refused(self.post("/api/ask/defer", {"id": "A1", "hours": 1}), server.NOT_ALLOWED)
        self.refused(self.post("/api/ask/defer", {"id": "A7", "hours": 1}, {"Origin": "http://evil.example"}),
                     server.BAD_ORIGIN)
        self.refused(self.request("POST", "/api/ask/defer", {"Cookie": self.cookie, "Content-Type": "application/json",
                                                             "Origin": "http://" + self.host()},
                                  b'{"id": "A7", "hours": 1}'), server.NOT_SIGNED_IN)
        raw = json.dumps({"id": "A7", "hours": 1, "pad": "x" * server.BODY_MAX}).encode("utf-8")
        self.refused(self.post("/api/ask/defer", None, raw=raw), server.TOO_LARGE)
        self.refused(self.get("/api/ask/defer"), server.BAD_METHOD)
        self.assertIsNone(self.picture().deferred_until("A7"))
        for ask_id in ("A7", "A3", "A4"):
            self.assertEqual(self.post("/api/ask/defer", {"id": ask_id, "hours": 720}).json(), {"ok": True})
        self.assertEqual(self.post("/api/ask/defer", {"id": "A7", "hours": 0}).json(), {"ok": True})
        pic = self.picture()
        self.assertEqual((pic.deferred_until("A7"), pic.deferred_until("A4")), (None, "2026-04-11T15:30:00+00:00"))

    def test_the_search_answers_over_the_wire_and_refuses_a_short_or_long_q(self):
        reply = self.get("/api/docsearch?q=stub%20of")
        self.assertEqual(reply.status, 200)
        self.assertGreater(reply.json()["files"], 0)
        for q in ("ab", "x" * 101, ""):
            self.refused(self.get("/api/docsearch?q=" + q), server.BAD_REQUEST)
        self.refused(self.get("/api/docsearch"), server.BAD_REQUEST)
        self.refused(self.get("/api/docsearch?q=abc&path=x"), server.BAD_REQUEST)
        self.refused(self.request("GET", "/api/docsearch?q=stub", {"Cookie": self.cookie}), server.NOT_SIGNED_IN)

    def test_the_stored_answer_has_no_session_and_is_by_the_person(self):
        self.post("/api/ask/answer", {"id": "A3", "text": "Read it; apply it."})
        stored = [json.loads(line) for line in (self.root / paths.LEDGER / "asks.jsonl").read_text().splitlines()]
        last = stored[-1]
        self.assertEqual((last["event"], last["by"], last["session"], last["sid"], last["relayed"]),
                         ("answer", "human", None, None, False))
        self.assertEqual(support.check_record("asks.jsonl", last), [])

    def test_archiving_closes_that_sessions_notes_and_no_decision_or_review(self):
        self.assertEqual(self.post("/api/session/archive", {"session": "e05b7d92", "archived": True}).status, 200)
        self.assertEqual(self.post("/api/session/archive", {"session": "8b2d4f60", "archived": True}).status, 200)
        pic = self.picture()
        self.assertEqual(pic.ask("A4")["closed"]["by"], "human")
        self.assertTrue(pic.ask("A3")["open"] and pic.ask("A7")["open"] and pic.ask("A5")["open"]
                        and pic.ask("A6")["open"])
        self.assertEqual(self.post("/api/session/archive", {"session": "e05b7d92", "archived": False}).status, 200)
        pic = self.picture()
        self.assertFalse(pic.session(SID["e05b7d92"])["archived"])
        self.assertTrue(pic.ask("A3")["open"])

    def test_a_nickname_shaped_like_an_id_is_refused_and_an_empty_one_clears(self):
        for name in ("T12", "a7", " T12 "):
            self.refused(self.post("/api/session/name", {"session": "3f9a1c2e", "name": name}), server.NOT_ALLOWED)
        self.assertEqual(self.post("/api/session/name", {"session": "3f9a1c2e", "name": "cleaning"}).status, 200)
        self.assertEqual(self.post("/api/session/name", {"session": "3f9a1c2e", "name": ""}).status, 200)
        self.assertIsNone(self.picture().session(SID["3f9a1c2e"])["name"])

    def test_a_session_the_records_do_not_know_is_refused(self):
        self.refused(self.post("/api/session/name", {"session": "0000aaaa", "name": "x"}), server.UNKNOWN_ID)
        for short in ("../etc/passwd", "3F9A1C2E", ""):
            self.refused(self.post("/api/session/archive", {"session": short, "archived": True}), server.BAD_REQUEST)

    def test_an_unknown_a_closed_and_a_note_question_cannot_be_answered(self):
        self.refused(self.post("/api/ask/answer", {"id": "A77", "text": "x"}), server.UNKNOWN_ID)
        self.refused(self.post("/api/ask/answer", {"id": "A1", "text": "x"}), server.NOT_ALLOWED)
        self.refused(self.post("/api/ask/answer", {"id": "A4", "text": "x"}), server.NOT_ALLOWED)
        self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "  "}), server.BAD_REQUEST)
        self.refused(self.post("/api/ask/close", {"id": "A1", "text": ""}), server.NOT_ALLOWED)
        self.refused(self.post("/api/ask/close", {"id": "x", "text": ""}), server.BAD_REQUEST)

    def test_a_write_from_another_origin_or_none_is_refused(self):
        for origin in ("http://evil.example", "null", "http://127.0.0.1:%d" % (self.dash.port + 1),
                       "https://" + self.host(), None):
            self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "x"}, {"Origin": origin}),
                         server.BAD_ORIGIN)
        self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "x"},
                               {"Origin": ["http://" + self.host(), "http://evil.example"]}), server.BAD_ORIGIN)
        self.assertFalse(self.picture().ask("A7")["answered"])

    def test_a_body_that_is_not_one_json_object_of_the_right_keys_is_refused(self):
        bad = (b"not json", b"[1, 2]", b'{"id": "A7", "text": "x", "by": "human"}', b'{"id": "A7"}',
               b'{"id": "A7", "text": 7}', b'{"id": "A7", "text": "x", "text": "y"}', b'"A7"', b"\xff\xfe",
               b'{"id": ["A7"], "text": "x"}')
        for raw in bad:
            self.refused(self.post("/api/ask/answer", None, raw=raw), server.BAD_REQUEST)
        self.refused(self.post("/api/session/archive", {"session": "3f9a1c2e", "archived": "yes"}),
                     server.BAD_REQUEST)
        self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "x"}, {"Content-Type": "text/plain"}),
                     server.BAD_REQUEST)
        self.assertFalse(self.picture().ask("A7")["answered"])

    def test_a_body_over_16_kb_is_too_large(self):
        raw = json.dumps({"id": "A7", "text": "x" * (server.BODY_MAX + 1)}).encode("utf-8")
        self.refused(self.post("/api/ask/answer", None, raw=raw), server.TOO_LARGE)

    def test_every_line_written_for_the_person_carries_a_true_mark_under_this_machines_key(self):
        writes = support.load_json("api", "writes.json")
        starts = {name: len((self.root / paths.LEDGER / name).read_text().splitlines()) for name in paths.RECORDS}
        for route in [key for key in writes if key.startswith("/")]:
            self.assertEqual(self.post(route, writes[route]["request"]).status, 200, route)
        led = store.Ledger(self.root)
        self.addCleanup(led.close)
        written = [(name, json.loads(line)) for name in paths.RECORDS
                   for line in (self.root / paths.LEDGER / name).read_text().splitlines()[starts[name]:]]
        self.assertEqual(sorted((name, row["event"]) for name, row in written),
                         [("asks.jsonl", "answer"), ("asks.jsonl", "close"), ("asks.jsonl", "defer"),
                          ("sessions.jsonl", "archive"), ("sessions.jsonl", "name")])
        for name, row in written:
            self.assertTrue(led.marked(name, row), row)
            self.assertEqual(support.check_record(name, row), [])

    def test_with_no_key_every_write_is_refused_as_off_and_nothing_is_written(self):
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value["key"]
        local.write_text(json.dumps(value))
        before = {name: (self.root / paths.LEDGER / name).read_bytes() for name in paths.RECORDS}
        writes = support.load_json("api", "writes.json")
        for route in [key for key in writes if key.startswith("/")]:
            self.refused(self.post(route, writes[route]["request"]), server.OFF)
        self.assertEqual({name: (self.root / paths.LEDGER / name).read_bytes() for name in paths.RECORDS}, before)
        self.assertEqual(self.get("/api/state").status, 200)
        self.assertIn("run `%s init`" % brand.HANDLE, server.NO_KEY_LINE)

    def test_the_key_is_in_no_answer_of_the_dashboard(self):
        key = config.load_local(self.root).key
        bodies = b"".join(self.get(path).body for path in (
            "/api/state", "/api/tasks", "/api/task?id=T3", "/api/ideas", "/api/docs", "/api/asks", "/api/ask?id=A1",
            "/api/doc?path=docs/sensor-drift.md", "/api/doc?path=.ledger/config.local.json",
            "/api/docsearch?q=sensor", "/api/prefs"))
        self.assertGreater(len(bodies), 1000)
        for form in (key.hex(), key.hex().upper()):
            self.assertNotIn(form.encode(), bodies)
        logged = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_bytes()
        self.assertNotIn(key.hex().encode(), logged)

    def test_a_get_on_a_write_and_a_post_on_a_read_are_refused(self):
        self.refused(self.get("/api/ask/answer"), server.BAD_METHOD)
        self.refused(self.post("/api/state", {}), server.BAD_METHOD)
        self.refused(self.request("DELETE", "/api/state", self.signed()), server.BAD_METHOD)


class Settings(ServerCase):
    """`POST /api/settings`: the header's word or the accent, checked before anything is written; the answer is the
    state's new `project`."""

    def config_bytes(self):
        return (self.root / paths.LEDGER / paths.CONFIG).read_bytes()

    def refused_unwritten(self, body, code, headers=None, raw=None):
        before = self.config_bytes()
        self.refused(self.post("/api/settings", body, headers, raw), code)
        self.assertEqual(self.config_bytes(), before, body)

    def test_an_accent_is_written_and_the_answer_is_the_new_project(self):
        reply = self.post("/api/settings", {"name": "accent", "value": "teal"})
        self.assertEqual(reply.status, 200)
        self.assertEqual(reply.json()["project"], dict(state.answer_project(state.Project(self.root)), accent="teal"))
        self.assertEqual(config.load(self.root).accent, "teal")
        self.assertEqual(self.get("/api/state").json()["project"]["accent"], "teal")

    def test_a_mark_is_written_without_its_outer_spaces_and_an_empty_one_unsets_it(self):
        reply = self.post("/api/settings", {"name": "mark", "value": "  Field notes "})
        self.assertEqual((reply.status, reply.json()["project"]["mark"]), (200, "Field notes"))
        self.assertEqual(json.loads(self.config_bytes())["dashboard"]["mark"], "Field notes")
        reply = self.post("/api/settings", {"name": "mark", "value": ""})
        self.assertEqual((reply.status, reply.json()["project"]["mark"]), (200, "street-trees"))
        self.assertNotIn("mark", json.loads(self.config_bytes())["dashboard"])

    def test_every_other_key_of_the_file_keeps_its_value_and_its_order(self):
        before = json.loads(self.config_bytes())
        self.assertEqual(self.post("/api/settings", {"name": "accent", "value": "ochre"}).status, 200)
        after = json.loads(self.config_bytes())
        self.assertEqual(list(after), list(before) + ([] if "dashboard" in before else ["dashboard"]))
        self.assertEqual({k: v for k, v in after.items() if k != "dashboard"},
                         {k: v for k, v in before.items() if k != "dashboard"})
        self.assertFalse((self.root / paths.LEDGER / (".%s.new" % paths.CONFIG)).exists())

    def test_an_unchanged_value_writes_nothing(self):
        before = self.config_bytes()
        stamp = os.stat(self.root / paths.LEDGER / paths.CONFIG).st_ino
        for body in ({"name": "accent", "value": "carmine"}, {"name": "mark", "value": ""}):
            self.assertEqual(self.post("/api/settings", body).status, 200, body)
        self.assertEqual(self.config_bytes(), before)
        self.assertEqual(os.stat(self.root / paths.LEDGER / paths.CONFIG).st_ino, stamp)

    def test_an_unknown_name_a_bad_accent_or_a_bad_title_is_refused_and_writes_nothing(self):
        for body in ({"name": "task_types", "value": "x"}, {"name": "dashboard.mark", "value": "x"},
                     {"name": "dashboard.port", "value": "24817"}, {"name": "accent", "value": "red"},
                     {"name": "accent", "value": "Teal"}, {"name": "mark", "value": "x" * 41},
                     {"name": "mark", "value": "a\nb"}, {"name": "mark", "value": "a\u0007b"},
                     {"name": "mark", "value": "\u202eab"}, {"name": "accent", "value": 1},
                     {"name": "accent"}, {"name": "accent", "value": "teal", "extra": "x"}):
            self.refused_unwritten(body, server.BAD_REQUEST)

    def test_a_write_without_the_token_from_another_origin_or_too_large_is_refused_and_writes_nothing(self):
        body = {"name": "accent", "value": "teal"}
        self.post("/api/settings", {"name": "accent", "value": "carmine"})
        self.refused_unwritten(body, server.NOT_SIGNED_IN, {brand.TOKEN_HEADER: None})
        self.refused_unwritten(body, server.NOT_SIGNED_IN, {brand.TOKEN_HEADER: "x" * 43})
        self.refused_unwritten(body, server.BAD_ORIGIN, {"Origin": "http://evil.example"})
        self.refused_unwritten(body, server.BAD_REQUEST, {"Content-Type": "text/plain"})
        raw = json.dumps({"name": "mark", "value": "x" * server.BODY_MAX}).encode("utf-8")
        self.refused_unwritten(None, server.TOO_LARGE, raw=raw)
        self.refused(self.get("/api/settings"), server.BAD_METHOD)

    def test_a_file_that_cannot_take_the_write_is_refused_and_left_as_it_is(self):
        target = self.root / paths.LEDGER / paths.CONFIG
        good = json.loads(target.read_text(encoding="utf-8"))
        for broken in (dict(good, dashboard="x"), dict(good, v=config.VERSION + 1)):
            target.write_text(json.dumps(broken), encoding="utf-8")
            self.refused_unwritten({"name": "accent", "value": "teal"}, server.NOT_ALLOWED)

    def test_with_the_kit_paused_the_write_is_refused(self):
        (self.root / paths.LEDGER / paths.RUN).mkdir(exist_ok=True)
        (self.root / paths.LEDGER / paths.RUN / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
        self.refused_unwritten({"name": "accent", "value": "teal"}, server.PAUSED)


class ReadsOfTheDemo(ServerCase):
    """Every GET of the fixtures' README equals its file, over the wire, on the demo as the kit ships it."""

    build = staticmethod(lay_demo)

    def test_every_read_of_the_fixtures_equals_its_file(self):
        readme = support.fixture("api", "README.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| `([a-zA-Z0-9.-]+\.json)` \| `GET ([^`]+)` \|$", readme, re.M)
        self.assertEqual(len(rows), 10)
        for name, address in rows:
            reply = self.get(address)
            self.assertEqual(reply.status, 200, address)
            self.assertEqual(differences(reply.json(), api_fixture(name)), [], address)


class ArchiveHeld(ServerCase):
    """A session that asked a decision or review still open, and not answered under a true mark, is not archived."""

    def lines(self):
        return {name: (self.root / paths.LEDGER / name).read_bytes() for name in paths.RECORDS
                if (self.root / paths.LEDGER / name).exists()}

    def refused_unwritten(self, short):
        before = self.lines()
        self.refused(self.post("/api/session/archive", {"session": short, "archived": True}),
                     server.HAS_OPEN_QUESTION)
        self.assertEqual(self.lines(), before)
        self.assertFalse(self.picture().session(SID[short])["archived"])

    def test_the_word_is_fixed_and_answers_409(self):
        self.assertEqual((server.HAS_OPEN_QUESTION, server.ERRORS[server.HAS_OPEN_QUESTION]),
                         ("has-open-question", 409))

    def test_an_open_decision_alone_is_refused_with_its_word_and_writes_nothing(self):
        self.assertEqual(self.post("/api/ask/close", {"id": "A3", "text": "done"}).status, 200)
        self.assertEqual(self.picture().ask("A7")["type"], "decision")
        self.refused_unwritten("3f9a1c2e")

    def test_an_open_review_alone_is_refused_with_its_word_and_writes_nothing(self):
        self.assertEqual(self.post("/api/ask/close", {"id": "A7", "text": "done"}).status, 200)
        self.assertEqual(self.picture().ask("A3")["type"], "review")
        self.refused_unwritten("3f9a1c2e")

    def test_a_note_alone_does_not_hold_the_archive(self):
        self.assertEqual([a["type"] for a in self.picture().asks() if a["open"]
                          and self.picture().asker_sid(a["id"]) == SID["c47e9a13"]], ["fyi"])
        self.assertEqual(self.post("/api/session/archive", {"session": "c47e9a13", "archived": True}).status, 200)
        self.assertTrue(self.picture().session(SID["c47e9a13"])["archived"])

    def test_a_question_closed_or_answered_by_the_person_no_longer_holds_it(self):
        self.assertEqual(self.post("/api/ask/close", {"id": "A3", "text": "done"}).status, 200)
        self.assertEqual(self.post("/api/ask/answer", {"id": "A7", "text": "Drop them."}).status, 200)
        self.assertTrue(self.picture().ask("A7")["open"])
        self.assertEqual(self.post("/api/session/archive", {"session": "3f9a1c2e", "archived": True}).status, 200)
        self.assertTrue(self.picture().session(SID["3f9a1c2e"])["archived"])

    def test_an_answer_without_a_true_mark_still_holds_it(self):
        self.assertEqual(self.post("/api/ask/close", {"id": "A3", "text": "done"}).status, 200)
        line = {"v": 1, "at": support.PINNED, "session": None, "sid": None, "event": "answer", "id": "A7",
                "by": "human", "text": "planted", "relayed": False, "mac": "0" * 64}
        with open(self.root / paths.LEDGER / "asks.jsonl", "a") as file:
            file.write(json.dumps(line) + "\n")
        self.refused_unwritten("3f9a1c2e")

    def test_taking_a_session_out_of_the_archive_is_never_refused(self):
        with store.Ledger(self.root) as ledger:
            with ledger.lock():
                from hitw import sessions
                self.assertTrue(sessions.archive(ledger, SID["3f9a1c2e"]).wrote)
        self.assertTrue(self.picture().session(SID["3f9a1c2e"])["archived"])
        self.assertEqual(self.post("/api/session/archive", {"session": "3f9a1c2e", "archived": False}).status, 200)
        self.assertFalse(self.picture().session(SID["3f9a1c2e"])["archived"])


BAD = "x\ud800y"
EVERY_READ = ("/api/state", "/api/asks", "/api/ask?id=A7", "/api/tasks", "/api/task?id=T3", "/api/ideas",
              "/api/docs", "/api/docsearch?q=stub", "/api/prefs")
# One line of each kind, as the kit stores it, but for the common keys.
LINES = {
    ("sessions.jsonl", "seen"): {"source": "startup", "short": "c0ffee99"},
    ("sessions.jsonl", "name"): {"name": "x", "mac": None},
    ("sessions.jsonl", "archive"): {"mac": None},
    ("sessions.jsonl", "unarchive"): {"mac": None},
    ("status.jsonl", "prompt"): {"state": "running", "task": "T3"},
    ("status.jsonl", "block"): {"state": "running", "task": "T3", "expect_by": None, "waiting_on": "x",
                                "pointer": "x", "ask": None, "background": 0},
    ("status.jsonl", "tick"): {"background": 1},
    ("status.jsonl", "invalid"): {"reason": "unknown-state"},
    ("status.jsonl", "told"): {"about": "answer", "ref": "A7", "answer": None, "mac": None},
    ("status.jsonl", "idle"): {"state": "idle"},
    ("status.jsonl", "end"): {"state": "gone"},
    ("asks.jsonl", "open"): {"id": "A77", "type": "fyi", "question": "x?", "rec": "x", "task": "T3",
                             "blocking": False},
    ("asks.jsonl", "answer"): {"id": "A7", "by": "session", "text": "x", "relayed": False, "mac": None},
    ("asks.jsonl", "close"): {"id": "A7", "by": "session", "text": "x", "mac": None},
    ("asks.jsonl", "defer"): {"id": "A7", "by": "human", "until": "2026-03-13T15:30:00+00:00", "mac": None},
    ("claims.jsonl", "claim"): {"task": "T3", "via": "cli"},
    ("claims.jsonl", "release"): {"task": "T3", "via": "returned"},
    ("helpers.jsonl", "start"): {"agent_id": "a1", "agent_type": "x"},
    ("helpers.jsonl", "stop"): {"agent_id": "a1", "agent_type": "x"},
}


def record_cases():
    """Each text field of each kind of record line, the common ones included, holding a lone surrogate."""
    out = []
    for (name, event), fields in LINES.items():
        line = dict({"v": 1, "at": "2026-03-12T15:20:00+00:00", "session": "c47e9a13", "sid": SID["c47e9a13"],
                     "event": event}, **fields)
        for key, value in line.items():
            if value is None or isinstance(value, str):
                out.append((name, event, key, dict(line, **{key: BAD})))
    return out


def config_cases(settings):
    """Each key of the travelling settings holding a lone surrogate: the change, and the place `doctor` names."""
    out = [("v", lambda c: c.__setitem__("v", BAD), "v", config.BAD_VALUE),
           ("kit_version", lambda c: c.__setitem__("kit_version", BAD), "kit_version", config.BAD_VALUE),
           ("pieces", lambda c: c.__setitem__("pieces", BAD), "pieces", config.BAD_VALUE),
           ("dirs", lambda c: c.__setitem__("dirs", BAD), "dirs", config.BAD_VALUE),
           ("dirs.docs", lambda c: c["dirs"]["docs"].append("no" + BAD), "dirs.docs[%d]" % len(settings["dirs"]["docs"]),
            config.BAD_PATH),
           ("rules_file", lambda c: c.__setitem__("rules_file", BAD), "rules_file", config.BAD_VALUE),
           ("gates", lambda c: c["gates"].append("a push " + BAD), "gates", config.BAD_VALUE),
           ("dashboard", lambda c: c.__setitem__("dashboard", BAD), "dashboard", config.BAD_VALUE),
           ("dashboard.mark", lambda c: c["dashboard"].__setitem__("mark", BAD), "", None),
           ("asked", lambda c: c.__setitem__("asked", [BAD]), "asked[0]", config.BAD_VALUE),
           ("an unknown key", lambda c: c.__setitem__("zz" + BAD, 1), None, config.UNKNOWN_KEY)]
    for piece in config.PIECES:
        out.append(("pieces." + piece, lambda c, piece=piece: c["pieces"].__setitem__(piece, BAD), "pieces." + piece,
                    config.BAD_VALUE))
    for key in config.DIR_KEYS:
        out.append(("dirs." + key, lambda c, key=key: c["dirs"].__setitem__(key, BAD), "dirs." + key, config.BAD_PATH))
    return out


class HostileText(ServerCase):
    """S-1, S17: a lone surrogate, written as the JSON escape, in each key of the travelling settings and in each
    text field of each kind of record line, one at a time. Every read answers, the desk and doctor run, doctor names
    a setting it ignored, the hook prints its brief, and an answer the person gave before the file arrived reaches
    the session that asked."""

    def setUp(self):
        super().setUp()
        from hitw import doctor
        quiet = mock.patch.object(doctor, "find_program", return_value=None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.config_path = self.root / paths.LEDGER / paths.CONFIG
        self.good = self.config_path.read_bytes()
        self.count = 0

    def tool(self, *args):
        from .test_cli import call
        from hitw import cli
        code, out, err = call(list(args), self.root)
        self.assertNotIn(cli.FAILED, out + err, args)
        (out + err).encode("utf-8")
        return code, out

    def hook(self, event, sid, **fields):
        from hitw import hook
        payload = dict({"session_id": sid, "hook_event_name": event, "transcript_path": "/nowhere",
                        "cwd": str(self.root)}, **fields)
        out = hook.run(event, json.dumps(payload).encode("utf-8"), {"CLAUDE_PROJECT_DIR": str(self.root)})
        out.encode("utf-8")
        return out

    def answer_first(self):
        """The person answers A7 on the dashboard while every file is as the kit wrote it."""
        self.count += 1
        text = "answer number %d" % self.count
        self.assertEqual(self.post("/api/ask/answer", {"id": "A7", "text": text}).status, 200)
        return text

    def every_read_answers(self, label):
        for path in EVERY_READ:
            reply = self.get(path)
            # With the tasks folder ignored, no task file is found: the fixed refusal, not a failure.
            want = 404 if label == "dirs.tasks" and path.startswith("/api/task?") else 200
            self.assertEqual(reply.status, want, (label, path, reply.body[:80]))
            reply.body.decode("ascii")

    def still_works(self, label, answer, brief=True):
        self.every_read_answers(label)
        self.assertIn(self.tool("desk")[0], (0, 1), label)
        self.assertIn(self.tool("asks")[0], (0, 1), label)
        if not brief:
            return
        sid = "c0ffee%02d-0000-4000-8000-000000000000" % self.count
        self.assertIn(sid[:8], self.hook("SessionStart", sid, source="startup"), label)
        told = self.hook("UserPromptSubmit", SID["3f9a1c2e"], prompt="next")
        self.assertIn(hook_frame() % "A7" + "\n" + answer, told, label)

    def test_each_travelling_setting_holding_a_lone_surrogate(self):
        from hitw import doctor
        settings = json.loads(self.good)
        cases = config_cases(settings)
        self.assertGreater(len(cases), 20)
        for label, change, place, why in cases:
            with self.subTest(label):
                answer = self.answer_first()
                value = json.loads(self.good)
                change(value)
                self.config_path.write_text(json.dumps(value), encoding="ascii")
                self.assertIn("\\ud800", self.config_path.read_text())
                try:
                    self.still_works(label, answer, brief=label != "pieces.reporting" and label != "pieces")
                    code, said = self.tool("doctor")
                    self.assertEqual(code, 0 if place == "" else 1, label)
                    if place == "":
                        # The header word is cleaned of the surrogate and stands; there is nothing to name.
                        self.assertEqual(code, 0, label)
                        self.assertEqual(config.load(self.root).mark, "xy")
                    elif place is None:
                        self.assertIn(doctor.CONFIG_UNKNOWN_HIDDEN % 1, said, label)
                    else:
                        self.assertIn(doctor.CONFIG_IGNORED % (place, why), said, label)
                finally:
                    self.config_path.write_bytes(self.good)

    def test_each_text_field_of_each_kind_of_record_line_holding_a_lone_surrogate(self):
        cases = record_cases()
        self.assertGreater(len(cases), 60)
        self.assertEqual({(name, event) for name, event, _, _ in cases}, set(LINES))
        for name, event, key, line in cases:
            label = "%s %s %s" % (name, event, key)
            with self.subTest(label):
                answer = self.answer_first()
                planted = (json.dumps(line, ensure_ascii=True) + "\n").encode("ascii")
                self.assertIn(b"\\ud800", planted)
                target = self.root / paths.LEDGER / name
                fd = os.open(str(target), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                try:
                    os.write(fd, planted)
                finally:
                    os.close(fd)
                try:
                    with store.Ledger(self.root) as ledger:
                        self.assertGreaterEqual(ledger.read(name).skipped, 1, label)
                    self.still_works(label, answer)
                    self.assertIn(self.tool("doctor")[0], (0, 1), label)
                finally:
                    target.write_bytes(target.read_bytes().replace(planted, b"", 1))

    def test_a_record_line_that_slipped_past_the_check_still_cannot_fail_an_answer(self):
        line = dict({"v": 1, "at": "2026-03-12T15:20:00+00:00", "session": "c47e9a13", "sid": SID["c47e9a13"],
                     "event": "open"}, **LINES[("asks.jsonl", "open")])
        line["question"] = "slipped " + BAD + "?"
        with open(self.root / paths.LEDGER / "asks.jsonl", "a", encoding="ascii") as file:
            file.write(json.dumps(line) + "\n")
        with mock.patch.object(paths, "surrogate", return_value=False):
            for path in ("/api/state", "/api/asks", "/api/ask?id=A77"):
                reply = self.get(path)
                self.assertEqual(reply.status, 200, path)
                self.assertIn(b"\\ud800", reply.body)
                reply.body.decode("ascii")


def hook_frame():
    from hitw import hook
    return hook.ANSWER_FRAME


class Restart(support.ProjectCase):
    """A stop and a start on the same fixed port within moments binds; two dashboards never listen on one port."""

    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: support.PINNED})
        pin.start()
        self.addCleanup(pin.stop)

    def run_one(self, root, port):
        dash = server.Dashboard(root, port, open_browser=False)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = dash.start()
        if code:
            return None, printed.getvalue()
        dash.httpd.timeout = 0.02
        dash.thread = threading.Thread(target=dash.run, daemon=True)
        dash.thread.start()
        self.addCleanup(lambda: (dash.stopping.set(), dash.thread.join(5)))
        return dash, printed.getvalue()

    def test_a_start_on_the_same_fixed_port_at_once_after_a_stop_binds_with_a_connection_left_open(self):
        root = support.make_project(self.tmp / "project")
        port = free_port()
        first, _ = self.run_one(root, port)
        self.assertIsNotNone(first)
        for _ in range(3):
            done = http.client.HTTPConnection(server.ADDRESS, port, timeout=5)
            done.request("GET", "/api/state", headers={"Host": "127.0.0.1:%d" % port})
            done.getresponse().read()
            done.close()
        left = socket.create_connection((server.ADDRESS, port), timeout=5)
        self.addCleanup(left.close)
        first.stopping.set()
        first.thread.join(5)
        self.assertFalse(first.thread.is_alive())
        second, said = self.run_one(root, port)
        self.assertIsNotNone(second, said)
        self.assertEqual(second.port, port)

    def test_a_second_start_while_the_first_runs_is_refused_as_already_running(self):
        root = support.make_project(self.tmp / "project")
        port = free_port()
        first, _ = self.run_one(root, port)
        self.assertIsNotNone(first)
        second, said = self.run_one(root, port)
        self.assertIsNone(second)
        self.assertEqual(said.splitlines()[-1], server.RUNNING_LINE)

    def test_two_dashboards_of_two_projects_never_listen_on_one_port(self):
        port = free_port()
        first, _ = self.run_one(support.make_project(self.tmp / "one"), port)
        self.assertIsNotNone(first)
        second, said = self.run_one(support.make_project(self.tmp / "two"), port)
        self.assertIsNone(second)
        self.assertEqual(said.splitlines(), [server.FIXED_LINE, server.TAKEN_LINE % port])

    def test_the_already_running_line_rests_on_the_held_port_file_not_on_the_bind(self):
        root = support.make_project(self.tmp / "project")
        first, _ = self.run_one(root, free_port())
        self.assertIsNotNone(first)
        second, said = self.run_one(root, free_port())
        self.assertIsNone(second)
        self.assertEqual(said.strip(), server.RUNNING_LINE)


class Bodies(ServerCase):
    """A write's body holding a lone surrogate, at any depth, is refused whole and nothing is stored."""

    def test_an_answer_close_name_or_pref_holding_a_lone_surrogate_is_a_bad_request(self):
        before = (self.root / paths.LEDGER / "asks.jsonl").read_bytes()
        for route, raw in (("/api/ask/answer", b'{"id": "A7", "text": "drop \\ud800 them"}'),
                           ("/api/ask/close", b'{"id": "A7", "text": "\\udfff"}'),
                           ("/api/session/name", b'{"session": "3f9a1c2e", "name": "n\\ud800"}'),
                           ("/api/prefs", b'{"name": "theme", "value": "\\ud800"}'),
                           ("/api/ask/answer", b'{"id": "A7\\ud800", "text": "x"}')):
            self.refused(self.post(route, None, raw=raw), server.BAD_REQUEST)
        self.assertEqual((self.root / paths.LEDGER / "asks.jsonl").read_bytes(), before)
        self.assertFalse((self.root / paths.LEDGER / paths.PREFS).exists())

    def test_every_json_answer_is_ascii(self):
        self.post("/api/ask/answer", {"id": "A7", "text": "Drop them, 2.1 °C high."})
        for path in EVERY_READ:
            reply = self.get(path)
            self.assertEqual(reply.status, 200, path)
            reply.body.decode("ascii")
        self.assertIn("2.1 °C", json.dumps(self.get("/api/ask?id=A7").json(), ensure_ascii=False))


class Reads(ServerCase):
    """S7 over the wire, and what each refusal answers."""

    def test_the_answer_of_every_refusal_is_its_code_and_nothing_else(self):
        codes = support.load_json("api", "errors.json")
        self.assertEqual({k: v for k, v in codes.items() if k != "about"}, server.ERRORS)

    def test_a_doc_path_that_leaves_the_listed_folders_is_refused_with_no_html(self):
        cases = {"..%2Fx.md": server.NOT_ALLOWED, "%2e%2e/tasks/T3.md": server.NOT_ALLOWED,
                 "docs/%2e%2e/notes.md": server.NOT_ALLOWED, "%2Fetc%2Fx.md": server.NOT_ALLOWED,
                 "docs%5Cfirst-fit.md": server.NOT_ALLOWED, ".ledger/asks.jsonl": server.NOT_ALLOWED,
                 ".git/config": server.NOT_ALLOWED, "docs/.env": server.NOT_ALLOWED,
                 "docs/figures/residuals.png": server.NOT_ALLOWED, "docs/none.md": server.NOT_FOUND,
                 "": server.BAD_REQUEST, "docs/first-fit.md&path=x.md": server.BAD_REQUEST}
        for value, code in cases.items():
            reply = self.get("/api/doc?path=" + value)
            self.refused(reply, code)
            self.assertNotIn(b"<", reply.body)
        self.refused(self.get("/api/doc"), server.BAD_REQUEST)
        self.refused(self.get("/api/doc?path=docs/first-fit.md&id=T3"), server.BAD_REQUEST)

    def test_a_picture_needs_the_cookie_and_the_picture_key(self):
        address = "/api/file?path=docs/figures/residuals.png"
        reply = self.get(address + "&k=" + self.dash.picture_key, headers={brand.TOKEN_HEADER: None})
        self.assertEqual((reply.status, reply.header("Content-Type")), (200, "image/png"))
        self.refused(self.request("GET", address + "&k=" + self.dash.picture_key), server.NOT_SIGNED_IN)
        self.refused(self.get(address), server.NOT_SIGNED_IN)
        self.refused(self.get(address + "&k=" + "x" * len(self.dash.picture_key)), server.NOT_SIGNED_IN)
        self.refused(self.get(address + "&k=" + self.token), server.NOT_SIGNED_IN)
        key = "&k=" + self.dash.picture_key
        for value, code in (("docs/first-fit.md", server.NOT_ALLOWED), ("..%2Fx.png", server.NOT_ALLOWED),
                            ("docs/figures/none.png", server.NOT_FOUND), ("", server.BAD_REQUEST)):
            self.refused(self.get("/api/file?path=" + value + key), code)

    def test_the_rendered_doc_carries_this_launchs_picture_key(self):
        (self.root / "docs" / "first-fit.md").write_text("# Fit\n\n![plot](figures/residuals.png)\n", encoding="utf-8")
        html = self.get("/api/doc?path=docs/first-fit.md").json()["doc"]["html"]
        self.assertIn("&amp;k=" + self.dash.picture_key, html)
        self.assertNotIn(self.token, html)

    def test_a_task_and_a_question_by_id(self):
        self.refused(self.get("/api/task?id=T77"), server.UNKNOWN_ID)
        self.refused(self.get("/api/task?id=..%2FT3"), server.BAD_REQUEST)
        self.refused(self.get("/api/ask?id=A77"), server.UNKNOWN_ID)
        self.refused(self.get("/api/state?id=T3"), server.BAD_REQUEST)


class Static(ServerCase):
    """The page's own files: plain files directly in the folder, with a fixed type."""

    def setUp(self):
        super().setUp()
        folder = Path(tempfile.mkdtemp(dir=str(self.tmp)))
        (folder / "auth.js").write_text("// x\n", encoding="utf-8")
        (folder / "page.css").write_text("p {}\n", encoding="utf-8")
        (folder / "notes.txt").write_text("x\n", encoding="utf-8")
        (folder / "sub").mkdir()
        (folder / "sub" / "x.js").write_text("x\n", encoding="utf-8")
        os.symlink(str(self.root / ".ledger" / "config.json"), str(folder / "linked.js"))
        patch = mock.patch.object(server, "STATIC", folder)
        patch.start()
        self.addCleanup(patch.stop)
        self.folder = folder

    def test_without_the_page_the_root_answers_one_fixed_sentence(self):
        reply = self.get("/")
        self.assertEqual((reply.status, reply.body.decode("utf-8")), (200, server.NO_PAGE))

    def test_the_page_is_index_html_when_it_exists(self):
        (self.folder / "index.html").write_text("<p>page</p>\n", encoding="utf-8")
        reply = self.get("/")
        self.assertEqual((reply.body, reply.header("Content-Type")), (b"<p>page</p>\n", "text/html; charset=utf-8"))

    def test_only_a_plain_file_directly_in_the_folder_with_a_listed_ending_is_served(self):
        self.assertEqual(self.get("/static/page.css").header("Content-Type"), "text/css; charset=utf-8")
        for name in ("notes.txt", "sub/x.js", "linked.js", "..%2Fserver.py", ".hidden.js", "%2e%2e/x.js", ""):
            self.refused(self.get("/static/" + name), server.NOT_FOUND)

    def test_a_font_is_served_from_the_fonts_folder_only_with_its_type(self):
        (self.folder / "fonts").mkdir()
        (self.folder / "fonts" / "Face-Regular.woff2").write_bytes(b"wOF2")
        (self.folder / "fonts" / "x.js").write_text("x\n", encoding="utf-8")
        (self.folder / "Face-Regular.woff2").write_bytes(b"wOF2")
        reply = self.get("/static/fonts/Face-Regular.woff2")
        self.assertEqual((reply.status, reply.body, reply.header("Content-Type")), (200, b"wOF2", "font/woff2"))
        for name in ("Face-Regular.woff2", "fonts/x.js", "fonts/../auth.js", "fonts/.x.woff2", "sub/Face-Regular.woff2"):
            self.refused(self.get("/static/" + name), server.NOT_FOUND)


class Headers(ServerCase):
    """S8, the server's half: the same fixed headers on every kind of answer, and never a CORS header."""

    def check(self, reply):
        self.assertEqual([reply.header(name) for name in FIXED],
                         ["no-store", "nosniff", "no-referrer", server.POLICY, "off", "same-origin"])
        self.assertFalse([name for name in reply.headers if name.lower().startswith("access-control-")])
        self.assertTrue(reply.header("Content-Type"))

    def test_every_kind_of_answer_carries_the_policy(self):
        self.assertEqual(server.POLICY, "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                                        "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                                        "frame-ancestors 'none'")
        replies = [self.request("GET", "/api/state", host="evil.example"), self.sign_in(),
                   self.get("/"), self.get("/static/auth.js"), self.get("/api/state"),
                   self.get("/api/doc?path=docs/first-fit.md"),
                   self.get("/api/file?path=docs/figures/residuals.png&k=" + self.dash.picture_key),
                   self.request("GET", "/api/state"), self.get("/api/nothing"), self.post("/api/state", {}),
                   self.post("/api/ask/answer", None, raw=b"x" * (server.BODY_MAX + 1)),
                   self.post("/api/ask/answer", {"id": "A7", "text": "x"}, {"Origin": "null"}),
                   self.request("GET", "/" + "x" * (server.LINE_MAX + 10))]
        with mock.patch.object(state, "answer_tasks", side_effect=RuntimeError("boom")):
            replies.append(self.get("/api/tasks"))
        statuses = {reply.status for reply in replies}
        self.assertTrue({200, 401, 403, 404, 405, 413, 500} <= statuses, statuses)
        for reply in replies:
            self.check(reply)


class Staying(ServerCase):
    """S19, S20 and the caps: an error tells nothing, the log stays small, and the server keeps answering."""

    def test_a_handler_that_raises_answers_failed_with_no_path_and_no_trace(self):
        secret = str(self.root) + "/private/plan.md"
        with mock.patch.object(state, "answer_state", side_effect=RuntimeError(secret)):
            reply = self.get("/api/state")
        self.refused(reply, server.FAILED)
        self.assertEqual(reply.body, b'{"ok": false, "error": "failed"}')
        self.assertEqual(self.get("/api/state").status, 200)
        log = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text(encoding="utf-8")
        self.assertIn("failed RuntimeError", log)
        self.assertNotIn(secret, log)

    def test_the_log_stays_under_its_cap(self):
        log = self.root / paths.LEDGER / paths.DASHBOARD_LOG
        log.write_text("x" * (store.LOG_CAP - 20) + "\n", encoding="utf-8")
        os.chmod(log, paths.FILE_MODE)
        for _ in range(5):
            self.request("GET", "/api/state", host="evil.example")
        self.assertLessEqual(log.stat().st_size, store.LOG_CAP)
        self.assertTrue((self.root / paths.LEDGER / (paths.DASHBOARD_LOG + store.OLDER)).exists())
        self.assertIn("bad-host", log.read_text(encoding="utf-8"))

    def test_an_overlong_request_line_or_headers_are_too_large_and_the_server_stays_up(self):
        self.refused(self.request("GET", "/" + "x" * (server.LINE_MAX + 10)), server.TOO_LARGE)
        self.refused(self.request("GET", "/api/state", {"X-Pad": "y" * (server.HEAD_MAX + 10)}), server.TOO_LARGE)
        self.refused(self.request("GET", "/api/state", {"X-Pad-%d" % i: "y" for i in range(120)}), server.TOO_LARGE)
        self.assertEqual(self.get("/api/state").status, 200)

    def test_a_connection_that_sends_nothing_does_not_hold_up_others(self):
        idle = socket.create_connection((server.ADDRESS, self.dash.port), timeout=5)
        self.addCleanup(idle.close)
        idle.sendall(b"GET /api/state HTTP/1.1\r\n")
        self.assertEqual(self.get("/api/state").status, 200)

    def test_a_request_without_a_version_gets_headers_too(self):
        raw = socket.create_connection((server.ADDRESS, self.dash.port), timeout=5)
        self.addCleanup(raw.close)
        raw.sendall(b"GET /\r\n\r\n")
        answer = raw.recv(4096)
        self.assertTrue(answer.startswith(b"HTTP/1.0 403"), answer[:40])
        self.assertIn(b"Content-Security-Policy", answer)

    def test_a_request_without_a_version_is_refused_as_a_bad_host_even_with_a_host_line_after_it(self):
        raw = socket.create_connection((server.ADDRESS, self.dash.port), timeout=5)
        self.addCleanup(raw.close)
        raw.sendall(b"GET /\r\nHost: 127.0.0.1:%d\r\n\r\n" % self.dash.port)
        answer = b""
        while True:
            got = raw.recv(4096)
            if not got:
                break
            answer += got
        head, _, body = answer.partition(b"\r\n\r\n")
        self.assertTrue(head.startswith(b"HTTP/1.0 403"), head[:40])
        self.assertIn(b"Content-Security-Policy", head)
        self.assertEqual(json.loads(body.decode("ascii")), {"ok": False, "error": server.BAD_HOST})


class PersonsWords(unittest.TestCase):
    """S16 and S18, the server's half: the two writers for the person are called from the write handlers only."""

    def test_the_person_writers_are_called_only_from_the_write_handlers(self):
        calls = []
        for module in (server, state):
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            for func in ast.walk(tree):
                if isinstance(func, ast.FunctionDef):
                    for node in ast.walk(func):
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                                and node.func.attr in ("answer_for_person", "close_for_person"):
                            calls.append((module.__name__.rsplit(".", 1)[1], func.name, node.func.attr))
        self.assertTrue(calls)
        self.assertEqual(sorted(set(calls)), [("server", "_answer", "answer_for_person"),
                                              ("server", "_archive", "close_for_person"),
                                              ("server", "_close", "close_for_person")])


class FixRound(ServerCase):
    """Hostile requests and scripts, each as the request or script that shows the case."""

    def quiet_start(self, root, port):
        dash = server.Dashboard(root, port, open_browser=False)
        with contextlib.redirect_stdout(io.StringIO()):
            code = dash.start()
        if code == 0:
            self.addCleanup(dash.close)
        return dash, code

    def other(self, port=0):
        settings = config.default("0.0.0")
        settings["dashboard"]["port"] = port
        return support.make_project(self.tmp / ("other-%d" % len(list(self.tmp.iterdir()))), settings=settings)

    def test_b1_n2_each_launch_takes_a_random_port_whatever_the_settings_say(self):
        root = self.other(4747)
        self.assertIn((config.UNKNOWN_KEY, config.IGNORED_PORT), config.load(root).problems)
        ports = []
        for _ in range(3):
            dash, code = self.quiet_start(root, None)
            self.assertEqual(code, 0)
            ports.append(dash.port)
            dash.close()
        self.assertTrue(all(server.PORT_LOW <= port <= server.PORT_HIGH for port in ports), ports)
        self.assertEqual(len(set(ports)), 3)

    def test_n2_the_port_is_drawn_at_random_and_fifty_taken_ports_stop_the_start(self):
        holder = socket.socket()
        holder.bind((server.ADDRESS, 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        taken = holder.getsockname()[1]
        drawn = []
        with mock.patch.object(server.secrets, "randbelow", side_effect=lambda n: drawn.append(n) or
                               taken - server.PORT_LOW):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = server.Dashboard(self.other(), None, open_browser=False).start()
        self.assertEqual((code, out.getvalue().strip()), (1, server.NO_PORT_LINE))
        self.assertEqual(drawn, [server.PORT_HIGH - server.PORT_LOW + 1] * server.PORT_TRIES)

    def test_b1_a_port_named_on_the_command_line_is_used_and_said_to_be_weaker(self):
        port = free_port()
        out = io.StringIO()
        dash = server.Dashboard(self.other(), port, open_browser=False)
        with contextlib.redirect_stdout(out):
            self.assertEqual(dash.start(), 0)
        self.addCleanup(dash.close)
        self.assertEqual((dash.port, out.getvalue().splitlines()[0]), (port, server.FIXED_LINE))

    def test_b1_a_service_workers_update_check_gets_a_script_that_removes_it(self):
        reply = self.request("GET", "/sw.js", {"Service-Worker": "script"})
        self.assertEqual((reply.status, reply.header("Content-Type"), reply.body),
                         (200, "text/javascript; charset=utf-8", server.UNREGISTER))
        self.refused(self.request("GET", "/sw.js", {"Service-Worker": "script"}, host="evil.example"),
                     server.BAD_HOST)

    def run_auth(self, controller):
        engine = shutil.which("node") or (str(JSC) if JSC.exists() else None)
        if engine is None:
            self.skipTest("skipped: no JavaScript engine")
        stand_in = """
var said = typeof print === "function" ? print : console.log;
var stored = {}, replaced = [], removed = [], unregistered = [];
var tag = { getAttribute: function (n) { return n === "content" ? "TOKEN" : "X-Header"; },
            parentNode: { removeChild: function () { removed.push(1); } } };
var document = { querySelector: function () { return tag; }, addEventListener: function () {} };
var window = {
  localStorage: { setItem: function (k, v) { stored[k] = v; } },
  location: { port: "4800", replace: function (a) { replaced.push(a); } },
  navigator: { serviceWorker: { controller: %s, getRegistrations: function () {
    return Promise.resolve([{ unregister: function () { unregistered.push(1); } }]); } } }
};
""" % ("{}" if controller else "null")
        report = 'Promise.resolve().then(function () { said(JSON.stringify({stored: stored, replaced: replaced, ' \
                 'removed: removed.length, unregistered: unregistered.length})); });'
        script = self.tmp / "auth-check.js"
        script.write_text(stand_in + (server.STATIC / "auth.js").read_text(encoding="utf-8") + report,
                          encoding="utf-8")
        done = subprocess.run([engine, str(script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        return json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])

    def test_b1_s4_auth_keeps_the_token_under_this_ports_key(self):
        self.assertEqual(self.run_auth(False), {
            "stored": {"dashboard-token-4800": "TOKEN", "dashboard-header-4800": "X-Header"},
            "replaced": ["/"], "removed": 2, "unregistered": 0})

    def test_b1_auth_signs_nothing_in_while_a_service_worker_controls_the_page(self):
        self.assertEqual(self.run_auth(True), {"stored": {}, "replaced": [], "removed": 2, "unregistered": 1})

    def test_b3_a_request_that_drips_is_cut_at_its_deadline(self):
        with mock.patch.object(server, "HEAD_SECONDS", 0.5):
            dash = self.start(self.other(), free_port())
            drip = socket.create_connection((server.ADDRESS, dash.port), timeout=5)
            self.addCleanup(drip.close)
            begun = time.monotonic()
            closed = False
            for char in b"GET /api/state HTTP/1.1\r\nX-Slow: " + b"y" * 40:
                try:
                    drip.sendall(bytes([char]))
                except OSError:
                    closed = True
                    break
                time.sleep(0.1)
                if time.monotonic() - begun > 3:
                    break
            if not closed:
                drip.settimeout(3)
                try:
                    closed = drip.recv(100) == b""
                except OSError:
                    closed = True
        self.assertTrue(closed)
        self.assertLess(time.monotonic() - begun, 3)

    def test_n1_a_connection_past_the_cap_waits_its_turn(self):
        with mock.patch.object(server, "MAX_CONNECTIONS", 2), mock.patch.object(server, "HEAD_SECONDS", 0.5):
            dash = self.start(self.other(), free_port())
            held = []
            for _ in range(2):
                one = socket.create_connection((server.ADDRESS, dash.port), timeout=5)
                self.addCleanup(one.close)
                one.sendall(b"GET / HTTP/1.1\r\n")
                held.append(one)
            time.sleep(0.1)
            begun = time.monotonic()
            reply = self.request("GET", "/", dash=dash)
        self.assertEqual(reply.status, 401)
        self.assertLess(time.monotonic() - begun, 2)

    def test_n1_signed_in_reads_get_through_while_more_than_the_cap_reopen_as_fast_as_they_are_cut(self):
        with mock.patch.object(server, "MAX_CONNECTIONS", 4), mock.patch.object(server, "HEAD_SECONDS", 0.3):
            dash = self.start(self.other(), free_port())
            stop = []

            def flood():
                while not stop:
                    try:
                        one = socket.create_connection((server.ADDRESS, dash.port), timeout=5)
                        one.sendall(b"GET / HTTP/1.1\r\n")
                        one.recv(10)
                        one.close()
                    except OSError:
                        pass
            threads = [threading.Thread(target=flood, daemon=True) for _ in range(6)]
            for thread in threads:
                thread.start()
            time.sleep(0.5)
            reads = []
            try:
                for _ in range(10):
                    try:
                        reads.append(self.request("GET", "/", dash=dash).status)
                    except OSError:
                        reads.append(None)
            finally:
                stop.append(True)
        self.assertGreaterEqual(reads.count(401), 9, reads)

    def test_n3_the_deadline_never_cuts_the_handlers_own_work(self):
        real = state.answer_state

        def slow(project):
            time.sleep(0.8)
            return real(project)
        self.sign_in()
        with mock.patch.object(server, "HEAD_SECONDS", 0.3), \
                mock.patch.object(state, "answer_state", side_effect=slow):
            reply = self.get("/api/state")
        self.assertEqual(reply.status, 200)

    def test_s5_the_launch_file_goes_at_the_first_sign_in(self):
        self.sign_in()
        self.assertFalse((self.run_dir / server.LAUNCH_FILE).exists())
        self.assertTrue((self.run_dir / server.PORT_FILE).exists())

    def test_s5_an_unused_launch_file_goes_after_its_minute(self):
        self.dash.code_at -= server.LAUNCH_SECONDS + 1
        for _ in range(60):
            if not (self.run_dir / server.LAUNCH_FILE).exists():
                break
            time.sleep(0.05)
        self.assertFalse((self.run_dir / server.LAUNCH_FILE).exists())

    def test_m1_m2_a_length_that_is_not_ascii_digits_or_given_twice_is_a_bad_request(self):
        self.sign_in()
        body = json.dumps({"id": "A7", "text": "x"}).encode("utf-8")
        base = self.signed({"Content-Type": "application/json", "Origin": "http://" + self.host()})
        for lengths in (["\u00b2"], [str(len(body)), str(len(body))], ["+%d" % len(body)], [" "], ["1234567"]):
            headers = dict(base, **{"Content-Length": lengths})
            self.refused(self.request("POST", "/api/ask/answer", headers, body), server.BAD_REQUEST)
        self.assertFalse(self.picture().ask("A7")["answered"])

    def test_m3_a_nickname_that_reads_as_an_id_is_refused(self):
        for name in ("\uff3412", "T\u200b12", "\uff41\uff17", "T\u206012"):
            self.refused(self.post("/api/session/name", {"session": "3f9a1c2e", "name": name}), server.NOT_ALLOWED)

    def test_m4_a_run_folder_open_to_others_is_closed_at_the_start(self):
        root = self.other()
        run = root / paths.LEDGER / paths.RUN
        run.mkdir()
        os.chmod(run, 0o777)
        self.quiet_start(root, free_port())
        self.assertEqual(os.lstat(run).st_mode & 0o777, 0o700)

    def test_m5_two_starts_at_once_give_one_server(self):
        root = self.other()
        codes = []
        barrier = threading.Barrier(2)

        def one():
            dash = server.Dashboard(root, 0, open_browser=False)
            barrier.wait(10)
            code = dash.start()
            codes.append(code)
            if code == 0:
                self.addCleanup(dash.close)
        with contextlib.redirect_stdout(io.StringIO()):
            threads = [threading.Thread(target=one, daemon=True) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
        self.assertEqual(sorted(codes), [0, 1])

    def test_m6_a_port_file_naming_a_port_another_program_holds_does_not_stop_a_start(self):
        holder = socket.socket()
        holder.bind((server.ADDRESS, 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        root = self.other()
        run = root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        (run / server.PORT_FILE).write_text("%d\n" % holder.getsockname()[1], encoding="utf-8")
        _, code = self.quiet_start(root, 0)
        self.assertEqual(code, 0)

    def test_m5_a_port_file_that_is_a_link_stops_the_start_and_is_left_alone(self):
        root = self.other()
        run = root / paths.LEDGER / paths.RUN
        run.mkdir(mode=0o700)
        target = self.tmp / "elsewhere.txt"
        target.write_text("kept\n", encoding="utf-8")
        os.symlink(str(target), str(run / server.PORT_FILE))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(server.Dashboard(root, 0, open_browser=False).start(), 1)
        self.assertEqual(out.getvalue().strip(), server.NO_RUN_LINE)
        self.assertEqual(target.read_text(encoding="utf-8"), "kept\n")
        self.assertTrue((run / server.PORT_FILE).is_symlink())

    def test_m9_a_path_whose_case_differs_from_the_name_on_disk_is_not_found(self):
        for path in ("docs/SENSOR-DRIFT.MD", "docs/Sensor-Drift.md", "Docs/sensor-drift.md"):
            reply = self.get("/api/doc?path=" + path)
            self.assertIn(reply.status, (403, 404), path)
            self.assertNotIn(b"html", reply.body)
        self.assertEqual(self.get("/api/doc?path=docs/sensor-drift.md").status, 200)

    def test_a_write_while_the_kit_is_off_answers_off(self):
        self.sign_in()
        os.remove(self.root / paths.LEDGER / paths.LOCAL)
        self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "x"}), server.OFF)

    def test_a_write_that_finds_the_lock_busy_answers_busy(self):
        self.sign_in()
        lock = os.open(str(self.root / paths.LEDGER / paths.LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            self.refused(self.post("/api/ask/answer", {"id": "A7", "text": "x"}), server.BUSY)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
        self.assertEqual(self.post("/api/ask/answer", {"id": "A7", "text": "x"}).status, 200)


# Stored values a page might keep, and a stranger's file might hold: every one must come back as it went in.
HOSTILE = {
    "markup": "<img src=x onerror=alert(1)><b>&amp;</b>",
    "quotes": "\"'`\\\"\\'",
    "script": "</script><script>alert(1)</script><!--",
    "lines": "a\nb\r\nc d e",
    "nul": "a\u0000b\u0007c",
    "wide": "é漢字\U0001F600‮",
    "attr": "\" data-x=\"1\" onload=\"x",
    "long": "x" * 8192,
}


class Prefs(ServerCase):
    """What the dashboard remembers between launches: `.ledger/prefs.local.json`, its two answers and the sign-in."""

    @property
    def prefs_file(self) -> Path:
        return self.root / paths.LEDGER / paths.PREFS

    def plant(self, value, key=None):
        """Write the file as given; a dict of entries is stored with a mark under `key`, this machine's by default."""
        if isinstance(value, dict):
            key = key or config.load_local(self.root).key
            value = {"v": 1, "prefs": value,
                     "mark": store.make_mark(key, paths.PREFS, {"v": 1, "prefs": value})}
        self.prefs_file.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode("utf-8"))
        os.chmod(self.prefs_file, paths.FILE_MODE)

    def relaunch(self):
        """Stop this launch and start a new one on the same project, not yet signed in."""
        self.dash.stopping.set()
        self.dash.thread.join(5)
        self.dash = self.start(self.root)
        self.cookie = self.token = None

    def handed_over(self, reply):
        page = reply.body.decode("utf-8")
        attr = re.search(r'<meta name="dashboard-prefs" content="([^"]*)">', page).group(1)
        self.assertRegex(attr, r"^[ -~]*$")
        self.assertFalse(set(attr) & set("<>\"'"))
        return json.loads(html.unescape(attr))

    def test_without_a_file_the_answer_is_an_empty_object_of_its_version(self):
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
        self.refused(self.request("GET", "/api/prefs", {"Cookie": self.cookie}), server.NOT_SIGNED_IN)
        self.refused(self.get("/api/prefs?name=theme"), server.BAD_REQUEST)

    def test_a_value_set_reads_back_and_an_empty_value_removes_it(self):
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": "dark"}).json(), {"ok": True})
        self.assertEqual(self.post("/api/prefs", {"name": "board.db.tasks", "value": "{\"view\":\"list\"}"}).status,
                         200)
        self.assertEqual(self.get("/api/prefs").json(),
                         {"v": 1, "prefs": {"theme": "dark", "board.db.tasks": "{\"view\":\"list\"}"}})
        self.assertEqual(os.lstat(self.prefs_file).st_mode & 0o777, 0o600)
        self.assertFalse((self.root / paths.LEDGER / paths.PREFS_NEW).exists())
        stored = json.loads(self.prefs_file.read_text(encoding="utf-8"))
        self.assertEqual(list(stored), ["v", "prefs", "mark"])
        signed = {"v": 1, "prefs": stored["prefs"], store.MAC: stored["mark"]}
        self.assertTrue(store.true_mark(config.load_local(self.root).key, paths.PREFS, signed))
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": ""}).json(), {"ok": True})
        self.assertEqual(self.post("/api/prefs", {"name": "never-set", "value": ""}).json(), {"ok": True})
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {"board.db.tasks": "{\"view\":\"list\"}"}})

    def test_every_value_a_post_accepts_comes_back_whole_in_the_answer_and_at_the_next_sign_in(self):
        for name, value in HOSTILE.items():
            self.assertEqual(self.post("/api/prefs", {"name": name, "value": value}).status, 200, name)
        self.assertEqual(self.get("/api/prefs").json()["prefs"], HOSTILE)
        self.relaunch()
        reply = self.sign_in()
        self.assertEqual(self.handed_over(reply), HOSTILE)
        page = reply.body.decode("utf-8")
        self.assertEqual(page.count("<"), server.SIGNED_IN.count("<"))
        self.assertEqual(self.run_auth(html.unescape(re.search(r'name="dashboard-prefs" content="([^"]*)"', page).group(1)),
                                       brand.TOKEN_HEADER)["stored"],
                         dict({"dashboard-token-4800": "TOKEN", "dashboard-header-4800": brand.TOKEN_HEADER},
                              **{brand.HANDLE + "." + name: value for name, value in HOSTILE.items()}))

    def test_a_name_or_value_outside_the_limits_is_a_bad_pref_and_nothing_is_written(self):
        for name in ("", "A", "1a", ".a", "a" * 65, "a/b", "a b", "é", "theme\n", "__proto__"):
            self.refused(self.post("/api/prefs", {"name": name, "value": "x"}), server.BAD_PREF)
        self.refused(self.post("/api/prefs", {"name": "x", "value": "y" * 8193}), server.BAD_PREF)
        for body in ({"name": "x", "value": 7}, {"name": "x"}, {"name": "x", "value": "y", "mark": "z"},
                     {"name": ["x"], "value": "y"}):
            self.refused(self.post("/api/prefs", body), server.BAD_REQUEST)
        # A lone surrogate is refused with every other body that holds one, before the value is looked at.
        self.refused(self.post("/api/prefs", None, raw=b'{"name": "x", "value": "a\\ud800b"}'), server.BAD_REQUEST)
        self.assertFalse(self.prefs_file.exists())
        self.assertEqual(self.post("/api/prefs", {"name": "a" * 64, "value": "y" * 8192}).status, 200)

    def test_a_full_file_refuses_a_new_name_or_a_longer_value_and_still_takes_a_removal(self):
        for n in range(64):
            self.assertEqual(self.post("/api/prefs", {"name": "k%d" % n, "value": "v"}).status, 200, n)
        self.refused(self.post("/api/prefs", {"name": "k64", "value": "v"}), server.PREFS_FULL)
        self.assertEqual(self.post("/api/prefs", {"name": "k3", "value": "changed"}).status, 200)
        self.assertEqual(self.post("/api/prefs", {"name": "k0", "value": ""}).status, 200)
        self.assertEqual(self.post("/api/prefs", {"name": "k64", "value": "v"}).status, 200)
        for n in range(64):
            self.post("/api/prefs", {"name": "k%d" % n, "value": ""})
        for n in range(7):
            self.assertEqual(self.post("/api/prefs", {"name": "b%d" % n, "value": "y" * 8192}).status, 200, n)
        self.refused(self.post("/api/prefs", {"name": "b7", "value": "y" * 8192}), server.PREFS_FULL)
        self.assertEqual(len(self.get("/api/prefs").json()["prefs"]), 8)

    def test_a_prefs_write_is_refused_before_its_body_is_trusted_as_every_write_is(self):
        good = {"name": "theme", "value": "dark"}
        self.refused(self.post("/api/prefs", good, {"Origin": "http://evil.example"}), server.BAD_ORIGIN)
        self.refused(self.post("/api/prefs", good, {"Origin": None}), server.BAD_ORIGIN)
        self.refused(self.post("/api/prefs", good, {"Content-Type": "text/plain"}), server.BAD_REQUEST)
        self.refused(self.post("/api/prefs", good, {brand.TOKEN_HEADER: None}), server.NOT_SIGNED_IN)
        self.refused(self.post("/api/prefs", None, raw=json.dumps({"name": "x", "value": "y" * server.BODY_MAX})
                               .encode("utf-8")), server.TOO_LARGE)
        self.refused(self.request("PUT", "/api/prefs", self.signed(), b"{}"), server.BAD_METHOD)
        (self.run_dir / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
        self.refused(self.post("/api/prefs", good), server.PAUSED)
        os.remove(self.run_dir / store.PAUSED_MARK)
        os.remove(self.root / paths.LEDGER / paths.LOCAL)
        self.refused(self.post("/api/prefs", good), server.OFF)
        self.assertFalse(self.prefs_file.exists())

    def test_a_prefs_write_that_finds_the_lock_busy_answers_busy(self):
        self.sign_in()
        lock = os.open(str(self.root / paths.LEDGER / paths.LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            self.refused(self.post("/api/prefs", {"name": "theme", "value": "dark"}), server.BUSY)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
        self.assertFalse(self.prefs_file.exists())

    def test_a_prefs_write_adds_no_record_line_and_no_mark_and_no_value_is_logged(self):
        before = {name: (self.root / paths.LEDGER / name).read_bytes() for name in paths.RECORDS}
        secret = "remembered-" + "Q7x" * 5
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": secret}).status, 200)
        self.refused(self.post("/api/prefs", {"name": "Bad", "value": secret}), server.BAD_PREF)
        self.plant(b"{not json " + secret.encode("ascii"))
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
        self.assertEqual({name: (self.root / paths.LEDGER / name).read_bytes() for name in paths.RECORDS}, before)
        self.post("/api/prefs", {"name": "theme", "value": secret})
        self.assertEqual(list(json.loads(self.prefs_file.read_text(encoding="utf-8"))), ["v", "prefs", "mark"])
        logged = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text(encoding="utf-8")
        self.assertNotIn(secret, logged)
        self.assertIn(server.BAD_PREF, logged)
        self.assertIn("prefs-damaged", logged)

    def test_a_damaged_or_oversized_file_answers_the_entries_that_pass_and_logs_one_fixed_word(self):
        whole_fails = [b"not json", b"[]", json.dumps({"v": 2, "prefs": {"a": "b"}}).encode(),
                       json.dumps({"v": 1, "prefs": ["a"]}).encode(), json.dumps({"v": 1, "prefs": {}, "x": 1}).encode(),
                       json.dumps({"v": 1, "prefs": {"a": "b" * 140000}}).encode(), b"\xff\xfe", b"[" * 100000]
        for raw in whole_fails:
            self.plant(raw)
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}}, raw[:30])
        mixed = {"theme": "dark", "Bad": "x", "n": 7, "long": "y" * 8193, "ok.two": "fine", "a" * 65: "x"}
        self.plant(mixed)
        os.remove(self.root / paths.LEDGER / paths.DASHBOARD_LOG)
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {"theme": "dark", "ok.two": "fine"}})
        logged = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text(encoding="utf-8").split()
        self.assertEqual(logged.count("prefs-damaged"), 1)
        many = {"k%d" % n: "v" for n in range(70)}
        self.plant(many)
        self.assertEqual(list(self.get("/api/prefs").json()["prefs"]), ["k%d" % n for n in range(64)])
        self.plant({"a": "x\ud800y", "\ud800": "w", "b": "z"})
        reply = self.get("/api/prefs")
        self.assertEqual(reply.json()["prefs"], {"b": "z"})
        self.relaunch()
        self.assertEqual(self.handed_over(self.sign_in()), {"b": "z"})

    def test_while_the_records_are_paused_or_off_the_file_is_not_opened_and_the_answer_is_empty(self):
        self.plant({"theme": "dark"})
        (self.run_dir / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
        with mock.patch.object(server.prefs, "read", side_effect=AssertionError("read while paused")):
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
            self.relaunch()
            (self.run_dir / store.PAUSED_MARK).write_text("tracked\n", encoding="utf-8")
            self.assertEqual(self.handed_over(self.sign_in()), {})
            os.remove(self.run_dir / store.PAUSED_MARK)
            os.remove(self.root / paths.LEDGER / paths.LOCAL)
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
        self.assertEqual(json.loads(self.prefs_file.read_text(encoding="utf-8"))["prefs"], {"theme": "dark"})

    def test_the_sign_in_hands_over_the_stored_entries_and_the_page_keeps_them_under_its_prefix(self):
        self.plant({"theme": "dark", "fold.home": "1"})
        self.relaunch()
        reply = self.sign_in()
        self.assertEqual(self.handed_over(reply), {"theme": "dark", "fold.home": "1"})
        self.assertIn('<meta name="dashboard-prefs" content="{&quot;theme&quot;: &quot;dark&quot;, '
                      '&quot;fold.home&quot;: &quot;1&quot;}">', reply.body.decode("utf-8"))

    def test_a_prefs_file_git_lists_pauses_the_records_and_is_never_read_into_an_answer_or_the_sign_in(self):
        if shutil.which("git") is None:
            self.skipTest("skipped: git is not installed")
        other = support.make_project(self.tmp / "listed", settings=config.default("0.0.0"))
        secret = "listed-" + "Zk4" * 5
        target = other / paths.LEDGER / paths.PREFS
        key = config.load_local(other).key
        target.write_text(json.dumps({"v": 1, "prefs": {"theme": secret}, "mark": store.make_mark(
            key, paths.PREFS, {"v": 1, "prefs": {"theme": secret}})}), encoding="utf-8")
        os.chmod(target, paths.FILE_MODE)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q"], ["add", "-f", paths.LEDGER + "/" + paths.PREFS]):
            subprocess.run(["git", *args], cwd=str(other), env=env, check=True, capture_output=True, timeout=30)
        with mock.patch.object(server.prefs, "read", side_effect=AssertionError("a listed file was read")):
            self.dash.stopping.set()
            self.dash.thread.join(5)
            self.root = other
            self.dash = self.start(other)
            self.assertEqual(store.gate(other).state, store.PAUSED)
            reply = self.sign_in()
            self.assertEqual(self.handed_over(reply), {})
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
            self.refused(self.post("/api/prefs", {"name": "theme", "value": "x"}), server.PAUSED)
        self.assertNotIn(secret.encode("ascii"), reply.body)

    def test_the_favicon_address_answers_the_32_pixel_icon_behind_the_sign_in(self):
        icon = (server.STATIC / "icon-32.png").read_bytes()
        reply = self.get("/favicon.ico")
        self.assertEqual((reply.status, reply.header("Content-Type"), reply.body), (200, "image/png", icon))
        for name in ("icon.svg", "icon-32.png", "icon-180.png"):
            self.assertEqual(self.get("/static/" + name).status, 200, name)
        for path in ("/favicon.ico", "/static/icon.svg", "/static/icon-32.png", "/static/icon-180.png"):
            self.assertEqual(self.get(path).header("Cross-Origin-Resource-Policy"), "same-origin", path)
            self.refused(self.request("GET", path), server.NOT_SIGNED_IN)
        self.refused(self.request("POST", "/favicon.ico", {"Cookie": self.cookie}, b""), server.BAD_METHOD)
        self.refused(self.request("GET", "/favicon.ico", {"Cookie": self.cookie}, host="evil.example"),
                     server.BAD_HOST)

    def test_init_a_tidy_and_removing_another_piece_leave_the_prefs_file_as_it_is_and_removing_the_dashboard_takes_it(self):
        other = support.make_project(self.tmp / "tools", settings=config.default("0.0.0"))
        target = other / paths.LEDGER / paths.PREFS
        text = json.dumps({"v": 1, "prefs": {"theme": "dark"}})
        target.write_text(text, encoding="utf-8")
        os.chmod(target, 0o644)
        for args in (["init"], ["doctor", "--tidy"], ["remove", "reporting"]):
            done = support.run_tool(args, other)
            self.assertIn(done.returncode, (0, 1), (args, done.stderr))
            self.assertEqual(target.read_text(encoding="utf-8"), text, args)
        self.assertEqual(os.lstat(target).st_mode & 0o777, 0o600)
        done = support.run_tool(["remove", "dashboard"], other)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(target.exists())

    def test_every_write_heavy_in_control_characters_comes_back_or_is_refused_as_full(self):
        accepted, refused = [], 0
        for number in range(24):
            reply = self.post("/api/prefs", {"name": "c%02d" % number, "value": "\x01" * 2700})
            if reply.status == 200:
                accepted.append("c%02d" % number)
            else:
                self.refused(reply, server.PREFS_FULL)
                refused += 1
        self.assertTrue(accepted and refused)
        self.assertLessEqual(self.prefs_file.stat().st_size, prefs_module.FILE_MAX)
        self.assertEqual(sorted(self.get("/api/prefs").json()["prefs"]), accepted)
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": "dark"}).status, 200)
        self.assertEqual(sorted(self.get("/api/prefs").json()["prefs"]), accepted + ["theme"])

    def test_a_write_that_finds_the_stored_file_unreadable_logs_the_reads_word(self):
        self.plant(b"{not json")
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": "dark"}).status, 200)
        logged = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text().split()
        self.assertIn(prefs_module.DAMAGED, logged)

    def test_a_folder_at_either_name_answers_failed_writes_nothing_and_logs_one_word(self):
        for name in (paths.PREFS, paths.PREFS_NEW):
            folder = self.root / paths.LEDGER / name
            folder.mkdir()
            try:
                listed = lambda: sorted(set(os.listdir(self.root / paths.LEDGER)) - {paths.LOCK, paths.DASHBOARD_LOG})
                before = listed()
                self.refused(self.post("/api/prefs", {"name": "theme", "value": "dark"}), server.FAILED)
                self.assertEqual(listed(), before, name)
                self.assertTrue(folder.is_dir())
                log = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text()
                self.assertIn(prefs_module.BLOCKED, log.split())
                self.assertNotIn("Error", log)
            finally:
                folder.rmdir()
        self.assertEqual(self.post("/api/prefs", {"name": "theme", "value": "dark"}).status, 200)

    def test_a_prefs_file_a_newer_kit_wrote_reads_as_empty_and_is_never_written_over(self):
        text = json.dumps({"v": 2, "prefs": {"theme": "dark"}, "mark": "0" * 64})
        self.plant(text.encode("utf-8"))
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
        self.refused(self.post("/api/prefs", {"name": "theme", "value": "light"}), server.PREFS_NEWER)
        self.assertEqual(self.prefs_file.read_text(encoding="utf-8"), text)
        self.assertIn(prefs_module.NEWER, (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text())

    def test_a_file_without_a_true_mark_holds_nothing_in_the_answer_or_at_the_sign_in(self):
        other_key = bytes(range(32))
        unmarked = {"v": 1, "prefs": {"theme": "dark"}}
        true_for_other = store.make_mark(config.load_local(self.root).key, paths.PREFS,
                                         {"v": 1, "prefs": {"theme": "light"}})
        for planted in (unmarked, dict(unmarked, mark="0" * 64), dict(unmarked, mark=true_for_other)):
            self.plant(json.dumps(planted).encode("utf-8"))
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}}, planted)
        self.plant({"theme": "dark"}, key=other_key)
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
        self.relaunch()
        self.assertEqual(self.handed_over(self.sign_in()), {})
        logged = (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text(encoding="utf-8")
        self.assertIn("prefs-unmarked", logged)
        self.assertNotIn("dark", logged)
        self.assertEqual(self.post("/api/prefs", {"name": "fold.home", "value": "1"}).status, 200)
        self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {"fold.home": "1"}})

    def test_with_no_key_nothing_is_read_and_a_prefs_write_is_refused_as_off(self):
        self.plant({"theme": "dark"})
        local = self.root / paths.LEDGER / paths.LOCAL
        value = json.loads(local.read_text())
        del value["key"]
        local.write_text(json.dumps(value))
        with mock.patch.object(server.prefs, "read", side_effect=AssertionError("read with no key")):
            self.assertEqual(self.get("/api/prefs").json(), {"v": 1, "prefs": {}})
            self.refused(self.post("/api/prefs", {"name": "theme", "value": "light"}), server.OFF)
            self.relaunch()
            self.assertEqual(self.handed_over(self.sign_in()), {})

    def test_the_hand_over_never_costs_the_sign_in(self):
        self.plant({"theme": "\"><script>alert(1)</script>", "x": "&quot;" * 2000})
        with mock.patch.object(server.prefs, "read", side_effect=RuntimeError("broken")):
            self.relaunch()
            reply = self.sign_in()
        self.assertEqual(self.handed_over(reply), {})
        self.assertEqual(self.get("/api/state").status, 200)
        self.relaunch()
        reply = self.sign_in()
        self.assertEqual(reply.body.decode("utf-8").count("<"), server.SIGNED_IN.count("<"))
        self.assertEqual(self.handed_over(reply)["theme"], "\"><script>alert(1)</script>")
        self.refused(self.request("GET", self.address), server.NOT_SIGNED_IN)

    def test_the_prefix_auth_works_out_is_the_one_kit_js_uses(self):
        engine = shutil.which("node") or (str(JSC) if JSC.exists() else None)
        if engine is None:
            self.skipTest("skipped: no JavaScript engine")
        headers = [brand.TOKEN_HEADER, "X-Kit-Token", "X-Ab1-Token", "X-1a-Token", "nonsense", ""]
        for header in headers:
            stored = self.run_auth('{"p": "1"}', header)["stored"]
            by_auth = [key[:-1] for key, value in stored.items() if key.endswith(".p") and value == "1"]
            stand_in = """
var said = typeof print === "function" ? print : console.log;
var header = %s;
var window = { localStorage: { getItem: function (k) { return k === "dashboard-header-4800" ? header : null; } },
               location: { port: "4800" }, navigator: {} };
var document = {};
""" % json.dumps(header)
            script = self.tmp / "kit-prefix.js"
            script.write_text(stand_in + (server.STATIC / "kit.js").read_text(encoding="utf-8")
                              + "\nsaid(JSON.stringify(Kit.prefix()));\n", encoding="utf-8")
            done = subprocess.run([engine, str(script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            by_kit = json.loads(done.stdout.decode("utf-8").strip().split("\n")[-1])
            self.assertEqual(by_auth, [by_kit], header)

    def run_auth(self, prefs_attr, header):
        engine = shutil.which("node") or (str(JSC) if JSC.exists() else None)
        if engine is None:
            self.skipTest("skipped: no JavaScript engine")
        attrs = {"content": "TOKEN", "data-header": header, "data-prefs": prefs_attr}
        stand_in = """
var said = typeof print === "function" ? print : console.log;
var stored = {}, replaced = [];
var attrs = %s;
function meta(own) {
  return { getAttribute: function (n) { return Object.prototype.hasOwnProperty.call(own, n) ? own[n] : null; },
           parentNode: { removeChild: function () {} } };
}
var token = meta({content: attrs.content, "data-header": attrs["data-header"]});
var memo = meta({content: attrs["data-prefs"]});
var document = { querySelector: function (s) { return s.indexOf("dashboard-prefs") >= 0 ? memo : token; },
                 addEventListener: function () {} };
var window = {
  localStorage: { setItem: function (k, v) { stored[k] = v; } },
  location: { port: "4800", replace: function (a) { replaced.push(a); } },
  navigator: {}
};
""" % json.dumps(attrs)
        report = "said(JSON.stringify({stored: stored, replaced: replaced}));"
        script = self.tmp / "auth-prefs.js"
        script.write_text(stand_in + (server.STATIC / "auth.js").read_text(encoding="utf-8") + report,
                          encoding="utf-8")
        done = subprocess.run([engine, str(script)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        found = json.loads(done.stdout.decode("utf-8").strip().split("\n")[-1])
        self.assertEqual(found["replaced"], ["/"])
        return found

    def test_auth_keeps_only_well_named_string_entries_and_a_bad_hand_over_changes_nothing(self):
        token = {"dashboard-token-4800": "TOKEN", "dashboard-header-4800": "X-Kit-Token"}
        given = json.dumps({"theme": "dark", "Bad": "x", "n": 7, "__proto__": "x", "ok": ""})
        self.assertEqual(self.run_auth(given, "X-Kit-Token")["stored"], dict(token, **{"kit.theme": "dark", "kit.ok": ""}))
        for bad in ("", "not json", "[1]", "null", "\"text\""):
            self.assertEqual(self.run_auth(bad, "X-Kit-Token")["stored"], token, bad)
        self.assertEqual(self.run_auth('{"theme": "dark"}', "nonsense")["stored"],
                         {"dashboard-token-4800": "TOKEN", "dashboard-header-4800": "nonsense", "kit.theme": "dark"})



# ---------------------------------------------------------------- the sign-in when the address lasts

class Loopbacks(ServerCase):
    """Both loopback addresses are held while the dashboard runs, in every mode."""

    def test_neither_address_can_be_taken_by_another_program_while_it_runs(self):
        self.assertIsNotNone(self.dash.httpd.second)
        self.assertEqual(self.dash.httpd.second.getsockname()[:2], ("::1", self.dash.port))
        for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            other = socket.socket(family, socket.SOCK_STREAM)
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with self.assertRaises(OSError) as raised:
                other.bind((address, self.dash.port))
            other.close()
            self.assertEqual(raised.exception.errno, errno.EADDRINUSE, address)

    def test_a_request_on_the_second_address_is_answered(self):
        conn = http.client.HTTPConnection("::1", self.dash.port, timeout=5)
        conn.request("GET", "/", headers={"Host": "localhost:%d" % self.dash.port})
        reply = conn.getresponse()
        self.assertEqual((reply.status, reply.read().decode("utf-8")), (401, server.SIGNED_OUT_PAGE))
        conn.close()

    def test_a_fixed_port_taken_on_the_second_address_stops_the_start_with_its_sentence(self):
        holder = socket.socket(socket.AF_INET6)
        holder.bind(("::1", 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        taken = holder.getsockname()[1]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.Dashboard(support.make_project(self.tmp / "other"), taken, open_browser=False).start()
        self.assertEqual((code, out.getvalue().splitlines()[-1]), (1, server.TAKEN6_LINE % taken))

    def test_a_machine_without_the_second_address_logs_one_line_and_serves_on_the_first(self):
        other = support.make_project(self.tmp / "other")
        with mock.patch.object(server._Server, "_bind_six", return_value=None):
            dash = server.Dashboard(other, free_port(), open_browser=False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dash.start(), 0)
        self.addCleanup(dash.close)
        self.assertIsNone(dash.httpd.second)
        self.assertIn("no-ipv6-loopback", (other / paths.LEDGER / paths.DASHBOARD_LOG).read_text())

    def test_pick_draws_from_20000_to_29999_and_checks_both_addresses(self):
        holder = socket.socket(socket.AF_INET6)
        holder.bind(("::1", 0))
        self.addCleanup(holder.close)
        taken = holder.getsockname()[1]
        self.assertFalse(server.can_bind(taken))
        draws = iter([taken - config.PICK_LOW, 5])
        with mock.patch.object(server.secrets, "randbelow", side_effect=lambda n: next(draws)) as drawn:
            self.assertEqual(server.pick_port(), config.PICK_LOW + 5)
        self.assertEqual(drawn.call_args[0][0], config.PICK_HIGH - config.PICK_LOW + 1)


class Browsers(ServerCase):
    """A fresh link for a running dashboard, up to four browsers, and a sign-out of all."""

    def wait_for(self, test, seconds=5.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not test():
            time.sleep(0.02)
        return test()

    def ask_open(self):
        before = self.launch_address() if (self.run_dir / server.LAUNCH_FILE).exists() else None
        (self.run_dir / paths.RUN_OPEN).write_text("", encoding="utf-8")
        self.assertTrue(self.wait_for(lambda: not (self.run_dir / paths.RUN_OPEN).exists()
                                      and (self.run_dir / server.LAUNCH_FILE).exists()
                                      and self.launch_address() not in (None, before)))
        return self.launch_address()

    def browser(self, address):
        reply = self.request("GET", address)
        self.assertEqual(reply.status, 200)
        cookie = reply.header("Set-Cookie").split(";")[0]
        token = re.search(r'name="dashboard-token" content="([^"]+)"', reply.body.decode("utf-8")).group(1)
        return cookie, token

    def state(self, cookie, token):
        headers = {"Cookie": cookie}
        headers[brand.TOKEN_HEADER] = token
        return self.request("GET", "/api/state", headers).status

    def test_open_gives_a_fresh_link_and_the_spent_one_stays_spent(self):
        first = self.launch_address()
        one = self.browser(first)
        second = self.ask_open()
        self.assertNotEqual(first, second)
        self.refused(self.request("GET", first), server.NOT_SIGNED_IN)
        two = self.browser(second)
        self.assertEqual((self.state(*one), self.state(*two)), (200, 200))
        self.refused(self.request("GET", second), server.NOT_SIGNED_IN)

    def test_a_fifth_browser_drops_the_oldest(self):
        signed = [self.browser(self.launch_address())]
        for _ in range(4):
            signed.append(self.browser(self.ask_open()))
        self.assertEqual([self.state(*one) for one in signed], [401, 200, 200, 200, 200])
        self.assertEqual(len(self.dash.browsers), signin.MOST)

    def test_one_browsers_cookie_with_anothers_token_opens_nothing(self):
        one = self.browser(self.launch_address())
        two = self.browser(self.ask_open())
        self.assertEqual(self.state(one[0], two[1]), 401)
        self.assertEqual(self.state(two[0], one[1]), 401)

    def test_signout_signs_every_browser_out_and_removes_its_request(self):
        one = self.browser(self.launch_address())
        two = self.browser(self.ask_open())
        (self.run_dir / paths.RUN_SIGNOUT).write_text("", encoding="utf-8")
        self.assertTrue(self.wait_for(lambda: not (self.run_dir / paths.RUN_SIGNOUT).exists()))
        self.assertEqual((self.state(*one), self.state(*two)), (401, 401))
        self.assertIn("signed-out", (self.root / paths.LEDGER / paths.DASHBOARD_LOG).read_text())

    def test_a_request_file_that_is_a_link_is_never_followed_and_its_target_never_read(self):
        target = self.tmp / "target"
        target.write_text("unchanged", encoding="utf-8")
        os.chmod(target, 0o000)
        self.addCleanup(os.chmod, target, 0o600)
        os.symlink(str(target), str(self.run_dir / paths.RUN_OPEN))
        self.assertTrue(self.wait_for(lambda: not os.path.lexists(str(self.run_dir / paths.RUN_OPEN))))
        os.chmod(target, 0o600)
        self.assertEqual(target.read_text(), "unchanged")

    def test_the_ready_file_names_the_process_and_port_and_goes_at_the_stop(self):
        ready = self.run_dir / paths.RUN_READY
        self.assertTrue(self.wait_for(lambda: os.path.isfile(ready) and ready.read_text() != ""))
        self.assertEqual(ready.read_text(), "%d %d\n" % (os.getpid(), self.dash.port))
        self.assertEqual(stat.S_IMODE(os.lstat(ready).st_mode), 0o600)
        self.assertEqual(service.ready_port(self.root), self.dash.port)
        (self.run_dir / server.STOP_FILE).write_text("", encoding="utf-8")
        self.dash.thread.join(5)
        self.assertFalse(ready.exists())
        self.assertIsNone(service.ready_port(self.root))


class Remembered(support.ProjectCase):
    """With dashboard.remember, a fixed port's browsers stay signed in across restarts for up to 30 days."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.dict(os.environ, {clock.PIN: support.PINNED}),
                      mock.patch.object(accounts, "count", return_value=accounts.Count(0))):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = support.make_project(self.tmp / "project")
        self.port = free_port()
        self.choose({config.PORT: self.port, config.REMEMBER: True})

    def choose(self, choices):
        raw = config.raw_local(self.root)
        (self.root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(config.with_choices(raw, choices)))

    def started(self, port=None):
        dash = server.Dashboard(self.root, port, open_browser=False)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dash.start(), 0)
        dash.httpd.timeout = 0.02
        dash.thread = threading.Thread(target=dash.run, daemon=True)
        dash.thread.start()
        self.addCleanup(lambda: (dash.stopping.set(), dash.thread.join(5)))
        return dash

    def stop(self, dash):
        dash.stopping.set()
        dash.thread.join(5)

    def sign_in(self, dash):
        text = (self.root / paths.LEDGER / paths.RUN / server.LAUNCH_FILE).read_text(encoding="utf-8")
        address = re.search(r'url=http://127\.0\.0\.1:\d+(/auth\?code=[^"]+)"', text).group(1)
        reply = self.ask(dash, address, {})
        cookie = reply.header("Set-Cookie")
        token = re.search(r'name="dashboard-token" content="([^"]+)"', reply.body.decode("utf-8")).group(1)
        return cookie, token

    def ask(self, dash, path, headers):
        conn = http.client.HTTPConnection("127.0.0.1", dash.port, timeout=5)
        conn.request("GET", path, headers=dict({"Host": "127.0.0.1:%d" % dash.port}, **headers))
        reply = conn.getresponse()
        out = Reply(reply.status, reply.headers, reply.read())
        conn.close()
        return out

    def state(self, dash, cookie, token):
        headers = {"Cookie": cookie.split(";")[0]}
        headers[brand.TOKEN_HEADER] = token
        return self.ask(dash, "/api/state", headers).status

    def test_the_cookie_carries_a_max_age_of_30_days_by_the_real_clock(self):
        dash = self.started()
        cookie, _ = self.sign_in(dash)
        age = int(re.search(r"Max-Age=(\d+)", cookie).group(1))
        self.assertTrue(signin.SECONDS - 5 <= age <= signin.SECONDS, age)
        ends = dash.browsers[-1].ends
        self.assertTrue(abs(ends - (time.time() + signin.SECONDS)) < 5, "the pinned clock reached the sign-in")

    def test_a_browser_stays_signed_in_across_a_restart_on_the_same_port_and_key(self):
        dash = self.started()
        cookie, token = self.sign_in(dash)
        self.stop(dash)
        again = self.started()
        self.assertEqual(self.state(again, cookie, token), 200)

    def test_the_file_holds_hashes_only_is_the_users_alone_and_carries_a_true_mark(self):
        dash = self.started()
        cookie, token = self.sign_in(dash)
        stored = self.root / paths.LEDGER / paths.SIGNIN
        text = stored.read_text()
        self.assertEqual(stat.S_IMODE(os.lstat(stored).st_mode), 0o600)
        self.assertNotIn(cookie.split(";")[0].split("=")[1], text)
        self.assertNotIn(token, text)
        value = json.loads(text)
        self.assertEqual((value["port"], len(value["browsers"])), (self.port, 1))
        self.assertEqual(value["browsers"][0]["cookie"], signin.digest(cookie.split(";")[0].split("=")[1]))

    def test_another_port_a_new_key_a_changed_line_or_a_lapsed_time_reads_as_nobody(self):
        dash = self.started()
        cookie, token = self.sign_in(dash)
        self.stop(dash)
        key = config.load_local(self.root).key
        self.assertEqual(len(signin.read(self.root, key, self.port)), 1)
        self.assertEqual(signin.read(self.root, key, self.port + 1), [])
        self.assertEqual(signin.read(self.root, b"k" * 32, self.port), [])
        stored = self.root / paths.LEDGER / paths.SIGNIN
        good = stored.read_text()
        value = json.loads(good)
        value["browsers"][0]["ends"] += 86400
        stored.write_text(json.dumps(value))
        self.assertEqual(signin.read(self.root, key, self.port), [])
        stored.write_text(good)
        with mock.patch.object(signin, "now", return_value=time.time() + signin.SECONDS + 1):
            self.assertEqual(signin.read(self.root, key, self.port), [])
        self.assertEqual(len(signin.read(self.root, key, self.port)), 1)

    def test_without_the_choice_nothing_is_written_and_a_restart_signs_in_anew(self):
        self.choose({config.PORT: self.port})
        dash = self.started()
        cookie, token = self.sign_in(dash)
        self.assertNotIn("Max-Age", cookie)
        self.assertFalse((self.root / paths.LEDGER / paths.SIGNIN).exists())
        self.stop(dash)
        self.assertEqual(self.state(self.started(), cookie, token), 401)

    def test_signout_forgets_the_remembered_browsers(self):
        dash = self.started()
        cookie, token = self.sign_in(dash)
        dash.sign_out_all()
        self.assertFalse((self.root / paths.LEDGER / paths.SIGNIN).exists())
        self.assertEqual(self.state(dash, cookie, token), 401)


class ChoicesSeen(support.ProjectCase):
    """One fixed log line when the choices a server starts with differ from those of its last start."""

    def test_the_line_is_written_once_per_change(self):
        root = support.make_project(self.tmp / "project")
        log = root / paths.LEDGER / paths.DASHBOARD_LOG

        def start():
            dash = server.Dashboard(root, free_port(), open_browser=False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dash.start(), 0)
            dash.close()
            return log.read_text().count("choices-changed")

        self.assertEqual(start(), 0)
        raw = config.raw_local(root)
        (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(config.with_choices(raw, {config.READS: True})))
        self.assertEqual((start(), start()), (1, 1))
        (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(raw))
        self.assertEqual(start(), 2)


class ReadersWiring(ServerCase):
    """The two routes and the one call into the readers, by their names."""

    def test_the_readers_start_once_with_the_project_and_its_choices(self):
        from hitw.dashboard import readers
        seen = []
        with mock.patch.object(readers, "start", side_effect=lambda root, choices: seen.append((root, choices))):
            other = support.make_project(self.tmp / "other")
            dash = server.Dashboard(other, free_port(), open_browser=False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dash.start(), 0)
            dash.close()
        self.assertEqual(seen, [(other.resolve(), {})])

    def test_the_log_and_files_routes_answer_the_readers_object_or_their_fixed_word(self):
        from hitw.dashboard import readers
        with mock.patch.object(readers, "log", return_value={"entries": []}) as log, \
                mock.patch.object(readers, "files", return_value=server.UNKNOWN_ID):
            reply = self.get("/api/session/log?session=3f9a1c2e&start=0")
            self.assertEqual((reply.status, reply.json()), (200, {"entries": []}))
            self.assertEqual(log.call_args[0][1], {"session": "3f9a1c2e", "start": "0"})
            self.refused(self.get("/api/session/files?session=3f9a1c2e"), server.UNKNOWN_ID)
        with mock.patch.object(readers, "log", return_value="not-a-word"):
            self.refused(self.get("/api/session/log?session=x"), server.FAILED)
        with mock.patch.object(readers, "log", side_effect=RuntimeError("leak me")):
            reply = self.get("/api/session/log?session=x")
            self.refused(reply, server.FAILED)
            self.assertNotIn(b"leak", reply.body)
        self.refused(self.get("/api/session/log?a=1&a=2"), server.BAD_REQUEST)
        self.refused(self.post("/api/session/log", {}), server.BAD_METHOD)

    def test_the_routes_need_the_token_as_every_read_does(self):
        self.sign_in()
        self.refused(self.request("GET", "/api/session/files", {"Cookie": self.cookie}), server.NOT_SIGNED_IN)


class OpenPage(support.ProjectCase):
    """The launch file opens through the system's own opener by full path, with the link one argument; whatever
    BROWSER names is never run, by the kit or by the opener it starts."""

    def script(self, name: str, body: str) -> Path:
        path = self.tmp / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        os.chmod(str(path), 0o700)
        return path

    def setUp(self):
        super().setUp()
        self.ran = self.tmp / "browser-ran"
        browser = self.script("browser", 'echo ran > "%s"\n' % self.ran)
        patch = mock.patch.dict(os.environ, {"BROWSER": str(browser)})
        patch.start()
        self.addCleanup(patch.stop)
        self.launch = self.tmp / "launch.html"
        self.launch.write_text("x", encoding="utf-8")

    def test_the_opener_gets_the_link_as_its_one_argument_and_no_browser_variable(self):
        seen = self.tmp / "seen"
        fake = self.script("opener", 'printf "%%s\\n" "$#" "$1" "${BROWSER-unset}" > "%s"\n' % seen)
        with mock.patch.object(server, "opener", return_value=str(fake)):
            self.assertTrue(server.open_page(self.launch))
        self.assertEqual(seen.read_text().splitlines(), ["1", self.launch.as_uri(), "unset"])
        self.assertFalse(self.ran.exists())

    def test_without_an_opener_nothing_runs_and_the_caller_prints_the_link(self):
        with mock.patch.object(server, "opener", return_value=None):
            self.assertFalse(server.open_page(self.launch))
        self.assertFalse(self.ran.exists())

    def test_an_opener_that_fails_reads_as_not_opened(self):
        fake = self.script("opener", "exit 3\n")
        with mock.patch.object(server, "opener", return_value=str(fake)):
            self.assertFalse(server.open_page(self.launch))
        self.assertFalse(self.ran.exists())

    def test_the_opener_is_the_systems_by_full_path_or_none(self):
        with mock.patch.object(server.sys, "platform", "darwin"), \
                mock.patch.object(server.os.path, "isfile", return_value=True), \
                mock.patch.object(server.os, "access", return_value=True):
            self.assertEqual(server.opener(), "/usr/bin/open")
        with mock.patch.object(server.sys, "platform", "linux"), \
                mock.patch.object(server.os.path, "isfile", return_value=True), \
                mock.patch.object(server.os, "access", return_value=True):
            self.assertEqual(server.opener(), "/usr/bin/xdg-open")
        with mock.patch.object(server.sys, "platform", "linux"), \
                mock.patch.object(server, "LINUX_OPENER", str(self.tmp / "no-such-opener")):
            self.assertIsNone(server.opener())
        with mock.patch.object(server.sys, "platform", "win32"):
            self.assertIsNone(server.opener())


class SharedMachine(support.ProjectCase):
    """At every start the other accounts are counted while a fixed port or a remembered sign-in is chosen: with others
    and no shared_ok a typed start runs on demand and a service's start refuses with its fixed code."""

    def setUp(self):
        super().setUp()
        pin = mock.patch.dict(os.environ, {clock.PIN: support.PINNED})
        pin.start()
        self.addCleanup(pin.stop)
        self.root = support.make_project(self.tmp / "project")
        self.port = free_port()

    def choose(self, choices):
        raw = config.raw_local(self.root)
        (self.root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(config.with_choices(raw, choices)))

    def start(self, others, as_service=False):
        dash = server.Dashboard(self.root, None, open_browser=False, as_service=as_service)
        said = io.StringIO()
        with mock.patch.object(accounts, "count", return_value=accounts.Count(others)) as counted, \
                contextlib.redirect_stdout(said):
            self.assertEqual(dash.start(), 0)
        if dash.httpd is not None:
            self.addCleanup(lambda: (dash.httpd.server_close(), dash._release()))
        return dash, said.getvalue(), counted.call_count

    def log(self):
        path = self.root / paths.LEDGER / paths.DASHBOARD_LOG
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_a_typed_start_with_others_runs_on_a_new_port_without_remembering_and_says_why(self):
        self.choose({config.PORT: self.port, config.REMEMBER: True})
        dash, said, counted = self.start(2)
        self.assertEqual(counted, 1)
        self.assertNotEqual(dash.port, self.port)
        self.assertFalse(dash.remember)
        self.assertNotIn(config.PORT, dash.choices)
        self.assertIn(server.SHARED_START_LINE % ("2 other accounts", brand.HANDLE, brand.HANDLE), said)
        self.assertNotIn(server.FIXED_LINE, said)
        self.assertEqual(self.log().count("shared-on-demand"), 1)

    def test_accounts_that_could_not_be_counted_are_treated_as_others(self):
        self.choose({config.PORT: self.port})
        dash, said, _ = self.start(None)
        self.assertNotEqual(dash.port, self.port)
        self.assertIn("accounts the kit could not count", said)

    def test_shared_ok_or_no_other_account_keeps_the_fixed_port(self):
        self.choose({config.PORT: self.port, config.SHARED_OK: True})
        dash, _, _ = self.start(2)
        self.assertEqual(dash.port, self.port)
        dash.httpd.server_close()
        dash._release()
        self.choose({config.PORT: self.port})
        dash, _, counted = self.start(0)
        self.assertEqual((dash.port, counted), (self.port, 1))

    def test_without_a_fixed_port_or_remembering_nothing_is_counted(self):
        _, said, counted = self.start(2)
        self.assertEqual(counted, 0)
        self.assertEqual(self.log().count("shared-on-demand"), 0)

    def test_a_service_start_with_others_refuses_with_its_fixed_code(self):
        self.choose({config.PORT: self.port, config.REMEMBER: True})
        dash, said, _ = self.start(1, as_service=True)
        self.assertIsNone(dash.httpd)
        self.assertEqual(said, "")
        self.assertEqual(service.refused_code(self.root), service.SHARED)
        self.assertIn("refused-" + service.SHARED, self.log())
        self.assertEqual(service.refused_line(self.root),
                         service.REFUSED_LINE % service.REFUSALS[service.SHARED])


if __name__ == "__main__":
    unittest.main()
