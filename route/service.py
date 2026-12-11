"""Route requests: resolve the two points, plan, check every walk with path_plan, re-plan around walks that turn out
impossible, and answer one JSON-able dict. RouteService keeps the data, the per-character worlds, the game sessions
and the verdict cache in memory, so `serve` answers later requests without loading anything again."""
import json
import math
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import config as route_config
from .planner import plan as plan_graph
from .verify import EdgeCache, Prober, check_walk, parallel
from .world import Place, World, dist, load_data, load_links

WALK_SHIFT = 0.3     # a verified walk this much longer than planned (and > 50 yd) makes us plan again
TOGETHER_YD = 10.0   # two characters this close stand on one walkable area
RECENT_S = 120       # a walk path_plan could not decide is not asked again for this long (serve keeps it)
MAP_EDGE_YD = 17066.66   # the world grid ends here (64 tiles of 533.33 yd, centred on 0)


class RequestError(ValueError):
    """A bad request (unknown place, bad coordinates): answered as ok false, nothing else happens."""


class RouteService:
    def __init__(self, cfg=None, data=None, links=None, prober=None, cache=None):
        self.cfg = cfg or route_config.load()
        self.data = data if data is not None else load_data(route_config.path_of(self.cfg, "data"))
        self.links = links if links is not None else load_links(route_config.path_of(self.cfg, "links"))
        self.cache = cache if cache is not None else EdgeCache(route_config.path_of(self.cfg, "cache"))
        if prober is None:
            members, mcp_config = route_config.members(self.cfg)
            prober = Prober(members, mcp_config, timeout_s=self.cfg["plan_timeout_s"],
                            max_age_s=self.cfg["snapshot_max_age_s"],
                            sessions_per_member=self.cfg["sessions_per_member"])
        self.prober = prober
        self.worlds = {}
        self.recent = {}     # edge key -> (time, verdict) for undecided walks, see RECENT_S
        self.lock = threading.Lock()
        # every flight node, dock and link end (both ends of every link) of both factions: never dead in what any
        # request uses (verify.Components.protect)
        self.fixed = [p for f in ("alliance", "horde") for p in self.world(f).places.values()
                      if p.kind in ("flight", "dock", "link")]
        self.cache.protect(self.fixed)

    # --- the graph ----------------------------------------------------------------------------------------------
    def world(self, faction=None, known=None):
        cfg = dict(self.cfg, faction=faction or self.cfg["faction"])
        k = (cfg["faction"], None if known is None else tuple(sorted(int(i) for i in known)))
        if k not in self.worlds:
            self.worlds[k] = World(self.data, cfg, self.links, known=known)
        return self.worlds[k]

    def knowledge(self, fresh=False):
        """What one request may use: the cache, or (fresh) an empty one; flight nodes, docks and link ends stay safe
        in both."""
        if not fresh:
            return self.cache
        kb = EdgeCache(None)
        kb.protect(self.fixed)
        return kb

    def walk_cost(self, a, b, kb=None):
        """(seconds, yd, basis) of walking a -> b from what is known (kb: an EdgeCache), or None when impossible."""
        kb = self.cache if kb is None else kb
        sp = self.cfg["speeds"]
        est = dist(a.pos, b.pos) * sp["walk_detour"]
        if kb.blocked(a, b):
            return None
        hit = kb.get(a, b)
        if hit:
            if hit["state"] == "verified" and hit.get("yd"):
                return hit["yd"] / sp["run_yd_s"], hit["yd"], "verified"
            if hit["state"] == "connected" and hit.get("bound_yd"):
                yd = max(dist(a.pos, b.pos), min(est, hit["bound_yd"]))
                return yd / sp["run_yd_s"], yd, "connected"
            if hit["state"] == "portal":
                return est / sp["run_yd_s"], est, "portal"
        if kb.joined(a, b):
            return est / sp["run_yd_s"], est, "connected"
        return est / sp["run_yd_s"], est, "estimate"

    # --- points -------------------------------------------------------------------------------------------------
    def resolve(self, spec, key, world, positions, tol):
        """'char:<name>' / '@<name>', 'node:<name>', '<map>:x,y,z' -> a Place."""
        s = str(spec or "").strip()
        if not s:
            raise RequestError(f"{key}: missing")
        if s.startswith("@") or s.lower().startswith("char:"):
            name = s[1:] if s.startswith("@") else s[5:]
            name = self._member(name)
            p = positions.get(name) or {}
            if p.get("pos") is None:
                raise RequestError(f"{key}: no position for {name} ({p.get('why', 'unknown')})")
            return Place(key, "start" if key == "S" else "end", name, p["map"], *p["pos"], tol=tol,
                         member=name if key == "S" else "")
        if s.lower().startswith("node:"):
            q = s[5:].strip()
            hits = world.find(q)
            if not hits:  # a flight point this character cannot fly to is still a place to walk to
                hits = [Place(f"f:{n['id']}", "flight", n["name"], n["map_id"], n["x"], n["y"], n["z"],
                              tol=self.cfg["tolerance_yd"]["flight"], ref=n["id"])
                        for n in self.data["flight_nodes"] if q.lower() in n["name"].lower() and n["faction"] != "none"]
            if not hits:
                raise RequestError(f"{key}: no flight point / dock / link named like {q!r}")
            h = hits[0]
            return Place(key, "start" if key == "S" else "end", h.name, h.map_id, h.x, h.y, h.z, tol=h.tol)
        if ":" not in s:
            raise RequestError(f"{key}: use <map>:x,y,z, node:<name> or char:<name>, not {s!r}")
        m, xyz = s.split(":", 1)
        try:
            map_id = world.map_id(m)
            x, y, z = (float(v) for v in xyz.replace(" ", "").split(","))
        except ValueError as e:
            raise RequestError(f"{key}: bad point {s!r}: {e}") from None
        if not all(math.isfinite(v) for v in (x, y, z)) or max(abs(x), abs(y)) > MAP_EDGE_YD:
            raise RequestError(f"{key}: {x:.0f},{y:.0f} 超出地图范围（x、y 都在 ±{MAP_EDGE_YD:.0f} 以内）")
        rects = [r for r in self.data.get("zone_bounds", []) if r["map_id"] == map_id and r.get("area_id")]
        if rects and not any(r["x_bottom"] <= x <= r["x_top"] and r["y_right"] <= y <= r["y_left"] for r in rects):
            raise RequestError(f"{key}: {x:.0f},{y:.0f} 不在 {world.maps[map_id]['name']} 的任何区域地图里")
        return Place(key, "start" if key == "S" else "end", f"{x:.1f},{y:.1f},{z:.1f}", map_id, x, y, z, tol=tol)

    def _member(self, name):
        for n in self.prober.members:
            if n.lower() == name.strip().lower():
                return n
        raise RequestError(f"unknown character {name!r} (known: {', '.join(self.prober.members)})")

    # --- one request --------------------------------------------------------------------------------------------
    def route(self, req):
        with self.lock:
            t0 = time.time()
            calls0 = self.prober.calls
            try:
                out = self._route(req)
            except RequestError as e:
                out = {"ok": False, "error": str(e)}
            out["elapsed_ms"] = round((time.time() - t0) * 1000)
            out["path_plan_calls"] = self.prober.calls - calls0
            return out

    def _route(self, req):
        cfg = self.cfg
        verify = req.get("verify", True)
        fresh = bool(req.get("fresh"))
        char = req.get("char")
        warnings = []
        need_pos = verify or any(str(req.get(k, "")).startswith(("@", "char:")) for k in ("from", "to"))
        positions = self.prober.positions() if need_pos else {}
        if char:
            char = self._member(char)
        elif str(req.get("from", "")).startswith(("@", "char:")):
            char = self._member(str(req["from"]).split(":", 1)[-1].lstrip("@"))
        known = req.get("known")
        if known is None and char and cfg["known_nodes"].get(char) is not None:
            known = cfg["known_nodes"][char]
        if known is None:
            warnings.append("没有配置该角色已发现的飞行点，按本阵营全部飞行点规划；没发现过的飞行点飞不了")
        world = self.world(req.get("faction"), known)
        tol = cfg["tolerance_yd"]["point"]
        start = self.resolve(req.get("from"), "S", world, positions, tol)
        end = self.resolve(req.get("to"), "E", world, positions, tol)
        for p in (start, end):
            t = world.maps.get(p.map_id, {}).get("type")
            if t not in (None, "world"):
                warnings.append(f"{p.name} 在副本地图 {world.maps[p.map_id]['name']} 里：本工具不规划副本内外的进出，"
                                f"先用 enter_dungeon 出来再规划")
        home = None
        if req.get("hearth"):
            if not char:
                raise RequestError("hearth: needs a character (--char or from char:<name>)")
            try:
                h = self.prober.home(char)
            except Exception as e:  # noqa: BLE001
                h = None
                warnings.append(f"读不到 {char} 的炉石绑定点：{str(e)[:120]}")
            if h:
                home = Place("H", "home", f"{char} 的炉石点", int(h["map"]), float(h["x"]), float(h["y"]),
                             float(h["z"]), tol=cfg["tolerance_yd"]["point"])
                warnings.append("炉石冷却没有检查：用之前确认炉石可用")

        max_walk = req.get("max_walk_yd", cfg["max_walk_yd"])
        hearth_s = cfg["speeds"]["hearth_s"]
        kb = self.knowledge(fresh)   # what this request may use; --fresh starts from nothing
        usable = [(n, p) for n, p in positions.items() if p.get("usable")]
        for i, (n1, p1) in enumerate(usable):          # characters standing together share one walkable area
            for n2, p2 in usable[i + 1:]:
                if p1["map"] == p2["map"] and dist(p1["pos"], p2["pos"]) <= TOGETHER_YD:
                    kb.comp.join(EdgeCache.point(Place("P", "probe", n1, p1["map"], *p1["pos"], tol=0)),
                                 EdgeCache.point(Place("P", "probe", n2, p2["map"], *p2["pos"], tol=0)))
        verdicts = {}
        memo = {}
        rounds = 0
        long_walk = exhausted = False

        def learn(a, b, v):
            v.setdefault("walk", f"{a.name} → {b.name}")
            for x, y, fv in v.pop("facts", ()):   # what the probe's own plans showed
                kb.put(x, y, fv)
                if kb is not self.cache:
                    self.cache.put(x, y, fv)
            kb.put(a, b, v)
            if kb is not self.cache:
                self.cache.put(a, b, v)

        def best():
            nonlocal long_walk
            cost = lambda a, b: self._cost(a, b, verdicts, kb)  # noqa: E731
            got = plan_graph(world, start, end, cost, max_walk_yd=max_walk, home=home, hearth_s=hearth_s)
            if got is None and max_walk is not None:
                got = plan_graph(world, start, end, cost, max_walk_yd=None, home=home, hearth_s=hearth_s)
                long_walk = got is not None
            return got

        while True:
            rounds += 1
            segs = best()
            if segs is None or not verify:
                break
            # 1. what is already known answers without a call; 2. every other walk of this plan is checked at the
            # same time (path_plan in parallel); 3. the answers are read in route order.
            todo = []
            for s in segs:
                k = (s.a.key, s.b.key, s.a.pos, s.b.pos)
                if s.kind != "walk" or k in verdicts or any(k == t[0] for t in todo):
                    continue
                hit = kb.get(s.a, s.b)
                recent = self.recent.get(EdgeCache.key(s.a, s.b))
                if hit and hit.get("state") in ("verified", "connected", "portal"):
                    v = dict(hit, detail="cached")
                elif kb.joined(s.a, s.b):   # both ends already shown to share one walkable area: no new calls
                    v = {"state": "connected", "detail": "两端已知在同一片可行走区域"}
                elif not fresh and recent and time.time() - recent[0] < RECENT_S:
                    v = dict(recent[1], detail=f"{recent[1].get('detail', '')}（{RECENT_S} 秒内查过）")
                else:
                    todo.append((k, s))
                    continue
                learn(s.a, s.b, v)
                verdicts[k] = v
            got = parallel([lambda s=s: check_walk(self.prober, positions, s.a, s.b, memo, cfg["dock_max_dz"])
                            for _, s in todo], workers=cfg["parallel"])
            for (k, s), v in zip(todo, got):
                if isinstance(v, Exception):
                    v = {"state": "unknown", "detail": f"check failed: {str(v)[:160]}"}
                if v.get("state") in ("unknown", "likely") and not v.get("error"):   # remember briefly (not cached)
                    self.recent[EdgeCache.key(s.a, s.b)] = (time.time(), {kk: vv for kk, vv in v.items()
                                                                          if kk != "facts"})
                learn(s.a, s.b, v)
                verdicts[k] = v
            again = False
            for s in segs:
                v = verdicts.get((s.a.key, s.b.key, s.a.pos, s.b.pos)) if s.kind == "walk" else None
                if not v:
                    continue
                off = v.get("off_mesh")
                if off in (start.key, end.key):
                    p = start if off == start.key else end
                    return {"ok": False, "error": f"{'起点' if off == start.key else '终点'} {p.name} 不在可行走的地面上"
                            f"（{v.get('probe')} 的 path_plan 回答 no_path，比如点在空中或山体里），换一个坐标",
                            "from": place_json(start), "to": place_json(end), "rounds": rounds,
                            "warnings": warnings, "unreachable": [v]}
                if v["state"] == "unreachable":
                    again = True
                elif v["state"] in ("verified", "likely") and v.get("yd"):
                    real = self.walked_yd(v, s.a, s.b)
                    if real > s.yd * (1 + WALK_SHIFT) and real - s.yd > 50:
                        again = True
            if not again:
                break
            if rounds >= cfg["max_rounds"]:
                segs = best()        # never keep a walk just found impossible; new walks in it stay unchecked
                exhausted = True
                break
        if segs is None:
            if not fresh and verify:
                warnings.append("缓存里已有的不可达结论也参与了排除；怀疑有误时加 --fresh 重新验证")
            return {"ok": False, "error": "没有找到路线", "from": place_json(start), "to": place_json(end),
                    "rounds": rounds, "warnings": warnings,
                    "unreachable": [v for v in verdicts.values() if v.get("state") == "unreachable"]}
        for s in segs:
            if s.kind == "walk":
                v = verdicts.get((s.a.key, s.b.key, s.a.pos, s.b.pos))
                if v is None:
                    hit = kb.get(s.a, s.b)
                    if hit:
                        v = dict(hit, detail="cached")
                    elif kb.joined(s.a, s.b):
                        v = {"state": "connected", "detail": "两端已知在同一片可行走区域"}
                    else:
                        v = {"state": "unchecked" if not verify else "unknown"}
                s.check = v
                if v.get("state") in ("verified", "likely") and v.get("yd"):  # the real length replaces the estimate
                    s.yd = self.walked_yd(v, s.a, s.b)
                    s.seconds = s.yd / cfg["speeds"]["run_yd_s"]
                    s.basis = v["state"]
        if long_walk:
            warnings.append(f"只有直线超过 {max_walk} 码的步行才连得上，这类长距离步行多半要绕路，可达性看验证结果")
        if exhausted:
            warnings.append(f"验证了 {rounds} 轮还在发现走不通的步行，最后一轮的新步行没有验证；可以再规划一次"
                            f"（已验证的结果记在缓存里）")
        open_ = [s for s in segs if s.kind == "walk" and s.check.get("state") not in ("verified", "connected", "portal")]
        errors = [v for v in verdicts.values() if v.get("error")]
        if errors:
            warnings.append(f"{len(errors)} 段步行验证时 path_plan 调用失败（{errors[0]['error'][:120]}），这些段没有验证；"
                            f"游戏服务恢复后再规划一次")
        if verify and open_:
            warnings.append(f"{len(open_)} 段步行没能确认可达（附近没有角色或超出单次 path_plan 范围），走到时再 path_plan")
        end_note = self._end_note(segs, end, positions, kb, verdicts) if verify else None
        if end_note:
            warnings.append(end_note)
        return {"ok": True, "from": place_json(start), "to": place_json(end), "faction": world.faction,
                "total_s": round(sum(s.seconds for s in segs)), "copper": sum(s.copper for s in segs),
                "segments": [seg_json(i + 1, s, cfg) for i, s in enumerate(segs)], "rounds": rounds,
                "verified": verify, "verify_errors": len(errors), "end_unconfirmed": bool(end_note),
                "warnings": warnings}

    def _end_note(self, segs, end, positions, kb, verdicts):
        """A warning when the last walk into the end is unconfirmed although characters on that map were shown
        unable to walk there: the end is on an island (fine, if the route got there by ship / flight), or its
        coordinates are not on the ground."""
        last = segs[-1] if segs else None
        if last is None or last.kind != "walk" or last.b.key != end.key or \
                (last.check or {}).get("state") in ("verified", "connected", "portal"):
            return None
        cut_off = [n for n, p in positions.items() if p.get("usable") and p.get("map") == end.map_id and
                   kb.blocked(Place("P", "probe", n, p["map"], *p["pos"], tol=0), end)]
        if not cut_off:
            return None
        ends = [v["actual_end"] for (a, b, *_), v in verdicts.items()
                if b == end.key and v.get("state") == "unreachable" and v.get("actual_end")]
        near = ""
        if ends:
            e = min(ends, key=lambda q: dist(q, end.pos))
            near = f"；path_plan 最近停在 ({e[0]:.1f}, {e[1]:.1f}, {e[2]:.1f})，离终点 {dist(e, end.pos):.0f} 码"
        return (f"终点从 {'、'.join(cut_off)} 所在的区域走不到{near}。最后一段步行没有验证：终点在岛上时这条路线可能是对的，"
                f"否则要么得跨海，要么终点坐标（尤其 z）不对，请核对")

    def walked_yd(self, v, a, b):
        """Length of a walk from its verdict: verified = the real route; likely = the real part so far plus an
        estimate from where that plan stopped (a truncated plan's length alone is only a lower bound)."""
        yd = float(v["yd"])
        if v["state"] == "likely":
            end = v.get("actual_end")
            rest = dist(end, b.pos) if end else max(0.0, dist(a.pos, b.pos) - yd)
            yd += rest * self.cfg["speeds"]["walk_detour"]
        return max(yd, dist(a.pos, b.pos))

    def _cost(self, a, b, verdicts, kb):
        v = verdicts.get((a.key, b.key, a.pos, b.pos))
        sp = self.cfg["speeds"]
        if v:
            if v["state"] == "unreachable":
                return None
            if v["state"] in ("verified", "likely") and v.get("yd"):
                yd = self.walked_yd(v, a, b)
                return yd / sp["run_yd_s"], yd, v["state"]
        return self.walk_cost(a, b, kb)


