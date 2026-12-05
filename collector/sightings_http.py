"""Read-only HTTP view of collector/sightings.py, served by the collector process on 127.0.0.1 only.

  GET /                         the page (collector/sightings.html): newest first, category and name drop-downs
  GET /api/sightings            ?category=&name= (a fragment, any case)&exact= (the whole name)&alive=1|0
                                &sort=last|first&limit=500&near=<member> (distance from that member, now)
  GET /api/names                ?category=   the names seen, with counts (the name drop-down)
  GET /api/categories           the categories with counts (the category drop-down)
  GET /api/health               entries, rounds, the last round's time, keep_s
Agents can use the same API, e.g. curl "http://127.0.0.1:8771/api/sightings?name=briar".
The server runs in daemon threads; a failing request never touches the collector's round."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PAGE = Path(__file__).with_name("sightings.html")
MAX_LIMIT = 5000


class _Handler(BaseHTTPRequestHandler):
    server_version = "wow-sightings/1"

    def log_message(self, fmt, *args):  # no stderr line per request
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str))

    def do_GET(self):  # noqa: N802  (http.server's name)
        try:
            u = urlparse(self.path)
            q = {k: v[-1] for k, v in parse_qs(u.query).items()}
            s = self.server.sightings
            if u.path in ("/", "/index.html"):
                return self._send(200, self.server.page(), "text/html; charset=utf-8")
            if u.path == "/api/sightings":
                alive = {"1": True, "true": True, "0": False, "false": False}.get(q.get("alive", "").lower())
                try:
                    limit = max(1, min(MAX_LIMIT, int(q.get("limit") or 500)))
                except ValueError:
                    limit = 500
                near = self.server.where(q["near"]) if q.get("near") else None
                res = s.query(cat=q.get("category") or None, name=q.get("name") or None,
                              exact=q.get("exact") or None, alive=alive,
                              sort="first" if q.get("sort") == "first" else "last", limit=limit, near=near)
                return self._json(res)
            if u.path == "/api/names":
                return self._json({"names": s.names(cat=q.get("category") or None)})
            if u.path == "/api/categories":
                return self._json({"categories": s.categories()})
            if u.path == "/api/health":
                return self._json(s.stats())
            return self._json({"error": f"no such path: {u.path}"}, 404)
        except Exception as e:  # noqa: BLE001  one bad request must not kill the thread
            try:
                self._json({"error": f"{type(e).__name__}: {str(e)[:160]}"}, 500)
            except Exception:  # noqa: BLE001
                pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, sightings, where):
        super().__init__(addr, _Handler)
        self.sightings, self.where = sightings, where

    def page(self):
        try:
            return PAGE.read_bytes()
        except OSError as e:
            return f"<p>page missing: {e}</p>".encode("utf-8")


def start(sightings, port, where=lambda name: None, host="127.0.0.1"):
    """Serve on host:port in a daemon thread. -> the server (call .shutdown() to stop). Raises OSError when the port
    is taken. where(member) -> [x, y, z] of that member now, or None (for ?near=)."""
    srv = _Server((host, int(port)), sightings, where)
    threading.Thread(target=srv.serve_forever, name="sightings-http", daemon=True).start()
    return srv
