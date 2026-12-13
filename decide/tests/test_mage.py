"""Scenario tests of Owenfrost's v2 tree (decide/trees/mage.py, after 决策树/Owenfrost-法师-决策树.md part one).
Each round goes the real way: a collector-shaped record -> module 2's pipeline -> the guard -> its executor, whose
game is a fake that answers OK (or a chosen error) and has the mage's real spellbook (read 2026-12-04).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from common import config as common_config
from common.pipeline import Pipeline
from decide import marks, runner, skills
from decide.execute import Executor
from decide.tests.test_decide import FakeGame
from decide.trees import mage

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
MAGE = {"spells": [
    {"id": 2137, "name": "Fire Blast", "rank": "Rank 2", "cost": 75, "range": 20, "cooldown_ms": 8000},
    {"id": 3140, "name": "Fireball", "rank": "Rank 4", "cost": 95, "range": 35, "cooldown_ms": 0},
    {"id": 837, "name": "Frostbolt", "rank": "Rank 3", "cost": 50, "range": 30, "cooldown_ms": 0},
    {"id": 118, "name": "Polymorph", "rank": "Rank 1", "cost": 60, "range": 30, "cooldown_ms": 0},
    {"id": 122, "name": "Frost Nova", "rank": "Rank 1", "cost": 55, "range": 0, "cooldown_ms": 25000},
    {"id": 2120, "name": "Flamestrike", "rank": "Rank 1", "cost": 195, "range": 30, "cooldown_ms": 0},
    {"id": 1449, "name": "Arcane Explosion", "rank": "Rank 1", "cost": 75, "range": 0, "cooldown_ms": 0},
    {"id": 5019, "name": "Shoot", "rank": "", "cost": 0, "range": 30, "cooldown_ms": 0},
    # 2026-12-13 (r_chased, wow commander msg_266b31f88c5c): classic 1.12 Blink (15 s) and Mana Shield rank 2
    {"id": 1953, "name": "Blink", "rank": "", "cost": 85, "range": 0, "cooldown_ms": 15000},
    {"id": 8494, "name": "Mana Shield", "rank": "Rank 2", "cost": 175, "range": 0, "cooldown_ms": 0},
]}
FB, FBALL, FBOLT, POLY, NOVA, FS = 2137, 3140, 837, 118, 122, 2120
# the buffs it knows (2026-12-08 audit: Arcane Intellect rank 2, Frost Armor rank 2; ids, costs and ranges are the
# classic 1.12 values: Arcane Intellect 30 yd, Frost Armor on itself = range 0). Only the buff tests use this book.
AI, ARMOR = 1460, 7300
MAGE_BUFFS = {"spells": MAGE["spells"] + [
    {"id": 1459, "name": "Arcane Intellect", "rank": "Rank 1", "cost": 60, "range": 30, "cooldown_ms": 0},
    {"id": 1460, "name": "Arcane Intellect", "rank": "Rank 2", "cost": 185, "range": 30, "cooldown_ms": 0},
    {"id": 168, "name": "Frost Armor", "rank": "Rank 1", "cost": 60, "range": 0, "cooldown_ms": 0},
    {"id": 7300, "name": "Frost Armor", "rank": "Rank 2", "cost": 110, "range": 0, "cooldown_ms": 0},
]}


def mem(name, hp=100, pos=(0.0, 0.0, 0.0), combat=False, attackers=(), target=None, seen_by=None, alive=True,
        auras=(), mana=(800, 900), bags=None, level=22):
    m = {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": level, "map": 0, "zone": "Z",
         "pos": [float(v) for v in pos], "hp": {"cur": hp * 4, "max": 400, "pct": hp},
         "power": {"type": "mana", "cur": mana[0], "max": mana[1], "pct": round(100 * mana[0] / mana[1])},
         "alive": alive, "life": "alive" if alive else "dead", "combat": combat, "attacked": bool(attackers),
         "attackers": [{"id": a, "name": "Mob", "seen": True} for a in attackers],
         "auras": [{"name": a, "type": "buff"} for a in auras], "status_age_s": 0.2,
         "target": {"id": target, "name": "Mob " + target} if target else None,
         "seen_by": seen_by, "hostile_aoe": []}
    if bags is not None:
        m["bags"] = dict(bags)   # the collector's last bag read {free, total, level, age_s, drinks}
    return m


def mob(mid, pos, attacking=None, hp=100, reaction="hostile"):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    return {"id": mid, "name": "Mob " + mid, "level": 22, "rank": "normal", "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": None,
            "distance": 10.0, "nearest": "Owentank", "seen_by": {"Owentank": 2.0, "Owenfrost": 20.0}}


class Sim:
    def __init__(self, skill_file=True, book=None):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0})
        self.game = FakeGame(book=book or MAGE)
        self.ex = Executor("wow_owenzd", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        sk = skills.load("Owenfrost")[0] if skill_file else {}
        self.guard = runner.Guard("Owenfrost", mage.TREE, self.ex, in_path=self.tmp / "in.json",
                                  out_path=self.tmp / "out.json", log_dir=self.tmp / "logs", clock=lambda: self.now[0],
                                  sleep=lambda s: None, out=lambda s: None, skills=sk)
        self.party = {n: mem(n) for n in IDS}
        self.party["Owenheal"] = mem("Owenheal", pos=(-10, 5, 0))
        self.mobs = []
        self.settings = {}   # {member: its decide/config.json section} for the round (never the live file)

    def set(self, name, **kw):
        cur = self.party[name]
        base = {"hp": cur["hp"]["pct"], "pos": cur["pos"], "combat": cur["combat"],
                "attackers": [a["id"] for a in cur["attackers"]], "alive": cur["alive"],
                "target": (cur["target"] or {}).get("id"), "seen_by": cur["seen_by"],
                "auras": [a["name"] for a in cur["auras"]], "mana": (cur["power"]["cur"], cur["power"]["max"]),
                "bags": cur.get("bags"), "level": cur.get("level", 22)}
        base.update(kw)
        self.party[name] = mem(name, **base)

    def round(self, dt=1.0):
        self.seq += 1
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": {n: dict(m) for n, m in self.party.items()}, "mobs": list(self.mobs)}
        info = self.pipe.process(rec, self.now[0])["outputs"]["Owenfrost"]
        before = len(self.game.acts())
        with mock.patch("decide.runner.settings.of", lambda name: self.settings.get(name, {})):  # never the live file
            d = self.guard.step(info)
        self.sent = self.game.acts()[before:]
        self.now[0] += dt
        return d

    def walked(self, name, points):
        """Trail points `name` walked before (into module 2's queue, oldest first): the real points a walk may use
        (decide/trees/realspots.py; user 2026-12-04 "优先用真实的点位，不要自己算")."""
        q = self.pipe.queue(name)
        for k, p in enumerate(points):
            q.add([float(v) for v in p], self.now[0] - len(points) + k, 0)

    def fight(self, mobs, me=(-5, 15, 0), tank_target="A"):
        self.mobs = mobs
        self.set("Owentank", combat=True, target=tank_target)
        self.set("Owenfrost", pos=me)

    def hold_threat(self):
        """The tank has had its target 2 s: two rounds pass."""
        self.round()
        self.round()


def act(d):
    return d["action"] or {}


def act_target(s):
    """The target of the last cast sent to the fake game."""
    casts = [a for a in s.game.acts() if a[0] == "cast"]
    return casts[-1][1].get("target") if casts else None


class Damage(unittest.TestCase):
    def test_damage_per_second_order_from_the_skill_file(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank")])
        d = s.round()
        self.assertEqual(d["by"], "Owenfrost/C_fight/C6_nothing", "the tank's threat first: 2 s")
        s.round()
        d = s.round()
        self.assertEqual((act(d)["spell"], [f["spell"] for f in act(d)["fallback"]]), (FB, [FBALL, FBOLT]),
                         "64/1.5 > 111/3.0 > 54/2.2 (Fire Blast 16 yd away is in its 20 yd)")
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenfrost/C_fight/C4_nuke"), "the global cooldown")
        d = s.round()
        self.assertEqual(act(d)["spell"], FBALL, "Fire Blast cooling (8 s): Fireball")

    def test_no_cast_bar_while_walking_and_step_in(self):
        s = Sim()
        s.fight([mob("A", (60, 0, 0), "Owentank")], me=(0, 0, 0))
        s.walked("Owentank", [(x, 0, 0) for x in range(0, 61, 5)])   # the tank walked to A
        s.hold_threat()
        d = s.round()
        self.assertEqual(act(d)["do"], "move", "all out of range: step in")
        self.assertAlmostEqual(act(d)["pos"][0], 35.0, places=0)   # the tank's trail point within 28 yd of A
        s.set("Owenfrost", pos=(10, 0, 0))                # on the way: A is 30 yd off now, still walking to 32
        d = s.round()                                     # walking: Fireball / Frostbolt need a cast bar
        self.assertIsNone(d["action"])

    def test_one_action_a_round(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenheal"), mob("C", (2, 2, 0), "Owentank")])
        for _ in range(10):
            s.round()
            self.assertLessEqual(len(s.sent), 1 + 3)      # one action (a cast may try its fallbacks)
            self.assertLessEqual(len([c for c in s.sent if c[0] != "cast"]), 1)


class Control(unittest.TestCase):
    def test_sheep_a_mob_nobody_attacks(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], d["by"]), (POLY, "B", "Owenfrost/C_fight/C3_control/polymorph"))
        self.assertIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}), "pending: out the same round")
        s.round()                                         # learns its sheep: the full time
        self.assertAlmostEqual(marks.read_all(s.now[0], s.guard.marks_dir)["sheep"]["B"], 1000 + 1.5 + 20, places=1)

    def test_a_mob_it_cannot_sheep_is_not_tried_again_nor_its_kind(self):
        """Live 2026-12-06: this server answers Polymorph on a golem / skeleton / elemental with "invalid target for
        that spell" (not "immune"); the mage tried one Shadethicket Moss Eater 3 times in 8 s, 77 such casts in the
        logs. Now that mob is skipped at once, and after two refusals every mob of that name."""
        s = Sim()
        golem = lambda mid, pos: dict(mob(mid, pos, "Owenfrost"), name="Remote-Controlled Golem")
        s.fight([mob("A", (1, 0, 0), "Owentank"), golem("B", (-12, 4, 0))])
        s.game.fail[("cast", POLY)] = "ERR invalid target for that spell"
        self.assertEqual((act(s.round())["spell"], act_target(s)), (POLY, "B"))
        polys = [act(s.round()).get("spell") == POLY for _ in range(6)]
        self.assertFalse(any(polys), "B is not sheeped again")
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), golem("C", (-12, 4, 0))]   # another golem: tried once
        self.assertEqual(act(s.round()).get("spell"), POLY)
        self.assertNotEqual(act(s.round()).get("spell"), POLY, "C is not tried again")   # (it learns the refusal)
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), golem("D", (-12, 4, 0))]   # two refusals on that name: not again
        self.assertFalse(any(act(s.round()).get("spell") == POLY for _ in range(4)))
        del s.game.fail[("cast", POLY)]
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("E", (-12, 4, 0), "Owenfrost")]   # another kind: sheeped
        self.assertEqual(act(s.round()).get("spell"), POLY)

    def test_the_executors_mark_outlives_the_mages_memory(self):
        """Supervisor msg_dd11195372cd option B: Polymorph is "type_restricted" in the skill file, so the executor marks
        the golems too (by id, by name after 2 of them, the name read in the next round's mobs); the mage's own learning
        is in its memory, cleared when it dies. After such a wipe a third golem is still not offered a Polymorph
        (sheep_candidate reads ctx.usable_on), and nothing is sent at it."""
        from decide import skills as skills_mod
        s = Sim()
        s.ex.type_restricted = set(skills_mod.type_restricted(skills_mod.load("Owenfrost")[0]))   # as python -m decide
        self.assertIn("Polymorph", s.ex.type_restricted)
        golem = lambda mid, pos: dict(mob(mid, pos, "Owenfrost"), name="Remote-Controlled Golem")
        s.fight([mob("A", (1, 0, 0), "Owentank"), golem("B", (-12, 4, 0))])
        s.game.fail[("cast", POLY)] = "ERR invalid target for that spell"
        self.assertEqual((act(s.round())["spell"], act_target(s)), (POLY, "B"))
        s.round()                                                         # B still here: counted for its name
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), golem("C", (-12, 4, 0))]
        self.assertEqual((act(s.round()).get("spell"), act_target(s)), (POLY, "C"))
        s.round()                                                         # C still here: 2 golems
        self.assertEqual(s.ex.invalid_names["Polymorph"]["Remote-Controlled Golem"], {"B", "C"})
        del s.game.fail[("cast", POLY)]
        s.guard.memory.clear()                                            # as when the mage dies (its no-sheep lists go)
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), golem("D", (-12, 4, 0))]
        got = [s.round() for _ in range(4)]
        self.assertFalse([d for d in got if act(d).get("spell") == POLY], "D is no sheep candidate")
        self.assertNotIn(("cast", {"spell": POLY, "target": "D"}), s.game.acts())
        s.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("E", (-12, 4, 0), "Owenfrost")]   # another kind: sheeped
        for _ in range(3):                                                # (once its Fireball's bar is over)
            s.round()
        self.assertIn(("cast", {"spell": POLY, "target": "E"}), s.game.acts())

    def test_the_mob_on_the_healer_is_nuked_at_once_never_sheeped(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenheal")])
        spells = []
        for i in range(6):
            d = s.round()
            if i == 0:
                self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenfrost/C_fight/C3_rescue", FB, "B"),
                                 "no threat wait, before the sheep and the main's target")
            spells.append((act(d).get("spell"), act(d).get("target")))
        self.assertNotIn((POLY, "B"), spells)
        self.assertNotIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}))

    def test_the_tanks_lock_on_the_healer_is_left_to_the_tank(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owenheal")])
        marks.write("Owentank", {"focus": {"A": 9e9}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        self.assertNotEqual(d["by"], "Owenfrost/C_fight/C3_rescue", "the tank taunts it back")
        self.assertEqual(d["by"], "Owenfrost/C_fight/C6_nothing", "the tank's target: its threat first")

    def test_a_stunned_mob_on_the_healer_is_hit_a_sheep_is_not(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenheal")])
        marks.write("Owenlight", {"stun": {"B": 9e9}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), ("Owenfrost/C_fight/C3_rescue", "B"))
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenheal")])
        marks.write("Owenblade", {"gouge": {"B": 9e9}}, s.now[0], s.guard.marks_dir)
        self.assertNotEqual(act(s.round()).get("target"), "B")

    def test_fight_starts_while_following_stop_follow_before_the_sheep(self):
        s = Sim()
        s.set("Owentank", pos=(-3, 15, 0))
        s.set("Owenfrost", pos=(-5, 15, 0))
        s.round()                                         # out of combat: follow the main
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        d = s.round()                                     # no back-off any more; Polymorph has a cast bar
        self.assertEqual((act(d)["do"], d["by"]), ("stop_follow", "Owenfrost/C_fight/C3_control/polymorph"))
        self.assertNotIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}), "no pending mark: no cast")
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (POLY, "B"))

    def test_never_sheep_what_a_teammate_attacks(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        s.set("Owenblade", target="B")
        self.assertNotEqual(act(s.round()).get("spell"), POLY)

    def test_single_enemy_no_sheep(self):
        s = Sim()
        s.fight([mob("B", (-12, 4, 0), "Owenheal")], tank_target=None)
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("spell"), POLY)

    def test_refresh_the_sheep_in_its_last_3_s(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        self.assertEqual(act(s.round())["spell"], POLY)   # sheep B: accepted at 1000, ends 1000 + 1.5 + 20
        seen = []
        for _ in range(22):
            d = s.round()
            seen.append((round(s.now[0] - 1 - 1000), act(d).get("spell"), act(d).get("target")))
        refresh = [t for t, sp, tg in seen if sp == POLY and tg == "B"]
        self.assertTrue(refresh, seen)
        self.assertGreaterEqual(refresh[0], 19, "only in its last 3 s (it ends at 21.5)")
        self.assertLessEqual(refresh[0], 20)
        bar_s = {FBALL: 3.0, FBOLT: 2.2}
        bars = [(t, sp) for t, sp, tg in seen if sp in bar_s and t < refresh[0]]
        self.assertTrue(all(t + bar_s[sp] <= 21.5 - mage.RESHEEP_LEFT_S for t, sp in bars),
                        f"no cast bar into the refresh window: {seen}")

    def test_the_mark_is_extended_the_round_the_refresh_is_due(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        s.round()
        s.round()                                         # learns: B until 1021.5
        s.guard.memory["gcd_until"] = 1e12                # say every cast waits: the extension still goes out
        s.now[0] = 1019.0
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenfrost/C_fight/C3_group/refresh_sheep"))
        until = marks.read_all(s.now[0], s.guard.marks_dir)["sheep"]["B"]
        self.assertGreater(until - 1019.0, 2.0 + 1.5, "above the tank's 2 s re-engage window until the cast ends")

    def test_a_sheep_out_of_view_is_kept_and_no_second_sheep(self):
        s = Sim()
        mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost"), mob("C", (2, 2, 0), "Owenblade")]
        s.fight(mobs)
        self.assertEqual(act(s.round())["target"], "B")
        s.round()
        s.mobs = [mobs[0], mobs[2]]                       # B behind a pillar
        for _ in range(3):
            d = s.round()
            self.assertIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}))
            self.assertNotEqual(act(d).get("spell"), POLY, "one Polymorph at a time: C is not sheeped")

    def test_a_sheep_that_loses_hp_after_landing_is_withdrawn(self):
        # fix-round review item 4: the baseline is the last hp read before it landed, so a hit during the 1.5 s cast
        # bar does not count (it read as a broken sheep and the mage sheeped a second mob); a hit after does
        for when, broken in ((1, False), (3, True)):
            s = Sim()
            mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")]
            s.fight(mobs)
            s.round()                                     # Polymorph B at 1000 (hp 100)
            for r in range(1, 6):
                if r == when:
                    s.mobs = [mobs[0], mob("B", (-12, 4, 0), "Owenfrost", hp=96)]
                s.round()
                got = marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {})
                if broken and r >= max(when, 2):          # checked from the end of the cast + 0.5 s
                    self.assertNotIn("B", got, f"hit at round {when}, round {r}")
                if not broken:
                    self.assertIn("B", got, f"hit during the cast bar (round {when}) is no break, round {r}")
            self.assertEqual("B" in s.guard.memory.get("broken_at", {}), broken, when)

    def test_a_sheep_that_runs_is_withdrawn(self):
        s = Sim()
        mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")]
        s.fight(mobs)
        s.round()
        s.round()
        s.round()                                         # 1002: landed, position noted
        s.mobs = [mobs[0], mob("B", (-6, 9, 0), "Owenfrost")]   # 7.8 yd in a second: awake, chasing
        s.round()
        self.assertNotIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}))
        self.assertEqual(s.guard.memory["broke_why"]["why"], "running")

    def test_a_refused_polymorph_withdraws_its_pending_mark(self):
        s = Sim()
        s.game.fail[("cast", POLY)] = "ERR invalid target for that spell"
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        s.round()
        self.assertIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}), "pending")
        s.round()
        self.assertNotIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}))

    def test_the_tanks_woken_mark_withdraws_its_sheep_at_once(self):
        """Supervisor msg_b282b61c5973 G1: the tank opened on the only sheep left (its woken mark, decide/marks.py): the
        mage withdraws its sheep the next pass, in view or not (no wait for an hp drop: a sheep heals while asleep, so
        its hp at the cast is no baseline), and does not sheep it again for RESHEEP_GAP_S."""
        for in_view in (True, False):
            s = Sim()
            s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
            s.round()                                     # Polymorph B
            s.round()                                     # accepted
            s.mobs = [mob("B", (-12, 4, 0), "Owentank")] if in_view else []
            marks.write("Owentank", {"woken": {"B": s.now[0] + 4}, "focus": {"B": s.now[0] + 4}}, s.now[0],
                        s.guard.marks_dir)
            s.round()
            self.assertNotIn("B", s.guard.memory.get("sheep", {}), in_view)
            self.assertEqual(s.guard.memory["broke_why"]["why"], "woken", in_view)
            self.assertIn("B", s.guard.memory.get("broken_at", {}))
            self.assertNotIn("B", marks.read_all(s.now[0] + 5, s.guard.marks_dir).get("sheep", {}),
                             "its own file too: withdrawn, not only hidden by the woken mark")

    def test_only_its_sheep_left_no_refresh(self):
        """Supervisor msg_b282b61c5973 G1 item 6: only the sheep fights the party (the tank's lock: focus): refresh_wanted
        is False, no Polymorph on it in its last 3 s (with another mob fighting it is refreshed:
        test_refresh_the_sheep_in_its_last_3_s), nor a new one once it ran out (one mob)."""
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("B", (-12, 4, 0), "Owenfrost")])
        self.assertEqual(act(s.round())["spell"], POLY)   # B until 1021.5
        s.round()
        s.mobs = [mob("B", (-12, 4, 0), "Owenfrost")]     # A died: only the sheep is left
        marks.write("Owentank", {"focus": {"B": 9e9}}, s.now[0], s.guard.marks_dir)
        seen = []
        for _ in range(22):
            d = s.round()
            seen.append((round(s.now[0] - 1 - 1000), act(d).get("spell"), act(d).get("target"), d["by"]))
        self.assertFalse([x for x in seen if x[1] == POLY], seen)
        self.assertFalse([x for x in seen if x[3].endswith("refresh_sheep")], seen)

    def test_refresh_wanted_needs_another_mob_fighting(self):
        """Item 6 on the function itself (the only-sheep case is guarded twice: group_mode needs 2 too, but bar_blocked
        reads refresh_wanted outside group mode): its own sheep B alone -> False; A fighting as well -> True; a sheep /
        gouged / stunned A is no other fighting mob."""
        c = SimpleNamespace(mobs=[mob("B", (-12, 4, 0), "Owenfrost")], memory={"sheep": {"B": 1020.0}}, now=1000.0,
                            marked=lambda *kinds: set())
        self.assertFalse(mage.refresh_wanted(c, "B"))
        c.mobs.append(mob("A", (1, 0, 0), "Owentank"))
        self.assertTrue(mage.refresh_wanted(c, "B"))
        c.marked = lambda *kinds: {"A"} if "stun" in kinds else set()
        self.assertFalse(mage.refresh_wanted(c, "B"), "A under crowd control: not fighting")


class GroupMode(unittest.TestCase):
    def pack(self, extra=()):
        return [mob("A", (1, 0, 0), "Owentank"), mob("B", (-1, 1, 0), "Owentank"), mob("C", (0, 2, 0), "Owentank"),
                mob("D", (1, -1, 0), "Owentank")] + list(extra)

    def test_flamestrike_on_the_pack_once_the_tank_holds_it(self):
        s = Sim()
        s.fight(self.pack())
        actions = [act(s.round()) for _ in range(6)]
        fs = [a for a in actions if a.get("spell") == FS]
        self.assertTrue(fs, actions)
        self.assertLess(abs(fs[0]["target_pos"][0] - 0.25) + abs(fs[0]["target_pos"][1] - 0.5), 0.01)
        self.assertEqual(actions.index(fs[0]), 4, "rounds 0-1: threat wait; 2: Fire Blast; 3: its global cooldown")

    def test_no_flamestrike_next_to_a_sheep_or_an_idle_mob(self):
        for extra in ([mob("I", (6, 6, 0))],):
            s = Sim()
            s.fight(self.pack(extra))
            self.assertFalse([a for a in (act(s.round()) for _ in range(5)) if a.get("spell") == FS])
        s = Sim()
        s.fight(self.pack())
        marks.write("Owenblade", {"gouge": {"D": 9e9}}, s.now[0], s.guard.marks_dir)
        self.assertFalse([a for a in (act(s.round()) for _ in range(5)) if a.get("spell") == FS])

    def test_big_pack_sheep_only_outside_it(self):
        s = Sim()
        s.fight(self.pack([mob("E", (-15, 5, 0), "Owenfrost")]))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (POLY, "E"))

    def test_frost_nova_then_walk_off(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (-4, 13, 0), "Owenfrost"), mob("Y", (-6, 13, 0), "Owenfrost")])
        s.walked("Owenfrost", [(x, 15, 0) for x in range(-40, -4, 5)])  # it came from the west
        d = s.round()
        self.assertEqual(act(d)["spell"], NOVA)
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenfrost/C_fight/C3_group/walk_off"))

    def test_no_frost_nova_with_an_idle_mob_in_its_radius(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (-4, 13, 0), "Owenfrost"), mob("Y", (-6, 13, 0), "Owenfrost"),
                 mob("I", (-5, 26, 0))])                   # 11 yd away, not started: inside 10 + 2
        self.assertNotEqual(act(s.round()).get("spell"), NOVA)
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (-4, 13, 0), "Owenfrost"), mob("Y", (-6, 13, 0), "Owenfrost"),
                 mob("I", (-5, 28, 0))])                   # 13 yd away
        self.assertEqual(act(s.round()).get("spell"), NOVA)

    def test_walk_off_and_save_forgotten_when_the_fight_ends(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (-4, 13, 0), "Owenfrost"), mob("Y", (-6, 13, 0), "Owenfrost")])
        s.round()                                         # group Frost Nova
        s.round()                                         # learns it: walk_off ... and the fight ends at once
        s.guard.memory["walk_off"] = s.now[0]
        s.guard.memory["save_void"] = [[1.0, 2.0, 0.0]]
        s.guard.memory["walk_off_go"] = {"to": [-15.0, 0.0, 0.0], "t0": s.now[0], "from": [0.0, 0.0, 0.0], "seen": []}
        s.mobs = []
        s.set("Owentank", combat=False, target=None)
        for _ in range(5):
            s.round()
        self.assertNotIn("walk_off", s.guard.memory)
        self.assertNotIn("save_void", s.guard.memory)
        self.assertNotIn("walk_off_go", s.guard.memory, "the walk-off of the last fight is not checked in the next")


def spot_lines(s, event):
    """The positioning log lines {"spot": event} of the sim's guard (decide/trees/spotlog.py)."""
    p = s.guard.log_path
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if '"spot"' in x] if p.exists() else []
    return [r for r in rows if r["spot"] == event]


class WalkOffSight(unittest.TestCase):
    """The walk-off spot must see the main or its target (Supervisor for the user 2026-12-08: "退开点必须能看见主力或
    目标，看不见就少退"). Live 2026-12-08 10:42:28 (Shadowfang Keep): Frost Nova on Shadowfang Whitescalp + Bleak Worg,
    then a walk-off 24.7 yd onto the tank's trail point (Owenheal 0 yd from the Frost Nova spot); there its look showed
    neither Owenheal nor the mobs, 13 casts were refused "no line of sight" in 15 s and C4_los found no seer out of
    melee. Now: there and blind -> the spot is voided and it walks off less, 5+ yd nearer the Frost Nova spot."""

    SIGHT = "Owenfrost/C_fight/C3_walk_off_sight"

    def setup(self, first=(-15.0, 0.0, 0.0), before=None, second=False):
        s = Sim()
        if second:
            s.settings = {"Owenfrost": {"second_action": True}}   # as live: Frost Nova and the walk-off in one round
        s.set("Owenheal", pos=(0, 1, 0))                  # next to the Frost Nova spot, as live (yd_now 0.0)
        s.fight([mob("A", (13, 0, 0), "Owentank"), mob("X", (2, 2, 0), "Owenfrost"), mob("Y", (3, -1, 0), "Owenfrost")],
                me=(0, 0, 0))
        s.set("Owentank", pos=(12, 0, 0))
        s.walked("Owentank", [(x, 0, 0) for x in range(-40, 1, 5)])   # it came in from the west
        if before:
            before(s)
        self.assertEqual(act(s.round()).get("spell"), NOVA)
        if second:
            return s
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("pos"), d["by"]),
                         ("move", list(first), "Owenfrost/C_fight/C3_group/walk_off"))
        return s

    @staticmethod
    def blind(s):
        """Its own look shows neither the main nor any mob; the others still see them."""
        s.party["Owentank"]["seen_by"] = ["Owenheal", "Owenlight"]
        for x in s.mobs:
            x["seen_by"] = {"Owentank": 2.0}

    def test_blind_at_the_spot_voids_it_and_walks_off_less_until_none(self):
        s = self.setup()
        self.blind(s)
        s.set("Owenfrost", pos=(-8, 0, 0))
        self.assertNotEqual(s.round()["by"], self.SIGHT, "on the way: nothing to judge yet")
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()                                     # there: its look shows neither Owentank nor A, X, Y
        self.assertEqual((act(d).get("do"), act(d).get("pos"), d["by"]), ("move", [-10.0, 0.0, 0.0], self.SIGHT),
                         "5 yd nearer the Frost Nova spot; (-5, 0) is in X's 12 yd")
        s.set("Owenfrost", pos=(-10, 0, 0))
        d = s.round()                                     # blind again; nothing 5 yd nearer is clear of X and Y
        self.assertNotEqual(act(d).get("do"), "move")
        self.assertEqual([(v["rule"], v["to"]) for v in spot_lines(s, "void")],
                         [("C3_walk_off", [-15.0, 0.0, 0.0]), ("C3_walk_off", [-10.0, 0.0, 0.0])])
        self.assertIn("line of sight", spot_lines(s, "void")[0]["why"])
        picks = spot_lines(s, "pick")
        self.assertEqual([(p["to"], p["why"]) for p in picks],
                         [([-15.0, 0.0, 0.0], "after Frost Nova"), ([-10.0, 0.0, 0.0], "walk off less: no sight from there")])
        self.assertIn("not_less", picks[1]["candidates"]["dropped"])
        self.assertEqual(picks[1]["candidates"]["sight_hint"], 0)
        (n,) = spot_lines(s, "none")
        self.assertEqual((n["rule"], n["fallback"]), ("C3_walk_off", "fight on from here"))
        self.assertNotIn("walk_off_go", s.guard.memory)

    def test_seeing_the_main_or_its_target_there_is_enough(self):
        for who in ("main", "target"):
            s = self.setup()
            self.blind(s)
            if who == "main":
                s.party["Owentank"]["seen_by"] = ["Owenfrost", "Owenheal"]
            else:
                s.mobs[0]["seen_by"] = {"Owentank": 2.0, "Owenfrost": 28.0}   # A, the tank's target
            s.set("Owenfrost", pos=(-15, 0, 0))
            d = s.round()
            self.assertNotEqual(d["by"], self.SIGHT, who)
            for _ in range(5):                            # watched 4 s for casts refused for sight there: none
                s.round()
            self.assertEqual(spot_lines(s, "void"), [], who)
            self.assertNotIn("walk_off_go", s.guard.memory, who)

    def test_the_record_does_not_say_fight_on(self):
        s = self.setup()
        s.party["Owentank"]["seen_by"] = None
        for x in s.mobs:
            x["seen_by"] = None
        s.set("Owenfrost", pos=(-15, 0, 0))
        self.assertNotEqual(s.round()["by"], self.SIGHT)
        self.assertEqual(spot_lines(s, "void"), [])

    def test_the_mob_on_owenheal_counts_as_its_target(self):
        """Review item 8: blind to the tank and its target, but it sees the mob beating Owenheal (C3_rescue's)."""
        s = self.setup()
        self.blind(s)
        w = mob("W", (-2, 3, 0), "Owenheal")
        w["seen_by"] = {"Owenheal": 2.0, "Owenfrost": 13.3}
        s.mobs.append(w)
        s.set("Owenfrost", pos=(-15, 0, 0))
        self.assertNotEqual(s.round()["by"], self.SIGHT)
        self.assertEqual(spot_lines(s, "void"), [])

    def test_casts_refused_for_sight_there_count_as_not_seen(self):
        """Review item 4: its look shows A, but the server refuses every cast on it for sight from that spot."""
        s = self.setup()
        self.blind(s)
        s.mobs = [dict(mob("A", (13, 0, 0), "Owentank"), seen_by={"Owentank": 1.0, "Owenfrost": 28.0})]  # X, Y died
        for sp in (FB, FBALL, FBOLT):
            s.game.fail[("cast", sp)] = "ERR no line of sight to target"
        s.set("Owenfrost", pos=(-15, 0, 0))
        got = [s.round()["by"] for _ in range(4)]
        self.assertEqual(got.index(self.SIGHT), 2, f"one refused round is C4_los's turn, two: void and walk off less {got}")
        (v,) = spot_lines(s, "void")
        self.assertEqual((v["to"], v["why"]), ([-15.0, 0.0, 0.0], "casts refused for sight there"))

    def test_walks_back_to_where_it_last_saw_on_the_way(self):
        s = self.setup()
        s.set("Owenfrost", pos=(-5, 0, 0))                # still sees A here (the default look)
        s.round()
        self.blind(s)
        s.set("Owenfrost", pos=(-10, 0, 0))
        s.round()
        s.mobs = [mob("A", (13, 0, 0), "Owentank"), mob("X", (12, 2, 0), "Owentank"), mob("Y", (12, -2, 0), "Owentank")]
        self.blind(s)                                     # the root is over: X and Y went back to the tank
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([-5.0, 0.0, 0.0], self.SIGHT),
                         "the nearest point near where it still saw, not (-10, 0) where it did not")
        self.assertGreaterEqual(spot_lines(s, "pick")[-1]["candidates"]["sight_hint"], 1)

    def test_back_to_the_frost_nova_spot_when_it_saw_nowhere_on_the_way(self):
        """It saw the fight only where it cast Frost Nova; X and Y have gone back to the tank (12+ yd from there): the
        nearest place known to see is that spot, not (-10, 0) on the way it walked blind. Nobody else sees."""
        s = self.setup()
        self.blind(s)
        s.party["Owentank"]["seen_by"] = []
        s.set("Owenfrost", pos=(-8, 0, 0))
        s.round()
        s.mobs = [mob("A", (13, 0, 0), "Owentank"), mob("X", (12, 2, 0), "Owentank"), mob("Y", (12, -2, 0), "Owentank")]
        for x in s.mobs:
            x["seen_by"] = {"Owenblade": 56.0}            # only Owenblade sees them, from far off: no hint near here
        s.set("Owenblade", pos=(40, 40, 0))
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([0.0, 0.0, 0.0], self.SIGHT))

    def test_walk_off_less_stays_within_30_yd_of_owenheal(self):
        s = self.setup()
        self.blind(s)
        s.set("Owenheal", pos=(20, 25, 0))                # moved off: (-10, 0) would be 39 yd from it
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()
        self.assertNotEqual(act(d).get("do"), "move")
        (n,) = [n for n in spot_lines(s, "none") if n["rule"] == "C3_walk_off"]
        self.assertIn("anchor_out", n["candidates"]["dropped"])

    def test_first_pick_near_a_teammate_who_sees_the_main(self):
        def owenlight_back(s):
            s.set("Owenlight", pos=(-25, 0, 0))
            s.party["Owentank"]["seen_by"] = ["Owenlight"]
        s = self.setup(first=(-25.0, 0.0, 0.0), before=owenlight_back)
        self.assertGreaterEqual(spot_lines(s, "pick")[0]["candidates"]["sight_hint"], 1)

    def test_first_pick_near_a_teammate_who_sees_the_target(self):
        def owenlight_back(s):
            s.set("Owenlight", pos=(-25, 0, 0))
            s.mobs[0]["seen_by"] = {"Owentank": 1.0, "Owenfrost": 13.0, "Owenlight": 38.0}   # A, the tank's target
        self.setup(first=(-25.0, 0.0, 0.0), before=owenlight_back)

    def test_the_second_step_still_ranks_the_places_seen_before(self):
        """Seen at (-3, -4) on the way out; the first step back cannot use it (Y within 12 yd), the second can."""
        s = self.setup()
        s.set("Owenfrost", pos=(-3, -4, 0))               # the server's way out: it still sees A here
        s.round()
        self.blind(s)
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([-10.0, 0.0, 0.0], self.SIGHT))
        s.mobs = [mob("A", (13, 0, 0), "Owentank"), mob("X", (12, 2, 0), "Owentank"), mob("Y", (12, -2, 0), "Owentank")]
        self.blind(s)
        s.set("Owenfrost", pos=(-10, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([-3.0, -4.0, 0.0], self.SIGHT),
                         "near where it saw, not (-5, 0) nearer nor the Frost Nova spot that teammates see")

    def test_a_refused_walk_off_move_ends_it(self):
        s = self.setup(before=lambda s: s.game.fail.update({"move_to": "ERR cannot move there"}))
        s.round()
        self.assertNotIn("walk_off_go", s.guard.memory)

    def test_only_the_last_20_places_seen_are_kept(self):
        s = self.setup()
        s.guard.memory["walk_off_go"]["seen"] = [[100.0 + i, 0.0, 0.0] for i in range(mage.WALK_OFF_SEEN_MAX)]
        s.set("Owenfrost", pos=(-5, 0, 0))                # sees A here
        s.round()
        seen = s.guard.memory["walk_off_go"]["seen"]
        self.assertEqual((len(seen), seen[0], seen[-1]), (20, [101.0, 0.0, 0.0], [-5.0, 0.0, 0.0]))

    def test_with_the_second_action_on(self):
        """As live (decide/config.json second_action on): Frost Nova and the walk-off go in one round."""
        s = self.setup(second=True)
        self.assertEqual([(a[0], a[1].get("x")) for a in s.sent], [("cast", None), ("move_to", -15.0)])
        self.blind(s)
        s.set("Owenfrost", pos=(-15, 0, 0))
        s.round()
        self.assertIn(("move_to", -10.0), [(a[0], a[1].get("x")) for a in s.sent], "blind there: walks off less")
        self.assertEqual([v["to"] for v in spot_lines(s, "void")], [[-15.0, 0.0, 0.0]])

    def test_a_travel_hold_ends_the_walk_off(self):
        """Review item 1: T_travel's follow took over for 12 s; then the walk-off is not judged 48 yd off."""
        s = self.setup()
        real = s.pipe.process

        def held(rec, now):
            out = real(rec, now)
            out["outputs"]["Owenfrost"]["travel"] = {"hold": True, "state": "hold", "since": 1001.5, "why": "test"}
            return out
        s.pipe.process = held
        for i in range(12):                               # it follows the main north, 4 yd a round
            s.set("Owenfrost", pos=(-3, 4.0 * (i + 1), 0))
            self.assertTrue(s.round()["by"].startswith("Owenfrost/T_travel"))
        self.assertNotIn("walk_off_go", s.guard.memory)
        ends = [e for e in spot_lines(s, "end") if e["rule"] == "C3_walk_off"]
        self.assertEqual([e["why"] for e in ends], ["travel hold"], "follow-up item 5d: its own end line")
        self.assertEqual([a for a in spot_lines(s, "arrived") if a["rule"] == "C3_walk_off"], [],
                         "no 'arrived (timeout)' 50 yd off")
        s.pipe.process = real                             # released, 13 s after the pick
        self.blind(s)
        for _ in range(3):
            self.assertNotEqual(s.round()["by"], self.SIGHT)
        self.assertEqual(spot_lines(s, "void"), [])

    def test_after_a_detour_the_next_spot_is_nearer_than_the_voided_one(self):
        """Review item 2: the server walks it round about; 12 s later it is 26.9 yd from the Frost Nova spot, the
        voided spot was 15: the next one is at most 10 yd from it, not its own detour point 21.6 yd off."""
        s = self.setup()
        self.blind(s)
        s.set("Owentank", pos=(7, -2, 0))                 # the tank and A follow a little: A stays in Fireball's 35 yd
        s.mobs[0]["pos"] = [6.0, -2.0, 0.0]
        way = [(-3, -4), (-6, -8), (-10, -11), (-14, -12), (-18, -12), (-21, -12), (-23, -14), (-25, -16),
               (-26, -13), (-26, -12), (-26, -11), (-25, -10), (-24.5, -9.5)]   # 13 rounds: walk_state's 12 s timeout
        for x, y in way:
            s.set("Owenfrost", pos=(x, y, 0))
            d = s.round()
            if (x, y) == way[-2]:
                # Owenlight walked from there toward the Frost Nova spot: a trail that joins the mage's way where it
                # stopped (the tank's trail joins it only at the Frost Nova spot, ~39 yd back along its detour: a
                # "detour" now, Supervisor msg_3430340156c4 C)
                s.walked("Owenlight", [(-24, -9, 0), (-17, -4.5, 0), (-10, 0, 0)])
                s.set("Owenlight", pos=(-10, 0, 0))
        self.assertEqual(d["by"], self.SIGHT)
        (v,) = spot_lines(s, "void")
        self.assertEqual(v["why"], "not reached in 12 s, no sight to the main or its target")
        self.assertLessEqual(math.dist(act(d)["pos"][:2], (0, 0)), 15.0 - mage.WALK_OFF_LESS_YD)

    def test_judged_where_it_stops_not_2_yd_short(self):
        """Review item 3: walk_state calls it arrived at 3 yd while it still walks; judged on the point."""
        s = self.setup()
        s.set("Owenfrost", pos=(-8, 0, 0))
        s.round()
        self.blind(s)
        s.set("Owenfrost", pos=(-13, 0, 0))               # 2 yd short, 5 yd this round: still walking
        self.assertNotEqual(s.round()["by"], self.SIGHT)
        s.set("Owenfrost", pos=(-15, 0, 0))               # on the point it sees the tank
        s.party["Owentank"]["seen_by"] = ["Owenfrost"]
        s.round()
        self.assertEqual(spot_lines(s, "void"), [])

    def test_judged_2_s_after_arriving_even_if_it_keeps_moving(self):
        s = self.setup()
        self.blind(s)
        for i, p in enumerate([(-13, 0, 0), (-13.5, 1.2, 0), (-12.6, -0.6, 0)]):   # 1-3 yd off, never still
            s.set("Owenfrost", pos=p)
            s.round()
            self.assertEqual(len(spot_lines(s, "void")), 1 if i == 2 else 0, i)

    def test_judged_as_soon_as_it_stops_short(self):
        """A cast bar (or anything) stops it 2 yd short: judged the round it stands still, there."""
        s = self.setup()
        self.blind(s)
        s.guard.memory["gcd_until"] = s.now[0] + 5        # no cast bar starts meanwhile (it would hold the rule)
        for i, p in enumerate([(-13, 0, 0), (-13, 0, 0)]):
            s.set("Owenfrost", pos=p)
            s.round()
            self.assertEqual(len(spot_lines(s, "void")), i, i)

    def test_stuck_voids_the_spot_as_walk_stuck(self):
        for sees in (False, True):
            s = self.setup()
            self.blind(s)
            if sees:
                s.party["Owentank"]["seen_by"] = ["Owenfrost"]
            for _ in range(3):
                s.set("Owenfrost", pos=(-8, 0, 0))
                s.round()
            self.assertEqual([(v["to"], v["why"]) for v in spot_lines(s, "void")], [([-15.0, 0.0, 0.0], "walk stuck")],
                             sees)

    def test_with_a_mob_on_it_not_back_beside_owenheal(self):
        """Review item 7: X and Y chased it to the spot; stepping back next to Owenheal would bring them onto him."""
        s = self.setup()
        self.blind(s)
        s.mobs = [mob("A", (13, 0, 0), "Owentank"), mob("X", (-20, 2, 0), "Owenfrost"), mob("Y", (-20, -2, 0), "Owenfrost")]
        self.blind(s)
        s.set("Owenfrost", pos=(-15, 0, 0))
        self.assertNotEqual(act(s.round()).get("do"), "move")
        (n,) = [n for n in spot_lines(s, "none") if n["rule"] == "C3_walk_off"]
        self.assertIn("anchor_near", n["candidates"]["dropped"])

    def first_25(self, extra=None):
        """The first walk-off spot is (-25, 0): Owenlight stands there and sees the tank (a hint), as in the follow-up
        review's sketch; then Owenlight walks off. extra(s) runs before the Frost Nova round too."""
        def before(s):
            s.set("Owenlight", pos=(-25, 0, 0))
            s.party["Owentank"]["seen_by"] = ["Owenlight"]
            if extra:
                extra(s)
        s = self.setup(first=(-25.0, 0.0, 0.0), before=before)
        s.set("Owenlight", pos=(-60, -60, 0))
        return s

    def test_a_point_beside_the_frost_nova_spot_is_less_when_its_walk_keeps_clear(self):
        """Follow-up review item 2: P (0, 15) is 15 yd from the Frost Nova spot F, 13.2 / 16.3 yd from the frozen X / Y
        and its straight walk from (-25, 0) keeps 12.2 yd from X: walking there crosses no fight. The old "no farther
        than F" test dropped it (29.2 > 25 yd) with ~60 % of the ring."""
        s = self.first_25()
        # Owenblade walked from beside the Frost Nova spot up to P: its trail joins the mage's way there (Supervisor
        # msg_3430340156c4 C: a teammate's trail counts only when it joins the walker's way)
        s.walked("Owenblade", [(0, 3, 0), (0, 9, 0), (0, 15, 0)])
        s.set("Owenblade", pos=(0, 15, 0))
        self.blind(s)
        s.party["Owentank"]["seen_by"] = ["Owenblade"]   # Owenblade sees the tank from P
        s.set("Owenfrost", pos=(-25, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([0.0, 15.0, 0.0], self.SIGHT))
        cands = spot_lines(s, "pick")[-1]["candidates"]
        self.assertNotIn("past_nova", cands["dropped"])
        self.assertGreaterEqual(cands["sight_hint"], 1)

    def test_a_point_whose_walk_crosses_the_frozen_mobs_is_not(self):
        """(6, 14) is clear of every mob and 15.2 yd from F, but the straight walk from (-25, 0) passes 9.3 yd from X:
        through the fight ("path_fight"), even though a teammate who sees the tank stands there."""
        s = self.first_25()
        s.walked("Owenblade", [(6, 24, 0), (6, 19, 0), (6, 14, 0)])
        s.set("Owenblade", pos=(6, 14, 0))
        self.blind(s)
        s.party["Owentank"]["seen_by"] = ["Owenblade"]
        s.set("Owenfrost", pos=(-25, 0, 0))
        d = s.round()
        self.assertEqual(d["by"], self.SIGHT)
        self.assertNotEqual(act(d).get("pos"), [6.0, 14.0, 0.0])
        self.assertIn("path_fight", spot_lines(s, "pick")[-1]["candidates"]["dropped"])

    def watched(self, s):
        """At (-15, 0) it sees A (the default look): judged, the watch begins. Casts held by the global cooldown (a cast
        bar would hold the rule). -> the judgement time."""
        s.guard.memory["gcd_until"] = s.now[0] + 30
        s.set("Owenfrost", pos=(-15, 0, 0))
        t = s.now[0]
        s.round()
        self.assertEqual(s.guard.memory["walk_off_go"].get("judged_t"), t)
        return t

    def test_one_look_without_them_after_a_target_switch_is_judged_again(self):
        """Follow-up review item 1: the tank switched to Z, which its look does not show, for one round; then it sees
        Z: the spot stands (one round was voided "refused for sight" before, with no refusal at all)."""
        s = self.setup()
        self.watched(s)
        self.blind(s)
        z = mob("Z", (14, 5, 0), "Owentank")
        z["seen_by"] = {"Owentank": 2.0}
        s.mobs.append(z)
        s.set("Owentank", target="Z")
        self.assertNotEqual(s.round()["by"], self.SIGHT)
        z["seen_by"] = {"Owentank": 2.0, "Owenfrost": 29.0}
        for _ in range(4):
            s.round()
        self.assertEqual(spot_lines(s, "void"), [])

    def test_two_looks_in_a_row_without_them_void_it_with_that_reason(self):
        s = self.setup()
        self.watched(s)
        self.blind(s)
        z = mob("Z", (14, 5, 0), "Owentank")
        z["seen_by"] = {"Owentank": 2.0}
        s.mobs.append(z)
        s.set("Owentank", target="Z")
        got = [s.round()["by"] for _ in range(2)]
        self.assertEqual(got[1], self.SIGHT, got)
        (v,) = spot_lines(s, "void")
        self.assertEqual((v["to"], v["why"]), ([-15.0, 0.0, 0.0], "no sight to the main or its target there for 2 rounds"))
        self.assertEqual(s.guard.memory.get("los") or {}, {}, "no cast was refused")

    def test_the_watch_lasts_4_s(self):
        for late, voided in ((3, True), (5, False)):
            s = self.setup()
            t = self.watched(s)
            while s.now[0] < t + late:                    # it sees A until then
                s.round()
            self.blind(s)
            s.round()
            s.round()
            self.assertEqual(len(spot_lines(s, "void")), 1 if voided else 0, late)

    def test_a_round_the_record_says_nothing_neither_counts_nor_resets(self):
        """Blind, then a round without seen_by, then blind again: two blind looks, voided (the middle one is no sight)."""
        s = self.setup()
        self.watched(s)
        self.blind(s)
        s.round()
        s.party["Owentank"]["seen_by"] = None
        for x in s.mobs:
            x["seen_by"] = None
        s.round()
        self.assertEqual(spot_lines(s, "void"), [])
        self.blind(s)
        s.round()
        self.assertEqual([v["why"] for v in spot_lines(s, "void")], ["no sight to the main or its target there for 2 rounds"])

    def test_a_refusal_on_another_mob_does_not_void_on_takeover(self):
        """Review-mage-mana item 7: it sees A (its target) there; a cast on Z elsewhere was refused for sight; then
        another walk takes over: the spot is not voided (only refusals on the mobs it fights there count)."""
        s = self.setup()
        t = self.watched(s)
        s.guard.memory.setdefault("los", {})["Z"] = [t + 0.5]
        s.guard.last = {"action": {"do": "move", "pos": [30.0, 30.0, 0.0]}, "result": {"ok": True}, "t": s.now[0] - 0.5}
        s.round()
        self.assertNotIn("walk_off_go", s.guard.memory)
        self.assertEqual(spot_lines(s, "void"), [])

    def test_the_record_saying_nothing_during_the_watch_fights_on(self):
        s = self.setup()
        self.watched(s)
        s.party["Owentank"]["seen_by"] = None
        for x in s.mobs:
            x["seen_by"] = None
        for _ in range(5):
            self.assertNotEqual(s.round()["by"], self.SIGHT)
        self.assertEqual(spot_lines(s, "void"), [])

    def test_a_mob_already_on_it_does_not_block_every_walk(self):
        """path_fight counts only the mobs it stands 12+ yd from: X chased it to the spot (5.8 yd); every walk starts
        next to X, so X cannot count, or no point would ever qualify. Back to the Frost Nova spot (seen there)."""
        s = self.setup()
        s.mobs = [mob("A", (13, 0, 0), "Owentank"), mob("X", (-20, -3, 0), "Owenfrost")]
        self.blind(s)
        s.set("Owenheal", pos=(0, 10, 0))
        s.set("Owenfrost", pos=(-15, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([0.0, 0.0, 0.0], self.SIGHT))

    def test_line_of_sight_walk_during_the_watch_after_a_refusal_voids_the_spot(self):
        """Follow-up review item 3: one round of casts refused for sight there (with fallbacks: two refusals, one round)
        and C4_los walks to Owenlight, who sees A, before the watch counts two: the blind spot is voided anyway; not
        when its look shows the main there (then refusals never count)."""
        for main_seen in (False, True):
            s = self.setup()
            s.mobs = [dict(mob("A", (13, 0, 0), "Owentank"), seen_by={"Owentank": 1.0, "Owenfrost": 28.0,
                                                                      "Owenlight": 23.6})]   # X, Y died
            if main_seen:
                s.party["Owentank"]["seen_by"] = ["Owenfrost"]
            s.set("Owenlight", pos=(-6, -14, 0))
            for sp in (FB, FBALL, FBOLT):
                s.game.fail[("cast", sp)] = "ERR no line of sight to target"
            s.set("Owenfrost", pos=(-15, 0, 0))
            got = [s.round()["by"] for _ in range(3)]
            self.assertEqual(got[1], "Owenfrost/C_fight/C4_line_of_sight", got)
            if main_seen:
                self.assertEqual(spot_lines(s, "void"), [])
                continue
            (v,) = spot_lines(s, "void")
            self.assertEqual((v["to"], v["why"]), ([-15.0, 0.0, 0.0], "casts refused for sight there"))
            self.assertIn([-15.0, 0.0, 0.0], s.guard.memory["save_void"])

    def test_no_anchor_for_the_walk_off_less_logs_none_without_candidates(self):
        """Follow-up review item 5c: Owenheal gone and the main itself: no point is looked for, the line says so."""
        s = self.setup()
        self.blind(s)
        s.set("Owenfrost", pos=(-15, 0, 0))
        with mock.patch.object(mage, "heal_anchor", return_value=(None, None, None)):
            self.assertNotEqual(act(s.round()).get("do"), "move")
        n = [n for n in spot_lines(s, "none") if n["rule"] == "C3_walk_off"][-1]
        self.assertEqual((n["why"], n.get("candidates"), n["fallback"]),
                         ("walk off less: no anchor", None, "fight on from here"))

    def test_a_second_pass_in_the_same_round_counts_the_blind_look_once(self):
        """With the second action on, the tree runs twice in a round (an instant first): one blind look is one round."""
        s = self.setup()
        s.settings = {"Owenfrost": {"second_action": True}}
        for sp in (FBALL, FBOLT, POLY, FS):
            s.game.fail[("cast", sp)] = "ERR out of range"   # nothing lands at the arrival round (A 28 yd off)
        s.set("Owenfrost", pos=(-15, 0, 0))
        s.round()
        self.assertIsNotNone(s.guard.memory["walk_off_go"].get("judged_t"))
        s.game.fail.clear()
        for name in ("Polymorph", "Flamestrike"):
            s.ex.unavailable[name] = s.now[0] + 30         # the nukes only
        self.blind(s)
        z = mob("Z", (3, 5, 0), "Owentank")               # the tank's new target, 18.7 yd: Fire Blast reaches it
        z["seen_by"] = {"Owentank": 2.0}
        s.mobs.append(z)
        s.set("Owentank", target="Z")
        s.guard.memory.setdefault("threat_held", {})["Z"] = (s.now[0] - 5, s.now[0] - 5)
        d = s.round()
        self.assertEqual(act(d).get("spell"), FB, "an instant first: the second pass runs")
        self.assertEqual(spot_lines(s, "void"), [])

    def test_first_pick_near_a_teammate_who_sees_the_mob_on_owenheal(self):
        """Follow-up review item 4 (M1): the mob beating Owenheal is a mob it fights (rescue), its seer is a hint."""
        def owenlight_back(s):
            s.set("Owenlight", pos=(-25, 0, 0))
            w = mob("W", (-2, 3, 0), "Owenheal")
            w["seen_by"] = {"Owenheal": 2.0, "Owenlight": 23.2}
            s.mobs.append(w)
        s = self.setup(first=(-25.0, 0.0, 0.0), before=owenlight_back)
        self.assertGreaterEqual(spot_lines(s, "pick")[0]["candidates"]["sight_hint"], 1)

    def test_a_voided_spot_is_not_picked_again_in_the_same_fight(self):
        """Live 10:51:04 the same blind point (-224.6, 2121.3) was the walk-off spot again (the next fight then)."""
        s = self.setup()
        self.blind(s)
        s.set("Owenfrost", pos=(-15, 0, 0))
        s.round()                                         # voided, walks off less to (-10, 0)
        s.set("Owenfrost", pos=(0, 0, 0))                 # back where it was (the server walked it back), sees again
        s.party["Owentank"]["seen_by"] = None
        for x in s.mobs:
            x["seen_by"] = {"Owentank": 2.0, "Owenfrost": 5.0}
        s.guard.memory.pop("walk_off_go", None)
        s.guard.memory["walk_off"] = s.now[0]             # another Frost Nova landed
        d = s.round()
        self.assertEqual((act(d).get("pos"), d["by"]), ([-20.0, 0.0, 0.0], "Owenfrost/C_fight/C3_group/walk_off"),
                         "(-15, 0) is void, so are its 4 yd neighbours")

    def test_stuck_on_the_way_counts_as_there(self):
        s = self.setup()
        self.blind(s)
        for _ in range(3):                                # it does not get anywhere: walk_state finds it stuck
            s.set("Owenfrost", pos=(-8, 0, 0))
            s.round()
        self.assertEqual([v["to"] for v in spot_lines(s, "void")], [[-15.0, 0.0, 0.0]])
        nones = [n for n in spot_lines(s, "none") if n["rule"] == "C3_walk_off"]
        self.assertEqual([n["fallback"] for n in nones], ["fight on from here"], "3 yd off the Frost Nova spot: no less")

    def test_another_walk_ends_the_walk_off(self):
        s = self.setup()
        s.guard.last = {"action": {"do": "move", "pos": [30.0, 30.0, 0.0]}, "result": {"ok": True}, "t": s.now[0] - 0.5}
        s.round()
        self.assertNotIn("walk_off_go", s.guard.memory)

    def test_the_walk_off_is_forgotten_when_the_fight_ends_on_the_way(self):
        s = self.setup()
        s.mobs = []
        s.set("Owentank", combat=False, target=None)
        for i in range(5):                                # still walking there (2 yd a round) when the fight ends;
            s.set("Owenfrost", pos=(-2.0 - 2 * i, 0, 0), auras=["Drink"])   # drinking: no follow out of combat
            s.round()
        self.assertNotIn("walk_off_go", s.guard.memory, "not judged in the next fight")

    def test_the_rule_sits_after_survive_before_the_group(self):
        f = next(n for n in mage.TREE.children if n.name == "C_fight")
        names = [n.name for n in f.children]
        self.assertEqual(names[names.index("C2_survive") + 1:names.index("C3_group") + 1],
                         ["C3_walk_off_sight", "C3_group"])


class Survive(unittest.TestCase):
    def test_low_hp_walks_toward_the_healer_on_the_trail(self):
        s = Sim()
        for i in range(8):                                # walk in from x = -35 to 0 (trail points every 5 yd)
            for n in s.party:
                s.set(n, pos=(-35 + 5 * i, 0, 0))
            s.round()
        for _ in range(4):                                # arrived: no travel hold (common/travel.py)
            s.round()
        s.set("Owenheal", pos=(-40, 0, 0))
        s.fight([mob("A", (1, 0, 0), "Owentank")], me=(0, 0, 0))
        s.set("Owenfrost", hp=40)
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenfrost/C_fight/C2_survive"))
        self.assertEqual(act(d)["pos"][0], -15.0, "the nearest trail point 15-30 yd from Owenheal, 12+ yd from A")

    def test_frost_nova_first_when_hit_in_melee(self):
        s = Sim()
        s.set("Owenheal", pos=(-60, 0, 0))
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (1, 15, 0), "Owenfrost")], me=(0, 15, 0))
        s.walked("Owenfrost", [(x, 15, 0) for x in range(-40, 1, 5)])  # it came from the west
        s.set("Owenfrost", hp=40)
        self.assertEqual(act(s.round())["spell"], NOVA)
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"]), ("move", [-35.0, 15.0, 0.0]), "back along its own trail")

    def test_survive_retreats_onto_a_teammates_walked_points(self):
        """User 2026-12-04 "后退只能用走过的，队友的也算": its own trail has nothing 15-30 yd from Owenheal, but
        Owenheal walked in along y = 15: back onto Owenheal's trail."""
        s = Sim()
        s.set("Owenheal", pos=(-60, 0, 0))
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (1, 15, 0), "Owenfrost")], me=(0, 15, 0))
        s.walked("Owenheal", [(x, 15, 0) for x in range(-60, 1, 5)])
        s.set("Owenfrost", hp=40)
        self.assertEqual(act(s.round())["spell"], NOVA)
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", [-35.0, 15.0, 0.0]))

    def test_survive_no_walked_point_no_walk(self):
        """Nobody walked anywhere 15-30 yd from Owenheal: no walk (no computed point)."""
        s = Sim()
        s.set("Owenheal", pos=(-60, 0, 0))
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("X", (1, 15, 0), "Owenfrost")], me=(0, 15, 0))
        s.set("Owenfrost", hp=40)
        self.assertEqual(act(s.round())["spell"], NOVA)
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "move")

    def test_in_reach_and_in_sight_no_walk(self):
        s = Sim()
        s.set("Owenheal", pos=(-20, 15, 0), seen_by=["Owenfrost"])
        s.fight([mob("A", (1, 0, 0), "Owentank")], me=(0, 15, 0))
        s.set("Owenfrost", hp=40)
        self.assertNotEqual(s.round()["by"], "Owenfrost/C_fight/C2_survive")

    def test_the_mob_on_it_is_hit_while_the_tank_has_no_target(self):
        """Live 2026-12-06 15:33:14-32 (Blackfathom Deeps): the tank's lock had died and it waited for the next mob
        to come (dungeon rule); a Fallenroot Shadowstalker beat Owenfrost from 28 % to dead while the mage held
        C6_nothing (tank_target_not_fighting) for 18 s. The mob on the mage itself is hit; a mob on someone else
        still waits for the tank's pick."""
        s = Sim()
        s.set("Owenheal", pos=(-20, 15, 0), seen_by=["Owenfrost"])   # in reach and sight: no survive walk
        s.fight([mob("X", (1, 15, 0), "Owenfrost")], me=(0, 15, 0), tank_target=None)
        s.set("Owenfrost", hp=28, combat=True, attackers=["X"])
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("target"), d["by"]), ("cast", "X", "Owenfrost/C_fight/C4_nuke"))
        s2 = Sim()
        s2.set("Owenheal", pos=(-20, 15, 0), seen_by=["Owenfrost"])
        s2.fight([mob("Y", (12, 15, 0), "Owenlight")], me=(0, 15, 0), tank_target=None)
        self.assertEqual(s2.round()["by"], "Owenfrost/C_fight/C6_nothing", "not on the mage: the tank picks first")


