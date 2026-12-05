"""Offline tests: a small made-up world, a fake path_plan. python -m unittest discover -s route/tests -t ."""
import copy
import math
import unittest

from route import config as rc
from route.planner import plan
from route.service import RouteService
from route.verify import EdgeCache, check_walk, reached
from route.world import Place, World


def node(i, name, m, x, y, z=0.0, faction="alliance"):
    return {"id": i, "name": name, "map_id": m, "x": x, "y": y, "z": z, "faction": faction}


def wp(i, m, x, y, delay=0):
    return {"index": i, "map_id": m, "x": x, "y": y, "z": 0.0, "flags": 0, "delay": delay}


DATA = {
    "maps": [{"id": 0, "name": "Eastern Kingdoms", "internal_name": "Azeroth", "type": "world"},
             {"id": 1, "name": "Kalimdor", "internal_name": "Kalimdor", "type": "world"},
             {"id": 36, "name": "Deadmines", "internal_name": "DeadMines", "type": "dungeon"}],
    "flight_nodes": [node(1, "Alpha", 1, 0, 0), node(2, "Beta", 1, 5000, 0), node(3, "Gamma", 1, 0, 5000),
                     node(4, "Hordeville", 1, 100, 100, faction="horde"), node(5, "Delta", 0, 0, 0)],
    "flight_paths": [
        {"id": 10, "kind": "flight", "from_id": 1, "to_id": 2, "price_copper": 100, "length_yd": 6000.0, "waypoints": []},
        {"id": 11, "kind": "flight", "from_id": 2, "to_id": 1, "price_copper": 100, "length_yd": 6000.0, "waypoints": []},
        {"id": 12, "kind": "flight", "from_id": 1, "to_id": 4, "price_copper": 50, "length_yd": 200.0, "waypoints": []},
        # a ship: stop at (0, 300) on Kalimdor, sail, map change, stop at (0, 300) on the other continent
        {"id": 20, "kind": "transport", "from_id": 0, "to_id": 0, "price_copper": 0, "length_yd": 0, "waypoints": [
            wp(0, 1, 0, 300, delay=60), wp(1, 1, 0, 900), wp(2, 0, 0, 900), wp(3, 0, 0, 300, delay=60),
            wp(4, 0, 0, 900), wp(5, 1, 0, 900)]},
    ],
}

CFG = rc.merged({"faction": "alliance", "transports": {"20": {"name": "Ship", "faction": "both"}}, "max_rounds": 12})


def world(**kw):
    return World(copy.deepcopy(DATA), CFG, [], **kw)


def pt(key, m, x, y, z=0.0, kind="start", tol=5.0, member=""):
    return Place(key, kind, key, m, x, y, z, tol, member=member)


def estimate(a, b):
    yd = math.dist(a.pos, b.pos) * 1.3
    return yd / 7.0, yd, "estimate"


class FakeProber:
    """path_plan from a character: answers come from a function (char, target pos) -> answer."""

    def __init__(self, positions, answer):
        self.members = {n: "srv" for n in positions}
        self._pos = positions
        self.answer = answer
        self.calls = 0
        self.log = []

    def positions(self):
        return {n: {"map": m, "pos": p, "usable": True, "why": ""} for n, (m, p) in self._pos.items()}

    def path_plan(self, name, pos):
        self.calls += 1
        self.log.append((name, tuple(round(v, 1) for v in pos)))
        return self.answer(name, pos)

    def home(self, name):
        return None


def complete(yd=100.0):
    return {"status": "complete", "total_yd": yd}


def partial(end):
    return {"status": "partial", "total_yd": 50.0, "actual_end": {"x": end[0], "y": end[1], "z": end[2]}}


