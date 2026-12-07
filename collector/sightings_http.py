"""Read-only HTTP view of collector/sightings.py, served by the collector process on 127.0.0.1 only.

  GET /                         the page (collector/sightings.html): newest first, category and name drop-downs
  GET /api/sightings            ?category=&name= (a fragment, any case)&exact= (the whole name)&alive=1|0
                                &sort=last|first&limit=500&near=<member> (distance from that member, now)
                                added 2026-12-05 (the old answers are unchanged without them):
                                &entry=1178,1621 (template numbers, as quest_log objectives give them)&role=vendor
                                &atlas=1 (also the saved NPCs not in the 10-minute cache; atlas=only: just those)
                                &compact=1 (the fields an agent needs) | &summary=1 (one line per name) | &fields=a,b
  GET /api/atlas                the saved fixed NPCs (collector/atlas.py): same filters and views as /api/sightings
  GET /api/mapcoord             ?zone=Westfall&x=56.6&y=52.7   map percent -> world x, y (collector/mapcoord.py)
  GET /api/mappct               ?map=0&x=-10628.9&y=1036.7 (or ?near=<member>)   world -> zone and map percent
  GET /api/names                ?category=   the names seen, with counts (the name drop-down)
  GET /api/categories           the categories with counts (the category drop-down)
  GET /api/health               entries, rounds, the last round's time, keep_s (and the atlas's state)
  GET /api/bags                 each member's last bag read {free, total, level ok / low, age_s} (collector/runner.py)
Agents can use the same API, e.g. curl "http://127.0.0.1:8771/api/sightings?name=briar&summary=1&near=Owenheal".
A bad parameter answers 400 with {"error"}. The server runs in daemon threads; a failing request never touches the
collector's round."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import mapcoord

PAGE = Path(__file__).with_name("sightings.html")
MAX_LIMIT = 5000
YES = {"1": True, "true": True, "yes": True, "0": False, "false": False, "no": False}


def _entries(text):
    """'1178, 1621' -> {1178, 1621}; None when empty. Raises ValueError on a non-number."""
    if not text:
        return None
    try:
        return {int(p) for p in str(text).replace(" ", "").split(",") if p}
    except ValueError:
        raise ValueError(f"entry must be numbers separated by commas, not {text!r}") from None


def _num(q, k):
    try:
        return float(q[k])
    except KeyError:
        raise ValueError(f"{k} is required") from None
    except ValueError:
        raise ValueError(f"{k} must be a number, not {q[k]!r}") from None


def query_args(q, where, atlas_default=None):
    """The /api/sightings and /api/atlas parameters -> Sightings.query keyword arguments."""
    alive = YES.get(q.get("alive", "").lower())
    try:
        limit = max(1, min(MAX_LIMIT, int(q.get("limit") or 500)))
    except ValueError:
        limit = 500
    near = where(q["near"]) if q.get("near") else None
    atlas = atlas_default
    a = q.get("atlas", "").lower()
    if a == "only":
        atlas = "only"
    elif YES.get(a):
        atlas = atlas or "also"
    view = "summary" if YES.get(q.get("summary", "").lower()) else \
        "compact" if YES.get(q.get("compact", "").lower()) else "full"
    fields = [f for f in (q.get("fields") or "").replace(" ", "").split(",") if f] or None
    return {"cat": q.get("category") or None, "name": q.get("name") or None, "exact": q.get("exact") or None,
            "alive": alive, "sort": "first" if q.get("sort") == "first" else "last", "limit": limit, "near": near,
            "entries": _entries(q.get("entry")), "role": q.get("role") or None, "atlas": atlas, "view": view,
            "fields": fields}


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
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str, separators=(",", ":")))

    def do_GET(self):  # noqa: N802  (http.server's name)
        try:
            u = urlparse(self.path)
            q = {k: v[-1] for k, v in parse_qs(u.query).items()}
            s = self.server.sightings
            if u.path in ("/", "/index.html"):
                return self._send(200, self.server.page(), "text/html; charset=utf-8")
            if u.path == "/api/sightings":
                return self._json(s.query(**query_args(q, self.server.where)))
            if u.path == "/api/atlas":
                return self._json(s.query(**query_args(q, self.server.where, atlas_default="only")))
            if u.path == "/api/mapcoord":
                return self._json(mapcoord.zones().to_world(q.get("zone"), _num(q, "x"), _num(q, "y")))
            if u.path == "/api/mappct":
                prefer = q.get("zone")
                if q.get("near"):
                    pos, map_id = self.server.where(q["near"]), self.server.map_of(q["near"])
                    if not pos or map_id is None:
                        raise ValueError(f"no position / map for {q['near']!r} now")
                    x, y = pos[0], pos[1]
                    prefer = prefer or self.server.zone_of(q["near"])
                else:
                    map_id, x, y = int(_num(q, "map")), _num(q, "x"), _num(q, "y")
                zs = mapcoord.zones().to_pct(map_id, x, y, prefer=prefer)
                by = "status zone" if prefer and zs and zs[0]["zone"].lower() == str(prefer).lower() else "smallest"
                return self._json({"map_id": map_id, "x": x, "y": y, "zone": zs[0] if zs else None,
                                   "zone_by": by if zs else None, "candidates": zs})
            if u.path == "/api/names":
                return self._json({"names": s.names(cat=q.get("category") or None)})
            if u.path == "/api/categories":
                return self._json({"categories": s.categories()})
            if u.path == "/api/health":
                return self._json(s.stats())
            if u.path == "/api/party":
                # 2026-12-06 (add-only): module 2's travel hold and retreat, for the agents: while retreat.on the
                # guards walk the five back, an agent's move_to would pull them into the mobs again
                return self._json(self.server.party())
            if u.path == "/api/bags":
                # 2026-12-07 (user: "只检查包裹是不是快满了"): bag space only, read every bags_s per member
                return self._json(self.server.bags())
            return self._json({"error": f"no such path: {u.path}"}, 404)
        except ValueError as e:  # a bad parameter
            try:
                self._json({"error": str(e)[:200]}, 400)
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001  one bad request must not kill the thread
            try:
                self._json({"error": f"{type(e).__name__}: {str(e)[:160]}"}, 500)
            except Exception:  # noqa: BLE001
                pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, sightings, where, map_of, zone_of, party, bags):
        super().__init__(addr, _Handler)
        self.sightings, self.where, self.map_of, self.zone_of = sightings, where, map_of, zone_of
        self.party, self.bags = party, bags

    def page(self):
        try:
            return PAGE.read_bytes()
        except OSError as e:
            return f"<p>page missing: {e}</p>".encode("utf-8")


def start(sightings, port, where=lambda name: None, host="127.0.0.1", map_of=lambda name: None,
          zone_of=lambda name: None, party=lambda: {"ok": False, "error": "no party state here"},
          bags=lambda: {"ok": False, "error": "no bag reads here"}):
    """Serve on host:port in a daemon thread. -> the server (call .shutdown() to stop). Raises OSError when the port
    is taken. where(member) -> [x, y, z] of that member now, or None (for ?near=); map_of(member) -> its map id now,
    zone_of(member) -> its status zone now, or None (for /api/mappct?near=); party() -> the dict /api/party
    answers (module 2's travel hold and retreat); bags() -> the dict /api/bags answers."""
    srv = _Server((host, int(port)), sightings, where, map_of, zone_of, party, bags)
    threading.Thread(target=srv.serve_forever, name="sightings-http", daemon=True).start()
    return srv
