"""Scenario tests of Owenblade's v1 tree (decide/trees/rogue.py, after 决策树/Owenblade-盗贼-决策树.md part two).
Each round goes the real way: a collector-shaped record -> module 2's pipeline -> the guard -> its executor, whose
game is a fake that answers OK (or a chosen error) and has the rogue's real spellbook (decide/tests/spellbooks.py).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from common import config as common_config
from common.pipeline import Pipeline
from decide import marks, runner, skills
from decide.execute import Executor
from decide.tests.spellbooks import ROGUE
from decide.tests.test_decide import FakeGame
from decide.trees import rogue

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
SS, KICK, SND, EVASION, GOUGE, FEINT, BACKSTAB, EVIS = 1758, 1766, 5171, 5277, 1777, 1966, 2589, 6761
HOME = {"Owentank": (0, 0, 0), "Owenlight": (0, -3, 0), "Owenheal": (-20, 0, 0), "Owenfrost": (-15, 5, 0),
        "Owenblade": (-2, 0, 0)}


def mem(name, hp=100, pos=(0.0, 0.0, 0.0), combat=False, target=None, auras=(), alive=True, energy=100):
    power = ({"type": "energy", "cur": energy, "max": 100, "pct": energy} if name == "Owenblade"
             else {"type": "mana", "cur": 800, "max": 900, "pct": 89})
    return {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": 22, "map": 0, "zone": "Z",
            "pos": [float(v) for v in pos], "hp": {"cur": hp * 4, "max": 400, "pct": hp if alive else 0},
            "power": power, "alive": alive, "life": "alive" if alive else "dead", "combat": combat,
            "attacked": False, "attackers": [], "auras": [{"name": a, "type": "buff", "remaining_sec": 10} for a in auras],
            "status_age_s": 0.2, "target": {"id": target, "name": "Mob " + target} if target else None,
            "seen_by": None, "hostile_aoe": []}


def mob(mid, pos, attacking=None, hp=100, facing=None, cast=None, reaction="hostile", rank="normal"):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    return {"id": mid, "name": "Mob " + mid, "level": 22, "rank": rank, "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": cast,
            "facing": facing, "distance": 5.0, "nearest": "Owentank", "seen_by": {"Owentank": 2.0}}


def casting(at, left_ms, name="Shadow Bolt", interruptible=True):
    """A cast bar at a member (by name) or at a mob (by id)."""
    tgt = {"id": IDS[at], "name": at} if at in IDS else {"id": at, "name": "Mob " + at}
    return {"spell_id": 686, "name": name, "target": tgt, "target_pos": None, "left_ms": left_ms, "channel": False,
            "interruptible": interruptible}


class Sim:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0})
        self.game = FakeGame(book=ROGUE)
        self.ex = Executor("wow_owenze", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        self.guard = runner.Guard("Owenblade", rogue.TREE, self.ex, in_path=self.tmp / "in.json",
                                  out_path=self.tmp / "out.json", log_dir=self.tmp / "logs", clock=lambda: self.now[0],
                                  sleep=lambda s: None, out=lambda s: None, skills=skills.load("Owenblade")[0])
        self.party = {n: mem(n, pos=HOME[n]) for n in IDS}
        self.mobs = []
        self.sent = []

    def set(self, name, **kw):
        cur = self.party[name]
        base = {"hp": cur["hp"]["pct"], "pos": cur["pos"], "combat": cur["combat"], "alive": cur["alive"],
                "target": (cur["target"] or {}).get("id"), "auras": [a["name"] for a in cur["auras"]]}
        if name == "Owenblade":
            base["energy"] = cur["power"]["cur"]
        base.update(kw)
        self.party[name] = mem(name, **base)

    def round(self, dt=1.0):
        self.seq += 1
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": {n: dict(m) for n, m in self.party.items()}, "mobs": list(self.mobs)}
        info = self.pipe.process(rec, self.now[0])["outputs"]["Owenblade"]
        before = len(self.game.acts())
        with mock.patch("decide.runner.settings.of", lambda name: {}):
            d = self.guard.step(info)
        self.sent = self.game.acts()[before:]
        self.now[0] += dt
        return d

    def walked(self, name, points):
        """Trail points `name` walked before (into module 2's queue, oldest first): the real points a walk may use."""
        q = self.pipe.queue(name)
        for k, p in enumerate(points):
            q.add([float(v) for v in p], self.now[0] - len(points) + k, 0)

    def fight(self, mobs, me=None, tank_target=None):
        self.mobs = mobs
        self.set("Owentank", combat=True, target=tank_target)
        if me is not None:
            self.set("Owenblade", pos=me)

    def skip_threat_wait(self, *mob_ids):
        self.guard.memory["threat_held"] = {k: (900.0, 999.0) for k in mob_ids}

    def tank_dead(self, paladin_target=None):
        self.set("Owentank", alive=False, combat=False, target=None)
        self.set("Owenlight", combat=True, target=paladin_target)


def act(d):
    return d["action"] or {}


def by(d):
    return (d["by"] or "").replace("Owenblade/", "", 1)


def fb(d):
    return [f["spell"] for f in act(d).get("fallback") or []]


class Survive(unittest.TestCase):
    def test_evasion_when_hit_below_35(self):
        s = Sim()
        s.fight([mob("X", (-3, 0, 0), "Owenblade")])
        s.set("Owenblade", hp=30)
        d = s.round()
        self.assertEqual((act(d).get("spell"), by(d)), (EVASION, "C_fight/C1_survive"))
        self.assertEqual(s.sent, [("cast", {"spell": EVASION})], "range 0: no target")
        self.assertNotEqual(act(s.round()).get("spell"), EVASION, "cooling (5 min): not again")

    def test_no_evasion_with_its_aura_or_above_35(self):
        s = Sim()
        s.fight([mob("X", (-3, 0, 0), "Owenblade")])
        s.set("Owenblade", hp=30, auras=["Evasion"])
        self.assertNotEqual(act(s.round()).get("spell"), EVASION)
        s = Sim()
        s.fight([mob("X", (-3, 0, 0), "Owenblade")])
        s.set("Owenblade", hp=40)
        self.assertNotEqual(act(s.round()).get("spell"), EVASION)


class Interrupt(unittest.TestCase):
    def test_kick_in_melee(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", cast=casting("Owenheal", 2500))])
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d), by(d)), (KICK, "C", [], "C_fight/C2_interrupt"))

    def test_gouge_fallback_when_the_cast_ends_within_1_5_s(self):
        s = Sim()                                                # C casts at Owenheal (-20, 0): it faces -x, the rogue
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 1000))])
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (KICK, [GOUGE]))
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 1000))])
        s.ex.unavailable["Kick"] = s.now[0] + 8                 # Kick cooling
        self.assertEqual(act(s.round())["spell"], GOUGE)

    def test_kick_cooling_and_time_left_holds(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", cast=casting("Owenheal", 2500))])
        s.ex.unavailable["Kick"] = s.now[0] + 8
        d = s.round()
        self.assertEqual((d["action"], by(d)), (None, "C_fight/C2_interrupt"), "v1: the caster in melee owns the round")

    def test_no_gouge_on_a_controlled_caster(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 1000))])
        marks.write("Owenlight", {"stun": {"C": 9e9}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (KICK, []))

    def test_cast_at_owenheal_first(self):
        s = Sim()
        s.fight([mob("C1", (-1, 1, 0), "Owentank", cast=casting("Owenfrost", 500)),
                 mob("C2", (-1, -1, 0), "Owentank", cast=casting("Owenheal", 2500))])
        self.assertEqual(act(s.round())["target"], "C2")
        s = Sim()
        s.fight([mob("C1", (-1, 1, 0), "Owentank", cast=casting("Owenfrost", 2500)),
                 mob("H", (-1, -1, 0), "Owentank", cast=casting("C1", 500, "Heal"))])
        self.assertEqual(act(s.round())["target"], "C1", "a cast at a member before a heal on a mob")

    def test_not_interruptible_ignored(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", cast=casting("Owenheal", 2500, interruptible=False))])
        self.assertNotEqual(by(s.round()), "C_fight/C2_interrupt")

    def test_walk_to_a_caster_only_when_in_time(self):
        s = Sim()
        s.fight([mob("C", (12, 0, 0), "Owentank", cast=casting("Owenheal", 3000))])   # 14 yd: 2.0 + 0.4 s < 3 s
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"], by(d)), ("move", [12.0, 0.0, 0.0], "C_fight/C2_interrupt"))
        s = Sim()
        s.fight([mob("C", (12, 0, 0), "Owentank", cast=casting("Owenheal", 2300))])   # 2.0 + 0.4 s > 2.3 s: too late
        d = s.round()
        self.assertNotEqual(act(d).get("do"), "move")
        self.assertNotEqual(by(d), "C_fight/C2_interrupt")

    def test_no_walk_to_a_caster_past_30_yd_from_the_tank(self):
        s = Sim()
        s.fight([mob("C", (33, 0, 0), "Owentank", cast=casting("Owenheal", 9000))])   # in time, 33 yd from the tank
        self.assertNotEqual(act(s.round()).get("do"), "move")
        s.set("Owentank", pos=(20, 0, 0))                                              # 13 yd from the tank now
        self.assertEqual(act(s.round()).get("do"), "move")

    def test_the_interrupt_gouge_writes_no_mark(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owentank", 1000))])
        s.ex.unavailable["Kick"] = s.now[0] + 8
        self.assertEqual(act(s.round())["spell"], GOUGE)
        s.round()                                                    # learns it
        self.assertFalse(marks.read_all(s.now[0], s.guard.marks_dir).get("gouge"), "issue 12: nobody is frozen")

    def test_an_idle_caster_buffing_itself_is_left_alone(self):
        buff = casting("I", 1200, "Demon Skin")
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("I", (-2, 3, 0), cast=buff)], tank_target="A")
        self.assertNotEqual(by(s.round()), "C_fight/C2_interrupt", "issue 7: it would be pulled")
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("H", (-2, 3, 0), "Owenfrost", cast=casting("A", 1200, "Heal"))],
                tank_target="A")
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (KICK, "H"),
                         "a caster that fights the party, healing its friend, is kicked")

    def test_no_run_to_a_caster_past_an_idle_mob(self):
        s = Sim()
        s.fight([mob("C", (12, 0, 0), "Owentank", cast=casting("Owenheal", 3000)), mob("I", (5, 1, 0))])
        d = s.round()                                                # the walk from (-2, 0) passes 1 yd from I
        self.assertNotEqual(act(d).get("do"), "move")

    def test_kick_waits_for_the_global_cooldown(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", cast=casting("Owenheal", 2500))])
        s.guard.memory["gcd_until"] = s.now[0] + 1.0
        d = s.round()
        self.assertEqual((d["action"], by(d), s.sent), (None, "C_fight/C2_interrupt", []))
        self.assertEqual(act(s.round())["spell"], KICK)


KIDNEY = 408


class InterruptChain(unittest.TestCase):
    """Supervisor msg_01d4ec619ba4 batch 1 R: Kick -> Kidney Shot (only with 1+ combo points on that mob; a finisher,
    the count goes to 0) -> Gouge (only when the mob faces the rogue: 19 of 44 accepted interrupt Gouges failed
    "facing" on 2026-12-11; GOUGE_INTERRUPT_MS kept). C at (1, 0) casts at Owenheal (-20, 0); the rogue at (-2, 0)."""

    def sim(self, left=1000, facing=math.pi, cp=None):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=facing, cast=casting("Owenheal", left))])
        if cp is not None:
            s.guard.memory.update(cp_target=cp[0], cp=cp[1])
        return s

    def test_kick_kidney_shot_gouge(self):
        d = self.sim(cp=("C", 2)).round()
        self.assertEqual((act(d)["spell"], fb(d), act(d)["target"]), (KICK, [KIDNEY, GOUGE], "C"))
        self.assertEqual([f["target"] for f in act(d)["fallback"]], ["C", "C"], "the same mob")

    def test_kidney_shot_only_with_combo_points_on_that_mob(self):
        self.assertEqual(fb(self.sim(cp=("C", 1)).round()), [KIDNEY, GOUGE], "1 point is enough")
        self.assertEqual(fb(self.sim(cp=("C", 0)).round()), [GOUGE], "none on it")
        self.assertEqual(fb(self.sim(cp=("X", 3)).round()), [GOUGE], "the points are on another mob")
        self.assertEqual(fb(self.sim().round()), [GOUGE])
        self.assertEqual(fb(self.sim(left=2500, cp=("C", 2)).round()), [KIDNEY], "a long cast: no Gouge, Kidney Shot")

    def test_gouge_only_when_the_mob_faces_the_rogue(self):
        """The mob's facing read as rogue.is_behind reads it: within 90 deg of straight at the rogue."""
        got = {f: fb(self.sim(facing=f).round()) for f in (math.pi, math.pi / 2 + 0.3, -math.pi / 2 - 0.3, 0.0,
                                                           math.pi / 2 - 0.3, None)}
        self.assertEqual(got, {math.pi: [GOUGE], math.pi / 2 + 0.3: [GOUGE], -math.pi / 2 - 0.3: [GOUGE],
                               0.0: [], math.pi / 2 - 0.3: [], None: []})

    def test_gouge_front_is_wider_than_60_and_narrower_than_120_deg(self):
        """75 deg off its face: Gouge; 105 deg: none (the front half of 1.12's facing check)."""
        on = fb(self.sim(facing=math.pi - math.radians(75)).round())
        off = fb(self.sim(facing=math.pi - math.radians(105)).round())
        self.assertEqual((on, off), ([GOUGE], []))

    def test_kick_cooling_kidney_shot_first(self):
        s = self.sim(left=2500, cp=("C", 3))
        s.ex.unavailable["Kick"] = s.now[0] + 8
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (KIDNEY, []))
        self.assertEqual(s.sent, [("cast", {"spell": KIDNEY, "target": "C"})])

    def test_an_accepted_kidney_shot_ends_the_combo_points(self):
        """A finisher (rogue.FINISHERS): the 3 points are spent; Kick refused for energy, Kidney Shot went."""
        s = self.sim(left=2500, cp=("C", 3))
        s.game.fail[("cast", KICK)] = "ERR not enough power (energy)"
        d = s.round()
        self.assertEqual([c[1]["spell"] for c in s.sent], [KICK, KIDNEY])
        self.assertTrue(d["result"]["ok"])
        s.round()                                                    # learns it
        self.assertEqual((s.guard.memory["cp"], s.guard.memory["cp_target"]), (0, "C"))
        self.assertIn("Kidney Shot", rogue.FINISHERS)

    def test_a_kick_out_of_sight_skips_the_rest_on_that_mob(self):
        """Executor A2: the same target fails the same way, Kidney Shot and Gouge are not sent (points kept)."""
        s = self.sim(cp=("C", 2))
        s.game.fail[("cast", KICK)] = "ERR no line of sight to target"
        d = s.round()
        self.assertEqual(([c[1]["spell"] for c in s.sent], d["result"]["ok"]), ([KICK], False))
        self.assertEqual([t.get("skip") for t in d["result"]["tried"]], [None, "same_target", "same_target"])
        s.round()
        self.assertEqual(s.guard.memory["cp"], 2, "nothing was spent")

    def test_a_kick_invalid_target_skips_the_rest_on_that_mob(self):
        """Supervisor msg_dd11195372cd option B: Kick is not type-restricted, so "invalid target for that spell" (a mob
        that just died, on this server) still skips Kidney Shot and Gouge on it."""
        s = self.sim(cp=("C", 2))
        s.game.fail[("cast", KICK)] = "ERR invalid target for that spell"
        d = s.round()
        self.assertEqual([t.get("skip") for t in d["result"]["tried"]], [None, "same_target", "same_target"])

    def test_only_what_the_energy_pays(self):
        """Review-skill-fallback-batch1-20261211 item 5: 30 energy pays Kick (25) and Kidney Shot (25), not Gouge (45);
        20 pays none: hold, the caster owns the round (v1); energy not read: all of them."""
        s = self.sim(cp=("C", 2))
        s.set("Owenblade", energy=30)
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (KICK, [KIDNEY]))
        s = self.sim(cp=("C", 2))
        s.set("Owenblade", energy=20)
        d = s.round()
        self.assertEqual((d["action"], by(d), s.sent), (None, "C_fight/C2_interrupt", []))
        s = self.sim(cp=("C", 2))
        s.party["Owenblade"]["power"] = {"type": "energy", "cur": None, "max": 100, "pct": None}
        self.assertEqual(fb(s.round()), [KIDNEY, GOUGE])