class WorldTests(unittest.TestCase):
    def test_faction_and_known_filter(self):
        w = world()
        self.assertIn("f:1", w.places)
        self.assertNotIn("f:4", w.places)                       # horde point
        self.assertNotIn("f:4", [e.b for e in w.out.get("f:1", [])])
        w2 = world(known=[1])
        self.assertNotIn("f:2", w2.places)
        self.assertEqual([], w2.out.get("f:1", []))

    def test_ship_docks_and_ride(self):
        w = world()
        docks = sorted(k for k, p in w.places.items() if p.kind == "dock")
        self.assertEqual(["d:20:0", "d:20:3"], docks)
        self.assertFalse(w.places["d:20:0"].exact)
        e = [x for x in w.out["d:20:0"] if x.b == "d:20:3"][0]
        self.assertEqual(1200.0, e.yd)                          # 600 on Kalimdor + 600 on the other side
        self.assertEqual(1, e.info["map_changes"])

    def test_dock_point_override(self):
        cfg = rc.merged({**CFG, "dock_points": {"20:0": [5, 290, 6]}})
        w = World(copy.deepcopy(DATA), cfg, [])
        p = w.places["d:20:0"]
        self.assertEqual((5.0, 290.0, 6.0), p.pos)
        self.assertTrue(p.exact)


class PlannerTests(unittest.TestCase):
    def test_flies_when_faster(self):
        w = world()
        segs = plan(w, pt("S", 1, 10, 0), pt("E", 1, 5010, 0, kind="end"), estimate)
        self.assertEqual(["walk", "fly", "walk"], [s.kind for s in segs])

    def test_avoids_impossible_walk(self):
        w = world()
        no = lambda a, b: None if b.key == "f:1" else estimate(a, b)  # noqa: E731
        segs = plan(w, pt("S", 1, 10, 0), pt("E", 1, 5010, 0, kind="end"), no)
        self.assertNotIn("f:1", [s.b.key for s in segs])

    def test_max_walk_cuts_long_walks(self):
        w = world()
        self.assertIsNone(plan(w, pt("S", 1, 0, 5000), pt("E", 1, 0, 20000, kind="end"), estimate, max_walk_yd=3000))

    def test_crosses_continent_by_ship(self):
        w = world()
        segs = plan(w, pt("S", 1, 0, 0), pt("E", 0, 0, 0, kind="end"), estimate)
        self.assertIn("boat", [s.kind for s in segs])

    def test_no_zero_length_walk(self):
        w = world()
        segs = plan(w, pt("S", 1, 0, 0), pt("E", 1, 5000, 0, kind="end"), estimate)
        self.assertEqual(["fly"], [s.kind for s in segs])       # start on Alpha, end on Beta


class VerifyTests(unittest.TestCase):
    def test_reached(self):
        b = pt("E", 1, 100, 0, kind="end", tol=10)
        self.assertEqual("yes", reached(complete(), b))
        self.assertEqual("yes", reached(partial((95, 0, 0)), b))
        self.assertEqual("no", reached(partial((0, 0, 0)), b))
        dock = Place("d", "dock", "d", 1, 100, 0, 0, 40, exact=False)
        self.assertEqual("unknown", reached(partial((0, 0, 0)), dock))   # a ship's stop: proves nothing
        self.assertEqual("far", reached({"status": "truncated", "total_yd": 2000,
                                         "actual_end": {"x": 0, "y": 0, "z": 0}}, b))

    def test_direct_from_the_character(self):
        pr = FakeProber({"Me": (1, (0, 0, 0))}, lambda n, p: complete(123.0))
        v = check_walk(pr, pr.positions(), pt("S", 1, 0, 0, member="Me"), pt("E", 1, 100, 0, kind="end"))
        self.assertEqual(("verified", 123.0, "Me"), (v["state"], v["yd"], v["probe"]))
        self.assertEqual(1, pr.calls)

    def test_connected_and_disconnected(self):
        island = lambda n, p: partial((0, 0, 0)) if p[0] > 1000 else complete(200.0)  # noqa: E731
        pr = FakeProber({"Far": (1, (500, 500, 0))}, island)
        pos = pr.positions()
        a, b, c = pt("A", 1, 0, 0), pt("B", 1, 100, 0, kind="end"), pt("C", 1, 2000, 0, kind="end")
        self.assertEqual("connected", check_walk(pr, pos, a, b)["state"])
        self.assertEqual("unreachable", check_walk(pr, pos, a, c)["state"])
        self.assertEqual("unknown", check_walk(pr, {}, a, b)["state"])   # nobody on that map

    def test_off_mesh_dock_lifted(self):
        def ans(n, p):
            return partial((95, 0, 6)) if p[2] > 3 else partial((0, 0, 0))
        pr = FakeProber({"Me": (1, (0, 0, 0))}, ans)
        dock = Place("d", "dock", "d", 1, 100, 0, 0, 40, exact=False)
        v = check_walk(pr, pr.positions(), pt("S", 1, 0, 0, member="Me"), dock, dock_max_dz=15)
        self.assertEqual("verified", v["state"])
        self.assertEqual(2, pr.calls)

    def test_cache_keeps_conclusions_only(self):
        ec = EdgeCache(None)
        a, b = pt("A", 1, 0, 0), pt("B", 1, 100, 0)
        ec.put(a, b, {"state": "unknown"})
        self.assertIsNone(ec.get(a, b))
        ec.put(a, b, {"state": "unreachable", "probe": "X"})
        self.assertEqual("unreachable", ec.get(b, a)["state"])          # symmetric