class RealPointsNotInMelee(unittest.TestCase):
    """review-real-points item 3: the tank's spot is a real point that sees the mob, but it is in its melee."""

    def test_line_of_sight_to_a_seer_out_of_melee_not_the_tank(self):
        s = Sim()
        s.set("Owenlight", pos=(20, 0, 0))
        s.fight([mob("A", (40, 0, 0), "Owentank")], me=(20, 15, 0))   # 25 yd from A: in range, but no sight
        s.set("Owentank", pos=(39, 0, 0), combat=True, target="A")
        for sp in (FB, FBALL, FBOLT):
            s.game.fail[("cast", sp)] = "ERR no line of sight to target"
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}
        s.mobs[0]["seen_by"] = {"Owentank": 1.0, "Owenlight": 20.0}
        moves = []
        for _ in range(4):
            s.mobs[0]["seen_by"] = {"Owentank": 1.0, "Owenlight": 20.0}
            d = s.round()
            if act(d).get("do") == "move":
                moves.append((act(d)["pos"], d["by"]))
        self.assertTrue(moves, "it walks to see A")
        self.assertEqual(moves[0], ([20.0, 0.0, 0.0], "Owenfrost/C_fight/C4_line_of_sight"), "where Owenlight sees A, 20 yd off")

    def test_step_in_never_to_the_tank_in_melee(self):
        s = Sim()
        s.fight([mob("A", (60, 0, 0), "Owentank")], me=(0, 0, 0))
        s.set("Owentank", pos=(59, 0, 0), combat=True, target="A")
        s.walked("Owentank", [(59, 30, 0), (59, 10, 0), (59, 0, 0)])  # it came from the north: no point 12-28 yd
        s.hold_threat()
        for _ in range(3):
            d = s.round()
            if act(d).get("do") == "move":
                self.assertGreaterEqual(math.dist(act(d)["pos"][:2], (60, 0)), 12.0, "not into A's melee")


