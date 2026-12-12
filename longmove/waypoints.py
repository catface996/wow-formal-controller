"""Known-good routes as waypoints, made from the long move's own walks, and a walker that goes through them.

Why (wow commander 2026-12-12 msg_1da4b1da4d4e): coming back from Balos Jacken the route through the marsh at
(-3790..-3980, -2860..-3120) ran into 38-39 level packs three times; earlier walks that same day got through (18:27:38
from the waterway north of Theramore to Shady Rest, 18:09:05 from Swamplight Manor to the Theramore bridge). The long
move takes one destination and lets the server's navmesh choose the way; going waypoint by waypoint keeps it on a
way that worked.

  python3 -m longmove.waypoints runs [--map 1] [--since 18:00]          # the walks in logs/longmove.jsonl
  python3 -m longmove.waypoints make NAME --run 18:27:38 [--run 18:09:05 ...] [--reverse ...] [--to x,y,z]
  python3 -m longmove.waypoints show NAME                                # its points, each checked against the zones
  python3 -m longmove.waypoints walk NAME [--reverse] [--from-nearest]   # the long move through them, one by one

make: each run's walked points ("step" events' "at"), reversed where --reverse names it, joined in the order given
(the next run from its point nearest to the end so far), thinned (Ramer-Douglas-Peucker, TOL_YD, then MIN_GAP_YD apart);
written to longmove/routes/NAME.json. show / walk check every point against the kept no-go zones (data/longmove/
zones.json, the API's) and say which lie in one. walk posts /api/longmove/start for each point in turn (waiting for
"arrived"; any other end stops the walk and says why); --from-nearest starts at the point nearest to the main. It sends
moves: run it only when the operator asks for it."""
import argparse
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs" / "longmove.jsonl"
ROUTES = Path(__file__).resolve().parent / "routes"
API = "http://127.0.0.1:8772"
TOL_YD = 12.0
MIN_GAP_YD = 40.0
WALK_TIMEOUT_S = 600.0


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def runs(lines):
    """Log records -> [{"t" (HH:MM:SS of the start), "to", "map", "points": [[x, y, z]], "end"}]."""
    out, cur = [], None
    for r in lines:
        e = r.get("event")
        if e == "start":
            to = str(r.get("to") or "")
            m = int(to.split(":")[0]) if to[:1].isdigit() and ":" in to else None
            cur = {"t": str(r.get("t", ""))[11:19], "to": to, "map": m, "points": [], "end": None}
            out.append(cur)
        elif e == "step" and cur is not None and isinstance(r.get("at"), list) and len(r["at"]) >= 2:
            cur["points"].append([round(float(v), 1) for v in r["at"][:3]])
        elif e in ("end", "stop") and cur is not None:
            cur["end"] = r.get("why")
            cur = None
    return out


