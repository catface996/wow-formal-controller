"""No-go zones and detours (wow commander 2026-12-12, msg_a765e675f001 / msg_7c6fbc6a7628, user confirmed): a route
that passes a zone goes round it instead of being refused or stopped.

Zones are circles on one map (2-D, x / y, radius r yd):
  - kept zones, data/longmove/zones.json: added by hand (POST /api/longmove/zones), they count however long ago they
    were added (unlike a remembered mob's place, danger_fresh_s): a camp such as the Thundering Exiles in Arathi;
  - a move's own avoid_zones (POST /api/longmove/plan / start): [{x, y, r, map?, name?}];
  - walking, the places of the danger check's hits (danger.py: a remembered mob or one in view) become zones of
    radius danger_path_yd for the detour (zone_detour_danger), so a camp the memory knows is gone round too.

The detour (detour_line): a walk's straight line a -> b that passes within r of a zone's centre (a zone holding a or
b does not count: the main walks out of one, the end is refused at the start) is replaced by a -> corner(s) -> b:
the points beside the zone, r + margin from its centre, on either side of the line; first one point (abreast of the
centre), then two (before and after it), each at margin, then at 2 x margin. The first set whose legs pass no zone,
the shorter side first, wins; nested: each new leg is checked again, up to MAX_DEPTH zones in a row. None found: the
walk is not changed and the caller refuses / stops as before. path_plan cannot avoid an area; the server finds the
way to each detour point itself (a point inside a mountain: its path_plan answers partial, the walk stops there as
any partial does)."""
import json
import math
import time
from pathlib import Path

MAX_ZONES = 200        # kept zones at most
MAX_MOVE_ZONES = 20    # avoid_zones of one request
R_RANGE = (5.0, 300.0)
MAX_DEPTH = 4          # zones gone round one after another on one line
MAX_NAME = 80
SEED = Path(__file__).with_name("zones_seed.json")   # the zones shipped with the project (wow commander 2026-12-12)


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def seg_dist(c, a, b):
    """2-D distance from point c to the segment a-b."""
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 <= 1e-9:
        return d2(c, a)
    t = max(0.0, min(1.0, ((c[0] - ax) * dx + (c[1] - ay) * dy) / L2))
    return math.hypot(c[0] - (ax + t * dx), c[1] - (ay + t * dy))


def inside(p, z):
    return d2(p, (z["x"], z["y"])) <= z["r"]


def line_hits(a, b, zones, skip=()):
    """The zones (not in skip, not holding a or b) the segment a-b passes within their radius, nearest to a first."""
    out = []
    for z in zones:
        if id(z) in skip or inside(a, z) or inside(b, z):
            continue
        if seg_dist((z["x"], z["y"]), a, b) <= z["r"]:
            out.append(z)
    return sorted(out, key=lambda z: d2(a, (z["x"], z["y"])))


def path_hits(pts, zones):
    """The zones a polyline passes (a zone holding its first point, where the main stands, does not count; one
    holding its last point does: the walk ends in it), nearest to the start first."""
    if not pts:
        return []
    start = pts[0]
    out = []
    for z in zones:
        if inside(start, z):
            continue
        c = (z["x"], z["y"])
        if any(seg_dist(c, pts[i], pts[i + 1]) <= z["r"] for i in range(len(pts) - 1)) or \
                (len(pts) == 1 and inside(pts[0], z)):
            out.append(z)
    return sorted(out, key=lambda z: d2(start, (z["x"], z["y"])))


def _z_at(a, b, p):
    """The z of point p (x, y) along a -> b (by its projection)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 <= 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    za, zb = (a[2] if len(a) > 2 else 0.0), (b[2] if len(b) > 2 else 0.0)
    return za + t * (zb - za)


def _candidates(a, b, z, margin):
    """Detour point lists beside zone z for the line a -> b: per offset (margin, 2 x margin) and side (+ / -): one
    point abreast of the centre, then two (before and after it along the line)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    cx, cy = z["x"], z["y"]
    # the side the line already leans to first (the centre on the other side: a shorter way round)
    lean = (cx - a[0]) * nx + (cy - a[1]) * ny
    sides = (-1.0, 1.0) if lean > 0 else (1.0, -1.0)
    out = []
    for k in (1.0, 2.0):
        off = z["r"] + k * margin
        for s in sides:
            px, py = cx + s * nx * off, cy + s * ny * off
            out.append([(px, py)])
            out.append([(px - ux * off, py - uy * off), (px + ux * off, py + uy * off)])
    return out