class KidneyShotStun(unittest.TestCase):
    """Review-skill-fallback-batch1-20261211 item 2 (Supervisor msg_dd11195372cd): an accepted Kidney Shot writes a stun
    mark (data/marks/Owenblade.json) for 1 s per combo point spent (rank 1, classicdb.ch spell 408) less STUN_MARGIN_S,
    as the paladin's Hammer of Justice (paladin.py learn), so the paladin's rescue skips that mob; a Kidney Shot the
    server reports failed (events) takes the mark back. C at (1, 0) casts at Owenheal; Kick refused for energy."""

    def kidney(self, cp=3, jump=0.0, set_cp=None, dt=1.0):
        s = Sim()
        s.now[0] += jump        # past castwatch.START_LINES_S: a failure line counts
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 2500))])
        s.guard.memory.update(cp_target="C", cp=cp)
        s.game.fail[("cast", KICK)] = "ERR not enough power (energy)"
        t = s.now[0]
        d = s.round(dt=dt)      # dt: when the next round learns it (a 1 s mark less 0.5 s is over a round later)
        self.assertEqual(([c[1]["spell"] for c in s.sent], d["result"]["ok"]), ([KICK, KIDNEY], True))
        if set_cp is not None:
            s.guard.memory["cp"] = set_cp
        return s, t

    def test_the_mark_lasts_the_points_spent(self):
        for cp, secs in ((3, 3.0), (1, 1.0), (5, 5.0)):
            with self.subTest(cp=cp):
                s, t = self.kidney(cp=cp, dt=0.2)
                s.round()                                                 # learns it
                self.assertAlmostEqual(s.guard.memory["marks"]["stun"]["C"], t + secs - rogue.STUN_MARGIN_S)
                self.assertAlmostEqual(marks.read_all(t + 0.2, s.guard.marks_dir)["stun"]["C"],
                                       t + secs - rogue.STUN_MARGIN_S, msg="published: the paladin reads it")
                self.assertEqual(s.guard.memory["cp"], 0)

    def test_a_one_point_mark_is_over_by_the_next_round(self):
        """1 point: 1 s less the margin, learnt a round (1 s) later: nothing left to publish (short, not long)."""
        s, _t = self.kidney(cp=1)
        s.round()
        self.assertNotIn("C", marks.read_all(s.now[0], s.guard.marks_dir).get("stun", {}))

    def test_at_least_one_point(self):
        """The server took it, so there was a point: a count gone to 0 meanwhile still marks 1 s."""
        s, t = self.kidney(cp=2, set_cp=0, dt=0.2)
        s.round()
        self.assertAlmostEqual(s.guard.memory["marks"]["stun"]["C"], t + 1.0 - rogue.STUN_MARGIN_S)

    def test_a_kick_that_went_writes_no_mark(self):
        s = Sim()
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 2500))])
        s.guard.memory.update(cp_target="C", cp=3)
        s.round()
        s.round()
        self.assertEqual((s.guard.memory.get("marks") or {}).get("stun") or {}, {})

    def test_a_kidney_shot_that_failed_after_all_takes_the_mark_back(self):
        s, _t = self.kidney(cp=3, jump=5.0)
        s.game.lines = ["cast failed: Kidney Shot (code 52 SPELL_FAILED_NOT_INFRONT — You must be in front of your target.)"]
        s.round()                                                         # learns it, reads the failure
        self.assertNotIn("C", (s.guard.memory.get("marks") or {}).get("stun") or {})
        self.assertNotIn("C", marks.read_all(s.now[0], s.guard.marks_dir).get("stun", {}))
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines()]
        failed = [x for x in lines if "cast_failed" in x and "ignored" not in x]
        self.assertEqual(len(failed), 1, lines[-5:])
        self.assertIn("stun_mark", failed[0]["cancelled"])

    def test_the_mark_runs_out(self):
        s, t = self.kidney(cp=2)
        s.round()
        self.assertIn("C", s.guard.memory["marks"]["stun"])
        s.now[0] = t + 2.0 - rogue.STUN_MARGIN_S + 0.1
        s.round()
        self.assertNotIn("C", s.guard.memory["marks"].get("stun") or {})


