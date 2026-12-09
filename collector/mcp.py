"""Minimal MCP client (streamable HTTP) for the WoW MCP servers listed in Kiro's mcp.json.

The server entries carry credentials in their headers. They are read at run time and never logged, printed or
written anywhere; requests are never redirected (a 3xx answer is raised as an HTTPError: following it would resend
those headers to another host). Only https URLs are accepted.

One request waits at most `timeout` per socket operation (connect, TLS handshake, each send, each read; a call answers
in ~100 ms; a stuck server must not hold a round or an action for long). There is no bound on the DNS lookup, and
none on the whole request: a server that sends a byte now and then, each within `timeout`, keeps a call going (both
as with urllib). The timeout is read at every request, so a
caller may change Client.timeout for one call (decide/execute.py). A client that failed is dropped with discard(): its
session is ended on the server in the background.

Keep-alive (Supervisor msg_e81509ec6635, 2026-12-09: "MCP 客户端复用连接（keep-alive）"; the backend's sidecar ran out of
file handles every few hours, "sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)", then all
five were "not in world", and the party opened ~13 new TCP+TLS connections a second, one per request): each Client
keeps ONE HTTPS connection (http.client) and sends every request of its session on it: initialize, the notification,
every tools/call, the DELETE at close.
  - Reopened before sending, unseen by the caller: when the server's last answer closed it (Connection: close,
    HTTP/1.0); when the server closed it while it was idle (the socket reads as ready: EOF, a reset, or bytes nobody
    asked for); when it was idle IDLE_REOPEN_S or longer (below the 5 s idle timeout many servers use, so a request
    is not sent just as the server closes the connection; a Keep-Alive: timeout=N answer lowers it to N - 1 s); after
    a failed request (every error closes the connection, so a late answer is never read by the next request).
  - Sent again ONCE, on a new connection, only when SENDING failed on a kept connection (reset, broken pipe, TLS
    error while writing: STALE_SEND): the request did not get out whole, the server has no complete request and
    cannot have run it. Never once the request was sent: a read that fails (timeout, reset, no answer, a bad answer)
    raises as before, even before the first byte of the answer, because the server may have run it (a cast or a
    move_to must not run twice); the callers drop the session as before. Never on a new connection either (a server
    that refuses connections gets no second try).
  - Errors as urllib raised them: connect and send errors as URLError(reason), read errors as they come (TimeoutError,
    RemoteDisconnected, IncompleteRead ...), a non-2xx answer (3xx included) as HTTPError ("HTTP Error 502: Bad
    Gateway"); the same headers, User-Agent included, without urllib's "Connection: close".
  - A proxy (HTTPS_PROXY / https_proxy, on Windows also the Internet Settings: what urllib used): the old way, one
    urllib request and one connection per call (no proxy is set on this machine).
Threads: one Client is used by one thread at a time (the collector's pool: one read per member at a time; a guard:
one thread; longmove: a lock per member); a lock guards the connection anyway (discard() closes in its own thread).
Counts: COUNTS, for the whole process (conn_counts(), conn_summary()): requests sent, connections opened and why
(WHY), and closed_mid_request: requests a kept connection failed to answer at all (no byte of an answer: the server
closed it as the request came, most likely at its idle timeout), with how long that connection had been idle, for
the modules' minute summaries."""
import http.client
import io
import json
import re
import select
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_CONFIG = Path.home() / ".kiro" / "settings" / "mcp.json"
PROTOCOL = "2025-03-26"
TIMEOUT_S = 2.5          # one HTTP request (was 8 s)
CLOSE_TIMEOUT_S = 1.0    # ending a dropped session: best effort
IDLE_REOPEN_S = 4.0      # a kept connection unused this long is closed and a new one opened before the next request
USER_AGENT = "Python-urllib/%d.%d" % sys.version_info[:2]   # what urllib sent
# a send on a kept connection that failed with one of these: the connection was gone (sent again once, see above)
STALE_SEND = (ConnectionError, ssl.SSLError)
# why a connection was opened: the first of a client (a new session); the kept one was idle too long; the server had
# closed it; the server's answer closed it; the request before failed; sending on the kept one failed (sent again);
# a proxy is set (one connection per request, the old way)
WHY = ("first", "idle", "closed", "server_close", "error", "retry", "proxy")
NOTES_KEPT = 200         # _Counts: the values kept per key (the idle seconds of the last closed_mid_request ones)
_KEEP_ALIVE_TIMEOUT = re.compile(r"timeout\s*=\s*(\d+)", re.IGNORECASE)


