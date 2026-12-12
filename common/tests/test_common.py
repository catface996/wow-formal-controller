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
                                         "transport": False, "swimming": False})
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
        """A queue that keeps every point it is given (2 yd spacing): these tests are about nth / back / the size."""
        q = trail.Trail(**{"same_yd": 2, **kw})
        for i, x in enumerate(xs):
            q.add([x, 0, 0], t=i, map_=0)
        return q

    def test_records_and_skips_repeats(self):
        q = trail.Trail(same_yd=2, return_yd=0)    # the repeat rule alone (the out-and-back rule: below)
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

    def test_more_than_10_yd_in_3d_or_more_than_5_yd_up_or_down(self):
        """User 2026-12-06: "是否超过10 ... 不仅要考虑平面，还要考虑垂直，可能平面没变，但是垂直发生变化了"."""
        q = trail.Trail()
        self.assertEqual((q.same_yd, q.climb_yd, q.points.maxlen), (10.0, 5.0, 100))
        self.assertTrue(q.add([0, 0, 0], 1, 0))
        self.assertFalse(q.add([9, 0, 0], 2, 0))
        self.assertFalse(q.add([10, 0, 0], 3, 0), "10 yd: not more than 10")
        self.assertTrue(q.add([6, 8.1, 0], 4, 0), "10.06 yd away, x and y together")
        self.assertFalse(q.add([6, 8.1, 4.5], 5, 0), "4.5 yd straight up: the same floor")
        self.assertTrue(q.add([6, 8.1, 5.5], 6, 0), "5.5 yd straight up, nothing on the flat: a new floor")
        self.assertTrue(q.add([6, 8.1 + 8, 11.5], 7, 0), "8 yd on, 6 yd up: 10 yd in 3D, but up a floor")
        self.assertFalse(q.add([6, 8.1 + 8 + 9, 11.5], 8, 0))
        self.assertEqual(len(q), 4)

    def test_a_ramp_gets_a_point_on_each_floor(self):
        """The Deadmines: floors ~6 yd over each other (decide/trees/realspots.py LEVEL_YD), a ramp 2 yd up for every
        4 yd on: a point every ~5 yd of height, never a floor without one."""
        q = trail.Trail()
        for i in range(31):
            q.add([i * 1.0, 0, i * 0.5], i, 36)
        zs = [p["pos"][2] for p in q.points]
        self.assertTrue(all(b - a <= 6.0 for a, b in zip(zs, zs[1:])), zs)
        self.assertEqual(zs[0], 0.0)
        self.assertGreaterEqual(zs[-1], 15 - 6)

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
        q = trail.Trail(same_yd=2)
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
        info = {"trail_settings": {"same_yd": 3, "max_points": 50, "jump_yd": 40, "climb_yd": 4}, "trail": q.to_json()}
        q2 = trail.of(json.loads(json.dumps(info)))
        self.assertEqual((list(q2.points), q2.same_yd, q2.jump_yd, q2.points.maxlen, q2.climb_yd),
                         (list(q.points), 3.0, 40.0, 50, 4.0))
        self.assertEqual(len(trail.of({})), 0)


