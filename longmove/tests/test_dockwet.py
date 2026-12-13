"""The walk to a pier nobody measured (engine._dock_wet_cut; wow commander 2026-12-13 msg_321817d0bb96 /
msg_daeb828f71f6): 13:20 to Refuge Pointe the walk's end was route's d:292:21, the Theramore ship's own stop on the
water (-4016.4, -4740.6, 0.0); path_plan's route went down the bank into the shore water, all five swam. A route that
gets below the sea before the wait ring ends at its last dry point, and the move stops there, handed back."""
import unittest

from longmove.engine import DOCK_WET_DZ, Walker
from longmove.tests.test_engine import NAMES, World, d2, walk_seg, walker

STOP = (-4016.39, -4740.59, 0.0)          # coords.json path 292 stop 21 (Theramore), = ship_dock_s
PIER = (-3999.47, -4737.6, 5.54)          # the navigator's measured point on the jetty (msg_da7d617aff99)
# the 13:20 route (logs/longmove.jsonl seq 44-45 steps, path actual_end): down from Theramore to the shore water
ROUTE = [(-3762.7, -4527.1, 12.8), (-3826.2, -4575.8, 9.1), (-3860.6, -4653.9, 0.7), (-3934.2, -4704.3, -1.5),
         (-3978.8, -4727.0, -1.9), (-4016.4, -4740.6, -1.9)]


def segs(pier, start=ROUTE[0]):
    return [walk_seg(1, start, pier, "米奈希尔港—塞拉摩 船 码头（Theramore, Dustwallow Marsh 附近）"),
            {"n": 2, "kind": "boat", "from": {"name": "米奈希尔港—塞拉摩 船 码头", "pos": list(pier), "map": 1},
             "to": {"name": "米奈希尔港—塞拉摩 船 码头（Menethil Harbor）", "pos": [-3905.22, -585.81, 0.0], "map": 0},
             "info": {"path": 292, "transport": "米奈希尔港—塞拉摩 船"}, "seconds": 300}]