class Rescue(unittest.TestCase):
    def test_rescue_at_once_even_when_the_main_target_can_be_hit(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("W", (-9, 5, 0), "Owenheal")])
        s.guard.memory["threat_held"] = {"A": (900.0, 999.0)}  # the tank has held A long enough
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), ("Owenfrost/C_fight/C3_rescue", "W"),
                         "user 2026-12-04: the mob on the healer first, no threat wait")
        s.mobs = [mob("A", (1, 0, 0), "Owentank")]       # W dead: back to the main's target
        s.round()                                         # (the global cooldown)
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), ("Owenfrost/C_fight/C4_nuke", "A"))

    def test_rescue_comes_after_survive_and_the_group_frost_nova(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("W", (-9, 5, 0), "Owenheal"),
                 mob("X", (-4, 13, 0), "Owenfrost"), mob("Y", (-6, 13, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenfrost/C_fight/C3_group/frost_nova", NOVA))

    def test_never_hits_a_sheep(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank")])
        marks.write("Owenfrost-other", {"sheep": {"A": 9e9}}, s.now[0], s.guard.marks_dir)
        for _ in range(4):
            self.assertNotEqual(act(s.round()).get("target"), "A")

    def test_no_cast_inside_the_global_cooldown(self):
        s = Sim()
        s.fight([mob("A", (1, 0, 0), "Owentank"), mob("W", (-9, 5, 0), "Owenheal")])
        got = [act(s.round()).get("spell") for _ in range(4)]
        self.assertEqual(got, [FB, None, FBALL, None], "a cast every other round: 1.5 s after any accepted cast")


class Buffs(unittest.TestCase):
    """Out of combat (Supervisor for the user 2026-12-08, audit M1): a missing Frost Armor on itself (no target), else
    Arcane Intellect on Owenheal, Owenlight, itself (by id, its own id on itself); mana >= 70 %, not drinking; one cast
    with the others needed as fallbacks; not landed -> back off."""

    def sim(self, armor=True, ai_missing=()):
        s = Sim(book=MAGE_BUFFS)
        for n in IDS:
            auras = [] if n in ai_missing else ["Arcane Intellect"]
            if n == "Owenfrost" and armor:
                auras.append("Frost Armor")
            s.set(n, auras=auras)
        return s

    def rotation(self, s):
        return [r for r in (json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines())
                if r.get("rotation")]

    def test_frost_armor_first_without_a_target_arcane_intellect_as_fallbacks(self):
        s = self.sim(armor=False, ai_missing=tuple(IDS))
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenfrost/B_out_of_combat/buffs", ARMOR))
        self.assertNotIn("target", act(d))
        self.assertEqual([(f["spell"], f.get("target")) for f in act(d)["fallback"]],
                         [(AI, "2137"), (AI, "2135"), (AI, "2138")], "only the mana users, in this order")
        self.assertEqual(s.sent, [("cast", {"spell": ARMOR})], "range 0: no target")

    def test_arcane_intellect_by_id_and_its_own_id_on_itself(self):
        s = self.sim(ai_missing=("Owenheal",))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (AI, "2137"))
        s = self.sim(ai_missing=("Owenfrost",))
        s.round()
        self.assertEqual(s.sent, [("cast", {"spell": AI, "target": "2138"})], "range 30: never without a target")

    def test_never_on_the_tank_or_the_rogue_the_follow_goes_on(self):
        s = self.sim(ai_missing=("Owentank", "Owenblade"))
        s.set("Owentank", pos=(10, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"], act(d)["target"]),
                         ("Owenfrost/B_out_of_combat/follow_main", "follow", "2136"))

    def test_mana_floor_70(self):
        s = self.sim(ai_missing=("Owenheal",))
        s.set("Owenfrost", mana=(621, 900))               # 69 %
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "cast")
        s.set("Owenfrost", mana=(630, 900))               # 70 %
        self.assertEqual(act(s.round()).get("spell"), AI)

    def test_a_buff_it_cannot_pay_is_not_sent(self):
        """2026-12-08 ("按法术消耗判断"): 71 % of a small pool, 100 mana, Arcane Intellect costs 185."""
        s = self.sim(ai_missing=("Owenheal",))
        s.set("Owenfrost", mana=(100, 140))
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "cast")

    def test_not_in_a_fight_or_while_drinking(self):
        s = self.sim(armor=False, ai_missing=tuple(IDS))
        s.fight([mob("A", (1, 0, 0), "Owentank")])
        for _ in range(4):
            self.assertNotIn(act(s.round()).get("spell"), (ARMOR, AI))
        s = self.sim(armor=False, ai_missing=tuple(IDS))
        s.set("Owenfrost", auras=["Drink"])
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "cast")

    def test_out_of_30_yd_skipped(self):
        s = self.sim(ai_missing=("Owenheal", "Owenlight"))
        s.set("Owenheal", pos=(31, 0, 0))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], act(d).get("fallback")), (AI, "2135", None))

    def test_not_landed_backs_off_and_landed_is_logged(self):
        s = self.sim(ai_missing=("Owenheal",))
        casts = []
        for _ in range(12):
            t = s.now[0]
            if act(s.round()).get("spell") == AI:
                casts.append(t - 1000.0)
        self.assertEqual(casts, [0.0, 11.0], "a miss waits 10 s")
        s.set("Owenheal", auras=["Arcane Intellect"])     # the second one lands (judged on the next status)
        s.round()
        kinds = [(r["rotation"], r["spell"], r["target"]) for r in self.rotation(s)]
        self.assertEqual(kinds, [("buff_missed", "Arcane Intellect", "Owenheal"),
                                 ("buff_landed", "Arcane Intellect", "Owenheal")])

    def test_the_rule_sits_before_the_follow(self):
        b = next(n for n in mage.TREE.children if n.name == "B_out_of_combat")
        self.assertEqual([n.name for n in b.children], ["casting", "rest", "buffs", "restock", "handoff",
                                                         "follow_stalled", "follow_main"],
                         "the water hand-off (2026-12-08) after the restock")

    def test_frost_armor_not_landed_backs_off_30_s(self):
        s = self.sim(armor=False)
        casts = []
        for _ in range(36):
            t = s.now[0]
            if act(s.round()).get("spell") == ARMOR:
                casts.append(t - 1000.0)
        self.assertEqual(casts, [0.0, 32.0])


