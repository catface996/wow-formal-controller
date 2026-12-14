"""Offline tests: a small made-up world, a fake path_plan. python -m unittest discover -s route/tests -t ."""
import copy
import math
import pathlib
import shutil
import tempfile
import threading
import time
import unittest

from route import config as rc
from route.planner import plan
from route.service import RouteService
from route.verify import EdgeCache, Prober, check_walk, reached
from route.verify import Components
from route.world import Place, World
from route.world import load_data, load_links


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

    def __init__(self, positions, answer, delay=0.0):
        self.members = {n: "srv" for n in positions}
        self._pos = positions
        self.answer = answer
        self.calls = 0
        self.log = []
        self.delay = delay
        self.lock = threading.Lock()
        self.busy = self.peak = 0

    def positions(self):
        return {n: {"map": m, "pos": p, "usable": True, "why": ""} for n, (m, p) in self._pos.items()}

    def path_plan(self, name, pos):
        with self.lock:
            self.calls += 1
            self.busy += 1
            self.peak = max(self.peak, self.busy)
            self.log.append((name, tuple(round(v, 1) for v in pos)))
        try:
            if self.delay:
                time.sleep(self.delay)
            return self.answer(name, pos)
        finally:
            with self.lock:
                self.busy -= 1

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

    def test_a_ship_penalty_costs_but_the_shown_time_stays(self):
        """wow commander msg_83ec6073f7f4: boat_penalty_s adds to a ship path's planning cost only: with an equal or
        cheaper other way it loses; alone it is still taken, its seconds as before."""
        base = plan(world(), pt("S", 1, 0, 0), pt("E", 0, 0, 0, kind="end"), estimate)
        cfg = rc.merged({"faction": "alliance", "transports": {"20": {"name": "Ship", "faction": "both"}},
                         "max_rounds": 12, "boat_penalty_s": {"20": 600}})
        w = World(copy.deepcopy(DATA), cfg, [])
        pen = plan(w, pt("S", 1, 0, 0), pt("E", 0, 0, 0, kind="end"), estimate)
        b0 = next(s for s in base if s.kind == "boat")
        b1 = next(s for s in pen if s.kind == "boat")
        self.assertEqual(b1.seconds, b0.seconds, "the time shown is the ship's own")
        self.assertEqual(b1.info.get("penalty_s"), 600.0)
        self.assertEqual(rc.DEFAULTS["boat_penalty_s"], {"295:7": 800}, "landing at Menethil (msg_83ec6073f7f4)")

    def test_a_penalty_per_landing_stop_and_a_choice(self):
        """review-penalty 3/4/7: "<path>:<stop>" only on legs landing there; with a flight as the other way the
        penalised ship loses, without it it is still taken; inf is ignored (no route lost)."""
        data = copy.deepcopy(DATA)
        # a flight Alpha (Kalimdor) -> Delta (Eastern Kingdoms), slower than the ship
        data["flight_paths"].append({"id": 13, "kind": "flight", "from_id": 1, "to_id": 5, "price_copper": 10,
                                     "length_yd": 12000.0, "waypoints": []})
        mk = lambda pen: World(copy.deepcopy(data), rc.merged({"faction": "alliance", "max_rounds": 12,  # noqa: E731
                                                            "transports": {"20": {"name": "Ship", "faction": "both"}},
                                                            "boat_penalty_s": pen}), [])
        s, e = pt("S", 1, 0, 290), pt("E", 0, 0, 0, kind="end")
        free = [x.kind for x in plan(mk({"20:0": 0}), s, e, estimate)]
        self.assertIn("boat", free, "the ship is quicker")
        land_ek = [x.kind for x in plan(mk({"20:3": 5000}), s, e, estimate)]
        self.assertNotIn("boat", land_ek, "landing at stop 3 is penalised: the flight")
        other = [x.kind for x in plan(mk({"20:0": 5000}), s, e, estimate)]
        self.assertIn("boat", other, "a penalty on landing at the other stop does not touch this way")
        inf = [x.kind for x in plan(mk({"20": float("inf")}), s, e, estimate)]
        self.assertIn("boat", inf, "inf ignored")

    def test_no_zero_length_walk(self):
        w = world()
        segs = plan(w, pt("S", 1, 0, 0), pt("E", 1, 5000, 0, kind="end"), estimate)
        self.assertEqual(["fly"], [s.kind for s in segs])       # start on Alpha, end on Beta

    def test_no_walk_through_a_dock(self):
        # the dock at (0, 300) would be a handy stopover between two walks: it may only be used to board
        w = world()
        no_direct = lambda a, b: None if {a.key, b.key} == {"S", "E"} else estimate(a, b)  # noqa: E731
        segs = plan(w, pt("S", 1, 0, 200), pt("E", 1, 0, 600, kind="end"), no_direct)
        kinds = [(s.kind, s.b.kind) for s in segs]
        for i, (k, to) in enumerate(kinds[:-1]):
            if k == "walk" and to == "dock":
                self.assertEqual("boat", kinds[i + 1][0], kinds)

    def test_no_walk_through_a_link_end(self):
        # 2026-12-12 11:35 Stormwind: S -> the tram entrance (14 yd) -> E was planned and walked into the instance
        from route.world import Edge
        w = world()
        ent = pt("l:9:a", 0, 0, 14, kind="link")
        far = pt("l:9:b", 0, 5000, 5000, kind="link")
        for p in (ent, far):
            w.places[p.key] = p
            w.by_map.setdefault(0, []).append(p.key)
        w.out.setdefault(ent.key, []).append(Edge("link", ent.key, far.key, 60.0, info={"link": "Tram", "type": "tram"}))
        # only via the entrance: S -> E direct is "impossible", every other place too (the flight node Delta)
        via = lambda a, b: estimate(a, b) if ent.key in (a.key, b.key) else None  # noqa: E731
        segs = plan(w, pt("S", 0, 0, 0), pt("E", 0, 0, 600, kind="end"), via)
        self.assertIsNone(segs, [(s.kind, s.b.key) for s in segs or []])   # S -> entrance -> E is no route
        ok = plan(w, pt("S", 0, 0, 0), pt("E", 0, 0, 600, kind="end"), estimate)
        self.assertEqual([("walk", "E")], [(s.kind, s.b.key) for s in ok])

    def test_no_ship_round_trip(self):
        # sailing there and straight back must not serve as a way to reach the dock "by ship" and walk on
        w = world()

        def only_from_dock(a, b):   # E can be walked to only from the dock, S only reaches the dock
            if b.key == "E" and a.kind != "dock" or a.key == "S" and b.kind != "dock":
                return None
            return estimate(a, b)
        segs = plan(w, pt("S", 1, 0, 200), pt("E", 1, 0, 600, kind="end"), only_from_dock)
        kinds = [s.kind for s in segs] if segs else []
        self.assertFalse(any(x == y == "boat" for x, y in zip(kinds, kinds[1:])), kinds)
        self.assertIsNone(segs)     # the only way left would be walk in, sail away and back, walk out

    def test_walk_chains_follow_what_is_known(self):
        # S and Alpha share one area, E is shown to be apart from S: walking S -> Alpha -> E must be refused too
        from route.verify import Components
        c = Components()
        c.join("S", "A")
        c.note("S", "E", {"state": "unreachable"})
        self.assertTrue(c.blocked("A", "E"))
        c.join("E", "F")
        self.assertTrue(c.blocked("A", "F"))
        self.assertFalse(c.blocked("A", "S"))
        c.note("Z", "D", {"state": "unreachable", "off_side": "b"})  # D is in the air: nobody walks there
        self.assertTrue(c.blocked("A", "D"))
        self.assertFalse(c.blocked("A", "Z"))


