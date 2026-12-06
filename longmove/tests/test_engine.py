"""longmove.engine.Walker against a small simulated party (no game, no files): python -m unittest discover -s
longmove/tests -t ."""
import math
import unittest

from longmove import config
from longmove.engine import Walker, node_ids

NAMES = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
RUN = 7.0


def d3(a, b):
    return math.dist(a[:3], b[:3])


def toward(p, q, step):
    d = d3(p, q)
    if d <= step:
        return list(q)
    return [p[i] + (q[i] - p[i]) * step / d for i in range(3)]


def line(a, b, every=50.0):
    n = max(1, int(d3(a, b) // every))
    return [{"x": a[0] + (b[0] - a[0]) * k / n, "y": a[1] + (b[1] - a[1]) * k / n, "z": a[2] + (b[2] - a[2]) * k / n}
            for k in range(n + 1)]


def walk_seg(n, frm, to, to_name="终点"):
    return {"n": n, "kind": "walk", "from": {"name": "起点", "pos": list(frm)}, "to": {"name": to_name, "pos": list(to)},
            "yd": round(d3(frm, to)), "seconds": round(d3(frm, to) / RUN), "check": {"state": "verified"}}


class World:
    """Five members on map 0; move_to walks at RUN yd/s, follow keeps 2 yd behind its target; flights land after
    flight_s seconds at the node's position."""

    def __init__(self, segments, start=(0.0, 0.0, 0.0)):
        self.now = 1000.0
        self.m = {n: {"id": IDS[n], "pos": [start[0] - 2.0 * i, start[1], start[2]], "map": 0, "life": "alive",
                      "combat": False, "attacked": False, "flying": False, "transport": False, "swimming": False,
                      "hp_pct": 100, "mana_pct": 100, "goal": None, "follow": None, "stuck": False, "land": None}
                  for i, n in enumerate(NAMES)}
        self.main, self.travel, self.retreat = "Owentank", "idle", False
        self.segments = segments
        self.calls, self.events = [], []
        self.path_plan = lambda member, target: {"status": "complete", "checkpoints": line(self.m[member]["pos"], target),
                                                 "actual_end": dict(zip("xyz", target))}
        self.fms = []
        self.known = {n: {4} for n in NAMES}
        self.flight_s = 20
        self.landing = None
        self.plan_reqs = []

    # deps
    def clock(self):
        return self.now

    def view(self):
        return {"ts": self.now, "main": self.main, "travel": self.travel, "retreat": self.retreat,
                "members": {n: {k: (list(v) if isinstance(v, list) else v) for k, v in m.items()
                                if k not in ("goal", "follow", "stuck", "land")} for n, m in self.m.items()}}

    def plan(self, req):
        self.plan_reqs.append(req)
        return {"ok": True, "segments": self.segments, "total_s": 60, "warnings": []}

    def flight_masters(self, member):
        return list(self.fms)

    def log(self, e):
        self.events.append(e)

    def call(self, member, tool, **a):
        self.calls.append((self.now, member, tool, a))
        m = self.m[member]
        if tool == "move_to":
            m["goal"], m["follow"] = [a["x"], a["y"], a["z"]], None
            return "OK queued moveto"
        if tool == "follow":
            m["follow"], m["goal"] = next(n for n in NAMES if IDS[n] == a["target"]), None
            return {"ok": True}
        if tool == "path_plan":
            return self.path_plan(member, [a["x"], a["y"], a["z"]])
        if tool == "flight_map":
            return {"destinations": [{"node": k, "name": f"node {k}", "cost": 50} for k in sorted(self.known[member])]}
        if tool == "fly":
            m["flying"], m["land"], m["goal"], m["follow"] = True, self.now + self.flight_s, None, None
            return "OK"
        raise AssertionError(f"unexpected tool {tool}")

    # time
    def advance(self, dt=1.0):
        self.now += dt
        for n, m in self.m.items():
            if m["flying"]:
                if self.now >= m["land"]:
                    m["flying"], m["pos"] = False, list(self.landing)
                continue
            if m["stuck"]:
                continue
            if m["goal"]:
                m["pos"] = toward(m["pos"], m["goal"], RUN * dt)
                if d3(m["pos"], m["goal"]) < 0.5:
                    m["goal"] = None
            elif m["follow"]:
                t = self.m[m["follow"]]["pos"]
                if d3(m["pos"], t) > 2.0:
                    m["pos"] = toward(m["pos"], t, min(RUN * dt, d3(m["pos"], t) - 2.0))

    def run(self, w, ticks, each=None):
        for _ in range(ticks):
            w.tick()
            if each:
                each(self)
            if w.phase != "moving":
                return
            self.advance()

    def sent(self, tool=None, member=None, since=None):
        return [c for c in self.calls if (tool is None or c[2] == tool) and (member is None or c[1] == member)
                and (since is None or c[0] >= since)]


def walker(world, **over):
    cfg = dict(config.DEFAULTS, **over)
    return Walker(world, cfg)


class Walking(unittest.TestCase):
    def test_a_long_walk_arrives_in_short_steps_with_everyone_following(self):
        end = (400.0, 0.0, 0.0)
        wd = World([walk_seg(1, (0, 0, 0), end)])
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        steps = wd.sent("move_to", "Owentank")
        self.assertGreater(len(steps), 5, "a 400 yd walk in 40 yd steps")
        for t, _, _, a in steps:
            self.assertTrue(all(a[k] == round(a[k], 2) for k in "xyz"))
        self.assertTrue(all(wd.sent("follow", n) for n in NAMES[1:]), "the other four follow the main")
        for n in NAMES[1:]:
            self.assertLess(d3(wd.m[n]["pos"], end), 30.0, n)   # within group_yd: the main never ran away from them
        per_tick = {}
        for t, mem, *_ in wd.calls:
            per_tick[(t, mem)] = per_tick.get((t, mem), 0) + 1
        self.assertLessEqual(max(per_tick.values()), 2, "at most a path_plan and a move_to for one member a tick")

    def test_each_step_is_at_most_step_yd_ahead_of_the_main(self):
        wd = World([walk_seg(1, (0, 0, 0), (300.0, 0.0, 0.0))])
        w = walker(wd)
        positions = []
        orig = wd.call

        def spy(member, tool, **a):
            if member == "Owentank" and tool == "move_to":
                positions.append((list(wd.m["Owentank"]["pos"]), [a["x"], a["y"], a["z"]]))
            return orig(member, tool, **a)
        wd.call = spy
        w.start("0:300,0,0")
        wd.run(w, 80)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(all(d3(at, to) <= 40.5 for at, to in positions), positions[:5])

    def test_swimming_steps_are_short(self):
        wd = World([walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0))])
        for m in wd.m.values():
            m["swimming"] = True
        w = walker(wd)
        w.start("0:100,0,0")
        w.tick()
        step = wd.sent("move_to", "Owentank")[0][3]
        self.assertLessEqual(d3(wd.m["Owentank"]["pos"], [step["x"], step["y"], step["z"]]), 8.01)

    def test_a_truncated_plan_is_walked_to_its_end_then_planned_again(self):
        end = [600.0, 0.0, 0.0]
        wd = World([walk_seg(1, (0, 0, 0), end)])

        def plan(member, target):
            p = wd.m[member]["pos"]
            if d3(p, target) > 300:
                mid = [p[0] + 250, 0.0, 0.0]
                return {"status": "truncated", "checkpoints": line(p, mid), "actual_end": dict(zip("xyz", mid))}
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        w = walker(wd)
        w.start("0:600,0,0")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertGreaterEqual(len(wd.sent("path_plan")), 2)

    def test_a_partial_plan_short_of_the_end_walks_there_and_hands_back(self):
        wd = World([walk_seg(1, (0, 0, 0), (200.0, 0.0, 0.0))])
        wd.path_plan = lambda member, target: {"status": "partial", "checkpoints": line(wd.m[member]["pos"], [120, 0, 0]),
                                               "actual_end": {"x": 120.0, "y": 0.0, "z": 0.0}}
        w = walker(wd)
        w.start("0:200,0,0")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("交回", w.why)
        self.assertLess(d3(wd.m["Owentank"]["pos"], [120, 0, 0]), 7.0, "it walked as far as the plan went")

    def test_no_path_stops_at_once(self):
        wd = World([walk_seg(1, (0, 0, 0), (200.0, 0.0, 0.0))])
        wd.path_plan = lambda member, target: {"status": "no_path", "checkpoints": []}
        w = walker(wd)
        w.start("0:200,0,0")
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertIn("no_path", w.why)
        self.assertFalse(wd.sent("move_to"))