class Cut(unittest.TestCase):
    def cut(self, path, pier=STOP, req=None, start=None):
        wd = World(segs(pier, start or path[0]))
        w = walker(wd)
        w.segments, w.seg_i, w.req = wd.segments, 0, req
        w.w = {"path": [list(p) for p in path[1:]], "i": 0, "final": True, "target": list(pier), "tol": 40.0}
        w._ship_wait_cut(wd.segments[0], list(start or path[0]))
        return wd, w

    def test_the_13_20_route_ends_at_its_last_dry_point_and_stops_there(self):
        wd, w = self.cut(ROUTE)
        self.assertEqual(w.w["ship_wait"]["how"], "dry_cut")
        self.assertEqual(w.w["target"], list(ROUTE[2]), "the shore point at z 0.7, before the first one under water")
        self.assertEqual(w.w["path"], [list(ROUTE[1]), list(ROUTE[2])])
        self.assertEqual(w.w["tol"], 5.0)
        self.assertTrue(w.w["final"])
        (e,) = [e for e in wd.events if e["event"] == "dock_wet"]
        self.assertEqual((e["wet"], e["pier_yd"]), ([-3934.2, -4704.3, -1.5], round(d2(ROUTE[2], STOP))))
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "ship_wait"], ["dry_cut"])
        text = w.w["dock_stop"]
        for part in ("船在水上的停靠点", "dock_points", "ignore_water: true", "手动走栈桥", "[-3860.6, -4653.9, 0.7]"):
            self.assertIn(part, text)

    def test_a_measured_pier_point_is_left_as_before(self):
        """17 yd from the stop on the planks (292:21 now): not a ship's stop, the wait ring as before."""
        path = ROUTE[:3] + [(-3960.0, -4720.0, 5.5), PIER]
        wd, w = self.cut(path, pier=PIER)
        self.assertEqual(w.w["ship_wait"]["how"], "route")
        self.assertNotIn("dock_stop", w.w)
        self.assertFalse([e for e in wd.events if e["event"] == "dock_wet"])

    def test_a_route_along_the_jetty_stays_dry(self):
        """The planks some yd above the sea all the way to the stop: as before."""
        path = ROUTE[:3] + [(-3960.0, -4720.0, 5.5), (-4000.0, -4737.0, 5.5), STOP]
        wd, w = self.cut(path)
        self.assertEqual(w.w["ship_wait"]["how"], "route")
        self.assertNotIn("dock_stop", w.w)

    def test_a_beach_at_the_surface_is_walked(self):
        """z 0.7 (above the stop's z) and z -DOCK_WET_DZ exactly are not under the sea."""
        path = ROUTE[:3] + [(-3934.2, -4704.3, -DOCK_WET_DZ), (-3990.0, -4730.0, 0.0), STOP]
        wd, w = self.cut(path)
        self.assertEqual(w.w["ship_wait"]["how"], "route")

    def test_wet_only_inside_the_wait_ring_is_left_as_before(self):
        """Under the sea only within ship_wait_yd (40) of the stop: the wait point (40 yd back) is before it."""
        path = ROUTE[:3] + [(-3970.0, -4724.0, 0.5), (-3990.0, -4731.0, -1.9), STOP]
        wd, w = self.cut(path)
        self.assertEqual(w.w["ship_wait"]["how"], "route")
        self.assertAlmostEqual(d2(w.w["target"], STOP), 40.0, delta=0.2)

    def test_ignore_water_is_left_as_before(self):
        wd, w = self.cut(ROUTE, req={"ignore_water": True})
        self.assertEqual(w.w["ship_wait"]["how"], "route")
        self.assertNotIn("dock_stop", w.w)

    def test_the_main_in_the_water_already_stops_where_it_stands(self):
        """The first route point is under the sea (the main beside it, within DOCK_START_YD, is not judged): the
        rest; one farther than that under water -> the walk ends where the main stands."""
        here = (-3870.0, -4660.0, 0.5)
        wd, w = self.cut([here, (-3930.0, -4700.0, -1.5), (-3978.8, -4727.0, -1.9), STOP], start=here)
        self.assertEqual(w.w["ship_wait"]["how"], "dry_cut")
        self.assertEqual(w.w["target"], list(here))


class Walk(unittest.TestCase):
    def test_the_walk_ends_on_land_and_the_move_stops_with_the_text(self):
        """The whole walk: path_plan answers the 13:20 route; the main walks to the shore point, nobody steps
        into the sea, the move stops there (no boat stage, no board_transport)."""
        wd = World(segs(STOP))
        wd.path_plan = lambda member, target: {
            "status": "complete", "checkpoints": [dict(zip("xyz", q)) for q in ROUTE[1:]],
            "actual_end": dict(zip("xyz", ROUTE[-1]))}
        for n in NAMES:
            wd.m[n]["pos"] = list(ROUTE[0])
            wd.m[n]["map"] = 1
        w = walker(wd)
        self.assertTrue(w.start("1:-4016,-4740,0")["ok"])
        lows = []
        wd.run(w, 400, each=lambda x: lows.append(min(m["pos"][2] for m in x.m.values())))
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("船在水上的停靠点", w.why)
        self.assertGreaterEqual(min(lows), 0.0, "nobody went under the sea")
        self.assertEqual(wd.sent("board_transport"), [])
        self.assertTrue(all(c[3]["z"] >= 0.0 for c in wd.sent("move_to")), "no step into the sea")
        self.assertLess(d2(wd.m[w.main]["pos"], ROUTE[2]), 6.0, "the main stands at the last dry point")
        self.assertEqual([e["event"] for e in wd.events if e["event"] in ("dock_wet", "stop")], ["dock_wet", "stop"])


if __name__ == "__main__":
    unittest.main()
