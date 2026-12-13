"""The walk's heading check (longmove/engine.py Walker._heading; wow commander 2026-12-13 msg_2980f8a1cbf3, the user's
order "长途移动时务必检查方向是否正确"). Against the small simulated party of test_engine (no game, no files):
python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove.engine import brief_of
from longmove.tests.test_engine import World, d3, line, walk_seg, walker


def run_walk(start, end, plan, ticks=120, **over):
    """A one-walk move from start to end whose path_plan answers plan(member pos, target) -> the World, the Walker."""
    wd = World([walk_seg(1, start, end)], start=start)
    wd.path_plan = lambda member, target: plan(wd.m[member]["pos"], target)
    w = walker(wd, **over)
    assert w.start("0:1,2,3")["ok"]
    wd.run(w, ticks)
    return wd, w


def truncated(to):
    """A truncated answer along a straight line to `to` (the server's guess, as at 01:45)."""
    return lambda here, target: {"status": "truncated", "checkpoints": line(here, to, 10.0),
                                 "actual_end": dict(zip("xyz", to))}


def heading_lines(wd):
    return [e for e in wd.events if e["event"] == "heading"]


class Witherbark0145(unittest.TestCase):
    """01:45:14: the main at (-1950, -3290, 102) set off for (-2030, -3260, 60); path_plan's truncated route led up
    the hill (z 141.8 at its end), the main stood at z 140 when path_plan said no_path 23 s later."""

    ROUTE = [(-1950.0, -3290.0, 102.0), (-1961.2, -3291.8, 111.7), (-1969.7, -3288.2, 119.0),
             (-1981.9, -3283.3, 124.2), (-1994.4, -3287.1, 123.7), (-1999.4, -3284.8, 128.4),
             (-1991.9, -3272.9, 133.7), (-1987.7, -3264.5, 136.1), (-1991.7, -3262.7, 141.8)]   # its 01:45 steps

    def test_the_climb_away_from_the_end_height_stops_the_walk(self):
        start, end = self.ROUTE[0], (-2030.0, -3260.0, 60.0)
        pts = [dict(zip("xyz", q)) for q in self.ROUTE]
        plan = lambda here, target: {"status": "truncated",  # noqa: E731
                                     "checkpoints": pts if d3(here, start) < 1 else [dict(zip("xyz", here))],
                                     "actual_end": pts[-1]}
        wd, w = run_walk(start, end, plan, ticks=30)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.why.startswith("高度不对："), w.why)
        self.assertIn("终点 z 60", w.why)
        stop = [e for e in wd.events if e["event"] == "stop"][0]
        self.assertLess(stop["after_s"], 20, "before the 01:45 walk reached the hilltop (21 s)")
        self.assertLess(wd.m["Owentank"]["pos"][2], 140, "below the hilltop (141.8)")
        h = heading_lines(wd)
        self.assertEqual(len(h), 1)
        self.assertGreater(h[0]["dz"], 55)
        st = w.state()
        self.assertEqual((st["heading_ok"], st["heading"]["by"]), (False, "straight"))
        self.assertIs(brief_of(st)["heading_ok"], False)