class OutAndBack(unittest.TestCase):
    """User 2026-12-06: "往返跑的不能计入，比如a到b，再到a，有折返的不要记录，当如如果平面有折返，但是高度有变化，说明在爬升，
    是可以的。本质上，就是要记录前进的过程，排除掉折返的线路"."""

    def xs(self, q):
        return [p["pos"][0] for p in q.points]

    def test_a_to_b_and_back_to_a_keeps_a(self):
        q = trail.Trail()
        for i, x in enumerate((0, 11, 22)):
            q.add([x, 0, 0], i, 0)
        self.assertFalse(q.add([11.5, 0, 0], 3, 0), "back past B: C was a dead end")
        self.assertEqual((self.xs(q), q.last_cut["dropped"], q.last_cut["back_to"]), ([0, 11], 1, [11, 0, 0]))
        self.assertFalse(q.add([1, 0, 0], 4, 0), "back at A (still within 10 yd of B: the return counts first)")
        self.assertEqual(self.xs(q), [0])
        self.assertFalse(q.add([-6, 0, 0], 5, 0), "within 10 yd of A")
        self.assertTrue(q.add([-11, 0, 0], 6, 0), "on the other way: forward again")
        self.assertEqual(self.xs(q), [0, -11])
        self.assertEqual(q.back([-11, 0, 0], 5)["pos"], [0, 0, 0], "the way back skips the out-and-back to C")

    def test_the_whole_loop_goes_back_to_its_oldest_point(self):
        q = trail.Trail()
        for i, p in enumerate(([0, 0, 0], [11, 0, 0], [11, 11, 0], [0, 11, 0])):
            q.add(p, i, 0)
        self.assertFalse(q.add([1, -1, 0], 4, 0))
        self.assertEqual(([p["pos"] for p in q.points], q.last_cut["dropped"]), ([[0, 0, 0]], 3))

    def test_back_on_the_flat_but_higher_is_a_climb_not_a_return(self):
        """A spiral stair / a ramp that turns: over the same spot, one floor up."""
        q = trail.Trail()
        for i, p in enumerate(([0, 0, 0], [11, 0, 3], [11, 11, 6], [0, 11, 9], [0, 0, 12])):
            self.assertTrue(q.add(p, i, 0), p)
        self.assertEqual(len(q), 5)
        self.assertIsNone(q.last_cut)

    def test_return_yd_0_keeps_every_point(self):
        q = trail.Trail(return_yd=0)
        for i, x in enumerate((0, 11, 22, 5)):
            self.assertTrue(q.add([x, 0, 0], i, 0))
        self.assertEqual(self.xs(q), [0, 11, 22, 5])

    def test_the_pipeline_logs_each_cut(self):
        p = pipeline.Pipeline(cfg())
        out = None
        for i, x in enumerate((0, 11, 22, 5)):
            res = p.process(record(i + 1, 1000.0 + i, Owenheal=member("Owenheal", pos=(x, 0, 0))), 0)
            out = res
        self.assertEqual([x["pos"][0] for x in out["outputs"]["Owenheal"]["trail"]["points"]], [0])
        self.assertEqual(out["trail_cuts"], [{"trail_cut": "Owenheal", "map": 0, "dropped": 2, "back_to": [0, 0, 0],
                                              "at": [5, 0, 0], "left": 1}])
        tmp = Path(tempfile.mkdtemp())
        (tmp / "config.json").write_text(json.dumps({}), encoding="utf-8")
        c = runner.Common(tmp / "config.json", tmp / "snapshot.json", tmp / "guards", tmp / "logs",
                          clock=lambda: 0.0, sleep=lambda s: None, out=lambda s: None)
        for i, x in enumerate((0, 11, 22, 5)):
            c.step(record(i + 1, 1000.0 + i, Owenheal=member("Owenheal", pos=(x, 0, 0))))
        lines = [json.loads(x) for x in (tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["dropped"] for x in lines if "trail_cut" in x], [2])


