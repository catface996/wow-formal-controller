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

from decide.tests.test_healer import DP, HEAL, LH1, LH2, LH3, PWS, RENEW, Sim, act, mob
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
        walk = "Owentank out of sight, 20 yd: walk to him"
        mine, other = {"do": "move", "pos": [20.0, 0.0, 0.0], "why": walk}, {"do": "move", "pos": [3.0, 0.0, 0.0]}
        self.assertIsNone(self.lost(mine, {"ok": True}))
        self.assertIsNone(self.lost(dict(mine, why="Owentank 60%: no line of sight, walk to him"), {"ok": True}),
                          "the walk's first move")
        self.assertEqual(self.lost(mine, {"ok": False, "error": "x"}), "refused")
        self.assertEqual(self.lost(other, {"ok": True}), "broken")
        self.assertEqual(self.lost(other, {"ok": None, "dry_run": True}), "broken", "a dry run counts as accepted")
        self.assertIsNone(self.lost(other, {"ok": False}), "a refused other walk moved nothing")
        self.assertEqual(self.lost({"do": "follow", "target": "2136"}, {"ok": True}), "broken")
        self.assertIsNone(self.lost({"do": "cast", "spell": RENEW, "target": "2136"}, {"ok": True}))
        self.assertIsNone(self.lost({"do": "stop_follow"}, {"ok": True}))
        self.assertIsNone(self.lost(other, {"ok": True}, t=999.0), "an action from before the walk began")

    def test_another_rules_stop_on_the_walks_point_is_not_the_walks(self):
        """review-small2-followup-20261210 item 1 (b), Supervisor msg_19a5fe3bbf60: standing on the walk's point,
        C2's stop where it stands is a move to that very point; it is another rule's move (its why is not the walk's)
        and ends the walk ("broken") like any other; refused, it moved nothing."""
        stop = {"do": "move", "pos": [20.0, 0.0, 0.0], "why": "danger Owenheal 15% (3 s: 15%): stop walking for Heal"}
        self.assertEqual(self.lost(stop, {"ok": True}), "broken")
        self.assertIsNone(self.lost(stop, {"ok": False, "error": "x"}))
        self.assertEqual(self.lost({"do": "move", "pos": [20.0, 0.0, 0.0]}, {"ok": True}), "broken", "no why: not its")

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

    def test_switching_to_another_ends_the_first_walk_with_a_line(self):
        """review-small2-20261210 item 5 (the reviewer's r2): walking to Owenfrost out of sight, Owentank falls into
        danger out of sight too: the walk switches to him, and the walk to Owenfrost ends with its own follow_end
        line ("switch to Owentank") before his follow line."""
        s = Sim()
        s.walk_yd = 1.0
        s.mobs = [mob("m1", (21, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(20, 0, 0), hp=90, max_hp=654)
        s.set("Owenfrost", combat=True, pos=(-20, 0, 0), hp=50, max_hp=372)
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        s.round()                                        # Owenfrost: every spell fails for sight
        d = s.round()
        self.assertEqual((act(d)["do"], act(d)["pos"]), ("move", [-20.0, 0.0, 0.0]))
        s.set("Owentank", combat=True, pos=(20, 0, 0), hp=15, max_hp=654)
        out = [s.round() for _ in range(3)]              # his instants fail for sight, then the walk to him
        moved = [d for d in out if act(d).get("do") == "move" and act(d)["pos"] == [20.0, 0.0, 0.0]]
        self.assertTrue(moved, [d["by"] for d in out])
        self.assertEqual(moved[0]["by"], "Owenheal/C_fight/C2_danger")
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        seq = [(x["spot"], x["target"], x.get("why")) for x in lines if x["spot"] in ("follow", "follow_end")]
        self.assertEqual([x[:2] for x in seq], [("follow", "Owenfrost"), ("follow_end", "Owenfrost"),
                                                ("follow", "Owentank")])
        self.assertEqual(seq[1][2], "switch to Owentank")
        self.assertEqual(s.guard.memory["los_follow"]["name"], "Owentank")


class HeKeepsMoving(unittest.TestCase):
    """review-small2-20261210 item 1: the walk's re-send is sight_follow's, in C2_danger's / C4_heal's place, no longer
    C1's (C1 comes before C2_danger and C3_safe_spot): while the one it walks to keeps moving (6 yd a round, more than
    MOVE_SAME_YD from where each move went), Owenheal itself in danger or hit gets Desperate Prayer / the safe spot on
    the 4th round, as on 8d24529 with the server follow (a090135: C1 re-sent the walk rounds 3-9, neither came).
    The reviewer's probe (%TEMP%/s2rev/probe_c1.py): Owentank 20 yd off out of sight, the walk begins round 1, he
    moves from round 3, Owenheal walks 5 yd a round."""

    def scene(self):
        s = Sim()
        s.walk_yd = 5.0
        s.set("Owenheal", pos=(0.0, 0.0, 0.0))
        s.set("Owentank", combat=True, pos=(20.0, 0.0, 0.0), hp=60, max_hp=654)
        for n in ("Owenlight", "Owenblade", "Owenfrost"):
            s.set(n, combat=True, pos=(-5.0, 0.0, 0.0))
        s.mobs = [mob("m1", (21.0, 0.0, 0.0), attacking="Owentank")]
        blocked(s, HEAL, LH3, RENEW, LH2, LH1, PWS)
        return s

    def run_rounds(self, case, n=10):
        s, ty, out = self.scene(), 0.0, []
        for k in range(n):
            if k >= 3:                                   # he moves on, 6 yd a round
                ty += 6.0
                s.set("Owentank", combat=True, pos=(20.0, ty, 0.0), hp=60, max_hp=654)
                s.mobs = [m for m in s.mobs if m["id"] != "m1"] + [mob("m1", (21.0, ty, 0.0), attacking="Owentank")]
            if k == 4 and case == "danger":
                s.set("Owenheal", hp=15)
            if k >= 4 and case == "attacked":            # a mob hits Owenheal; Owenlight's trail gives safe spots
                if k == 4:
                    s.walked("Owenlight", [(-5.0, -10.0, 0.0), (-5.0, -20.0, 0.0), (-8.0, -25.0, 0.0)])
                p = s.party["Owenheal"]["pos"]
                s.mobs = [m for m in s.mobs if m["id"] != "m2"] + [mob("m2", (p[0] + 1, p[1], p[2]),
                                                                       attacking="Owenheal")]
                s.set("Owenheal", attackers=["m2"])
            out.append(s.round())
        return s, out

    def test_the_walk_keeps_up_with_him_in_c4s_place(self):
        s, out = self.run_rounds(None, 4)
        self.assertEqual((act(out[1])["do"], act(out[1])["pos"], out[1]["by"]),
                         ("move", [20.0, 0.0, 0.0], "Owenheal/C_fight/C4_heal"))
        self.assertEqual((act(out[3])["do"], act(out[3])["pos"], out[3]["by"]),
                         ("move", [20.0, 6.0, 0.0], "Owenheal/C_fight/C4_heal"), "re-sent by the rule that walks")
        self.assertIn("Owentank out of sight, 12 yd: walk to him", act(out[3])["why"])
        self.assertEqual(s.guard.memory["los_follow"]["to"], [20.0, 6.0, 0.0])
        self.assertNotIn("Owenheal/C_fight/C1_sight_follow", [d["by"] for d in out])

    def test_itself_in_danger_desperate_prayer_on_the_4th_round(self):
        _s, out = self.run_rounds("danger")
        self.assertEqual((out[4]["by"], act(out[4])["do"], act(out[4]).get("spell")),
                         ("Owenheal/C_fight/C2_danger", "cast", DP))
        self.assertTrue(all(d["by"] == "Owenheal/C_fight/C2_danger" for d in out[4:]), [d["by"] for d in out[4:]])
        self.assertFalse([d for d in out[4:] if "walk to him" in (act(d).get("why") or "")])

    def test_hit_the_safe_spot_on_the_4th_round(self):
        s, out = self.run_rounds("attacked")
        self.assertEqual((out[4]["by"], act(out[4])["do"]), ("Owenheal/C_fight/C3_safe_spot", "move"))
        self.assertNotIn("los_follow", s.guard.memory, "the safe spot's move ended the walk to him")
        (e,) = spots(s, "follow_end")
        self.assertEqual(e["why"], "broken")
        self.assertFalse([d for d in out[4:] if "walk to him" in (act(d).get("why") or "")])


class OnlyOn(dict):
    """FakeGame.fail for these spells only when the cast is on tid (one id, or several), the call being answered is
    the game's last."""

    def __init__(self, game, tid, spells):
        super().__init__()
        self.game, self.tids, self.spells = game, {tid} if isinstance(tid, str) else set(tid), set(spells)

    def get(self, k, d=None):
        if isinstance(k, tuple) and k[0] == "cast" and k[1] in self.spells:
            return SIGHT if str(self.game.calls[-1][1].get("target")) in self.tids else None
        return dict.get(self, k, d)


class AtThePointItWalkedTo(unittest.TestCase):
    """review-small2-followup-20261210 item 1 (Supervisor msg_19a5fe3bbf60): walking to Owentank out of sight, he moves
    on 3 yd a round and nobody sends the walk again (C2_danger walks only to whom it heals, C4_heal to nobody while
    someone is in danger or Owenheal is hit), so Owenheal gets to the point it walked to and stands there. c195e20 kept
    that walk on (flags["walking"]: no cast bar) until LOS_FOLLOW_MAX_S: C2's stop where it stands was a move to the
    walk's own point, which sight_walk_lost took for the walk's. Now C1 ends it "arrived" there (a), and that stop is
    another rule's move (b). The reviewer's probe (%TEMP%/s2fu/probes/probe_arrive.py): 20 yd, only his casts fail for
    sight, Owenheal walks 5 yd a round, he moves from round 5, the trouble from round 7."""

    def scene(self, tank_z=0.0):
        s = Sim()
        s.walk_yd = 5.0
        s.set("Owenheal", pos=(0.0, 0.0, 0.0))
        s.set("Owentank", combat=True, pos=(20.0, 0.0, tank_z), hp=60, max_hp=654)
        for n in ("Owenlight", "Owenblade", "Owenfrost"):
            s.set(n, combat=True, pos=(-5.0, 0.0, 0.0))
        s.game.fail = OnlyOn(s.game, "2136", (HEAL, LH1, LH2, LH3, PWS, RENEW))
        return s

    def run_rounds(self, s, at7, n=14, tank_z=0.0):
        ty, out = 0.0, []
        for k in range(n):
            if k >= 5:
                ty += 3.0
                s.set("Owentank", combat=True, pos=(20.0, ty, tank_z), hp=60, max_hp=654)
            s.mobs = [mob("m1", (21.0, ty, tank_z), attacking="Owentank")]
            if k >= 7:
                at7(s)
            out.append(s.round())
        return out

    def test_itself_at_15_percent_heal_4_rounds_after_desperate_prayer(self):
        """c195e20: Desperate Prayer round 7, then the shield and 8 stops on the walk's point, the Heal round 17 (after
        the 10 s timeout); a090135 (C1 re-sent the walk): Desperate Prayer round 8, the Heal round 12. Now the Heal 4
        rounds after Desperate Prayer, as on a090135; with his z 0.4 higher (the stop is not on the walk's point) it
        was so on c195e20 already."""
        for z in (0.0, 0.4):
            with self.subTest(tank_z=z):
                s = self.scene(z)
                out = self.run_rounds(s, lambda s: s.set("Owenheal", hp=15), tank_z=z)
                dp = next(i for i, d in enumerate(out) if act(d).get("spell") == DP)
                heal = next(i for i, d in enumerate(out) if i > dp and act(d).get("spell") == HEAL)
                self.assertEqual(out[dp]["by"], "Owenheal/C_fight/C2_danger")
                self.assertEqual((out[heal]["by"], heal - dp), ("Owenheal/C_fight/C2_danger", 4))
                self.assertNotEqual(act(out[heal]).get("target"), "2136", "on itself")
                whys = [e["why"] for e in spots(s, "follow_end")]
                self.assertNotIn("timeout", whys)
                if z == 0.0:
                    self.assertEqual(whys[-1], "arrived")
                self.assertNotIn("los_follow", s.guard.memory)

    def test_another_in_danger_out_of_reach_a_heal_for_the_next_one(self):
        """(a) on its own: Owenfrost falls to 15 % 60 yd off beside a mob (no clear spot to walk in: C2 does nothing
        for him), so C4 walks to nobody and nobody stops either; Owenlight in sight at 60 % (below the Heal line).
        Without the "arrived" end Owenlight got one Renew and then nothing while the walk stayed on (C4 casts no bar
        while walking); now his Heal comes 2 rounds after the walk is over."""
        s = self.scene()
        s.set("Owenlight", combat=True, pos=(10.0, 5.0, 0.0), hp=60)
        s.set("Owenfrost", combat=True, pos=(0.0, -60.0, 0.0))

        def frost_down(s):
            s.set("Owenfrost", combat=True, pos=(0.0, -60.0, 0.0), hp=15)
            s.mobs = s.mobs + [mob("m3", (1.0, -60.0, 0.0), attacking="Owenfrost")]
        out = self.run_rounds(s, frost_down, n=11)
        (e,) = [x for x in spots(s, "follow_end") if x["why"] == "arrived"]
        self.assertGreater(e["yd"], healer.LOS_FOLLOW_CLOSE_YD, "he is still farther than 5 yd")
        bars = [i for i, d in enumerate(out) if act(d).get("spell") == HEAL and act(d).get("target") == "2135"]
        self.assertTrue(bars, [(d["by"], act(d).get("spell")) for d in out])
        self.assertLessEqual(bars[0], 9)
        self.assertEqual(out[bars[0]]["by"], "Owenheal/C_fight/C4_heal")

    def test_not_in_danger_c4_walks_to_him_again_at_once(self):
        """Nobody in danger: C4 walks to him; once it got to the point it walked to and he is still farther, that walk
        ends "arrived" and C4 starts the next one to where he stands now, in the same round."""
        s = self.scene()
        out = self.run_rounds(s, lambda s: None, n=8)
        lines = [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        seq = [(x["spot"], x.get("why")) for x in lines if x["spot"] in ("follow", "follow_end")]
        i = seq.index(("follow_end", "arrived"))
        self.assertEqual(seq[i + 1][0], "follow")
        k = next(k for k, d in enumerate(out) if d["by"] == "Owenheal/C_fight/C4_heal" and k > 6
                 and act(d).get("do") == "move")
        self.assertIn("no line of sight, walk to him", act(out[k])["why"], "a new walk, not a re-send")
        self.assertEqual(act(out[k])["pos"][:2], [20.0, 9.0])


class ACapOnTheChase(unittest.TestCase):
    """Supervisor msg_7336a6783da6 (2) (review-small2-followup2-20261210): the walks to him one after another, each
    taken over at an "arrived" end, had no cap (each walk its own LOS_FOLLOW_MAX_S): in the reviewer's probe
    (%TEMP%/s2f2/probes/probe_chain.py) Owenheal walked 59 s in a row toward Owentank without ever seeing him. Now the
    chase's clock (los_follow["since"]) goes on into a walk to him that starts within LOS_CHASE_GAP_S of an "arrived"
    end, starts again whenever Owenheal's own look shows him, and after LOS_CHASE_MAX_S C1 ends the walk "gave up"
    (before "timeout" and "arrived"), LOS_FOLLOW_RETRY_S without a walk to him and a red positioning line. The scene
    is the probe's: nobody in danger, Owentank (60 %) out of sight keeps moving away along +y from round 2, only casts
    on him fail for sight, Owenheal walks 5 yd a round."""

    def run_rounds(self, n, v=5.0, x=20.0, walk=5.0, seen=(), blink=None, late=None, frost_falls=None, hp=60):
        s = Sim()
        s.walk_yd = walk
        s.set("Owenheal", pos=(0.0, 0.0, 0.0))
        s.set("Owentank", combat=True, pos=(x, 0.0, 0.0), hp=hp, max_hp=654)
        for name in ("Owenlight", "Owenblade", "Owenfrost"):
            s.set(name, combat=True, pos=(-5.0, 0.0, 0.0))
        s.game.fail = OnlyOn(s.game, ("2136", "2138"), (HEAL, LH1, LH2, LH3, PWS, RENEW))
        ty, out, t0, frost = 0.0, [], s.now[0], None
        for k in range(n):
            if k >= 2:
                ty += v
            dx = 45.0 if k == blink else 0.0
            s.set("Owentank", combat=True, pos=(x + dx, ty, 0.0), hp=hp, max_hp=654)
            if k in seen:
                s.party["Owentank"]["seen_by"] = ["Owenheal"]   # Owenheal's own look shows him this round
            s.mobs = [mob("m1", (x + dx + 1.0, ty + 1.0, 0.0), attacking="Owentank")]
            if frost_falls is not None and k >= frost_falls:   # Owenfrost, out of sight too, 15 % and running off
                if frost is None:
                    h = s.party["Owenheal"]["pos"]
                    frost = [h[0] - 15.0, h[1], 0.0]
                frost = [frost[0] - 5.0, frost[1], 0.0]
                s.set("Owenfrost", combat=True, pos=tuple(frost), hp=15, max_hp=372)
                s.mobs.append(mob("m2", (frost[0] - 1.0, frost[1], 0.0), attacking="Owenfrost"))
            out.append(s.round(dt=4.0 if k == late else 1.0))
        return s, out, t0

    @staticmethod
    def ends(s):
        return [(e["why"], e["after_s"], e.get("chase_s")) for e in spots(s, "follow_end")]

    @staticmethod
    def walking(out):
        return [i for i, d in enumerate(out) if (act(d).get("why") or "").endswith("walk to him")]

    def test_the_chase_gives_up_after_20_s(self):
        """Walks begin rounds 1, 11 and 20 (the last two taken over at an "arrived" end); round 21, 20 s after the
        first, C1 ends the third "gave up" with a stop where it stands; no walk to him for 8 s after (6104c14: 59 s
        of walking in 70)."""
        s, out, t0 = self.run_rounds(32)
        self.assertEqual(self.ends(s), [("arrived", 9.0, None), ("arrived", 9.0, None), ("gave up", 1.0, 20.0)])
        self.assertEqual([i for i, d in enumerate(out) if act(d).get("why", "").endswith("no line of sight, walk to him")],
                         [1, 11, 20])
        self.assertEqual(out[21]["by"], "Owenheal/C_fight/C1_sight_follow")
        self.assertEqual((act(out[21])["do"], act(out[21])["why"]), ("move", "walked to Owentank out of sight: gave up"))
        (e,) = [x for x in spots(s, "follow_end") if x["why"] == "gave up"]
        self.assertEqual((e["rule"], e["target"], e["how"], e["sees"]), ("C4_heal/los", "Owentank", "walk", False))
        self.assertEqual(s.guard.memory["los_follow_fail"]["2136"], t0 + 21)
        self.assertFalse([i for i in self.walking(out) if 21 <= i < 29], "no walk to him for LOS_FOLLOW_RETRY_S")
        self.assertEqual(max(self.walking(out)), 20)

    def test_c2_dangers_walks_to_the_main_give_up_after_20_s_too(self):
        """The reviewer's z1 (review-small2-postapproval-20261210 item 2; Supervisor msg_7336a6783da6 (2): the main has
        no exception): Owentank, the main, at 15 % out of sight: C2_danger walks to him, rounds 1, 10 and 19 (the
        last two taken over at an "arrived" end); round 21, 20 s after the first, C1 ends the third "gave up", and no
        walk to him for LOS_FOLLOW_RETRY_S after (C2_danger's "out of range" approach from round 27 is the older rule
        for a man beyond 40 yd)."""
        s, out, t0 = self.run_rounds(32, hp=15)
        self.assertEqual([(e["rule"], e["why"], e["after_s"], e.get("chase_s")) for e in spots(s, "follow_end")],
                         [("C2_danger/los", "arrived", 9.0, None), ("C2_danger/los", "arrived", 9.0, None),
                          ("C2_danger/los", "gave up", 2.0, 20.0)])
        starts = [i for i, d in enumerate(out) if act(d).get("why", "").endswith("no line of sight, walk to him")]
        self.assertEqual(starts, [1, 10, 19])
        self.assertTrue(all(out[i]["by"] == "Owenheal/C_fight/C2_danger" for i in self.walking(out)))
        self.assertEqual((out[21]["by"], act(out[21])["why"]),
                         ("Owenheal/C_fight/C1_sight_follow", "walked to Owentank out of sight: gave up"))
        self.assertEqual(s.guard.memory["los_follow_fail"]["2136"], t0 + 21)
        self.assertFalse([i for i in self.walking(out) if 21 <= i < 29], "no walk to him for LOS_FOLLOW_RETRY_S")

    def test_seen_between_two_walks_the_next_is_a_new_chase(self):
        """Owenheal's look shows him in round 11, between the "arrived" end (round 10) and the walk that takes over
        (round 11): that walk is a new chase, three more walks, and it gives up 20 s after round 11."""
        s, out, _t0 = self.run_rounds(34, seen=(11,))
        self.assertEqual(self.ends(s)[-1], ("gave up", 2.0, 20.0))
        self.assertEqual([i for i, d in enumerate(out) if d["by"] == "Owenheal/C_fight/C1_sight_follow"], [31])

    def test_seen_beyond_cast_range_starts_the_clock_again(self):
        """Round 13 Owentank is read 45 yd farther east (47 yd off) and Owenheal's own look shows him there: beyond
        CAST_RANGE_YD that is no "sees him" end, the walk goes on, but the chase's clock starts again. The walk that
        began round 11 ends round 21 by its own 10 s ("timeout"), not "gave up" 20 s after round 1."""
        s, out, t0 = self.run_rounds(23, blink=13, seen=(13,))
        self.assertEqual(s.guard.memory.get("los_follow_fail", {}).get("2136"), t0 + 21)
        self.assertEqual(self.ends(s), [("arrived", 9.0, None), ("timeout", 10.0, None)])

    def test_a_walk_after_a_late_round_is_a_new_chase(self):
        """The round after the "arrived" end comes 4 s late (beyond LOS_CHASE_GAP_S): the walk then is a new chase,
        its clock from its own start."""
        s, out, t0 = self.run_rounds(13, late=10)
        self.assertEqual(self.ends(s), [("arrived", 9.0, None)])
        lf = s.guard.memory["los_follow"]
        self.assertEqual((lf["t"], lf["since"]), (t0 + 14, t0 + 14))

    def test_a_walk_to_another_man_is_a_new_chase(self):
        """Owenfrost (out of sight too) falls to 15 % in round 10, 15 yd behind Owenheal and running off: the walk to
        Owentank ends "arrived" that round, and round 11 C2_danger walks to Owenfrost, within LOS_CHASE_GAP_S but
        another man: a new chase. It ends round 21 by its own 10 s ("timeout"), not "gave up" 20 s after round 1. The
        cap is C2_danger's as well as C4_heal's."""
        s, out, _t0 = self.run_rounds(23, frost_falls=10)
        ends = [(e["target"], e["rule"], e["why"], e["after_s"]) for e in spots(s, "follow_end")]
        self.assertEqual(ends, [("Owentank", "C4_heal/los", "arrived", 9.0), ("Owenfrost", "C2_danger/los", "timeout", 10.0)])
        self.assertEqual(out[11]["by"], "Owenheal/C_fight/C2_danger")

    def test_close_to_him_the_next_walk_is_a_new_chase(self):
        """3 yd a round: the walks end "arrived" and "close" by turns (6104c14 as well); a walk after a "close" end,
        2 s later, is a new chase: no "gave up" in 40 rounds."""
        s, _out, _t0 = self.run_rounds(40, v=3.0)
        whys = [e[0] for e in self.ends(s)]
        self.assertEqual(whys[:4], ["arrived", "close", "arrived", "close"])
        self.assertNotIn("gave up", whys)

    def test_he_runs_faster_one_walk_ends_at_its_10_s(self):
        """7 yd a round: Owenheal never gets to a point; the one walk ends "timeout" after LOS_FOLLOW_MAX_S, as before."""
        s, _out, _t0 = self.run_rounds(14, v=7.0)
        self.assertEqual(self.ends(s), [("timeout", 10.0, None)])

    def test_at_its_point_when_its_10_s_are_over_timeout(self):
        """The reviewer's y3 (arrived before timeout): 25 yd off, the first walk is on its point (he 10 yd on) in round
        11, its 10th second: "timeout", no walk to him for 8 s; "arrived" there would start the next walk at once."""
        s, out, _t0 = self.run_rounds(19, x=25.0)
        self.assertEqual(self.ends(s), [("timeout", 10.0, None)])
        (e,) = spots(s, "follow_end")
        self.assertLessEqual(math.dist(e["at"][:2], [25.0, 35.0]), healer.ARRIVE_YD, "on the walk's last point")
        self.assertEqual(self.walking(out), list(range(1, 9)))

    def test_a_walk_taken_over_at_its_10_s_on_its_point_gives_up(self):
        """Owenheal and he 4 yd a round, 12 yd off: walks rounds 1, 5, 7 and 11; the last one is on its point in
        round 21, its own 10th second and the chase's 20th: "gave up", before the timeout and the "arrived" of the
        same round (either would leave no gave-up line, "arrived" no retry block either)."""
        s, _out, _t0 = self.run_rounds(24, v=4.0, x=12.0, walk=4.0)
        self.assertEqual(self.ends(s), [("arrived", 4.0, None), ("arrived", 2.0, None), ("arrived", 2.0, None),
                                        ("gave up", 10.0, 20.0)])
        self.assertIn("2136", s.guard.memory["los_follow_fail"])

    def test_the_numbers(self):
        self.assertEqual((healer.LOS_CHASE_MAX_S, healer.LOS_CHASE_GAP_S), (20.0, 3.0))


if __name__ == "__main__":
    unittest.main()
