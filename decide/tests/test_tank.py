"""Scenario tests of Owentank's v1 tree (decide/trees/tank.py, after 决策树/Owentank-坦克-决策树.md part two).
Each round goes the real way: a collector-shaped record -> module 2's pipeline -> the guard -> its executor, whose
game is a fake that answers OK (or a chosen error) and has the warrior's real spellbook (read 2026-12-04).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from common import config as common_config
from common.pipeline import Pipeline
from decide import marks, runner, skills
from decide.execute import Executor
from decide.tests.spellbooks import WARRIOR
from decide.tests.test_decide import FakeGame
from decide.trees import tank

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
SPELL_ID = {s["name"]: s["id"] for s in WARRIOR["spells"]}
TAUNT, MOCK, TC, DEMO, SUNDER, HS, BASH = ("Taunt", "Mocking Blow", "Thunder Clap", "Demoralizing Shout",
                                           "Sunder Armor", "Heroic Strike", "Shield Bash")
REVENGE, BLOODRAGE, BATTLE_SHOUT, DEF_STATE = "Revenge", "Bloodrage", "Battle Shout", "Defensive State"
TAUNTS = (TAUNT, MOCK)
P = "Owentank/C_fight/"


def mem(name, hp=100, pos=(0.0, 0.0, 0.0), combat=False, attackers=(), target=None, seen_by=None, alive=True, rage=300,
        auras=()):
    power = ({"type": "rage", "cur": rage, "max": 1000, "pct": rage // 10} if name == "Owentank"
             else {"type": "mana", "cur": 800, "max": 900, "pct": 89})
    return {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": 22, "map": 0, "zone": "Z",
            "pos": [float(v) for v in pos], "hp": {"cur": hp * 4, "max": 400, "pct": hp}, "power": power,
            "alive": alive, "life": "alive" if alive else "dead", "combat": combat, "attacked": bool(attackers),
            "attackers": [{"id": a, "name": "Mob", "seen": True} for a in attackers],
            "auras": [{"name": a, "type": "buff", "remaining_sec": left} for a, left in
                      ((x, 5) if isinstance(x, str) else x for x in auras)], "status_age_s": 0.2,
            "target": {"id": target, "name": "Mob " + target} if target else None,
            "seen_by": seen_by, "hostile_aoe": []}


def mob(mid, pos, attacking=None, hp=100, reaction="hostile", cast=None):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    return {"id": mid, "name": "Mob " + mid, "level": 22, "rank": "normal", "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": cast,
            "facing": 0.0, "distance": 5.0, "nearest": "Owentank", "seen_by": {"Owentank": 5.0, "Owenheal": 20.0}}


def casting(at, left_ms=1500, interruptible=True):
    return {"spell_id": 686, "name": "Shadow Bolt", "target": {"id": IDS[at], "name": at}, "target_pos": None,
            "left_ms": left_ms, "channel": False, "interruptible": interruptible}


BS_ON = (("Battle Shout", 100),)   # the tank has its Battle Shout: the threat tests below are about the rest
BATTLE = (("Battle Stance", None),)        # Thunder Clap and Mocking Blow are cast only in it (2026-12-08)
DEFENSIVE = (("Defensive Stance", None),)  # the tank's stance in the game


class Sim:
    def __init__(self, rage=300, auras=()):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0})
        self.game = FakeGame(book=WARRIOR)
        self.ex = Executor("wow_owenzb", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        sk, err = skills.load("Owentank")
        if not err:
            self.ex.allowed = set(skills.enabled(sk))   # as python -m decide does
        self.guard = runner.Guard("Owentank", tank.TREE, self.ex, in_path=self.tmp / "in.json",
                                  out_path=self.tmp / "out.json", log_dir=self.tmp / "logs", clock=lambda: self.now[0],
                                  sleep=lambda s: None, out=lambda s: None, skills=sk)
        self.party = {n: mem(n) for n in IDS}
        self.party["Owenheal"] = mem("Owenheal", pos=(-15, 5, 0))
        self.set("Owentank", rage=rage, auras=auras)
        self.mobs = []
        self.sent = []
        self.map_ = 0   # every member's map (0 / 1 continents, anything else an instance)
        self.maps = {}  # {member: its own map} where it differs from map_
        self.settings = {}  # the tank's part of decide/config.json for the rounds (never the live file)

    def set(self, name, **kw):
        cur = self.party[name]
        base = {"hp": cur["hp"]["pct"], "pos": cur["pos"], "combat": cur["combat"],
                "attackers": [a["id"] for a in cur["attackers"]], "alive": cur["alive"],
                "target": (cur["target"] or {}).get("id"), "seen_by": cur["seen_by"],
                "auras": [(a["name"], a["remaining_sec"]) for a in cur["auras"]]}
        if name == "Owentank":
            base["rage"] = cur["power"]["cur"]
        base.update(kw)
        self.party[name] = mem(name, **base)

    def round(self, dt=1.0):
        self.seq += 1
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": {n: dict(m, map=self.maps.get(n, self.map_)) for n, m in self.party.items()},
               "mobs": list(self.mobs)}
        info = self.pipe.process(rec, self.now[0])["outputs"]["Owentank"]
        before = len(self.game.acts())
        with mock.patch("decide.runner.settings.of", lambda name: dict(self.settings)):
            d = self.guard.step(info)
        self.sent = self.game.acts()[before:]
        self.now[0] += dt
        if d["errors"]:
            raise AssertionError(f"rule errors: {d['errors']}")  # a rule that raised is skipped: never hide it
        return d

    def fight(self, mobs):
        self.mobs = mobs
        self.set("Owentank", combat=True)

    def lock(self):
        return (self.guard.memory.get("lock") or {}).get("id")

    def ended(self):
        return [e["why"] for e in self.guard.memory.get("lock_ended") or []]

    def mark(self, who, kind, mob_id, left_s):
        marks.write(who, {kind: {mob_id: self.now[0] + left_s}}, self.now[0], self.guard.marks_dir)

    def marks(self):
        return marks.read_all(self.now[0], self.guard.marks_dir)


def act(d):
    return d["action"] or {}


def spells(a):
    return [a.get("spell")] + [f["spell"] for f in a.get("fallback") or []]


class Lock(unittest.TestCase):
    def test_one_lock_until_it_dies_a_mob_on_the_healer_does_not_switch_it(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank", hp=90)])
        d = s.round()
        self.assertEqual((act(d), d["by"]), ({"do": "attack", "target": "A", "why": "lock Mob A 2 yd"}, P + "attack"))
        s.mobs = [mob("A", (2, 0, 0), "Owentank", hp=60), mob("B", (1, 1, 0), "Owenheal")]  # B is nearer, hits the healer
        for _ in range(6):
            d = s.round()
            self.assertEqual(s.lock(), "A")
            self.assertNotEqual(act(d).get("target"), "B", d)
            self.assertFalse([c for c in s.sent if c[1].get("target") == "B"], s.sent)
        s.mobs = [mob("B", (1, 1, 0), "Owenheal")]                       # A died next to the tank: no corpse listed
        d = s.round()
        self.assertEqual((s.lock(), s.ended()[-1]), ("B", "dead"))
        self.assertEqual((d["by"], act(d)["do"], act(d)["target"]), (P + "attack", "attack", "B"), "attack it first")
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), (P + "taunt", TAUNT, "B"))

    def test_first_lock_is_the_mob_it_already_attacks_else_the_nearest(self):
        s = Sim()
        s.fight([mob("A", (5, 0, 0), "Owenfrost"), mob("C", (2, 0, 0), "Owenlight")])
        s.round()
        self.assertEqual(s.lock(), "C", "the nearest")
        s = Sim()
        s.guard.memory["attacking"] = "A"
        s.fight([mob("A", (5, 0, 0), "Owenfrost"), mob("C", (2, 0, 0), "Owenlight")])
        s.round()
        self.assertEqual(s.lock(), "A", "already attacking A")

    def test_vanished_far_away_is_a_pillar_kept_3_s(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenfrost", hp=80), mob("C", (26, 5, 0), "Owenblade")])
        s.round()
        self.assertEqual(s.lock(), "A")
        s.mobs = [mob("C", (26, 5, 0), "Owenblade")]                    # A behind a pillar at t = 1001
        for _ in range(3):                                              # 1001, 1002, 1003: < 3 s away
            d = s.round()
            self.assertEqual((s.lock(), d["by"], d["action"]), ("A", P + "lock_out_of_view", None))
        s.round()                                                       # 1004: 3 s out of view
        self.assertEqual((s.lock(), s.ended()[-1]), ("C", "gone"))

    def test_vanished_far_away_with_low_hp_is_a_death(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenfrost", hp=15), mob("C", (26, 5, 0), "Owenblade")])
        s.round()
        s.mobs = [mob("C", (26, 5, 0), "Owenblade")]
        s.round()
        self.assertEqual((s.lock(), s.ended()[-1]), ("C", "dead"))

    def test_evaded_far_away_is_released_near_the_tank_kept(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenfrost"), mob("C", (30, 0, 0), "Owenblade")])
        s.round()
        s.mobs = [mob("A", (20, 0, 0)), mob("C", (30, 0, 0), "Owenblade")]  # A lost its target (walking home)
        for _ in range(6):                                              # 1001 .. 1006: seen fighting <= 6 s ago
            s.round()
            self.assertEqual(s.lock(), "A")
        s.round()
        self.assertEqual((s.lock(), s.ended()[-1]), ("C", "not_fighting"))
        s = Sim()
        s.fight([mob("A", (3, 0, 0), "Owentank"), mob("C", (30, 0, 0), "Owenblade")])
        s.round()
        s.mobs = [mob("A", (3, 0, 0)), mob("C", (30, 0, 0), "Owenblade")]  # stunned next to the tank
        for _ in range(9):
            s.round()
        self.assertEqual(s.lock(), "A")

    def test_never_pulls_an_idle_mob(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenfrost"), mob("I", (2, 0, 0))])  # I stands next to the tank, fights nobody
        for _ in range(8):
            d = s.round()
            self.assertEqual(s.lock(), "A")
            self.assertNotEqual(act(d).get("target"), "I")


class NextLock(unittest.TestCase):
    """User 2026-12-05 "按这个改，目标就是尽快干死一个，但是不能招惹更多": a new lock is the quickest kill within 10 yd
    of the tank (hp % x 1 normal / 3 elite / 10 boss), never one that brings the tank near a mob that has not started;
    none of them: the nearest, as before."""

    def next_lock(self, others, dead_at=(2, 0, 0)):
        s = Sim()
        s.fight([mob("A", dead_at, "Owentank", hp=10)] + others)
        s.round()
        self.assertEqual(s.lock(), "A")
        s.mobs = list(others)                                           # A died next to the tank
        s.round()
        self.assertEqual(s.ended()[-1], "dead")
        return s.lock()

    def test_the_lowest_hp_not_the_nearest(self):
        self.assertEqual(self.next_lock([mob("B", (2, 0, 0), "Owentank", hp=80), mob("C", (6, 0, 0), "Owenlight", hp=30)]),
                         "C", "C: 30 left, B: 80 left; both within 10 yd")

    def test_an_elite_counts_three_times(self):
        e = mob("E", (3, 0, 0), "Owentank", hp=30)
        e["rank"] = "elite"
        self.assertEqual(self.next_lock([e, mob("F", (5, 0, 0), "Owenlight", hp=80)]), "F", "elite 30 % = 90 > 80")

    def test_only_within_10_yd(self):
        self.assertEqual(self.next_lock([mob("G", (14, 0, 0), "Owenfrost", hp=10), mob("H", (3, 0, 0), "Owentank")]),
                         "H", "G is 14 yd away: walking there is not worth it")

    def test_not_one_that_stirs_an_idle_mob(self):
        others = [mob("B", (2, 0, 0), "Owentank", hp=80), mob("C", (0, 7, 0), "Owenlight", hp=20),
                  mob("I", (0, 20, 0))]                                 # I: 13 yd from C, 20 yd from the tank
        self.assertEqual(self.next_lock(others), "B", "C would bring the tank within 15 yd of I")
        others = [mob("B", (2, 0, 0), "Owentank", hp=80), mob("C", (0, 7, 0), "Owenlight", hp=20),
                  mob("I", (0, 12, 0))]                                 # I is already 12 yd from the tank
        self.assertEqual(self.next_lock(others), "C", "I is that close already: C stirs nobody new")

    def test_none_within_10_yd_the_nearest(self):
        self.assertEqual(self.next_lock([mob("J", (25, 0, 0), "Owenfrost", hp=10), mob("K", (15, 0, 0), "Owenheal")]),
                         "K")

    def test_the_why_says_how_it_was_picked(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank", hp=10), mob("B", (2, 1, 0), "Owentank", hp=80),
                 mob("C", (6, 0, 0), "Owenlight", hp=30)])
        s.round()
        s.mobs = s.mobs[1:]
        d = s.round()
        self.assertEqual((act(d)["target"], act(d)["why"]), ("C", "lock Mob C 6 yd (quickest kill of 2: 30 % normal)"))


class Outrank(unittest.TestCase):
    """G1 (live: the user's scorecard decision 2026-12-08, Supervisor msg_55b3a13596e0 item 2): a mob more dangerous
    than the lock (a higher rank, or the same rank and 2+ levels above) that hits Owenheal, or another member below
    50 %, within 15 yd of the tank (beyond melee reach only when the walk pulls nobody new) takes the lock; it is attacked first and then taunted like any lock. Otherwise rule 1 stays: one lock until
    it dies."""

    @staticmethod
    def ranked(mid, pos, attacking=None, level=22, rank="normal", name=None, hp=100):
        x = mob(mid, pos, attacking, hp=hp)
        x.update(level=level, rank=rank)
        if name:
            x["name"] = name
        return x

    def takes(self, lk, other, member_hp=None, extra=(), map_=None):
        """The lock lk is kept a round; then `other` joins (extra: mobs there all along): -> True when it took the
        lock."""
        s = Sim()
        if map_ is not None:
            s.map_ = map_
        if member_hp:
            s.set(member_hp[0], hp=member_hp[1])
        s.fight([lk, *extra])
        s.round()
        self.assertEqual(s.lock(), lk["id"])
        s.fight([lk, other, *extra])
        s.round()                              # beyond melee reach a mob first seen this round is too new to judge
        s.round()
        return s.lock() == other["id"]

    def test_stockade_20261207_bazil_on_the_healer_takes_the_lock_and_is_taunted(self):
        """09:53:11-28: Bazil Thredd (look rank elite, level 29) hit Owenheal 2 yd from the tank's lock, a Defias
        Insurgent (elite 25); the tank kept the Insurgent by rule 1 and the healer died 09:53:31."""
        ins = self.ranked("I", (2, 0, 0), "Owentank", 25, "elite", "Defias Insurgent")
        bazil = self.ranked("B", (3, 2, 0), "Owenheal", 29, "elite", "Bazil Thredd")
        for g1 in (True, False):
            s = Sim()
            s.map_ = 34
            s.fight([ins])
            self.assertEqual(act(s.round())["target"], "I")
            s.round()
            s.fight([ins, bazil])
            with mock.patch.object(tank, "outranking", tank.outranking if g1 else (lambda c, x: None)):
                d = s.round()
                if not g1:
                    self.assertEqual(s.lock(), "I", "main a3e1ea6: the Insurgent is kept, Bazil left on the healer")
                    continue
                self.assertEqual((s.lock(), s.ended()[-1], s.guard.memory.get("kills")), ("B", "outranked", None),
                                 "no kill")
                self.assertEqual((d["by"], act(d)), (P + "attack", {
                    "do": "attack", "target": "B",
                    "why": "lock Bazil Thredd 4 yd (outranks Defias Insurgent: elite 29 over elite 25, on Owenheal)"}),
                    "attack first")
                d = s.round()
                self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), (P + "taunt", TAUNT, "B"))
                s.fight([dict(ins, attacking="Owenheal", target={"id": IDS["Owenheal"], "name": "Owenheal"}),
                         dict(bazil, attacking="Owentank", target={"id": IDS["Owentank"], "name": "Owentank"})])
                for _ in range(4):
                    s.round()
                    self.assertEqual(s.lock(), "B", "rule 1 again: the Insurgent on the healer does not take it back")

    def test_the_13_58_case_one_level_above_and_the_same_rank_is_no_reason(self):
        """2026-12-08 13:58: Kam Deepfury (elite 27) on the healer, the lock a Defias Insurgent (elite 26)."""
        self.assertFalse(self.takes(self.ranked("I", (2, 0, 0), "Owentank", 26, "elite"),
                                    self.ranked("K", (3, 2, 0), "Owenheal", 27, "elite")))

    def test_a_higher_rank_takes_it_a_lower_rank_never(self):
        lk = self.ranked("A", (2, 0, 0), "Owentank", 22, "normal")
        self.assertTrue(self.takes(lk, self.ranked("E", (3, 2, 0), "Owenheal", 20, "elite")), "elite over normal")
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        self.assertTrue(self.takes(lk, self.ranked("X", (3, 2, 0), "Owenheal", 25, "boss")), "boss over elite")
        self.assertFalse(self.takes(lk, self.ranked("N", (3, 2, 0), "Owenheal", 30, "normal")),
                         "a normal mob 5 levels above an elite: a lower rank never takes it")
        self.assertTrue(self.takes(lk, self.ranked("E", (3, 2, 0), "Owenheal", 27, "elite")), "the same rank, +2")

    def test_outranks_is_never_both_ways(self):
        mobs = [self.ranked(str(i), (0, 0, 0), None, lv, rk) for i, (lv, rk) in enumerate(
            [(20, "normal"), (22, "normal"), (30, "normal"), (20, "elite"), (25, "elite"), (27, "elite"), (25, "rare"),
             (25, "boss"), (None, "elite"), (25, None)])]
        for a in mobs:
            for b in mobs:
                self.assertFalse(tank.outranks(a, b) and tank.outranks(b, a), (a["level"], a["rank"], b["level"],
                                                                                b["rank"]))
        self.assertFalse(tank.outranks(mobs[8], mobs[4]), "no level read: only the rank counts")

    def test_several_the_highest_rank_then_the_level(self):
        lk = self.ranked("A", (2, 0, 0), "Owentank", 22, "normal")
        for others, want in (([self.ranked("E", (3, 2, 0), "Owenheal", 27, "elite"),
                               self.ranked("X", (4, 2, 0), "Owenheal", 25, "boss")], "X"),
                             ([self.ranked("E", (3, 2, 0), "Owenheal", 27, "elite"),
                               self.ranked("F", (4, 2, 0), "Owenheal", 29, "elite")], "F")):
            s = Sim()
            s.fight([lk])
            s.round()
            s.fight([lk] + others)
            s.round()
            self.assertEqual(s.lock(), want)

    def test_on_a_member_below_50_not_above_and_not_on_the_tank(self):
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        big = lambda who: self.ranked("B", (3, 2, 0), who, 29, "elite")                     # noqa: E731
        self.assertTrue(self.takes(lk, big("Owenfrost"), ("Owenfrost", 40)))
        self.assertFalse(self.takes(lk, big("Owenfrost"), ("Owenfrost", 60)), "the mage at 60 %: rule 1")
        self.assertFalse(self.takes(lk, big("Owentank"), ("Owentank", 30)), "on the tank already: nothing to take")

    def test_within_15_yd_and_not_asleep(self):
        """The scorecard (Supervisor msg_55b3a13596e0 item 2): "距离条件由 6 码放宽到 15 码" (it was 6 yd, melee
        reach, on the branch)."""
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        for x, took, why in ((8, True, "8 yd: beyond melee reach now too"), (14.5, True, "14.5 yd"),
                             (16, False, "16 yd: out of G1's 15 yd")):
            self.assertEqual(self.takes(lk, self.ranked("B", (x, 0, 0), "Owenheal", 29, "elite")), took, why)
        s = Sim()
        s.fight([lk])
        s.round()
        s.mark("Owenfrost", "sheep", "B", 20)
        s.fight([lk, self.ranked("B", (3, 2, 0), "Owenheal", 29, "elite")])
        s.round()
        self.assertEqual(s.lock(), "A", "a sheep")

    def test_beyond_melee_reach_only_when_the_walk_pulls_nobody(self):
        """A G1 lock beyond melee reach is walked to: only when no not-started hostile stands within 15 yd of it or
        on the way (tank.walk_clear, as G2), on a continent and in an instance. Within melee reach no walk, no check."""
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        idle = mob("Z", (20, 5, 0))                                    # 11 yd from B, not started
        for map_ in (0, 34):
            self.assertFalse(self.takes(lk, self.ranked("B", (10, 0, 0), "Owenheal", 29, "elite"), extra=[idle],
                                        map_=map_), f"map {map_}: an idle mob 11 yd from it: the old lock stays")
            self.assertTrue(self.takes(lk, self.ranked("B", (10, 0, 0), "Owenheal", 29, "elite"), map_=map_),
                            f"map {map_}: nobody to pull")
        self.assertTrue(self.takes(lk, self.ranked("B", (4, 0, 0), "Owenheal", 29, "elite"), extra=[mob("Z", (14, 5, 0))]),
                        "4 yd: no walk, the idle mob 10 yd from it does not matter")

    def test_a_far_g1_lock_is_walked_to_at_once(self):
        """FAR_LOCK row outranked: the hand-over is for the member it hits, so the tank goes the same round, without
        the instance watch (in_instance / instance_on_member's 2 s), coming or the 4 s other_wait."""
        for map_, victim_, hp in ((0, "Owenheal", None), (34, "Owenheal", None), (0, "Owenfrost", 40),
                                  (34, "Owenfrost", 40)):
            s = Sim()
            s.map_ = map_
            if hp:
                s.set(victim_, hp=hp)
            lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
            b = self.ranked("B", (10, 0, 0), victim_, 29, "elite")
            s.fight([lk])
            s.round()
            s.fight([lk, b])
            s.round()
            self.assertEqual(s.lock(), "A", "B first seen: too new to tell whether it runs in")
            d = s.round()
            self.assertEqual((s.lock(), s.ended()[-1]), ("B", "outranked"), (map_, victim_))
            self.assertEqual((d["by"], act(d)["do"], act(d)["target"]), (P + "far_lock/outranked", "attack", "B"),
                             (map_, victim_))
            self.assertTrue(act(d)["why"].startswith("step out to Mob B 10 yd (outranks Mob A: elite 29"), act(d)["why"])
            self.assertIn("elite 29 over elite 25, on " + victim_, act(d)["why"])

    def test_a_g1_lock_whose_walk_would_pull_a_mob_is_given_back(self):
        """Review-tank-g1-15yd item 4: the attack on the G1 lock was refused, then an idle mob comes near it: the old
        rows would hold the tank in in_instance with B as the focus mark (the mage neither rescues nor sheeps it).
        Row outranked_blocked ends it (no kill), drops the focus mark, and rule 1 picks again (A next to the tank);
        G1 does not take B back while its walk pulls Z. A lock rule 1 picks is no G1 lock: no outranked rows."""
        s = Sim()
        s.map_ = 34
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        b = self.ranked("B", (10, 0, 0), "Owenheal", 29, "elite")
        s.fight([lk])
        s.round()
        s.fight([lk, b])
        s.round()
        s.game.fail["attack"] = "ERR can't reach"                      # the attack did not take: far_lock again
        s.round()
        self.assertTrue(s.guard.memory["lock"].get("outrank"))
        s.game.fail.pop("attack")
        s.fight([lk, b, mob("Z", (20, 5, 0))])
        d = s.round()
        self.assertEqual((d["by"], act(d), s.lock(), s.ended()[-1]),
                         (P + "far_lock/outranked_blocked", {}, None, "outrank_blocked"), "the walk would pull Z now")
        self.assertNotIn("focus", s.guard.memory.get("marks") or {})
        for _ in range(3):
            s.round()
            self.assertEqual(s.lock(), "A", "rule 1 again; G1 leaves B while Z is near it")
        s = Sim()
        s.map_ = 34
        s.fight([self.ranked("C", (10, 0, 0), "Owenheal", 29, "elite")])
        d = s.round()
        self.assertEqual(s.lock(), "C")
        self.assertFalse(s.guard.memory["lock"].get("outrank"), "rule 1's pick")
        self.assertEqual(d["by"], P + "far_lock/in_instance")

    def test_a_mob_running_in_is_left_to_come(self):
        """Review-tank-g1-15yd item 1: during a pull B (elite 29, its look target Owenheal) runs in from 20 yd at 3 yd/s;
        the tank keeps A next to it and takes B only once it is within melee reach (no walk to meet it)."""
        s = Sim()
        s.map_ = 34
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        s.fight([lk])
        s.round()
        got = []
        for i in range(6):
            s.fight([lk, self.ranked("B", (20 - 3 * i, 2, 0), "Owenheal", 29, "elite")])
            s.round()
            got.append((20 - 3 * i, s.lock()))
        self.assertEqual(got, [(20, "A"), (17, "A"), (14, "A"), (11, "A"), (8, "A"), (5, "B")], got)
        self.assertEqual(s.sent.count(("attack", {"target": "B"})), 1, "one attack on B, when it is next to the tank")

    def test_the_outrank_mark_ends_with_an_accepted_attack_and_the_row_rechecks_g1(self):
        """Review-tank-g1-15yd item 2: once an attack on the G1 lock is accepted it is a normal lock (no outrank mark);
        while it is not, the row needs G1's own conditions: B turned to the paladin at full hp -> not outranked."""
        s = Sim()
        s.map_ = 34
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        b = self.ranked("B", (10, 0, 0), "Owenheal", 29, "elite")
        s.fight([lk])
        s.round()
        s.fight([lk, b])
        s.round()
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), (P + "far_lock/outranked", "B"))
        s.round()
        self.assertFalse(s.guard.memory["lock"].get("outrank"), "the attack was accepted")
        s = Sim()
        s.map_ = 34
        s.fight([lk])
        s.round()
        s.fight([lk, b])
        s.round()
        s.game.fail["attack"] = "ERR can't reach"
        s.round()
        s.game.fail.pop("attack")
        self.assertTrue(s.guard.memory["lock"].get("outrank"))
        s.fight([lk, dict(b, attacking="Owenlight", target={"id": IDS["Owenlight"], "name": "Owenlight"})])
        d = s.round()
        self.assertNotIn(d["by"], (P + "far_lock/outranked", P + "far_lock/outranked_blocked"), d["by"])
        s.fight([lk, dict(b, pos=[18.0, 0.0, 0.0])])                  # back on the healer, but 18 yd off now
        d = s.round()
        self.assertTrue(s.guard.memory["lock"].get("outrank"))
        self.assertNotIn(d["by"], (P + "far_lock/outranked", P + "far_lock/outranked_blocked"), "beyond OUTRANK_YD")

    def test_several_one_without_a_walk_first(self):
        """Review-tank-g1-15yd item 3: C (elite 27, 3 yd, on the healer) and D (elite 29, 14 yd, on the mage at 40 %)
        both outrank A: the tank takes C, which needs no walk, not D."""
        s = Sim()
        s.set("Owenfrost", hp=40)
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        c_ = self.ranked("C", (3, 0, 0), "Owenheal", 27, "elite")
        d_ = self.ranked("D", (14, 0, 0), "Owenfrost", 29, "elite")
        s.fight([lk])
        s.round()
        s.fight([lk, c_, d_])
        for _ in range(4):
            s.round()
            self.assertEqual(s.lock(), "C", "C at once (no walk); D never takes it from C in melee reach on the healer")

    def test_two_at_once_the_one_without_a_walk(self):
        """Review-tank-g1-15yd item 3: D (elite 29, 14 yd, in view all along) starts on the mage at 40 % in the round C
        (elite 27, 3 yd) hits the healer: both may take A's lock; the one the tank reaches without walking goes first."""
        s = Sim()
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        d_ = self.ranked("D", (14, 0, 0), "Owenfrost", 29, "elite")
        s.fight([lk, d_])
        s.round()
        s.round()
        self.assertEqual(s.lock(), "A", "Owenfrost at full hp: D endangers nobody")
        s.set("Owenfrost", hp=40)
        s.fight([lk, d_, self.ranked("C", (3, 0, 0), "Owenheal", 27, "elite")])
        s.round()
        self.assertEqual(s.lock(), "C")

    def test_the_boundaries(self):
        """Review-tank-g1-15yd item 8: 15 yd is within OUTRANK_YD; 6 yd is melee reach (no walk check: an idle mob near
        it does not matter); a member at 50 % is not below OUTRANK_HP."""
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        self.assertTrue(self.takes(lk, self.ranked("B", (15, 0, 0), "Owenheal", 29, "elite")), "15 yd")
        self.assertTrue(self.takes(lk, self.ranked("B", (6, 0, 0), "Owenheal", 29, "elite"), extra=[mob("Z", (16, 5, 0))]),
                        "6 yd: no walk, no walk check")
        self.assertFalse(self.takes(lk, self.ranked("B", (3, 2, 0), "Owenfrost", 29, "elite"), member_hp=("Owenfrost", 50)),
                         "50 %: not below 50")
        self.assertTrue(self.takes(lk, self.ranked("B", (3, 2, 0), "Owenfrost", 29, "elite"), member_hp=("Owenfrost", 49)),
                        "49 %")

    def test_with_heal_reach_on_the_30_yd_hold_applies_to_a_far_g1_lock(self):
        """Review-tank-g1-15yd item 5 (switch heal_reach, off live): B on the mage at 40 % stands 35 yd from Owenheal
        and the walk would end farther from it: healer_far holds, not outranked."""
        s = Sim()
        s.settings = {"heal_reach": True}
        s.set("Owenheal", pos=(-25, 0, 0))
        s.set("Owenfrost", hp=40)
        lk = self.ranked("A", (2, 0, 0), "Owentank", 25, "elite")
        b = self.ranked("B", (10, 0, 0), "Owenfrost", 29, "elite")
        s.fight([lk])
        s.round()
        s.fight([lk, b])
        s.round()
        got = [s.round()["by"] for _ in range(3)]
        self.assertEqual(s.lock(), "B")
        self.assertNotIn(P + "far_lock/outranked", got, got)
        self.assertEqual(got[-1], P + "far_lock/healer_far", got)

    def test_a_new_lock_is_checked_too(self):
        """The lock died: rule 1 would take the quickest kill (C, 40 %), but an elite 2+ levels above it is on the
        healer within reach: it is the lock at once (the old lock's end stays "dead", one kill)."""
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank", hp=50), mob("C", (4, 0, 0), "Owenlight", hp=60),
                 self.ranked("E", (3, 2, 0), "Owenheal", 24, "elite")])
        s.round()
        self.assertEqual(s.lock(), "E", "the first lock too: E outranks A")
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank", hp=10), mob("C", (4, 0, 0), "Owenlight", hp=40)])
        s.round()
        self.assertEqual(s.lock(), "A")
        s.fight([mob("C", (4, 0, 0), "Owenlight", hp=40), self.ranked("E", (3, 2, 0), "Owenheal", 24, "elite")])
        d = s.round()                                                   # A died next to the tank
        self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills")), ("E", ["dead"], 1))
        self.assertEqual(act(d)["why"], "lock Mob E 4 yd (outranks Mob C: elite 24 over normal 22, on Owenheal)")

    def test_a_lock_nearly_dead_is_finished_first(self):
        """Review item 7: a lock at 20 % or less is not handed over (the party finishes it in a second or two)."""
        bazil = self.ranked("B", (3, 2, 0), "Owenheal", 29, "elite")
        self.assertFalse(self.takes(self.ranked("I", (2, 0, 0), "Owentank", 25, "elite", hp=15), bazil))
        self.assertFalse(self.takes(self.ranked("I", (2, 0, 0), "Owentank", 25, "elite", hp=20), bazil), "20 %: kept")
        self.assertTrue(self.takes(self.ranked("I", (2, 0, 0), "Owentank", 25, "elite", hp=25), bazil))

    def test_only_when_a_taunt_can_follow(self):
        """Review item 3: the focus mark moves to the new lock at once (the mage stops its rescue, the paladin waits for
        the tank's threat), so G1 hands over only when Taunt is off its 10 s cooldown (Defensive Stance: no Mocking
        Blow) and no failure marked it."""
        ins = self.ranked("I", (2, 0, 0), "Owenfrost", 25, "elite")
        bazil = self.ranked("B", (3, 2, 0), "Owenheal", 29, "elite")
        s = Sim(auras=DEFENSIVE)
        s.fight([ins])
        s.round()                                                       # attack I
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), (P + "taunt", TAUNT), "I taunted off the mage at 1001")
        ins = dict(ins, attacking="Owentank", target={"id": IDS["Owentank"], "name": "Owentank"})
        locks = []
        for _ in range(11):                                             # 1002 .. 1012
            s.fight([ins, bazil])
            s.round()
            locks.append(s.lock())
        # Taunt's 10 s from 1001 are timed 10.3 s (execute.COOLDOWN_PAD_S, wow commander msg_07bace904e5d): B from 1012
        self.assertEqual(locks, ["I"] * 10 + ["B"], "Taunt ready again 10.3 s after 1001: B from 1012")
        s = Sim()
        s.ex.unavailable[TAUNT] = s.now[0] + 60                          # refused "not ready" lately
        s.ex.unavailable[MOCK] = s.now[0] + 60
        s.fight([ins])
        s.round()
        s.fight([ins, bazil])
        s.round()
        self.assertEqual(s.lock(), "I", "no taunt to follow: rule 1")