class VerifyTests(unittest.TestCase):
    def test_guessed_z_of_a_given_point(self):
        # (7246,-661) given with z 0, the ground there at z 34.8: path_plan stops 4 yd away on the flat
        end = pt("E", 1, 7246, -661, 0, kind="end")
        self.assertEqual("yes", reached(partial((7243.9, -664.7, 34.8)), end))
        self.assertEqual("no", reached(partial((7243.9, -664.7, 90.0)), end))      # another floor, not a guess
        self.assertEqual("no", reached(partial((7200.0, -664.7, 34.8)), end))      # stopped well short
        node = Place("f:9", "flight", "n", 1, 7246, -661, 0, 10)
        self.assertEqual("no", reached(partial((7243.9, -664.7, 34.8)), node))     # data points keep 3D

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


class ParallelTests(unittest.TestCase):
    def test_prober_runs_one_characters_calls_in_parallel(self):
        state = {"busy": 0, "peak": 0, "made": 0}
        lock = threading.Lock()

        class Slow:
            def __init__(self, server):
                with lock:
                    state["made"] += 1

            def call(self, tool, **args):
                with lock:
                    state["busy"] += 1
                    state["peak"] = max(state["peak"], state["busy"])
                time.sleep(0.1)
                with lock:
                    state["busy"] -= 1
                return {"status": "complete", "total_yd": 1.0}

        for limit, peak in ((4, 4), (2, 2)):
            state.update(busy=0, peak=0, made=0)
            pr = Prober({"Me": "srv"}, None, client_factory=Slow, sessions_per_member=limit)
            from route.verify import parallel
            t = time.perf_counter()
            parallel([lambda: pr.path_plan("Me", (0, 0, 0)) for _ in range(4)])
            took = time.perf_counter() - t
            self.assertEqual(peak, state["peak"])
            self.assertEqual(limit, state["made"])                # sessions are opened only as needed
            self.assertLess(took, 0.1 * 4 / peak + 0.08)
            parallel([lambda: pr.path_plan("Me", (0, 0, 0)) for _ in range(4)])
            self.assertEqual(limit, state["made"])                # and kept for the next calls
            self.assertEqual(8, pr.calls)

    def test_walks_of_one_plan_are_checked_together(self):
        # two walks (to Alpha, and from Beta to the end), nobody at either start: 4 path_plans, all at once
        pr = FakeProber({"Far": (1, (2000, 2000, 0))}, lambda n, p: complete(100.0), delay=0.1)
        svc = RouteService(rc.merged({**CFG, "parallel": 8}), data=copy.deepcopy(DATA), links=[], prober=pr,
                           cache=EdgeCache(None))
        t = time.perf_counter()
        out = svc.route({"from": "1:20,0,0", "to": "1:5020,0,0"})
        took = time.perf_counter() - t
        self.assertTrue(out["ok"], out)
        self.assertEqual(["walk", "fly", "walk"], [s["kind"] for s in out["segments"]])
        self.assertEqual(4, pr.calls)
        self.assertEqual(4, pr.peak)
        self.assertLess(took, 0.25)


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

    def test_walk_cost_uses_connectivity(self):
        svc = self.service(FakeProber({}, lambda n, p: complete()))
        kb = EdgeCache(None)
        s, a, e = pt("S", 1, 10, 0), pt("A", 1, 0, 0), pt("E", 1, 2500, 0)
        kb.put(s, a, {"state": "verified", "yd": 10.0})
        kb.put(s, e, {"state": "unreachable"})
        self.assertIsNone(svc.walk_cost(a, e, kb))                # A shares S's area, E is apart from it
        self.assertEqual("connected", svc.walk_cost(a, s, kb)[2])  # never planned A -> S, but known joined
        self.assertEqual("estimate", svc.walk_cost(a, pt("X", 1, 50, 0), kb)[2])

    def test_no_detour_on_foot_around_a_known_gap(self):
        # Me reaches nothing east of x=1000. After S -> E is shown impossible, a walk into E from any point of
        # Me's area (Alpha) is impossible as well: the last walk must start beyond the gap (Beta, after the flight)
        island = lambda n, p: partial((0, 0, 0)) if p[0] > 1000 else complete(math.dist((10, 0), p[:2]))  # noqa: E731
        pr = FakeProber({"Me": (1, (10, 0, 0))}, island)
        ans = self.service(pr).route({"from": "char:Me", "to": "1:4000,0,0"})
        self.assertTrue(ans["ok"], ans)
        into_e = [s for s in ans["segments"] if s["kind"] == "walk" and s["to"]["key"] == "E"]
        self.assertEqual(["f:2"], [s["from"]["key"] for s in into_e], ans)

    def test_truncated_walk_is_not_priced_by_its_first_part(self):
        # path_plan stops after 2000 yd of a far longer route: the walk must cost more than those 2000 yd
        def ans(n, p):
            return {"status": "truncated", "total_yd": 2000.0, "actual_end": {"x": 1500, "y": 0, "z": 0}}
        pr = FakeProber({"Me": (1, (0, 10, 0))}, ans)
        svc = self.service(pr)
        s, e = pt("S", 1, 0, 10, member="Me"), pt("E", 1, 4000, 0, kind="end")
        v = check_walk(pr, pr.positions(), s, e)
        self.assertEqual("likely", v["state"])
        yd = svc.walked_yd(v, s, e)
        self.assertGreater(yd, 2000 + 2500 * 1.2)                    # 2500 yd still to go from where it stopped

    def test_undecided_walk_is_not_asked_again_at_once(self):
        # nobody near the far end: path_plan cannot decide; a second request within RECENT_S makes no new calls
        far = lambda n, p: partial((0, 0, 0)) if p[0] > 1000 else complete(100.0)  # noqa: E731
        pr = FakeProber({"Me": (1, (0, 10, 0))}, far)
        svc = self.service(pr)
        q = {"from": "node:Beta", "to": "1:5000,300,0"}
        svc.route(q)
        before = pr.calls
        svc.route(q)
        self.assertEqual(before, pr.calls)
        svc.route({**q, "fresh": True})
        self.assertGreater(pr.calls, before)

    def test_point_outside_the_world_is_refused(self):
        svc = self.service(FakeProber({"Me": (1, (0, 0, 0))}, lambda n, p: complete()))
        out = svc.route({"from": "1:0,0,0", "to": "1:99999,99999,0", "verify": False})
        self.assertFalse(out["ok"], out)
        self.assertIn("超出地图范围", out["error"])
        data = copy.deepcopy(DATA)
        data["zone_bounds"] = [{"map_id": 1, "area_id": 7, "x_top": 6000, "x_bottom": -1000,
                                "y_left": 6000, "y_right": -1000}]
        svc2 = RouteService(CFG, data=data, links=[], prober=FakeProber({}, lambda n, p: complete()),
                            cache=EdgeCache(None))
        self.assertFalse(svc2.route({"from": "1:0,0,0", "to": "1:9000,0,0", "verify": False})["ok"])
        self.assertTrue(svc2.route({"from": "1:0,0,0", "to": "1:5000,0,0", "verify": False})["ok"])

    def test_failed_path_plan_is_reported_not_hidden(self):
        def down(n, p):
            raise RuntimeError("sidecar out of service")
        pr = FakeProber({"Me": (1, (0, 10, 0))}, down)
        svc = self.service(pr)
        out = svc.route({"from": "char:Me", "to": "1:2000,0,0"})
        self.assertTrue(out["ok"], out)
        self.assertGreater(out["verify_errors"], 0)
        self.assertTrue(any("调用失败" in w for w in out["warnings"]), out["warnings"])
        before = pr.calls
        svc.route({"from": "char:Me", "to": "1:2000,0,0"})
        self.assertGreater(pr.calls, before)                     # a failure is asked again, not remembered

    def test_end_cut_off_from_the_party_is_flagged(self):
        # Me reaches nothing east of 1000: the end is cut off, the route ends with an unchecked walk from Beta
        island = lambda n, p: partial((0, 0, 0)) if p[0] > 1000 else complete(100.0)  # noqa: E731
        pr = FakeProber({"Me": (1, (0, 10, 0))}, island)
        out = self.service(pr).route({"from": "char:Me", "to": "1:4000,0,0"})
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["end_unconfirmed"], out)
        self.assertTrue(any("终点从 Me" in w for w in out["warnings"]), out["warnings"])
        ok = FakeProber({"Me": (1, (0, 10, 0))}, lambda n, p: complete(100.0))
        self.assertFalse(self.service(ok).route({"from": "char:Me", "to": "1:500,0,0"})["end_unconfirmed"])

    def test_off_mesh_target_is_reported_at_once(self):
        def ans(n, p):
            if p[2] > 100:
                return {"status": "no_path", "total_yd": 0, "actual_end": {"x": p[0], "y": p[1], "z": 0}}
            return complete(10.0)
        pr = FakeProber({"Me": (1, (10, 0, 0))}, ans)
        out = self.service(pr).route({"from": "char:Me", "to": "1:50,0,600"})
        self.assertFalse(out["ok"], out)
        self.assertIn("终点", out["error"])
        self.assertEqual(1, pr.calls)

    def test_points_and_errors(self):
        pr = FakeProber({"Me": (1, (0, 0, 0))}, lambda n, p: complete())
        svc = self.service(pr)
        out = svc.route({"from": "node:alpha", "to": "kalimdor:5000,0,0", "verify": False})
        self.assertTrue(out["ok"], out)
        self.assertEqual(0, pr.calls)
        self.assertFalse(svc.route({"from": "node:nowhere", "to": "1:0,0,0", "verify": False})["ok"])
        self.assertFalse(svc.route({"from": "1:0,0", "to": "1:0,0,0", "verify": False})["ok"])
        self.assertFalse(svc.route({"from": "char:Nobody", "to": "1:0,0,0", "verify": False})["ok"])
        bad = svc.route({"from": "9999:1,2,3", "to": "1:0,0,0", "verify": False})
        self.assertIn("unknown map", bad.get("error", ""), bad)
        out = svc.route({"from": "node:Hordeville", "to": "1:0,0,0", "verify": False})  # not ours: still a place
        self.assertTrue(out["ok"], out)


