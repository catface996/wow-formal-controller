"""collector/mcp.py's Client against a local fake MCP server (never the game's): one kept connection, reconnects, the
one safe resend, timeouts, no redirects, SSE answers, close(), the counts, the proxy fallback. Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import http.client
import json
import os
import shutil
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from collector import mcp

SECRET = "Bearer test-secret-123"


class FakeMcp:
    """A streamable-HTTP MCP server on 127.0.0.1 (HTTP/1.1, keep-alive), optionally TLS. `tools` maps a tool name to
    how it answers (see Handler.tool); every request is recorded with the number of the connection it came on."""

    def __init__(self, tls=None):
        self.lock = threading.Lock()
        self.requests = []      # {"conn", "method", "path", "headers", "body"}
        self.connections = 0
        self.closed = 0
        self.sessions = 0
        self.tools = {}
        self.init_answer = None   # a JSON-RPC answer for initialize instead of the normal one
        fake = self

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):   # a client that went away: quiet
                pass

        self.httpd = Server(("127.0.0.1", 0), Handler)
        self.httpd.fake = fake
        if tls is not None:
            self.httpd.socket = tls.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def calls(self, tool=None):
        with self.lock:
            return [r for r in self.requests if r["method"] == "POST" and (r["body"] or {}).get("method") == "tools/call"
                    and (tool is None or r["body"]["params"]["name"] == tool)]

    def wait_closed(self, n, limit=2.0):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            with self.lock:
                if self.closed >= n:
                    return True
            time.sleep(0.01)
        return False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 10          # an idle connection of a test that ended: the server lets it go

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        fake = self.server.fake
        with fake.lock:
            fake.connections += 1
            self.conn_no = fake.connections

    def finish(self):
        try:
            super().finish()
        finally:
            with self.server.fake.lock:
                self.server.fake.closed += 1

    def record(self, body):
        fake = self.server.fake
        with fake.lock:
            fake.requests.append({"conn": self.conn_no, "method": self.command, "path": self.path,
                                  "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})

    def answer(self, code, obj=None, headers=(), ctype="application/json"):
        data = b"" if obj is None else (obj if isinstance(obj, bytes) else json.dumps(obj).encode("utf-8"))
        self.send_response(code)
        if data:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_DELETE(self):
        self.record(None)
        self.answer(200)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"null")
        self.record(body)
        fake = self.server.fake
        method = body.get("method")
        if method == "initialize":
            if fake.init_answer is not None:
                return self.answer(200, {"jsonrpc": "2.0", "id": body["id"], **fake.init_answer})
            with fake.lock:
                fake.sessions += 1
                sid = f"S{fake.sessions}"
            return self.answer(200, {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": mcp.PROTOCOL}},
                               headers=[("Mcp-Session-Id", sid)])
        if method == "notifications/initialized":
            return self.answer(202)
        name = body["params"]["name"]
        self.tool(fake.tools.get(name, "ok"), body, name)

    def tool(self, how, body, name):
        """ok: a JSON answer; sse: a chunked text/event-stream with a notification first; drop: read, then close
        without an answer; bye: answer, then close the connection (as an idle timeout would); conn_close: answer
        with Connection: close; keep_alive: answer with Keep-Alive: timeout=2; ("slow", s): answer s seconds late;
        ("status", code, headers): that HTTP status."""
        result = {"jsonrpc": "2.0", "id": body["id"],
                  "result": {"structuredContent": {"tool": name, "args": body["params"]["arguments"]}}}
        if how == "drop":
            self.close_connection = True
            return
        if isinstance(how, tuple) and how[0] == "slow":
            time.sleep(how[1])
            return self.answer(200, result)
        if isinstance(how, tuple) and how[0] == "status":
            return self.answer(how[1], b"<html>%d</html>" % how[1], headers=how[2] if len(how) > 2 else (),
                               ctype="text/html")
        if how == "sse":
            note = {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info"}}
            data = (f"event: message\ndata: {json.dumps(note)}\n\n"
                    f"event: message\ndata: {json.dumps(result)}\n\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for part in (data[:25], data[25:]):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.write(b"0\r\n\r\n")
            return None
        if how == "conn_close":
            return self.answer(200, result, headers=[("Connection", "close")])
        if how == "keep_alive":
            return self.answer(200, result, headers=[("Keep-Alive", "timeout=2, max=100")])
        if how == "partial":                      # the answer's head and part of its body, then the connection closes
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b'{"jsonrpc": "2.0", ')
            self.wfile.flush()
            self.close_connection = True
            return None
        if isinstance(how, tuple) and how[0] == "keep_alive":
            return self.answer(200, result, headers=[("Keep-Alive", f"timeout={how[1]}")])
        self.answer(200, result)
        if how == "bye":
            self.close_connection = True
        return None


def plain(host, port, timeout):
    """The connection a test client uses: plain HTTP to the fake server (the url still says https)."""
    return http.client.HTTPConnection(host, port, timeout=timeout)


class Flaky(http.client.HTTPConnection):
    """A connection whose next `fail` sends raise as on a connection the server had reset."""
    fail = 0

    def send(self, data):
        if Flaky.fail:
            Flaky.fail -= 1
            raise ConnectionResetError(10054, "reset (test)")
        super().send(data)


def flaky(host, port, timeout):
    return Flaky(host, port, timeout=timeout)


class SlowSend(http.client.HTTPConnection):
    """A connection whose next `fail` sends time out (the socket's timeout while writing: a full send buffer)."""
    fail = 0

    def send(self, data):
        if SlowSend.fail:
            SlowSend.fail -= 1
            raise TimeoutError("timed out (test)")
        super().send(data)


def slow_send(host, port, timeout):
    return SlowSend(host, port, timeout=timeout)


class Base(unittest.TestCase):
    tls = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.srv = FakeMcp(self.tls)
        self.cfg = self.write_cfg(self.srv.port)
        self.clients = []
        Flaky.fail = SlowSend.fail = 0

    def tearDown(self):
        Flaky.fail = SlowSend.fail = 0
        for c in self.clients:
            c.close()
        self.srv.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_cfg(self, port, name="cfg.json"):
        p = self.tmp / name
        p.write_text(json.dumps({"mcpServers": {"wow_test": {
            "url": f"https://127.0.0.1:{port}/wowapi", "headers": {"Authorization": SECRET, "X-Client-Id": "c-1"}}}}),
            encoding="utf-8")
        return p

    def client(self, **kw):
        kw.setdefault("connect", plain)
        c = mcp.Client("wow_test", self.cfg, **kw)
        self.clients.append(c)
        return c


class Reuse(Base):
    def test_many_calls_one_connection_same_headers(self):
        c = self.client()
        for i in range(20):
            self.assertEqual(c.call("look", n=i), {"tool": "look", "args": {"n": i}})
        reqs = self.srv.requests
        self.assertEqual(self.srv.connections, 1)
        self.assertEqual({r["conn"] for r in reqs}, {1})
        self.assertEqual([r["body"]["method"] for r in reqs[:2]], ["initialize", "notifications/initialized"])
        self.assertEqual(len(self.srv.calls("look")), 20)
        for r in reqs:
            h = r["headers"]
            self.assertEqual((h["authorization"], h["x-client-id"], h["content-type"], h["accept"], r["path"]),
                             (SECRET, "c-1", "application/json", "application/json, text/event-stream", "/wowapi"))
            self.assertEqual(h["user-agent"], mcp.USER_AGENT)
            self.assertNotEqual(h.get("connection", "").lower(), "close")
        self.assertNotIn("mcp-session-id", reqs[0]["headers"])
        self.assertTrue(all(r["headers"]["mcp-session-id"] == "S1" for r in reqs[1:]))
        self.assertTrue(all(r["headers"]["mcp-protocol-version"] == mcp.PROTOCOL for r in reqs[1:]))
        self.assertEqual(c.counts, {"connects": 1, "first": 1, "requests": 22})
        self.assertNotIn("secret", repr(c))

    def test_close_ends_the_session_on_the_kept_connection_and_closes_the_socket(self):
        c = self.client()
        c.call("look")
        sock = c._conn.sock
        c.close()
        dele = [r for r in self.srv.requests if r["method"] == "DELETE"]
        self.assertEqual([(r["conn"], r["headers"]["mcp-session-id"]) for r in dele], [(1, "S1")])
        self.assertIsNone(c._conn)
        self.assertIsNone(c.session)
        self.assertEqual(sock.fileno(), -1, "our socket is closed")
        self.assertTrue(self.srv.wait_closed(1), "the server saw the connection end")
        self.assertEqual(self.srv.connections, 1)

    def test_close_without_a_session_still_closes_the_socket(self):
        c = self.client()
        c.session = None
        sock = c._conn.sock
        c.close()
        self.assertEqual(sock.fileno(), -1)
        self.assertEqual([r for r in self.srv.requests if r["method"] == "DELETE"], [])

    def test_discard_closes_in_the_background(self):
        c = self.client()
        mcp.discard(c).join(2)
        self.assertIsNone(c._conn)
        self.assertEqual(len([r for r in self.srv.requests if r["method"] == "DELETE"]), 1)

    def test_sse_answer_read_whole_and_the_connection_kept(self):
        self.srv.tools["status"] = "sse"
        c = self.client()
        self.assertEqual(c.call("status", fields=["life"]), {"tool": "status", "args": {"fields": ["life"]}})
        self.assertEqual(c.call("look"), {"tool": "look", "args": {}})
        self.assertEqual(self.srv.connections, 1)

    def test_one_client_shared_by_threads_is_serialised(self):
        c = self.client()
        out, errs = [], []

        def run(k):
            try:
                for i in range(10):
                    out.append(c.call("look", k=k, i=i) == {"tool": "look", "args": {"k": k, "i": i}})
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ts = [threading.Thread(target=run, args=(k,)) for k in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        self.assertEqual((errs, len(out), all(out), self.srv.connections), ([], 30, True, 1))


class Reconnect(Base):
    def test_a_connection_the_server_closed_while_idle_is_reopened(self):
        self.srv.tools["bye"] = "bye"
        c = self.client()
        self.assertEqual(c.call("bye"), {"tool": "bye", "args": {}})
        self.assertTrue(self.srv.wait_closed(1))
        end = time.monotonic() + 2
        while not mcp._dropped(c._conn.sock) and time.monotonic() < end:   # the FIN has arrived
            time.sleep(0.01)
        self.assertEqual(c.call("look"), {"tool": "look", "args": {}})
        self.assertEqual(self.srv.connections, 2)
        self.assertEqual(len(self.srv.calls("look")), 1)
        self.assertEqual((c.counts["connects"], c.counts["closed"]), (2, 1))
        self.assertEqual(self.srv.calls("look")[0]["headers"]["mcp-session-id"], "S1", "same session")

    def test_an_answer_with_connection_close_reopens(self):
        self.srv.tools["status"] = "conn_close"
        c = self.client()
        c.call("status")
        c.call("look")
        c.call("look")
        self.assertEqual(self.srv.connections, 2)
        self.assertEqual(c.counts.get("server_close"), 1)

    def test_a_server_that_closes_every_time_still_works(self):
        self.srv.tools["look"] = "conn_close"
        c = self.client()
        for _ in range(5):
            c.call("look")
        self.assertEqual(self.srv.connections, 5, "one per call, as before keep-alive")
        self.assertEqual(c.counts["server_close"], 4)

    def test_an_idle_connection_is_reopened_before_sending(self):
        """4 s (review item 5: the value itself, not the constant, is pinned)."""
        self.assertEqual(mcp.IDLE_REOPEN_S, 4.0)
        t = [100.0]
        c = self.client()
        c._now = lambda: t[0]
        c.call("look")                       # stamps the kept connection with the fake time
        t[0] += 3.9
        c.call("look")
        self.assertEqual(self.srv.connections, 1)
        t[0] += 4.0
        c.call("look")
        self.assertEqual((self.srv.connections, c.counts.get("idle")), (2, 1))

    def test_keep_alive_timeout_lowers_the_idle_limit(self):
        self.srv.tools["look"] = "keep_alive"
        c = self.client()
        c.call("look")
        self.assertEqual(c._idle_s, 1.0)

    def test_a_longer_keep_alive_timeout_never_raises_it(self):
        """Keep-Alive: timeout=60: still 4 s (review item 5: min() with IDLE_REOPEN_S)."""
        self.srv.tools["look"] = ("keep_alive", 60)
        c = self.client()
        c.call("look")
        self.assertEqual(c._idle_s, 4.0)
        t = [100.0]
        c._now = lambda: t[0]
        c.call("look")
        t[0] += 4.0
        c.call("look")
        self.assertEqual(c.counts.get("idle"), 1)

    def test_a_kept_connection_that_answers_nothing_is_counted_with_its_idle_time(self):
        """Review item 4: the server closes a kept connection as the request comes (its idle timeout): no answer,
        not sent again (it may have run), counted as closed_mid_request with how long it had been idle; a timeout or
        a failure on a new connection is no such case."""
        self.srv.tools["move_to"] = "drop"
        t = [100.0]
        c = self.client()
        c._now = lambda: t[0]
        c.call("look")
        t[0] += 0.5
        with self.assertRaises(ConnectionError):
            c.call("move_to", x=0.0)                     # one before the minute below: not in its idle range
        c.call("look")
        before = mcp.conn_counts()
        t[0] += 2.5
        with self.assertRaises(ConnectionError):
            c.call("move_to", x=1.0)
        self.assertEqual((len(self.srv.calls("move_to")), c.counts.get("closed_mid_request")), (2, 2))
        got = mcp.conn_summary(mcp.conn_counts(), before)
        self.assertEqual((got["closed_mid_request"], got["mid_idle_s"]), (1, [2.5, 2.5]))
        self.assertNotIn("closed_mid_request", got["why"], "an event, no why of a connection")
        # on a new connection (the last answer closed the kept one): no such count
        self.srv.tools["status"] = "conn_close"
        c.call("status")
        with self.assertRaises(ConnectionError):
            c.call("move_to", x=2.0)
        self.assertEqual(c.counts.get("closed_mid_request"), 2)
        # a slow answer on a kept connection: a timeout, no such count
        self.srv.tools["events"] = ("slow", 1.0)
        c.call("look")
        c.timeout = 0.3
        with self.assertRaises(TimeoutError):
            c.call("events")
        self.assertEqual(c.counts.get("closed_mid_request"), 2)
        # part of an answer came (its head, some body), then the connection closed: an answer began, no such count
        c.timeout = 2.5
        self.srv.tools["cast"] = "partial"
        c.call("look")
        with self.assertRaises(http.client.IncompleteRead):
            c.call("cast")
        self.assertEqual((c.counts.get("closed_mid_request"), c._conn), (2, None))


class Resend(Base):
    def test_a_send_that_fails_on_a_kept_connection_is_sent_once_more(self):
        c = self.client(connect=flaky)
        Flaky.fail = 1
        self.assertEqual(c.call("cast", spell="Renew"), {"tool": "cast", "args": {"spell": "Renew"}})
        self.assertEqual(len(self.srv.calls("cast")), 1, "the server ran it once")
        self.assertEqual(self.srv.connections, 2)
        self.assertEqual((c.counts["retry"], c.counts["requests"]), (1, 4))

    def test_only_one_resend(self):
        c = self.client(connect=flaky)
        Flaky.fail = 2
        with self.assertRaises(urllib.error.URLError) as e:
            c.call("cast", spell="Renew")
        self.assertIsInstance(e.exception.reason, ConnectionResetError)
        self.assertEqual(self.srv.calls("cast"), [])
        self.assertEqual(c.counts["retry"], 1)
        self.assertIsNone(c._conn)
        self.assertEqual(c.call("look"), {"tool": "look", "args": {}})   # the next call: a new connection
        self.assertEqual(c.counts["error"], 1)

    def test_a_send_that_times_out_drops_the_connection_and_is_not_sent_again(self):
        """Review item 5 (S1, S4): a timeout while writing is no stale connection: URLError, the connection gone (a
        kept http.client connection in that state refuses the next request), the server got nothing, no resend."""
        c = self.client(connect=slow_send)
        c.call("look")
        SlowSend.fail = 1
        with self.assertRaises(urllib.error.URLError) as e:
            c.call("cast", spell="Renew")
        self.assertIsInstance(e.exception.reason, TimeoutError)
        self.assertIsNone(c._conn)
        self.assertEqual((self.srv.calls("cast"), c.counts.get("retry")), ([], None))
        self.assertEqual(self.srv.connections, 1)
        self.assertEqual(c.call("look", n=1), {"tool": "look", "args": {"n": 1}})
        self.assertEqual((self.srv.connections, c.counts["error"]), (2, 1))

    def test_a_send_that_fails_on_a_new_connection_is_not_sent_again(self):
        Flaky.fail = 1
        with self.assertRaises(urllib.error.URLError):
            mcp.Client("wow_test", self.cfg, connect=flaky)
        self.assertEqual(self.srv.requests, [])
        time.sleep(0.05)
        self.assertEqual(self.srv.connections, 1, "no second connection")

    def test_a_tools_call_that_fails_after_sending_is_not_sent_again(self):
        self.srv.tools["move_to"] = "drop"
        c = self.client()
        with self.assertRaises((ConnectionError, http.client.HTTPException)):
            c.call("move_to", x=1.0, y=2.0, z=3.0)
        self.assertEqual(len(self.srv.calls("move_to")), 1, "never twice")
        self.assertIsNone(c._conn, "dropped")
        self.assertEqual(self.srv.connections, 1)
        self.assertEqual(c.call("look"), {"tool": "look", "args": {}})
        self.assertEqual((self.srv.connections, c.counts["error"]), (2, 1))
        self.assertEqual(len(self.srv.calls("move_to")), 1)

    def test_a_connect_that_fails_is_a_urlerror(self):
        port = self.srv.port
        self.srv.stop()
        with self.assertRaises(urllib.error.URLError):
            mcp.Client("wow_test", self.write_cfg(port, "gone.json"), connect=plain, timeout=1.0)
        self.srv = FakeMcp()   # for tearDown


class Timeouts(Base):
    def test_the_per_call_timeout_applies_to_the_kept_socket(self):
        self.srv.tools["events"] = ("slow", 1.0)
        c = self.client()
        c.call("look")
        old, c.timeout = c.timeout, 0.3       # as decide/execute.py's _call does for one call
        t0 = time.monotonic()
        with self.assertRaises(TimeoutError):
            c.call("events")
        self.assertLess(time.monotonic() - t0, 0.9)
        c.timeout = old
        self.assertIsNone(c._conn, "the late answer can never be read")
        self.assertEqual(c.call("look", n=2), {"tool": "look", "args": {"n": 2}})
        self.assertEqual(c._conn.sock.gettimeout(), old)
        self.assertEqual(c.session, "S1", "the session is kept")
        c.timeout = 0.7
        c.call("look")
        self.assertEqual(c._conn.sock.gettimeout(), 0.7)

    def test_close_uses_its_own_timeout(self):
        c = self.client()
        c.call("look")
        with mock.patch.object(c, "_exchange", wraps=c._exchange) as ex:
            c.close(timeout=0.4)
        self.assertEqual(ex.call_args[0], ("DELETE", None, 0.4))

    def test_close_during_a_call_waits_for_its_answer(self):
        """Review item 5 (S5): close() takes the client's lock: a call on its way gets its own answer, then the
        session ends and the socket closes."""
        self.srv.tools["events"] = ("slow", 0.5)
        c = self.client()
        c.call("look")
        got = []
        t = threading.Thread(target=lambda: got.append(c.call("events", n=7)))
        t.start()
        time.sleep(0.15)                      # the call is waiting for its answer
        sock = c._conn.sock
        c.close()
        t.join(5)
        self.assertEqual(got, [{"tool": "events", "args": {"n": 7}}])
        self.assertEqual((c.session, c._conn, sock.fileno()), (None, None, -1))
        self.assertEqual([r["method"] for r in self.srv.requests][-1], "DELETE")
        self.assertEqual({r["conn"] for r in self.srv.requests}, {1}, "the DELETE after it, on the same connection")


class Answers(Base):
    def test_a_redirect_is_an_error_and_not_followed(self):
        other = FakeMcp()
        try:
            self.srv.tools["look"] = ("status", 302, [("Location", f"http://127.0.0.1:{other.port}/steal")])
            c = self.client()
            with self.assertRaises(urllib.error.HTTPError) as e:
                c.call("look")
            self.assertEqual(e.exception.code, 302)
            time.sleep(0.05)
            self.assertEqual((other.connections, other.requests), (0, []))
        finally:
            other.stop()

    def test_a_502_is_an_httperror_and_the_connection_stays(self):
        self.srv.tools["look"] = ("status", 502)
        c = self.client()
        with self.assertRaises(urllib.error.HTTPError) as e:
            c.call("look")
        self.assertEqual(f"{type(e.exception).__name__}: {e.exception}", "HTTPError: HTTP Error 502: Bad Gateway")
        self.srv.tools.pop("look")
        c.call("look")
        self.assertEqual(self.srv.connections, 1)

    def test_tool_and_mcp_errors_as_before(self):
        c = self.client()
        with mock.patch.object(c, "_exchange", return_value=({"Content-Type": "application/json"}, json.dumps(
                {"jsonrpc": "2.0", "id": c._id + 1, "result": {"isError": True, "content": [
                    {"type": "text", "text": "ERR not ready"}]}}).encode())):
            with self.assertRaises(mcp.ToolError):
                c.call("cast")
        with mock.patch.object(c, "_exchange", return_value=({}, b'{"jsonrpc": "2.0", "id": 999, "result": {}}')):
            with self.assertRaises(mcp.McpError):
                c.call("look")

    def test_a_client_that_could_not_start_closes_its_socket(self):
        self.srv.init_answer = {"error": {"code": -1, "message": "no"}}
        made = []

        def keep(host, port, timeout):     # holds the connection: only the client can close its socket
            made.append(plain(host, port, timeout))
            return made[-1]
        with self.assertRaises(mcp.McpError):
            mcp.Client("wow_test", self.cfg, connect=keep)
        self.assertIsNone(made[0].sock)
        self.assertTrue(self.srv.wait_closed(1))

    def test_https_only(self):
        p = self.tmp / "http.json"
        p.write_text(json.dumps({"mcpServers": {"x": {"url": "http://127.0.0.1:1/wowapi"}}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            mcp.Client("x", p)


class Counts(Base):
    def test_the_process_counts_and_the_summary(self):
        before = mcp.conn_counts()
        self.assertIsNone(mcp.conn_summary(mcp.conn_counts(), before))
        self.srv.tools["status"] = "conn_close"
        c = self.client()
        c.call("look")
        c.call("status")
        c.call("look")
        self.assertEqual(mcp.conn_summary(mcp.conn_counts(), before),
                         {"requests": 5, "connects": 2, "reconnects": 1, "why": {"first": 1, "server_close": 1}})


class Proxy(Base):
    def test_a_proxy_takes_the_old_way(self):
        sent = []

        class Resp:
            headers = {"Content-Type": "application/json", "Mcp-Session-Id": "P1"}

            def __init__(self, body):
                self.body = body

            def read(self):
                return self.body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def open_(req, timeout):
            sent.append((req.get_method(), timeout, dict(req.header_items())))
            body = json.loads(req.data) if req.data else {}
            if body.get("method") == "initialize":
                return Resp(json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {}}).encode())
            if body.get("method") == "tools/call":
                return Resp(json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                    "structuredContent": {"ok": 1}}}).encode())
            return Resp(b"")

        opener = mock.Mock()
        opener.open = open_
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://user:pw@127.0.0.1:9", "NO_PROXY": ""}), \
                mock.patch.object(mcp.urllib.request, "build_opener", return_value=opener) as build:
            c = self.client()
            self.assertEqual(c.call("look"), {"ok": 1})
        self.assertFalse(c.keepalive)
        self.assertIsInstance(build.call_args[0][0], mcp._NoRedirect)
        self.assertEqual([m for m, _, _ in sent], ["POST", "POST", "POST"])
        self.assertEqual(c.counts, {"requests": 3, "connects": 3, "proxy": 3})
        self.assertEqual(self.srv.requests, [])
        self.assertNotIn("user:pw", repr(vars(c)), "the proxy is not kept")

    def test_no_proxy_for_the_host_keeps_alive(self):
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1"}):
            c = self.client()
            c.call("look")
        self.assertTrue(c.keepalive)
        self.assertEqual(self.srv.connections, 1)