class Taunt(unittest.TestCase):
    def test_taunt_the_lock_on_the_healer_then_mocking_blow_then_attack(self):
        s = Sim(auras=BATTLE)                                           # Mocking Blow: Battle Stance
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        d = s.round()                                                   # user: auto-attack it first
        self.assertEqual((d["by"], act(d)["do"], act(d)["target"]), (P + "attack", "attack", "A"))
        d = s.round()                                                   # on it, 3 yd: now the taunt
        self.assertEqual((d["by"], spells(act(d)), act(d)["target"]), (P + "taunt", [TAUNT, MOCK, SUNDER, HS], "A"))
        self.assertEqual(s.sent, [("cast", {"spell": SPELL_ID[TAUNT], "target": "A"})])
        d = s.round()                                                   # no second taunt within TAUNT_RETRY_S
        self.assertNotEqual(d["by"], P + "taunt")
        got = [s.round() for _ in range(3)]                            # still on Owenheal, Taunt cooling (10 s)
        self.assertIn((P + "taunt", [MOCK, SUNDER, HS]), [(d["by"], spells(act(d))) for d in got])
        self.assertIn(P + "threat", [d["by"] for d in got], "the threat casts in between (1 s cooldown)")
        s.mobs = [mob("A", (3, 0, 0), "Owentank")]
        s.round()
        self.assertNotEqual(s.round()["by"], P + "taunt")

    def test_the_lock_on_the_mage_is_taunted_off_at_any_hp_after_the_attack(self):
        # user 2026-12-04, asked whether a healthy mage's lock is taunted too: "先普通攻击，再嘲讽，保证普通攻击是
        # 让tank近身到目标，确保嘲讽生效"
        s = Sim()
        s.fight([mob("A", (3, 0, 0), "Owenfrost")])                    # the mage at full hp
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), (P + "attack", "attack"), "the attack first")
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), (P + "taunt", TAUNT, "A"), "then the taunt")

    def test_attack_again_to_close_in_when_short_of_the_taunt(self):
        s = Sim()
        s.fight([mob("A", (5.5, 0, 0), "Owenfrost")])                  # within melee reach, beyond Taunt's 4.5 yd
        s.round()                                                       # the attack
        sent = []
        for _ in range(4):
            d = s.round()
            sent.append((d["by"], act(d).get("do")))
            self.assertNotEqual(d["by"], P + "taunt")
        self.assertIn((P + "attack", "attack"), sent, "the attack again: the chase brings the tank in")

    def test_no_mocking_blow_without_rage(self):
        s = Sim(rage=50, auras=BATTLE)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        self.assertEqual(act(s.round())["do"], "attack")
        self.assertEqual(spells(act(s.round())), [TAUNT], "Mocking Blow costs 10 rage")

    def test_attack_first_then_taunt_only_once_close_enough(self):
        # user 2026-12-04: "先进行平A一次，保证距离足够，再嘲讽，所以必须判断距离够，才能用嘲讽"
        s = Sim()
        s.fight([mob("A", (5.5, 0, 0), "Owenheal")])
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), (P + "attack", "attack"), "never a taunt as the first action")
        for _ in range(3):                                              # attacking, but still 5.5 yd: no taunt
            d = s.round()
            self.assertNotEqual(d["by"], P + "taunt")
            self.assertFalse([c for c in s.sent if c[0] == "cast" and c[1].get("spell") == SPELL_ID[TAUNT]])
        s.mobs = [mob("A", (4.0, 0, 0), "Owenheal")]                    # the server walked the tank in
        got = [s.round() for _ in range(2)]                            # (a threat cast may hold the global cooldown)
        self.assertIn((P + "taunt", TAUNT), [(d["by"], act(d).get("spell")) for d in got])

    def test_an_attack_refused_is_no_licence_to_taunt(self):
        s = Sim()
        s.game.fail["attack"] = "ERR can't reach"
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        for _ in range(3):
            d = s.round()
            self.assertNotEqual(d["by"], P + "taunt", "the attack never got accepted")

    def test_no_taunt_out_of_reach(self):
        s = Sim()
        s.fight([mob("A", (10, 0, 0), "Owenheal")])
        for _ in range(6):
            self.assertNotEqual(s.round()["by"], P + "taunt")

    def test_taunt_reach_is_the_spellbook_range(self):
        s = Sim()
        s.fight([mob("A", (5.5, 0, 0), "Owenheal")])                   # live 13:57: 5-6 yd got 31 failed Taunts
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), (P + "attack", "attack"), "Taunt reaches 5 yd: attack, walk in")
        s.mobs = [mob("A", (4.0, 0, 0), "Owenheal")]
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), (P + "taunt", TAUNT))

    def test_a_taunt_refused_for_range_falls_through_to_attack_for_3_s(self):
        s = Sim(auras=BATTLE)
        s.guard.memory.update(attacking="A", attack_t=990.0)          # already swinging at it
        s.game.fail["cast"] = "ERR out of range"
        s.fight([mob("A", (4.0, 0, 0), "Owenheal")])
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), (P + "taunt", TAUNT))
        self.assertEqual(len(s.sent), 4, "Taunt, Mocking Blow, Sunder Armor, Heroic Strike: all out of range (range is no same-target skip)")
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), (P + "attack", "attack"), "attack again: the server walks in")
        s.game.fail.clear()
        self.assertNotEqual(s.round()["by"], P + "taunt")              # 1002: within 3 s of the refusal, no taunt
        got = [s.round()["by"] for _ in range(3)]                      # from 1003: 3 s later it may taunt again
        self.assertIn(P + "taunt", got)