def detour_line(a, b, zones, margin=10.0, depth=0, force=None, accept=None):
    """a -> b round the zones -> the points in between ([] when the line passes none), None when no way round is
    found (see the module's text). a, b: [x, y, z]; the points get a z along a -> b. force: a zone to go round even
    though the straight line misses it (the server's route passes it: path_hits). accept(point) -> bool (wow commander
    2026-12-13 msg_891c0eb736c3: the engine's path_plan of the point at plan time): a candidate with a point it
    refuses is passed over (the other side, the wider offsets), also in the sub-detours."""
    hit = line_hits(a, b, zones) or ([force] if force is not None and not inside(a, force) and not inside(b, force)
                                      else [])
    if not hit:
        return []
    if depth >= MAX_DEPTH:
        return None
    z = hit[0]
    best = None
    for pts in _candidates(a, b, z, margin):
        pts3 = [[round(p[0], 1), round(p[1], 1), round(_z_at(a, b, p), 1)] for p in pts]
        if any(any(inside(p, q) for q in zones if not inside(a, q)) for p in pts3):
            continue                                   # a point inside another zone (not one it already stands in:
            #                                            2026-12-12 18:26 north of Theramore the main stood inside the
            #                                            operator's r250 avoid zone, every point beside the Murk
            #                                            Thresher place was in it too, "找不到绕开的路")
        if accept is not None and not all(accept(p) for p in pts3):
            continue                                   # off the ground (path_plan shortcut / no_path / partial)
        legs = [a] + pts3 + [b]
        full, ok = [], True
        for i in range(len(legs) - 1):
            sub = detour_line(legs[i], legs[i + 1], zones, margin, depth + 1, accept=accept)
            if sub is None:
                ok = False
                break
            full += sub + ([legs[i + 1]] if i + 1 < len(legs) - 1 else [])
        if not ok:
            continue
        length = sum(d2(p, q) for p, q in zip([a] + full, full + [b]))
        if best is None or length < best[0] - 1e-6:
            best = (length, full)
        if best is not None and len(pts) == 1:
            break                                      # one point on the better side: good enough
    return None if best is None else best[1]


def norm_zone(z, default_map=None, need_map=True):
    """A request's zone -> {map, x, y, r, name?} or an error text. need_map False: no map is map None (avoid_zones:
    the engine puts the main's map there)."""
    if not isinstance(z, dict):
        return None, "a zone must be an object {x, y, r, map?, name?}"
    vals = {}
    for k in ("x", "y", "r"):
        v = z.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None, f"zone '{k}' must be a number"
        vals[k] = float(v)
    if not R_RANGE[0] <= vals["r"] <= R_RANGE[1]:
        return None, f"zone 'r' must be {R_RANGE[0]:g}-{R_RANGE[1]:g} yd"
    m = z.get("map", default_map)
    if m is None and not need_map:
        pass
    elif isinstance(m, bool) or not isinstance(m, int):
        return None, "zone 'map' must be a map id (0 Eastern Kingdoms, 1 Kalimdor)"
    out = {"map": m, **vals}
    name = z.get("name")
    if name is not None:
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
            return None, f"zone 'name' must be text up to {MAX_NAME} chars"
        out["name"] = name.strip()
    why = z.get("why")
    if isinstance(why, str) and why.strip():
        out["why"] = why.strip()[:200]
    return out, None


def norm_zones(raw, default_map=None, limit=MAX_MOVE_ZONES):
    """avoid_zones of a request -> ([zones], error)."""
    if raw is None:
        return [], None
    if not isinstance(raw, list) or len(raw) > limit:
        return None, f"'avoid_zones' must be a list of up to {limit} zones {{x, y, r, map?, name?}}"
    out = []
    for z in raw:
        n, err = norm_zone(z, default_map, need_map=False)
        if err:
            return None, f"avoid_zones: {err}"
        out.append(dict(n, name=n.get("name") or "避开区域", move=True))
    return out, None


def label(z):
    return z.get("name") or f"禁行区 #{z.get('id')}"


