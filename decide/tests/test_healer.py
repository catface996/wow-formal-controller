"""Scenario tests of Owenheal's v2 tree (decide/trees/healer.py, after 决策树/Owenheal-治疗-决策树.md part one).
Each round goes the real way: a collector-shaped record -> module 2's pipeline -> the guard -> its executor, whose
game is a fake that answers OK (or a chosen error) and has the priest's real spellbook (read 2026-12-04).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from common import config as common_config
from common.pipeline import Pipeline
from decide import runner
from decide.execute import Executor
from decide.tests.test_decide import FakeGame
from decide.trees import healer
from decide.trees import shared as S

IDS = {"Owentank": "2136", "Owenlight": "2135", "Owenheal": "2137", "Owenfrost": "2138", "Owenblade": "2139"}
PRIEST = {"spells": [
    {"id": 2050, "name": "Lesser Heal", "rank": "Rank 1", "cost": 30, "range": 40, "cooldown_ms": 0},
    {"id": 2052, "name": "Lesser Heal", "rank": "Rank 2", "cost": 45, "range": 40, "cooldown_ms": 0},
    {"id": 2053, "name": "Lesser Heal", "rank": "Rank 3", "cost": 75, "range": 40, "cooldown_ms": 0},
    {"id": 2054, "name": "Heal", "rank": "Rank 1", "cost": 155, "range": 40, "cooldown_ms": 0},
    {"id": 139, "name": "Renew", "rank": "Rank 1", "cost": 30, "range": 40, "cooldown_ms": 0},
    {"id": 6074, "name": "Renew", "rank": "Rank 2", "cost": 65, "range": 40, "cooldown_ms": 0},
    {"id": 17, "name": "Power Word: Shield", "rank": "Rank 1", "cost": 45, "range": 40, "cooldown_ms": 4000},
    {"id": 600, "name": "Power Word: Shield", "rank": "Rank 3", "cost": 130, "range": 40, "cooldown_ms": 4000},
    {"id": 19236, "name": "Desperate Prayer", "rank": "Rank 2", "cost": 0, "range": 0, "cooldown_ms": 600000},
    {"id": 586, "name": "Fade", "rank": "Rank 1", "cost": 40, "range": 0, "cooldown_ms": 30000},
    {"id": 970, "name": "Shadow Word: Pain", "rank": "Rank 3", "cost": 95, "range": 30, "cooldown_ms": 0},
]}
LH1, LH2, LH3, HEAL, RENEW, PWS, DP, FADE, SWP = 2050, 2052, 2053, 2054, 6074, 600, 19236, 586, 970
# the buffs it knows (2026-12-08 audit: Power Word: Fortitude rank 2, Inner Fire rank 1; ids, costs and ranges are the
# classic 1.12 values: Fortitude 30 yd, Inner Fire on itself = range 0). Only the buff tests use this book.
FORT, INNER = 1244, 588
ABSENT = "use_item: {'error': \"you don't have that item in your bags\", 'ok': False}"
PRIEST_BUFFS = {"spells": PRIEST["spells"] + [
    {"id": 1243, "name": "Power Word: Fortitude", "rank": "Rank 1", "cost": 60, "range": 30, "cooldown_ms": 0},
    {"id": 1244, "name": "Power Word: Fortitude", "rank": "Rank 2", "cost": 155, "range": 30, "cooldown_ms": 0},
    {"id": 588, "name": "Inner Fire", "rank": "Rank 1", "cost": 20, "range": 0, "cooldown_ms": 0},
]}


def mem(name, hp=100, max_hp=500, pos=(0.0, 0.0, 0.0), mana=(900, 1000), combat=False, attackers=(), auras=(),
        alive=True):
    return {"server": "x", "id": IDS[name], "ok": True, "error": None, "level": 22, "map": 0, "zone": "Z",
            "pos": [float(v) for v in pos], "hp": {"cur": round(max_hp * hp / 100), "max": max_hp, "pct": hp},
            "power": {"type": "mana", "cur": mana[0], "max": mana[1], "pct": round(100 * mana[0] / mana[1])},
            "alive": alive, "life": "alive" if alive else "dead", "combat": combat,
            "attacked": bool(attackers), "attackers": [{"id": a, "name": "Mob", "seen": True} for a in attackers],
            "auras": [{"name": a, "type": "buff"} for a in auras], "status_age_s": 0.2}


def mob(mid, pos, attacking=None, reaction="hostile", hp=100, cast_at=None):
    t = {"id": IDS[attacking], "name": attacking} if attacking else None
    c = {"name": "Shadow Bolt", "target": {"id": IDS[cast_at], "name": cast_at}} if cast_at else None
    return {"id": mid, "name": "Mob " + mid, "level": 18, "rank": "normal", "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": hp, "target": t, "attacking": attacking, "cast": c,
            "distance": 10.0, "nearest": "Owentank", "seen_by": {}}


class Sim:
    """Rounds of one second: party layout -> one Owenheal decision, executed against the fake game."""

    def __init__(self, book=None):
        tmp = Path(tempfile.mkdtemp())
        self.now = [1000.0]
        self.seq = 0
        # the trees' tests lay their trail points out exactly (walked(), walk-ins 5 yd a round): every point counts here,
        # also one that comes back near an older one; how module 2 spaces the points it records (10 yd, 5 yd up / down)
        # and drops an out-and-back is tested in common/tests/test_common.py
        self.pipe = Pipeline({**common_config.defaults(), "trail_same_yd": 2.0, "trail_return_yd": 0.0})
        self.game = FakeGame(book=book or PRIEST)
        self.ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        self.guard = runner.Guard("Owenheal", healer.TREE, self.ex, in_path=tmp / "in.json", out_path=tmp / "out.json",
                                  log_dir=tmp / "logs", clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None)
        self.party = {n: mem(n) for n in IDS}  # everybody at 0, 0, 0, full hp
        self.mobs = []
        self.walk_yd, self.dest = 0.0, None    # walk_yd > 0: its accepted moves advance it this far a round
        self.settings = {}   # {member: its decide/config.json section} for the round (never the live file)

    def set(self, name, **kw):
        cur = self.party[name]
        base = {"hp": cur["hp"]["pct"], "max_hp": cur["hp"]["max"], "pos": cur["pos"],
                "mana": (cur["power"]["cur"], cur["power"]["max"]), "combat": cur["combat"],
                "attackers": [a["id"] for a in cur["attackers"]], "auras": [a["name"] for a in cur["auras"]],
                "alive": cur["alive"]}
        base.update(kw)
        self.party[name] = mem(name, **base)

    def round(self, dt=1.0):
        self.seq += 1
        rec = {"schema": 1, "seq": self.seq, "ts": self.now[0], "pid": 1, "poll_s": 1,
               "members": {n: dict(m) for n, m in self.party.items()}, "mobs": list(self.mobs)}
        info = self.pipe.process(rec, self.now[0])["outputs"]["Owenheal"]
        before = len(self.game.acts())
        with mock.patch("decide.runner.settings.of", lambda name: self.settings.get(name, {})):  # never the live file
            d = self.guard.step(info)
        self.sent = self.game.acts()[before:]
        self.now[0] += dt
        a = d["action"] or {}
        if a.get("do") == "move" and (d["result"] or {}).get("ok"):
            self.dest = a["pos"]
        if self.walk_yd and self.dest:                 # Owenheal walks toward its last accepted move
            p = self.party["Owenheal"]["pos"]
            gap = math.dist(p[:2], self.dest[:2])
            k = 1.0 if gap <= self.walk_yd else self.walk_yd / gap
            self.set("Owenheal", pos=(p[0] + (self.dest[0] - p[0]) * k, p[1] + (self.dest[1] - p[1]) * k, p[2]))
            if gap <= self.walk_yd:
                self.dest = None
        return d

    def walked(self, name, points):
        """Trail points `name` walked before (into module 2's queue, oldest first): the real points a walk may use
        (decide/trees/realspots.py; user 2026-12-04 "优先用真实的点位，不要自己算")."""
        q = self.pipe.queue(name)
        for k, p in enumerate(points):
            q.add([float(v) for v in p], self.now[0] - len(points) + k, 0)

    def walk_in(self, steps=12, step=5.0, stand=4):
        """Out of combat, everybody walks east together: Owenheal's trail gets points from x=0 to x=step*(steps-1);
        then everybody stands `stand` rounds: arrived, so a fight after it is no travel hold (common/travel.py, 2026-12-06:
        a fight that begins while the party walks is not fought back)."""
        for i in range(steps):
            for n in self.party:
                self.set(n, pos=(i * step, 0.0, 0.0))
            self.round()
        for _ in range(stand):
            self.round()


def act(d):
    return d["action"] or {}


def no_potions(s):
    """No mana potion in the bags (as the executor marks them after the server refused each)."""
    for name, *_ in healer.MANA_POTIONS:
        s.ex.unavailable[f"item:{name}"] = s.now[0] + 1e6


class OutOfCombat(unittest.TestCase):
    def test_follows_the_main_and_keeps_following(self):
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("follow", "2136"))
        self.assertIsNone(s.round()["action"])          # following: the server keeps it trailing
        s.set("Owentank", pos=(30, 0, 0))
        self.assertIsNone(s.round()["action"])          # 2 s after sending it: still waits
        self.assertEqual(act(s.round())["do"], "follow")  # still > 5 yd 3 s after sending it: again

    def test_no_follow_while_drinking(self):
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        s.round()                                         # follow sent
        s.set("Owenheal", auras=["Drink"])
        self.assertEqual(act(s.round())["do"], "stop_follow")
        self.assertIsNone(s.round()["action"])

    def test_follow_refused_walks_to_the_main(self):
        s = Sim()
        s.game.fail["follow"] = "ERR can't follow"
        s.set("Owentank", pos=(20, 0, 0))
        s.round()
        d = s.round()
        self.assertEqual(act(d)["do"], "move")
        self.assertAlmostEqual(act(d)["pos"][0], 20.0)    # where the main stands (a real point, not one beside it)

    def test_heals_below_70_with_a_cheap_rank(self):
        s = Sim()
        s.set("Owenfrost", hp=69, max_hp=200, pos=(10, 0, 0))   # missing 62 hp: Lesser Heal rank 2 (84) covers 85 %
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (LH2, "2138"))
        self.assertEqual(act(d)["fallback"][0]["spell"], RENEW)


class FightStart(unittest.TestCase):
    """No back-off along the trail at fight start (dropped 2026-12-04): the first fight round leaves the server
    follow, then Owenheal heals where it stands."""

    def test_no_back_off_along_the_trail(self):
        s = Sim()
        s.walk_in()                                       # trail x = 0 .. 55, following the main
        s.mobs = [mob("m1", (60, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, hp=85)
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("stop_follow", "Owenheal/C_fight/stop_follow"))
        d = s.round()                                     # stands: Renew on the main (85 % < 90 %), no move
        self.assertEqual((act(d)["spell"], act(d)["target"], d["by"]), (RENEW, "2136", "Owenheal/C_fight/C4_heal"))
        for _ in range(5):
            self.assertNotEqual(act(s.round()).get("do"), "move")

    def test_emergency_while_following_instants_first_then_stop_before_a_cast_bar(self):
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        s.round()                                         # follow on
        s.mobs = [mob("m1", (20, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, hp=15)
        d = s.round()                                     # the shield is instant: no round lost to stop_follow
        self.assertEqual((act(d)["spell"], [f["spell"] for f in act(d)["fallback"]]), (PWS, [RENEW]))  # no Heal
        d = s.round()                                     # Weakened Soul: Heal next, it has a cast bar
        self.assertEqual((act(d)["do"], d["by"]), ("stop_follow", "Owenheal/C_fight/C2_danger"))
        self.assertEqual((act(s.round())["spell"]), HEAL)

    def test_stop_follow_refused_does_not_block_the_big_heal(self):
        for err, rounds in (("ERR server busy", 2), ("ERR not following anyone", 1)):
            s = Sim()
            s.set("Owentank", pos=(10, 0, 0))
            s.round()                                     # follow on
            s.game.fail["stop_follow"] = err
            s.mobs = [mob("m1", (20, 0, 0), attacking="Owentank")]
            s.set("Owentank", combat=True, hp=15, auras=["Weakened Soul"])  # no shield: Heal first, it has a bar
            for _ in range(rounds):                       # refused: given up after 2, at once when "not following"
                d = s.round()
                self.assertEqual(act(d)["do"], "stop_follow", err)
            d = s.round()
            self.assertEqual((act(d)["spell"], act(d)["target"]), (HEAL, "2136"), err)

    def test_attacked_while_following_moves_at_once(self):
        s = Sim()
        s.walk_in()                                       # following the main
        s.mobs = [mob("m1", (56, 0, 0), attacking="Owenheal")]
        s.set("Owenheal", combat=True, attackers=["m1"])
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C3_safe_spot"))  # a move ends the follow


class Danger(unittest.TestCase):
    def fight(self, s):
        s.mobs = [mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0))

    def test_main_in_danger_gets_the_shield_then_the_big_heal(self):
        s = Sim()
        self.fight(s)
        s.set("Owentank", hp=15)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (PWS, "2136"))
        self.assertEqual([f["spell"] for f in act(d)["fallback"]], [HEAL, LH3, RENEW])  # top ranks
        d = s.round()                                     # the shield's global cooldown: nothing is cast
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C2_danger"))
        d = s.round()                                     # Weakened Soul now: Heal, top rank
        self.assertEqual((act(d)["spell"], act(d)["target"]), (HEAL, "2136"))

    def test_a_reported_gcd_holds_the_round_and_takes_no_other_branch(self):
        """Review-gcd-hold item 2 (Supervisor msg_4588656a789f): the shield refused "global cooldown (1800 ms left)": the
        next round is inside that time, C2_danger holds the round (no walk to a safe spot instead, nothing sent); once
        it ran out the heal goes."""
        s = Sim()
        self.fight(s)
        s.set("Owentank", hp=15)
        s.set("Owenheal", combat=True, attackers=["m1"])          # hit too: without the hold it would walk off
        s.game.fail[("cast", PWS)] = "cast: ERR on the global cooldown (1800 ms left)"
        d = s.round()
        self.assertEqual((act(d).get("spell"), d["result"]["ok"]), (PWS, False))
        calls = len(s.game.acts())
        d = s.round()                                     # 1 s later: inside the 1.8 s the server named
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C2_danger"))
        self.assertEqual(len(s.game.acts()), calls, "nothing sent")
        del s.game.fail[("cast", PWS)]
        d = s.round()                                     # 2 s later: free
        self.assertEqual(act(d).get("do"), "cast")

    def test_predicted_danger_from_the_loss_rate(self):
        s = Sim()
        self.fight(s)
        for hp in (61.6, 54.4, 47.2):
            s.set("Owentank", hp=hp)
            s.ex.unavailable[healer.PWS] = 1e12  # keep the shield out of it: watch which rule fires
            s.round()
        s.set("Owentank", hp=40)                  # 40 % losing 7.2 %/s: 18.4 % in 3 s
        d = s.round()
        self.assertEqual(d["by"], "Owenheal/C_fight/C2_danger")
        self.assertIn("3 s: 18%", act(d)["why"])

    def test_main_before_self_before_others(self):
        s = Sim()
        self.fight(s)
        s.set("Owenfrost", hp=10)
        s.set("Owenheal", hp=12)
        self.assertNotIn("target", act(s.round()))   # self before a teammate: Desperate Prayer on itself
        self.assertIsNone(s.round()["action"])        # its global cooldown
        self.assertEqual(act(s.round())["spell"], PWS)  # Desperate Prayer is on its cooldown: the shield on itself
        s.set("Owentank", hp=18)
        s.round()                                     # the global cooldown again
        self.assertEqual(act(s.round())["target"], "2136")  # the main first

    def test_self_desperate_prayer_first(self):
        s = Sim()
        self.fight(s)
        s.set("Owenheal", hp=15)
        d = s.round()
        self.assertEqual((act(d)["spell"], [f["spell"] for f in act(d)["fallback"]]), (DP, [PWS, HEAL, LH3, RENEW]))

    def test_far_teammate_in_danger_walk_in(self):
        s = Sim()
        self.fight(s)
        s.set("Owenblade", hp=10, pos=(50, 0, 0))
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 51, 5)])   # it walked out there
        d = s.round()
        self.assertEqual(act(d)["do"], "move")
        self.assertAlmostEqual(act(d)["pos"][0], 25.0)    # the nearest point of its trail within 28 yd of him


class SafeSpot(unittest.TestCase):
    def test_attacked_goes_to_a_trail_point_near_the_main_away_from_mobs(self):
        s = Sim()
        s.walk_in()                                       # trail x = 0 .. 55; everybody at 55
        s.set("Owentank", pos=(55, 0, 0), combat=True)
        s.set("Owenheal", attackers=["m1"])
        s.mobs = [mob("m1", (56, 2, 0), attacking="Owenheal")]
        d = s.round()
        self.assertEqual(d["by"], "Owenheal/C_fight/C3_safe_spot")
        self.assertEqual(act(d)["pos"], [40.0, 0.0, 0.0])  # nearest trail point >= 12 yd from the mob, <= 30 from main
        d = s.round()                                     # on the way: Renew on C4's first only
        self.assertEqual(act(d).get("spell"), None)       # nobody is hurt: nothing to renew

    def test_no_spot_fade_when_the_main_is_close(self):
        s = Sim()
        s.set("Owentank", combat=True, pos=(3, 0, 0))
        s.set("Owenheal", attackers=["m1"])
        s.mobs = [mob("m1", (1, 0, 0), attacking="Owenheal")]
        d = s.round()                                     # no trail beyond where it stands
        self.assertEqual(act(d)["spell"], FADE)

    def test_a_cast_at_the_healer_counts(self):
        s = Sim()
        s.walk_in()
        s.set("Owentank", combat=True)
        s.mobs = [mob("caster", (80, 0, 0), attacking="Owentank", cast_at="Owenheal")]
        self.assertEqual(s.round()["by"], "Owenheal/C_fight/C3_safe_spot")


class SafeSpotOnTeammatesWalkedPoints(unittest.TestCase):
    """User 2026-12-04 "后退只能用走过的，队友的也算": the safe spot may be a point a teammate walked."""

    def test_the_tanks_walked_point_is_a_safe_spot(self):
        s = Sim()
        s.mobs = [mob("X", (1, 0, 0), attacking="Owenheal")]
        s.set("Owentank", combat=True, pos=(20, 0, 0))
        s.set("Owenheal", attackers=["X"])
        # the tank came past the healer to (20, 0): its trail joins where the healer stands (a teammate's trail counts
        # only when it joins the walker's way, Supervisor msg_3430340156c4 C)
        s.walked("Owentank", [(0, 3, 0)])
        d = s.round()
        self.assertEqual((act(d).get("do"), d["by"]), ("move", "Owenheal/C_fight/C3_safe_spot"))
        self.assertEqual(act(d)["pos"], [20.0, 0.0, 0.0], "where the tank walked: 19 yd from X, by the main")


class RegularHeal(unittest.TestCase):
    def fight(self, s):
        s.mobs = [mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0), max_hp=654)

    def test_heal_line_tier_before_renew_tier(self):
        s = Sim()
        self.fight(s)
        s.set("Owentank", hp=85)
        s.set("Owenfrost", hp=50, max_hp=372)
        d = s.round()
        self.assertEqual((act(d)["target"], act(d)["spell"]), ("2138", HEAL))  # missing 186: Heal rank 1 covers it

    def test_main_first_in_the_same_tier(self):
        s = Sim()
        self.fight(s)
        s.set("Owentank", hp=70)
        s.set("Owenfrost", hp=50, max_hp=372)
        self.assertEqual(act(s.round())["target"], "2136")

    def test_low_mana_lesser_heal_first_and_the_reserve(self):
        s = Sim()
        self.fight(s)
        no_potions(s)
        s.set("Owenfrost", hp=50, max_hp=372)
        s.set("Owenheal", mana=(300, 1000))           # 30 %: Lesser Heal before Heal
        self.assertEqual(act(s.round())["spell"], LH3)
        s = Sim()
        self.fight(s)
        no_potions(s)
        s.set("Owenfrost", hp=50, max_hp=372)
        s.set("Owenheal", mana=(200, 1000))           # 20 %: Heal (155) would leave 45 < 75: not Heal
        self.assertEqual(act(s.round())["spell"], LH3)

    def test_out_of_mana_only_emergencies(self):
        s = Sim()
        self.fight(s)
        no_potions(s)
        s.set("Owenfrost", hp=50, max_hp=372)
        s.set("Owenheal", mana=(100, 1000))           # 10 %
        self.assertIsNone(s.round()["action"])

    def test_renew_once_in_15_s(self):
        s = Sim()
        self.fight(s)
        s.set("Owentank", hp=85)
        self.assertEqual(act(s.round())["spell"], RENEW)
        self.assertIsNone(s.round()["action"])        # renewed: nothing else to do

    def test_a_walk_is_sent_again_every_3_s(self):
        s = Sim()
        self.fight(s)
        s.walk_yd = 3.0                              # it walks 3 yd a round toward the spot
        s.set("Owenblade", hp=60, pos=(60, 0, 0))
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 61, 5)])
        s.ex.unavailable[healer.RENEW] = 1e12        # no Renew: watch the moves only
        sent = [act(s.round()).get("do") for _ in range(7)]
        self.assertEqual(sent, ["move", None, None, "move", None, None, "move"])

    def test_a_walk_that_does_not_advance_is_over(self):
        s = Sim()
        self.fight(s)
        s.set("Owenblade", hp=60, pos=(60, 0, 0))     # walk_yd 0: the move is accepted, it does not get anywhere
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 61, 5)])
        s.ex.unavailable[healer.RENEW] = 1e12
        self.assertEqual(act(s.round())["do"], "move")
        s.round()
        s.round()                                     # 2 rounds read after the walk began, < 1 yd each: stuck
        self.assertIsNone(s.guard.memory.get("move"))
        self.assertIsNotNone(s.guard.memory.get("move_stuck"))
        for _ in range(3):                            # the same walk is not sent again for 6 s
            self.assertNotEqual(act(s.round()).get("do"), "move")

    def test_out_of_range_walks_in_then_renews(self):
        s = Sim()
        self.fight(s)
        s.set("Owenblade", hp=60, pos=(38, 0, 0))
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 39, 5)])
        d = s.round()
        self.assertEqual(act(d)["do"], "move")
        self.assertAlmostEqual(act(d)["pos"][0], 20.0)    # its nearest trail point within 28 yd, 12+ yd from m1
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (RENEW, "2139"))

    def test_out_of_range_without_real_points_no_walk(self):
        """Nobody walked between them (it stands 38 yd off, 33 yd from the main): no computed point, no walk; Renew
        from 38 yd (user 2026-12-04 "不要自己算")."""
        s = Sim()
        self.fight(s)
        s.set("Owenblade", hp=60, pos=(38, 0, 0))
        d = s.round()
        self.assertNotEqual(act(d).get("do"), "move")
        self.assertEqual((act(d)["spell"], act(d)["target"]), (RENEW, "2139"))

    def test_two_sight_failures_walk_to_him_until_it_sees_him(self):
        """Out of sight: walk to where he stands (Supervisor msg_e36503f2ceac A, 2026-12-10; the server follow on
        him from 2026-12-05, user "看不到人，就跟随，不就过去了吗"), no picked point; hold while walking (no cast bar);
        its look shows him: stop where it stands, then the heal (his old sight failures no longer count)."""
        s = Sim()
        self.fight(s)
        s.walk_yd = 3.0
        s.set("Owenfrost", hp=50, max_hp=372, pos=(20, 0, 0))
        for spell in (HEAL, LH3, RENEW, LH2, LH1):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        s.round()                                     # every spell of the fallback list fails for sight
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"], d["by"]), ("move", [20.0, 0.0, 0.0], "Owenheal/C_fight/C4_heal"))
        self.assertNotIn("follow", [c[0] for c in s.game.acts()], "no server follow any more")
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C4_heal"), "walking to him: hold")
        s.game.fail.clear()
        s.set("Owenfrost", hp=50, max_hp=372, pos=(20, 0, 0))
        s.party["Owenfrost"]["seen_by"] = ["Owenheal"]  # its look shows him now
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C1_sight_follow"))
        self.assertEqual(act(d)["pos"], [6.0, 0.0, 0.0], "a stop where it stands")
        self.assertIn("sees him", act(d)["why"])
        s.party["Owenfrost"]["seen_by"] = ["Owenheal"]
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["target"]), ("cast", "2138"))

    def test_the_walk_keeps_up_with_him_as_he_moves(self):
        """He moves: the walk goes to where he stands now once he is MOVE_SAME_YD from where it was sent, as
        shared.go re-sends any walk (re-sent while the target moves); a small step of his changes nothing before
        MOVE_RESEND_S. The re-send is the walking rule's own (here C4_heal), not C1's (review-small2-20261210 item 1)."""
        s = Sim()
        self.fight(s)
        s.walk_yd = 3.0
        s.set("Owenfrost", hp=50, max_hp=372, pos=(30, 0, 0))
        for spell in (HEAL, LH3, RENEW, LH2, LH1):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        s.round()
        self.assertEqual(act(s.round())["pos"], [30.0, 0.0, 0.0])
        s.set("Owenfrost", hp=50, max_hp=372, pos=(32, 0, 0))        # 2 yd: the same walk
        self.assertIsNone(s.round()["action"])
        s.set("Owenfrost", hp=50, max_hp=372, pos=(32, 6, 0))        # 6 yd from where it was sent: after him
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"], d["by"]), ("move", [32.0, 6.0, 0.0], "Owenheal/C_fight/C4_heal"))
        self.assertEqual(s.guard.memory["los_follow"]["to"], [32.0, 6.0, 0.0])
        self.assertIsNone(s.round()["action"])                        # walking to him: the rules below hold
        self.assertIsNone(s.round()["action"])
        d = s.round()                                                 # MOVE_RESEND_S after the last: sent again
        self.assertEqual((act(d)["do"], act(d)["pos"]), ("move", [32.0, 6.0, 0.0]))

    def test_out_of_sight_of_the_tank_in_melee_walks_to_him(self):
        """review-real-points item 1 case (the tank in melee, out of sight): an emergency walk to where he stands, no
        walk to his trail; within LOS_FOLLOW_CLOSE_YD it stops even if it still does not see him."""
        s = Sim()
        s.mobs = [mob("m1", (6, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0), hp=15)
        s.set("Owenheal", pos=(-20, 0, 0))
        s.walked("Owentank", [(x, 0, 0) for x in range(-20, 6, 5)])
        for spell in (HEAL, LH3, RENEW, LH2, LH1, PWS):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        s.round()                                         # every spell fails for sight
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("pos"), d["by"]),
                         ("move", [5.0, 0.0, 0.0], "Owenheal/C_fight/C2_danger"))
        s.set("Owenheal", pos=(1, 0, 0))                  # the walk brought it next to him
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"], d["by"]), ("move", [1.0, 0.0, 0.0], "Owenheal/C_fight/C1_sight_follow"))
        self.assertIn("close", act(d)["why"])

    def test_no_bouncing_between_two_trail_points(self):
        """Live 2026-12-05 05:33:10-05:34:21 (Mo'grosh): two of the tank's trail points 6 yd apart, neither with
        sight; the old walk went back and forth 30 times while the tank fell from 89 % to 23 %. Now: one walk to him,
        every move to where he stands (never a trail point), and after LOS_FOLLOW_MAX_S without sight it gives up and
        does not walk to him again for a while."""
        s = Sim()
        s.mobs = [mob("m1", (-4872, -3950, 300), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(-4870, -3940, 300), hp=70, max_hp=654)
        s.set("Owenheal", pos=(-4856, -3917, 305))
        s.walked("Owentank", [(-4856, -3917, 305.5), (-4862, -3916, 304), (-4866, -3925, 302), (-4870, -3940, 300)])
        for spell in (HEAL, LH3, RENEW, LH2, LH1, PWS):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        res = [s.round() for _ in range(19)]
        moves = [act(d) for d in res if act(d).get("do") == "move"]
        self.assertTrue(moves)
        self.assertEqual({tuple(a["pos"]) for a in moves}, {(-4870.0, -3940.0, 300.0)}, "only where he stands")
        self.assertNotIn("follow", [act(d).get("do") for d in res])
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        self.assertEqual([x["spot"] for x in lines if x["spot"] in ("follow", "follow_end")], ["follow", "follow_end"])
        end = next(x for x in lines if x["spot"] == "follow_end")
        self.assertEqual((end["why"], end["how"], end["after_s"]), ("timeout", "walk", 10.0))
        i = end["src"] - 1                                # the round it ended (the Sim's record seq is 1-based)
        self.assertNotIn("move", [act(d).get("do") for d in res[i + 1:]], "not again within LOS_FOLLOW_RETRY_S")
        self.assertGreaterEqual(len(res) - 1 - i, 7)
        casts = [act(d) for d in res[2:i] if act(d).get("do") == "cast"]
        self.assertTrue(casts)
        self.assertTrue(all("(walking)" in a["why"] for a in casts), "walking to him: instants only")

    def test_a_refused_walk_is_not_sent_again_at_once(self):
        s = Sim()
        self.fight(s)
        s.set("Owenfrost", hp=50, max_hp=372, pos=(20, 0, 0))
        for spell in (HEAL, LH3, RENEW, LH2, LH1):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        s.game.fail["move_to"] = "ERR no path"
        s.round()
        d = s.round()
        self.assertEqual((act(d)["do"], d["result"]["ok"]), ("move", False))
        dos = [act(s.round()).get("do") for _ in range(4)]
        self.assertNotIn("move", dos)
        self.assertNotIn("follow", dos)
        self.assertNotIn("los_follow", s.guard.memory)
        self.assertGreater(s.guard.memory["los_follow_fail"]["2138"], 0, "refused: not again for LOS_FOLLOW_RETRY_S")

    def test_attacked_while_walking_to_him_the_safe_spot_wins(self):
        s = Sim()
        s.walk_in()                                       # its own trail x = 0 .. 55
        s.mobs = [mob("m1", (60, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(60, 0, 0), max_hp=654)
        s.set("Owenfrost", hp=50, max_hp=372, pos=(75, 0, 0))
        for spell in (HEAL, LH3, RENEW, LH2, LH1):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        res = []
        for _ in range(6):                                # stop the walk-in follow, sight failures, then the walk
            res.append(s.round())
            if "no line of sight, walk to him" in (act(res[-1]).get("why") or ""):
                break
        self.assertEqual((act(res[-1])["do"], act(res[-1])["pos"]), ("move", [75.0, 0.0, 0.0]), [r["by"] for r in res])
        s.set("Owenheal", attackers=["m2"])
        s.mobs = s.mobs + [mob("m2", (56, 1, 0), attacking="Owenheal")]
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C3_safe_spot"))
        s.round()
        self.assertNotIn("los_follow", s.guard.memory, "the move ended the walk to him")

    def test_casting_holds_the_next_rounds(self):
        s = Sim()
        self.fight(s)
        s.set("Owenfrost", hp=50, max_hp=372)
        self.assertEqual(act(s.round())["spell"], HEAL)   # 3 s cast bar
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C0_casting"))


class ShadowWordPain(unittest.TestCase):
    def test_on_a_mob_hitting_the_main_for_3_s(self):
        s = Sim()
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank")]
        for _ in range(3):
            self.assertIsNone(s.round()["action"])     # not on the main 3 s yet
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (SWP, "m1"))
        for _ in range(3):
            self.assertIsNone(s.round()["action"])     # not again within 18 s

    def test_not_below_half_mana_or_low_mob(self):
        s = Sim()
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.set("Owenheal", mana=(400, 1000))
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank")]
        for _ in range(5):
            self.assertIsNone(s.round()["action"])


class HealCastTime(unittest.TestCase):
    """2026-12-08 (skills audit H3): Heal reads 2.5 s (Divine Fury 5/5 takes 0.5 s off), in the skill file and the
    built-in table; the guard waits that long after a Heal, not 3 s."""

    def heal(self, skill_file):
        s = Sim()
        if skill_file:
            from decide import skills
            s.guard.skills = skills.load("Owenheal")[0]
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.set("Owenfrost", hp=50, max_hp=372)
        t = s.now[0]
        self.assertEqual(act(s.round())["spell"], HEAL)
        d = s.round()
        self.assertEqual(d["by"], "Owenheal/C_fight/C0_casting")
        return s.guard.memory["busy_until"] - t

    def test_built_in(self):
        self.assertEqual(healer.CAST_TIME_S["Heal"], 2.5)
        self.assertAlmostEqual(self.heal(skill_file=False), 2.5)

    def test_skill_file(self):
        self.assertAlmostEqual(self.heal(skill_file=True), 2.5)


class ShadowWordPainTightened(unittest.TestCase):
    """2026-12-08 (Supervisor for the user, skills audit H2): mana >= 70 %, the mob >= 50 %, nobody below the Renew line."""

    def fight(self, mana=(900, 1000), mob_hp=100):
        s = Sim()
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.set("Owenheal", mana=mana)
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank", hp=mob_hp)]
        for _ in range(3):
            self.assertIsNone(s.round()["action"])     # not on the main 3 s yet
        return s

    def test_numbers(self):
        self.assertEqual((healer.SWP_MANA, healer.SWP_MOB_HP), (70, 50))

    def test_mana_floor_70(self):
        s = self.fight(mana=(690, 1000))
        for _ in range(3):
            self.assertIsNone(s.round()["action"], "69 %: no Shadow Word: Pain")
        s.set("Owenheal", mana=(700, 1000))
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenheal/C_fight/C5_shadow_word_pain", SWP, "m1"))

    def test_mob_hp_floor_50(self):
        s = self.fight(mob_hp=49)
        for _ in range(3):
            self.assertIsNone(s.round()["action"], "the mob at 49 %: no Shadow Word: Pain")
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank", hp=50)]
        self.assertEqual(act(s.round()).get("spell"), SWP, "50 %")

    def test_not_while_someone_is_below_the_renew_line(self):
        s = self.fight()
        s.set("Owenblade", hp=79, pos=(5, 0, 0))           # a teammate's Renew line is 80 %
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenheal/C_fight/C4_heal", RENEW, "2139"))
        for _ in range(4):                                 # renewed: C4 has nothing to do, still below the line
            d = s.round()
            self.assertNotEqual(act(d).get("spell"), SWP, d["by"])
        s.set("Owenblade", hp=80)
        self.assertEqual(act(s.round()).get("spell"), SWP, "nobody below the Renew line any more")


class ManaPotion(unittest.TestCase):
    """User 2026-12-05 "增加使用法力药水的逻辑": in a fight at <= 30 % mana, one potion per 2 min."""

    def fight(self, mana):
        s = Sim()
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.set("Owenheal", mana=mana)
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank")]
        return s

    def test_the_biggest_that_wastes_none_with_the_others_as_fallback(self):
        s = self.fight((250, 1000))                       # 750 missing, level 22: no Greater Mana Potion (31)
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["item"], [f["item"] for f in act(d)["fallback"]], d["by"]),
                         ("use_item", "Mana Potion", ["Lesser Mana Potion", "Minor Mana Potion"],
                          "Owenheal/C_fight/C2_mana_potion"))
        self.assertEqual(s.sent, [("use_item", {"item": "Mana Potion"})])

    def test_order_when_the_big_one_would_waste_mana(self):
        s = self.fight((180, 600))
        d = s.round()
        self.assertEqual([act(d)["item"]] + [f["item"] for f in act(d)["fallback"]],
                         ["Lesser Mana Potion", "Minor Mana Potion", "Mana Potion"])

    def test_once_per_2_min_and_not_above_30_percent_or_out_of_combat(self):
        s = self.fight((250, 1000))
        self.assertEqual(act(s.round())["do"], "use_item")
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "use_item", "the potions' 2 min cooldown")
        s.now[0] += 120
        self.assertEqual(act(s.round())["do"], "use_item")
        s = self.fight((310, 1000))
        self.assertIsNone(s.round()["action"], "31 %: no potion")
        s = Sim()
        s.set("Owenheal", mana=(100, 1000))
        self.assertNotEqual(act(s.round()).get("do"), "use_item", "out of combat: no potion")

    def test_one_not_in_the_bags_is_skipped_for_a_while(self):
        s = self.fight((250, 1000))
        s.game.fail[("use_item", "Mana Potion")] = "ERR you don't have that item"
        d = s.round()
        self.assertEqual([c[1]["item"] for c in s.sent], ["Mana Potion", "Lesser Mana Potion"])
        self.assertTrue(d["result"]["ok"])
        s.now[0] += 120
        d = s.round()
        self.assertEqual((act(d)["item"], [f["item"] for f in act(d)["fallback"]]),
                         ("Lesser Mana Potion", ["Minor Mana Potion"]), "the Mana Potion is left out 10 min")

    def test_no_potion_in_the_bags_the_rule_stops_trying_for_10_min_then_20(self):
        s = self.fight((250, 1000))
        s.game.fail["use_item"] = ABSENT                  # the server's real answer (2026-12-05..08, 100 times)
        d = s.round()
        self.assertEqual(([c[1]["item"] for c in s.sent], d["result"]["ok"]),
                         (["Mana Potion", "Lesser Mana Potion", "Minor Mana Potion"], False))
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "use_item", "none left to try")
        s.now[0] = 1000.0 + 595
        self.assertNotEqual(act(s.round()).get("do"), "use_item", "still off just before 10 min")
        s.now[0] = 1000.0 + 601
        t = s.now[0]
        self.assertEqual(act(s.round()).get("do"), "use_item", "10 min later: tried again")
        s.now[0] = t + 1195
        self.assertNotEqual(act(s.round()).get("do"), "use_item", "the second miss: 20 min")
        s.now[0] = t + 1201
        self.assertEqual(act(s.round()).get("do"), "use_item")

    def test_refused_for_its_cooldown_no_other_potion_that_round(self):
        s = self.fight((250, 1000))
        s.game.fail[("use_item", "Mana Potion")] = "ERR item not ready (on cooldown)"
        d = s.round()
        self.assertEqual(([c[1]["item"] for c in s.sent], d["result"]["ok"]), (["Mana Potion"], False))

    def test_a_heal_for_someone_in_danger_comes_first(self):
        s = self.fight((250, 1000))
        s.set("Owentank", hp=15)
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("cast", "Owenheal/C_fight/C2_danger"))


class OneActionARound(unittest.TestCase):
    def test_dry_run_decides_like_live(self):
        s = Sim()
        s.ex.dry_run = True
        s.set("Owentank", pos=(10, 0, 0))
        self.assertEqual(act(s.round())["do"], "follow")
        self.assertIsNone(s.round()["action"])        # as if the follow had been accepted
        self.assertEqual(s.game.acts(), [])           # nothing sent

    def test_never_more_than_one_action(self):
        s = Sim()
        s.walk_in()
        s.mobs = [mob("m1", (60, 0, 0), attacking="Owentank"), mob("m2", (57, 1, 0), attacking="Owenheal")]
        s.set("Owentank", combat=True, hp=30)
        s.set("Owenheal", attackers=["m2"], hp=40)
        s.set("Owenfrost", hp=15)
        for _ in range(12):
            d = s.round()
            moves = [c for c in s.sent if c[0] != "cast"]
            self.assertLessEqual(len(moves), 1)
            if moves:
                self.assertEqual([c for c in s.sent if c[0] == "cast"], [])  # a move round casts nothing
            self.assertEqual(d["errors"], [])

class MergedData(unittest.TestCase):
    """2026-12-04 merge: line of sight, ground areas, the main's own target, the other guards' marks, skill file."""

    def test_a_safe_spot_without_sight_to_the_main_is_dropped(self):
        s = Sim()
        s.walk_in()                                       # trail x = 0 .. 55
        s.set("Owentank", pos=(55, 0, 0), combat=True)
        s.set("Owenheal", attackers=["m1"])
        s.mobs = [mob("m1", (56, 2, 0), attacking="Owenheal")]
        self.assertEqual(act(s.round())["pos"], [40.0, 0.0, 0.0])
        s.set("Owenheal", attackers=["m1"], pos=(40, 0, 0))
        s.party["Owentank"]["seen_by"] = ["Owenlight"]    # Owenheal's own look does not show the main from there
        d = s.round()
        self.assertEqual(act(d)["do"], "move")
        self.assertNotEqual(act(d)["pos"][0], 40.0)
        self.assertGreaterEqual(abs(act(d)["pos"][0] - 40.0), healer.SAFE_VOID_YD, "its neighbours are void too")

    def test_standing_in_a_hostile_ground_area_counts_as_hit(self):
        s = Sim()
        s.walk_in()
        s.set("Owentank", combat=True)
        s.mobs = [mob("m1", (60, 0, 0), attacking="Owentank")]
        s.party["Owenheal"]["hostile_aoe"] = [{"name": "Poison Cloud", "center": [55.0, 0.0, 0.0], "radius": 8}]
        d = s.round()
        self.assertEqual(d["by"], "Owenheal/C_fight/C3_safe_spot")
        self.assertGreater(55.0 - act(d)["pos"][0], 8 + healer.AOE_MARGIN_YD, "out of the cloud")

    def swp_fight(self, s):
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.mobs = [mob("near", (11, 0, 0), attacking="Owentank"), mob("tgt", (18, 0, 0), attacking="Owentank")]
        for _ in range(3):
            s.round()

    def test_swp_on_the_main_target_first(self):
        s = Sim()
        s.party["Owentank"]["target"] = {"id": "tgt", "name": "Mob tgt"}
        self.swp_fight(s)
        s.party["Owentank"]["target"] = {"id": "tgt", "name": "Mob tgt"}
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (SWP, "tgt"), "18 yd from the main, but its target")

    def test_swp_never_on_a_sheep_and_marks_its_dot(self):
        s = Sim()
        from decide import marks
        base = s.guard.marks_dir
        marks.write("Owenfrost", {"sheep": {"near": 9e9}}, s.now[0], base)
        self.swp_fight(s)
        d = s.round()
        self.assertEqual(act(d)["target"], "tgt", "the sheep next to the main is skipped")
        s.round()                                         # the guard learns the cast and publishes the mark
        self.assertIn("tgt", marks.read_all(s.now[0], base).get("dot", {}))

    def test_heal_amounts_come_from_the_skill_file(self):
        s = Sim()
        s.guard.skills = {"skills": {"Lesser Heal": {"heal": {"1": 100, "2": 200, "3": 300}}}}
        s.set("Owenfrost", hp=69, max_hp=200, pos=(10, 0, 0))   # missing 62: rank 1 (100) covers it with this file
        d = s.round()
        self.assertEqual(act(d)["spell"], LH1)


class Fixes20261204(unittest.TestCase):
    """reviews/review-trees-20261204.md, issue numbers there."""

    def fight(self, s):
        s.mobs = [mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0))

    def test_3_walking_the_main_in_danger_stop_then_the_big_heal(self):
        s = Sim()
        self.fight(s)
        s.walk_yd = 3.0
        s.set("Owenblade", hp=60, pos=(50, 0, 0))   # its trail 22-35 yd: within 28 yd of him and 30 of the main
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 51, 5)])
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C4_heal"), "walking in to Owenblade")
        s.set("Owentank", hp=15, auras=["Weakened Soul"])  # no shield: only the bar heals help
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C2_danger"))
        self.assertEqual(act(d)["pos"], s.guard.memory["walk_track"][-1][1], "a move to where it stands: stop")
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (HEAL, "2136"))

    def test_3_walking_an_instant_first_then_stop_then_the_big_heal(self):
        s = Sim()
        self.fight(s)
        s.walk_yd = 3.0
        s.set("Owenblade", hp=60, pos=(50, 0, 0))   # its trail 22-35 yd: within 28 yd of him and 30 of the main
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 51, 5)])
        s.round()                                         # walking in to Owenblade
        s.set("Owentank", hp=15)
        d = s.round()
        self.assertEqual((act(d)["spell"], [f["spell"] for f in act(d).get("fallback", [])]), (PWS, [RENEW]))
        d = s.round()                                     # the global cooldown: the round goes to stopping
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C2_danger"))
        self.assertEqual(act(s.round())["spell"], HEAL)

    def test_4_no_cast_inside_the_global_cooldown(self):
        s = Sim()
        self.fight(s)
        s.set("Owenheal", hp=80)                          # below its own Renew line (85)
        s.set("Owentank", hp=85)
        self.assertEqual((act(s.round())["spell"], act(s.round()).get("spell")), (RENEW, None),
                         "Renew on the main, then its global cooldown: no cast at all")
        self.assertEqual(s.sent, [])
        self.assertEqual(act(s.round())["spell"], RENEW, "then Renew on itself")

    def test_5_the_walk_in_spot_keeps_off_idle_mobs(self):
        s = Sim()
        s.mobs = [mob("m1", (1, 0, 0), attacking="Owentank"), mob("I1", (-28, 0, 0)), mob("I2", (-27, 2, 0))]
        s.set("Owentank", combat=True)
        s.set("Owenheal", pos=(-50, 0, 0))
        s.set("Owenblade", hp=55)
        # real points: Owenblade walked along a path north of the idle mobs (y = 22) west, down at x = -50 where the
        # healer stands, and back east past them (y = 0): one walked line, so its trail joins the healer's way
        # (Supervisor msg_3430340156c4 C: a teammate's trail counts only when it joins the walker's way)
        s.walked("Owenblade", [(x, 22, 0) for x in range(0, -51, -5)] + [(-50, y, 0) for y in (17, 12, 7)]
                 + [(x, 0, 0) for x in range(-50, 1, 5)])
        d = s.round()
        self.assertEqual(act(d)["do"], "move")
        p = act(d)["pos"]
        for idle in ((-28, 0), (-27, 2)):
            self.assertGreaterEqual(math.dist(p[:2], idle), 15.0)
            self.assertGreaterEqual(S.seg_dist(idle, (-50, 0), p[:2]), 10.0, "the walk passes it")
        self.assertLessEqual(math.dist(p[:2], (0, 0)), healer.SAFE_ANCHOR_YD, "within 30 yd of the main (issue 9)")

    def test_5_no_clear_spot_no_walk_an_instant_instead(self):
        s = Sim()
        s.mobs = [mob("m1", (1, 0, 0), attacking="Owentank"), mob("I1", (-45, 0, 0))]  # 5 yd from Owenheal
        s.set("Owentank", combat=True)
        s.set("Owenheal", pos=(-50, 0, 0))
        s.set("Owenblade", hp=55, pos=(-12, 0, 0))       # 38 yd: every walk to him passes I1
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("spell"), act(d).get("target")), ("cast", RENEW, "2139"))
        self.assertIn("no walk", act(d)["why"])

    def test_8_a_sheep_on_the_healer_is_no_attacker(self):
        s = Sim()
        s.walk_in()                                       # trail x = 0 .. 55
        s.set("Owentank", pos=(60, 0, 0), combat=True, hp=60)
        s.set("Owenheal", pos=(55, 0, 0), combat=True, attackers=["B"])
        s.mobs = [mob("A", (61, 0, 0), attacking="Owentank"), mob("B", (53, 3, 0), attacking="Owenheal")]
        from decide import marks
        marks.write("Owenfrost", {"sheep": {"B": s.now[0] + 30}}, s.now[0], s.guard.marks_dir)
        got = [act(s.round()) for _ in range(12)]
        self.assertFalse([a for a in got if a.get("do") == "move"], "a sheep keeps its last victim: no safe spot run")
        self.assertNotIn(FADE, [a.get("spell") for a in got])
        self.assertIn(HEAL, [a.get("spell") for a in got], "it heals the main standing")

    def test_8_the_safe_spot_keeps_the_idle_distance_from_a_sheep(self):
        s = Sim()
        s.walk_in()
        s.set("Owentank", pos=(55, 0, 0), combat=True)
        s.set("Owenheal", attackers=["X"])
        s.mobs = [mob("X", (56, 2, 0), attacking="Owenheal"), mob("S", (40, 3, 0), attacking="Owenfrost")]
        from decide import marks
        marks.write("Owenfrost", {"sheep": {"S": s.now[0] + 30}}, s.now[0], s.guard.marks_dir)
        d = s.round()
        if act(d).get("do") == "move":
            self.assertGreaterEqual(math.dist(act(d)["pos"][:2], (40, 3)), healer.SAFE_IDLE_MOB_YD)
        self.assertNotEqual(act(d).get("pos"), [40.0, 0.0, 0.0], "the spot next to the sheep is not taken")

    def test_9_attacked_no_walk_to_a_far_mate_renew_from_here(self):
        # no walked point qualifies as a safe spot (the tank's is next to Y, Owenblade's next to the idle Z, the others
        # stand where Owenheal stands), the main 20 yd off: no safe spot, no Fade
        s = Sim()
        s.mobs = [mob("X", (1, 0, 0), attacking="Owenheal"), mob("Y", (21, 0, 0), attacking="Owentank"),
                  mob("Z", (39, 5, 0))]
        s.set("Owentank", combat=True, pos=(20, 0, 0))
        s.set("Owenheal", attackers=["X"])
        s.set("Owenblade", hp=70, pos=(38, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("spell"), act(d).get("target")), (RENEW, "2139"), "36-40 yd: Renew, no walk")
        s = Sim()
        s.mobs = [mob("X", (1, 0, 0), attacking="Owenheal"), mob("Y", (21, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(20, 0, 0))
        s.set("Owenheal", attackers=["X"])
        s.set("Owenblade", hp=70, pos=(60, 0, 0))
        for _ in range(4):
            self.assertNotEqual(act(s.round()).get("do"), "move")

    def test_9_settled_on_a_safe_spot_no_walk_for_6_s(self):
        s = Sim()
        s.walk_in()
        s.set("Owentank", pos=(60, 0, 0), combat=True)
        s.set("Owenblade", pos=(100, 0, 0), combat=True, hp=70)
        s.set("Owenheal", pos=(55, 0, 0), combat=True, attackers=["X"])
        s.mobs = [mob("A", (61, 0, 0), attacking="Owentank"), mob("X", (56, 1, 0), attacking="Owenheal"),
                  mob("Z", (101, 0, 0), attacking="Owenblade")]
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"][0]), ("move", 40.0))
        s.set("Owenheal", pos=(40, 0, 0), attackers=[])  # there; X is gone
        s.mobs = [s.mobs[0], s.mobs[2]]
        rounds = [act(s.round()) for _ in range(8)]
        early = [a for a in rounds[:6] if a.get("do") == "move"]
        self.assertFalse(early, f"6 s on the safe spot before walking to anybody: {rounds}")
        late = [a for a in rounds[6:] if a.get("do") == "move"]
        for a in late:
            self.assertLessEqual(math.dist(a["pos"][:2], (60, 0)), healer.SAFE_ANCHOR_YD, "a walk-in spot near the main")

    def test_17_drinking_heals_only_below_40(self):
        s = Sim()
        s.set("Owenfrost", hp=60, pos=(10, 0, 0))
        s.set("Owenheal", auras=["Drink"])
        d = s.round()
        self.assertNotEqual(act(d).get("do"), "cast", "a cast would end the drink")
        s.set("Owenfrost", hp=35)
        self.assertEqual(act(s.round()).get("target"), "2138")

    def test_18_a_downranked_heal_holds_for_its_own_cast_time(self):
        s = Sim()
        s.set("Owenfrost", hp=69, max_hp=200, pos=(10, 0, 0))   # Lesser Heal rank 2: 2.0 s (rank 3: 2.5 s)
        d = s.round()
        self.assertEqual(act(d)["spell"], LH2)
        s.round()
        self.assertAlmostEqual(s.guard.memory["busy_until"] - 1000.0, 2.0)


class UnreachableDangerDoesNotFreeze(unittest.TestCase):
    """Fix-round review item 2: a teammate in danger out of reach with no clear spot to walk to made C2 HOLD every
    round, so the tank 5 yd away was not healed and a hit healer never went to its safe spot."""

    def fight(self):
        s = Sim()
        s.mobs = [mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0), hp=55)
        s.set("Owenblade", pos=(60, 0, 0), hp=15)                        # in danger, 60 yd away
        return s

    def test_no_clear_spot_falls_through_to_the_tank(self):
        s = self.fight()
        with mock.patch.object(healer, "approach_spot", lambda c, p: None):
            ds = [s.round() for _ in range(3)]
        self.assertFalse([d for d in ds if d["by"] == "Owenheal/C_fight/C2_danger" and not d["action"]],
                         [(d["by"], d["action"]) for d in ds])
        self.assertIn("2136", [act(d).get("target") for d in ds], "the tank 5 yd away gets a heal")

    def test_36_to_40_yd_gets_renew_when_the_shield_is_out(self):
        s = self.fight()
        s.set("Owenblade", pos=(38, 0, 0), hp=15, auras=["Weakened Soul"])  # no shield; Renew reaches 40 yd
        with mock.patch.object(healer, "approach_spot", lambda c, p: None):
            d = s.round()
        self.assertEqual((act(d).get("spell"), act(d).get("target")), (RENEW, "2139"), (d["by"], d["action"]))


class PartyBuffs(unittest.TestCase):
    """Out of combat (Supervisor for the user 2026-12-08, audit H1 / H6): a missing Power Word: Fortitude on one of the
    five (Owentank, Owenheal, Owenlight, Owenfrost, Owenblade; by id, its own id on itself), else Inner Fire on itself
    (no target); mana >= 60 %, not drinking; one cast with the others needed as fallbacks; not landed -> back off."""

    def sim(self, missing=(), inner=True):
        s = Sim(book=PRIEST_BUFFS)
        for n in IDS:
            auras = [] if n in missing else ["Power Word: Fortitude"]
            if n == "Owenheal" and inner:
                auras.append("Inner Fire")
            s.set(n, auras=auras)
        return s

    def rotation(self, s):
        return [r for r in (json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines())
                if r.get("rotation")]

    def test_fortitude_in_order_by_id_the_others_as_fallbacks(self):
        s = self.sim(missing=tuple(IDS))
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"], act(d)["target"]), ("Owenheal/B_out_of_combat/buffs", FORT, "2136"))
        self.assertEqual([(f["spell"], f.get("target")) for f in act(d)["fallback"]],
                         [(FORT, "2137"), (FORT, "2135"), (FORT, "2138"), (FORT, "2139")])
        self.assertEqual(s.sent, [("cast", {"spell": FORT, "target": "2136"})], "one cast a round, the top rank")

    def test_on_itself_with_its_own_id(self):
        s = self.sim(missing=("Owenheal",))
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (FORT, "2137"))
        self.assertEqual(s.sent, [("cast", {"spell": FORT, "target": "2137"})], "range 30: never without a target")

    def test_inner_fire_on_itself_without_a_target(self):
        s = self.sim(inner=False)
        d = s.round()
        self.assertEqual((d["by"], act(d)["spell"]), ("Owenheal/B_out_of_combat/buffs", INNER))
        self.assertNotIn("target", act(d))
        self.assertEqual(s.sent, [("cast", {"spell": INNER})], "range 0: no target")

    def test_fortitude_before_inner_fire(self):
        s = self.sim(missing=("Owenblade",), inner=False)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], [f["spell"] for f in act(d)["fallback"]]),
                         (FORT, "2139", [INNER]))

    def test_nothing_missing_the_follow_goes_on(self):
        s = self.sim()
        s.set("Owentank", pos=(10, 0, 0))
        d = s.round()
        self.assertEqual((d["by"], act(d)["do"], act(d)["target"]), ("Owenheal/B_out_of_combat/follow_main", "follow", "2136"))

    def test_in_the_global_cooldown_the_follow_goes_on(self):
        s = self.sim(missing=tuple(IDS))
        s.set("Owentank", pos=(10, 0, 0))
        self.assertEqual(act(s.round())["spell"], FORT)
        d = s.round()                                     # 1 s later: inside the 1.5 s global cooldown
        self.assertEqual((d["by"], act(d)["do"]), ("Owenheal/B_out_of_combat/follow_main", "follow"))

    def test_a_heal_below_70_comes_first(self):
        s = self.sim(missing=tuple(IDS))
        s.set("Owenfrost", hp=60, max_hp=200, pos=(10, 0, 0))
        d = s.round()
        self.assertEqual(d["by"], "Owenheal/B_out_of_combat/heal_below_70")

    def test_not_in_a_fight(self):
        s = self.sim(missing=tuple(IDS), inner=False)
        s.set("Owentank", combat=True, pos=(10, 0, 0))
        s.mobs = [mob("m1", (12, 0, 0), attacking="Owentank")]
        for _ in range(4):
            d = s.round()
            self.assertNotIn(act(d).get("spell"), (FORT, INNER), d["by"])
            self.assertTrue(d["by"].startswith("Owenheal/C_fight"), d["by"])

    def test_not_while_drinking(self):
        s = self.sim(missing=tuple(IDS))
        s.set("Owenheal", auras=["Drink"])
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "cast")

    def test_mana_floor_60(self):
        s = self.sim(missing=tuple(IDS))
        s.set("Owenheal", mana=(590, 1000))
        for _ in range(3):
            self.assertNotEqual(act(s.round()).get("do"), "cast", "59 %: no buff")
        s.set("Owenheal", mana=(600, 1000))
        self.assertEqual(act(s.round()).get("spell"), FORT, "60 %")

    def test_out_of_30_yd_or_dead_skipped(self):
        s = self.sim(missing=("Owentank", "Owenlight", "Owenfrost"))
        s.set("Owentank", pos=(31, 0, 0))                  # out of 30 yd
        s.set("Owenlight", alive=False)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"], act(d).get("fallback")), (FORT, "2138", None))

    def test_not_landed_backs_off_10_s_doubling(self):
        s = self.sim(missing=("Owentank",))
        casts = []
        for _ in range(45):
            t = s.now[0]
            d = s.round()
            if act(d).get("spell") == FORT:
                casts.append(t - 1000.0)
        self.assertEqual(casts, [0.0, 11.0, 32.0], "a miss waits 10 s, the next 20 s (judged on the next status)")
        missed = [r for r in self.rotation(s) if r["rotation"] == "buff_missed"]
        self.assertEqual([(r["spell"], r["target"], r["misses"], r["retry_in_s"]) for r in missed][:2],
                         [("Power Word: Fortitude", "Owentank", 1, 10.0), ("Power Word: Fortitude", "Owentank", 2, 20.0)])

    def test_landed_logged_and_not_cast_again(self):
        s = self.sim(missing=("Owentank",))
        s.set("Owentank", pos=(10, 0, 0))
        self.assertEqual(act(s.round()).get("spell"), FORT)
        s.set("Owentank", auras=["Power Word: Fortitude"])  # on him in the next status read
        for _ in range(5):
            self.assertNotEqual(act(s.round()).get("spell"), FORT)
        landed = [r for r in self.rotation(s) if r["rotation"] == "buff_landed"]
        self.assertEqual([(r["spell"], r["target"]) for r in landed], [("Power Word: Fortitude", "Owentank")])

    def test_a_member_out_of_sight_is_skipped_10_s(self):
        s = self.sim(missing=("Owentank", "Owenlight"))
        s.game.fail[("cast", FORT)] = "ERR no line of sight to target"
        s.round()                                         # both refused for sight (the fallback too)
        s.game.fail.clear()
        for _ in range(8):
            self.assertNotEqual(act(s.round()).get("spell"), FORT, "both skipped 10 s")
        casts = [act(s.round()).get("target") for _ in range(4)]
        self.assertIn("2136", casts)

    def test_a_member_whose_status_is_not_read_again_gets_no_recast(self):
        """Review item 1: the cast waits for its landing check (the first status of him after it); a status that is not
        read again (status_age_s keeps growing) leaves it pending until it is dropped after PARTY_BUFF_BACKOFF_MAX_S,
        not a new Fortitude every PARTY_BUFF_VERIFY_S."""
        s = self.sim(missing=("Owentank",))
        read_t = s.now[0] - 0.2                           # its last status read, never again
        casts = []
        for _ in range(70):
            s.party["Owentank"]["status_age_s"] = round(s.now[0] - read_t, 3)
            t = s.now[0]
            if act(s.round()).get("spell") == FORT:
                casts.append(t - 1000.0)
        self.assertEqual(casts, [0.0, 61.0], "pending 60 s, then once more")

    def test_the_rule_sits_after_the_heal_and_before_the_follow(self):
        b = next(n for n in healer.TREE.children if n.name == "B_out_of_combat")
        self.assertEqual([n.name for n in b.children], ["casting", "heal_below_70", "W_handoff", "buffs", "follow_stalled",
                                                         "follow_main"],
                         "the water hand-off (2026-12-08) after the heal, before the buffs")
        t = next(n for n in healer.TREE.children if n.name == "T_travel")
        self.assertNotIn("buffs", [n.name for n in t.children], "travelling, hold fire is a fight: no buffs")

    def test_inner_fire_not_landed_backs_off_30_s(self):
        s = self.sim(inner=False)
        casts = []
        for _ in range(40):
            t = s.now[0]
            if act(s.round()).get("spell") == INNER:
                casts.append(t - 1000.0)
        self.assertEqual(casts, [0.0, 32.0], "missed (judged 1.5 s after it): 30 s off (shared.self_buff_check)")
        missed = [r for r in self.rotation(s) if r["rotation"] == "buff_missed"]
        self.assertEqual((missed[0]["spell"], missed[0]["retry_in_s"]), ("Inner Fire", 30.0))


if __name__ == "__main__":
    unittest.main()