class GougeComboPoint(unittest.TestCase):
    """Review-skill-fallback-batch1-20261211 item 3: an accepted Gouge awards 1 combo point (1.12, classicdb.ch spell
    1776; not verified on this server), so the next interrupt on that mob may carry Kidney Shot; a Gouge the server
    reports failed (facing) gives it back."""

    def gouge(self, jump=0.0):
        s = Sim()
        s.now[0] += jump
        s.fight([mob("C", (1, 0, 0), "Owentank", facing=math.pi, cast=casting("Owenheal", 1000))])
        s.guard.memory.update(cp_target="X", cp=3)                       # points on another mob
        s.ex.unavailable["Kick"] = s.now[0] + 9
        d = s.round()
        self.assertEqual((act(d)["spell"], d["result"]["ok"]), (GOUGE, True))
        return s

    def test_an_accepted_gouge_counts_a_point_on_its_mob(self):
        s = self.gouge()
        s.mobs[0]["cast"] = casting("Owenheal", 2500)                    # a new cast: no Gouge (too long), Kick cooling
        d = s.round()                                                    # learns the Gouge
        self.assertEqual((s.guard.memory["cp_target"], s.guard.memory["cp"]), ("C", 1))
        self.assertEqual(act(d)["spell"], KIDNEY, "1 point on C now: Kidney Shot interrupts")

    def test_a_gouge_that_failed_after_all_gives_its_point_back(self):
        s = self.gouge(jump=5.0)
        s.game.lines = ["cast failed: Gouge (code 52 SPELL_FAILED_NOT_INFRONT — You must be in front of your target.)"]
        s.round()
        self.assertEqual((s.guard.memory["cp_target"], s.guard.memory["cp"]), ("C", 0))
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines()]
        self.assertIn("combo_point", [x for x in lines if "cast_failed" in x and "ignored" not in x][0]["cancelled"])