class Threat(unittest.TestCase):
    def test_attack_then_threat_rotation_every_1_2_s(self):
        s = Sim(auras=BS_ON)
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        by = []
        for _ in range(5):
            d = s.round()
            by.append(d["by"].split("/")[-1])
            if d["by"] == P + "threat":
                self.assertEqual((spells(act(d)), act(d)["target"]), ([SUNDER], "A"))
        self.assertEqual(by, ["attack", "threat", "hit", "threat", "hit"])

    def test_spells_the_rage_cannot_pay_are_left_out(self):
        s = Sim(rage=120, auras=BS_ON)
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.round()
        self.assertEqual(spells(act(s.round())), [BLOODRAGE],
                         "Sunder Armor costs 15 rage, 12 here: Bloodrage, no Shield Bash as threat")
        s = Sim(rage=50, auras=BS_ON)
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.ex.unavailable[BLOODRAGE] = s.now[0] + 60
        s.round()
        d = s.round()
        self.assertEqual((d["by"], d["action"], s.sent), (P + "hit", None, []))

    def test_a_failed_spell_falls_back_and_is_skipped_next_time(self):
        s = Sim(rage=500, auras=BS_ON)
        s.game.fail[("cast", SPELL_ID[HS])] = "Not enough rage"
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.round()
        d = s.round()
        self.assertEqual([c[1]["spell"] for c in s.sent], [SPELL_ID[HS], SPELL_ID[SUNDER]])
        self.assertTrue(d["result"]["ok"])
        s.round()
        self.assertEqual(spells(act(s.round())), [SUNDER], "Heroic Strike marked for 3 s")

    def aoe_first(self, mobs, sheep=None):
        s = Sim(auras=BS_ON + BATTLE)                                   # Thunder Clap: Battle Stance
        s.fight(mobs)
        if sheep:
            s.mark("Owenfrost", "sheep", sheep, 15)
        s.round()
        d = s.round()
        self.assertEqual(d["by"], P + "threat")
        return spells(act(d))

    def test_aoe_threat_only_with_2_mobs_within_8_yd_and_no_sheep_near(self):
        self.assertEqual(self.aoe_first([mob("A", (2, 0, 0), "Owentank")]), [SUNDER])
        two = [mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owenlight")]
        self.assertEqual(self.aoe_first(two), [TC, DEMO, SUNDER])
        self.assertEqual(self.aoe_first(two + [mob("B", (6, 6, 0), "Owenfrost")], sheep="B"), [SUNDER],
                         "a sheep 8.5 yd away: Thunder Clap would wake it")
        self.assertEqual(self.aoe_first([mob("A", (2, 0, 0), "Owentank"), mob("C", (12, 0, 0), "Owenlight")]),
                         [SUNDER], "C is 12 yd away")

    def test_no_aoe_threat_with_an_idle_mob_in_its_radius(self):
        two = [mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owentank")]
        self.assertEqual(self.aoe_first(two + [mob("I", (-6, -3, 0))]), [SUNDER],
                         "issue 6: an idle hostile 6.7 yd away would be pulled")
        self.assertEqual(self.aoe_first(two + [mob("I", (-11, 0, 0))]), [TC, SUNDER],
                         "11 yd: out of Thunder Clap's 8 + 2, inside Demoralizing Shout's 10 + 2")
        self.assertEqual(self.aoe_first(two + [mob("N", (-6, -3, 0), reaction="neutral")]), [TC, DEMO, SUNDER],
                         "a neutral mob does not join")

    def test_thunder_clap_goes_out_without_a_target(self):
        s = Sim(auras=BATTLE)
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owentank")])
        s.round()
        s.round()
        self.assertEqual(s.sent, [("cast", {"spell": SPELL_ID[TC]})])


class Rotation(unittest.TestCase):
    """2026-12-05 (user "优化技能组合"): Shield Bash 199 casts today as the threat filler, Heroic Strike 0, Revenge and
    Bloodrage never; the tank's rage stays at 1-20 in a fight and Defensive State is on most rounds."""

    def threat_cast(self, rage=300, auras=BS_ON, victim="Owentank", hp=100, cast=None):
        s = Sim(rage=rage, auras=auras)
        s.fight([mob("A", (2, 0, 0), victim, cast=cast)])
        s.set("Owentank", hp=hp)
        for n in TAUNTS:
            s.ex.unavailable[n] = s.now[0] + 60  # no taunt in the way when the lock is on someone else
        self.assertEqual(act(s.round())["do"], "attack")
        return s, s.round()

    def test_shield_bash_only_interrupts_the_locks_cast(self):
        _, d = self.threat_cast()
        self.assertNotIn(BASH, spells(act(d)), "no Shield Bash as a threat spell")
        s, d = self.threat_cast(cast=casting("Owenfrost"))
        self.assertEqual((d["by"], spells(act(d)), act(d)["target"]), (P + "interrupt", [BASH], "A"))
        _, d = self.threat_cast(cast=casting("Owenfrost", interruptible=False))
        self.assertEqual((d["by"], spells(act(d))), (P + "threat", [SUNDER]), "not interruptible: no Shield Bash")

    def test_no_shield_bash_on_a_caster_that_is_not_the_lock(self):
        s = Sim(auras=BS_ON)
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owenheal", cast=casting("Owenheal"))])
        s.round()
        d = s.round()
        self.assertNotIn(BASH, spells(act(d)), "a melee spell on C would turn the tank's auto-attack off the lock")

    def test_shield_bash_only_within_its_range(self):
        s, d = self.threat_cast(cast=casting("Owenfrost"))
        s.mobs[0]["pos"] = [4.8, 0.0, 0.0]                                  # 4.8 yd: past 5 - 0.5
        s.ex.unavailable.pop(BASH, None)
        s.guard.memory["threat_t"] = -1e9
        d = s.round()
        self.assertNotEqual(d["by"], P + "interrupt")

    def test_revenge_first_while_defensive_state_is_on(self):
        _, d = self.threat_cast(auras=BS_ON + ((DEF_STATE, 4),))
        self.assertEqual(spells(act(d)), [REVENGE, SUNDER])
        _, d = self.threat_cast(auras=BS_ON + ((DEF_STATE, 1),))
        self.assertEqual(spells(act(d)), [SUNDER], "1 s left, read 0.2 s ago: too late for Revenge")

    def test_bloodrage_while_the_rage_cannot_pay_sunder_and_hp_allows(self):
        _, d = self.threat_cast(rage=0)
        self.assertEqual((spells(act(d)), act(d)["do"]), ([BLOODRAGE], "cast"))
        s, d = self.threat_cast(rage=0, hp=40)
        self.assertEqual((d["action"], s.sent), (None, []), "hp 40 %: no Bloodrage, wait for rage")

    def test_heroic_strike_only_as_a_rage_dump(self):
        self.assertEqual(spells(act(self.threat_cast(rage=440)[1])), [SUNDER])
        self.assertEqual(spells(act(self.threat_cast(rage=450)[1])), [HS, SUNDER])

    def test_battle_shout_when_missing_the_lock_on_the_tank_and_rage_for_sunder_after(self):
        _, d = self.threat_cast(auras=())
        self.assertEqual(spells(act(d)), [BATTLE_SHOUT, SUNDER])
        self.assertEqual(spells(act(self.threat_cast(auras=(), rage=240)[1])), [SUNDER], "24 rage: Sunder Armor first")
        self.assertEqual(spells(act(self.threat_cast(auras=(), victim="Owenlight")[1])), [SUNDER],
                         "the lock is not on the tank: threat first")

    def test_a_battle_shout_that_did_not_land_waits_30_s(self):
        s, d = self.threat_cast(auras=())
        self.assertEqual(spells(act(d)), [BATTLE_SHOUT, SUNDER])
        s.round()                                                           # not read yet
        d = s.round()                                                       # read 1.8 s after: not on the tank
        self.assertEqual(spells(act(d)), [SUNDER])
        lines = [json.loads(x) for x in (s.tmp / "logs" / "decide_Owentank.jsonl").read_text(encoding="utf-8")
                 .splitlines()]
        self.assertEqual([(x["rotation"], x["spell"], x["retry_in_s"]) for x in lines if "rotation" in x],
                         [("buff_missed", BATTLE_SHOUT, 30.0)])
        s.now[0] += 30
        s.guard.memory["threat_t"] = -1e9
        self.assertEqual(spells(act(s.round()))[0], BATTLE_SHOUT, "30 s later it is tried again")

    def test_a_battle_shout_that_landed_is_not_cast_again(self):
        s, d = self.threat_cast(auras=())
        self.assertEqual(spells(act(d))[0], BATTLE_SHOUT)
        s.set("Owentank", auras=BS_ON)
        s.round()
        d = s.round()
        self.assertEqual(spells(act(d)), [SUNDER])
        lines = [json.loads(x) for x in (s.tmp / "logs" / "decide_Owentank.jsonl").read_text(encoding="utf-8")
                 .splitlines()]
        self.assertEqual([x["rotation"] for x in lines if "rotation" in x], ["buff_landed"])

    def demo_fight(self):
        """Two mobs on the tank within 8 yd, Thunder Clap cooling: the AoE part is Demoralizing Shout alone."""
        s = Sim(auras=BS_ON + BATTLE)
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owentank")])
        s.ex.unavailable[TC] = s.now[0] + 1000
        s.round()
        d = s.round()
        self.assertEqual(spells(act(d)), [DEMO, SUNDER])
        return s

    def threat_after(self, s):
        """The next threat cast (every 1.2 s: every second round)."""
        for _ in range(3):
            d = s.round()
            if d["by"] == P + "threat":
                return spells(act(d))
        self.fail("no threat cast")

    def test_no_second_demoralizing_shout_within_its_30_s(self):
        """Live 13:39:42 / 13:39:44: cast twice 2 s apart, 10 rage each, while Thunder Clap was cooling."""
        s = self.demo_fight()
        self.assertEqual(self.threat_after(s), [SUNDER], "the debuff is on both mobs for 30 s")
        s.now[0] += 28                                                      # 31 s after the cast
        self.assertEqual(self.threat_after(s), [DEMO, SUNDER], "it ran out: again")

    def test_a_new_mob_within_its_radius_gets_demoralizing_shout_again(self):
        s = self.demo_fight()
        self.assertEqual(self.threat_after(s), [SUNDER])
        s.mobs.append(mob("N", (-3, -3, 0), "Owenlight"))                     # joined, 4.2 yd away
        self.assertEqual(self.threat_after(s), [DEMO, SUNDER], "N has no Demoralizing Shout on it")
        self.assertEqual(sorted(s.guard.memory["demo_shout"]["ids"]), ["A", "C"])
        s.round()
        self.assertEqual(sorted(s.guard.memory["demo_shout"]["ids"]), ["A", "C", "N"])


class Stance(unittest.TestCase):
    """Supervisor for the user 2026-12-08 (skills audit T1): Thunder Clap and Mocking Blow need Battle Stance (1.12);
    the tank stays in Defensive Stance and the server answered "OK queued" to casts that did nothing. Only while the
    tank's auras show Battle Stance are they cast; the taunt's conditions and timing are unchanged."""

    def test_defensive_stance_taunt_cooling_is_no_mocking_blow(self):
        s = Sim(auras=DEFENSIVE)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((d["by"], spells(act(d)), act(d)["target"]), (P + "taunt", [TAUNT, SUNDER, HS], "A"),
                         "Taunt alone: no Mocking Blow to fall back on")
        stamped = s.guard.memory["taunt_t"]
        got = [s.round() for _ in range(5)]                             # still on Owenheal, Taunt cooling (10 s)
        self.assertNotIn(P + "taunt", [x["by"] for x in got], "nothing to taunt with")
        self.assertEqual(s.guard.memory["taunt_t"], stamped, "no cast that does nothing stamps the taunt")
        self.assertIn(P + "threat", [x["by"] for x in got], "the rounds go to the threat casts")
        self.assertFalse([c for c in s.game.acts() if c[0] == "cast" and c[1].get("spell") == SPELL_ID[MOCK]])

    def test_battle_stance_keeps_mocking_blow_behind_taunt(self):
        s = Sim(auras=BATTLE)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        s.round()
        self.assertEqual(spells(act(s.round())), [TAUNT, MOCK, SUNDER, HS])

    def aoe(self, auras):
        s = Sim(auras=BS_ON + auras)
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owenlight")])
        s.round()
        d = s.round()
        self.assertEqual(d["by"], P + "threat")
        return spells(act(d))

    def test_thunder_clap_only_in_battle_stance(self):
        self.assertEqual(self.aoe(DEFENSIVE), [DEMO, SUNDER], "Defensive Stance: Demoralizing Shout alone")
        self.assertEqual(self.aoe(()), [DEMO, SUNDER], "no stance read: as if not in Battle Stance")
        self.assertEqual(self.aoe(BATTLE), [TC, DEMO, SUNDER])

    def test_a_mocking_blow_that_cannot_be_cast_gives_no_reach(self):
        """attack()'s close-in compares with the farthest taunt the stance allows: a longer Mocking Blow (8 yd here)
        does not count in Defensive Stance, so a lock 5.5 yd away is still attacked again to close in."""
        for auras, again in ((DEFENSIVE, True), (BATTLE, False)):
            s = Sim(auras=auras)
            s.ex.spells[MOCK] = dict(s.ex.spells[MOCK], range=8)
            s.fight([mob("A", (5.5, 0, 0), "Owenfrost")])
            s.round()                                                   # the attack
            got = [(d["by"], act(d).get("do")) for d in (s.round() for _ in range(4))]
            self.assertEqual((P + "attack", "attack") in got, again, (auras, got))


class TauntFallback(unittest.TestCase):
    """Supervisor msg_01d4ec619ba4 batch 1 T (the user's rule: every attack decision carries at least two spells):
    Taunt -> Sunder Armor (only with 15+ rage) -> Heroic Strike (a fallback only, not held to the threat cast's
    45-rage dump line), all on the lock; Mocking Blow still only in Battle Stance. A taunt landed: TAUNT_RETRY_S as
    before; a fallback went instead: the next taunt need not wait; a taunt refused for range / sight while no taunt
    went: taunt_far as before."""

    def taunt_round(self, rage=300, auras=DEFENSIVE, sunder_cost=None):
        s = Sim(rage=rage, auras=auras)
        if sunder_cost is not None:          # Improved Sunder Armor (talent) would make it cheaper than 15 rage
            s.ex.spells[SUNDER] = dict(s.ex.spells[SUNDER], cost=sunder_cost)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        self.assertEqual(act(s.round())["do"], "attack")                # the attack first (user 2026-12-04)
        d = s.round()
        self.assertEqual(d["by"], P + "taunt")
        return s, d

    def test_taunt_then_sunder_then_heroic_strike_on_the_lock(self):
        s, d = self.taunt_round()
        self.assertEqual(spells(act(d)), [TAUNT, SUNDER, HS])
        self.assertEqual([act(d)["target"]] + [f["target"] for f in act(d)["fallback"]], ["A", "A", "A"])
        self.assertEqual(s.sent, [("cast", {"spell": SPELL_ID[TAUNT], "target": "A"})], "Taunt went: nothing else")

    def test_sunder_only_with_15_rage(self):
        self.assertEqual(spells(act(self.taunt_round(rage=140)[1])), [TAUNT], "14 rage: neither pays")
        self.assertEqual(spells(act(self.taunt_round(rage=150)[1])), [TAUNT, SUNDER, HS])
        # a cheaper Sunder Armor (12 rage) is still kept for 15+: 13 rage pays it, the rule does not let it in
        self.assertEqual(spells(act(self.taunt_round(rage=130, sunder_cost=120)[1])), [TAUNT])
        self.assertEqual(spells(act(self.taunt_round(rage=145, sunder_cost=120)[1])), [TAUNT], "14.5 rage: not yet")
        self.assertEqual(spells(act(self.taunt_round(rage=150, sunder_cost=120)[1])), [TAUNT, SUNDER, HS])

    def test_heroic_strike_is_not_held_to_the_45_rage_dump(self):
        """20 rage: the threat cast has no Heroic Strike (HS_DUMP_RAGE 45), the taunt's fallback has."""
        _s, d = self.taunt_round(rage=200)
        self.assertEqual(spells(act(d)), [TAUNT, SUNDER, HS])
        s = Sim(rage=200, auras=DEFENSIVE + BS_ON)
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.round()
        d = s.round()
        self.assertEqual((d["by"], spells(act(d))), (P + "threat", [SUNDER]))

    def test_battle_stance_mocking_blow_stays_second(self):
        self.assertEqual(spells(act(self.taunt_round(auras=BATTLE)[1])), [TAUNT, MOCK, SUNDER, HS])

    def test_rage_not_read_sunder_still_goes(self):
        """Review-skill-fallback-batch1-20261211 item 6: rage not in the record: castable lets every spell through, and so
        does taunt_backup's 15-rage line (as the threat spells)."""
        s = Sim(auras=DEFENSIVE)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        s.party["Owentank"]["power"] = {"type": "rage", "cur": None, "max": 1000, "pct": None}
        self.assertEqual(act(s.round())["do"], "attack")
        d = s.round()
        self.assertEqual((d["by"], spells(act(d))), (P + "taunt", [TAUNT, SUNDER, HS]))

    def test_no_taunt_spell_no_taunt_cast(self):
        """Heroic Strike / Sunder Armor are fallbacks only: a cooling Taunt leaves the round to the attack / threat."""
        s = Sim(auras=DEFENSIVE)
        s.ex.unavailable[TAUNT] = s.now[0] + 60
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        got = [s.round() for _ in range(4)]
        self.assertNotIn(P + "taunt", [d["by"] for d in got])

    def test_a_fallback_instead_of_taunt_lets_the_next_taunt_come_at_once(self):
        """Taunt refused "server busy" (not marked, A4), Sunder Armor accepted: no taunt landed, so taunt_t goes back
        and Taunt goes the next round (the tank's 0.8 s global cooldown over), not TAUNT_RETRY_S later."""
        s = Sim(auras=DEFENSIVE)
        s.fight([mob("A", (3, 0, 0), "Owenheal")])
        s.round()
        s.game.fail[("cast", SPELL_ID[TAUNT])] = "{'code': 'server_busy', 'error': 'server busy'}"
        d = s.round()
        self.assertEqual(([c[1]["spell"] for c in s.sent], d["result"]["ok"]), ([SPELL_ID[TAUNT], SPELL_ID[SUNDER]], True))
        del s.game.fail[("cast", SPELL_ID[TAUNT])]
        d = s.round()
        self.assertEqual((d["by"], s.sent), (P + "taunt", [("cast", {"spell": SPELL_ID[TAUNT], "target": "A"})]))
        self.assertEqual(s.guard.memory["taunt_t"], s.now[0] - 1.0, "stamped by this taunt")

    def test_a_taunt_that_landed_still_waits_taunt_retry(self):
        s, _d = self.taunt_round()
        stamped = s.guard.memory["taunt_t"]
        d = s.round()
        self.assertNotEqual(d["by"], P + "taunt")
        self.assertEqual(s.guard.memory["taunt_t"], stamped)

    def test_a_taunt_out_of_range_with_a_fallback_that_went_still_walks_in(self):
        """Taunt refused for range, Sunder Armor accepted: taunt_far as before (attack again, no taunt on it 3 s)."""
        s = Sim(auras=DEFENSIVE)
        s.guard.memory.update(attacking="A", attack_t=990.0)
        s.game.fail[("cast", SPELL_ID[TAUNT])] = "ERR out of range"
        s.fight([mob("A", (4.0, 0, 0), "Owenheal")])
        d = s.round()
        self.assertEqual((d["by"], [c[1]["spell"] for c in s.sent]), (P + "taunt", [SPELL_ID[TAUNT], SPELL_ID[SUNDER]]))
        del s.game.fail[("cast", SPELL_ID[TAUNT])]
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"]), (P + "attack", "attack"), "walk in: the taunt was out of range")
        self.assertIn("A", s.guard.memory.get("taunt_far", {}))

    def test_a_taunt_out_of_sight_skips_sunder_and_heroic_strike(self):
        """Executor A2: Sunder Armor and Heroic Strike on the same mob are not sent after "no line of sight"."""
        s = Sim(auras=DEFENSIVE)
        s.guard.memory.update(attacking="A", attack_t=990.0)
        s.game.fail[("cast", SPELL_ID[TAUNT])] = "ERR no line of sight to target"
        s.fight([mob("A", (4.0, 0, 0), "Owenheal")])
        d = s.round()
        self.assertEqual(([c[1]["spell"] for c in s.sent], d["result"]["ok"]), ([SPELL_ID[TAUNT]], False))
        self.assertEqual([t.get("skip") for t in d["result"]["tried"]], [None, "same_target", "same_target"])
        s.round()
        self.assertIn("A", s.guard.memory.get("taunt_far", {}))

    def test_mocking_blow_after_a_taunt_out_of_range_is_a_taunt_no_walk_in(self):
        """Battle Stance: Taunt refused for range, Mocking Blow accepted: a taunt landed, so no taunt_far and taunt_t
        stays (as before batch 1)."""
        s = Sim(auras=BATTLE)
        s.guard.memory.update(attacking="A", attack_t=990.0)
        s.game.fail[("cast", SPELL_ID[TAUNT])] = "ERR out of range"
        s.fight([mob("A", (4.0, 0, 0), "Owenheal")])
        d = s.round()
        self.assertEqual((d["by"], [c[1]["spell"] for c in s.sent]), (P + "taunt", [SPELL_ID[TAUNT], SPELL_ID[MOCK]]))
        stamped = s.guard.memory["taunt_t"]
        s.round()
        self.assertNotIn("A", s.guard.memory.get("taunt_far", {}))
        self.assertEqual(s.guard.memory["taunt_t"], stamped)


class FarLock(unittest.TestCase):
    """The FAR_LOCK table (tank.py): the lock out of reach, the tank not on it yet; the first case that holds decides,
    the node is Owentank/C_fight/far_lock/<case>. One test per case, then the order between them."""

    NEAR = (12, 4, 0)   # Owenheal here: every far lock of the tests below (14-35 yd east) is within 30 yd of it

    @staticmethod
    def case(d):
        return d["by"].split("/")[-1]

    def sim(self, healer=NEAR, reach=True):
        """A Sim with Owenheal at `healer` (the cases other than healer_far need it within HEALER_REACH_YD) and the
        heal_reach switch on (reach) as decide/config.json would have it once the user agrees."""
        s = Sim()
        s.set("Owenheal", pos=healer)
        if reach:
            s.settings = {"heal_reach": True}
        return s

    def run_rounds(self, s, n, mobs):
        """n rounds with `mobs` (a list, or a function of the round number giving one) -> [(case, action do)]."""
        out = []
        for i in range(n):
            s.fight(mobs(i) if callable(mobs) else mobs)
            d = s.round()
            out.append((self.case(d), act(d).get("do")))
            self.assertFalse([c for c in s.sent if c[0] == "move_to"], "never a move_to")
        return out

    def kill_one(self, s, others):
        """A first lock A on the tank, killed next to it: kills = 1 in this fight; `others` stay in the fight."""
        s.fight([mob("A", (2, 0, 0), "Owentank")] + others)
        self.assertEqual(act(s.round())["target"], "A")
        s.fight(list(others))                                          # A died next to the tank
        return s

    # ---- each case ----
    def test_other_wait_4_s_after_it_stopped_coming_then_goes(self):
        got = self.run_rounds(self.sim(), 15, lambda i: [mob("A", (max(18, 30 - 3 * i), 0, 0), "Owenfrost")])
        self.assertEqual(got, [("coming", None)] * 6 + [("other_wait", None)] * 4 + [("other_wait", "attack")]
                         + [("chase", None)] * 3 + [("attack", "attack")],
                         "stopped at t = 1006: 4 s; attacking it out of reach: attack again every 4 s")

    def test_on_healer_goes_once_it_stops_coming(self):
        got = self.run_rounds(self.sim(), 3, [mob("A", (20, 0, 0), "Owenheal")])
        self.assertEqual(got, [("coming", None), ("coming", None), ("on_healer", "attack")],
                         "2 s first watch, then at once")

    def test_in_instance_the_tank_waits_for_the_pull_to_come(self):
        """User 2026-12-06: "在副本中，拉怪的时候，等怪自己过来，tank不要走上去". The pulled mob walks in from 45 yd: in an
        instance the tank waits, also for a mob on the healer; once the mob comes into reach it is attacked as usual.
        A lock that stopped with a not-started hostile near it, or one that fights nobody, is waited for for good
        (instance_on_member, G2, needs neither)."""
        for target in ("Owenfrost", "Owenheal"):
            s = self.sim()
            s.map_ = 48                                                 # Blackfathom Deeps
            got = self.run_rounds(s, 12, lambda i: [mob("A", (45 - 3 * i, 0, 0), target)])
            self.assertEqual(got, [("in_instance", None)] * 12, target)
            s.fight([mob("A", (3, 0, 0), target)])                     # it comes in: attacked
            self.assertEqual(act(s.round())["do"], "attack", target)
        s = self.sim()
        s.map_ = 48
        idle = mob("Z", (28, 0, 0))                                     # 10 yd past where it stops
        got = self.run_rounds(s, 15, lambda i: [mob("A", (max(18, 30 - 3 * i), 0, 0), "Owenheal"), idle])
        self.assertEqual(got, [("in_instance", None)] * 15, "stopped at 18 yd, a not-started mob near it")
        s = Sim()
        s.map_ = 48
        got = self.run_rounds(s, 8, lambda i: [mob("B", (14, 0, 0), "Owenlight" if i < 2 else None)])
        self.assertEqual(got, [("in_instance", None)] * 8, "it fights nobody (stunned) from the third round")

    def test_instance_on_member_goes_once_it_has_not_come_for_2_s(self):
        """G2 (the user decided 2026-12-08 by the scorecard): in an instance a lock that fights a member and has not
        come for 2 s, with nothing not started near it or on the way, is walked to (attack, the server walks)."""
        s = Sim()
        s.map_ = 34                                                     # the Stockade
        got = self.run_rounds(s, 3, [mob("A", (18, 0, 0), "Owenheal")])
        self.assertEqual(got, [("in_instance", None), ("in_instance", None), ("instance_on_member", "attack")],
                         "2 s first watch (no trend yet), then at once")
        self.assertEqual(s.sent, [("attack", {"target": "A"})], "attack: the server walks the tank there")
        s = Sim()
        s.map_ = 48
        got = self.run_rounds(s, 12, lambda i: [mob("A", (max(18, 45 - 3 * i), 0, 0), "Owenfrost")])
        self.assertEqual(got, [("in_instance", None)] * 11 + [("instance_on_member", "attack")],
                         "walked in to 18 yd at 1009, stopped: 2 s later it goes")

    def test_instance_on_member_a_caster_on_the_tank_counts_too(self):
        """Blackfathom Deeps 2026-12-06: casters at range never came; the tank stood 46 s."""
        s = Sim()
        s.map_ = 48
        self.assertEqual(self.run_rounds(s, 3, [mob("C", (30, 0, 0), "Owentank", cast=casting("Owentank"))])[-1],
                         ("instance_on_member", "attack"))

    def test_instance_on_member_not_with_a_not_started_mob_near_it_or_on_the_way(self):
        """Walking there would pull more (the user's reason for waiting in instances): a not-started hostile within
        15 yd of the lock (even one already that close to the tank), or one the way passes within 15 yd and closer than
        it stands now. One behind the tank, or a sheep near the lock, is no reason."""
        a = mob("A", (30, 0, 0), "Owenheal")
        for lk, z, why in ((a, mob("Z", (40, 5, 0)), "11 yd past the lock"),
                           (mob("A", (8, 0, 0), "Owenheal"), mob("Z", (-5, 0, 0)),
                            "13 yd from the lock, 5 yd behind the tank: the 15 yd around the lock count as they are"),
                           (a, mob("Z", (15, 9, 0)), "the way passes 9 yd from it, 17.5 yd from the tank and the lock")):
            s = Sim()
            s.map_ = 34
            self.assertEqual(self.run_rounds(s, 4, [lk, z])[-1], ("in_instance", None), why)
        s = Sim()
        s.map_ = 34
        self.assertEqual(self.run_rounds(s, 3, [a, mob("Z", (-12, 0, 0))])[-1], ("instance_on_member", "attack"),
                         "behind the tank")
        s = Sim()
        s.map_ = 34
        s.mark("Owenfrost", "sheep", "Z", 20)
        self.assertEqual(self.run_rounds(s, 3, [a, mob("Z", (40, 5, 0))])[-1], ("instance_on_member", "attack"),
                         "a sheep is pulled by nobody")

    def test_instance_on_member_after_a_kill_the_next_lock_on_a_member(self):
        """The group fight goes on in an instance: the next lock fights Owenlight 14 yd away; G2 goes 2 s after it was
        locked (next_in_fight itself is a continent case, below in_instance)."""
        s = Sim()
        s.map_ = 48
        self.kill_one(s, [mob("B", (14, 0, 0), "Owenlight")])
        self.assertEqual(self.run_rounds(s, 3, [mob("B", (14, 0, 0), "Owenlight")]),
                         [("in_instance", None), ("in_instance", None), ("instance_on_member", "attack")])

    def test_instance_on_member_needs_the_lock_on_someone_and_not_coming(self):
        """A lock without a target (stunned, fleeing; a member's status may still list it) is no lock "on a member",
        as for next_in_fight; one walking in is waited for (in_instance)."""
        c = types.SimpleNamespace(memory={}, flags={"lock": mob("B", (14, 0, 0), None), "coming": (False, 0.0),
                                                    "fleeing": {}},
                                  mobs=[], my={"pos": [0.0, 0.0, 0.0], "map": 34}, collected={},
                                  marked=lambda *kinds: set())
        self.assertFalse(tank.instance_on_member(c))
        c.flags["lock"] = mob("B", (14, 0, 0), "Owenlight")
        self.assertTrue(tank.instance_on_member(c))
        c.flags["coming"] = (True, 2.0)
        self.assertFalse(tank.instance_on_member(c))
        c.flags["coming"], c.my["map"] = (False, 0.0), 0
        self.assertFalse(tank.instance_on_member(c), "a continent: the rows below decide")

    def test_the_same_mob_pulled_in_the_next_fight_is_watched_afresh(self):
        """Review item 1 (review-tank-g1-g2-20261208): coming() kept the first watch and the track of a mob across
        fights; the same mob pulled again was "not coming" in its first round and G2 walked up to it."""
        s = Sim()
        s.map_ = 34
        self.assertEqual(self.run_rounds(s, 3, [mob("A", (18, 0, 0), "Owenheal")])[-1], ("instance_on_member", "attack"))
        s.mobs = []
        s.set("Owentank", combat=False)
        for _ in range(5):                                              # the fight clock runs out (3 s calm)
            d = s.round()
        self.assertEqual(d["by"], "Owentank/B_out_of_combat")
        got = self.run_rounds(s, 5, lambda i: [mob("A", (40 - 4 * i, 0, 0), "Owenfrost")])
        self.assertEqual(got, [("in_instance", None)] * 5, "pulled again, walking in: waited for as in a new guard")

    def test_a_stretched_round_measures_from_the_last_point(self):
        """Merge review item 1 (review-tank-g2-merge-20261208): a read that times out stretches collector rounds to
        2.75 / 0.55 s; no point of the lock is left within COMING_WINDOW_S after a long one, and one point gave a gain
        of 0 ("not coming"): G2 walked up to a mob running in. The gain now counts from the last point (within
        WATCH_GAP_S): the lock running in from 45 yd at 4 yd/s is waited for."""
        s = Sim()
        s.map_ = 34
        t, got = 0.0, []
        for k in range(8):
            x = 45 - 4 * t
            if x <= 8:
                break
            s.fight([mob("A", (x, 0, 0), "Owenfrost")])
            dt = 2.75 if k % 2 == 0 else 0.55
            got.append(self.case(s.round(dt=dt)))
            t += dt
        self.assertGreaterEqual(len(got), 5)
        self.assertEqual(set(got), {"in_instance"}, got)

    def test_a_lock_behind_a_pillar_for_two_rounds_still_walking_in_is_waited_for(self):
        """Merge review item 1: out of everyone's view 2 rounds (kept, LOCK_GONE_S), back at 20 yd still walking in at
        2.5 yd/s: coming, the instance waits; standing still after the same pillar it is walked to."""
        for speed, want in ((2.5, ("in_instance", None)), (0.0, ("instance_on_member", "attack"))):
            s = Sim()
            s.map_ = 34
            seen = [True, True, False, False, True]
            got = self.run_rounds(s, 5, lambda i: [mob("A", (30 - speed * i, 0, 0), "Owenfrost")] if seen[i] else [])
            self.assertEqual(got[-1], want, (speed, got))

    def test_a_lock_taken_again_is_watched_afresh(self):
        """Merge review item 2: A (30 yd, on Owenfrost) is the lock and watched, then sheeped; B next to the tank is
        locked and dies; A wakes and is the lock again 3 s after its last watch (within WATCH_GAP_S). Its watch began
        before this lock's t0, so it starts again: not walked to in its first round, after 2 s it is."""
        s = Sim()
        s.map_ = 34
        a = mob("A", (30, 0, 0), "Owenfrost")
        self.assertEqual(self.run_rounds(s, 1, [a]), [("in_instance", None)])
        self.assertEqual(s.lock(), "A")
        s.mark("Owenfrost", "sheep", "A", 3.5)
        self.run_rounds(s, 1, [a, mob("B", (2, 0, 0), "Owentank", hp=10)])
        self.assertEqual(s.lock(), "B", "A sheeped: B next to the tank")
        # a gouge mark out (on a mob behind the tank): the only-sheep case (row sheep_only, Supervisor msg_b282b61c5973
        # G1) does not open on A, so A wakes by itself as this scene was made for
        s.mark("Owenblade", "gouge", "G", 4)
        self.run_rounds(s, 1, [a])                                     # B gone at 10 %: dead; A still asleep
        got = self.run_rounds(s, 3, [a])
        self.assertEqual(s.lock(), "A")
        self.assertEqual(got, [("in_instance", None), ("in_instance", None), ("instance_on_member", "attack")], got)

    def test_in_an_instance_a_mob_next_to_the_tank_stays_the_lock(self):
        """Follow-up review item 1 (review-tank-g1-g2-followup-20261208): a fallback "in an instance the nearest the
        tank may walk to" took B 20 yd away instead of X 3 yd away on the healer (a not-started mob 14 yd behind X); it
        was taken out. X is the lock, attacked and taunted, as on main."""
        mobs = [mob("X", (3, 0, 0), "Owenheal"), mob("Z", (17, 0, 0)), mob("B", (0, 20, 0), "Owenfrost")]
        s = Sim()
        s.map_ = 34
        got = self.run_rounds(s, 2, mobs)
        self.assertEqual((s.lock(), got), ("X", [("attack", "attack"), ("taunt", "cast")]))

    def test_next_in_fight_goes_at_once_after_a_kill(self):
        """Live 2026-12-07 15:53:36-15:53:43: the lock died, the next one fought Owenlight 14 yd away; the tank stood
        1 s (first watch) + 4 s before it went. User: "如果是已经开始群殴，tank攻击的目标已经死亡，要不要快速去攻击下一个
        已经在战斗的目标"."""
        b = mob("B", (14, 0, 0), "Owenlight")
        s = self.kill_one(self.sim(), [b])
        d = s.round()                                                   # sees A dead, locks B
        self.assertEqual((s.ended()[-1], s.guard.memory.get("kills")), ("dead", 1))
        self.assertEqual((self.case(d), act(d)), ("next_in_fight", {
            "do": "attack", "target": "B", "why": "step out to Mob B 14 yd (on Owenlight)"}))

    def test_next_in_fight_a_caster_on_the_tank_counts_too(self):
        s = self.kill_one(self.sim(), [mob("B", (35, 0, 0), "Owentank")])
        self.assertEqual(self.case(s.round()), "next_in_fight")

    def test_next_in_fight_also_when_it_walks_in(self):
        """In a group fight the tank meets the next mob instead of waiting for it (no not-started mob near it)."""
        s = self.kill_one(self.sim(), [mob("B", (20, 0, 0), "Owenlight")])
        got = self.run_rounds(s, 1, [mob("B", (17, 0, 0), "Owenlight")])
        self.assertEqual(got, [("next_in_fight", "attack")])

    # ---- what next_in_fight needs ----
    def test_before_any_kill_the_old_rules_apply(self):
        """No kill yet in this fight (the opening of a pull): the next lock waits as before."""
        got = self.run_rounds(self.sim(), 7, [mob("B", (14, 0, 0), "Owenlight")])
        self.assertEqual(got, [("coming", None)] * 2 + [("other_wait", None)] * 4 + [("other_wait", "attack")])

    def test_a_mob_fighting_nobody_is_not_next_in_fight(self):
        """A lock without a target (stunned, fleeing) is no "mob already in the fight" (only a kept lock can be one:
        a new lock is always a mob fighting the party)."""
        c = types.SimpleNamespace(memory={"kills": 1}, flags={"lock": mob("B", (14, 0, 0), None)})
        self.assertFalse(tank.next_in_fight(c))
        c.flags["lock"] = mob("B", (14, 0, 0), "Owenlight")
        c.mobs, c.my, c.collected = [], {"pos": [0.0, 0.0, 0.0], "map": 0}, {}
        c.members = {"Owenheal": {"state": "alive", "pos": [12.0, 4.0, 0.0], "map": 0}}
        c.setting = lambda key, default=None: {"heal_reach": True}.get(key, default)
        c.flags["fleeing"], c.marked = {}, lambda *kinds: set()
        self.assertTrue(tank.next_in_fight(c))
        c.memory["kills"] = 0
        self.assertFalse(tank.next_in_fight(c))

    def test_a_not_started_mob_near_it_keeps_the_wait(self):
        """Walking there would stir it (stirs(): within 15 yd of the lock, farther than 15 yd from the tank)."""
        idle = mob("Z", (24, 0, 0))                                     # 10 yd past B, 24 yd from the tank
        b = mob("B", (14, 0, 0), "Owenlight")
        s = self.kill_one(self.sim(), [b, idle])
        got = self.run_rounds(s, 7, [b, idle])
        self.assertEqual(got, [("coming", None)] * 2 + [("other_wait", None)] * 4 + [("other_wait", "attack")])

    def test_the_kill_count_is_for_this_fight_only(self):
        s = self.kill_one(self.sim(), [])
        s.round()                                                       # sees A dead
        self.assertEqual(s.guard.memory.get("kills"), 1)
        s.set("Owentank", combat=False)
        for _ in range(5):                                              # the fight clock runs out (3 s calm)
            s.round()
        self.assertIsNone(s.guard.memory.get("kills"))
        got = self.run_rounds(s, 3, [mob("B", (14, 0, 0), "Owenlight")])
        self.assertEqual([g[0] for g in got], ["coming", "coming", "other_wait"], "a new fight: no kill in it yet")

    def test_a_sheeped_lock_is_no_kill(self):
        s = self.sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (14, 0, 0), "Owenlight")])
        s.round()
        s.mark("Owenfrost", "sheep", "A", 20)
        s.round()
        self.assertEqual(s.ended()[-1], "controlled")
        self.assertIsNone(s.guard.memory.get("kills"))

    def test_a_lock_gone_out_of_view_or_no_longer_fighting_is_no_kill(self):
        s = self.sim()
        self.run_rounds(s, 2, [mob("B", (14, 0, 0), "Owenlight")])
        self.run_rounds(s, 5, [])                                       # out of every view 14 yd away: gone
        self.assertEqual((s.ended()[-1], s.guard.memory.get("kills")), ("gone", None))
        s = self.sim()
        self.run_rounds(s, 2, [mob("B", (20, 0, 0), "Owenlight")])
        self.run_rounds(s, 8, [mob("B", (20, 0, 0), None)])           # no target 6 s, 20 yd away: it evaded
        self.assertEqual((s.ended()[-1], s.guard.memory.get("kills")), ("not_fighting", None))

    def test_the_4_s_count_starts_again_when_it_walks_in_again(self):
        """It stops, comes on again, stops again: the 4 s count from the second stop."""
        xs = [30, 27, 24, 21, 18, 18, 18, 18, 15, 12, 12, 12, 12, 12, 12, 12]
        got = self.run_rounds(self.sim(), len(xs), lambda i: [mob("A", (xs[i], 0, 0), "Owenfrost")])
        self.assertEqual(got, [("coming", None)] * 6 + [("other_wait", None)] * 2 + [("coming", None)] * 3
                         + [("other_wait", None)] * 4 + [("other_wait", "attack")])

    def test_a_sheep_near_the_next_lock_does_not_hold_it_back(self):
        """idle_hostiles leaves out mobs under crowd control: walking near a sheep pulls nothing."""
        b, z = mob("B", (14, 0, 0), "Owenlight"), mob("Z", (24, 0, 0))
        s = self.kill_one(self.sim(), [b, z])
        s.mark("Owenfrost", "sheep", "Z", 20)
        self.assertEqual(self.run_rounds(s, 1, [b, z]), [("next_in_fight", "attack")])

    def test_a_not_started_mob_on_the_way_keeps_the_wait_one_behind_the_tank_does_not(self):
        b = mob("B", (30, 0, 0), "Owenlight")
        on_the_way = mob("Z", (15, 8, 0))                               # the path passes 8 yd from it, now 17 yd away
        s = self.kill_one(self.sim(), [b, on_the_way])
        self.assertEqual([g[0] for g in self.run_rounds(s, 3, [b, on_the_way])], ["coming", "coming", "other_wait"])
        behind = mob("Z", (-12, 0, 0))                                  # the tank walks away from it
        s = self.kill_one(self.sim(), [b, behind])
        self.assertEqual(self.run_rounds(s, 1, [b, behind]), [("next_in_fight", "attack")])

    # ---- heal reach (Supervisor 2026-12-08 after the 17:42 death: "大陆上，坦克只在上前后的位置离 Owenheal 不超过 30 码时
    # 才 attack 走过去；超过就原地等，这一轮不发命令。on_healer 行不受影响") ----
    def test_healer_far_stays_without_an_order_then_goes_once_the_healer_is_near(self):
        """The lock stops 18 yd east on Owenfrost, 33 yd from Owenheal (-15, 5): the tank stays and sends nothing, the
        4 s count runs on; Owenheal walks up (the lock now 8 yd from it): the tank goes at once."""
        s = self.sim(healer=(-15, 5, 0))
        got = []
        for i in range(10):
            s.fight([mob("A", (max(18, 30 - 3 * i), 0, 0), "Owenfrost")])
            d = s.round()
            got.append((self.case(d), act(d).get("do")))
            self.assertEqual(s.sent, [], "no order at all")
        self.assertEqual(got, [("coming", None)] * 6 + [("healer_far", None)] * 4)
        s.set("Owenheal", pos=(12, 4, 0))
        s.fight([mob("A", (18, 0, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((self.case(d), act(d)), ("other_wait", {
            "do": "attack", "target": "A", "why": "step out to Mob A 18 yd (on Owenfrost)"}),
            "it has stood 4 s already")

    def test_healer_far_also_after_a_kill(self):
        """next_in_fight goes at once only to a lock within reach of Owenheal; farther it stays (healer_far)."""
        b = mob("B", (20, 0, 0), "Owenlight")                           # 35 yd from Owenheal
        s = self.kill_one(self.sim(healer=(-15, 5, 0)), [b])
        got = self.run_rounds(s, 6, [b])
        self.assertEqual(got, [("coming", None)] * 2 + [("healer_far", None)] * 4)
        s = self.kill_one(self.sim(healer=(-5, 5, 0)), [b])            # 25.5 yd from Owenheal
        self.assertEqual(self.run_rounds(s, 1, [b]), [("next_in_fight", "attack")])

    def test_on_healer_is_not_limited(self):
        """A caster on Owenheal 40 yd from it: the tank still goes (that mob is at the healer's fight)."""
        got = self.run_rounds(self.sim(healer=(-15, 5, 0)), 3, [mob("A", (25, 0, 0), "Owenheal")])
        self.assertEqual(got, [("coming", None), ("coming", None), ("on_healer", "attack")])

    def test_the_reach_is_measured_from_the_lock(self):
        """30 yd from Owenheal is still near enough, 31 is not (HEALER_REACH_YD, the lock's position)."""
        for x, case in ((15, "other_wait"), (16, "healer_far")):
            s = self.sim(healer=(-15, 0, 0))
            got = self.run_rounds(s, 7, [mob("A", (x, 0, 0), "Owenfrost")])
            self.assertEqual(got[-1][0], case, x)
            self.assertEqual(got[-1][1], "attack" if case == "other_wait" else None, x)

    def test_no_limit_without_an_owenheal_here_and_a_stay_while_it_is_not_read(self):
        """Owenheal dead, or on another map: the old wait applies (nobody to stay near). Its position not read: stay."""
        for how in ("dead", "map"):
            s = self.sim(healer=(-15, 5, 0))
            if how == "dead":
                s.set("Owenheal", alive=False)
            else:
                s.maps["Owenheal"] = 48
            got = self.run_rounds(s, 7, [mob("A", (18, 0, 0), "Owenfrost")])
            self.assertEqual(got, [("coming", None)] * 2 + [("other_wait", None)] * 4 + [("other_wait", "attack")],
                             how)
        s = self.sim()
        s.party["Owenheal"]["ok"] = False                               # its status failed: state unreadable
        got = []
        for _ in range(7):
            s.fight([mob("A", (18, 0, 0), "Owenfrost")])
            s.party["Owenheal"]["ok"] = False
            d = s.round()
            got.append((self.case(d), act(d).get("do")))
        self.assertEqual(got, [("coming", None)] * 2 + [("healer_far", None)] * 5)

    def test_healer_far_is_not_used_in_an_instance(self):
        s = self.sim(healer=(-15, 5, 0))
        s.map_ = 48
        got = self.run_rounds(s, 3, [mob("A", (18, 0, 0), "Owenfrost")])
        self.assertEqual(got, [("in_instance", None)] * 2 + [("instance_on_member", "attack")],
                         "the instance rows decide (G2 after 2 s), never healer_far")

    def test_no_limit_for_a_ghost_a_missing_a_flying_or_an_aboard_owenheal(self):
        """Review item 5 / 11: Owenheal heals nobody here (a ghost, on a flight path, aboard) or is not in the record:
        the old wait applies."""
        for how in ("ghost", "missing", "flying", "transport"):
            s = self.sim(healer=(-15, 5, 0))
            if how == "ghost":
                s.set("Owenheal", alive=False)
                s.party["Owenheal"]["life"] = "ghost"
            elif how == "missing":
                del s.party["Owenheal"]
            elif how == "flying":
                s.party["Owenheal"]["flying"] = True
            else:
                s.party["Owenheal"]["transport"] = {"on": True}
            got = self.run_rounds(s, 7, [mob("A", (18, 0, 0), "Owenfrost")])
            self.assertEqual(got, [("coming", None)] * 2 + [("other_wait", None)] * 4 + [("other_wait", "attack")],
                             how)

    def test_owenheal_beyond_100_yd_still_holds_the_tank(self):
        """17:42: Owenheal about 100 yd off (an "away" member, its position kept): the tank stays."""
        got = self.run_rounds(self.sim(healer=(-120, 0, 0)), 7, [mob("A", (18, 0, 0), "Owenfrost")])
        self.assertEqual(got, [("coming", None)] * 2 + [("healer_far", None)] * 5)

    def test_owenheal_unread_10_s_no_longer_holds_the_tank(self):
        """Review item 6: not read for HEALER_UNREAD_S (offline): the old wait goes on."""
        s = self.sim()
        got = []
        for _ in range(14):
            s.fight([mob("A", (18, 0, 0), "Owenfrost")])
            s.party["Owenheal"]["ok"] = False
            d = s.round()
            got.append((self.case(d), act(d).get("do")))
        self.assertEqual(got[:10], [("coming", None)] * 2 + [("healer_far", None)] * 8)
        self.assertIn(("other_wait", "attack"), got[10:], "10 s without it: it has stood 4 s, so it goes")

    def test_a_lock_that_ended_gone_is_attacked_anew_through_the_table(self):
        """Review item 4: A was attacked, went out of every view 12 yd away (gone) with the attack order still on it,
        and comes back 40 yd off on Owenfrost (55 yd from Owenheal): no 4 s chase refresh, the table decides
        (healer_far). Back in reach: a fresh attack."""
        s = self.sim(healer=(-15, 5, 0))
        s.fight([mob("A", (3, 0, 0), "Owentank")])
        self.assertEqual(act(s.round())["do"], "attack")
        s.fight([mob("A", (12, 0, 0), "Owentank")])
        s.round()
        for _ in range(5):
            s.fight([])
            s.round()
        self.assertEqual((s.ended()[-1], s.guard.memory.get("attacking")), ("gone", "A"))
        got = self.run_rounds(s, 6, [mob("A", (40, 0, 0), "Owenfrost")])
        self.assertEqual(got, [("coming", None)] * 2 + [("healer_far", None)] * 4)
        s.fight([mob("A", (3, 0, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((d["by"], act(d).get("do")), ("Owentank/C_fight/attack", "attack"))
        s.round()                                                       # learns the accepted attack
        self.assertNotIn("attack_stale", s.guard.memory, "the new attack was accepted")

    def test_a_lock_that_died_leaves_no_stale_order(self):
        s = self.sim()
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.round()
        s.fight([])
        s.round()
        self.assertEqual(s.ended()[-1], "dead")
        self.assertNotIn("attack_stale", s.guard.memory)

    def test_a_stale_order_does_not_take_the_first_lock(self):
        """Follow-up review item 1: A ended gone with the order on it and comes back 40 yd off on Owenfrost while B
        hits the tank at 3 yd: B is the lock and is attacked (before: A was locked, B hit the tank unanswered)."""
        s = self.sim(healer=(-15, 5, 0))
        s.fight([mob("A", (3, 0, 0), "Owentank")])
        s.round()
        s.fight([mob("A", (12, 0, 0), "Owentank")])
        s.round()
        for _ in range(5):
            s.fight([])
            s.round()
        self.assertEqual(s.guard.memory.get("attack_stale"), "A")
        s.fight([mob("A", (40, 0, 0), "Owenfrost"), mob("B", (3, 0, 0), "Owentank")])
        d = s.round()
        self.assertEqual((s.lock(), act(d).get("do"), act(d).get("target")), ("B", "attack", "B"))

    def test_owenheal_unread_counts_only_over_rounds_close_together(self):
        """Follow-up review item 3: unread one round, then 30 s the gate skipped (a flight), unread again: counted
        afresh, so the tank still stays."""
        s = self.sim()
        s.fight([mob("A", (18, 0, 0), "Owenfrost")])
        s.party["Owenheal"]["ok"] = False
        s.round()
        self.assertIn("healer_unread_t", s.guard.memory)
        s.now[0] += 30.0
        s.guard.memory["healer_check_t"] = s.now[0] - 30.0              # no round ran meanwhile
        got = []
        for _ in range(4):
            s.fight([mob("A", (18, 0, 0), "Owenfrost")])
            s.party["Owenheal"]["ok"] = False
            got.append(self.case(s.round()))
        self.assertEqual(got[-1], "healer_far", got)
        self.assertLess(tank.healer_unread_s(types.SimpleNamespace(memory=s.guard.memory, now=s.now[0])), 6.0)

    def test_a_stale_order_ends_with_the_fight(self):
        s = self.sim()
        s.guard.memory.update(attacking="A", attack_stale="A")
        s.set("Owentank", combat=False)
        for _ in range(5):                                              # the fight clock runs out (3 s calm)
            s.round()
        self.assertNotIn("attack_stale", s.guard.memory)

    # ---- the switches (Supervisor msg_5b8a89fba339 / msg_88da2633cd91) ----
    def test_with_heal_reach_off_the_tank_fights_as_before(self):
        """decide/config.json without heal_reach (the default): no healer_far, no stale order, the old waits."""
        s = self.sim(healer=(-15, 5, 0), reach=False)
        got = self.run_rounds(s, 7, [mob("A", (18, 0, 0), "Owenfrost")])
        self.assertEqual(got, [("coming", None)] * 2 + [("other_wait", None)] * 4 + [("other_wait", "attack")])
        s = self.sim(healer=(-15, 5, 0), reach=False)
        s.fight([mob("A", (3, 0, 0), "Owentank")])
        s.round()
        s.fight([mob("A", (12, 0, 0), "Owentank")])
        s.round()
        for _ in range(5):
            s.fight([])
            s.round()
        self.assertNotIn("attack_stale", s.guard.memory)
        s.fight([mob("A", (40, 0, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((d["by"], act(d).get("do")), ("Owentank/C_fight/attack", "attack"), "the old chase")

    def test_a_step_in_that_ends_nearer_owenheal_than_the_tank_goes(self):
        """Supervisor msg_88da2633cd91 item 3: Owenheal 60 yd behind... the lock 40 yd from it but between them: go;
        the lock on the far side (80 yd from it): stay."""
        got = self.run_rounds(self.sim(healer=(60, 0, 0)), 7, [mob("A", (20, 0, 0), "Owenfrost")])
        self.assertEqual(got[-1], ("other_wait", "attack"))
        got = self.run_rounds(self.sim(healer=(60, 0, 0)), 7, [mob("A", (-20, 0, 0), "Owenfrost")])
        self.assertEqual(got[-1], ("healer_far", None))

    def near_scene(self, near_on):
        """A locked 40 yd off on Owenfrost (55 yd from Owenheal), held by healer_far; then B hits the tank at 3 yd."""
        s = self.sim(healer=(-15, 5, 0))
        if near_on:
            s.settings["near_mob_over_far_lock"] = True
        a = mob("A", (40, 0, 0), "Owenfrost")
        self.run_rounds(s, 4, [a])
        self.assertEqual(s.lock(), "A")
        return s, a

    def test_near_mob_off_a_mob_hitting_the_tank_waits_behind_the_far_lock(self):
        """The known flaw of the heal reach (follow-up review item 2) while the switch is off."""
        s, a = self.near_scene(False)
        got = self.run_rounds(s, 3, [a, mob("B", (3, 0, 0), "Owentank")])
        self.assertEqual(got, [("healer_far", None)] * 3)
        self.assertEqual(s.lock(), "A")

    def test_near_mob_on_the_mob_hitting_the_tank_becomes_the_lock(self):
        s, a = self.near_scene(True)
        b = mob("B", (3, 0, 0), "Owentank")
        s.fight([a, b])
        d = s.round()
        self.assertEqual((self.case(d), act(d).get("do"), act(d).get("target")), ("near_mob", "attack", "B"))
        self.assertEqual((s.lock(), s.ended()[-1], s.guard.memory.get("kills")), ("B", "near_mob", None),
                         "no kill: next_in_fight stays off")
        self.assertEqual(s.marks().get("focus"), {"B": s.now[0] - 1.0 + tank.FOCUS_S})
        s.fight([a, b])
        self.assertNotEqual(self.case(s.round()), "near_mob", "B in reach now: the usual rules")

    def test_near_mob_picks_the_one_hitting_the_tank_and_works_with_the_second_action(self):
        """Review-tank-switches item 6: C 2 yd off on Owenlight, B 4 yd off on the tank: B; the second action on (as
        decide/config.json has it): still one switch, one attack."""
        s, a = self.near_scene(True)
        s.settings["second_action"] = True
        d = None
        s.fight([a, mob("C", (2, 0, 0), "Owenlight"), mob("B", (4, 0, 0), "Owentank")])
        d = s.round()
        self.assertEqual((self.case(d), act(d).get("target"), s.lock()), ("near_mob", "B", "B"))
        self.assertEqual(s.ended().count("near_mob"), 1)

    def test_near_mob_alone_without_heal_reach_does_nothing(self):
        s = self.sim(healer=(-15, 5, 0), reach=False)
        s.settings["near_mob_over_far_lock"] = True
        a = mob("A", (40, 0, 0), "Owenfrost")
        self.run_rounds(s, 2, [a])
        got = self.run_rounds(s, 5, [a, mob("B", (3, 0, 0), "Owentank")])
        self.assertNotIn("near_mob", [g[0] for g in got])
        self.assertNotIn("healer_far", [g[0] for g in got])

    def test_heal_reach_turned_off_mid_fight_leaves_no_stale_order(self):
        """Review-tank-switches item 1."""
        s = self.sim(healer=(-15, 5, 0))
        s.guard.memory.update(attacking="A", attack_stale="A")
        s.settings = {}
        s.fight([mob("A", (40, 0, 0), "Owenfrost")])
        d = s.round()
        self.assertNotIn("attack_stale", s.guard.memory)
        self.assertEqual((d["by"], act(d).get("do")), ("Owentank/C_fight/attack", "attack"), "the old chase at once")

    def test_a_stale_order_s_mob_in_melee_reach_keeps_the_first_lock(self):
        """Review-tank-healer-reach-final item 2: A (stale order) hits the tank 3 yd off, B 9 yd off on Owenfrost has
        less hp: A stays the first lock and is attacked at once."""
        s = self.sim(healer=(-15, 5, 0))
        s.guard.memory.update(attacking="A", attack_stale="A")
        s.fight([mob("A", (3, 0, 0), "Owentank"), mob("B", (9, 0, 0), "Owenfrost", hp=20)])
        d = s.round()
        self.assertEqual((s.lock(), act(d).get("do"), act(d).get("target")), ("A", "attack", "A"))

    def test_owenheal_reads_timing_out_still_reach_the_10_s(self):
        """Review-tank-healer-reach-final item 1: a read that times out makes the collector rounds 2.75 / 0.55 s apart:
        the unread count runs on and the tank goes after about 10 s."""
        s = self.sim()
        got = []
        for k in range(14):
            s.fight([mob("A", (18, 0, 0), "Owenfrost")])
            s.party["Owenheal"]["ok"] = False
            got.append(self.case(s.round(dt=2.75 if k % 2 == 0 else 0.55)))
        self.assertIn("other_wait", got[6:], got)

    def test_near_mob_on_not_a_sheep_nor_without_the_reach_hold(self):
        s, a = self.near_scene(True)
        b = mob("B", (3, 0, 0), "Owentank")
        s.mark("Owenfrost", "sheep", "B", 20)
        self.assertEqual(self.run_rounds(s, 2, [a, b]), [("healer_far", None)] * 2)
        s, a = self.near_scene(True)
        self.assertEqual(self.run_rounds(s, 2, [a, mob("B", (9, 0, 0), "Owentank")]), [("healer_far", None)] * 2,
                         "9 yd off: out of melee reach, no swap")
        s = self.sim(healer=(30, 0, 0))                                 # A 10 yd from Owenheal: no hold, no swap
        s.settings["near_mob_over_far_lock"] = True
        a = mob("A", (40, 0, 0), "Owenfrost")
        self.run_rounds(s, 4, [a])
        got = self.run_rounds(s, 1, [a, mob("B", (3, 0, 0), "Owentank")])
        self.assertNotEqual(got[0][0], "near_mob")

    # ---- the order ----
    def test_the_table_order(self):
        self.assertEqual([row[0] for row in tank.FAR_LOCK],
                         ["outranked", "outranked_blocked", "sheep_only", "sheep_blocked", "instance_on_member",
                          "hidden_on_member", "in_instance", "unseen", "next_in_fight", "coming", "on_healer",
                          "near_mob", "healer_far", "other_wait"])
        far = next(n for n in tank.TREE.children[-1].children if n.name == "far_lock")
        self.assertEqual([r.name for r in far.children], [row[0] for row in tank.FAR_LOCK], "the tree is the table")
        self.assertLessEqual({row[2] for row in tank.FAR_LOCK},
                             {tank.hold, tank.hold_restart_wait, tank.hold_count_wait, tank.go, tank.wait_then_go,
                              tank.take_near, tank.go_outranked, tank.release_outranked, tank.go_unseen,
                              tank.wait_unseen, tank.go_sheep},
                             "every then gives HOLD or an action, never None (a None would fall through)")


class Stockade20261208(unittest.TestCase):
    """The wipe in the Stockade (map 34) on 2026-12-08, rebuilt from logs/decide_Owentank.jsonl, decide_Owenheal.jsonl
    (spot lines: the healer's place and its distance from the tank), common.jsonl (ranks, levels). The mob list of
    those rounds was not kept: whether a not-started mob stood near is not known (the tank's AoE casts at 13:58:12 /
    14:00:17 and the healer's spot picks suggest none near); this scene has none. The tank stood at
    about (137.5, -70.0). 13:58:36 its lock, a Defias Insurgent 1 yd away, died (the cast on it answered "invalid
    target"); the other Insurgent (elite 26) and Kam Deepfury (elite 27) were on Owenheal 15-21 yd away, the healer
    walking to a safe spot every 2-4 s, the Defias Convict (elite 25) on Owenfrost. The next lock was the nearest (none
    within 10 yd), out of reach: Owentank/C_fight/far_lock/in_instance from 13:58:38.6 to 14:00:15.8, 97 s without an
    order, while the healer (13:59:36), the paladin, the mage and the rogue died. G2 (live, the user's scorecard
    decision) sends the attack on it 2 s after it became the lock."""

    TANK = (137.5, -70.0)
    # Owenheal from 13:58:36, a round a second (the spot lines: 13:58:36 at (121.7, -65.2) walking to (116.9, -76.7),
    # 13:58:40 at (117.4, -75.4) walking to (127.4, -51.7), 13:58:52 at (126.3, -54.3))
    HEALER = [(121.7, -65.2), (120.1, -69.0), (118.5, -72.9), (117.4, -75.4), (117.4, -75.4), (118.9, -71.8),
              (120.4, -68.2), (121.9, -64.6), (123.4, -61.0), (124.9, -57.4), (126.3, -54.3), (126.3, -54.3),
              (126.3, -54.3), (126.3, -54.3), (126.3, -54.3), (126.3, -54.3), (126.8, -51.0), (127.4, -48.0),
              (128.0, -45.5), (128.7, -43.3)]

    def rel(self, p, dx=0.0, dy=0.0):
        return (round(p[0] - self.TANK[0] + dx, 1), round(p[1] - self.TANK[1] + dy, 1), 0.0)

    @staticmethod
    def elite(mid, name, level, pos, attacking, hp=100):
        x = mob(mid, pos, attacking, hp=hp)
        x.update(name=name, level=level, rank="elite")
        return x

    def mobs(self, i):
        """Round i: the mobs on the healer chase it a round behind; the Convict stays on the mage."""
        h = self.HEALER[max(0, i - 1)]
        out = [self.elite("766", "Defias Insurgent", 26, self.rel(h, 1.5, 1.0), "Owenheal"),
               self.elite("922", "Kam Deepfury", 27, self.rel(h), "Owenheal"),
               self.elite("906", "Defias Convict", 25, self.rel((118.0, -80.0)), "Owenfrost")]
        if i == 0:   # the lock, 1 yd from the tank, low: gone from the record the next round (dead)
            out.append(self.elite("761", "Defias Insurgent", 26, self.rel((138.6, -69.9)), "Owentank", hp=5))
        return out

    def replay(self, rounds=20):
        s = Sim()
        s.map_ = 34
        s.set("Owenfrost", pos=self.rel((117.0, -81.0)), combat=True)
        s.guard.memory.update(attacking="761", attack_t=s.now[0] - 10)   # swinging at it for a while
        got = []
        for i in range(rounds):
            s.set("Owenheal", pos=self.rel(self.HEALER[i]), combat=True)
            s.fight(self.mobs(i))
            d = s.round()
            got.append((d["by"].split("/", 2)[-1], act(d).get("do"), act(d).get("target")))
            self.assertFalse([c for c in s.sent if c[0] == "move_to"], "never a move_to")
            if i == 1:
                self.assertEqual((s.ended()[-1], s.guard.memory.get("kills"), s.lock()), ("dead", 1, "766"),
                                 "the Insurgent died next to the tank; the next lock is the nearest, on the healer")
        return got

    def test_with_g2_the_lock_on_the_healer_is_attacked_within_2_s(self):
        got = self.replay()
        self.assertEqual(got[1:4], [("far_lock/in_instance", None, None), ("far_lock/in_instance", None, None),
                                    ("far_lock/instance_on_member", "attack", "766")],
                         "locked 13:58:37, first watched 2 s, not coming (the healer walks away): attack at 13:58:39")
        self.assertFalse([g for g in got[4:] if g[0].startswith("far_lock")], "on it: the server walks the tank")

    def test_without_g2_it_holds_as_it_did_live(self):
        far = next(n for n in tank.TREE.children[-1].children if n.name == "far_lock")
        with mock.patch.object(far, "children", [r for r in far.children if r.name != "instance_on_member"]):
            got = self.replay()
        self.assertEqual(got[1:], [("far_lock/in_instance", None, None)] * 19, "main a3e1ea6: 97 s without an order")


class Marks(unittest.TestCase):
    def test_focus_mark_on_the_lock_while_engaged_gone_with_it(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank")])
        s.round()
        self.assertEqual(s.marks().get("focus"), {"A": 1004.0})
        s.round()
        self.assertEqual(s.marks().get("focus"), {"A": 1005.0}, "refreshed every round")
        s.mobs = []
        s.round()                                                       # A died next to the tank
        self.assertIsNone(s.marks().get("focus"))

    def test_stop_attack_on_a_mob_that_became_a_sheep(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (3, 1, 0), "Owenheal")])
        self.assertEqual(act(s.round()), {"do": "attack", "target": "A",
                                          "why": "lock Mob A 2 yd (quickest kill of 2: 100 % normal)"})
        s.mark("Owenblade", "gouge", "A", 4)
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"], s.lock(), s.ended()[-1]),
                         (P + "drop_sheep", "stop_attack", "C", "controlled"))
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"], act(d)["target"]), (P + "attack", "attack", "C"),
                         "the new lock, on Owenheal: attack it first")
        d = s.round()
        self.assertEqual((d["by"], act(d)["target"]), (P + "taunt", "C"), "then taunt it off Owenheal")

    def test_a_sheep_in_its_last_2_s_is_a_mob_again(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (3, 1, 0), "Owenlight")])
        s.round()
        s.mark("Owenfrost", "sheep", "A", 1.5)
        d = s.round()
        self.assertNotEqual(d["by"], P + "drop_sheep")
        self.assertEqual(s.lock(), "A")

    def test_a_gouge_is_kept_off_to_its_end(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (3, 1, 0), "Owenlight")])
        s.round()
        s.mark("Owenblade", "gouge", "A", 1.5)                          # issue 12: only a sheep re-engages early
        d = s.round()
        self.assertEqual((d["by"], s.lock()), (P + "drop_sheep", "C"))

    def test_a_mob_read_with_hp_0_is_alive_one_the_server_called_dead_is_never_attacked(self):
        """Supervisor msg_a988fd77cfd8 F1: the record lists no corpses, so 0 % is a living mob with less than 1 % left
        (Gnomeregan 2026-12-11 03:55: a 0 % Caverndeep Burrower hit the tank ~95 s while it stood in no_target). It
        is locked and attacked the same round, and as the quickest kill it goes before a full-hp one."""
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank", hp=0), mob("C", (3, 1, 0), "Owenlight")])
        d = s.round()
        self.assertEqual((s.lock(), d["by"], act(d).get("do"), act(d).get("target")), ("A", P + "attack", "attack", "A"),
                         "hp 0: alive, the lock")
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("C", (3, 1, 0), "Owenlight")])
        s.game.fail["attack"] = "ERR target is already dead"
        self.assertEqual(act(s.round())["target"], "A")
        s.game.fail.clear()
        d = s.round()                                                   # the server said dead: the lock moves on
        self.assertEqual((s.lock(), act(d).get("target"), s.ended()[-1]), ("C", "C", "dead"))


def hidden(s, who, mid, pos=None, distance=2.0, level=24, name="Wall Mob"):
    """An attacker only `who`'s own status lists (collector/record.py attackers_of: seen false, nobody's look shows it,
    the status's position when it gave one)."""
    s.party[who]["attackers"] = s.party[who]["attackers"] + [
        {"id": mid, "name": name, "level": level, "pos": [float(v) for v in pos] if pos else None,
         "distance": distance, "seen": False}]
    s.party[who]["attacked"] = True


class StatusOnly(unittest.TestCase):
    """Supervisor msg_a988fd77cfd8 F3: an attacker only a member's status lists (no look shows it, e.g. behind a wall)
    was never a lock candidate (rule 1 read only the record's mobs): with nothing else fighting the party it is the
    lock now; with a position it goes through the rules like any lock, without one it is attacked by id."""

    def test_with_a_position_it_is_locked_attacked_and_taunted_off_the_healer(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(3, 0, 0))
        d = s.round()
        self.assertEqual((s.lock(), d["by"], act(d)), ("W", P + "attack", {
            "do": "attack", "target": "W", "why": "lock Wall Mob 3 yd (only Owenheal's status lists it, 3 yd)"}))
        self.assertTrue(s.guard.memory["lock"]["status_only"])
        self.assertEqual(s.marks().get("focus"), {"W": 1004.0}, "the focus mark: the mage does not sheep it")
        d = s.round()
        self.assertEqual((d["by"], act(d).get("spell"), act(d).get("target")), (P + "taunt", TAUNT, "W"),
                         "on the healer: taunted off after the attack, as any lock")

    def test_with_a_position_far_off_the_far_lock_rows_as_for_any_lock(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(20, 0, 0))
        got = [(d["by"], act(d).get("do")) for d in (s.round(), s.round(), s.round())]
        self.assertEqual(got, [(P + "far_lock/coming", None), (P + "far_lock/coming", None),
                               (P + "far_lock/on_healer", "attack")], "watched 2 s, then to the healer's attacker")

    # ---- review-guard-hp0-20261211 item 2 (Supervisor msg_172a340b7198 2): the far-lock rules with the status's
    # distance from the member it attacks; instances: by id only within 8 yd of that member; continents: 30 yd, 4 s
    def far_rounds(self, map_, n, distance, pos=None, refuse=False, who="Owenheal", setup=None):
        """n rounds of a lock only `who`'s status lists (status distance `distance`, position `pos`) -> the Sim and
        [(node below C_fight, action do)]; never a move_to."""
        s = Sim()
        s.map_ = map_
        s.set("Owentank", combat=True)
        hidden(s, who, "W", pos=pos, distance=distance)
        if setup:
            setup(s)
        if refuse:
            s.game.fail["attack"] = "ERR target not in line of sight"
        got = []
        for _ in range(n):
            d = s.round()
            got.append((d["by"].replace(P, ""), act(d).get("do")))
        self.assertFalse([c for c in s.game.acts() if c[0] in ("move_to", "move")], "never a walk to a guessed point")
        return s, got

    def test_instance_within_8_yd_of_its_member_attacked_by_id_at_once(self):
        for dist_ in (2.0, 8.0):
            s, got = self.far_rounds(33, 6, dist_, refuse=True)
            self.assertEqual(got, [("far_lock/hidden_on_member", "attack")] + [("far_lock/hidden_on_member", None)] * 3
                             + [("far_lock/hidden_on_member", "attack"), ("far_lock/hidden_on_member", None)],
                             f"{dist_} yd: refused for sight, again 4 s later, HOLD between")
            s.game.fail.clear()
            s.now[0] += 3.0
            d = s.round()                                               # accepted now
            self.assertEqual((d["by"], act(d).get("do"), act(d).get("target")),
                             (P + "far_lock/hidden_on_member", "attack", "W"))
            self.assertEqual(act(d)["why"], f"Wall Mob {dist_:.0f} yd from Owenheal: only its status lists it "
                                            "(no position), attack, the server walks in")
            for _ in range(3):
                d = s.round()
                self.assertEqual((d["by"], d["action"]), (P + "chase", None), "on it: the server chases, no taunt")
            d = s.round()
            self.assertEqual((d["by"], act(d).get("do")), (P + "attack", "attack"), "the 4 s refresh of the chase")
            self.assertFalse([c for c in s.game.acts() if c[0] in ("move_to", "move")])
            self.assertEqual(s.lock(), "W")

    def test_instance_with_a_position_by_the_status_distance_never_g2(self):
        s = Sim()
        s.map_ = 33
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(20, 0, 0), distance=2.0)
        d = s.round()
        self.assertEqual((d["by"], act(d).get("do"), act(d).get("why")),
                         (P + "far_lock/hidden_on_member", "attack",
                          "Wall Mob 2 yd from Owenheal: only its status lists it (20 yd off), attack, the server walks in"),
                         "2 yd from Owenheal by its status: at once")
        s, got = self.far_rounds(33, 6, 12.0, pos=(20, 0, 0))
        self.assertEqual(got, [("far_lock/in_instance", None)] * 6,
                         "12 yd from its member: wait for it to come, G2 does not walk up after 2 s (probe P1b)")

    def test_instance_farther_than_8_yd_or_no_distance_waits_for_it(self):
        for dist_ in (9.0, 30.0, None, True, -1.0):                     # True, -1: not a distance
            s, got = self.far_rounds(33, 8, dist_)
            self.assertEqual(got, [("far_lock/in_instance", None)] * 8, f"{dist_}: no attack, no walk")

    def test_instance_within_8_yd_but_the_walk_there_pulls_a_mob(self):
        idle = mob("I", (-25, 5, 0))                                    # hostile, not started, 10 yd from Owenheal
        s, got = self.far_rounds(33, 6, 2.0, setup=lambda s: setattr(s, "mobs", [idle]))
        self.assertEqual(got, [("far_lock/in_instance", None)] * 6, "G2's walk check on its member's spot")
        s, got = self.far_rounds(33, 2, 2.0, setup=lambda s: s.party["Owenheal"].update(pos=None))
        self.assertEqual(got, [("far_lock/in_instance", None)] * 2, "its member's spot not read: no walk")

    def test_continent_within_30_yd_after_4_s_then_by_id(self):
        for dist_ in (2.0, 30.0):                                       # on Owenheal: still the 4 s (no on_healer)
            s, got = self.far_rounds(0, 10, dist_, refuse=True)
            self.assertEqual(got, [("far_lock/unseen", None)] * 4 + [("far_lock/unseen", "attack")]
                             + [("far_lock/unseen", None)] * 3 + [("far_lock/unseen", "attack"),
                                                                  ("far_lock/unseen", None)],
                             f"{dist_} yd: 4 s, then by id, refused: again every 4 s")
            self.assertEqual(s.lock(), "W")

    def test_continent_farther_than_30_yd_or_no_distance_waits(self):
        for dist_ in (31.0, None):
            s, got = self.far_rounds(0, 8, dist_)
            self.assertEqual(got, [("far_lock/unseen", None)] * 8, f"{dist_}: no attack, no walk")

    def test_continent_the_4_s_start_again_once_it_is_within_30_yd(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", distance=10.0)
        got = []
        for i in range(11):
            if i in (2, 5):                                             # 35 yd for 3 rounds, then 10 yd again
                s.party["Owenheal"]["attackers"][0]["distance"] = 35.0 if i == 2 else 10.0
            d = s.round()
            got.append(act(d).get("do"))
        self.assertEqual(got, [None] * 9 + ["attack", None], "within 30 yd again: the 4 s from that round")

    def test_continent_with_a_position_the_far_lock_rows_as_for_any_lock(self):
        s, got = self.far_rounds(0, 3, 40.0, pos=(20, 0, 0))
        self.assertEqual(got, [("far_lock/coming", None), ("far_lock/coming", None), ("far_lock/on_healer", "attack")],
                         "a position: coming, on_healer, as any lock (the status distance is not read)")

    # ---- review-guard-hp0-20261211 detail 4: no "inf yd" in a why ----
    def test_a_lock_without_a_position_never_reads_inf_yd(self):
        for map_ in (33, 0):                                            # hidden_on_member / unseen, then the chase
            s, _ = self.far_rounds(map_, 5, 2.0)
            whys = []
            for _ in range(5):
                d = s.round()
                whys.append(act(d).get("why"))
            self.assertIn("chase Wall Mob no position: attack again", whys, f"map {map_}: the 4 s chase refresh")
            log = (s.tmp / "logs" / "decide_Owentank.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("inf yd", log, f"map {map_}")
        self.assertEqual((tank.yd_text(12.4), tank.yd_text(4.26, ".1f"), tank.yd_text(float("inf"))),
                         ("12 yd", "4.3 yd", "no position"))

    # ---- review-guard-hp0-20261211 low 1: a status older than the kill does not lock the corpse again ----
    def kill_then_listed(self, who, age0):
        """Lock A 2 yd from the tank, on `who`; then A dies (gone from the record next to the tank) while `who`'s
        status, read age0 s before that round (None: unknown), still lists it (seen false). -> the Sim."""
        s = Sim()
        s.fight([mob("A", (2, 0, 0), who)])
        s.round()
        self.assertEqual(s.lock(), "A")
        s.mobs = []
        hidden(s, who, "A", pos=(2, 0, 0), name="Mob A")
        s.party[who]["status_age_s"] = age0
        return s

    def test_a_status_read_before_the_kill_does_not_lock_the_corpse_again(self):
        for who in ("Owentank", "Owenheal"):                            # probes P3 / P3b
            for age0 in (1.5, 0.0):                                     # read a round before / in the death round
                s = self.kill_then_listed(who, age0)
                d = s.round()
                self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills"), d["by"]),
                                 (None, ["dead"], 1, P + "no_target"), f"{who} {age0}")
                s.party[who]["status_age_s"] = age0 + 1.0               # the same status, a round older
                d = s.round()
                self.assertEqual((s.lock(), d["by"], d["action"]), (None, P + "no_target", None), f"{who} {age0}")
                s.party[who]["status_age_s"] = 0.2                      # read after the kill: alive (behind a wall)
                s.round()
                self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills")), ("A", ["dead"], 1),
                                 f"{who} {age0}: a status read after the death round counts")

    def test_a_status_of_unknown_age_counts_3_s_after_the_kill(self):
        s = self.kill_then_listed("Owentank", None)
        got = []
        for _ in range(4):
            s.round()
            got.append(s.lock())
        self.assertEqual(got, [None, None, None, "A"], "for STATUS_LAG_S after the kill it is left out")

    def test_two_kills_in_a_row_neither_corpse_locked_again(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (3, 0, 0), "Owentank")])
        s.round()
        first = s.lock()
        s.mobs = [y for y in s.mobs if y["id"] != first]                 # the first one dies
        s.round()
        second = s.lock()
        self.assertEqual(({first, second}, s.ended()), ({"A", "B"}, ["dead"]))
        s.mobs = []                                                     # the second one dies a round later
        for mid in (first, second):
            hidden(s, "Owentank", mid, pos=(2, 0, 0), name="Mob " + mid)
        s.party["Owentank"]["status_age_s"] = 2.5                       # read before both deaths
        d = s.round()
        self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills"), d["by"]),
                         (None, ["dead", "dead"], 2, P + "no_target"))

    def test_a_lock_gone_out_of_view_is_taken_back_from_a_status(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenheal")])
        s.round()
        self.assertEqual(s.lock(), "A")
        s.mobs = []                                                     # behind a wall 20 yd off: no death sign
        hidden(s, "Owenheal", "A", pos=(20, 0, 0), name="Mob A")
        s.party["Owenheal"]["status_age_s"] = 1.5
        for _ in range(3):
            d = s.round()
            self.assertEqual(d["by"], P + "lock_out_of_view")
        s.round()
        self.assertEqual((s.lock(), s.ended()), ("A", ["gone"]), "no kill: a status lists it, it is the lock again")

    def test_a_mob_the_record_lists_goes_first(self):
        s = Sim()
        s.fight([mob("A", (8, 0, 0), "Owenfrost")])
        hidden(s, "Owenheal", "W", pos=(3, 0, 0))
        s.round()
        self.assertEqual(s.lock(), "A")

    def test_kept_while_a_status_lists_it_a_look_showing_it_makes_it_a_plain_lock(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(3, 0, 0))
        s.round()
        for _ in range(4):                                              # no mob of the record fights: kept
            s.round()
            self.assertEqual((s.lock(), s.ended()), ("W", []))
        s.mobs = [dict(mob("W", (3, 0, 0), "Owenheal"), name="Wall Mob")]
        s.party["Owenheal"]["attackers"] = [{"id": "W", "name": "Wall Mob", "seen": True}]
        s.round()
        self.assertEqual((s.lock(), s.ended()), ("W", []))
        self.assertNotIn("status_only", s.guard.memory["lock"])

    # ---- review-guard-hp0-20261211 item 1: the hidden lock gives way to a mob of the record at once ----
    def same_as_never_hidden(self, map_, pos, refuse):
        """The reviewer's offline cases P1 / P1b: W only Owenheal's status lists (pos None, or a position 20 yd off),
        from the third round A hits the tank from 2 yd. -> (rounds with W, rounds of a party where W never was), each
        round's (node, action) from A's first round on, and the Sim with W."""
        runs = []
        for with_w in (True, False):
            s = Sim()
            s.map_ = map_
            s.set("Owentank", combat=True)
            if with_w:
                hidden(s, "Owenheal", "W", pos=pos)
            if refuse:
                s.game.fail["attack"] = "ERR target not in line of sight"
            got = []
            for i in range(9):
                if i == 2:
                    s.mobs = [mob("A", (2, 0, 0), "Owentank")]
                d = s.round()
                if i >= 2:
                    got.append((d["by"], d["action"]))
            runs.append((got, s))
        return runs[0][0], runs[1][0], runs[0][1]

    def test_without_a_position_a_record_mob_on_the_tank_is_locked_the_same_round(self):
        for map_ in (33, 0):                                            # an instance, a continent: the same
            got, base, s = self.same_as_never_hidden(map_, None, refuse=True)
            self.assertEqual(got[0][0], P + "attack", f"map {map_}")
            self.assertEqual((got[0][1]["do"], got[0][1]["target"]), ("attack", "A"), f"map {map_}: A at once")
            self.assertEqual(got, base, f"map {map_}: from A's first round as if W had never been locked")
            self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills")), ("A", ["hidden_yield"], None),
                             f"map {map_}: W ended, no kill")

    def test_with_a_position_a_record_mob_on_the_tank_is_locked_the_same_round(self):
        got, base, s = self.same_as_never_hidden(33, (20, 0, 0), refuse=False)
        self.assertEqual((got[0][0], got[0][1]["do"], got[0][1]["target"]), (P + "attack", "attack", "A"))
        self.assertEqual(got, base, "as if W had never been locked")
        self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills")), ("A", ["hidden_yield"], None))

    def test_out_of_every_status_too_it_gives_way_at_once(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(30, 0, 0))
        s.round()
        self.assertEqual(s.lock(), "W")
        s.party["Owenheal"]["attackers"] = []                           # gone from the status: kept 3 s alone ...
        s.mobs = [mob("A", (2, 0, 0), "Owentank")]                      # ... but a mob of the record fights
        d = s.round()
        self.assertEqual((s.lock(), s.ended(), d["by"], act(d).get("target")),
                         ("A", ["hidden_yield"], P + "attack", "A"), "no LOCK_GONE_S wait")

    def test_a_record_mob_the_tank_already_attacks_is_its_first_lock(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(30, 0, 0))
        s.round()
        s.guard.memory["attacking"] = "A"                               # its auto-attack is on A (an earlier order)
        s.mobs = [mob("A", (8, 0, 0), "Owenfrost"), mob("B", (3, 0, 0), "Owenlight", hp=50)]
        s.round()
        self.assertEqual((s.lock(), s.ended()), ("A", ["hidden_yield"]),
                         "as with no lock before: the one it attacks, not pick_lock's quicker kill B")

    def test_an_asleep_record_mob_does_not_end_it(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(30, 0, 0))
        s.round()
        s.mark("Owenfrost", "sheep", "A", 20)
        s.mobs = [mob("A", (2, 0, 0), "Owentank")]
        for _ in range(3):
            s.round()
            self.assertEqual((s.lock(), s.ended()), ("W", []), "a sheep is no lock: W stays the last resort")

    def test_the_record_mob_dead_the_hidden_one_is_locked_again(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(30, 0, 0))
        s.round()
        s.mobs = [mob("A", (2, 0, 0), "Owentank")]
        s.round()
        self.assertEqual(s.lock(), "A")
        s.mobs = []                                                     # A died next to the tank
        s.round()
        self.assertEqual((s.lock(), s.ended(), s.guard.memory.get("kills")), ("W", ["hidden_yield", "dead"], 1))

    def test_gone_from_every_status_after_3_s(self):
        s = Sim()
        s.set("Owentank", combat=True)                                  # its own combat keeps the fight on
        hidden(s, "Owenheal", "W", pos=(30, 0, 0))
        s.round()
        self.assertEqual(s.lock(), "W")
        s.party["Owenheal"]["attackers"] = []
        s.party["Owenheal"]["attacked"] = False
        for _ in range(3):                                              # 1001 .. 1003: < 3 s
            d = s.round()
            self.assertEqual((s.lock(), d["by"]), ("W", P + "lock_out_of_view"))
        s.round()
        self.assertEqual((s.lock(), s.ended()), (None, ["gone"]))

    def test_the_server_calls_it_dead_the_lock_ends_dead(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=None)
        s.round()
        self.assertEqual(s.lock(), "W")
        s.game.fail["attack"] = "ERR target is already dead"
        s.now[0] += 4.0
        s.round()                                                       # after the 4 s wait (unseen): refused, dead
        s.game.fail.clear()
        d = s.round()
        self.assertEqual((s.lock(), s.ended(), d["by"]), (None, ["dead"], P + "no_target"))
        self.assertEqual(s.guard.memory.get("kills"), 1)

    def test_the_one_it_attacks_first_else_the_nearest(self):
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W1", pos=(8, 0, 0))
        hidden(s, "Owenfrost", "W2", pos=(3, 0, 0))
        hidden(s, "Owenlight", "W3", pos=None)
        s.round()
        self.assertEqual(s.lock(), "W2", "the nearest with a position")
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W1", pos=(8, 0, 0))
        hidden(s, "Owenfrost", "W2", pos=(3, 0, 0))
        s.guard.memory["attacking"] = "W1"
        s.round()
        self.assertEqual(s.lock(), "W1", "the one it already attacks")

    def test_not_from_a_member_dead_or_away_nor_one_the_server_called_dead(self):
        s = Sim()
        s.set("Owentank", combat=True)
        s.party["Owenheal"]["attackers"] = [{"id": "F", "name": "Far", "level": 24, "pos": [3.0, 0.0, 0.0],
                                             "distance": 2.0, "seen": True}]   # seen, but not in the record's mobs
        s.party["Owenheal"]["attacked"] = True
        s.round()
        self.assertIsNone(s.lock(), "an attacker somebody's look shows is the record's, not a status-only one")
        s = Sim()
        s.set("Owentank", combat=True)
        s.set("Owenheal", alive=False, hp=0)
        hidden(s, "Owenheal", "W", pos=(3, 0, 0))
        s.round()
        self.assertIsNone(s.lock(), "a dead member's attackers")
        s = Sim()
        s.set("Owentank", combat=True)
        s.set("Owenheal", pos=(500, 0, 0))                              # 500 yd off: away (context.AREA_YD)
        hidden(s, "Owenheal", "W", pos=(501, 0, 0))
        s.round()
        self.assertIsNone(s.lock(), "an away member's attackers")
        s = Sim()
        s.set("Owentank", combat=True)
        hidden(s, "Owenheal", "W", pos=(3, 0, 0))
        s.guard.memory["dead"] = {"W": s.now[0] - 1.0}
        s.round()
        self.assertIsNone(s.lock(), "the server called it dead")