class PerMap(unittest.TestCase):
    """One queue per map (user 2026-12-06: "每个地图一个点位队列也是可以的，这样可以保证跨地图的时候，点位也是连续的")."""

    def test_out_of_a_dungeon_the_continent_queue_goes_on(self):
        m = trail.MapTrails()
        for i in range(5):
            m.add([i * 11.0, 0, 0], i, 0)              # Westfall, up to the Deadmines' door at x = 44
        for i in range(3):
            m.add([500.0 + i * 11.0, 0, 0], 10 + i, 36)  # inside
        self.assertEqual([p["pos"][0] for p in m.queue().points], [500.0, 511.0, 522.0], "inside: the dungeon's own")
        m.add([46.0, 0, 0], 20, 0)                      # out again at the door: a repeat of the last Westfall point
        m.add([57.0, 0, 0], 21, 0)
        self.assertEqual([p["pos"][0] for p in m.queue().points], [0.0, 11.0, 22.0, 33.0, 44.0, 57.0])
        self.assertEqual(m.queue(0).back([57.0, 0, 0], 30)["pos"], [22.0, 0, 0], "the way in from before the dungeon")
        self.assertEqual(len(m.queue(36)), 3, "the dungeon's points are kept for the next time")

    def test_a_coordinate_without_a_map_goes_to_the_last_map(self):
        m = trail.MapTrails()
        m.add([0, 0, 0], 1, 1)
        m.add([20, 0, 0], 2, None)
        self.assertEqual((set(m.queues), len(m.queue(1))), ({1}, 2))

    def test_at_most_max_points_on_each_map_and_a_config_change_reaches_all(self):
        m = trail.MapTrails(max_points=3)
        for map_ in (0, 1):
            for i in range(5):
                m.add([i * 20.0, 0, 0], i, map_)
        self.assertEqual([len(m.queue(k)) for k in (0, 1)], [3, 3])
        m.settings(10.0, 2, 60.0, 5.0)
        self.assertEqual([len(m.queue(k)) for k in (0, 1)], [2, 2])

    def test_each_guard_gets_the_queues_of_the_map_it_is_on(self):
        p = pipeline.Pipeline(cfg())
        seq = [0]

        def at(heal_pos, heal_map, tank_pos=(0.0, 0.0, 0.0)):
            seq[0] += 1
            rec = record(seq[0], 1000.0 + seq[0], Owenheal=member("Owenheal", pos=heal_pos, map_=heal_map),
                         Owentank=member("Owentank", pos=tank_pos))
            return p.process(rec, 0)["outputs"]

        at((0, 0, 0), 0, (0, 0, 0))
        at((11, 0, 0), 0, (11, 0, 0))
        out = at((500, 0, 0), 36, (22, 0, 0))           # the healer went in, the tank walks on outside
        heal = out["Owenheal"]
        self.assertEqual([x["pos"][0] for x in heal["trail"]["points"]], [500])
        self.assertEqual(heal["party_trails"]["Owentank"], [], "the tank never walked the dungeon")
        self.assertEqual([x["pos"][0] for x in out["Owentank"]["party_trails"]["Owenheal"]], [0, 11],
                         "the tank on the continent gets the healer's continent points")
        out = at((12, 0, 0), 0, (22, 0, 0))             # out again
        self.assertEqual([x["pos"][0] for x in out["Owenheal"]["trail"]["points"]], [0, 11])
        self.assertEqual([x["pos"][0] for x in out["Owenheal"]["party_trails"]["Owentank"]], [0, 11, 22])