class ComboPointFixes(unittest.TestCase):
    """Supervisor msg_01d4ec619ba4 batch 1 R: an accepted builder the server then reports failed (events, e.g.
    Backstab not_behind, 16 on 2026-12-11) gives its point back; a refusal "needs combo points" (14 that day) sets the
    count to 0. A at (0, 0) faces +x: the rogue at (-2, 0) stands behind it (Backstab)."""
    NO_CP = "ERR that ability needs combo points on your target (build them with a combo-builder first, and cast it at the same target)"

    def setup(self, jump=0.0):
        s = Sim()
        s.now[0] += jump        # past castwatch.START_LINES_S: a failure line counts (not taken for the last process's)
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0)], me=(-2, 0, 0), tank_target="A")
        s.set("Owentank", pos=(1.5, 0, 0))
        s.skip_threat_wait("A")
        self.assertEqual(act(s.round())["do"], "attack")
        return s

    def test_needs_combo_points_sets_0_then_the_fallback_builder_counts(self):
        s = self.setup()
        s.guard.memory.update(cp_target="A", cp=4)                      # counted 4: Eviscerate
        s.game.fail[("cast", EVIS)] = self.NO_CP
        d = s.round()
        self.assertEqual((act(d)["spell"], [c[1]["spell"] for c in s.sent], d["result"]["ok"]), (EVIS, [EVIS, BACKSTAB], True))
        s.round()                                                       # learns it
        self.assertEqual(s.guard.memory["cp"], 1, "0 from the refusal, then the Backstab's point")

    def test_needs_combo_points_with_nothing_cast_sets_0(self):
        s = self.setup()
        s.guard.memory.update(cp_target="A", cp=4)
        s.game.fail[("cast", EVIS)] = self.NO_CP
        s.game.fail[("cast", BACKSTAB)] = "ERR target is dodging"
        s.game.fail[("cast", SS)] = "ERR target is dodging"
        s.round()
        s.round()
        self.assertEqual(s.guard.memory["cp"], 0)

    def test_another_refusal_keeps_the_count(self):
        s = self.setup()
        s.guard.memory.update(cp_target="A", cp=4)
        for sp in (EVIS, BACKSTAB, SS):
            s.game.fail[("cast", sp)] = "ERR target is dodging"
        s.round()
        s.round()
        self.assertEqual(s.guard.memory["cp"], 4)

    def test_an_eviscerate_writes_no_stun_mark(self):
        """Only Kidney Shot stuns (review-skill-fallback-batch1-20261211 item 2): another finisher marks nothing."""
        s = self.setup()
        s.guard.memory.update(cp_target="A", cp=4)
        d = s.round()
        self.assertEqual((act(d)["spell"], d["result"]["ok"]), (EVIS, True))
        s.round()
        self.assertEqual((s.guard.memory["cp"], (s.guard.memory.get("marks") or {}).get("stun") or {}), (0, {}))

    def test_a_builder_that_failed_after_all_gives_its_point_back(self):
        s = self.setup(jump=5.0)
        d = s.round()
        self.assertEqual((act(d)["spell"], d["result"]["ok"]), (BACKSTAB, True))
        s.game.lines = ["cast failed: Backstab (code 10 SPELL_FAILED_NOT_BEHIND — You must be behind your target.)"]
        s.round()                                                      # learns +1, reads the failure: -1
        self.assertEqual(s.guard.memory["cp"], 0)
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines()]
        failed = [x for x in lines if "cast_failed" in x and "ignored" not in x]
        self.assertEqual(len(failed), 1, lines[-5:])
        self.assertIn("combo_point", failed[0]["cancelled"])

    def test_a_builder_that_landed_keeps_its_point(self):
        s = self.setup(jump=5.0)
        self.assertEqual(act(s.round())["spell"], BACKSTAB)
        s.round()
        self.assertEqual(s.guard.memory["cp"], 1)

    def test_a_failed_builder_takes_back_only_its_own_point(self):
        s = self.setup(jump=5.0)
        s.guard.memory.update(cp_target="A", cp=2)
        self.assertEqual(act(s.round())["spell"], BACKSTAB)
        s.game.lines = ["cast failed: Backstab (code 10 SPELL_FAILED_NOT_BEHIND — You must be behind your target.)"]
        s.round()                                                      # 3 with it, back to 2
        self.assertEqual(s.guard.memory["cp"], 2)

    def test_only_the_point_it_added(self):
        """At 5 points (the cap) a builder adds none: its failure takes none back."""
        s = self.setup(jump=5.0)
        s.guard.memory.update(cp_target="A", cp=5)
        s.ex.unavailable["Eviscerate"] = s.now[0] + 30                  # no finisher now: a builder at 5 cp
        d = s.round()
        self.assertEqual(act(d)["spell"], BACKSTAB)
        s.game.lines = ["cast failed: Backstab (code 10 SPELL_FAILED_NOT_BEHIND — You must be behind your target.)"]
        s.round()
        self.assertEqual(s.guard.memory["cp"], 5, "it added none, it takes none back")