class SheepNoTarget(unittest.TestCase):
    """Commander 2026-12-13 msg_0efb8c86afe9: a sheep whose record target is nobody (01:47:25, a Witch Doctor sheeped
    before it had a target) is a sheep left as well: nothing else fighting the party -> the tank opens on it, also once
    the fight sign is gone (its own fight goes on: flags sheep_fight); another mob fighting the party -> not."""

    def sim(self, combat=True, sheep_at=(3, 1, 0), others=()):
        s = Sim()
        s.mobs = [mob("B", sheep_at)] + list(others)          # no target, no attacking
        if combat:
            s.set("Owentank", combat=True)
        s.mark("Owenfrost", "sheep", "B", 20)
        return s

    def test_in_the_fight_opened_on(self):
        s = self.sim()
        d = s.round()
        self.assertEqual((s.lock(), d["by"], act(d).get("do"), act(d).get("target")), ("B", P + "sheep_only", "attack", "B"))

    def test_out_of_the_fight_the_tank_still_opens_on_it(self):
        s = self.sim(combat=False)
        d = s.round()
        self.assertEqual((s.lock(), d["by"], act(d).get("do"), act(d).get("target")), ("B", P + "sheep_only", "attack", "B"))
        self.assertIn("only sheep left", act(d)["why"])

    def test_far_one_out_of_the_fight_stepped_out_to(self):
        s = self.sim(combat=False, sheep_at=(20, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d).get("do"), act(d).get("target")), (P + "far_lock/sheep_only", "attack", "B"))
        for _ in range(8):                      # past LOCK_IDLE_S, farther than LOCK_EVADE_YD
            s.round()
        self.assertEqual(s.lock(), "B", "a sheep without a target is no 'not_fighting' lock")
        self.assertNotIn("not_fighting", s.ended())

    def test_another_mob_on_the_party_first(self):
        s = self.sim(others=[mob("A", (2, 0, 0), "Owentank")])
        s.round()
        self.assertEqual(s.lock(), "A")

    def test_an_idle_mob_beside_it_waits(self):
        s = self.sim(combat=False, others=[mob("C", (6, 1, 0))])   # opening on B would pull C (walk_clear)
        d = s.round()
        self.assertEqual((s.lock(), d["by"]), (None, "Owentank/B_out_of_combat"))

    def test_no_sheep_out_of_the_fight_as_before(self):
        s = Sim()
        s.mobs = [mob("C", (30, 0, 0))]
        d = s.round()
        self.assertEqual((s.lock(), d["by"]), (None, "Owentank/B_out_of_combat"))


