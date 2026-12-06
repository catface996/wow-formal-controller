"""The long move's HTTP side, 127.0.0.1 only (port in longmove/config.json, default 8772):

  GET  /                        the page (page.html + page.js): destination, 规划 / 出发 / 停止, state, segments, events
  GET  /api/longmove            the walker's state (phase idle / moving / arrived / stopped, wait, segment, events)
  POST /api/longmove/plan       {"to": "<map>:x,y,z" | "node:<name>"} -> the route plan, nothing moves
  POST /api/longmove/start      {"to": ...} -> plan and start walking (refused while a move runs)
  POST /api/longmove/stop       stop the move (the main is stopped where it stands)

A POST must be JSON (Content-Type application/json) and come from no page or from this server's own page (Origin
http://127.0.0.1:<port> / http://localhost:<port>): another web page in a browser cannot move the characters."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_BODY = 4096
MAX_TO = 200
FILES = {"/": ("page.html", "text/html; charset=utf-8"), "/page.js": ("page.js", "text/javascript; charset=utf-8")}
CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'"


def make_server(walker, lock, port, host="127.0.0.1"):
    class Handler(BaseHTTPRequestHandler):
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
            path = self.path.split("?", 1)[0]
            if path in FILES:
                name, ctype = FILES[path]
                return self._send(200, (HERE / name).read_bytes(), ctype)
            if path.rstrip("/") == "/api/longmove":
                with lock:
                    return self._send(200, {"ok": True, **walker.state()})
            self._send(404, {"ok": False, "error": "GET / or /api/longmove"})

        def do_POST(self):  # noqa: N802
            path = self.path.split("?", 1)[0].rstrip("/")
            if path not in ("/api/longmove/plan", "/api/longmove/start", "/api/longmove/stop"):
                return self._send(404, {"ok": False, "error": "POST /api/longmove/plan | start | stop"})
            origin, port_now = self.headers.get("Origin"), self.server.server_address[1]
            if origin is not None and origin not in (f"http://127.0.0.1:{port_now}", f"http://localhost:{port_now}"):
                return self._send(403, {"ok": False, "error": "only this server's own page may post"})
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                return self._send(415, {"ok": False, "error": "Content-Type application/json is required"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    raise ValueError("body too large")
                req = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                if not isinstance(req, dict):
                    raise ValueError("a JSON object is expected")
            except ValueError as e:
                return self._send(400, {"ok": False, "error": f"bad request: {e}"})
            if path.endswith("/stop"):
                with lock:
                    return self._send(200, walker.stop())
            to = req.get("to")
            if not isinstance(to, str) or not to.strip() or len(to) > MAX_TO:
                return self._send(400, {"ok": False, "error": f"'to' must be a non-empty string up to {MAX_TO} chars"})
            if path.endswith("/plan"):
                return self._send(200, walker.make_plan(to.strip()))
            with lock:
                return self._send(200, walker.start(to.strip()))

        def log_message(self, fmt, *args):  # quiet
            pass

    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def serve_in_thread(srv):
    t = threading.Thread(target=srv.serve_forever, name="longmove-http", daemon=True)
    t.start()
    return t