class McpError(Exception):
    """The server answered something unusable: the session is dropped and a new one is opened next round."""


class ToolError(Exception):
    """The tool ran and answered isError: the session itself is fine."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _Counts:
    """Totals of every Client of this process since it started (thread-safe); a key can also keep the values noted
    with its last NOTES_KEPT counts (add(key, value): [(its count then, value)])."""

    def __init__(self):
        self._lock = threading.Lock()
        self._n = {}
        self._notes = {}

    def add(self, key, value=None):
        with self._lock:
            self._n[key] = self._n.get(key, 0) + 1
            if value is not None:
                kept = self._notes.setdefault(key, [])
                kept.append((self._n[key], value))
                del kept[:-NOTES_KEPT]

    def get(self):
        with self._lock:
            return dict(self._n)

    def notes(self, key):
        with self._lock:
            return list(self._notes.get(key, ()))


COUNTS = _Counts()


def conn_counts():
    """-> {"requests": HTTP requests sent, "connects": connections opened, <why>: connections opened for it (WHY),
    "closed_mid_request": requests a kept connection failed to answer at all, "mid_idle_s": [(n, idle s then)]}."""
    return {**COUNTS.get(), "mid_idle_s": COUNTS.notes("closed_mid_request")}


def conn_summary(now, before):
    """What happened between two conn_counts() -> {"requests", "connects", "reconnects" (connects that were not a
    session's first, nor a proxied request), "why": {why: n}, and when there were any "closed_mid_request": n with
    "mid_idle_s": [least, most] (how long those connections had been idle: is IDLE_REOPEN_S short enough?)} for a
    minute summary; None when nothing was sent."""
    d = {k: v - before.get(k, 0) for k, v in now.items() if isinstance(v, int)}
    req, con = d.get("requests", 0), d.get("connects", 0)
    if not req and not con:
        return None
    out = {"requests": req, "connects": con, "reconnects": con - d.get("first", 0) - d.get("proxy", 0),
           "why": {k: d[k] for k in WHY if d.get(k)}}
    if d.get("closed_mid_request"):
        lo, hi = before.get("closed_mid_request", 0), now.get("closed_mid_request", 0)
        idle = [v for i, v in now.get("mid_idle_s") or [] if lo < i <= hi]
        out["closed_mid_request"] = d["closed_mid_request"]
        if idle:
            out["mid_idle_s"] = [round(min(idle), 1), round(max(idle), 1)]
    return out


def load_server(name, config_path=DEFAULT_CONFIG):
    """-> (url, headers) of one server entry. Only https URLs are accepted."""
    path = Path(config_path).expanduser()
    servers = json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
    if name not in servers:
        raise KeyError(f"{name} is not in {path}")
    url = servers[name].get("url")
    if not url or urlsplit(url).scheme != "https":
        raise ValueError(f"{name}: an https url is required")
    return url, dict(servers[name].get("headers") or {})


def proxied(url):
    """True when urllib would send requests to this url through a proxy (HTTPS_PROXY / https_proxy, on Windows also
    the Internet Settings; no_proxy / the bypass list respected). The proxy itself is never kept or shown."""
    try:
        return bool(urllib.request.getproxies().get("https")) and not urllib.request.proxy_bypass(
            urlsplit(url).hostname or "")
    except Exception:  # noqa: BLE001  an unreadable proxy setting: as urllib would fail, take the old way
        return True


def _dropped(sock):
    """True when a kept connection cannot carry a request: the server closed or reset it, or sent bytes nobody asked
    for (an idle HTTP/1.1 connection has nothing to read)."""
    try:
        if isinstance(sock, ssl.SSLSocket) and sock.pending():
            return True
        r, _, x = select.select([sock], [], [sock], 0)
        return bool(r or x)
    except (OSError, ValueError):
        return True


def discard(client, timeout=CLOSE_TIMEOUT_S):
    """End a client that is being dropped (best effort, in a daemon thread: never blocks the caller, never raises)."""
    close = getattr(client, "close", None)
    if close is None:
        return None

    def run():
        try:
            try:
                close(timeout=timeout)
            except TypeError:  # a client whose close() takes no timeout
                close()
        except Exception:  # noqa: BLE001  the session may already be gone
            pass

    t = threading.Thread(target=run, name="mcp-discard", daemon=True)
    t.start()
    return t


class Client:
    def __init__(self, server, config_path=DEFAULT_CONFIG, timeout=TIMEOUT_S, ssl_context=None, connect=None):
        """ssl_context: the TLS context (default: urllib's, the system's CAs, ALPN http/1.1); connect(host, port,
        timeout) -> an http.client connection, not yet connected (tests)."""
        self.server = server
        self.url, self._headers = load_server(server, config_path)
        self.timeout = timeout
        parts = urlsplit(self.url)
        self._host, self._port = parts.hostname, parts.port or 443
        self._path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        self.keepalive = not proxied(self.url)
        self._open = None if self.keepalive else urllib.request.build_opener(_NoRedirect()).open
        self._context = ssl_context
        self._connect = connect or self._https
        self._lock = threading.RLock()
        self._now = time.monotonic
        self._conn = None        # the kept connection
        self._used_t = 0.0       # when it last finished a request
        self._why = "first"      # why the next connection is opened
        self._idle_s = IDLE_REOPEN_S
        self.counts = {}         # this client's own counts (COUNTS has the process's)
        self.session = None
        self.protocol = None
        self._id = 0
        try:
            result = self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                              "clientInfo": {"name": "wow-collector", "version": "1"}})
            self.protocol = result.get("protocolVersion")
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            self._drop()         # nobody will close a client that was never made
            raise

    def __repr__(self):  # never show the headers
        return f"Client({self.server})"

    # ---- the connection ------------------------------------------------------------------------------------------
    def _count(self, key, value=None):
        self.counts[key] = self.counts.get(key, 0) + 1
        COUNTS.add(key, value)

    def _https(self, host, port, timeout):
        if self._context is None:   # as urllib's HTTPSHandler made it
            ctx = ssl.create_default_context()
            ctx.set_alpn_protocols(["http/1.1"])
            if ctx.post_handshake_auth is not None:
                ctx.post_handshake_auth = True
            self._context = ctx
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=self._context)

    def _drop(self, why="error"):
        """Close the kept connection; the next request opens a new one, counted as `why`."""
        conn, self._conn, self._why = self._conn, None, why
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001  closing anyway
                pass

    def _ready(self, timeout):
        """-> (connection, kept): the kept connection when it can carry a request (its socket timeout set to
        `timeout`), else a new one (counted, with why). A connect that fails raises URLError, as urllib did."""
        conn = self._conn
        if conn is not None:
            if conn.sock is None:
                why = "server_close"      # the last answer closed it (http.client did)
            elif self._now() - self._used_t >= self._idle_s:
                why = "idle"
            elif _dropped(conn.sock):
                why = "closed"
            else:
                conn.timeout = timeout
                conn.sock.settimeout(timeout)
                return conn, True
            self._drop(why)
        self._count("connects")
        self._count(self._why)
        conn = self._connect(self._host, self._port, timeout)
        try:
            conn.connect()
        except BaseException as e:
            self._why = "error"
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            if isinstance(e, OSError):
                raise urllib.error.URLError(e) from None
            raise
        self._conn, self._used_t = conn, self._now()
        return conn, False

    def _exchange(self, method, body, timeout):
        """One HTTP request -> (headers, body bytes) of its 2xx answer. Errors and the one resend: module docstring."""
        headers = {"User-Agent": USER_AGENT, **self._headers, "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        if not self.keepalive:
            return self._exchange_urllib(method, body, headers, timeout)
        for attempt in (1, 2):
            conn, kept = self._ready(timeout)
            idle = self._now() - self._used_t     # how long a kept connection had been idle
            self._count("requests")
            try:
                conn.request(method, self._path, body=body, headers=headers)
            except STALE_SEND as e:
                self._drop("retry" if kept and attempt == 1 else "error")
                if kept and attempt == 1:
                    continue              # nothing whole reached the server: once more on a new connection
                raise urllib.error.URLError(e) from None
            except OSError as e:          # a timeout while sending ...: not sent again
                self._drop()
                raise urllib.error.URLError(e) from None
            except BaseException:
                self._drop()
                raise
            try:
                resp = conn.getresponse()
            except BaseException as e:    # sent: the server may have run it, never sent again
                if kept and isinstance(e, ConnectionError):
                    # no answer at all on a kept connection (RemoteDisconnected, a reset): the server most likely
                    # closed it as the request came, at its idle timeout (review item 4: is IDLE_REOPEN_S short
                    # enough?); counted with how long the connection had been idle
                    self._count("closed_mid_request", round(idle, 2))
                self._drop()
                raise
            try:
                data = resp.read()
            except BaseException:         # sent: the server may have run it, never sent again
                self._drop()
                raise
            self._used_t = self._now()
            m = _KEEP_ALIVE_TIMEOUT.search(resp.getheader("Keep-Alive") or "")
            if m:                         # the server says how long it keeps an idle connection
                self._idle_s = max(0.5, min(IDLE_REOPEN_S, int(m.group(1)) - 1.0))
            if not 200 <= resp.status < 300:   # read whole: the connection stays usable
                raise urllib.error.HTTPError(self.url, resp.status, resp.reason, resp.headers, io.BytesIO(data))
            return resp.headers, data
        raise AssertionError("unreachable")

    def _exchange_urllib(self, method, body, headers, timeout):
        """The old way (a proxy is set): one urllib request, one connection."""
        self._count("requests")
        self._count("connects")
        self._count("proxy")
        req = urllib.request.Request(self.url, data=body, headers=headers, method=method)
        with self._open(req, timeout=timeout) as resp:
            return resp.headers, resp.read()

    # ---- MCP -----------------------------------------------------------------------------------------------------
    def _post(self, payload):
        with self._lock:
            hdrs, raw = self._exchange("POST", json.dumps(payload).encode("utf-8"), self.timeout)
            if hdrs.get("Mcp-Session-Id"):
                self.session = hdrs["Mcp-Session-Id"]
        body = raw.decode("utf-8", "replace")
        ctype = hdrs.get("Content-Type", "")
        if "id" not in payload or not body.strip():
            return None  # a notification: no answer expected
        if "text/event-stream" in ctype:
            for line in body.splitlines():
                if line.startswith("data:") and line[5:].strip():
                    try:
                        msg = json.loads(line[5:])
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == payload["id"]:
                        return msg
            return None
        return json.loads(body)

    def _rpc(self, method, params):
        with self._lock:
            self._id += 1
            rid = self._id
            msg = self._post({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        if not isinstance(msg, dict) or msg.get("id") != rid:
            raise McpError(f"{self.server}: no answer to {method}")
        if "error" in msg:
            raise McpError(f"{self.server}: {method}: {str(msg['error'])[:200]}")
        if not isinstance(msg.get("result"), dict):
            raise McpError(f"{self.server}: {method}: no result")
        return msg["result"]

    def call(self, tool, **arguments):
        """Call a tool -> its JSON answer (structuredContent, or the text content parsed as JSON)."""
        res = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        data = res.get("structuredContent")
        if data is None:
            text = "\n".join(c.get("text", "") for c in res.get("content") or [] if c.get("type") == "text")
            try:
                data = json.loads(text)
            except ValueError:
                data = text
        if res.get("isError"):
            raise ToolError(f"{tool}: {str(data)[:200]}")
        return data

    def close(self, timeout=CLOSE_TIMEOUT_S):
        """End the session on the server (best effort, on the kept connection) and close the connection."""
        with self._lock:
            try:
                if self.session:
                    try:
                        self._exchange("DELETE", None, timeout)
                    except Exception:  # noqa: BLE001  the server may not support it, or the session is already gone
                        pass
                    self.session = None
            finally:
                self._drop("first")