class SheepOnly(unittest.TestCase):
    """Supervisor msg_b282b61c5973 G1 (the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的时候，不能向下一个
    目标移动，要把变羊后的怪物也击杀"): every mob fighting the party is a sheep, no gouge out, no other mob that may be hit:
    the tank opens on the sheep at once (before: no_target until its last SHEEP_REENGAGE_S), only where the walk pulls
    nobody new (walk_clear, PICK_IDLE_YD), in an instance too. Two sheep: the nearest (then the lowest id), the other
    stays asleep. Opened on (attack accepted, in melee reach): the woken mark, read_all leaves it out of "sheep"."""

    def only(self, sheep=(("B", (3, 1, 0)),), left_s=20, map_=0, others=(), first=(2, 0, 0)):
        """A first lock A on the tank, killed next to it; `sheep` (id, pos) asleep on Owenfrost, `others` (more mobs)
        in the fight -> the Sim after the round A died in (that round's decision as s.d)."""
        s = Sim()
        s.map_ = map_
        s.fight([mob("A", first, "Owentank")] + [mob(k, p, "Owenfrost") for k, p in sheep] + list(others))
        s.round()
        self.assertEqual(s.lock(), "A")
        marks.write("Owenfrost", {"sheep": {k: s.now[0] + left_s for k, _ in sheep}}, s.now[0], s.guard.marks_dir)
        s.mobs = [mob(k, p, "Owenfrost") for k, p in sheep] + list(others)
        s.d = s.round()
        return s

    def test_one_sheep_in_reach_is_opened_on_at_once(self):
        s = self.only()
        self.assertEqual((s.lock(), s.ended(), s.d["by"], act(s.d).get("do"), act(s.d).get("target")),
                         ("B", ["dead"], P + "sheep_only", "attack", "B"))
        self.assertEqual(act(s.d)["why"], "open on Mob B 3 yd (only sheep left: its sheep 20 s more)")
        self.assertTrue(s.guard.memory["lock"]["sheep_only"])

    def test_one_sheep_far_off_open_world_and_instance_go_at_once(self):
        for map_ in (0, 34):
            s = self.only(sheep=(("B", (20, 0, 0)),), map_=map_)
            self.assertEqual((s.lock(), s.d["by"], act(s.d).get("do"), act(s.d).get("target")),
                             ("B", P + "far_lock/sheep_only", "attack", "B"), map_)
            self.assertEqual(act(s.d)["why"], "step out to Mob B 20 yd (only sheep left: its sheep 20 s more)")
            self.assertFalse([c for c in s.sent if c[0] == "move_to"], "the server walks the tank: no move_to")

    def test_opened_on_the_woken_mark_and_the_sheep_mark_left_out(self):
        s = self.only()
        d = s.round()                                                   # its attack was accepted, it is 3 yd off
        self.assertEqual(s.guard.memory["lock"].get("opened"), 1002.0)
        got = s.marks()
        self.assertEqual((got.get("woken"), got.get("sheep")), ({"B": 1006.0}, None),
                         "read_all: a woken mob is no sheep for anyone")
        self.assertEqual((d["by"], act(d).get("spell"), act(d).get("target")), (P + "taunt", TAUNT, "B"),
                         "not drop_sheep: a lock like any, the taunt off Owenfrost")
        d = s.round()                                                   # the tank reads its own woken mark: awake
        self.assertEqual((s.lock(), s.guard.memory["lock"].get("opened")), ("B", 1002.0))
        self.assertNotIn(d["by"], (P + "drop_sheep", P + "sheep_only"))
        self.assertEqual(s.marks().get("woken"), {"B": 1007.0}, "refreshed every round")
        s.mobs = []                                                     # B died next to the tank
        s.round()
        self.assertEqual((s.ended()[-1], s.marks().get("woken")), ("dead", None), "the mark goes with the lock")

    def test_far_one_is_opened_on_once_in_reach(self):
        s = self.only(sheep=(("B", (20, 0, 0)),), map_=34)
        d = s.round()                                                   # the attack accepted, the server walks
        self.assertEqual((d["by"], s.guard.memory["lock"].get("opened"), s.marks().get("woken")),
                         (P + "chase", None, None), "on its way: not opened yet")
        s.round()
        self.assertEqual((s.lock(), s.ended()), ("B", ["dead"]), "kept while the case holds, not taken again each round")
        t0 = s.guard.memory["lock"]["t0"]
        s.set("Owentank", pos=(16, 0, 0))
        s.round()
        self.assertEqual(s.marks().get("woken"), {"B": s.now[0] - 1 + tank.FOCUS_S})
        self.assertEqual((s.guard.memory["lock"]["t0"], s.ended()), (t0, ["dead"]))

    def test_an_idle_mob_near_the_sheep_no_trigger_waits_as_before(self):
        """PICK_IDLE_YD (15 yd, walk_clear's idle_near_lock): a not-started mob 15 yd from the sheep (behind the tank,
        not on the way) holds it back; 15.5 yd does not."""
        s = self.only(sheep=(("B", (3, 0, 0)),), others=[mob("I", (-12, 0, 0))])
        self.assertEqual((s.lock(), s.d["by"], s.d["action"]), (None, P + "no_target", None))
        for _ in range(16):                                             # 1002 .. 1017: more than 2 s of its sheep left
            d = s.round()
            self.assertEqual((s.lock(), d["by"]), (None, P + "no_target"))
        s.round()                                                       # 1018: 3 s left
        d = s.round()                                                   # 1019: its last 2 s: a mob again, as before
        self.assertEqual((s.lock(), d["by"]), ("B", P + "attack"))
        self.assertNotIn("sheep_only", s.guard.memory["lock"])
        s = self.only(sheep=(("B", (3, 0, 0)),), others=[mob("I", (-12.5, 0, 0))])
        self.assertEqual((s.lock(), s.d["by"]), ("B", P + "sheep_only"), "15.5 yd: clear")

    def test_a_not_started_mob_on_the_way_no_trigger(self):
        """walk_clear's stirs_on_the_way: the straight walk to a sheep 30 yd off passes 10 yd from an idle mob that
        stands 18 yd from the tank and from the sheep."""
        for map_ in (0, 34):
            s = self.only(sheep=(("B", (30, 0, 0)),), map_=map_, others=[mob("I", (15, 10, 0))])
            self.assertEqual((s.lock(), s.d["by"], s.d["action"]), (None, P + "no_target", None), map_)

    def test_two_sheep_the_nearest_is_opened_on_the_other_left_asleep(self):
        s = self.only(sheep=(("B", (4, 0, 0)), ("C", (3, 1, 0))), others=[], left_s=30)
        self.assertEqual((s.lock(), s.d["by"], act(s.d).get("target")), ("C", P + "sheep_only", "C"))
        self.assertIn("1 more left asleep", act(s.d)["why"])
        s.set("Owentank", rage=600, auras=BATTLE + BS_ON)                # rage for anything, Thunder Clap allowed
        for _ in range(8):
            d = s.round()
            self.assertEqual(s.lock(), "C")
            self.assertNotEqual(act(d).get("target"), "B", d)
            self.assertFalse(set(spells(act(d))) & {TC, DEMO}, "no AoE next to the other sheep")
        self.assertIn("B", s.marks().get("sheep", {}), "B stays a sheep")
        s.mobs = [mob("B", (4, 0, 0), "Owenfrost")]                      # C died next to the tank
        d = s.round()
        self.assertEqual((s.lock(), d["by"], act(d).get("target")), ("B", P + "sheep_only", "B"), "then the other one")

    def test_two_sheep_as_near_the_lowest_id(self):
        s = self.only(sheep=(("C", (4, 0, 0)), ("B", (0, 4, 0))))
        self.assertEqual(s.lock(), "B")

    def test_a_gouge_out_no_trigger(self):
        s = self.only(others=[mob("G", (2, 2, 0), "Owenlight")])
        self.assertEqual(s.lock(), "G", "G may be hit: the usual lock")
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (3, 1, 0), "Owenfrost"), mob("G", (2, 2, 0), "Owenlight")])
        s.round()
        s.mark("Owenfrost", "sheep", "B", 20)
        s.mark("Owenblade", "gouge", "G", 4)
        s.mobs = [mob("B", (3, 1, 0), "Owenfrost"), mob("G", (2, 2, 0), "Owenlight")]
        for _ in range(3):
            d = s.round()
            self.assertEqual((s.lock(), d["by"]), (None, P + "no_target"), "a gouged mob: the old wait")

    def test_a_fighting_mob_without_a_position_no_trigger(self):
        s = self.only(others=[dict(mob("X", (0, 0, 0), "Owenheal"), pos=None)])
        self.assertEqual((s.lock(), s.d["by"]), (None, P + "no_target"), "X fights, it is no sheep")

    def test_with_the_heal_reach_on_not_too_far_from_owenheal(self):
        s = self.only(sheep=(("B", (40, 0, 0)),))
        self.assertEqual(s.lock(), "B", "the switch off: no limit")
        s = Sim()
        s.settings = {"heal_reach": True}
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (40, 0, 0), "Owenfrost")])
        s.round()
        s.mark("Owenfrost", "sheep", "B", 20)
        s.mobs = [mob("B", (40, 0, 0), "Owenfrost")]
        d = s.round()                                                   # Owenheal at (-15, 5): 55 yd from B
        self.assertEqual((s.lock(), d["by"]), (None, P + "no_target"))
        s.set("Owenheal", pos=(15, 0, 0))
        d = s.round()
        self.assertEqual((s.lock(), d["by"]), ("B", P + "far_lock/sheep_only"))

    def test_not_opened_yet_a_new_mob_takes_its_place(self):
        """Before the tank opened on it the case is judged every round: a mob that may be hit fights the party now ->
        the sheep lock ends sheep_yield (no kill), the auto-attack on it stops, rule 1 picks the new one."""
        s = self.only(sheep=(("B", (20, 0, 0)),), map_=34)
        s.round()                                                       # the attack accepted: walking to B
        s.mobs = [mob("B", (20, 0, 0), "Owenfrost"), mob("C", (3, 1, 0), "Owenheal")]
        d = s.round()
        self.assertEqual((s.lock(), s.ended()[-1], s.guard.memory.get("kills")), ("C", "sheep_yield", 1),
                         "one kill (A): the yield is none")
        self.assertEqual((d["by"], act(d).get("do")), (P + "drop_sheep", "stop_attack"), "B stays asleep")

    def test_not_opened_yet_a_mob_comes_near_it_gives_it_back(self):
        s = self.only(sheep=(("B", (20, 0, 0)),), map_=34)
        s.round()                                                       # walking to B, not there yet
        s.mobs = [mob("B", (20, 0, 0), "Owenfrost"), mob("I", (30, 0, 0))]   # a patrol 10 yd behind it
        d = s.round()
        self.assertEqual((s.lock(), s.ended()[-1], d["by"], act(d).get("do")),
                         (None, "sheep_yield", P + "drop_sheep", "stop_attack"), "the walk would pull I now")
        self.assertIsNone(s.marks().get("focus"))
        d = s.round()
        self.assertEqual((s.lock(), d["by"]), (None, P + "no_target"), "it waits as before")

    def test_not_opened_yet_an_attacker_only_a_status_lists_takes_its_place(self):
        s = self.only(sheep=(("B", (20, 0, 0)),), map_=34)
        s.round()
        hidden(s, "Owenheal", "W", pos=(-14, 5, 0))
        s.round()
        self.assertEqual((s.lock(), s.ended()[-1]), ("W", "sheep_yield"))

    def test_opened_on_it_is_kept_a_new_mob_does_not_take_it(self):
        s = self.only()
        s.round()                                                       # opened (attack accepted, 3 yd)
        s.mobs = [mob("B", (3, 1, 0), "Owenfrost"), mob("C", (2, -2, 0), "Owenheal")]
        for _ in range(4):
            d = s.round()
            self.assertEqual(s.lock(), "B", "one lock until it dies")
            self.assertNotEqual(act(d).get("do"), "stop_attack")

    def test_opened_on_it_is_kept_even_while_its_woken_mark_is_not_read_back(self):
        """Its own woken mark not in the files (a write that failed): the sheep mark still shows it asleep to the tank,
        yet the lock it opened on stays (memory lock "opened"), a new mob does not take it, no stop_attack."""
        s = self.only()
        s.round()                                                       # opened
        self.assertIn("B", s.marks().get("woken", {}))
        marks.write("Owentank", {"focus": {"B": s.now[0] + 4}}, s.now[0], s.guard.marks_dir)   # the woken mark lost
        s.mobs = [mob("B", (3, 1, 0), "Owenfrost"), mob("C", (2, -2, 0), "Owenheal")]
        d = s.round()
        self.assertEqual((s.lock(), s.ended()), ("B", ["dead"]))
        self.assertNotEqual(act(d).get("do"), "stop_attack")

    def test_not_opened_yet_the_other_sheep_in_its_last_2_s_takes_its_place(self):
        """Two sheep, the walk to the first not there yet: the second one enters its last SHEEP_REENGAGE_S (a mob again,
        it wakes anyway) -> the first gives way (sheep_yield) and stays asleep, the second is locked."""
        s = Sim()
        s.map_ = 34
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (20, 0, 0), "Owenfrost"), mob("C", (25, 5, 0), "Owenfrost")])
        s.round()
        marks.write("Owenfrost", {"sheep": {"B": s.now[0] + 30, "C": s.now[0] + 4}}, s.now[0], s.guard.marks_dir)
        s.mobs = [mob("B", (20, 0, 0), "Owenfrost"), mob("C", (25, 5, 0), "Owenfrost")]
        s.round()                                                       # 1001: B (nearer) locked, attacked
        self.assertEqual(s.lock(), "B")
        s.round()                                                       # 1002: walking, C has 3 s left
        self.assertEqual(s.lock(), "B")
        d = s.round()                                                   # 1003: C in its last 2 s
        self.assertEqual((s.lock(), s.ended()[-1]), ("C", "sheep_yield"))
        self.assertEqual((d["by"], act(d).get("do")), (P + "drop_sheep", "stop_attack"), "B is left asleep")

    def test_opened_on_then_gouged_ends_as_controlled(self):
        s = self.only()
        s.round()
        s.mark("Owenblade", "gouge", "B", 4)
        s.mobs = [mob("B", (3, 1, 0), "Owenfrost"), mob("C", (2, -2, 0), "Owenheal")]
        s.round()
        self.assertEqual((s.lock(), s.ended()[-1]), ("C", "controlled"))

    def test_the_woken_mark_stays_while_it_is_behind_a_pillar(self):
        s = self.only()
        s.round()                                                       # opened: the woken mark
        s.mobs = [mob("B", (12, 0, 0), "Owenfrost")]                    # awake, it moved off 12 yd
        s.round()
        s.mobs = []                                                     # behind a pillar, not next to the tank
        d = s.round()
        self.assertEqual((d["by"], s.lock()), (P + "lock_out_of_view", "B"))
        self.assertIn("B", s.marks().get("woken", {}), "kept as the focus mark is (it runs out by itself)")

    def test_an_opened_one_far_off_goes_by_the_usual_rows(self):
        """Opened on, it is awake (woken): should it stand out of reach with the tank's attack not on it, the usual
        far-lock rows decide (in an instance: in_instance while it is watched), not the row sheep_only."""
        s = self.only(map_=34)
        s.round()                                                       # opened
        s.round()                                                       # the tank reads its own woken mark
        s.guard.memory.pop("attacking", None)                           # its attack order gone
        s.mobs = [mob("B", (20, 0, 0), "Owenfrost")]
        d = s.round()
        self.assertEqual((s.lock(), d["by"], d["action"]), ("B", P + "far_lock/in_instance", None))

    def test_an_opened_one_far_off_its_woken_mark_lost_still_the_usual_rows(self):
        """Opened on, its woken mark not read back (a write that failed): the sheep mark still shows it asleep, yet the
        tank hit it (memory lock "opened"): an awake mob, the usual far rows decide, not sheep_only / sheep_blocked."""
        s = self.only(map_=34)
        s.round()                                                       # opened
        marks.write("Owentank", {"focus": {"B": s.now[0] + 4}}, s.now[0], s.guard.marks_dir)   # the woken mark lost
        self.refused(s)                                                 # its attack order gone
        s.mobs = [mob("B", (20, 0, 0), "Owenfrost")]
        d = s.round()
        self.assertEqual((s.lock(), d["by"], d["action"]), ("B", P + "far_lock/in_instance", None))

    def refused(self, s):
        """The tank's attack of the round before was not accepted (refused): it is not on the lock."""
        s.guard.memory.pop("attacking", None)
        s.guard.last = None

    def test_in_its_last_2_s_a_mob_come_near_it_no_walk_there(self):
        """review-sheep-only-20261211 low 1 (the reviewer's probe): a far only-sheep lock not opened on yet enters its
        last SHEEP_REENGAGE_S (update_lock keeps it without judging the case), the tank's attack is not on it (refused)
        and a not-started mob now stands 10 yd behind it: no walk there (the user's rule "走不通就等"), in an instance
        (before: far_lock/sheep_only attacked it) and on a continent; the mob gone, it goes."""
        for map_ in (34, 0):
            s = self.only(sheep=(("B", (20, 0, 0)),), map_=map_, left_s=3)
            self.assertEqual((s.d["by"], act(s.d).get("do")), (P + "far_lock/sheep_only", "attack"), map_)
            self.refused(s)
            s.mobs = [mob("B", (20, 0, 0), "Owenheal"), mob("I", (30, 0, 0))]
            d = s.round()                                               # 2 s of its sheep left: usable, kept
            self.assertEqual((s.lock(), s.ended(), d["by"], d["action"]),
                             ("B", ["dead"], P + "far_lock/sheep_blocked", None), map_)
            self.refused(s)
            s.mobs = [mob("B", (20, 0, 0), "Owenheal")]                 # I walked off
            d = s.round()                                               # 1 s left
            self.assertEqual((d["by"], act(d).get("do"), act(d).get("target")),
                             (P + "far_lock/sheep_only", "attack", "B"), map_)

    def test_in_its_last_2_s_too_far_from_owenheal_no_walk_there(self):
        """The same for the heal reach (switch heal_reach on): Owenheal moved off, the walk would end 55 yd from him."""
        s = Sim()
        s.settings = {"heal_reach": True}
        s.set("Owenheal", pos=(15, 0, 0))
        s.fight([mob("A", (2, 0, 0), "Owentank"), mob("B", (40, 0, 0), "Owenfrost")])
        s.round()
        s.mark("Owenfrost", "sheep", "B", 3)
        s.mobs = [mob("B", (40, 0, 0), "Owenfrost")]
        d = s.round()                                                   # A died; B 25 yd from Owenheal
        self.assertEqual((s.lock(), d["by"], act(d).get("do")), ("B", P + "far_lock/sheep_only", "attack"))
        self.refused(s)
        s.set("Owenheal", pos=(-15, 5, 0))
        d = s.round()                                                   # its last 2 s
        self.assertEqual((s.lock(), d["by"], d["action"]), ("B", P + "far_lock/sheep_blocked", None))

    def test_not_opened_its_sheep_mark_gone_the_usual_rows(self):
        """Its sheep mark gone before the tank opened on it (the mage saw it wake): an awake mob that may come, so the
        usual rows decide (in an instance: in_instance while it is watched), not the rows sheep_only / sheep_blocked."""
        s = self.only(sheep=(("B", (20, 0, 0)),), map_=34)
        self.refused(s)
        marks.write("Owenfrost", {}, s.now[0], s.guard.marks_dir)       # the mage withdrew its sheep
        d = s.round()
        self.assertEqual((s.lock(), d["by"], d["action"]), ("B", P + "far_lock/in_instance", None))

    def test_the_nearest_sheep_not_clear_the_farther_clear_one_is_taken(self):
        """review-sheep-only-20261211 nit 5: sheep_left filters by walk_clear before it sorts: a not-started mob stands
        10 yd from the nearest sheep B, none near the farther C -> C is locked and walked to, B stays asleep."""
        s = self.only(sheep=(("B", (8, 0, 0)), ("C", (-12, 3, 0))), others=[mob("I", (18, 0, 0))])
        self.assertEqual((s.lock(), s.d["by"], act(s.d).get("do"), act(s.d).get("target")),
                         ("C", P + "far_lock/sheep_only", "attack", "C"))
        self.assertNotIn("more left asleep", act(s.d)["why"], "B is no candidate")
        self.assertIn("B", s.marks().get("sheep", {}))

    def test_read_all_leaves_a_woken_sheep_out(self):
        s = Sim()
        marks.write("Owenfrost", {"sheep": {"B": s.now[0] + 20, "C": s.now[0] + 20}}, s.now[0], s.guard.marks_dir)
        marks.write("Owentank", {"woken": {"B": s.now[0] + 4}, "focus": {"B": s.now[0] + 4}}, s.now[0],
                    s.guard.marks_dir)
        got = s.marks()
        self.assertEqual((got["sheep"], got["woken"]), ({"C": 1020.0}, {"B": 1004.0}))
        self.assertEqual(marks.read_all(s.now[0] + 5, s.guard.marks_dir)["sheep"], {"B": 1020.0, "C": 1020.0},
                         "the woken mark ran out: a sheep again")