class Protect(unittest.TestCase):
    """W hits Owenheal at (-20, 0): 19 yd from the tank at (0, 0), which cannot reach it. User 2026-12-04: the mob on
    Owenheal is the tank's or the mage's; Owenblade hits it and no longer Gouges it (the mage's damage breaks it)."""

    def setup(self, me=(-17, 0, 0)):
        s = Sim()
        s.fight([mob("W", (-19, 0, 0), "Owenheal", facing=math.pi)], me=me)
        return s

    def test_hits_the_mob_on_the_healer_no_gouge(self):
        s = self.setup()
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"], by(d)), ("attack", "W", "C_fight/C3_protect_healer/hit"))
        spells = [act(s.round()).get("spell") for _ in range(6)]
        self.assertNotIn(GOUGE, spells)
        self.assertTrue({SS, BACKSTAB} & set(spells), f"it hits W: {spells}")
        self.assertFalse(marks.read_all(s.now[0], s.guard.marks_dir).get("gouge"), "no gouge mark")

    def test_far_mob_attack_the_server_walks(self):
        s = self.setup(me=(0, 5, 0))
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"], by(d)), ("attack", "W", "C_fight/C3_protect_healer/hit"))
        self.assertFalse([c for c in s.sent if c[0] == "move_to"], "no move_to: it would cancel the chase")

    def test_the_tank_can_reach_it_hit_it(self):
        s = self.setup()
        s.set("Owentank", pos=(-15, 0, 0))                           # 4 yd from W
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"], by(d)), ("attack", "W", "C_fight/C3_protect_healer/hit"))

    def test_a_cast_refused_for_facing_turns_it_with_an_attack(self):
        s = self.setup()
        self.assertEqual(act(s.round())["do"], "attack")
        for sp in (SS, BACKSTAB):
            s.game.fail[("cast", sp)] = "ERR target needs to be in front of you (facing)"
        d = s.round()
        self.assertIn(act(d)["spell"], (SS, BACKSTAB))
        self.assertFalse(d["result"]["ok"])
        d = s.round()                                                # issue 14: attack first (it turns to the mob)
        self.assertEqual((act(d)["do"], act(d)["target"]), ("attack", "W"))
        self.assertIn("face it", act(d)["why"])
        s.game.fail.clear()
        self.assertIn(act(s.round()).get("spell"), (SS, BACKSTAB), "then the cast again")


