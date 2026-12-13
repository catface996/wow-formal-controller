"""Water detours (wow commander 2026-12-13 msg_c9d39565e617: in Elwynn / Duskwood the planned routes went through
lakes and rivers again and again; the operator added waypoints by hand): a route that passes the water memory, or
whose checkpoints ahead lie under the surface the tick the main starts to swim, goes round that water; none found:
the stop names the recorded waypoints routes. No place is special-cased: a lake on a test map.
Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import json
import math
import tempfile
import unittest
from pathlib import Path

from longmove import config, water
from longmove.tests.test_engine import START_OFF, walk_seg, walker
from longmove.tests.test_water import WaterWorld, remembered

LAKE, LAKE_R, BED = (300.0, 0.0), 60.0, -15.0     # a round lake on map 0, its surface at z 0, its bed at z -15
START, END = (0.0, 0.0, 0.0), (600.0, 0.0, 0.0)


def in_lake(p):
    return math.hypot(p[0] - LAKE[0], p[1] - LAKE[1]) <= LAKE_R


def lake_line(a, b, every=10.0):
    """path_plan's straight route a -> b, its checkpoints on the lake's bed inside the lake (the server's navmesh
    runs on the bottom)."""
    n = max(1, int(math.dist(a[:2], b[:2]) // every))
    out = []
    for k in range(n + 1):
        p = [a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, 0.0]
        if in_lake(p):
            p[2] = BED
        out.append({"x": p[0], "y": p[1], "z": p[2]})
    return out


class LakeWorld(WaterWorld):
    """Members inside the lake swim (breathing: no W5 wait); path_plan goes straight, along the bed in the lake."""

    def __init__(self, segments, start=START, routes=None):
        super().__init__(segments, start=start)
        end = {"key": "E", "kind": "end", "name": "终点", "map": 0, "pos": list(END)}
        self.plans = lambda req: {"ok": True, "total_s": 90, "warnings": [], "to": end,
                                  "segments": [walk_seg(1, self.m[self.main]["pos"], END)]}
        self.path_plan = lambda member, target: {"status": "complete",
                                                 "checkpoints": lake_line(self.m[member]["pos"], target),
                                                 "actual_end": dict(zip("xyz", target))}
        self.routes_dir = routes or Path(tempfile.mkdtemp())
        self.swum = set()

    def advance(self, dt=1.0):
        super().advance(dt)
        for n, m in self.m.items():
            if not in_lake(m["pos"]):
                m["pos"][2] = 0.0                      # the ground round the lake is flat at the surface's height
            m["swimming"] = in_lake(m["pos"])
            if m["swimming"]:
                self.swum.add(n)
                m["breath"] = None


def walking(wd, **over):
    w = walker(wd, **dict(START_OFF, **dict({"water_detour": 1}, **over)))
    assert w.start("0:600,0,0", walk_only=True)["ok"]
    return w


class SwimEntry(unittest.TestCase):
    def test_the_route_across_the_lake_goes_round_it_and_arrives(self):
        wd = LakeWorld([walk_seg(1, START, END)])
        w = walking(wd)
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        det = [e for e in wd.events if e["event"] == "water_detour"]
        self.assertTrue(det and det[0]["how"] == "swim" and det[0]["ok"], det)
        self.assertGreaterEqual(det[0]["wet_yd"], 100)
        self.assertEqual(det[0]["surface_z"], 0.0)
        learned = [e for e in wd.events if e["event"] == "water_learned"]
        self.assertEqual(len(learned), 1, "the lake goes into the water memory")
        self.assertTrue(all(in_lake(q) for q in learned[0]["dives"]))
        main = wd.m["Owentank"]
        self.assertLess(math.dist(main["pos"], END), 10.0)
        after = wd.events.index(next(e for e in wd.events if e["event"] == "detour"))
        steps = [e["to"] for e in wd.events[after:] if e["event"] == "step"]
        deep = [q for q in steps if math.hypot(q[0] - LAKE[0], q[1] - LAKE[1]) < LAKE_R - 15]
        self.assertFalse(deep, "no step into the middle of the lake after the detour (the one sent on land went before)")

    def test_off_it_swims_as_before(self):
        wd = LakeWorld([walk_seg(1, START, END)])
        w = walking(wd, water_detour=0)
        wd.run(w, 400)
        self.assertFalse([e for e in wd.events if e["event"] == "water_detour"])
        steps = [e["to"] for e in wd.events if e["event"] == "step"]
        self.assertTrue([q for q in steps if math.hypot(q[0] - LAKE[0], q[1] - LAKE[1]) < 20], "straight across")

    def test_ignore_water_swims(self):
        wd = LakeWorld([walk_seg(1, START, END)])
        w = walker(wd, water_detour=1)
        self.assertTrue(w.start("0:600,0,0", walk_only=True, ignore_water=True)["ok"])
        wd.run(w, 200)
        self.assertFalse([e for e in wd.events if e["event"] == "water_detour"])

    def test_a_short_wade_is_no_detour(self):
        """A pond 10 yd across (less than water_detour_min_yd 15): swum through."""
        global LAKE_R
        old = LAKE_R
        try:
            LAKE_R = 5.0
            wd = LakeWorld([walk_seg(1, START, END)])
            w = walking(wd)
            wd.run(w, 300)
            self.assertEqual(w.phase, "arrived", w.why)
            self.assertFalse([e for e in wd.events if e["event"] == "water_detour" and e["ok"]])
        finally:
            LAKE_R = old

    def test_the_wet_run_and_the_zone(self):
        path = [[x, 0.0, BED if in_lake((x, 0.0)) else 0.0] for x in range(230, 400, 10)]
        run, length = water.wet_run([235.0, 0.0, 0.0], path, 0, 0.0, 2.0)
        self.assertEqual((run[0][0], run[-1][0], length), (240, 360, 120.0))
        z = water.wet_zone(run, [235.0, 0.0, 0.0], 0, "x")
        self.assertEqual((z["x"], z["y"]), (300.0, 0.0))
        self.assertLessEqual(z["r"], 65.0 - water.WET_EDGE_YD + 0.01, "kept clear of the main")
        self.assertIsNone(water.wet_zone(run, [300.0, 0.0, 0.0], 0), "the main in the middle: none")
        self.assertEqual(water.wet_run([0.0, 0.0, 0.0], path, 0, 0.0, 2.0), ([], 0), "the water starts too far ahead")
        self.assertEqual(water.wet_run([235.0, 0.0, 0.0], path, 0, BED - 5, 2.0), ([], 0), "a surface below the bed")


class Memory(unittest.TestCase):
    """The water memory on the planned route (Goldshire -> Nesingwary at (-10090, 3)): round it instead of the stop."""

    def world(self, dives=None):
        """The memory as a swim entry's detour writes it (the route's wet checkpoints shore to shore), or `dives`."""
        wd = LakeWorld([walk_seg(1, START, END)])
        wd.water_in = remembered(wd.now - 3600.0, (0, dives or [[x, 0.0, BED] for x in range(240, 361, 10)]))
        return wd

    def test_a_place_known_only_in_part_its_detour_point_in_the_water_is_skipped(self):
        """W5's stop leaves two or three dive points in the middle: the detour round them is too tight, its point lies
        in the lake; at the swim entry that point is skipped and the lake gone round from the shore."""
        wd = self.world([[280.0, 0.0, BED], [300.0, 0.0, BED], [320.0, 0.0, BED]])
        w = walking(wd)
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        how = [e["how"] for e in wd.events if e["event"] == "water_detour"]
        self.assertEqual(how[:3], ["memory", "skip", "swim"], how)
        self.assertTrue([e for e in wd.events if e["event"] == "water_detour" and e["how"] == "swim"][0]["ok"])

    def test_the_start_is_not_refused_and_the_route_goes_round(self):
        wd = self.world()
        w = walking(wd)
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        det = [e for e in wd.events if e["event"] == "water_detour"]
        self.assertEqual((det[0]["how"], det[0]["ok"], det[0]["ids"]), ("memory", True, [1]))
        self.assertFalse(wd.swum, "nobody in the lake: round it before it")

    def test_control_without_the_detour_the_start_is_refused(self):
        wd = self.world()
        w = walker(wd, water_detour=0)
        self.assertFalse(w.start("0:600,0,0", walk_only=True)["ok"])

    def test_no_way_round_stops_with_the_waypoints_hint(self):
        wd = self.world()
        route = {"name": "lake_shore", "map": 0, "points": [[5.0, 0.0, 0.0], [300.0, 90.0, 0.0], [590.0, 0.0, 0.0]]}
        Path(wd.routes_dir, "lake_shore.json").write_text(json.dumps(route), encoding="utf-8")
        w = walking(wd, zone_detour_max=0)
        wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("因为在水下停过", w.why)
        self.assertIn("可以改用已录好的 waypoints 路线：python3 -m longmove.waypoints walk lake_shore --from-nearest",
                      w.why)

    def test_the_hint_without_a_route_and_reversed(self):
        d = Path(tempfile.mkdtemp())
        self.assertIn("没有已录好的 waypoints 路线经过这里", water.routes_hint(0, START, END, d))
        Path(d, "r.json").write_text(json.dumps({"name": "r", "map": 0, "points": [[600, 0, 0], [0, 0, 0]]}))
        Path(d, "bad.json").write_text(json.dumps({"name": "bad", "map": 0, "unsafe": True,
                                                   "points": [[0, 0, 0], [600, 0, 0]]}))
        Path(d, "other.json").write_text(json.dumps({"name": "o", "map": 1, "points": [[0, 0, 0], [600, 0, 0]]}))
        h = water.routes_hint(0, START, END, d)
        self.assertIn("walk r --reverse --from-nearest", h)
        self.assertNotIn("bad", h)
        self.assertNotIn(" o ", h)

    def test_the_water_the_main_is_leaving_is_not_on_its_way(self):
        """The main on the bank 5 yd from a remembered dive point, walking away from it: no stop, no detour."""
        wd = LakeWorld([walk_seg(1, START, END)])
        wd.water_in = remembered(wd.now - 60.0, (0, [[-5.0, 0.0, 0.0]]))
        w = walking(wd)
        wd.run(w, 10)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "water_detour"])

    def test_the_defaults(self):
        self.assertEqual((config.DEFAULTS["water_detour"], config.DEFAULTS["water_detour_min_yd"],
                          config.DEFAULTS["water_wet_depth_yd"]), (1, 15.0, 2.0))


if __name__ == "__main__":
    unittest.main()