class Pauses(unittest.TestCase):
    def test_a_fight_stops_the_main_and_the_walk_goes_on_after_the_fight_and_a_rest(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        t_fight = wd.now
        w.tick()
        halt = wd.sent("move_to", "Owentank", since=t_fight)
        self.assertEqual(len(halt), 1, "the main is stopped once where it stands")
        self.assertLess(d3([halt[0][3][k] for k in "xyz"], wd.m["Owentank"]["pos"]), 0.01)
        self.assertEqual(w.wait[0], "fight")
        for _ in range(8):
            wd.advance()
            w.tick()
        self.assertEqual(len(wd.sent("move_to", "Owentank", since=t_fight)), 1, "no step while the party fights")
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.m["Owenheal"]["mana_pct"] = 20
        t_calm = wd.now
        for _ in range(6):
            wd.advance()
            w.tick()
        self.assertEqual(w.wait[0], "rest", "the healer is low: rest")
        self.assertFalse(wd.sent("move_to", "Owentank", since=t_calm + 0.5))
        wd.m["Owenheal"]["mana_pct"] = 80
        wd.advance()
        w.tick()
        self.assertIsNone(w.wait)
        self.assertTrue(wd.sent("path_plan", since=wd.now), "planned again from where it stands")
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_in_a_travel_hold_the_walk_goes_on(self):
        """User rule 赶路不还手: attacked while travelling, module 2 holds fire and the party runs on."""
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 6)
        wd.m["Owenfrost"]["attacked"], wd.travel = True, "hold"
        before = len(wd.sent("move_to", "Owentank"))
        wd.run(w, 20)
        self.assertIsNone(w.wait)
        self.assertGreater(len(wd.sent("move_to", "Owentank")), before)

    def test_a_hit_while_module_2_still_says_travelling_waits_for_its_verdict(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 6)
        wd.m["Owenfrost"]["attacked"], wd.travel = True, "travelling"
        w.tick()
        self.assertIsNone(w.wait, "no pause in the first round: module 2 may call it a hold")
        wd.advance()
        wd.travel = "hold"
        w.tick()
        self.assertIsNone(w.wait)
        wd.travel = "travelling"
        for _ in range(3):
            wd.advance()
            w.tick()
        self.assertEqual(w.wait[0], "fight", "still no hold after the grace: a fight")

    def test_the_big_retreat_pauses_the_walk(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 4)
        wd.retreat = True
        n = len(wd.sent("move_to", "Owentank"))
        for _ in range(5):
            wd.advance()
            w.tick()
        self.assertEqual(w.wait[0], "retreat")
        self.assertEqual(len(wd.sent("move_to", "Owentank")), n, "the retreat walks the party, not the long move")


