"""Walked points (wow commander 2026-12-13 msg_46562b7779ec: 12:30 Southshore -> Crushridge in Alterac, path_plan
answered no_path for nine z values and mapcoord gives none; the five had walked Alterac that morning, and those
points in logs/longmove.jsonl gave the way). Read-only: the long move's own logs, no game call.

  python3 -m longmove.trail build                       # data/longmove/trail.json from logs/longmove*.jsonl
  python3 -m longmove.trail near 0:486,-646 [--r 150]   # walked points near there, their real z (a blind target's z)
  python3 -m longmove.trail way 0:-290,-667 0:486,-646  # a walked way between two places, if the points join

The points: the main's position at each step of every walk ("step" events' "at"; the map is the step's own since the
engine logs it, else the move's: its start "to" (<map>:x,y,z, or a flight node's map) for a move that takes no ship
and no link, or after its last ship / link segment), kept one per CELL_YD cell (x, y, and z in LEVEL_YD floors); two
points one after the other in one walk (at most JOIN_YD apart) are joined. The engine (walk's plan no_path / partial)
asks way(): from the walked point nearest to the main to the walked point nearest to the walk's end that is joined to
it -> the walk goes through those points (engine._trail_via)."""
import argparse
import calendar
import heapq
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
PATH = ROOT / "data" / "longmove" / "trail.json"
CELL_YD = 5.0        # one point a cell (x, y)
LEVEL_YD = 6.0       # ... and a floor (z): two levels of a building stay apart
JOIN_YD = 150.0      # two steps of one walk farther apart than this are not joined (a data gap); steps go 100 yd
RIDES = ("boat", "link")   # the segments that can change the map (a flight stays on its continent)


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_of(spec):
    """'<map>:x,y[,z]' -> (map, [x, y, z or None]) or None."""
    try:
        m, xyz = str(spec).strip().split(":", 1)
        v = [float(x) for x in xyz.replace(" ", "").split(",")]
        if len(v) not in (2, 3):
            return None
        return int(m), v + ([None] if len(v) == 2 else [])
    except (ValueError, TypeError):
        return None


def node_maps():
    """flight node name -> map id (route's data; {} when it cannot be read)."""
    try:
        from route import config as rc
        from route.world import load_data
        data = load_data(rc.path_of(rc.load(), "data"))
        return {str(n["name"]).split(",")[0].strip().lower(): n["map_id"] for n in data["flight_nodes"]}
    except Exception:  # noqa: BLE001
        return {}


def walks(lines, nodes=None):
    """Log records (dicts, in order) -> [[(t, map, [x, y, z]), ...]] one list a walk segment."""
    nodes = node_maps() if nodes is None else nodes
    out, cur, move_map, rides_left = [], None, None, 0
    for r in lines:
        e = r.get("event")
        if e == "start":
            to = str(r.get("to") or "")
            p = point_of(to)
            if p:
                move_map = p[0]
            elif to.startswith("node:"):
                move_map = nodes.get(to[5:].split(",")[0].strip().lower())
            else:
                move_map = None
            rides_left = sum(1 for s in r.get("segments") or [] if s.get("kind") in RIDES)
            cur = None
        elif e == "segment":
            if r.get("kind") in RIDES:
                rides_left = max(0, rides_left - 1)
            cur = [] if r.get("kind") == "walk" else None
            if cur is not None:
                out.append(cur)
        elif e == "step" and cur is not None:
            at = r.get("at")
            m = r.get("map")
            if m is None and rides_left == 0:
                m = move_map
            if m is None or not isinstance(at, list) or len(at) < 3:
                continue
            try:
                t = float(calendar.timegm(time.strptime(str(r.get("t"))[:19], "%Y-%m-%dT%H:%M:%S")))
            except ValueError:
                t = None
            cur.append((t, int(m), [float(at[0]), float(at[1]), float(at[2])]))
        elif e in ("end", "stop"):
            cur = None
    return [w for w in out if w]


def read_logs(logs=LOGS):
    files = sorted(Path(logs).glob("archive/longmove-*.jsonl")) + [Path(logs) / "longmove.jsonl"]
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(d, dict):
                        yield d
        except OSError:
            continue


def key(m, p):
    return f"{m}:{round(p[0] / CELL_YD)}:{round(p[1] / CELL_YD)}:{round(p[2] / LEVEL_YD)}"