# ---------- mana (Supervisor for the user 2026-12-08, msg_d1a875f0464e / msg_91055706efa4) ----------
SCORCH, SHOOT, CONJ2, CONJ3 = 2948, 5019, 5505, 5506
# the live mage of 2026-12-08 knows Scorch (its log tried Fire Blast / Scorch / Fireball / Frostbolt) and Conjure Water;
# costs and ids are the classic 1.12 values (rank 3 Conjure Water: 180 mana, 3 s, 2 Conjured Purified Water)
MAGE_MANA = {"spells": MAGE["spells"] + [
    {"id": SCORCH, "name": "Scorch", "rank": "Rank 1", "cost": 50, "power": "mana", "range": 30, "cooldown_ms": 0},
    {"id": CONJ2, "name": "Conjure Water", "rank": "Rank 2", "cost": 105, "power": "mana", "range": 0, "cooldown_ms": 0},
    {"id": CONJ3, "name": "Conjure Water", "rank": "Rank 3", "cost": 180, "power": "mana", "range": 0, "cooldown_ms": 0},
]}
NUKES = (FB, SCORCH, FBALL, FBOLT)
PURIFIED, FRESH = "Conjured Purified Water", "Conjured Fresh Water"


def rotations(s, kind=None):
    p = s.guard.log_path
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if '"rotation"' in x] if p.exists() else []
    return [r for r in rows if kind is None or r["rotation"] == kind]


