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
  GET /api/party_items          added 2026-12-09 (loot+ phase 0, docs/design-loot-plus-20261209.md section 4): what
                                data/party_items.json has, each section with its age_s: {ok, schema, every_s,
                                written_ts, members: {member: {inventory, quests, equipment, skills}}}
                                (collector/party_items.py)
  GET /api/quests/givers        added 2026-12-08 (Supervisor: "找任务 NPC 太费时间"): the quest givers, cache and atlas
                                together, one item per NPC, whose quest marker for at least one member is asked for:
                                &status=available (default; a comma list of available, completable, accepted,
                                unavailable, none)&member=Owenheal (only that member's marker counts)
                                &zone=Hillsbrad Foothills (exact, any case)&map=0
                                &near=-850,-540[,7] or near=<member> (nearest first, near_yd; a member's own map unless
                                map= is given)&radius_yd=80&max_age_s=600 (older markers do not count)&limit=500
                                -> {now, status, total, count, items: [{name, entry, id, pos, map, zone, roles, source,
                                age_s, members (whose marker matches), markers {member: {marker, age_s}}, near_yd}]}
Agents can use the same API, e.g. curl "http://127.0.0.1:8771/api/sightings?name=briar&summary=1&near=Owenheal".
A bad parameter answers 400 with {"error"}. Every request must name this server in its Host header (127.0.0.1:<port>
or localhost:<port>), else 403 {"error": "unexpected Host"} (2026-12-09, review-lootplus-p0-20261209 item 10: no DNS
rebinding, as longmove/http.py). The server runs in daemon threads; a failing request never touches the
collector's round."""
import json
import math
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import mapcoord
from .sightings import QUEST_MARKERS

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


def _finite(q, k, lo=0.0):
    """q[k] as a finite number not below lo, or None when it is not given. Raises ValueError."""
    if not q.get(k):
        return None
    try:
        v = float(q[k])
    except ValueError:
        v = math.nan
    if not math.isfinite(v) or v < lo:
        raise ValueError(f"{k} must be a number of at least {lo:g}, not {q[k]!r}")
    return v


def quest_args(q, where, map_of, members=None):
    """The /api/quests/givers parameters -> Sightings.quest_givers keyword arguments. Raises ValueError (a 400) on
    a bad one. members: the party's names (member= and near=<member> in any case; an unknown one is refused), None:
    not checked."""
    canon = {str(m).lower(): m for m in members or ()}

    def who(text, k):
        if not canon:
            return text
        if text.lower() not in canon:
            raise ValueError(f"{k}: no such member {text!r} (one of {', '.join(canon.values())})")
        return canon[text.lower()]

    status = [p.strip().lower() for p in (q.get("status") or "available").split(",") if p.strip()]
    if not status or any(p not in QUEST_MARKERS for p in status):
        raise ValueError(f"status must be one or more of {','.join(QUEST_MARKERS)}, not {q.get('status')!r}")
    member = who(q["member"], "member") if q.get("member") else None
    map_id = None
    if q.get("map"):
        try:
            map_id = int(q["map"])
        except ValueError:
            raise ValueError(f"map must be a whole number (0 Eastern Kingdoms, 1 Kalimdor ...), not {q['map']!r}") \
                from None
    near = None
    if q.get("near"):
        text = q["near"]
        if "," in text:   # x,y or x,y,z
            try:
                near = [float(p) for p in text.split(",")]
            except ValueError:
                near = []
            if len(near) not in (2, 3) or not all(math.isfinite(v) for v in near):
                raise ValueError(f"near must be x,y or x,y,z (world coordinates) or a member, not {text!r}")
        else:             # a member: where it is now, on its map unless map= says another
            name = who(text, "near")
            near = where(name)
            if not near:
                raise ValueError(f"no position for {text!r} now")
            if map_id is None:
                map_id = map_of(name)
    radius = _finite(q, "radius_yd")
    if radius is not None and near is None:
        raise ValueError("radius_yd needs near")
    try:
        limit = max(1, min(MAX_LIMIT, int(q.get("limit") or 500)))
    except ValueError:
        raise ValueError(f"limit must be a whole number, not {q['limit']!r}") from None
    return {"status": status, "member": member, "zone": q.get("zone") or None, "map_id": map_id, "near": near,
            "radius_yd": radius, "max_age_s": _finite(q, "max_age_s"), "limit": limit}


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

    def _host_ok(self):
        """The Host header names this server: 127.0.0.1:<port> or localhost:<port> (no DNS rebinding: a page on
        another name that resolves to 127.0.0.1 sends its own name; as longmove/http.py, review-lootplus-p0-20261209
        item 10). The console's window (http://127.0.0.1:<port>/, its page's relative fetches) and longmove's Live
        (http://127.0.0.1:<port>) send 127.0.0.1:<port>."""
        port = self.server.server_address[1]
        return (self.headers.get("Host") or "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):  # noqa: N802  (http.server's name)
        try:
            if not self._host_ok():
                return self._json({"error": "unexpected Host"}, 403)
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
            if u.path == "/api/party_items":
                # 2026-12-09 (loot+ phase 0): bags, quest collect objectives, equipment, weapon skills, read only
                return self._json(self.server.party_items())
            if u.path == "/api/orca/sessions" and self.server.orca is not None:
                return self._json(self.server.orca.list())
            if u.path == "/api/idle/config" and self.server.idle is not None:
                return self._json({"ok": True, "config": self.server.idle.config()})
            if u.path == "/api/bags/config" and self.server.bagwatch is not None:
                return self._json({"ok": True, "config": self.server.bagwatch.config()})
            if u.path == "/api/quests/givers":
                # 2026-12-08 (Supervisor: "找任务 NPC 太费时间"): who has a quest for whom, cache and atlas together
                return self._json(s.quest_givers(**quest_args(q, self.server.where, self.server.map_of,
                                                              self.server.members)))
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


def _body(handler, limit=16384):
    """The request's JSON object body -> dict; raises ValueError (a 400) when it is not one."""
    n = int(handler.headers.get("Content-Length") or 0)
    if n <= 0 or n > limit:
        raise ValueError("请求要一个 JSON 对象（Content-Length 1–16384）")
    try:
        d = json.loads(handler.rfile.read(n).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("请求体不是合法的 JSON") from None
    if not isinstance(d, dict):
        raise ValueError("请求要一个 JSON 对象")
    return d


def _do_write(handler, method):
    """POST / DELETE (2026-12-13, wow commander msg_67bb4cbac3b0): the Orca sessions and the idle watch's config."""
    try:
        if not handler._host_ok():
            return handler._json({"error": "unexpected Host"}, 403)
        # review-524fae4 item 1 (blocker): a page in a local browser posts text/plain with no preflight and its own
        # Origin; the Host check alone lets it through. As longmove/http.py: an Origin other than this server's own
        # -> 403, a POST that is not application/json -> 415 (the CLI and grind send JSON and no Origin). The
        # connection is closed on a refusal (its body is not read)
        port = handler.server.server_address[1]
        origin = handler.headers.get("Origin")
        if origin is not None and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            handler.close_connection = True
            return handler._json({"ok": False, "error": "only this server's own page may write"}, 403)
        if method == "POST" and (handler.headers.get("Content-Type") or "").split(";")[0].strip().lower() \
                != "application/json":
            handler.close_connection = True
            return handler._json({"ok": False, "error": "Content-Type application/json is required"}, 415)
        u = urlparse(handler.path)
        orca, idle = handler.server.orca, handler.server.idle
        if method == "POST" and u.path == "/api/orca/register" and orca is not None:
            b = _body(handler)
            r = orca.register(b.get("handle"), b.get("role"), b.get("events"))
            return handler._json(r, 200 if r.get("ok") else 400)
        if method == "DELETE" and u.path.startswith("/api/orca/register/") and orca is not None:
            r = orca.unregister(u.path.rsplit("/", 1)[1])
            return handler._json(r, 200 if r.get("ok") else 400)
        if method == "POST" and u.path == "/api/orca/notify" and orca is not None:
            b = _body(handler)
            if not isinstance(b.get("simulate", False), bool):   # review-batch2 item 5: 1 is no true
                return handler._json({"ok": False, "error": "simulate 要 true 或 false"}, 400)
            if b.get("simulate"):   # commander msg_4aadfe710fe6: the console's 发送模拟消息, answered once sent
                r = orca.simulate(b.get("event"), b.get("text"), subject=b.get("subject"), handle=b.get("handle"))
            else:
                r = orca.notify(b.get("event"), b.get("text"), subject=b.get("subject"), role=b.get("role"),
                                handle=b.get("handle"))
            return handler._json(r, 200 if r.get("ok") else r.get("code", 400))
        if method == "POST" and u.path == "/api/idle/config" and idle is not None:
            r = idle.set_config(_body(handler))
            return handler._json(r, 200 if r.get("ok") else 400)
        bw = handler.server.bagwatch
        if method == "POST" and u.path == "/api/bags/config" and bw is not None:
            r = bw.set_config(_body(handler))
            return handler._json(r, 200 if r.get("ok") else 400)
        return handler._json({"error": f"no such path: {u.path}"}, 404)
    except ValueError as e:
        try:
            handler._json({"ok": False, "error": str(e)[:200]}, 400)
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001
        try:
            handler._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}, 500)
        except Exception:  # noqa: BLE001
            pass


_Handler.do_POST = lambda self: _do_write(self, "POST")      # noqa: N815  (http.server's names)
_Handler.do_DELETE = lambda self: _do_write(self, "DELETE")  # noqa: N815


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, sightings, where, map_of, zone_of, party, bags, members=None, party_items=None,
                 orca=None, idle=None, bagwatch=None):
        super().__init__(addr, _Handler)
        self.orca, self.idle = orca, idle   # collector/orca.py Registry, collector/idle.py IdleWatch (or None)
        self.bagwatch = bagwatch            # collector/bagwatch.py BagWatch (or None)
        self.sightings, self.where, self.map_of, self.zone_of = sightings, where, map_of, zone_of
        self.party, self.bags = party, bags
        self.party_items = party_items or (lambda: {"ok": False, "error": "no party items here"})
        self.members = list(members) if members else None

    def page(self):
        try:
            return PAGE.read_bytes()
        except OSError as e:
            return f"<p>page missing: {e}</p>".encode("utf-8")


def start(sightings, port, where=lambda name: None, host="127.0.0.1", map_of=lambda name: None,
          zone_of=lambda name: None, party=lambda: {"ok": False, "error": "no party state here"},
          bags=lambda: {"ok": False, "error": "no bag reads here"}, members=None, party_items=None, orca=None,
          idle=None, bagwatch=None):
    """Serve on host:port in a daemon thread. -> the server (call .shutdown() to stop). Raises OSError when the port
    is taken. where(member) -> [x, y, z] of that member now, or None (for ?near=); map_of(member) -> its map id now,
    zone_of(member) -> its status zone now, or None (for /api/mappct?near=); party() -> the dict /api/party
    answers (module 2's travel hold and retreat); bags() -> the dict /api/bags answers; members: the party's names
    (/api/quests/givers checks member= and near=<member> against them; None: not checked); party_items() -> the dict
    /api/party_items answers (None: {"ok": false})."""
    srv = _Server((host, int(port)), sightings, where, map_of, zone_of, party, bags, members, party_items, orca, idle,
                  bagwatch)
    threading.Thread(target=srv.serve_forever, name="sightings-http", daemon=True).start()
    return srv
