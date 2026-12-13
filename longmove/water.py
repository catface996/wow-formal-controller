"""The water memory (small-4 C, Supervisor msg_5486c43a8f97): where a long move stopped because its route lies under
water, so that a later start along the same water is refused instead of walking the party into it again.

2026-12-10 Duskwood (logs/longmove.jsonl): at 08:40:11 W5 stopped the move "主力第 2 次在 [-10995.1, 533.0, 19.3] 附近
潜到水下没气（这段路线在水下，长途移动走不过去）"; the helmsman started the same route again at 08:40:21 (stopped the same
way at 08:40:52, near [-10998.8, 529.4, 19.3]) and at 08:41:13 (from [-11020.0, 504.5, 18.6], 38 yd away); in the last
episode Owenheal and Owenfrost drowned.

A place is remembered when W5 stops a move for the main's water_dives_max-th dive near the same point (engine._walk):
its dive points (each dive of that count, the main's position when its bar was read draining again) and the map, with
the stop's text and the move's destination. A new stop with a dive point within MERGE_YD of a remembered place's dive
point on the same map adds to that place (its dive points, stops, last_t) instead of making a new one. Places do not
expire: the water is still there tomorrow; one goes only by POST /api/longmove/water/forget (or by deleting the file).
At most KEEP places are kept, the least recently stopped at go first (a bound on the file, never reached in practice:
a place takes a move start and two dives).

Data: data/longmove/water.json {"places": [{"id", "map", "at": [x, y, z] (the dive point of the stop that made it),
"dives": [[x, y, z], ...], "t" (first stop, epoch s), "last_t", "stops", "why", "to"}], "next_id"}; read when the
service starts (a file that cannot be read is set aside as water.bad-<time>.json and the memory starts empty, as the
danger memory does), written at once after every change (a temp file, then a replace)."""
import json
import math
from pathlib import Path

from longmove.danger import line_d2

ROUTES = Path(__file__).with_name("routes")   # longmove.waypoints' recorded routes
HINT_NEAR_YD = 200.0     # a recorded route with a point this close (2-D) to the main and one to the walk's end: a hint
HINT_END_YD = 300.0
WET_R_MIN = 10.0         # a water zone's radius at least
WET_EDGE_YD = 3.0        # ... beyond the wet points it was made from; the main this much outside it at least
MERGE_YD = 10.0     # a new stop's dive point this close (3-D) to a place's dive point: the same place
KEEP = 200          # places kept (the least recently stopped at go first)
DIVES_MAX = 20      # dive points a place keeps (the newest)