class Threat(unittest.TestCase):
    def test_feint_then_step_behind_the_tank(self):
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        s.fight([mob("X", (1, 0, 0), "Owenblade")], me=(0, 0, 0))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], by(d)), (FEINT, "X", "C_fight/C4_threat"))
        d = s.round()                                                # Feint cooling (10 s)
        self.assertEqual((act(d)["do"], by(d)), ("move", "C_fight/C4_threat"))
        self.assertEqual(act(d)["pos"], [10.0, 0.0, 0.0], "where the tank stands (a real point, not computed)")

    def test_a_ranged_mob_on_it_one_walk_to_the_tank_then_no_more(self):
        """review-real-points item 2: a point 4-5 yd from the tank made it move_to its own feet every round."""
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        s.walked("Owentank", [(20, 0, 0), (14.6, 0, 0), (10, 0, 0)])
        s.fight([mob("X", (-10, 0, 0), "Owenblade")], me=(16, 0, 0))   # 26 yd off: no Feint
        d = s.round()
        if act(d).get("do") == "attack":
            d = s.round()
        self.assertEqual(act(d).get("do"), "move")
        to = act(d)["pos"]
        self.assertLessEqual(math.dist(to[:2], (10, 0)), 3.5, f"within 3.5 yd of the tank: {to}")
        s.set("Owenblade", pos=tuple(to))                           # there
        moves = 0
        for _ in range(6):
            moves += act(s.round()).get("do") == "move"
        self.assertEqual(moves, 0, "no more walks once by the tank")

    def chased(self, hp=95, rounds=10):
        """msg_c80c16075d5c (2), 19:27:44-47 STV: one Jungle Stalker on Owenblade follows him to every spot by the tank,
        the tank moving on 6 yd a round; Feint cooling -> [(round, do, by)] and the spot lines."""
        s = Sim()
        s.ex.unavailable["Feint"] = s.now[0] + 60
        me, tank = [0.0, 0.0, 0.0], [12.0, 0.0, 0.0]
        s.set("Owentank", pos=tuple(tank))
        s.fight([mob("J", tuple(me), "Owenblade")], me=tuple(me))
        s.set("Owenblade", hp=hp)
        got = []
        for k in range(rounds):
            d = s.round()
            got.append((k, act(d).get("do"), by(d)))
            if act(d).get("do") == "move":
                me = list(act(d)["pos"])                         # he gets there
            tank = [tank[0] + 6.0, 0.0, 0.0]                     # the tank moves on
            s.set("Owentank", pos=tuple(tank))
            s.set("Owenblade", pos=tuple(me), hp=hp)
            s.mobs = [mob("J", (me[0] - 1.0, 0.0, 0.0), "Owenblade")]   # it follows him and hits again
        logs = [json.loads(x) for x in (s.tmp / "logs" / "decide_Owenblade.jsonl").read_text().splitlines()]
        return got, [r for r in logs if "spot" in r]

    def test_19_27_two_moves_in_3_s_then_he_stands_5_s(self):
        got, spots = self.chased()
        moves = [k for k, do, b in got if do == "move" and b == "C_fight/C4_threat"]
        self.assertEqual(moves[:2], [0, 1], got)
        self.assertTrue(all(k >= 7 for k in moves[2:]), f"no C4 move for 5 s after the 2nd: {moves}")
        stand = [(do, b) for k, do, b in got if 2 <= k <= 6]
        self.assertTrue(stand and all(b == "C_fight/C4_threat" and do in ("attack", "cast") for do, b in stand), stand)
        self.assertTrue(len(moves) >= 3, "and then he may move again")
        hold = [r for r in spots if r["spot"] == "hold"]
        self.assertEqual([(h["rule"], h["moves"], h["hold_s"], h["hp"]) for h in hold][:1], [("C4_threat", 2, 5.0, 95)])

    def test_below_40_pct_he_moves_as_before(self):
        got, spots = self.chased(hp=35)
        self.assertFalse([r for r in spots if r["spot"] == "hold"])
        moves = [k for k, do, b in got if do == "move" and b == "C_fight/C4_threat"]
        self.assertGreaterEqual(len(moves), 5, got)

    def test_near_the_tank_goes_on_to_assist(self):
        s = Sim()
        s.set("Owentank", pos=(3, 0, 0))
        s.fight([mob("X", (1, 0, 0), "Owenblade")], me=(0, 0, 0))
        s.ex.unavailable["Feint"] = s.now[0] + 8
        self.assertNotEqual(by(s.round()), "C_fight/C4_threat")

    def test_tank_dead_no_threat_rule(self):
        s = Sim()
        s.fight([mob("X", (-3, 0, 0), "Owenblade")])
        s.tank_dead(paladin_target="X")
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"], by(d)), ("attack", "X", "C_fight/C5_assist/hit"))


class Assist(unittest.TestCase):
    def test_threat_wait_once_per_mob(self):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0), mob("B", (0, 1, 0), "Owentank", facing=0.0)],
                tank_target="A")
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["action"], by(d)), (None, "C_fight/C5_assist/wait_threat"))
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("attack", "A"), "2.5 s passed")
        s.set("Owentank", target="B")
        self.assertEqual(by(s.round()), "C_fight/C5_assist/wait_threat", "a new mob: its own wait")
        s.set("Owentank", target="A")
        d = s.round()
        self.assertEqual((by(d), act(d).get("target")), ("C_fight/C5_assist/hit", "A"), "A waited once: no wait again")

    def test_no_second_wait_when_the_held_mob_turns_to_the_mage(self):
        # live 15:26-15:27, Rhahk'Zor: the boss turned to the mage and the rogue stopped hitting it twice
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0)], tank_target="A")
        for _ in range(4):
            s.round()                                                     # 2.5 s held by the tank, then hit
        s.mobs = [mob("A", (0, 0, 0), "Owenfrost", facing=0.0)]
        bys = [by(s.round()) for _ in range(3)]
        self.assertNotIn("C_fight/C5_assist/wait_threat", bys, bys)

    def test_wait_until_the_mob_is_on_the_tank(self):
        s = Sim()
        s.fight([mob("A", (0, -2, 0), "Owenlight")], tank_target="A")
        for _ in range(5):
            self.assertEqual(by(s.round()), "C_fight/C5_assist/wait_threat")

    def test_tank_dead_paladin_target_at_once(self):
        s = Sim()
        s.fight([mob("B", (0, -2, 0), "Owenlight"), mob("D", (-3, 0, 0), "Owenfrost")])
        s.tank_dead(paladin_target="B")
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"], by(d)), ("attack", "B", "C_fight/C5_assist/hit"))

    def test_paladin_target_no_good_own_pick(self):
        s = Sim()
        s.fight([mob("D", (-3, 0, 0), "Owenfrost")])
        s.tank_dead(paladin_target=None)
        self.assertEqual(act(s.round())["target"], "D")

    def test_tank_and_paladin_dead_own_pick(self):
        s = Sim()
        s.fight([mob("D", (-3, 0, 0), "Owenfrost"), mob("E", (-10, 0, 0), "Owenfrost")])
        s.tank_dead()
        s.set("Owenlight", alive=False, combat=False)
        self.assertEqual(act(s.round())["target"], "D", "it is the main itself: the nearest mob fighting the party")

    def test_tank_target_not_fighting_holds(self):
        s = Sim()
        s.fight([mob("A", (3, 0, 0)), mob("D", (-3, 0, 0), "Owenfrost")], tank_target="A")
        d = s.round()
        self.assertEqual((d["action"], by(d)), (None, "C_fight/C5_assist/no_target"), "the tank leads: no own pick")

    def test_leash_30_yd_from_the_main(self):
        s = Sim()
        s.set("Owenfrost", pos=(36, 0, 0))
        s.fight([mob("B", (35, -3, 0), "Owenfrost")])
        s.tank_dead(paladin_target="B")                              # Owenlight at (0, -3): B is 35 yd away
        d = s.round()
        self.assertEqual((d["action"], by(d)), (None, "C_fight/C5_assist/leash"))

    def test_never_hits_a_sheep_and_drops_auto_attack_on_it(self):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0)], tank_target="A")
        s.skip_threat_wait("A")
        self.assertEqual(act(s.round())["do"], "attack")
        marks.write("Owenfrost", {"sheep": {"A": 9e9}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        self.assertEqual((act(d)["do"], by(d)), ("stop_attack", "C_fight/C0_drop_controlled"))
        d = s.round()
        self.assertEqual((d["action"], by(d)), (None, "C_fight/C5_assist/target_asleep"))


class Hitting(unittest.TestCase):
    """A at (0, 0) faces +x (the tank at (0, 0) nearby): its back is at (-2, 0)."""

    def setup(self, me=(-2, 0, 0), hp=100, attacking="Owentank"):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), attacking, hp=hp, facing=0.0)], me=me, tank_target="A")
        s.set("Owentank", pos=(1.5, 0, 0))
        s.skip_threat_wait("A")
        return s

    def test_behind_backstab_with_sinister_strike_fallback(self):
        s = self.setup()
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (BACKSTAB, "A", [SS]))

    def test_not_behind_no_walk_round_it_sinister_strike(self):
        """User 2026-12-04 "盗贼不再绕背": beside the mob it stays and hits with Sinister Strike."""
        s = self.setup(me=(0, 2, 0))                                 # beside it (90 deg off its back)
        self.assertEqual(act(s.round())["do"], "attack")
        for _ in range(4):
            d = s.round()
            self.assertNotEqual(act(d).get("do"), "move", "no walk behind the mob")
            if act(d).get("do") == "cast":
                self.assertNotIn(BACKSTAB, [act(d)["spell"]] + fb(d), "not behind: no Backstab")
        self.assertFalse([a for a in s.game.acts() if a[0] == "move_to"])

    def test_mob_on_me_sinister_strike_no_move(self):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owenblade", facing=math.pi)], me=(-1.5, 0, 0))
        s.tank_dead(paladin_target="A")
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (SS, []), "it faces me: no Backstab, no walking round it")

    def test_out_of_melee_attack_resent_every_4_s(self):
        s = self.setup(me=(-12, 0, 0))
        got = [act(s.round()).get("do") for _ in range(6)]
        self.assertEqual(got, ["attack", None, None, None, "attack", None], "the server chases; no move of its own")

    def test_all_combo_spells_short_of_energy_holds(self):
        s = self.setup()
        s.round()
        for n in ("Backstab", "Sinister Strike"):
            s.ex.unavailable[n] = s.now[0] + 3
        d = s.round()
        self.assertEqual((d["action"], by(d)), (None, "C_fight/C5_assist/hit"))