class ServiceTests(unittest.TestCase):
    def service(self, prober):
        return RouteService(CFG, data=copy.deepcopy(DATA), links=[], prober=prober, cache=EdgeCache(None))

    def test_replans_around_an_impossible_walk(self):
        # the character is on an island: it reaches nothing farther than 1000 yd east
        island = lambda n, p: partial((0, 0, 0)) if p[0] > 1000 else complete(math.dist((0, 0), p[:2]))  # noqa: E731
        pr = FakeProber({"Me": (1, (0, 10, 0))}, island)
        ans = self.service(pr).route({"from": "char:Me", "to": "1:5000,100,0"})
        self.assertTrue(ans["ok"], ans)
        kinds = [s["kind"] for s in ans["segments"]]
        self.assertIn("fly", kinds)
        for s in ans["segments"]:
            if s["kind"] == "walk":
                self.assertNotEqual("unreachable", s["check"].get("state"))

    def test_never_returns_a_walk_found_impossible(self):
        # the direct walk (cheapest on paper) is impossible; the only round left finds that out, so the answer must
        # be planned once more without it (its new walks stay unchecked)
        def ans(n, p):
            return complete(2600.0) if math.dist(p[:2], (0, 0)) < 1 else partial((2600, 0, 0))
        pr = FakeProber({"Me": (1, (2600, 0, 0))}, ans)
        cfg = rc.merged({**CFG, "max_rounds": 1})
        svc = RouteService(cfg, data=copy.deepcopy(DATA), links=[], prober=pr, cache=EdgeCache(None))
        out = svc.route({"from": "char:Me", "to": "1:4990,0,0"})
        self.assertTrue(out["ok"], out)
        self.assertNotEqual([("S", "E")], [(s["from"]["key"], s["to"]["key"]) for s in out["segments"]], out)
        for s in out["segments"]:
            if s["kind"] == "walk":
                self.assertNotEqual("unreachable", s["check"].get("state"), out)

    def test_points_and_errors(self):
        pr = FakeProber({"Me": (1, (0, 0, 0))}, lambda n, p: complete())
        svc = self.service(pr)
        out = svc.route({"from": "node:alpha", "to": "kalimdor:5000,0,0", "verify": False})
        self.assertTrue(out["ok"], out)
        self.assertEqual(0, pr.calls)
        self.assertFalse(svc.route({"from": "node:nowhere", "to": "1:0,0,0", "verify": False})["ok"])
        self.assertFalse(svc.route({"from": "1:0,0", "to": "1:0,0,0", "verify": False})["ok"])
        self.assertFalse(svc.route({"from": "char:Nobody", "to": "1:0,0,0", "verify": False})["ok"])
        out = svc.route({"from": "node:Hordeville", "to": "1:0,0,0", "verify": False})  # not ours: still a place
        self.assertTrue(out["ok"], out)


if __name__ == "__main__":
    unittest.main()
