"""Map percent <-> world coordinates, from the 1.12.1 client's WorldMapArea rectangles (data/coords-1.12.1/coords/
out/zone_bounds.csv, extracted by build_coords.py; see that README). Asked for by the orca supervisor's agents
(2026-12-05): quest texts and guides give map percent, move_to needs world x, y.

World axes as status.pos / move_to: x north, y west. A zone's rectangle: y_left, y_right, x_top, x_bottom, and
  x = x_top - y_pct / 100 * (x_top - x_bottom)
  y = y_left - x_pct / 100 * (y_left - y_right)
(map x_pct runs west -> east, y_pct north -> south). Checked against flight masters whose map percent was checked in
the game: Sentinel Hill (Westfall 56.6, 52.7), Auberdine (Darkshore 36.4, 45.6), Crossroads (The Barrens 51.5, 30.4).

Zone rectangles overlap (a point near a border lies in two or three), so world -> percent returns every rectangle the
point is in: the zone the caller names (the member's own status zone) first, else the smallest first (the README's
zone_source "bounds_guess"). Live 2026-12-06: Tranquil Gardens (Duskwood) lies in Deadwind Pass's smaller rectangle."""
import csv
from pathlib import Path

BOUNDS = Path(__file__).resolve().parent.parent / "data" / "coords-1.12.1" / "coords" / "out" / "zone_bounds.csv"


def _f(v):
    return float(v)


class Zones:
    def __init__(self, path=BOUNDS):
        self.path = Path(path)
        self.rows = []
        with self.path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                self.rows.append({"area_id": int(r["area_id"]), "map_id": int(r["map_id"]), "map": r["map"],
                                  "zone": r["zone"], "internal_name": r["internal_name"],
                                  "y_left": _f(r["y_left"]), "y_right": _f(r["y_right"]),
                                  "x_top": _f(r["x_top"]), "x_bottom": _f(r["x_bottom"])})

    def find(self, zone):
        """A zone by name (any case; the internal name too) or area id. Raises ValueError with the close names."""
        z = str(zone or "").strip()
        if not z:
            raise ValueError("zone is required (a name such as Duskwood, or an area id)")
        if z.isdigit():
            hit = [r for r in self.rows if r["area_id"] == int(z)]
        else:
            low = z.lower()
            hit = [r for r in self.rows if low in (r["zone"].lower(), r["internal_name"].lower())]
            if not hit:
                hit = [r for r in self.rows if low in r["zone"].lower()]
                if len(hit) > 1:
                    raise ValueError(f"zone {z!r} matches {', '.join(r['zone'] for r in hit)}: say which")
        if not hit:
            raise ValueError(f"no zone {z!r} in {self.path.name}")
        return hit[0]

    def to_world(self, zone, x_pct, y_pct):
        """Map percent (0-100 each) in a zone -> {"zone", "area_id", "map_id", "map", "x", "y", "pct"}."""
        r = self.find(zone)
        xp, yp = float(x_pct), float(y_pct)
        x = r["x_top"] - yp / 100.0 * (r["x_top"] - r["x_bottom"])
        y = r["y_left"] - xp / 100.0 * (r["y_left"] - r["y_right"])
        return {"zone": r["zone"], "area_id": r["area_id"], "map_id": r["map_id"], "map": r["map"],
                "x": round(x, 1), "y": round(y, 1), "pct": [xp, yp]}

    def to_pct(self, map_id, x, y, prefer=None):
        """World x, y on a map -> [{"zone", "area_id", "x_pct", "y_pct"}] of every zone rectangle it is in: the zone
        named `prefer` first when it is one of them (the member's own status zone: rectangles overlap, live
        2026-12-06 Tranquil Gardens lay in Deadwind Pass's smaller rectangle while the game said Duskwood), then
        smallest rectangle first ([] outside them all)."""
        out = []
        for r in self.rows:
            if r["map_id"] != int(map_id):
                continue
            h, w = r["x_top"] - r["x_bottom"], r["y_left"] - r["y_right"]
            if not (r["x_bottom"] <= x <= r["x_top"] and r["y_right"] <= y <= r["y_left"]) or h <= 0 or w <= 0:
                continue
            out.append(({"zone": r["zone"], "area_id": r["area_id"], "map_id": r["map_id"], "map": r["map"],
                         "x_pct": round((r["y_left"] - y) / w * 100.0, 1),
                         "y_pct": round((r["x_top"] - x) / h * 100.0, 1)}, h * w))
        want = str(prefer or "").strip().lower()
        return [z for z, _a in sorted(out, key=lambda t: (t[0]["zone"].lower() != want, t[1]))]


_ZONES = None


def zones():
    """The table, read once on first use. Raises OSError when the file is missing (the endpoints answer with it)."""
    global _ZONES
    if _ZONES is None:
        _ZONES = Zones()
    return _ZONES
