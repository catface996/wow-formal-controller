"""Route requests: resolve the two points, plan, check every walk with path_plan, re-plan around walks that turn out
impossible, and answer one JSON-able dict. RouteService keeps the data, the per-character worlds, the game sessions
and the verdict cache in memory, so `serve` answers later requests without loading anything again."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import config as route_config
from .planner import plan as plan_graph
from .verify import EdgeCache, Prober, check_walk
from .world import Place, World, dist, load_data, load_links

WALK_SHIFT = 0.3     # a verified walk this much longer than planned (and > 50 yd) makes us plan again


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
                            max_age_s=self.cfg["snapshot_max_age_s"])
        self.prober = prober
        self.worlds = {}
        self.lock = threading.Lock()

    # --- the graph ----------------------------------------------------------------------------------------------
    def world(self, faction=None, known=None):
        cfg = dict(self.cfg, faction=faction or self.cfg["faction"])
        k = (cfg["faction"], None if known is None else tuple(sorted(int(i) for i in known)))
        if k not in self.worlds:
            self.worlds[k] = World(self.data, cfg, self.links, known=known)
        return self.worlds[k]

    def walk_cost(self, a, b, fresh=False):
        sp = self.cfg["speeds"]
        est = dist(a.pos, b.pos) * sp["walk_detour"]
        hit = None if fresh else self.cache.get(a, b)
        if hit:
            if hit["state"] == "unreachable":
                return None
            if hit["state"] == "verified" and hit.get("yd"):
                return hit["yd"] / sp["run_yd_s"], hit["yd"], "verified"
            if hit["state"] == "connected" and hit.get("bound_yd"):
                yd = max(dist(a.pos, b.pos), min(est, hit["bound_yd"]))
                return yd / sp["run_yd_s"], yd, "connected"
            if hit["state"] == "portal":
                return est / sp["run_yd_s"], est, "portal"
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
        verdicts = {}
        memo = {}
        rounds = 0
        long_walk = exhausted = False

        def best():
            nonlocal long_walk
            cost = lambda a, b: self._cost(a, b, verdicts, fresh)  # noqa: E731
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
            again = False
            for s in segs:
                if s.kind != "walk":
                    continue
                k = (s.a.key, s.b.key, s.a.pos, s.b.pos)
                if k not in verdicts:
                    v = check_walk(self.prober, positions, s.a, s.b, memo, cfg["dock_max_dz"])
                    verdicts[k] = v
                    self.cache.put(s.a, s.b, v)
                    if v["state"] == "unreachable":
                        again = True
                        break
                    if v["state"] == "verified" and v["yd"] > s.yd * (1 + WALK_SHIFT) and v["yd"] - s.yd > 50:
                        again = True
                        break
            if not again:
                break
            if rounds >= cfg["max_rounds"]:
                segs = best()        # never keep a walk just found impossible; new walks in it stay unchecked
                exhausted = True
                break
        if segs is None:
            return {"ok": False, "error": "没有找到路线", "from": place_json(start), "to": place_json(end),
                    "rounds": rounds, "warnings": warnings,
                    "unreachable": [v for v in verdicts.values() if v.get("state") == "unreachable"]}
        for s in segs:
            if s.kind == "walk":
                v = verdicts.get((s.a.key, s.b.key, s.a.pos, s.b.pos))
                if v is None:
                    hit = None if fresh else self.cache.get(s.a, s.b)
                    v = dict(hit, detail="cached") if hit else {"state": "unchecked" if not verify else "unknown"}
                s.check = v
                if v.get("state") in ("verified", "likely") and v.get("yd"):  # the real length replaces the estimate
                    s.yd = max(float(v["yd"]), dist(s.a.pos, s.b.pos))
                    s.seconds = s.yd / cfg["speeds"]["run_yd_s"]
                    s.basis = v["state"]
        if long_walk:
            warnings.append(f"只有直线超过 {max_walk} 码的步行才连得上，这类长距离步行多半要绕路，可达性看验证结果")
        if exhausted:
            warnings.append(f"验证了 {rounds} 轮还在发现走不通的步行，最后一轮的新步行没有验证；可以再规划一次"
                            f"（已验证的结果记在缓存里）")
        open_ = [s for s in segs if s.kind == "walk" and s.check.get("state") not in ("verified", "connected", "portal")]
        if verify and open_:
            warnings.append(f"{len(open_)} 段步行没能确认可达（附近没有角色或超出单次 path_plan 范围），走到时再 path_plan")
        return {"ok": True, "from": place_json(start), "to": place_json(end), "faction": world.faction,
                "total_s": round(sum(s.seconds for s in segs)), "copper": sum(s.copper for s in segs),
                "segments": [seg_json(i + 1, s, cfg) for i, s in enumerate(segs)], "rounds": rounds,
                "verified": verify, "warnings": warnings}

    def _cost(self, a, b, verdicts, fresh):
        v = verdicts.get((a.key, b.key, a.pos, b.pos))
        sp = self.cfg["speeds"]
        if v:
            if v["state"] == "unreachable":
                return None
            if v["state"] in ("verified", "likely") and v.get("yd"):
                yd = max(v["yd"], dist(a.pos, b.pos))
                return yd / sp["run_yd_s"], yd, v["state"]
        return self.walk_cost(a, b, fresh)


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
        tgt = (s.check or {}).get("actual_end") or s.b.pos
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