class Store:
    """data/longmove/zones.json: {"zones": [{id, map, x, y, r, name, why?, t}], "dropped_seeds"?: [name]}. Kept zones
    count always. The project's longmove/zones_seed.json ({"zones": [{map, x, y, r, name, why?}]}, in git) is merged
    in at load: a seed zone whose name no kept zone has is added (seed: true; written with the next change); one
    removed by hand is named in dropped_seeds and not added again."""

    def __init__(self, path=None, clock=time.time, seed=None):
        self.path, self.clock = (Path(path) if path else None), clock   # None: in memory only (tests)
        self.seed = Path(seed) if seed else (SEED if self.path else None)
        self.zones, self.error, self.dropped = [], None, []
        self.load()

    def load(self):
        if self.path is None:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError) as e:
            self.error = f"{self.path.name}: {e}"   # kept as it is; a save writes the zones read (none)
            raw = {}
        out = []
        for z in (raw.get("zones") if isinstance(raw, dict) else None) or []:
            n, err = norm_zone(z if isinstance(z, dict) else None)
            if err or not isinstance(z.get("id"), int):
                continue
            out.append(dict(n, id=z["id"], t=z.get("t") if isinstance(z.get("t"), (int, float)) else None,
                            **({"seed": True} if z.get("seed") is True else {})))
        self.zones = out
        d = raw.get("dropped_seeds") if isinstance(raw, dict) else None
        self.dropped = [str(x) for x in d] if isinstance(d, list) else []
        self.merge_seed()

    def merge_seed(self):
        """The shipped seed zones not kept yet (by name) and not dropped by hand -> added (seed: true)."""
        if self.seed is None:
            return
        try:
            raw = json.loads(self.seed.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        names = {z.get("name") for z in self.zones}
        for z in (raw.get("zones") if isinstance(raw, dict) else None) or []:
            n, err = norm_zone(z if isinstance(z, dict) else None)
            if err or not n.get("name") or n["name"] in names or n["name"] in self.dropped:
                continue
            zid = max([q["id"] for q in self.zones] + [0]) + 1
            self.zones.append(dict(n, id=zid, t=None, seed=True))
            names.add(n["name"])

    def save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        body = {"zones": self.zones, **({"dropped_seeds": self.dropped} if self.dropped else {})}
        tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, z):
        if self.error:
            return {"ok": False, "error": f"禁行区文件读不了（{self.error}），没有改；先修好或删掉它"}
        n, err = norm_zone(z)
        if err:
            return {"ok": False, "error": err}
        if len(self.zones) >= MAX_ZONES:
            return {"ok": False, "error": f"最多 {MAX_ZONES} 个禁行区"}
        zid = max([q["id"] for q in self.zones] + [0]) + 1
        zone = dict(n, id=zid, name=n.get("name") or f"禁行区 #{zid}", t=round(self.clock(), 1))
        self.zones.append(zone)
        self.save()
        return {"ok": True, "zone": zone, "zones": len(self.zones)}

    def remove(self, zid):
        if self.error:
            return {"ok": False, "error": f"禁行区文件读不了（{self.error}），没有改；先修好或删掉它"}
        if isinstance(zid, bool) or not isinstance(zid, int):
            return {"ok": False, "error": "'remove' must be a zone id (GET /api/longmove/zones)"}
        gone = [q for q in self.zones if q["id"] == zid]
        if not gone:
            return {"ok": False, "error": f"没有禁行区 #{zid}"}
        self.zones = [q for q in self.zones if q["id"] != zid]
        if gone[0].get("seed") and gone[0].get("name") not in self.dropped:
            self.dropped.append(gone[0]["name"])     # a shipped one: not merged in again
        self.save()
        return {"ok": True, "removed": zid, "zones": len(self.zones)}

    def on(self, map_):
        return [z for z in self.zones if z["map"] == map_]

    def state(self):
        return {"ok": True, "zones": list(self.zones), "error": self.error}


VERIFY_CACHE = Path(__file__).resolve().parents[1] / "data" / "route" / "verify_cache.json"
ROAD_WARN_MAX = 5


def roads_crossed(zone, cache=VERIFY_CACHE):
    """wow commander msg_9fb277f6b966 (1), after zone 26 (Uldaman's dig site, 2026-12-14) lay on the only road from Loch
    Modan into Badlands: the route's checked walks (data/route/verify_cache.json edges "map:x,y,z>x,y,z", state
    verified / connected) on the zone's map whose straight line passes through it or with one end inside it ->
    [{"from", "to", "yd", "state", "pass_yd"}] (the closest pass to the centre first, at most ROAD_WARN_MAX).
    Only the straight lines between the checked ends: a winding road (Thelsamar -> Lotwil) is not seen; the start's
    stricter detour points (engine _point_check, msg_9fb277f6b966 (2)) are the check that holds."""
    try:
        edges = (json.loads(Path(cache).read_text(encoding="utf-8")) or {}).get("edges") or {}
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    c = (zone["x"], zone["y"])
    for key, e in edges.items():
        if not isinstance(e, dict) or e.get("state") not in ("verified", "connected"):
            continue
        try:
            m, rest = key.split(":", 1)
            a, b = ([float(x) for x in side.split(",")] for side in rest.split(">"))
            m = int(m)
        except ValueError:
            continue
        if m != zone.get("map") or (inside(a, zone) and inside(b, zone)):
            continue   # review-roadcheck 8: a walk with one end inside the zone counts too (zone 26's case)
        dd = 0.0 if inside(a, zone) or inside(b, zone) else seg_dist(c, a, b)
        if dd <= zone["r"]:
            out.append({"from": [round(x) for x in a], "to": [round(x) for x in b], "yd": e.get("yd"),
                        "state": e.get("state"), "pass_yd": round(dd)})
    return sorted(out, key=lambda x: x["pass_yd"])[:ROAD_WARN_MAX]