def read_log(path=LOG):
    try:
        with Path(path).open(encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def _seg_dist(p, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    if L == 0:
        return d2(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def thin(points, tol=TOL_YD, gap=MIN_GAP_YD):
    """Ramer-Douglas-Peucker with tol (2-D), then points closer than gap to the last kept one dropped (the ends
    always kept)."""
    pts = [list(p) for p in points]
    if len(pts) <= 2:
        return pts

    def rdp(lo, hi, keep):
        best, idx = 0.0, None
        for i in range(lo + 1, hi):
            d = _seg_dist(pts[i], pts[lo], pts[hi])
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep.add(idx)
            rdp(lo, idx, keep)
            rdp(idx, hi, keep)
    keep = {0, len(pts) - 1}
    rdp(0, len(pts) - 1, keep)
    out = [pts[i] for i in sorted(keep)]
    spaced = [out[0]]
    for p in out[1:-1]:
        if d2(p, spaced[-1]) >= gap:
            spaced.append(p)
    if d2(out[-1], spaced[-1]) > 1.0:
        spaced.append(out[-1])
    return spaced


def join(parts):
    """Point lists in order -> one: each next part from its point nearest to the end so far."""
    out = []
    for pts in parts:
        if not pts:
            continue
        if out:
            i = min(range(len(pts)), key=lambda k: d2(pts[k], out[-1]))
            pts = pts[i:]
        out += [list(p) for p in pts]
    return out


def in_zones(p, zones, map_):
    return [z.get("name") or f"{z.get('x')},{z.get('y')}" for z in zones or []
            if z.get("map") == map_ and d2(p, (z["x"], z["y"])) <= float(z["r"])]


def make(name, specs, all_runs, to=None, routes=ROUTES):
    """specs: [(start time HH:MM:SS, reverse)] -> the route dict, written to routes/NAME.json."""
    by_t = {r["t"]: r for r in all_runs}
    parts, maps, used = [], set(), []
    for t, rev in specs:
        r = by_t.get(t)
        if r is None or not r["points"]:
            raise ValueError(f"no walk started at {t} with points (see: runs)")
        pts = list(reversed(r["points"])) if rev else list(r["points"])
        parts.append(pts)
        maps.add(r["map"])
        used.append({"t": t, "to": r["to"], "reverse": rev, "end": r["end"], "points": len(pts)})
    if len(maps) != 1:
        raise ValueError(f"the walks are on different maps: {sorted(maps, key=str)}")
    pts = thin(join(parts))
    if to is not None:
        pts.append([round(float(v), 1) for v in to])
    route = {"name": name, "map": maps.pop(), "points": pts, "from_walks": used, "made": time.strftime("%F %T")}
    routes.mkdir(parents=True, exist_ok=True)
    (routes / f"{name}.json").write_text(json.dumps(route, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return route


def load(name, routes=ROUTES):
    return json.loads((routes / f"{name}.json").read_text(encoding="utf-8"))


def _http(method, path, body=None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def zones_now():
    try:
        return _http("GET", "/api/longmove/zones").get("zones") or []
    except Exception:  # noqa: BLE001
        return []


def walk(route, http=_http, sleep=time.sleep, clock=time.monotonic, main_pos=None, log=print):
    """Through the route's points with the long move, one start each; -> (ok, why)."""
    pts, m = route["points"], route["map"]
    if main_pos is not None:
        i = min(range(len(pts)), key=lambda k: d2(pts[k], main_pos))
        pts = pts[i:]
    for k, p in enumerate(pts, 1):
        to = f"{m}:{p[0]:g},{p[1]:g},{p[2] if len(p) > 2 else 0:g}"
        ans = http("POST", "/api/longmove/start", {"to": to, "brief": True})
        if not ans.get("ok"):
            return False, f"point {k}/{len(pts)} {to}: not started: {ans.get('error')}"
        log(f"point {k}/{len(pts)} {to}: walking")
        t0 = clock()
        while True:
            sleep(2.0)
            st = http("GET", "/api/longmove?brief=1")
            ph = st.get("phase")
            if ph == "arrived":
                break
            if ph not in ("moving", "starting", "planning"):
                return False, f"point {k}/{len(pts)} {to}: {ph}: {st.get('why')}"
            if clock() - t0 > WALK_TIMEOUT_S:
                http("POST", "/api/longmove/stop", {})
                return False, f"point {k}/{len(pts)} {to}: over {WALK_TIMEOUT_S:g} s, stopped"
    return True, f"arrived at the last of {len(pts)} points"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m longmove.waypoints", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_runs = sub.add_parser("runs")
    a_runs.add_argument("--map", type=int)
    a_runs.add_argument("--since", help="HH:MM[:SS] (today's log)")
    a_make = sub.add_parser("make")
    a_make.add_argument("name")
    a_make.add_argument("--run", action="append", required=True, help="a walk's start time HH:MM:SS")
    a_make.add_argument("--reverse", action="append", default=[], help="a --run to take backwards")
    a_make.add_argument("--to", help="x,y,z: one more point at the end")
    a_show = sub.add_parser("show")
    a_show.add_argument("name")
    a_walk = sub.add_parser("walk")
    a_walk.add_argument("name")
    a_walk.add_argument("--reverse", dest="backwards", action="store_true", help="walk the route the other way")
    a_walk.add_argument("--from-nearest", action="store_true", help="start at the point nearest to the main")
    a = ap.parse_args(argv)
    if a.cmd == "runs":
        for r in runs(read_log()):
            if (a.map is None or r["map"] == a.map) and (not a.since or r["t"] >= a.since) and r["points"]:
                p0, p1 = r["points"][0], r["points"][-1]
                print(f"{r['t']} -> {r['to']}: {len(r['points'])} points ({p0[0]:.0f},{p0[1]:.0f}) -> "
                      f"({p1[0]:.0f},{p1[1]:.0f}); {r['end']}")
        return 0
    if a.cmd == "make":
        try:
            to = [float(v) for v in a.to.split(",")] if a.to else None
            route = make(a.name, [(t, t in a.reverse) for t in a.run], list(runs(read_log())), to)
        except ValueError as e:
            print(f"waypoints: {e}", file=sys.stderr)
            return 2
        print(f"{a.name}: {len(route['points'])} points on map {route['map']} -> {ROUTES / (a.name + '.json')}")
        a.cmd = "show"
    if a.cmd in ("show", "walk"):
        try:
            route = load(a.name)
        except (OSError, ValueError) as e:
            print(f"waypoints: no route {a.name}: {e}", file=sys.stderr)
            return 2
        if route.get("unsafe"):
            print("waypoints: 这条路线标记为不安全，不要用：" + "；".join(route.get("warnings") or []), file=sys.stderr)
            if a.cmd == "walk":
                return 2
        if a.cmd == "walk" and getattr(a, "backwards", False):
            route = dict(route, points=list(reversed(route["points"])))
        zs = zones_now()
        bad = 0
        for k, p in enumerate(route["points"], 1):
            hit = in_zones(p, zs, route["map"])
            bad += bool(hit)
            if a.cmd == "show" or hit:
                print(f"{k:3d} ({p[0]:.1f}, {p[1]:.1f}, {p[2] if len(p) > 2 else 0:.1f})"
                      + (f"  ! in no-go zone {', '.join(hit)}" if hit else ""))
        if a.cmd == "show":
            print(f"{len(route['points'])} points, {bad} in a no-go zone" + ("" if zs else " (zones not read)"))
            return 0
        if bad:
            print(f"waypoints: {bad} points lie in a no-go zone; not walking", file=sys.stderr)
            return 2
        main_pos = None
        if a.from_nearest:
            try:
                st = json.loads((ROOT / "data" / "snapshot.json").read_text(encoding="utf-8"))
                main_pos = (st.get("members") or {}).get("Owentank", {}).get("pos")
            except (OSError, ValueError):
                main_pos = None
        ok, why = walk(route, main_pos=main_pos)
        print(("done: " if ok else "stopped: ") + why)
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
