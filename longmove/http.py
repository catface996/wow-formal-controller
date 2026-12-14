"""The long move's HTTP side, 127.0.0.1 only (port in longmove/config.json, default 8772):

  GET  /                        the page (page.html + page.js): destination, 规划 / 出发 / 停止, state, segments, events
  GET  /api/longmove            the walker's state (phase idle / moving / arrived / stopped, wait, segment, events);
                                per segment eta_s, the current one's started_at / expected_done_at / left_s, the
                                move's remaining_eta_s / expected_arrival_at (epoch s, like now) and next_check_in_s;
                                ?brief=1: ~400 bytes instead of ~5.8 KB (engine.brief_of, Supervisor 2026-12-07)
  GET  /api/longmove/danger     the remembered high-level hostile mobs (danger.py: at or above their kind's line above
                                the main when seen: normal danger_levels, elite / rare / boss / NPC danger_levels_elite), each with
                                counts_now (for the main's level now), places kept, last place / time, zone (where its
                                last place was seen from) and capital_places; capital: {yd, zones} (danger_capital_yd)
  GET  /api/longmove/wait       ?since=<seq>&timeout=<1-300 s>: answers when the move ends / stops / plans again, a
                                segment is done or a fight / retreat pause begins (after event seq `since`), else
                                at the timeout; the answer is the state plus woke and event (user 2026-12-07: fewer
                                polls, fewer tokens); &until=end: only when the move ends / stops (the sync mode,
                                user 2026-12-07 "同步就相当于到达目的地会返回结果"); &brief=1: the short state
  GET  /api/longmove/preview    ?from=<map>:x,y,z|node:<name>&to=...[&avoid=..][&allow=..]: the trip preview
                                (longmove/preview.py, wow commander msg_ca18b11a0fe1): route's graph only (no path_plan,
                                no game call), each segment's way and time, the zones / water memory a walk's straight
                                line passes; nothing moves
  POST /api/longmove/plan       {"to": "<map>:x,y,z" | "node:<name>", "from"?: same forms or "char:<name>",
                                "avoid"?: [flight node ids / name fragments]} -> the route plan, nothing moves (from:
                                default the main where it stands); from the main its warnings also hold the danger
                                memory's brief (danger_old) and, when the memory refuses a start of it now, "按现在的
                                危险记忆，出发会被拒（...）" (would_refuse; W-D fix round, Supervisor msg_fdda1f22866f),
                                else, when the walk from the main passes a place that counts now (by its straight
                                line), "出发后第一段路会停下（...）" (would_stop; review-danger-fresh-followup-20261209
                                low 2), both first of the warnings;
                                "ignore_danger"?: [mob names] as on start: those are not "would refuse" and not in the
                                brief (Supervisor msg_2aa2bbba7b6f); the water memory too (small-4 C): "按现在的水下记忆，
                                出发会被拒（...）" and would_refuse {text, water} (or water / water_text added to the
                                danger's would_refuse), not with "ignore_water": true
  POST /api/longmove/start      {"to": ..., "avoid"?: [...], "stop_short_yd"?: 0-200, "near_fight_yd"?: 0-400 (this
                                move's own, grind's 40: a fight farther out stops it only for a crowd at the end),
                                "walk_only"?: bool,
                                "brief"?: bool, "wait_s"?: 0-300} -> plan and start walking (refused while a move
                                runs); stop_short_yd: end that many yards (straight line) before `to`, e.g. at a mob
                                camp's edge; walk_only (also on plan): one walk from the main, no flights; brief: the
                                short start answer (engine.brief_start); wait_s: answer when the move ends / stops or
                                wait_s after the request (the plan's seconds included), as wait?until=end does, with
                                the start answer under "started"; notify {to: term_..., reply_to?: msg_...,
                                subject_prefix?, cc?: true | term_...}: an Orca handoff (or a reply to reply_to)
                                when the move ends (engine._notify; user 2026-12-07 "原有的能力不变，是做扩展");
                                loot: false = no loot after this move's fights (default config loot 1, user
                                2026-12-07 "注意，打完怪，要loot"); ignore_danger: [mob names] this move does not
                                refuse or stop for when remembered (a start near a high-level mob is refused:
                                danger.py, Supervisor 2026-12-08); ignore_danger_in_view: true also when one of them
                                is in view on the way; ignore_water: true goes although the main sets off within
                                water_memory_yd of a place where a move stopped for water or a walk passes within
                                water_route_yd of one (small-4 C, water.py; review-small4-20261210 low 5; else
                                refused); allow_no_guards: true starts although a guard is not running live (guards.py:
                                by default a start is refused, 400, while one of the five is stopped, stale or in
                                --dry-run; wow commander 2026-12-12 B)
Every plan also avoids the flight nodes a member is known to lack (learnt from flight_map, data/longmove/nodes.json).
An unexpected error answers 500 with {"ok": false, "error"} (never an empty reply).
  POST /api/longmove/stop       stop the move (the main is stopped where it stands); {"exit": true} (the console's
                                quit / stop all / kill all): loot+ first stops the members it sent walking, as at
                                the service's exit (B), then the move; "how": "stop_all" / "kill_all" (with exit
                                true; default "exit") is what loot+'s stop line says
  GET  /api/longmove/water      the water memory (small-4 C, water.py): {yd, route_yd, places: [{id, map, at, dives, t,
                                last_t, stops, why, to, ago_s, first_ago_s}]}, the newest stop first
  POST /api/longmove/water/forget  {"id": n} or {"at": [x, y, z] | "x,y,z", "map"?: n, "yd"?: 0-200 (default 10)}:
                                forget that place / every place with a dive point within yd of at -> {forgot, left}
                                (under the walker's lock, as the tick that remembers: it answers after a tick)
  GET  /api/loot, POST /api/loot/run | hold | release   loot+ (lootplus/http.py: its state, a run on request, the
                                helmsman's hold), the same checks as every request here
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
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from longmove import guards as guards_mod
from longmove import zones as zones_mod
from longmove.engine import EXIT_HOWS, brief_event, brief_of, brief_start, wakes

try:
    from lootplus import http as loot_http
    LOOT_HTTP_ERROR = None
except Exception as e:  # noqa: BLE001  loot+'s trouble never stops the long move (host review item 7): /api/loot* 503
    loot_http, LOOT_HTTP_ERROR = None, f"{type(e).__name__}: {str(e)[:160]}"
LOOT_GET_PATHS = loot_http.GET_PATHS if loot_http else ("/api/loot",)
LOOT_POST_PATHS = loot_http.POST_PATHS if loot_http else ("/api/loot/run", "/api/loot/hold", "/api/loot/release")


def loot_get(looter, lock, path):
    if loot_http is None:
        return 503, {"ok": False, "error": f"loot+ 没有加载：{LOOT_HTTP_ERROR}"}
    return loot_http.get(looter, lock, path)


def loot_post(looter, lock, path, req):
    if loot_http is None:
        return 503, {"ok": False, "error": f"loot+ 没有加载：{LOOT_HTTP_ERROR}"}
    return loot_http.post(looter, lock, path, req)

HERE = Path(__file__).resolve().parent
MAX_BODY = 4096
MAX_TO = 200
MAX_AVOID = 30
MAX_IGNORE = 10        # ignore_danger: mob names a start may pass
FORGET_YD, MAX_FORGET_YD = 10.0, 200   # water/forget: the places with a dive point this close to `at` (small-4 C)
MAX_SHORT_YD = 200
MAX_WAIT_S = 300.0
WAIT_POLL_S = 0.5
UNTIL = ("event", "end")


def wait_for(walker, since, timeout, until="event"):
    """Block until the walker is not moving, or an event after `since` ends the wait (engine.wakes: until "event"
    any waking event, "end" only the end / stop), or `timeout` seconds. -> (woke phase / event / cursor_old /
    timeout, the event or None). Polls every WAIT_POLL_S without the walker's lock (a tick waiting for the game
    never delays it). cursor_old (events after since rolled off) only for until "event": "end" reads the phase, and
    when a move started after since only an end / stop after that start counts."""
    since = getattr(walker, "seq", 0) if since is None else since
    t_end = time.monotonic() + max(0.0, timeout)
    while True:
        evs = list(getattr(walker, "events", []) or [])
        if until != "end" and evs and since < (evs[0].get("seq") or 0) - 1:
            return "cursor_old", None
        cut = since
        if until == "end":   # a move started after since: only its own end counts (an older since, review 8)
            cut = max([since] + [e.get("seq") or 0 for e in evs if e.get("event") == "start"
                                 and (e.get("seq") or 0) > since])
        hit = next((e for e in evs if (e.get("seq") or 0) > cut and wakes(e, until)), None)
        if hit:
            return "event", hit
        if walker.phase != "moving":
            return "phase", None
        if time.monotonic() >= t_end:
            return "timeout", None
        time.sleep(WAIT_POLL_S)


def flag(v):
    """A query / body brief flag: true / 1 / "1" / "true" / "yes"."""
    return v is True or (isinstance(v, int) and not isinstance(v, bool) and v == 1) or \
        (isinstance(v, str) and v.strip().lower() in ("1", "true", "yes"))


HANDLE = re.compile(r"term_[0-9A-Za-z-]{4,64}")
MSG_ID = re.compile(r"msg_[0-9A-Za-z]{4,40}")
MAX_PREFIX = 40
NOTIFY_KEYS = ("to", "reply_to", "subject_prefix", "cc")


def notify_of(req):
    """start's notify {to: <terminal handle>, reply_to?: <msg id>, subject_prefix?: <= 40 printable chars,
    cc?: true (orca_cc) | <terminal handle>} -> (the spec or None, an error text or None)."""
    n = req.get("notify")
    if n is None:
        return None, None
    if not isinstance(n, dict) or set(n) - set(NOTIFY_KEYS):
        return None, f"'notify' must be an object with {', '.join(NOTIFY_KEYS)}"
    to, rt, pre, cc = (n.get(k) for k in NOTIFY_KEYS)
    if not isinstance(to, str) or not HANDLE.fullmatch(to):
        return None, "'notify.to' must be an Orca terminal handle (term_...)"
    if rt is not None and (not isinstance(rt, str) or not MSG_ID.fullmatch(rt)):
        return None, "'notify.reply_to' must be an Orca message id (msg_...)"
    if pre is not None and (not isinstance(pre, str) or len(pre) > MAX_PREFIX or not pre.isprintable()):
        return None, f"'notify.subject_prefix' must be up to {MAX_PREFIX} printable characters"
    if cc is not None and not isinstance(cc, bool) and (not isinstance(cc, str) or not HANDLE.fullmatch(cc)):
        return None, "'notify.cc' must be true / false or an Orca terminal handle"
    return {"to": to, **({"reply_to": rt} if rt else {}), **({"subject_prefix": pre} if pre else {}),
            **({"cc": cc} if cc else {})}, None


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
    # Windows SO_REUSEADDR would let a second instance bind the same port: off there. Linux / Unix SO_REUSEADDR only
    # lets a new server bind over the old one's TIME_WAIT connections (a second listener still fails): without it a
    # restarted service could not listen for about 60 s after the old one exited ("Address already in use",
    # 2026-12-12: the console's restarts kept failing on this host)
    allow_reuse_address = os.name != "nt"


def make_server(walker, lock, port, host="127.0.0.1", info=None, looter=None, guard_check=None):
    """looter: loot+'s Looter (lootplus/runner.py) whose /api/loot* this server forwards (None: 503). guard_check:
    () -> guards.check()'s problems; a start is refused (400) while it names any, unless "allow_no_guards": true
    (None: no check, the tests' fake walkers; the service passes guards.check)."""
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
                if flag((parse_qs(urlparse(self.path).query).get("brief") or [""])[0]):
                    return self._send(200, {"ok": True, **brief_of(walker.state())})
                return self._send(200, {"ok": True, **walker.state(), "service": dict(info or {})})
            if path.rstrip("/") == "/api/longmove/wait":
                return self._wait()
            if path.rstrip("/") == "/api/longmove/danger":
                return self._send(200, walker.danger_state())
            if path.rstrip("/") == "/api/longmove/water":
                return self._send(200, walker.water_state())
            if path.rstrip("/") == "/api/longmove/preview":
                # the trip preview (wow commander msg_ca18b11a0fe1; longmove/preview.py): read-only, no game call
                from . import preview as preview_mod
                q = parse_qs(urlparse(self.path).query)
                try:
                    ans = preview_mod.preview((q.get("from") or [""])[0], (q.get("to") or [""])[0],
                                              q.get("avoid") or None, q.get("allow") or None,
                                              cfg=getattr(walker, "cfg", None))
                except Exception as e:  # noqa: BLE001
                    ans = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
                return self._send(200, ans)
            if path.rstrip("/") == "/api/longmove/zones" and hasattr(walker, "zones"):
                return self._send(200, walker.zones.state())
            if path.rstrip("/") in LOOT_GET_PATHS:
                return self._send(*loot_get(looter, lock, path.rstrip("/")))
            self._send(404, {"ok": False, "error": "GET /, /api/longmove, /api/longmove/wait, /api/longmove/danger, "
                                                  "/api/longmove/water, /api/longmove/preview or /api/loot"})

        def _answer(self, woke, event, brief, **extra):
            """The wait answer: woke, the waking event and the state (brief: brief_of, the event without lists)."""
            if brief:
                return {"ok": True, **extra, "woke": woke, "event": brief_event(event), **brief_of(walker.state())}
            return {"ok": True, **extra, "woke": woke, "event": event, **walker.state(), "service": dict(info or {})}

        def _wait(self):
            """GET /api/longmove/wait?since=<seq>&timeout=<s>&until=event|end&brief=1: wait_for (timeout 1-300 s,
            default 60; since default: now) -> the state plus woke and the waking event."""
            q = parse_qs(urlparse(self.path).query)
            try:
                timeout = min(MAX_WAIT_S, max(1.0, float((q.get("timeout") or ["60"])[0])))
                since = int((q.get("since") or [getattr(walker, "seq", 0)])[0])
            except ValueError:
                return self._send(400, {"ok": False, "error": "timeout must be seconds 1-300, since an event seq"})
            until = (q.get("until") or ["event"])[0].strip().lower()
            if until not in UNTIL:
                return self._send(400, {"ok": False, "error": "until must be event or end"})
            woke, event = wait_for(walker, since, timeout, until)
            return self._send(200, self._answer(woke, event, flag((q.get("brief") or [""])[0])))

        def _post(self):
            t_req = time.monotonic()      # start's wait_s counts from here (the plan's seconds included)
            path = self.path.split("?", 1)[0].rstrip("/")
            if not self._host_ok():
                return self._send(403, {"ok": False, "error": "unexpected Host"})
            if path not in ("/api/longmove/plan", "/api/longmove/start", "/api/longmove/stop", "/api/longmove/nodes",
                            "/api/longmove/water/forget", "/api/longmove/zones") and path not in LOOT_POST_PATHS:
                return self._send(404, {"ok": False, "error": "POST /api/longmove/plan | start | stop | nodes | "
                                                       "water/forget, /api/loot/run | hold | release"})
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
            if path in LOOT_POST_PATHS:
                return self._send(*loot_post(looter, lock, path, req))
            if path.endswith("/stop"):
                ex = req.get("exit", False)
                if not isinstance(ex, bool):
                    return self._send(400, {"ok": False, "error": "'exit' must be true or false"})
                how = req.get("how", "exit")
                if not isinstance(how, str) or how not in EXIT_HOWS or (how != "exit" and not ex):
                    return self._send(400, {"ok": False, "error": f"'how' must be one of {', '.join(EXIT_HOWS)}, "
                                                                  "with exit true"})
                # exit (the console's quit / stop all / kill all; Supervisor msg_bba252347100): loot+ stops first, as
                # at the service's exit (B); how (msg_b3ad6ef05219) what its stop line says: "exit" (the quit), or
                # "stop_all" / "kill_all" (the service goes on); a stop without exit is as always
                return self._send(200, walker.request_stop(exit=True, how=how) if ex else walker.request_stop())
            if path.endswith("/water/forget"):
                return self._forget(req)
            if path.endswith("/zones"):     # no-go zones kept in data/longmove/zones.json (zones.py)
                if not hasattr(walker, "zones"):
                    return self._send(404, {"ok": False, "error": "no zones here"})
                if ("add" in req) == ("remove" in req):
                    return self._send(400, {"ok": False, "error": "give 'add': {x, y, r, map, name?, why?} or "
                                                                  "'remove': id"})
                with lock:
                    ans = walker.zones.add(req["add"]) if "add" in req else walker.zones.remove(req["remove"])
                    if "add" in req and ans.get("ok") and isinstance(ans.get("zone"), dict):
                        # msg_9fb277f6b966 (1): does it lie on a checked road? said in the answer and the log
                        roads = zones_mod.roads_crossed(ans["zone"], getattr(walker, "verify_cache",
                                                                             zones_mod.VERIFY_CACHE))
                        if roads:
                            ans = dict(ans, roads=roads, warning=f"这个禁行区盖住了 {len(roads)} 条已验证的路（例如 "
                                       f"{roads[0]['from']} → {roads[0]['to']}，离圈心 {roads[0]['pass_yd']} 码）；"
                                       "如果它是唯一的路，出发时会找不到绕路，需要指挥官决定")
                        if hasattr(walker, "log"):
                            walker.log("zone_added", id=ans["zone"].get("id"), name=ans["zone"].get("name"),
                                       roads=roads or None)
                return self._send(200 if ans.get("ok") else 400, ans)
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
            near_yd = req.get("near_fight_yd")       # wow commander msg_c80c16075d5c (1): grind's moves to its centres
            if path.endswith("/start") and near_yd is not None and (
                    isinstance(near_yd, bool) or not isinstance(near_yd, (int, float)) or not 0 <= near_yd <= 400):
                return self._send(400, {"ok": False, "error": "'near_fight_yd' must be a number of yards 0-400"})
            walk_only = req.get("walk_only", False)
            if not isinstance(walk_only, bool):
                return self._send(400, {"ok": False, "error": "'walk_only' must be true or false"})
            brief = req.get("brief", False) if path.endswith("/start") else False
            if not (isinstance(brief, bool) or (type(brief) is int and brief in (0, 1))):
                return self._send(400, {"ok": False, "error": "'brief' must be true / false (or 1 / 0)"})
            brief = bool(brief)
            wait_s = req.get("wait_s")
            if path.endswith("/start") and wait_s is not None and (
                    isinstance(wait_s, bool) or not isinstance(wait_s, (int, float)) or not 0 <= wait_s <= MAX_WAIT_S):
                return self._send(400, {"ok": False, "error": f"'wait_s' must be seconds 0-{int(MAX_WAIT_S)}"})
            wait_s = float(wait_s) if path.endswith("/start") and wait_s else 0.0
            loot = req.get("loot") if path.endswith("/start") else None
            if loot is not None and not isinstance(loot, bool):
                return self._send(400, {"ok": False, "error": "'loot' must be true or false"})
            notify, err = notify_of(req) if path.endswith("/start") else (None, None)
            if err:
                return self._send(400, {"ok": False, "error": err})
            allow, err = avoid_of(req, "allow")
            if err:
                return self._send(400, {"ok": False, "error": err})
            ignore = req.get("ignore_danger")   # start, and plan (its note: Supervisor msg_2aa2bbba7b6f)
            if ignore is not None and not (isinstance(ignore, list) and len(ignore) <= MAX_IGNORE and all(
                    isinstance(x, str) and 0 < len(x.strip()) <= MAX_TO for x in ignore)):
                return self._send(400, {"ok": False, "error": f"'ignore_danger' must be a list of up to {MAX_IGNORE} "
                                                              f"mob names"})
            in_view = req.get("ignore_danger_in_view", False) if path.endswith("/start") else False
            if not isinstance(in_view, bool):
                return self._send(400, {"ok": False, "error": "'ignore_danger_in_view' must be true or false"})
            ignore_water = req.get("ignore_water", False)       # start, and plan (its note): small-4 C
            if not isinstance(ignore_water, bool):
                return self._send(400, {"ok": False, "error": "'ignore_water' must be true or false"})
            zs, err = zones_mod.norm_zones(req.get("avoid_zones"))   # this move's own (zones.py); no map: the main's
            if err:
                return self._send(400, {"ok": False, "error": err})
            wo = dict({"walk_only": True} if walk_only else {}, **({"allow": allow} if allow else {}),
                      **({"avoid_zones": zs} if zs else {}))
            if path.endswith("/plan"):
                frm = req.get("from")
                if frm is not None and (not isinstance(frm, str) or not frm.strip() or len(frm) > MAX_TO):
                    return self._send(400, {"ok": False, "error": f"'from' must be a non-empty string up to {MAX_TO} chars"})
                return self._send(200, walker.make_plan(to.strip(), frm.strip() if frm else None, avoid=avoid,
                                                        refuse_note=True, **wo,   # W-D fix: "出发会被拒" when so
                                                        **({"ignore_danger": [x.strip() for x in ignore]}
                                                           if ignore else {}),
                                                        **({"ignore_water": True} if ignore_water else {})))
            no_guards = req.get("allow_no_guards", False)   # wow commander 2026-12-12 B: guards.py
            if not isinstance(no_guards, bool):
                return self._send(400, {"ok": False, "error": "'allow_no_guards' must be true or false"})
            if guard_check is not None and not no_guards:
                refused = guards_mod.refusal(guard_check())
                if refused:
                    return self._send(400, refused)
            bad = walker.check_start()
            if bad:
                return self._send(200, bad)
            if notify:   # a terminal Orca does not know (closed, mistyped) is refused while the caller is awake
                for h in [notify["to"]] + ([notify["cc"]] if isinstance(notify.get("cc"), str) else []):
                    if getattr(walker, "notify_target_ok", lambda _h: None)(h) is False:
                        return self._send(400, {"ok": False, "error": f"notify: Orca 里没有终端 {h}（已关闭或 handle "
                                                                      f"写错），没有出发；请检查 handle"})
            plan = walker.make_plan(to.strip(), avoid=avoid, **wo,   # seconds (path_plan checks): outside the lock
                                    **({"ignore_danger": [x.strip() for x in ignore]} if ignore else {}))
            if not plan.get("ok"):
                return self._send(200, plan)
            with lock:
                ans = walker.start(to.strip(), plan=plan, avoid=avoid, **wo,
                                   **({"stop_short_yd": float(short)} if short else {}),
                                   **({"near_fight_yd": float(near_yd)} if near_yd is not None else {}),
                                   **({"notify": notify} if notify else {}),
                                   **({"loot": loot} if loot is not None else {}),
                                   **({"ignore_danger": [x.strip() for x in ignore]} if ignore else {}),
                                   **({"ignore_danger_in_view": True} if in_view else {}),
                                   **({"ignore_water": True} if ignore_water else {}))
            started = brief_start(ans) if brief else ans
            if not wait_s or not (ans or {}).get("ok"):
                return self._send(200, started)
            woke, event = wait_for(walker, ans.get("seq"), wait_s - (time.monotonic() - t_req), "end")
            return self._send(200, self._answer(woke, event, brief, started=started))

        def _forget(self, req):
            """POST /api/longmove/water/forget (small-4 C): {"id": n} or {"at": [x, y, z] | "x,y,z", "map"?, "yd"?}."""
            pid, at, mp, yd = req.get("id"), req.get("at"), req.get("map"), req.get("yd", FORGET_YD)
            if isinstance(at, str):
                try:
                    at = [float(v) for v in at.split(",")]
                except ValueError:
                    at = None
            ok_pt = isinstance(at, list) and len(at) == 3 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in at)
            if pid is not None and (isinstance(pid, bool) or not isinstance(pid, int)):
                return self._send(400, {"ok": False, "error": "'id' must be a place id (GET /api/longmove/water)"})
            if pid is None and not ok_pt:
                return self._send(400, {"ok": False, "error": "give 'id' or 'at': [x, y, z] (or \"x,y,z\")"})
            if mp is not None and (isinstance(mp, bool) or not isinstance(mp, int)):
                return self._send(400, {"ok": False, "error": "'map' must be a map id"})
            if isinstance(yd, bool) or not isinstance(yd, (int, float)) or not 0 <= yd <= MAX_FORGET_YD:
                return self._send(400, {"ok": False, "error": f"'yd' must be yards 0-{MAX_FORGET_YD}"})
            with lock:   # the tick writes the memory under it too (W5's stop; review-small4-20261210 low 6)
                ans = walker.water_forget(at=[float(v) for v in at] if ok_pt else None, map_=mp, yd=float(yd),
                                          place_id=pid)
            return self._send(200, ans)

        def log_message(self, fmt, *args):  # quiet
            pass

    srv = _Server((host, port), Handler)
    srv.daemon_threads = True
    return srv


def serve_in_thread(srv):
    t = threading.Thread(target=srv.serve_forever, name="longmove-http", daemon=True)
    t.start()
    return t