def _pt(p):
    if not isinstance(p, (list, tuple)) or len(p) < 3:
        return None
    try:
        out = [float(p[0]), float(p[1]), float(p[2])]
    except (TypeError, ValueError):
        return None
    return out if all(math.isfinite(v) for v in out) else None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _map(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def ago_text(s):
    """Seconds -> '3 分钟' (at least 1), '2 小时' from 2 h on."""
    s = max(0.0, float(s))
    return f"{s / 3600:.0f} 小时" if s >= 7200 else f"{max(1.0, s / 60):.0f} 分钟"


class Memory:
    def __init__(self, raw=None, merge_yd=MERGE_YD, keep=KEEP):
        self.merge_yd, self.keep = float(merge_yd), int(keep)
        self.places, self.next_id = [], 1
        bad = []
        for e in (raw.get("places") if isinstance(raw, dict) else None) or []:
            p = self._clean(e)
            if p is None:
                bad.append(e)
                continue
            self.places.append(p)
        self.bad = len(bad)          # entries of the file that were not places (left out; the next write drops them)
        ids = [p["id"] for p in self.places]
        nid = raw.get("next_id") if isinstance(raw, dict) else None
        first = int(nid) if isinstance(nid, int) and not isinstance(nid, bool) else 1
        self.next_id = max([first] + [i + 1 for i in ids])

    @staticmethod
    def _clean(e):
        """A place as the file keeps it, or None when it is not one (no id, map, dive point or time)."""
        if not isinstance(e, dict):
            return None
        dives = [q for q in (_pt(x) for x in e.get("dives") or []) if q is not None]
        at = _pt(e.get("at")) or (dives[-1] if dives else None)
        if at is None or _map(e.get("map")) is None or not isinstance(e.get("id"), int) or not _num(e.get("t")):
            return None
        return {"id": e["id"], "map": e["map"], "at": at, "dives": dives or [at], "t": float(e["t"]),
                "last_t": float(e["last_t"]) if _num(e.get("last_t")) else float(e["t"]),
                "stops": int(e["stops"]) if isinstance(e.get("stops"), int) and e["stops"] > 0 else 1,
                "why": str(e.get("why") or "")[:300], "to": str(e.get("to") or "")[:200] or None}

    def to_json(self):
        return {"places": [dict(p) for p in self.places], "next_id": self.next_id}

    def remember(self, map_, dives, now, why="", to=None):
        """A W5 stop on map_ with these dive points (the last one is where it stopped) -> (the place, new). None when
        the map or every point is not known."""
        pts = [q for q in (_pt(x) for x in dives or []) if q is not None]
        if _map(map_) is None or not pts:
            return None, False
        for p in self.places:
            if p["map"] == map_ and any(math.dist(a, b) <= self.merge_yd for a in p["dives"] for b in pts):
                for q in pts:
                    if all(math.dist(q, d) > 1.0 for d in p["dives"]):
                        p["dives"].append([round(v, 1) for v in q])
                del p["dives"][:-DIVES_MAX]
                p["last_t"], p["stops"] = float(now), p["stops"] + 1
                p["why"], p["to"] = str(why or "")[:300], (str(to)[:200] if to else p.get("to"))
                return p, False
        p = {"id": self.next_id, "map": map_, "at": [round(v, 1) for v in pts[-1]],
             "dives": [[round(v, 1) for v in q] for q in pts], "t": float(now), "last_t": float(now), "stops": 1,
             "why": str(why or "")[:300], "to": str(to)[:200] if to else None}
        self.next_id += 1
        self.places.append(p)
        if len(self.places) > self.keep:
            self.places.sort(key=lambda x: x["last_t"])
            del self.places[:len(self.places) - self.keep]
        return p, True

    def hits(self, map_, lines, yd, skip=None):
        """The places on map_ with a dive point within yd (2-D) of one of the polylines `lines` ([[point, ...], ...]),
        one per place with its nearest dive point -> [{"id", "map", "at", "yd", "t", "last_t", "stops"}], nearest
        first. skip(dive point) True: that point does not count (the engine's water detours)."""
        out = []
        if _map(map_) is None:
            return out
        for p in self.places:
            if p["map"] != map_:
                continue
            best = None
            for d in p["dives"]:
                if skip is not None and skip(d):
                    continue
                for ln in lines:
                    dd = line_d2(d, [q for q in ln if q is not None])
                    if dd is not None and dd <= yd and (best is None or dd < best[0]):
                        best = (dd, d)
            if best:
                out.append({"id": p["id"], "map": p["map"], "at": [round(v, 1) for v in best[1]],
                            "yd": round(best[0]), "t": p["t"], "last_t": p["last_t"], "stops": p["stops"]})
        return sorted(out, key=lambda h: (h["yd"], h["id"]))

    def forget(self, map_=None, at=None, yd=10.0, place_id=None):
        """Drop the place with this id, or every place (on map_, when given) with a dive point within yd (3-D) of at ->
        [the dropped places]."""
        keep, gone = [], []
        for p in self.places:
            hit = (place_id is not None and p["id"] == place_id) or (
                place_id is None and at is not None and (map_ is None or p["map"] == map_)
                and any(math.dist(at, d) <= yd for d in p["dives"]))
            (gone if hit else keep).append(p)
        self.places = keep
        return gone

    def state(self, now):
        """GET /api/longmove/water: every place with its age (ago_s since its last stop)."""
        return [dict(p, ago_s=round(now - p["last_t"]), first_ago_s=round(now - p["t"]))
                for p in sorted(self.places, key=lambda x: -x["last_t"])]


def describe(h, now):
    """A hit -> the refusal's words (Supervisor's text): 'X 分钟前因为在水下停过（在 [x, y, z] 附近）'."""
    return f"{ago_text(now - h['last_t'])}前因为在水下停过（在 {h['at']} 附近）"


def wet_zone(pts, mp, map_, name="水域"):
    """The wet points of a route (path_plan checkpoints under water, remembered dive points) -> a no-go circle round
    them for the detour {map, x, y, r, name, water}, kept WET_EDGE_YD clear of the main (a zone holding it is no
    zone for the detour); None when the main stands in the middle of them (no way to keep it out)."""
    pts = [q for q in pts if q is not None]
    if not pts:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    need = max(math.hypot(q[0] - cx, q[1] - cy) for q in pts) + WET_EDGE_YD
    room = math.hypot(mp[0] - cx, mp[1] - cy) - WET_EDGE_YD
    r = min(max(need, WET_R_MIN), room, 300.0)
    if r < WET_R_MIN * 0.8:
        return None
    return {"map": map_, "x": round(cx, 1), "y": round(cy, 1), "r": round(r, 1), "name": name, "water": True}


def wet_run(mp, path, i, surface_z, depth, look_yd=400.0, start_yd=40.0):
    """The stretch of the route ahead (path from index i, at most look_yd along it) that lies more than depth under
    the water's surface surface_z, starting within start_yd -> (its points, its length along the route) or ([], 0)."""
    run, along, prev, length = [], 0.0, mp, 0.0
    for q in path[i:]:
        step = math.dist(prev, q)
        along += step
        if along > look_yd:
            break
        if q[2] < surface_z - depth:
            if not run and along > start_yd:
                break
            if run:
                length += step
            run.append(list(q))
        elif run:
            break
        prev = q
    return run, length


def thin(pts, keep=20):
    """At most keep points, evenly picked (the first and the last kept)."""
    if len(pts) <= keep:
        return [list(q) for q in pts]
    n = len(pts) - 1
    return [list(pts[round(k * n / (keep - 1))]) for k in range(keep)]


def routes_hint(map_, a, b, routes=ROUTES):
    """The recorded waypoints routes (longmove/routes/*.json, not unsafe) on map_ that pass within HINT_NEAR_YD of a
    (the main) and HINT_END_YD of b (the walk's end) -> the stop's hint text (always one: none found says how to make
    one)."""
    found = []
    try:
        files = sorted(Path(routes).glob("*.json"))
    except OSError:
        files = []
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pts = [q for q in (d.get("points") or []) if isinstance(q, (list, tuple)) and len(q) >= 2]
        if not pts or d.get("map") != map_ or d.get("unsafe") or a is None or b is None:
            continue
        ia = min(range(len(pts)), key=lambda k: math.hypot(pts[k][0] - a[0], pts[k][1] - a[1]))
        ib = min(range(len(pts)), key=lambda k: math.hypot(pts[k][0] - b[0], pts[k][1] - b[1]))
        da = math.hypot(pts[ia][0] - a[0], pts[ia][1] - a[1])
        db = math.hypot(pts[ib][0] - b[0], pts[ib][1] - b[1])
        if da <= HINT_NEAR_YD and db <= HINT_END_YD and ia != ib:
            found.append((da + db, d.get("name") or f.stem, ib < ia))
    if not found:
        return ("；没有已录好的 waypoints 路线经过这里：加一个岸上的中转点再出发，走通以后可以用 "
                "python3 -m longmove.waypoints make 录一条")
    found.sort()
    return "；可以改用已录好的 waypoints 路线：" + "，或 ".join(
        f"python3 -m longmove.waypoints walk {n}{' --reverse' if rev else ''} --from-nearest"
        for _s, n, rev in found[:3])