def openssl():
    for p in (shutil.which("openssl"), r"C:\Program Files\Git\usr\bin\openssl.exe",
              r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if p and Path(p).exists():
            return p
    return None


def self_signed(tmp):
    """-> (cert, key) for 127.0.0.1 made with openssl now, or None when there is no openssl."""
    exe = openssl()
    if not exe:
        return None
    cert, key = Path(tmp) / "cert.pem", Path(tmp) / "key.pem"
    r = subprocess.run([exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
                        "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
                       capture_output=True, timeout=60)
    return (cert, key) if r.returncode == 0 and cert.exists() and key.exists() else None


class Tls(Base):
    """The real path: http.client.HTTPSConnection with certificate and host checks, against a TLS fake server."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        made = self_signed(cls.dir)
        if made is None:
            raise unittest.SkipTest("no openssl to make a test certificate")
        cls.cert, key = made
        cls.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.tls.load_cert_chain(cls.cert, key)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_https_reuse_and_close(self):
        ctx = ssl.create_default_context(cafile=str(self.cert))
        c = mcp.Client("wow_test", self.cfg, ssl_context=ctx)
        self.clients.append(c)
        self.assertIsInstance(c._conn, http.client.HTTPSConnection)
        for i in range(5):
            self.assertEqual(c.call("look", n=i)["args"], {"n": i})
        self.assertEqual(self.srv.connections, 1)
        sock = c._conn.sock
        c.close()
        self.assertEqual(sock.fileno(), -1)
        self.assertTrue(self.srv.wait_closed(1))

    def test_an_untrusted_certificate_is_refused(self):
        with self.assertRaises(urllib.error.URLError) as e:
            mcp.Client("wow_test", self.cfg, ssl_context=ssl.create_default_context())
        self.assertIsInstance(e.exception.reason, ssl.SSLError)

    def test_a_tls_connection_the_server_closed_while_idle_is_reopened(self):
        """Review item 5 (S6): the production path is TLS; a connection the server closed while idle is seen before
        sending (closed), the call goes on a new one in the same session."""
        self.srv.tools["bye"] = "bye"
        c = mcp.Client("wow_test", self.cfg, ssl_context=ssl.create_default_context(cafile=str(self.cert)))
        self.clients.append(c)
        c.call("bye")
        self.assertTrue(self.srv.wait_closed(1))
        end = time.monotonic() + 2
        while not mcp._dropped(c._conn.sock) and time.monotonic() < end:   # its close_notify / FIN has arrived
            time.sleep(0.01)
        self.assertEqual(c.call("look"), {"tool": "look", "args": {}})
        self.assertEqual((self.srv.connections, c.counts["connects"], c.counts["closed"]), (2, 2, 1))
        self.assertEqual(self.srv.calls("look")[0]["headers"]["mcp-session-id"], "S1", "same session")
        self.assertIsNone(c.counts.get("closed_mid_request"))


if __name__ == "__main__":
    unittest.main()