class OverTheHill1045(unittest.TestCase):
    """wow commander 2026-12-13 msg_c1e933a0c6f8: 10:45 Stranglethorn -> Duskwood, path_plan's complete route climbed
    a hill to z 90 and down to the end at z 27; the climb stopped as "高度不对" (34 -> 51 yd over the end's z). A
    complete plan's heights are now the route's own: over the hill it arrives; a main that leaves the route's
    heights still stops."""

    @staticmethod
    def hill(here, target, top=150.0):
        """A complete route from here: up to z `top` halfway (steeper than 10:45's, so the old check stops it
        sooner), down to the end's z."""
        n = 20
        pts = []
        for k in range(n + 1):
            u = k / n
            z = here[2] + (top - here[2]) * (u / 0.5) if u <= 0.5 else top + (target[2] - top) * ((u - 0.5) / 0.5)
            pts.append({"x": here[0] + (target[0] - here[0]) * u, "y": here[1] + (target[1] - here[1]) * u, "z": z})
        return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", target))}

    def test_over_the_hill_it_arrives(self):
        wd, w = run_walk((0.0, 0.0, 40.0), (500.0, 0.0, 27.0), self.hill, ticks=200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([e for e in heading_lines(wd) if not e["ok"]])

    def test_control_the_old_check_against_the_end_would_stop_it(self):
        """The same route answered truncated (no plan heights to follow): the end's z, the climb stops."""
        def trunc(here, target):
            return dict(self.hill(here, target), status="truncated")
        _wd, w = run_walk((0.0, 0.0, 40.0), (500.0, 0.0, 27.0), trunc, ticks=200)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("离第 1 段终点的高度差", w.why)

    def test_leaving_the_routes_heights_still_stops(self):
        """A flat complete route at z 27, the main climbing 3 yd a second off it (a wrong way up a slope)."""
        flat = lambda here, target: {"status": "complete", "checkpoints": line(here, target, 10.0),  # noqa: E731
                                     "actual_end": dict(zip("xyz", target))}
        wd = World([walk_seg(1, (0.0, 0.0, 27.0), (500.0, 0.0, 27.0))], start=(0.0, 0.0, 27.0))
        wd.path_plan = lambda member, target: flat(wd.m[member]["pos"], target)
        adv, t0 = wd.advance, wd.now

        def climb(dt=1.0):
            adv(dt)
            wd.m["Owentank"]["pos"][2] = 27.0 + 3.0 * (wd.now - t0)   # up a slope the route does not go
        wd.advance = climb
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("高度不对", w.why)
        self.assertIn("离路线的高度差", w.why)
        self.assertIn("这里的路线 z 27", w.why)


class Straight(unittest.TestCase):
    def test_a_truncated_route_leading_away_stops_after_dir_check_s(self):
        start, end = (0.0, 0.0, 0.0), (100.0, 0.0, 0.0)
        wd, w = run_walk(start, end, truncated((-400.0, 0.0, 0.0)), ticks=60)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.why.startswith("方向不对：走了 25 秒，直线离第 1 段终点从"), w.why)
        self.assertGreater(d3(wd.m["Owentank"]["pos"], end), 150)
        self.assertEqual(w.state()["dist_trend"], "farther")

    def test_the_check_off(self):
        start, end = (0.0, 0.0, 0.0), (100.0, 0.0, 0.0)
        wd, w = run_walk(start, end, truncated((-400.0, 0.0, 0.0)), ticks=40, dir_check_s=0.0, dir_dz_s=0.0)
        self.assertFalse(heading_lines(wd))
        self.assertNotIn("方向不对", w.why or "")


class NoFalseStop(unittest.TestCase):
    def test_a_complete_route_round_a_lake_arrives(self):
        """Away from the end for 14 s along a complete plan (round a lake): the yards along the route shrink."""
        start, end = (0.0, 0.0, 0.0), (60.0, 0.0, 0.0)
        pts = line(start, (0.0, 100.0, 0.0), 10.0) + line((0.0, 100.0, 0.0), (60.0, 100.0, 0.0), 10.0)[1:] + \
            line((60.0, 100.0, 0.0), end, 10.0)[1:]
        plan = lambda here, target: {"status": "complete", "checkpoints": pts if d3(here, start) < 1 else  # noqa: E731
                                     line(here, target, 10.0), "actual_end": dict(zip("xyz", target))}
        wd, w = run_walk(start, end, plan)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(heading_lines(wd))

    def test_asked_z_0_a_complete_plan_up_the_hill_arrives(self):
        """The asked z left at 0 (01:31 "0:-1950,-3300,0"): the ground the complete plan found is the end's height."""
        start, ground = (0.0, 0.0, 12.0), (200.0, 0.0, 101.0)
        wd = World([walk_seg(1, start, (200.0, 0.0, 0.0))], start=start)
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": line(wd.m[member]["pos"], ground, 10.0),
                                               "actual_end": dict(zip("xyz", ground))}
        w = walker(wd, arrive_dz=60.0)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(heading_lines(wd))

    def test_a_steady_walk_reports_closer(self):
        start, end = (0.0, 0.0, 0.0), (400.0, 0.0, 0.0)
        wd = World([walk_seg(1, start, end)], start=start)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 20)
        st = w.state()
        self.assertEqual((w.phase, st["heading_ok"], st["dist_trend"], st["heading"]["by"]),
                         ("moving", True, "closer", "route"))
        b = brief_of(st)
        self.assertEqual((b["heading_ok"], b["dist_trend"]), (True, "closer"))


if __name__ == "__main__":
    unittest.main()
