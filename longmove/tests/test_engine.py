"""longmove.engine.Walker against a small simulated party (no game, no files): python -m unittest discover -s
longmove/tests -t ."""
import copy
import math
import pathlib
import sys
import unittest
from unittest import mock

from longmove import config, danger
from longmove.engine import (AIR_WALK_S, AIR_WALK_YD, DECK_FIX_S, DECK_MOVE_MARGIN_S, Walker, air_of, dry_again, node_ids,
                             short_of_air)

NAMES = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
GUARD_FOLLOW = ("Owenheal", "Owenfrost")   # their guards follow the main out of combat (decide/trees/shared.b_follow)
RUN = 7.0
# D' off (Supervisor msg_9399531c52e9: each 0 = that part off, as before): the tests whose scene is about something
# else and pins the walk's old step geometry / timing at a segment's start (their members stand 2-8 yd behind, or
# one lags on purpose). The start itself: longmove/tests/test_start.py; the scenes of these tests again with D' on (W5,
# W6a, the loot, the ship): test_start.UnderTheDefaults / TheLiftAtTheStart (review-small2-20261210 items 3 and 4)
START_OFF = {"start_step_yd": 0.0, "start_group_yd": 0.0, "start_yd": 0.0, "start_s": 0.0}
# the 40 yd steps without a lead of before 2026-12-13 (wow commander msg_f84fd153e78b: step_yd 100, step_lead_yd 20):
# the scenes whose evidence was taken with them and whose subject is something else (the water, the data gaps, the
# start, the backoff) keep them; the new steps themselves: test_engine.LongSteps
OLD_STEP = {"step_yd": 40.0, "step_lead_yd": 0.0}


def old_step(cls):
    """Class decorator: config.DEFAULTS with OLD_STEP for each test of the class, setUp included."""
    setup = cls.setUp

    def setUp(self):
        p = mock.patch.dict(config.DEFAULTS, OLD_STEP)
        p.start()
        self.addCleanup(p.stop)
        setup(self)
    cls.setUp = setUp
    return cls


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
    """Five members on map 0; move_to walks at RUN yd/s, follow keeps 2 yd behind its target; the healer and the
    mage follow the main by themselves (their guards) when nothing else moves them; flights land after flight_s."""

    def __init__(self, segments, start=(0.0, 0.0, 0.0)):
        self.now = 1000.0
        self.m = {n: {"id": IDS[n], "pos": [start[0] - 2.0 * i, start[1], start[2]], "map": 0, "life": "alive",
                      "zone": "Elwynn Forest",
                      "combat": False, "attacked": False, "flying": False, "transport": False, "swimming": False,
                      "status_age_s": 0.2,
                      "hp_pct": 100, "mana_pct": 100, "level": 28, "goal": None, "follow": None, "stuck": False,
                      "land": None,
                      "aboard": None, "transports": []}
                  for i, n in enumerate(NAMES)}
        self.vehicle = None        # a Tram / Ship below
        self.triggers = []         # [(map, point, to_map, to_point)]: walking within 10 yd teleports
        self.no_board = set()
        self.lag = False           # the transport flag (a status field) shows a tick late
        self.age = 0.0             # how old the view's readings are
        self.status_s = 1          # the record's status_s (SlowStatusWorld: 3, as the collector writes it backing off)
        self.main, self.travel, self.retreat = "Owentank", "idle", False
        self.retreat_why = None
        self.fresh = True
        self.segments = segments
        self.calls, self.events = [], []
        self.path_plan = lambda member, target: {"status": "complete", "checkpoints": line(self.m[member]["pos"], target),
                                                 "actual_end": dict(zip("xyz", target))}
        self.fms = []
        self.known = {n: {4} for n in NAMES}
        self.flight_s = 20
        self.landing = None
        self.no_takeoff = set()
        self.plan_reqs = []
        self.saved_nodes = None
        self.fights_in = []        # what load_fights answers (earlier walks)
        self.saved_fights = None
        self.plans = None          # optional: req -> plan (else the fixed segments)
        self.corpses, self.hostiles = [], []   # look entities (dead / living creatures)
        self.loot_answers, self.loots = {}, []
        self.look_error = None
        self.view_mobs = []        # the record's mobs (hostile ones a level above count for danger.py)
        self.danger_in, self.saved_danger = None, None
        self.npc_danger, self.npc_reads = {}, 0   # danger_sightings: {map: [mob]} (the sightings cache and atlas)

    # deps
    def load_danger(self):
        return self.danger_in

    def save_danger(self, d):
        self.saved_danger = d

    def danger_sightings(self):
        self.npc_reads += 1
        if isinstance(self.npc_danger, Exception):
            raise self.npc_danger
        return self.npc_danger

    def clock(self):
        return self.now

    def view(self):
        if not self.fresh:
            return None
        out = {"ts": self.now - self.age, "status_s": self.status_s, "main": self.main, "travel": self.travel,
               "retreat": self.retreat, "retreat_why": self.retreat_why,
               "members": {n: {k: (list(v) if isinstance(v, list) else v) for k, v in m.items()
                               if k not in ("goal", "follow", "stuck", "land", "aboard", "transport_seen")}
                           for n, m in self.m.items()},
               "mobs": [dict(x) for x in self.view_mobs]}
        if self.lag:
            for n, m in self.m.items():
                out["members"][n]["transport"] = m.get("transport_seen", False)
        return out

    def plan(self, req):
        self.plan_reqs.append(req)
        if self.plans:
            return self.plans(req)
        return {"ok": True, "segments": self.segments, "total_s": 60, "warnings": []}

    def save_nodes(self, d):
        self.saved_nodes = d

    def node_ids(self, items):
        names = {"stormwind": 2, "ironforge": 6, "booty bay": 19, "ratchet": 80}
        out = []
        for x in items:
            if isinstance(x, int):
                out.append(x)
            elif str(x).strip().lower() in names:
                out.append(names[str(x).strip().lower()])
            else:
                raise ValueError(f"nodes: 没有叫 {x!r} 的飞行点")
        return out

    def load_fights(self):
        return list(self.fights_in)

    def save_fights(self, samples):
        self.saved_fights = samples

    def flight_masters(self, member):
        return list(self.fms)

    def log(self, e):
        self.events.append(e)

    def call(self, member, tool, **a):
        self.calls.append((self.now, member, tool, a))
        m = self.m[member]
        if tool == "move_to":
            if m["aboard"] and self.vehicle is not None:   # the server: refused while it moves, walks off a docked one
                if self.vehicle.view(self.now)["state"] != "docked":
                    raise RuntimeError("move_to: ERR you're aboard and it is moving")
                m["aboard"], m["transport"], m["off_t"] = None, False, self.now
            m["goal"], m["follow"] = [a["x"], a["y"], a["z"]], None
            return "OK queued moveto"
        if tool == "follow":
            m["follow"], m["goal"] = next(n for n in NAMES if IDS[n] == a["target"]), None
            return {"ok": True}
        if tool == "path_plan":
            return self.path_plan(member, [a["x"], a["y"], a["z"]])
        if tool == "look":
            if self.look_error:
                raise self.look_error
            return {"entities": [dict(e) for e in self.corpses + self.hostiles]}
        if tool == "loot":
            e = next(x for x in self.corpses if x["id"] == a["target"])
            if d3(m["pos"], e["pos"]) > 5.0 or e.get("looted"):
                raise RuntimeError("loot: ERR too far / looted")
            ans = self.loot_answers.get(e["id"], {"gold": 12, "items": [{"name": "Spider Leg", "count": 2}],
                                                  "remaining": [], "all_stored": True})
            if isinstance(ans, Exception):
                raise ans
            if not ans.get("remaining"):
                e["looted"], e["can"] = True, []      # items left on it: still lootable (the server keeps it)
            self.loots.append((self.now, member, e["id"]))
            return ans
        if tool == "flight_map":
            return {"destinations": [{"node": k, "name": f"node {k}", "cost": 50} for k in sorted(self.known[member])]}
        if tool == "fly":
            if member not in self.no_takeoff:
                m["flying"], m["land"], m["goal"], m["follow"] = True, self.now + self.flight_s, None, None
            return "OK"
        if tool == "board_transport":
            car = self.vehicle.view(self.now)
            if getattr(self, "strict_board", False) and m["aboard"]:
                raise RuntimeError("board_transport: ERR you are already aboard")
            if member in self.no_board or car["state"] != "docked" or a["id"] != car["id"] \
                    or m["map"] != self.vehicle.map or d3(m["pos"], car["pos"]) > self.vehicle.reach:
                raise RuntimeError(f"board_transport: ERR {car['state']} / too far")
            m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
            return {"ok": True}
        if tool == "leave_transport":
            car = self.vehicle.view(self.now)
            if member in getattr(self, "no_leave", ()):
                raise RuntimeError("leave_transport: ERR something in the way")
            if member in getattr(self, "fake_leave", ()):
                return {"ok": True}                            # an OK, but it is still aboard
            if not m["aboard"] or car["state"] != "docked":
                raise RuntimeError("leave_transport: ERR still moving")
            m["aboard"], m["transport"], m["off_t"], m["goal"], m["follow"] = None, False, self.now, None, None
            m["pos"] = [car["pos"][0], car["pos"][1] + 3.0, car["pos"][2]]
            return {"ok": True}
        raise AssertionError(f"unexpected tool {tool}")

    # time
    def advance(self, dt=1.0):
        self.now += dt
        main = self.m[self.main]
        car = self.vehicle.view(self.now) if self.vehicle else None
        for m in self.m.values():
            m["transport_seen"] = m["transport"]
        for n, m in self.m.items():
            if m["aboard"]:
                m["pos"] = list(car["pos"])
                continue
            for mp_, pt_, to_map, to_pt in self.triggers:
                if m["map"] == mp_ and d3(m["pos"], pt_) <= 10.0:
                    m["map"], m["pos"], m["goal"], m["follow"] = to_map, list(to_pt), None, None
                    break
            if m["flying"]:
                if self.now >= m["land"]:
                    m["flying"], m["pos"] = False, list(self.landing)
                continue
            if m["stuck"]:
                continue
            if n in GUARD_FOLLOW and not m["goal"] and not m["follow"] and d3(m["pos"], main["pos"]) > 5.0 \
                    and not (m["combat"] or m["attacked"]) and m["map"] == main["map"] and not main["aboard"]:
                m["follow"] = self.main
            if m["goal"]:
                m["pos"] = toward(m["pos"], m["goal"], RUN * dt)
                if d3(m["pos"], m["goal"]) < 0.5:
                    m["goal"] = None
            elif m["follow"]:
                if self.m[m["follow"]]["map"] != m["map"]:
                    continue
                t = self.m[m["follow"]]["pos"]
                if d3(m["pos"], t) > 2.0:
                    m["pos"] = toward(m["pos"], t, min(RUN * dt, d3(m["pos"], t) - 2.0))

        car = self.vehicle.view(self.now) if self.vehicle else None
        for m in self.m.values():
            m["transports"] = ([dict(car)] if car and m["map"] == self.vehicle.map
                               and d3(m["pos"], car["pos"]) <= self.vehicle.seen_yd else [])

    def run(self, w, ticks, each=None):
        for _ in range(ticks):
            w.tick()
            if each:
                each(self)
            if w.phase != "moving":
                return
            self.advance()

    def step(self, w, n=1):
        for _ in range(n):
            self.advance()
            w.tick()

    def sent(self, tool=None, member=None, since=None):
        return [c for c in self.calls if (tool is None or c[2] == tool) and (member is None or c[1] == member)
                and (since is None or c[0] >= since)]

    def last_move(self, member):
        a = self.sent("move_to", member)[-1][3]
        return [a["x"], a["y"], a["z"]]


class LagWorld(World):
    """status shows the transport flag one tick late (review 2026-12-08: the reading before the last tick)."""

    def view(self):
        out = super().view()
        if out:
            for n, m in self.m.items():
                out["members"][n]["transport"] = m.get("seen2", False)
        return out

    def advance(self, dt=1.0):
        for m in self.m.values():
            m["seen2"] = m.get("snap", False)
        super().advance(dt)
        for m in self.m.values():
            m["snap"] = m["transport"]


class SlowStatusWorld(LagWorld):
    """The collector backs off and nobody fights (collector/runner.py extras_held): status is read every status_s
    (3) s and the record says status_s 3; the looks (positions) every round. The transport flag (a status field) is
    the one of the last status read, itself a tick late (LagWorld)."""

    def __init__(self, segments, status_s=3, **kw):
        super().__init__(segments, **kw)
        self.status_s, self.status_t, self.status_seen = status_s, None, {}

    def view(self):
        out = super().view()
        if out:
            if self.status_t is None or self.now - self.status_t >= self.status_s - 1e-9:
                self.status_t = self.now
                self.status_seen = {n: out["members"][n]["transport"] for n in self.m}
            for n in self.m:
                out["members"][n]["transport"] = self.status_seen[n]
        return out


class Shuttle:
    """A tram car / ship going back and forth between two stops: docked `dock_s`, moving `move_s`."""

    def __init__(self, vid, kind, a, b, map_, t0, dock_s=15.0, move_s=40.0, reach=15.0, seen_yd=100.0):
        self.id, self.kind, self.a, self.b, self.map, self.t0 = vid, kind, list(a), list(b), map_, t0
        self.dock_s, self.move_s, self.reach, self.seen_yd = dock_s, move_s, reach, seen_yd

    def view(self, now):
        cyc = 2 * (self.dock_s + self.move_s)
        t = (now - self.t0) % cyc
        legs = ((self.a, self.a, self.dock_s, True), (self.a, self.b, self.move_s, False),
                (self.b, self.b, self.dock_s, True), (self.b, self.a, self.move_s, False))
        for p, q, dur, docked in legs:
            if t < dur:
                f = t / dur
                pos = [p[i] + (q[i] - p[i]) * f for i in range(3)]
                return {"id": self.id, "name": "Subway" if self.kind == "tram" else "The Bravery", "type": self.kind,
                        "pos": pos, "state": "docked" if docked else "moving",
                        "departs_in_sec": round(dur - t, 1) if docked else None, "distance": 0.0}
            t -= dur
        raise AssertionError


IF_ENTRANCE, SW_ENTRANCE = (-4840.26, -1330.46, 508.17), (-8346.46, 514.03, 96.6)
IF_EXIT, SW_EXIT = (76.03, 10.5, -4.3), (80.16, 2490.88, -1.86)


def walker(world, **over):
    # the danger checks' tests judge the refusal / stop itself: no detour round a danger place unless a test asks
    # (zone_detour_danger 1 is the service's default; zones.py, tests/test_zones.py); the same for the water
    # memory's refusal / stop: no water detour unless a test asks (water_detour 1 is the default; tests/test_wetroute.py)
    # and the W5 water wait as written before the shallow-water swim unless a test asks (shallow_swim 1 is the
    # default, msg_7aad48169489 (2); tests/test_shallow.py): their worlds' flat ground under water reads as shallow
    cfg = dict(config.DEFAULTS, **dict({"zone_detour_danger": 0, "water_detour": 0, "shallow_swim": 0}, **over))
    return Walker(world, cfg)


def started(segments, ticks=0, **over):
    wd = World(segments)
    w = walker(wd, **over)
    assert w.start("0:1,2,3")["ok"]
    wd.run(w, ticks)
    return wd, w


LONG = [walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))]


class Walking(unittest.TestCase):
    def test_a_long_walk_arrives_in_short_steps_with_everyone_following(self):
        end = (400.0, 0.0, 0.0)
        wd, w = started([walk_seg(1, (0, 0, 0), end)])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertGreater(len(wd.sent("move_to", "Owentank")), 5, "a 400 yd walk in 40 yd steps")
        for n in NAMES[1:]:
            self.assertLess(d3(wd.m[n]["pos"], end), 30.0, n)   # within group_yd: the main never ran away from them
        moves = {}
        for t, mem, tool, _ in wd.calls:
            if tool in ("move_to", "follow"):
                moves[(t, mem)] = moves.get((t, mem), 0) + 1
        self.assertEqual(max(moves.values()), 1, "one movement order per member a tick")

    def test_eta_is_the_walk_plus_a_fight_allowance(self):
        """2026-12-06, 6 walks: walking alone took 1.08-1.43 x the plan (median 1.21), the fights on the way 0-15 s
        every 100 yd; one factor of 1.4 for both was short in Duskwood (484 s for an eta of 357) and long elsewhere."""
        wd, w = started(LONG, 0)
        st = w.state()
        walk = round(LONG[0]["yd"] / RUN * config.DEFAULTS["walk_factor"])
        fight = round(LONG[0]["yd"] * config.DEFAULTS["fight_s_per_100yd"] / 100)
        self.assertEqual((st["walk_eta_s"], st["fight_eta_s"], st["eta_s"]), (walk, fight, walk + fight))
        self.assertEqual(st["fight_rate"], [{"map": 0, "s_per_100yd": 8.0, "samples": 0, "yd": 0}])
        self.assertEqual(st["plan_s"], 60)
        start = [e for e in wd.events if e["event"] == "start"][0]
        self.assertEqual((start["eta_s"], start["walk_eta_s"], start["fight_eta_s"]), (walk + fight, walk, fight))
        wd.run(w, 120)
        done = [e for e in wd.events if e["event"] == "segment_done"]
        self.assertEqual((done[0]["kind"], done[0]["planned_s"], done[0]["paused_s"]), ("walk", LONG[0]["seconds"], 0))
        self.assertGreater(done[0]["after_s"], 0)
        end = [e for e in wd.events if e["event"] == "end"][0]
        self.assertEqual((end["plan_s"], end["eta_s"]), (60, w.eta_s))

    def test_the_fight_time_of_a_walk_is_learnt_for_the_next_estimate(self):
        """The pause from the fight until the walk goes on (rest included) is the walk's fight time; the next move's
        fight_eta_s uses it (kept across moves through save_fights / load_fights)."""
        wd, w = started(LONG, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 20)                          # the pause opens at the first of these ticks
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        paused = 19 + config.DEFAULTS["calm_s"]   # opened at the 1st step's tick, closed calm_s after the 20th
        done = [e for e in wd.events if e["event"] == "segment_done"][0]
        self.assertEqual(done["paused_s"], paused)
        self.assertEqual(len(wd.saved_fights), 1)
        s = wd.saved_fights[0]
        self.assertEqual((s["map"], s["zone"], s["yd"], s["planned_s"], s["paused_s"]),
                         (0, "Elwynn Forest", LONG[0]["yd"], LONG[0]["seconds"], paused))
        self.assertEqual(s["after_s"], done["after_s"])
        wd2 = World(LONG)
        wd2.fights_in = wd.saved_fights
        w2 = walker(wd2)
        self.assertTrue(w2.start("0:1,2,3")["ok"])
        rate = round(100.0 * paused / LONG[0]["yd"], 1)
        self.assertEqual(w2.state()["fight_rate"], [{"map": 0, "s_per_100yd": rate, "samples": 1, "yd": LONG[0]["yd"]}])
        self.assertEqual(w2.state()["fight_eta_s"], round(LONG[0]["yd"] * rate / 100))

    def test_the_fight_rate_reads_the_last_walks_on_the_same_map_only(self):
        wd = World(LONG)
        wd.fights_in = ([{"map": 0, "yd": 1000, "paused_s": 900.0}]          # older than the last fight_learn_n
                        + [{"map": 0, "yd": 500, "paused_s": 50.0}] * 5
                        + [{"map": 1, "yd": 1000, "paused_s": 500.0}]        # Kalimdor: not this map
                        + [{"map": 0, "yd": 0, "paused_s": 5.0}, "junk", {"map": 0, "yd": 100}])   # unusable
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertEqual(w.state()["fight_rate"], [{"map": 0, "s_per_100yd": 10.0, "samples": 5, "yd": 2500}])
        wd2 = World(LONG)
        wd2.fights_in = [{"map": 0, "yd": 200, "paused_s": 100.0}]          # under fight_learn_min_yd: the default
        w2 = walker(wd2)
        self.assertTrue(w2.start("0:1,2,3")["ok"])
        self.assertEqual(w2.state()["fight_rate"], [{"map": 0, "s_per_100yd": 8.0, "samples": 0, "yd": 200}])
        wd3 = World([dict(LONG[0], to=dict(LONG[0]["to"], map=1))])           # the plan's own map wins
        wd3.fights_in = wd.fights_in
        w3 = walker(wd3)
        self.assertTrue(w3.start("0:1,2,3")["ok"])
        self.assertEqual(w3.state()["fight_rate"], [{"map": 1, "s_per_100yd": 50.0, "samples": 1, "yd": 1000}])

    def test_a_walk_stopped_half_way_teaches_nothing(self):
        wd, w = started(LONG, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 5)
        w.request_stop()
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertIsNone(wd.saved_fights)

    def test_the_healer_and_the_mage_get_no_follow_orders(self):
        """Their guards follow the main themselves; a follow from here cuts their out-of-combat cast bars (review
        item 10)."""
        wd = World(LONG)
        wd.m["Owenheal"]["pos"] = [-15.0, 0.0, 0.0]      # 15 yd behind at the start: farther than follow_yd
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(wd.sent("follow", "Owenlight") and wd.sent("follow", "Owenblade"))
        self.assertFalse(wd.sent("follow", "Owenheal") or wd.sent("follow", "Owenfrost"))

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
        self.assertTrue(all(d3(at, to) <= config.DEFAULTS["step_yd"] + 0.5 for at, to in positions), positions[:5])

    def test_swimming_steps_are_short(self):
        wd = World([walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0))])
        for m in wd.m.values():
            m["swimming"] = True
        w = walker(wd)
        w.start("0:100,0,0")
        w.tick()
        self.assertLessEqual(d3(wd.m["Owentank"]["pos"], wd.last_move("Owentank")), 8.01)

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


class Pauses(unittest.TestCase):
    @staticmethod
    def walk_until(wd, w, left_yd, target=(400.0, 0.0, 0.0)):
        for _ in range(200):
            if d3(wd.m["Owentank"]["pos"], target) <= left_yd:
                return
            wd.run(w, 1)
        raise AssertionError("never got there")

    def test_a_fight_near_the_end_stops_the_move_once_it_is_over(self):
        """Field report 5 (2026-12-06 20:53): the end was a Nightbane camp's centre; after a fight 59 yd short the
        walk went on, pulled four more and Owenheal died in the retreat. Now: hand back instead of walking in."""
        wd, w = started(LONG, 0)
        self.walk_until(wd, w, 70.0)
        wd.view_mobs = [a_mob("Camp Guard", (395.0, 8.0, 0.0), rank="normal")]   # the camp at the end (2026-12-13)
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        t_fight = wd.now
        wd.step(w, 6)
        self.assertEqual(w.phase, "moving", "the guards fight first; nothing stops in the middle of it")
        self.assertFalse(wd.sent("move_to", "Owentank", since=t_fight))
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("终点附近有怪", w.why)
        st = w.state()
        self.assertIsNotNone(st["near_target"])
        self.assertLessEqual(st["near_target"]["left_yd"], 70)
        stop = [e for e in wd.events if e["event"] == "stop"][-1]
        self.assertEqual(stop["near_target"], st["near_target"])
        after = [c for c in wd.sent("move_to", "Owentank", since=t_fight)]
        self.assertEqual(len(after), 1, "one halt where it stands, no step toward the camp")
        self.assertLess(d3(wd.last_move("Owentank"), wd.m["Owentank"]["pos"]), 1.0)
        here = list(wd.m["Owentank"]["pos"])
        for _ in range(15):
            wd.advance()
        self.assertLess(d3(wd.m["Owentank"]["pos"], here), 1.0, "it stays where the fight left it")

    def test_a_fight_near_the_end_with_the_way_clear_walks_on(self):
        """wow commander 2026-12-13 msg_c47b10b7ecad (07:08-07:16 Thunder Axe Fortress: eight moves stopped after a
        fight 31-90 yd short): the fight over, nothing hostile within near_clear_yd of the end or the way there ->
        rest, then on; a near_resume line; at most near_resume_max times a move, then the stop as before."""
        wd, w = started(LONG, 0)
        wd.view_mobs = [a_mob("Behind", (200.0, 60.0, 0.0), rank="normal")]   # far from the way: not in the way
        self.walk_until(wd, w, 95.0)
        for k in (1, 2, 3):
            wd.m["Owentank"]["attacked"], wd.travel = True, "released"
            wd.step(w, 4)
            wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
            for _ in range(20):                       # until the walk goes on (or the stop)
                wd.step(w, 1)
                if w.phase != "moving" or not w.wait:
                    break
            if k < 3:
                self.assertEqual((w.phase, w.wait), ("moving", None), (k, w.why))
        self.assertEqual(w.phase, "stopped", "the third near fight: the stop as before")
        self.assertIn("终点附近有怪", w.why)
        self.assertEqual([e["n"] for e in wd.events if e["event"] == "near_resume"], [1, 2])

    def test_a_hostile_by_the_way_on_still_stops(self):
        wd, w = started(LONG, 0)
        self.walk_until(wd, w, 70.0)
        wd.view_mobs = [a_mob("Idle", (398.0, 20.0, 0.0), rank="normal")]   # 20 yd from the end, ahead
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 4)
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 3)
        self.assertEqual(w.phase, "stopped")
        b = [e for e in wd.events if e["event"] == "near_blocked"]
        self.assertEqual((len(b), b[0]["mobs"][0]["name"], b[0]["mobs"][0]["yd"]), (1, "Idle", 20))

    def test_near_resume_off_stops_as_before(self):
        wd, w = started(LONG, 0, near_resume_max=0)
        self.walk_until(wd, w, 70.0)
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 4)
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 3)
        self.assertEqual(w.phase, "stopped")
        self.assertFalse([e for e in wd.events if e["event"] in ("near_resume", "near_blocked")])

    def grind_move(self, mobs, left=98.0, near=40.0, level=28):
        """A grind move (near_fight_yd 40, msg_c80c16075d5c (1)) or a hand one (near None): a fight `left` yd short
        of the end, the view's mobs `mobs` once it is over -> (wd, w) after the calm."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0", **({"near_fight_yd": near} if near is not None else {}))["ok"])
        self.walk_until(wd, w, left)
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 4)
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.view_mobs = [a_mob(n, p, level=level, rank=r) for n, p, r in mobs]
        for _ in range(int(config.DEFAULTS["calm_s"]) + 8):
            wd.step(w, 1)
            if w.phase != "moving" or not w.wait:
                break
        return wd, w

    TWO_STALKERS = [("Jungle Stalker", (400.0, 7.0, 0.0), "normal"), ("Jungle Stalker", (392.0, 24.0, 0.0), "normal")]

    def test_grind_19_16_a_fight_98_yd_short_walks_on(self):
        """19:16:09 / 19:28:38 STV: a grind centre among the Jungle Stalkers it came for; a fight 98 yd short of it,
        two of them 7 and 25 yd from the end afterwards: the walk goes on (no crowd), one near_crowd line."""
        wd, w = self.grind_move(self.TWO_STALKERS)
        self.assertEqual((w.phase, w.wait), ("moving", None), w.why)
        c = [e for e in wd.events if e["event"] == "near_crowd"]
        self.assertEqual([(e["stop"], e["count"]) for e in c], [(False, 0)])
        self.assertTrue([e for e in wd.events if e["event"] == "near_fight" and e.get("crowd_check")])

    def test_grind_c2_a_crowd_at_the_end_stops_as_before(self):
        """16:26:59 Badlands C2: a fight 82 yd short, a dozen mobs round the centre: the stop as before (a crowd)."""
        crowd = [("Crag Coyote", (400.0 + (k % 4) * 8.0, -20.0 + (k // 4) * 15.0, 0.0), "normal") for k in range(12)]
        wd, w = self.grind_move(crowd, left=82.0)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("终点附近有怪堆", w.why)
        self.assertIn("12 只敌对", w.why)
        self.assertEqual(w.state()["near_target"]["crowd"], 12)

    def test_grind_an_elite_at_the_end_stops_too(self):
        wd, w = self.grind_move([("Bangalash Guard", (410.0, 30.0, 0.0), "elite")])
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Bangalash Guard（elite）", w.why)

    def test_grind_a_fight_within_40_yd_stops_as_before(self):
        wd, w = self.grind_move(self.TWO_STALKERS, left=35.0)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("near_fight_yd 40", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "near_crowd"])

    def test_a_hand_move_is_unchanged(self):
        """The executor's own start (no near_fight_yd): the same 98 yd fight with a mob by the end stops as before."""
        wd, w = self.grind_move(self.TWO_STALKERS, near=None)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("near_fight_yd 100", w.why)
        self.assertTrue([e for e in wd.events if e["event"] == "near_blocked"])
        self.assertFalse([e for e in wd.events if e["event"] == "near_crowd"])

    def test_a_fight_far_from_the_end_or_before_the_last_segment_walks_on(self):
        wd, w = started(LONG, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 5)
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        two = [walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0), "路口"), walk_seg(2, (400.0, 0.0, 0.0), (800.0, 0.0, 0.0))]
        wd, w = started(two, 0)
        self.walk_until(wd, w, 60.0)              # 60 yd before the end of the first segment
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 5)
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertIsNone(w.state()["near_target"])

    def test_after_a_fight_it_rests_until_the_healer_has_60_percent_mana(self):
        """Field report 5 asked for 60 % (was 40 %); the resume line now says what it saw."""
        wd, w = started(LONG, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 5)
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.m["Owenheal"]["mana_pct"] = 50
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 2)
        self.assertEqual(w.wait[0], "rest")
        self.assertIn("Owenheal 蓝 50%", w.wait[1])
        wd.m["Owenheal"]["mana_pct"] = 65
        wd.m["Owenblade"]["hp_pct"] = 80
        wd.step(w)
        self.assertIsNone(w.wait)
        res = [e for e in wd.events if e["event"] == "resume" and "rested_s" in e][-1]
        self.assertEqual((res["healer_mana"], res["hp"]["Owenblade"], res["still_low"]), (65, 80, None))

    def test_stop_short_yd_ends_the_move_before_its_end(self):
        """Field report 5: a trip to a camp should be able to end at its edge."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3", stop_short_yd=60)["ok"])
        self.assertEqual(w.state()["stop_short_yd"], 60.0)
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertIn("离终点", w.why)
        for _ in range(15):
            wd.advance()
        left = d3(wd.m["Owentank"]["pos"], (400.0, 0.0, 0.0))
        self.assertTrue(50.0 <= left <= 60.0, f"halted at the edge, not walked on to its step point ({left:.0f} yd)")
        two = [walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0), "路口"), walk_seg(2, (400.0, 0.0, 0.0), (800.0, 0.0, 0.0))]
        wd = World(two)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3", stop_short_yd=60)["ok"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(50.0 <= d3(wd.m["Owentank"]["pos"], (800.0, 0.0, 0.0)) <= 60.0, "only the move's last walk")
        self.assertEqual([e["n"] for e in wd.events if e["event"] == "segment_done"], [1, 2])

    def test_a_fight_module_2_called_pauses_without_a_halt_then_rest_then_on(self):
        """travel released: the guards lead (the tank's guard attacks), a halt would cut its order (review item 8)."""
        wd, w = started(LONG, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        t_fight = wd.now
        w.tick()
        self.assertEqual(w.wait[0], "fight")
        wd.step(w, 8)
        self.assertFalse(wd.sent("move_to", "Owentank", since=t_fight), "no halt, no step while the party fights")
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.m["Owenheal"]["mana_pct"] = 20
        wd.step(w, 6)
        self.assertEqual(w.wait[0], "rest", "the healer is low: rest")
        self.assertFalse(wd.sent("move_to", "Owentank", since=t_fight))
        wd.m["Owenheal"]["mana_pct"] = 80
        wd.step(w)
        self.assertIsNone(w.wait)
        self.assertTrue(wd.sent("path_plan", since=wd.now), "planned again from where it stands")
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_hit_module_2_never_called_a_hold_stops_the_main_once(self):
        wd, w = started(LONG, 6)
        wd.m["Owenblade"]["attacked"], wd.travel = True, "travelling"
        t = wd.now
        wd.step(w, 4)
        self.assertEqual(w.wait[0], "fight")
        halts = wd.sent("move_to", "Owentank", since=t)
        self.assertEqual(len(halts), 1)
        self.assertLess(d3(wd.last_move("Owentank"), wd.m["Owentank"]["pos"]), 8.0, "stopped about where it stood")

    def test_the_halt_goes_through_call_now_when_the_deps_have_it(self):
        """Supervisor msg_931eb11493bf: the halt of the main is not held by the collector's backoff pace: the walker
        sends it with deps.call_now (live.Live.call_now); deps without it (older fakes) get deps.call as before."""
        wd, w = started(LONG, 6)
        now_calls = []

        def call_now(member, tool, **a):
            now_calls.append((member, tool))
            return wd.call(member, tool, **a)
        wd.call_now = call_now
        wd.m["Owenblade"]["attacked"], wd.travel = True, "travelling"
        wd.step(w, 4)
        self.assertEqual(w.wait[0], "fight")
        self.assertEqual(now_calls, [("Owentank", "move_to")], "the halt, and only the halt")

    def test_in_a_travel_hold_the_walk_goes_on(self):
        """User rule 赶路不还手: attacked while travelling, module 2 holds fire and the party runs on."""
        wd, w = started(LONG, 6)
        wd.m["Owenfrost"]["attacked"], wd.travel = True, "hold"
        before = len(wd.sent("move_to", "Owentank"))
        wd.run(w, 20)
        self.assertIsNone(w.wait)
        self.assertGreater(len(wd.sent("move_to", "Owentank")), before)

    def test_while_module_2_decides_no_orders_go_out(self):
        """The 2 s grace sends nothing: the guards may already act on module 2's newer verdict (review item 8)."""
        wd, w = started(LONG, 6)
        wd.m["Owenfrost"]["attacked"], wd.travel = True, "travelling"
        t = wd.now
        w.tick()
        wd.step(w)
        self.assertEqual(w.wait[0], "grace")
        self.assertFalse(wd.sent(since=t), "no step, no follow in the grace")
        wd.travel = "hold"
        wd.step(w)
        self.assertIsNone(w.wait, "a hold: the walk goes on")

    def test_the_big_retreat_pauses_the_walk(self):
        wd, w = started(LONG, 4)
        wd.retreat = True
        n = len(wd.sent("move_to", "Owentank"))
        wd.step(w, 5)
        self.assertEqual(w.wait[0], "retreat")
        self.assertEqual(len(wd.sent("move_to", "Owentank")), n, "the retreat walks the party, not the long move")

    def test_after_a_big_retreat_the_move_stops_instead_of_walking_back(self):
        """Field report 6 (2026-12-07 00:31-00:33 UTC): after each retreat from Mor'Ladim (elite 35) the walk went
        on along the same road; the third time it caught the party, Owenheal and Owentank died."""
        wd, w = started(LONG, 4)
        wd.retreat, wd.retreat_why = True, "threat 15.48 >= 6.0 (strength 5.0 of 5.0)"
        wd.step(w, 6)
        self.assertEqual((w.phase, w.wait[0]), ("moving", "retreat"), "nothing stops while module 2 runs it")
        wd.retreat, wd.retreat_why = False, None
        t = wd.now
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("撤退", w.why)
        self.assertIn("15.48", w.why)
        self.assertEqual(w.state()["retreated"], {"why": "threat 15.48 >= 6.0 (strength 5.0 of 5.0)"})
        stop = [e for e in wd.events if e["event"] == "stop"][-1]
        self.assertEqual(stop["retreated"], w.state()["retreated"])
        steps = [c for c in wd.sent("move_to", "Owentank", since=t)]
        self.assertLessEqual(len(steps), 1, "at most the halt where it stands, no step back along the road")
        self.assertFalse(wd.sent("path_plan", since=t), "it did not plan the way on")

    def test_resume_after_retreat_1_walks_on_as_before(self):
        wd, w = started(LONG, 4, resume_after_retreat=1)
        wd.retreat = True
        wd.step(w, 6)
        wd.retreat = False
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertIsNone(w.state()["retreated"])

    def test_one_unread_round_is_waited_out(self):
        """The collector's look fails 1-4 times a minute per member: life None for a round is no death (review 1)."""
        wd, w = started(LONG, 4)
        wd.m["Owenfrost"]["life"] = None
        t = wd.now
        w.tick()
        self.assertEqual((w.phase, w.wait[0]), ("moving", "unread"))
        self.assertFalse(wd.sent(since=t), "no orders in a round someone is unread")
        wd.m["Owenfrost"]["life"] = "alive"
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_member_unread_for_long_stops_the_move(self):
        wd, w = started(LONG, 4)
        wd.m["Owenfrost"]["life"] = None
        wd.step(w, 8)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("读不到", w.why)

    def test_no_fresh_data_for_long_stops_the_move_and_the_main(self):
        """Module 2 or the collector stopped (one-click stop): it must not wait for ever and walk on later."""
        wd, w = started(LONG, 4)
        wd.fresh = False
        t = wd.now
        wd.step(w, 10)
        self.assertEqual(w.phase, "moving")
        wd.step(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(wd.sent("move_to", "Owentank", since=t), "the main is stopped at its last known position")

    def test_paused_time_does_not_count_for_the_straggler(self):
        """review item 7: a 45 s fight while a member lags must not end the move right after it."""
        wd, w = started(LONG, 4, straggle_max_s=20.0, **START_OFF)
        wd.m["Owenblade"]["stuck"] = True
        wd.step(w, 6)
        self.assertEqual(w.wait[0], "group")
        wd.m["Owenlight"]["attacked"], wd.travel = True, "fight"
        wd.step(w, 45)
        wd.m["Owenlight"]["attacked"], wd.travel = False, "idle"
        wd.step(w, 4)                                       # calm, rest: nobody low
        wd.m["Owenblade"]["stuck"] = False                  # he gets going as the walk resumes
        wd.step(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)


def drowning(wd, name, pos=None, left=20.0, state="draining"):
    """`name` in water with its breath bar (the snapshot's breath as the status read it), stuck where it is."""
    m = wd.m[name]
    if pos is not None:
        m["pos"] = list(pos)
    m["swimming"], m["stuck"] = True, True
    m["breath"] = {"remaining_sec": left, "max_sec": 60, "state": state}


def breathes(wd, name):
    m = wd.m[name]
    m["swimming"], m["breath"], m["stuck"] = True, None, False


# 2026-12-09 12:10:36 Hillsbrad (logs/longmove.jsonl seq 892-899): the move to (-780, -340, 19.5) set off from
# (-780, -280, 20) while Owenheal and Owenfrost stood under water at SPOT 8 yd off with 20 s of breath; it walked on,
# halted only at (-763.3, -309.8, 17.3) "等 Owenheal（离主力 33 码）" (group), and both drowned.
SPOT = (-777.6, -280.8, 12.6)
HB_START, HB_END = (-780.0, -280.0, 20.0), (-780.0, -340.0, 19.5)
HB = [walk_seg(1, HB_START, HB_END)]

# 2026-12-09 13:05-13:07 Duskwood (logs/longmove.jsonl seq 1280-1339, decide_*.jsonl): segment 4 led the main from the
# bank down a river bed (path_plan checkpoints, 8 yd swim steps, z 13.4-17.7 while the surface is about z 20); all
# five were short of air from 13:05:39 within 2 yd of the main, which kept stepping; their guards surfaced them at
# 13:06:19-22 (to z 19.5-21.7) and the walk took them down again from 13:07:00 (steps at z 6-10).
DK_RIVER = [(-10965.7, 533.2, 29.2), (-10999.8, 531.5, 16.1), (-11059.0, 467.4, 14.3), (-11111.2, 410.9, 13.4),
            (-11186.0, 287.0, 30.6)]
DK = [walk_seg(4, DK_RIVER[0], DK_RIVER[-1])]
DK_SURFACE_Z = 20.0


def river_plan(member, target):
    """The checkpoints along the river bed (every ~7.5 yd), as path_plan gave them."""
    pts = []
    for a, b in zip(DK_RIVER, DK_RIVER[1:]):
        pts += line(a, b, every=7.5)[(1 if pts else 0):]
    return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", DK_RIVER[-1]))}


def river(wd):
    """The water: swimming below DK_SURFACE_Z + 1.5, the breath bar draining a second a tick below DK_SURFACE_Z - 1."""
    for m in wd.m.values():
        z = m["pos"][2]
        m["swimming"] = z < DK_SURFACE_Z + 1.5
        if z < DK_SURFACE_Z - 1.0:
            m.setdefault("under_t", wd.now)
            m["breath"] = {"remaining_sec": max(0.0, 60.0 - (wd.now - m["under_t"])), "max_sec": 60,
                           "state": "draining"}
        else:
            m.pop("under_t", None)
            m["breath"] = None


def dk_cycle(wd, w, ticks, surface_at=30.0):
    """The Duskwood river (river()) with a stand-in for the five guards' surfacing: one stuck under water rises to the
    surface at surface_at s of breath left (W3: a halted member stands still, stage 2). -> {"short_s": ticks with
    someone short of air, "water_s": ticks in the water wait, "surfaced": stand-in surfacings}"""
    out = {"short_s": 0, "water_s": 0, "surfaced": 0}
    for _ in range(ticks):
        w.tick()
        river(wd)
        for m in wd.m.values():
            b = m.get("breath")
            if b and b["state"] == "draining" and b["remaining_sec"] <= surface_at:
                m["pos"][2], m["goal"], m["follow"] = DK_SURFACE_Z + 0.5, None, None
                out["surfaced"] += 1
        river(wd)
        out["short_s"] += any(m.get("breath") for m in wd.m.values())
        out["water_s"] += bool(w.wait and w.wait[0] == "water")
        if w.phase != "moving":
            break
        wd.advance()
    return out


@old_step
class WaterDuskwood(unittest.TestCase):
    """W5 with the Duskwood evidence (Supervisor msg_f6a3591e5bf6): the main itself and everyone near it short of air.
    Review-breath-w1-w5-20261209 item 3: 3f4d9e6 stopped the main in the water and all five waited for their guards'
    surfacing at 30 s (this river with that stand-in: 21 water halts of ~32 s, 671 s with someone short of air, 731 s
    to arrive; 2ffe527 without W5: 265 s, 122 s short of air). Now the main short of air goes back to its last point
    with air, and the second dive near the first stops the move there (the route lies on the river bed). W6a taken out
    (no_floor): these are W5's own way back up when no water surface is known (with W6a this river is crossed at the
    surface: SwimSurface)."""

    def setUp(self):
        patcher = mock.patch.object(Walker, "_swim_floor", no_floor)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.wd = World(DK, start=DK_RIVER[0])
        self.wd.path_plan = river_plan
        self.w = walker(self.wd, **START_OFF)
        self.assertTrue(self.w.start("0:-11186,287,30.6")["ok"])

    def test_the_main_goes_back_to_where_it_last_breathed_and_nobody_steps_on(self):
        wd, w = self.wd, self.w
        first = None
        for _ in range(10):
            w.tick()
            river(wd)
            if first is None and w.wait and w.wait[0] == "water":
                first = wd.now
                self.assertIn("Owentank 在水下（主力自己", w.wait[1])
                self.assertIn("主力回到最后能呼吸的点", w.wait[1])
            wd.advance()
        self.assertIsNotNone(first, "the walk took them under")
        halt = next(e for e in wd.events if e["event"] == "halt")
        self.assertTrue(halt["air"])
        self.assertGreaterEqual(halt["at"][2], DK_SURFACE_Z - 1.0, "a point where its bar did not drain")
        self.assertLess(halt["at"][2] - DK_SURFACE_Z, 1.5, "... in the water at the surface (the bank is higher)")
        self.assertLessEqual(halt["yd"], config.DEFAULTS["water_air_yd"])
        mv = next(c[3] for c in wd.sent("move_to", "Owentank") if c[0] == halt["t"])
        self.assertLess(d3([mv[k] for k in "xyz"], halt["at"]), 0.1, "the halt's move_to goes there")
        dive = next(e for e in wd.events if e["event"] == "dive")
        self.assertEqual((dive["n"], dive["air"]), (1, halt["at"]))
        steps = [e for e in wd.events if e["event"] == "step" and first <= e["t"] < wd.now - 2]
        self.assertEqual(steps, [], "no new step while anyone is short of air")
        self.assertFalse([c for c in wd.sent("follow") if c[0] >= first and c[0] < wd.now - 2],
                         "no follow to anyone while the walk waits for air")
        self.assertTrue([e for e in wd.events if e["event"] == "resume" and e.get("key") == "water"],
                        "everyone breathes again within a few seconds: the walk goes on")
        resume = next(e for e in wd.events if e["event"] == "resume" and e.get("key") == "water")
        self.assertLessEqual(resume["after_s"], 5.0)

    def test_the_second_dive_stops_the_move_where_it_breathes(self):
        wd, w = self.wd, self.w
        got = dk_cycle(wd, w, 900)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("主力第 2 次", w.why)
        self.assertIn("这段路线在水下", w.why)
        self.assertIn("回到最后能呼吸的点", w.why)
        self.assertIn("交回执行者", w.why)
        halts = [e for e in wd.events if e["event"] == "halt"]
        self.assertEqual([h.get("air") for h in halts], [True, True], "both times back to where it breathed")
        after = round(wd.now - 1000.0)
        # the fixed numbers of this river (731 s, 21 halts, 671 s short of air before)
        self.assertLessEqual(after, 15, got)
        self.assertLessEqual(got["short_s"], 6, got)
        self.assertEqual(got["surfaced"], 0, "nobody had to wait for its guard's surfacing")
        for _ in range(3):                                   # after the stop: the main gets there, the rest follow
            wd.advance()
            river(wd)
        self.assertEqual(d3(wd.m["Owentank"]["pos"], halts[-1]["at"]) < 0.5, True)
        self.assertFalse([n for n, m in wd.m.items() if m.get("breath")], "everyone breathes")

    def test_a_dive_far_from_the_last_counts_from_one_again(self):
        """One stuck_reset_yd (20) on along the walk a dive is a new place: no stop for it."""
        wd, w = self.wd, self.w
        for _ in range(8):                                  # the first dive and back up
            w.tick()
            river(wd)
            wd.advance()
        dive = next(e for e in wd.events if e["event"] == "dive")
        w.w["dive"]["at"] = [dive["at"][0] + 25.0, dive["at"][1], dive["at"][2]]   # as if it dived 25 yd back
        dk_cycle(wd, w, 6)
        dives = [e["n"] for e in wd.events if e["event"] == "dive"]
        self.assertEqual(dives[:2], [1, 1])
        self.assertEqual(w.phase, "moving", w.why)


# W6a (Supervisor msg_dc6439b3ec7c): the step points of 13:05:39-13:06:21 and 13:07:07-13:07:17 (logs/longmove.jsonl
# seq 1281-1323, 1332-1339: z 17.8 down to 13.4, then 7.5 down to 6.2; the surface about z 20, where they breathed
# at 13:06:22 / 13:07:50, z 17.9-21.7), one river here, then the far bank (land) at z 26.
DK_BED = [(-10999.8, 531.5, 16.1), (-11030.0, 498.7, 17.8), (-11059.0, 467.4, 14.3), (-11084.0, 440.3, 13.7),
          (-11111.2, 410.9, 13.4), (-11160.0, 350.0, 10.0), (-11208.6, 291.5, 10.2), (-11232.1, 291.6, 6.2),
          (-11253.7, 291.7, 8.6), (-11300.0, 291.7, 26.0)]
DK_SWIM = [walk_seg(4, (-10999.8, 531.5, 20.5), DK_BED[-1])]


def bed_plan(member, target):
    pts = []
    for a, b in zip(DK_BED, DK_BED[1:]):
        pts += line(a, b, every=7.5)[(1 if pts else 0):]
    return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", DK_BED[-1]))}


def bed_river(wd):
    """The river between the banks (x -10990 .. -11280): swimming below DK_SURFACE_Z + 1.5, the bar draining a second a
    tick below DK_SURFACE_Z - 1; beyond it land."""
    for m in wd.m.values():
        x, z = m["pos"][0], m["pos"][2]
        water = -11280.0 < x < -10990.0
        m["swimming"] = water and z < DK_SURFACE_Z + 1.5
        if water and z < DK_SURFACE_Z - 1.0:
            m.setdefault("under_t", wd.now)
            m["breath"] = {"remaining_sec": max(0.0, 60.0 - (wd.now - m["under_t"])), "max_sec": 60,
                           "state": "draining"}
        else:
            m.pop("under_t", None)
            m["breath"] = None


def seg2(p, a, b):
    """2D distance from p to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    u = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - (a[0] + u * dx), p[1] - (a[1] + u * dy))


def no_floor(self, mem, mp):
    """W6a taken out (the walker as in 1fc9150)."""
    self.w["swim_floor"] = None
    return None


class SwimSurface(unittest.TestCase):
    """W6a (Supervisor msg_dc6439b3ec7c; not field-tested yet): while the main swims its steps' z is not lower than the
    water's surface (the highest z of a member swimming near it who breathes, less 1 yd; before one is seen the main's z
    when its swimming turned true); x, y as before; forgotten ashore or 150 yd from where it was seen; nothing changes
    while the main does not swim."""

    def river(self, patch=None):
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        if patch:
            with mock.patch.object(Walker, "_swim_floor", patch):
                wd.run(w, 150, each=bed_river)
        else:
            wd.run(w, 150, each=bed_river)
        return wd, w

    def test_duskwood_the_steps_swim_at_the_surface(self):
        wd, w = self.river()
        self.assertEqual(w.phase, "arrived", w.why)
        swim = [e for e in wd.events if e["event"] == "step" and "swim_z" in e]
        self.assertGreater(len(swim), 20, "the river crossing is done by raised steps")
        moves = [c for c in wd.sent("move_to", "Owentank")]
        in_water = [c for c in moves if -11280.0 < c[3]["x"] < -10995.0 and c[3]["z"] < 26.0]
        self.assertTrue(in_water)
        self.assertGreaterEqual(min(c[3]["z"] for c in in_water), 19.0, "never below the surface (about z 20) - 1")
        for e in swim:
            self.assertEqual((e["swim_z"], e["to"][2]), (19.5, 19.5), e)       # a member breathing at z 20.5, less 1
            self.assertLess(e["path_z"], 19.5, e)
            on_path = min(seg2(e["to"], a, b) for a, b in zip(DK_BED, DK_BED[1:]))
            self.assertLess(on_path, 0.6, f"x, y as path_plan gives them: {e}")
        self.assertFalse([e for e in wd.events if e["event"] == "wait" and e.get("key") == "water"], "nobody under")
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"])
        sets = [e for e in wd.events if e["event"] == "swim_surface"]
        self.assertEqual([(e["state"], e.get("how"), e.get("why")) for e in sets],
                         [("set", "seen", None), ("end", "seen", "ashore")])
        self.assertEqual((sets[0]["z"], sets[0]["floor_z"]), (20.5, 19.5))

    def test_duskwood_without_it_the_steps_go_down_the_river_bed(self):
        """The reproduction: as on main 2ffe527 (no W6a, no W5) the steps follow the bed down to z 6-14 (13:05-13:07);
        with W5 alone (1fc9150) the first step below the surface takes them under and W5 holds the walk."""
        with mock.patch.object(Walker, "_under_water", lambda self_, mem, mp: []):
            wd, w = self.river(patch=no_floor)
        zs = [c[3]["z"] for c in wd.sent("move_to", "Owentank") if -11280.0 < c[3]["x"] < -10995.0]
        self.assertLess(min(zs), 14.0, zs)
        self.assertLess(min(zs), 7.0, "down to the 13:07:11 points (z 6.2)")
        wd, w = self.river(patch=no_floor)
        zs = [c[3]["z"] for c in wd.sent("move_to", "Owentank") if -11280.0 < c[3]["x"] < -10995.0]
        self.assertLess(min(zs), 19.0, zs)
        self.assertTrue([e for e in wd.events if e["event"] == "wait" and e.get("key") == "water"])
        self.assertFalse([e for e in wd.events if e["event"] == "step" and "swim_z" in e])

    def test_w5_halts_the_main_on_the_floor_not_under_water(self):
        """Supervisor msg_27792d83f292: W5's halt point under a W6a floor is the main's x, y on that floor (z 19.5 here,
        just under the surface), not the point under water where it stands; with no floor known, where it stands."""
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        pushed = {}

        def each(x):
            bed_river(x)
            set_ = [e for e in x.events if e["event"] == "swim_surface" and e["state"] == "set"]
            if not pushed and set_ and -11200.0 < x.m["Owentank"]["pos"][0] < -11060.0:
                x.m["Owentank"]["pos"][2] = 12.0              # under water all the same (a current, a dive)
                x.m["Owentank"]["goal"] = None
                pushed["t"], pushed["at"] = x.now, list(x.m["Owentank"]["pos"])
                bed_river(x)
        wd.run(w, 150, each=each)
        self.assertTrue(pushed, "the main reached the river with a floor known")
        halts = [e for e in wd.events if e["event"] == "halt" and e["t"] >= pushed["t"]]
        self.assertTrue(halts, "W5 halted the main")
        self.assertEqual(halts[0]["at"][2], 19.5, halts[0])
        self.assertLess(math.hypot(halts[0]["at"][0] - pushed["at"][0], halts[0]["at"][1] - pushed["at"][1]),
                        RUN + 0.5, "x, y where it was")
        self.assertEqual(Walker._at_floor(w, [1.0, 2.0, 3.0], {"swim_floor": None}), [1.0, 2.0, 3.0])
        self.assertEqual(Walker._at_floor(w, [1.0, 2.0, 25.0], {"swim_floor": 19.5}), [1.0, 2.0, 25.0])
        self.assertEqual(Walker._at_floor(w, [1.0, 2.0, 12.0], {"swim_floor": 19.5}), [1.0, 2.0, 19.5])

    def test_the_state_and_the_brief_say_so(self):
        from longmove.engine import brief_of
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        wd.run(w, 6, each=bed_river)
        want = "按水面 z 19.5 游（Owentank 在 z 20.5 能呼吸）"
        self.assertEqual((w.state()["swim"], brief_of(w.state())["swim"]), (want, want))
        wd.run(w, 150, each=bed_river)
        self.assertEqual(w.phase, "arrived")
        self.assertNotIn("swim", w.state())
        self.assertNotIn("swim", brief_of(w.state()))

    def test_not_swimming_nothing_changes(self):
        """The same walks with W6a taken out: the same calls and events, word for word (a pond a follower swims in
        included: only the main's swimming counts)."""
        for setup in (None, "follower"):
            runs = []
            for patch in (None, no_floor):
                wd = World(LONG)
                if setup == "follower":
                    wd.m["Owenblade"].update(swimming=True, breath=None)
                w = walker(wd)
                self.assertTrue(w.start("0:1,2,3")["ok"])
                if patch:
                    with mock.patch.object(Walker, "_swim_floor", patch):
                        wd.run(w, 120)
                else:
                    wd.run(w, 120)
                self.assertEqual(w.phase, "arrived", w.why)
                runs.append((wd.calls, wd.events))
            self.assertEqual(runs[0][0], runs[1][0], setup)
            self.assertEqual(runs[0][1], runs[1][1], setup)

    # ---- the surface itself (Walker._swim_floor) ----
    def floor_walker(self):
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        return wd, w

    def mem(self, wd, **who):
        """The view's members with {name: (pos, swimming, breath state or None)}."""
        out = {n: dict(m, swimming=False, breath=None) for n, m in wd.view()["members"].items()}
        for n, (pos, swimming, state) in who.items():
            out[n].update(pos=list(pos), swimming=swimming,
                          breath={"remaining_sec": 40, "max_sec": 60, "state": state} if state else None)
        return out

    def test_before_a_breathing_swimmer_is_seen_the_main_s_entry_z(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 18.0]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=(mp, False, None)), mp))
        mp2 = [3.0, 0.0, 16.5]
        got = w._swim_floor(self.mem(wd, Owentank=(mp2, True, "draining")), mp2)   # it dives as it goes in
        self.assertEqual((got, w.w["surf"]["how"]), (16.5, "entry"))
        got = w._swim_floor(self.mem(wd, Owentank=(mp2, True, "draining"), Owenheal=((5, 0, 20.4), True, "recovering")),
                            mp2)
        self.assertEqual((round(got, 1), w.w["surf"]["how"], w.w["surf"]["who"]), (19.4, "seen", "Owenheal"))

    def test_a_walker_that_starts_in_the_water_has_no_entry_z(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 16.5]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining")), mp))

    def test_who_counts_the_highest_who_breathes_near_the_main(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 15.0]
        mem = self.mem(wd, Owentank=(mp, True, "draining"), Owenheal=((3, 0, 19.0), True, None),
                       Owenfrost=((4, 0, 21.0), True, "draining"),        # under water: not the surface
                       Owenlight=((60, 0, 25.0), True, None),             # 60 yd off: other water
                       Owenblade=((2, 0, 23.0), False, None))             # ashore
        self.assertEqual(w._swim_floor(mem, mp), 18.0)
        mem["Owenfrost"]["breath"] = None                                 # it breathes at 21: the highest now
        self.assertEqual(w._swim_floor(mem, mp), 20.0)
        mem["Owenfrost"]["pos"] = [4.0, 0.0, 19.5]                        # a lower reading does not lower it
        self.assertEqual(w._swim_floor(mem, mp), 20.0)

    def test_forgotten_ashore_or_150_yd_on(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 19.0]                         # it breathes 2 yd under Owenheal (within SURFACE_ABOVE_YD)
        mem = self.mem(wd, Owentank=(mp, True, None), Owenheal=((3, 0, 21.0), True, None))
        self.assertEqual(w._swim_floor(mem, mp), 20.0)
        far = [160.0, 0.0, 12.0]
        mem = self.mem(wd, Owentank=(far, True, None))
        self.assertEqual(w._swim_floor(mem, far), 11.0, "150 yd on: the surface seen here (the main breathes at 12)")
        ends = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "end"]
        self.assertEqual([e["why"] for e in ends], ["far"])
        land = [155.0, 0.0, 14.0]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=(land, False, None)), land))
        self.assertIsNone(w.w["surf"])
        self.assertEqual(wd.events[-1]["why"], "ashore")

    def test_someone_breathing_at_the_floor_keeps_the_surface_on(self):
        """The main the floor holds 1 yd under the surface still breathes there: the surface goes with it, 300 yd on it
        is the same (no forget-and-re-seed that would sink the floor a yard each time); one breathing 2 yd lower does
        not keep it."""
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 20.0]
        self.assertEqual(w._swim_floor(self.mem(wd, Owentank=(mp, True, None), Owenheal=((2, 0, 21.0), True, None)), mp),
                         20.0)
        for x in range(10, 310, 10):
            p = [float(x), 0.0, 20.0]
            self.assertEqual(w._swim_floor(self.mem(wd, Owentank=(p, True, None)), p), 20.0, x)
        self.assertFalse([e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "end"])
        for x in range(310, 480, 10):
            p = [float(x), 0.0, 18.0]
            got = w._swim_floor(self.mem(wd, Owentank=(p, True, None)), p)
        self.assertEqual(got, 17.0, "lower water: forgotten 150 yd on, seen again at its own level")

    def test_only_z_changes_in_the_step_sent(self):
        wd, w = self.floor_walker()
        w.w.update(target=[100.0, 0.0, 0.0], swim_floor=19.5)
        w._send_step([0.0, 0.0, 19.5], [8.0, 1.5, 13.6])
        self.assertEqual(wd.sent("move_to", "Owentank")[-1][3], {"x": 8.0, "y": 1.5, "z": 19.5})
        self.assertEqual(w.w["sent"], [8.0, 1.5, 13.6], "the walk keeps the point in the path's frame")
        w._send_step([0.0, 0.0, 19.5], [8.0, 1.5, 22.0])                  # above the floor: as it is
        self.assertEqual(wd.sent("move_to", "Owentank")[-1][3], {"x": 8.0, "y": 1.5, "z": 22.0})
        w.w["swim_floor"] = None
        w._send_step([0.0, 0.0, 19.5], [8.0, 1.5, 13.6])
        self.assertEqual(wd.sent("move_to", "Owentank")[-1][3], {"x": 8.0, "y": 1.5, "z": 13.6})


# W6a fix round (reviews/review-breath-w6a-20261209.md item 1, Supervisor msg_73b10123f57e decision 1): the two times
# the party went under at 13:05-13:07 Duskwood, each by the 40 yd step sent on the bank (logs/longmove.jsonl seq 1280:
# (-10965.7, 533.2, 29.2) -> (-10999.8, 531.5, 16.1); seq 1331: (-11186.0, 287.0, 30.6) -> (-11208.6, 291.5, 10.2)).
# The water there (decide_*.jsonl 13:06:22-35 / 13:07:45-50): the bar drains below z 19.3 / 17.9, swimmers float at
# z 21.7 / 20.3; the main's first status saying "swimming" came with the bar already draining (z 16.9 / 17.2).
BANKS = {
    1280: dict(path=[(-10965.7, 533.2, 29.2), (-10985.0, 532.3, 23.0), (-10992.0, 532.0, 21.0)] + DK_BED,
               water=(-11280.0, -10990.0), line=19.3, float_z=21.7),
    1331: dict(path=[(-11186.0, 287.0, 30.6), (-11196.0, 289.0, 21.0), (-11208.6, 291.5, 10.2), (-11232.1, 291.6, 6.2),
                     (-11253.7, 291.7, 8.6), (-11275.0, 291.7, 19.0), (-11300.0, 291.7, 26.0)],
               water=(-11280.0, -11195.0), line=17.9, float_z=20.3),
}


class BankWorld(World):
    """A walk from the bank across one river (BANKS): the server keeps a swimmer at the surface (float_z: no higher in
    the water; a move_to above it ends once x, y are reached); each member's status (swimming, breath) is the one of a
    tick before, status_age_s 1.0, as the collector reads it with the last round's look (the incident's first
    "swimming" came 1 s deep); a guard stand-in surfaces one whose bar drains at 20 s left, or at 30 s after 10 s still
    (W3). under[name]: seconds with the bar draining, low[name]: least seconds left, surfacings: stand-in surfacings."""

    def __init__(self, site):
        self.site = BANKS[site]
        p = self.site["path"]
        super().__init__([walk_seg(4, p[0], p[-1])], start=p[0])
        self.path_plan = self.bank_plan
        self.prev = {n: list(m["pos"]) for n, m in self.m.items()}
        self.left = {n: 60.0 for n in self.m}
        self.under, self.low = {n: 0 for n in self.m}, {n: 60.0 for n in self.m}
        self.track, self.rising, self.surfacings = {n: [] for n in self.m}, set(), 0
        self.status()

    def bank_plan(self, member, target):
        pts = []
        for a, b in zip(self.site["path"], self.site["path"][1:]):
            pts += line(a, b, every=7.5)[(1 if pts else 0):]
        return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", self.site["path"][-1]))}

    def wet(self, p):
        return self.site["water"][0] < p[0] < self.site["water"][1]

    def status(self):
        for n, m in self.m.items():
            p = self.prev[n]
            swim = self.wet(p) and p[2] < self.site["float_z"] + 0.3
            m["swimming"], m["status_age_s"] = swim, 1.0
            if swim and p[2] < self.site["line"]:
                self.left[n] = max(0.0, self.left[n] - 1.0)
                self.under[n] += 1
                self.low[n] = min(self.low[n], self.left[n])
                m["breath"] = {"remaining_sec": self.left[n], "max_sec": 60, "state": "draining"}
            else:
                self.left[n] = min(60.0, self.left[n] + 10.0)
                m["breath"] = None if self.left[n] >= 60 else {"remaining_sec": self.left[n], "max_sec": 60,
                                                               "state": "recovering"}

    def guards(self):
        for n, m in self.m.items():
            tr = self.track[n] = (self.track[n] + [list(m["pos"])])[-11:]
            b = m.get("breath") or {}
            if b.get("state") != "draining":
                self.rising.discard(n)
                continue
            still = len(tr) >= 11 and max(d3(q, m["pos"]) for q in tr) < 1.0
            if n in self.rising or b["remaining_sec"] <= 20 or (b["remaining_sec"] <= 30 and still):
                self.surfacings += n not in self.rising
                self.rising.add(n)
                m["goal"], m["follow"] = [m["pos"][0], m["pos"][1], m["pos"][2] + 30.0], None

    def advance(self, dt=1.0):
        self.prev = {n: list(m["pos"]) for n, m in self.m.items()}
        super().advance(dt)
        top = self.site["float_z"]
        for m in self.m.values():
            if self.wet(m["pos"]) and m["pos"][2] > top:
                m["pos"][2] = top
                g = m.get("goal")
                if g and g[2] > top and abs(g[0] - m["pos"][0]) + abs(g[1] - m["pos"][1]) < 0.5:
                    m["goal"] = None
        self.status()

    def cross(self, w, ticks=200):
        p = self.site["path"][-1]
        assert w.start(f"0:{p[0]},{p[1]},{p[2]}")["ok"]
        for _ in range(ticks):
            w.tick()
            self.guards()
            if w.phase != "moving":
                return
            self.advance()


@old_step
class WaterBankEntry(unittest.TestCase):
    """Item 1 (Supervisor msg_73b10123f57e decision 1): a) before anyone is seen breathing at the surface, the floor is
    the main's z where its status last said "not swimming" less 1 yd (the bank's edge, above the surface's breath line,
    not the main's z one tick deep); b) the tick the main starts to swim, the step it walks goes again at the floor. With
    28bcfcf the review's replay of these two entries had all five under water 28-30 s each (their guards' surfacing at
    30 s); here at most 2 s and nobody surfaced by a guard."""

    def cross(self, site):
        wd = BankWorld(site)
        w = walker(wd, **START_OFF)
        wd.cross(w)
        return wd, w

    def check_crossing(self, wd, w, line):
        self.assertEqual(w.phase, "arrived", w.why)
        first = next(e for e in wd.events if e["event"] == "step")
        self.assertLess(first["to"][2], line, "the bank's 40 yd step goes to the river bed: not this item")
        self.assertNotIn("swim_z", first)
        sets = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "set"]
        self.assertEqual((sets[0]["how"], sets[0]["src"]), ("entry", "dry"), sets[0])
        self.assertGreaterEqual(sets[0]["floor_z"], line + 0.5, "the entry floor is above the breath line")
        self.assertAlmostEqual(sets[0]["floor_z"], sets[0]["z"] - 1.0, places=1)
        self.assertLessEqual(max(wd.under.values()), 2, wd.under)
        self.assertEqual(wd.surfacings, 0, "no guard had to surface anyone")
        self.assertGreaterEqual(min(wd.low.values()), 57.0)
        waits = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "water"]
        self.assertLessEqual(sum(e["after_s"] for e in waits), 2.0, waits)
        t_set = sets[0]["t"]
        swim = [e for e in wd.events if e["event"] == "step" and e["t"] >= t_set and wd.wet(e["to"])]
        self.assertTrue(swim)
        self.assertGreaterEqual(min(e["to"][2] for e in swim), line + 0.5, "no step under the breath line")
        return sets

    def test_seq_1280_the_bank_step_into_the_river(self):
        wd, w = self.cross(1280)
        sets = self.check_crossing(wd, w, 19.3)
        self.assertGreater(sets[0]["z"], 21.0, "where its status last said dry: the bank's edge")

    def test_seq_1331_the_step_is_sent_again_at_the_floor(self):
        wd, w = self.cross(1331)
        sets = self.check_crossing(wd, w, 17.9)
        lift = [e for e in wd.events if e["event"] == "step" and e.get("lift")]
        self.assertEqual(len(lift), 1, "b): the step sent on the bank, again at the floor")
        first = next(e for e in wd.events if e["event"] == "step")
        self.assertEqual((lift[0]["t"], lift[0]["again"]), (sets[0]["t"], True))
        self.assertEqual(lift[0]["to"][:2], first["to"][:2], "x, y of the step it walked")
        self.assertEqual((lift[0]["to"][2], lift[0]["swim_z"]), (sets[0]["floor_z"], sets[0]["floor_z"]))
        mv = [c for c in wd.sent("move_to", "Owentank") if c[0] == lift[0]["t"]]
        self.assertEqual(len(mv), 1)
        self.assertAlmostEqual(mv[0][3]["z"], sets[0]["floor_z"], delta=0.06)

    def test_without_the_fix_the_entry_floor_is_under_the_breath_line(self):
        """The reproduction (entry as in 28bcfcf: the main's z the tick its swimming turned true; no step sent again):
        the floor lies under the breath line and the five wait under water for their guards."""
        def old_entry(self_, mem, mp):
            self_.main_dry = None                        # no dry point: the entry is the main's z (src here)
            self_.w.pop("swim_start", None)
            out = real(self_, mem, mp)
            self_.w.pop("swim_start", None)
            return out
        real = Walker._swim_floor
        with mock.patch.object(Walker, "_swim_floor", old_entry):
            wd, w = self.cross(1331)
        sets = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "set"]
        self.assertLess(sets[0]["floor_z"], 17.9, sets[0])
        self.assertGreaterEqual(max(wd.under.values()), 25, wd.under)
        self.assertGreater(wd.surfacings, 0)

    def test_the_lift_waits_for_the_backoff(self):
        """b) while the collector backs off (_held): the step goes again on the first tick the spacing allows."""
        wd = World(LONG)
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        for m in wd.m.values():
            m["swimming"] = True                      # in water now; Owenheal breathes 3 yd above the path (z 0)
        wd.m["Owenheal"]["pos"][2] = 3.0
        with mock.patch.object(Walker, "_held", lambda self_, n: True):
            w.tick()
        self.assertEqual(w.w["swim_floor"], 2.0)
        self.assertFalse([e for e in wd.events if e["event"] == "step" and e.get("lift")], "not while held")
        self.assertTrue(w.w.get("swim_start"))
        wd.advance()
        w.tick()
        lift = [e for e in wd.events if e["event"] == "step" and e.get("lift")]
        self.assertEqual([(e["t"], e["to"][2]) for e in lift], [(wd.now, 2.0)])
        self.assertNotIn("swim_start", w.w)


class SwimFixRound(unittest.TestCase):
    """The other items of reviews/review-breath-w6a-20261209.md (Supervisor msg_73b10123f57e)."""
    floor_walker = SwimSurface.floor_walker
    mem = SwimSurface.mem

    # item 2: the samples
    def test_a_sample_counts_only_with_a_status_at_most_1_5_s_older_than_its_position(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 15.0]
        mem = self.mem(wd, Owentank=(mp, True, "draining"), Owenheal=((3, 0, 21.0), True, None))
        mem["Owenheal"]["status_age_s"] = 2.0                 # a diver read with an old "no bar" status
        self.assertIsNone(w._swim_floor(mem, mp))
        mem["Owenheal"]["status_age_s"] = 1.5
        self.assertEqual(w._swim_floor(mem, mp), 20.0)
        mem["Owenheal"]["status_age_s"] = None                # never read
        wd2, w2 = self.floor_walker()
        self.assertIsNone(w2._swim_floor(mem, mp))

    def test_while_the_main_swims_and_breathes_no_sample_more_than_3_yd_above_it(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 19.0]
        mem = self.mem(wd, Owentank=(mp, True, None), Owenheal=((3, 0, 22.5), True, None),   # just ashore, say
                       Owenfrost=((4, 0, 21.9), True, None))
        self.assertEqual(w._swim_floor(mem, mp), 20.9, "Owenheal 3.5 yd above it does not count, Owenfrost does")
        mem["Owentank"]["status_age_s"] = 2.0                 # the main's own air not known: no cap
        wd2, w2 = self.floor_walker()
        self.assertEqual(w2._swim_floor(mem, mp), 21.5)
        mem["Owentank"].update(status_age_s=0.2, breath={"remaining_sec": 40, "max_sec": 60, "state": "draining"})
        wd3, w3 = self.floor_walker()
        self.assertEqual(w3._swim_floor(mem, mp), 21.5, "the main short of air: no cap either")

    # item 1 a): the entry floor, item 8: a lower sample replaces it on two ticks in a row only
    def test_the_entry_floor_is_the_last_dry_z_less_1(self):
        wd, w = self.floor_walker()
        w.main_dry = {"pos": [-2.0, 0.0, 22.2], "map": 0, "t": wd.now - 1.0}
        mp = [0.0, 0.0, 18.0]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=(mp, False, None)), mp))
        mp = [3.0, 0.0, 16.5]
        got = w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining")), mp)
        self.assertEqual((round(got, 1), w.w["surf"]["how"], w.w["surf"]["src"]), (21.2, "entry", "dry"))
        self.assertTrue(w.w.get("swim_start"))
        wd2, w2 = self.floor_walker()                         # a dry point on another map / 40 yd off: the main's z
        w2.main_dry = {"pos": [-2.0, 0.0, 22.2], "map": 1, "t": wd.now}
        w2._swim_floor(self.mem(wd2, Owentank=([0.0, 0.0, 18.0], False, None)), [0.0, 0.0, 18.0])
        self.assertEqual(w2._swim_floor(self.mem(wd2, Owentank=(mp, True, "draining")), mp), 16.5)
        self.assertEqual(w2.w["surf"]["src"], "here")

    def test_air_track_keeps_where_the_status_said_dry(self):
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 4)
        w.tick()
        before = list(wd.m["Owentank"]["pos"])                 # what this tick read
        wd.advance()
        wd.m["Owentank"].update(swimming=False, status_age_s=1.0)   # read with the look of a tick before
        w.tick()
        self.assertLess(d3(w.main_dry["pos"], before), 0.01, (w.main_dry, before))

    def test_a_lower_sample_replaces_the_entry_only_when_it_stays(self):
        wd, w = self.floor_walker()
        w.main_dry = {"pos": [-2.0, 0.0, 22.2], "map": 0, "t": wd.now}
        w._swim_floor(self.mem(wd, Owentank=([0.0, 0.0, 22.0], False, None)), [0.0, 0.0, 22.0])
        mp = [3.0, 0.0, 17.0]
        dive = self.mem(wd, Owentank=(mp, True, "draining"), Owenfrost=((4, 0, 18.1), True, None))
        w.view_now = {"ts": wd.now + 1.0}                     # one record a tick (follow-up low 2: by the view's ts)
        self.assertEqual(round(w._swim_floor(dive, mp), 1), 21.2, "one diver read with a stale bar: entry stays")
        dive2 = self.mem(wd, Owentank=(mp, True, "draining"), Owenblade=((4, 0, 19.0), True, None))
        w.view_now = {"ts": wd.now + 2.0}
        self.assertEqual(round(w._swim_floor(dive2, mp), 1), 21.2, "another one lower the next tick: still")
        w.view_now = {"ts": wd.now + 3.0}
        self.assertEqual(round(w._swim_floor(dive2, mp), 1), 18.0, "the same one at the same z again: it floats")
        self.assertEqual(w.w["surf"]["how"], "seen")
        wd2, w2 = self.floor_walker()
        w2.main_dry = {"pos": [-2.0, 0.0, 22.2], "map": 0, "t": wd.now}
        w2._swim_floor(self.mem(wd2, Owentank=([0.0, 0.0, 22.0], False, None)), [0.0, 0.0, 22.0])
        up = self.mem(wd2, Owentank=(mp, True, "draining"), Owenheal=((4, 0, 22.6), True, None))
        self.assertEqual(round(w2._swim_floor(up, mp), 1), 21.6, "a higher one at once")

    # item 3: in the W5 wait the main goes up again to a floor found or raised
    def test_the_w5_wait_raises_the_main_again_to_a_new_floor(self):
        wd = World(LONG)
        main = wd.m["Owentank"]
        main.update(swimming=True, status_age_s=2.0)          # swimming from the start (no entry), not a sample
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        drowning(wd, "Owentank", left=40.0)
        main["pos"][2] = -6.0
        w.tick()
        self.assertEqual((w.wait or ("",))[0], "water")
        halts = [e for e in wd.events if e["event"] == "halt"]
        self.assertFalse([h for h in halts if h.get("floor")], "no floor known yet")
        h = wd.m["Owenheal"]
        h.update(pos=[main["pos"][0] - 3.0, main["pos"][1], -1.0], swimming=True, breath=None, stuck=True)
        for z, want in ((-1.0, -2.0), (-0.7, None), (-0.4, -1.4)):
            h["pos"][2] = z
            n = len([e for e in wd.events if e["event"] == "halt"])
            w.tick()
            new = [e for e in wd.events if e["event"] == "halt"][n:]
            if want is None:
                self.assertEqual(new, [], "raised by less than 0.5 yd: no halt")
            else:
                self.assertEqual([(e["at"][2], e.get("floor")) for e in new], [(want, True)])
                self.assertEqual(new[0]["at"][:2], [round(main["pos"][0], 1), round(main["pos"][1], 1)])
                self.assertIn(f"主力上浮到水面 z {want:.1f}", w.wait[1])

    # item 5: the other halts under a floor
    def swimming_main(self):
        """A main swimming 4 yd under a known floor, breathing (between the breath line and the floor)."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        main = wd.m["Owentank"]
        for n, m in wd.m.items():
            m.update(swimming=True, breath=None)
        main["pos"][2] = -2.5                       # 2.5 yd under the others, 3 under Owenheal (SURFACE_ABOVE_YD)
        wd.m["Owenheal"]["pos"][2] = 0.5
        w.tick()
        self.assertEqual(w.w["swim_floor"], -0.5)
        return wd, w

    def test_a_fight_pause_halts_the_main_on_the_floor(self):
        wd, w = self.swimming_main()
        wd.m["Owenlight"]["attacked"] = True
        w.tick()
        self.assertEqual(w.wait[0], "fight")
        halt = [e for e in wd.events if e["event"] == "halt"][-1]
        self.assertEqual((halt["at"][2], halt.get("floor")), (-0.5, True))

    def test_a_stop_and_an_abort_halt_the_main_on_the_floor(self):
        wd, w = self.swimming_main()
        w.stop()
        w.tick()
        self.assertEqual(w.phase, "stopped")
        halt = [e for e in wd.events if e["event"] == "halt"][-1]
        self.assertEqual((halt["at"][2], halt.get("floor")), (-0.5, True))
        wd, w = self.swimming_main()
        w.abort("x")
        halt = [e for e in wd.events if e["event"] == "halt"][-1]
        self.assertEqual((halt["at"][2], halt.get("floor")), (-0.5, True))
        wd, w = self.swimming_main()
        wd.m["Owentank"]["swimming"] = False                  # its status says it left the water: where it stands
        w.stop()
        w.tick()
        halt = [e for e in wd.events if e["event"] == "halt"][-1]
        self.assertNotIn("floor", halt)

    # item 6: an end under the floor
    def deep_end(self, z):
        end = (-11150.0, 360.0, z)
        pts = [(-10999.8, 531.5, 16.1), (-11030.0, 498.7, 17.8), (-11059.0, 467.4, 14.3), (-11111.2, 410.9, 13.4), end]
        wd = World([walk_seg(1, (-10999.8, 531.5, 20.5), end)], start=(-10999.8, 531.5, 20.5))

        def plan(member, target):
            here = wd.m[member]["pos"]
            k = min(range(len(pts)), key=lambda j: d3(pts[j], here))
            seq = [tuple(here)] + pts[k:] if k < len(pts) - 1 else [tuple(here), pts[-1]]
            out = []
            for a, b in zip(seq, seq[1:]):
                out += line(a, b, every=7.5)[(1 if out else 0):]
            return {"status": "complete", "checkpoints": out, "actual_end": dict(zip("xyz", end))}
        wd.path_plan = plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start(f"0:{end[0]},{end[1]},{end[2]}")["ok"])
        wd.run(w, 200, each=bed_river)
        return wd, w

    def test_an_end_far_under_the_floor_stops_with_its_own_text(self):
        wd, w = self.deep_end(2.0)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("在水面下 18 码", w.why)
        self.assertIn("交回执行者", w.why)
        self.assertNotIn("卡住", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"], "before 3 strikes (54 s in the review)")
        wd, w = self.deep_end(8.0)
        self.assertEqual(w.phase, "arrived", w.why)

    # item 7: the positions in stuck / path / the stop text
    def test_stuck_path_and_the_stop_say_where_the_main_really_is(self):
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        wd.run(w, 8, each=bed_river)
        wd.m["Owentank"]["stuck"] = True
        wd.run(w, 60, each=bed_river)
        self.assertEqual(w.phase, "stopped", w.why)
        stuck = [e for e in wd.events if e["event"] == "stuck"]
        self.assertTrue(stuck)
        z = round(wd.m["Owentank"]["pos"][2], 1)
        self.assertTrue(all(e["at"][2] == z for e in stuck), (z, stuck))
        paths = [e for e in wd.events if e["event"] == "path" and e["t"] >= stuck[0]["t"]]
        self.assertTrue(paths and all(e["at"][2] == z for e in paths), paths)
        self.assertIn(f"{z}]", w.why)

    # item 10: the swim text in pauses; the page shows it
    def test_no_swim_text_in_a_fight_pause_and_the_page_has_it(self):
        wd, w = self.swimming_main()
        self.assertIn("swim", w.state())
        wd.m["Owenlight"]["attacked"] = True
        w.tick()
        self.assertNotIn("swim", w.state())
        page = (pathlib.Path(__file__).resolve().parents[1] / "page.js").read_text(encoding="utf-8")
        self.assertIn("st.swim", page)

    # item 11: the survivors M10, M13, M16, M21
    def test_m10_the_step_says_where_the_main_really_is(self):
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        zs = []

        def each(x):
            bed_river(x)
            zs.append((x.now, round(x.m["Owentank"]["pos"][2], 1)))
        wd.run(w, 30, each=each)
        real = dict(zs)
        swim = [e for e in wd.events if e["event"] == "step" and "swim_z" in e]
        self.assertTrue(swim)
        for e in swim:
            self.assertEqual(e["at"][2], real[e["t"]], e)      # where the main is, not the path's depth
            self.assertGreater(e["at"][2], e["path_z"], e)

    def test_m13_no_swim_text_once_the_move_ended(self):
        wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
        wd.path_plan = bed_plan
        bed_river(wd)
        w = walker(wd)
        self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
        wd.run(w, 6, each=bed_river)
        self.assertIn("swim", w.state())
        w.stop()
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertIsNotNone(w.w["swim_floor"], "the floor is still there")
        self.assertNotIn("swim", w.state())

    def test_m16_a_replan_under_the_floor_steps_where_it_would_without_it(self):
        """The first step of a re-plan (a strike) from a main floating 7 yd above the path: x, y as from the path's
        depth below it with no floor (the walk's frame, _walk_pos)."""
        outs = []
        for floor in (19.5, None):
            wd = World(DK_SWIM, start=DK_SWIM[0]["from"]["pos"])
            under = (-11062.0, 464.0, 14.2)                       # on the bed between DK_BED[2] and DK_BED[3]
            mp = [under[0], under[1], 21.2 if floor else under[2]]

            def plan(member, target):
                pts = []
                for a_, b_ in zip([under] + DK_BED[3:], DK_BED[3:]):
                    pts += line(a_, b_, every=7.5)[(1 if pts else 0):]
                return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", DK_BED[-1]))}
            wd.path_plan = plan
            w = walker(wd)
            self.assertTrue(w.start("0:-11300,291.7,26")["ok"])
            w.w["swim_floor"] = floor
            mem = wd.view()["members"]
            mem["Owentank"].update(pos=mp, swimming=True)
            n = len(wd.calls)
            w._plan_walk(mem, mp, DK_SWIM[0])
            mv = [c[3] for c in wd.calls[n:] if c[2] == "move_to"]
            outs.append((mv[0]["x"], mv[0]["y"], mv[0]["z"]))
        self.assertEqual(outs[0][:2], outs[1][:2], outs)
        self.assertEqual(outs[0][2], 19.5)

    def test_m21_a_surface_raised_by_less_than_0_5_yd_gets_no_line(self):
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 15.0]
        for z, lines in ((20.0, 1), (20.4, 1), (21.0, 2)):
            w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining"), Owenheal=((3, 0, z), True, None)), mp)
            sets = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "set"]
            self.assertEqual(len(sets), lines, z)
        self.assertEqual(w.w["swim_floor"], 20.0)


class StaleBankWorld(BankWorld):
    """BankWorld with each status `lag` ticks old (status_age_s = lag: none counts as a surface sample beyond
    SURFACE_FRESH_S) and, with double, every other tick's view is the record of the tick before read again (one
    collector record read on two longmove ticks); the review's bank_probe.py (review-breath-w6a-followup-20261209)."""

    def __init__(self, site, lag=2, double=False):
        self.status_lag, self.double, self.hist, self.cached = lag, double, [], None   # World.lag is the transport flag
        super().__init__(site)

    def status(self):
        self.hist = (self.hist + [{n: list(m["pos"]) for n, m in self.m.items()}])[-5:]
        saved, self.prev = self.prev, self.hist[max(0, len(self.hist) - 1 - self.status_lag)]
        super().status()
        self.prev = saved
        for m in self.m.values():
            m["status_age_s"] = float(self.status_lag)

    def view(self):
        if self.double and self.cached is not None and int(round(self.now)) % 2 == 1:
            return copy.deepcopy(self.cached)
        v = super().view()
        self.cached = copy.deepcopy(v)
        return v


class SwimFollowup(unittest.TestCase):
    """reviews/review-breath-w6a-followup-20261209.md (APPROVED, 3 low + test gaps): low 1 (an entry floor forgotten
    150 yd on while the main still swims), low 2 (the two rounds of item 8 counted ticks, not records) and the
    review's surviving mutants of item 4 (x1-x12, x25)."""
    floor_walker = SwimSurface.floor_walker
    mem = SwimSurface.mem

    def entered(self, wd, w, z=22.2):
        """The main stood dry at z (its last dry read 2 yd back), then its swimming turned true: the entry floor
        z - 1."""
        w.main_dry = {"pos": [-2.0, 0.0, z], "map": 0, "t": wd.now}
        w._swim_floor(self.mem(wd, Owentank=([0.0, 0.0, z], False, None)), [0.0, 0.0, z])
        mp = [3.0, 0.0, z - 5.0]
        w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining")), mp)
        self.assertEqual((w.w["surf"]["how"], round(w.w["swim_floor"], 1)), ("entry", round(z - 1.0, 1)))
        return mp

    # low 1
    def test_low1_status_2_s_old_the_river_1280_is_swum_at_the_entry_floor(self):
        """The review's probe: every status 2 s old (no surface sample all the way), the river of seq 1280 (about 290
        yd). e80213f forgot the entry floor 150 yd on (31 s), the steps went back to the river bed, a stuck strike at
        38 s and the stop "主力第 2 次 ... 这段路线在水下" at 49 s; now the entry floor holds to the far bank."""
        wd = StaleBankWorld(1280, lag=2)
        w = walker(wd)
        wd.cross(w)
        self.assertEqual(w.phase, "arrived", w.why)
        sets = [e for e in wd.events if e["event"] == "swim_surface"]
        self.assertEqual([(e["state"], e.get("how"), e.get("why")) for e in sets][:1], [("set", "entry", None)])
        self.assertFalse([e for e in sets if e.get("why") == "far"], sets)
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"])
        self.assertFalse([e for e in wd.events if e["event"] == "dive" and e["n"] > 1], "no second dive")
        swim = [e for e in wd.events if e["event"] == "step" and e["t"] >= sets[0]["t"] and wd.wet(e["to"])]
        self.assertGreaterEqual(min(e["to"][2] for e in swim), sets[0]["floor_z"], "every step at the entry floor")
        self.assertGreater(max(d3(e["to"], sets[0]["at"]) for e in swim), 250.0, "far more than 150 yd on")
        self.assertLessEqual(max(wd.under.values()), 3, wd.under)
        self.assertEqual(wd.surfacings, 0)

    def test_low1_an_entry_floor_is_kept_while_the_main_swims_a_seen_one_is_not(self):
        wd, w = self.floor_walker()
        self.entered(wd, w)
        far = [170.0, 0.0, 21.2]
        stale = self.mem(wd, Owentank=(far, True, None))
        stale["Owentank"]["status_age_s"] = 2.0                # no sample: its status too old
        self.assertEqual(round(w._swim_floor(stale, far), 1), 21.2, "the entry floor 170 yd on")
        self.assertFalse([e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "end"])
        land = [175.0, 0.0, 23.0]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=(land, False, None)), land))
        self.assertEqual([e["why"] for e in wd.events if e["event"] == "swim_surface" and e["state"] == "end"],
                         ["ashore"])
        # a seen surface: forgotten 150 yd on (decision 3); the step point goes with it while the main swims
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 19.0]
        self.assertEqual(w._swim_floor(self.mem(wd, Owentank=(mp, True, None), Owenheal=((3, 0, 21.0), True, None)),
                                       mp), 20.0)
        w.w["sent"] = [160.0, 0.0, 12.0]
        far = [160.0, 0.0, 20.0]
        stale = self.mem(wd, Owentank=(far, True, None))
        stale["Owentank"]["status_age_s"] = 2.0
        self.assertIsNone(w._swim_floor(stale, far))
        self.assertEqual(wd.events[-1]["why"], "far")
        self.assertIsNone(w.w["sent"], "the next step goes out at once")
        # ashore: the floor goes, the step stays (nothing to correct out of the water)
        wd, w = self.floor_walker()
        self.assertEqual(w._swim_floor(self.mem(wd, Owentank=(mp, True, None), Owenheal=((3, 0, 21.0), True, None)),
                                       mp), 20.0)
        w.w["sent"] = [8.0, 0.0, 22.0]
        self.assertIsNone(w._swim_floor(self.mem(wd, Owentank=([2.0, 0.0, 22.0], False, None)), [2.0, 0.0, 22.0]))
        self.assertEqual(w.w["sent"], [8.0, 0.0, 22.0])

    def stale(self, wd, p, **who):
        """The main swimming at p with a status too old to be a surface sample (2 s), plus `who` as mem() takes them."""
        out = self.mem(wd, Owentank=(p, True, None), **who)
        out["Owentank"]["status_age_s"] = 2.0
        return out

    def test_low1_an_entry_floor_from_where_it_went_in_is_kept_too(self):
        """review-breath-w6a-postapproval-20261209 item 1 (its mutant p1; small batch item 8): an entry floor without a
        dry point (src "here": the main's z the tick its swimming turned true) is not forgotten by distance either."""
        wd, w = self.floor_walker()
        w.main_dry = None
        w._swim_floor(self.mem(wd, Owentank=([0.0, 0.0, 22.2], False, None)), [0.0, 0.0, 22.2])
        mp = [3.0, 0.0, 17.2]
        w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining")), mp)
        self.assertEqual((w.w["surf"]["how"], w.w["surf"]["src"], w.w["swim_floor"]), ("entry", "here", 17.2))
        far = [170.0, 0.0, 17.2]
        self.assertEqual(w._swim_floor(self.stale(wd, far), far), 17.2, "170 yd on: still the entry floor")
        self.assertFalse([e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "end"])

    def test_low1_the_step_goes_only_when_a_floor_there_was_is_gone(self):
        """review-breath-w6a-postapproval-20261209 item 2 (its mutants p3, p4): w["sent"] is cleared only in the tick a
        floor there was is gone while the main still swims; not in every tick it swims without one (swimming from the
        walk's start: no entry), nor when a floor appears or rises."""
        wd, w = self.floor_walker()
        mp = [0.0, 0.0, 19.0]
        step = [40.0, 0.0, 12.0]
        self.assertIsNone(w._swim_floor(self.stale(wd, mp), mp), "it swam from the start: no entry, no sample")
        w.w["sent"] = list(step)
        self.assertIsNone(w._swim_floor(self.stale(wd, mp), mp))
        self.assertEqual(w.w["sent"], step, "no floor, none before: the step stays (p3)")
        fresh = {"Owenheal": ((3, 0, 21.0), True, None)}
        self.assertEqual(w._swim_floor(self.stale(wd, mp, **fresh), mp), 20.0)
        self.assertEqual(w.w["sent"], step, "a floor appears: the step stays (p4)")
        self.assertEqual(w._swim_floor(self.stale(wd, mp, Owenheal=((3, 0, 23.0), True, None)), mp), 22.0)
        self.assertEqual(w.w["sent"], step, "the floor rises: the step stays (p4)")

    def test_low1_swimming_from_the_start_without_a_floor_stuck_is_still_judged(self):
        """The same case through the walk: the main in the water from the start, every status 2 s old (no floor ever),
        standing still: its step goes again only resend_s (2 s) apart and stuck_s (6 s) still is a stuck strike (with
        w["sent"] cleared every tick: a step every tick and never a strike)."""
        wd = World(LONG)
        for m in wd.m.values():
            m.update(swimming=True, status_age_s=2.0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.m["Owentank"]["stuck"] = True
        wd.run(w, 12)
        self.assertIsNone(w.w.get("swim_floor"))
        stuck = [e for e in wd.events if e["event"] == "stuck"]
        self.assertTrue(stuck, [e["event"] for e in wd.events])
        steps = [c for c in wd.sent("move_to", "Owentank") if c[0] < stuck[0]["t"]]
        self.assertLessEqual(len(steps), 4, steps)

    # low 2
    def test_low2_the_same_record_read_twice_is_one_reading(self):
        wd, w = self.floor_walker()
        mp = self.entered(wd, w)
        dive = self.mem(wd, Owentank=(mp, True, "draining"), Owenfrost=((4, 0, 18.1), True, None))
        w.view_now = {"ts": wd.now + 1.0}
        self.assertEqual(round(w._swim_floor(dive, mp), 1), 21.2)
        self.assertEqual(round(w._swim_floor(dive, mp), 1), 21.2, "the same record (ts) on the next tick: one reading")
        self.assertEqual(w.w["surf"]["how"], "entry")
        w.view_now = {"ts": wd.now + 2.0}
        self.assertEqual(round(w._swim_floor(dive, mp), 1), 17.1, "the next record: the same one at the same z")
        self.assertEqual(w.w["surf"]["how"], "seen")

    def test_low2_seq_1331_with_every_record_read_twice_no_floor_under_the_breath_line(self):
        """The review's probe (status 1 s old, each record read on two ticks): e80213f took Owenblade diving at z 16.8
        for the surface at 5 s, the floor 15.8, 2.1 yd under the breath line 17.9; now no floor is ever under it."""
        wd = StaleBankWorld(1331, lag=1, double=True)
        w = walker(wd)
        wd.cross(w)
        self.assertEqual(w.phase, "arrived", w.why)
        sets = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "set"]
        self.assertTrue(sets)
        self.assertGreaterEqual(min(e["floor_z"] for e in sets), 17.9 + 0.5, sets)
        self.assertEqual(wd.surfacings, 0)

    # the review's surviving mutants (item 4)
    def test_x1_two_records_in_a_row_not_two_ever(self):
        wd, w = self.floor_walker()
        mp = self.entered(wd, w)
        dive = self.mem(wd, Owentank=(mp, True, "draining"), Owenfrost=((4, 0, 18.1), True, None))
        none = self.mem(wd, Owentank=(mp, True, "draining"))
        for k, mem in enumerate((dive, none, dive), 1):
            w.view_now = {"ts": wd.now + k}
            self.assertEqual(round(w._swim_floor(mem, mp), 1), 21.2, k)
        self.assertEqual(w.w["surf"]["how"], "entry", "a record without it between: not in a row")

    def test_x2_no_lift_when_the_walked_step_is_above_the_floor(self):
        """Item 1 b) only lifts a step that lies under the floor: here the entry floor is 1 yd under the path (z 0) and
        the step it walks is sent as it was, once."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        for m in wd.m.values():
            m["swimming"] = True
        wd.m["Owenheal"]["pos"][2] = -3.0                      # breathes 3 yd under the path: lower than the entry
        n = len(wd.sent("move_to", "Owentank"))
        w.tick()
        self.assertEqual(w.w["swim_floor"], -1.0)
        self.assertFalse([e for e in wd.events if e["event"] == "step" and e.get("lift")])
        self.assertEqual(len(wd.sent("move_to", "Owentank")), n, "no move sent again")
        self.assertNotIn("swim_start", w.w)

    def test_x4_no_dry_point_while_the_main_s_swimming_is_not_known(self):
        wd = World(LONG)
        wd.m["Owentank"]["swimming"] = None                    # the status field not read yet
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        self.assertIsNone(w.main_dry)
        wd.m["Owentank"]["swimming"] = False
        wd.step(w)
        self.assertIsNotNone(w.main_dry, "control: a status that says dry")

    def test_x5_no_entry_from_a_dry_point_more_than_40_yd_off(self):
        for x, src in ((-35.0, "dry"), (-45.0, "here")):
            wd, w = self.floor_walker()
            w.main_dry = {"pos": [x, 0.0, 22.2], "map": 0, "t": wd.now}
            w._swim_floor(self.mem(wd, Owentank=([0.0, 0.0, 18.0], False, None)), [0.0, 0.0, 18.0])
            mp = [3.0, 0.0, 16.5]
            w._swim_floor(self.mem(wd, Owentank=(mp, True, "draining")), mp)
            self.assertEqual(w.w["surf"]["src"], src, x)

    def test_x6_the_deep_end_stop_only_on_the_last_path_point(self):
        wd, w = self.floor_walker()
        path = [[0.0, 0.0, 0.0], [50.0, 0.0, 0.0], [100.0, 0.0, 2.0]]
        ww = {"swim_floor": 19.5, "target": [100.0, 0.0, 2.0], "path": path, "final": True, "i": 1, "tol": 3.0}
        mp = [98.0, 0.0, 19.5]
        self.assertIsNone(w._deep_end(mp, ww), "the path's next point is not its end yet")
        ww["i"] = 2
        self.assertIn("在水面下", w._deep_end(mp, ww))

    def test_x8_the_wait_raises_the_main_only_from_half_a_yard_under_the_floor(self):
        wd, w = self.floor_walker()
        for z, halts in ((9.7, 0), (9.4, 1)):
            n = len([e for e in wd.events if e["event"] == "halt"])
            ww = {"swim_floor": 10.0, "water_up": None}
            w._water_raise([0.0, 0.0, z], ww, True, False)
            new = [e for e in wd.events if e["event"] == "halt"][n:]
            self.assertEqual(len(new), halts, z)
        self.assertEqual((new[0]["at"], new[0].get("floor")), ([0.0, 0.0, 10.0], True))

    def test_x11_x12_no_swim_text_while_looting_or_resting(self):
        from longmove.engine import SWIM_QUIET
        wd, w = SwimFixRound.swimming_main(self)
        self.assertIsNotNone(w._swim_text())
        for attr in ("lt", "lp"):
            setattr(w, attr, {"stage": "x"})
            self.assertIsNone(w._swim_text(), attr)
            setattr(w, attr, None)
        for key in ("rest", "rest_start"):
            self.assertIn(key, SWIM_QUIET)
            w.wait = (key, "x")
            self.assertIsNone(w._swim_text(), key)
        w.wait = None
        self.assertIsNotNone(w._swim_text())


class Water(unittest.TestCase):
    """W5 (Supervisor msg_9405d7109706 / msg_f6a3591e5bf6): someone short of air under water (swimming, the breath bar
    draining), the main itself included, at any distance: the main stops where it stands, no new step, wait key water
    "X 在水下"; on when nobody is short of air; water_max_s (75) -> stop and hand back."""

    def hillsbrad(self, **over):
        wd = World(HB, start=HB_START)
        for n in ("Owenheal", "Owenfrost"):
            drowning(wd, n, pos=SPOT)
        w = walker(wd, **over)
        self.assertTrue(w.start("0:-780,-340,19.5")["ok"])
        return wd, w

    def test_hillsbrad_it_halts_the_main_and_waits_for_owenheal_under_water(self):
        wd, w = self.hillsbrad()
        wd.run(w, 20)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertEqual(w.wait[0], "water")
        self.assertIn("Owenheal 在水下（离主力 8 码，剩约 20 秒气）", w.wait[1])
        self.assertIn("Owenfrost 在水下", w.wait[1])
        st = w.state()
        self.assertEqual((st["wait_key"], st["wait"]), ("water", w.wait[1]), "GET /api/longmove says so too")
        self.assertIn("Owenheal 在水下", w.state()["wait"])
        self.assertLess(d3(wd.m["Owentank"]["pos"], HB_START), 0.5, "the main did not walk off")
        self.assertFalse(wd.sent("path_plan"), "no plan, no step while they drown")
        tank_moves = wd.sent("move_to", "Owentank")
        self.assertEqual(len(tank_moves), 1, "one halt where it stands")
        self.assertEqual([tank_moves[0][3][k] for k in "xyz"], list(HB_START))
        ev = [e for e in wd.events if e["event"] == "wait"]
        self.assertEqual((len(ev), ev[0]["key"]), (1, "water"))
        self.assertIn("Owenheal 在水下", ev[0]["why"])
        self.assertTrue([e for e in wd.events if e["event"] == "halt"])
        self.assertFalse(wd.sent("follow", "Owenheal") + wd.sent("follow", "Owenfrost"))

    def test_once_they_breathe_the_walk_goes_on(self):
        wd, w = self.hillsbrad()
        wd.run(w, 10)
        for n in ("Owenheal", "Owenfrost"):
            breathes(wd, n)
        wd.run(w, 3)
        self.assertNotEqual((w.wait or ("",))[0], "water")
        resume = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "water"]
        self.assertEqual(len(resume), 1)
        self.assertGreaterEqual(resume[0]["after_s"], 10.0)
        self.assertTrue(wd.sent("path_plan"))
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_recovering_bar_is_no_reason_a_member_near_the_main_or_the_main_itself_is(self):
        for name, pos, state, want in (("Owenheal", SPOT, "recovering", None),                  # it breathes again
                                       ("Owenheal", (-781.0, -282.0, 17.0), "draining", "water"),  # 3.7 yd off
                                       ("Owentank", HB_START, "draining", "water"),                # the main itself
                                       ("Owenlight", SPOT, "draining", "water")):
            wd = World(HB, start=HB_START)
            drowning(wd, name, pos=pos, state=state)
            w = walker(wd, **START_OFF)
            self.assertTrue(w.start("0:-780,-340,19.5")["ok"])
            wd.run(w, 3)
            self.assertEqual((w.wait or (None,))[0], want, (name, pos, state))
            self.assertEqual(bool(wd.sent("path_plan")), want is None, (name, pos, state))
            if name == "Owentank":
                self.assertIn("Owentank 在水下（主力自己，剩约 20 秒气）", w.wait[1])

    def test_no_follow_to_a_member_short_of_air(self):
        """Owenlight / Owenblade get the server follow from here (follow_skip has the other two): not while short of air
        (its guard stops the follow and surfaces, decide/trees/breath.py W1)."""
        wd = World(LONG)
        wd.m["Owenlight"]["pos"] = [-20.0, 0.0, -5.0]
        drowning(wd, "Owenlight")
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 12)
        self.assertFalse(wd.sent("follow", "Owenlight"))
        self.assertTrue(wd.sent("follow", "Owenblade") or d3(wd.m["Owenblade"]["pos"], wd.m["Owentank"]["pos"]) <= 8.0)
        breathes(wd, "Owenlight")                           # at the surface, still swimming
        t0 = wd.now
        wd.run(w, 6)
        self.assertFalse(wd.sent("follow", "Owenlight"), "just surfaced, still in water: no follow (item 2)")
        walks = [e for e in wd.events if e["event"] == "air_walk"]
        self.assertTrue(walks and walks[0]["member"] == "Owenlight", "he walks to where the main stands instead")
        mv = wd.sent("move_to", "Owenlight", since=t0)[0][3]
        self.assertEqual([mv[k] for k in "xyz"], walks[0]["to"])
        wd.m["Owenlight"]["swimming"] = False                # out of the water, the bar gone
        wd.run(w, 6)
        self.assertTrue([e for e in wd.events if e["event"] == "air_ok" and e["member"] == "Owenlight"])
        self.assertTrue(wd.sent("follow", "Owenlight"), "out of the water: followed again")

    def test_no_follow_to_anyone_while_the_walk_waits_for_air(self):
        """The W6a review via the Supervisor (a): a follow to one who breathes leads him to a main that may be under
        water; none while the walk waits, the follows again after it."""
        wd = World(LONG)
        wd.m["Owenblade"]["pos"] = [-25.0, 0.0, 0.0]          # behind, breathing: a follow is due
        drowning(wd, "Owenlight", pos=(-6.0, 0.0, -8.0), left=50.0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 10)
        self.assertEqual(w.wait[0], "water")
        self.assertFalse(wd.sent("follow"), "nobody")
        wd.m["Owenlight"].update(swimming=False, breath=None, stuck=False)
        wd.run(w, 3)
        self.assertTrue(wd.sent("follow", "Owenblade"), "after the wait")

    def test_the_main_short_of_air_goes_back_to_where_its_status_last_said_air(self):
        """Item 3: the main itself short of air: back to its last point with air, the newest of its positions taken at
        or before the read of the last status that said it breathes (that status came with the tick before this one;
        status_age_s 0.2: the position a tick before it, 1.5: two ticks before), within water_air_yd (else where it
        stands); others short of air while the main breathes: it stops where it stands (the Hillsbrad tests)."""
        for over, age, want in (({}, 0.2, "prev2"), ({}, 1.5, "prev3"), ({"water_air_yd": 5.0}, 0.2, "here")):
            wd = World(LONG)
            for m in wd.m.values():
                m["status_age_s"] = age
            w = walker(wd, **over)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            track = []
            for _ in range(6):
                w.tick()
                track.append(list(wd.m["Owentank"]["pos"]))
                wd.advance()
            drowning(wd, "Owentank", left=50.0)
            wd.m["Owentank"]["stuck"] = False                # it can still swim back
            here = list(wd.m["Owentank"]["pos"])
            w.tick()
            halt = [e for e in wd.events if e["event"] == "halt"][-1]
            to = {"prev2": track[-2], "prev3": track[-3], "here": here}[want]
            self.assertEqual(halt["at"], [round(v, 1) for v in to], (over, age))
            self.assertEqual(bool(halt.get("air")), want != "here", (over, age))
            self.assertEqual(w.wait[0], "water")

    def test_an_air_point_on_another_map_is_not_used(self):
        """The same scene twice, the air point's map the only difference: on the main's map (0) it goes back there,
        on another (1) it stops where it stands. Under the default settings (D' on, review-small2-20261210 item 4):
        10 ticks, past the start's waits, the main walking and its air point 14 yd back (at tick 4 it stood at its
        start step point, the air point 1 yd off, which the 2 yd rule left out on any map)."""
        for map_, want in ((0, True), (1, False)):
            wd = World(LONG)
            w = walker(wd)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            wd.run(w, 10)
            self.assertIsNone(w.wait, "walking")
            self.assertGreater(d3(w.main_air["pos"], wd.m["Owentank"]["pos"]), 2.0)
            w.main_air["map"] = map_
            drowning(wd, "Owentank", left=50.0)
            wd.run(w, 1)
            halt = [e for e in wd.events if e["event"] == "halt"][-1]
            self.assertEqual(bool(halt.get("air")), want, map_)

    def test_a_fight_starts_the_water_wait_again(self):
        """Item 4: 5 s of water wait, a 53 s fight and the rest: water_max_s counts again from the end of the fight
        (3f4d9e6 stopped 18 s after it, "等了 75 秒")."""
        wd = World(LONG)
        drowning(wd, "Owenheal", pos=(-6.0, 0.0, -8.0), left=50.0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 5)
        self.assertEqual(w.wait[0], "water")
        for n in ("Owentank", "Owenlight"):
            wd.m[n]["combat"] = True
        wd.travel = "fight"
        wd.run(w, 50)
        for n in ("Owentank", "Owenlight"):
            wd.m[n]["combat"] = False
        wd.travel = "idle"
        wd.run(w, 6)
        back = wd.now
        self.assertEqual(w.wait[0], "water", "still short of air after the fight")
        wd.run(w, 60)
        self.assertEqual(w.phase, "moving", "not 75 s since the fight yet")
        wd.run(w, 25)
        self.assertEqual(w.phase, "stopped")
        stop = next(e for e in wd.events if e["event"] == "stop")
        self.assertGreaterEqual(stop["t"] - back, config.DEFAULTS["water_max_s"] - 6)
        self.assertIn("等了 75 秒还没浮上来", w.why)

    def test_the_straggler_wait_does_not_count_the_water_wait(self):
        """Item 5: Owenlight 35 yd behind (group wait), then 40 s short of air: once he breathes the straggler wait
        starts again (3f4d9e6 stopped at once: "掉队 35 码，等了 40 秒没跟上")."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        m = wd.m["Owenlight"]
        m["pos"], m["stuck"] = [wd.m["Owentank"]["pos"][0] - 35.0, 0.0, -5.0], True
        wd.run(w, 5)
        self.assertEqual(w.wait[0], "group")
        drowning(wd, "Owenlight", left=55.0)
        wd.run(w, 40)
        self.assertEqual(w.wait[0], "water")
        m.update(swimming=False, breath=None)                # he breathes; still 35 yd behind, not moving
        wd.run(w, 3)
        self.assertEqual((w.phase, w.wait[0]), ("moving", "group"))
        wd.run(w, int(config.DEFAULTS["regroup_max_s"]) + 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("掉队", w.why)

    def test_an_old_status_says_nothing_about_the_air(self):
        """Item 7: as the guard (breath.STALE_S 10 s), a status older than water_status_max_s is not used: the old
        "draining" of one whose status is not read any more holds no walk; the view's own age counts too."""
        for status_age, view_age, want in ((0.2, 0.0, "water"), (10.5, 0.0, None), (6.0, 4.5, None),
                                           (None, 0.0, None)):
            wd = World(HB, start=HB_START)
            drowning(wd, "Owenheal", pos=SPOT)
            wd.m["Owenheal"]["status_age_s"] = status_age
            wd.age = view_age
            w = walker(wd, **START_OFF)
            self.assertTrue(w.start("0:-780,-340,19.5")["ok"])
            wd.run(w, 3)
            self.assertEqual((w.wait or (None,))[0], want, (status_age, view_age))

    def test_short_of_air_needs_the_water_and_a_draining_bar(self):
        """Review item 9 (mutations that survived): short_of_air / air_of on the member records themselves."""
        bar = {"remaining_sec": 20, "max_sec": 60, "state": "draining"}
        self.assertTrue(short_of_air({"swimming": True, "breath": bar}))
        self.assertFalse(short_of_air({"swimming": False, "breath": bar}), "not in water")
        self.assertFalse(short_of_air({"swimming": True, "breath": dict(bar, state="recovering")}))
        self.assertFalse(short_of_air({"swimming": True, "breath": None}))
        self.assertEqual(air_of({"swimming": True, "breath": bar, "status_age_s": 0.5}), "short")
        self.assertEqual(air_of({"swimming": True, "breath": None, "status_age_s": 0.5}), "ok")
        self.assertIsNone(air_of({"swimming": True, "breath": bar, "status_age_s": 9.0}, 2.0, 10.0))
        self.assertIsNone(air_of({"swimming": True, "breath": bar, "status_age_s": None}))
        self.assertFalse(dry_again({"swimming": True, "breath": None}))
        self.assertTrue(dry_again({"swimming": False, "breath": None}))
        self.assertFalse(dry_again({"swimming": False, "breath": dict(bar, state="recovering")}))
        self.assertTrue(dry_again({"swimming": False, "breath": {"remaining_sec": 60, "max_sec": 60,
                                                                 "state": "recovering"}}))

    def test_after_water_max_s_the_move_stops_and_hands_back(self):
        wd, w = self.hillsbrad(water_max_s=30.0)
        wd.run(w, 40)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenheal 在水下", w.why)
        self.assertIn("等了 30 秒还没浮上来", w.why)
        self.assertIn("交回执行者", w.why)
        self.assertLess(d3(wd.m["Owentank"]["pos"], HB_START), 0.5)

    def test_the_default_limit_is_75_s(self):
        self.assertEqual(config.DEFAULTS["water_max_s"], 75.0)
        self.assertNotIn("water_yd", config.DEFAULTS, "no distance: anyone short of air holds the walk")
        wd, w = self.hillsbrad()
        wd.run(w, 75)
        self.assertEqual(w.phase, "moving")
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("等了 75 秒还没浮上来", w.why)


class WaterFollowup(unittest.TestCase):
    """The follow-up review of the fix round (reviews/review-breath-w1-w5-followup-20261209.md): low 1, the dive count
    after a data gap or a short fight in the main's first water wait; low 3, a just-surfaced member's walk to the
    main; low 5, the four mutations of that review that no test killed."""

    def dip_walk(self, gap=None, breathe_in_gap=False):
        """The reviewer's probe: LONG (flat land), the main dips into a pond at tick 6 (short of air, it can still
        move), goes back to its last point with air and breathes there; the rest of the walk is dry land. gap: "stale"
        (no fresh view for 3 ticks: small-11 C's stale wait), "unread" (Owenblade not read for a tick) or "fight" (4 s,
        still short of air when the walk goes on) during that first water wait; breathe_in_gap: it breathes during the
        stale ticks already."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 6)
        m = wd.m["Owentank"]
        m["swimming"], m["breath"] = True, {"remaining_sec": 58, "max_sec": 60, "state": "draining"}
        w.tick()                                    # the first dive: water wait, back to its last point with air
        self.assertEqual(w.wait[0], "water")
        wd.advance()
        if breathe_in_gap:
            m["swimming"], m["breath"] = False, None
        if gap == "stale":
            wd.fresh = False
            for _ in range(3):
                w.tick()
                wd.advance()
            wd.fresh = True
        elif gap == "unread":
            wd.m["Owenblade"]["life"] = "unknown"
            w.tick()
            wd.advance()
            wd.m["Owenblade"]["life"] = "alive"
        elif gap == "fight":
            for n in ("Owentank", "Owenlight"):
                wd.m[n]["combat"] = True
            wd.travel = "fight"
            wd.run(w, 4)
            for n in ("Owentank", "Owenlight"):
                wd.m[n]["combat"] = False
            wd.travel = "idle"
        return wd, w, m

    def test_a_data_gap_or_a_short_fight_in_the_first_water_wait_is_the_same_dive(self):
        """Low 1: _resumed cleared water_air with water_since, so the next round counted the same dive again: one stale
        round, one unread member or a 4 s fight stopped this walk at 8 s / 14 s as "这段路线在水下" (7e163c6); now it
        arrives as without the gap (62 s), one dive, one halt back to the last point with air."""
        for gap in (None, "stale", "unread", "fight"):
            wd, w, m = self.dip_walk(gap)
            breathe_at = 12 if gap == "fight" else 2   # after the fight: still short of air when the walk goes on
            for k in range(200):
                if k == breathe_at:
                    m["swimming"], m["breath"] = False, None
                w.tick()
                if w.phase != "moving":
                    break
                wd.advance()
            self.assertEqual(w.phase, "arrived", (gap, w.why))
            self.assertEqual([e["n"] for e in wd.events if e["event"] == "dive"], [1], gap)
            self.assertEqual(len([e for e in wd.events if e["event"] == "halt" and e.get("air")]), 1, gap)
            waits = [e for e in wd.events if e["event"] == "wait" and e.get("key") == "water"]
            self.assertEqual(len(waits), 1 if gap is None else 2, (gap, "the wait starts again after the gap"))

    def test_after_a_wait_a_gap_cut_short_the_next_dive_counts_again(self):
        """... and once nobody is short of air the next dive is a new one, also when the wait ended inside a gap (it
        breathes during the stale tick: the walk's next round sees nobody short of air without a water wait to end):
        a dive 25 yd and more farther on is counted from 1 and the main goes back to its last point with air again."""
        wd, w, m = self.dip_walk("stale", breathe_in_gap=True)
        first = next(e for e in wd.events if e["event"] == "dive")
        for _ in range(60):
            w.tick()
            wd.advance()
            if m["pos"][0] > first["at"][0] + 25.0:
                break
        self.assertEqual(w.phase, "moving", w.why)
        m["swimming"], m["breath"] = True, {"remaining_sec": 58, "max_sec": 60, "state": "draining"}
        w.tick()
        self.assertEqual([e["n"] for e in wd.events if e["event"] == "dive"], [1, 1])
        self.assertEqual(len([e for e in wd.events if e["event"] == "halt" and e.get("air")]), 2)
        self.assertEqual(w.wait[0], "water")

    def test_a_just_surfaced_member_swimming_on_keeps_up(self):
        """Low 3, the reviewer's probe: the party swims at the surface (swimming, no bar) from tick 5 to 45; Owenblade
        was short of air once (tick 4; his guard stopped the server follow): with a walk to the main every
        follow_every_s (5 s) he fell 35 yd behind and the walk waited for him 4 times; now he is sent again whenever the
        main walked AIR_WALK_YD on, no wait."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        lag, groups = [], 0
        for k in range(120):
            if k == 4:
                wd.m["Owenblade"].update(swimming=True, follow=None, goal=None,
                                         breath={"remaining_sec": 25, "max_sec": 60, "state": "draining"})
            if k == 5:
                wd.m["Owenblade"]["breath"] = None
            if 5 <= k <= 45:
                for x in wd.m.values():
                    x["swimming"] = True
            elif k == 46:
                for x in wd.m.values():
                    x["swimming"] = False
            w.tick()
            if w.phase != "moving":
                break
            groups += bool(w.wait and w.wait[0] == "group")
            if 5 <= k <= 45:
                lag.append(d3(wd.m["Owenblade"]["pos"], wd.m["Owentank"]["pos"]))
            wd.advance()
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(groups, 0, "no straggler wait")
        self.assertLess(max(lag), config.DEFAULTS["group_yd"] - 10.0, max(lag))
        self.assertFalse([c for c in wd.sent("follow", "Owenblade") if 1005 <= c[0] < 1046], "no follow in the water")
        self.assertTrue([e for e in wd.events if e["event"] == "air_ok" and e["member"] == "Owenblade"])

    def follow_once(self, w, wd, t, main_x, main_age=0.2):
        """One _follow with the main at (main_x, 0, 0) and Owenlight, just surfaced and at the surface, 20 yd behind
        -> whether a move_to went to Owenlight."""
        wd.now = t
        v = wd.view()
        mem = v["members"]
        mem["Owentank"].update(pos=[main_x, 0.0, 0.0], status_age_s=main_age)
        mem["Owenlight"].update(pos=[main_x - 20.0, 0.0, -1.0], swimming=True, breath=None)
        n = len(wd.sent("move_to", "Owenlight"))
        w._follow(mem, [main_x, 0.0, 0.0], t)
        return len(wd.sent("move_to", "Owenlight")) > n

    def test_the_walk_to_the_main_goes_again_after_4_yd_or_2_s(self):
        """Low 3: as the guard's go() (FOLLOW_MOVE_S, MOVE_SAME_YD): again when the main is more than AIR_WALK_YD from
        where the last walk went, or AIR_WALK_S after it; not every round to the same point."""
        self.assertEqual((AIR_WALK_S, AIR_WALK_YD), (2.0, 4.0))
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.surfaced["Owenlight"] = wd.now
        t0 = wd.now + 1.0
        got = [(dt, x, self.follow_once(w, wd, t0 + dt, x))
               for dt, x in ((0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 5.0), (4.0, 8.0), (4.5, 9.5))]
        self.assertEqual([s for _dt, _x, s in got], [True, False, True, True, False, True], got)
        self.assertFalse(wd.sent("follow", "Owenlight"))
        self.assertEqual(len([e for e in wd.events if e["event"] == "air_walk"]), 4)

    def test_no_walk_to_a_main_whose_air_is_not_known(self):
        """Low 5 (a mutation that survived): the main's own status older than water_status_max_s says nothing about
        its air: no walk of a just-surfaced member to it (it may be under water); a fresh one that says it breathes:
        the walk."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.surfaced["Owenlight"] = wd.now
        self.assertFalse(self.follow_once(w, wd, wd.now + 1.0, 0.0, main_age=15.0))
        self.assertFalse(wd.sent("follow", "Owenlight"))
        self.assertTrue(self.follow_once(w, wd, wd.now + 1.0, 0.0, main_age=0.2))

    def test_an_air_point_2_yd_or_closer_is_no_point(self):
        """Low 5 (a mutation that survived): the main short of air and its last point with air at most 2 yd away: it
        stops where it stands (no back-to-air halt); 2.5 yd: it goes back there."""
        for off, air in ((1.5, False), (2.5, True)):
            wd = World(LONG)
            w = walker(wd)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            wd.run(w, 4)
            mp = list(wd.m["Owentank"]["pos"])
            w.main_air = {"pos": [mp[0] - off, mp[1], mp[2]], "map": 0, "t": wd.now - 1.0}
            drowning(wd, "Owentank", left=50.0)
            wd.m["Owentank"]["stuck"] = False
            w.tick()
            halt = [e for e in wd.events if e["event"] == "halt"][-1]
            self.assertEqual(bool(halt.get("air")), air, off)
            want = [mp[0] - off, mp[1], mp[2]] if air else mp
            self.assertEqual(halt["at"], [round(v, 1) for v in want], off)

    def test_one_whose_status_got_old_stays_just_surfaced(self):
        """Low 5 (a mutation that survived): an old status that says out of the water with no bar does not end the
        follow delay of one who was short of air (no air_ok, no follow); a fresh one does."""
        wd = World(LONG)
        wd.m["Owenlight"]["pos"] = [-20.0, 0.0, -5.0]
        drowning(wd, "Owenlight")
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        self.assertIn("Owenlight", w.surfaced)
        m = wd.m["Owenlight"]
        m.update(swimming=False, breath=None, stuck=False, status_age_s=15.0)
        wd.run(w, 6)
        self.assertIn("Owenlight", w.surfaced, "an old status says nothing")
        self.assertFalse([e for e in wd.events if e["event"] == "air_ok"])
        self.assertFalse(wd.sent("follow", "Owenlight"))
        m["status_age_s"] = 0.2
        wd.run(w, 6)
        self.assertNotIn("Owenlight", w.surfaced)
        self.assertTrue([e for e in wd.events if e["event"] == "air_ok" and e["member"] == "Owenlight"])
        self.assertTrue(wd.sent("follow", "Owenlight"), "followed again")


class WaterPostApproval(unittest.TestCase):
    """The three lows of reviews/review-breath-w1-w5-postapproval-20261209.md (2aa120e, APPROVED)."""

    def pond(self, case):
        """The reviewer's probe (its scen_lm.py): LONG, the main steps into a hole at tick 6 (short of air, it can still
        move) and breathes again once within 1 yd of the point its first halt sent it to (its last point with air);
        dry land after that, nothing else moves it. case: None; "fight" (Owenheal attacked ticks 7-10, travel idle: the
        fight pause halts the main where it stands, still short of air); "stale1" / "stale3" (the main's own status
        15 s old for 1 / 3 ticks, the view fresh)."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        m = wd.m["Owentank"]
        wet, air = False, None
        for k in range(260):
            wet = wet or k == 6
            if wet and air is None:
                air = next((e["at"] for e in wd.events if e["event"] == "halt" and e.get("air")), None)
            if wet and air is not None and d3(m["pos"], air) < 1.0:
                wet = False
                air = "done"
            m["swimming"], m["breath"] = (True, {"remaining_sec": 58, "max_sec": 60, "state": "draining"}) if wet \
                else (False, None)
            if case == "fight":
                wd.m["Owenheal"]["attacked"] = k in (7, 8, 9, 10)
            if case in ("stale1", "stale3"):
                m["status_age_s"] = 15.0 if 7 <= k < 7 + (1 if case == "stale1" else 3) else 0.2
            w.tick()
            if w.phase != "moving":
                break
            wd.advance()
        return wd, w

    def test_low1_a_fight_pause_in_the_water_wait_sends_the_main_back_up_again(self):
        """Low 1: the pause halted the main in the hole (7 s, [35]); after it 2aa120e sent nothing, the wait said
        "主力回到最后能呼吸的点" and the move stopped at 90 s ("等了 75 秒"); now the next wait sends it back again (not a
        second dive) and it arrives (68 s)."""
        wd, w = self.pond("fight")
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertLessEqual(wd.now - 1000.0, 75.0)
        self.assertEqual([e["n"] for e in wd.events if e["event"] == "dive"], [1])
        air = [e for e in wd.events if e["event"] == "halt" and e.get("air")]
        self.assertEqual(len(air), 2, "the first wait and again after the pause")
        self.assertEqual(air[0]["at"], air[1]["at"])
        waits = [e for e in wd.events if e["event"] == "wait" and e.get("key") == "water"]
        self.assertEqual(len(waits), 2)
        self.assertTrue(all("主力回到最后能呼吸的点" in e["why"] for e in waits))

    def test_low1_with_no_point_any_more_the_text_says_nothing_of_one(self):
        """... the text true: a new wait where no point is in reach (water_air_yd) halts it where it stands and the
        wait does not say it goes back."""
        wd, w = self.pond(None)
        wd2 = World(LONG)
        w2 = walker(wd2, water_air_yd=5.0)
        self.assertTrue(w2.start("0:400,0,0")["ok"])
        wd2.run(w2, 6)
        w2.w["water_air"] = [1.0, 0.0, 0.0]                 # a dive counted in a wait a pause cut short
        drowning(wd2, "Owentank", left=50.0)
        n = len(wd2.sent("move_to", "Owentank"))
        w2.tick()
        self.assertEqual(w2.w["water_air"], "here")
        self.assertNotIn("回到", w2.wait[1])
        self.assertFalse([e for e in wd2.events if e["event"] == "dive"], "not counted again")
        # it stops where it stands (deviation 6 of the W6a fix round; the follow-up review's survivor x25)
        here = [round(v, 2) for v in wd2.m["Owentank"]["pos"]]
        self.assertEqual([[c[3]["x"], c[3]["y"], c[3]["z"]] for c in wd2.sent("move_to", "Owentank")[n:]], [here])
        halt = [e for e in wd2.events if e["event"] == "halt"][-1]
        self.assertEqual((halt["at"], halt.get("air"), halt.get("floor")), ([round(v, 1) for v in here], None, None))
        self.assertEqual(w.phase, "arrived", w.why)

    def test_low2_the_main_s_own_stale_status_is_not_a_second_dive(self):
        """Low 2 (7e163c6 already): the main's own status 15 s old for a tick (the look fresh): the wait ended, water_air
        was cleared and the next fresh one counted a second dive: stopped at 8 s / 10 s as "这段路线在水下"; now water_air
        goes only with a fresh status that says it breathes: one dive, it arrives (63 s / 67 s)."""
        for case in ("stale1", "stale3"):
            wd, w = self.pond(case)
            self.assertEqual(w.phase, "arrived", (case, w.why))
            self.assertEqual([e["n"] for e in wd.events if e["event"] == "dive"], [1], case)
            self.assertLessEqual(wd.now - 1000.0, 70.0, case)

    def test_low2_water_air_stays_while_the_main_s_air_is_not_known(self):
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 6)
        m = wd.m["Owentank"]
        m["swimming"], m["breath"] = True, {"remaining_sec": 58, "max_sec": 60, "state": "draining"}
        w.tick()
        self.assertIsInstance(w.w["water_air"], list)
        wd.advance()
        m["status_age_s"] = 15.0
        w.tick()
        self.assertIsNotNone(w.w.get("water_air"), "a stale status: not known, kept")
        wd.advance()
        m.update(status_age_s=0.2, swimming=False, breath=None)
        w.tick()
        self.assertIsNone(w.w.get("water_air"), "a fresh one says it breathes: the next one is a new dive")

    # low 3: the tests the review found missing
    def test_low3_air_walk_waits_for_the_backoff(self):
        """The air_walk of a just-surfaced member keeps the collector backoff's spacing (_held), as the follow does
        (Backoff.test_a_follow_due_while_held_goes_on_a_later_tick)."""
        wd = World(LONG)
        st = backing_off(wd, period=0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 2)
        self.assertIsNotNone(w.bo, "following the backoff")
        w.surfaced["Owenlight"] = wd.now
        t0 = wd.now + 1.0
        st["last"]["Owenlight"] = t0 - 0.5                   # a call to it half a second ago
        got = [(dt, WaterFollowup.follow_once(self, w, wd, t0 + dt, 0.0)) for dt in (0.0, 1.0, 2.0, 2.6)]
        self.assertEqual([s for _dt, s in got], [False, False, False, True], got)
        self.assertEqual(st["blocked"], [], "no call waited inside a tick")

    def test_low3_a_follow_goes_again_only_after_follow_every_s(self):
        """The plain follow (one who was never short of air) is sent again follow_every_s (5 s) after the last one,
        not every round while he is more than follow_yd off."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        wd.m["Owenlight"]["stuck"] = True                    # stays behind: a follow is due each round
        wd.m["Owenlight"]["pos"] = [wd.m["Owentank"]["pos"][0] - 15.0, 0.0, 0.0]
        t0 = wd.now
        wd.run(w, 16)
        ts = [c[0] - t0 for c in wd.sent("follow", "Owenlight") if c[0] >= t0]
        self.assertGreaterEqual(len(ts), 3, ts)
        self.assertEqual({round(b - a, 1) for a, b in zip(ts, ts[1:])}, {config.DEFAULTS["follow_every_s"]}, ts)


def a_mob(name, pos, level=35, rank="elite", reaction="hostile"):
    return {"id": name, "name": name, "level": level, "rank": rank, "reaction": reaction, "pos": list(pos)}


def remembered(*mobs, map_=0):
    """data/longmove/danger.json as the memory writes it; mobs: (name, level, [x, y, z])."""
    return {"entries": [{"name": n, "map": map_, "level": lv, "rank": "elite", "t": 900.0, "pts": [list(p) + [900.0]]}
                        for n, lv, p in mobs]}


class MageRest(unittest.TestCase):
    """Supervisor 2026-12-08 msg_91055706efa4: "longmove 出发前和打完架以后，也等法师喝水": after a fight and before a start
    the move waits while Owenfrost drinks or is below rest_mage_mana_pct (40) out of combat, within rest_max_s."""

    def fight_then_calm(self, wd, w):
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 5)
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.step(w, int(config.DEFAULTS["calm_s"]) + 2)

    def test_after_a_fight_it_waits_while_the_mage_drinks(self):
        wd, w = started(LONG, 10)
        wd.m["Owenfrost"]["mana_pct"] = 30
        self.fight_then_calm(wd, w)
        self.assertEqual(w.wait, ("rest", "休息：Owenfrost 蓝 30%"))
        t0 = wd.now
        wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 55, True   # above 40 %, still drinking
        wd.step(w, 3)
        self.assertEqual(w.wait, ("rest", "休息：Owenfrost 在喝水"))
        self.assertFalse(wd.sent("move_to", "Owentank", since=t0), "the main stands while the mage drinks")
        wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 100, False
        wd.step(w)
        self.assertIsNone(w.wait)
        res = [e for e in wd.events if e["event"] == "resume" and "rested_s" in e][-1]
        self.assertEqual((res["mage_mana"], res["mage_drinking"], res["still_low"]), (100, False, None))
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_the_wait_ends_after_rest_max_s(self):
        wd, w = started(LONG, 10, rest_max_s=20.0)
        wd.m["Owenfrost"]["drinking"] = True
        self.fight_then_calm(wd, w)
        self.assertEqual(w.wait[0], "rest")
        wd.step(w, 21)
        self.assertIsNone(w.wait)
        res = [e for e in wd.events if e["event"] == "resume" and "rested_s" in e][-1]
        self.assertEqual(res["still_low"], ["Owenfrost 在喝水"])

    def test_before_a_start_it_waits_for_the_mage(self):
        wd = World(LONG)
        w = walker(wd)
        wd.m["Owenfrost"]["mana_pct"] = 25
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertEqual(w.wait, ("rest_start", "出发前休息：Owenfrost 蓝 25%"))
        self.assertEqual(w.state()["wait_key"], "rest_start")
        wd.run(w, 5)
        self.assertFalse(wd.sent("move_to", "Owentank"), "no step before the mage has drunk")
        wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 60, True
        wd.run(w, 3)
        self.assertEqual(w.wait, ("rest_start", "出发前休息：Owenfrost 在喝水"))
        wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 100, False
        wd.run(w, 2)
        self.assertIsNone(w.wait)
        self.assertTrue(wd.sent("move_to", "Owentank"))
        res = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "rest_start"]
        self.assertEqual([(r["mage_mana"], r["still_low"]) for r in res], [(100, None)])
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_before_a_start_the_wait_is_capped_and_nothing_else_is_waited_for(self):
        wd = World(LONG)
        w = walker(wd, rest_max_s=10.0)
        wd.m["Owenheal"]["mana_pct"], wd.m["Owenblade"]["hp_pct"] = 20, 50   # the after-fight rest's reasons
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertIsNone(w.wait, "before a start only the mage is waited for")
        wd = World(LONG)
        w = walker(wd, rest_max_s=10.0)
        wd.m["Owenfrost"]["drinking"] = True
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 9)
        self.assertFalse(wd.sent("move_to", "Owentank"))
        wd.run(w, 3)
        self.assertTrue(wd.sent("move_to", "Owentank"), "rest_max_s 10: it goes")
        res = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "rest_start"][-1]
        self.assertEqual(res["still_low"], ["Owenfrost 在喝水"])

    def test_between_two_drinks_it_keeps_waiting(self):
        """Review-mage-mana-20261208 item 1: from 30 % the mage drinks twice; between the two there is a round with no
        aura at 56 %. The wait goes on until rest_mage_full_pct 95 (before a start and after a fight)."""
        for where in ("start", "fight"):
            if where == "start":
                wd = World(LONG)
                w = walker(wd)
                wd.m["Owenfrost"]["mana_pct"] = 30
                self.assertTrue(w.start("0:1,2,3")["ok"])
            else:
                wd, w = started(LONG, 10)
                wd.m["Owenfrost"]["mana_pct"] = 30
                self.fight_then_calm(wd, w)
            t0 = wd.now
            for pct, drinking in ((45, True), (55, True), (56, False), (60, True), (80, True), (90, False)):
                wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = pct, drinking
                wd.step(w)
                self.assertIsNotNone(w.wait, (where, pct))
            self.assertIn("等到 95%", w.wait[1], where)
            self.assertFalse(wd.sent("move_to", "Owentank", since=t0), where)
            wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 96, False
            wd.step(w, 2)
            self.assertTrue(wd.sent("move_to", "Owentank", since=t0), where)

    def test_a_rest_that_ran_out_does_not_carry_its_wait_into_the_next(self):
        """Follow-up review suggestion 1: a rest that ended at rest_max_s, or that a fight cut short, with the mage at
        50 % left the latch on; the next rest then waited 120 s for a mage at 50 % that does not even drink (its guard
        rests below 40 % only)."""
        for how in ("ran out", "a fight cut it short"):
            wd, w = started(LONG, 10, rest_max_s=10.0 if how == "ran out" else 120.0)
            wd.m["Owenfrost"]["drinking"] = True
            self.fight_then_calm(wd, w)
            self.assertEqual(w.wait[0], "rest", how)
            wd.m["Owenfrost"]["mana_pct"], wd.m["Owenfrost"]["drinking"] = 50, False
            wd.step(w, 12 if how == "ran out" else 2)
            if how == "ran out":
                self.assertNotEqual((w.wait or ("",))[0], "rest", "rest_max_s 10: on")
            else:
                self.assertEqual(w.wait, ("rest", "休息：Owenfrost 喝水中（蓝 50%，等到 95%）"), how)
            self.fight_then_calm(wd, w)                   # the next fight; the mage stays at 50 %, no drink
            self.assertIsNone(w.wait, f"{how}: nobody to wait for")

    def test_one_unread_round_does_not_end_the_wait(self):
        """Review item 6: a look that times out for one member makes it an unread wait; afterwards the rest goes on."""
        wd = World(LONG)
        w = walker(wd)
        wd.m["Owenfrost"]["mana_pct"] = 25
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.step(w)
        wd.m["Owenblade"]["life"] = "unreadable"
        wd.step(w)
        self.assertEqual(w.wait[0], "unread")
        wd.m["Owenblade"]["life"] = "alive"
        wd.step(w, 3)
        self.assertEqual(w.wait[0], "rest_start")
        self.assertFalse(wd.sent("move_to", "Owentank"))

    def test_the_mage_in_a_fight_or_above_40_is_not_waited_for(self):
        wd = World(LONG)
        w = walker(wd)
        wd.m["Owenfrost"]["mana_pct"] = 45
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertIsNone(w.wait)
        self.assertEqual(w._mage_low({"Owenfrost": {"life": "alive", "mana_pct": 20, "combat": True}}), [])
        self.assertEqual(w._mage_low({"Owenfrost": {"life": "dead", "mana_pct": 20}}), [])
        w0 = walker(World(LONG), rest_mage_mana_pct=0)
        self.assertEqual(w0._mage_low({"Owenfrost": {"life": "alive", "mana_pct": 5}}), [], "0: only while it drinks")


class Danger(unittest.TestCase):
    """Supervisor 2026-12-08 for the user: "终点或路线经过的怪比队伍主力高 5 级以上，就拒绝或绕开" (Mor'Ladim's graveyard
    wiped the party twice at 00:31 and 00:43 UTC; the 56 Sky Shadow in Deadwind Pass at 18:31); by kind since 16:12:
    elites, rares, hostile NPCs from 3 above, normal mobs from 7 (the mobs here are elites unless they say)."""

    def refused(self, mobs, *args, **kw):
        wd = World(LONG)
        wd.danger_in = remembered(*mobs)
        w = walker(wd)
        return wd, w, w.start("0:1,2,3", *args, **kw)

    def test_a_start_near_a_remembered_high_level_mob_is_refused(self):
        wd, w, ans = self.refused([("Mor'Ladim", 35, (390.0, 20.0, 0.0))])
        self.assertFalse(ans["ok"])
        self.assertIn("终点附近", ans["error"])
        self.assertIn("Mor'Ladim（35 级精英，比主力 Owentank 高 7 级）", ans["error"])
        self.assertIn('ignore_danger: ["Mor\'Ladim"]', ans["error"])
        self.assertEqual((w.phase, wd.sent("move_to"), wd.sent("path_plan")), ("idle", [], []), "nothing moved")
        self.assertTrue([e for e in wd.events if e["event"] == "danger_refused"])
        self.assertEqual(w.state()["danger"]["where"], "start")

    def test_a_later_walk_passing_one_is_refused(self):
        """The second walk's straight line; the first one, from the main, is left to its path_plan route."""
        wd = World([walk_seg(1, (0, 0, 0), (200.0, 0.0, 0.0)), walk_seg(2, (200.0, 0.0, 0.0), (400.0, 0.0, 0.0))])
        wd.danger_in = remembered(("Mor'Ladim", 35, (300.0, 30.0, 0.0)))
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("第 2 段步行路线上", ans["error"])
        self.assertEqual(ans["danger"][0]["yd"], 30)

    def test_the_walk_from_the_main_is_judged_by_its_route(self):
        """Review 3: its straight line passes within 30 yd, but the start is no refusal; the first path_plan route
        (a straight line here too) stops it before any step goes out."""
        wd, w, ans = self.refused([("Mor'Ladim", 35, (200.0, 30.0, 0.0))])
        self.assertTrue(ans["ok"], ans)
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Mor'Ladim", w.why)
        steps = [c for c in wd.sent("move_to", "Owentank") if d3([c[3]["x"], c[3]["y"], c[3]["z"]], [0, 0, 0]) > 1.0]
        self.assertEqual(steps, [], "no step went out (only the halt where it stands)")

    def test_ignore_danger_lets_the_executor_go(self):
        wd, w, ans = self.refused([("Mor'Ladim", 35, (390.0, 20.0, 0.0))], ignore_danger=["mor'ladim"])
        self.assertTrue(ans["ok"], ans)
        self.assertEqual(w.req["ignore_danger"], ["mor'ladim"])

    def test_below_its_kinds_line_or_an_outgrown_mob_do_not_count(self):
        """Supervisor 2026-12-08 16:12: elites, rares, hostile NPCs from 3 above the main, normal mobs from 7."""
        self.assertTrue(self.refused([("Defias Pillager", 30, (390.0, 20.0, 0.0))])[2]["ok"], "an elite 2 above: not")
        self.assertFalse(self.refused([("Defias Pillager", 31, (390.0, 20.0, 0.0))])[2]["ok"], "an elite 3 above")
        wd = World(LONG)
        wd.danger_in = remembered(("Mor'Ladim", 35, (390.0, 20.0, 0.0)))
        wd.m["Owentank"]["level"] = 33
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "the main is 33 now: 2 above, the memory says 35")

    def test_a_normal_mob_counts_from_7_above(self):
        """Highland Thrasher, a level 34 normal beast, stopped a level 29 main at 16:12 in Arathi Highlands."""
        def start(level, rank="normal", npc=False, guard=False):
            wd = World(LONG)
            raw = remembered(("Highland Thrasher", level, (390.0, 20.0, 0.0)))
            raw["entries"][0].update(rank=rank, npc=npc, guard=guard)
            wd.danger_in = raw
            return walker(wd).start("0:1,2,3")
        self.assertTrue(start(33)["ok"], "a normal mob 5 above (the 16:12 stop): not any more")
        self.assertTrue(start(34)["ok"], "6 above: not")
        ans = start(35)
        self.assertFalse(ans["ok"], "7 above")
        self.assertIn("Highland Thrasher（35 级，比主力 Owentank 高 7 级）", ans["error"])
        self.assertFalse(start(31, rank="rare")["ok"], "a rare one 3 above")
        ans = start(31, rank=None, npc=True)
        self.assertFalse(ans["ok"], "a hostile NPC 3 above (Samantha Swifthoof's kind)")
        self.assertIn("（31 级 NPC，比主力 Owentank 高 3 级）", ans["error"])
        self.assertTrue(start(30, rank=None, npc=True)["ok"], "an NPC 2 above that is no guard: the 3-level line")
        self.assertFalse(start(30, rank=None, npc=True, guard=True)["ok"], "a guard 2 above: every guard counts")

    def test_a_move_away_from_one_is_not_held_back(self):
        """The party stands next to Mor'Ladim (as after the wipe): walking off must work."""
        wd, w, ans = self.refused([("Mor'Ladim", 35, (0.0, 10.0, 0.0))])
        self.assertTrue(ans["ok"], ans)

    def test_every_way_out_of_a_patrol_works_and_a_way_in_does_not(self):
        """Review 1: Mor'Ladim left 8 places around the 00:31 fight; judged per place, all 16 ways out of it were
        refused. Judged per mob: the main inside its range is held back only by an end deeper in."""
        import math
        ring = [(math.cos(k * math.pi / 4) * r, math.sin(k * math.pi / 4) * r, 0.0)
                for k, r in zip(range(8), (30, 55, 40, 60, 35, 50, 45, 25))]
        mem = {"entries": [{"name": "Mor'Ladim", "map": 0, "level": 35, "rank": "elite", "t": 900.0,
                            "pts": [list(p) + [900.0] for p in ring]}]}
        for k in range(16):
            a = k * math.pi / 8
            end = (300.0 * math.cos(a), 300.0 * math.sin(a), 0.0)
            wd = World([walk_seg(1, (0, 0, 0), end)])
            wd.danger_in = mem
            w = walker(wd)
            self.assertTrue(w.start("0:1,2,3")["ok"], f"way out {k}")
            hits = w.danger.hits(0, [[0.0, 0.0, 0.0], list(end)], 40, 28, 5, (), [0.0, 0.0, 0.0])
            self.assertEqual(hits, [], f"the route of way out {k}")
        wd = World([walk_seg(1, (0, 0, 0), (40.0, 0.0, 0.0))])
        wd.danger_in = mem
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"], "the end is nearer to one of its places than the main: deeper in")
        wd = World([walk_seg(1, (0, 0, 0), (-60.0, 0.0, 0.0))])
        wd.danger_in = mem
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "a short way out: the end 25 yd from a place, as far as now")
        wd = World([walk_seg(1, (-300.0, 0, 0), (0.0, 0.0, 0.0))])
        wd.m["Owentank"]["pos"] = [-300.0, 0.0, 0.0]
        wd.danger_in = mem
        self.assertFalse(walker(wd).start("0:1,2,3")["ok"], "walking into it from outside")

    def test_the_end_where_it_stops_short(self):
        """Review 5: stop_short_yd ends the move 80 yd before the end, 100 yd from the mob there: no refusal."""
        wd, w, ans = self.refused([("Mor'Ladim", 35, (420.0, 0.0, 0.0))], stop_short_yd=80.0)
        self.assertTrue(ans["ok"], ans)
        self.assertFalse(self.refused([("Mor'Ladim", 35, (420.0, 0.0, 0.0))])[2]["ok"])

    def test_ignore_danger_does_not_hide_one_in_view_unless_asked(self):
        """Review 2: ignore_danger is for the memory; the mob itself walking at the party still stops the move."""
        for in_view, phase in ((False, "stopped"), (True, "moving")):
            wd = World(LONG)
            w = walker(wd)
            self.assertTrue(w.start("0:1,2,3", ignore_danger=["Mor'Ladim"], ignore_danger_in_view=in_view)["ok"])
            wd.run(w, 5)
            x = wd.m["Owentank"]["pos"][0]
            wd.view_mobs = [a_mob("Mor'Ladim", (x + 60.0, 15.0, 0.0))]
            wd.run(w, 2)
            self.assertEqual(w.phase, phase, in_view)
            if phase == "stopped":
                self.assertIn("ignore_danger_in_view: true", w.why)
                self.assertIn("离主力 62 码", w.why)

    def test_one_learnt_on_the_way_refuses_the_next_start(self):
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [a_mob("Sky Shadow", (x - 30.0, 0.0, 0.0), level=56, rank="normal")]   # behind: no stop
        wd.run(w, 2)
        self.assertEqual(w.phase, "moving")
        w.request_stop()
        wd.run(w, 2)
        wd.view_mobs = []
        wd.m["Owentank"]["pos"] = [x + 200.0, 0.0, 0.0]
        back = World([walk_seg(1, (x + 200.0, 0, 0), (x - 20.0, 0.0, 0.0))])
        back.m = wd.m
        w.deps = back
        ans = w.start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("Sky Shadow", ans["error"])

    def test_a_hostile_npc_from_the_sightings_cache_refuses_a_start(self):
        """Supervisor 2026-12-08: Samantha Swifthoof (level 40 NPC by the road) was never in the record's mobs then (the
        record has the hostile NPCs in sight only since the evening of 2026-12-08): the sightings cache brings her."""
        wd = World(LONG)
        wd.npc_danger = {0: [dict(a_mob("Samantha Swifthoof", (395.0, 25.0, 0.0), level=40, rank="normal"), t=950.0)]}
        w = walker(wd)
        w.tick()
        ans = w.start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("Samantha Swifthoof（40 级，比主力 Owentank 高 12 级）", ans["error"])
        self.assertEqual(w.danger.entries["0|Samantha Swifthoof"]["t"], 950.0, "last seen as the cache says")

    def test_the_sightings_are_read_every_15_s_and_an_error_logged_once(self):
        wd = World(LONG)
        w = walker(wd)
        for _ in range(10):
            w.tick()
            wd.advance(2.0)
        self.assertEqual(wd.npc_reads, 2, "20 s idle: at 0 and 16 s")
        wd.npc_danger = OSError("collector down")
        for _ in range(20):
            w.tick()
            wd.advance(2.0)
        self.assertEqual(len([e for e in wd.events if e["event"] == "danger_error"]), 1)

    def test_inside_counts_only_for_the_places_near_the_main(self):
        """Follow-up review 1: Samantha's places span 464 yd; standing 30 yd from one must not let a route pass the
        others unchecked."""
        mem = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "t": 900.0,
                            "pts": [[0.0, 30.0, 0.0, 900.0], [300.0, 20.0, 0.0, 900.0]]}]}
        wd = World(LONG)
        wd.danger_in = mem
        w = walker(wd)
        hits = w.danger.hits(0, [[0.0, 0.0, 0.0], [400.0, 0.0, 0.0]], 40, 28, 5, (), [0.0, 0.0, 0.0])
        self.assertEqual([(h["at"][0], h["yd"]) for h in hits], [(300.0, 20)], "the far place is judged by the route")
        self.assertEqual(w.danger.hits(0, [[0.0, 0.0, 0.0], [-200.0, 0.0, 0.0]], 40, 28, 5, (), [0.0, 0.0, 0.0]), [],
                         "the near one does not hold a way out back")

    def test_an_npc_seen_lately_on_the_way_stops_the_walk(self):
        """Follow-up review: an NPC out of every every-round look (behind a wall; before 2026-12-08 every NPC) is in
        no record's mobs; the cache's fresh place counts as in view."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        sam = dict(a_mob("Samantha Swifthoof", (x + 60.0, 15.0, 0.0), level=40, rank="normal"), kind="npc")
        w.danger.learn([sam], 0, 28, 5, wd.now - 100.0)
        wd.run(w, 2)
        self.assertEqual(w.phase, "moving", "seen 100 s ago: left to the next path_plan check")
        w.danger.learn([sam], 0, 28, 5, wd.now)
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Samantha Swifthoof", w.why)
        self.assertIn("ignore_danger_in_view: true", w.why)

    def test_a_killed_creatures_last_place_does_not_stop_the_walk(self):
        """Follow-up review 2 b: a creature is in the record while alive; its last place is no NPC place."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        w.danger.learn([a_mob("Mor'Ladim", (x + 60.0, 15.0, 0.0))], 0, 28, 5, wd.now)
        wd.run(w, 2)
        self.assertEqual(w.phase, "moving")

    def test_a_truncated_last_walk_is_not_cut(self):
        """Follow-up review 2 c: a route that ends short of the target is all to be walked."""
        far = [walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))]
        wd = World(far)
        wd.danger_in = remembered(("Mor'Ladim", 35, (240.0, 20.0, 0.0)))
        wd.path_plan = lambda member, target: {"status": "truncated", "checkpoints": line(wd.m[member]["pos"],
                                                                                         [250.0, 0.0, 0.0]),
                                               "actual_end": {"x": 250.0, "y": 0.0, "z": 0.0}}
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3", stop_short_yd=80.0)["ok"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上", w.why)

    def test_the_route_is_cut_where_it_stops_short(self):
        """Follow-up review 5: the start let it go, the first path_plan check must not stop it at the full end."""
        wd, w, ans = self.refused([("Mor'Ladim", 35, (420.0, 0.0, 0.0))], stop_short_yd=80.0)
        self.assertTrue(ans["ok"], ans)
        wd.run(w, 5)
        self.assertEqual(w.phase, "moving", w.why)

    def test_one_line_per_mob_in_view_and_remembered(self):
        """Follow-up review 10: the in-view hit names ignore_danger_in_view and the distance to the main."""
        hits = [{"name": "A", "yd": 10, "at": [0, 0, 0], "level": 35}, {"name": "A", "yd": 20, "at": [0, 0, 0],
                                                                         "level": 35, "in_view": True,
                                                                         "from_main_yd": 50},
                {"name": "B", "yd": 5, "at": [0, 0, 0], "level": 35}]
        one = Walker._one_per_name(hits)
        self.assertEqual([(h["name"], h.get("in_view")) for h in one], [("B", None), ("A", True)])

    def test_a_file_that_is_not_the_memory_does_not_stop_the_service(self):
        for raw in ({"entries": None}, {"entries": 3}, [1, 2], "x"):
            wd = World(LONG)
            wd.danger_in = raw
            w = walker(wd)
            self.assertEqual(w.danger.entries, {}, raw)
            self.assertTrue(w.start("0:1,2,3")["ok"])

    def test_the_check_off(self):
        wd = World(LONG)
        wd.danger_in = remembered(("Mor'Ladim", 35, (390.0, 20.0, 0.0)))
        self.assertTrue(walker(wd, danger_levels=0, danger_levels_elite=0).start("0:1,2,3")["ok"])
        self.assertFalse(walker(wd, danger_levels=0).start("0:1,2,3")["ok"], "normal mobs off, the elite still counts")
        self.assertTrue(walker(wd, danger_levels_elite=0).start("0:1,2,3")["ok"], "elites off: Mor'Ladim is one")

    def test_the_memory_learns_from_the_view_while_idle_and_writes_the_file(self):
        wd = World(LONG)
        wd.view_mobs = [a_mob("Sky Shadow", (50.0, 50.0, 0.0), level=56, rank="normal"),
                        a_mob("Highland Thrasher", (40.0, 0.0, 0.0), level=34, rank="normal"),
                        a_mob("Young Wolf", (20.0, 0.0, 0.0), level=30),
                        a_mob("Boulderfist Mauler", (60.0, 0.0, 0.0), level=31),
                        a_mob("Watcher", (30.0, 0.0, 0.0), level=40, reaction="neutral")]
        w = walker(wd)
        w.tick()
        names = sorted(e["name"] for e in (wd.saved_danger or {}).get("entries", []))
        self.assertEqual(names, ["Boulderfist Mauler", "Sky Shadow"],
                         "hostile, normal 7 or more above (not the 6 above), elite 3 or more (not the 2 above)")
        self.assertEqual(sorted(m["name"] for m in w.danger_state()["mobs"] if m["counts_now"]),
                         ["Boulderfist Mauler", "Sky Shadow"])
        self.assertEqual(w.danger_state()["levels"], {"normal": 7, "elite_rare_npc": 3, "every_hostile_guard": True,
                                                       "pack": {"levels": 3, "n": 3, "yd": 30.0},
                                                       "crowd": {"n": 0, "levels": -2, "yd": 30.0}})
        self.assertEqual(w.danger_state()["npc_yd"], 80.0)
        again = walker(World(LONG))
        again.deps.danger_in = wd.saved_danger
        again.danger = again._load_danger()
        self.assertEqual(sorted(m["name"] for m in again.danger_state()["mobs"]), ["Boulderfist Mauler", "Sky Shadow"],
                         "read back after a restart")

    def test_a_planned_route_passing_one_stops_the_move(self):
        """The straight line is clear (60 yd off), path_plan's route bends within 10 yd of it."""
        wd = World(LONG)
        wd.danger_in = remembered(("Mor'Ladim", 35, (200.0, 60.0, 0.0)))
        bend = [{"x": 0, "y": 0, "z": 0}, {"x": 200, "y": 50, "z": 0}, {"x": 400, "y": 0, "z": 0}]
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": bend,
                                               "actual_end": dict(zip("xyz", target))}
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Mor'Ladim", w.why)
        self.assertEqual(w.state()["danger"]["hits"][0]["yd"], 10)

    def test_one_in_view_ahead_stops_the_walk_one_behind_does_not(self):
        wd, w = started(LONG, 5)
        self.assertEqual(w.phase, "moving")
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [a_mob("Mor'Ladim", (x + 150.0, 0.0, 0.0))]
        wd.run(w, 1)
        self.assertEqual(w.phase, "moving", "on the path but beyond danger_ahead_yd (100): not yet")
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [a_mob("Mor'Ladim", (x - 30.0, 0.0, 0.0))]
        wd.run(w, 5)
        self.assertEqual(w.phase, "moving", "behind the main: the walk leads away from it")
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [a_mob("Mor'Ladim", (x + 60.0, 15.0, 0.0))]
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Mor'Ladim", w.why)
        self.assertLess(d3(wd.m["Owentank"]["pos"], [x, 0.0, 0.0]), 8.0, "it stopped where it was")
        stop = [e for e in wd.events if e["event"] == "stop"][-1]
        self.assertEqual(stop["danger"]["where"], "ahead")


class DangerByKind(unittest.TestCase):
    """Supervisor 2026-12-08 16:12: elites, rares, hostile NPCs from 3 above the main (28 here), normal mobs from 7;
    every check point (review-longmove-danger-kind-20261208 items 1-4)."""

    def ahead(self, mob, **over):
        wd, w = started(LONG, 5, **over)
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [dict(mob, pos=[x + 60.0, 15.0, 0.0])]
        wd.run(w, 2)
        return w

    def test_walking_ahead(self):
        self.assertEqual(self.ahead(a_mob("Boulderfist Mauler", (0, 0, 0), level=31)).phase, "stopped", "elite +3")
        self.assertEqual(self.ahead(a_mob("Boulderfist Mauler", (0, 0, 0), level=30)).phase, "moving", "elite +2")
        self.assertEqual(self.ahead(a_mob("Highland Thrasher", (0, 0, 0), level=34, rank="normal")).phase, "moving",
                         "normal +6")
        self.assertEqual(self.ahead(a_mob("Highland Thrasher", (0, 0, 0), level=35, rank="normal")).phase, "stopped",
                         "normal +7")

    def test_a_planned_route(self):
        bend = [{"x": 0, "y": 0, "z": 0}, {"x": 200, "y": 50, "z": 0}, {"x": 400, "y": 0, "z": 0}]

        def run(level, rank):
            wd = World(LONG)
            raw = remembered(("Highland Thrasher", level, (200.0, 60.0, 0.0)))
            raw["entries"][0]["rank"] = rank
            wd.danger_in = raw
            wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": bend,
                                                   "actual_end": dict(zip("xyz", target))}
            w = walker(wd)
            self.assertTrue(w.start("0:1,2,3")["ok"])
            wd.run(w, 5)
            return w.phase
        self.assertEqual(run(31, "elite"), "stopped")
        self.assertEqual(run(34, "normal"), "moving")
        self.assertEqual(run(35, "normal"), "stopped")

    def test_a_later_walk(self):
        def start(level, rank):
            wd = World([walk_seg(1, (0, 0, 0), (200.0, 0.0, 0.0)), walk_seg(2, (200.0, 0.0, 0.0), (400.0, 0.0, 0.0))])
            raw = remembered(("Highland Thrasher", level, (300.0, 30.0, 0.0)))
            raw["entries"][0]["rank"] = rank
            wd.danger_in = raw
            return walker(wd).start("0:1,2,3")["ok"]
        self.assertFalse(start(31, "rare"))
        self.assertTrue(start(34, "normal"))

    def test_the_sightings_cache_npc_line(self):
        """An NPC (kind npc) 3 above refuses the start; the same as a creature does not."""
        for kind, ok in (("npc", False), ("creature", True)):
            wd = World(LONG)
            wd.npc_danger = {0: [dict(a_mob("Samantha Swifthoof", (395.0, 25.0, 0.0), level=31, rank="normal"),
                                      t=950.0, kind=kind)]}
            w = walker(wd)
            w.tick()
            self.assertEqual(w.start("0:1,2,3")["ok"], ok, kind)

    def test_normal_mobs_off_keeps_the_elite_checks(self):
        """danger_levels 0 turns off normal mobs only: the view still learns an elite 3 above while idle, and one
        ahead still stops the walk."""
        wd = World(LONG)
        wd.view_mobs = [a_mob("Boulderfist Mauler", (60.0, 0.0, 0.0), level=31),
                        a_mob("Sky Shadow", (50.0, 50.0, 0.0), level=56, rank="normal")]
        w = walker(wd, danger_levels=0)
        w.tick()
        self.assertEqual(sorted(e["name"] for e in w.danger.entries.values()), ["Boulderfist Mauler"])
        self.assertEqual(self.ahead(a_mob("Boulderfist Mauler", (0, 0, 0), level=31), danger_levels=0).phase,
                         "stopped")

    def test_an_elite_in_view_on_the_planned_route(self):
        """The planned-route check takes the mobs in view too (live_hits): an elite 3 above on the route stops the
        move at the first plan, before any step (the walking check would only name it later as "前方")."""
        for over in ({}, {"danger_levels": 0}):
            wd = World(LONG)
            wd.view_mobs = [a_mob("Boulderfist Mauler", (200.0, 15.0, 0.0), level=31)]
            w = walker(wd, **over)
            self.assertTrue(w.start("0:1,2,3")["ok"])
            wd.run(w, 3)
            self.assertEqual(w.phase, "stopped", over)
            self.assertIn("规划的路线上有高等级怪：Boulderfist Mauler", w.why)
        wd = World(LONG)                 # ignore_danger skips the memory: the mob in view still counts, by its kind
        wd.view_mobs = [a_mob("Boulderfist Mauler", (200.0, 15.0, 0.0), level=31)]
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3", ignore_danger=["Boulderfist Mauler"])["ok"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Boulderfist Mauler", w.why)

    def test_normal_mobs_off_keeps_the_planned_route_check(self):
        bend = [{"x": 0, "y": 0, "z": 0}, {"x": 200, "y": 50, "z": 0}, {"x": 400, "y": 0, "z": 0}]
        wd = World(LONG)
        wd.danger_in = remembered(("Boulderfist Mauler", 31, (200.0, 60.0, 0.0)))
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": bend,
                                               "actual_end": dict(zip("xyz", target))}
        w = walker(wd, danger_levels=0)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Boulderfist Mauler", w.why)

    def test_an_npc_the_record_reports_without_kind_is_judged_as_the_npc(self):
        """Review item 1: Samantha in memory as an NPC, and in the record's view (no kind) 4 above, ahead."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        sam = a_mob("Samantha Swifthoof", (x + 60.0, 15.0, 0.0), level=32, rank="normal")
        w.danger.learn([dict(sam, kind="npc")], 0, 28, w._danger_levels(), wd.now - 100.0)
        wd.view_mobs = [sam]
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Samantha Swifthoof", w.why)


class DangerNpc(unittest.TestCase):
    """Supervisor 2026-12-08 after the Tarren Mill Deathguards (level 55 hostile NPCs on the road, roles gossip alone)
    killed Owentank and Owenheal at 10:15 UTC: "敌对阵营城镇（Tarren Mill 这类）的守卫一律算危险，用更大的范围（例如 80
    码）"; after the review: "危险 NPC 只算守卫类，也就是敌对、而且除了 gossip 没有任何服务角色的。另外，其他敌对 NPC 照旧按
    比主力高 3 级算。80 码只在主力还在 80 码外时用". The cache first had them at 10:14:58.6; the walker, reading it every
    15 s, took them at about 10:15:13; the big retreat paused the move at 10:15:07 (longmove.jsonl: steps until
    10:15:03)."""

    def npc_mem(self, level, at, npc=True, guard=True, name="Tarren Mill Deathguard"):
        raw = remembered((name, level, at))
        raw["entries"][0].update(rank="normal", npc=npc, guard=guard)
        return raw

    def test_every_guard_counts_whatever_its_level(self):
        wd = World(LONG)
        wd.danger_in = self.npc_mem(20, (390.0, 20.0, 0.0))     # 8 below the main
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("Tarren Mill Deathguard（20 级 NPC 守卫，比主力 Owentank 低 8 级，守卫不论等级都算）", ans["error"])
        self.assertTrue(walker(wd, danger_guards_all=0).start("0:1,2,3")["ok"], "off: the elite line (3 above)")

    def test_a_quest_npc_below_the_main_is_not_held_back(self):
        """Review npc 1: Deathstalker Lesh (25, questgiver) by the road to Shadowfang Keep, a level 29 main."""
        wd = World(LONG)
        wd.danger_in = self.npc_mem(25, (390.0, 20.0, 0.0), guard=False, name="Deathstalker Lesh")
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"])
        wd.danger_in = self.npc_mem(31, (390.0, 20.0, 0.0), guard=False, name="Deathstalker Lesh")
        self.assertFalse(walker(wd).start("0:1,2,3")["ok"], "3 above: the line for NPCs")

    def test_a_guard_far_above_a_high_main_still_counts(self):
        wd = World(LONG)
        wd.m["Owentank"]["level"] = 58
        wd.danger_in = self.npc_mem(55, (390.0, 20.0, 0.0))
        self.assertFalse(walker(wd).start("0:1,2,3")["ok"], "a guard 3 below a level 58 main")

    def test_the_cache_roles_make_the_guard(self):
        """danger_sightings gives kind and roles: gossip alone is a guard, a questgiver is not (end to end)."""
        for roles, ok in ((["gossip"], False), ([], False), (["questgiver"], True), (["gossip", "vendor"], True)):
            wd = World(LONG)
            wd.npc_danger = {0: [dict(a_mob("Tarren Mill Deathguard", (395.0, 25.0, 0.0), level=20, rank="normal"),
                                      t=950.0, kind="npc", roles=roles)]}
            self.assertEqual(walker(wd).start("0:1,2,3")["ok"], ok, roles)

    def test_the_start_reads_the_cache_first(self):
        """Review npc 7: idle, the cache is read every 15 s; a guard it took 5 s ago refuses the start at once."""
        wd = World(LONG)
        w = walker(wd)
        w.tick()                      # read at 0
        wd.advance(5.0)
        wd.npc_danger = {0: [dict(a_mob("Tarren Mill Deathguard", (395.0, 25.0, 0.0), level=55, rank="normal"),
                                  t=wd.now, kind="npc", roles=["gossip"])]}
        n0 = wd.npc_reads
        self.assertFalse(w.start("0:1,2,3")["ok"])
        self.assertEqual(wd.npc_reads, n0 + 1)

    def test_a_guard_counts_within_80_yd_of_the_end_a_creature_within_60(self):
        wd = World(LONG)
        wd.danger_in = self.npc_mem(55, (400.0, 70.0, 0.0))     # 70 yd from the end (400, 0)
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("Tarren Mill Deathguard", ans["error"])
        wd.danger_in = self.npc_mem(55, (400.0, 70.0, 0.0), npc=False, guard=False)
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "a creature 70 yd off: the 60 yd end radius")
        wd.danger_in = self.npc_mem(55, (400.0, 70.0, 0.0), guard=False)
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "an NPC that is no guard 70 yd off: the 60 yd end radius")
        wd.danger_in = self.npc_mem(55, (400.0, 85.0, 0.0))
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "a guard 85 yd off: beyond 80")

    def test_a_later_walk_70_yd_from_a_guard_is_refused(self):
        """Review npc 4 (engine: the later walks): a walk not from the main passes a guard 70 yd off."""
        segs = [walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0)), walk_seg(2, (100.0, 0.0, 0.0), (400.0, 0.0, 0.0))]
        wd = World(segs)
        wd.danger_in = self.npc_mem(55, (250.0, 70.0, 0.0))
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("第 2 段步行路线上", ans["error"])
        wd.danger_in = self.npc_mem(55, (250.0, 70.0, 0.0), guard=False)
        self.assertTrue(walker(wd).start("0:1,2,3")["ok"], "an NPC that is no guard: the 40 yd path radius")

    def test_a_planned_route_70_yd_from_a_guard_stops(self):
        wd = World(LONG)
        wd.danger_in = self.npc_mem(55, (200.0, 70.0, 0.0))     # 70 yd off the straight route
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Tarren Mill Deathguard", w.why)

    def test_a_planned_route_70_yd_from_a_guard_in_view_stops(self):
        """Review npc 4 (engine: the live part of the planned route): a guard in the record's view; ignore_danger
        skips the memory (the view learns it too), so only the view part can stop it (follow-up review 5)."""
        wd = World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3", ignore_danger=["Tarren Mill Deathguard"])["ok"])
        wd.view_mobs = [dict(a_mob("Tarren Mill Deathguard", (200.0, 70.0, 0.0), level=55, rank="normal"),
                             kind="npc", roles=["gossip"])]
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Tarren Mill Deathguard", w.why)

    def test_walking_a_guard_seen_lately_70_yd_beside_the_path_ahead_stops(self):
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        guard = dict(a_mob("Tarren Mill Deathguard", (x + 60.0, 70.0, 0.0), level=55, rank="normal"), kind="npc",
                     roles=["gossip"])
        w.danger.learn([guard], 0, 28, w._danger_levels(), wd.now)
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Tarren Mill Deathguard", w.why)

    def test_walking_a_guard_in_view_does_not_hide_another_ones_place_ahead(self):
        """Review hostile-npc-mobs 2026-12-08 item 1: since the record's mobs have the hostile NPCs in sight, one
        Deathguard in view (behind the main, off the way) dropped every remembered place of that name, so another
        Deathguard ahead, seen a moment ago and now behind a house, no longer stopped the walk."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        ahead = dict(a_mob("Tarren Mill Deathguard", (x + 60.0, 15.0, 0.0), level=55, rank="normal"), kind="npc",
                     roles=["gossip"])
        w.danger.learn([ahead], 0, 28, w._danger_levels(), wd.now)
        wd.view_mobs = [dict(ahead, pos=[x - 30.0, 90.0, 0.0])]       # the other one, in sight
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Tarren Mill Deathguard", w.why)

    def test_walking_a_guard_50_yd_from_another_ones_place_hides_it_at_no_age(self):
        """Follow-up review item 1 / 2: guard A in sight 55 yd beside the way (no hit itself), guard B's place 15 yd
        beside the path ahead, 50 yd from A, behind a house for 2 s / 9 s / 25 s: B's place stops the walk every time
        (a reach from A, 25 + 3 yd a second of the age, let it go after 9 s)."""
        for age in (2.0, 9.0, 25.0):
            wd, w = started(LONG, 5)
            x = wd.m["Owentank"]["pos"][0]
            b = dict(a_mob("Tarren Mill Deathguard", (x + 60.0, 15.0, 0.0), level=55, rank="normal"), kind="npc",
                     roles=["gossip"])
            w.danger.learn([b], 0, 28, w._danger_levels(), wd.now - age)
            wd.view_mobs = [dict(b, pos=[x + 30.0, 55.0, 0.0])]       # A
            wd.run(w, 2)
            self.assertEqual(w.phase, "stopped", f"B's place {age} s old")
            self.assertIn("前方有高等级怪：Tarren Mill Deathguard", w.why)

    def test_walking_a_creature_next_to_a_guards_place_does_not_hide_it(self):
        """Follow-up review item 2: a level 20 creature of another name 10 yd from B's place, no NPC of B's name in
        view: B's place stops the walk."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        b = dict(a_mob("Tarren Mill Deathguard", (x + 60.0, 15.0, 0.0), level=55, rank="normal"), kind="npc",
                 roles=["gossip"])
        w.danger.learn([b], 0, 28, w._danger_levels(), wd.now - 2.0)
        wd.view_mobs = [dict(a_mob("Hillsbrad Peasant", (x + 60.0, 25.0, 0.0), level=20, rank="normal"),
                             kind="creature")]
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Tarren Mill Deathguard", w.why)

    def test_walking_a_guard_20_yd_from_the_one_in_view_still_stops(self):
        """Second follow-up review 1: A in view 50 yd beside the path ahead, a place of the same name 20 yd from it
        (30 yd beside the path) seen 2 s ago: that place stops the walk (no dedupe within 25 yd either)."""
        wd, w = started(LONG, 5)
        x = wd.m["Owentank"]["pos"][0]
        b = dict(a_mob("Tarren Mill Deathguard", (x + 60.0, 30.0, 0.0), level=55, rank="normal"), kind="npc",
                 roles=["gossip"])
        w.danger.learn([b], 0, 28, w._danger_levels(), wd.now - 2.0)
        wd.view_mobs = [dict(b, pos=[x + 60.0, 50.0, 0.0])]
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Tarren Mill Deathguard", w.why)

    def test_walking_a_place_of_the_npc_in_view_counts_for_30_s_as_before(self):
        """The cost of not leaving a place out for a name in view, the same as before 2026-12-08 (no NPC in the view
        then): Samantha seen 10 s ago 15 yd beside the path ahead, now in view 45 yd beside it, still stops the walk;
        her place 40 s old (past DANGER_RECENT_S) does not."""
        for age, phase in ((10.0, "stopped"), (40.0, "moving")):
            wd, w = started(LONG, 5)
            x = wd.m["Owentank"]["pos"][0]
            sam = dict(a_mob("Samantha Swifthoof", (x + 60.0, 15.0, 0.0), level=40, rank="normal"), kind="npc",
                       roles=["questgiver"])
            w.danger.learn([sam], 0, 28, w._danger_levels(), wd.now - age)
            wd.view_mobs = [dict(sam, pos=[x + 60.0, 45.0, 0.0])]
            wd.run(w, 2)
            self.assertEqual(w.phase, phase, (age, w.why))

    def test_a_view_mob_the_memory_knows_as_a_guard_is_one(self):
        """The record's view gives no roles (or no kind): the memory's guard flag makes it a guard, so one 8 below the
        main ahead stops the walk; its own roles in the view win."""
        for roles, stops in ((None, True), (["questgiver"], False)):
            wd, w = started(LONG, 5)
            x = wd.m["Owentank"]["pos"][0]
            g = a_mob("Tarren Mill Deathguard", (x + 60.0, 15.0, 0.0), level=20, rank="normal")
            w.danger.learn([dict(g, kind="npc", roles=["gossip"])], 0, 28, w._danger_levels(), wd.now - 100.0)
            wd.view_mobs = [g if roles is None else dict(g, kind="npc", roles=roles)]
            wd.run(w, 2)
            self.assertEqual(w.phase == "stopped", stops, roles)

    def test_inside_80_yd_of_a_guard_a_route_through_it_still_stops(self):
        """Review npc 2: the main 60 yd from a guard with one place, the route through it to the far side: refused
        (judged with the usual 40 yd once within 80); walking away from it is not."""
        here = [0.0, 0.0, 0.0]
        m = danger.Memory()
        m.learn([dict(a_mob("Tarren Mill Deathguard", (60.0, 0.0, 0.0), level=55, rank="normal"), kind="npc",
                      roles=["gossip"])], 0, 29, danger.Levels(7, 3, guards_all=True), 1.0)
        L = danger.Levels(7, 3, guards_all=True)
        through = m.hits(0, [here, [60.0, 0.0, 0.0], [260.0, 0.0, 0.0]], 40, 29, L, here=here, npc_radius=80)
        self.assertEqual([h["name"] for h in through], ["Tarren Mill Deathguard"])
        away = m.hits(0, [here, [-200.0, 0.0, 0.0]], 40, 29, L, here=here, npc_radius=80)
        self.assertEqual(away, [])
        near = [25.0, 0.0, 0.0]     # 35 yd from it: inside its usual range, only going deeper counts
        self.assertEqual(m.hits(0, [near, [-200.0, 0.0, 0.0]], 40, 29, L, here=near, npc_radius=80), [])
        self.assertEqual([h["name"] for h in m.hits(0, [near, [55.0, 0.0, 0.0]], 40, 29, L, here=near,
                                                    npc_radius=80)], ["Tarren Mill Deathguard"])

    def test_leaving_a_town_between_two_guards_is_not_stopped(self):
        """Review npc 3: guards in a ring 60 yd round the main, seen just now; north between the two at (+-42, 42)
        goes on, east through (60, 0) and south-west past (-60, 0) stop."""
        ring = [(-42.0, 42.0), (42.0, 42.0), (-60.0, 0.0), (60.0, 0.0), (0.0, -60.0)]
        seen = [dict(a_mob(f"Deathguard {i}", (x, y, 0.0), level=55, rank="normal"), kind="npc", roles=["gossip"])
                for i, (x, y) in enumerate(ring)]
        L = danger.Levels(7, 3, guards_all=True)
        mp = [0.0, 0.0, 0.0]
        def hit(to):
            return [h["name"] for h in danger.live_hits(seen, mp, [list(to)], 40, 29, L, npc_radius=80)]
        self.assertEqual(hit((0.0, 300.0, 0.0)), [], "north between the two")
        self.assertIn("Deathguard 3", hit((300.0, 0.0, 0.0)), "east through one")
        self.assertIn("Deathguard 2", hit((-200.0, -60.0, 0.0)), "south-west past one")
        far = [dict(seen[0], pos=[150.0, 60.0, 0.0])]     # 162 yd from the main, 60 yd beside the path ahead
        self.assertEqual([h["name"] for h in danger.live_hits(far, mp, [[300.0, 0.0, 0.0]], 40, 29, L,
                                                              npc_radius=80)], ["Deathguard 0"])

    def test_the_sightings_are_read_every_3_s_while_moving(self):
        wd, w = started(LONG, 0)
        n0 = wd.npc_reads
        for _ in range(10):
            w.tick()
            wd.advance(1.0)
        self.assertGreaterEqual(wd.npc_reads - n0, 3, "10 s of a move: every 3 s")
        self.assertLessEqual(wd.npc_reads - n0, 4)


SW_FP, IF_FP = (-8840.56, 489.7, 109.61), (-4821.78, -1155.44, 502.21)   # the Stormwind / Ironforge flight points
SEWER_BEAST = (-8783.6, 487.4, 85.9)    # in the canal, 57 yd from SW_FP (the sightings cache, 2026-12-08)


class DangerCapital(unittest.TestCase):
    """Supervisor 2026-12-08 (msg_1c5743da3e30): "longmove 去 node:Stormwind 一直被拒，原因是 Sewer Beast（50 级稀有，运河
    水里的鳄鱼），离航点 57 码。它只在运河水里游，不上岸，挡住整座主城不合理 ... 在友方主城（Stormwind、Ironforge、
    Darnassus）范围内，稀有怪的半径缩小": a rare / elite creature seen in a friendly capital counts within
    danger_capital_yd (15) at the end, the later walks, the planned route and the path ahead."""

    def beast_mem(self, at=SEWER_BEAST, zone="Stormwind City", rank="rare", **entry):
        raw = remembered(("Sewer Beast", 50, at))
        raw["entries"][0].update(rank=rank, **entry)
        if zone is not None:
            raw["entries"][0]["pts"][0].append(zone)
        return raw

    def to_stormwind(self, mem, **over):
        """The 2026-12-08 13:06 plan: 3 yd to the Ironforge flight master, fly to Stormwind."""
        wd = World([walk_seg(1, IF_FP, (IF_FP[0], IF_FP[1] + 3.0, IF_FP[2]), "Ironforge, Dun Morogh"),
                    {"n": 2, "kind": "fly", "from": {"name": "Ironforge, Dun Morogh", "pos": list(IF_FP), "map": 0},
                     "to": {"name": "Stormwind, Elwynn", "pos": list(SW_FP), "map": 0}, "yd": 6307, "seconds": 225,
                     "info": {"node": 2}}], start=IF_FP)
        wd.m["Owentank"]["zone"] = "Ironforge"
        wd.danger_in = mem
        w = walker(wd, **over)
        return wd, w, w.start("0:-8840.56,489.7,109.61")

    def test_the_stormwind_flight_point_is_not_refused(self):
        wd, w, ans = self.to_stormwind(self.beast_mem())
        self.assertTrue(ans["ok"], ans)
        for over, why in (({"danger_capital_yd": 0}, "capital radius 0: off"), ({"danger_capitals": []}, "none")):
            ans = self.to_stormwind(self.beast_mem(), **over)[2]
            self.assertFalse(ans["ok"], why)
            self.assertIn("终点附近有高等级怪：Sewer Beast（50 级稀有，比主力 Owentank 高 22 级）", ans["error"])
            self.assertEqual(ans["danger"][0]["yd"], 57)
        self.assertFalse(self.to_stormwind(self.beast_mem(zone=None))[2]["ok"], "a place without its zone: as before")
        self.assertFalse(self.to_stormwind(self.beast_mem(zone="Elwynn Forest"))[2]["ok"], "outside a capital")

    def test_an_end_right_by_it_is_still_refused(self):
        wd, w, ans = self.to_stormwind(self.beast_mem(at=(SW_FP[0] + 10.0, SW_FP[1], 85.9)))
        self.assertFalse(ans["ok"])
        self.assertIn("Sewer Beast（50 级稀有，比主力 Owentank 高 22 级，主城 Stormwind City 里只算 15 码内）",
                      ans["error"])
        self.assertEqual((ans["danger"][0]["yd"], ans["danger"][0]["capital_yd"]), (10, 15.0))

    def test_guards_and_npcs_in_a_capital_keep_their_rules(self):
        guard = self.beast_mem(at=(SEWER_BEAST[0] + 15.0, SEWER_BEAST[1] + 20.0, 85.9), rank="normal", npc=True,
                               guard=True)                                     # 74 yd from SW_FP: the 80 yd rule
        self.assertFalse(self.to_stormwind(guard)[2]["ok"], "a guard")
        npc = self.beast_mem(rank="elite", npc=True)
        self.assertFalse(self.to_stormwind(npc)[2]["ok"], "an elite NPC 57 yd off: the usual 60 yd")
        normal = self.beast_mem(rank="normal")
        self.assertFalse(self.to_stormwind(normal)[2]["ok"], "a normal creature 22 above: the usual 60 yd")

    def test_a_later_walk_by_it(self):
        def start(dy, **over):
            segs = [walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0)), walk_seg(2, (100.0, 0.0, 0.0), (400.0, 0.0, 0.0))]
            wd = World(segs)
            wd.danger_in = self.beast_mem(at=(250.0, dy, 0.0))
            return walker(wd, **over).start("0:1,2,3")
        self.assertTrue(start(25.0)["ok"], "25 yd beside the second walk in Stormwind")
        ans = start(10.0)
        self.assertFalse(ans["ok"])
        self.assertIn("第 2 段步行路线上", ans["error"])
        self.assertFalse(start(25.0, danger_capital_yd=0)["ok"], "the usual 40 yd")

    def test_a_planned_route_by_it(self):
        """The memory part of the route check (path_plan's straight line here)."""
        def run(dy, **over):
            wd = World(LONG)
            wd.danger_in = self.beast_mem(at=(200.0, dy, 0.0))
            w = walker(wd, **over)
            self.assertTrue(w.start("0:1,2,3")["ok"])
            wd.run(w, 3)
            return w
        self.assertEqual(run(25.0).phase, "moving")
        w = run(10.0)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Sewer Beast（50 级稀有，比主力 Owentank 高 22 级，主城 Stormwind City "
                      "里只算 15 码内）", w.why)
        self.assertEqual(run(25.0, danger_capital_yd=0).phase, "stopped", "the usual 40 yd")

    def test_a_planned_route_by_one_in_view(self):
        """The view part of the route check: ignore_danger skips the memory (the view learns it too)."""
        def run(dy, zone):
            wd = World(LONG)
            w = walker(wd)
            self.assertTrue(w.start("0:1,2,3", ignore_danger=["Sewer Beast"])["ok"])
            wd.view_mobs = [dict(a_mob("Sewer Beast", (200.0, dy, 0.0), level=50, rank="rare"), zone=zone)]
            wd.run(w, 3)
            return w
        self.assertEqual(run(25.0, "Stormwind City").phase, "moving")
        w = run(10.0, "Stormwind City")
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Sewer Beast", w.why)
        w = run(25.0, None)
        self.assertEqual(w.phase, "stopped", "its nearest viewer's zone unknown: the usual 40 yd")
        self.assertIn("规划的路线上", w.why)

    def test_walking_ahead_by_one_in_view(self):
        def run(dy, zone="Stormwind City", rank="rare"):
            wd, w = started(LONG, 5)
            x = wd.m["Owentank"]["pos"][0]
            wd.view_mobs = [dict(a_mob("Sewer Beast", (x + 60.0, dy, 0.0), level=50, rank=rank), zone=zone)]
            wd.run(w, 2)
            return w
        self.assertEqual(run(25.0).phase, "moving", "25 yd beside the path ahead in Stormwind")
        w = run(10.0)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Sewer Beast", w.why)
        self.assertIn("只算 15 码内", w.why)
        self.assertEqual(run(25.0, zone="Elwynn Forest").phase, "stopped")
        self.assertEqual(run(25.0, rank="normal").phase, "stopped", "a normal creature: the usual 40 yd")

    def test_the_zone_comes_from_the_sightings_is_saved_and_served(self):
        """danger.json's Sewer Beast has no zone today: the cache's (its nearest viewer's) fills it in, it is
        written, GET /api/longmove/danger shows it and the capital setting, and the start goes."""
        wd = World(LONG)
        wd.danger_in = self.beast_mem(zone=None)
        wd.npc_danger = {0: [dict(a_mob("Sewer Beast", SEWER_BEAST, level=50, rank="rare"), t=950.0,
                                  kind="creature", roles=[], zone="Stormwind City")]}
        w = walker(wd)
        self.assertEqual(w.danger.entries["0|Sewer Beast"]["pts"][0][4], None)
        w.tick()
        saved = {e["name"]: e for e in wd.saved_danger["entries"]}
        self.assertEqual(saved["Sewer Beast"]["pts"], [list(SEWER_BEAST) + [950.0, "Stormwind City"]])
        st = w.danger_state()
        self.assertEqual(st["capital"], {"yd": 15.0, "zones": ["Stormwind City", "Ironforge", "Darnassus"]})
        mob = next(m for m in st["mobs"] if m["name"] == "Sewer Beast")
        self.assertEqual((mob["zone"], mob["capital_places"]), ("Stormwind City", 1))
        again = self.to_stormwind(wd.saved_danger)[2]
        self.assertTrue(again["ok"], "read back after a restart: the flight point is no longer refused")


# 2026-12-09 STV (Supervisor msg_44d311798cf4): Samantha Swifthoof's places in the live data/longmove/danger.json, the
# five of 02:43-03:42 UTC 2026-12-08 (34 hours before) first, then the ones of 13:17:02-13:17:51 UTC 2026-12-09
SAM_PLACES = [(-11635.3, -259.7, 33.5, 1796701333.39891), (-11687.7, -35.5, 14.5, 1796701083.24863),
              (-11390.1, -292.7, 60.2, 1796698177.97008), (-11364.8, -368.6, 66.7, 1796698144.94946),
              (-11684.4, -228.1, 40.7, 1796697822.75488), (-11494.4, -304.3, 36.1, 1796822222.50863),
              (-11516.9, -322.209, 36.7673, 1796822232.51948), (-11542.7, -322.852, 36.6778, 1796822245.52959),
              (-11567.1, -306.816, 36.6627, 1796822255.53919), (-11586.7, -290.751, 36.4769, 1796822267.5536),
              (-11613.1, -273.754, 39.6786, 1796822271.55732)]
NESINGWARY = (-11628.6, -54.6, 11.0)


class DangerFresh(unittest.TestCase):
    """W-D (Supervisor msg_33f9aaf2a8cc; msg_44d311798cf4): a remembered place refuses a start or stops a planned
    route only danger_fresh_s (120 s) after it was seen, the older ones go into the brief; a place a fresh look finds
    empty is dropped; the mobs in view while walking stop it as before."""

    def stv(self, here, end, now, route=None, **over):
        """Owentank (level 30, all five) at here, one walk to end, Samantha's places as the file had them; every
        member's look read and not cut at 40 (look_ok, look_full false: the live collector's loot_window_s 90), so a
        fresh look drops what it finds empty (review-danger-fresh 1 / 6: the dropping runs here too)."""
        wd = World([walk_seg(1, here, end)], start=here)
        wd.now = now
        for m in wd.m.values():
            m["level"], m["zone"] = 30, "Stranglethorn Vale"
            m["look_ok"], m["look_full"] = True, False
        wd.danger_in = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40.0, "rank": "normal",
                                     "npc": True, "guard": False, "t": SAM_PLACES[-1][3],
                                     "pts": [list(p) + ["Stranglethorn Vale"] for p in SAM_PLACES]}]}
        if route is not None:
            def plan(member, target):
                pts, a = [], wd.m[member]["pos"]
                for b in list(route) + [target]:
                    pts += line(a, b)[1 if pts else 0:]
                    a = b
                return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", target))}
            wd.path_plan = plan
        return wd, walker(wd, **over)

    def test_stv_the_old_places_go_into_the_brief_the_walk_goes_on(self):
        """13:13:42 UTC: Owentank at (-11481.4, -76.5) set off for Nesingwary; path_plan's route passed 1 yd from her
        place of 34 hours before, (-11684.4, -228.1), and the move stopped at once (13:13:43, again 13:17:22). Her
        places of 13:17 (30-80 s old here) lie 77 yd and more off the route: it walks to Nesingwary now."""
        route = [(-11560.0, -150.0, 35.0), (-11684.4, -227.1, 40.7), (-11700.0, -130.0, 25.0)]
        wd, w = self.stv((-11481.4, -76.5, 31.7), NESINGWARY, 1796822300.0, route)
        ans = w.start("0:-11628.6,-54.6,11.0")
        self.assertTrue(ans["ok"], ans)
        self.assertNotIn("danger_old", ans["plan"], "the straight line and the end pass no place of hers")
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        old = [o for e in wd.events if e["event"] == "danger_old" for o in e["old"]]
        self.assertEqual([(o["name"], o["at"], o["yd"], o["where"]) for o in old],
                         [("Samantha Swifthoof", [-11684.4, -228.1, 40.7], 1, "规划的路线上")])
        self.assertIn("规划的路线上：35 小时前在这附近见过 Samantha Swifthoof（40 级），现在不挡路（在 [-11684.4, -228.1, "
                      "40.7] 附近，离路线 1 码；只有 120 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪除外）", w.state()["warnings"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([e for e in wd.events if e["event"] in ("stop", "danger_refused")])
        self.assertEqual(len([e for e in wd.events if e["event"] == "danger_old"]), 1, "once a move")
        self.assertIn([-11684.4, -228.1, 40.7], [e["at"] for e in wd.events if e["event"] == "danger_dropped"],
                      "walking past it, a fresh look found her place of 34 hours before empty")

    def test_stv_a_place_seen_within_120_s_still_refuses(self):
        """13:19:08 UTC: the start to (-11633, -262.4) was refused for her place of 34 hours before, 4 yd from the
        end; 77 s before (13:17:51) she had been 23 yd from it, and that place refuses it now. 130 s later all her
        places are older than 120 s: it goes, the brief names the latest one near the end (3 minutes). An idle round
        before each start: the fresh looks drop her three places of 13:17 within 60 yd of the five (not the one 72 yd
        from Owenblade that refuses)."""
        from longmove.engine import brief_start
        here, end, to = (-11589.5, -344.0, 33.6), (-11633.0, -262.4, 34.3), "0:-11633,-262.4,34.3"
        wd, w = self.stv(here, end, 1796822348.89)
        w.tick()
        self.assertEqual(sorted(e["at"][0] for e in wd.events if e["event"] == "danger_dropped"),
                         [-11586.7, -11567.1, -11542.7])
        ans = w.start(to)
        self.assertFalse(ans["ok"])
        self.assertEqual((ans["danger"][0]["at"], ans["danger"][0]["yd"], ans["danger"][0]["seen_t"]),
                         ([-11613.1, -273.8, 39.7], 23, 1796822271.55732))
        self.assertIn("没有出发：终点附近有高等级怪：Samantha Swifthoof（40 级 NPC，比主力 Owentank 高 10 级）",
                      ans["error"])
        self.assertNotIn("danger_old", ans, "a mob a fresh place counts for is not one that 不挡路")
        wd, w = self.stv(here, end, 1796822348.89 + 130.0)
        w.tick()
        ans = w.start(to)
        self.assertTrue(ans["ok"], ans)
        self.assertEqual([(o["name"], o["at"], o["yd"], o["where"], o["ago_s"]) for o in ans["plan"]["danger_old"]],
                         [("Samantha Swifthoof", [-11613.1, -273.8, 39.7], 23, "终点附近", 207)])
        self.assertIn("终点附近：3 分钟前在这附近见过 Samantha Swifthoof（40 级），现在不挡路（在 [-11613.1, -273.8, 39.7] "
                      "附近，离路线 23 码；只有 120 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪除外）", ans["plan"]["warnings"])
        self.assertEqual(brief_start(ans)["warnings"], ans["plan"]["warnings"])
        wd, w = self.stv(here, end, 1796822348.89 + 130.0, danger_fresh_s=0)
        w.tick()
        ans = w.start(to)
        self.assertFalse(ans["ok"], "danger_fresh_s 0: every place counts, as before W-D")
        self.assertEqual(ans["danger"][0]["at"], [-11635.3, -259.7, 33.5])

    def test_a_plan_carries_the_brief_and_a_start_replaces_it(self):
        """POST /api/longmove/plan (make_plan) says it too; not from somewhere else than the main, not while she
        counts; the start's own brief replaces the plan's (no line twice)."""
        here, end, to = (-11589.5, -344.0, 33.6), (-11633.0, -262.4, 34.3), "0:-11633,-262.4,34.3"
        wd, w = self.stv(here, end, 1796822348.89 + 130.0)
        p = w.make_plan(to)
        self.assertEqual([o["at"] for o in p["danger_old"]], [[-11613.1, -273.8, 39.7]])
        self.assertIn(p["danger_old"][0]["text"], p["warnings"])
        self.assertNotIn("danger_old", w.make_plan(to, frm="0:-11589.5,-344,33.6"))
        ans = w.start(to, plan=p)
        self.assertEqual(sum(1 for t in ans["plan"]["warnings"] if t.startswith("终点附近：")), 1)
        self.assertEqual(len(ans["plan"]["danger_old"]), 1)
        wd, w = self.stv(here, end, 1796822348.89)
        self.assertNotIn("danger_old", w.make_plan(to), "she counts: the start refuses, nothing 不挡路")
        st = w.danger_state()
        self.assertEqual((st["fresh_s"], st["seen_yd"]), (120.0, 60.0))
        self.assertEqual([(m["places"], m["fresh_places"], m["gone_places"]) for m in st["mobs"]], [(11, 5, 0)])

    def test_one_in_view_ahead_still_stops_the_walk(self):
        """The every-round look (the record's mobs) is not the memory: Samantha in view ahead stops the walk though her
        remembered place on the route, 1000 s old, stopped nothing."""
        wd = World(LONG)
        wd.danger_in = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "npc": True,
                                     "t": wd.now - 1000.0, "pts": [[200.0, 10.0, 0.0, wd.now - 1000.0]]}]}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertTrue(ans["ok"])
        self.assertEqual([(o["where"], o["ago_s"]) for o in ans["plan"]["danger_old"]], [("第 1 段步行路线上", 1000)],
                         "the start's brief judges the walk from the main by its straight line")
        wd.run(w, 5)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertEqual([t for t in w.state()["warnings"] if "现在不挡路" in t],
                         ["第 1 段步行路线上：17 分钟前在这附近见过 Samantha Swifthoof（40 级），现在不挡路（在 [200.0, 10.0, "
                          "0.0] 附近，离路线 10 码；只有 120 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪除外）"], "once: the route's check does not repeat it")
        x = wd.m["Owentank"]["pos"][0]
        wd.view_mobs = [dict(a_mob("Samantha Swifthoof", (x + 60.0, 15.0, 0.0), level=40, rank="normal"), kind="npc",
                             roles=["questgiver"])]
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Samantha Swifthoof", w.why)

    def test_a_start_judges_and_briefs_after_its_own_sightings_read(self):
        """The plan said 不挡路 (3 minutes ago); before the start the sightings cache brings her 7 yd from her old
        place by the end, seen a second ago: the start refuses, without the plan's 不挡路 line. A refused start
        keeps the brief of another mob (warnings, danger_old)."""
        here, end, to = (-11589.5, -344.0, 33.6), (-11633.0, -262.4, 34.3), "0:-11633,-262.4,34.3"
        wd, w = self.stv(here, end, 1796822348.89 + 130.0)
        p = w.make_plan(to)
        self.assertTrue(p["danger_old"])
        wd.npc_danger = {0: [dict(a_mob("Samantha Swifthoof", (-11630.0, -265.0, 34.0), level=40, rank="normal"),
                                  kind="npc", roles=["questgiver"], t=wd.now - 1.0)]}
        ans = w.start(to, plan=p)
        self.assertFalse(ans["ok"])
        self.assertEqual((ans["danger"][0]["at"], ans["danger"][0]["seen_t"]), ([-11635.3, -259.7, 33.5], wd.now - 1.0))
        self.assertNotIn("danger_old", ans)
        self.assertNotIn("warnings", ans)
        wd, w = self.stv(here, end, 1796822348.89 + 130.0)
        wd.npc_danger = {0: [dict(a_mob("Mor'Ladim", (-11630.0, -265.0, 34.0), level=35), t=wd.now - 1.0)]}
        ans = w.start(to)
        self.assertFalse(ans["ok"])
        self.assertIn("Mor'Ladim", ans["error"])
        self.assertEqual([o["name"] for o in ans["danger_old"]], ["Samantha Swifthoof"])
        self.assertEqual(ans["warnings"], [ans["danger_old"][0]["text"]])

    def test_a_mob_that_stops_the_route_is_not_also_in_the_brief(self):
        """Her place 30 s old on the route stops it; her place 1000 s old farther on is no 不挡路 line."""
        wd = World(LONG)
        wd.danger_in = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "npc": True,
                                     "t": wd.now - 30.0, "pts": [[200.0, 10.0, 0.0, wd.now - 30.0],
                                                                 [300.0, 10.0, 0.0, wd.now - 1000.0]]}]}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertTrue(ans["ok"], "the walk from the main: left to its route")
        self.assertNotIn("danger_old", ans["plan"], "she counts on its straight line: nothing 不挡路")
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Samantha Swifthoof", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "danger_old"])

    def test_the_routes_brief_names_her_latest_place_near_it(self):
        """path_plan's route bends 50 yd off the straight line (which passes no place of hers): of her two old places
        by the bend the brief names the one seen 1000 s ago (12 yd), not the nearer one of 5000 s ago (7 yd)."""
        wd = World(LONG)
        wd.danger_in = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "npc": True,
                                     "t": wd.now - 1000.0, "pts": [[150.0, 45.0, 0.0, wd.now - 5000.0],
                                                                   [250.0, 50.0, 0.0, wd.now - 1000.0]]}]}
        bend = [{"x": 0, "y": 0, "z": 0}, {"x": 200, "y": 50, "z": 0}, {"x": 400, "y": 0, "z": 0}]
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": bend,
                                               "actual_end": dict(zip("xyz", target))}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertNotIn("danger_old", ans["plan"])
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        old = [o for e in wd.events if e["event"] == "danger_old" for o in e["old"]]
        self.assertEqual([(o["at"], o["yd"], o["ago_s"]) for o in old], [([250.0, 50.0, 0.0], 12, 1000)])

    def test_a_short_danger_fresh_s_holds_for_the_npc_places_walking_too(self):
        """The memory's NPC places counted as in view (30 s) are memory too: danger_fresh_s 10 cuts them to 10 s."""
        for fresh, age, phase in ((120.0, 20.0, "stopped"), (10.0, 20.0, "moving"), (10.0, 5.0, "stopped")):
            wd, w = started(LONG, 5, danger_fresh_s=fresh)
            x = wd.m["Owentank"]["pos"][0]
            sam = dict(a_mob("Samantha Swifthoof", (x + 60.0, 15.0, 0.0), level=40, rank="normal"), kind="npc")
            w.danger.learn([sam], 0, 28, w._danger_levels(), wd.now - age)
            wd.run(w, 2)
            self.assertEqual(w.phase, phase, (fresh, age, w.why))

    def seen_world(self, blade=(390.0, -20.0, 0.0), **member):
        """Samantha's place 40 s old (older than the walk's 30 s of NPC places in view) 22 yd from the end of LONG
        (400, 0, 0); Owenblade at blade (40 yd from it) and every member with a look read this round and not cut at 40
        (look_ok, look_full false: loot_window_s on)."""
        wd = World(LONG)
        for m in wd.m.values():
            m["look_ok"], m["look_full"] = True, False
        wd.m["Owenblade"].update(pos=list(blade), **member)
        wd.danger_in = {"entries": [{"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "npc": True,
                                     "t": 960.0, "pts": [[390.0, 20.0, 0.0, 960.0]]}]}
        return wd, walker(wd)

    def drops(self, wd):
        return [e for e in wd.events if e["event"] == "danger_dropped"]

    def test_a_place_a_fresh_look_finds_empty_is_dropped(self):
        wd, w = self.seen_world()
        self.assertFalse(w.start("0:1,2,3")["ok"], "remembered 40 s ago 22 yd from the end")
        w.tick()
        self.assertEqual([(d["name"], d["at"], d["by"], d["by_yd"], d["age_s"]) for d in self.drops(wd)],
                         [("Samantha Swifthoof", [390.0, 20.0, 0.0], "Owenblade", 40, 40)])
        self.assertTrue(w.start("0:1,2,3")["ok"])
        saved = wd.saved_danger["entries"][0]
        self.assertEqual((saved["pts"], saved["gone"]), ([], [[390.0, 20.0, 0.0, 1000.0]]))

    def test_no_drop_without_a_fresh_complete_look_near_it_or_with_her_in_view(self):
        sam = dict(a_mob("Samantha Swifthoof", (900.0, 900.0, 0.0), level=40, rank="normal"), kind="npc",
                   roles=["questgiver"])
        for why, kw, view in (("his look came back with 40 units", {"look_full": True}, {}),
                              ("not known whether it was full (loot_window_s 0)", {"look_full": None}, {}),
                              ("his look was not read this round", {"look_ok": False}, {}),
                              ("farther than danger_seen_yd (60)", {"blade": (390.0, -45.0, 0.0)}, {}),
                              ("dead", {"life": "dead"}, {}),
                              ("flying", {"flying": True}, {}),
                              ("the record 10 s old (snapshot_max_age_s 5)", {}, {"age": 10.0}),
                              ("she is in the record's mobs (elsewhere)", {}, {"view_mobs": [sam]}),
                              ("the record's mobs reach 30 yd from a member only (range_yd)", {}, {"range_yd": 30})):
            wd, w = self.seen_world(**kw)
            for k, x in view.items():
                if k == "range_yd":
                    plain = wd.view
                    wd.view = lambda plain=plain, x=x: dict(plain(), range_yd=x)
                else:
                    setattr(wd, k, x)
            w.tick()
            self.assertEqual(self.drops(wd), [], why)
            self.assertFalse(w.start("0:1,2,3")["ok"], why)
        wd, w = self.seen_world()
        plain = wd.view
        wd.view = lambda: dict(plain(), range_yd=100)
        w.tick()
        self.assertEqual(len(self.drops(wd)), 1, "range_yd 100: 40 yd is within it")

    def test_the_atlas_does_not_bring_a_dropped_place_back(self):
        """Samantha is in the atlas (a questgiver): its records keep the last time she was seen at each place, read
        every 15 s; one a fresh look found empty since is not learnt again, one seen there later is."""
        wd, w = self.seen_world()
        atlas = dict(a_mob("Samantha Swifthoof", (390.0, 20.0, 0.0), level=40, rank="normal"), kind="npc",
                     roles=["questgiver"], t=960.0)
        wd.npc_danger = {0: [atlas]}
        w.tick()
        self.assertEqual(len(self.drops(wd)), 1)
        for _ in range(10):
            wd.advance(2.0)
            w.tick()
        self.assertGreaterEqual(wd.npc_reads, 2)
        self.assertEqual((len(self.drops(wd)), w.danger.entries["0|Samantha Swifthoof"]["pts"]), (1, []))
        self.assertTrue(w.start("0:1,2,3")["ok"], "not back: the start goes")
        wd.npc_danger = {0: [dict(atlas, t=wd.now)]}
        w.danger_sight_t = 0.0
        w._learn_danger(wd.view(), wd.now)
        self.assertEqual([q[3] for q in w.danger.entries["0|Samantha Swifthoof"]["pts"]], [wd.now],
                         "seen there again: learnt, and not dropped in the round that saw her")


def sam_mob(pos, **kw):
    """Samantha Swifthoof as the sightings cache / atlas brings her (a level 40 questgiver NPC)."""
    return dict(a_mob("Samantha Swifthoof", pos, level=40, rank="normal"), kind="npc", roles=["questgiver"], **kw)


def sam_entry(*places):
    """Her memory entry as danger.json keeps it: places (x, y, z, t)."""
    return {"name": "Samantha Swifthoof", "map": 0, "level": 40, "rank": "normal", "npc": True,
            "t": max(p[3] for p in places), "pts": [list(p) for p in places]}


class DangerFreshFix(unittest.TestCase):
    """The W-D fix round (review-danger-fresh-20261209: 2 medium, 5 low; Supervisor msg_fdda1f22866f: guards always
    count, a plan says a start would be refused; msg_6a79c9cf5c7f: so do the seed's mobs)."""

    def looks(self, wd, blade=None):
        """Every member's look read and not cut at 40 (the live collector's loot_window_s 90); Owenblade at blade."""
        for m in wd.m.values():
            m["look_ok"], m["look_full"] = True, False
        if blade is not None:
            wd.m["Owenblade"]["pos"] = list(blade)
        return wd

    def drops(self, wd):
        return [e for e in wd.events if e["event"] == "danger_dropped"]

    # review 1: the walk's 30 s of NPC places are not dropped
    def test_an_npc_seen_2_s_ago_behind_a_rock_still_stops_the_walk(self):
        """The review's case: an NPC-only look saw Samantha 2 s ago 50 yd ahead behind a rock, no every-round look
        shows her, Owenblade's look is not cut at 40 and he is within 60 yd of her: the walk stops, nothing is
        dropped (cc7b8a1 dropped her and walked on)."""
        wd = self.looks(World(LONG))
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 5)
        self.assertEqual(w.phase, "moving", w.why)
        x = wd.m["Owentank"]["pos"][0]
        sam = sam_mob((x + 50.0, 15.0, 0.0))
        w.danger.learn([sam], 0, 28, w._danger_levels(), wd.now - 2.0)   # the cache's sighting of 2 s ago
        wd.m["Owenblade"]["pos"] = [x - 4.0, 0.0, 0.0]
        self.assertLessEqual(d3(wd.m["Owenblade"]["pos"], sam["pos"]), 60.0)
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("前方有高等级怪：Samantha Swifthoof", w.why)
        self.assertEqual(self.drops(wd), [])

    def test_an_npc_place_is_dropped_once_older_than_the_walks_30_s(self):
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        wd.danger_in = {"entries": [sam_entry((390.0, 20.0, 0.0, wd.now - 20.0))]}
        w = walker(wd)
        w.tick()
        self.assertEqual(self.drops(wd), [], "20 s old: the walk would count it as in view")
        wd.advance(11.0)
        w.tick()
        self.assertEqual([(d["at"], d["age_s"], d["again_s"]) for d in self.drops(wd)], [([390.0, 20.0, 0.0], 31, None)])

    # review 4: an NPC only the NPC-only look sees
    def test_an_npc_the_npc_only_look_keeps_seeing_is_not_learnt_back_and_dropped(self):
        """The review's probe: idle 30 s, the cache read twice, her last_seen a second old each time, Owenblade's look
        40 yd from her without her: no danger_dropped (cc7b8a1: one at each read)."""
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        w = walker(wd)
        for _ in range(16):
            wd.npc_danger = {0: [sam_mob((390.0, 20.0, 0.0), t=wd.now - 1.0)]}
            w.tick()
            wd.advance(2.0)
        self.assertGreaterEqual(wd.npc_reads, 2)
        self.assertEqual(self.drops(wd), [])
        self.assertEqual(len(w.danger.entries["0|Samantha Swifthoof"]["pts"]), 1)

    def test_a_place_dropped_again_soon_after_logs_no_second_line(self):
        """An NPC-only look sees her every 60 s: each sighting is learnt (newer than the drop) and dropped 30 s
        later; one danger_dropped line for the lot (DANGER_DROP_QUIET_S 300), the gone place's time goes on."""
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        w = walker(wd)
        t0 = wd.now
        for _ in range(100):
            wd.npc_danger = {0: [sam_mob((390.0, 20.0, 0.0), t=t0 + 60.0 * ((wd.now - t0) // 60.0))]}
            w.tick()
            wd.advance(2.0)
        lines = self.drops(wd)
        self.assertEqual([(d["at"], d["again_s"]) for d in lines], [([390.0, 20.0, 0.0], None)])
        gone = w.danger.entries["0|Samantha Swifthoof"]["gone"]
        self.assertEqual(len(gone), 1)
        self.assertGreater(gone[0][3], lines[0]["t"] + 100.0, "dropped twice more since, without a line")

    # review 2 / Supervisor msg_fdda1f22866f: a guard always counts
    def test_a_guard_seen_10_minutes_ago_by_the_end_still_refuses(self):
        """A Tarren Mill Deathguard's post 30 yd from the end, seen 10 minutes ago (cc7b8a1 let it go with a brief
        line): refused as at 27d8975; Samantha's place as old by the end is only in the brief."""
        wd = World(LONG)
        guard = {"name": "Tarren Mill Deathguard", "map": 0, "level": 55, "rank": "normal", "npc": True, "guard": True,
                 "t": wd.now - 600.0, "pts": [[400.0, 30.0, 0.0, wd.now - 600.0]]}
        wd.danger_in = {"entries": [guard, sam_entry((390.0, -15.0, 0.0, wd.now - 600.0))]}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("没有出发：终点附近有高等级怪：Tarren Mill Deathguard（55 级 NPC 守卫，比主力 Owentank 高 27 级，守卫不论"
                      "等级都算），在 [400.0, 30.0, 0.0] 附近，离路线 30 码（10 分钟前见过；守卫看到过就一直拦）", ans["error"])
        self.assertEqual([(h["name"], h["always"]) for h in ans["danger"]], [("Tarren Mill Deathguard", "guard")])
        self.assertEqual([o["name"] for o in ans["danger_old"]], ["Samantha Swifthoof"])
        st = {m["name"]: m for m in w.danger_state()["mobs"]}
        self.assertEqual((st["Tarren Mill Deathguard"]["always"], st["Tarren Mill Deathguard"]["fresh_places"],
                          st["Samantha Swifthoof"]["always"], st["Samantha Swifthoof"]["fresh_places"]),
                         ("guard", 1, None, 0))

    def test_a_guard_post_10_minutes_old_on_the_route_stops_it(self):
        wd = World(LONG)
        wd.danger_in = {"entries": [{"name": "Tarren Mill Deathguard", "map": 0, "level": 55, "rank": "normal",
                                     "npc": True, "guard": True, "t": wd.now - 600.0,
                                     "pts": [[200.0, 20.0, 0.0, wd.now - 600.0]]}]}
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"], "the walk from the main: left to its route")
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Tarren Mill Deathguard", w.why)
        self.assertIn("（10 分钟前见过；守卫看到过就一直拦）", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "danger_old"])

    # Supervisor msg_6a79c9cf5c7f: the seed's mobs always count
    def test_a_seed_place_10_minutes_old_refuses_samantha_34_hours_old_does_not(self):
        """Mor'Ladim from a file written before the seed flag (SEED_NAMES gives it) 30 yd from the end, seen 10
        minutes ago: refused; Samantha's place of 34 hours before by the end: only the brief."""
        wd = World(LONG)
        mor = {"name": "Mor'Ladim", "map": 0, "level": 35, "rank": "elite", "npc": False, "guard": False,
               "t": wd.now - 600.0, "pts": [[400.0, 30.0, 0.0, wd.now - 600.0]]}
        sam = sam_entry((390.0, -15.0, 0.0, wd.now - 124477.0))
        wd.danger_in = {"entries": [mor, sam]}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("没有出发：终点附近有高等级怪：Mor'Ladim（35 级精英，比主力 Owentank 高 7 级），在 [400.0, 30.0, 0.0] "
                      "附近，离路线 30 码（10 分钟前见过；种子名录里的精英 / 稀有怪看到过就一直拦）", ans["error"])
        self.assertEqual([(o["name"], o["ago_s"]) for o in ans["danger_old"]], [("Samantha Swifthoof", 124477)])
        st = {m["name"]: m for m in w.danger_state()["mobs"]}
        self.assertEqual((st["Mor'Ladim"]["seed"], st["Mor'Ladim"]["always"], st["Samantha Swifthoof"]["seed"]),
                         (True, "seed", False))
        w.danger_dirty = True
        w.flush_danger()
        self.assertEqual({e["name"]: e.get("seed") for e in wd.saved_danger["entries"]},
                         {"Mor'Ladim": True, "Samantha Swifthoof": None}, "the flag is kept in the file")
        wd = World(LONG)
        wd.danger_in = {"entries": [sam]}
        ans = walker(wd).start("0:1,2,3")
        self.assertTrue(ans["ok"], ans)
        self.assertEqual([o["name"] for o in ans["plan"]["danger_old"]], ["Samantha Swifthoof"])

    # Supervisor msg_2aa2bbba7b6f: a normal mob of the seed has the 120 s
    def test_a_normal_seed_place_10_minutes_old_is_only_the_brief_30_s_old_refuses(self):
        """Sky Shadow (56, normal, of the seed: the flag from SEED_NAMES) 30 yd from the end: seen 10 minutes ago
        the start goes, the brief names it; seen 30 s ago it refuses, with no "看到过就一直拦"."""
        wd = World(LONG)
        sky = {"name": "Sky Shadow", "map": 0, "level": 56, "rank": "normal", "npc": False, "guard": False,
               "t": wd.now - 600.0, "pts": [[400.0, 30.0, 0.0, wd.now - 600.0]]}
        wd.danger_in = {"entries": [sky]}
        w = walker(wd)
        ans = w.start("0:1,2,3")
        self.assertTrue(ans["ok"], ans)
        self.assertEqual([(o["name"], o["ago_s"]) for o in ans["plan"]["danger_old"]], [("Sky Shadow", 600)])
        st = {m["name"]: m for m in w.danger_state()["mobs"]}
        self.assertEqual((st["Sky Shadow"]["seed"], st["Sky Shadow"]["always"]), (True, None))
        wd = World(LONG)
        wd.danger_in = {"entries": [dict(sky, t=wd.now - 30.0, pts=[[400.0, 30.0, 0.0, wd.now - 30.0]])]}
        ans = walker(wd).start("0:1,2,3")
        self.assertFalse(ans["ok"])
        self.assertIn("没有出发：终点附近有高等级怪：Sky Shadow（56 级，比主力 Owentank 高 28 级），在 [400.0, 30.0, 0.0] "
                      "附近，离路线 30 码；", ans["error"])
        self.assertNotIn("一直拦", ans["error"])

    # Supervisor msg_fdda1f22866f 3: a plan says when a start would be refused
    def test_a_plan_says_when_a_start_would_be_refused(self):
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((400.0, 20.0, 0.0, wd.now - 30.0))]}
        w = walker(wd)
        p = w.make_plan("0:1,2,3", refuse_note=True)
        say = ("按现在的危险记忆，出发会被拒（终点附近有高等级怪：Samantha Swifthoof（40 级 NPC，比主力 Owentank 高 12 级），在 "
               "[400.0, 20.0, 0.0] 附近，离路线 20 码；交回给执行者：换路线或目标，确实要去就带 ignore_danger: "
               "[\"Samantha Swifthoof\"] 重新出发）")
        self.assertTrue(p["ok"], "a note: the plan itself is as it was")
        self.assertEqual((p["warnings"], p["would_refuse"]["text"], [h["name"] for h in p["would_refuse"]["danger"]]),
                         ([say], say, ["Samantha Swifthoof"]))
        self.assertEqual(p["segments"], LONG)
        self.assertNotIn("would_refuse", w.make_plan("0:1,2,3"), "only POST /api/longmove/plan asks for it")
        self.assertFalse(w.start("0:1,2,3", plan=p)["ok"])
        ans = w.start("0:1,2,3", plan=p, ignore_danger=["Samantha Swifthoof"])
        self.assertTrue(ans["ok"])
        self.assertNotIn("would_refuse", ans["plan"])
        self.assertNotIn(say, ans["plan"]["warnings"], "the start judged again: the note is gone")
        wd = World(LONG)
        p = walker(wd).make_plan("0:1,2,3", refuse_note=True)
        self.assertEqual((p.get("warnings"), "would_refuse" in p), ([], False), "nothing near: no note")

    # Supervisor msg_2aa2bbba7b6f: a plan with ignore_danger does not say "会被拒" for those mobs
    def test_a_plan_with_ignore_danger_says_no_refusal_for_them(self):
        """review-danger-fresh-followup-20261209 low 5: her two places in ONE entry (two sam_entry of the same key
        kept only the second, so the first half tested nothing); without ignore_danger the plan says "会被拒"."""
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((400.0, 20.0, 0.0, wd.now - 30.0), (200.0, 10.0, 0.0, wd.now - 1000.0))]}
        w = walker(wd)
        self.assertEqual(len(w.danger.entries["0|Samantha Swifthoof"]["pts"]), 2, "both places kept")
        p = w.make_plan("0:1,2,3", refuse_note=True)
        self.assertEqual([h["name"] for h in p["would_refuse"]["danger"]], ["Samantha Swifthoof"],
                         "not ignored: the fresh place by the end refuses")
        p = w.make_plan("0:1,2,3", refuse_note=True, ignore_danger=["samantha swifthoof "])
        self.assertTrue(p["ok"])
        self.assertEqual((p.get("warnings"), "would_refuse" in p, "would_stop" in p, "danger_old" in p),
                         ([], False, False, False), "ignored (any case, as a start takes it): no note and no brief for her")
        self.assertTrue(w.start("0:1,2,3", plan=p, ignore_danger=["Samantha Swifthoof"])["ok"], "the start agrees")
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((400.0, 20.0, 0.0, wd.now - 30.0))]}
        p = walker(wd).make_plan("0:1,2,3", refuse_note=True, ignore_danger=["Gnarl"])
        self.assertEqual([h["name"] for h in p["would_refuse"]["danger"]], ["Samantha Swifthoof"], "another name")

    # review-danger-fresh-followup-20261209 low 2 (option a): the walk from the main by its straight line
    def test_a_plan_says_the_first_walk_would_stop(self):
        """Samantha seen 30 s ago 10 yd off the walk from the main (200 yd before the end): the start goes (that walk
        is left to its path_plan route), so the plan says "出发后第一段路会停下（…）" (would_stop), first; the start's
        plan drops it; the walk then stops after its first path_plan, as the note said."""
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((200.0, 10.0, 0.0, wd.now - 30.0))]}
        w = walker(wd)
        p = w.make_plan("0:1,2,3", refuse_note=True)
        say = ("出发后第一段路会停下（按现在的危险记忆、按直线判断，出发后按 path_plan 的路线再判断：第 1 段步行路线上有高等级怪："
               "Samantha Swifthoof（40 级 NPC，比主力 Owentank 高 12 级），在 [200.0, 10.0, 0.0] 附近，离路线 10 码；交回给执行者："
               "换路线或目标，确实要去就带 ignore_danger: [\"Samantha Swifthoof\"] 重新出发）")
        self.assertEqual((p["warnings"], p["would_stop"]["text"], [h["name"] for h in p["would_stop"]["danger"]],
                          [h["where"] for h in p["would_stop"]["danger"]]),
                         ([say], say, ["Samantha Swifthoof"], ["第 1 段步行路线上"]))
        self.assertNotIn("would_refuse", p)
        self.assertEqual(p["segments"], LONG, "a note: the plan itself is as it was")
        self.assertNotIn("would_stop", w.make_plan("0:1,2,3"), "only POST /api/longmove/plan asks for it")
        self.assertNotIn("would_stop", w.make_plan("0:1,2,3", refuse_note=True, ignore_danger=["Samantha Swifthoof"]))
        ans = w.start("0:1,2,3", plan=p)
        self.assertTrue(ans["ok"], ans)
        self.assertNotIn("would_stop", ans["plan"])
        self.assertNotIn(say, ans["plan"]["warnings"], "the start judged again: the note is gone")
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("规划的路线上有高等级怪：Samantha Swifthoof", w.why)

    def test_a_guard_post_on_the_first_walk_is_said_too(self):
        """The review's second probe: a guard post seen 10 minutes ago on the walk from the main (it always counts)."""
        wd = World(LONG)
        wd.danger_in = {"entries": [{"name": "Tarren Mill Deathguard", "map": 0, "level": 55, "rank": "normal",
                                     "npc": True, "guard": True, "t": wd.now - 600.0,
                                     "pts": [[200.0, 20.0, 0.0, wd.now - 600.0]]}]}
        p = walker(wd).make_plan("0:1,2,3", refuse_note=True)
        self.assertTrue(p["warnings"][0].startswith("出发后第一段路会停下（"), p["warnings"])
        self.assertIn("（10 分钟前见过；守卫看到过就一直拦）", p["would_stop"]["text"])
        self.assertEqual([h["always"] for h in p["would_stop"]["danger"]], ["guard"])

    def test_old_places_on_the_first_walk_are_only_the_brief(self):
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((200.0, 10.0, 0.0, wd.now - 1000.0))]}
        p = walker(wd).make_plan("0:1,2,3", refuse_note=True)
        self.assertNotIn("would_stop", p)
        self.assertEqual([o["name"] for o in p["danger_old"]], ["Samantha Swifthoof"])

    # review-danger-fresh-followup-20261209 low 3 / 4 (Z7): the notes come first, before the route's own warnings
    def test_the_notes_come_before_the_routes_own_warnings(self):
        for place, key in (((400.0, 20.0, 0.0), "would_refuse"), ((200.0, 10.0, 0.0), "would_stop")):
            wd = World(LONG)
            wd.plans = lambda req: {"ok": True, "segments": LONG, "total_s": 60, "warnings": ["路线自己的提示"]}
            wd.danger_in = {"entries": [sam_entry((*place, wd.now - 30.0), (300.0, -30.0, 0.0, wd.now - 1000.0))]}
            p = walker(wd).make_plan("0:1,2,3", refuse_note=True)
            self.assertEqual(p["warnings"][:2], [p[key]["text"], "路线自己的提示"], key)
            other = "would_stop" if key == "would_refuse" else "would_refuse"
            self.assertNotIn(other, p, "one note: a start that is refused never walks")

    # review-danger-fresh-followup-20261209 low 4 (Z4): a full look does not testify, the others' still do
    def test_a_full_look_does_not_testify_the_others_still_drop(self):
        wd = self.looks(World(LONG))
        wd.m["Owenblade"].update(pos=[390.0, -20.0, 0.0], look_full=True)       # 40 yd from her place, cut at 40
        wd.m["Owenheal"]["pos"] = [380.0, -5.0, 0.0]                             # 27 yd, not cut
        wd.danger_in = {"entries": [sam_entry((390.0, 20.0, 0.0, wd.now - 40.0))]}
        w = walker(wd)
        w.tick()
        self.assertEqual([(d["at"], d["by"]) for d in self.drops(wd)], [([390.0, 20.0, 0.0], "Owenheal")])
        wd = self.looks(World(LONG))
        wd.m["Owenblade"].update(pos=[390.0, -20.0, 0.0], look_full=True)
        wd.danger_in = {"entries": [sam_entry((390.0, 20.0, 0.0, wd.now - 40.0))]}
        w = walker(wd)
        w.tick()
        self.assertEqual(self.drops(wd), [], "only his full look near it: nobody testifies")

    # review-danger-fresh-followup-20261209 low 4 (Z3): a quiet drop is written back as well
    def test_a_quiet_drop_is_written_to_the_file(self):
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        w = walker(wd)
        wd.npc_danger = {0: [sam_mob((390.0, 20.0, 0.0), t=wd.now - 40.0)]}
        w.tick()                                                   # learnt and dropped: its line
        self.assertEqual(len(self.drops(wd)), 1)
        wd.advance(2.0)
        wd.npc_danger = {0: [sam_mob((390.0, 20.0, 0.0), t=wd.now - 1.0)]}   # newer than the drop
        w.danger_sight_t = 0.0
        w._learn_danger(wd.view(), wd.now)                         # seen there again: learnt back
        w.danger_dirty = True
        w.flush_danger()
        self.assertEqual(len(wd.saved_danger["entries"][0]["pts"]), 1, "the file has her place again")
        wd.npc_danger = {}
        wd.advance(31.0)
        w._learn_danger(wd.view(), wd.now)                         # 32 s old: dropped again, 31 s after the first
        w.flush_danger()
        self.assertEqual(len(self.drops(wd)), 1, "quiet: no second line (DANGER_DROP_QUIET_S)")
        saved = wd.saved_danger["entries"][0]
        self.assertEqual(saved["pts"], [], "the quiet drop is in the file: a restart does not bring her back")
        self.assertGreater(saved["gone"][0][3], self.drops(wd)[0]["t"] + 30.0)

    def test_a_plan_from_char_main_carries_the_brief(self):
        """from: "char:<the main>" is a plan from the main (review 6, R3)."""
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((200.0, 10.0, 0.0, wd.now - 1000.0))]}
        w = walker(wd)
        for frm in (None, "char:Owentank", "CHAR:owentank"):
            p = w.make_plan("0:1,2,3", frm=frm)
            self.assertEqual([(o["name"], o["ago_s"]) for o in p.get("danger_old") or []],
                             [("Samantha Swifthoof", 1000)], frm)
        self.assertNotIn("danger_old", w.make_plan("0:1,2,3", frm="char:Owenheal"))

    def test_a_brief_that_fails_leaves_the_plan_as_it_is(self):
        """review 6, R6: the brief is a help; an error in it is one danger_error line, the plan stands."""
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((200.0, 10.0, 0.0, wd.now - 1000.0))]}
        w = walker(wd)

        def boom(*a, **k):
            raise ValueError("bad place")
        w.danger.hits = boom
        p = w.make_plan("0:1,2,3", refuse_note=True)
        self.assertTrue(p["ok"])
        self.assertEqual((p["segments"], p["warnings"], "danger_old" in p, "would_refuse" in p), (LONG, [], False, False))
        self.assertIn("brief: ValueError: bad place", [e.get("error") for e in wd.events if e["event"] == "danger_error"])

    # review 5: one view, the memory read and written under danger_lock
    def test_make_plan_reads_one_view_and_the_memory_under_its_lock(self):
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((200.0, 10.0, 0.0, wd.now - 1000.0))]}
        w = walker(wd)
        n, plain = [0], wd.view

        def view():
            n[0] += 1
            return plain()
        wd.view = view
        held, hits, state = [], w.danger.hits, w.danger.state

        def hits_checked(*a, **k):
            held.append(("hits", w.danger_lock.locked()))
            return hits(*a, **k)

        def state_checked(*a, **k):
            held.append(("state", w.danger_lock.locked()))
            return state(*a, **k)
        w.danger.hits, w.danger.state = hits_checked, state_checked
        p = w.make_plan("0:1,2,3", refuse_note=True)
        self.assertTrue(p["danger_old"])
        self.assertEqual(n[0], 1, "one view (cc7b8a1 read a second one: one more GET /api/party)")
        w.danger_state()
        self.assertEqual(sorted(set(held)), [("hits", True), ("state", True)])

    def test_the_memory_is_written_under_its_lock(self):
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        wd.danger_in = {"entries": [sam_entry((390.0, 20.0, 0.0, wd.now - 100.0))]}
        wd.view_mobs = [a_mob("Mor'Ladim", (50.0, 50.0, 0.0))]
        wd.npc_danger = {0: [sam_mob((-300.0, 0.0, 0.0), t=wd.now - 1.0)]}
        w = walker(wd)
        calls = []
        for name in ("learn", "forget_unseen"):
            def checked(*a, _f=getattr(w.danger, name), _n=name, **k):
                calls.append((_n, w.danger_lock.locked()))
                return _f(*a, **k)
            setattr(w.danger, name, checked)
        w.tick()                      # idle: the record's mobs, the sightings, a drop
        self.assertEqual(len(self.drops(wd)), 1)
        w.start("0:1,2,3")            # the start's own sightings read
        self.assertEqual(sorted(set(calls)), [("forget_unseen", True), ("learn", True)])
        self.assertGreaterEqual(sum(1 for c in calls if c[0] == "learn"), 3)

    # review 6: the engine's side of dropping
    def test_a_viewer_on_another_map_drops_nothing_here(self):
        """R1: the viewers are grouped by their own map: Owenblade on map 1 at the very x, y of her place on map 0."""
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        wd.m["Owenblade"]["map"] = 1
        wd.danger_in = {"entries": [sam_entry((390.0, 20.0, 0.0, wd.now - 100.0))]}
        w = walker(wd)
        w.tick()
        self.assertEqual(self.drops(wd), [])
        wd.m["Owenblade"]["map"] = 0
        wd.advance(2.0)
        w.tick()
        self.assertEqual(len(self.drops(wd)), 1, "on map 0: dropped")

    def test_a_sighting_newer_than_the_record_is_not_dropped(self):
        """R2: the record is 3 s old, the cache saw a creature there 1 s ago (after that round): not dropped."""
        wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
        wd.age = 3.0
        wd.npc_danger = {0: [dict(a_mob("Bonecrusher", (390.0, 20.0, 0.0), level=40), t=wd.now - 1.0)]}
        w = walker(wd)
        w.tick()
        self.assertEqual(self.drops(wd), [])
        self.assertEqual(len(w.danger.entries["0|Bonecrusher"]["pts"]), 1)
        wd.npc_danger = {}
        wd.advance(4.0)
        w.tick()
        self.assertEqual([d["name"] for d in self.drops(wd)], ["Bonecrusher"], "a round after it: dropped")

    # review 3: danger_fresh_s 0 and danger_seen_yd 0 are the way before W-D
    def test_both_settings_0_are_the_way_before_w_d(self):
        """A fresh look found her place empty 10 s ago (its gone place); the atlas brings her sighting there of 1000 s
        ago. W-D: not learnt back, the start goes. danger_fresh_s 0 alone: the gone place still hides it. Both 0:
        learnt, every place counts (refused, as at 27d8975), and no look drops anything."""
        for over, ok in (({}, True), ({"danger_fresh_s": 0}, True), ({"danger_seen_yd": 0}, True),
                         ({"danger_fresh_s": 0, "danger_seen_yd": 0}, False)):
            wd = self.looks(World(LONG), blade=(390.0, -20.0, 0.0))
            wd.danger_in = {"entries": [dict(sam_entry((0.0, 500.0, 0.0, wd.now - 5000.0)),
                                             gone=[[390.0, 20.0, 0.0, wd.now - 10.0]])]}
            wd.npc_danger = {0: [sam_mob((390.0, 20.0, 0.0), t=wd.now - 1000.0)]}
            w = walker(wd, **over)
            self.assertEqual(w.start("0:1,2,3")["ok"], ok, over)
            w.stop()
            wd.advance(2.0)
            w.tick()
            if not ok:
                self.assertEqual(self.drops(wd), [], "danger_seen_yd 0: nothing dropped")


class Stops(unittest.TestCase):
    def test_the_main_stops_at_once_for_a_straggler_then_the_move_stops(self):
        wd, w = started(LONG, 0, straggle_max_s=10.0)
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenblade", w.why)
        self.assertLess(d3(wd.m["Owentank"]["pos"], wd.m["Owenblade"]["pos"]), 30.0 + RUN * 2,
                        "the main stopped when he fell behind, it did not walk its step on")

    def test_a_stuck_main_plans_again_then_stops(self):
        wd, w = started(LONG, 0)
        wd.m["Owentank"]["stuck"] = True
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("卡住", w.why)
        self.assertGreaterEqual(len(wd.sent("path_plan")), 3, "each strike plans again")

    def test_a_main_swinging_back_and_forth_counts_as_stuck(self):
        """2026-12-06 22:20 UTC, Stormwind: the main went back and forth between two step points 2-4 yd apart for
        100 s (left 137 / 139 yd); every swing was more than stuck_yd, so the stand-still test never fired."""
        wd, w = started(LONG, 0)

        def swing(x):
            m = x.m["Owentank"]
            if m["pos"][0] >= 96.0:
                x.flip = not getattr(x, "flip", False)
                m["pos"], m["goal"] = ([100.0, 0.0, 0.0] if x.flip else [96.0, 0.0, 0.0]), None
        wd.run(w, 40, each=swing)
        stuck = [e for e in wd.events if e["event"] == "stuck"]
        self.assertTrue(stuck and stuck[0]["how"] == "no_progress", stuck)
        self.assertLessEqual(stuck[0]["t"] - 1000.0, 14 + config.DEFAULTS["noprog_s"] + 3,
                             "noprog_s after it began to swing (at x 96, about 14 s in)")
        wd.run(w, 120, each=swing)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("没有沿路线前进", w.why)
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "stuck"], ["no_progress"] * 3)

    def test_walking_round_a_bend_is_progress(self):
        """A path that turns away from the end (a switchback) still passes checkpoints: no strike."""
        bend = [{"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 60, "z": 0}, {"x": 60, "y": 60, "z": 0},
                {"x": 60, "y": -60, "z": 0}, {"x": 400, "y": 0, "z": 0}]
        wd = World(LONG)
        wd.path_plan = lambda member, target: {"status": "complete", "checkpoints": bend,
                                               "actual_end": dict(zip("xyz", target))}
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"])

    def slope(self, per_order_yd, segments=LONG):
        """A steep slope (2026-12-07 21:11 UTC, Wetlands): every move_to takes the main per_order_yd further, then
        it stands until the next one (a re-plan's)."""
        wd, w = started(segments, 0)
        st = {"orders": 0, "from": list(wd.m["Owentank"]["pos"])}

        def climb(x):
            m, n = x.m["Owentank"], len(x.sent("move_to", "Owentank"))
            if n != st["orders"]:
                st["orders"], st["from"], m["stuck"] = n, list(m["pos"]), False
            elif d3(m["pos"], st["from"]) >= per_order_yd:
                m["stuck"] = True
        return wd, w, climb

    def test_a_slow_climb_with_stops_still_arrives(self):
        """Each strike there came 11-13 yd further along the route: three of them stopped the move (stuck_reset_yd
        is 20). A strike after stuck_progress_yd less route to walk starts the count again."""
        wd, w, climb = self.slope(12.0)
        wd.run(w, 400, each=climb)
        self.assertEqual(w.phase, "arrived", w.why)
        stuck = [e for e in wd.events if e["event"] == "stuck"]
        self.assertGreater(len(stuck), 3, "many stops on the way")
        self.assertEqual({e["strike"] for e in stuck}, {1}, "each one after progress: the count starts again")
        self.assertTrue(all(e["gained_yd"] is None or e["gained_yd"] >= config.DEFAULTS["stuck_progress_yd"]
                            for e in stuck), stuck)

    def test_a_climb_too_slow_to_count_still_stops(self):
        """Less than stuck_progress_yd a re-plan: as before, the third strike stops the move."""
        wd, w, climb = self.slope(4.0)
        wd.run(w, 400, each=climb)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("卡住", w.why)
        self.assertEqual([e["strike"] for e in wd.events if e["event"] == "stuck"], [1, 2, 3])

    def test_re_plans_round_the_same_wall_still_stop(self):
        """Review 2026-12-07: a wall the plans do not know at x 100.5; from A (y 0) the plan first goes 12 yd
        sideways to B (y 12), from B back to A, then on. Each strike there had more than stuck_progress_yd less
        route left than the re-plan before it, though the main got no nearer: compared with the least route left
        at a strike, the third one stops the move."""
        wd = World(LONG)

        def plan(member, target):
            p = wd.m[member]["pos"]
            side = 12.0 if p[1] < 6.0 else 0.0
            pts = [list(p), [100.0, side, 0.0], [130.0, side, 0.0], list(target)]
            return {"status": "complete", "checkpoints": [dict(zip("xyz", q)) for q in pts],
                    "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        advance = wd.advance

        def walled(dt=1.0):
            advance(dt)
            for m in wd.m.values():
                m["pos"][0] = min(m["pos"][0], 100.5)
        wd.advance = walled
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 600)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("卡住", w.why)
        self.assertEqual([e["strike"] for e in wd.events if e["event"] == "stuck"], [1, 2, 3])

    def walled(self, plan, segments=LONG):
        """A wall the plans do not know at x 100.5; plan(member, target, pos) gives the checkpoints."""
        wd = World(segments)
        wd.path_plan = lambda member, target: {
            "status": "complete", "checkpoints": [dict(zip("xyz", q)) for q in plan(wd.m[member]["pos"], target)],
            "actual_end": dict(zip("xyz", target))}
        advance = wd.advance

        def walled(dt=1.0):
            advance(dt)
            for m in wd.m.values():
                m["pos"][0] = min(m["pos"][0], 100.5)
        wd.advance = walled
        return wd

    def test_re_plans_round_the_same_wall_of_unequal_length_still_stop(self):
        """Follow-up review 2026-12-07: from A the plan goes round further (A -> B -> up to y 60) than from B:
        compared with this strike's route alone, the long plan's low would be forgotten and the count would
        start again for ever; the least of every strike stops the move on the third."""
        def plan(p, target):
            if p[1] < 6.0:
                return [list(p), [100.0, 12.0, 0.0], [130.0, 12.0, 0.0], [130.0, 60.0, 0.0], list(target)]
            return [list(p), [100.0, 0.0, 0.0], [130.0, 0.0, 0.0], list(target)]
        wd = self.walled(plan)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 600)
        self.assertEqual(w.phase, "stopped", w.why)
        strikes = [e["strike"] for e in wd.events if e["event"] == "stuck"]
        self.assertEqual(strikes[-1], 3, strikes)
        self.assertLessEqual(len(strikes), 5, "the short plan's sideways leg may start the count once, not again")

    def test_a_slow_climb_on_truncated_plans_still_arrives(self):
        """Follow-up review 2026-12-07: a long walk that path_plan answers in 250 yd pieces (truncated): the rest
        to the target counts as well, so the pieces compare and the climb gets there."""
        far = [walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))]
        wd, w, climb = self.slope(12.0, far)

        def plan(member, target):
            p = wd.m[member]["pos"]
            if d3(p, target) > 300.0:
                mid = [p[0] + 250.0, 0.0, 0.0]
                return {"status": "truncated", "checkpoints": line(p, mid), "actual_end": dict(zip("xyz", mid))}
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        wd.run(w, 2000, each=climb)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue([e for e in wd.events if e["event"] == "path" and e["status"] == "truncated"])

    def test_a_fight_that_carries_the_main_back_down_the_slope_does_not_stop_the_climb(self):
        """Follow-up review 2026-12-07: the re-plan after a fight is the strikes' new base; the low from before
        the fight (40 yd further up) would have stopped the move."""
        far = [walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))]
        wd, w, climb = self.slope(12.0, far)
        st = {"t": None}

        def each(x):
            m = x.m["Owentank"]
            if st["t"] is None and len([e for e in x.events if e["event"] == "stuck"]) >= 3:
                st["t"] = x.now
                m["combat"], m["pos"], m["goal"], m["stuck"] = True, [m["pos"][0] - 40.0, 0.0, 0.0], None, False
                return
            if st["t"] is not None and x.now - st["t"] < 6:
                m["stuck"] = False
                return
            m["combat"] = False
            climb(x)
        wd.run(w, 2000, each=each)
        self.assertIsNotNone(st["t"], "the fight came")
        self.assertTrue([e for e in wd.events if e["event"] == "pause"], "the move paused for it")
        self.assertEqual(w.phase, "arrived", w.why)

    def test_strikes_far_apart_do_not_add_up(self):
        wd, w = started(LONG, 0)
        for _ in range(2):
            wd.m["Owentank"]["stuck"] = True
            wd.step(w, 8)
            wd.m["Owentank"]["stuck"] = False
            wd.step(w, 6)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertLessEqual(w.w["strikes"], 1)

    def test_a_dead_member_stops_the_move_and_the_main(self):
        wd, w = started(LONG, 3)
        wd.m["Owenheal"]["life"] = "dead"
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenheal", w.why)
        self.assertLess(d3(wd.last_move("Owentank"), wd.m["Owentank"]["pos"]), 0.01, "halted where it stands")

    def test_a_stop_request_is_applied_at_the_next_tick_and_halts_the_main(self):
        wd, w = started(LONG, 5)
        self.assertEqual(w.request_stop()["phase"], "stopping")
        self.assertEqual(w.phase, "moving", "nothing changes outside the tick")
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertLess(d3(wd.last_move("Owentank"), wd.m["Owentank"]["pos"]), 0.01)

    def test_start_is_refused_in_an_instance_and_while_moving(self):
        wd = World(LONG)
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
        waits = []
        wd.run(w, 200, each=lambda _: waits.append((w.seg_i, w.wait)))
        self.assertEqual(w.phase, "arrived", w.why)
        flies = wd.sent("fly")
        self.assertEqual({c[1] for c in flies}, set(NAMES))
        self.assertTrue(all(c[3] == {"target": "17370000000000000001", "destination": 4} for c in flies))
        self.assertFalse([x for x in waits if x[0] == 2 and x[1] and x[1][0] == "air"], "landed: no 'flying to' left")

    def test_nobody_flies_when_one_member_cannot_fly_there(self):
        wd = self.flight_world(known_by_all=False)
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenblade", w.why)
        self.assertFalse(wd.sent("fly"), "the party is not split")

    def test_nobody_flies_while_one_fights_even_in_a_hold(self):
        """Nobody can take a flight in combat: the first ones would fly off, the rest stay with the mob (review 3)."""
        wd = self.flight_world()
        w = walker(wd)
        w.start("0:5100,100,10")
        def fight_at_the_master(x):
            if w.seg_i == 1:
                x.m["Owenfrost"]["combat"], x.travel = True, "hold"
        wd.run(w, 30, each=fight_at_the_master)
        self.assertEqual(w.wait[0], "fight")
        self.assertFalse(wd.sent("fly"))
        wd.m["Owenfrost"]["combat"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({c[1] for c in wd.sent("fly")}, set(NAMES))

    def test_one_that_did_not_take_off_is_named_with_the_ones_in_the_air(self):
        wd = self.flight_world()
        wd.no_takeoff = {"Owenblade"}
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 120)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        self.assertIn("Owenblade 没有起飞", w.why)
        self.assertIn("Owentank", w.why)

    def test_a_hop_someone_lacks_is_learnt_and_the_route_planned_again_without_it(self):
        """Field test 1: the plan flew over nodes the party never discovered. At the flight master the missing hop is
        learnt, and the walker plans again from there avoiding it (here: on foot) instead of giving up."""
        wd = self.flight_world(known_by_all=False)           # Owenblade lacks node 4
        on_foot = [walk_seg(1, (60.0, 0.0, 0.0), (160.0, 0.0, 0.0))]
        wd.plans = lambda req: ({"ok": True, "segments": on_foot, "total_s": 20, "warnings": []}
                                if 4 in (req.get("avoid") or []) else
                                {"ok": True, "segments": wd.segments, "total_s": 60, "warnings": []})
        w = walker(wd)
        w.start("0:160,0,0")
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(wd.sent("fly"), "nobody flew")
        self.assertEqual(w.replans, 1)
        self.assertEqual(wd.plan_reqs[-1]["avoid"], [4])
        self.assertEqual(wd.saved_nodes["undiscovered"]["Owenblade"], [4])
        self.assertIn(4, wd.saved_nodes["discovered"]["Owentank"])
        self.assertTrue(any(e["event"] == "replan" for e in wd.events))
        self.assertEqual(w.make_plan("0:1,2,3")["ok"], True)
        self.assertEqual(wd.plan_reqs[-1]["avoid"], [4], "every later plan avoids what someone lacks")

    def test_no_replan_allowed_stops_as_before(self):
        wd = self.flight_world(known_by_all=False)
        w = walker(wd, max_replans=0)
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenblade", w.why)
        self.assertFalse(wd.sent("fly"))

    def test_no_flight_master_in_sight_stops(self):
        wd = self.flight_world()
        wd.fms = []
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("飞行管理员", w.why)


class Riding(unittest.TestCase):
    """Field test 2 asked for the Deeprun Tram (the executor missed the docked car twice) and boats."""

    def tram_world(self):
        if_fp, sw_fp = (-4821.0, -1152.0, 502.0), (-8840.6, 489.7, 109.6)
        segs = [walk_seg(1, if_fp, IF_ENTRANCE, "铁炉堡 矿道地铁入口"),
                {"n": 2, "kind": "link", "from": {"name": "铁炉堡 矿道地铁入口", "pos": list(IF_ENTRANCE), "map": 0},
                 "to": {"name": "暴风城 矿道地铁入口", "pos": list(SW_ENTRANCE), "map": 0},
                 "info": {"link": "Deeprun Tram", "type": "tram"}, "seconds": 240},
                walk_seg(3, SW_ENTRANCE, sw_fp, "Stormwind")]
        for s_ in segs:
            s_["to"].setdefault("map", 0)
        wd = World(segs, start=if_fp)
        wd.vehicle = Shuttle("177", "tram", (-10.0, 12.0, -4.0), (-10.0, 2490.0, -4.0), 369, wd.now)
        wd.triggers = [(0, IF_ENTRANCE, 369, (60.0, 12.0, -4.0)), (0, SW_ENTRANCE, 369, (60.0, 2488.0, -2.0)),
                       (369, IF_EXIT, 0, (-4835.0, -1315.0, 508.0)), (369, SW_EXIT, 0, (-8354.2, 524.1, 91.8))]
        return wd, sw_fp

    def test_the_tram_from_ironforge_to_stormwind(self):
        wd, sw_fp = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")
        stages = []
        wd.run(w, 600, each=lambda _: stages.append((w.r or {}).get("stage")))
        self.assertEqual(w.phase, "arrived", w.why)
        for n in NAMES:
            self.assertEqual(wd.m[n]["map"], 0, n)
            self.assertLess(d3(wd.m[n]["pos"], sw_fp), 30.0, n)
        boards, leaves = wd.sent("board_transport"), wd.sent("leave_transport")
        self.assertEqual({c[1] for c in boards}, set(NAMES))
        self.assertEqual(len({c[0] for c in boards}), 1, "all five boarded in the same tick")
        self.assertEqual(len({c[0] for c in leaves}), 1, "all five left in the same tick")
        t_on, t_off = boards[0][0], leaves[0][0]
        self.assertFalse([c for c in wd.sent("move_to") if t_on <= c[0] < t_off], "no move_to while aboard")
        self.assertTrue({"enter", "station", "ride", "leave", "exit"} <= set(stages), stages)

    def test_a_member_left_behind_by_the_car_splits_and_stops(self):
        wd, _ = self.tram_world()
        wd.no_board = {"Owenblade"}
        w = walker(wd)
        w.start("node:Stormwind")
        wd.run(w, 600)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        self.assertIn("Owenblade", w.why)

    def test_one_flying_or_back_on_map_0_at_the_station_gets_no_move_to_and_it_splits(self):
        """wow commander 2026-12-13 msg_f81c2d4d0d70 (2): 17:13 Ironforge, the station stage began, then Owenheal
        flipped back to map 0 and Owenfrost flew: 24 move_to to the platform went to him, all refused. Now neither
        gets a move_to or a board, the ride waits (key astray, one ride_astray line a change) and stops split after
        enter_max_s (60 s)."""
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")
        mark = {}

        def astray(x):
            if (w.r or {}).get("stage") == "station" and "t" not in mark:
                mark["t"] = x.now
            if "t" in mark:
                x.m["Owenfrost"].update(map=0, pos=[-4252.0, -1203.0, 395.0], flying=True, land=x.now + 1e6)
                x.m["Owenheal"].update(map=0, pos=[-4839.5, -1317.7, 501.9])
        wd.run(w, 300, each=astray)
        self.assertIn("t", mark)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        self.assertIn("Owenfrost（在飞行）", w.why)
        self.assertIn("Owenheal（在 map 0）", w.why)
        for n in ("Owenfrost", "Owenheal"):
            self.assertFalse(wd.sent("move_to", n, since=mark["t"] + 1), n)
        self.assertFalse(wd.sent("board_transport", since=mark["t"] + 1))
        lines = [e for e in wd.events if e["event"] == "ride_astray"]
        self.assertEqual([(e["stage"], e["members"], e["ride_map"]) for e in lines],
                         [("station", {"Owenfrost": "在飞行", "Owenheal": "在 map 0"}, 369)])
        waits = [e for e in wd.events if e["event"] == "wait" and e["key"] == "astray"]
        self.assertEqual(len(waits), 1)
        self.assertIn("不给他发 move_to", waits[0]["why"])

    def test_one_back_in_the_station_in_time_and_the_ride_goes_on(self):
        wd, sw_fp = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")
        mark = {}

        def away(x):
            if (w.r or {}).get("stage") == "station" and "t" not in mark:
                mark["t"], mark["pos"] = x.now, list(x.m["Owenfrost"]["pos"])
            if "t" in mark and x.now - mark["t"] < 20:
                x.m["Owenfrost"].update(map=0, flying=True, land=x.now + 1e6)
            elif "t" in mark and "back" not in mark:
                mark["back"] = x.now
                x.m["Owenfrost"].update(map=369, flying=False, pos=mark["pos"])
        wd.run(w, 600, each=away)
        self.assertEqual(w.phase, "arrived", w.why)
        early = [c for c in wd.sent("move_to", "Owenfrost", since=mark["t"] + 1) if c[0] < mark["back"]]
        self.assertFalse(early, "nothing to him while he was away")
        self.assertTrue([e for e in wd.events if e["event"] == "ride_astray"])

    def test_a_loading_screen_during_the_ride_is_waited_out(self):
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")

        def load(x):
            if (w.r or {}).get("stage") == "station" and not hasattr(x, "_loaded"):
                x._loaded = x.now
            if hasattr(x, "_loaded") and x.now - x._loaded < 12:
                x.m["Owenheal"]["life"] = None             # 12 s of loading screen: longer than unread_max_s
            else:
                x.m["Owenheal"]["life"] = "alive"
        wd.run(w, 600, each=load)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_boat_waits_at_the_pier_boards_with_time_left_and_gets_off_at_the_far_pier(self):
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 600)
        self.assertEqual(w.phase, "arrived", w.why)
        boards = wd.sent("board_transport")
        self.assertEqual({c[1] for c in boards}, set(NAMES))
        car = wd.vehicle.view(boards[0][0])
        self.assertGreaterEqual(car["departs_in_sec"], 10, "boarded with time left")
        self.assertLess(d3(wd.m["Owentank"]["pos"], end), 10.0)

    def test_a_boat_waits_for_one_flying_at_the_pier_no_board_for_anyone(self):
        """msg_f81c2d4d0d70 (2), the ship's half: Owenblade on a flight while the party waits at the pier: no
        board_transport (it would sail without him), no move_to to him, a wait; back before 60 s: the boat as usual."""
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        w = walker(wd)
        w.start("0:650,0,0")
        mark = {}

        def fly(x):
            if (w.r or {}).get("stage") == "dock" and "t" not in mark:
                mark["t"], mark["pos"] = x.now, list(x.m["Owenblade"]["pos"])
            if "t" in mark and x.now - mark["t"] < 40:
                x.m["Owenblade"].update(flying=True, land=x.now + 1e6)
            elif "t" in mark and "back" not in mark:
                mark["back"] = x.now
                x.m["Owenblade"].update(flying=False, pos=mark["pos"])
        wd.run(w, 900, each=fly)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([c for c in wd.sent("board_transport", since=mark["t"] + 1) if c[0] < mark["back"]])
        self.assertFalse([c for c in wd.sent("move_to", "Owenblade", since=mark["t"] + 1) if c[0] < mark["back"]])
        self.assertEqual([e["members"] for e in wd.events if e["event"] == "ride_astray"], [{"Owenblade": "在飞行"}])

    def deck_world(self, dock_s, walkers=("Owentank",) + GUARD_FOLLOW, lag=True, slow=False, old_end=True):
        """Menethil, 2026-12-08 04:15 (Supervisor): the docked ship's deck reaches 30 yd round its position at the pier
        point; the main's last step point lies on it, so the main and the two guards that follow it step on board by
        themselves (again 6 s after they get off, when they come back within 30 yd); Owenlight and Owenblade do not.
        lag: the transport flag shows one tick late (status). slow: and only every 3 s (SlowStatusWorld). old_end: the
        walk to the pier ends as before small-3 item 1 (within 40 yd of the pier point, its last step on to it: onto
        the deck), so these tests still reach the rules for those on deck too early (_ship_wait_cut taken out; the
        walk that ends at the wait point, 40 yd off the deck, is ShipWaitPoint's)."""
        if old_end:
            patch = mock.patch.object(Walker, "_ship_wait_cut", lambda *a, **k: None)
            patch.start()                    # = self.enterContext(patch), which needs Python 3.11
            self.addCleanup(patch.stop)
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Serenity's Shore"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = (SlowStatusWorld if slow else LagWorld if lag else World)(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 2.0, 0.0), (600.0, 2.0, 0.0), 0, wd.now, dock_s=dock_s,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        seen = {"split": [], "near_deck": []}

        def deck(x):
            car = x.vehicle.view(x.now)
            for n in walkers:
                m = x.m[n]
                if not m["aboard"] and car["state"] == "docked" and car["pos"][0] < 300.0 \
                        and d3(m["pos"], car["pos"]) < 30.0 and x.now - m.get("off_t", -1e9) > 6.0:
                    m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
            on = {n for n, m in x.m.items() if m["aboard"]}
            if car["state"] == "moving" and on and on != set(NAMES):
                seen["split"].append((round(x.now), sorted(on)))
        return wd, deck, seen, end

    def test_those_on_deck_too_early_get_off_and_all_take_the_next_ship(self):
        wd, deck, seen, end = self.deck_world(dock_s=18.0)
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 900, each=deck)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [], "the ship never sailed with only some of the party")
        offs = [e for e in wd.events if e["event"] == "off_deck"]
        self.assertTrue(offs and "Owentank" in offs[0]["members"], offs)
        self.assertLess(d3(wd.m["Owentank"]["pos"], end), 10.0)
        self.assertTrue(all(d3(wd.m[n]["pos"], end) < 25.0 for n in NAMES), {n: wd.m[n]["pos"] for n in NAMES})
        self.assertFalse(any(m["aboard"] for m in wd.m.values()), "everyone got off at the far pier")
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(boards[-1]["members"], sorted(NAMES), "all five on the same ship")
        t_board = boards[-1]["t"]
        onto = [c for c in wd.sent("move_to") if c[1] in ("Owenlight", "Owenblade") and c[0] < t_board
                and d3([c[3]["x"], c[3]["y"], c[3]["z"]], [100.0, 2.0, 0.0]) < 30.0]
        self.assertEqual(onto, [], "nobody was sent onto the deck while it waited")

    def test_the_12_08_menethil_deck_under_the_new_default(self):
        """review-small3-20261210 item 5: the 12-08 deck (30 yd round the docked ship; the main and the two guards step
        on board by themselves within it) with the walk cut at the wait point 40 yd back (old_end False), 12 runs
        (docked 14 / 18 / 26 / 60 s; the flag at once, a tick late, every 3 s): nobody steps on deck before the
        board (none within 30 yd of it while they wait, no off_deck), no split, every board all five by
        board_transport. The price: they first walk up to 33 yd, so with 14 s nobody boards (the wait stops after
        boat_wait_max_s), 26 s boards the second ship, 60 s the first one with 45-49 s left (49 here)."""
        for dock_s in (14.0, 18.0, 26.0, 60.0):
            for lag, slow in ((False, False), (True, False), (True, True)):
                wd, deck, seen, end = self.deck_world(dock_s=dock_s, lag=lag, slow=slow, old_end=False)
                w = walker(wd)
                w.start("0:650,0,0")
                near, waits = [], []

                def hook(x, w=w, near=near, waits=waits, deck=deck):
                    deck(x)
                    car = x.vehicle.view(x.now)
                    if (w.r or {}).get("stage") == "dock" and car["state"] == "docked" and car["pos"][0] < 300.0:
                        near.append(min(d3(x.m[n]["pos"], car["pos"]) for n in NAMES))
                    waits.append((w.wait or ("", ""))[1])
                wd.run(w, 1100, each=hook)
                label = (dock_s, lag, slow)
                self.assertEqual((seen["split"], w.split), ([], False), label)
                self.assertEqual([e for e in wd.events if e["event"] in ("off_deck", "deck_fix")], [], label)
                self.assertGreaterEqual(min(near), 30.0, label)
                self.assertEqual([e["how"] for e in wd.events if e["event"] == "ship_wait"], ["route"], label)
                boards = [e for e in wd.events if e["event"] == "board"]
                self.assertTrue(all(e["members"] == sorted(NAMES) and "walked_on" not in e for e in boards), label)
                if dock_s == 14.0 or (dock_s == 18.0 and slow):
                    self.assertEqual((w.phase, boards), ("stopped", []), label)
                    # 2026-12-13 (ship_miss_max 2): the second ship that sails without them stops the move with
                    # the why, not the 900 s wait (wow commander msg_d1db4d622828)
                    self.assertIn("又开走了，没人上去", w.why, (label, w.why))
                    self.assertEqual(len([e for e in wd.events if e["event"] == "ship_missed"]), 2, label)
                else:
                    self.assertEqual(w.phase, "arrived", (label, w.why))
                    self.assertEqual(len(boards), 1, label)
                if dock_s == 26.0:
                    self.assertGreater(boards[0]["t"], 1000.0 + 26.0, "not the first ship")
                if dock_s == 60.0:
                    # the first ship, the walk up first (49 s left here; small-2's slower start of each walk's first
                    # leg, start_yd / start_s, makes it 48: review-small3-followup-20261210 item 7)
                    left = boards[0]["departs_in_sec"]
                    self.assertTrue(boards[0]["t"] < 1000.0 + 60.0 and 45.0 <= left <= 49.0, (label, boards[0]))
                    self.assertTrue([x for x in waits if x.startswith("走近船")], "they walked up first")

    def test_some_on_deck_without_time_to_board_get_off_unchecked(self):
        """review item 7 r23: the main and the two guards step on deck as it docks (the old walk end), Owenlight and
        Owenblade stand 70 yd off and do not get there (stuck): while there is time they are told to walk up and those
        on deck stay (their flags settle); once the time is too short those on deck get off (off_deck), and the deck
        check (only when all five show on deck) sends them nothing, though Owenheal's status says he swims there."""
        wd, deck, seen, end = self.deck_world(dock_s=60.0, lag=False)
        w = walker(wd)
        w.start("0:650,0,0")
        on = {"t": None}

        def early(x):
            car = x.vehicle.view(x.now)
            if on["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "docked":
                on["t"] = x.now
                for k, n in enumerate(("Owenlight", "Owenblade")):
                    x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [45.0 - 3 * k, -40.0, 0.0], None, None
            for n in ("Owenlight", "Owenblade"):
                x.m[n]["stuck"] = on["t"] is not None and x.now - on["t"] < 70.0
            x.m["Owenheal"]["swimming"] = bool(x.m["Owenheal"]["aboard"])
            deck(x)
        wd.run(w, 120, each=early)
        offs = [e for e in wd.events if e["event"] == "off_deck"]
        self.assertTrue(offs and "Owenheal" in offs[0]["members"], offs)
        self.assertGreater(offs[0]["t"] - on["t"], 20.0, "after they had stood on deck while the others walked up")
        self.assertEqual([e for e in wd.events if e["event"] == "deck_fix"], [])
        self.assertEqual(wd.sent("board_transport"), [])

    def test_on_deck_early_with_time_left_the_rest_board_and_they_are_not_boarded_again(self):
        """The server refuses board_transport to one already aboard: those count as boarded (by their flag when
        it shows a tick late: their board_transport fails, the board stage takes the flag)."""
        for lag in (False, True):
            wd, deck, seen, end = self.deck_world(dock_s=60.0, lag=lag)
            wd.strict_board = True
            w = walker(wd)
            w.start("0:650,0,0")
            st = {"on": False}

            def early(x, w=w, st=st, deck=deck):
                car = x.vehicle.view(x.now)
                if not st["on"] and (w.r or {}).get("stage") == "dock" and car["state"] == "docked":
                    st["on"] = True                            # on deck at once; the other two right by it
                    for n in ("Owentank",) + GUARD_FOLLOW:
                        m = x.m[n]
                        m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                    for k, n in enumerate(("Owenlight", "Owenblade")):
                        x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [70.0 - 3 * k, -8.0, 0.0], None, None
                deck(x)
            wd.run(w, 900, each=early)
            self.assertEqual(w.phase, "arrived", (lag, w.why))
            self.assertEqual(seen["split"], [], lag)
            boards = [e for e in wd.events if e["event"] == "board"]
            self.assertEqual(len({e["t"] for e in boards if e["t"] < 1100}), len(boards), "one ship, the first one")
            self.assertEqual([e for e in wd.events if e["event"] == "off_deck"], [], "nobody taken off it")

    def test_everyone_on_deck_early_rides_even_just_before_it_sails(self):
        """Review 2026-12-08 1: all five on deck 9 s before it sails: ride, nobody is taken off it."""
        wd, deck, seen, end = self.deck_world(dock_s=18.0, lag=False)
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"on": False}

        def all_on(x):
            car = x.vehicle.view(x.now)
            if not st["on"] and (w.r or {}).get("stage") == "dock" and car["state"] == "docked":
                st["on"] = True
                for m in x.m.values():
                    m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
        wd.run(w, 900, each=all_on)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual([e for e in wd.events if e["event"] == "off_deck"], [])
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(boards[0].get("walked_on"), sorted(NAMES), boards)

    def test_with_time_left_the_far_ones_walk_within_reach_and_board(self):
        """Waiting on land (ship_wait_yd back), two stand beyond the 40 yd reach when it docks with time to spare:
        they walk to 33 yd and all five board this one."""
        wd, deck, seen, end = self.deck_world(dock_s=60.0, walkers=())
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"far": False}

        def far(x):
            if not st["far"] and (w.r or {}).get("stage") == "dock":
                st["far"] = True
                for k, n in enumerate(("Owenlight", "Owenblade")):
                    x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [52.0 - 3 * k, -6.0, 0.0], None, None
        wd.run(w, 900, each=far)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue([e for e in wd.events if e["event"] == "wait" and "走近船" in (e.get("why") or "")])
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual((len(boards), boards[0]["members"]), (1, sorted(NAMES)), "all on the first ship")

    def test_a_ship_sailing_with_some_on_deck_stops_the_move_as_split(self):
        wd, deck, seen, end = self.deck_world(dock_s=18.0)
        wd.no_leave = {"Owentank"}
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 300, each=deck)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        self.assertIn("走上了船，船开了", w.why)
        self.assertIn("Owenlight", w.why)
        t_stop = [e for e in wd.events if e["event"] == "stop"][-1]["t"]
        self.assertEqual([c for c in wd.calls if c[0] > t_stop], [], "no call after the stop")
        i_stop = max(i for i, e in enumerate(wd.events) if e["event"] == "stop")
        self.assertEqual([e["event"] for e in wd.events[i_stop + 1:] if e["event"] in ("board", "wait")], [],
                         "nothing decided after the stop")
        self.assertIn("leave_transport", w.why, "it tells those aboard what to do on the far side")

    def test_the_main_on_deck_just_before_it_sails_gets_off_at_once(self):
        """Follow-up review 1: this ship cannot take all of us; the main walks on deck 5 s (or 4 s) before it
        sails: its flag (a tick late) is enough for leave_transport, no settle first; its stale flag after the
        leave is no "on board" when it sails."""
        for before in (5.0, 4.0):
            wd, deck, seen, end = self.deck_world(dock_s=18.0, walkers=())
            w = walker(wd)
            w.start("0:650,0,0")
            st = {"t": None}

            def late(x, w=w, st=st, deck=deck, before=before):
                car = x.vehicle.view(x.now)
                if st["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "docked" \
                        and car["departs_in_sec"] <= before:
                    st["t"] = x.now
                    m = x.m["Owentank"]
                    m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                deck(x)
            wd.run(w, 900, each=late)
            self.assertEqual(w.phase, "arrived", (before, w.why))
            self.assertEqual(seen["split"], [], before)
            off = [c[0] for c in wd.sent("leave_transport", "Owentank") if c[0] >= st["t"]]
            self.assertTrue(off and off[0] - st["t"] <= 3.0, (before, st["t"], off))

    def test_no_walk_up_without_the_time_for_the_farthest(self):
        """Follow-up review 2: 17 s left, one 80 yd away: 47 yd to walk + settle + the boards do not fit; nobody
        walks up, all take the next ship."""
        wd, deck, seen, end = self.deck_world(dock_s=26.0, walkers=())
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"far": False}

        def far(x):
            if not st["far"] and (w.r or {}).get("stage") == "dock":
                st["far"] = True
                x.m["Owenlight"]["pos"], x.m["Owenlight"]["goal"], x.m["Owenlight"]["follow"] = [20.0, 0.0, 0.0], None, None
            deck(x)
        wd.run(w, 900, each=far)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [])
        ups = [e for e in wd.events if e["event"] == "wait" and "走近船" in (e.get("why") or "") and e["t"] < 1026]
        self.assertEqual(ups, [], "no walk up on the first ship")
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(boards[-1]["members"], sorted(NAMES))

    def test_walking_up_given_up_goes_back_to_the_wait_point(self):
        """Follow-up review 2: one walks up but does not get there (stuck); once the time is gone it is sent back to
        land (the wait point), not left walking onto the deck."""
        wd, deck, seen, end = self.deck_world(dock_s=60.0, walkers=())
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"far": False}

        def far(x):
            if not st["far"] and (w.r or {}).get("stage") == "dock":
                st["far"] = True
                x.m["Owentank"]["pos"], x.m["Owentank"]["goal"], x.m["Owentank"]["follow"] = [40.0, 0.0, 0.0], None, None
                x.m["Owentank"]["stuck"] = True                # the main itself: the others' gathering never moves it
        wd.run(w, 70, each=far)
        land = w.r["land"]
        ups = [e["t"] for e in wd.events if e["event"] == "wait" and "走近船" in (e.get("why") or "")]
        self.assertTrue(ups, "it walked up first")
        back = [c for c in wd.sent("move_to", "Owentank") if c[0] > ups[0]
                and d3([c[3]["x"], c[3]["y"], c[3]["z"]], land) < 1.0]
        self.assertTrue(back, "then back to the wait point")

    def test_a_walk_up_given_up_then_boarded_at_the_same_docking_counts_nobody_by_a_stale_flag(self):
        """Follow-up review 2 (probe 5): a walk-up is given up (one stuck 47 yd off), the three on deck are taken off;
        the stuck one shows within reach the next tick while the same ship still has time: the same docking is
        boarded at once, and the three just told to leave (flags still on, a tick late) get board_transport, they
        are not counted aboard by their stale flags."""
        for left0, bx in ((18, 53.0), (20, 55.0), (22, 58.0)):
            wd, deck, seen, end = self.deck_world(dock_s=60.0, walkers=())
            w = walker(wd)
            st = {}

            def hook(x, w=w, st=st, left0=left0, bx=bx):
                r = w.r or {}
                if "t" not in st and r.get("stage") == "dock":
                    st["t"] = x.now
                    x.vehicle.t0 = x.now + 1.0 - (60.0 - left0)
                    for k, n in enumerate(NAMES):
                        x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [66.0 - k, -4.0, 0.0], None, None
                    for n in ("Owentank",) + GUARD_FOLLOW:     # on deck at once
                        m = x.m[n]
                        m["aboard"], m["transport"] = "s1", True
                    b = x.m["Owenblade"]
                    b["pos"], b["goal"], b["follow"], b["stuck"] = [bx, 0.0, 0.0], None, None, True
                if "t" in st and not st.get("off") and [e for e in x.events if e["event"] == "off_deck"]:
                    st["off"] = x.now                          # given up: Blade shows within reach the next tick
                    b = x.m["Owenblade"]
                    b["pos"], b["stuck"], b["goal"] = [64.0, 0.0, 0.0], False, None
                deck(x)
            w.start("0:650,0,0")
            wd.run(w, 600, each=hook)
            self.assertEqual(w.phase, "arrived", (left0, bx, w.why))
            self.assertEqual(seen["split"], [], (left0, bx))

    def test_all_aboard_without_the_ship_in_view_waits_no_longer_than_boat_wait_max_s(self):
        """Follow-up review 9: the wait for a ship nobody sees ends at boat_wait_max_s."""
        wd, deck, seen, end = self.deck_world(dock_s=18.0, walkers=())
        wd.vehicle.seen_yd = 0.0                               # nobody's look lists it
        w = walker(wd, boat_wait_max_s=60.0)
        w.start("0:650,0,0")
        st = {"on": False}

        def on(x):
            if not st["on"] and (w.r or {}).get("stage") == "dock":
                st["on"] = True
                for m in x.m.values():
                    m["aboard"], m["transport"] = "s1", True
        wd.run(w, 200, each=on)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("60 秒", w.why)

    def test_one_still_aboard_after_its_leave_is_asked_again_then_the_move_stops(self):
        """Review 2026-12-08 6: an OK from leave_transport is not enough, the flag must say off."""
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=60.0,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        wd.fake_leave = {"Owenheal"}
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 600)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("Owenheal", w.why)
        self.assertGreaterEqual(len(wd.sent("leave_transport", "Owenheal")), 2, "asked again")

    def test_the_walk_to_the_entrance_ends_outside_its_trigger(self):
        """review rides 2: the loading screen must fall in the ride (load_max_s), not in the walk (unread_max_s)."""
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")
        self.assertGreater(w.w["tol"], 10.0, "the trigger's radius is 10 yd")

    def test_a_loading_screen_and_a_switched_main_while_entering_are_waited_out(self):
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")

        def load(x):
            tank = x.m["Owentank"]
            if not hasattr(x, "_t") and (tank["map"] == 369 or d3(tank["pos"], IF_ENTRANCE) <= 13.0):
                x._t = x.now                                       # the loading screen starts at the trigger
            if hasattr(x, "_t") and x.now - x._t < 10:
                x.m["Owentank"]["life"], x.main = None, "Owenlight"    # 10 s loading: module 2 took Owenlight
            else:
                x.m["Owentank"]["life"], x.main = "alive", "Owentank"
        wd.run(w, 600, each=load)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_stop_right_after_boarding_moves_nobody_aboard(self):
        """review rides 3: the transport flags come from status, a tick late; the main must not get a halt."""
        wd, _ = self.tram_world()
        wd.lag = True
        w = walker(wd)
        w.start("node:Stormwind")
        for _ in range(400):
            w.tick()
            if wd.sent("board_transport"):
                break
            wd.advance()
        t = wd.now
        w.request_stop()
        w.tick()
        self.assertEqual(w.phase, "stopped")
        self.assertFalse(wd.sent("move_to", since=t), "nobody aboard gets a move_to")

    def test_nobody_got_on_waits_for_the_next_car_without_a_split(self):
        wd, _ = self.tram_world()
        wd.no_board = set(NAMES)
        w = walker(wd)
        w.start("node:Stormwind")

        def open_after_first_try(x):
            if x.sent("board_transport") and x.vehicle.view(x.now)["state"] == "moving":
                x.no_board = set()                                 # that car left without anyone: the next one
        wd.run(w, 800, each=open_after_first_try)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)

    def test_a_member_not_aboard_during_the_ride_is_a_split(self):
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")

        def fall_off(x):
            if (w.r or {}).get("stage") == "ride" and x.m["Owenblade"]["aboard"] and x.now - (w.r["t_board"] or x.now) > 1:
                x.m["Owenblade"]["aboard"], x.m["Owenblade"]["transport"] = None, False
        wd.run(w, 600, each=fall_off)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        self.assertIn("Owenblade", w.why)

    def test_an_old_reading_of_departs_in_sec_is_counted(self):
        """review rides 6: a docked car read 2 s ago with 7 s left has 5 s: too little for five boards."""
        wd, _ = self.tram_world()
        wd.vehicle.dock_s = 7.0
        wd.age = 2.0
        w = walker(wd, station_max_s=100.0)
        w.start("node:Stormwind")
        wd.run(w, 200)
        self.assertFalse(wd.sent("board_transport"), "never enough time left on this car")
        wd2, _ = self.tram_world()
        wd2.vehicle.dock_s = 9.0
        w2 = walker(wd2)
        w2.start("node:Stormwind")
        wd2.run(w2, 600)
        self.assertEqual(w2.phase, "arrived", w2.why)

    def test_the_station_wait_does_not_count_a_fight(self):
        wd, _ = self.tram_world()
        wd.vehicle.t0 = wd.now + 10_000               # no car for now
        w = walker(wd, station_max_s=60.0)
        w.start("node:Stormwind")
        for _ in range(200):
            if (w.r or {}).get("stage") == "station":
                break
            wd.step(w)
        self.assertEqual(((w.r or {}).get("stage"), w.phase), ("station", "moving"))
        wd.m["Owenlight"]["attacked"], wd.travel = True, "fight"
        wd.step(w, 80)                                # longer than station_max_s, all of it fighting
        wd.m["Owenlight"]["attacked"], wd.travel = False, "idle"
        wd.step(w, 10)
        self.assertEqual(w.phase, "moving", w.why)

    def test_one_left_outside_the_entrance_is_a_split(self):
        wd, _ = self.tram_world()
        w = walker(wd)
        w.start("node:Stormwind")

        def stuck_at_the_entrance(x):
            if (w.r or {}).get("stage") == "enter" and x.m["Owenblade"]["map"] == 0:
                x.m["Owenblade"]["stuck"] = True
        wd.run(w, 300, each=stuck_at_the_entrance)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split, w.why)
        self.assertIn("Owenblade", w.why)

    def test_waiting_for_a_ship_nobody_walks_to_the_pier_point_on_the_water(self):
        pier_a = (100.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), (80.0, 0.0, 0.0), "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": [600.0, 0.0, 0.0], "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120}]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), wd.now + 10_000, 0,
                             reach=40.0, seen_yd=5000.0)
        wd.vehicle.map = 0
        w = walker(wd)
        w.start("0:600,0,0")
        wd.run(w, 40)
        self.assertFalse([c for c in wd.sent("move_to") if abs(c[3]["x"] - 100.0) < 0.5], "no move to the pier point")

    def test_a_link_of_another_kind_hands_back(self):
        wd = World([walk_seg(1, (0, 0, 0), (50.0, 0.0, 0.0), "电梯"),
                    {"n": 2, "kind": "link", "from": {"name": "电梯", "pos": [50, 0, 0]}, "to": {"name": "上面", "pos": [50, 0, 90]},
                     "info": {"link": "Elevator", "type": "elevator"}, "how": "board_transport"}])
        w = walker(wd)
        w.start("0:50,0,90")
        wd.run(w, 40)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("elevator", w.why)


# small-3 item 1 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad): 2026-12-10 02:06-02:12 UTC, Auberdine -> Menethil
# (logs/longmove.jsonl seq 237-299). Segment 3 walked from the flight master (6341.4, 557.7, 16.3) down to the shore and
# north along it towards the pier point (6406.2, 823.1), the ship's stop on the water (path actual_end z -1.9); 02:08:09
# "在码头等船" there; at 02:09:36 Serenity's Shore came in over the waiting party (board at (6400.7, 805.6, 0.0),
# departs_in_sec null, walked_on all five, no board_transport), and Owenlight and Owenblade rode under its deck at
# z -2.2, their breath draining (49 -> 10 s in 60 s). The live route swam the shore from (6372, 622): AubWorld water_y 620.
AUB_ROUTE = [(6341.4, 557.7, 16.3), (6367.7, 572.8, 1.6), (6372.2, 623.9, 0.0), (6385.1, 683.2, 0.0),
             (6399.9, 788.3, 0.0), (6406.22, 823.08, 0.0)]
AUB_PIER = AUB_ROUTE[-1]
AUB_DOCK = (6400.7, 805.6, 0.0)        # where the ship stands docked (the board line's position, 18 yd from the pier)
AUB_DOCK_LIVE = (6400.0, 793.0, 0.0)   # ... on 12-10 it still moved there: it docked over the party, 30 yd from the pier
AUB_FAR = (6200.0, 1800.0, 0.0)        # Menethil's pier here (one map: the Shuttle goes back and forth)
AUB_END = (6240.0, 1800.0, 0.0)
AUB_SHIP = "9223372036854952118"
UNDER = ("Owenlight", "Owenblade")     # the two it carried under its deck
DECK_DZ, UNDER_Z = 3.0, -2.2


def dense(route, every=2.0):
    out = [list(route[0])]
    for a, b in zip(route, route[1:]):
        n = max(1, int(d3(a, b) // every))
        out += [[a[i] + (b[i] - a[i]) * k / n for i in range(3)] for k in range(1, n + 1)]
    return out


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def lerp(a, b, f):
    return [a[i] + (b[i] - a[i]) * f for i in range(3)]


class SlowDock(Shuttle):
    """A Shuttle whose last SLOW_YD into its first stop (a) take SLOW_S: a ship slows to dock (12-10 02:09:31-36 the
    five were flagged aboard while it still moved in, 5 s before the walk counted them aboard): 1 yd/s."""
    SLOW_YD, SLOW_S = 40.0, 40.0

    def view(self, now):
        out = super().view(now)
        t_in = (now - self.t0) % (2 * (self.dock_s + self.move_s)) - (2 * self.dock_s + self.move_s)
        if out["state"] == "moving" and t_in >= 0:          # the leg b -> a
            left, span = self.move_s - t_in, d3(self.a, self.b)
            d = (self.SLOW_YD * left / self.SLOW_S if left <= self.SLOW_S else
                 self.SLOW_YD + (span - self.SLOW_YD) * (left - self.SLOW_S) / (self.move_s - self.SLOW_S))
            out["pos"] = [self.a[i] + (self.b[i] - self.a[i]) * d / span for i in range(3)]
        return out


class AubWorld(World):
    """The Auberdine shore: the water is y > water_y (members there swim at the surface, breathing); the ship (no
    departs_in_sec, as on 12-10) docks at `dock`, its hull covers deck_r yd (2-D) round its position: once it reaches
    one there as it comes in (or once it docked), all standing within 4 yd more of it are carried aboard where they
    stand in that tick (self.carried; on 12-10 all five were flagged together), UNDER members under its
    deck at UNDER_Z (swimming, the breath bar draining 0.65 s a second), the others on deck (DECK_DZ above it).
    board_transport (docked, within 40 yd) puts one on deck, also one aboard already unless refuse_aboard ("already
    aboard"); first_board_under: the first board_transport of these puts them under the deck. move_to aboard while it
    is docked to a point on the deck walks there on the deck (refuse_move: refused; move_walks_off: off the deck, the
    hull takes him on again where he stands, on deck); to a point off it: off the deck, its hull does not take him again
    for leave_off_s (extra fix round item 2); while it sails: refused (World). leave_transport (World: beside
    it, 3 yd off its position): its hull does not take him again for leave_off_s (10 s: he walks away; fix round item
    4). The transport flag shows a tick late (lag)."""

    def __init__(self, water_y=800.0, deck_r=20.0, dock_s=30.0, arrive_in=90.0, refuse_aboard=False, start=None,
                 dock=AUB_DOCK):
        segs = [walk_seg(3, start or AUB_ROUTE[0], AUB_PIER, "米奈希尔港—奥伯丁 船 码头（Auberdine, Darkshore 附近）"),
                {"n": 4, "kind": "boat", "from": {"name": "米奈希尔港—奥伯丁 船 码头（Auberdine）", "pos": list(AUB_PIER), "map": 0},
                 "to": {"name": "米奈希尔港—奥伯丁 船 码头（Menethil Harbor）", "pos": list(AUB_FAR), "map": 0},
                 "info": {"path": 295, "transport": "米奈希尔港—奥伯丁 船"}, "seconds": 204},
                walk_seg(5, AUB_FAR, AUB_END)]
        for s_ in segs:
            s_["to"].setdefault("map", 0)
        super().__init__(segs, start=start or AUB_ROUTE[0])
        self.lag = True
        self.water_y, self.deck_r, self.refuse_aboard, self.refuse_move = water_y, deck_r, refuse_aboard, False
        self.first_board_under, self.move_walks_off, self.boarded_once, self.keep_departs = set(), 0.0, set(), False
        self.leave_off_s = 10.0
        move_s = 60.0
        self.dock = dock
        self.vehicle = SlowDock(AUB_SHIP, "ship", dock, AUB_FAR, 0, self.now + arrive_in - 2 * (dock_s + move_s),
                                dock_s=dock_s, move_s=move_s, reach=40.0, seen_yd=5000.0)
        self.dense = dense(AUB_ROUTE)
        self.path_plan = self.shore_plan
        self.left = {n: 60.0 for n in NAMES}
        self.carried, self.wet_t, self.low = {}, {n: [] for n in NAMES}, {n: 60.0 for n in NAMES}
        self.env()

    def shore_plan(self, member, target):
        """The route along the shore from the dense point nearest the member to the one nearest the target."""
        p = self.m[member]["pos"]
        i = min(range(len(self.dense)), key=lambda k: d3(self.dense[k], p))
        j = min(range(len(self.dense)), key=lambda k: d3(self.dense[k], target))
        seq = self.dense[i:j + 1] if i <= j else list(reversed(self.dense[j:i + 1]))
        pts = seq[::4] + [list(target)]
        return {"status": "complete", "checkpoints": [dict(zip("xyz", q)) for q in pts],
                "actual_end": dict(zip("xyz", target))}

    def call(self, member, tool, **a):
        m = self.m[member]
        car = self.vehicle.view(self.now)
        was = m["aboard"] and car["state"] == "docked"     # a move_to from here to a point off it walks off it
        if tool == "board_transport" and m["aboard"]:
            if self.refuse_aboard:
                self.calls.append((self.now, member, tool, a))
                raise RuntimeError("board_transport: ERR you are already aboard")
            if car["state"] != "docked":
                self.calls.append((self.now, member, tool, a))
                raise RuntimeError("board_transport: ERR moving")
            self.calls.append((self.now, member, tool, a))
            m["deck_off"], m["deck_goal"] = self.placed(member), None
            return {"ok": True}
        if tool == "move_to" and m["aboard"] and car["state"] == "docked" \
                and d2([a["x"], a["y"]], car["pos"]) <= self.deck_r:
            if self.move_walks_off:                            # off the deck for that long, then the hull takes him
                m["off_until"] = self.now + self.move_walks_off
                return super().call(member, tool, **a)
            self.calls.append((self.now, member, tool, a))
            if self.refuse_move:
                raise RuntimeError("move_to: ERR you're aboard")
            m["deck_goal"] = [a["x"] - car["pos"][0], a["y"] - car["pos"][1], a["z"] - car["pos"][2]]
            return "OK queued moveto"
        out = super().call(member, tool, **a)
        if tool == "board_transport":
            m["deck_off"], m["deck_goal"] = self.placed(member), None
        if tool == "leave_transport" or (tool == "move_to" and was):   # beside the ship, or walking off its deck
            m["off_until"] = max(m.get("off_until", -1e9), self.now + self.leave_off_s)   # while he walks away
        return out

    def placed(self, member):
        """Where board_transport puts one: on deck; first_board_under: the first time under it (a bad placement)."""
        under = member in self.first_board_under and member not in self.boarded_once
        self.boarded_once.add(member)
        return [1.5 * NAMES.index(member) - 3.0, 0.0, UNDER_Z if under else DECK_DZ]

    def env(self):
        """swimming / breath now (m["_swim"], m["_breath"]); the status shows the ones of a tick before (status_age_s
        1.0: the collector reads it with the round before's look)."""
        for n, m in self.m.items():
            m["swimming"], m["breath"] = m.get("_swim", False), m.get("_breath")
            m["status_age_s"] = 1.0
            if m["aboard"]:
                swim = m["pos"][2] < -1.0                    # under the deck, below the water line
            else:
                swim = m["pos"][1] > self.water_y and m["map"] == 0 and d3(m["pos"], AUB_FAR) > 50.0
            under = (m["aboard"] and swim) or self.beside_drain(m, swim)
            self.left[n] = max(0.0, self.left[n] - 0.65) if under else min(60.0, self.left[n] + 10.0)
            self.low[n] = min(self.low[n], self.left[n])
            m["_swim"] = swim
            m["_breath"] = ({"remaining_sec": round(self.left[n], 1), "max_sec": 60, "state": "draining"} if under else
                            None if self.left[n] >= 60.0 else {"remaining_sec": self.left[n], "max_sec": 60,
                                                              "state": "recovering"})
            if swim:
                self.wet_t[n].append(self.now)

    def beside_drain(self, m, swim):
        """Whether one not aboard has no air too (BesideAub: in the water under the docked hull)."""
        return False

    def advance(self, dt=1.0):
        super().advance(dt)
        car = self.vehicle.view(self.now)
        here = d2(car["pos"], self.dock) < 60.0
        hull = here and any(not m["aboard"] and m["map"] == 0 and d2(m["pos"], car["pos"]) <= self.deck_r
                            for m in self.m.values())
        for n, m in self.m.items():
            if m["aboard"]:
                off = m.setdefault("deck_off", [0.0, 0.0, DECK_DZ])
                if m.get("deck_goal") is not None:
                    m["deck_off"] = off = toward(off, m["deck_goal"], RUN * dt)
                    if d3(off, m["deck_goal"]) < 0.5:
                        m["deck_goal"] = None
                m["pos"] = [car["pos"][k] + off[k] for k in range(3)]
            elif hull and m["map"] == 0 and d2(m["pos"], car["pos"]) <= self.deck_r + 4.0 \
                    and self.now >= m.get("off_until", -1e9):
                dz = UNDER_Z - car["pos"][2] if n in UNDER and n not in self.carried else DECK_DZ
                m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                m["deck_off"] = [m["pos"][0] - car["pos"][0], m["pos"][1] - car["pos"][1], dz]
                m["pos"] = [car["pos"][0] + m["deck_off"][0], car["pos"][1] + m["deck_off"][1], car["pos"][2] + dz]
                self.carried.setdefault(n, self.now)
        for m in self.m.values():
            for t in m["transports"]:
                if not self.keep_departs:
                    t["departs_in_sec"] = None              # the 12-10 ship said nothing of when it sails
        self.env()


class WetBerth(AubWorld):
    """AubWorld with water at the far berth: one not aboard within 45 yd (2-D) of AUB_FAR below z 5 swims (the
    Menethil Auberdine berth, 2026-12-14: the leave put them under the hull)."""

    def env(self):
        super().env()
        for m in self.m.values():
            if not m["aboard"] and m["map"] == 0 and d2(m["pos"], AUB_FAR) <= 45.0 and m["pos"][2] < 5.0:
                m["swimming"] = m["_swim"] = True


class ShipShore(unittest.TestCase):
    """wow commander msg_dafe91adf68b / msg_4b37bf5b641e / msg_fb7d28056e44 (2026-12-14 08:03 Menethil: the leave put
    all five into the water under Serenity's Shore, the walk dived, the surfacing put them back on deck and the ship
    took them to Auberdine): at a stop with a ship_shore entry the leave is a move_to its first way point, then the
    clear stage walks each one through the via points to the dry point before the walk; without one: leave_transport,
    then off the berth (ship_clear_yd) before the walk."""

    WAY = {"at": [AUB_FAR[0], AUB_FAR[1]], "via": [[6230.0, 1790.0, -12.0], [6230.0, 1790.0, 8.0]],
           "dry": [6235.0, 1800.0, 0.0], "name": "test berth"}

    def run_trip(self, shore, world=None):
        wd = (world or AubWorld)(dock_s=60.0)
        wd.keep_departs = True
        w = walker(wd, ship_shore=shore)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        wd.run(w, 1500)
        return wd, w

    def test_the_way_off_in_turn_then_the_walk(self):
        wd, w = self.run_trip([self.WAY], WetBerth)
        self.assertEqual(w.phase, "arrived", w.why)
        leave = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave")
        clear = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "clear")
        done = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "done")
        self.assertEqual(clear["way"], [[6230.0, 1790.0, -12.0], [6230.0, 1790.0, 8.0], [6235.0, 1800.0, 0.0]])
        self.assertNotIn("clear", done, "the way walked, no timeout")
        for n in NAMES:
            first = [c for c in wd.calls if c[1] == n and c[0] >= leave["t"] and c[2] in ("move_to", "leave_transport")]
            self.assertEqual((first[0][2], first[0][3]["x"], first[0][3]["z"]), ("move_to", 6230.0, -12.0), n)
            self.assertFalse([c for c in wd.sent("leave_transport", n) if c[0] >= leave["t"]], n)
            goals = [(c[3]["x"], c[3]["y"], c[3]["z"]) for c in wd.sent("move_to", n) if clear["t"] <= c[0] <= done["t"]]
            self.assertIn((6230.0, 1790.0, 8.0), goals, n)
            self.assertIn((6235.0, 1800.0, 0.0), goals, n)

    def test_no_entry_leave_transport_then_off_the_berth(self):
        wd, w = self.run_trip([])
        self.assertEqual(w.phase, "arrived", w.why)
        leave = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave")
        self.assertTrue(all(wd.sent("leave_transport", n) for n in NAMES))
        clear = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "clear")
        self.assertIsNone(clear["way"])
        self.assertGreaterEqual(clear["t"], leave["t"])

    def test_landed_dry_straight_to_the_dry_point(self):
        """The navigator 08:23:35: Owenfrost's leave put him on the pier boards, dry: no dive, the dry point at once.
        (leave_transport, SHORE_TRIES 0: AubWorld puts him beside the ship, dry; a move_to would walk him away.)"""
        from longmove import engine as eng
        with mock.patch.object(eng, "SHORE_TRIES", 0):
            wd, w = self.run_trip([self.WAY])           # AubWorld: dry at the berth
        self.assertEqual(w.phase, "arrived", w.why)
        clear = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "clear")
        done = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "done")
        for n in NAMES:
            goals = [(c[3]["x"], c[3]["y"], c[3]["z"]) for c in wd.sent("move_to", n) if clear["t"] <= c[0] <= done["t"]]
            self.assertNotIn((6230.0, 1790.0, -12.0), goals, n)
            self.assertNotIn((6230.0, 1790.0, 8.0), goals, n)
            self.assertIn((6235.0, 1800.0, 0.0), goals, f"{n}: the dry point itself (review-penalty 8)")
        self.assertNotIn("clear", done, "review-roadcheck 4: done on arrival, not the 90 s timeout")

    def test_no_entry_dry_ones_are_not_pushed(self):
        """review-shore 4: at a stop with no entry, those standing dry near the berth get no off-berth moves."""
        wd, w = self.run_trip([])
        clear = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "clear")
        done = next(e for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "done")
        self.assertFalse([c for c in wd.calls if c[2] == "move_to" and clear["t"] <= c[0] < done["t"]])

    def test_skip_down_and_the_nearest_entry(self):
        from longmove.engine import Walker
        way = [[10.0, 0.0, -12.0], [10.0, 0.0, 8.0], [10.0, 50.0, 1.0]]
        breathing = {"pos": [9.0, 0.0, -1.0], "breath": None}
        self.assertTrue(Walker._skip_down(breathing, way, 0), "a guard surfaced him beside it: not back down")
        self.assertFalse(Walker._skip_down({"pos": [40.0, 0.0, -1.0], "breath": None}, way, 0), "far: go there")
        short = {"pos": [30.0, 0.0, -4.0], "breath": {"state": "draining", "remaining_sec": 20}}
        self.assertTrue(Walker._skip_down(short, way, 0), "short of air: up instead")
        plenty = {"pos": [30.0, 0.0, -4.0], "breath": {"state": "draining", "remaining_sec": 50}}
        self.assertFalse(Walker._skip_down(plenty, way, 0))
        self.assertFalse(Walker._skip_down(breathing, way, 2), "never the last (dry) point")
        pier = {"pos": [-3725.4, -575.2, 6.1], "swimming": False, "breath": None}   # 08:23:35 Owenfrost on the boards
        self.assertTrue(Walker._dry_landed(pier, [-3712.0, -704.0, 6.6]))
        stale = {"pos": [-3708.8, -562.5, -13.9], "swimming": False, "breath": None}   # a stale dry reading under it
        self.assertFalse(Walker._dry_landed(stale, [-3712.0, -704.0, 6.6]), "under the hull is no pier")
        self.assertFalse(Walker._dry_landed(dict(pier, transport=True), [-3712.0, -704.0, 6.6]), "aboard")
        wd = AubWorld()
        w = walker(wd, ship_near_yd=200.0)
        got = w._shore_of([-3709.5, -575.1, 0.0])
        self.assertEqual(got[0], [-3735.0, -562.0, -12.0], "the Auberdine berth's own way, not the Theramore pier's")

    def test_the_config_entry_checks(self):
        ok = config._ok
        self.assertTrue(ok("ship_shore", [self.WAY]))
        self.assertTrue(ok("ship_shore", [{"at": [1, 2], "dry": [1, 2, 3]}]))
        self.assertFalse(ok("ship_shore", [{"at": [1, 2], "dry": [1, 2]}]))
        self.assertFalse(ok("ship_shore", [{"at": [1, 2], "dry": [1, 2, 3], "via": [[1, 2]]}]))
        self.assertFalse(ok("ship_shore", [{"at": [1, 2], "dry": [1, 2, float("nan")]}]))
        self.assertFalse(ok("ship_shore", [{"at": [1, 2], "dry": [1, 2, 3], "vias": [[1, 2, 3]]}]), "a typo")
        self.assertTrue(any(e["at"] == [-3709.5, -575.1] and e.get("via") for e in config.DEFAULTS["ship_shore"]),
                        "the navigator's Menethil Auberdine berth (msg_fb7d28056e44)")


class LowDeck(AubWorld):
    """review-small3-20261210's probe B2: board_transport always puts Owenblade on a lower deck level (DECK_DZ - 2: 2 yd
    below the main), and the hull takes him on again at that level: he stays "low" for the whole dock, breathing
    (extra fix round item 1: before, a retake after a move that took him off the deck put him under it, UNDER_Z)."""

    low_dz = 2.0                               # how far below the main's deck level he stands

    def placed(self, member):
        p = super().placed(member)
        if member == "Owenblade":
            p[2] = DECK_DZ - self.low_dz
        return p

    def env(self):
        m = self.m["Owenblade"]               # before the status is made: so it never shows him under the deck
        if m["aboard"] and m.get("deck_off") and m["deck_off"][2] != DECK_DZ - self.low_dz and m.get("deck_goal") is None:
            m["deck_off"][2] = DECK_DZ - self.low_dz
            car = self.vehicle.view(self.now)
            m["pos"][2] = car["pos"][2] + m["deck_off"][2]
        super().env()


class FreezeAub(AubWorld):
    """review-small3-followup-20261210's probe B2 (item 3): Owenblade's status (swimming, breath, transport) stops
    updating for freeze_s s from his first deck_fix (a status read lost or late), its status_age_s growing meanwhile
    (within water_status_max_s); his position goes on as it is."""

    def __init__(self, freeze_s=6.0, **kw):
        super().__init__(**kw)
        self.freeze_s, self.frozen, self.fz_t = freeze_s, None, None

    def view(self):
        out = super().view()
        if not out:
            return out
        b = out["members"]["Owenblade"]
        fx = [e for e in self.events if e["event"] == "deck_fix" and e["member"] == "Owenblade"]
        if self.fz_t is None and fx:
            self.fz_t = fx[0]["t"]
            self.frozen = {k: copy.deepcopy(b.get(k)) for k in ("swimming", "breath", "transport", "status_age_s")}
        if self.fz_t is not None and self.now - self.fz_t < self.freeze_s:
            b.update({k: copy.deepcopy(x) for k, x in self.frozen.items() if k != "status_age_s"})
            b["status_age_s"] = self.frozen["status_age_s"] + (self.now - self.fz_t)
        return out


class StuckAub(AubWorld):
    """Extra fix round item 3: from `stuck`'s first leave_transport for stuck_s s he stays where he is aboard, under the
    hull (his leave answers OK, a move_to too, neither moves him: review-small3-followup-20261210 item 5's re-take);
    then both work as in AubWorld."""

    def __init__(self, stuck="Owenblade", stuck_s=4.0, **kw):
        super().__init__(**kw)
        self.stuck, self.stuck_s, self.first_leave = stuck, stuck_s, None

    def call(self, member, tool, **a):
        m = self.m[member]
        if member == self.stuck and tool == "leave_transport" and self.first_leave is None:
            self.first_leave = self.now
        if member == self.stuck and m["aboard"] and tool in ("leave_transport", "move_to") \
                and self.first_leave is not None and self.now < self.first_leave + self.stuck_s:
            self.calls.append((self.now, member, tool, a))
            if tool == "leave_transport" and member in getattr(self, "no_leave", ()):
                raise RuntimeError("leave_transport: ERR something in the way")
            return {"ok": True}
        return super().call(member, tool, **a)


class BesideAub(AubWorld):
    """Follow-up 2 item 3 (review-small3-followup2-20261210, its probe S with the breath): Owenblade's first
    board_transport puts him under the deck (refuse_aboard: the fix's board_transport is refused as "already aboard"),
    the fix's move_to walks him off the deck into the water by the main's spot and the hull never takes him again;
    there, under the docked hull (within deck_r, 2-D), his breath drains too; his board_transport while off it: `mode`
    "error" (refused) or "noop" (OK, nothing), until that ship sailed (then it works again: the next one takes him)."""

    def __init__(self, mode="error", **kw):
        kw.setdefault("refuse_aboard", True)
        super().__init__(**kw)
        self.mode, self.keep_departs, self.first_board_under, self.move_walks_off = mode, True, {"Owenblade"}, 999.0

    def call(self, member, tool, **a):
        m = self.m[member]
        if member == "Owenblade" and tool == "board_transport" and not m["aboard"] and m.get("left_deck"):
            self.calls.append((self.now, member, tool, a))
            if self.mode == "error":
                raise RuntimeError("board_transport: ERR too far / not allowed")
            return {"ok": True}
        car = self.vehicle.view(self.now)
        was = m["aboard"] and car["state"] == "docked"
        out = super().call(member, tool, **a)
        if member == "Owenblade" and tool == "move_to" and was:
            m["left_deck"], m["off_until"] = True, 1e9
        return out

    def beside_drain(self, m, swim):
        car = self.vehicle.view(self.now)
        return bool(m.get("left_deck") and swim and car["state"] == "docked" and d2(m["pos"], car["pos"]) <= self.deck_r)

    def advance(self, dt=1.0):
        super().advance(dt)
        m = self.m["Owenblade"]
        if m.get("left_deck") and self.vehicle.view(self.now)["state"] != "docked":
            m["left_deck"], m["off_until"] = False, -1e9


def old_end_and_dock(deck_check=False):
    """The walk to the pier and the dock stage as before small-3 item 1 (the reproduction of 12-10); without item 2's
    deck check too unless deck_check."""
    return (mock.patch.object(Walker, "_ship_wait_cut", lambda *a, **k: None),
            mock.patch.object(Walker, "_carried", lambda *a, **k: []),
            mock.patch.object(Walker, "_land_check", lambda *a, **k: None),
            mock.patch.object(Walker, "_deck_check", Walker._deck_check if deck_check else lambda *a, **k: []))


class ShipWaitPoint(unittest.TestCase):
    """small-3 item 1: the walk to a ship's pier ends at the land wait point (ship_wait_yd back along its route), the
    party waits there, and boards with board_transport once the ship docked; one the ship docked around is boarded too."""

    def go(self, wd, ticks=600, each=None, **over):
        w = walker(wd, **over)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        seen = {"pre_board_wet": [], "board_t": None, "tank": {}}

        def hook(x):
            seen["tank"][x.now] = list(x.m["Owentank"]["pos"])
            if seen["board_t"] is None and x.sent("board_transport"):
                seen["board_t"] = x.now
            if seen["board_t"] is None and (w.r or {}).get("kind") == "boat":
                seen["pre_board_wet"] += [n for n, m in x.m.items() if m["swimming"] and not m["aboard"]]
            if each:
                each(x)
        wd.run(w, ticks, each=hook)
        return w, seen

    def test_the_party_waits_on_land_at_the_wait_point_and_boards_with_board_transport(self):
        wd = AubWorld()
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        (sw,) = [e for e in wd.events if e["event"] == "ship_wait"]
        self.assertEqual(sw["how"], "route")
        self.assertAlmostEqual(d2(sw["at"], AUB_PIER), 40.0, delta=0.2)
        self.assertLess(sw["at"][1], wd.water_y, "the wait point is on land")
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(NAMES), "everyone boards with board_transport")
        self.assertEqual(len({c[0] for c in boards}), 1, "in one tick")
        t_board = boards[0][0]
        self.assertEqual(wd.vehicle.view(t_board)["state"], "docked")
        self.assertEqual(wd.carried, {}, "the ship docked around nobody")
        b = next(e for e in wd.events if e["event"] == "board")
        self.assertNotIn("walked_on", b)
        self.assertEqual(seen["pre_board_wet"], [], "nobody stood in the water before the board")
        steps = [c for c in wd.sent("move_to", "Owentank") if c[0] < t_board]
        self.assertTrue(all(c[3]["y"] <= sw["at"][1] + 0.5 for c in steps), "no step past the wait point")
        seg = next(e for e in wd.events if e["event"] == "segment_done" and e["n"] == 1)
        tank = [c for c in wd.sent("move_to", "Owentank") if c[0] <= seg["t"]][-1][3]
        self.assertLess(d2([tank["x"], tank["y"]], sw["at"]), 0.5, "the walk's last step ends at the wait point")
        self.assertLess(d3(seen["tank"][seg["t"]], sw["at"]), 5.5, "the walk ends there (5 yd), not 40 yd before it")

    def test_without_the_fix_the_ship_docks_around_them_at_the_pier(self):
        """The reproduction: as before, the walk ends 40 yd from the pier point with its last step on to it, the
        party waits there (in the water), the ship comes in over them: walked_on all five, no board_transport, two
        ride under the deck with their breath draining. The live geometry (AUB_DOCK_LIVE, water from y 620)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)
        p1, p2, p3, p4 = old_end_and_dock()
        with p1, p2, p3, p4:
            w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(wd.sent("board_transport"), [], "nobody got board_transport")
        b = next(e for e in wd.events if e["event"] == "board")
        self.assertEqual(b.get("walked_on"), sorted(NAMES))
        self.assertEqual(sorted(wd.carried), sorted(NAMES))
        self.assertTrue(all(len(wd.wet_t[n]) > 30 for n in UNDER), "under the deck for the ride")
        self.assertTrue(all(wd.low[n] < 40.0 for n in UNDER), wd.low)
        self.assertFalse([e for e in wd.events if e["event"] == "ship_wait"])

    def test_a_wait_point_in_the_water_moves_to_the_last_dry_checkpoint(self):
        """The water begins 58 yd from the pier: the wait point (40 yd) is in it; the main's last dry checkpoint on
        the way (y <= 765) becomes the wait point, the party waits there on land, walks up when the ship docked and
        boards with board_transport."""
        wd = AubWorld(water_y=765.0)
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        sws = [e for e in wd.events if e["event"] == "ship_wait"]
        self.assertEqual([e["how"] for e in sws], ["route", "dry"])
        dry = sws[1]
        self.assertEqual(dry["why"], "wet")
        self.assertLessEqual(dry["at"][1], 765.0, "a checkpoint where it was not swimming")
        self.assertLessEqual(dry["dry_yd"], 250)
        self.assertEqual((dry["dock_s"], dry["dock_from"]), (60.0, "295 Auberdine (Menethil - Auberdine)"))
        self.assertLess(dry["walk_s"], 30.0, "back to the pier point in less than half its 60 s")
        on_route = min(seg2(dry["at"], a, b) for a, b in zip(AUB_ROUTE, AUB_ROUTE[1:]))
        self.assertLess(on_route, 0.1, "a point of the route (the line rounds to 0.1 yd)")
        mv = [c for c in wd.sent("move_to", "Owentank") if c[0] >= dry["t"]][0]
        self.assertEqual(mv[0], dry["t"], "the main walks there at once")
        self.assertLess(d2([mv[3]["x"], mv[3]["y"]], dry["at"]), 0.1)
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(NAMES))
        self.assertEqual(wd.carried, {})
        t_board = boards[0][0]
        wait = [t for t in wd.wet_t["Owentank"] if dry["t"] + 10 <= t < t_board - 8]
        self.assertEqual(wait, [], "the main on land while they wait (the others stand round it, at the water's edge)")
        self.assertLess(d3(seen["tank"][t_board - 9], dry["at"]), 1.0, "at the dry checkpoint")

    def test_a_wet_wait_point_without_a_dry_one_near_stays_and_the_docked_around_board(self):
        """As the live route: the shore swum from y 620, the last dry checkpoint about 200 yd from the pier: swum back
        at SWIM_YD_S that is 47 s, more than half the 60 s Serenity's Shore waits at Auberdine (Supervisor
        msg_09bdbef6c2cc): the party waits at the wait point in the water (logged "wet", no "slow"); the ship docks
        over it (AUB_DOCK_LIVE) and comes in over them: the walk waits until it docked (no ride, no split while it
        comes in), then all five board_transport."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        sws = [e for e in wd.events if e["event"] == "ship_wait"]
        self.assertEqual([e["how"] for e in sws], ["route", "wet"])
        self.assertEqual((sws[1]["no"], sws[1]["dock_s"], sws[1]["land_yd"]), ("slow", 60.0, 0.0))
        self.assertGreater(sws[1]["dry_yd"], 200)
        self.assertAlmostEqual(sws[1]["walk_s"], sws[1]["walk_yd"] / 4.35, delta=0.1)
        self.assertGreater(sws[1]["walk_s"], 30.0)
        self.assertEqual(sorted(wd.carried), sorted(NAMES), "it docked around all five")
        around = next(e for e in wd.events if e["event"] == "docked_around")
        self.assertEqual(around["state"], "moving")
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(NAMES), "all five board_transport")
        self.assertEqual(len({c[0] for c in boards}), 1)
        t_board = boards[0][0]
        self.assertEqual(wd.vehicle.view(t_board)["state"], "docked")
        self.assertGreater(t_board, around["t"])
        b = next(e for e in wd.events if e["event"] == "board")
        self.assertEqual((b.get("carried"), b.get("walked_on")), (sorted(NAMES), None))
        for n in UNDER:
            self.assertEqual([t for t in wd.wet_t[n] if t > t_board + 2], [], f"{n} on deck after the board")
        self.assertEqual([e for e in wd.events if e["event"] == "deck_fix"], [],
                         "on deck after the board: judged settle s after it, not on a status from before it")

    def test_docked_around_some_while_it_comes_in_is_no_split(self):
        """It comes in over four; Owenblade stands 35 yd south: no split stop while it moves in (before: "走上了船，船开了"
        while it still came in); once docked he walks up, all five board."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)

        def apart(x):
            m = x.m["Owenblade"]
            if (wd_w.r or {}).get("kind") == "boat" and not m["aboard"] and not x.vehicle.view(x.now)["state"] == "docked" \
                    and not x.sent("board_transport"):
                tank = x.m["Owentank"]["pos"]
                m["pos"], m["goal"], m["follow"] = [tank[0] - 4.0, tank[1] - 35.0, 0.0], None, None
        wd_w = walker(wd)
        self.assertTrue(wd_w.start("0:6240,1800,0")["ok"])
        waits = []
        wd.run(wd_w, 600, each=lambda x: (apart(x), waits.append((x.now, (wd_w.wait or ("", ""))[1]))))
        self.assertEqual(wd_w.phase, "arrived", wd_w.why)
        self.assertFalse(wd_w.split)
        self.assertNotIn("Owenblade", wd.carried)
        self.assertEqual(sorted(wd.carried), sorted(n for n in NAMES if n != "Owenblade"))
        self.assertTrue([t for t, x in waits if "带上了船：等它停稳" in x], "it waited for the ship to dock")
        self.assertTrue([t for t, x in waits if x.startswith("走近船：Owenblade")], "then he walked up")
        boards = {c[1] for c in wd.sent("board_transport")}
        self.assertEqual(boards, set(NAMES))

    def test_no_wait_point_known_falls_back_to_the_last_dry_checkpoint_or_says_so(self):
        """_wait_point None (unknown): the walk's last dry checkpoint within 80 yd of the pier is the wait point
        (logged why "unknown"); none: as before, the party stays where the walk ended (logged how "none")."""
        for dry in ([6399.0, 776.0, 0.0], None):
            wd = AubWorld()
            w = walker(wd)
            self.assertTrue(w.start("0:6240,1800,0")["ok"])
            for _ in range(200):
                if (w.r or {}).get("kind") == "boat":
                    break
                wd.step(w)
            w.r.update(land=None, land_how=None, land_checked=False, dry={"at": dry, "t": wd.now} if dry else None)
            tank0 = list(wd.m["Owentank"]["pos"])
            wd.step(w, 3)
            sw = [e for e in wd.events if e["event"] == "ship_wait" and e.get("why") == "unknown"]
            self.assertEqual(len(sw), 1, dry)
            if dry:
                self.assertEqual((sw[0]["how"], w.r["land"], w.r["land_how"]), ("dry", dry, "dry"))
                self.assertLess(d3(wd.m["Owentank"]["pos"], dry), 1.0, "the main walked there")
            else:
                self.assertEqual((sw[0]["how"], w.r["land"]), ("none", None))
                self.assertLess(d3(wd.m["Owentank"]["pos"], tank0), 0.5, "nobody moved the main")

    def land_check(self, dry, main_dry=None, path=None, **over):
        """_land_check alone on the live Auberdine route (12-10): the walk's route up to its wait point 40 yd (2-D)
        back from the pier point (or `path`, ending there), the main standing there swimming (a fresh status), r's last
        dry checkpoint `dry`, the main's last dry spot main_dry (default: dry itself, it swam from there) -> (the
        ship_wait line, the walker)."""
        wd = AubWorld()
        w = walker(wd, **over)
        w.segments, w.seg_i, w.main, w.view_age_s = wd.segments, 1, "Owentank", 0.0
        wp, k = Walker._ring(list(AUB_PIER), [list(AUB_PIER)] + [list(q) for q in reversed(AUB_ROUTE)], 40.0)
        if path is None:
            path = [list(q) for q in AUB_ROUTE[:len(AUB_ROUTE) - k]] + [wp]
        else:
            path = [list(q) for q in path] + [wp]
        rest = d3(wp, AUB_ROUTE[len(AUB_ROUTE) - k]) + sum(d3(a, b) for a, b in zip(AUB_ROUTE[len(AUB_ROUTE) - k:],
                                                                                AUB_ROUTE[len(AUB_ROUTE) - k + 1:]))
        now = wd.now
        w.r = {"kind": "boat", "stage": "dock", "t0": now - 10.0, "land": list(wp), "land_how": "route",
               "land_checked": False, "dry": {"at": list(dry), "t": now - 30.0}, "walk_path": path,
               "pier_rest": round(rest, 1), "boarded": set()}
        w.main_dry = {"pos": list(main_dry or dry), "map": 0, "t": now - 20.0}
        mem = {"Owentank": {"pos": list(wp), "map": 0, "swimming": True, "status_age_s": 0.5, "breath": None}}
        w._land_check({"ts": now}, mem, list(wp), now)
        (sw,) = [e for e in wd.events if e["event"] == "ship_wait"]
        return sw, w

    def test_the_dry_point_rule_with_12_10_s_numbers(self):
        """Supervisor msg_09bdbef6c2cc on 12-10: the last dry checkpoint (6371.1, 620.5) is 205.6 yd (2-D) from the pier
        point (within 250); the main swam from there (02:07:30 on), so the way back is swum, about 205 yd at 4.35 yd/s:
        47 s, not less than half the 60 s Serenity's Shore waits at Auberdine (295): the party stays at the wait point
        (how wet, no slow) and the deck check is what helps there. Run on land up to near the wait point, the same
        walk is about 33 s: still slow (the 40 yd past the wait point to the pier point are in the water)."""
        sw, w = self.land_check([6371.1, 620.5, 0.0])
        self.assertEqual((sw["how"], sw["why"], sw["no"], sw["dry_yd"]), ("wet", "wet", "slow", 206))
        self.assertAlmostEqual(d2([6371.1, 620.5], AUB_PIER), 205.6, delta=0.05)
        self.assertEqual((sw["dock_s"], sw["dock_from"], sw["cap_yd"], sw["land_yd"], sw["route"]),
                         (60.0, "295 Auberdine (Menethil - Auberdine)", 250.0, 0.0, True))
        self.assertGreater(sw["walk_yd"], 205.0, "along the route, not the straight line")
        self.assertLess(sw["walk_yd"], 212.0)
        self.assertAlmostEqual(sw["walk_s"], sw["walk_yd"] / 4.35, delta=0.1)
        self.assertEqual((w.r["land_how"], w.r["land_checked"]), ("route", True), "the wait point stays")
        near_wp = lerp(AUB_ROUTE[3], AUB_ROUTE[4], 0.9)
        sw, w = self.land_check([6371.1, 620.5, 0.0], main_dry=near_wp)
        self.assertEqual(sw["no"], "slow")
        self.assertGreater(sw["land_yd"], 150.0, "on land up to where the main last stood dry")
        self.assertAlmostEqual(sw["walk_s"], sw["land_yd"] / 7.0 + (sw["walk_yd"] - sw["land_yd"]) / 4.35, delta=0.1)
        self.assertGreater(sw["walk_s"], 30.0)

    def test_the_dry_point_rule_speeds_cap_and_docked_time(self):
        """The same rule elsewhere on that route: 141 yd back swum (32.5 s) is slow, run on land to near the wait point
        (about 24 s) is not, the party waits there (how dry, the main walks there); 253 yd is too far however long it
        waits; 106 yd swum (24.4 s) is in time for a 60 s stop, not for a stop not in ship_dock_s (30 s: default)."""
        sw, w = self.land_check(AUB_ROUTE[3])
        self.assertEqual((sw["how"], sw["no"], sw["dry_yd"]), ("wet", "slow", 141))
        sw, w = self.land_check(AUB_ROUTE[3], main_dry=lerp(AUB_ROUTE[3], AUB_ROUTE[4], 0.9))
        self.assertEqual((sw["how"], sw["why"]), ("dry", "wet"))
        self.assertLess(sw["walk_s"], 30.0)
        self.assertEqual((w.r["land"], w.r["land_how"], [round(v, 1) for v in w.r["land_was"]]),
                         (list(AUB_ROUTE[3]), "dry", sw["was"]))
        sw, w = self.land_check(AUB_ROUTE[1], main_dry=lerp(AUB_ROUTE[3], AUB_ROUTE[4], 0.9),
                                ship_dock_s=[{"path": 295, "at": [6406.2, 823.1], "s": 600}])
        self.assertEqual((sw["how"], sw["no"], sw["dry_yd"], sw["dock_s"]), ("wet", "far", 253, 600.0))
        mid = [6390.0, 718.0, 0.0]
        sw, w = self.land_check(mid)
        self.assertEqual((sw["how"], sw["dry_yd"], sw["dock_s"]), ("dry", 106, 60.0))
        self.assertAlmostEqual(sw["walk_s"], 24.4, delta=0.3)
        sw, w = self.land_check(mid, ship_dock_s=[])
        self.assertEqual((sw["how"], sw["no"], sw["dock_s"], sw["dock_from"]), ("wet", "slow", 30.0, "default"))
        bend = [AUB_ROUTE[0], mid, [6300.0, 718.0, 0.0], [6300.0, 783.0, 0.0]]   # 90 yd west and back: the route
        sw, w = self.land_check(mid, path=bend)
        self.assertEqual((sw["how"], sw["no"]), ("wet", "slow"))
        self.assertGreater(sw["walk_yd"], 290.0, "along the route back, not the 106 yd straight line")

    def test_the_docked_time_of_a_stop(self):
        """ship_dock_s: the stop within ship_near_yd of the pier point, the segment's path first; Feathermoon 30 s, the
        ferry's other stop and the other ships 60 s; a stop not in it: ship_dock_default_s (30); a bad table entry in
        longmove/config.json keeps the default table."""
        w = walker(World([]))

        def seg(pos, path):
            return {"kind": "boat", "from": {"pos": list(pos)}, "info": {"path": path}}
        self.assertEqual(w._dock_s(seg([-4197.3, 3286.6, 0.0], 303)), (30.0, "303 Feathermoon Stronghold (Feathermoon ferry)"))
        self.assertEqual(w._dock_s(seg([-4340.0, 2450.0, 0.0], 303))[0], 60.0)
        self.assertEqual(w._dock_s(seg([-3709.47, -575.1, 0.0], 295)), (60.0, "295 Menethil Harbor (Menethil - Auberdine)"))
        self.assertEqual(w._dock_s(seg([-14277.8, 582.9, 0.0], None))[0], 60.0, "no path: by the place")
        self.assertEqual(w._dock_s(seg([100.0, 0.0, 0.0], 293)), (30.0, "default"))
        self.assertEqual(w._dock_s(seg([-4197.3, 3200.0, 0.0], 303)), (30.0, "default"), "86 yd off: not that stop")
        w = walker(World([]), ship_dock_s=[{"path": 1, "at": [0.0, 0.0], "s": 40}, {"path": 2, "at": [30.0, 0.0], "s": 50}])
        self.assertEqual(w._dock_s(seg([5.0, 0.0, 0.0], 2)), (50.0, "2"), "the segment's path first")
        self.assertEqual(w._dock_s(seg([5.0, 0.0, 0.0], 3)), (40.0, "1"), "else the nearest")
        import json
        import tempfile
        from pathlib import Path
        p = Path(tempfile.mkdtemp()) / "c.json"
        for bad in ([{"path": 295, "at": [1.0], "s": 60}], [{"at": [1.0, 2.0], "s": 2}], [{"at": [1.0, 2.0], "s": True}],
                    {"x": 1}, [{"path": "295", "at": [1.0, 2.0], "s": 60}]):
            p.write_text(json.dumps({"ship_dock_s": bad, "ship_dock_default_s": 1}), encoding="utf-8")
            cfg, errs = config.load(p)
            self.assertEqual((cfg["ship_dock_s"], cfg["ship_dock_default_s"], len(errs)),
                             (config.DEFAULTS["ship_dock_s"], 30.0, 2), bad)
        p.write_text(json.dumps({"ship_dock_s": [{"at": [1.0, 2.0], "s": 45}]}), encoding="utf-8")
        self.assertEqual(config.load(p), ({**config.DEFAULTS, "ship_dock_s": [{"at": [1.0, 2.0], "s": 45}]}, []))

    def test_a_ship_missed_from_the_dry_point_the_next_wait_is_at_the_wait_point(self):
        """The dry checkpoint 59 yd from the pier point qualifies (13.6 s swum, the table's 60 s), but the ship waits 14 s
        here: no time to walk up from it, the ship leaves without them: the next wait is at the wait point again (how
        back, why missed; the main walks there), not a second ship missed from the far point; the next ship boards
        them all."""
        wd = AubWorld(water_y=765.0, dock_s=14.0)
        wd.keep_departs = True
        w, seen = self.go(wd, ticks=900)
        self.assertEqual(w.phase, "arrived", w.why)
        sws = [e for e in wd.events if e["event"] == "ship_wait"]
        self.assertEqual([e["how"] for e in sws], ["route", "dry", "back"])
        route, dry, back = sws
        self.assertEqual((back["why"], back["at"], back["dry"]), ("missed", dry["was"], dry["at"]))
        self.assertEqual(back["at"], route["at"])
        sails = [t for t in range(int(dry["t"]), int(back["t"]) + 1) if wd.vehicle.view(t)["state"] == "docked"
                 and d2(wd.vehicle.view(t)["pos"], AUB_DOCK) < 1.0]
        self.assertTrue(sails and back["t"] - max(sails) <= 2.0, "when the ship it missed left")
        self.assertEqual([c for c in wd.sent("board_transport") if c[0] < back["t"]], [])
        mv = [c for c in wd.sent("move_to", "Owentank") if c[0] >= back["t"]][0]
        self.assertEqual(mv[0], back["t"], "the main walks back to the wait point at once")
        self.assertLess(d2([mv[3]["x"], mv[3]["y"]], route["at"]), 0.1)
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(NAMES))
        self.assertLess(d3(seen["tank"][boards[0][0]], route["at"]), 6.0, "from the wait point")
        self.assertFalse(w.split)

    def test_the_water_check_waits_while_someone_shows_on_deck(self):
        """review item 7 r24: the wait point is in the water and a dry checkpoint qualifies, but while Owenfrost's flag
        says he is on a deck (3 s at the dock stage's start, no ship near) the spot is not judged; once nobody shows
        on deck it is, and the party moves to the dry point."""
        wd = AubWorld(water_y=765.0)
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        st = {"t0": None}

        def hook(x):
            if (w.r or {}).get("kind") == "boat" and st["t0"] is None:
                st["t0"] = x.now
            if st["t0"] is not None:
                x.m["Owenfrost"]["transport"] = x.now - st["t0"] < 3.0
        wd.run(w, 80, each=hook)
        (dry,) = [e for e in wd.events if e["event"] == "ship_wait" and e["how"] == "dry"]
        self.assertGreaterEqual(dry["t"], st["t0"] + 4.0, "not while the flag showed")
        self.assertLessEqual(dry["t"], st["t0"] + 6.0)

    def test_a_zeppelin_keeps_the_walk_as_before(self):
        """A zeppelin (Horde, its pier point beside a tower top, no water): no wait point cut, the walk's tolerance
        stays 40 yd, the wait point is _wait_point's as before and its spot is never checked for water."""
        wd = AubWorld()
        wd.segments[1]["info"]["transport"] = "格罗姆高—奥格瑞玛 飞艇"
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        tols = set()
        for _ in range(200):
            if w.r is not None:
                break
            if w.w:
                tols.add(w.w["tol"])
            wd.step(w)
        self.assertEqual(tols, {40.0})
        self.assertFalse([e for e in wd.events if e["event"] == "ship_wait"])
        self.assertEqual((w.r["land_how"], w.r["land_checked"]), ("old", True))

    def cut_walker(self, path, pier):
        wd = World([walk_seg(1, path[0], pier, "码头"),
                    {"n": 2, "kind": "boat", "from": {"name": "码头", "pos": list(pier), "map": 0},
                     "to": {"name": "对岸", "pos": [900.0, 0.0, 0.0], "map": 0},
                     "info": {"path": 295, "transport": "米奈希尔港—奥伯丁 船"}, "seconds": 120}])
        w = walker(wd)
        w.segments, w.seg_i = wd.segments, 0
        w.w = {"path": [list(p) for p in path], "i": 0, "final": True, "target": list(pier), "tol": 40.0}
        w._ship_wait_cut(wd.segments[0], list(path[0]))
        return wd, w

    def test_the_cut_of_the_walk_s_path(self):
        """The ring 40 yd (2-D) from the pier: crossed between two checkpoints -> the path ends there; crossed past the
        path's end (a final path that stops 45 yd short) -> its end, a route point; never crossed -> as before."""
        wd, w = self.cut_walker([(0, 0, 0), (50.0, 0, 0), (100.0, 0, 0)], (100.0, 0.0, 0.0))
        self.assertEqual([[round(v, 3) for v in p] for p in w.w["path"]], [[0, 0, 0], [50.0, 0, 0], [60.0, 0, 0]])
        self.assertEqual(([round(v, 3) for v in w.w["target"]], w.w["tol"], w.w["ship_wait"]["how"]),
                         ([60.0, 0.0, 0.0], 5.0, "route"))
        wd, w = self.cut_walker([(0, 0, 0), (50.0, 0, 0)], (95.0, 0.0, 0.0))
        self.assertEqual((w.w["path"], w.w["target"]), ([[0, 0, 0], [50.0, 0, 0]], [50.0, 0, 0]))
        wd, w = self.cut_walker([(80.0, 0, 0), (100.0, 0, 0)], (100.0, 0.0, 0.0))
        self.assertEqual((w.w["target"], w.w["tol"], w.w["ship_wait"]["how"]), ([100.0, 0.0, 0.0], 40.0, "inside"))
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "ship_wait"], ["inside"])

    def test_the_last_dry_checkpoint(self):
        """_track_dry: of the checkpoints up to the one it walks to, the last within 6 yd across and 3 yd up or down of
        where the main stood when its status last said dry; a newer reading with none near keeps the one before."""
        wd, w = self.cut_walker([(0, 0, 0), (8.0, 0, 0), (16.0, 0, 4.0), (20.0, 0, 0), (24.0, 0, 0), (32.0, 0, 0),
                                 (100.0, 0, 0)], (100.0, 0.0, 0.0))
        cases = [(4, [7.0, 0.0, 0.0], [8.0, 0, 0]),     # within 6 yd across
                 (2, [16.0, 0.0, 0.0], [8.0, 0, 0]),    # (16, 0, 4) is 4 yd up: not it; the one before stays
                 (4, [22.0, 0.0, 0.5], [24.0, 0, 0]),   # (20, 0, 0) and (24, 0, 0): the last; i itself counts
                 (4, [29.0, 0.0, 0.0], [24.0, 0, 0])]   # (32, 0, 0) is past i: not yet
        for k, (i, dry, want) in enumerate(cases):
            w.w["i"] = i
            w.main_dry = {"pos": dry, "map": 0, "t": 1000.0 + k}
            w._track_dry({"map": 0})
            self.assertEqual(w.w["dry_pt"]["at"], want, dry)
        w.main_dry = {"pos": [24.0, 0.0, 0.0], "map": 1, "t": 2000.0}
        w.w["dry_pt"] = None
        w._track_dry({"map": 0})
        self.assertIsNone(w.w["dry_pt"], "another map")

    def test_the_spot_is_judged_on_a_fresh_status_read_there(self):
        """The water check takes a status read since the dock stage began (one a few seconds old still says the
        swim before) and none older than water_status_max_s."""
        for age, ticks in ((3.0, 1), (12.0, 20)):
            wd = AubWorld(arrive_in=140.0)
            w = walker(wd)
            self.assertTrue(w.start("0:6240,1800,0")["ok"])
            for _ in range(200):
                if (w.r or {}).get("kind") == "boat":
                    break
                wd.step(w)
            for _ in range(ticks):
                wd.advance()
                tank = wd.m["Owentank"]
                tank["swimming"], tank["status_age_s"] = True, age
                w.tick()
            self.assertEqual([e for e in wd.events if e["event"] == "ship_wait" and e["how"] != "route"], [], age)
            self.assertFalse(w.r["land_checked"], age)
            wd.step(w, 2)                                      # fresh again: on land
            self.assertTrue(w.r["land_checked"], age)
            self.assertEqual([e["how"] for e in wd.events if e["event"] == "ship_wait"], ["route"], age)

    def test_a_flag_seen_just_after_it_sailed_is_a_walk_on_deck(self):
        """A flag that shows (a tick late) once the ship moves, within settle s of its last docked reading, is someone
        who walked on deck just before it sailed: the split stop as before, not a wait for it to dock."""
        wd, deck, seen, end = Riding.deck_world(self, dock_s=18.0, walkers=())
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"t": None}

        def late(x):
            car = x.vehicle.view(x.now)
            if st["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "docked" \
                    and car["departs_in_sec"] <= 1.0:
                st["t"] = x.now
                m = x.m["Owentank"]
                m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
        wd.run(w, 200, each=late)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertTrue(w.split)
        self.assertIn("Owentank 走上了船，船开了", w.why)
        self.assertEqual([e for e in wd.events if e["event"] == "docked_around"], [])

    def test_a_zeppelin_flag_while_it_comes_in_keeps_the_old_split(self):
        """A zeppelin (look type zeppelin) is never "docked around" (it docks beside a tower top): a flag that shows
        while it still comes in is judged as before, here the split stop once the zeppelin moves with the main on it."""
        wd, deck, seen, end = Riding.deck_world(self, dock_s=18.0, walkers=())
        wd.vehicle.kind, wd.vehicle.move_s = "zeppelin", 200.0   # 2.5 yd/s: within ship_near_yd of the pier 24 s
        wd.segments[1]["info"]["transport"] = "格罗姆高—奥格瑞玛 飞艇"
        w = walker(wd)
        w.start("0:650,0,0")
        st = {"t": None}

        def coming(x):
            car, soon = x.vehicle.view(x.now), x.vehicle.view(x.now + 15.0)
            if st["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "moving" \
                    and soon["state"] == "docked" and d3(soon["pos"], [100.0, 2.0, 0.0]) < 1.0:
                st["t"] = x.now
                m = x.m["Owentank"]
                m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
        wd.run(w, 600, each=coming)
        self.assertIsNotNone(st["t"])
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertTrue(w.split)
        stop = next(e for e in wd.events if e["event"] == "stop")
        self.assertLess(stop["t"], st["t"] + 15, "while it still came in")
        self.assertIn("Owentank 走上了船，船开了", w.why, "the docked zeppelin's rule (it was near), not out of sight")
        self.assertEqual([e for e in wd.events if e["event"] == "docked_around"], [])

    def test_all_refused_as_aboard_count_by_their_flags_once(self):
        """All five docked around, the server refuses each board_transport ("already aboard"): one board round, then
        they count as boarded by their flags (not a board round every tick while it waits)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, refuse_aboard=True)
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        (b,) = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual((b["members"], sorted(b["failed"])), ([], sorted(NAMES)), "one board round, all refused")
        fixes = {(e["t"], e["member"]) for e in wd.events if e["event"] == "deck_fix" and e["how"] == "board"}
        rest = [c for c in wd.sent("board_transport") if c[0] != b["t"] and (c[0], c[1]) not in fixes]
        self.assertEqual(rest, [], "no other board round (the deck check's own are item 2's)")
        self.assertEqual(sorted(c[1] for c in wd.sent("board_transport") if c[0] == b["t"]), sorted(NAMES))


class DeckCheck(unittest.TestCase):
    """small-3 item 2: before the ship sails (docked where they boarded) every member counted aboard is checked
    (swimming, breath draining, more than 1.5 yd below the main): board_transport again, then move_to where the main
    stands on deck; while it sails nothing is sent, one deck_breath line a member ("船上 X 在水下掉气（剩 N 秒）")."""
    go = ShipWaitPoint.go

    def fixes(self, wd, n):
        return [e for e in wd.events if e["event"] == "deck_fix" and e["member"] == n]

    def test_under_the_deck_while_docked_board_transport_again_then_move_to_the_main(self):
        """12-10 as it was: the ship docks around all five, Owenlight and Owenblade under its deck at z -2.2; the
        server refuses their board_transport (already aboard): again once, then 3 s later move_to the main on deck
        (the docked ship's look says when it sails: keep_departs)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, refuse_aboard=True)
        wd.keep_departs = True
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        t_board = next(e["t"] for e in wd.events if e["event"] == "board")
        for n in UNDER:
            fx = self.fixes(wd, n)
            self.assertEqual([e["how"] for e in fx], ["board", "move"], (n, fx))
            # (swimming, their flag on, no longer counts: 2026-12-13 msg_fd89cb7e1b81; the bar and the depth do)
            self.assertIn("breath", fx[0]["why"])
            self.assertIn("low", fx[0]["why"])
            self.assertEqual(fx[1]["t"] - fx[0]["t"], 3.0)
            self.assertEqual(fx[1]["ref"], "Owentank")
            self.assertLess(d3(fx[1]["to"], seen["tank"][fx[1]["t"]]), 0.2, "where the main stands")
            self.assertEqual(wd.vehicle.view(fx[1]["t"])["state"], "docked")
            self.assertTrue([c for c in wd.sent("board_transport", n) if c[0] == fx[0]["t"]])
            t_leave = next((e["t"] for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave"), 1e18)
            mv = [c for c in wd.sent("move_to", n) if t_board < c[0] < t_leave]   # (the clear stage's after the leave)
            self.assertEqual([c[0] for c in mv], [fx[1]["t"]], "one move_to aboard, while it is docked")
            ok = next(e for e in wd.events if e["event"] == "deck_ok" and e["member"] == n)
            self.assertGreater(ok["t"], fx[1]["t"])
            sail = min(t for t in range(int(t_board), 1400) if wd.vehicle.view(t)["state"] == "moving")
            self.assertEqual([t for t in wd.wet_t[n] if sail <= t < sail + 50], [], f"{n} rides on deck")
        self.assertEqual([e for e in wd.events if e["event"] == "deck_breath"], [])
        self.assertEqual([e for e in self.fixes(wd, "Owentank")], [], "the main on deck")

    def test_the_12_10_ride_as_it_went_is_fixed_on_deck_before_it_sails(self):
        """Item 1 taken out (the walk and the dock stage as on 12-10: walked_on all five while it still moved in, no
        board_transport): once it docked, Owenlight and Owenblade, under the deck, get board_transport and ride on
        deck; no key line."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)
        p1, p2, p3, p4 = old_end_and_dock(deck_check=True)
        with p1, p2, p3, p4:
            w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        b = next(e for e in wd.events if e["event"] == "board")
        self.assertEqual(b.get("walked_on"), sorted(NAMES), "as on 12-10")
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(UNDER), "only the two under the deck")
        for c in boards:
            self.assertEqual(wd.vehicle.view(c[0])["state"], "docked")
        self.assertEqual(sorted(e["member"] for e in wd.events if e["event"] == "deck_ok"), sorted(UNDER))
        self.assertEqual([e for e in wd.events if e["event"] == "deck_breath"], [])
        docked_t = min(t for t in range(int(b["t"]), 1400) if wd.vehicle.view(t)["state"] == "docked")
        sail = min(t for t in range(docked_t, 1400) if wd.vehicle.view(t)["state"] == "moving")
        self.assertTrue(all(docked_t <= e["t"] < sail for e in wd.events if e["event"] == "deck_fix"))
        for n in UNDER:
            self.assertEqual([t for t in wd.wet_t[n] if sail <= t < sail + 50], [], f"{n} rides on deck")

    def test_a_second_board_transport_puts_him_on_deck(self):
        """On land at the wait point, all board with board_transport; the server puts Owenblade under the deck the
        first time: the second board_transport fixes it, no move_to."""
        wd = AubWorld()
        wd.first_board_under = {"Owenblade"}
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        fx = self.fixes(wd, "Owenblade")
        self.assertEqual([e["how"] for e in fx], ["board"])
        ok = next(e for e in wd.events if e["event"] == "deck_ok")
        self.assertEqual((ok["member"], ok["tries"]), ("Owenblade", 1))
        t_board = next(e["t"] for e in wd.events if e["event"] == "board")
        self.assertGreaterEqual(fx[0]["t"] - t_board, 4.0, "judged settle s after the board")
        leave_t = next(e["t"] for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave")
        self.assertEqual([c for c in wd.sent("move_to", "Owenblade") if t_board < c[0] < leave_t], [])
        self.assertEqual([e for e in wd.events if e["event"] in ("deck_fix", "deck_ok") and e["member"] != "Owenblade"],
                         [])

    def test_sailing_under_the_deck_logs_one_key_event_each(self):
        """Nothing fixes it before it sails (board_transport and move_to refused aboard) and the look says nothing of
        when it sails (no departs_in_sec, as 12-10's: board_transport only, no last resort): board every 3 s while
        docked; once it sails nothing is sent to them and each gets one deck_breath line; the ride goes on."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, refuse_aboard=True)
        wd.refuse_move = True
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        sail = min(t for t in range(1000, 1400) if wd.vehicle.view(t)["state"] == "moving"
                   and d2(wd.vehicle.view(t - 1)["pos"], AUB_DOCK_LIVE) < 1.0 and wd.vehicle.view(t - 1)["state"] == "docked")
        keys = [e for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual(sorted(e["member"] for e in keys), sorted(UNDER), keys)
        for e in keys:
            self.assertGreaterEqual(e["t"], sail)
            self.assertIn("breath", e["why"])
            self.assertTrue(0 < e["left_s"] < 60, e)
            self.assertEqual(e["at"][2], UNDER_Z)
        for n in UNDER:
            fx = self.fixes(wd, n)
            self.assertEqual([e["how"] for e in fx][:4], ["board"] * 4)
            self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [], "no last resort")
            self.assertTrue(all(e["t"] < sail for e in fx), "nothing while it sails")
            self.assertTrue(all(b["t"] - a["t"] >= 3.0 for a, b in zip(fx, fx[1:])))
            arrive = next(e["t"] for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave")
            self.assertEqual([c for c in wd.calls if c[1] == n and sail <= c[0] < arrive], [], n)
        self.assertFalse(w.split)

    def test_a_move_that_takes_him_off_the_deck_is_no_split_while_docked(self):
        """The move_to on deck takes him off it for 10 s, on the dry pier by the ship (the hull takes him on again): his
        flag off while it is docked is no split, also once he stands right (under the fix "off" still counts); he
        shows right on deck, the ride goes on."""
        wd = AubWorld(water_y=800.0, dock=AUB_DOCK_LIVE, refuse_aboard=True)
        wd.move_walks_off, wd.keep_departs = 10.0, True
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        for n in UNDER:
            self.assertEqual([e["how"] for e in self.fixes(wd, n)][:2], ["board", "move"])
            self.assertTrue([e for e in wd.events if e["event"] == "deck_ok" and e["member"] == n])

    def test_the_check_also_while_others_still_board(self):
        """The board stage (Owenlight's board_transport refused for 8 s; he stands where he is): Owenblade, put under
        the deck by his, is checked and fixed there while Owenlight still boards."""
        wd = AubWorld()
        wd.first_board_under, wd.no_board = {"Owenblade"}, {"Owenlight"}
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        stages = {}

        def hook(x):
            st = (w.r or {}).get("stage")
            stages.setdefault(st, x.now)
            x.m["Owenlight"]["stuck"] = bool(x.no_board) and st in ("dock", "board")
            if x.no_board and "board" in stages and x.now - stages["board"] >= 8:
                x.no_board = set()
        wd.run(w, 600, each=hook)
        self.assertEqual(w.phase, "arrived", w.why)
        fx = self.fixes(wd, "Owenblade")
        self.assertEqual([e["how"] for e in fx], ["board"])
        self.assertLess(fx[0]["t"], stages["ride"], "in the board stage")
        self.assertEqual(sorted(c[1] for c in wd.sent("board_transport") if c[0] >= stages["ride"]), [])

    def test_all_on_deck_without_time_to_board_are_checked_too(self):
        """Docked around all five with too little time left to board them (departs_in_sec 10.5 s, more than ALL_OFF_S):
        they stay on it (as before) and the two under the deck are fixed before it sails (their right place shows
        a tick late, inside the last resort's 10 s: no last resort for a fix that went out just before)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, dock_s=10.5)
        wd.keep_departs = True
        w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual([e for e in wd.events if e["event"] == "board" and "walked_on" not in e], [], "no board round")
        for n in UNDER:
            fx = self.fixes(wd, n)
            self.assertEqual([e["how"] for e in fx], ["board"], n)
            self.assertEqual(fx[0]["sails_in"], 10.5)
            self.assertTrue([e for e in wd.events if e["event"] == "deck_ok" and e["member"] == n])
        self.assertEqual([e for e in wd.events if e["event"] in ("deck_breath", "deck_leave")], [])

    def test_all_on_deck_with_no_time_for_a_fix_leave_at_once(self):
        """Fix round item 4: docked around all five with 9 s left (within ALL_OFF_S): no fix is sent, all five
        leave_transport in that tick, the next ship is waited for at the dry checkpoint 204 yd off however far; its 9 s
        are too short to walk up from there (missed: back to the wait point, item 2), the one after takes them (the
        last resort once a trip)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, dock_s=9.0)
        wd.keep_departs = True
        aboard = {}
        w, seen = self.go(wd, ticks=900, each=lambda x: aboard.__setitem__(x.now, [n for n in NAMES if x.m[n]["aboard"]]))
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertEqual((dl["members"], dl["sails_in"], dl["sent"], dl["dry_yd"]), (sorted(UNDER), 9.0, list(NAMES), 204))
        self.assertEqual(sorted(c[1] for c in wd.sent("leave_transport") if c[0] == dl["t"]), sorted(NAMES))
        self.assertEqual([e for e in wd.events if e["event"] == "deck_fix" and e["t"] <= dl["t"]], [], "no fix first")
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "ship_wait"], ["route", "wet", "all_off", "back"])
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        self.assertEqual(aboard[float(sail)], [], "it sailed with nobody aboard")
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertTrue(boards and boards[0]["t"] > sail + 100, "not the ship they left")

    def twelve_ten(self, each=None, setup=None, over=None, world=None, **kw):
        """12-10 with neither of the two server behaviours the fix hopes for (field tests 1 and 2 of the review):
        board_transport refused to one aboard, move_to refused aboard; Serenity's Shore docks over the party for its
        60 s and its look says when it sails. -> (walker, world, {tick: who is aboard})."""
        wd = (world or AubWorld)(water_y=620.0, dock=AUB_DOCK_LIVE, dock_s=60.0, refuse_aboard=True)
        wd.refuse_move, wd.keep_departs = True, True
        for k, v in kw.items():
            setattr(wd, k, v)
        if setup:
            setup(wd)
        aboard = {}

        def hook(x):
            aboard[x.now] = [n for n in NAMES if x.m[n]["aboard"]]
            if each:
                each(x)
        w, seen = self.go(wd, ticks=900, each=hook, **(over or {}))
        return w, wd, aboard

    def test_the_last_resort_on_12_10_s_ship(self):
        """Fix round item 4 (Supervisor msg_cd24e1ad16cd, a): the ship docks around all five, Owenlight and Owenblade
        under its deck; board_transport and move_to fix nothing; 10 s before it sails all five leave_transport in one
        tick (one deck_leave line), it sails with nobody aboard, the party waits for the next one at the dry
        checkpoint 204 yd off (beyond the 250 yd / half docked time rule's reach: this once), walks up when it docks,
        boards it with board_transport and rides on deck: no split, nobody's breath runs out."""
        w, wd, aboard = self.twelve_ten()
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertEqual((dl["members"], dl["sent"], dl["failed"]), (sorted(UNDER), list(NAMES), None))
        self.assertTrue(8.0 <= dl["sails_in"] <= 10.0, "within 10 s, once the last fix had time to show")
        self.assertEqual(sorted(dl["why"]), sorted(UNDER))
        self.assertTrue(all({"breath", "low"} <= set(x) for x in dl["why"].values()))   # (not swimming: flag on)
        self.assertEqual(sorted(c[1] for c in wd.sent("leave_transport") if c[0] == dl["t"]), sorted(NAMES))
        self.assertEqual([c for c in wd.sent("leave_transport") if dl["t"] < c[0] <= dl["t"] + 3.0], [],
                         "q2: their flags off a tick late, no second leave (early_left)")
        fixes = [e for e in wd.events if e["event"] == "deck_fix"]
        self.assertTrue(fixes and all(not e["ok"] for e in fixes if e["t"] < dl["t"]), "nothing the fix sent worked")
        self.assertTrue({"board", "move"} <= {e["how"] for e in fixes if e["t"] < dl["t"]})
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        self.assertEqual(sail - dl["t"], dl["sails_in"])
        self.assertEqual(aboard[float(sail)], [], "it sailed with nobody aboard")
        sws = [e for e in wd.events if e["event"] == "ship_wait"]
        self.assertEqual([e["how"] for e in sws], ["route", "wet", "all_off"])
        self.assertEqual((sws[2]["dry_yd"], sws[2]["at"], sws[2]["was"]), (204, sws[1]["dry"], sws[0]["at"]))
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(len(boards), 2)
        second = boards[1]
        self.assertGreater(second["t"], sail + 100, "the next ship")
        self.assertEqual((second["members"], second.get("carried"), second.get("walked_on")), (sorted(NAMES), None, None))
        self.assertEqual(wd.vehicle.view(second["t"])["state"], "docked")
        self.assertEqual([e for e in wd.events if e["event"] in ("deck_breath", "docked_around") and e["t"] > dl["t"]], [])
        self.assertTrue(all(wd.low[n] > 15.0 for n in NAMES), wd.low)
        waits = [e["why"] for e in wd.events if e["event"] == "wait" and e["t"] == dl["t"]]
        self.assertEqual(waits, ["船上 Owenblade、Owenlight 在甲板下掉气，开船前全员下船，等下一班"])
        # extra fix round item 3: the key event once the statuses show all five off; follow-up 2 item 2 (Supervisor
        # msg_0c11013bce27): only once the ship they left sailed settle s (4) with nobody back on it
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        self.assertEqual((ao["ok"], ao["t"] - sail, ao["sail_s"], ao["after_s"], ao["sailed"], ao.get("aboard")),
                         (True, 4.0, 4.0, ao["t"] - dl["t"], True, None))
        self.assertEqual({k: ao[k] for k in ("members", "why", "sails_in", "car", "how", "to", "dry_yd", "failed")},
                         {k: dl[k] for k in ("members", "why", "sails_in", "car", "how", "to", "dry_yd", "failed")})
        self.assertEqual([e for e in wd.events if e["event"] == "deck_leave_still"], [])

    def test_one_still_aboard_after_the_leave_is_asked_again_and_logged(self):
        """Extra fix round item 3 (Supervisor msg_2269fa712ca3 point 3): the hull keeps Owenblade aboard for 4 s after
        his leave (his leave and move answer OK, nothing moves him): a status read after the leave shows him aboard,
        one deck_leave_still line; resend_s + 1 after it leave_transport and the move_to to the dry checkpoint again
        (off_deck); the key event only once it sailed settle s with him shown off too (follow-up 2 item 2); it sails
        with nobody aboard. Held for good:
        asked again every 3 s while it is docked, and once it sailed with him one deck_all_off line ok false (aboard:
        Owenblade, sailed) before the split stop."""
        w, wd, aboard = self.twelve_ten(world=StuckAub)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        (still,) = [e for e in wd.events if e["event"] == "deck_leave_still"]
        self.assertEqual((still["t"] - dl["t"], still["members"], still["unseen"], still["sailed"]),
                         (2.0, ["Owenblade"], None, False))
        again = [(c[0] - dl["t"], c[2]) for c in wd.calls if c[1] == "Owenblade" and dl["t"] < c[0] < dl["t"] + 9]
        self.assertEqual(again[:2], [(3.0, "leave_transport"), (3.0, "move_to")])
        mv = next(c[3] for c in wd.calls if c[1] == "Owenblade" and c[0] == dl["t"] + 3 and c[2] == "move_to")
        self.assertLess(d3([mv[k] for k in "xyz"], dl["to"]), 0.1, "to the dry checkpoint")
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        self.assertTrue(ao["ok"] and ao["t"] == sail + 4.0, (ao, sail))
        self.assertEqual(aboard[float(sail)], [], "it sailed with nobody aboard")
        # held for good
        w, wd, aboard = self.twelve_ten(world=StuckAub, stuck_s=999.0)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        leaves = [c[0] - dl["t"] for c in wd.sent("leave_transport", "Owenblade") if c[0] >= dl["t"]]
        self.assertEqual(leaves, [0.0, 3.0, 6.0], "every resend_s + 1 while it is docked")
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        stop = next(e for e in wd.events if e["event"] == "stop")
        self.assertEqual((ao["ok"], ao["aboard"], ao["unseen"], ao["sailed"]), (False, ["Owenblade"], None, True))
        self.assertTrue(sail <= ao["t"] <= stop["t"] and ao["seq"] < stop["seq"], (ao, stop))
        self.assertEqual(aboard[float(sail)], ["Owenblade"])
        # Owenheal's leave fails every time and the hull holds him 4 s: the move_to after each failed leave (off_deck)
        # gets him off once the hull lets go, before it sails
        st = {"sail": None}

        def clear(x):
            if [e for e in x.events if e["event"] == "deck_leave"] and st["sail"] is None \
                    and x.vehicle.view(x.now)["state"] == "moving":
                st["sail"], x.no_leave = x.now, set()
        w, wd, aboard = self.twelve_ten(world=StuckAub, each=clear, stuck="Owenheal", no_leave={"Owenheal"})
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        again = [(c[0] - dl["t"], c[2]) for c in wd.calls if c[1] == "Owenheal" and dl["t"] <= c[0] < st["sail"]]
        self.assertEqual(again[:6], [(0.0, "leave_transport"), (0.0, "move_to"), (3.0, "leave_transport"),
                                     (3.0, "move_to"), (6.0, "leave_transport"), (6.0, "move_to")])
        offs = [e for e in wd.events if e["event"] == "off_deck" and e["t"] > dl["t"]]
        self.assertEqual([(e["t"] - dl["t"], e["members"], e["failed"], e["moved"]) for e in offs][:2],
                         [(3.0, [], ["Owenheal"], ["Owenheal"]), (6.0, [], ["Owenheal"], ["Owenheal"])])
        self.assertEqual(aboard[st["sail"]], [], "it sailed with nobody aboard")
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        self.assertEqual((ao["ok"], ao["failed"]), (True, ["Owenheal"]))

    def test_the_watch_counts_a_fresh_status_read_after_the_leave_only(self):
        """Extra fix round item 3, _all_off_watch alone; follow-up 2 item 2 (review-small3-followup2-20261210 item 2,
        Supervisor msg_0c11013bce27): all five's flags off by a status read after the leave: nothing while the ship is
        docked here, nor settle s (4) after it sailed; then deck_all_off ok (sail_s). A status 5 s old (older than
        status_s + 1), one read as the leave went, or (the reviewer's surviving mutant p1) one 1 s old in a record 1.5 s
        old: never counted, ok false settle s after it sailed (unseen); none since it sailed: ok false too."""
        wd, w, mem, car, aboard = self.deck_walker({n: {"transport": False} for n in NAMES})
        gone = dict(car, state="moving")

        def watch(now, age, ts=None, car_=car):
            for n in NAMES:
                mem[n]["status_age_s"] = age
            w._all_off_watch({"status_s": 1, "ts": now if ts is None else ts}, list(NAMES), mem, car_, now)
            return [e for e in wd.events if e["event"] == "deck_all_off"]

        def start():
            wd.events.clear()
            w.r["all_off_check"] = {"t": 1000.0, "car": AUB_SHIP, "seen": {}, "off": set(), "still": None,
                                    "sail_t": None, "line": {"members": ["Owenblade"]}}
        start()
        self.assertEqual(watch(1006.0, 1.0), [], "all off, still docked here")
        self.assertEqual(watch(1009.0, 1.0, car_=gone), [], "it sails")
        self.assertEqual(watch(1012.0, 1.0, car_=gone), [], "3 s after")
        (ao,) = watch(1013.0, 1.0, car_=gone)
        self.assertEqual((ao["ok"], ao["after_s"], ao["sail_s"], ao["sailed"], ao["members"]),
                         (True, 13.0, 4.0, True, ["Owenblade"]))
        self.assertIsNone(w.r["all_off_check"])
        for label, age, ts, view_age in (("5 s old", 5.0, None, 0.0), ("read as the leave went", 1.0, 1001.0, 0.0),
                                         ("p1: 1 s old in a record 1.5 s old", 1.0, None, 1.5)):
            start()
            w.view_age_s = view_age
            self.assertEqual(watch(1001.0, age, ts=ts, car_=gone), [], label)
            self.assertEqual(watch(1004.0, age, ts=ts, car_=gone), [], label)
            (ao,) = watch(1005.0, age, ts=ts, car_=gone)
            self.assertEqual((ao["ok"], ao["aboard"], ao["unseen"], ao["sailed"]), (False, None, sorted(NAMES), True),
                             label)
        w.view_age_s = 0.5                                  # the control of p1: 1 s old in a record 0.5 s old
        start()
        watch(1002.0, 1.0, car_=gone)
        (ao,) = watch(1006.0, 1.0, car_=gone)
        self.assertTrue(ao["ok"], ao)
        w.view_age_s = 0.0
        start()                                             # off after the leave, nothing fresh since it sailed
        watch(1006.0, 1.0)
        watch(1009.0, 1.0, car_=gone)
        (ao,) = watch(1013.0, 5.0, car_=gone)
        self.assertEqual((ao["ok"], ao["unseen"]), (False, sorted(NAMES)), "no status since it sailed")

    def test_the_watch_logs_one_the_hull_takes_back(self):
        """Follow-up 2 item 2: Owenblade shows off the ship after the leave, the hull takes him back before it sails
        (a fresh status shows him aboard again): a deck_leave_still line (retaken), off again: nothing, aboard again: one
        more; it sails with him: ok false settle s later (aboard, retaken), not the ok of the first reading. All five
        seen off then all five ride it (the move's final call): ok false at once, aboard also from the dock stage's
        flags while the watch's own statuses lag (aboard=)."""
        wd, w, mem, car, aboard = self.deck_walker({n: {"transport": False, "status_age_s": 1.0} for n in NAMES})
        gone = dict(car, state="moving")
        w.r["all_off_check"] = {"t": 1000.0, "car": AUB_SHIP, "seen": {}, "off": set(), "still": None,
                                "sail_t": None, "line": {"members": ["Owenblade"]}}

        def watch(now, on=(), car_=car, final=False, aboard=()):
            for n in NAMES:
                mem[n]["transport"] = n in on
            w._all_off_watch({"status_s": 1, "ts": now}, list(NAMES), mem, car_, now, final=final, aboard=aboard)
            return [e for e in wd.events if e["event"] in ("deck_all_off", "deck_leave_still")]
        self.assertEqual(watch(1003.0), [], "all off")
        (still,) = watch(1005.0, on=["Owenblade"])
        self.assertEqual((still["event"], still["members"], still["retaken"], still["sailed"]),
                         ("deck_leave_still", ["Owenblade"], ["Owenblade"], False))
        self.assertEqual(len(watch(1006.0, on=["Owenblade"])), 1, "the same set: no second line")
        self.assertEqual(len(watch(1007.0)), 1, "off again: no line")
        self.assertEqual(len(watch(1008.0, on=["Owenblade"])), 2, "aboard again: one more")
        self.assertEqual(len(watch(1009.0, on=["Owenblade"], car_=gone)), 2)
        got = watch(1013.0, on=["Owenblade"], car_=gone)
        ao = got[-1]
        self.assertEqual((ao["event"], ao["ok"], ao["aboard"], ao["retaken"], ao["unseen"], ao["sailed"]),
                         ("deck_all_off", False, ["Owenblade"], ["Owenblade"], None, True))
        wd.events.clear()
        w.r["all_off_check"] = {"t": 1000.0, "car": AUB_SHIP, "seen": {}, "off": set(), "still": None,
                                "sail_t": None, "line": {"members": ["Owenblade"]}}
        watch(1003.0)
        for n in NAMES:
            mem[n]["status_age_s"] = 5.0                     # the statuses lag: the watch sees nobody back on it
        (ao,) = watch(1010.0, on=NAMES, car_=gone, final=True, aboard=list(NAMES))
        self.assertEqual((ao["ok"], ao["aboard"], ao["retaken"], ao["sailed"]),
                         (False, sorted(NAMES), sorted(NAMES), True))
        self.assertIsNone(w.r["all_off_check"])

    def test_the_hull_takes_all_five_back_ok_false_as_they_ride_it(self):
        """Follow-up 2 item 2 in a run (the reviewer's probe C, its surviving mutant p5): the hull takes everyone off it
        again 1 s after a leave; they are asked again while it is docked and still ride the ship they left: before, one
        deck_all_off ok true 2 s after the leave and nothing once they rode it; now deck_leave_still lines (retaken) and
        one ok false (aboard all five, retaken) as the dock stage counts them aboard, before that board line."""
        w, wd, aboard = self.twelve_ten(leave_off_s=1.0)
        self.assertEqual(w.phase, "arrived", w.why)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        rode = next(e for e in wd.events if e["event"] == "board" and e["t"] > dl["t"])
        self.assertEqual((ao["ok"], ao["aboard"], ao["retaken"], ao["sailed"]), (False, sorted(NAMES), sorted(NAMES), True))
        self.assertEqual((rode["walked_on"], rode["t"]), (sorted(NAMES), ao["t"]))
        self.assertIn("departs_in_sec", rode, "the ship still in sight near the pier (not the out-of-sight way)")
        self.assertLess(ao["seq"], rode["seq"])
        stills = [e for e in wd.events if e["event"] == "deck_leave_still"]
        self.assertTrue(stills and all(e["retaken"] == sorted(NAMES) for e in stills[1:]), stills)

    def out_of_sight(self, rest):
        """The dock stage after the last resort when the ship they left is out of sight (car None) with some (rest) or
        all five flagged aboard for long, the watch's own statuses 5 s old: -> (walker, world, now)."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        while not ((w.r or {}).get("kind") == "boat"):
            wd.advance()
            w.tick()
        now, r = wd.now, w.r
        on = [n for n in NAMES if not rest or n in UNDER]
        far = [6400.0, 1100.0, 0.0]                     # it sailed 300 yd off
        r.update(stage="dock", early_left={n: now - 20.0 for n in NAMES}, flags={n: (n in on, now - 10.0) for n in NAMES},
                 all_off=now - 20.0, all_off_check={"t": now - 20.0, "car": AUB_SHIP, "sail_t": None, "still": [],
                                                    "seen": {n: (False, now - 18.0) for n in NAMES}, "off": set(NAMES),
                                                    "line": {"members": sorted(UNDER)}})
        mem = {n: dict(copy.deepcopy(wd.m[n]), transport=n in on, status_age_s=5.0,
                       pos=list(far) if n in on else list(AUB_DOCK_LIVE)) for n in NAMES}
        for k in ("goal", "follow", "stuck", "land", "aboard"):
            for m in mem.values():
                m.pop(k, None)
        cars = {AUB_SHIP: {"id": AUB_SHIP, "type": "ship", "state": "moving", "pos": list(far)}}
        mp = mem["Owentank"]["pos"]
        w._dock_ship({"status_s": 1, "ts": now}, list(NAMES), mem, None, cars, mp, now, 0.0, 900.0)
        return w, wd, on

    def test_the_watch_s_ok_false_out_of_sight(self):
        """Follow-up 2 item 2 (the reviewer's surviving mutants p6 p7): the ship they left out of sight with Owenlight
        and Owenblade flagged aboard and the rest on the pier: the split stop, one deck_all_off ok false just before it
        (aboard: those two, from the dock stage's flags: the watch's own statuses are 5 s old); all five flagged aboard
        and the ship near the main: they ride it, ok false (aboard all five) before that board line."""
        w, wd, on = self.out_of_sight(rest=True)
        self.assertTrue(w.split)
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        stop = next(e for e in wd.events if e["event"] == "stop")
        self.assertEqual((ao["ok"], ao["aboard"], ao["retaken"], ao["sailed"]), (False, sorted(UNDER), sorted(UNDER), True))
        self.assertLess(ao["seq"], stop["seq"])
        self.assertIn("在船上，", stop["why"])
        w, wd, on = self.out_of_sight(rest=False)
        self.assertEqual(w.r["stage"], "ride")
        (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
        b = next(e for e in wd.events if e["event"] == "board" and e.get("walked_on"))
        self.assertEqual((ao["ok"], ao["aboard"], b["walked_on"]), (False, sorted(NAMES), sorted(NAMES)))
        self.assertNotIn("departs_in_sec", b, "the out-of-sight way")
        self.assertLess(ao["seq"], b["seq"])

    def beside(self, **over):
        """deck_walker with Owenblade in the water beside the docked ship (flag off, swimming, his breath draining, his
        status 0.5 s old) and the walk's last dry checkpoint known; -> (world, walker, mem, car, aboard, tick):
        tick(t, age, **his status) runs the deck check at t (sails_in 40 s at 1000)."""
        m = {"pos": [0.0, 26.0, 0.0], "transport": False, "swimming": True, "status_age_s": 0.5,
             "breath": {"remaining_sec": 40, "max_sec": 60, "state": "draining"}}
        m.update(over)
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": m})
        w.segments, w.seg_i = wd.segments, 1
        w.r.update(sent={}, dry={"at": [0.0, -200.0, 0.0], "t": 900.0}, car_type="ship")

        def tick(t, age=0.5, **st):
            wd.now = t
            mem["Owenblade"].update(status_age_s=age, **st)
            return w._deck_check({"status_s": 1, "ts": t}, mem, car, t, aboard, at_origin=True,
                                 sails_in=40.0 - (t - 1000.0))
        return wd, w, mem, car, aboard, tick

    def handoffs(self, wd):
        return [e for e in wd.events if e["event"] == "deck_handoff"]

    def test_the_handoff_after_two_failed_boards(self):
        """Follow-up 2 item 3 (review-small3-followup2-20261210 item 3, Supervisor msg_e1df68322981), _deck_check alone:
        Owenblade in the water beside the docked ship, his flag off, swimming, his breath draining: board at 1000, move
        at 1003, board at 1006; the fresh statuses read after each board still say he is not aboard (1001, 1007): at 1007
        he is handed to the guards: one move_to to the walk's last dry checkpoint in that tick, one deck_handoff line,
        then nothing (no fix, not under a fix: the last resort's trigger, _handed) while it is docked; back on its deck
        by himself: deck_ok, the mark goes."""
        wd, w, mem, car, aboard, tick = self.beside()
        self.assertEqual(tick(1000.0), ["Owenblade"])
        for t in (1001.0, 1003.0, 1006.0):
            self.assertEqual(tick(t), ["Owenblade"], t)
        self.assertEqual([(e["t"], e["how"]) for e in wd.events if e["event"] == "deck_fix"],
                         [(1000.0, "board"), (1003.0, "move"), (1006.0, "board")])
        self.assertEqual(self.handoffs(wd), [])
        n0 = len(wd.calls)
        self.assertEqual(tick(1007.0), [], "the guards' now")
        (h,) = self.handoffs(wd)
        self.assertEqual((h["member"], h["boards"], h["tries"], h["to"], h["moved"], h["sails_in"], h["then"],
                          h["left_s"], h["car"]),
                         ("Owenblade", 2, 3, [0.0, -200.0, 0.0], True, 33.0, "all_off", 40, AUB_SHIP))
        self.assertTrue({"swimming", "breath", "off"} <= set(h["why"]), h)
        self.assertEqual([(c[1], c[2], [c[3][k] for k in "xyz"]) for c in wd.calls[n0:]],
                         [("Owenblade", "move_to", [0.0, -200.0, 0.0])], "one move_to to the shore in that tick")
        n1 = len(wd.calls)
        for t in range(1008, 1016):
            self.assertEqual(tick(float(t)), [], t)
        self.assertEqual(wd.calls[n1:], [], "nothing to him from here")
        self.assertEqual(len(self.handoffs(wd)), 1)
        self.assertEqual((w._handed(car), w._wet("Owenblade")), (["Owenblade"], True))
        self.assertEqual(w._handed(dict(car, state="moving")), [], "only while it is docked")
        moving = dict(car, state="moving")                  # it sails without him: no "船上 X 在水下掉气" line for him
        w._deck_check({"status_s": 1, "ts": 1015.5}, mem, moving, 1015.5, aboard, at_origin=False, sails_in=None)
        self.assertEqual([e for e in wd.events if e["event"] == "deck_breath"], [])
        tick(1016.0, pos=[0.0, 6.0, 3.0], transport=True, swimming=False, breath=None)
        self.assertEqual([e["member"] for e in wd.events if e["event"] == "deck_ok"], ["Owenblade"])
        self.assertEqual((w._handed(car), w._wet("Owenblade")), ([], False))

    def test_the_handoff_s_count(self):
        """Follow-up 2 item 3's counter cases, as the review lists them: a status read before the board (late: the
        probe B2) or too old is no failed board; the breath not draining (swimming on the surface): board_transport
        goes on, no handoff; a fresh status after a board that says he is aboard clears the count; the move fix neither
        counts (a status after it saying not aboard) nor clears (one saying aboard); one aboard under the deck (swimming,
        draining) is never handed (his board is no fail: the last resort is his way)."""
        def first(**kw):
            """the board at 1000 judged at 1001 (or as kw says), the move at 1003, the board at 1006 -> tick."""
            wd, w, mem, car, aboard, tick = self.beside(**kw)
            for t in (1000.0, 1001.0, 1003.0, 1006.0):
                tick(t)
            return wd, w, tick
        wd, w, tick = first()
        tick(1007.0, age=2.0)                              # read at 1005: before the board at 1006
        self.assertEqual(self.handoffs(wd), [], "read before the board")
        tick(1008.0)
        self.assertEqual([e["t"] for e in self.handoffs(wd)], [1008.0], "the next one read after it")
        wd, w, tick = first()
        for t in range(1007, 1013):
            tick(float(t), age=2.5)
        self.assertEqual(self.handoffs(wd), [], "too old")
        self.assertEqual([e["t"] for e in wd.events if e["event"] == "deck_fix"][-2:], [1009.0, 1012.0], "fixes go on")
        recovering = {"remaining_sec": 50, "max_sec": 60, "state": "recovering"}
        wd, w, tick = first(breath=recovering)
        for t in range(1007, 1013):
            tick(float(t))
        self.assertEqual(self.handoffs(wd), [], "breathing")
        self.assertEqual([(e["t"], e["how"]) for e in wd.events if e["event"] == "deck_fix"][-2:],
                         [(1009.0, "move"), (1012.0, "board")])
        self.assertEqual(w.r["deck"]["Owenblade"]["miss"], 2, "the boards at 1000 and 1006 (1012's not judged yet)")
        tick(1013.0)
        self.assertEqual(w.r["deck"]["Owenblade"]["miss"], 3)
        tick(1014.0, transport=True, pos=[0.0, 6.0, -2.2], breath=dict(recovering, state="draining"))
        self.assertEqual(self.handoffs(wd), [], "three failed boards, then aboard under the deck: the last resort's way")
        wd, w, mem, car, aboard, tick = self.beside()    # aboard after a board clears one failed board
        for t in (1000.0, 1001.0, 1003.0, 1006.0):        # 1000 failed (1001)
            tick(t)
        tick(1007.0, transport=True)                     # the board at 1006 worked: cleared
        for t in (1009.0, 1012.0, 1013.0, 1015.0):        # 1012 failed (1013): one again
            tick(t, transport=False)
        self.assertEqual(self.handoffs(wd), [], "one failed board since")
        tick(1018.0)
        tick(1019.0)
        self.assertEqual([e["t"] for e in self.handoffs(wd)], [1019.0])
        wd, w, mem, car, aboard, tick = self.beside()    # the move's status: not aboard, no count
        for t in (1000.0, 1001.0, 1003.0):
            tick(t)
        tick(1004.0)
        tick(1005.0)
        self.assertEqual(self.handoffs(wd), [], "a move is no failed board")
        tick(1006.0)
        tick(1007.0)
        self.assertEqual([e["t"] for e in self.handoffs(wd)], [1007.0])
        wd, w, mem, car, aboard, tick = self.beside()    # the move's status: aboard, no clear
        for t in (1000.0, 1001.0, 1003.0):
            tick(t)
        tick(1004.0, transport=True)
        tick(1005.0, transport=False)
        tick(1006.0)
        tick(1007.0)
        self.assertEqual([e["t"] for e in self.handoffs(wd)], [1007.0], "a move clears nothing")
        wd, w, mem, car, aboard, tick = self.beside(transport=True, pos=[0.0, 6.0, -2.2])   # under the deck
        for t in range(1000, 1016):
            tick(float(t))
        self.assertEqual(self.handoffs(wd), [], "aboard: never")
        self.assertEqual(w.r["deck"]["Owenblade"].get("miss"), 0)

    def test_the_handoff_s_move_goes_once_the_backoff_lets_it(self):
        """Follow-up 2 item 3: the backoff holds Owenblade's calls in the handoff's tick: the line says moved false, the
        move_to to the shore goes on the next tick it is not held, once."""
        wd, w, mem, car, aboard, tick = self.beside()
        for t in (1000.0, 1001.0, 1003.0, 1006.0):
            tick(t)
        with mock.patch.object(Walker, "_held", lambda self_, n: n == "Owenblade"):
            tick(1007.0)
            tick(1008.0)
        (h,) = self.handoffs(wd)
        self.assertEqual((h["t"], h["moved"]), (1007.0, False))
        self.assertEqual([c for c in wd.calls if c[0] >= 1007.0], [], "held")
        for t in (1009.0, 1010.0, 1011.0, 1015.0):
            tick(t)
        self.assertEqual([(c[0], c[2], [c[3][k] for k in "xyz"]) for c in wd.calls if c[0] >= 1007.0],
                         [(1009.0, "move_to", [0.0, -200.0, 0.0])])

    def test_the_dock_stage_leaves_the_guards_one_alone(self):
        """Follow-up 2 item 3: Owenblade handed to the guards, still in the water (wet): the dock stage's board,
        approach, leave and gathering send him nothing (the others get theirs); a status too old, one read before the
        handoff or one saying he swims changes nothing; a fresh one read after it saying he does not swim: one
        deck_handoff_dry line, from then on he is treated as the others."""
        wd, w, mem, car, aboard = self.deck_walker({n: {"transport": False, "pos": [0.0, -100.0 - 3 * k, 0.0]}
                                                    for k, n in enumerate(NAMES)})
        w.segments, w.seg_i = wd.segments, 1
        w.r.update(car_type="ship", boarded=set(), sent={}, early_left={}, shaky=[], land=[0.0, -40.0, 0.0],
                   land_how="dry", flags={n: (False, 900.0) for n in NAMES},
                   handoff={"Owenblade": {"t": 999.0, "car": "old", "wet": True, "to": None, "moved": False}})
        mp = mem["Owentank"]["pos"]

        def sent_to(tool):
            got = sorted({c[1] for c in wd.calls if c[2] == tool})
            wd.calls.clear()
            return got
        others = sorted(n for n in NAMES if n != "Owenblade")
        w._board(list(NAMES), car, 1000.0)
        self.assertEqual(sent_to("board_transport"), others)
        w.r["boarded"], w.r["sent"] = set(), {}
        w._approach(list(NAMES), car, mem, 1000.0)
        self.assertEqual(sent_to("move_to"), others)
        w.r["sent"] = {}
        w._off_deck(list(NAMES), car, 1000.0)
        self.assertEqual(sent_to("leave_transport"), others)
        w.r.update(sent={}, early_left={n: 900.0 for n in NAMES})      # after the last resort's leave
        w._stay_on_land(list(NAMES), mem, car, mp, 1000.0)
        self.assertEqual(sent_to("move_to"), others, "the main walks to the dry point, the others gather there")
        v = {"status_s": 1, "ts": 1000.0}
        for t0, over in ((990.0, {"status_age_s": 2.5, "swimming": False}),      # too old
                         (999.0, {"status_age_s": 1.5, "swimming": False}),      # read before the handoff
                         (990.0, {"status_age_s": 0.5, "swimming": True})):      # swimming
            w.r["handoff"]["Owenblade"]["t"] = t0
            mem["Owenblade"].update(over)
            w._handoff_dry(v, list(NAMES), mem, 1000.0)
            self.assertTrue(w._wet("Owenblade"), (t0, over))
        w.r["handoff"]["Owenblade"]["t"] = 999.0
        mem["Owenblade"].update(status_age_s=0.5, swimming=False)
        w._handoff_dry(v, list(NAMES), mem, 1000.0)
        self.assertFalse(w._wet("Owenblade"))
        (dry,) = [e for e in wd.events if e["event"] == "deck_handoff_dry"]
        self.assertEqual((dry["member"], dry["after_s"]), ("Owenblade", 1.0))
        w.r.update(boarded=set(), sent={})
        w._board(list(NAMES), car, 1001.0)
        self.assertEqual(sent_to("board_transport"), sorted(NAMES))

    def test_the_last_resort_for_one_the_guards_have(self):
        """Follow-up 2 item 3, _last_resort alone: Owenblade handed to the guards on this ship counts as its trigger
        (why handoff): 10 s or less before it sails the other four leave_transport and get the move_to to the dry
        checkpoint, he gets neither; the lines say so; the wait "Owenblade 在船边水下上不了船（交给了守护），开船前其余的人下船".
        More than 10 s, the last resort spent this trip, the ship moving, or the handoff on another ship: nothing."""
        def case(sails_in=9.0, spent=False, state="docked", hcar=AUB_SHIP):
            wd, w, mem, car, aboard_ = self.deck_walker({})
            w.segments, w.seg_i = wd.segments, 1
            w.r.update(car_type="ship", early_left={}, sent={}, land=[0.0, -40.0, 0.0], on_t={}, deck={},
                       dry={"at": [0.0, -200.0, 0.0], "t": 900.0}, all_off=900.0 if spent else None,
                       handoff={"Owenblade": {"t": 990.0, "car": hcar, "wet": True, "to": [0.0, -200.0, 0.0],
                                              "moved": True}})
            got = w._last_resort({"status_s": 1}, list(NAMES), dict(car, state=state), 1000.0, sails_in)
            return got, wd, w
        got, wd, w = case()
        others = [n for n in NAMES if n != "Owenblade"]
        self.assertEqual(got, ["Owenblade"])
        self.assertEqual([c[1] for c in wd.calls if c[2] == "leave_transport"], others)
        self.assertEqual([c[1] for c in wd.calls if c[2] == "move_to"], others)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertEqual((dl["why"], dl["handoff"], dl["sent"] + (dl["failed"] or []), dl["moved"]),
                         ({"Owenblade": ["handoff"]}, ["Owenblade"], others, others), "(nobody aboard in this world)")
        self.assertEqual(w.r["all_off_check"]["line"]["handoff"], ["Owenblade"])
        self.assertEqual(w._leave_text(got), "Owenblade 在船边水下上不了船（交给了守护），开船前其余的人下船，等下一班")
        for kw in ({"sails_in": 10.5}, {"spent": True}, {"state": "moving"}, {"hcar": "another"}):
            got, wd, w = case(**kw)
            self.assertEqual((got, wd.calls), ([], []), kw)

    def handoff_run(self, mode, dock_s, spent=False):
        """BesideAub (the review's probe S with the breath): -> (walker, world, {tick: who is aboard}, sail time);
        spent: this trip's last resort already used (the review's test 2)."""
        wd = BesideAub(mode=mode, dock_s=float(dock_s))
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        aboard = {}

        def hook(x):
            aboard[x.now] = [n for n in NAMES if x.m[n]["aboard"]]
            if spent and (w.r or {}).get("kind") == "boat" and "all_off" not in w.r:
                w.r["all_off"] = -1.0
        wd.run(w, 1200, each=hook)
        b = next(e for e in wd.events if e["event"] == "board")
        sail = min(t for t in range(int(b["t"]), int(b["t"]) + 90) if wd.vehicle.view(t)["state"] == "moving")
        return w, wd, aboard, float(sail)

    def test_a_handoff_with_the_last_resort_spent_is_the_split_stop(self):
        """Follow-up 2 item 3, the review's test 2: Owenblade's board_transport puts him under the deck, the fix's move_to
        takes him off it into the water beside it, his board_transport there fails (error) or answers OK and does
        nothing (noop); his breath drains under the hull; this trip's last resort already used. After two failed boards
        he is handed to the guards: from then until it sails longmove sends him only the one move_to to the shore (no
        board_transport, leave_transport, follow); it sails with the other four, the split stop as before (its words)."""
        for mode in ("error", "noop"):
            for dock_s in (26, 60):
                label = (mode, dock_s)
                w, wd, aboard, sail = self.handoff_run(mode, dock_s, spent=True)
                self.assertEqual(w.phase, "stopped", label)
                self.assertTrue(w.split, label)
                self.assertEqual(w.why, "Owenblade 不在船上，队伍分开了（船上的人到了对岸要 leave_transport 下船）", label)
                (h,) = [e for e in wd.events if e["event"] == "deck_handoff"]
                self.assertEqual((h["boards"], h["then"], h["moved"]), (2, "split", True), label)
                calls = [(c[0], c[2]) for c in wd.calls if c[1] == "Owenblade" and c[0] >= h["t"]]
                self.assertEqual(calls, [(h["t"], "move_to")], label)
                self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [], label)
                self.assertEqual(aboard[sail], [n for n in NAMES if n != "Owenblade"], label)

    def test_a_handoff_takes_the_others_off_and_all_wait_for_the_next_ship(self):
        """Follow-up 2 item 3, the review's test 3 (Supervisor msg_e1df68322981: the others leave too while the ship is
        still docked and this trip's last resort was not used): handed 39 / 15 s before it sails, the other four leave in
        the last resort's time (10 s); handed within it (5 / 9 s), in that tick. Owenblade gets no leave_transport and no
        move_to there, nothing from the handoff until a fresh status says he is out of the water (deck_handoff_dry);
        then he gathers as usual; it sails with nobody aboard, the next ship takes all five, no split."""
        for mode in ("error", "noop"):
            for dock_s in (26, 30, 36, 60):
                label = (mode, dock_s)
                w, wd, aboard, sail = self.handoff_run(mode, dock_s)
                self.assertEqual(w.phase, "arrived", (label, w.why))
                self.assertFalse(w.split, label)
                (h,) = [e for e in wd.events if e["event"] == "deck_handoff"]
                (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
                self.assertEqual((h["then"], dl["members"], dl["why"], dl["handoff"]),
                                 ("all_off", ["Owenblade"], {"Owenblade": ["handoff"]}, ["Owenblade"]), label)
                self.assertEqual(dl["t"], h["t"] if h["sails_in"] <= 10.0 else sail - 10.0, label)
                self.assertEqual(dl["sent"], [n for n in NAMES if n != "Owenblade"], label)
                (dry,) = [e for e in wd.events if e["event"] == "deck_handoff_dry"]
                self.assertTrue(dry["t"] > h["t"], label)
                calls = [(c[0], c[2]) for c in wd.calls if c[1] == "Owenblade" and h["t"] <= c[0] < dry["t"]]
                self.assertEqual(calls, [(h["t"], "move_to")], (label, "nothing more until he is out of the water"))
                self.assertEqual(aboard[sail], [], (label, "it sailed with nobody aboard"))
                boards = [e for e in wd.events if e["event"] == "board"]
                self.assertEqual((len(boards), boards[1]["members"]), (2, sorted(NAMES)), label)
                self.assertGreater(boards[1]["t"], sail + 100, label)
                self.assertTrue(all(wd.low[n] > 40.0 for n in NAMES), (label, wd.low))

    # fix round 4 (review-small3-followup3-20261210, Supervisor msg_b375513bad02): the handoff ends once a fresh status
    # says he is aboard again (item 1), its held move_to goes from the dock stage too (item 2), the mark is for one stop
    # of the ship (item 3)
    def retake_run(self, dock_s, after_s, spent=False):
        """The reviewer's probe_retake / probe_retake_spent: BesideAub (board error); after_s after the deck_handoff,
        the ship still docked, the hull takes Owenblade back under its deck (UNDER_Z: swimming, his breath draining);
        spent: this trip's last resort used already. -> (walker, world, {tick: who is aboard}, the handoff's time, the
        time he was put back, the time it sails)."""
        wd = BesideAub(mode="error", dock_s=float(dock_s))
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        st, aboard = {"h": None, "put": None}, {}

        def hook(x):
            h = [e for e in x.events if e["event"] == "deck_handoff"]
            if h and st["h"] is None:
                st["h"] = h[0]["t"]
            car, m = x.vehicle.view(x.now), x.m["Owenblade"]
            if st["h"] is not None and st["put"] is None and x.now >= st["h"] + after_s and car["state"] == "docked" \
                    and d2(car["pos"], x.dock) < 60.0:
                st["put"] = x.now
                m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                m["deck_off"], m["left_deck"] = [0.0, 0.0, UNDER_Z], False
                m["pos"] = [car["pos"][k] + m["deck_off"][k] for k in range(3)]
            aboard[x.now] = [n for n in NAMES if x.m[n]["aboard"]]
            if spent and (w.r or {}).get("kind") == "boat" and "all_off" not in w.r:
                w.r["all_off"] = -1.0
        wd.run(w, 700, each=hook)
        self.assertIsNotNone(st["put"])
        sail = min(t for t in range(int(st["h"]), int(st["h"]) + 90) if wd.vehicle.view(t)["state"] == "moving")
        return w, wd, aboard, st["h"], st["put"], float(sail)

    def test_one_the_hull_takes_back_after_the_handoff_is_the_deck_check_s_again(self):
        """Fix round 4 item 1 (review-small3-followup3-20261210 item 1, the probe probe_retake, docked 60 s): handed at
        1111, the hull takes him back under the deck. 3 s later (the ride stage): the first fresh status read after the
        handoff that says he is aboard ends it (one deck_handoff_back), the deck check fixes him again in that tick;
        26 s later (after the last resort's leave at 1140, the dock stage): the same there, and the dock stage's
        leave_transport goes to him too. Both times it sails with nobody aboard and the next ship takes all five
        (before: the split stop, Owenblade alone aboard, nothing sent to him)."""
        for after_s, stage in ((3.0, "ride"), (26.0, "dock")):
            w, wd, aboard, h, put, sail = self.retake_run(60, after_s)
            label = (after_s, w.why)
            self.assertEqual(aboard[sail], [], (label, "it sailed with nobody aboard"))
            self.assertEqual((w.phase, w.split), ("arrived", False), label)
            (back,) = [e for e in wd.events if e["event"] == "deck_handoff_back"]
            self.assertEqual((back["member"], back["stage"], back["car"], back["wet"]),
                             ("Owenblade", stage, AUB_SHIP, True), label)
            self.assertTrue(put < back["t"] < sail, (label, back))
            if stage == "ride":
                self.assertEqual([e["t"] for e in self.fixes(wd, "Owenblade") if e["t"] >= back["t"]][:1],
                                 [back["t"]], (label, "the fix again in that tick"))
            else:
                (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
                self.assertLess(dl["t"], back["t"], label)
                leaves = [c[0] for c in wd.sent("leave_transport", "Owenblade") if back["t"] <= c[0] < sail]
                self.assertEqual(len(leaves), 1, (label, "the dock stage's leave"))
                self.assertTrue(any("Owenblade" in e["members"] for e in wd.events
                                    if e["event"] == "off_deck" and e["t"] == leaves[0]), label)
            boards = [e for e in wd.events if e["event"] == "board"]
            self.assertEqual(boards[-1]["members"], sorted(NAMES), label)
            self.assertGreater(boards[-1]["t"], sail, label)
            self.assertTrue(all(wd.low[n] > 40.0 for n in NAMES), (label, wd.low))

    def test_one_the_hull_takes_back_with_the_last_resort_spent_gets_the_fix_and_deck_breath(self):
        """Fix round 4 item 1, the probe probe_retake_spent (this trip's last resort used): docked 30 s, put back under
        the deck 3 s after the handoff: the handoff ends at his first fresh status aboard, he gets a board_transport fix
        in that tick (no time for a move), rides under the deck and gets the one deck_breath line a ride (before: no
        fix, no line). Docked 60 s: the fixes go on after the end (the move takes him off the deck again, BesideAub's
        hull never takes him again there, two failed boards: handed again, the split stop as for any handoff with the
        last resort spent); his breath never runs low (before: five rode, his breath went to 0)."""
        w, wd, aboard, h, put, sail = self.retake_run(30, 3.0, spent=True)
        self.assertEqual([e["how"] for e in self.fixes(wd, "Owenblade") if e["t"] > put], ["board"])
        self.assertEqual(aboard[sail], list(NAMES))
        (db,) = [e for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual((db["member"], db["car"]), ("Owenblade", AUB_SHIP))
        self.assertGreaterEqual(db["t"], sail)
        self.assertEqual(w.phase, "arrived", w.why)
        (back,) = [e for e in wd.events if e["event"] == "deck_handoff_back"]
        self.assertEqual([(e["t"], e["how"]) for e in self.fixes(wd, "Owenblade") if e["t"] >= back["t"]],
                         [(back["t"], "board")])
        w, wd, aboard, h, put, sail = self.retake_run(60, 3.0, spent=True)
        self.assertGreater(wd.low["Owenblade"], 40.0)
        (back,) = [e for e in wd.events if e["event"] == "deck_handoff_back"]
        self.assertEqual([e["t"] for e in self.fixes(wd, "Owenblade") if e["t"] >= back["t"]][:1], [back["t"]])
        self.assertEqual(len([e for e in wd.events if e["event"] == "deck_handoff"]), 2, "handed again")
        self.assertEqual(w.why, "Owenblade 不在船上，队伍分开了（船上的人到了对岸要 leave_transport 下船）")

    def test_the_handoff_s_move_held_in_the_last_resort_s_tick_goes_from_the_dock_stage(self):
        """Fix round 4 item 2 (review-small3-followup3-20261210 item 2, the probe probe_held): docked 30 s, the backoff
        holds Owenblade's calls 1110-1112; handed at 1111 (9 s before it sails, in the last resort's time) with the
        move_to held, the last resort in that tick takes the party to the dock stage, where the deck check no longer
        runs: the dock stage sends the move_to once the hold ends, once; he gets out of the water, it sails with
        nobody aboard, the next one takes all five (before: never sent, the hull took him as it sailed, the split
        stop)."""
        wd = BesideAub(mode="error", dock_s=30.0)
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        real, aboard = Walker._held, {}

        def held(self_, n):
            return (n == "Owenblade" and 1110.0 <= wd.now <= 1112.0) or real(self_, n)

        def hook(x):
            aboard[x.now] = [n for n in NAMES if x.m[n]["aboard"]]
        with mock.patch.object(Walker, "_held", held):
            wd.run(w, 900, each=hook)
        (h,) = [e for e in wd.events if e["event"] == "deck_handoff"]
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertEqual((h["t"], h["moved"], h["then"], dl["t"]), (1111.0, False, "all_off", 1111.0))
        self.assertEqual(aboard[1120.0], [])
        self.assertEqual((w.phase, w.split), ("arrived", False), w.why)
        self.assertEqual([e["members"] for e in wd.events if e["event"] == "board"][-1], sorted(NAMES))
        (dry,) = [e for e in wd.events if e["event"] == "deck_handoff_dry"]
        calls = [(c[0], c[2], [round(c[3][k], 1) for k in "xyz"]) for c in wd.calls
                 if c[1] == "Owenblade" and h["t"] <= c[0] < dry["t"]]
        self.assertEqual(calls, [(1113.0, "move_to", h["to"])], "once, from the dock stage")

    def test_the_mark_is_for_the_stop_it_was_made_at(self):
        """Fix round 4 item 3 (review-small3-followup3-20261210 item 3, the probe probe_mark): handed at the ship's stop
        at 1111 (the last resort's leave, out of the water at 1113); once the ship sails (1120) the mark's ship goes
        (one deck_handoff_end, wet false by then). The same ship docks again and takes all five; his first board puts
        him under the deck, its board and move fixes are refused, this trip's last resort is used: the deck check
        fixes him there, the wait never says 交给了守护, he is not _handed, and he gets the deck_breath line once it
        sails (before: no fix, no line, the stale mark's wait text for the whole stop)."""
        wd = BesideAub(mode="error", dock_s=30.0)
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        st = {"armed": False, "t2": None, "texts": [], "handed": []}

        def hook(x):
            if not st["armed"] and [e for e in x.events if e["event"] == "deck_handoff"]:
                st["armed"] = True                         # his next board_transport that works: under the deck
                x.boarded_once.discard("Owenblade")
                x.first_board_under = {"Owenblade"}
            if st["t2"] is None and len([e for e in x.events if e["event"] == "board"]) == 2:
                st["t2"] = x.now                           # the second stop: the fixes are refused there
                x.move_walks_off, x.refuse_move = 0.0, True
            if st["t2"] is not None:
                st["texts"].append(w.wait[1] if w.wait else "")
                if w.r and w.r.get("kind") == "boat" and w._handed(x.vehicle.view(x.now)):
                    st["handed"].append(x.now)
        wd.run(w, 1200, each=hook)
        t2 = st["t2"]
        self.assertEqual(wd.vehicle.view(t2)["state"], "docked")
        self.assertEqual(st["handed"], [])
        self.assertFalse([s for s in st["texts"] if "守护" in s], "no 交给了守护 at the next stop")
        fx = [e for e in self.fixes(wd, "Owenblade") if e["t"] > t2]
        self.assertGreaterEqual(len(fx), 3)
        self.assertEqual(fx[0]["how"], "board")
        sail2 = min(t for t in range(int(t2), int(t2) + 90) if wd.vehicle.view(t)["state"] == "moving")
        self.assertTrue(all(e["t"] < sail2 for e in fx))
        (db,) = [e for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual(db["member"], "Owenblade")
        self.assertGreaterEqual(db["t"], sail2)
        self.assertEqual(w.phase, "arrived", w.why)
        (h,) = [e for e in wd.events if e["event"] == "deck_handoff"]
        (end,) = [e for e in wd.events if e["event"] == "deck_handoff_end"]
        self.assertEqual((end["member"], end["t"], end["car"], end["wet"]), ("Owenblade", 1120.0, AUB_SHIP, False))
        self.assertGreater(t2, end["t"] + 100)

    def test_the_handoff_ends_by_a_fresh_status_read_after_it_saying_aboard(self):
        """Fix round 4 item 1, _deck_check and _handoff_dry alone: after the handoff (1007) a status saying he is
        aboard that is too old (status_s + 1 s with the view's age) or read before the handoff, or a fresh one saying
        he is not aboard, changes nothing; the first fresh one read after it saying aboard (under the deck) ends it:
        one deck_handoff_back, not _handed, not wet, the fix this tick; the count of failed boards starts over (back in
        the water at once: no second handoff on the next status). The dock stage (_handoff_dry) the same."""
        wd, w, mem, car, aboard, tick = self.beside()
        for t in (1000.0, 1001.0, 1003.0, 1006.0, 1007.0):
            tick(t)
        self.assertEqual(w._handed(car), ["Owenblade"])
        under = {"transport": True, "pos": [0.0, 6.0, -2.2]}
        self.assertEqual(tick(1008.0, age=2.5, **under), [], "too old")
        self.assertEqual(tick(1008.5, age=1.6, **under), [], "read before the handoff")
        self.assertEqual(tick(1009.0, transport=False, pos=[0.0, 26.0, 0.0]), [], "not aboard")
        self.assertEqual([e for e in wd.events if e["event"] == "deck_handoff_back"], [])
        n0 = len(wd.calls)
        self.assertEqual(tick(1010.0, **under), ["Owenblade"])
        (back,) = [e for e in wd.events if e["event"] == "deck_handoff_back"]
        self.assertEqual((back["t"], back["member"], back["after_s"], back["wet"]), (1010.0, "Owenblade", 3.0, True))
        self.assertEqual((w._handed(car), w._wet("Owenblade")), ([], False))
        self.assertEqual([(e["t"], e["how"]) for e in self.fixes(wd, "Owenblade")][-1], (1010.0, "move"))
        self.assertEqual([c[2] for c in wd.calls[n0:]], ["move_to"])
        for t in (1011.0, 1012.0):
            tick(t, transport=False, pos=[0.0, 26.0, 0.0])
        self.assertEqual(len([e for e in wd.events if e["event"] == "deck_handoff"]), 1, "the count starts over")
        v = {"status_s": 1, "ts": 1000.0}
        for over, view_age, ends in (({"transport": True, "status_age_s": 2.5}, 0.0, False),     # too old
                                     ({"transport": True, "status_age_s": 0.5}, 1.6, False),     # with the view's
                                     ({"transport": True, "status_age_s": 1.5}, 0.0, False),     # read before
                                     ({"transport": False, "status_age_s": 0.5}, 0.0, False),    # not aboard
                                     ({"transport": True, "status_age_s": 0.5}, 0.0, True)):
            wd, w, mem, car, aboard_ = self.deck_walker({"Owenblade": dict(over, swimming=True)})
            w.r.update(stage="dock", handoff={"Owenblade": {"t": 999.0, "car": AUB_SHIP, "stop": (AUB_SHIP, None),
                                                            "wet": True, "to": None, "moved": False}})
            w.view_age_s = view_age
            w._handoff_dry(v, list(NAMES), mem, 1000.0)
            backs = [e for e in wd.events if e["event"] == "deck_handoff_back"]
            self.assertEqual(("Owenblade" not in w.r["handoff"], len(backs), w._wet("Owenblade")),
                             (ends, int(ends), not ends), (over, view_age))
            if ends:
                self.assertEqual((backs[0]["stage"], backs[0]["after_s"]), ("dock", 1.0))

    def test_the_stops_of_a_ship_and_the_end_of_a_mark(self):
        """Fix round 4 item 3, _ship_stops alone (settle 4 s): docked readings in a row are one stop, one more than
        settle s after the last docked one the next (out of sight, moving, or docked again after a pause). A mark keeps
        its ship while that stop lasts (out of sight up to settle s too); it moves, it is out of sight longer, or a
        later stop: the ship goes (one deck_handoff_end), wet and the stop stay."""
        def ship(state):
            return {AUB_SHIP: {"id": AUB_SHIP, "type": "ship", "state": state, "pos": [0.0, 0.0, 0.0]}}
        v = {"status_s": 1}
        wd, w, mem, car, aboard = self.deck_walker({})
        self.assertEqual(w._stop_of(AUB_SHIP), (AUB_SHIP, None))
        for t, cars, n in ((1000.0, ship("docked"), 1), (1003.0, ship("docked"), 1), (1006.0, {}, 1),
                           (1007.5, ship("docked"), 2), (1008.0, ship("moving"), 2), (1100.0, ship("docked"), 3),
                           (1104.0, ship("docked"), 3)):
            w._ship_stops(v, cars, t)
            self.assertEqual(w._stop_of(AUB_SHIP), (AUB_SHIP, n), t)

        def case(*ticks):
            """a mark made at 1000 (the stop then); ticks (t, cars) -> (its ship, its deck_handoff_end lines)"""
            wd, w, mem, car, aboard = self.deck_walker({})
            w._ship_stops(v, ship("docked"), 1000.0)
            w.r["handoff"] = {"Owenblade": {"t": 1000.0, "car": AUB_SHIP, "stop": w._stop_of(AUB_SHIP), "wet": True,
                                            "to": None, "moved": True}}
            for t, cars in ticks:
                w._ship_stops(v, cars, t)
            mark = w.r["handoff"]["Owenblade"]
            self.assertEqual((mark["wet"], mark["stop"]), (True, (AUB_SHIP, 1)))
            return mark["car"], [e for e in wd.events if e["event"] == "deck_handoff_end"], w
        got, ends, w = case((1001.0, ship("docked")), (1004.0, {}), (1005.0, ship("docked")))
        self.assertEqual((got, ends), (AUB_SHIP, []), "the stop goes on (out of sight 4 s)")
        self.assertEqual(w._handed(dict(car, state="docked")), ["Owenblade"])
        for ticks, why in ((((1001.0, ship("moving")),), "it moves"), (((1004.5, {}),), "out of sight 4.5 s"),
                           (((1001.0, {}), (1100.0, ship("docked"))), "docked again after a pause")):
            got, ends, w = case(*ticks)
            self.assertEqual((got, [(e["member"], e["car"], e["wet"]) for e in ends]),
                             (None, [("Owenblade", AUB_SHIP, True)]), why)
            self.assertEqual((w._handed(dict(car, state="docked")), w._wet("Owenblade")), ([], True), why)

    def test_deck_breath_for_a_handed_one_aboard_or_from_another_stop(self):
        """Deviation b (Supervisor msg_314d55adc34e) narrowed by fix round 4 items 1 and 3: once it sails, no deck_breath
        line only for one handed off at this stop whose status says he is not aboard; one handed off here who is
        aboard (the hull took him back just before it sailed: swimming under the deck), or one handed off at an
        earlier stop of the ship, gets it."""
        def case(transport, later_stop=False):
            wd, w, mem, car, aboard, tick = self.beside()
            for t in (1000.0, 1001.0, 1003.0, 1006.0, 1007.0):
                tick(t)
            self.assertEqual(w._handed(car), ["Owenblade"])
            if later_stop:
                w.r["stops"] = {AUB_SHIP: {"n": 2, "t": 1015.0}}
            mem["Owenblade"].update(transport=transport, status_age_s=0.5,
                                    pos=[0.0, 6.0, -2.2] if transport else [0.0, 26.0, 0.0])
            w._deck_check({"status_s": 1, "ts": 1015.5}, mem, dict(car, state="moving"), 1015.5, aboard,
                          at_origin=False, sails_in=None)
            return [e["member"] for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual(case(False), [], "handed off here, not aboard")
        self.assertEqual(case(True), ["Owenblade"], "aboard")
        self.assertEqual(case(False, later_stop=True), ["Owenblade"], "handed off at another stop")

    def test_the_last_resort_s_bookkeeping(self):
        """review-small3-followup-20261210's surviving mutants (extra fix round item 5): q8 all five's last moves went
        1 s before (gathering): the move_to to the dry checkpoint still goes to all five in the leave's tick; q2 all
        five marked as just told to leave (early_left: their flags count again settle s later, no second leave a tick
        later); q9 the wait's clock starts again at the leave."""
        wd, w, mem, car, aboard = self.deck_walker({})
        w.segments, w.seg_i = wd.segments, 1
        now = 1000.0
        w.r.update(car_type="ship", early_left={}, sent={n: now - 1.0 for n in NAMES}, land=[0.0, -40.0, 0.0],
                   dry={"at": [0.0, -200.0, 0.0], "t": 900.0}, all_off=None, on_t={}, t0=800.0,
                   deck={"Owenblade": {"since": 990.0, "t": -math.inf, "tries": 1, "why": ["swimming"], "seen": now,
                                       "aboard": True, "age": 1.0, "read_t": now - 1.0}})
        self.assertEqual(w._last_resort({"status_s": 1}, list(NAMES), car, now, 9.0), ["Owenblade"])
        moves = [c for c in wd.calls if c[2] == "move_to"]
        self.assertEqual([c[1] for c in moves], list(NAMES), "q8: in the leave's tick")
        self.assertTrue(all([c[3][k] for k in "xyz"] == [0.0, -200.0, 0.0] for c in moves))
        self.assertEqual(w.r["early_left"], {n: now for n in NAMES}, "q2")
        self.assertEqual((w.r["stage"], w.r["t0"]), ("dock", now), "q9")

    def test_after_the_last_resort_the_wait_may_last_boat_wait_max_s_again(self):
        """q9 in a run: boat_wait_max_s 200; on 12-10's ship they boarded at 1090, left it at 1141, the next one docks
        at 1330 (240 s after the board, 189 s after the leave): they wait for it and board it, no stop."""
        w, wd, aboard = self.twelve_ten(over={"boat_wait_max_s": 200.0})
        self.assertEqual(w.phase, "arrived", w.why)
        boards = [e["t"] for e in wd.events if e["event"] == "board"]
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertEqual(len(boards), 2)
        self.assertGreater(boards[1] - boards[0], 200.0, "longer than boat_wait_max_s after the first board")
        self.assertLess(boards[1] - dl["t"], 230.0)

    def test_a_second_docking_of_the_same_ship_starts_its_carried_window_again(self):
        """review-small3-followup-20261210 q4 (extra fix round item 5): the same ship docks here a second time after a
        round trip, coming in over Owenlight; Owenblade's flag shows 2 s after its second first docked reading: carried
        too (that docking's first reading, not the one of its first stop)."""
        wd, w, mem, car, aboard = self.deck_walker({})
        w.r = {}
        flags, moving = {}, dict(car, state="moving")

        def tick(now, car_, flagged):
            for n in list(flags):
                if n not in flagged:
                    flags.pop(n)
            for n in flagged:
                flags.setdefault(n, (True, now))
            return w._carried(car_, car_["state"] == "docked", flagged, flags, 4.0, now)
        self.assertEqual(tick(1000.0, moving, ["Owentank"]), ["Owentank"])
        tick(1001.0, car, ["Owentank"])
        tick(1010.0, car, ["Owentank"])
        tick(1100.0, moving, [])                      # it sails, nobody aboard
        self.assertEqual(w.r["carried"], {})
        self.assertEqual(tick(1200.0, moving, ["Owenlight"]), ["Owenlight"])   # back, over Owenlight
        tick(1201.0, car, ["Owenlight"])
        self.assertEqual(w.r["dock_from"][AUB_SHIP], 1201.0, "its first docked reading of this stop")
        tick(1203.0, car, ["Owenlight", "Owenblade"])
        self.assertEqual(sorted(w.r["carried"]), ["Owenblade", "Owenlight"])
        for t in range(1204, 1210):
            tick(float(t), car, ["Owenlight", "Owenblade"])
        tick(1210.0, car, ["Owenlight", "Owenblade", "Owenheal"])
        self.assertNotIn("Owenheal", w.r["carried"], "more than settle s after it docked: walked on")

    def test_the_last_resort_once_a_trip(self):
        """The next ship's board_transport puts Owenblade under its deck again and nothing fixes it: no second leave
        (once a trip, no loop), they ride, his deck_breath line says so."""
        st = {"t": None}

        def again(x):
            if st["t"] is None and [e for e in x.events if e["event"] == "deck_leave"]:
                st["t"], x.first_board_under = x.now, {"Owenblade"}
        w, wd, aboard = self.twelve_ten(each=again)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        self.assertEqual(len([e for e in wd.events if e["event"] == "deck_leave"]), 1)
        keys = [e for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual([e["member"] for e in keys], ["Owenblade"])
        self.assertGreater(keys[0]["t"], st["t"] + 100)
        self.assertEqual(len([e for e in wd.events if e["event"] == "board"]), 2)

    def test_the_last_resort_leaves_at_once_in_the_backoff(self):
        """The leave goes through deps.call_now like every leave (Supervisor msg_52ca00475b5e): with all five's last
        calls just out (the collector backing off, 3 s apart), all five leave in the last resort's tick, none waits."""
        st = {"bo": None}

        def poke(x):
            dock = x.vehicle.view(x.now)
            if dock["state"] == "docked" and dock.get("departs_in_sec") == 11.0 and d2(dock["pos"], AUB_DOCK_LIVE) < 1.0:
                st["bo"]["last"].update({n: x.now for n in NAMES})

        def setup(wd):
            st["bo"] = backing_off(wd, period=0, now=True)
        w, wd, aboard = self.twelve_ten(each=poke, setup=setup)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split, w.why)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        now = [(t, n) for t, n, tool in st["bo"]["now"] if tool == "leave_transport" and t == dl["t"]]
        self.assertEqual(sorted(n for _, n in now), sorted(NAMES), "all five through call_now, in its tick")
        self.assertEqual([b for b in st["bo"]["blocked"] if b[2] == "leave_transport"], [])

    def test_the_last_resort_also_from_the_board_stage(self):
        """Owenlight stands 30 yd off the docked ship (beyond its hull, within board reach) and his board_transport is
        refused: the four it carried count by their flags and the board stage goes on for him; within 10 s of it
        sailing Owenblade is still under the deck: all five leave from the board stage too (before: the board stage's
        split once it sailed without Owenlight). Then he can move and board again, and all five take the next ship."""
        st = {"left": None}

        def apart(x):
            m, car = x.m["Owenlight"], x.vehicle.view(x.now)
            if st["left"] is None and [e for e in x.events if e["event"] == "deck_leave"]:
                st["left"], x.no_board, m["stuck"] = x.now, set(), False
            if st["left"] is None and not m["aboard"] and d2(car["pos"], AUB_DOCK_LIVE) < 100.0:   # as it comes in
                m["pos"], m["goal"], m["follow"] = [AUB_DOCK_LIVE[0], AUB_DOCK_LIVE[1] - 30.0, 0.0], None, None
                m["stuck"] = True
        w, wd, aboard = self.twelve_ten(each=apart, no_board={"Owenlight"})
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        b = next(e for e in wd.events if e["event"] == "board")
        self.assertEqual((b["failed"], b["carried"]), (list(NAMES), sorted(n for n in NAMES if n != "Owenlight")))
        stage = [e for e in wd.events if e["event"] == "board" and b["t"] < e["t"] < dl["t"] and e["failed"] == ["Owenlight"]]
        self.assertTrue(stage, "the board stage's tries for him")
        self.assertTrue(8.0 <= dl["sails_in"] <= 10.0, dl)
        self.assertEqual(dl["members"], ["Owenblade"])
        self.assertIn("Owenlight", dl["failed"] or [], "he was not aboard: his leave_transport fails")
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        self.assertEqual(aboard[float(sail)], [])

    def test_the_last_resort_s_conditions(self):
        """_last_resort alone: docked where they boarded, 10 s or less before it sails, or less than a fix needs
        (DECK_FIX_S + settle + 2: 13 s with status_s 3); someone judged this tick under the deck (extra fix round item
        1, Supervisor msg_2269fa712ca3): his status of this tick fresh (at most status_s + 1 s old) and read after his
        last fix and his board_transport, aboard, swimming or his breath draining; low alone or off the deck never;
        his last fix at least 1 + status_s s old; once a trip; no departs_in_sec: never."""
        def case(sails_in, why=("swimming", "breath", "low"), tried=None, status_s=1, seen=True, spent=False,
                 age=1.0, read=1.0, aboard=True, on_t=None):
            wd, w, mem, car, aboard_ = self.deck_walker({})
            w.segments, w.seg_i = wd.segments, 1
            now = 1000.0
            w.r.update(car_type="ship", early_left={}, sent={}, land=[0.0, -40.0, 0.0], dry=None,
                       all_off=900.0 if spent else None, on_t={} if on_t is None else {"Owenblade": now - on_t},
                       deck={"Owenblade": {"since": 990.0, "t": -math.inf if tried is None else now - tried, "tries": 1,
                                           "why": list(why), "seen": now if seen else now - 1, "aboard": aboard,
                                           "age": age, "read_t": None if read is None else now - read}})
            got = w._last_resort({"status_s": status_s}, list(NAMES), car, now, sails_in)
            return got, wd
        self.assertEqual(case(10.0)[0], ["Owenblade"])
        got, wd = case(10.0)
        self.assertEqual(sorted(c[1] for c in wd.calls if c[2] == "leave_transport"), sorted(NAMES))
        self.assertEqual(case(10.5)[0], [])
        self.assertEqual(case(12.5, status_s=3)[0], ["Owenblade"], "13 s for a fix at status_s 3")
        self.assertEqual(case(13.0, status_s=3)[0], [])
        self.assertEqual(case(5.0, why=("low",))[0], [], "low alone: a lower deck level, breathing")
        self.assertEqual(case(5.0, why=("off",))[0], [], "off the deck only")
        self.assertEqual(case(5.0, why=("off", "swimming"), aboard=False)[0], [], "in the water beside it")
        self.assertEqual(case(5.0, why=("swimming",))[0], ["Owenblade"])
        self.assertEqual(case(5.0, why=("breath",))[0], ["Owenblade"])
        self.assertEqual(case(5.0, why=("breath", "low"))[0], ["Owenblade"])
        self.assertEqual(case(5.0, age=2.0)[0], ["Owenblade"], "status_s + 1 s old")
        self.assertEqual(case(5.0, age=2.1)[0], [], "an older snapshot")
        self.assertEqual(case(5.0, age=4.0, status_s=3)[0], ["Owenblade"])
        self.assertEqual(case(5.0, age=None, read=None)[0], [], "no status read")
        self.assertEqual(case(5.0, tried=3.0, read=2.0)[0], ["Owenblade"], "read after his last fix")
        self.assertEqual(case(5.0, tried=3.0, read=3.0)[0], [], "read as his last fix went")
        self.assertEqual(case(5.0, tried=3.0, read=4.0, age=1.0)[0], [], "read before his last fix")
        self.assertEqual(case(5.0, on_t=2.0, read=3.0)[0], [], "read before his board_transport")
        self.assertEqual(case(5.0, on_t=2.0, read=1.0)[0], ["Owenblade"])
        self.assertEqual(case(5.0, tried=1.0, read=0.5)[0], [], "his last fix 1 s ago: its effect cannot show yet")
        self.assertEqual(case(5.0, tried=2.0)[0], ["Owenblade"])
        self.assertEqual(case(5.0, tried=3.0, status_s=3, read=0.5)[0], [], "4 s at status_s 3")
        self.assertEqual(case(5.0, seen=False)[0], [], "not judged this tick")
        self.assertEqual(case(5.0, spent=True)[0], [], "once a trip")
        self.assertEqual(case(None)[0], [], "when it sails is not known")

    def test_an_old_snapshot_does_not_take_them_off(self):
        """Extra fix round item 1 (Supervisor msg_2269fa712ca3): with 5 s left, Owenblade's status still says he swims
        under the deck, his breath draining, but it was read 5 s ago (fresh enough for the deck check's 10 s, not for
        the last resort) or before his last fix: no leave, no fix sent to him in the last resort's time either; a
        status of this tick read after it: all five leave; one 2 yd below the main breathing: no leave, his
        board_transport goes on."""
        under = {"pos": [0.0, 6.0, -2.2], "swimming": True,
                 "breath": {"remaining_sec": 30, "max_sec": 60, "state": "draining"}}

        def run(over, fixed_s=None, view_age=0.0):
            wd, w, mem, car, aboard = self.deck_walker({"Owenblade": dict(under, **over)})
            w.segments, w.seg_i, w.view_age_s = wd.segments, 1, view_age
            w.r.update(car_type="ship", early_left={}, sent={}, land=[0.0, -40.0, 0.0], dry=None, all_off=None)
            if fixed_s is not None:
                w.r["deck"]["Owenblade"] = {"since": 990.0, "t": 1000.0 - fixed_s, "tries": 1}
            v = {"status_s": 1, "ts": 1000.0 - view_age}
            fixing = w._deck_check(v, mem, car, 1000.0, aboard, at_origin=True, sails_in=5.0)
            self.state = w.r["deck"].get("Owenblade")
            return fixing, w._last_resort(v, list(NAMES), car, 1000.0, 5.0), wd
        fixing, got, wd = run({"status_age_s": 5.0})
        self.assertEqual((fixing, got), (["Owenblade"], []), "5 s old")
        self.assertEqual(wd.calls, [], "no leave, no fix")
        self.assertEqual({k: self.state[k] for k in ("read_t", "age", "aboard")},
                         {"read_t": 995.0, "age": 5.0, "aboard": True}, "when his status was read")
        fixing, got, wd = run({"status_age_s": 1.0}, view_age=1.5)
        self.assertEqual((fixing, got), (["Owenblade"], []), "1 s old in a view 1.5 s old")
        self.assertEqual((self.state["read_t"], self.state["age"]), (997.5, 2.5))
        fixing, got, wd = run({"status_age_s": 4.0}, fixed_s=3.0)
        self.assertEqual(got, [], "read 4 s ago, his fix 3 s ago")
        self.assertEqual(wd.calls, [])
        fixing, got, wd = run({"status_age_s": 0.5}, fixed_s=3.0)
        self.assertEqual(got, ["Owenblade"], "read after it")
        self.assertEqual(sorted(c[1] for c in wd.calls if c[2] == "leave_transport"), sorted(NAMES))
        fixing, got, wd = run({"pos": [0.0, 6.0, 1.0], "swimming": False, "breath": None})
        self.assertEqual((fixing, got), (["Owenblade"], []), "2 yd below, breathing")
        self.assertEqual([(c[1], c[2]) for c in wd.calls], [("Owenblade", "board_transport")])
        fixing, got, wd = run({"pos": [0.0, 26.0, 2.0], "transport": False, "breath": None}, fixed_s=3.0)
        self.assertEqual((fixing, got, self.state["why"]), (["Owenblade"], [], ["swimming", "off"]),
                         "a fix's move took him off the deck: in the water beside it")
        self.assertEqual([(c[1], c[2]) for c in wd.calls], [("Owenblade", "board_transport")], "back on it")

    def test_a_lower_deck_level_breathing_never_takes_them_off(self):
        """Extra fix round item 1 (review-small3-followup-20261210 item 1, its probe LowDeck): board_transport and the
        hull always put Owenblade on a deck level 2 yd below the main, breathing; docked 26-36 s, a move_to on deck
        takes him off it for 4 / 8 s, and a 60 s stop (23 runs, all 23 left the ship before, 16 for low alone): no
        leave, no split, all arrive; the 60 s stop arrives as the five on one deck level would."""
        runs = [(dock_s, x) for dock_s in range(26, 37) for x in (4.0, 8.0)] + [(60, 0.0)]
        for dock_s, x in runs:
            wd = LowDeck(dock_s=float(dock_s))
            wd.keep_departs, wd.move_walks_off = True, x
            w = walker(wd)
            self.assertTrue(w.start("0:6240,1800,0")["ok"])
            wd.run(w, 1200)
            label = (dock_s, x)
            self.assertEqual(w.phase, "arrived", (label, w.why))
            self.assertFalse(w.split, label)
            self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [], label)
            self.assertTrue(all(wd.low[n] == 60.0 for n in NAMES), (label, wd.low))
            if dock_s == 60:
                end = next(e for e in wd.events if e["event"] == "end")
                wd2 = AubWorld(dock_s=60.0)
                wd2.keep_departs = True
                w2 = walker(wd2)
                w2.start("0:6240,1800,0")
                wd2.run(w2, 1200)
                self.assertEqual(end["t"], next(e for e in wd2.events if e["event"] == "end")["t"], "the first ship")

    def test_low_alone_aboard_breathing_gets_two_fixes_then_none(self):
        """wow commander 2026-12-13 msg_081f0a7b4bc3 (14:01 Menethil: three 1.6 yd below the main, 17 fixes each until it
        sailed): Owenblade on the lower deck level (LowDeck), his flag on, breathing: DECK_LOW_FIX_MAX (2) deck_fix
        lines, one deck_low_capped, no more board_transport / move_to to him while docked; no leave, all arrive."""
        from longmove.engine import DECK_LOW_FIX_MAX
        wd = LowDeck(dock_s=60.0)
        wd.low_dz = 1.6                                       # 14:01 Menethil: 1.6 yd (under DECK_LOW_CAP_YD)
        wd.keep_departs = True
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        wd.run(w, 1200)
        self.assertEqual(w.phase, "arrived", w.why)
        fixes = [e for e in wd.events if e["event"] == "deck_fix" and e["member"] == "Owenblade"]
        self.assertEqual(len(fixes), DECK_LOW_FIX_MAX, fixes)
        self.assertTrue(all(e["why"] == ["low"] for e in fixes), fixes)
        (cap,) = [e for e in wd.events if e["event"] == "deck_low_capped"]
        self.assertEqual((cap["member"], cap["tries"]), ("Owenblade", 2))
        self.assertGreaterEqual(cap["low_yd"], 1.5)
        board = next(e for e in wd.events if e["event"] == "board")["t"]
        leave = next((e["t"] for e in wd.events if e["event"] == "ride_stage" and e["stage"] == "leave"), 1e18)
        sails = [c for c in wd.calls if c[1] == "Owenblade" and c[2] in ("board_transport", "move_to")
                 and board < c[0] < leave]                    # (msg_4b37bf5b641e c: the clear stage's moves after it)
        self.assertEqual(len(sails), DECK_LOW_FIX_MAX, "only the two fixes after the board")
        self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [])
        self.assertTrue(all(wd.low[n] == 60.0 for n in NAMES), wd.low)

    def test_low_2_yd_or_more_is_fixed_until_it_sails(self):
        """wow commander 2026-12-13 msg_5fc309f1d59c: 17:05 Theramore Owenheal 2.6 yd low, capped after 2 fixes, came off
        at Menethil 11 yd under water. DECK_LOW_CAP_YD (2.0) or more below: no cap, the fixes go on (in turn) while it
        is docked; still nobody is sent off (low alone never is), all arrive."""
        wd = LowDeck(dock_s=60.0)
        wd.low_dz = 2.6
        wd.keep_departs = True
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        wd.run(w, 1200)
        self.assertEqual(w.phase, "arrived", w.why)
        fixes = [e for e in wd.events if e["event"] == "deck_fix" and e["member"] == "Owenblade"]
        self.assertGreater(len(fixes), 2, fixes)
        self.assertFalse([e for e in wd.events if e["event"] == "deck_low_capped"])
        self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [])

    def test_a_status_late_after_a_fix_that_worked_takes_nobody_off(self):
        """Extra fix round item 3 (review-small3-followup-20261210 item 3, its probe B2): Owenblade's first board puts
        him under the deck, the fix's board_transport puts him on it; from that fix his status stays the one read
        before it for 3 / 6 / 8 s (its age growing, within 10 s), docked 18-26 s (27 runs; 7 of the 18 with 6-8 s
        left the ship before, him standing on deck): no leave, his deck_ok once a status read after it shows him
        right, all ride the first ship, no split."""
        for dock_s in range(18, 27):
            for freeze in (3.0, 6.0, 8.0):
                wd = FreezeAub(freeze_s=freeze, dock_s=float(dock_s))
                wd.keep_departs, wd.first_board_under = True, {"Owenblade"}
                w = walker(wd)
                self.assertTrue(w.start("0:6240,1800,0")["ok"])
                wd.run(w, 900)
                label = (dock_s, freeze)
                self.assertEqual(w.phase, "arrived", (label, w.why))
                self.assertFalse(w.split, label)
                self.assertEqual([e for e in wd.events if e["event"] == "deck_leave"], [], label)
                fx = [e for e in wd.events if e["event"] == "deck_fix" and e["member"] == "Owenblade"]
                ok = [e for e in wd.events if e["event"] == "deck_ok" and e["member"] == "Owenblade"]
                self.assertTrue(fx and ok and ok[0]["t"] >= fx[0]["t"] + freeze, (label, fx, ok))
                self.assertEqual(len([e for e in wd.events if e["event"] == "board"]), 1, label)

    def test_with_time_to_board_left_the_ship_they_left_is_not_boarded_again(self):
        """With min_board_ship_s 5 a board round needs 6 s, so all five leave with time enough to board left: that
        ship is not boarded again (skip_dock: no loop), the next one is."""
        w, wd, aboard = self.twelve_ten(over={"min_board_ship_s": 5.0})
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(w.split)
        (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
        self.assertGreater(dl["sails_in"], 6.0)
        sail = min(t for t in range(int(dl["t"]), int(dl["t"]) + 30) if wd.vehicle.view(t)["state"] == "moving")
        self.assertEqual([c for c in wd.sent("board_transport") if dl["t"] <= c[0] < sail], [], "not this ship again")
        self.assertEqual(aboard[float(sail)], [])
        self.assertEqual(len([e for e in wd.events if e["event"] == "board"]), 2)

    def test_the_last_resort_moves_all_five_also_one_whose_leave_failed(self):
        """Extra fix round item 2 (review-small3-followup-20261210 item 2): Owenheal's leave_transport fails every time
        (or answers OK and leaves him aboard): in the leave's tick all five get the move_to to the dry checkpoint, he
        too (a move_to off a docked ship takes him off it); the ship sails with nobody aboard, no split (before: he
        sailed alone, split), all five take the next one."""
        for attr in ("no_leave", "fake_leave"):
            st = {"sail": None}

            def clear(x, attr=attr, st=st):
                dl = [e for e in x.events if e["event"] == "deck_leave"]
                if dl and st["sail"] is None and x.vehicle.view(x.now)["state"] == "moving":
                    st["sail"] = x.now
                    setattr(x, attr, set())                   # the next ship's and the far side's leaves work
            w, wd, aboard = self.twelve_ten(each=clear, **{attr: {"Owenheal"}})
            self.assertEqual(w.phase, "arrived", (attr, w.why))
            self.assertFalse(w.split, attr)
            (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
            if attr == "no_leave":
                self.assertEqual((dl["sent"], dl["failed"]), ([n for n in NAMES if n != "Owenheal"], ["Owenheal"]))
            else:
                self.assertEqual((dl["sent"], dl["failed"]), (list(NAMES), None))
            self.assertEqual((dl["how"], dl["moved"]), ("dry", list(NAMES)), attr)
            moves = {c[1]: [c[3][k] for k in "xyz"] for c in wd.sent("move_to") if c[0] == dl["t"]}
            self.assertEqual(sorted(moves), sorted(NAMES), attr)
            self.assertTrue(all(d3(p, dl["to"]) < 0.1 for p in moves.values()), (attr, moves, dl["to"]))
            self.assertEqual(aboard[st["sail"]], [], (attr, "it sailed with nobody aboard"))
            self.assertEqual(len([e for e in wd.events if e["event"] == "board"]), 2, attr)

    def test_the_last_resort_without_a_dry_point_waits_on_the_pier(self):
        """Extra fix round item 4 (Supervisor msg_2269fa712ca3 point 4) and follow-up 2 item 1 (review-small3-followup2-
        20261210 item 1, Supervisor msg_0c11013bce27): no dry checkpoint known (the walk kept none): all five still
        leave (life first); the wait on the pier is off_to, ship_wait_yd (40) off the ship towards the walk's start: all
        five get the move_to there in the leave's tick, also one whose leave failed or answered OK leaving him aboard,
        and gather there; nobody is called back to the ship's side (every move_to until the next ship docks goes
        there). The hull takes those within 24 yd again 5, 10 or 60 s after a leave (the reviewer's combinations: with
        5 / 10 s 7 runs split and 4 rode the ship they left before): it sails with nobody aboard, the next one takes
        them, no split; ship_wait how pier at off_to; the wait says so."""
        for off in (5.0, 10.0, 60.0):
            for fail in (None, "no_leave", "fake_leave"):
                st = {"sail": None, "docked2": None}

                def each(x, st=st, fail=fail):
                    car_ = x.vehicle.view(x.now)
                    if [e for e in x.events if e["event"] == "deck_leave"] and st["sail"] is None \
                            and car_["state"] == "moving":
                        st["sail"] = x.now
                        if fail:
                            setattr(x, fail, set())          # the next ship's and the far side's leaves work
                    if st["sail"] is not None and st["docked2"] is None and car_["state"] == "docked" \
                            and d2(car_["pos"], AUB_DOCK_LIVE) < 1.0:
                        st["docked2"] = x.now
                        st["at"] = {n: list(x.m[n]["pos"]) for n in NAMES}
                label = (off, fail)
                with mock.patch.object(Walker, "_track_dry", lambda *a, **k: None):
                    w, wd, aboard = self.twelve_ten(each=each, leave_off_s=off, **({fail: {"Owenheal"}} if fail else {}))
                self.assertEqual(w.phase, "arrived", (label, w.why))
                self.assertFalse(w.split, label)
                (dl,) = [e for e in wd.events if e["event"] == "deck_leave"]
                self.assertEqual((dl["members"], dl["how"], dl["dry_yd"], dl["moved"], dl["off_yd"]),
                                 (sorted(UNDER), "pier", None, list(NAMES), 40), label)
                self.assertEqual(dl["to"], dl["off_to"], label)
                self.assertEqual(dl["failed"], ["Owenheal"] if fail == "no_leave" else None, label)
                ship = wd.vehicle.view(dl["t"])["pos"]
                self.assertAlmostEqual(d2(dl["off_to"], ship), 40.0, delta=0.2)
                self.assertLess(d2(dl["off_to"], AUB_ROUTE[0]), d2(ship, AUB_ROUTE[0]), "towards the walk's start")
                moves = [c for c in wd.sent("move_to") if dl["t"] <= c[0] < st["docked2"]]
                self.assertEqual(sorted(c[1] for c in moves if c[0] == dl["t"]), sorted(NAMES), label)
                self.assertTrue(all(d3([c[3][k] for k in "xyz"], dl["off_to"]) < 0.1 for c in moves),
                                (label, "nobody called back to the ship's side"))
                sws = [e for e in wd.events if e["event"] == "ship_wait"]
                self.assertEqual([e["how"] for e in sws], ["route", "wet", "pier"], label)
                self.assertEqual((sws[2]["at"], sws[2]["was"]), (dl["off_to"], sws[0]["at"]), label)
                self.assertEqual(aboard[st["sail"]], [], (label, "it sailed with nobody aboard"))
                self.assertTrue(all(d2(st["at"][n], dl["off_to"]) < 12.5 for n in NAMES), (label, st["at"]))
                second = [e for e in wd.events if e["event"] == "board"][1]
                self.assertGreater(second["t"], st["sail"] + 100, (label, "the next ship"))
                (ao,) = [e for e in wd.events if e["event"] == "deck_all_off"]
                self.assertEqual((ao["ok"], ao["t"] - st["sail"], ao["how"], ao["to"]), (True, 4.0, "pier", dl["off_to"]))
                if off == 5.0 and fail is None:
                    waits = [e["why"] for e in wd.events if e["event"] == "wait" and e["t"] == dl["t"]]
                    self.assertEqual(waits, ["船上 Owenblade、Owenlight 在甲板下掉气，开船前全员下船，"
                                             "不知道岸上的点，在码头离船 40 码的地方等下一班"])

    def test_the_pier_wait_gathers_at_its_point(self):
        """Follow-up 2 item 1, _stay_on_land alone (the reviewer's surviving mutants p10 p11): after the last resort with
        no dry point (land_how pier) the main walks to the pier wait point (off_to) once more than 3 yd off it, the
        others more than 12 yd off it get the move_to there, never one whose flag shows him aboard or one the guards
        have (handoff); off_to not known either: the others gather on the main where it got off, nobody while its flag
        still shows it aboard."""
        wd, w, mem, car, aboard = self.deck_walker({})
        w.segments, w.seg_i = wd.segments, 1
        off_to = [0.0, -40.0, 0.0]
        pos = {"Owentank": [0.0, -30.0, 0.0], "Owenlight": [0.0, -45.0, 0.0], "Owenheal": [0.0, -20.0, 0.0],
               "Owenfrost": [0.0, -10.0, 0.0], "Owenblade": [0.0, -5.0, 0.0]}

        def stay(land, main_on=False, wet=()):
            wd.calls.clear()
            w.r.update(land=land, land_how="pier", early_left={n: 900.0 for n in NAMES}, sent={}, shaky=[],
                       flags={n: (n == "Owentank" and main_on or n == "Owenfrost", 950.0) for n in NAMES},
                       handoff={n: {"t": 990.0, "car": AUB_SHIP, "wet": True} for n in wet})
            for n in NAMES:
                mem[n]["pos"] = list(pos[n])
            w._stay_on_land(list(NAMES), mem, car, pos["Owentank"], 1000.0)
            return {c[1]: [c[3][k] for k in "xyz"] for c in wd.calls if c[2] == "move_to"}
        self.assertEqual(stay(off_to), {"Owentank": off_to, "Owenheal": off_to, "Owenblade": off_to},
                         "the main 10 yd off; Owenlight 5 yd off; Owenfrost aboard")
        self.assertEqual(stay(off_to, wet=("Owenblade", "Owentank")), {"Owenheal": off_to}, "the guards' ones")
        self.assertEqual(stay(off_to, main_on=True), {"Owenheal": off_to, "Owenblade": off_to},
                         "the main's flag shows it aboard: the others still go")
        main = pos["Owentank"]
        self.assertEqual(stay(None), {"Owenlight": main, "Owenblade": main}, "p10: off_to not known: on the main, 12 yd")
        self.assertEqual(stay(None, main_on=True), {}, "p11: the main still shows aboard")

    def deck_walker(self, mem_over, main_aboard=True):
        wd = AubWorld()
        w = walker(wd)
        w.r = {"kind": "boat", "car": AUB_SHIP, "flags": {n: (True, 900.0) for n in NAMES}, "on_t": {}, "deck": {}}
        w.main, w.view_age_s = "Owentank", 0.0
        mem = {n: {"pos": [0.0, 1.5 * k, 3.0], "swimming": False, "breath": None, "status_age_s": 0.2,
                   "transport": True} for k, n in enumerate(NAMES)}
        for n, over in mem_over.items():
            mem[n].update(over)
        car = {"id": AUB_SHIP, "type": "ship", "state": "docked", "pos": [0.0, 0.0, 0.0]}
        aboard = list(NAMES) if main_aboard else [n for n in NAMES if n != "Owentank"]
        return wd, w, mem, car, aboard

    def test_what_counts_as_wrong_on_deck(self):
        """swimming / breath from a fresh status only; more than 1.5 yd below the main; while the main itself is
        wrong, the highest right one is the reference; one aboard less than settle s ago is not judged yet; one
        higher than the main is not wrong (review item 7 r25)."""
        wd, w, mem, car, aboard = self.deck_walker({"Owenfrost": {"pos": [0.0, 4.5, 5.0]}})       # 2 yd above
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), [])
        self.assertEqual((wd.calls, wd.events), ([], []))
        wd, w, mem, car, aboard = self.deck_walker({"Owenlight": {"pos": [0.0, 1.5, 1.4]},          # 1.6 below
                                                    "Owenheal": {"pos": [0.0, 3.0, 1.6]},           # 1.4 below
                                                    "Owenfrost": {"swimming": True, "status_age_s": 12.0},
                                                    "Owenblade": {"breath": {"remaining_sec": 30, "max_sec": 60,
                                                                             "state": "draining"}}})
        got = w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True)
        self.assertEqual(got, ["Owenlight", "Owenblade"])
        fx = {e["member"]: e for e in wd.events if e["event"] == "deck_fix"}
        self.assertEqual((fx["Owenlight"]["why"], fx["Owenblade"]["why"]), (["low"], ["breath"]))
        self.assertEqual({c[1] for c in wd.calls}, {"Owenlight", "Owenblade"})
        wd, w, mem, car, aboard = self.deck_walker({"Owentank": {"swimming": True, "pos": [0.0, 0.0, -2.2],
                                                                 "transport": False},     # off it: under the deck
                                                    "Owenheal": {"pos": [0.0, 3.0, 5.0]},
                                                    "Owenlight": {"pos": [0.0, 1.5, 2.0]}})
        got = w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True)
        self.assertEqual(got, ["Owentank", "Owenlight", "Owenfrost", "Owenblade"], "below Owenheal, the highest")
        self.assertEqual({e["ref"] for e in wd.events if e["event"] == "deck_fix"}, {"Owenheal"})
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"swimming": True, "transport": False}})
        w.r["on_t"]["Owenblade"] = 997.0                   # boarded 3 s ago: settle is 4 s
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), [])
        wd.now = 1001.0
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1001.0, aboard, at_origin=True), ["Owenblade"])

    def test_swimming_never_overrules_the_transport_flag(self):
        """wow commander 2026-12-13 msg_fd89cb7e1b81: 08:06-08:07 Auberdine, all five boarded Serenity's Shore, the
        flag on, their status said swimming the whole time: 15 fixes each, then all were sent off and it sailed. With
        the flag on, swimming alone is no sign of being under the deck; a draining breath bar still is; with a guid
        that is another ship's, swimming counts again."""
        wd, w, mem, car, aboard = self.deck_walker({n: {"swimming": True} for n in NAMES})
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), [])
        self.assertEqual((wd.calls, [e for e in wd.events if e["event"] == "deck_fix"]), ([], []))
        wd, w, mem, car, aboard = self.deck_walker({"Owenfrost": {"swimming": True, "breath": {
            "remaining_sec": 40, "max_sec": 60, "state": "draining"}}})
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), ["Owenfrost"])
        wd, w, mem, car, aboard = self.deck_walker({"Owenfrost": {"swimming": True, "transport_id": "other-ship"}})
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), ["Owenfrost"])
        wd, w, mem, car, aboard = self.deck_walker({"Owenfrost": {"swimming": True, "transport_id": str(car["id"])}})
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=True), [])

    @mock.patch("longmove.engine.DECK_LOW_FIX_MAX", 99)   # the turns themselves; low alone's cap: low_alone below
    def test_the_fix_in_turn_and_a_zeppelin_left_alone(self):
        """board, DECK_FIX_S later move_to the main, then board again; a held one waits; deck_ok once right; a
        zeppelin: nothing at all."""
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"pos": [0.0, 6.0, -2.2]}})
        v = {"status_s": 1}
        for t in (1000.0, 1001.0, 1003.0, 1006.0):
            wd.now = t
            w._deck_check(v, mem, car, t, aboard, at_origin=True, sails_in=40.0 - (t - 1000.0))
        self.assertEqual([(e["t"], e["how"]) for e in wd.events if e["event"] == "deck_fix"],
                         [(1000.0, "board"), (1003.0, "move"), (1006.0, "board")])
        mv = next(c for c in wd.calls if c[2] == "move_to")
        self.assertEqual([mv[3][k] for k in "xyz"], mem["Owentank"]["pos"])
        wd.now = 1009.0
        with mock.patch.object(Walker, "_held", lambda self_, n: True):
            w._deck_check(v, mem, car, 1009.0, aboard, at_origin=True)
        self.assertEqual(len([e for e in wd.events if e["event"] == "deck_fix"]), 3, "held: later")
        mem["Owenblade"]["pos"] = [0.0, 6.0, 3.0]
        wd.now = 1010.0
        self.assertEqual(w._deck_check(v, mem, car, 1010.0, aboard, at_origin=True), [])
        ok = [e for e in wd.events if e["event"] == "deck_ok"]
        self.assertEqual([(e["member"], e["tries"], e["after_s"]) for e in ok], [("Owenblade", 3, 10.0)])
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"pos": [0.0, 6.0, -2.2], "swimming": True}})
        car["type"] = "zeppelin"
        self.assertEqual(w._deck_check(v, mem, car, 1000.0, aboard, at_origin=True), [])
        car["state"] = "moving"
        self.assertEqual(w._deck_check(v, mem, car, 1001.0, aboard, at_origin=False), [])
        self.assertEqual((wd.calls, wd.events), ([], []))

    @mock.patch("longmove.engine.DECK_LOW_FIX_MAX", 99)   # the turns themselves; low alone's cap: low_alone
    def test_no_move_to_without_time_for_the_way_back(self):
        """review-small3-20261210 item 1: with less than DECK_FIX_S + settle + 2 s before it sails (9 s at status_s 1,
        13 s at 3: the collector backing off), or no departs_in_sec, the fix sends board_transport only; the time
        left goes into each deck_fix line."""
        for status_s, sails_in, want in ((1, 30.0, ["board", "move", "board", "move"]),
                                         (1, 15.0, ["board", "move", "board", "board"]),   # 6 s at the 4th
                                         (1, None, ["board"] * 4),
                                         (1, 9.0, ["board"] * 4),                          # 6 s at the 2nd
                                         (3, 21.0, ["board", "move", "board", "board"])):  # 12 s at the 4th
            wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"pos": [0.0, 6.0, -2.2]}})
            w.r["all_off"] = 900.0                         # the last resort spent this trip: the fix's own rule only
            v = {"status_s": status_s}
            for k in range(4):
                t = 1000.0 + 3.0 * k
                wd.now = t
                w._deck_check(v, mem, car, t, aboard, at_origin=True,
                              sails_in=None if sails_in is None else sails_in - 3.0 * k)
            fx = [e for e in wd.events if e["event"] == "deck_fix"]
            self.assertEqual([e["how"] for e in fx], want, (status_s, sails_in))
            self.assertEqual([e["sails_in"] for e in fx],
                             [None if sails_in is None else sails_in - 3.0 * k for k in range(4)])
            self.assertEqual(len([c for c in wd.calls if c[2] == "move_to"]), want.count("move"))
        self.assertEqual((Walker._sails_in({"departs_in_sec": 10}, 1.5), Walker._sails_in({}, 0.0),
                          Walker._sails_in({"departs_in_sec": None}, 0.0), Walker._sails_in(None, 0.0)),
                         (8.5, None, None, None), "departs_in_sec less the reading's age")

    def test_the_reviewer_s_model_no_member_left_on_the_pier(self):
        """review-small3-20261210 item 1, its probe B: a move_to on the docked deck takes him off it for X s (then the
        hull takes him on again where he stands, AubWorld.move_walks_off). B2: all board on land, board_transport puts
        Owenblade 2 yd below the main every time (LowDeck: a lower deck level), docked 26-36 s, X 4 / 8 s (22 runs; 7
        stopped split before: the last move_to 1-5 s before it sailed). B3: the same while Owenlight's board_transport
        is refused until 6 s before it sails (the board stage's check). B1: it docks around all five 9 s before it
        sails, board_transport refused aboard, X 10 s (split before). Now: no split, nobody left on the pier, every
        move_to of the fix with at least DECK_FIX_S + settle + 2 s left."""
        runs = ([(case, dock_s, x) for case in ("B2", "B3") for dock_s in range(26, 37) for x in (4.0, 8.0)]
                + [("B1", 9, 10.0)])
        for case, dock_s, x in runs:
            wd = (LowDeck(dock_s=float(dock_s)) if case != "B1" else
                  AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, dock_s=float(dock_s), refuse_aboard=True))
            wd.keep_departs, wd.move_walks_off = True, x
            if case == "B3":
                wd.no_board = {"Owenlight"}
            w = walker(wd)
            self.assertTrue(w.start("0:6240,1800,0")["ok"])
            board_stage = set()

            def hook(x_, w=w, board_stage=board_stage, case=case):
                car = x_.vehicle.view(x_.now)
                if (w.r or {}).get("stage") == "board":
                    board_stage.add(x_.now)
                if x_.no_board and car["state"] == "docked" and car["departs_in_sec"] <= 6.0 \
                        and d2(car["pos"], x_.dock) < 60.0:
                    x_.no_board = set()
                m = x_.m["Owenlight"]
                if case == "B3" and (w.r or {}).get("kind") == "boat" and not m["aboard"]:
                    # 30 yd from the docked ship: board_transport reaches him, its hull (24 yd) does not
                    m["stuck"] = bool(x_.no_board)
                    if x_.no_board:
                        m["pos"], m["goal"], m["follow"] = [x_.dock[0], x_.dock[1] - 30.0, 0.0], None, None
            wd.run(w, 900, each=hook)
            label = (case, dock_s, x)
            self.assertEqual(w.phase, "arrived", (label, w.why))
            self.assertFalse(w.split, label)
            self.assertTrue(all(d3(wd.m[n]["pos"], AUB_END) < 25.0 for n in NAMES), label)
            moves = [e for e in wd.events if e["event"] == "deck_fix" and e["how"] == "move"]
            self.assertTrue(all(e["sails_in"] >= DECK_FIX_S + 4.0 + DECK_MOVE_MARGIN_S for e in moves), (label, moves))
            if case == "B1":
                self.assertEqual(moves, [], "9 s left: board_transport only")
            if case == "B3":
                self.assertTrue([e for e in moves if e["t"] in board_stage], (label, "a move in the board stage"))

    def test_taken_off_the_deck_by_a_fix_and_left_when_it_sails_is_a_split(self):
        """review item 7 r1: Owenblade's board_transport puts him under the deck, the fix's board_transport is refused
        (already aboard), its move_to steps him off the deck and from then on nothing takes him on again (the hull
        does not, his board_transport is refused): no split while it is docked here (under the fix), but once it sails
        without him the ride stops with split."""
        wd = AubWorld(water_y=900.0, refuse_aboard=True)
        wd.first_board_under, wd.keep_departs, wd.move_walks_off = {"Owenblade"}, True, 999.0

        def hook(x):
            if not x.no_board and [e for e in x.events if e["event"] == "deck_fix" and e["how"] == "move"]:
                x.no_board = {"Owenblade"}
        w, seen = self.go(wd, each=hook)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertTrue(w.split)
        self.assertIn("Owenblade 不在船上，队伍分开了", w.why)
        stop = next(e for e in wd.events if e["event"] == "stop")
        mv = next(e for e in wd.events if e["event"] == "deck_fix" and e["how"] == "move")
        sail = min(t for t in range(int(mv["t"]), int(stop["t"]) + 1) if wd.vehicle.view(t)["state"] == "moving")
        self.assertGreater(stop["t"], sail, "not while it was docked here")
        self.assertLess(stop["t"] - sail, 10.0)
        self.assertIsNone(wd.m["Owenblade"]["aboard"])

    def test_a_carried_one_held_for_the_backoff_holds_the_board(self):
        """review item 7 r7: it docked around all five; at its first docked reading Owenlight (carried, his flag long
        settled) is held for the collector's backoff for 3 s: nobody boards before, then all five in one tick."""
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE)
        hold = {"t": None}

        def held(self_, n):
            car = wd.vehicle.view(wd.now)
            if hold["t"] is None and car["state"] == "docked" and d2(car["pos"], AUB_DOCK_LIVE) < 1.0:
                hold["t"] = wd.now
            return n == "Owenlight" and hold["t"] is not None and wd.now < hold["t"] + 3.0
        with mock.patch.object(Walker, "_held", held):
            w, seen = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(sorted(wd.carried), sorted(NAMES))
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), sorted(NAMES))
        self.assertEqual({c[0] for c in boards}, {hold["t"] + 3.0}, "once he is not held, all in one tick")

    def test_a_flag_shown_only_once_it_docked_counts_as_carried(self):
        """review items 6 and 7 r8: it comes in over four of them; Owenblade, kept 35 yd off until it docked, is taken
        by its hull then, and his flag shows (a tick late) 2 s after its first docked reading: carried too (the board
        line's carried has all five), not "walked on deck"; taken 8 s after it docked (his flag 10 s after, more
        than settle s) he is not. The board round (held for him until his flag shows) has all five refused as
        aboard: only the four whose flags have settled count by them, Owenblade in the board stage once his
        settles; all five ride, no split."""
        for delay in (0.0, 8.0):
            self.flag_after_docked(delay)

    def flag_after_docked(self, delay):
        wd = AubWorld(water_y=620.0, dock=AUB_DOCK_LIVE, refuse_aboard=True)
        wd.keep_departs = True
        w = walker(wd)
        self.assertTrue(w.start("0:6240,1800,0")["ok"])
        st = {"docked": None, "in": None, "after": None}

        def hook(x):
            car, m = x.vehicle.view(x.now), x.m["Owenblade"]
            here = car["state"] == "docked" and d2(car["pos"], AUB_DOCK_LIVE) < 1.0
            if here and st["docked"] is None:
                st["docked"] = x.now
            if (w.r or {}).get("kind") == "boat" and not m["aboard"] and st["in"] is None:
                if st["docked"] is not None and x.now - st["docked"] >= delay:
                    st["in"] = x.now
                    m["pos"], m["goal"], m["follow"] = [car["pos"][0], car["pos"][1] - 10.0, 0.0], None, None
                else:
                    tank = x.m["Owentank"]["pos"]
                    m["pos"], m["goal"], m["follow"] = [tank[0] - 4.0, tank[1] - 35.0, 0.0], None, None
            if st["after"] is None and [e for e in x.events if e["event"] == "board"]:
                st["after"] = ((w.r or {}).get("stage"), sorted((w.r or {}).get("boarded") or ()))

        def held(self_, n):
            return n == "Owenblade" and st["in"] is not None and (self_.r or {}).get("stage") == "dock" and not (
                ((self_.r or {}).get("flags") or {}).get("Owenblade") or (False,))[0]
        with mock.patch.object(Walker, "_held", held):
            wd.run(w, 600, each=hook)
        self.assertEqual(w.phase, "arrived", (delay, w.why))
        self.assertFalse(w.split)
        around = next(e for e in wd.events if e["event"] == "docked_around")
        self.assertNotIn("Owenblade", around["members"])
        b = next(e for e in wd.events if e["event"] == "board")        # the board round (then the board stage's)
        self.assertEqual((b["members"], sorted(b["failed"])), ([], sorted(NAMES)), delay)
        self.assertEqual(b["carried"], sorted(NAMES) if delay == 0.0 else sorted(around["members"]), delay)
        self.assertGreaterEqual(b["t"] - st["docked"], delay + 2.0, "his flag shown after it docked")
        self.assertEqual(st["after"], ("board", sorted(n for n in NAMES if n != "Owenblade")),
                         (delay, "his flag not settled yet: not counted by it"))

    def test_sailing_one_key_line_a_member_a_ride(self):
        """While it sails: no call; one deck_breath line a member whose breath drains (seconds left counted down by the
        status's age), none for one only low or swimming."""
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"pos": [0.0, 6.0, -2.2], "swimming": True,
                                                                  "status_age_s": 1.0,
                                                                  "breath": {"remaining_sec": 20.4, "max_sec": 60,
                                                                             "state": "draining"}},
                                                    "Owenlight": {"pos": [0.0, 1.5, -2.2]}})
        car["state"] = "moving"
        w.view_age_s = 0.5
        for t in (1000.0, 1001.0, 1002.0):
            wd.now = t
            self.assertEqual(w._deck_check({"status_s": 1}, mem, car, t, aboard, at_origin=False), [])
        keys = [e for e in wd.events if e["event"] == "deck_breath"]
        self.assertEqual([(e["member"], e["left_s"], e["state"]) for e in keys], [("Owenblade", 19, "moving")])
        self.assertEqual(wd.calls, [])
        wd, w, mem, car, aboard = self.deck_walker({"Owenblade": {"pos": [0.0, 6.0, -2.2], "swimming": True,
                                                                  "breath": {"remaining_sec": 40, "max_sec": 60,
                                                                             "state": "draining"}}})
        car["state"], w.r["origin"] = "moving", [0.0, 20.0, 0.0]   # on deck as it came in: not docked yet
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1000.0, aboard, at_origin=False), [])
        self.assertEqual(wd.events, [], "still coming in: no line")
        car["state"] = "docked"
        self.assertEqual(w._deck_check({"status_s": 1}, mem, car, 1001.0, aboard, at_origin=True), ["Owenblade"])
        car["state"] = "moving"
        w._deck_check({"status_s": 1}, mem, car, 1030.0, aboard, at_origin=False)
        self.assertEqual([e["member"] for e in wd.events if e["event"] == "deck_breath"], ["Owenblade"], "it sails")


class DirectWalk(unittest.TestCase):
    """Field report 7 (2026-12-07 00:57 UTC): from Abercrombie, route answered 'walk 4,421 yd to Nethergarde Keep
    + fly to Darkshire' (it had cached one partial path_plan as unreachable); a direct path_plan was complete,
    about 1,600 yd."""
    END = [1200.0, 0.0, 0.0]

    def detour_world(self, direct):
        wd = World([])
        end = {"key": "E", "kind": "end", "name": "Darkshire", "map": 0, "pos": list(self.END)}
        far = [3000.0, 3000.0, 0.0]
        detour = [{"n": 1, "kind": "walk", "from": {"name": "Owentank", "pos": [0, 0, 0], "map": 0},
                   "to": {"name": "Nethergarde Keep", "pos": far, "map": 0}, "yd": 4421, "seconds": 632,
                   "check": {"state": "unknown"}},
                  {"n": 2, "kind": "fly", "from": {"name": "Nethergarde Keep", "pos": far, "map": 0},
                   "to": dict(end), "yd": 3500, "seconds": 130, "info": {"node": 12}}]
        wd.plans = lambda req: {"ok": True, "to": dict(end), "segments": [dict(s) for s in detour], "total_s": 762,
                                "warnings": [], "req": req}
        wd.path_plan = direct
        return wd

    def test_a_flight_detour_longer_than_a_direct_walk_becomes_the_walk(self):
        wd = self.detour_world(lambda m, t: {"status": "complete", "total_yd": 1588.0, "checkpoints": line(
            wd.m[m]["pos"], t), "actual_end": dict(zip("xyz", t))})
        w = walker(wd)
        p = w.make_plan("node:Darkshire")
        self.assertEqual([s["kind"] for s in p["segments"]], ["walk"])
        s = p["segments"][0]
        self.assertEqual((s["yd"], s["check"]["state"], s["basis"]), (1588, "verified", "direct"))
        self.assertEqual(p["total_s"], round(1588 / RUN))
        self.assertTrue(p["direct"]["used"])
        self.assertTrue(any("改成直接步行" in x for x in p["warnings"]), p["warnings"])
        self.assertTrue(w.start("node:Darkshire", plan=p)["ok"])
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(wd.sent("fly"))

    def test_when_the_direct_walk_ends_far_short_the_route_plan_stays_with_a_warning(self):
        wd = self.detour_world(lambda m, t: {"status": "partial", "total_yd": 400.0, "checkpoints": [],
                                             "actual_end": {"x": 300.0, "y": 0.0, "z": 0.0}})
        p = walker(wd).make_plan("node:Darkshire")
        self.assertEqual([s["kind"] for s in p["segments"]], ["walk", "fly"])
        self.assertEqual((p["direct"]["status"], p["direct"]["end_left_yd"]), ("partial", 900))
        self.assertTrue(any("绕路可疑" in x for x in p["warnings"]), p["warnings"])

    def test_a_direct_partial_most_of_the_way_walks_there_and_plans_the_rest(self):
        """The 00:57 path_plan stopped 230 yd short of 1,400 (the server's search ran out on a long route)."""
        def pp(m, t):
            here = wd.m[m]["pos"]
            if d3(here, t) > 300:
                return {"status": "partial", "total_yd": 1000.0, "checkpoints": line(here, [1000.0, 0.0, 0.0]),
                        "actual_end": {"x": 1000.0, "y": 0.0, "z": 0.0}}
            return {"status": "complete", "total_yd": d3(here, t), "checkpoints": line(here, t),
                    "actual_end": dict(zip("xyz", t))}
        wd = self.detour_world(pp)
        w = walker(wd)
        p = w.make_plan("node:Darkshire")
        self.assertEqual([(s["kind"], s["check"]["state"]) for s in p["segments"]],
                         [("walk", "verified"), ("walk", "unknown")])
        self.assertEqual((p["segments"][0]["to"]["pos"], p["segments"][1]["to"]["pos"]), ([1000.0, 0.0, 0.0], self.END))
        self.assertEqual(p["direct"]["legs"], 2)
        self.assertTrue(w.start("node:Darkshire", plan=p)["ok"])
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(wd.sent("fly"))

    def test_an_ordinary_flight_plan_is_not_checked(self):
        """Walk to the flight master, fly: the walks are short next to the straight line, no extra path_plan."""
        wd = self.detour_world(None)
        end = {"key": "E", "kind": "end", "name": "Lakeshire", "map": 0, "pos": [5000.0, 0.0, 0.0]}
        wd.plans = lambda req: {"ok": True, "to": end, "total_s": 200, "warnings": [], "segments": [
            {"n": 1, "kind": "walk", "to": {"pos": [80.0, 0.0, 0.0], "map": 0}, "yd": 80, "seconds": 11},
            {"n": 2, "kind": "fly", "to": dict(end), "yd": 4900, "seconds": 180, "info": {"node": 4}}]}
        p = walker(wd).make_plan("node:Lakeshire")
        self.assertEqual([s["kind"] for s in p["segments"]], ["walk", "fly"])
        self.assertFalse(wd.sent("path_plan"))
        self.assertNotIn("direct", p)

    def test_walk_only_walks_even_when_route_would_fly(self):
        wd = self.detour_world(lambda m, t: {"status": "complete", "total_yd": 1250.0, "checkpoints": line(
            wd.m[m]["pos"], t), "actual_end": dict(zip("xyz", t))})
        w = walker(wd)
        self.assertTrue(w.start("0:1200,0,0", walk_only=True)["ok"])
        self.assertEqual([s["kind"] for s in w.segments], ["walk"])
        self.assertIs(wd.plan_reqs[-1]["verify"], False, "route only names the end")
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        wd2 = self.detour_world(lambda m, t: {"status": "complete", "total_yd": 1250.0, "checkpoints": [],
                                              "actual_end": dict(zip("xyz", t))})
        wd2.plans = lambda req: {"ok": False, "error": "没有找到路线"}
        p = walker(wd2).make_plan("0:1200,0,0", walk_only=True)
        self.assertTrue(p["ok"], p)
        self.assertEqual(p["segments"][0]["to"]["pos"], self.END, "a plain point needs no route")
        self.assertFalse(walker(wd2).make_plan("0:1200,0,0", frm="0:5,5,5", walk_only=True)["ok"])
        wd2.path_plan = None                       # the game does not answer: no empty plan
        self.assertFalse(walker(wd2).make_plan("0:1200,0,0", walk_only=True)["ok"])


class WalkCost(unittest.TestCase):
    """User 2026-12-07: "长途赶路没有飞行点时，能用多少段飞行就优先用多少段，目的就是运动时间最短最优": route plans walks at
    their real cost (walk_factor x 7 yd/s plus the fight seconds a yard learnt on the map), so flights win wherever
    they save real time (Lakeshire -> Darkshire was walked, 328 s with 100 s of fights)."""

    def test_route_gets_the_real_walking_speed(self):
        wd = World(LONG)
        w = walker(wd)
        p = w.make_plan("node:Darkshire")
        per_yd = config.DEFAULTS["walk_factor"] / 7.0 + config.DEFAULTS["fight_s_per_100yd"] / 100.0
        self.assertAlmostEqual(wd.plan_reqs[-1]["walk_yd_s"], round(1 / per_yd, 2))
        self.assertEqual(p["walk_cost"]["fight_s_per_100yd"], config.DEFAULTS["fight_s_per_100yd"])
        wd2 = World(LONG)
        wd2.fights_in = [{"map": 0, "yd": 1000, "paused_s": 170.0}]       # Duskwood-like: 17 s every 100 yd
        walker(wd2).make_plan("node:Darkshire")
        self.assertAlmostEqual(wd2.plan_reqs[-1]["walk_yd_s"], round(1 / (config.DEFAULTS["walk_factor"] / 7 + 0.17), 2))
        wd3 = World(LONG)
        walker(wd3, plan_real_walk=0).make_plan("node:Darkshire")
        self.assertNotIn("walk_yd_s", wd3.plan_reqs[-1])

    def test_the_estimate_reads_yards_not_routes_slowed_seconds(self):
        slow = [dict(LONG[0], seconds=140)]          # route's seconds at the real-walk speed
        wd, w = started(slow, 0)
        self.assertEqual(w.state()["walk_eta_s"], round(LONG[0]["yd"] / 7.0 * config.DEFAULTS["walk_factor"]))
        start = [e for e in wd.events if e["event"] == "start"][-1]
        self.assertEqual(start["walk_cost"]["yd_s"], wd.plan_reqs[-1]["walk_yd_s"],
                         "the start line says how route priced walking (scripts/longmove_report.py)")


class KnownNodes(unittest.TestCase):
    """Field note 8 (2026-12-07 02:58 UTC): Darkshire -> Astranaar was planned over Booty Bay, Ratchet and Talrendis
    Point, which none of the five had discovered: fly only to nodes all five are known to have (default-deny)."""

    def test_plans_get_only_the_nodes_all_five_have(self):
        wd = World(LONG)
        w = walker(wd)
        for n in NAMES:
            w.nodes["discovered"][n] = {2, 4, 5, 6, 12}
        w.nodes["discovered"]["Owenblade"] = {2, 5, 6, 12}            # one of them lacks Sentinel Hill
        w.make_plan("node:Astranaar", allow=["Menethil"])
        req = wd.plan_reqs[-1]
        self.assertEqual((req["discovered"], req["allow"], req["depart_yd"]),
                         ([2, 5, 6, 12], ["Menethil"], config.DEFAULTS["depart_new_yd"]))
        self.assertEqual(w.state()["known_nodes"], [2, 5, 6, 12])
        wd2 = World(LONG)
        walker(wd2, known_nodes_only=0).make_plan("node:Astranaar")
        self.assertNotIn("discovered", wd2.plan_reqs[-1], "the old way: everything but what someone lacks")

    def test_teach_records_what_the_executor_knows_for_all_five(self):
        wd = World(LONG)
        w = walker(wd)
        r = w.teach(["Ironforge", 26], ["Booty Bay"])
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["usable"], [6, 26])
        for n in NAMES:
            self.assertEqual((w.nodes["discovered"][n], w.nodes["undiscovered"][n]), ({6, 26}, {19}))
        self.assertEqual(wd.saved_nodes["discovered"]["Owentank"], [6, 26])
        self.assertTrue([e for e in wd.events if e["event"] == "teach"])
        self.assertFalse(w.teach(["Atlantis"])["ok"])
        self.assertFalse(w.teach([6], [6])["ok"], "not both at once")
        w.teach([19])
        self.assertEqual((w.nodes["discovered"]["Owenheal"], w.nodes["undiscovered"]["Owenheal"]), ({6, 19, 26}, set()))

    def test_a_replan_keeps_the_allow_list(self):
        wd = Flying().flight_world(known_by_all=False)          # Owenblade lacks the hop: plan again
        w = walker(wd)
        self.assertTrue(w.start("0:5100,100,10", allow=["Menethil"])["ok"])
        self.assertEqual(w.state()["allow"], ["Menethil"])
        wd.run(w, 60)
        self.assertGreaterEqual(len(wd.plan_reqs), 2, "planned again at the master")
        self.assertEqual(wd.plan_reqs[-1].get("allow"), ["Menethil"])
        self.assertEqual(w.nodes["undiscovered"]["Owenblade"], {4}, "learnt at the master")


class Timing(unittest.TestCase):
    """User 2026-12-07 (via the Supervisor): per-segment estimates, when to look again, so the executor polls less."""

    def test_the_state_says_when_each_segment_and_the_move_should_be_done(self):
        wd, w = started(LONG, 0)
        st = w.state()
        seg = st["segment"]
        self.assertEqual(seg["eta_s"], st["eta_s"], "one segment: its estimate is the move's")
        self.assertEqual([s["eta_s"] for s in st["segments"]], [st["eta_s"]])
        self.assertEqual(seg["started_at"], 1000.0)
        self.assertAlmostEqual(st["remaining_eta_s"], seg["left_s"])
        self.assertAlmostEqual(st["expected_arrival_at"], st["now"] + st["remaining_eta_s"], delta=1)
        self.assertTrue(10 <= st["next_check_in_s"] <= 120, st["next_check_in_s"])
        wd.run(w, 20)
        st2 = w.state()
        self.assertLess(st2["remaining_eta_s"], st["remaining_eta_s"], "it counts down as the main walks")
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.step(w, 2)
        self.assertEqual(w.state()["next_check_in_s"], 15, "a fight: look again soon")
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived")
        self.assertIsNone(w.state()["next_check_in_s"])

    def test_segments_of_a_flight_trip_add_up_and_the_start_answer_says_how_to_wait(self):
        wd = Flying().flight_world()
        w = walker(wd)
        r = w.start("0:5100,100,10")
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["segment_eta_s"]), 3)
        self.assertEqual(r["segment_eta_s"][1], 90, "a flight: as planned")
        self.assertAlmostEqual(sum(r["segment_eta_s"]), r["eta_s"], delta=2)
        self.assertIn("/api/longmove/wait", r["wait"])
        self.assertEqual(r["seq"], w.seq)
        seqs = [e["seq"] for e in wd.events]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(set(seqs)), len(seqs))

    def test_which_events_end_a_wait(self):
        from longmove.engine import wakes
        for e in ({"event": "segment_done"}, {"event": "end"}, {"event": "stop"}, {"event": "replan"},
                  {"event": "pause", "key": "fight"}, {"event": "pause", "key": "retreat"}):
            self.assertTrue(wakes(e), e)
        for e in ({"event": "step"}, {"event": "path"}, {"event": "wait", "key": "group"}, {"event": "calm"}, None):
            self.assertFalse(wakes(e), e)

    def test_until_end_wakes_only_on_the_end_or_a_stop(self):
        """The sync mode (user 2026-12-07 via the Supervisor: "同步就相当于到达目的地会返回结果")."""
        from longmove.engine import wakes
        for e in ({"event": "end"}, {"event": "stop"}):
            self.assertTrue(wakes(e, "end"), e)
        for e in ({"event": "segment_done"}, {"event": "replan"}, {"event": "pause", "key": "fight"},
                  {"event": "pause", "key": "retreat"}, {"event": "step"}, None):
            self.assertFalse(wakes(e, "end"), e)

    def test_the_brief_state_is_short_and_has_what_an_agent_needs(self):
        """Supervisor 2026-12-07: a full state is ~5.8 KB a poll; brief=1 gives ~400 bytes."""
        import json
        from longmove.engine import brief_of
        wd = Flying().flight_world()
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 4)
        st = w.state()
        b = brief_of(st)
        size = len(json.dumps(b, ensure_ascii=False).encode("utf-8"))
        self.assertLess(size, 600, b)
        self.assertLess(size * 3, len(json.dumps(st, ensure_ascii=False).encode("utf-8")))
        self.assertEqual((b["phase"], b["done"], b["seq"], b["to"]), ("moving", False, w.seq, "0:5100,100,10"))
        self.assertEqual({k: b["segment"][k] for k in ("n", "of", "kind", "to")},
                         {"n": 1, "of": 3, "kind": "walk", "to": "Menethil"})
        for k in ("left_s", "expected_done_at"):
            self.assertIn(k, b["segment"])
        for k in ("remaining_eta_s", "expected_arrival_at", "next_check_in_s", "eta_s", "now"):
            self.assertEqual(b[k], st[k], k)
        for k in ("events", "segments", "warnings", "known_nodes", "fight_rate", "why", "near_target"):
            self.assertNotIn(k, b, k)
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        b = brief_of(w.state())
        self.assertEqual((b["phase"], b["done"]), ("arrived", True))
        self.assertTrue(b["why"])
        self.assertIsInstance(b["after_s"], float, "how long the move took")
        self.assertNotIn("segment", b)
        self.assertNotIn("next_check_in_s", b)

    def test_the_brief_start_answer_lists_the_segments_times_and_warnings(self):
        import json
        from longmove.engine import brief_start
        wd = Flying().flight_world()
        w = walker(wd)
        r = w.start("0:5100,100,10")
        r["plan"]["warnings"] = ["终点没有验证"]
        b = brief_start(r)
        self.assertEqual([(s["n"], s["kind"], s["to"]) for s in b["segments"]],
                         [(1, "walk", "Menethil"), (2, "fly", "Ironforge"), (3, "walk", "终点")])
        self.assertEqual([s["eta_s"] for s in b["segments"]], r["segment_eta_s"])
        for k in ("eta_s", "remaining_eta_s", "expected_arrival_at", "next_check_in_s", "seq"):
            self.assertEqual(b[k], r[k], k)
        self.assertEqual(b["warnings"], ["终点没有验证"])
        self.assertNotIn("plan", b)
        self.assertLess(len(json.dumps(b, ensure_ascii=False).encode("utf-8")), 600)
        self.assertEqual(brief_start({"ok": False, "error": "x"}), {"ok": False, "error": "x"})


class Loot(unittest.TestCase):
    """User 2026-12-07 (via the Supervisor) "注意，打完怪，要loot": after each fight of a move the party's corpses are
    looted by their owners (wow:rule:loot), then the walk goes on; the executor sleeps during trips (notify)."""
    PC = "Plains Creeper"

    def corpse(self, n, pos, owner=None, can=True, looted=False):
        return {"id": f"173793910050227{n:05d}", "kind": "creature", "name": f"{self.PC} {n}", "alive": False,
                "reaction": "hostile", "pos": list(pos), "loot_owner": owner, "can": ["loot"] if can else [],
                "looted": looted}

    def fight(self, wd, w, corpses, hostiles=(), walk=10):
        """Walk, a fight (the main hit, module 2 released), corpses around the main, the fight over."""
        wd.run(w, walk)
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 3)
        x, y, z = wd.m["Owentank"]["pos"]
        wd.corpses = [self.corpse(i, (x + dx, y + dy, z), owner, **kw) for i, (dx, dy, owner, *rest) in
                      enumerate(corpses) for kw in [rest[0] if rest else {}]]
        wd.hostiles = [{"id": f"9{i}", "kind": "creature", "name": "Highland Strider", "alive": True,
                        "reaction": "hostile", "pos": [x + dx, y + dy, z]} for i, (dx, dy) in enumerate(hostiles)]
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"

    def events(self, wd, *names):
        return [e for e in wd.events if e["event"] in names]

    def test_each_owner_loots_its_corpse_then_the_walk_goes_on(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (0, 12, "Owenheal"), (0, -14, "Owenblade"), (-8, 0, None),
                           (60, 0, "Owenlight"), (2, 2, "Stranger"), (5, 5, "Owenfrost", {"looted": True}),
                           (6, 6, None, {"can": False})])
        wd.run(w, 60)
        got = {(member, cid[-1]) for _t, member, cid in wd.loots}
        self.assertTrue({("Owentank", "0"), ("Owenheal", "1"), ("Owenblade", "2")} <= got, got)
        self.assertEqual(len(got), 4, "owners loot their own; the free-for-all one goes to the nearest member")
        scan = self.events(wd, "loot_scan")[0]
        self.assertEqual(len(scan["corpses"]), 4)
        self.assertEqual(sorted(s["why"] for s in scan["skipped"]), ["拾取者 Stranger 不在队伍里", "离主力 60 码"])
        loots = self.events(wd, "loot")
        self.assertTrue(all(e["ok"] for e in loots), loots)
        self.assertEqual(loots[0]["items"], ["Spider Leg x2"])
        self.assertEqual(self.events(wd, "loot_done")[0]["looted"], 4)
        self.assertEqual(w.state()["looted"], 4)
        from longmove.engine import brief_of
        self.assertEqual(brief_of(w.state())["looted"], 4)
        heal_spot = [round(v, 2) for v in wd.corpses[1]["pos"]]
        self.assertIn(heal_spot, [[c[3]["x"], c[3]["y"], c[3]["z"]] for c in wd.sent("move_to", "Owentank")],
                      "the main walks with the guard-follower (its guard keeps it within 5 yd of the main)")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertLess(self.events(wd, "loot_done")[0]["took_s"], 30)

    def test_nothing_to_loot_changes_nothing(self):
        """Loot review 4: the same orders as with loot off, the one look aside."""
        runs = []
        for cfg in ({}, {"loot": 0}):
            wd, w = started(LONG, 0, **cfg)
            self.fight(wd, w, [])
            wd.run(w, 200)
            self.assertEqual(w.phase, "arrived", w.why)
            runs.append(wd)
        self.assertEqual(self.events(runs[0], "loot_scan", "loot", "loot_done"), [])
        self.assertEqual((len(runs[0].sent("look")), len(runs[1].sent("look"))), (1, 0), "one look after the fight")
        self.assertEqual([c for c in runs[0].calls if c[2] != "look"], runs[1].calls)
        self.assertEqual([(e["event"], e.get("key")) for e in runs[0].events],
                         [(e["event"], e.get("key")) for e in runs[1].events])

    def test_no_loot_near_a_living_enemy(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (25, 0, "Owenblade")], hostiles=[(40, 0)])
        wd.run(w, 40)
        self.assertEqual([m for _t, m, _c in wd.loots], ["Owentank"])
        self.assertEqual(self.events(wd, "loot_scan")[0]["skipped"],
                         [{"name": f"{self.PC} 1", "why": "20 码内有活着的敌人（精英 40 码）", "who": "Owenblade"}])

    def test_full_bags_skip_that_members_corpses_and_destroy_nothing(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (-3, 0, "Owentank")])
        wd.loot_answers[wd.corpses[0]["id"]] = {"gold": 5, "items": [], "all_stored": False, "note": "bag full — some items not looted",
                                                "remaining": [{"name": "Linen Cloth", "count": 2, "reason": "bags_full"}]}
        wd.run(w, 40)
        loots = self.events(wd, "loot")
        self.assertEqual((loots[0]["ok"], loots[0].get("bag_full"), loots[0]["remaining"]),
                         (True, True, ["Linen Cloth x2 (bags_full)"]))
        self.assertEqual((loots[1]["ok"], loots[1]["error"]), (False, "bag_full"))
        self.assertEqual(len(wd.loots), 1)
        self.assertFalse([c for c in wd.calls if c[2] in ("destroy_item", "sell", "unequip")])

    def test_a_corpse_out_of_reach_times_out_and_everything_has_a_cap(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(0, -20, "Owenblade"), (3, 0, "Owentank")])
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, 40)
        loots = self.events(wd, "loot")
        self.assertEqual([(e["who"], e["ok"]) for e in loots], [("Owentank", True), ("Owenblade", False)])
        self.assertEqual(loots[1]["error"], "10 秒没走到")
        wd, w = started(LONG, 0, loot_max_s=5)
        self.fight(wd, w, [(0, -20, "Owenblade"), (3, 0, "Owentank")])
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, 40)
        done = self.events(wd, "loot_done")[0]
        self.assertEqual((done["how"], done["looted"], done["left"]), ("loot_max_s 5 s", 1, 1))
        self.assertEqual(w.phase, "moving", "it walks on")

    def test_a_failed_loot_call_is_noted_and_the_next_corpse_follows(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (-3, 0, "Owentank")])
        wd.loot_answers[wd.corpses[0]["id"]] = RuntimeError("loot: ERR you have no loot rights")
        wd.run(w, 40)
        loots = self.events(wd, "loot")
        self.assertEqual((loots[0]["ok"], "no loot rights" in loots[0]["error"]), (False, True))
        self.assertTrue(loots[1]["ok"])
        self.assertEqual(w.state()["looted"], 1)
        self.assertEqual(w.phase, "moving")

    def test_a_new_fight_ends_the_stage_and_the_next_calm_loots_again(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(0, -20, "Owenblade"), (3, 0, "Owentank")])
        wd.step(w, 5)                                   # calm, looting the blade's corpse
        self.assertEqual(w.wait[0], "loot")
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 2)
        self.assertEqual(w.wait[0], "fight")
        self.assertEqual(self.events(wd, "loot_done")[0]["how"], "interrupted: fight")
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 60)
        self.assertEqual({m for _t, m, _c in wd.loots}, {"Owenblade", "Owentank"})
        self.assertEqual(len(self.events(wd, "loot_scan")), 2)

    def test_after_a_retreat_it_loots_then_stops_as_before(self):
        wd, w = started(LONG, 0)
        wd.run(w, 10)
        wd.retreat, wd.retreat_why = True, "threat 6.1 >= 6.0"
        wd.step(w, 3)
        x, y, z = wd.m["Owentank"]["pos"]
        wd.corpses = [self.corpse(0, (x + 3, y, z), "Owentank")]
        wd.retreat = False
        wd.run(w, 30)
        self.assertEqual(w.phase, "stopped")
        self.assertEqual(w.retreated, {"why": "threat 6.1 >= 6.0"})
        self.assertEqual(len(wd.loots), 1, "looted before the hand-back")
        order = [e["event"] for e in wd.events if e["event"] in ("loot", "loot_done", "stop")]
        self.assertEqual(order, ["loot", "loot_done", "stop"])

    def test_loot_can_be_turned_off_per_move_or_in_the_config(self):
        for w_kw, cfg in (({"loot": False}, {}), ({}, {"loot": 0})):
            wd = World(LONG)
            w = walker(wd, **cfg)
            self.assertTrue(w.start("0:1,2,3", **w_kw)["ok"])
            self.assertFalse(w.state()["loot"])
            self.fight(wd, w, [(3, 0, "Owentank")])
            wd.run(w, 200)
            self.assertEqual(w.phase, "arrived")
            self.assertEqual((wd.loots, wd.sent("look")), ([], []))

    def test_who_loots_a_free_for_all_corpse(self):
        from longmove.engine import loot_corpses
        from longmove import config as cfgmod
        mem = {n: {"life": "alive", "pos": [float(i * 10), 0.0, 0.0]} for i, n in enumerate(NAMES)}
        look = {"entities": [self.corpse(0, (21, 0, 0))]}
        todo, _ = loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS)
        self.assertEqual(todo[0]["who"], "Owenheal", "the nearest (20 yd)")
        mem["Owenheal"]["drinking"] = True
        self.assertEqual(loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS)[0][0]["who"], "Owenfrost",
                         "not one who eats / drinks")
        self.assertEqual(loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS, bag_full={"Owenfrost"})[0][0]["who"],
                         "Owenlight", "not one whose bags are full")
        look = {"entities": [self.corpse(0, (5, 0, 0), "Owenheal")]}
        todo, skipped = loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS)
        self.assertEqual((todo, skipped), ([], [{"name": f"{self.PC} 0", "why": "Owenheal 在吃喝", "who": "Owenheal"}]))

    def test_who_loots_when_lootplus_declined_loot_plus_rule(self):
        """Supervisor msg_32f5906e5ee8 B (msg_499b7a04d9e2): with pick (loot+ declined the handed loot step) a corpse
        that is nobody's goes by loot+'s first-looter rule (loot_pick): the most usable free slots within 15 yd of it
        without a walk along (the main's free - 4, too few: not him), equal: the tank side, the nearest; nobody there:
        the nearest; known room before not known; on a free for all a loot_owner in the party is no owner, one outside
        it still a skip; another loot method: the owner as before; the corpse's level kept for the loot line."""
        from longmove.engine import loot_corpses, loot_pick
        from longmove import config as cfgmod
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (1, 2, 0)}

        def mem(free, **over):
            out = {n: {"life": "alive", "pos": [float(v) for v in pos[n]], "map": 0,
                       "bags": {"free": f, "age_s": 10} if f is not None else None} for n, f in free.items()}
            for n, kw in over.items():
                out[n].update(kw)
            return out
        ffa = {"method": "free_for_all"}
        free = {"Owentank": 6, "Owenlight": 3, "Owenheal": 3, "Owenfrost": 3, "Owenblade": 5}
        p, mp = [1.0, 1.0, 0.0], [0.0, 0.0, 0.0]
        self.assertEqual(loot_pick(mem(free), p, mp, "Owentank", pick=ffa),
                         ("Owenblade", "选 Owenblade：空格 5 最多（15 码内）；Owentank 空格 6，可用 2"))
        self.assertEqual(loot_pick(mem(dict(free, Owentank=10)), p, mp, "Owentank", pick=ffa),
                         ("Owentank", "选 Owentank：空格 10，可用 6 最多（15 码内）"))
        self.assertEqual(loot_pick(mem(dict(free, Owentank=5, Owenblade=3)), p, mp, "Owentank", pick=ffa),
                         ("Owenblade", "选 Owenblade：空格 3 最多（15 码内）；Owentank 空格 5，可用 1 < 2，主力不拾"),
                         "the main kept; equal 3: the tank side, the nearest (Owenblade 1.0 yd, Owenlight 1.4)")
        alone = {"Owentank": {"life": "alive", "pos": [0.0, 0.0, 0.0], "bags": {"free": 4, "age_s": 10}}}
        self.assertEqual(loot_pick(alone, p, mp, "Owentank"), (None, "Owentank 空格 4，可用 0 < 2，主力不拾"))
        self.assertEqual(loot_pick(mem({n: 1 for n in pos}), p, mp, "Owentank"), (None, "包满：没有空格够的人能捡"))
        far = [8.0, 0.0, 0.0]                                 # Owenheal / Owenfrost would need the main along
        self.assertEqual(loot_pick(mem(dict(free, Owenheal=22, Owenblade=1)), far, mp, "Owentank")[0], "Owenlight")
        self.assertEqual(loot_pick(mem(dict(free, Owenheal=22)), [1.0, 0.0, 0.0], mp, "Owentank")[0], "Owenheal",
                         "within 4 yd of the main: no walk along")
        stale = mem(dict(free, Owenlight=None, Owenblade=None), Owentank={"pos": [40.0, 0.0, 0.0]},
                    Owenheal={"pos": [30.0, 0.0, 0.0]}, Owenfrost={"pos": [31.0, 0.0, 0.0]})
        self.assertEqual(loot_pick(stale, [16.0, 0.0, 0.0], mp, "Owentank"),
                         ("Owenheal", "选 Owenheal：15 码内不用陪走的人空格都读不到，选空格读得到的里最近的（14 码）；Owentank 空格 6，可用 2"),
                         "known room 14 yd off (needs the main along) before not known within 15 yd")
        self.assertEqual(loot_pick(mem(free, Owenblade={"drinking": True}), p, mp, "Owentank", bag_full={"Owenlight"})[0],
                         "Owenheal", "not drinking, not bag_full (equal 3: Owenheal, then Owenfrost by the order)")
        look = {"entities": [dict(self.corpse(0, (1, 1, 0), "Owentank"), level=18),
                             self.corpse(1, (2, 1, 0), "Stranger"), self.corpse(2, (1, 2, 0))]}
        todo, skipped = loot_corpses(look, mem(free), mp, cfgmod.DEFAULTS, main="Owentank", pick=ffa)
        self.assertEqual([(t["who"], t.get("why"), t.get("level")) for t in todo],
                         [("Owenblade", "选 Owenblade：空格 5 最多（15 码内）；Owentank 空格 6，可用 2", 18),
                          ("Owenblade", "选 Owenblade：空格 3 最多（15 码内；读到 5 格，这次扫描已派他 1 具，每具按 2 格算）；"
                                        "Owentank 空格 6，可用 2", None)],
                         "the scan's count (review-small5-small6-followup low 2): his 5 less 2 for the first; equal 3:"
                         " the tank side, the nearest")
        self.assertEqual(skipped, [{"name": f"{self.PC} 1", "why": "拾取者 Stranger 不在队伍里", "who": "Stranger"}])
        todo, _ = loot_corpses(look, mem(free), mp, cfgmod.DEFAULTS, main="Owentank", pick={"method": "group"})
        self.assertEqual([(t["who"], t.get("why")) for t in todo],
                         [("Owentank", None), ("Owenblade", "选 Owenblade：空格 5 最多（15 码内）；Owentank 空格 4，可用 0 < 2，"
                                                           "主力不拾（读到 6 格，这次扫描已派他 1 具，每具按 2 格算）")],
                         "the owner's corpse counts too")
        todo, _ = loot_corpses(look, mem(free), mp, cfgmod.DEFAULTS, main="Owentank")
        self.assertEqual([(t["who"], t.get("why")) for t in todo], [("Owentank", None), ("Owenblade", None)],
                         "no pick: exactly as before (the owner; the nearest)")

    def test_loot_took_counts_one_slot_per_item(self):
        """The walker's count of what a loot took (review-small5-small6-followup-20261210 low 2): one slot per
        distinct item (its id, else its name), counted high; nothing for an answer without items."""
        from longmove.engine import loot_took
        self.assertEqual(loot_took({"items": [{"id": 1, "count": 2}, {"id": 1}, {"name": "Spider Leg", "count": 2},
                                              {"name": None}, "x"]}), 2)
        self.assertEqual((loot_took({"gold": 3}), loot_took("OK"), loot_took(None), loot_took({"items": None})),
                         (0, 0, 0, 0))

    def test_one_scan_counts_what_it_gave_each_member(self):
        """Review-small5-small6-followup-20261210 low 2, its probe: the main 6 free (usable 2), everyone else 1, three
        corpses within 15 yd: the scan gives the main the nearest one and counts it (min_free 2 of his slots), so the
        other two are skipped for his kept slots instead of all three going to him (bea88af: Owentank x3). The count
        follows the loot order (nearest the main first, whatever the look's order); the nearest of 3 for Owenblade
        (5 free): him twice, then nobody. No pick: no count, exactly as before."""
        from longmove.engine import loot_corpses
        from longmove import config as cfgmod
        pos = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
               "Owenblade": (1, 2, 0)}

        def mem(free):
            return {n: {"life": "alive", "pos": [float(v) for v in pos[n]], "map": 0, "bags": {"free": f, "age_s": 10}}
                    for n, f in free.items()}
        ffa = {"method": "free_for_all"}
        look = {"entities": [self.corpse(2, (3, 3, 0)), self.corpse(0, (1, 1, 0)), self.corpse(1, (2, 1, 0))]}
        todo, skipped = loot_corpses(look, mem(dict({n: 1 for n in pos}, Owentank=6)), [0.0, 0.0, 0.0],
                                     cfgmod.DEFAULTS, main="Owentank", pick=ffa)
        self.assertEqual([(t["name"], t["who"], t["why"]) for t in todo],
                         [(f"{self.PC} 0", "Owentank", "选 Owentank：空格 6，可用 2 最多（15 码内）")])
        kept = "Owentank 空格 4，可用 0 < 2，主力不拾（读到 6 格，这次扫描已派他 1 具，每具按 2 格算）；包满：没有空格够的人能捡"
        self.assertEqual(skipped, [{"name": f"{self.PC} 1", "why": kept}, {"name": f"{self.PC} 2", "why": kept}])
        todo, skipped = loot_corpses(look, mem(dict({n: 1 for n in pos}, Owentank=4, Owenblade=5)), [0.0, 0.0, 0.0],
                                     cfgmod.DEFAULTS, main="Owentank", pick=ffa)
        self.assertEqual([(t["name"], t["who"]) for t in todo], [(f"{self.PC} 0", "Owenblade"), (f"{self.PC} 1", "Owenblade")])
        self.assertEqual(skipped, [{"name": f"{self.PC} 2", "why": "Owentank 空格 4，可用 0 < 2，主力不拾；包满：没有空格够的人能捡"}])
        todo, _ = loot_corpses(look, mem(dict({n: 1 for n in pos}, Owentank=6)), [0.0, 0.0, 0.0], cfgmod.DEFAULTS,
                               main="Owentank")
        self.assertEqual([t["who"] for t in todo], ["Owenblade", "Owenlight", "Owenblade"],
                         "no pick: the nearest member of each, as before")

    # --- loot review 2026-12-07 (review-longmove-loot-20261207.md) ------------------------------------------------
    def test_no_loot_at_a_pier_the_boat_still_takes_everyone(self):
        """Review 1: looting moved the main 28 yd inland at the pier; the boat stage never walks it back."""
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        w = walker(wd)
        w.start("0:650,0,0")
        for _ in range(100):
            wd.step(w)
            if w.seg_i == 1:
                break
        self.assertEqual(w.seg_i, 1)
        self.fight(wd, w, [(-28, 0, "Owentank")], walk=0)
        wd.run(w, 900)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual((wd.loots, wd.sent("look")), ([], []))

    def test_near_the_end_it_loots_then_stops_and_hands_back(self):
        wd, w = started(LONG, 0)
        wd.view_mobs = [{"id": "camp", "name": "Camp Guard", "level": 28, "rank": "normal", "reaction": "hostile",
                         "pos": [398.0, 5.0, 0.0]}]   # the camp at the end: the stop (near_clear, 2026-12-13)
        wd.run(w, 200, each=lambda x: None if d3(x.m["Owentank"]["pos"], (400.0, 0.0, 0.0)) > 60 else
               setattr(x, "travel", "released") or x.m["Owentank"].update(attacked=True))
        self.assertEqual(w.wait[0], "fight")
        x, y, z = wd.m["Owentank"]["pos"]
        wd.corpses = [self.corpse(0, (x + 3, y, z), "Owentank")]
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 30)
        self.assertEqual(w.phase, "stopped")
        self.assertTrue(w.near_target)
        self.assertEqual([e["event"] for e in wd.events if e["event"] in ("loot", "loot_done", "stop")],
                         ["loot", "loot_done", "stop"])

    def test_a_stop_or_a_death_while_looting_ends_the_stage_first_and_halts_the_looter(self):
        for how in ("stop", "death"):
            wd, w = started(LONG, 0)
            self.fight(wd, w, [(0, -25, "Owenblade")])
            wd.step(w, 6)
            self.assertEqual(w.wait[0], "loot")
            moves = len(wd.sent("move_to", "Owenblade"))
            if how == "stop":
                w.request_stop()
            else:
                wd.m["Owenheal"]["life"] = "dead"
            wd.step(w, 1)
            self.assertEqual(w.phase, "stopped", how)
            self.assertEqual([e["event"] for e in wd.events if e["event"] in ("loot_done", "stop")][-2:],
                             ["loot_done", "stop"], how)
            self.assertEqual(self.events(wd, "loot_done")[0]["how"], "the move stopped")
            self.assertEqual(len(wd.sent("move_to", "Owenblade")), moves + 1, "the looter is stopped where it is")

    def test_unread_or_stale_data_while_looting_waits_and_then_goes_on_looting(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(0, -20, "Owenblade")])
        wd.step(w, 5)
        self.assertEqual(w.wait[0], "loot")
        wd.fresh = False
        wd.step(w, 3)                              # small-11 C: the stale wait on the 3rd tick in a row
        self.assertEqual(w.wait[0], "stale")
        wd.fresh = True
        wd.run(w, 30)
        self.assertEqual([m for _t, m, _c in wd.loots], ["Owenblade"])

    def test_someone_hit_in_a_hold_ends_the_stage_and_the_walk_goes_on(self):
        """Review 3: walking between corpses kept module 2's hold going while the party took hits."""
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(0, -25, "Owenblade"), (0, 26, "Owenlight")])
        wd.step(w, 6)
        self.assertEqual(w.wait[0], "loot")
        wd.travel, wd.m["Owenfrost"]["attacked"] = "hold", True
        wd.step(w, 1)
        self.assertEqual(self.events(wd, "loot_done")[0]["how"], "attacked: Owenfrost")
        self.assertNotEqual((w.wait or ("",))[0], "loot")
        self.assertEqual(w.phase, "moving")

    def test_a_failed_look_means_no_loot_and_the_walk_goes_on(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank")])
        wd.look_error = RuntimeError("look: ERR busy")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertIn("look", self.events(wd, "loot_scan")[0]["error"])
        self.assertEqual(wd.loots, [])

    def test_bag_full_from_the_note_alone_and_master_loot_are_recorded(self):
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (-3, 0, "Owentank")])
        wd.loot_answers[wd.corpses[0]["id"]] = {"gold": 0, "items": [], "all_stored": False,
                                                "note": "bag full — some items not looted",
                                                "master_loot": [{"slot": 0, "id": 2589, "name": "Linen Cloth"}]}
        wd.run(w, 40)
        first = self.events(wd, "loot")[0]
        self.assertEqual((first.get("bag_full"), first.get("master_loot")), (True, ["Linen Cloth"]))
        self.assertEqual(w.state()["bag_full"], ["Owentank"])
        from longmove.engine import brief_of
        self.assertEqual(brief_of(w.state())["bag_full"], ["Owentank"], "the executor sees it when it wakes")

    def test_a_corpse_looted_this_move_is_not_looted_or_counted_again(self):
        """Review 5: after an interrupted stage the re-scan looted a corpse with items left again and counted it."""
        wd, w = started(LONG, 0)
        self.fight(wd, w, [(3, 0, "Owentank"), (0, -25, "Owenblade")])
        wd.loot_answers[wd.corpses[0]["id"]] = {"gold": 3, "items": [], "remaining": [
            {"name": "Quest Thing", "reason": "unique"}], "all_stored": False}
        wd.step(w, 6)
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"
        wd.step(w, 2)
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 60)
        self.assertEqual(sorted(m for _t, m, _c in wd.loots), ["Owenblade", "Owentank"])
        self.assertEqual(w.state()["looted"], 2)

    def test_after_a_retreat_the_enemy_margin_is_wider_and_elites_count_double(self):
        from longmove.engine import loot_corpses
        from longmove import config as cfgmod
        mem = {n: {"life": "alive", "pos": [0.0, 0.0, 0.0]} for n in NAMES}
        corpse = self.corpse(0, (10, 0, 0), "Owentank")
        mob = {"id": "9", "kind": "creature", "alive": True, "reaction": "hostile", "pos": [40.0, 0.0, 0.0],
               "rank": "normal"}
        look = {"entities": [corpse, mob]}
        self.assertEqual(len(loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS)[0]), 1, "30 yd off: fine")
        self.assertEqual(loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS, enemy_yd=40)[0], [], "after a retreat")
        look = {"entities": [corpse, dict(mob, rank="elite")]}
        self.assertEqual(loot_corpses(look, mem, [0.0, 0.0, 0.0], cfgmod.DEFAULTS)[0], [], "an elite 30 yd off")
        wd, w = started(LONG, 0)
        wd.run(w, 10)
        wd.retreat, wd.retreat_why = True, "threat 6.1 >= 6.0"
        wd.step(w, 3)
        x, y, z = wd.m["Owentank"]["pos"]
        wd.corpses = [self.corpse(0, (x + 3, y, z), "Owentank")]
        wd.hostiles = [{"id": "91", "kind": "creature", "alive": True, "reaction": "hostile", "pos": [x + 33, y, z]}]
        wd.retreat = False
        wd.run(w, 30)
        self.assertEqual(self.events(wd, "loot_scan")[0]["enemy_yd"], 40)
        self.assertEqual(wd.loots, [])

    def test_the_rest_comes_first_then_the_loot(self):
        """Review 8: looting moved the healer while it healed after the fight; after the rest nobody needs it."""
        wd, w = started(LONG, 0, **START_OFF)
        self.fight(wd, w, [(0, 12, "Owenheal")])
        wd.m["Owenlight"]["hp_pct"] = 50
        wd.step(w, 8)
        self.assertEqual(w.wait[0], "rest")
        self.assertEqual(wd.loots, [])
        wd.m["Owenlight"]["hp_pct"] = 90
        t_ok = wd.now
        wd.run(w, 40)
        self.assertEqual([m for _t, m, _c in wd.loots], ["Owenheal"])
        self.assertGreaterEqual(wd.loots[0][0], t_ok)
        order = [e["event"] for e in wd.events if e["event"] in ("loot", "resume")]
        self.assertEqual(order[:2], ["loot", "resume"], "loot, then the resume event and the walk")


class Notify(unittest.TestCase):
    """User 2026-12-07 via the Supervisor: "实现一个支持 orca cli 发消息的能力，原有的能力不变，是做扩展": a start's
    notify sends one Orca message when the move ends; without it nothing changes."""
    TO, SUP = "term_exec-0001", "term_0a4d5663-b194-42d0-8963-a2a310fb77c7"

    def world(self, answers=None):
        wd = World(LONG)
        wd.sent_msgs = []
        answers = list(answers or [])

        def notify(to, subject, body, reply_to=None):
            wd.sent_msgs.append((to, subject, body, reply_to))
            a = answers.pop(0) if answers else {"ok": True, "message_id": f"msg_{len(wd.sent_msgs):04d}"}
            if isinstance(a, Exception):
                raise a
            return a
        wd.notify = notify
        return wd

    def test_the_end_sends_one_handoff_with_the_result_and_a_copy_when_asked(self):
        wd = self.world()
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0", notify={"to": self.TO, "subject_prefix": "[trip 1] ", "cc": True})["ok"])
        self.assertEqual(w.state()["notify"], {"to": self.TO, "state": "armed"})
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        w.flush_notify(5)
        self.assertEqual([(m[0], m[1], m[3]) for m in wd.sent_msgs],
                         [(self.TO, "[trip 1] longmove arrived: 0:400,0,0", None),
                          (self.SUP, "[trip 1] longmove arrived: 0:400,0,0", None)])
        body = wd.sent_msgs[0][2]
        for part in ("phase arrived: ", "main Owentank at 0:", "yd from the destination", "took ", "eta ",
                     "seq ", "/api/longmove?brief=1", 'brief {"phase": "arrived", "done": true'):
            self.assertIn(part, body)
        st = w.state()["notify"]
        self.assertEqual((st["state"], st["how"], st["message_id"], st["cc"]), ("sent", "handoff", "msg_0001", "sent"))
        self.assertEqual([(e["event"], e["how"]) for e in wd.events if e["event"].startswith("notify")],
                         [("notify", "handoff"), ("notify", "cc")])

    def test_a_stop_notifies_too_and_a_reply_to_answers_that_message(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "reply_to": "msg_ab12cd34"})
        wd.run(w, 5)
        w.request_stop()
        wd.run(w, 2)
        self.assertEqual(w.phase, "stopped")
        w.flush_notify(5)
        self.assertEqual([(m[0], m[1], m[3]) for m in wd.sent_msgs],
                         [(self.TO, "longmove stopped: 0:400,0,0", "msg_ab12cd34")])
        self.assertEqual(w.state()["notify"]["how"], "reply")

    def test_a_failed_reply_falls_back_to_a_handoff_and_a_failed_send_changes_nothing_in_the_move(self):
        wd = self.world([{"ok": False, "error": "orca exit 1: unknown message"}])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "reply_to": "msg_ab12cd34"})
        wd.run(w, 200)
        w.flush_notify(5)
        self.assertEqual([m[3] for m in wd.sent_msgs], ["msg_ab12cd34", None], "reply, then the handoff")
        self.assertEqual(w.state()["notify"]["state"], "sent")
        wd = self.world([RuntimeError("orca gone"), {"ok": False, "error": "orca did not answer in 10 s"}])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "reply_to": "msg_ab12cd34", "cc": True})
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", "the move never waits for or depends on the message")
        w.flush_notify(5)
        self.assertEqual([m[3] for m in wd.sent_msgs], ["msg_ab12cd34", None, None],
                         "review 3: a reply that raises still leads to the handoff, and the copy still goes")
        st = w.state()["notify"]
        self.assertEqual((st["state"], st["cc"]), ("failed", "sent"))
        self.assertIn("orca gone", st["error"])
        self.assertIn("did not answer", st["error"])
        self.assertEqual([(e["event"], e["how"]) for e in wd.events if e["event"].startswith("notify")],
                         [("notify_failed", "reply"), ("notify_failed", "handoff"), ("notify", "cc")])
        wd.run(w, 2)
        self.assertEqual(w.phase, "arrived")

    def test_the_tick_never_waits_for_the_message(self):
        """Review 4: a send that hangs leaves the move ended and the state pending; its result comes later."""
        import threading as th
        import time as tm
        gate = th.Event()
        wd = self.world()
        inner = wd.notify

        def slow(*a, **k):
            gate.wait(10)
            return inner(*a, **k)
        wd.notify = slow
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "cc": "term_other-0002"})
        t0 = tm.monotonic()
        wd.run(w, 200)
        self.assertLess(tm.monotonic() - t0, 2.0)
        self.assertEqual((w.phase, w.state()["notify"]["state"]), ("arrived", "pending"))
        gate.set()
        w.flush_notify(5)
        self.assertEqual(w.state()["notify"]["state"], "sent")
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO, "term_other-0002"], "cc to the handle given")

    def test_an_older_moves_result_does_not_change_the_new_moves_notify(self):
        import threading as th
        gate = th.Event()
        wd = self.world()
        inner = wd.notify

        def slow(*a, **k):
            gate.wait(10)
            return inner(*a, **k)
        wd.notify = slow
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        wd.now += 5
        wd.notify = inner
        self.assertTrue(w.start("0:1,2,3", notify={"to": "term_second-0003"})["ok"])
        gate.set()
        for t in list(w.notify_threads):
            t.join(5)
        w._drain_notify()                  # what the next tick does first
        self.assertEqual(w.state()["notify"], {"to": "term_second-0003", "state": "armed"})
        self.assertEqual([e["to"] for e in wd.events if e["event"] == "notify"], [self.TO], "the old one is logged")

    def test_the_service_exit_stops_the_move_and_still_sends_and_logs_the_notice(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        w.closing = True
        w.stop("长途移动程序退出（stop_file）")
        w.flush_notify()
        self.assertEqual(w.phase, "stopped")
        self.assertEqual(wd.sent_msgs[0][1], "longmove stopped: 0:400,0,0")
        self.assertEqual([e["event"] for e in wd.events if e["event"].startswith("notify")], ["notify"])
        self.assertEqual(w.check_start()["ok"], False, "no new move while the service exits")
        import inspect
        from longmove import __main__ as svc
        src = inspect.getsource(svc.main)
        for part in ("walker.closing = True", "walker.flush_notify()", "srv.server_close()", 'cfg["port"] = port',
                     "walker.recover_outbox()", "walker.check_stall(", "walker.abort(why)"):
            self.assertIn(part, inspect.getsource(svc))
        self.assertLess(src.index("walker.closing = True"), src.rindex("shutdown(walker"),
                        "closing before the exit's stop (shutdown: loot+'s B stop, then stop_or_abort)")
        self.assertIn("stop_or_abort(walker", inspect.getsource(svc.shutdown))

    def test_the_tick_logs_the_result_and_without_notify_nothing_is_sent(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        for t in list(w.notify_threads):
            t.join(5)
        wd.run(w, 1)        # the next tick logs it (events stay single-writer)
        self.assertEqual(w.state()["notify"]["state"], "sent")
        self.assertEqual([e["event"] for e in wd.events if e["event"].startswith("notify")], ["notify"])
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 200)
        w.flush_notify(5)
        self.assertEqual(w.phase, "arrived")
        self.assertEqual(wd.sent_msgs, [])
        self.assertNotIn("notify", w.state(), "review 10: no notify key without a notify")
        self.assertNotIn("notify", [k for e in wd.events if e["event"] == "start" for k in e])


class Outbox(unittest.TestCase):
    """User 2026-12-07: "如果longmove过程中异常，不就丢失了唤醒消息吗，所以异常要处理呀": a notify is kept on disk until it
    is sent; a crash / kill is reported by the next start; a failed send is sent again; a hung tick gets a notice."""
    TO = "term_exec-0001"

    def world(self, answers=None, outbox=None):
        wd = Notify().world(answers)
        wd.outbox_in, wd.outbox_saved = list(outbox or []), None
        wd.load_outbox = lambda: [dict(e) if isinstance(e, dict) else e for e in wd.outbox_in]

        def save(entries):
            wd.outbox_saved = [dict(e) for e in entries]
        wd.save_outbox = save
        return wd

    def join(self, w):
        for t in list(w.notify_threads):
            t.join(5)
        w._drain_notify()

    def test_a_move_with_notify_is_kept_armed_with_its_last_state_until_the_notice_is_sent(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        self.assertEqual([(e["state"], e["to"], e["notify"]["to"]) for e in wd.outbox_saved],
                         [("armed", "0:400,0,0", self.TO)])
        wd.run(w, 20)
        last = wd.outbox_saved[0]["last"]
        self.assertEqual((last["phase"], last["segment"]["kind"]), ("moving", "walk"))
        self.assertIn("main_at", last)
        self.assertGreater(wd.outbox_saved[0]["last_t"], wd.outbox_saved[0]["created"])
        wd.run(w, 200)
        self.join(w)
        self.assertEqual(wd.outbox_saved, [], "sent: it leaves the outbox")
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 200)
        self.assertIsNone(wd.outbox_saved, "no notify: no outbox writes")

    def test_a_failed_send_stays_and_goes_out_again_later_without_a_second_copy(self):
        fail = {"ok": False, "error": "orca exit 1: Orca is not running"}
        wd = self.world([fail, {"ok": True, "message_id": "msg_cc01"}, fail])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "cc": "term_copy-0002"})
        wd.run(w, 200)
        self.join(w)
        e = wd.outbox_saved[0]
        self.assertEqual((e["state"], e["tries"], bool(e["sent"].get("main")), e["sent"].get("cc")), ("failed", 1, False, True))
        self.assertEqual(w.state()["notify"]["state"], "failed")
        wd.now = e["next_t"] - 1
        w.tick()
        self.assertEqual(len(wd.sent_msgs), 2, "not before its time")
        wd.now = e["next_t"] + 6
        w.tick()
        self.join(w)
        e2 = wd.outbox_saved[0]
        self.assertEqual((e2["state"], e2["tries"]), ("failed", 2))
        self.assertAlmostEqual(e2["next_t"] - wd.now, 120, delta=2, msg="60 s, then 2x")
        wd.now = e2["next_t"] + 1
        w.tick()
        self.join(w)
        self.assertEqual(wd.outbox_saved, [])
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO, "term_copy-0002", self.TO, self.TO],
                         "the copy went out once")
        self.assertEqual(w.state()["notify"]["state"], "sent")
        self.assertEqual(len([x for x in wd.events if x["event"] == "notify_retry"]), 2)

    def test_it_gives_up_after_notify_tries_and_drops_old_entries(self):
        fail = {"ok": False, "error": "orca exit 1"}
        wd = self.world([fail] * 5)
        w = walker(wd, notify_tries=2)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        self.join(w)
        wd.now = wd.outbox_saved[0]["next_t"] + 1
        w.tick()
        self.join(w)
        self.assertEqual(wd.outbox_saved[0]["state"], "gave_up")
        self.assertTrue([x for x in wd.events if x["event"] == "notify_gave_up"])
        wd.now += 8000
        w.tick()
        self.assertEqual(wd.outbox_saved, [])
        self.assertTrue([x for x in wd.events if x["event"] == "notify_dropped"])

    def test_the_next_start_reports_a_move_a_crash_broke_off_and_resends_what_was_left(self):
        now = 1000.0
        armed = {"id": "a", "move_t0": now - 300, "state": "armed", "notify": {"to": self.TO, "subject_prefix": "[Pi] "},
                 "to": "node:Darkshire", "main": "Owentank", "created": now - 300, "last_t": now - 40, "tries": 0,
                 "sent": {}, "last": {"phase": "moving", "segment": {"n": 2, "of": 3, "kind": "fly"}}}
        pending = {"id": "p", "move_t0": now - 900, "state": "failed", "notify": {"to": "term_other-0003"},
                   "to": "0:1,2,3", "created": now - 900, "ended": now - 800, "tries": 3, "sent": {},
                   "subject": "longmove arrived: 0:1,2,3", "body": "longmove arrived: 0:1,2,3\nphase arrived"}
        old = dict(pending, id="o", created=now - 9000, ended=now - 9000)
        wd = self.world(outbox=[armed, pending, old])
        w = walker(wd)
        sent = w.recover_outbox()
        self.join(w)
        self.assertEqual(len(sent), 2)
        by_to = {m[0]: m for m in wd.sent_msgs}
        crash = by_to[self.TO]
        self.assertEqual(crash[1], "[Pi] longmove stopped: node:Darkshire")
        for part in ("异常结束", "这一趟中断了", "last heartbeat", "40 s before this notice", '"kind": "fly"',
                     "/api/longmove?brief=1"):
            self.assertIn(part, crash[2])
        self.assertTrue(by_to["term_other-0003"][1].startswith("[补发] longmove arrived"), by_to["term_other-0003"][1])
        self.assertIn("notice #", by_to["term_other-0003"][2])
        self.assertEqual(wd.outbox_saved, [], "both sent; the 2.5 h old one dropped")
        self.assertEqual([x["event"] for x in wd.events if x["event"].startswith("notify_")],
                         ["notify_dropped", "notify_recover", "notify_recover"])

    def test_a_stop_that_fails_still_ends_the_move_and_sends_the_notice(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        w.abort("长途移动出错：RuntimeError: boom")
        self.join(w)
        self.assertEqual(w.phase, "stopped")
        self.assertEqual(wd.sent_msgs[0][1], "longmove stopped: 0:400,0,0")
        self.assertIn("boom", wd.sent_msgs[0][2])
        self.assertEqual(wd.outbox_saved, [])
        import inspect
        from longmove import __main__ as svc
        self.assertIn("shutdown(walker", inspect.getsource(svc.main))
        self.assertIn("stop_or_abort(walker", inspect.getsource(svc.shutdown))

    def test_a_target_that_does_not_exist_is_forwarded_to_the_coordinator_once(self):
        """2026-12-07 07:34: a start named term_f7d20604-b194-... (for -b198-); the end notice failed
        terminal_not_found and nobody was woken. Now the coordinator (orca_cc) gets it, with a note, and once."""
        gone = {"ok": False, "error": "orca exit 1: error: terminal_not_found: Terminal term_exec-0001 has no live pane"}
        sup = "term_0a4d5663-b194-42d0-8963-a2a310fb77c7"
        wd = self.world([gone, {"ok": True, "message_id": "msg_fw01"}])
        w = walker(wd, orca_cc=sup)
        w.start("0:400,0,0", notify={"to": self.TO, "cc": True})
        wd.run(w, 200)
        self.join(w)
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO, sup], "no second copy to the same coordinator")
        self.assertTrue(wd.sent_msgs[1][1].startswith(f"[转发：{self.TO} 不存在] longmove arrived"))
        self.assertIn("不存在", wd.sent_msgs[1][2])
        self.assertEqual(wd.outbox_saved, [])
        self.assertEqual([(x["event"], x["how"]) for x in wd.events if x["event"] in ("notify", "notify_failed")],
                         [("notify_failed", "handoff"), ("notify", "forward")])
        wd = self.world([{"ok": False, "error": "orca did not answer in 10 s"}])
        w = walker(wd, orca_cc=sup)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        self.join(w)
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO], "a timeout is retried later, not forwarded")

    # --- review-longmove-notify-outbox-20261207 ------------------------------------------------------------------
    def test_age_counts_from_the_last_sign_of_life_and_an_entry_being_sent_is_never_dropped(self):
        """Review 1: ages were counted from the start: a 2 h trip lost its end notice, a crash 20 s ago was dropped."""
        now = 1000.0
        armed = {"id": "a", "move_t0": now - 9000, "state": "armed", "notify": {"to": self.TO}, "to": "node:X",
                 "created": now - 9000, "last_t": now - 20, "tries": 0, "sent": {}}
        wd = self.world(outbox=[armed])
        w = walker(wd)
        self.assertEqual(len(w.recover_outbox()), 1, "a crash 20 s ago after a long trip is reported")
        self.join(w)
        fail = {"ok": False, "kind": "error", "error": "orca exit 1: Orca is not running"}
        wd = self.world([fail, fail])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        w.outbox[0]["created"] = wd.now - 9000          # the trip started 2.5 h ago
        wd.run(w, 200)
        self.join(w)
        e = wd.outbox_saved[0]
        self.assertEqual(e["state"], "failed", "ended just now: kept for its retry")
        e_live = w.outbox[0]
        e_live["sending"] = True
        w.retry_t = None
        wd.now += 8000
        w._outbox_retry(wd.now)
        self.assertIn(e_live, w.outbox, "being sent: never dropped")

    def test_a_timeout_is_sent_once_more_marked_and_then_given_up_and_exit_0_counts_as_delivered(self):
        """Review 2: a timeout may have arrived: one more copy marked [重发], no third one."""
        to = {"ok": False, "kind": "timeout", "error": "orca did not answer in 10 s"}
        wd = self.world([to, to])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        self.join(w)
        wd.now = wd.outbox_saved[0]["next_t"] + 6
        w.tick()
        self.join(w)
        self.assertEqual(len(wd.sent_msgs), 2)
        self.assertTrue(wd.sent_msgs[1][1].startswith("[重发] longmove arrived"))
        self.assertIn("notice #", wd.sent_msgs[1][2])
        self.assertIn("第 2 次发送", wd.sent_msgs[1][2])
        self.assertEqual(wd.outbox_saved[0]["state"], "gave_up")
        wd.now += 2000
        w.tick()
        self.join(w)
        self.assertEqual(len(wd.sent_msgs), 2, "no third copy")

    def test_a_gone_target_without_a_coordinator_is_given_up_at_once_and_a_gone_cc_too(self):
        gone = {"ok": False, "kind": "gone", "error": "orca exit 1: terminal_not_found"}
        wd = self.world([gone])
        w = walker(wd, orca_cc="")
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        self.join(w)
        self.assertEqual((len(wd.sent_msgs), wd.outbox_saved), (1, []), "no retry can help: given up at once")
        self.assertEqual([x.get("kind") for x in wd.events if x["event"] == "notify_failed"], ["gone"])
        self.assertTrue([x for x in wd.events if x["event"] == "notify_gave_up"])
        self.assertEqual(w.state()["notify"]["state"], "gave_up")
        wd = self.world([{"ok": True, "message_id": "msg_main"}, gone])
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "cc": "term_closed-0009"})
        wd.run(w, 200)
        self.join(w)
        self.assertEqual(wd.outbox_saved, [], "the main notice went out; a cc that does not exist is given up")

    def test_after_a_failed_forward_the_retry_only_forwards(self):
        """Review F1: the retry sent the handoff to the gone target again before forwarding again."""
        gone = {"ok": False, "kind": "gone", "error": "orca exit 1: terminal_not_found"}
        err = {"ok": False, "kind": "error", "error": "orca exit 1: Orca is busy"}
        sup = "term_0a4d5663-b194-42d0-8963-a2a310fb77c7"
        wd = self.world([gone, err, {"ok": True, "message_id": "msg_fw"}])
        w = walker(wd, orca_cc=sup)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 200)
        self.join(w)
        wd.now = wd.outbox_saved[0]["next_t"] + 6
        w.tick()
        self.join(w)
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO, sup, sup])
        self.assertEqual(wd.outbox_saved, [])

    def test_a_bad_outbox_entry_is_set_aside_and_the_rest_still_goes_out(self):
        """Review 3: one entry with a wrong type kept the service from starting."""
        good = {"id": "g", "move_t0": 900.0, "state": "failed", "notify": {"to": self.TO}, "to": "0:1,2,3",
                "created": 900.0, "ended": 950.0, "tries": 1, "sent": {}, "subject": "longmove arrived: 0:1,2,3",
                "body": "longmove arrived: 0:1,2,3\nphase arrived"}
        bad = [{"id": "b", "state": "failed", "notify": {"to": self.TO}, "created": "yesterday"}, "junk",
               {"id": "c", "state": "armed", "notify": "term_x"}]
        wd = self.world(outbox=[good] + bad)
        w = walker(wd)
        self.assertEqual(len(w.recover_outbox()), 1)
        self.join(w)
        self.assertEqual(len([x for x in wd.events if x["event"] == "outbox_bad"]), 3)
        self.assertEqual(wd.outbox_saved, [])

    def test_recover_gives_a_failed_or_given_up_entry_one_more_try_and_writes_nothing_without_entries(self):
        """Review 12 / 13."""
        fail = {"ok": False, "kind": "error", "error": "orca exit 1"}
        gave = {"id": "g", "move_t0": 900.0, "state": "gave_up", "notify": {"to": self.TO}, "to": "0:1,2,3",
                "created": 900.0, "ended": 950.0, "tries": 6, "sent": {}, "subject": "s", "body": "s\nb"}
        wd = self.world([fail], outbox=[gave])
        w = walker(wd)
        w.recover_outbox()
        self.join(w)
        self.assertEqual((len(wd.sent_msgs), wd.outbox_saved[0]["state"]), (1, "gave_up"), "one try, not six")
        wd = self.world()
        w = walker(wd)
        w.recover_outbox()
        self.assertIsNone(wd.outbox_saved, "nothing to recover: no write")

    def test_abort_halts_the_main_and_ends_the_loot_stage(self):
        """Review 14."""
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        moves = len(wd.sent("move_to", "Owentank"))
        w.lt = {"t0": wd.now, "queue": [], "cur": None, "done": 0, "failed": 0}
        w.abort("长途移动出错：boom")
        self.join(w)
        self.assertEqual(len(wd.sent("move_to", "Owentank")), moves + 1)
        self.assertIsNone(w.lt)
        self.assertTrue([x for x in wd.events if x["event"] == "loot_done" and x["how"] == "aborted"])

    def test_a_failed_outbox_write_shows_in_the_state_and_is_logged_once(self):
        """Review 9."""
        wd = self.world()

        def broken(entries):
            raise OSError("disk full")
        wd.save_outbox = broken
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        self.assertIn("disk full", w.state()["outbox_error"])
        wd.run(w, 5)
        self.assertEqual(len([x for x in wd.events if x["event"] == "outbox_save_failed"]), 1)

    def wait_inbox(self, w, n=1):
        import time as tm
        for _ in range(100):
            if len(w.notify_inbox) >= n:
                return
            tm.sleep(0.02)

    def test_a_stall_notice_to_a_gone_target_is_forwarded_and_a_timeout_is_not_resent(self):
        sup = "term_0a4d5663-b194-42d0-8963-a2a310fb77c7"
        wd = self.world([{"ok": False, "kind": "gone", "error": "terminal_not_found"}, {"ok": True}])
        w = walker(wd, orca_cc=sup)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        self.assertTrue(w.check_stall(wd.now + 130))
        self.wait_inbox(w)
        self.assertEqual([m[0] for m in wd.sent_msgs], [self.TO, sup])
        self.assertTrue(wd.sent_msgs[1][1].startswith(f"[转发：{self.TO} 不存在] longmove stalled"))
        wd = self.world([{"ok": False, "kind": "timeout", "error": "orca did not answer in 10 s"}])
        w = walker(wd, notify_retry_s=10)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        self.assertTrue(w.check_stall(wd.now + 130))
        self.wait_inbox(w)
        self.assertEqual(len(wd.sent_msgs), 1, "a timeout may have arrived: no second copy")

    def test_a_stall_retry_is_dropped_when_the_move_went_on_and_replans_get_three_times_the_limit(self):
        from unittest import mock
        wd = self.world([{"ok": False, "kind": "error", "error": "orca exit 1"}])
        w = walker(wd, notify_retry_s=10)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        with mock.patch("longmove.engine.time.sleep", lambda s: setattr(w, "tick_t", wd.now + 500)):
            self.assertTrue(w.check_stall(wd.now + 130))
            self.wait_inbox(w)
        self.assertEqual(len(wd.sent_msgs), 1, "the tick went on before the retry: no stale second notice")
        self.assertEqual(w.notify_inbox[-1][1][-1]["how"], "stall_skipped")
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        wd.run(w, 5)
        w.busy = "重新规划路线"
        self.assertFalse(w.check_stall(wd.now + 200), "planning again: 3 x tick_stall_s")
        self.assertTrue(w.check_stall(wd.now + 400))
        self.wait_inbox(w)
        self.assertIn("重新规划路线", wd.sent_msgs[0][2])

    def test_an_outbox_failure_inside_a_tick_never_stops_the_move(self):
        from unittest import mock
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO})
        with mock.patch.object(w, "_outbox_beat", side_effect=RuntimeError("boom")), \
                mock.patch.object(w, "_outbox_retry", side_effect=KeyError("x")):
            wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue([x for x in wd.events if x["event"] == "outbox_error"])

    def test_a_tick_that_hangs_gets_one_stall_notice(self):
        wd = self.world()
        w = walker(wd)
        w.start("0:400,0,0", notify={"to": self.TO, "subject_prefix": "[Pi] "})
        wd.run(w, 5)
        self.assertFalse(w.check_stall(wd.now + 60), "not yet")
        self.assertTrue(w.check_stall(wd.now + 130))
        self.assertFalse(w.check_stall(wd.now + 200), "once a move")
        import time as tm
        for _ in range(50):
            if wd.sent_msgs:
                break
            tm.sleep(0.05)
        self.assertEqual(wd.sent_msgs[0][1], "[Pi] longmove stalled: 0:400,0,0")
        self.assertEqual(w.phase, "moving", "the move is not touched")
        for _ in range(50):
            if w.notify_inbox:
                break
            tm.sleep(0.05)
        w._drain_notify()                  # the next tick logs it (events stay single-writer)
        self.assertEqual([(x["event"], x["how"]) for x in wd.events if x["event"] == "notify" and x["how"] == "stall"],
                         [("notify", "stall")])


class Service(unittest.TestCase):
    """longmove/__main__.py wiring (review: string checks on its source let 10 of 14 mutations pass): the outbox is
    recovered before anyone can start a move, the watchdog runs, a tick that fails and whose stop fails is aborted,
    the exit stops with closing set, flushes and frees the port; the outbox command holds its lock."""

    def run_main(self, argv, ticks_then_stop=3, lock_pid=None):
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        from longmove import __main__ as svc
        from longmove import config as cfgmod, http as lmhttp
        tmp = Path(tempfile.mkdtemp())
        order = []
        import time as tm
        times = {"start": tm.monotonic()}

        class FakeLive:
            def __init__(self, cfg):
                self.events = []

            def log(self, e):
                self.events.append(e)
                order.append(("log", e.get("event")))

            def close(self):
                order.append("live_close")

        class FW:
            def __init__(self, live, cfg):
                self.phase, self.n, self.closing, self.outbox = "idle", 0, False, []

            def reload_outbox(self):
                order.append("reload")

            def recover_outbox(self):
                order.append("recover")
                times.setdefault("recover", tm.monotonic())
                return []

            def check_stall(self, now):
                order.append("stall_check")

            def tick(self):
                self.n += 1
                order.append("tick")
                if self.n == 1:
                    raise RuntimeError("boom")
                if self.n >= ticks_then_stop:
                    (tmp / "logs" / "longmove.stop").write_text("x", encoding="utf-8")

            def stop(self, why):
                order.append(("stop", "出错" in why, self.closing))
                if "出错" in why:
                    raise RuntimeError("the stop failed too")

            def abort(self, why):
                order.append(("abort", why[:6]))

            def flush_danger(self):
                pass

            def flush_notify(self):
                order.append("flush")

        class Srv:
            def shutdown(self):
                order.append("shutdown")

            def server_close(self):
                order.append("server_close")
        if lock_pid:
            (tmp / "data" / "longmove").mkdir(parents=True)
            (tmp / "data" / "longmove" / "notify_outbox.lock").write_text(f"{lock_pid} x", encoding="utf-8")
        with mock.patch.object(cfgmod, "ROOT", tmp), \
                mock.patch.object(cfgmod, "load", lambda: (dict(cfgmod.DEFAULTS, tick_s=0.5), [])), \
                mock.patch.object(svc, "Live", FakeLive), mock.patch.object(svc, "Walker", FW), \
                mock.patch.object(svc, "WATCHDOG_S", 0.05), mock.patch.object(svc, "LOCK_WAIT_S", 1.0), \
                mock.patch.object(svc, "ParentWatch", lambda pid: type("P", (), {"check": lambda self: False})()), \
                mock.patch.object(lmhttp, "make_server", lambda *a, **k: Srv()), \
                mock.patch.object(lmhttp, "serve_in_thread", lambda srv: order.append("serve")):
            rc = svc.main(argv)
        self.times = times
        return rc, order, tmp

    def test_serve_recovers_first_watches_aborts_a_failed_stop_and_exits_cleanly(self):
        rc, order, _ = self.run_main(["serve", "--quiet", "--port", "18999"])
        self.assertEqual(rc, 0)
        self.assertLess(order.index("reload"), order.index("recover"))
        self.assertLess(order.index("recover"), order.index("serve"), "recovered before anyone can start a move")
        self.assertLess(order.index("serve"), order.index("tick"))
        self.assertIn("stall_check", order, "the watchdog runs")
        first_stop = order.index(("stop", True, False))
        self.assertEqual(order[first_stop + 1][0], "abort", "a failed stop is aborted")
        final = [x for x in order if isinstance(x, tuple) and x[0] == "stop" and not x[1]]
        self.assertEqual(final, [("stop", False, True)], "closing is set before the exit's stop")
        tail = [x for x in order if x in ("flush", "shutdown", "server_close", "live_close")]
        self.assertEqual(tail, ["flush", "shutdown", "server_close", "live_close"])

    def test_the_outbox_command_holds_its_lock_and_logs_what_it_did(self):
        rc, order, tmp = self.run_main(["outbox", "--quiet"])
        self.assertEqual(rc, 0)
        self.assertEqual([x for x in order if x in ("reload", "recover", "flush")], ["reload", "recover", "flush"])
        self.assertIn(("log", "outbox_command"), order)
        self.assertFalse((tmp / "data" / "longmove" / "notify_outbox.lock").exists(), "released")
        import os
        rc, order, _ = self.run_main(["outbox", "--quiet"], lock_pid=os.getppid())
        self.assertEqual(rc, 0)
        self.assertNotIn("recover", order, "another outbox command holds the lock")

    def test_a_service_start_waits_for_a_running_outbox_command_but_not_for_a_stale_lock(self):
        import os
        rc, order, _ = self.run_main(["serve", "--quiet", "--port", "18998"], lock_pid=os.getppid())
        self.assertGreaterEqual(self.times["recover"] - self.times["start"], 0.9,
                                "the recover waited for the lock (LOCK_WAIT_S, 1 s in this test)")
        self.assertLess(order.index("recover"), order.index("serve"))
        import tempfile
        from pathlib import Path
        from longmove import __main__ as svc
        lock = Path(tempfile.mkdtemp()) / "notify_outbox.lock"
        lock.write_text(f"{os.getppid()} x", encoding="utf-8")
        self.assertEqual(svc.lock_holder(lock), os.getppid())
        old = lock.stat().st_mtime - 3600
        os.utime(lock, (old, old))
        self.assertIsNone(svc.lock_holder(lock), "an hour old: stale whatever its pid (a pid reused after a reboot)")
        self.assertTrue(svc.take_lock(lock))
        svc.release_lock(lock)
        self.assertFalse(lock.exists())


def patient_calls(wd, w, refuse=(), during=None):
    """Give World a call_patient like live.Live's: the tools in `refuse` are refused as busy once each (cancelled and
    on_busy asked, `during()` runs as the pause, cancelled asked again, then sent again). -> the list of
    (tool, member, ride stage, the walker method that called) of every patient call."""
    seen, left = [], list(refuse)

    def call_patient(member, tool, on_busy=None, cancelled=None, **a):
        seen.append((tool, member, (w.r or {}).get("stage"), sys._getframe(2).f_code.co_name))
        if tool in left:
            left.remove(tool)
            err = f"{tool}: ERR server busy"
            if (cancelled and cancelled()) or (on_busy is not None and on_busy(
                    member=member, tool=tool, retry=1, wait_s=1.0, error=err) is False):
                raise RuntimeError(err)
            if during:
                during()
            if cancelled and cancelled():
                raise RuntimeError(err)
        return wd.call(member, tool, **a)

    wd.call_patient = call_patient
    return seen


PATIENT_SITES = {("move_to", "_send_step"), ("path_plan", "_plan_walk"), ("flight_map", "_fly")}


class BusyServer(unittest.TestCase):
    """2026-12-07 12:50:02 UTC: the server refused one move_to as busy and the walk stopped 116 yd short (review
    busy-retry): the walker waits out a refusal only where one failure stops the whole move."""

    def test_a_refused_step_is_waited_out_and_the_walk_arrives(self):
        wd = World(LONG)
        w = walker(wd)
        seen = patient_calls(wd, w, refuse=("path_plan", "move_to"))
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        busy = [e for e in w.events if e["event"] == "call_busy"]
        self.assertEqual([(e["tool"], e["member"], e["retry"]) for e in busy],
                         [("path_plan", "Owentank", 1), ("move_to", "Owentank", 1)])
        self.assertTrue(all("seq" in e for e in busy), "in the walker's own events (GET /api/longmove)")
        self.assertEqual(w.state()["busy_retries"], 2)
        from longmove.engine import brief_of
        self.assertEqual(brief_of(w.state())["busy_retries"], 2)
        self.assertEqual({(t, m) for t, m, _, _ in seen}, {("path_plan", "Owentank"), ("move_to", "Owentank")},
                         "only the main's step and path_plan; follow stays one-shot")
        self.assertEqual(len([s for s in seen if s[0] == "move_to"]), len([e for e in wd.events if e["event"] == "step"]))

    def test_only_the_three_stop_on_failure_sites_are_patient(self):
        """review busy-retry item 1 and its follow-up: a pause in a ride's per-member loop gave later members orders
        for the old map; halts, the flight master gathering, loot and the direct-walk check send once as well."""
        seen = []
        # a walk with a fight (halt) and loot (look, move_to, loot)
        lt = Loot("test_each_owner_loots_its_corpse_then_the_walk_goes_on")
        wd = World(LONG)
        w = walker(wd)
        seen.append(patient_calls(wd, w))
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 8)
        x, y, z = wd.m["Owentank"]["pos"]
        wd.m["Owenblade"]["pos"] = [x - 45.0, y, z]       # a straggler: the main halts and waits for it
        lt.fight(wd, w, [(3, 0, "Owentank"), (0, 12, "Owenheal")])
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(wd.loots and [e for e in wd.events if e["event"] == "halt"], "the scene had loot and a halt")
        # the tram (rides)
        wd, _ = Riding.tram_world(self)
        w = walker(wd)
        tram = patient_calls(wd, w)
        w.start("node:Stormwind")
        wd.run(w, 600)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({s[2] for s in tram}, {None}, "nothing patient inside a ride's stages")
        self.assertGreater(len(wd.sent("move_to")), len([s for s in tram if s[0] == "move_to"]))
        seen.append(tram)
        # a flight (the gathering's move_to)
        wd = Flying.flight_world(self)
        w = walker(wd)
        seen.append(patient_calls(wd, w))
        w.start("0:5100,100,10")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        # the direct-walk check of a plan (POST /plan's thread)
        dw = DirectWalk("test_a_flight_detour_longer_than_a_direct_walk_becomes_the_walk")
        wd = dw.detour_world(lambda m, t: {"status": "complete", "total_yd": 1588.0, "checkpoints": line(
            wd.m[m]["pos"], t), "actual_end": dict(zip("xyz", t))})
        w = walker(wd)
        direct = patient_calls(wd, w)
        self.assertTrue(w.make_plan("node:Darkshire")["direct"]["used"])
        self.assertEqual(direct, [], "make_plan's path_plan is one-shot")
        self.assertEqual({(t, site) for got in seen for t, _, _, site in got}, PATIENT_SITES)

    def test_flight_map_is_patient_and_fly_is_not(self):
        wd = Flying.flight_world(self)
        w = walker(wd)
        seen = patient_calls(wd, w, refuse=("flight_map",))
        w.start("0:5100,100,10")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({m for t, m, _, _ in seen if t == "flight_map"}, set(NAMES), "each asked once")
        self.assertEqual(len([s for s in seen if s[0] == "flight_map"]), len(NAMES))
        self.assertFalse([s for s in seen if s[0] in ("fly", "follow", "board_transport", "loot", "look")])
        self.assertEqual({c[1] for c in wd.sent("fly")}, set(NAMES))
        self.assertEqual(len([e for e in wd.events if e["event"] == "fly_recheck"]), 1)

    def test_a_fight_that_began_while_flight_map_waited_is_seen_before_anyone_flies(self):
        """review busy-retry follow-up item 1: the fly loop ran on the view from before the pause."""
        wd = Flying.flight_world(self)
        w = walker(wd)

        def hit():
            wd.m["Owenfrost"]["combat"], wd.travel = True, "hold"
        patient_calls(wd, w, refuse=("flight_map",), during=hit)
        w.start("0:5100,100,10")
        wd.run(w, 40)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertFalse(wd.sent("fly"), "nobody flies off while Owenfrost fights")
        self.assertEqual(w.wait[0], "fight")
        wd.m["Owenfrost"]["combat"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({c[1] for c in wd.sent("fly")}, set(NAMES))

    def test_a_stop_asked_for_during_a_pause_keeps_its_reason_and_nobody_flies(self):
        wd = Flying.flight_world(self)
        w = walker(wd)
        patient_calls(wd, w, refuse=("flight_map",), during=lambda: w.request_stop())
        w.start("0:5100,100,10")
        wd.run(w, 60)
        self.assertEqual((w.phase, w.why), ("stopped", "停止（请求）"))
        self.assertFalse(wd.sent("fly"))
        wd = World(LONG)
        w = walker(wd)
        patient_calls(wd, w, refuse=("move_to",), during=lambda: w.request_stop())
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 20)
        self.assertEqual((w.phase, w.why), ("stopped", "停止（请求）"), "not 'move_to 失败'")

    def test_no_pause_once_a_stop_is_asked_for_or_the_service_exits(self):
        wd = World(LONG)
        w = walker(wd)
        patient_calls(wd, w)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        kw = dict(member="Owentank", tool="move_to", retry=1, wait_s=1.0, error="move_to: ERR server busy")
        self.assertTrue(w._busy_note(**kw))
        self.assertFalse(w._cancelled())
        w.request_stop()
        self.assertTrue(w._cancelled())
        self.assertIs(w._busy_note(**kw), False)
        w.stop_req, w.closing = None, True
        self.assertTrue(w._cancelled())
        self.assertEqual(len([e for e in w.events if e["event"] == "call_busy"]), 1)

    def test_deps_without_call_patient_get_the_plain_call(self):
        wd, w = started(LONG, 3)          # World has no call_patient: everything goes through call, as before
        self.assertTrue(wd.sent("move_to", "Owentank"))
        self.assertEqual(w.state()["busy_retries"], 0)
        from longmove.engine import brief_of
        self.assertNotIn("busy_retries", brief_of(w.state()))


def backing_off(wd, pace=3.0, period=1.0, now=False):
    """The collector backs off (Supervisor msg_c559a8784f0f) for World wd: deps.backoff() says so while st["on"] (else
    off; st["stale"]: no fresh record), its rounds come every `period` s (its configured period: they keep it while it
    backs off; 0: a fresh view every tick; the view is the last round's), and
    pace_wait / call keep each member's calls `pace` s apart as live.Live does: a call that comes sooner waits there
    (the clock moves on, the world does not: a blocked tick) and is listed in st["blocked"] with the walker method
    that sent it. now: deps.call_now too (live.Live.call_now: sent at once, still the member's last call), each listed
    in st["now"] as (t, member, tool). -> st."""
    import copy
    st = {"on": True, "stale": False, "blocked": [], "last": {}, "frame": None, "frame_t": None, "now": []}
    call0, view0 = wd.call, wd.view

    def backoff():
        if not st["on"]:
            return {"on": False, "stale": st["stale"]}
        return {"on": True, "since": 990.0, "why": "open_files", "poll_s": 1, "configured_s": 1, "pace_s": pace,
                "slowed": ["status", "wide", "quest", "bags"]}

    def pace_wait(member):
        last = st["last"].get(member)
        return max(0.0, last + pace - wd.now) if st["on"] and last is not None else 0.0

    def call(member, tool, **a):
        w = pace_wait(member)
        if w > 1e-9:
            st["blocked"].append((wd.now, member, tool, round(w, 2), sys._getframe(2).f_code.co_name))
            wd.now += w
        st["last"][member] = wd.now
        return call0(member, tool, **a)

    def view():
        if not st["on"] or not period:
            return view0()
        if st["frame_t"] is None or wd.now - st["frame_t"] >= period - 1e-9:
            st["frame"], st["frame_t"] = view0(), wd.now
        return copy.deepcopy(st["frame"])

    wd.backoff, wd.pace_wait, wd.call, wd.view = backoff, pace_wait, call, view
    if now:
        def call_now(member, tool, **a):
            st["now"].append((wd.now, member, tool))
            st["last"][member] = wd.now
            return call0(member, tool, **a)
        wd.call_now = call_now
    return st


def short_gaps(wd, pace=3.0, since=None, st=None):
    """Calls to one member that went out less than pace s after its call before (from `since` on); st (backing_off's
    with now): the calls sent through call_now are not held, so a gap before one of them does not count."""
    at_once = set(st["now"]) if st else set()
    last, out = {}, []
    for t, m, tool, _ in wd.calls:
        if (since is None or t >= since) and m in last and t - last[m] < pace - 1e-6 and (t, m, tool) not in at_once:
            out.append((t, m, tool, round(t - last[m], 2)))
        last[m] = t
    return out


@old_step
class Backoff(unittest.TestCase):
    """Supervisor msg_c559a8784f0f: "longmove 也跟着采集器的退避放慢（退避期间它的读和移动命令间隔也拉到 3 秒级），统一一个退避
    状态，别各自乱重试加重 sidecar 负担". The walker follows deps.backoff (the record's "backoff"): each member's calls
    3 s apart, held for a later tick rather than waited for inside one; the walk only goes slower."""

    def go(self, wd, to="0:400,0,0", ticks=300, **over):
        w = walker(wd, **over)
        self.assertTrue(w.start(to)["ok"])
        wd.run(w, ticks)
        return w

    def test_a_walk_arrives_with_each_member_s_calls_3_s_apart_and_no_call_more(self):
        wd = World(LONG)
        st = backing_off(wd)
        w = self.go(wd)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(short_gaps(wd), [])
        self.assertEqual(st["blocked"], [], "no tick waited: a held call went on a later tick")
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"], "standing for the spacing is not stuck")
        self.assertFalse([e for e in wd.events if e["event"] == "step" and e["again"]],
                         "a view a round old never resends a step the main is walking")
        (plan,) = wd.sent("path_plan")
        self.assertGreaterEqual(wd.sent("move_to", "Owentank")[0][0] - plan[0], 3.0, "the first step a later tick")
        wd0 = World(LONG)
        self.assertEqual(self.go(wd0).phase, "arrived")
        self.assertLessEqual(len(wd.calls), len(wd0.calls), "no call the walk does not need")
        self.assertLessEqual(len(wd.sent("move_to", "Owentank")), len(wd0.sent("move_to", "Owentank")))
        self.assertGreater(wd.now, wd0.now, "it only goes slower")

    def test_no_fresh_record_or_no_backoff_paces_as_before(self):
        """The collector stopped (its last record is stale) or does not back off: the very same calls as a walker
        whose deps know nothing of it."""
        runs = []
        for mode in (None, "stale", "off"):
            wd = World(LONG)
            if mode:
                st = backing_off(wd)
                st["on"], st["stale"] = False, mode == "stale"
            w = self.go(wd, ticks=200)
            self.assertEqual(w.phase, "arrived", w.why)
            self.assertFalse([e for e in w.events if e["event"] == "backoff"], mode)
            runs.append(wd.calls)
        self.assertEqual(runs[1], runs[0])
        self.assertEqual(runs[2], runs[0])
        self.assertTrue(short_gaps(wd), "today's pacing: the first step in the path_plan's tick")

    def test_normal_pacing_again_once_it_ends(self):
        wd = World(LONG)
        st = backing_off(wd)
        w = walker(wd, loot=0)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 20)
        st["on"] = False                                # the collector's record says it ended
        t_end = wd.now
        wd.m["Owentank"]["attacked"], wd.travel = True, "released"   # a fight: then a new path_plan
        wd.step(w, 3)
        wd.m["Owentank"]["attacked"], wd.travel = False, "idle"
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        plans = [c for c in wd.sent("path_plan") if c[0] > t_end]
        self.assertTrue(plans)
        self.assertIn(plans[0][0], [c[0] for c in wd.sent("move_to", "Owentank")], "path_plan and step in one tick")
        ends = [e for e in w.events if e["event"] == "backoff" and e["backoff"] == "end"]
        self.assertEqual([e["how"] for e in ends], ["ended"])

    def test_a_flight_s_two_rounds_each_in_one_tick_3_s_apart(self):
        wd = Flying.flight_world(self)
        st = backing_off(wd)
        w = self.go(wd, to="0:5100,100,10")
        self.assertEqual(w.phase, "arrived", w.why)
        maps, flies = wd.sent("flight_map"), wd.sent("fly")
        self.assertEqual(({c[1] for c in maps}, {c[1] for c in flies}), (set(NAMES), set(NAMES)))
        self.assertEqual((len({c[0] for c in maps}), len({c[0] for c in flies})), (1, 1), "all five in one tick each")
        self.assertGreaterEqual(flies[0][0] - maps[0][0], 3.0)
        self.assertEqual((short_gaps(wd), st["blocked"]), ([], []))

    def test_the_tram_boards_and_leaves_all_five_in_one_tick(self):
        wd, sw_fp = Riding.tram_world(self)
        st = backing_off(wd)
        w = self.go(wd, to="node:Stormwind", ticks=900)
        self.assertEqual(w.phase, "arrived", w.why)
        boards, leaves = wd.sent("board_transport"), wd.sent("leave_transport")
        self.assertEqual(({c[1] for c in boards}, len({c[0] for c in boards})), (set(NAMES), 1))
        self.assertEqual(({c[1] for c in leaves}, len({c[0] for c in leaves})), (set(NAMES), 1))
        for n in NAMES:
            self.assertLess(d3(wd.m[n]["pos"], sw_fp), 30.0, n)
        self.assertEqual((short_gaps(wd), st["blocked"]), ([], []))

    def test_a_boat_boards_with_time_left_judged_on_the_boarding_tick(self):
        pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
        segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                 "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                 "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                walk_seg(3, pier_b, end, "终点")]
        wd = World(segs)
        wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                             move_s=60.0, reach=40.0, seen_yd=5000.0)
        st = backing_off(wd)
        w = self.go(wd, to="0:650,0,0", ticks=900)
        self.assertEqual(w.phase, "arrived", w.why)
        boards = wd.sent("board_transport")
        self.assertEqual(({c[1] for c in boards}, len({c[0] for c in boards})), (set(NAMES), 1))
        self.assertGreaterEqual(wd.vehicle.view(boards[0][0])["departs_in_sec"], 10, "boarded with time left")
        self.assertEqual((short_gaps(wd), st["blocked"]), ([], []))

    def test_a_held_board_waits_a_tick_and_the_car_s_time_is_judged_again(self):
        """The car docks while a member's last call is under 3 s old: nobody boards that tick (all in one tick), the
        next one boards all five if the time left still allows it."""
        wd, _ = Riding.tram_world(self)
        st = backing_off(wd, period=0)
        w = walker(wd)
        w.start("node:Stormwind")
        held, waits = [], []

        def poke(x):            # the car docks next tick: Owenblade gets a call just before, so it is held then
            waits.append(w.wait)
            if (w.r or {}).get("stage") == "station" and not held and not wd.sent("board_transport") \
                    and x.vehicle.view(x.now)["state"] != "docked" and x.vehicle.view(x.now + 1)["state"] == "docked" \
                    and d3(x.vehicle.view(x.now + 1)["pos"], x.m["Owentank"]["pos"]) < 80.0:
                st["last"]["Owenblade"] = x.now
                held.append(x.now)
        wd.run(w, 900, each=poke)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(held, "the scene happened")
        boards = wd.sent("board_transport")
        self.assertEqual(len({c[0] for c in boards}), 1)
        self.assertGreaterEqual(boards[0][0] - held[0], 3.0)
        self.assertLess(boards[0][0] - held[0], 5.0, "the tick after the spacing allows it, the same car")
        self.assertTrue([x for x in waits if x and x[0] == "car" and "后端退避中，Owenblade" in x[1]], waits)

    def test_loot_under_the_backoff(self):
        lt = Loot("test_each_owner_loots_its_corpse_then_the_walk_goes_on")
        wd = World(LONG)
        st = backing_off(wd, period=0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        lt.fight(wd, w, [(3, 0, "Owentank"), (0, 12, "Owenheal")])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual({m for _t, m, _c in wd.loots}, {"Owentank", "Owenheal"})
        self.assertEqual(short_gaps(wd), [])
        self.assertLessEqual({b[4] for b in st["blocked"]}, {"_loot_begin", "_halt_main", "_loot_end"},
                             "only the one-shot calls wait inside a tick")

    def test_slower_rounds_resend_no_step_the_main_walks(self):
        """Rounds of 3 s or 5 s (a collector configured that slow; it keeps its period while it backs off): a step goes
        out again only when a reading taken resend_s after it still shows the main where it stood (the clock alone
        would resend steps the main is walking)."""
        for period in (3.0, 5.0):
            wd = World(LONG)
            st = backing_off(wd, period=period)
            w = self.go(wd, ticks=400)
            self.assertEqual(w.phase, "arrived", (period, w.why))
            self.assertFalse([e for e in wd.events if e["event"] == "step" and e["again"]], period)
            self.assertFalse([e for e in wd.events if e["event"] == "stuck"], period)
            self.assertEqual((short_gaps(wd), st["blocked"]), ([], []), period)

    def test_standing_for_the_spacing_is_not_stuck(self):
        """The main at its step point while its next step is held (here: other calls to it for 9 s in a row)."""
        wd = World(LONG)
        st = backing_off(wd, period=0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 10)
        held = []

        def poke(x):
            if len(held) < 9:
                st["last"]["Owentank"] = x.now
                held.append(x.now)
        wd.run(w, 300, each=poke)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(len(held), 9)
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"])
        self.assertEqual(st["blocked"], [])

    def test_the_next_walk_and_a_truncated_plan_s_rest_are_planned_once_the_spacing_allows(self):
        segs = [walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0), "A"), walk_seg(2, (100.0, 0.0, 0.0), (200.0, 0.0, 0.0))]
        wd = World(segs)
        st = backing_off(wd, period=0)
        w = walker(wd)
        self.assertTrue(w.start("0:200,0,0")["ok"])
        held = []

        def poke(x):            # the first walk is done: a call to the main just now
            if w.seg_i == 1 and not held:
                st["last"]["Owentank"] = x.now
                held.append(x.now)
        wd.run(w, 300, each=poke)
        self.assertEqual(w.phase, "arrived", w.why)
        plans = wd.sent("path_plan")
        self.assertEqual((len(plans), st["blocked"]), (2, []))
        self.assertGreaterEqual(plans[1][0] - held[0], 3.0)
        # a truncated plan: the rest is planned from its end, once the main's spacing allows it
        wd = World(LONG)
        st = backing_off(wd, period=0)
        mid, n = [200.0, 0.0, 0.0], []

        def plan(member, target):
            n.append(target)
            end = mid if len(n) == 1 else target
            return {"status": "truncated" if len(n) == 1 else "complete", "checkpoints": line(wd.m[member]["pos"], end),
                    "actual_end": dict(zip("xyz", end))}
        wd.path_plan = plan
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        held = []

        def near_mid(x):
            if not held and d3(x.m["Owentank"]["pos"], mid) < 14.0:
                st["last"]["Owentank"] = x.now
                held.append(x.now)
        wd.run(w, 300, each=near_mid)
        self.assertEqual(w.phase, "arrived", w.why)
        plans = wd.sent("path_plan")
        self.assertEqual((len(plans), st["blocked"]), (2, []))
        self.assertGreaterEqual(plans[1][0] - held[0], 3.0)

    def test_a_follow_due_while_held_goes_on_a_later_tick(self):
        wd = World(LONG)
        st = backing_off(wd, period=0)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 6)
        x, y, z = wd.m["Owentank"]["pos"]
        wd.m["Owenlight"]["pos"], wd.m["Owenlight"]["follow"] = [x - 20.0, y, z], None   # behind: a follow is due
        held = []

        def poke(x):            # its follow is due next tick: a call to it just now
            if not held and x.now + 1 - w.follow_t.get("Owenlight", -1e9) >= w.cfg["follow_every_s"]:
                st["last"]["Owenlight"] = x.now
                held.append(x.now)
        wd.run(w, 300, each=poke)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(held)
        self.assertEqual(st["blocked"], [])
        self.assertGreaterEqual([c for c in wd.sent("follow", "Owenlight") if c[0] > held[0]][0][0] - held[0], 3.0)

    def test_held_boards_leaves_and_retries_on_rides(self):
        """The ship docks / the tram arrives / a board is tried again while a member's last call is under 3 s old:
        that member waits for a later tick (nobody boards before it can), nobody's call waits inside a tick."""
        def boat():
            pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
            segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                    {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                     "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                     "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                    walk_seg(3, pier_b, end, "终点")]
            wd = World(segs)
            wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                                 move_s=60.0, reach=40.0, seen_yd=5000.0)
            return wd, "0:650,0,0"

        def tram():
            wd, _ = Riding.tram_world(self)
            return wd, "node:Stormwind"

        def at_dock(w, x):                                 # the ship's pier reached: the board comes next tick
            return (w.r or {}).get("stage") == "dock" and not x.sent("board_transport")

        def left_behind(w, x):                             # the first board left Owenblade out
            if (w.r or {}).get("stage") == "board":
                x.no_board = set()
                return True
            return False

        def arriving(w, x):                                # the tram docks at the far station next tick
            car, nxt = x.vehicle.view(x.now), x.vehicle.view(x.now + 1)
            return (w.r or {}).get("stage") == "ride" and car["state"] != "docked" and nxt["state"] == "docked" \
                and d3(nxt["pos"], w.r["origin"]) > 500.0
        for name, make, when, tool, no_board in (("ship board", boat, at_dock, "board_transport", set()),
                                                 ("tram retry", tram, left_behind, "board_transport", {"Owenblade"}),
                                                 ("tram leave", tram, arriving, "leave_transport", set())):
            leave = tool == "leave_transport"
            wd, to = make()
            wd.no_board = set(no_board)
            st = backing_off(wd, period=0, now=leave)
            w = walker(wd)
            w.start(to)
            held = []

            def poke(x, w=w, st=st, held=held, when=when):
                if not held and when(w, x):
                    st["last"]["Owenblade"] = x.now
                    held.append(x.now)
            wd.run(w, 900, each=poke)
            self.assertEqual(w.phase, "arrived", (name, w.why))
            self.assertTrue(held, name)
            mine = [c for c in wd.sent(tool, "Owenblade") if c[0] > held[0]]   # (the failed first board: at the poke)
            self.assertTrue(mine, name)
            if leave:                                      # msg_52ca00475b5e: a leave goes at once, like the stops
                self.assertLess(mine[0][0] - held[0], 3.0, name)
                self.assertEqual(sorted(m for _, m, t in st["now"] if t == tool), sorted(NAMES), name)
                self.assertEqual({t for _, _, t in st["now"]}, {tool}, name)
            else:
                self.assertGreaterEqual(mine[0][0] - held[0], 3.0, name)
            self.assertEqual((short_gaps(wd, st=st), st["blocked"]), ([], []), name)
            if name == "ship board":
                boards = wd.sent("board_transport")
                self.assertEqual(({c[1] for c in boards}, len({c[0] for c in boards})), (set(NAMES), 1), name)

    def test_a_ride_s_leave_goes_at_once_like_the_stops(self):
        """Supervisor msg_52ca00475b5e: "leave_transport 要立刻发，和停止类命令一样不受间隔限制（下船时机错过就会坐回去，代价大，
        调用很少）". A ship's far side: Owenheal's and Owentank's last calls are under a second old when it docks; all
        five leave in the docking tick through deps.call_now, nothing waits. Deps without call_now (older fakes):
        deps.call, which waits for the pace inside the tick (listed as blocked, from the ride's method)."""
        for has_now in (True, False):
            pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
            segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                    {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                     "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                     "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                    walk_seg(3, pier_b, end, "终点")]
            wd = World(segs)
            wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                                 move_s=60.0, reach=40.0, seen_yd=5000.0)
            st = backing_off(wd, period=0, now=has_now)
            w = walker(wd)
            w.start("0:650,0,0")
            held = []

            def poke(x, w=w, st=st, held=held):
                if held or (w.r or {}).get("stage") != "ride":
                    return
                car, nxt = x.vehicle.view(x.now), x.vehicle.view(x.now + 1)
                if car["state"] != "docked" and nxt["state"] == "docked" and d3(nxt["pos"], w.r["origin"]) > 300.0:
                    st["last"].update(Owenheal=x.now, Owentank=x.now)
                    held.append(x.now)
            wd.run(w, 900, each=poke)
            self.assertEqual(w.phase, "arrived", (has_now, w.why))
            self.assertTrue(held, has_now)
            first = min(c[0] for c in wd.sent("leave_transport") if c[0] > held[0])
            if has_now:
                for n in ("Owenheal", "Owentank"):
                    off = [c[0] for c in wd.sent("leave_transport", n) if c[0] > held[0]]
                    self.assertTrue(off and off[0] - held[0] < 2.0, (n, held, off))
                self.assertEqual(st["blocked"], [], "no leave waited")
                self.assertEqual({t for _, _, t in st["now"]}, {"leave_transport"})
                self.assertEqual(short_gaps(wd, st=st), [])
            else:
                self.assertTrue([b for b in st["blocked"] if b[2] == "leave_transport"], "the old fakes: it waits")
                self.assertGreater(first, held[0])

    def test_a_gathering_move_due_while_held_goes_on_a_later_tick(self):
        """At the flight master: Owenblade stands 20 yd off (stuck for a while), its move_to is sent again every
        resend_s + 1 s; each time one is due, a call to it just went out: it waits for a later tick."""
        wd = Flying.flight_world(self)
        st = backing_off(wd)
        w = walker(wd)
        w.start("0:5100,100,10")
        held, gathered = [], {}

        def poke(x):
            f = w.f or {}
            if f.get("stage") != "gather":
                return
            if "t" not in gathered:
                gathered["t"] = x.now
                x.m["Owenblade"]["pos"], x.m["Owenblade"]["stuck"] = [40.0, 0.0, 0.0], True
            if x.now - gathered["t"] >= 16:
                x.m["Owenblade"]["stuck"] = False
            sent = f["sent"].get("Owenblade")
            if sent is not None and len(held) < 3 and x.now + 1 - sent >= w.cfg["resend_s"] + 1 \
                    and (not held or held[-1] < sent):
                st["last"]["Owenblade"] = x.now
                held.append(x.now)
        wd.run(w, 300, each=poke)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(len(held), 3)
        moves = [c[0] for c in wd.sent("move_to", "Owenblade") if c[0] > held[0]]
        for h in held:
            self.assertGreaterEqual(min(t for t in moves if t > h) - h, 3.0, h)
        self.assertEqual((short_gaps(wd), st["blocked"]), ([], []))

    def test_on_deck_too_early_under_the_backoff(self):
        """The one on deck too early leaves it at once (deps.call_now, msg_52ca00475b5e): each walks on deck with its
        last call just sent (held for the pace), its leave still goes out as soon as its flag shows it (a tick late);
        nothing waits inside a tick."""
        wd, deck, seen, end = Riding.deck_world(self, dock_s=18.0)
        st = backing_off(wd, period=0, now=True)
        w = walker(wd, **START_OFF)
        w.start("0:650,0,0")
        on_t = {}

        def deck_held(x):
            before = {n for n, m in x.m.items() if m["aboard"]}
            deck(x)
            for n, m in x.m.items():
                if m["aboard"] and n not in before and n not in on_t:
                    on_t[n] = x.now
                    st["last"][n] = x.now
        wd.run(w, 900, each=deck_held)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [])
        offs = [e for e in wd.events if e["event"] == "off_deck"]
        self.assertTrue(offs)
        early = [c for c in st["now"] if c[0] <= offs[0]["t"] + 1e-6]
        self.assertTrue(early and {c[2] for c in early} == {"leave_transport"}, (offs[0], st["now"]))
        for n in offs[0]["members"]:
            off = [c[0] for c in st["now"] if c[1] == n and c[0] >= on_t[n]]
            self.assertTrue(off and off[0] - on_t[n] < 3.0, (n, on_t[n], off))
        self.assertEqual((short_gaps(wd, st=st), st["blocked"]), ([], []))

    # --- review-mcp-keepalive-final-20261209 (APPROVED, 5 low; Supervisor msg_9760a9a6f6b4) ------------------------
    def test_a_stuck_main_is_judged_stuck_while_its_resends_are_held(self):
        """Item 1: while the collector backs off, the resend of the main's step (it stands resend_s short of its step
        point) is held for the pace; each held resend cleared the stuck history, so a main really stuck was never
        judged stuck (the World replay: 300 s, a move_to every 3 s). Only a held new step (the main at its step point,
        waiting for the next) clears it now: it stops as without the backoff, at most a pace later each strike."""
        for resend in (1.0, 2.0):
            took = {}
            for bo in (False, True):
                wd = World(LONG)
                st = backing_off(wd) if bo else None
                w = walker(wd, resend_s=resend)
                self.assertTrue(w.start("0:400,0,0")["ok"])
                wd.run(w, 6)
                wd.m["Owentank"]["stuck"] = True
                t0 = wd.now
                wd.run(w, 300)
                self.assertEqual(w.phase, "stopped", (resend, bo, w.why))
                self.assertIn("卡住", w.why)
                self.assertEqual([e["how"] for e in wd.events if e["event"] == "stuck"], ["still"] * 3, (resend, bo))
                took[bo] = wd.now - t0
                if bo:
                    self.assertEqual(short_gaps(wd), [], resend)
            self.assertLessEqual(took[True], took[False] + 3.0 * config.DEFAULTS["max_strikes"], (resend, took))

    def test_the_stop_of_a_looter_goes_at_once_like_the_halt(self):
        """Item 4, msg_9760a9a6f6b4: "拾取结束时停下拾取人也豁免 3 秒限制（和停下主力一样，停止类命令都立刻发）". The move stops
        while Owenblade walks to its corpse and its and the main's last calls are under a second old: the halt of the
        main and the stop of the looter go out in the stop's tick through deps.call_now, nothing waits; these two are
        all the call_now calls. Deps without call_now (older fakes): deps.call, which waits for the pace."""
        lt = Loot("test_each_owner_loots_its_corpse_then_the_walk_goes_on")
        for has_now in (True, False):
            wd = World(LONG)
            st = backing_off(wd, period=0)
            now_calls = []
            if has_now:
                def call_now(member, tool, wd=wd, st=st, now_calls=now_calls, **a):
                    now_calls.append((wd.now, member, tool))
                    st["last"][member] = wd.now
                    return World.call(wd, member, tool, **a)
                wd.call_now = call_now
            w = walker(wd)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            lt.fight(wd, w, [(0, -25, "Owenblade")])
            for _ in range(30):
                wd.step(w)
                if w.lt and w.lt["cur"] and w.lt["cur"].get("sent") is not None:
                    break
            self.assertEqual((w.wait[0], w.lt["cur"]["who"]), ("loot", "Owenblade"), has_now)
            wd.advance()
            st["last"].update(Owenblade=wd.now - 0.5, Owentank=wd.now - 1.0)
            t_stop = wd.now
            w.request_stop()
            w.tick()
            self.assertEqual(w.phase, "stopped", has_now)
            stops = [c for c in wd.sent("move_to") if c[0] >= t_stop]
            self.assertEqual([c[1] for c in stops], ["Owentank", "Owenblade"], has_now)
            blade = wd.m["Owenblade"]["pos"]
            self.assertLess(d3(wd.last_move("Owenblade"), blade), 1.0, "stopped where it stands")
            if has_now:
                self.assertEqual(now_calls, [(t_stop, "Owentank", "move_to"), (t_stop, "Owenblade", "move_to")])
                self.assertEqual(st["blocked"], [], "no stop waited")
            else:
                self.assertEqual([b[4] for b in st["blocked"]], ["_halt_main", "_loot_end"], "the old way: both waited")

    def test_a_failed_leave_is_tried_again_a_pace_later_in_the_backoff(self):
        """review-lows1-20261209 item 5: the first leave on the far side goes at once (msg_52ca00475b5e), but one the
        server refused is tried again pace_s later while the collector backs off (each tick before: 14 in 13 s);
        without the backoff each tick as always. On deck too early with resend_s 1 (its re-leave every resend_s + 1 =
        2 s): in the backoff pace_s apart."""
        def ship():
            pier_a, pier_b, end = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)
            segs = [walk_seg(1, (0, 0, 0), pier_a, "Menethil"),
                    {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(pier_a), "map": 0},
                     "to": {"name": "Auberdine", "pos": list(pier_b), "map": 0},
                     "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
                    walk_seg(3, pier_b, end, "终点")]
            wd = World(segs)
            wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                                 move_s=60.0, reach=40.0, seen_yd=5000.0)
            return wd
        for bo in (True, False):
            wd = ship()
            st = backing_off(wd, period=0, now=True) if bo else None
            w = walker(wd)
            w.start("0:650,0,0")
            fail = {}

            def poke(x, w=w, fail=fail):
                if "t" not in fail and (w.r or {}).get("stage") == "ride":
                    car, nxt = x.vehicle.view(x.now), x.vehicle.view(x.now + 1)
                    if car["state"] != "docked" and nxt["state"] == "docked" and d3(nxt["pos"], w.r["origin"]) > 300:
                        fail["t"] = x.now + 1                  # it docks next tick: the leaves fail from there
                        x.no_leave = {"Owenblade"}
                if "t" in fail and x.now - fail["t"] >= 9.0:
                    x.no_leave = set()
            wd.run(w, 900, each=poke)
            self.assertEqual(w.phase, "arrived", (bo, w.why))
            tries = [c[0] for c in wd.sent("leave_transport", "Owenblade") if fail["t"] - 1 <= c[0] <= fail["t"] + 9]
            self.assertTrue(tries and tries[0] - fail["t"] <= 1.0, (bo, fail, tries))
            gaps = [round(b - a, 2) for a, b in zip(tries, tries[1:])]
            if bo:
                self.assertTrue(gaps and min(gaps) >= 3.0 - 1e-6, (bo, gaps))
                self.assertEqual(st["blocked"], [])
            else:
                self.assertTrue(gaps and max(gaps) <= 1.0 + 1e-6, (bo, gaps))
        for bo in (True, False):
            wd, deck, seen, end = Riding.deck_world(self, dock_s=20.0)
            wd.no_leave = {"Owentank"}
            st = backing_off(wd, period=0, now=True) if bo else None
            w = walker(wd, resend_s=1.0)
            w.start("0:650,0,0")
            wd.run(w, 300, each=deck)
            offs = [c[0] for c in wd.sent("leave_transport", "Owentank")]
            gaps = [round(b - a, 2) for a, b in zip(offs, offs[1:])]
            self.assertTrue(len(offs) >= 2, (bo, offs))
            self.assertEqual(min(gaps) >= 3.0 - 1e-6, bo, (bo, gaps))

    def test_those_already_on_deck_hold_nobody_s_board(self):
        """Item 5 (mutation U): at the board those whose flag has said "on deck" for the settle time count as boarded
        and get no board_transport, so a call to one of them just now holds nobody: the others board in that tick
        (only those still to board are asked whether their spacing allows it). Here the main (on deck) gets a call
        every tick until the board."""
        wd, deck, seen, end = Riding.deck_world(self, dock_s=60.0, lag=False)
        wd.strict_board = True
        st = backing_off(wd, period=0)
        w = walker(wd)
        w.start("0:650,0,0")
        on = {"t": None}

        def early(x):
            car = x.vehicle.view(x.now)
            if on["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "docked":
                on["t"] = x.now                              # on deck at once; the other two 70 yd off
                for n in ("Owentank",) + GUARD_FOLLOW:
                    m = x.m[n]
                    m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                for k, n in enumerate(("Owenlight", "Owenblade")):
                    x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [45.0 - 3 * k, -40.0, 0.0], None, None
            if on["t"] is not None and not x.sent("board_transport"):
                st["last"]["Owentank"] = x.now
            deck(x)
        wd.run(w, 900, each=early)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [])
        boards = wd.sent("board_transport")
        self.assertEqual(sorted(c[1] for c in boards), ["Owenblade", "Owenlight"], "none for those on deck")
        self.assertEqual(len({c[0] for c in boards}), 1)
        self.assertLess(boards[0][0] - on["t"], 30.0, "the first ship")
        (b,) = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(b["members"], sorted(NAMES))
        self.assertEqual(short_gaps(wd), [])

    def test_with_status_every_3_s_a_deck_flag_counts_after_8_s(self):
        """Item 5: while the collector backs off and nobody fights the record's status_s is 3 and the transport flag
        (a status field) shows up to 3 s and a tick late (SlowStatusWorld; the Backoff tests ran with status_s 1). A
        flag counts once it has said the same for 2 + 2 x status_s = 8 s: those on deck early count as boarded 8 s
        after their flag showed (not 4), the others board, all five ride the first ship and get off at the far pier
        (2 + status_s rounds with every flag off)."""
        wd, deck, seen, end = Riding.deck_world(self, dock_s=60.0, slow=True)
        wd.strict_board = True
        st = backing_off(wd, period=0)
        w = walker(wd)
        w.start("0:650,0,0")
        shown, counted, deckers = {}, {}, ("Owentank",) + GUARD_FOLLOW
        on = {"t": None}

        def early(x):
            car = x.vehicle.view(x.now)
            if on["t"] is None and (w.r or {}).get("stage") == "dock" and car["state"] == "docked":
                on["t"] = x.now                              # on deck at once; the other two right by it
                for n in deckers:
                    m = x.m[n]
                    m["aboard"], m["transport"], m["goal"], m["follow"] = car["id"], True, None, None
                for k, n in enumerate(("Owenlight", "Owenblade")):
                    x.m[n]["pos"], x.m[n]["goal"], x.m[n]["follow"] = [70.0 - 3 * k, -8.0, 0.0], None, None
            if on["t"] is not None and w.r:
                v = x.view()
                for n in deckers:
                    if v["members"][n]["transport"] and n not in shown:
                        shown[n] = x.now
                    if n in w.r.get("boarded", ()) and n not in counted:
                        counted[n] = x.now
            deck(x)
        wd.run(w, 900, each=early)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [])
        self.assertEqual(wd.view()["status_s"], 3)
        for n in deckers:
            self.assertGreaterEqual(shown[n] - on["t"], 1.0, (n, "the flag shows late"))
            self.assertGreaterEqual(counted[n] - shown[n], 8.0, n)
            self.assertLess(counted[n] - shown[n], 10.0, n)
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(len({e["t"] for e in boards if e["t"] < on["t"] + 30}), len(boards), "one ship, the first one")
        self.assertFalse(any(m["aboard"] for m in wd.m.values()), "everyone got off at the far pier")
        self.assertEqual(short_gaps(wd), [])

    def test_one_line_when_following_starts_and_ends_at_most_one_a_minute(self):
        wd = World(LONG)
        st = backing_off(wd, period=0)
        st["on"] = False
        w = walker(wd)
        lines = lambda: [e for e in wd.events if e["event"] == "backoff"]   # noqa: E731

        def at(t, on, stale=False):
            while wd.now < t0 + t:
                wd.step(w)
            st["on"], st["stale"] = on, stale
        t0 = wd.now
        wd.step(w, 5)
        self.assertEqual(lines(), [])
        at(5, True)
        wd.step(w)
        (start,) = lines()
        self.assertEqual({k: start[k] for k in ("backoff", "why", "pace_s", "poll_s", "configured_s", "phase")},
                         {"backoff": "start", "why": "open_files", "pace_s": 3.0, "poll_s": 1, "configured_s": 1,
                          "phase": "idle"})
        self.assertEqual(start["since"], "1970-01-01T00:16:30Z")
        self.assertNotIn("flips", start)
        at(15, False)                                     # flaps within the minute: no line of its own
        at(17, True)
        at(80, False, stale=True)                         # the record went stale: the collector stopped
        wd.step(w)
        self.assertEqual(len(lines()), 2)
        end = lines()[1]
        self.assertEqual((end["backoff"], end["how"], end["flips"], end["after_s"]), ("end", "stale", 2, 75.0))
        at(85, True)                                      # back within a minute of that line, gone again: no line
        at(90, False)
        at(150, True)                                     # back again, a minute after the last line: one line
        wd.step(w)
        self.assertEqual([x["backoff"] for x in lines()], ["start", "end", "start"])
        self.assertEqual(lines()[2]["flips"], 2)
        at(155, False)                                    # ends 5 s later: its line waits for the minute
        while wd.now < t0 + 209:
            wd.step(w)
        self.assertEqual(len(lines()), 3)
        wd.step(w, 2)
        last = lines()[3]
        self.assertEqual((last["backoff"], last["how"], last["after_s"], last["late_s"]), ("end", "ended", 5.0, 55.0))


class Parsing(unittest.TestCase):
    def test_node_ids_from_a_flight_map_answer(self):
        self.assertEqual(node_ids({"current": "Menethil", "destinations": [{"node": 4, "name": "Ironforge"},
                                                                           {"node": 6, "cost": 100}]}), {4, 6})
        self.assertEqual(node_ids([{"id": 2}, {"node_id": 9}, {"id": "x"}]), {2, 9})

    def test_config_values_out_of_range_keep_the_defaults(self):
        import json
        import tempfile
        from pathlib import Path
        p = Path(tempfile.mkdtemp()) / "c.json"
        p.write_text(json.dumps({"step_yd": 0, "port": 0, "nope": 1, "healer": "", "tick_s": 0, "max_strikes": 0,
                                 "group_yd": 50, "follow_skip": ["Owenheal"]}), encoding="utf-8")
        cfg, bad = config.load(p)
        self.assertEqual((cfg["step_yd"], cfg["port"], cfg["healer"], cfg["tick_s"], cfg["max_strikes"]),
                         (100.0, 8772, "Owenheal", 1.0, 3))
        self.assertEqual((cfg["group_yd"], cfg["follow_skip"]), (50, ["Owenheal"]))
        self.assertEqual(len(bad), 6)


if __name__ == "__main__":
    unittest.main()
