"""Offline tests of module 2 (common/). Run from the project root:
    python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from collector import snapshot
from common import config, indicators, lead, pipeline, runner, trail

ORDER = ["Owentank", "Owenlight", "Owenblade"]
NAMES = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]
IDS = dict(zip(NAMES, ["2136", "2135", "2137", "2138", "2139"]))


def member(name, alive=True, ok=True, pos=(0.0, 0.0, 0.0), map_=0, life=None, combat=False, attackers=()):
    """A member the way the collector writes it."""
    if not ok:
        return {"server": "wow_x", "id": IDS[name], "ok": False, "error": "timeout", "pos": None, "hp": None,
                "power": None, "alive": None, "life": None, "combat": None, "attacked": None, "attackers": [], "map": None}
    att = [{"id": a, "name": "Mob", "seen": True} for a in attackers]
    return {"server": "wow_x", "id": IDS[name], "ok": True, "error": None, "pos": list(pos), "map": map_,
            "hp": {"cur": 50 if alive else 0, "max": 100, "pct": 50 if alive else 0},
            "power": {"type": "mana", "cur": 30, "max": 100, "pct": 30}, "alive": alive,
            "life": life or ("alive" if alive else "dead"), "combat": combat, "attacked": bool(att), "attackers": att}


def record(seq, ts, poll_s=2, mobs=(), **over):
    ms = {n: member(n) for n in NAMES}
    ms.update(over)
    return {"schema": 1, "seq": seq, "ts": ts, "pid": 1, "poll_s": poll_s, "members": ms, "mobs": list(mobs)}


def cfg(**over):
    return {**config.defaults(), **over}


class Indicators(unittest.TestCase):
    def test_member_states_and_fields(self):
        ind = indicators.compute(record(1, 0, Owentank=member("Owentank", alive=False, life="ghost"),
                                        Owenlight=member("Owenlight", alive=False),
                                        Owenblade=member("Owenblade", ok=False),
                                        Owenheal=member("Owenheal", combat=True, attackers=["m1", "m2"])))
        m = ind["members"]
        self.assertEqual([m[n]["state"] for n in NAMES], ["ghost", "dead", "alive", "alive", "unreadable"])
        self.assertEqual(m["Owenheal"], {"state": "alive", "id": "2137", "hp_pct": 50, "power_type": "mana",
                                         "power_pct": 30, "combat": True, "attacked": True, "attackers": 2,
                                         "pos": [0.0, 0.0, 0.0], "map": 0, "flying": False,
                                         "transport": False})
        self.assertEqual((m["Owenblade"]["hp_pct"], m["Owenblade"]["pos"], m["Owenblade"]["attacked"]), (None, None, None))

    def test_party(self):
        mobs = [{"id": "a", "reaction": "hostile"}, {"id": "b", "reaction": "hostile"}, {"id": "c", "reaction": "neutral"}]
        ind = indicators.compute(record(1, 0, mobs=mobs,
                                        Owenheal=member("Owenheal", attackers=["m1", "m2"]),
                                        Owenfrost=member("Owenfrost", attackers=["m2"]),
                                        Owentank=member("Owentank", alive=False),
                                        Owenblade=member("Owenblade", ok=False)))
        p = ind["party"]
        self.assertEqual((p["alive"], p["dead"], p["unreadable"]),
                         (["Owenlight", "Owenheal", "Owenfrost"], ["Owentank"], ["Owenblade"]))
        self.assertEqual((p["combat"], p["attacked"], p["attackers"]), (True, ["Owenheal", "Owenfrost"], 2))
        self.assertEqual((p["mobs_hostile"], p["mobs_neutral"]), (2, 1))

    def test_quiet_party(self):
        p = indicators.compute(record(1, 0))["party"]
        self.assertEqual((p["combat"], p["attacked"], p["attackers"]), (False, [], 0))
        self.assertTrue(indicators.compute(record(1, 0, Owenheal=member("Owenheal", combat=True)))["party"]["combat"])


class Main(unittest.TestCase):
    def pick(self, rec, last_alive=None, now=100.0, hold_s=6.0):
        st = lead.lead_states(indicators.compute(rec)["members"], ORDER, last_alive or {}, now, hold_s)
        return lead.pick_main(st), st

    def test_chain(self):
        self.assertEqual(self.pick(record(1, 0))[0], "Owentank")
        dead = {n: member(n, alive=False) for n in ORDER}
        self.assertEqual(self.pick(record(1, 0, Owentank=dead["Owentank"]))[0], "Owenlight")
        self.assertEqual(self.pick(record(1, 0, Owentank=dead["Owentank"], Owenlight=dead["Owenlight"]))[0], "Owenblade")
        main, st = self.pick(record(1, 0, **dead))
        self.assertIsNone(main)  # all three dead: no main, even with the healer and mage alive
        self.assertEqual([s["state"] for s in st], ["dead", "dead", "dead"])

    def test_ghost_is_dead(self):
        self.assertEqual(self.pick(record(1, 0, Owentank=member("Owentank", alive=False, life="ghost")))[0], "Owenlight")

    def test_a_failed_read_holds_for_a_while(self):
        rec = record(1, 0, Owentank=member("Owentank", ok=False))
        main, st = self.pick(rec, {"Owentank": 96.0}, now=100.0)
        self.assertEqual((main, st[0]["state"]), ("Owentank", "unreadable"))
        self.assertEqual(self.pick(rec, {"Owentank": 90.0}, now=100.0)[0], "Owenlight")  # unreadable too long
        self.assertEqual(self.pick(rec, {}, now=100.0)[0], "Owenlight")                 # never seen alive

    def test_missing_member(self):
        rec = record(1, 0)
        del rec["members"]["Owentank"]
        main, st = self.pick(rec)
        self.assertEqual((main, st[0]["state"]), ("Owenlight", "missing"))


class Queue(unittest.TestCase):
    def line(self, xs, **kw):
        q = trail.Trail(**kw)
        for i, x in enumerate(xs):
            q.add([x, 0, 0], t=i, map_=0)
        return q

    def test_records_and_skips_repeats(self):
        q = trail.Trail(same_yd=2)
        self.assertTrue(q.add([0, 0, 0], 1, 0))
        self.assertFalse(q.add([0, 0, 0], 2, 0))      # the same coordinate
        self.assertFalse(q.add([1.5, 0, 0], 3, 0))    # within 2 yd of the most recent one
        self.assertTrue(q.is_repeat([2.0, 0, 0], 0))
        self.assertTrue(q.add([2.5, 0, 0], 4, 0))
        self.assertTrue(q.add([0, 0, 0], 5, 0))       # back where it was: a repeat of an older point is still new
        self.assertTrue(q.add([0, 0, 0], 6, 36))      # same numbers on another map: not a repeat
        self.assertEqual(len(q), 4)
        self.assertFalse(q.add(None, 7, 0))

    def test_same_yd_zero_means_identical_only(self):
        q = trail.Trail(same_yd=0)
        q.add([0, 0, 0])
        self.assertFalse(q.add([0, 0, 0]))
        self.assertTrue(q.add([0.1, 0, 0]))

    def test_keeps_the_most_recent_max_points(self):
        q = self.line([i * 5.0 for i in range(10)], max_points=4)
        self.assertEqual([p["pos"][0] for p in q.points], [30.0, 35.0, 40.0, 45.0])  # oldest first
        q.resize(2)
        self.assertEqual([p["pos"][0] for p in q.points], [40.0, 45.0])

    def test_nth(self):
        q = self.line([0, 10, 20])
        self.assertEqual(q.nth(1), {"t": 2, "pos": [20, 0, 0], "map": 0})
        self.assertEqual(q.nth(3)["pos"], [0, 0, 0])
        self.assertIsNone(q.nth(4))
        self.assertIsNone(q.nth(0))
        self.assertEqual(q.nth()["pos"], [20, 0, 0])

    def test_back_first_point_far_enough(self):
        q = self.line([0, 10, 20, 30, 40])
        got = q.back([41, 0, 0], 25)
        self.assertEqual((got["pos"], got["n"], got["distance_yd"], got["enough"]), ([10, 0, 0], 4, 31.0, True))
        self.assertEqual(q.back([41, 0, 0], 31)["pos"], [10, 0, 0])
        self.assertEqual(q.back([41, 0, 0], 1)["pos"], [40, 0, 0])

    def test_back_straight_line_on_a_bend(self):
        q = trail.Trail()
        for i, p in enumerate([[0, 30, 0], [0, 20, 0], [0, 10, 0], [0, 0, 0], [10, 0, 0], [20, 0, 0]]):
            q.add(p, i, 0)
        got = q.back([20, 0, 0], 25)  # 25 yd straight from here: past the corner
        self.assertEqual((got["pos"], got["distance_yd"]), ([0, 20, 0], 28.3))  # (0, 10) is only 22.4 yd away

    def test_back_queue_too_short_gives_the_farthest(self):
        q = self.line([0, 10, 20])
        got = q.back([20, 0, 0], 50)
        self.assertEqual((got["pos"], got["enough"], got["distance_yd"]), ([0, 0, 0], False, 20.0))

    def test_back_stops_at_a_break(self):
        q = self.line([0, 10, 500, 510])  # a teleport between 10 and 500
        got = q.back([512, 0, 0], 30)
        self.assertEqual((got["pos"], got["enough"]), ([500, 0, 0], False))
        q2 = self.line([0, 10, 20])
        q2.add([25, 0, 0], 9, map_=36)    # another map
        self.assertEqual(q2.back([25, 0, 0], 10, map_=36)["enough"], False)

    def test_back_needs_pos_on_the_path(self):
        q = self.line([0, 10, 20])
        self.assertIsNone(q.back([500, 0, 0], 10))           # far from the most recent coordinate
        self.assertIsNone(q.back([20, 0, 0], 10, map_=36))   # on another map
        self.assertIsNone(q.back([20, 0, 0], 0))
        self.assertIsNone(trail.Trail().back([0, 0, 0], 10))

    def test_round_trip_through_a_guard_file(self):
        q = self.line([0, 10, 20], same_yd=3, max_points=50, jump_yd=40)
        info = {"trail_settings": {"same_yd": 3, "max_points": 50, "jump_yd": 40}, "trail": q.to_json()}
        q2 = trail.of(json.loads(json.dumps(info)))
        self.assertEqual((list(q2.points), q2.same_yd, q2.jump_yd, q2.points.maxlen), (list(q.points), 3.0, 40.0, 50))
        self.assertEqual(len(trail.of({})), 0)


class Config(unittest.TestCase):
    def test_parse(self):
        c = config.parse({})
        self.assertEqual(c, {"lead_order": ORDER, "main_hold_s": 6.0, "hp_rate_window_s": 4.0, "trail_same_yd": 2.0,
                             "trail_max_points": 100, "trail_jump_yd": 60.0, "travel_hold_hp_pct": 50.0,
                             "travel_max_attackers": 3, "travel_hold_in_instances": 0})
        c2 = config.parse({"lead_order": ["Owenlight"], "trail_max_points": 1.6, "trail_same_yd": "x"}, c)
        self.assertEqual((c2["lead_order"], c2["trail_max_points"], c2["trail_same_yd"]), (["Owenlight"], 2, 2.0))
        self.assertEqual(config.parse({"lead_order": ["A", "A"]}, c)["lead_order"], ORDER)  # bad list ignored
        self.assertEqual(config.load(config.CONFIG), c)


class Pipeline(unittest.TestCase):
    def test_one_output_per_guard(self):
        p = pipeline.Pipeline(cfg())
        mobs = [{"id": "a", "name": "Boar", "reaction": "neutral", "pos": [1, 0, 0]}]
        rec = record(7, 1000.0, mobs=mobs, Owenheal=member("Owenheal", pos=(5, 5, 0)))
        out = p.process(rec, 1000.1)["outputs"]
        self.assertEqual(list(out), NAMES)
        heal = out["Owenheal"]
        self.assertEqual(heal["self"], "Owenheal")
        self.assertEqual(heal["trail"]["points"], [{"t": 1000.0, "pos": [5, 5, 0], "map": 0}])  # its own trail
        self.assertEqual(heal["main"], {"name": "Owentank", "id": "2136", "pos": [0.0, 0.0, 0.0], "since": 1000.0})
        self.assertEqual(heal["source"]["seq"], 7)
        self.assertEqual(heal["collected"]["mobs"], mobs)                    # the collected data as is
        self.assertEqual(heal["collected"]["members"], rec["members"])
        self.assertEqual(set(heal["indicators"]["members"]), set(NAMES))
        self.assertEqual({o["seq"] for o in out.values()}, {1})             # the five are one round
        for o in out.values():
            self.assertEqual({k: v for k, v in o.items() if k not in ("self", "trail", "party_trails")},
                             {k: v for k, v in heal.items() if k not in ("self", "trail", "party_trails")})
        # the other members' trails (real points for decide/trees/realspots.py), not its own
        self.assertEqual(set(heal["party_trails"]), set(NAMES) - {"Owenheal"})
        self.assertEqual(out["Owentank"]["party_trails"]["Owenheal"], heal["trail"]["points"])

    def test_main_change_and_trails_follow_the_stages(self):
        p = pipeline.Pipeline(cfg())
        self.assertEqual(p.process(record(1, 1000.0), 1000.0)["main_change"]["main"], "Owentank")
        self.assertIsNone(p.process(record(2, 1002.0), 1002.0)["main_change"])
        res = p.process(record(3, 1004.0, Owentank=member("Owentank", alive=False, pos=(30, 0, 0))), 1004.0)
        self.assertEqual({k: res["main_change"][k] for k in ("main", "was", "why")},
                         {"main": "Owenlight", "was": "Owentank", "why": "Owentank dead"})
        self.assertEqual([x["pos"] for x in res["outputs"]["Owentank"]["trail"]["points"]], [[0.0, 0.0, 0.0]])  # dead: not recorded

    def test_no_trail_points_while_the_server_carries_it(self):
        """A flight path or a ship / tram / elevator is no walked ground (user 2026-12-04 "真实的点位是走过的")."""
        p = pipeline.Pipeline(cfg())
        p.process(record(1, 1000.0, Owenheal=member("Owenheal", pos=(0, 0, 0))), 1000.0)
        p.process(record(2, 1001.0, Owenheal=dict(member("Owenheal", pos=(50, 0, 0)), transport=True)), 1001.0)
        p.process(record(3, 1002.0, Owenheal=dict(member("Owenheal", pos=(90, 0, 0)), flying=True)), 1002.0)
        out = p.process(record(4, 1003.0, Owenheal=member("Owenheal", pos=(200, 0, 0))), 1003.0)["outputs"]
        self.assertEqual([x["pos"][0] for x in out["Owenheal"]["trail"]["points"]], [0, 200])

    def test_hold_is_seconds_not_poll_periods(self):
        for poll in (2, 60):  # the collector's period does not change it
            p = pipeline.Pipeline(cfg())
            p.process(record(1, 1000.0, poll_s=poll), 1000.0)
            out = p.process(record(2, 1005.0, poll_s=poll, Owentank=member("Owentank", ok=False)), 1005.0)["outputs"]
            self.assertEqual(out["Owenheal"]["main"]["name"], "Owentank")
            out = p.process(record(3, 1007.0, poll_s=poll, Owentank=member("Owentank", ok=False)), 1007.0)["outputs"]
            self.assertEqual(out["Owenheal"]["main"]["name"], "Owenlight")

    def test_queues_follow_the_members(self):
        p = pipeline.Pipeline(cfg())
        for i in range(5):
            p.process(record(i + 1, 1000.0 + 2 * i, Owenheal=member("Owenheal", pos=(i * 10.0, 0, 0))), 0)
        out = p.process(record(6, 1010.0, Owenheal=member("Owenheal", pos=(41.0, 0, 0))), 0)["outputs"]
        self.assertEqual([x["pos"][0] for x in out["Owenheal"]["trail"]["points"]], [0.0, 10.0, 20.0, 30.0, 40.0])
        self.assertEqual(len(out["Owentank"]["trail"]["points"]), 1)  # standing still: one point
        self.assertEqual(trail.of(out["Owenheal"]).back([41.0, 0, 0], 30)["pos"], [10.0, 0, 0])

    def test_no_main(self):
        dead = {n: member(n, alive=False) for n in ORDER}
        out = pipeline.Pipeline(cfg()).process(record(1, 0, **dead), 0)["outputs"]
        self.assertIsNone(out["Owenheal"]["main"])

    def test_hp_loss_per_second_over_4_s_drops_only(self):
        p = pipeline.Pipeline(cfg())

        def at(ts, pct):
            m = member("Owentank")
            m["hp"]["pct"] = pct
            out = p.process(record(int(ts), ts, Owentank=m), ts)["outputs"]["Owenheal"]
            return out["indicators"]["members"]["Owentank"]["hp_loss_per_s"]

        self.assertEqual(at(1000.0, 100), 0.0)        # one reading: no rate yet
        self.assertEqual(at(1001.0, 90), 10.0)
        self.assertEqual(at(1002.0, 95), 5.0)         # healed 5: does not offset the 10 lost (10 over 2 s)
        self.assertEqual(at(1003.0, 80), 8.3)         # 10 + 15 over 3 s
        self.assertEqual(at(1004.0, 80), 6.2)         # 25 over 4 s
        self.assertEqual(at(1005.0, 80), 3.8)         # the 100 -> 90 drop left the window: 15 over 4 s
        self.assertEqual(at(1010.0, 80), 0.0)         # all older than 4 s: one reading again


class Loop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.snap = self.tmp / "snapshot.json"
        self.out = self.tmp / "guards"
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({}), encoding="utf-8")
        self.now = [1000.0]
        self.c = runner.Common(self.cfg, self.snap, self.out, self.tmp / "logs", clock=lambda: self.now[0],
                               sleep=lambda s: None, out=lambda s: None)

    def put(self, rec):
        snapshot.write(rec, self.snap)

    def test_writes_one_file_per_guard(self):
        self.put(record(1, 1000.0))
        outputs = self.c.step(self.c.new_record())
        for name in NAMES:
            got = snapshot.read(runner.guard_file(name, self.out))
            self.assertEqual((got["self"], got["source"]["seq"], got["main"]["name"]), (name, 1, "Owentank"))
        self.assertIsNone(self.c.new_record())  # the same record is not used twice
        self.assertIn("main: Owentank", runner.line(outputs))

    def test_stale_record_ignored(self):
        self.put(record(1, 990.0))
        self.assertIsNone(self.c.new_record())

    def test_main_change_logged(self):
        self.c.step(record(1, 1000.0))
        self.c.step(record(2, 1002.0, Owentank=member("Owentank", alive=False)))
        log = [json.loads(x) for x in (self.tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        last = [x for x in log if "main" in x][-1]
        self.assertEqual((last["main"], last["was"], last["why"]), ("Owenlight", "Owentank", "Owentank dead"))

    def test_config_change_applies(self):
        self.c.step(record(1, 1000.0))
        self.cfg.write_text(json.dumps({"trail_max_points": 3}), encoding="utf-8")
        out = self.c.step(record(2, 1002.0))
        self.assertEqual(out["Owenheal"]["trail_settings"]["max_points"], 3)
        self.assertEqual(self.c.pipe.trails["Owenheal"].points.maxlen, 3)

    def test_run_writes_the_files(self):
        self.put(record(1, 1000.0))
        self.c.run(rounds=1, quiet=True)
        self.assertEqual(snapshot.read(runner.guard_file("Owenfrost", self.out))["self"], "Owenfrost")

    def test_parent_gone_ends_the_loop(self):
        from collector.runner import ParentWatch
        self.c.parent = ParentWatch(4242, alive=lambda pid: False, every_s=0)
        self.c.run(rounds=0, quiet=True)  # no record and no stop file: only the parent ends it
        log = [json.loads(x) for x in (self.tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((log[0]["parent_pid"], log[1]["exit"]), (4242, "parent_gone"))
        self.assertTrue(log[-1]["stopped"])


if __name__ == "__main__":
    unittest.main()