def casts_sent(s):
    return [a[1]["spell"] for a in s.game.acts() if a[0] == "cast"]


class DryMana(unittest.TestCase):
    """In a fight (Supervisor 2026-12-08: "战斗中蓝不够放任何法术时，不要每轮把四个法术都试一遍：有魔杖就 Shoot，没有就站着
    等，并且按法术消耗判断，不发明知会被拒的施法"). Live Shadowfang Keep 11:30:43-11:33:27 UTC: 45 rounds refused "not enough
    power" (39 outright), each trying Fire Blast / Scorch / Fireball / Frostbolt (107 refused tries)."""

    def sim(self, mana=(40, 1701), book=MAGE_MANA):
        s = Sim(book=book)
        s.fight([mob("A", (1, 0, 0), "Owentank")])
        s.set("Owenfrost", mana=mana)
        s.hold_threat()
        return s

    def test_the_11_16_case_no_futile_cast_the_wand_instead(self):
        s = self.sim()
        got = [s.round()["by"] for _ in range(8)]
        self.assertEqual([sp for sp in casts_sent(s) if sp in NUKES], [], "nothing it cannot pay is sent")
        self.assertEqual(set(casts_sent(s)), {SHOOT})
        self.assertEqual([a[1].get("target") for a in s.game.acts() if a[0] == "cast"][0], "A")
        self.assertEqual(len(casts_sent(s)), 3, f"Shoot again only every 3 s (a wand keeps shooting): {got}")
        self.assertTrue(all(b in ("Owenfrost/C_fight/C5_wand",) for b in got), got)
        (r,) = rotations(s, "mana_short")
        self.assertEqual((r["mana"], r["cheapest"]["cost"], r["wand"], r["target"]), (40, 50, "ok", "Mob A"))

    def test_only_the_spells_it_can_pay_go_out(self):
        s = self.sim(mana=(60, 1701))                     # Scorch 50, Frostbolt 50: yes; Fire Blast 75, Fireball 95: no
        d = s.round()
        self.assertEqual((act(d)["spell"], [f["spell"] for f in act(d).get("fallback") or []]), (SCORCH, [FBOLT]))
        self.assertEqual([a[1]["spell"] for a in s.sent], [SCORCH])

    def test_no_wand_stands_and_waits(self):
        for how in ("no Shoot spell", "the skill file turns Shoot off"):
            if how == "no Shoot spell":
                s = self.sim(book={"spells": [x for x in MAGE_MANA["spells"] if x["name"] != "Shoot"]})
            else:
                s = self.sim()
                s.ex.allowed = set(skills.enabled(skills.load("Owenfrost")[0])) - {"Shoot"}
            for _ in range(5):
                d = s.round()
                self.assertEqual((d["action"], d["by"]), (None, "Owenfrost/C_fight/C5_wand"), how)
            self.assertEqual(casts_sent(s), [], how)
            self.assertEqual([r["wand"] for r in rotations(s, "mana_short")], ["none"], how)

    def test_a_shoot_refused_for_no_wand_is_not_tried_again(self):
        s = self.sim()
        s.game.fail[("cast", SHOOT)] = "ERR requires a ranged weapon equipped"
        for _ in range(6):
            s.round()
        self.assertEqual(casts_sent(s), [SHOOT], "one try, then 10 minutes off")
        (r,) = rotations(s, "no_wand")
        self.assertEqual(r["retry_in_s"], mage.NO_WAND_S)
        self.assertEqual([x["wand"] for x in rotations(s, "mana_short")], ["ok", "none"])

    def test_with_mana_again_it_casts_again(self):
        s = self.sim()
        for _ in range(3):
            s.round()
        s.set("Owenfrost", mana=(300, 1701))
        for _ in range(3):
            s.round()
        self.assertIn(FB, casts_sent(s))
        self.assertEqual(len(rotations(s, "mana_short")), 1)

    def test_the_mob_on_owenheal_is_shot_first(self):
        s = self.sim()
        s.mobs.append(mob("W", (-8, 6, 0), "Owenheal"))
        s.round()
        self.assertEqual([(a[1]["spell"], a[1].get("target")) for a in s.sent], [(SHOOT, "W")])

    def test_no_frost_nova_nor_polymorph_it_cannot_pay(self):
        s = Sim(book=MAGE_MANA)
        s.fight([mob("A", (13, 0, 0), "Owentank"), mob("X", (2, 2, 0), "Owenfrost"), mob("Y", (3, -1, 0), "Owenfrost")],
                me=(0, 0, 0))
        s.set("Owenfrost", mana=(40, 1701))
        for _ in range(5):
            s.round()
        self.assertNotIn(NOVA, casts_sent(s))
        self.assertNotIn(POLY, casts_sent(s))
        self.assertEqual(set(casts_sent(s)), {SHOOT})

    def test_a_power_refusal_still_marks_the_spells(self):
        """wow-cast-fallback-on-failure: the record said it could pay, the server said no: marked 3 s, not sent again."""
        s = self.sim(mana=(100, 1701))
        for sp in NUKES:
            s.game.fail[("cast", sp)] = "ERR not enough power (mana/rage/energy)"
        s.round()
        self.assertEqual([a[1]["spell"] for a in s.sent], [FB, SCORCH, FBALL, FBOLT])
        s.round()
        s.round()
        self.assertEqual([a for a in s.sent if a[0] == "cast" and a[1]["spell"] in NUKES], [], "3 s off")

    def test_what_it_can_pay_out_of_range_it_steps_in(self):
        """33 yd: Scorch / Frostbolt (50, 30 yd) it can pay are out of range, Fireball (35 yd) reaches but costs 95: it
        steps in for the ones it can pay (not the wand: 30 yd)."""
        s = Sim(book=MAGE_MANA)
        s.fight([mob("A", (33, 0, 0), "Owentank")], me=(0, 0, 0))
        s.walked("Owentank", [(x, 0, 0) for x in range(0, 34, 5)])
        s.set("Owenfrost", mana=(60, 1701))
        s.hold_threat()
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("move", "Owenfrost/C_fight/C4_nuke"))
        self.assertEqual(casts_sent(s), [])

    def test_no_shoot_while_walking(self):
        s = self.sim()
        s.guard.memory["move"] = {"to": [-5.0, 30.0, 0.0], "sent": s.now[0], "started": s.now[0]}
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenfrost/C_fight/C5_wand"))
        self.assertEqual([r["wand"] for r in rotations(s, "mana_short")], ["walking"])

    def test_the_wand_steps_in_when_out_of_reach(self):
        """Review item 4: 33 yd, 40 mana: before, it stood until it could pay a spell; now it walks into wand range."""
        s = Sim(book=MAGE_MANA)
        s.fight([mob("A", (33, 0, 0), "Owentank")], me=(0, 0, 0))
        s.walked("Owentank", [(x, 0, 0) for x in range(0, 34, 5)])
        s.set("Owenfrost", mana=(40, 1701))
        s.hold_threat()
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("move", "Owenfrost/C_fight/C5_wand"))
        self.assertLessEqual(math.dist(act(d)["pos"][:2], (33, 0)), mage.APPROACH_YD)
        self.assertEqual([p["rule"] for p in spot_lines(s, "pick")], ["C5_wand/step_in"])
        self.assertEqual([r["wand"] for r in rotations(s, "mana_short")], ["out_of_range"])

    def test_a_follow_or_a_move_stops_the_wand_it_shoots_again(self):
        s = self.sim()
        s.round()
        s.round()                                         # it shoots on (the Shoot is learnt)
        self.assertEqual(casts_sent(s), [SHOOT])
        self.assertEqual(s.guard.memory["wand"]["target"], "A")
        s.guard.last = {"action": {"do": "stop_follow"}, "result": {"ok": True}, "t": s.now[0] - 0.5}
        s.round()                                         # 2 s after the first Shoot: the wand stopped, again
        self.assertEqual(casts_sent(s), [SHOOT, SHOOT])

    def test_a_wand_pairs_with_nothing(self):
        """decide/pairing.py: a move after Shoot stops the wand, Shoot after a move would be cut: no pair."""
        from decide import pairing
        s = self.sim()
        shoot = {"do": "cast", "spell": SHOOT, "target": "A"}
        move = {"do": "move", "pos": [1.0, 2.0, 3.0]}
        no_bar = lambda c, e: 0.0  # noqa: E731  only BAR_NAMES decides
        self.assertEqual(pairing.allowed(shoot, {"ok": True, "spell_id": SHOOT}, move, None, book=s.ex.spell,
                                         cast_time=no_bar), (False, "cast_bar"))
        self.assertEqual(pairing.allowed(move, {"ok": True}, shoot, None, book=s.ex.spell, cast_time=no_bar),
                         (False, "moving_breaks_cast_bar"))


