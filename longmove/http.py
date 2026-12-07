"""The long move's HTTP side, 127.0.0.1 only (port in longmove/config.json, default 8772):

  GET  /                        the page (page.html + page.js): destination, 规划 / 出发 / 停止, state, segments, events
  GET  /api/longmove            the walker's state (phase idle / moving / arrived / stopped, wait, segment, events);
                                per segment eta_s, the current one's started_at / expected_done_at / left_s, the
                                move's remaining_eta_s / expected_arrival_at (epoch s, like now) and next_check_in_s
  GET  /api/longmove/wait       ?since=<seq>&timeout=<1-300 s>: answers when the move ends / stops / plans again, a
                                segment is done or a fight / retreat pause begins (after event seq `since`), else
                                at the timeout; the answer is the state plus woke and event (user 2026-12-07: fewer
                                polls, fewer tokens)
  POST /api/longmove/plan       {"to": "<map>:x,y,z" | "node:<name>", "from"?: same forms or "char:<name>",
                                "avoid"?: [flight node ids / name fragments]} -> the route plan, nothing moves (from:
                                default the main where it stands)
  POST /api/longmove/start      {"to": ..., "avoid"?: [...], "stop_short_yd"?: 0-200, "walk_only"?: bool} -> plan and
                                start walking (refused while a move runs); stop_short_yd: end that many yards
                                (straight line) before `to`, e.g. at a mob camp's edge; walk_only (also on plan): one
                                walk from the main, no flights
Every plan also avoids the flight nodes a member is known to lack (learnt from flight_map, data/longmove/nodes.json).
An unexpected error answers 500 with {"ok": false, "error"} (never an empty reply).
  POST /api/longmove/stop       stop the move (the main is stopped where it stands)
  POST /api/longmove/nodes      {"discovered"?: [ids / names], "undiscovered"?: [...]}: what all five have (not)
                                discovered; plans fly only to nodes all five have (known_nodes_only, field note 8)
                                plus a flight master near the start; plan / start also take "allow": [...] for one
                                plan

A POST must be JSON (Content-Type application/json) and come from no page or from this server's own page (Origin
http://127.0.0.1:<port> / http://localhost:<port>): another web page in a browser cannot move the characters. Every
request must name this server in its Host header (no DNS rebinding). The state is read without the walker's lock
and a stop only flags the walker (both answer while a tick waits for the game); a start plans first and takes the
lock only to commit."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from longmove.engine import wakes

HERE = Path(__file__).resolve().parent
MAX_BODY = 4096
MAX_TO = 200
MAX_AVOID = 30
MAX_SHORT_YD = 200
MAX_WAIT_S = 300.0
WAIT_POLL_S = 0.5


def avoid_of(req, key="avoid"):
    """-> (the request's avoid (or allow / discovered / undiscovered) list or None, an error text or None)."""
    a = req.get(key)
    if a is None:
        return None, None
    if not isinstance(a, list) or len(a) > MAX_AVOID or not all(
            (isinstance(x, int) and not isinstance(x, bool) and x > 0) or (isinstance(x, str) and 0 < len(x.strip()) <= 60)
            for x in a):
        return None, f"'{key}' must be a list of up to {MAX_AVOID} node ids or names (1-60 chars)"
    return [x.strip() if isinstance(x, str) else x for x in a], None
FILES = {"/": ("page.html", "text/html; charset=utf-8"), "/page.js": ("page.js", "text/javascript; charset=utf-8")}
CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'"


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False   # Windows SO_REUSEADDR would let a second instance bind the same port


def make_server(walker, lock, port, host="127.0.0.1", info=None):
    class Handler(BaseHTTPRequestHandler):
        def _host_ok(self):
            port_now = self.server.server_address[1]
            return (self.headers.get("Host") or "") in (f"127.0.0.1:{port_now}", f"localhost:{port_now}")

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            try:
                return self._get()
            except Exception as e:  # noqa: BLE001  one bad request answers, it never kills the reply
                return self._fail(e)

        def do_POST(self):  # noqa: N802
            try:
                return self._post()
            except Exception as e:  # noqa: BLE001
                return self._fail(e)

        def _fail(self, e):
            try:
                self._send(500, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
            except Exception:  # noqa: BLE001  the client may be gone
                pass

        def _get(self):
            if not self._host_ok():
                return self._send(403, {"ok": False, "error": "unexpected Host"})
            path = self.path.split("?", 1)[0]
            if path in FILES:
                name, ctype = FILES[path]
                return self._send(200, (HERE / name).read_bytes(), ctype)
            if path.rstrip("/") == "/api/longmove":
                return self._send(200, {"ok": True, **walker.state(), "service": dict(info or {})})
            if path.rstrip("/") == "/api/longmove/wait":
                return self._wait()
            self._send(404, {"ok": False, "error": "GET /, /api/longmove or /api/longmove/wait"})

        def _wait(self):
            """GET /api/longmove/wait?since=<seq>&timeout=<s>: block until the move is not moving, or an event after
            `since` (default: now) ends a wait (engine.wakes), or the timeout (1-300 s, default 60). -> the state plus
            woke (phase / event / cursor_old / timeout) and the waking event. Polls the walker every 0.5 s without
            its lock (a tick waiting for the game never delays it)."""
            q = parse_qs(urlparse(self.path).query)
            try:
                timeout = min(MAX_WAIT_S, max(1.0, float((q.get("timeout") or ["60"])[0])))
                since = int((q.get("since") or [getattr(walker, "seq", 0)])[0])
            except ValueError:
                return self._send(400, {"ok": False, "error": "timeout must be seconds 1-300, since an event seq"})
            t_end = time.monotonic() + timeout
            woke, event = "timeout", None
            while True:
                evs = list(getattr(walker, "events", []) or [])
                if evs and since < (evs[0].get("seq") or 0) - 1:
                    woke = "cursor_old"           # events after since have rolled off: look at the state
                    break
                hit = next((e for e in evs if (e.get("seq") or 0) > since and wakes(e)), None)
                if hit:
                    woke, event = "event", hit
                    break
                if walker.phase != "moving":
                    woke = "phase"
                    break
                if time.monotonic() >= t_end:
                    break
                time.sleep(WAIT_POLL_S)
            return self._send(200, {"ok": True, "woke": woke, "event": event, **walker.state(),
                                    "service": dict(info or {})})

        def _post(self):
            path = self.path.split("?", 1)[0].rstrip("/")
            if not self._host_ok():
                return self._send(403, {"ok": False, "error": "unexpected Host"})
            if path not in ("/api/longmove/plan", "/api/longmove/start", "/api/longmove/stop", "/api/longmove/nodes"):
                return self._send(404, {"ok": False, "error": "POST /api/longmove/plan | start | stop | nodes"})
            try:   # the body is read first (bounded), so a refusal never cuts the client off mid-send
                n = int(self.headers.get("Content-Length") or 0)
                if n < 0 or n > MAX_BODY:
                    raise ValueError("bad Content-Length")
                body = self.rfile.read(n)
            except ValueError as e:
                self.close_connection = True
                return self._send(400, {"ok": False, "error": f"bad request: {e}"})
            origin, port_now = self.headers.get("Origin"), self.server.server_address[1]
            if origin is not None and origin not in (f"http://127.0.0.1:{port_now}", f"http://localhost:{port_now}"):
                return self._send(403, {"ok": False, "error": "only this server's own page may post"})
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                return self._send(415, {"ok": False, "error": "Content-Type application/json is required"})
            try:
                req = json.loads(body.decode("utf-8") or "{}")
                if not isinstance(req, dict):
                    raise ValueError("a JSON object is expected")
            except ValueError as e:
                return self._send(400, {"ok": False, "error": f"bad request: {e}"})
            if path.endswith("/stop"):
                return self._send(200, walker.request_stop())
            if path.endswith("/nodes"):
                disc, err1 = avoid_of(req, "discovered")
                und, err2 = avoid_of(req, "undiscovered")
                if err1 or err2 or not (disc or und):
                    return self._send(400, {"ok": False,
                                            "error": err1 or err2 or "give 'discovered' and / or 'undiscovered'"})
                with lock:
                    return self._send(200, walker.teach(disc or [], und or []))
            to = req.get("to")
            if not isinstance(to, str) or not to.strip() or len(to) > MAX_TO:
                return self._send(400, {"ok": False, "error": f"'to' must be a non-empty string up to {MAX_TO} chars"})
            avoid, err = avoid_of(req)
            if err:
                return self._send(400, {"ok": False, "error": err})
            short = req.get("stop_short_yd")
            if path.endswith("/start") and short is not None and (
                    isinstance(short, bool) or not isinstance(short, (int, float)) or not 0 <= short <= MAX_SHORT_YD):
                return self._send(400, {"ok": False, "error": f"'stop_short_yd' must be a number of yards 0-{MAX_SHORT_YD}"})
            walk_only = req.get("walk_only", False)
            if not isinstance(walk_only, bool):
                return self._send(400, {"ok": False, "error": "'walk_only' must be true or false"})
            allow, err = avoid_of(req, "allow")
            if err:
                return self._send(400, {"ok": False, "error": err})
            wo = dict({"walk_only": True} if walk_only else {}, **({"allow": allow} if allow else {}))
            if path.endswith("/plan"):
                frm = req.get("from")
                if frm is not None and (not isinstance(frm, str) or not frm.strip() or len(frm) > MAX_TO):
                    return self._send(400, {"ok": False, "error": f"'from' must be a non-empty string up to {MAX_TO} chars"})
                return self._send(200, walker.make_plan(to.strip(), frm.strip() if frm else None, avoid=avoid, **wo))
            bad = walker.check_start()
            if bad:
                return self._send(200, bad)
            plan = walker.make_plan(to.strip(), avoid=avoid, **wo)   # seconds (path_plan checks): outside the lock
            if not plan.get("ok"):
                return self._send(200, plan)
            with lock:
                return self._send(200, walker.start(to.strip(), plan=plan, avoid=avoid, **wo,
                                                    **({"stop_short_yd": float(short)} if short else {})))

        def log_message(self, fmt, *args):  # quiet
            pass

    srv = _Server((host, port), Handler)
    srv.daemon_threads = True
    return srv


def serve_in_thread(srv):
    t = threading.Thread(target=srv.serve_forever, name="longmove-http", daemon=True)
    t.start()
    return t
