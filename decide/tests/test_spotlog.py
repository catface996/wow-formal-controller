"""Safe-positioning log (user 2026-12-04 "所有角色的安全站位的日志，都要打印出来，方便复盘也验证"): every safe-spot
pick, no-spot, arrival, check and void of Owenheal (C3_safe_spot), Owenfrost (C2_survive, C3_walk_off) and Owenblade
(C4_threat) is a {"spot": ...} line in logs/decide_<member>.jsonl. Run from the project root:
python -m unittest discover -s decide/tests -t ."""
import json
import unittest
from unittest import mock

from decide.tests import test_healer as H
from decide.tests import test_mage as M
from decide.tests import test_rogue as R
from decide.trees import spotlog


def spots(sim, event=None):
    path = sim.guard.log_path
    if not path.exists():
        return []
    out = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
    return [x for x in out if event is None or x["spot"] == event]


def healer_attacked():
    s = H.Sim()
    s.walk_in()                                       # trail x = 0 .. 55; everybody at 55
    s.set("Owentank", pos=(55, 0, 0), combat=True)
    s.set("Owenheal", attackers=["m1"])
    s.mobs = [H.mob("m1", (56, 2, 0), attacking="Owenheal")]
    return s


class Healer(unittest.TestCase):
    def test_pick_says_where_from_why_and_which_trail_point(self):
        s = healer_attacked()
        d = s.round()
        self.assertEqual(H.act(d)["pos"], [40.0, 0.0, 0.0])
        (p,) = spots(s, "pick")
        self.assertEqual((p["rule"], p["source"], p["to"], p["from"]), ("C3_safe_spot", "own", [40.0, 0.0, 0.0],
                                                                         [55.0, 0.0, 0.0]))
        self.assertEqual(p["why"], "attacked")
        self.assertEqual([h["id"] for h in p["trigger"]["hit_by"]], ["m1"])
        self.assertEqual(p["trigger"]["hit_by"][0]["name"], "Mob m1")
        self.assertEqual(p["walk_yd"], 15.0)
        self.assertEqual((p["anchor"]["name"], p["anchor"]["yd_from_spot"]), ("Owentank", 15.0))
        self.assertEqual(p["nearest_fight_mob"]["id"], "m1")
        cand = p["candidates"]
        self.assertEqual(cand["looked"], 60, "walk_in left 12 trail points, x = 0 .. 55, for each of the five")
        self.assertEqual(cand["sources"], {"own": 12, "trail": 48}, "a retreat: walked points only, the others' too")
        self.assertGreater(cand["looked"], cand["ok"])
        self.assertIn("fight_mob", cand["dropped"], "the trail points next to the mob")
        self.assertEqual(sum(cand["dropped"].values()) + cand["ok"], cand["looked"])
        self.assertEqual(cand["trail_n"], 4, "x = 40 is the 4th most recent point (55, 50, 45, 40)")

    def test_a_resend_is_not_a_new_pick_then_arrived_and_check(self):
        s = healer_attacked()
        s.round()
        s.round()                                         # still on the way
        self.assertEqual(len(spots(s, "pick")), 1)
        s.set("Owenheal", pos=(40, 0, 0), attackers=[])   # there, nobody on it
        s.mobs = [H.mob("m1", (56, 2, 0), attacking="Owentank")]
        s.round()
        (a,) = spots(s, "arrived")
        self.assertEqual((a["rule"], a["how"], a["hit_by"], a["anchor"]["name"]), ("C3_safe_spot", "arrived", [],
                                                                                   "Owentank"))
        self.assertEqual(a["after_s"], 2.0)
        for _ in range(3):
            s.round()
        (ch,) = spots(s, "check")
        self.assertEqual((ch["after_arrival_s"], ch["hit_by"], ch["anchor"]["yd"]), (3.0, [], 15.0))
        s.round()
        self.assertEqual(len(spots(s, "check")), 1, "one check per spot")

    def test_no_spot_with_the_main_near_logs_fade(self):
        s = H.Sim()
        s.set("Owentank", combat=True, pos=(3, 0, 0))
        s.set("Owenheal", attackers=["m1"])
        s.mobs = [H.mob("m1", (1, 0, 0), attacking="Owenheal")]
        s.round()
        (n,) = spots(s, "none")
        self.assertEqual((n["rule"], n["fallback"], n["anchor"]), ("C3_safe_spot", "Fade", "Owentank"))
        self.assertEqual(n["candidates"]["ok"], 0)
        self.assertEqual(n["trigger"]["hit_by"][0]["id"], "m1")
        s.round()                                         # Fade cooling: the fallback changed, so a new line
        self.assertEqual(spots(s, "none")[-1]["fallback"], "heal where it stands")

    def test_no_spot_is_logged_again_only_after_5_s(self):
        s = H.Sim()
        s.set("Owentank", combat=True, pos=(20, 0, 0))   # too far for Fade; its walked point is next to m2
        s.set("Owenheal", attackers=["m1"])
        s.mobs = [H.mob("m1", (1, 0, 0), attacking="Owenheal"), H.mob("m2", (21, 0, 0), attacking="Owentank")]
        s.round()
        self.assertEqual([n["fallback"] for n in spots(s, "none")], ["heal where it stands"])
        for _ in range(4):
            s.round()
        self.assertEqual(len(spots(s, "none")), 1, "the same reasons within 5 s: not again")
        s.round()
        self.assertEqual(len(spots(s, "none")), 2)

    def test_no_sight_to_the_main_voids_the_spot_and_picks_another(self):
        s = healer_attacked()
        s.round()
        s.set("Owenheal", attackers=["m1"], pos=(40, 0, 0))
        s.party["Owentank"]["seen_by"] = ["Owenlight"]
        s.round()
        (v,) = spots(s, "void")
        self.assertEqual((v["rule"], v["to"]), ("C3_safe_spot", [40.0, 0.0, 0.0]))
        self.assertIn("line of sight", v["why"])
        picks = spots(s, "pick")
        self.assertEqual(len(picks), 2)
        self.assertTrue(picks[1]["replaces"]["arrived"])

    def test_fight_end_closes_the_spot(self):
        s = healer_attacked()
        s.round()
        s.mobs = []
        s.set("Owenheal", attackers=[])
        s.set("Owentank", combat=False)
        for _ in range(5):
            s.round()
        (e,) = spots(s, "end")
        self.assertEqual(e["rule"], "C3_safe_spot")
        # the sim's healer never walks: the walk was found stuck first, and that is logged as such
        self.assertEqual([a["how"] for a in spots(s, "arrived")], ["stuck"])
        self.assertTrue(e["arrived"])