class Stops(unittest.TestCase):
    def test_the_main_waits_for_a_straggler_then_stops(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        wd.m["Owenblade"]["stuck"] = True
        w = walker(wd, straggle_max_s=10.0)
        w.start("0:400,0,0")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenblade", w.why)
        self.assertLess(wd.m["Owentank"]["pos"][0], 80.0, "the main did not run on without him")

    def test_a_stuck_main_plans_again_then_stops(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        wd.m["Owentank"]["stuck"] = True
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("卡住", w.why)
        self.assertGreaterEqual(len(wd.sent("path_plan")), 3, "each strike plans again")

    def test_a_dead_member_stops_the_move(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 3)
        wd.m["Owenheal"]["life"] = "dead"
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenheal", w.why)

    def test_a_boat_segment_hands_back(self):
        wd = World([walk_seg(1, (0, 0, 0), (50.0, 0.0, 0.0), "码头"),
                    {"n": 2, "kind": "boat", "from": {"name": "码头"}, "to": {"name": "对岸"}, "how": "board_transport"}])
        w = walker(wd)
        w.start("0:50,0,0")
        wd.run(w, 40)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("坐船", w.why)

    def test_stop_request_halts_the_main(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 5)
        t = wd.now
        w.stop()
        self.assertEqual(w.phase, "stopped")
        last = wd.sent("move_to", "Owentank", since=t)[-1][3]
        self.assertLess(d3([last[k] for k in "xyz"], wd.m["Owentank"]["pos"]), 0.01)

    def test_start_is_refused_in_an_instance_and_while_moving(self):
        wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
        wd.m["Owentank"]["map"] = 48
        w = walker(wd)
        self.assertFalse(w.start("0:400,0,0")["ok"])
        wd.m["Owentank"]["map"] = 0
        self.assertTrue(w.start("0:400,0,0")["ok"])
        self.assertFalse(w.start("0:400,0,0")["ok"])


class Flying(unittest.TestCase):
    def flight_world(self, known_by_all=True):
        node_pos = (60.0, 0.0, 0.0)
        land = (5000.0, 100.0, 10.0)
        wd = World([walk_seg(1, (0, 0, 0), node_pos, "Menethil"),
                    {"n": 2, "kind": "fly", "from": {"name": "Menethil", "pos": list(node_pos)},
                     "to": {"name": "Ironforge", "pos": list(land)}, "info": {"path": 7, "node": 4}, "seconds": 90},
                    walk_seg(3, land, (5100.0, 100.0, 10.0))])
        wd.fms = [{"id": "17370000000000000001", "pos": [62.0, 1.0, 0.0], "name": "Shellei Brondir"}]
        wd.landing = land
        if not known_by_all:
            wd.known["Owenblade"] = {2}
        return wd

    def test_walk_to_the_flight_master_fly_all_five_land_and_walk_on(self):
        wd = self.flight_world()
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({c[1] for c in wd.sent("flight_map")}, set(NAMES))
        flies = wd.sent("fly")
        self.assertEqual({c[1] for c in flies}, set(NAMES))
        self.assertTrue(all(c[3] == {"target": "17370000000000000001", "destination": 4} for c in flies))
        for n in NAMES:
            self.assertLess(d3(wd.m[n]["pos"], (5100.0, 100.0, 10.0)), 30.0, n)

    def test_nobody_flies_when_one_member_cannot_fly_there(self):
        wd = self.flight_world(known_by_all=False)
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenblade", w.why)
        self.assertFalse(wd.sent("fly"), "the party is not split")

    def test_no_flight_master_in_sight_stops(self):
        wd = self.flight_world()
        wd.fms = []
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("飞行管理员", w.why)


class Parsing(unittest.TestCase):
    def test_node_ids_from_a_flight_map_answer(self):
        self.assertEqual(node_ids({"current": "Menethil", "destinations": [{"node": 4, "name": "Ironforge"},
                                                                           {"node": 6, "cost": 100}]}), {4, 6})
        self.assertEqual(node_ids([{"id": 2}, {"node_id": 9}, {"id": "x"}]), {2, 9})

    def test_config_bad_values_keep_the_defaults(self):
        import json
        import tempfile
        from pathlib import Path
        p = Path(tempfile.mkdtemp()) / "c.json"
        p.write_text(json.dumps({"step_yd": -3, "port": 9000, "nope": 1, "healer": ""}), encoding="utf-8")
        cfg, bad = config.load(p)
        self.assertEqual((cfg["step_yd"], cfg["port"], cfg["healer"]), (40.0, 9000, "Owenheal"))
        self.assertEqual(len(bad), 3)


if __name__ == "__main__":
    unittest.main()