class Config(unittest.TestCase):
    def test_parse(self):
        c = config.parse({})
        self.assertEqual(c, {"lead_order": ORDER, "main_hold_s": 6.0, "hp_rate_window_s": 4.0, "trail_same_yd": 10.0,
                             "trail_climb_yd": 5.0, "trail_return_yd": 5.0, "trail_max_points": 100,
                             "trail_jump_yd": 60.0, "travel_hold_hp_pct": 50.0, "travel_max_attackers": 3,
                             "travel_hold_in_instances": 0, "retreat_threat": 6.0, "retreat_in_instances": 0,
                             "retreat_chase_s": 20.0, "retreat_chase_hopeless": 1.5, "retreat_one_route": 1,
                             "retreat_skip_water": 1, "retreat_here_yd": 160.0,
                             "retreat_danger_levels": 7,
                             "retreat_danger_levels_elite": 3,
                             "retreat_danger_guards_all": 1,
                             "retreat_weights": {"Owentank": 1.5, "Owenheal": 1.5, "Owenlight": 0.8, "Owenfrost": 0.6,
                                                 "Owenblade": 0.6}})
        self.assertEqual(config.parse({"retreat_weights": {"Owentank": 3, "Owenheal": "x"}}, c)["retreat_weights"],
                         c["retreat_weights"], "a bad weight: the table is kept as it was")
        self.assertEqual(config.parse({"retreat_weights": {"Owentank": 30}}, c)["retreat_weights"], {"Owentank": 10.0})
        c2 = config.parse({"lead_order": ["Owenlight"], "trail_max_points": 1.6, "trail_same_yd": "x"}, c)
        self.assertEqual((c2["lead_order"], c2["trail_max_points"], c2["trail_same_yd"]), (["Owenlight"], 2, 10.0))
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

    def test_a_members_cast_bar_reaches_its_guard_as_me_cast(self):
        """2026-12-08 (Supervisor msg_93b5c09eaa35, the collector half of A): the collector's member cast / cast_seen
        (the bar as the teammates' looks show it) pass through module 2 as they are; a guard reads its own as
        Context.me["cast"] and a teammate's as Context.collected[name]["cast"]. No decision reads them yet."""
        from collector import record as collector_record
        from decide.context import Context

        def lk(x, ents=()):
            return {"self": {"level": 22, "pos": [x, 0.0, 0.0], "hp_pct": 100, "hp": {"cur": 100, "max": 100},
                             "power": {"type": "mana", "cur": 50, "max": 100, "pct": 50}, "combat": True},
                    "entities": list(ents)}
        heal = {"id": "2137", "kind": "player", "name": "Owenheal", "reaction": "friendly", "pos": [2.5, 0.0, 0.0],
                "cast": {"spell_id": 6063, "name": "Heal", "left_ms": 1770, "total_ms": 2500, "channel": False,
                         "interruptible": True, "target": {"id": "2137", "name": "Owenheal"}}}
        looks = {n: lk(i * 2.0) for i, n in enumerate(NAMES)}
        looks["Owentank"] = lk(0.0, [heal])
        body = collector_record.build_record({n: {"server": "wow_x", "id": IDS[n]} for n in NAMES}, looks, {}, {},
                                             100, 5.0, read_ts={n: 1000.05 for n in NAMES})
        rec = {"schema": 1, "seq": 3, "ts": 1000.0, "pid": 1, "poll_s": 1, **body}
        out = pipeline.Pipeline(cfg()).process(rec, 1000.1)["outputs"]
        want = body["members"]["Owenheal"]["cast"]
        self.assertEqual((want["name"], want["left_ms"], want["viewer"], want["read_ts"]),
                         ("Heal", 1770, "Owentank", 1000.05))
        me = Context(out["Owenheal"]).me
        self.assertEqual((me["cast"], me["cast_seen"]), (want, True))
        frost = Context(out["Owenfrost"])
        self.assertEqual((frost.me["cast"], frost.me["cast_seen"]), (None, False), "nobody's look shows Owenfrost")
        self.assertEqual(frost.collected["Owenheal"]["cast"], want)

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
            p.process(record(i + 1, 1000.0 + 2 * i, Owenheal=member("Owenheal", pos=(i * 11.0, 0, 0))), 0)
        out = p.process(record(6, 1010.0, Owenheal=member("Owenheal", pos=(45.0, 0, 0))), 0)["outputs"]
        self.assertEqual([x["pos"][0] for x in out["Owenheal"]["trail"]["points"]], [0.0, 11.0, 22.0, 33.0, 44.0])
        self.assertEqual(len(out["Owentank"]["trail"]["points"]), 1)  # standing still: one point
        self.assertEqual(trail.of(out["Owenheal"]).back([45.0, 0, 0], 30)["pos"], [11.0, 0, 0])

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
        self.assertEqual(self.c.pipe.trails["Owenheal"].queue().points.maxlen, 3)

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
