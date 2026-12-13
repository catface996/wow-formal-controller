"""Teleport links (wow commander 2026-12-13 msg_9fdc1d479278: 07:4x Rut'theran, the walks to Darnassus went round the
tree's roots on the ground and stopped for their heading; the portal takes one there): a links.json entry of type
portal / teleport is walked into and lands at its b end, and three heading stops near each other hint at one.
python -m unittest discover -s longmove/tests -t ."""
import json
import unittest
from pathlib import Path

from longmove import engine
from longmove.tests.test_engine import NAMES, START_OFF, World, d3, walk_seg, walker

PORTAL = (8799.41, 969.79, 30.24)          # AreaTrigger.dbc 542
LANDING = (9946.2, 2613.0, 1316.5)        # where the party landed 07:49:49
START = (8650.0, 850.0, 23.0)
DARNASSUS = (9960.0, 2550.0, 1318.0)


def portal_world():
    segs = [walk_seg(1, START, PORTAL, "Rut'theran Village, portal to Darnassus"),
            {"n": 2, "kind": "link", "from": {"name": "Rut'theran portal", "pos": list(PORTAL), "map": 1},
             "to": {"name": "Darnassus, portal landing", "pos": list(LANDING), "map": 1},
             "info": {"link": "Rut'theran Village portal to Darnassus", "type": "portal"}, "seconds": 10},
            walk_seg(3, LANDING, DARNASSUS, "Darnassus")]
    for s_ in segs:
        s_["to"].setdefault("map", 1)
    wd = World(segs, start=START)
    for m in wd.m.values():
        m["map"] = 1
    wd.triggers = [(1, PORTAL, 1, LANDING)]     # within 10 yd of the trigger: you are in Darnassus
    return wd


class Portal(unittest.TestCase):
    def test_walk_into_the_portal_and_on_from_the_landing(self):
        wd = portal_world()
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("1:9960,2550,1318")["ok"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        for n in NAMES:
            self.assertLess(d3(wd.m[n]["pos"], DARNASSUS), 30.0, n)
        t = [e for e in wd.events if e["event"] == "teleported"]
        self.assertEqual(len(t), 1)
        self.assertFalse([e for e in wd.events if e["event"] == "heading"], "the jump is no wrong way")

    def test_someone_who_never_gets_through_stops_the_move(self):
        wd = portal_world()
        wd.triggers = []                           # nobody gets through: the portal does nothing
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("1:9960,2550,1318")["ok"])
        wd.run(w, 400)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("没穿过传送", w.why)

    def test_the_rut_theran_portal_is_in_the_data(self):
        d = json.loads((Path(engine.__file__).with_name("links.json")).read_text(encoding="utf-8"))
        p = [x for x in d["links"] if x["type"] in engine.TELEPORT_TYPES]
        self.assertTrue(any(x["a"]["x"] == PORTAL[0] and x["b"]["z"] == LANDING[2] for x in p))
        self.assertTrue(any(x["a"]["x"] == 9947.5 and x["b"]["x"] == 8785.8 for x in p), "and the way back (trigger 527)")
        self.assertFalse(any("Darnassus" in s for s in Path(engine.__file__).read_text(encoding="utf-8").splitlines()
                             if not s.lstrip().startswith("#")), "no place name in the code: data only")


class PathPlanPortal(unittest.TestCase):
    """wow commander 2026-12-13 msg_e0b7776dcb3c: path_plan names the trigger itself (a real answer, data/route/
    verify_cache.json: {"area_trigger": 527, "x": 9947.5, "y": 2630.0, "z": 1318.6, "radius": 10.0, "lands_at":
    {"x": 8785.8, "y": 967.0, "z": 30.2}}): the walk goes to it, through it, and on from where it lands."""

    def world(self, portal):
        segs = [walk_seg(1, START, DARNASSUS, "Darnassus")]
        segs[0]["to"]["map"] = 1
        wd = World(segs, start=START)
        for m in wd.m.values():
            m["map"] = 1
        wd.triggers = [(1, PORTAL, 1, LANDING)]
        line_ = __import__("longmove.tests.test_engine", fromlist=["line"]).line

        def plan(member, target):
            here = wd.m[member]["pos"]
            if here[2] < 500 and target[2] > 500:          # on the ground, the end up the tree: no walk
                return {"status": "no_path", "checkpoints": [], "portal": portal,
                        "actual_end": dict(zip("xyz", here))}
            return {"status": "complete", "checkpoints": line_(here, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        return wd

    def test_the_portal_path_plan_names_is_walked_through(self):
        portal = {"area_trigger": 542, "x": PORTAL[0], "y": PORTAL[1], "z": PORTAL[2], "radius": 10.0,
                  "lands_at": {"x": LANDING[0], "y": LANDING[1], "z": LANDING[2]}}
        wd = self.world(portal)
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("1:9960,2550,1318")["ok"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(len([e for e in wd.events if e["event"] == "portal_route"]), 1)
        self.assertEqual(len([e for e in wd.events if e["event"] == "teleported"]), 1)
        self.assertLess(d3(wd.m["Owentank"]["pos"], DARNASSUS), 10.0)

    def test_a_portal_without_its_landing_stops_as_before(self):
        wd = self.world({"area_trigger": 542, "x": PORTAL[0], "y": PORTAL[1], "z": PORTAL[2]})
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("1:9960,2550,1318")["ok"])
        wd.run(w, 30)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("路上要穿过传送门", w.why)


class HeadingHint(unittest.TestCase):
    def test_the_third_heading_stop_nearby_hints_at_a_portal(self):
        from longmove.tests.test_heading import run_walk, truncated
        start, end = (0.0, 0.0, 0.0), (100.0, 0.0, 0.0)
        whys = []
        for _ in range(3):
            wd, w = run_walk(start, end, truncated((-400.0, 0.0, 0.0)), ticks=60)
            whys.append(w.why)
            hint = getattr(w, "heading_stops", [])
            engine.Walker.heading_stops = hint     # the same service: the stops add up (class level for the test)
        try:
            self.assertNotIn("传送门", whys[0])
            self.assertIn("可能有传送门或升降梯，先 look 找一下", whys[2])
        finally:
            del engine.Walker.heading_stops


if __name__ == "__main__":
    unittest.main()