class BackstabOn(unittest.TestCase):
    """Supervisor 2026-12-10 (msg_7293164b55d9): the main hand is Meteor Shard (6220, a dagger: item_info subclass_id
    15), so decide/skills/Owenblade.json turns Backstab back on ("enabled": true). It was off from 2026-12-08 (skills
    audit B1): the main hand was a mace (Skeletal Club), Backstab needs a dagger there and the server's "OK queued" did
    nothing. The executor gets the file's enabled set, as python -m decide does; the off path is kept for the next
    time the main hand is not a dagger."""

    def setup(self, me=(-2, 0, 0), allowed=None):
        s = Sim()
        s.ex.allowed = set(skills.enabled(skills.load("Owenblade")[0])) if allowed is None else allowed
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0)], me=me, tank_target="A")
        s.set("Owentank", pos=(1.5, 0, 0))
        s.skip_threat_wait("A")
        return s

    def test_the_skill_file_has_backstab_on(self):
        e = skills.load("Owenblade")[0]["skills"]["Backstab"]
        self.assertIs(e.get("enabled"), True, "main hand Meteor Shard is a dagger; set false again for a non-dagger")
        on = skills.enabled(skills.load("Owenblade")[0])
        self.assertIn("Backstab", on)
        self.assertIn("Sinister Strike", on)

    def test_behind_the_mob_with_the_file_it_backstabs_with_sinister_strike_fallback(self):
        s = self.setup()
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (BACKSTAB, "A", [SS]))
        self.assertTrue([a for a in s.game.acts() if a[0] == "cast" and a[1].get("spell") == BACKSTAB])

    def test_beside_the_mob_with_the_file_no_backstab_and_no_walk_round_it(self):
        """User 2026-12-04 "盗贼不再绕背": on again, Backstab only when it happens to stand behind."""
        s = self.setup(me=(0, 2, 0))
        self.assertEqual(act(s.round())["do"], "attack")
        casts = []
        for _ in range(4):
            d = s.round()
            self.assertNotEqual(act(d).get("do"), "move", "no walk behind the mob")
            if act(d).get("do") == "cast":
                casts.append((act(d)["spell"], fb(d)))
        self.assertTrue(casts, "it casts")
        self.assertNotIn(BACKSTAB, [sp for x in casts for sp in [x[0]] + x[1]], "not behind: no Backstab")
        self.assertFalse([a for a in s.game.acts() if a[0] == "move_to"])

    def test_turned_off_in_the_set_behind_the_mob_it_is_sinister_strike_alone_and_its_points_count(self):
        """The off path (a non-dagger main hand, as 2026-12-08): never Backstab, 4 Sinister Strikes then Eviscerate."""
        on = set(skills.enabled(skills.load("Owenblade")[0]))
        s = self.setup(allowed=on - {"Backstab"})
        self.assertEqual(act(s.round())["do"], "attack")
        got = []
        for _ in range(12):
            d = s.round()
            if act(d).get("do") == "cast":
                got.append((act(d)["spell"], fb(d)))
        self.assertTrue(got, "it casts")
        self.assertNotIn(BACKSTAB, [sp for x in got for sp in [x[0]] + x[1]], "never Backstab, not even as fallback")
        self.assertEqual(got[:4], [(SS, [])] * 4)
        self.assertEqual(got[4], (EVIS, [SS]), "4 Sinister Strikes, 4 cp: Eviscerate")
        self.assertFalse([a for a in s.game.acts() if a[0] == "cast" and a[1].get("spell") == BACKSTAB])


