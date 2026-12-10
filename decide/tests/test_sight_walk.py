"""In a fight, out of sight of the one it heals: walk to where he stands instead of the server follow (Supervisor
msg_e36503f2ceac A, 2026-12-10).

Live 2026-12-10, Thunder Axe Fortress (Desolace), the live tree's logs/decide_Owenheal.jsonl and longmove.jsonl:
00:39:53 Renew and 00:39:54 Heal / Lesser Heal / Renew on Owentank (78 %, 58 %) refused "no line of sight"; 00:39:55
C4_heal "Owentank 58%: no line of sight, follow him" (spot follow, 31 yd), accepted, and Owenheal stood on
(-347.3, 1762.8, 138.4) until the follow ended 6 s later ("gone": the tank died, longmove 00:40:01 "Owentank（dead）").
00:41:35 the same with C2_danger on Owenblade 6.6 yd off, 3 s. move_to from that very spot walked: 00:41:29 the retreat
8 yd, 00:41:50 the safe spot 26 yd in 5 s (arrived 00:41:55). The Sims here move Owenheal only for an accepted
move_to, as the server did that day; the old rule's follow left it where it stood.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import unittest

from decide.tests.test_healer import HEAL, LH1, LH2, LH3, PWS, RENEW, Sim, act, mob
from decide.trees import healer

HEALER_AT = (-347.3, 1762.8, 138.4)       # where Owenheal stood 00:39:42 .. 00:41:50
TANK_AT = (-339.5, 1732.9, 140.1)         # Owentank's halt 00:40:01 (longmove), 31 yd from Owenheal
SIGHT = "ERR no line of sight to target"


def spots(s, event):
    lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
    return [x for x in lines if x["spot"] == event]


def blocked(s, *spells):
    for spell in spells:
        s.game.fail[("cast", spell)] = SIGHT


class Thunder_Axe_00_39_55(unittest.TestCase):
    """C4_heal/los: Owentank 31 yd off out of sight."""

    def scene(self):
        s = Sim()
        s.walk_yd = 5.2                                  # 26 yd in 5 s, as the 00:41:50 move_to
        s.mobs = [mob("m1", (-338.6, 1731.3, 140.1), attacking="Owentank")]
        s.set("Owenheal", pos=HEALER_AT)
        s.set("Owentank", combat=True, pos=TANK_AT, hp=78, max_hp=654)
        for n in ("Owenlight", "Owenblade", "Owenfrost"):   # in the fight too, full hp: nobody else to heal
            s.set(n, combat=True, pos=(-341.0, 1734.0, 140.1))
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        return s

    def test_it_walks_to_the_tank_and_gets_there(self):
        s = self.scene()
        d = s.round()                                    # 00:39:53 Renew: no line of sight
        self.assertEqual((act(d)["spell"], d["result"]["ok"]), (RENEW, False))
        # 58 % live; 70 % here: the Sim's loss rate from one round (78 -> 58) would make it C2's danger
        s.set("Owentank", combat=True, pos=TANK_AT, hp=70, max_hp=654)
        d = s.round()                                    # 00:39:54 Heal, Lesser Heal, Renew: no line of sight
        self.assertEqual((act(d)["spell"], d["result"]["ok"]), (HEAL, False))
        d = s.round()                                    # 00:39:55: walk to where he stands (it was a follow)
        self.assertEqual((act(d)["do"], act(d)["pos"], d["by"]), ("move", list(TANK_AT), "Owenheal/C_fight/C4_heal"))
        self.assertIn("no line of sight, walk to him", act(d)["why"])
        (f,) = spots(s, "follow")
        self.assertEqual((f["rule"], f["target"], f["how"], f["to"], f["at"]),
                         ("C4_heal/los", "Owentank", "walk", list(TANK_AT), list(HEALER_AT)))
        self.assertAlmostEqual(f["yd"], 31.0, delta=0.5)
        gaps = []
        for _ in range(6):                               # walking to him: it really moves (the follow did not)
            gaps.append(math.dist(s.party["Owenheal"]["pos"][:2], TANK_AT[:2]))
            d = s.round()
            if spots(s, "follow_end"):
                break
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        self.assertLess(gaps[-1], 31.0 - 20)
        (e,) = spots(s, "follow_end")
        self.assertEqual((e["why"], e["how"]), ("close", "walk"))
        self.assertLess(e["after_s"], healer.LOS_FOLLOW_MAX_S)
        self.assertNotIn("follow", [c[0] for c in s.game.acts()], "no server follow in the whole fight")

    def test_the_tank_dies_on_the_way_the_walk_ends_gone(self):
        """00:40:01 the follow ended "gone" (Owentank dead): the walk ends the same way, with a stop where it is."""
        s = self.scene()
        s.round()
        s.set("Owentank", combat=True, pos=TANK_AT, hp=70, max_hp=654)
        s.round()
        self.assertEqual(act(s.round())["do"], "move")
        s.round()
        s.set("Owentank", pos=TANK_AT, hp=0, alive=False)
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C1_sight_follow"))
        self.assertEqual(act(d)["pos"], [round(v, 2) for v in s.party["Owenheal"]["pos"]], "a stop where it stands")
        self.assertIn("gone", act(d)["why"])
        (e,) = spots(s, "follow_end")
        self.assertEqual((e["why"], e["how"]), ("gone", "walk"))


class Thunder_Axe_00_41_35(unittest.TestCase):
    """C2_danger/los: Owenblade in danger 6.6 yd off out of sight (the follow on him did not move Owenheal for 3 s)."""

    def test_it_walks_to_owenblade(self):
        blade = (-353.0, 1759.5, 139.0)                  # 6.6 yd from Owenheal
        s = Sim()
        s.walk_yd = 5.2
        s.mobs = [mob("m1", (-354.0, 1758.8, 139.0), attacking="Owenblade")]
        s.set("Owenheal", pos=HEALER_AT)
        s.set("Owentank", combat=True, pos=(-338.0, 1733.0, 140.1))
        s.set("Owenblade", combat=True, pos=blade, hp=15)
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        d = s.round()                                    # 00:41:34 Power Word: Shield, Heal, Lesser Heal: no sight
        self.assertEqual((d["by"], d["result"]["ok"]), ("Owenheal/C_fight/C2_danger", False))
        d = s.round()                                    # 00:41:35: walk to where he stands (it was a follow)
        self.assertEqual((act(d)["do"], act(d)["pos"], d["by"]), ("move", list(blade), "Owenheal/C_fight/C2_danger"))
        (f,) = spots(s, "follow")
        self.assertEqual((f["rule"], f["target"], f["yd"], f["how"]), ("C2_danger/los", "Owenblade", 6.6, "walk"))
        s.game.fail.clear()
        d = s.round()                                    # there (1.4 yd): close, the walk is over; the heal at once
        (e,) = spots(s, "follow_end")
        self.assertEqual((e["why"], e["how"]), ("close", "walk"))
        self.assertEqual((act(d)["do"], act(d)["target"]), ("cast", "2139"))


class EndsAsTheFollowDid(unittest.TestCase):
    """The walk ends as the follow ended (Supervisor msg_e36503f2ceac A): sees him, close, timeout, gone (C1, in
    test_healer / above); refused, broken, fight over (prepare, sight_walk_lost)."""

    def test_the_fight_ends_while_walking(self):
        s = Sim()
        s.mobs = [mob("m1", (21, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(20, 0, 0), hp=60, max_hp=654)
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        s.round()
        self.assertEqual(act(s.round())["do"], "move")
        s.mobs = []
        s.set("Owentank", combat=False, pos=(20, 0, 0), hp=60, max_hp=654)
        for _ in range(5):                               # FIGHT_CALM_S without anyone fighting: over
            s.round()
            if spots(s, "follow_end"):
                break
        (e,) = spots(s, "follow_end")
        self.assertEqual((e["why"], e["how"]), ("fight over", "walk"))
        self.assertNotIn("los_follow", s.guard.memory)

    def lost(self, action, result, t=1001.0):
        class C:
            pass
        c = C()
        c.last = {"action": action, "result": result, "t": t}
        return healer.sight_walk_lost(c, {"t": 1000.0, "to": [20.0, 0.0, 0.0]})

    def test_what_ends_it(self):
        mine, other = {"do": "move", "pos": [20.0, 0.0, 0.0]}, {"do": "move", "pos": [3.0, 0.0, 0.0]}
        self.assertIsNone(self.lost(mine, {"ok": True}))
        self.assertEqual(self.lost(mine, {"ok": False, "error": "x"}), "refused")
        self.assertEqual(self.lost(other, {"ok": True}), "broken")
        self.assertEqual(self.lost(other, {"ok": None, "dry_run": True}), "broken", "a dry run counts as accepted")
        self.assertIsNone(self.lost(other, {"ok": False}), "a refused other walk moved nothing")
        self.assertEqual(self.lost({"do": "follow", "target": "2136"}, {"ok": True}), "broken")
        self.assertIsNone(self.lost({"do": "cast", "spell": RENEW, "target": "2136"}, {"ok": True}))
        self.assertIsNone(self.lost({"do": "stop_follow"}, {"ok": True}))
        self.assertIsNone(self.lost(other, {"ok": True}, t=999.0), "an action from before the walk began")

    def test_no_cast_bar_while_walking_to_him_even_once_that_walk_stuck(self):
        """As while the follow was on: walking to him counts as walking for the rules below (instants only, or stop
        first for a bar), also in the rounds after walk_state found the walk stuck (memory["move"] gone)."""
        s = Sim()
        s.mobs = [mob("m1", (21, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(20, 0, 0), hp=60, max_hp=654)
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        s.round()
        self.assertEqual(act(s.round())["do"], "move")
        s.round()
        s.round()                                        # walk_yd 0: two rounds without a step, the walk is stuck
        self.assertIsNone(s.guard.memory.get("move"))
        self.assertIn("los_follow", s.guard.memory)
        s.game.fail.clear()
        s.mobs = s.mobs + [mob("m2", (31, 0, 0), attacking="Owenfrost")]
        s.set("Owenfrost", combat=True, pos=(30, 0, 0), hp=15, auras=["Weakened Soul", "Renew"])   # no instant for him
        d = s.round()
        self.assertEqual((act(d)["do"], d["by"]), ("move", "Owenheal/C_fight/C2_danger"))
        self.assertIn("stop walking for", act(d)["why"])


if __name__ == "__main__":
    unittest.main()