class Rest(unittest.TestCase):
    """Out of combat (Supervisor 2026-12-08 msg_d1a875f0464e: "脱战时蓝低于 40% 就喝水（包里有水就喝，没有就先用 Conjure
    Water 造水再喝，造水本身也要蓝，蓝太少时先坐下回）。喝水时等喝满或进入战斗再停 ... 法师造水时多造一些，给牧师和骑士也备一份";
    msg_91055706efa4: "手动走的时候，法师留在原地喝。但主力离开 40 码以上、法师的蓝已经到 70% 以上时，就停下不喝了，去跟上")."""

    REST = "Owenfrost/B_out_of_combat/rest/"

    def sim(self, mana=(500, 1701), drinks=None, bags=True, free=5):
        s = Sim(book=MAGE_MANA)
        s.set("Owentank", pos=(3, 0, 0))
        b = {"free": free, "total": 54, "level": "ok", "age_s": 10.0, "drinks": dict(drinks or {})} if bags else None
        s.set("Owenfrost", pos=(0, 0, 0), mana=mana, bags=b, level=28)   # level 28 as live (review item 2)
        real, t_read = s.round, s.now[0] - 10.0

        def aging(dt=1.0):                                # the collector's bag read gets older (bags_s 300)
            if s.party["Owenfrost"].get("bags"):
                s.party["Owenfrost"]["bags"]["age_s"] = round(s.now[0] - t_read, 1)
            return real(dt)
        s.round = aging
        return s

    def test_below_40_drinks_the_best_water_it_carries(self):
        s = self.sim(drinks={FRESH: 3, PURIFIED: 1})
        d = s.round()
        self.assertEqual(d["by"], self.REST + "drink")
        self.assertEqual(act(d), {"do": "use_item", "item": PURIFIED, "fallback": [{"item": FRESH}],
                                  "why": "rest: mana 29% (500/1701): Conjured Purified Water"})
        (r,) = rotations(s, "rest_start")
        self.assertEqual((r["why"], r["mana"], r["water"], r["known"]), ("mana", 29, 4, True))

    def test_at_40_it_does_not_rest(self):
        s = self.sim(mana=(681, 1701), drinks={PURIFIED: 1})   # 40 %
        self.assertNotIn("/rest/", s.round()["by"])

    def drink_then(self, s):
        """It drinks; from the next round its aura is on."""
        self.assertEqual(act(s.round()).get("do"), "use_item")
        s.set("Owenfrost", auras=["Drink"])

    def test_while_drinking_no_cast_no_follow_until_full(self):
        s = self.sim(drinks={PURIFIED: 3})
        self.drink_then(s)
        s.set("Owentank", pos=(25, 0, 0))                 # the main walks off by hand, 25 yd: it stays
        for pct in (50, 70, 90):
            s.set("Owenfrost", mana=(1701 * pct // 100, 1701))
            d = s.round()
            self.assertEqual((d["action"], d["by"]), (None, self.REST + "drinking"), pct)
        s.set("Owenfrost", mana=(1701, 1701))
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("follow", "Owenfrost/B_out_of_combat/follow_main"), "full: on")
        self.assertEqual([r["why"] for r in rotations(s, "rest_end")], ["full"])

    def test_a_drink_over_below_full_drinks_again(self):
        s = self.sim(drinks={PURIFIED: 3})
        self.drink_then(s)
        s.round()
        s.set("Owenfrost", auras=[], mana=(1326, 1701))   # the water is drunk (78 %), not full
        d = s.round()
        self.assertEqual((act(d).get("item"), d["by"]), (PURIFIED, self.REST + "drink"))

    def test_a_fight_ends_the_rest(self):
        s = self.sim(drinks={PURIFIED: 3})
        self.drink_then(s)
        s.fight([mob("A", (1, 0, 0), "Owentank")], me=(0, 0, 0))
        d = s.round()
        self.assertTrue(d["by"].startswith("Owenfrost/C_fight"), d["by"])
        self.assertEqual([r["why"] for r in rotations(s, "rest_end")], ["combat"])

    def test_main_40_yd_off_at_70_pct_it_stops_drinking_and_follows(self):
        s = self.sim(drinks={PURIFIED: 3})
        self.drink_then(s)
        s.set("Owentank", pos=(45, 0, 0))
        s.set("Owenfrost", mana=(1105, 1701))             # 65 %: it drinks on
        self.assertEqual(s.round()["by"], self.REST + "drinking")
        s.set("Owenfrost", mana=(1276, 1701))             # 75 %: it goes
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("target"), d["by"]),
                         ("follow", "2136", "Owenfrost/B_out_of_combat/follow_main"))
        self.assertEqual([r["why"] for r in rotations(s, "rest_end")], ["main_far"])
        s.round()                                         # the aura still on: that drink stays let go
        self.assertNotIn("/rest/", s.round()["by"])
        self.assertEqual(len(rotations(s, "rest_start")), 1)

    def test_the_main_walks_off_by_hand_it_stays_and_drinks(self):
        s = self.sim(drinks={PURIFIED: 3})
        for i in range(4):                                # the agent walks the tank 5 yd a round
            s.set("Owentank", pos=(3 + 5 * i, 0, 0))
            d = s.round()
            self.assertNotEqual(act(d).get("do"), "follow", i)
            if i == 0:
                self.assertEqual(act(d).get("do"), "use_item")
                s.set("Owenfrost", auras=["Drink"])
        self.assertEqual([a[0] for a in s.game.acts()], ["use_item"])

    def test_the_follow_is_stopped_first(self):
        s = self.sim(drinks={PURIFIED: 3})
        s.guard.memory["follow"] = {"id": "2136", "sent": s.now[0] - 5}
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("stop_follow", self.REST + "stop_follow"))
        self.assertEqual(act(s.round()).get("do"), "use_item")

    def conjures(self, s, rounds, cost=180):
        """Rounds; each accepted Conjure Water costs its mana (the sim does not). -> the actions' (do, spell / item)."""
        out = []
        for _ in range(rounds):
            d = s.round()
            a = act(d)
            if a:
                out.append((a["do"], a.get("spell") or a.get("item")))
            if a.get("spell") == CONJ3:
                p = s.party["Owenfrost"]["power"]
                s.set("Owenfrost", mana=(p["cur"] - cost, p["max"]))
        return out

    def test_no_water_conjures_then_more_then_drinks(self):
        s = self.sim(mana=(595, 1701), drinks={})          # 35 %, none in the bags
        s.ex.unavailable[f"item:{PURIFIED}"] = s.now[0] + 600   # refused "not in the bags" earlier
        got = self.conjures(s, 14)
        self.assertEqual(got, [("cast", CONJ3)] * 2 + [("use_item", PURIFIED)],
                         "595 -> 415 -> 235: the third would leave 55, less than Frost Nova + Frostbolt (105, review "
                         "item 3); then it drinks")
        first = [a for a in s.game.acts() if a[0] == "cast"][0]
        self.assertEqual(first, ("cast", {"spell": CONJ3}))
        d = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"action"' in x]
        self.assertEqual([x["by"] for x in d if (x["action"] or {}).get("spell") == CONJ3],
                         [self.REST + "conjure", self.REST + "conjure_more"])
        self.assertEqual(d[0]["action"]["makes"], [PURIFIED])
        self.assertTrue(s.ex.item_ready(PURIFIED), "the conjure ended the 'not in the bags' back-off")

    def test_conjuring_more_stops_at_12(self):
        s = self.sim(mana=(1950, 5000), drinks={})         # 39 % of a big pool: mana for 10 casts
        got = self.conjures(s, 30)
        self.assertEqual(got[:7], [("cast", CONJ3)] * 6 + [("use_item", PURIFIED)], f"6 x 2 = {mage.WATER_GOAL}")

    def test_no_more_conjuring_while_the_main_walks(self):
        s = self.sim(mana=(595, 1701), drinks={})
        got = self.conjures(s, 1)
        for i in range(4):                                # the main walks off by hand during the bar
            s.set("Owentank", pos=(3 + 5 * (i + 1), 0, 0))
            got += self.conjures(s, 1)
        self.assertEqual(got, [("cast", CONJ3), ("use_item", PURIFIED)], "the one it needs, then it drinks")

    def test_too_little_mana_to_conjure_stands(self):
        s = self.sim(mana=(100, 1701), drinks={})          # Conjure Water costs 180
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["action"], d["by"]), (None, self.REST + "regen"))
        self.assertEqual(s.game.acts(), [])
        (r,) = rotations(s, "rest_regen")
        self.assertEqual((r["mana"], r["conjure_cost"]), (100, 180))
        s.set("Owenfrost", mana=(200, 1701))
        self.assertEqual(act(s.round()).get("spell"), CONJ3)

    def test_bags_never_read_one_round_of_tries_then_conjure(self):
        s = self.sim(bags=False)
        s.game.fail["use_item"] = "ERR you don't have that item in your bags"
        d = s.round()
        self.assertEqual((act(d).get("item"), [f["item"] for f in act(d).get("fallback") or []]),
                         (PURIFIED, [FRESH, "Sweet Nectar"]),
                         "its own conjured water first (ranks 3, 2), then the best level 28 allows (review item 2)")
        self.assertEqual(act(s.round()).get("spell"), CONJ3, "none of them: it knows it has no water")

    def test_bags_never_read_its_own_water_is_drunk(self):
        s = self.sim(bags=False)
        d = s.round()
        self.assertEqual((d["by"], s.sent), (self.REST + "drink", [("use_item", {"item": PURIFIED})]))

    def test_water_held_back_is_not_conjured_over(self):
        """Review item 5: the server refuses the drink for another reason (swimming): it stands, it does not conjure."""
        s = self.sim(mana=(595, 1701), drinks={PURIFIED: 4})
        s.game.fail["use_item"] = "ERR you can't do that while swimming"
        self.assertEqual(act(s.round()).get("do"), "use_item")
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["action"], d["by"]), (None, self.REST + "regen"))
        self.assertEqual([r["why"] for r in rotations(s, "rest_regen")], ["held"])

    def test_regen_says_why_and_again_when_it_changes(self):
        """Review item 8: the reason (mana / bags full / not ready / held) is in the line, a new one when it changes."""
        s = self.sim(mana=(100, 1701), drinks={}, free=0)  # bags full, too: mana first
        s.round()
        s.set("Owenfrost", mana=(595, 1701))              # it could pay now; the bags are full
        s.round()
        s.ex.unavailable["Conjure Water"] = s.now[0] + 30
        s.round()
        self.assertEqual([r["why"] for r in rotations(s, "rest_regen")], ["mana", "bags_full", "not_ready"])
        self.assertEqual(s.game.acts(), [])

    def test_full_bags_no_conjure(self):
        s = self.sim(mana=(595, 1701), drinks={}, free=0)
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, self.REST + "regen"))

    def test_restock_at_90_pct_with_the_main_standing_near(self):
        s = self.sim(mana=(1600, 1701), drinks={PURIFIED: 4})   # 94 %, 4 of 12
        s.guard.memory["follow"] = {"id": "2136", "sent": s.now[0] - 5}
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("stop_follow", "Owenfrost/B_out_of_combat/restock"),
                         "a cast bar: the follow first")
        d = s.round()
        self.assertEqual((act(d).get("spell"), d["by"], act(d).get("makes")),
                         (CONJ3, "Owenfrost/B_out_of_combat/restock", [PURIFIED]))
        for kw, why in ((dict(mana=(1500, 1701)), "88 %"), (dict(drinks={PURIFIED: 12}), "12 already"),
                        (dict(bags=False), "bags never read")):
            s = self.sim(**{"mana": (1600, 1701), "drinks": {PURIFIED: 4}, **kw})
            self.assertNotEqual(s.round()["by"], "Owenfrost/B_out_of_combat/restock", why)
        s = self.sim(mana=(1500, 1701), drinks={PURIFIED: 4})
        s.set("Owentank", pos=(4, 0, 0))
        s.round()                                         # 88 %: no restock; module 2 has the main's first reading
        s.set("Owenfrost", mana=(1600, 1701))
        for i, p in enumerate([(0, 4), (-4, 0), (0, -4), (4, 0)]):
            s.set("Owentank", pos=(p[0], p[1], 0))        # the main walks round it, 4 yd off (4 yd/s)
            self.assertNotEqual(s.round()["by"], "Owenfrost/B_out_of_combat/restock", i)

    def test_a_drink_that_does_not_show_waits_twice_as_long_each_time(self):
        s = self.sim(drinks={PURIFIED: 5})
        t0, drinks = s.now[0], []
        for _ in range(22):
            t = s.now[0]
            if act(s.round()).get("do") == "use_item":
                drinks.append(t - t0)
        self.assertEqual(drinks, [0.0, 8.0, 20.0], "4 s to show, then 4 s, then 8 s of waiting")
        self.assertEqual([(r["misses"], r["retry_in_s"]) for r in rotations(s, "drink_missed")], [(1, 4.0), (2, 8.0)])

    def test_the_rest_is_a_case_table(self):
        b = next(n for n in mage.TREE.children if n.name == "B_out_of_combat")
        rest = next(n for n in b.children if n.name == "rest")
        self.assertEqual([n.name for n in rest.children], [n for n, _w, _t in mage.REST])
        self.assertEqual([n for n, _w, _t in mage.REST],
                         ["stop_follow", "drinking", "conjure_more", "drink", "conjure", "regen"])

    def test_after_its_drink_it_drinks_again_not_conjures_more(self):
        """The conjuring of a rest ends once it drinks: the next water below full is drunk, not made."""
        s = self.sim(mana=(595, 1701), drinks={})
        got = self.conjures(s, 14)
        self.assertEqual(got[-1], ("use_item", PURIFIED))
        s.set("Owenfrost", auras=["Drink"], mana=(800, 1701))
        s.round()
        s.set("Owenfrost", auras=[], mana=(1326, 1701))   # that water is drunk (78 %): 5 left
        d = s.round()
        self.assertEqual((act(d).get("item"), d["by"]), (PURIFIED, self.REST + "drink"))

    def test_a_drink_counts_one_water_less(self):
        """It had one Purified Water: once drunk, the next one below full is made, not tried from empty bags."""
        s = self.sim(drinks={PURIFIED: 1})
        self.drink_then(s)
        s.round()
        s.set("Owenfrost", auras=[], mana=(1326, 1701))
        d = s.round()
        self.assertEqual((act(d).get("spell"), d["by"]), (CONJ3, self.REST + "conjure"))

    def test_restock_only_within_the_5_yd_follow(self):
        s = self.sim(mana=(1600, 1701), drinks={PURIFIED: 4})
        s.set("Owentank", pos=(20, 0, 0))                 # standing 20 yd off: the follow first
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("follow", "Owenfrost/B_out_of_combat/follow_main"))

    def test_the_main_s_speed_alone_counts_as_walking(self):
        s = self.sim(mana=(1600, 1701), drinks={PURIFIED: 4})
        real = s.pipe.process

        def moving(rec, now):
            out = real(rec, now)
            out["outputs"]["Owenfrost"]["travel"] = {"hold": False, "state": "idle", "main_speed_yd_s": 2.0}
            return out
        s.pipe.process = moving
        self.assertNotEqual(s.round()["by"], "Owenfrost/B_out_of_combat/restock")

    def test_restock_into_a_stack_not_full_with_no_free_slot(self):
        s = self.sim(mana=(1600, 1701), drinks={PURIFIED: 5}, free=0)
        d = s.round()
        self.assertEqual((act(d).get("spell"), d["by"]), (CONJ3, "Owenfrost/B_out_of_combat/restock"))

    def test_a_new_drink_after_one_let_go_rests_again(self):
        """rest_go lets one drink go (main 40 yd off, 70 %); once its aura is gone a later drink rests as usual."""
        s = self.sim(drinks={PURIFIED: 3})
        self.drink_then(s)
        s.set("Owentank", pos=(45, 0, 0))
        s.set("Owenfrost", mana=(1276, 1701))
        s.round()                                         # let go: it follows
        s.set("Owenfrost", auras=[])
        s.round()                                         # the aura is gone
        s.set("Owentank", pos=(3, 0, 0))
        s.set("Owenfrost", auras=["Drink"], mana=(1300, 1701))   # an agent made it drink again, the main near
        self.assertEqual(s.round()["by"], self.REST + "stop_follow", "it rests again: the follow it started stops")
        self.assertEqual([r["why"] for r in rotations(s, "rest_start")], ["mana", "drinking"])

    def test_a_late_aura_ends_the_wait_of_its_miss(self):
        """The aura shows only after the drink was judged a miss: it did land; once it is gone below full the next
        water is drunk at once, not after the miss's wait."""
        s = self.sim(drinks={PURIFIED: 3})
        t0 = s.now[0]
        self.assertEqual(act(s.round()).get("do"), "use_item")
        while s.now[0] < t0 + 5:                          # no aura: judged a miss at +4, wait until +8
            s.round()
        self.assertEqual(len(rotations(s, "drink_missed")), 1)
        s.set("Owenfrost", auras=["Drink"], mana=(1000, 1701))
        s.round()                                         # +5: the aura after all
        s.set("Owenfrost", auras=[], mana=(1326, 1701))
        d = s.round()                                     # +6: drunk, 78 %
        self.assertEqual((act(d).get("item"), d["by"]), (PURIFIED, self.REST + "drink"))

    def test_no_miss_before_a_status_read_shows_it(self):
        """A drink is judged on a status read taken DRINK_SEEN_S after it: an old status (status_s slow) is no miss."""
        s = self.sim(drinks={PURIFIED: 3})
        self.assertEqual(act(s.round()).get("do"), "use_item")
        s.party["Owenfrost"]["status_age_s"] = 9.0        # the status is 9 s old from now on
        for _ in range(6):
            self.assertEqual(s.round()["by"], self.REST + "drinking")
        self.assertEqual(rotations(s, "drink_missed"), [])
        s.party["Owenfrost"]["status_age_s"] = 0.2
        s.round()
        self.assertEqual(len(rotations(s, "drink_missed")), 1)

    def test_the_skill_file_enables_the_wand_and_conjure_water(self):
        """decide/skills/Owenfrost.json: Shoot on = it carries a wand (2026-12-04 equipment: Torchlight Wand);
        Conjure Water on, with the water each rank makes."""
        sk = skills.load("Owenfrost")[0]
        self.assertIn("Shoot", skills.enabled(sk))
        self.assertIn("Conjure Water", skills.enabled(sk))
        e = skills.entry(sk, "Conjure Water")
        self.assertEqual((skills.rank_value(e["makes"], 3), skills.rank_value(e["count"], 3),
                          skills.rank_value(e["count"], 7), e["cast_s"]), (PURIFIED, 2, 10, 3))


if __name__ == "__main__":
    unittest.main()