class WalkInAndSight(unittest.TestCase):
    """Live 2026-12-04 17:43:49-17:43:58: a walk-in spot was off the navmesh and the server walked Owenheal 37 yd past
    the tank: walking away from a spot gets an "away" line. Out of sight the healer follows him since 2026-12-05
    (follow / follow_end lines)."""

    def sight_sim(self):
        s = H.Sim()
        s.mobs = [H.mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0))
        s.set("Owenfrost", hp=50, max_hp=372, pos=(20, 0, 0))
        for spell in (H.HEAL, H.LH3, H.RENEW, H.LH2, H.LH1):
            s.game.fail[("cast", spell)] = "ERR no line of sight to target"
        s.round()                                         # every spell fails for sight
        return s

    def test_a_sight_follow_is_logged(self):
        """Since 2026-12-10 a walk to where he stands (Supervisor msg_e36503f2ceac A): the same follow / follow_end
        lines, with how "walk" and the point it walks to (his position)."""
        s = self.sight_sim()
        d = s.round()
        self.assertEqual((H.act(d)["do"], H.act(d)["pos"]), ("move", [20.0, 0.0, 0.0]))
        (f,) = spots(s, "follow")
        self.assertEqual((f["rule"], f["target"], f["yd"], f["how"], f["to"]),
                         ("C4_heal/los", "Owenfrost", 20.0, "walk", [20.0, 0.0, 0.0]))
        self.assertIn("no line of sight", f["why"])
        self.assertEqual(spots(s, "pick"), [])
        s.set("Owenfrost", hp=50, max_hp=372, pos=(20, 0, 0))
        s.party["Owenfrost"]["seen_by"] = ["Owenheal"]
        s.round()
        (e,) = spots(s, "follow_end")
        self.assertEqual((e["why"], e["target"], e["sees"], e["how"]), ("sees him", "Owenfrost", True, "walk"))

    def test_walking_away_from_the_spot_is_logged_once(self):
        s = H.Sim()
        s.mobs = [H.mob("m1", (5, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, pos=(5, 0, 0), max_hp=654)
        s.set("Owenblade", hp=60, pos=(38, 0, 0))
        s.walked("Owenblade", [(x, 0, 0) for x in range(0, 39, 5)])
        d = s.round()
        self.assertEqual(H.act(d)["do"], "move")           # out of range: to a real point near him
        to = H.act(d)["pos"]
        x = s.party["Owenheal"]["pos"][0]
        for i in range(1, 5):                             # the server walks it the other way, 6 yd a round
            s.set("Owenheal", pos=(x - 6.0 * i, 0, 0))
            s.round()
        (a,) = spots(s, "away")
        self.assertGreater(a["gap_yd"], a["closest_yd"] + spotlog.AWAY_YD)
        self.assertEqual(a["to"], [round(v, 1) for v in to])


class Mage(unittest.TestCase):
    def survive_sim(self):
        s = M.Sim()
        for i in range(8):                                # walk in from x = -35 to 0 (trail points every 5 yd)
            for n in s.party:
                s.set(n, pos=(-35 + 5 * i, 0, 0))
            s.round()
        for _ in range(4):                                # arrived: no travel hold (common/travel.py)
            s.round()
        s.set("Owenheal", pos=(-40, 0, 0))
        s.fight([M.mob("A", (1, 0, 0), "Owentank")], me=(0, 0, 0))
        s.set("Owenfrost", hp=40)
        return s

    def test_survive_pick(self):
        s = self.survive_sim()
        s.round()
        (p,) = spots(s, "pick")
        self.assertEqual((p["rule"], p["source"], p["to"][0], p["anchor"]["name"]), ("C2_survive", "own", -15.0,
                                                                                     "Owenheal"))
        self.assertIn("hp 40%", p["why"])
        self.assertEqual(p["candidates"]["trail_n"], 4)
        self.assertIn("anchor_range", p["candidates"]["dropped"])

    def test_survive_no_spot_logs_the_fallback(self):
        s = M.Sim()
        s.set("Owenheal", pos=(-60, 0, 0))
        # an idle mob 6 yd from the mage: every walk toward Owenheal passes it (no trail point, no clear circle spot)
        s.fight([M.mob("A", (1, 0, 0), "Owentank"), M.mob("I", (-6, 15, 0))], me=(0, 15, 0))
        s.set("Owenfrost", hp=40)
        s.round()
        (n,) = spots(s, "none")
        self.assertEqual(n["rule"], "C2_survive")
        self.assertNotIn("near_anchor", n["candidates"], "no computed circle around Owenheal any more")
        self.assertIn(n["fallback"], ("Frost Nova", "Fire Blast", "fight on from here"))

    def test_walk_off_after_frost_nova(self):
        s = M.Sim()
        s.fight([M.mob("A", (1, 0, 0), "Owentank"), M.mob("X", (-4, 13, 0), "Owenfrost"),
                 M.mob("Y", (-6, 13, 0), "Owenfrost")])
        s.walked("Owenfrost", [(x, 15, 0) for x in range(-40, -4, 5)])  # it came from the west
        s.round()                                         # group Frost Nova
        d = s.round()
        self.assertEqual(d["by"], "Owenfrost/C_fight/C3_group/walk_off")
        (p,) = spots(s, "pick")
        self.assertEqual((p["rule"], p["why"], p["to"]), ("C3_walk_off", "after Frost Nova",
                                                          [round(v, 1) for v in M.act(d)["pos"]]))


class Rogue(unittest.TestCase):
    def test_to_the_tank(self):
        s = R.Sim()
        s.set("Owentank", pos=(10, 0, 0))
        s.fight([R.mob("X", (1, 0, 0), "Owenblade")], me=(0, 0, 0))
        s.round()                                         # Feint
        s.round()                                         # to the tank
        s.round()                                         # re-sent / still walking: no second pick
        (p,) = spots(s, "pick")
        self.assertEqual((p["rule"], p["to"], p["anchor"]["name"]), ("C4_threat", [10.0, 0.0, 0.0], "Owentank"))
        self.assertIn(p["source"], ("trail", "member"), "a real point of the tank")
        self.assertEqual(p["why"], "Mob X on me")


class ReviewFixes(unittest.TestCase):
    """reviews/review-spotlog-20261204.md must-fix 1 and 2."""

    def test_a_log_error_never_changes_the_decision(self):
        s = healer_attacked()
        boom = mock.patch.object(spotlog, "nearest_fight_mob", side_effect=RuntimeError("boom"))
        with boom:
            d = s.round()
        self.assertEqual(H.act(d)["pos"], [40.0, 0.0, 0.0], "the same safe spot as without the log")
        self.assertEqual(d["errors"], [], "no rule error")
        (e,) = spots(s, "log_error")
        self.assertIn("boom", e["error"])
        with mock.patch.object(spotlog, "state", side_effect=RuntimeError("boom2")):
            s.set("Owenheal", pos=(40, 0, 0), attackers=["m1"])
            d = s.round()                                   # track() fails in prepare: the rules still run
        self.assertEqual(d["errors"], [])
        self.assertNotEqual(d["by"], "Owenheal/C6_nothing")

    def test_the_walk_going_elsewhere_ends_the_tracked_spot_then_resume(self):
        s = healer_attacked()
        s.round()                                           # pick the safe spot (40, 0, 0)
        # the last action was another walk (as if another rule had sent it): learn_common takes it into memory
        s.guard.last = {"action": {"do": "move", "pos": [55.0, 30.0, 0.0]}, "result": {"ok": True}, "t": s.now[0] - 0.5}
        s.round()
        (e,) = spots(s, "end")
        self.assertEqual((e["rule"], e["why"], e["arrived"]), ("C3_safe_spot", "walking elsewhere", False))
        self.assertEqual([r["rule"] for r in spots(s, "resume")], ["C3_safe_spot"], "it walks on to its safe spot")
        self.assertEqual(spots(s, "away"), [], "no false 'walking away' line")
        self.assertEqual(len(spots(s, "pick")), 1)


class FalseEndAndAway(unittest.TestCase):
    """reviews/review-real-points-20261204.md: no false end / away."""

    def test_a_map_change_ends_the_spot_not_away(self):
        s = healer_attacked()
        s.round()                                         # pick (40, 0, 0)
        for n in s.party.values():
            n["map"] = 36                                 # into the instance: another map, far away
        s.set("Owenheal", pos=(-14.6, -385.5, 62.5), attackers=["m1"])
        s.party["Owenheal"]["map"] = 36
        s.round()
        self.assertEqual(spots(s, "away"), [])
        ends = spots(s, "end")
        self.assertTrue(ends and ends[0]["why"] in ("map changed", "teleported"), ends)

    def test_walk_state_arrival_is_arrived_not_end(self):
        s = healer_attacked()
        s.round()                                         # pick (40, 0, 0), the move is sent
        s.set("Owenheal", pos=(42.9, 0, 0), attackers=["m1"])   # 2.9 yd short: walk_state counts it arrived
        s.round()
        self.assertEqual([a["how"] for a in spots(s, "arrived")], ["arrived"])
        self.assertEqual([e for e in spots(s, "end") if e["why"] != "fight over"], [])


class NoLinesWithoutSpots(unittest.TestCase):
    def test_out_of_combat_and_plain_fighting_log_nothing(self):
        s = H.Sim()
        s.set("Owentank", pos=(10, 0, 0))
        for _ in range(4):
            s.round()
        self.assertEqual(spots(s), [])

    def test_module_names_its_events(self):
        for ev in ("pick", "none", "arrived", "check", "void", "end"):
            self.assertIn(ev, spotlog.__doc__)


if __name__ == "__main__":
    unittest.main()