IRONFORGE_CACHE = pathlib.Path(__file__).with_name("verify_cache_ironforge.json")  # 5 entries of the live cache
KNOWN = [2, 4, 5, 6, 7, 8, 12, 14, 16, 19, 26, 27, 28, 32, 33, 37]                  # before its 2026-12-11 clean-up
IF_FM = (-4821.78, -1155.44, 502.21)    # the Ironforge flight master, node 6
TRAM_CACHE = pathlib.Path(__file__).with_name("verify_cache_tram.json")  # the 11 entries of the 2026-12-11 03:14:36
                                        # backup (verify_cache.before-20261211-031436-deadfix.json) touching IF_TRAM
IF_TRAM = "0:-4840,-1330,508"           # their key of the Deeprun Tram's Ironforge end (longmove/links.json a, 0.55 yd)
LONGMOVE_LINKS = rc.ROOT / "longmove" / "links.json"


def no_path(end=None, yd=0.0):
    r = {"status": "no_path", "total_yd": yd}
    if end is not None:
        r["actual_end"] = {"x": end[0], "y": end[1], "z": end[2]}
    return r


class DeadPointTests(unittest.TestCase):
    """2026-12-11: node:Ironforge could not be planned from anywhere. A no_path that ended 0.5 yd from the flight
    master had marked it dead (not on walkable ground), and a dead point blocked every walk touching it
    (Supervisor msg_1a611ef148a4 b)."""

    def cache_copy(self, src=IRONFORGE_CACHE):
        d = tempfile.mkdtemp(prefix="route-test-")
        self.addCleanup(shutil.rmtree, d, True)
        p = pathlib.Path(d) / "verify_cache.json"
        shutil.copyfile(src, p)
        return EdgeCache(p)

    def live_service(self, cache):
        """The real data and config with longmove's links (as longmove.live.make_route builds it), path_plan unused."""
        cfg = rc.load()
        links = load_links(rc.path_of(cfg, "links")) + load_links(LONGMOVE_LINKS)
        self.assertIn("Deeprun Tram", [ln["name"] for ln in links])
        return RouteService(cfg, data=load_data(rc.path_of(cfg, "data")), links=links,
                            prober=FakeProber({}, lambda n, p: complete()), cache=cache)

    # 1. an end within the place's tolerance is not off
    def test_no_path_ending_on_the_point_is_not_off(self):
        node = Place("f:6", "flight", "Ironforge", 0, *IF_FM, 10)
        self.assertEqual("unknown", reached(no_path((-4821.78, -1155.44, 502.211), 1810.0), node))
        end = pt("E", 1, 100, 0, 0, kind="end")                              # tolerance 5
        self.assertEqual("unknown", reached(no_path((100, 3, 2)), end))
        self.assertEqual("off", reached(no_path((100, 0, 22.24)), end))      # the ground 22 yd above: off
        self.assertEqual("off", reached(no_path((100, 0, 5.5)), end))        # just outside the tolerance
        self.assertEqual("off", reached(no_path(), end))                     # no end at all

    def test_direct_check_ending_on_the_point_marks_nothing(self):
        pr = FakeProber({"Me": (1, (0, 0, 0))}, lambda n, p: no_path(p, 100.0))   # the straight line to the point
        v = check_walk(pr, pr.positions(), pt("S", 1, 0, 0, member="Me"), pt("E", 1, 100, 0, kind="end"))
        self.assertEqual("unknown", v["state"])
        self.assertNotIn("off_side", v)
        self.assertNotIn("off_mesh", v)
        svc = RouteService(CFG, data=copy.deepcopy(DATA), links=[], prober=pr, cache=EdgeCache(None))
        out = svc.route({"from": "char:Me", "to": "1:100,0,0"})
        self.assertTrue(out["ok"], out)                                      # not "终点 ... 不在可行走的地面上"
        self.assertEqual(set(), svc.cache.comp.dead)

    def test_probe_facts_ending_on_the_point_mark_nothing(self):
        # nobody at A: the nearest character plans to A (complete) and to B (no_path ending on B)
        ans = lambda n, p: no_path(p, 500.0) if p[0] > 50 else complete(30.0)  # noqa: E731
        pr = FakeProber({"Far": (1, (0, 30, 0))}, ans)
        v = check_walk(pr, pr.positions(), pt("A", 1, 0, 0), pt("B", 1, 100, 0, kind="end"))
        self.assertEqual("unknown", v["state"])
        self.assertNotIn("off_side", v)
        self.assertEqual(["verified"], [f[2]["state"] for f in v["facts"]])
        kb = EdgeCache(None)
        for x, y, f in v["facts"]:
            kb.put(x, y, f)
        self.assertEqual(set(), kb.comp.dead)

    def test_old_off_entry_ending_on_its_point_marks_nothing(self):
        c = Components()
        c.note("0:0,0,0", "0:100,0,0", {"state": "unreachable", "off_side": "b", "actual_end": [100.3, 0.2, -0.4]})
        c.note("0:0,0,0", "0:200,0,0", {"state": "unreachable", "off_side": "b", "actual_end": [200, 0, 22.24]})
        c.note("0:300,0,0", "0:0,0,0", {"state": "unreachable", "off_side": "a", "actual_end": [300, 0, 1.9]})
        c.note("0:400,0,0", "0:0,0,0", {"state": "unreachable", "off_side": "a", "actual_end": [400, 0, 2.1]})
        c.note("0:0,0,0", "0:500,0,0", {"state": "unreachable", "off_side": "b"})
        self.assertEqual({"0:200,0,0", "0:400,0,0", "0:500,0,0"}, c.dead)
        self.assertFalse(c.blocked("0:0,0,0", "0:100,0,0"))                 # nor apart: the entry says nothing

    def test_cached_off_entries_of_the_live_cache(self):
        ec = self.cache_copy()
        self.assertIn(IF_TRAM, ec.comp.dead)      # the bare cache, nothing protected: no actual_end to judge it by
        self.live_service(ec)
        self.assertEqual({"0:-4825,-1258,0",      # the ground 722.9 yd above
                          "0:-3500,-1950,80"},    # a real gap: the ground 22.2 yd above
                         ec.comp.dead)
        # spared by their actual_end: -4822,-1155,502 (0.54 yd), -4614,-919,501 (0.06 yd); as a link end: IF_TRAM
        # (no actual_end, ts 1796768205: the batch that misjudged the flight master)
        spot = Place("P", "probe", "Owentank", 0, -4928, 651, 249, 5)
        self.assertFalse(ec.blocked(spot, Place("f:6", "flight", "Ironforge", 0, *IF_FM, 10)))
        self.assertFalse(ec.blocked(spot, pt("T", 0, -4840.26, -1330.46, 508.17)))     # 0083aa9: blocked
        self.assertTrue(ec.blocked(spot, pt("X", 0, -3500, -1950, 80)))

    def test_ironforge_from_the_live_cache(self):
        cfg = rc.load()
        svc = RouteService(cfg, data=load_data(rc.path_of(cfg, "data")), links=[],
                           prober=FakeProber({}, lambda n, p: complete()), cache=self.cache_copy())
        out = svc.route({"from": "node:Menethil Harbor", "to": "node:Ironforge", "verify": False, "known": KNOWN})
        self.assertTrue(out["ok"], out)                                      # 038d18b: 没有找到路线
        self.assertEqual([("fly", "Menethil Harbor, Wetlands", 6)],
                         [(s["kind"], s["from"]["name"], s["info"]["node"]) for s in out["segments"]])
        self.assertEqual(104, out["total_s"])                                # 飞行 1分44秒

    # 2. flight nodes, docks and link ends are never dead
    def test_flight_nodes_and_docks_are_never_dead(self):
        off = {"state": "unreachable", "off_side": "b"}          # the old check's "off", no actual_end to judge by
        node = Place("f:6", "flight", "Ironforge", 0, *IF_FM, 10)
        dock = Place("d:20:3", "dock", "Ship", 0, 0, 300, 0, 40, exact=False)
        c = Components()
        c.note("0:-4928,651,249", "0:-4822,-1155,502", off)    # noted before the places are known
        c.protect([node, dock])
        c.note("0:0,0,0", "0:-4826,-1150,502", off)            # 6.9 yd from the node
        c.note("0:0,0,0", "0:-4832,-1155,502", off)            # 10.2 yd: outside its 10
        c.note("0:0,0,0", "0:-4822,-1155,472", off)            # 30 yd below it (a tunnel under the city)
        c.note("0:0,0,0", "0:0,339,0", off)                    # 39 yd from the dock
        c.note("0:0,0,0", "0:0,341,0", off)                    # 41 yd
        c.note("1:0,0,0", "1:0,300,0", off)                    # the dock's x, y on another map
        self.assertEqual({"0:-4832,-1155,502", "0:-4822,-1155,472", "0:0,341,0", "1:0,300,0"}, c.dead)
        ec = EdgeCache(None)
        ec.protect([node])
        ec.clear()                                             # cache --clear keeps the places safe
        ec.put(pt("P", 0, -4928, 651, 249), node, off)
        self.assertEqual(set(), ec.comp.dead)

    def test_the_service_keeps_every_node_and_dock_safe(self):
        kb = EdgeCache(None)
        off = {"state": "unreachable", "off_side": "b"}
        for x, y in ((0, 0), (100, 100), (0, 300), (2000, 0)):  # Alpha, Hordeville (horde), the ship's stop, nothing
            kb.put(pt("P", 1, 500, 500), pt("N", 1, x, y), off)
        svc = RouteService(CFG, data=copy.deepcopy(DATA), links=[], prober=FakeProber({}, lambda n, p: complete()),
                           cache=kb)
        self.assertEqual({"1:2000,0,0"}, svc.cache.comp.dead)
        out = svc.route({"from": "1:10,0,0", "to": "1:5000,0,0", "verify": False})
        self.assertEqual(["walk", "fly"], [s["kind"] for s in out["segments"]], out)   # 038d18b: one 4990 yd walk
        fresh = svc.knowledge(fresh=True)                      # --fresh: an empty cache, the same places safe
        self.assertIsNot(svc.cache, fresh)
        fresh.put(pt("P", 1, 500, 500), pt("N", 1, 0, 0), off)
        self.assertEqual(set(), fresh.comp.dead)

    def test_link_ends_are_never_dead(self):
        # review-route-dead-fix-20261211 medium 1: both ends of every link, whatever its faction, within its tolerance
        links = [{"name": "Lift", "type": "elevator", "faction": "alliance", "seconds": 20,
                  "a": {"map": 1, "x": 1000, "y": 0, "z": 0}, "b": {"map": 1, "x": 1000, "y": 0, "z": 90}},
                 {"name": "Portal", "type": "portal", "faction": "horde", "seconds": 5,
                  "a": {"map": 1, "x": 2000, "y": 2000, "z": 0}, "b": {"map": 0, "x": 2000, "y": 2000, "z": 0}},
                 {"name": "Tram", "type": "tram", "faction": "both", "seconds": 240, "both_ways": False,
                  "a": {"map": 0, "x": 3000, "y": 0, "z": 0, "tol": 3}, "b": {"map": 0, "x": 6000, "y": 0, "z": 0}}]
        off = {"state": "unreachable", "off_side": "b"}          # no actual_end to judge by
        kb = EdgeCache(None)
        for m, x, y, z in ((1, 1000, 0, 0), (1, 1000, 0, 90),    # the lift's two ends
                           (1, 1000, 7, 90), (1, 1009, 0, 0),    # 7 yd from its b end, 9 yd from its a end (tol 8)
                           (1, 2000, 2000, 0), (0, 2000, 2000, 0),   # the horde portal's ends, on two maps
                           (0, 3000, 0, 0), (0, 3002, 0, 0), (0, 3004, 0, 0),   # the tram's a end (its own tol 3)
                           (0, 6000, 0, 0)):                     # the end a one-way link arrives at
            kb.put(pt("P", m, 500, 500), pt("N", m, x, y, z), off)
        svc = RouteService(CFG, data=copy.deepcopy(DATA), links=links, prober=FakeProber({}, lambda n, p: complete()),
                           cache=kb)
        self.assertEqual({"1:1009,0,0", "0:3004,0,0"}, svc.cache.comp.dead)
        out = svc.route({"from": "0:3000,20,0", "to": "0:6000,20,0", "verify": False})
        self.assertEqual(["walk", "link", "walk"], [s["kind"] for s in out["segments"]], out)  # 0083aa9: one walk
        fresh = svc.knowledge(fresh=True)
        fresh.put(pt("P", 0, 500, 500), pt("N", 0, 6000, 0), off)
        self.assertEqual(set(), fresh.comp.dead)

    def test_tram_from_the_backup_cache(self):
        # the reviewer's probe: 20 yd from the Ironforge tram entrance to 20 yd from Stormwind's, knowing only the
        # Ironforge flight node. Two off_side entries without actual_end (ts 1796768205) left the entrance dead
        svc = self.live_service(self.cache_copy(TRAM_CACHE))
        self.assertEqual(set(), svc.cache.comp.dead)
        req = {"from": "0:-4835,-1310,502", "to": "0:-8340,530,96", "verify": False, "known": [6]}
        out = svc.route(req)
        self.assertTrue(out["ok"], out)
        self.assertEqual([("walk", 4), ("link", 240), ("walk", 3)],
                         [(s["kind"], round(s["seconds"])) for s in out["segments"]], out)
        self.assertEqual("Deeprun Tram", out["segments"][1]["info"]["link"])
        self.assertEqual(247, out["total_s"])                                # 步行 4 秒 + 地铁 240 秒 + 步行 3 秒
        out = svc.route({"from": "node:Ironforge", "to": "0:-8340,530,96", "verify": False, "known": [6]})
        self.assertEqual([("walk", "Ironforge, Dun Morogh", "Ironforge, Deeprun Tram entrance", "connected"),
                          ("link", "Ironforge, Deeprun Tram entrance", "Stormwind, Deeprun Tram entrance", None)],
                         [(s["kind"], s["from"]["name"], s["to"]["name"], s.get("basis")) for s in out["segments"]][:2])
        self.assertEqual(276, out["total_s"])            # the flight master -> the entrance: connected, 311.8 yd bound
        svc.cache.comp.dead.add(IF_TRAM)                 # the entrance dead, as at 0083aa9
        out = svc.route(req)
        self.assertEqual([("walk", 739)], [(s["kind"], round(s["seconds"])) for s in out["segments"]], out)
        self.assertEqual(739, out["total_s"])

    # 3. a 0 yd walk is never blocked
    def test_zero_yd_walk_is_never_blocked(self):
        ec = EdgeCache(None)        # no places protected: only the same-spot rule lets these through
        ec.put(pt("P", 1, 500, 0), pt("N", 1, 100, 0), {"state": "unreachable", "off_side": "b",
                                                         "actual_end": (100, 0, 30)})   # the ground 30 yd above
        self.assertEqual({"1:100,0,0"}, ec.comp.dead)
        here = pt("S", 1, 100, 0)
        self.assertFalse(ec.blocked(here, pt("X", 1, 100, 0)))                    # the same spot
        self.assertFalse(ec.blocked(pt("S", 1, 99.45, 0), pt("X", 1, 100.4, 0)))  # 0.95 yd, keys 99 and 100
        self.assertTrue(ec.blocked(pt("S", 1, 98.9, 0), here))                    # 1.1 yd: a step
        self.assertTrue(ec.blocked(pt("S", 1, 0, 0), here))
        self.assertTrue(ec.blocked(pt("S", 0, 100, 0), here))                     # another map

    def test_walk_onto_a_node_from_the_node_itself(self):
        # node:Alpha: the start is on the flight master, the walk onto f:1 is 0 yd. Alpha's point is dead in a cache
        # whose places nobody protected
        svc = RouteService(CFG, data=copy.deepcopy(DATA), links=[], prober=FakeProber({}, lambda n, p: complete()),
                           cache=EdgeCache(None))
        kb = EdgeCache(None)
        kb.put(pt("P", 1, 500, 0), pt("N", 1, 0, 0), {"state": "unreachable", "off_side": "b"})
        segs = plan(svc.world(), Place("S", "start", "Alpha", 1, 0, 0, 0, 10), pt("E", 1, 5000, 0, kind="end"),
                    lambda a, b: svc.walk_cost(a, b, kb))
        self.assertEqual(["fly"], [s.kind for s in segs or []])                  # 038d18b: no route


if __name__ == "__main__":
    unittest.main()