class Rounds(unittest.TestCase):
    def test_one_action_a_round(self):
        s = Sim()
        s.fight([mob("A", (2, 0, 0), "Owenheal"), mob("B", (1, 2, 0), "Owenheal"), mob("C", (25, 0, 0), "Owenfrost")])
        for i in range(12):                                             # the game answers OK: one call a round
            d = s.round()
            self.assertTrue(d["action"] is None or isinstance(d["action"], dict))
            self.assertLessEqual(len(s.sent), 1, s.sent)
            if i == 4:
                s.mobs[0] = mob("A", (2, 0, 0), "Owentank")
        s.game.fail[("cast", SPELL_ID[TC])] = "Spell not ready yet (cooldown)"
        s.game.fail[("cast", SPELL_ID[SUNDER])] = "Not enough rage"
        for _ in range(6):                                              # failures: a cast tries its fallbacks
            s.round()
            other = [c for c in s.sent if c[0] != "cast"]
            self.assertLessEqual(len(other), 1)
            self.assertFalse(other and len(s.sent) > 1, s.sent)

    def test_nothing_out_of_combat_no_follow(self):
        s = Sim()
        s.mobs = [mob("I", (3, 0, 0))]                                  # an idle mob next to it, nobody fights
        for _ in range(3):
            d = s.round()
            self.assertEqual((d["action"], d["by"], s.sent), (None, "Owentank/B_out_of_combat", []))

    def test_fight_over_releases_the_lock(self):
        s = Sim()
        s.fight([mob("A", (20, 0, 0), "Owenfrost")])
        s.round()
        s.mobs = [mob("A", (20, 0, 0))]                                 # it stops fighting, nobody in combat
        s.set("Owentank", combat=False)
        for _ in range(4):
            d = s.round()
        self.assertEqual((s.lock(), s.ended()[-1], d["by"]), (None, "fight_over", "Owentank/B_out_of_combat"))


if __name__ == "__main__":
    unittest.main()