class Trail:
    """{"points": {key: {"map", "pos", "n", "t"}}, "joins": {key: [key, ...]}}."""

    def __init__(self, raw=None):
        raw = raw if isinstance(raw, dict) else {}
        self.points = dict(raw.get("points") or {})
        self.joins = {k: set(v) for k, v in (raw.get("joins") or {}).items()}

    def to_json(self):
        return {"points": self.points, "joins": {k: sorted(v) for k, v in self.joins.items()}, "built": time.time()}

    def add_walk(self, walk):
        prev = None
        for t, m, p in walk:
            k = key(m, p)
            e = self.points.get(k)
            if e is None:
                self.points[k] = {"map": m, "pos": [round(v, 1) for v in p], "n": 1, "t": t}
            else:
                e["n"] += 1
                e["t"] = max(e.get("t") or 0, t or 0) or e.get("t")
            if prev is not None and prev[0] != k and prev[1] == m and math.dist(prev[2], p) <= JOIN_YD:
                self.joins.setdefault(prev[0], set()).add(k)
                self.joins.setdefault(k, set()).add(prev[0])
            prev = (k, m, p)

    def near(self, m, xy, r=150.0):
        """The walked points on map m within r (2-D) of xy, nearest first -> [(yd, point)]."""
        out = [(d2(e["pos"], xy), e) for e in self.points.values() if e["map"] == m and d2(e["pos"], xy) <= r]
        return sorted(out, key=lambda x: x[0])

    def nearest(self, m, p, r, dz=None):
        """The walked point key nearest (2-D) to p within r (and dz in height when given and p's z known)."""
        best = None
        for k, e in self.points.items():
            if e["map"] != m:
                continue
            d = d2(e["pos"], p)
            if d > r or (dz is not None and p[2] is not None and abs(e["pos"][2] - p[2]) > dz):
                continue
            if best is None or d < best[0]:
                best = (d, k)
        return best[1] if best else None

    def way(self, m, a, b, start_yd=40.0, end_yd=150.0, start_dz=15.0):
        """A walked way on map m from near a (within start_yd, start_dz in height) to the walked point nearest to b
        (within end_yd) that is joined to it -> (the points [[x, y, z], ...], that last point's yd to b), or None.
        Dijkstra over the joins (yards); among every point joined to the start, the one nearest to b wins."""
        s = self.nearest(m, a, start_yd, start_dz)
        if s is None:
            return None
        dist, back, heap = {s: 0.0}, {}, [(0.0, s)]
        while heap:
            d, k = heapq.heappop(heap)
            if d > dist.get(k, math.inf):
                continue
            for n in self.joins.get(k, ()):
                if n not in self.points:
                    continue
                nd = d + math.dist(self.points[k]["pos"], self.points[n]["pos"])
                if nd < dist.get(n, math.inf):
                    dist[n], back[n] = nd, k
                    heapq.heappush(heap, (nd, n))
        goal = min(dist, key=lambda k: d2(self.points[k]["pos"], b))
        left = d2(self.points[goal]["pos"], b)
        if left > end_yd or goal == s:
            return None
        chain = [goal]
        while chain[-1] != s:
            chain.append(back[chain[-1]])
        return [self.points[k]["pos"] for k in reversed(chain)], left


def thin(pts, every=100.0):
    """Points along a way -> one about every `every` yd along it, the last one kept."""
    out, run = [], 0.0
    for i in range(1, len(pts)):
        run += math.dist(pts[i - 1], pts[i])
        if run >= every:
            out.append(list(pts[i]))
            run = 0.0
    if pts and (not out or out[-1] != list(pts[-1])):
        out.append(list(pts[-1]))
    return out


def build(logs=LOGS, nodes=None):
    t = Trail()
    for w in walks(read_logs(logs), nodes):
        t.add_walk(w)
    return t


def save(t, path=PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(t.to_json(), ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load(path=PATH):
    try:
        return Trail(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def fresh(path=PATH, logs=LOGS):
    """The library, rebuilt first when longmove.jsonl is newer than it."""
    try:
        stale = Path(path).stat().st_mtime < (Path(logs) / "longmove.jsonl").stat().st_mtime
    except OSError:
        stale = True
    if stale:
        t = build(logs)
        save(t, path)
        return t
    return load(path) or Trail()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m longmove.trail", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    n = sub.add_parser("near")
    n.add_argument("at", help="<map>:x,y")
    n.add_argument("--r", type=float, default=150.0)
    n.add_argument("--n", type=int, default=15)
    wy = sub.add_parser("way")
    wy.add_argument("frm", help="<map>:x,y[,z]")
    wy.add_argument("to", help="<map>:x,y[,z]")
    wy.add_argument("--end-yd", type=float, default=1000.0,
                    help="the walked way may end this far from the target (default 1000; the long move uses trail_end_yd, 500)")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        t = build()
        save(t)
        print(f"{len(t.points)} 个走过的点，{sum(len(v) for v in t.joins.values()) // 2} 条连线 -> {PATH}")
        return 0
    t = fresh()
    if a.cmd == "near":
        p = point_of(a.at)
        if not p:
            ap.error("at: <map>:x,y")
        rows = t.near(p[0], p[1], a.r)
        if not rows:
            print(f"{a.at} 附近 {a.r:g} 码内没有走过的点")
            return 1
        zs = sorted(e["pos"][2] for _d, e in rows)
        print(f"{a.at} 附近 {a.r:g} 码内走过的点 {len(rows)} 个，z {zs[0]:.1f} ~ {zs[-1]:.1f}（中位 {zs[len(zs) // 2]:.1f}）；最近的：")
        for d, e in rows[:a.n]:
            when = time.strftime("%m-%d %H:%M", time.gmtime(e["t"])) if e.get("t") else "?"
            print(f"  {d:5.0f} 码  {e['map']}:{e['pos'][0]:.1f},{e['pos'][1]:.1f},{e['pos'][2]:.1f}  走过 {e['n']} 次，最近 {when}Z")
        return 0
    pa, pb = point_of(a.frm), point_of(a.to)
    if not pa or not pb or pa[0] != pb[0]:
        ap.error("frm / to: <map>:x,y[,z] on one map")
    got = t.way(pa[0], pa[1], pb[1], end_yd=a.end_yd)
    if not got:
        print("走过的点里没有从这里接到那里的路")
        return 1
    pts, left = got
    print(f"走过的路 {len(pts)} 个点，最后一个离终点 {left:.0f} 码；每 100 码一个：")
    for q in thin(pts):
        print(f"  {pa[0]}:{q[0]:.1f},{q[1]:.1f},{q[2]:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