class ComboPoints(unittest.TestCase):
    def setup(self, hp=100, rank="normal"):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", hp=hp, facing=0.0, rank=rank),
                 mob("B", (0, 0.5, 0), "Owentank", facing=0.0)], me=(-2, 0, 0), tank_target="A")
        s.skip_threat_wait("A", "B")
        self.assertEqual(act(s.round())["do"], "attack")
        return s

    def cast(self, s):
        """The next round that casts; the round between is the global cooldown (nothing sent)."""
        d = s.round()
        if act(d).get("do") != "cast":
            self.assertEqual((d["action"], s.sent), (None, []), "only the global cooldown in between")
            d = s.round()
        return d

    def spells(self, s, n):
        return [act(self.cast(s))["spell"] for _ in range(n)]

    def rotation_lines(self, s):
        path = s.tmp / "logs" / "decide_Owenblade.jsonl"
        lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [x for x in lines if "rotation" in x]

    def test_a_normal_mob_gets_no_slice_and_dice_eviscerate_at_4(self):
        """2026-12-05: 261 Slice and Dice at 1 cp, 4 Eviscerates all day; a normal mob dies before the buff pays."""
        s = self.setup()
        for n in range(4):
            d = self.cast(s)
            self.assertEqual((act(d)["spell"], fb(d)), (BACKSTAB, [SS]), f"builder {n + 1}: no Slice and Dice")
        d = self.cast(s)                                                    # learns the 4th builder: 4 cp
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (EVIS, "A", [BACKSTAB, SS]))
        self.assertEqual(act(self.cast(s))["spell"], BACKSTAB, "0 cp after the finisher")
        self.assertEqual(s.guard.memory["cp"], 0)

    def test_slice_and_dice_on_an_elite_at_2_cp_goes_to_the_mob(self):
        """With no target (Rhahk'Zor 13:08: 9 casts) and with its own id (Goblin Craftsmen 13:43-13:58: 8 casts) the
        server said OK and it never landed: the mob's id, the combo points' holder."""
        s = self.setup(rank="boss")
        self.assertEqual(self.spells(s, 2), [BACKSTAB, BACKSTAB], "no Slice and Dice at 1 cp")
        d = self.cast(s)
        self.assertEqual((act(d)["spell"], act(d)["target"], fb(d)), (SND, "A", [BACKSTAB, SS]))
        self.assertEqual(s.sent, [("cast", {"spell": SND, "target": "A"})])
        s.set("Owenblade", auras=["Slice and Dice"])                       # it landed
        self.assertEqual(self.spells(s, 5), [BACKSTAB] * 4 + [EVIS], "the aura is on: builders, then Eviscerate")
        self.assertEqual([x["rotation"] for x in self.rotation_lines(s)], ["buff_landed"])

    def test_a_slice_and_dice_that_did_not_land_gives_the_points_back_and_waits(self):
        s = self.setup(rank="elite")
        self.assertEqual(self.spells(s, 3), [BACKSTAB, BACKSTAB, SND])
        # no aura on the next reads: 1.5 s on it missed, the 2 points are back (3 with the next builder)
        self.assertEqual(self.spells(s, 3), [BACKSTAB, BACKSTAB, EVIS])
        self.assertEqual([(x["rotation"], x["retry_in_s"]) for x in self.rotation_lines(s)], [("buff_missed", 30.0)])
        self.assertEqual(self.spells(s, 3), [BACKSTAB] * 3, "no Slice and Dice for 30 s at 2-3 cp")
        s.now[0] += 30
        s.guard.memory["threat_held"] = {k: (s.now[0] - 10, s.now[0], True) for k in ("A", "B")}  # waited long ago
        self.assertEqual(self.spells(s, 1), [SND], "30 s later it is tried again (3 cp)")

    def test_no_slice_and_dice_on_a_mob_about_to_die(self):
        s = self.setup(hp=20, rank="elite")
        self.assertEqual(self.spells(s, 3), [BACKSTAB, BACKSTAB, EVIS], "2 cp, below 25 %: Eviscerate")

    def test_a_combo_spell_the_energy_cannot_pay_is_not_sent(self):
        s = self.setup()
        s.set("Owenblade", energy=40)                                       # Backstab 60, Sinister Strike 45
        d = s.round()
        self.assertEqual((d["action"], by(d), s.sent), (None, "C_fight/C5_assist/hit", []))
        s.set("Owenblade", energy=50)
        d = s.round()
        self.assertEqual((act(d)["spell"], fb(d)), (SS, []), "50 energy: Sinister Strike, no Backstab after it")

    def test_eviscerate_at_2_on_a_low_mob(self):
        s = self.setup(hp=20)
        s.set("Owenblade", auras=["Slice and Dice"])
        self.assertEqual(act(self.cast(s))["spell"], BACKSTAB)
        self.assertEqual(act(self.cast(s))["spell"], BACKSTAB)
        self.assertEqual(act(self.cast(s))["spell"], EVIS, "2 cp, A below 25 %")

    def test_a_failed_builder_counts_nothing(self):
        s = self.setup()
        s.game.fail[("cast", BACKSTAB)] = "ERR target is dodging"
        s.game.fail[("cast", SS)] = "ERR target is dodging"
        s.round()
        s.round()
        self.assertEqual(s.guard.memory.get("cp", 0), 0)

    def test_a_new_target_starts_at_0(self):
        s = self.setup()
        s.set("Owenblade", auras=["Slice and Dice"])
        self.cast(s)
        self.cast(s)
        s.round()                                                           # learns the 2nd Backstab
        self.assertEqual(s.guard.memory["cp"], 2)
        s.set("Owentank", target="B")
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("attack", "B"))
        self.assertEqual((s.guard.memory["cp"], s.guard.memory["cp_target"]), (0, "B"))


class OneAction(unittest.TestCase):
    def test_one_action_a_round(self):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0),
                 mob("C", (4, 4, 0), "Owentank", cast=casting("Owenheal", 1200)),
                 mob("W", (-19, 1, 0), "Owenheal", facing=math.pi),
                 mob("X", (-3, 0, 0), "Owenblade")], tank_target="A")
        s.set("Owenblade", hp=30)
        for _ in range(12):
            d = s.round()
            self.assertLessEqual(len(s.sent), 1, d)
            self.assertEqual(d["errors"], [])

    def test_out_of_combat_nothing(self):
        s = Sim()
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["action"], by(d), s.sent), (None, "B_out_of_combat", []))

    def test_no_rule_errors_in_a_fight(self):
        s = Sim()
        s.fight([mob("A", (0, 0, 0), "Owentank", facing=0.0)], tank_target="A")
        s.skip_threat_wait("A")
        for _ in range(6):
            self.assertEqual(s.round()["errors"], [])


if __name__ == "__main__":
    unittest.main()
