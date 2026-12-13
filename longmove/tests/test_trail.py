"""Walked points (wow commander msg_46562b7779ec; longmove/trail.py): the library from the long move's logs, near /
way, and a walk whose plan is no_path going along them (engine._trail_via). No game, no project files.
Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from longmove import trail
from longmove.tests.test_engine import START_OFF, World, line, walk_seg, walker

# the morning's Alterac walk (the commander's points), with steps in between
ALTERAC = [(-290.0, -667.0, 55.7), (-180.0, -690.0, 64.0), (-80.0, -720.0, 68.0), (36.0, -706.0, 76.5),
           (140.0, -720.0, 89.0), (252.0, -723.0, 115.2), (250.0, -790.0, 132.0), (243.0, -844.0, 147.4)]


def log_lines(points, to="0:243,-844,147", step_map=False, segs=None):
    out = [{"t": "2026-12-13T02:20:00Z", "event": "start", "to": to,
            "segments": segs or [{"kind": "walk"}]},
           {"t": "2026-12-13T02:20:00Z", "event": "segment", "kind": "walk"}]
    for i, p in enumerate(points):
        e = {"t": f"2026-12-13T02:2{i}:00Z", "event": "step", "at": list(p)}
        if step_map:
            e["map"] = 0
        out.append(e)
    out.append({"t": "2026-12-13T02:29:00Z", "event": "end"})
    return out


def lib(points=ALTERAC, **kw):
    t = trail.Trail()
    for w in trail.walks(log_lines(points, **kw), nodes={}):
        t.add_walk(w)
    return t


class Library(unittest.TestCase):
    def test_build_near_and_way(self):
        t = lib()
        self.assertEqual(len(t.points), len(ALTERAC))
        near = t.near(0, [250.0, -725.0], 30)
        self.assertEqual(near[0][1]["pos"], [252.0, -723.0, 115.2], "the real z of a blind target")
        pts, left = t.way(0, [-285.0, -665.0, 56.0], [486.0, -646.0, 0.0], end_yd=300)
        self.assertEqual(pts[0], [-290.0, -667.0, 55.7])
        self.assertEqual(pts[-1], [252.0, -723.0, 115.2], "the walked point nearest to the end")
        self.assertLess(left, 250)
        self.assertIsNone(t.way(0, [-285.0, -665.0, 56.0], [486.0, -646.0, 0.0], end_yd=150), "too far from the end")
        self.assertIsNone(t.way(1, [-285.0, -665.0, 56.0], [252.0, -723.0, 0.0]), "another map")
        self.assertIsNone(t.way(0, [-600.0, -665.0, 56.0], [252.0, -723.0, 0.0]), "no walked point near the start")

    def test_the_map_of_a_step(self):
        self.assertEqual(len(lib(to="node:Somewhere").points), 0, "a node the map of is not known: left out")
        self.assertEqual(len(lib(to="node:Somewhere", step_map=True).points), len(ALTERAC), "the step's own map")
        ship = [{"kind": "walk"}, {"kind": "boat"}, {"kind": "walk"}]
        self.assertEqual(len(lib(segs=ship).points), 0, "before the ship: the map not known")
        self.assertEqual(len(trail.walks(log_lines(ALTERAC, to="node:Southshore"),
                                          nodes={"southshore": 0})[0]), len(ALTERAC), "a flight node's map")

    def test_joins_break_at_a_gap(self):
        t = lib([(0.0, 0.0, 0.0), (30.0, 0.0, 0.0), (500.0, 0.0, 0.0), (530.0, 0.0, 0.0)])
        self.assertIsNone(t.way(0, [0.0, 0.0, 0.0], [530.0, 0.0, 0.0], end_yd=50), "470 yd apart: not joined")

    def test_floors_stay_apart_and_the_file_round_trip(self):
        t = lib([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 12.0)])
        self.assertEqual(len(t.points), 2, "one cell, two floors")
        d = Path(tempfile.mkdtemp())
        trail.save(t, d / "trail.json")
        t2 = trail.load(d / "trail.json")
        self.assertEqual((t2.points, t2.joins), (json.loads(json.dumps(t.points)), t.joins))

    def test_thin(self):
        pts = [[float(x), 0.0, 0.0] for x in range(0, 351, 10)]
        self.assertEqual([p[0] for p in trail.thin(pts)], [100.0, 200.0, 300.0, 350.0])

    def test_cli_near(self):
        d = Path(tempfile.mkdtemp())
        trail.save(lib(), d / "trail.json")
        out = io.StringIO()
        orig = trail.fresh
        trail.fresh = lambda: trail.load(d / "trail.json")
        try:
            with contextlib.redirect_stdout(out):
                self.assertEqual(trail.main(["near", "0:252,-723", "--r", "30"]), 0)
        finally:
            trail.fresh = orig
        self.assertIn("0:252.0,-723.0,115.2", out.getvalue())


class Engine(unittest.TestCase):
    def test_no_path_goes_along_the_walked_points(self):
        start, end = ALTERAC[0], (243.0, -844.0, 147.4)
        wd = World([walk_seg(1, start, end)], start=start)
        t = lib()
        wd.trail = lambda: t

        def plan(member, target):
            p = wd.m[member]["pos"]
            if abs(target[0] - end[0]) < 1 and abs(target[1] - end[1]) < 1 and p[0] < 200:
                return {"status": "no_path", "checkpoints": []}       # the blind end, from far off
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        w = walker(wd, **START_OFF, trail_via=1, start_jump=0, walk_fallback=0)
        self.assertTrue(w.start("0:243,-844,147.4")["ok"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        via = [e for e in wd.events if e["event"] == "trail_via"]
        self.assertTrue(via and via[0]["ok"], via)
        self.assertEqual(via[0]["points"][-1], [243.0, -844.0, 147.4])
        self.assertTrue(all("map" in e for e in wd.events if e["event"] == "step"), "steps log their map")

    def test_nothing_walked_there_stops_as_before(self):
        start, end = (5000.0, 0.0, 0.0), (5400.0, 0.0, 0.0)
        wd = World([walk_seg(1, start, end)], start=start)
        t = lib()
        wd.trail = lambda: t
        wd.path_plan = lambda member, target: {"status": "no_path", "checkpoints": []}
        w = walker(wd, **START_OFF, trail_via=1, start_jump=0, walk_fallback=0)
        self.assertTrue(w.start("0:5400,0,0")["ok"])
        wd.run(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertFalse([e for e in wd.events if e["event"] == "trail_via" and e["ok"]])


if __name__ == "__main__":
    unittest.main()