# --- answer shapes --------------------------------------------------------------------------------------------------
def place_json(p):
    return {"key": p.key, "kind": p.kind, "name": p.name, "map": p.map_id,
            "pos": [round(p.x, 2), round(p.y, 2), round(p.z, 2)], **({"member": p.member} if p.member else {})}


def seg_json(n, s, cfg):
    out = {"n": n, "kind": s.kind, "from": place_json(s.a), "to": place_json(s.b), "seconds": round(s.seconds),
           "yd": round(s.yd), "copper": s.copper}
    if s.kind == "walk":
        out["basis"] = s.basis
        chk = {k: v for k, v in (s.check or {}).items() if k != "plan"}
        if (s.check or {}).get("plan"):
            pl = s.check["plan"]
            chk["checkpoints_n"] = pl.get("checkpoints_n")
            chk["checkpoints"] = pl.get("checkpoints")
        out["check"] = chk
        tgt = (s.check or {}).get("actual_end") if (s.check or {}).get("state") == "verified" else None
        tgt = tgt or s.b.pos
        out["how"] = (f"move_to {tgt[0]:.1f},{tgt[1]:.1f},{tgt[2]:.1f}（一次最多走约 150 码，重复调用直到 'move: arrived'；"
                      f"路上用 path_plan 的 checkpoints 分段）")
        if (s.check or {}).get("state") == "portal":
            out["how"] += "；路上要穿过传送门：先 move_to 传送门坐标，落地后再 path_plan"
    elif s.kind == "fly":
        out["info"] = s.info
        out["how"] = (f"在 {s.a.name} 用 look 找到飞行管理员（role flightmaster），flight_map，"
                      f"fly destination={s.info['node']}，然后轮询 status.flying 直到落地")
    elif s.kind == "boat":
        out["info"] = s.info
        out["how"] = (f"在码头用 look.transports 等 {s.info['transport']} 停靠（state docked），board_transport，"
                      f"到站（停靠在 {s.b.name}）后 leave_transport；平均等船约 {s.info['wait_s']} 秒")
    elif s.kind == "link":
        out["info"] = s.info
        out["how"] = s.info.get("how") or f"{s.info.get('type')}: {s.info.get('link')}"
    elif s.kind == "hearth":
        out["how"] = "use_item Hearthstone（读条约 10 秒，之后读图）"
    return out


# --- serve ----------------------------------------------------------------------------------------------------------
def make_server(service, port, host="127.0.0.1"):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path.rstrip("/") == "/health":
                return self._send(200, {"ok": True, "places": len(service.world().places),
                                        "cached_edges": len(service.cache.items)})
            self._send(404, {"ok": False, "error": "GET /health or POST /plan"})

        def do_POST(self):  # noqa: N802
            if self.path.rstrip("/") != "/plan":
                return self._send(404, {"ok": False, "error": "POST /plan"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(min(n, 65536)).decode("utf-8") or "{}")
                if not isinstance(req, dict):
                    raise ValueError("a JSON object is expected")
            except ValueError as e:
                return self._send(400, {"ok": False, "error": f"bad request: {e}"})
            self._send(200, service.route(req))

        def log_message(self, fmt, *args):  # keep the console quiet
            pass

    return HTTPServer((host, port), Handler)
