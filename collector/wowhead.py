"""Real creature spawns from Wowhead Classic NPC pages -> world x, y and grind --centers.

Why (2026-12-12 Q1204): grind centres guessed from memory had no Mudrock near them (8 minutes lost); the repo has no
creature spawn data (data/coords-1.12.1 has areas, zone rectangles, flight nodes, graveyards only). A Wowhead Classic
NPC page (https://www.wowhead.com/classic/npc=<id>) carries `g_mapperData = {"<area id>": [{"count": n, "coords":
[[x_pct, y_pct], ...]}]}` and "Level: a - b"; mapcoord.Zones turns the percents into world x, y (area id = the
zone_bounds area_id, e.g. 15 Dustwallow Marsh).

  python3 -m collector.wowhead 4396 4397 [--radius 80] [--k 4] [--near x,y]

prints each NPC (name, levels, spawn count, zone) and the densest spots as a ready --centers value (z 0: the long
move walks to the navmesh there; check each with path_plan before a run). Only GETs a public page; parse / centres
are pure and tested offline."""
import argparse
import json
import math
import re
import sys
import urllib.request

from .mapcoord import Zones

URL = "https://www.wowhead.com/classic/npc={}"
_MAPPER = re.compile(r"g_mapperData\s*=\s*(\{.*?\});", re.S)
_TITLE = re.compile(r"<title>\s*([^<]*?)\s+-\s+(?:NPC|Object)\b")   # an object page too (quest starts)
_LEVEL = re.compile(r"Level:\s*(\d+)(?:\s*-\s*(\d+))?")


def parse(html):
    """A page's text -> {"name", "levels": [lo, hi] | None, "zones": {area_id: [[x_pct, y_pct], ...]}}."""
    t = _TITLE.search(html or "")
    lv = _LEVEL.search(html or "")
    zones = {}
    m = _MAPPER.search(html or "")
    if m:
        try:
            data = json.loads(m.group(1))
        except ValueError:
            data = {}
        for area, layers in (data or {}).items():
            pts = []
            for layer in layers if isinstance(layers, list) else []:
                pts += [[float(p[0]), float(p[1])] for p in (layer or {}).get("coords") or [] if len(p) >= 2]
            if pts and str(area).isdigit():
                zones[int(area)] = pts
    levels = [int(lv.group(1)), int(lv.group(2) or lv.group(1))] if lv else None
    return {"name": t.group(1).strip() if t else None, "levels": levels, "zones": zones}


def to_world(zones, area_id, pts):
    """Map percents in a zone -> (zone row, [[x, y], ...] world)."""
    out, row = [], None
    for xp, yp in pts:
        w = zones.to_world(str(area_id), xp, yp)
        row = row or w
        out.append([w["x"], w["y"]])
    return row, out


def centres(points, radius=80.0, k=4, near=None):
    """The k densest spots: repeatedly the point with the most others within radius (ties: nearer `near`), its
    neighbours' mean as the centre, those removed. -> [{"x", "y", "count"}], ordered by a walk from `near` (else by
    count)."""
    left = [list(p) for p in points]
    out = []
    while left and len(out) < k:
        def score(p):
            n = sum(1 for q in left if math.dist(p, q) <= radius)
            return (n, -(math.dist(p, near) if near else 0.0))
        best = max(left, key=score)
        group = [q for q in left if math.dist(best, q) <= radius]
        cx = sum(q[0] for q in group) / len(group)
        cy = sum(q[1] for q in group) / len(group)
        out.append({"x": round(cx), "y": round(cy), "count": len(group)})
        left = [q for q in left if math.dist(best, q) > radius]
    if near and out:
        walk, at = [], near
        while out:
            nxt = min(out, key=lambda c: math.dist(at, (c["x"], c["y"])))
            out.remove(nxt)
            walk.append(nxt)
            at = (nxt["x"], nxt["y"])
        out = walk
    return out


def centers_arg(map_id, cs):
    return ";".join(f"{map_id}:{c['x']},{c['y']},0" for c in cs)


def fetch(npc_id, timeout=20):
    req = urllib.request.Request(URL.format(int(npc_id)), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:      # follows Wowhead's 301 to the named page
        return r.read().decode("utf-8", "replace")


def main(argv=None, fetch=fetch, zones=None):
    ap = argparse.ArgumentParser(prog="python3 -m collector.wowhead", description=__doc__.split("\n\n")[0])
    ap.add_argument("ids", nargs="+", type=int, help="Wowhead Classic NPC ids")
    ap.add_argument("--radius", type=float, default=80.0, help="yd per centre (grind --radius)")
    ap.add_argument("--k", type=int, default=4, help="how many centres")
    ap.add_argument("--near", help="x,y: order the centres as a walk from here (the main's position)")
    a = ap.parse_args(argv)
    near = None
    if a.near:
        try:
            near = tuple(float(v) for v in a.near.split(","))[:2]
        except ValueError:
            print("wowhead: --near must be x,y", file=sys.stderr)
            return 2
    zones = zones or Zones()
    by_area = {}
    for i in a.ids:
        try:
            p = parse(fetch(i))
        except Exception as e:  # noqa: BLE001
            print(f"{i}: fetch failed: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        if not p["zones"]:
            print(f"{i} {p['name']}: no spawn coordinates on the page")
            continue
        for area, pts in p["zones"].items():
            try:
                row, world = to_world(zones, area, pts)
            except ValueError as e:
                print(f"{i} {p['name']}: area {area}: {e}")
                continue
            lv = "-".join(map(str, p["levels"])) if p["levels"] else "?"
            xs, ys = [w[0] for w in world], [w[1] for w in world]
            print(f"{i} {p['name']} L{lv}: {len(world)} spawns in {row['zone']} (map {row['map_id']}), "
                  f"x {min(xs):.0f}..{max(xs):.0f}, y {min(ys):.0f}..{max(ys):.0f}")
            by_area.setdefault((row["map_id"], row["zone"]), []).extend(world)
    for (map_id, zone), pts in by_area.items():
        cs = centres(pts, a.radius, a.k, near)
        print(f"{zone}: centres " + ", ".join(f"({c['x']},{c['y']}) x{c['count']}" for c in cs))
        print(f'  --centers="{centers_arg(map_id, cs)}" --radius {a.radius:g}')
    return 0 if by_area else 1


if __name__ == "__main__":
    sys.exit(main())
