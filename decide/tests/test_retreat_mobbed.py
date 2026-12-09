"""撤退 b (Supervisor msg_55b3a13596e0 for the user, who decided by the scorecard
orca/scorecard-guard-changes-20261208.md #4: "撤退中有人被 ≥3 只追打且血 <50% → 治疗照常加血（不只救急）"; it overrides
his "暂时不需要优化撤退方案"). 2026-12-08 18:44:56 Owenheal itself 42 % with 3 mobs on it, 19:11:17 Owenfrost 39 % with
5 on him 2-12 yd away: it cast only instants between the legs and both died. In a retreat, while someone within 40 yd
has 3 or more mobs on him and is below 50 %, R_retreat/mobbed_heal (decide/trees/healer.py MOBBED, before the walk)
heals a mobbed teammate as C_fight does, cast bars included; after reviews/review-retreat-ab-20261208.md and the
Supervisor's msg_f64cda038366: only the mobbed teammates get the bars (item 1), Owenheal itself mobbed walks and casts
instants only (decision 1), at most 8 s of standing a retreat (decision 2), only while the main is within 30 yd (item
2), the global cooldown leaves the round to the walk while it walks (item 4); mobbed_instant (after instant_heal) gives
the mobbed instants between the legs. The five real guards on one record (decide/tests/party.py), in the retreat scene
of test_retreat.Back.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import math
import unittest
from unittest import mock

from decide.tests.party import IDS, act, mob
from decide.tests.test_retreat import Back, by, retreating
from decide.tree import HOLD, Group, Rule
from decide.trees import healer as H
from decide.trees import TREES

BARS = {2050, 2052, 2053, 2054}           # Lesser Heal 1-3, Heal 1 (decide/tests/test_healer.py PRIEST)
HEAL, PWS, RENEW, DP = 2054, 600, 6074, 19236
OTHERS = ("Owentank", "Owenlight", "Owenfrost", "Owenblade")
WALKING = ("Owenheal/R_retreat/walk", "Owenheal/R_retreat/hold")
MOBBED_ROWS = "Owenheal/R_retreat/mobbed_heal/"


class Scene:
    """A retreat under way: all five walk their ways back (7 yd a round), the tank still fights (the retreat stays
    on), the mobs that came wait 60 yd east of the party. off: the 撤退 b case never comes on (mobbed_track patched
    out: the retreat of before, to compare with)."""

    def __init__(self, off=False, settings=None):
        self.off = off
        self.b = b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.settings = settings or {}
        b.place(Owentank={"combat": True, "attackers": ["m0"]})
        retreating(b)
        b.speed = 0.0
        for m in b.p.mobs:
            m["pos"][0] += 60.0
        self.round()   # a leg walked

    def round(self):
        if self.off:
            with mock.patch("decide.trees.healer.mobbed_track", lambda c: None):
                self.res = self.b.round()
        else:
            self.res = self.b.round()
        return self.res

    def mob_on(self, name, k=3, hp=40, yd=2.0, held=True):
        """k mobs on member `name` (yd off, their target him, his status lists them; earlier ones of this helper taken
        off him), his hp set without a fall to read (module 2's hp history cleared); held: he stops walking (they
        hold him)."""
        p = self.b.p
        x, y, z = p.pos(name)
        ids = [f"{name}-{i}" for i in range(k)]
        p.mobs = [m for m in p.mobs if not m["id"].startswith(name + "-")] + \
            [mob(i, (x + yd, y + j, z), name) for j, i in enumerate(ids)]
        keep = [a["id"] for a in p.party[name]["attackers"] if not a["id"].startswith(name + "-")]
        p.set(name, attackers=keep + ids, combat=True, hp=hp)
        p.pipe.hp_seen.pop(name, None)
        if held:
            p.walkers[name] = 0.0

    def hp(self, name, hp):
        self.b.p.set(name, hp=hp)
        self.b.p.pipe.hp_seen.pop(name, None)

    def g(self, name="Owenheal"):
        return self.b.p.guards[name]

    def lines(self, kind=None):
        return [x for x in self.b.lines("Owenheal") if kind is None or x["retreat"] == kind]

    def main_yd(self):
        return math.dist(self.b.p.pos("Owenheal")[:2], self.b.p.pos("Owentank")[:2])


def acts(s, rounds, who="Owenheal"):
    """[(do, spell, by)] of `who` for `rounds` rounds."""
    out = []
    for _ in range(rounds):
        res = s.round()
        a = act(res[who])
        out.append((a.get("do"), a.get("spell"), by(res, who)))
    return out


def full(s, rounds, who="Owenheal"):
    """[(do, spell, target, by, the main's distance before the round)] of `who` for `rounds` rounds."""
    out = []
    for _ in range(rounds):
        yd = s.main_yd()
        res = s.round()
        a = act(res[who])
        out.append((a.get("do"), a.get("spell"), a.get("target"), by(res, who), round(yd, 1)))
    return out


def stood(s):
    """The healer's standing seconds in this retreat so far (healer.stand: the stands over plus the current one)."""
    st = s.g().memory.get("mobbed_stand") or {"s": 0.0, "t": None}
    return st["s"] + (s.b.p.now[0] - st["t"] if st["t"] is not None else 0.0)


class Heals(unittest.TestCase):
    def test_three_on_the_paladin_below_half_it_stops_and_heals_with_a_bar(self):
        s = Scene()
        s.mob_on("Owenlight")
        self.assertTrue(s.g().memory.get("move"), "on its way to a point of its way back")
        got = acts(s, 4)
        self.assertEqual((got[0][0], got[0][2]), ("move", MOBBED_ROWS + "C4_heal"), got)
        self.assertEqual((got[1][0], got[1][2]), ("cast", MOBBED_ROWS + "C4_heal"), got)
        self.assertIn(got[1][1], BARS)
        self.assertEqual(got[2], (None, None, MOBBED_ROWS + "casting"), "its bar runs")
        self.assertEqual([(x["member"], x["hp"], x["mobs"], x["stand"]) for x in s.lines("mobbed")],
                         [("Owenlight", 40, 3, "yes")])

    def test_the_stop_is_where_it_stands_and_the_bar_targets_him(self):
        s = Scene()
        s.mob_on("Owenlight")
        here = list(s.b.p.pos("Owenheal"))
        a = act(s.round()["Owenheal"])
        self.assertEqual(a.get("do"), "move")
        self.assertLess(math.dist(a["pos"][:2], here[:2]), 0.1, "a stop where it stands")
        self.assertIn("stop walking for Heal", a.get("why"))
        a = act(s.round()["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target")), (HEAL, IDS["Owenlight"]))

    def test_standing_already_it_casts_the_bar_at_once(self):
        s = Scene()
        s.b.p.games["Owenheal"].fail["move_to"] = "ERR no path"   # its walk refused: it stands (memory move cleared)
        s.round()
        s.b.p.games["Owenheal"].fail.clear()
        s.mob_on("Owenlight")
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("do"), a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         ("cast", HEAL, IDS["Owenlight"], MOBBED_ROWS + "C4_heal"))

    def test_in_danger_the_instant_first_without_bars_while_walking_then_a_bar(self):
        s = Scene()
        s.mob_on("Owenlight", hp=15)
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (PWS, IDS["Owenlight"], MOBBED_ROWS + "C2_danger"))
        self.assertFalse({f["spell"] for f in a.get("fallback") or []} & BARS, "walking: no bar in the fallbacks")
        got = acts(s, 4)
        self.assertTrue(any(sp in BARS for _d, sp, _b in got), ("then a bar on him", got))
        self.assertTrue(all(MOBBED_ROWS in b for _d, _sp, b in got), got)


class WhoGetsTheBars(unittest.TestCase):
    """Review item 1: the cast bars are for the mobbed teammates (the members the case is about), lowest hp first;
    C4's own order (below the Heal line first, the main first) gave them to the tank."""

    def bars_on(self, s, rounds=8):
        return [(sp, tg) for d, sp, tg, b, _yd in full(s, rounds) if d == "cast" and sp in BARS]

    def test_the_paladin_at_40_with_3_mobs_and_the_tank_at_70_the_heal_goes_to_the_paladin(self):
        """The review's scratch_b.py scene: 5 rounds and no bar for Owenlight before."""
        s = Scene()
        s.hp("Owentank", 70)
        s.mob_on("Owenlight")
        got = self.bars_on(s)
        self.assertGreaterEqual(len(got), 2, got)
        self.assertEqual({tg for _sp, tg in got}, {IDS["Owenlight"]}, got)

    def test_the_19_11_case_the_mage_at_39_with_5_mobs_and_the_tank_at_60(self):
        s = Scene()
        s.hp("Owentank", 60)
        s.mob_on("Owenfrost", k=5, hp=39)
        got = self.bars_on(s, 5)
        self.assertTrue(got)
        self.assertEqual({tg for _sp, tg in got}, {IDS["Owenfrost"]}, got)
        self.assertEqual([(x["member"], x["mobs"]) for x in s.lines("mobbed")], [("Owenfrost", 5)])

    def test_two_mobbed_the_lowest_first(self):
        s = Scene()
        s.mob_on("Owenlight", hp=45)
        s.mob_on("Owenfrost", hp=30)
        got = self.bars_on(s, 3)
        self.assertEqual(got[0][1], IDS["Owenfrost"], got)

    def test_nobody_else_gets_a_heal_from_it(self):
        """The tank at 60 % (below his Heal line, not mobbed, not in danger): no cast on him in a mobbed retreat."""
        s = Scene()
        s.hp("Owentank", 60)
        s.mob_on("Owenlight")
        got = full(s, 10)
        self.assertFalse([x for x in got if x[0] == "cast" and x[2] == IDS["Owentank"]], got)

    def test_someone_else_in_danger_first_it_walks_and_shields_him(self):
        """The tank at 15 % (not mobbed) comes first in C2's order: no standing (stand "danger_first"); the retreat's
        instant_heal shields him between the legs; no bar for anyone."""
        s = Scene()
        s.hp("Owentank", 15)
        s.mob_on("Owenlight")
        got = full(s, 4)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "danger_first")
        self.assertFalse([x for x in got if MOBBED_ROWS in x[3]], got)
        self.assertFalse([x for x in got if x[1] in BARS], got)
        self.assertIn(("cast", PWS, IDS["Owentank"], "Owenheal/R_retreat/instant_heal"), [x[:4] for x in got], got)

    def test_someone_in_danger_out_of_sight_does_not_come_first(self):
        """The tank at 15 % but out of its sight (two sight failures): it cannot heal him from here, so he is not first
        (stand_why's sight check): it stands for Owenlight (follow-up review item 8)."""
        s = Scene()
        s.hp("Owentank", 15)
        s.mob_on("Owenlight")
        got = []
        for _ in range(3):
            s.g().memory.setdefault("los", {})[IDS["Owentank"]] = [s.b.p.now[0] - 1, s.b.p.now[0] - 0.5]
            got += full(s, 1)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "yes")
        self.assertTrue([x for x in got if x[1] in BARS and x[2] == IDS["Owenlight"]], got)

    def test_the_rows_heal_only_the_mobbed_even_past_the_order_check(self):
        """b_c2 / b_c4 themselves take only the mobbed teammates (stand_why's order check patched out): the tank at
        15 %, first in C2's order, gets nothing from the rows; Owenlight (mobbed, 15 %) gets the shield."""
        s = Scene()
        s.hp("Owentank", 15)
        s.mob_on("Owenlight", hp=15)
        with mock.patch("decide.trees.healer.stand_why", lambda c: None):
            res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (PWS, IDS["Owenlight"], MOBBED_ROWS + "C2_danger"))


class Itself(unittest.TestCase):
    """Decision 1 (review item 3): Owenheal itself mobbed does not stand to cast; it walks its way back (its rule "hit
    -> move away first") and casts instants only, Power Word: Shield -> Renew -> Desperate Prayer."""

    def test_itself_mobbed_it_walks_and_casts_instants_only(self):
        s = Scene()
        s.mob_on("Owenheal", held=False)
        x0 = s.b.p.pos("Owenheal")[0]
        got = full(s, 8)
        self.assertFalse([g for g in got if g[1] in BARS], got)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3]], ("no stop, no stand", got))
        casts = [(sp, b) for d, sp, _tg, b, _yd in got if d == "cast"]
        self.assertEqual([sp for sp, _b in casts], [PWS, RENEW, DP], got)
        # hit at 40 %: self_guard (msg_06232534b4a9) shields / renews itself first, mobbed_instant then adds the prayer
        self.assertEqual([b for _sp, b in casts], ["Owenheal/R_retreat/self_guard", "Owenheal/R_retreat/self_guard",
                                                   "Owenheal/R_retreat/mobbed_instant"], got)
        self.assertTrue(all(tg is None for d, _sp, tg, _b, _yd in got if d == "cast"), "on itself")
        self.assertGreaterEqual(sum(1 for g in got if g[0] == "move"), 3, "it keeps walking")
        self.assertLess(s.b.p.pos("Owenheal")[0], x0 - 20, "west, the way back")
        self.assertLess(max(g[4] for g in got), 10, "it keeps up with the main")
        self.assertEqual(s.lines("mobbed")[0]["stand"], "self")
        self.assertEqual((s.g().memory.get("mobbed_stand") or {}).get("s", 0.0), 0.0, "never stood")

    def test_itself_and_the_paladin_mobbed_it_does_not_stand_either(self):
        s = Scene()
        s.mob_on("Owenheal", held=False)
        s.mob_on("Owenlight", hp=30)
        got = full(s, 6)
        self.assertFalse([g for g in got if g[1] in BARS or MOBBED_ROWS in g[3]], got)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "self")

    def test_in_danger_itself_the_emergency_first(self):
        """Itself at 15 % with 3 on it: instant_heal's Desperate Prayer first (r_heal, as before), then the rest."""
        s = Scene()
        s.mob_on("Owenheal", hp=15, held=False)
        got = full(s, 4)
        casts = [(sp, b) for d, sp, _tg, b, _yd in got if d == "cast"]
        self.assertEqual(casts[0], (DP, "Owenheal/R_retreat/instant_heal"), got)
        self.assertFalse([g for g in got if g[1] in BARS], got)


class Hit(unittest.TestCase):
    """Supervisor msg_fc2927e4bdde no. 1: Owenheal does not stand to cast while any mob hits it itself (attackers():
    its record's attackers and the mobs whose target it is, crowd-controlled and dead ones left out, the way mobbed()
    counts them), not only when it is mobbed (3+): it walks its way back with instants on the mobbed between the legs,
    as when it is mobbed itself ("self"); its rule "hit -> move away first". stand reason "hit"."""

    def scene(self, k):
        s = Scene()
        s.mob_on("Owenlight")
        if k:
            s.mob_on("Owenheal", k=k, hp=90, held=False)
        return s

    def test_hit_by_one_or_two_mobs_it_walks_with_instants(self):
        for k in (1, 2):
            s = self.scene(k)
            x0 = s.b.p.pos("Owenheal")[0]
            got = full(s, 8)
            self.assertFalse([g for g in got if g[1] in BARS], (k, got))
            self.assertFalse([g for g in got if MOBBED_ROWS in g[3]], ("no stop, no stand", k, got))
            casts = [g[:4] for g in got if g[0] == "cast"]
            self.assertEqual([c[1:] for c in casts][:2],
                             [(PWS, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant"),
                              (RENEW, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant")], (k, got))
            self.assertGreaterEqual(sum(1 for g in got if g[0] == "move"), 3, ("it keeps walking", k, got))
            self.assertLess(s.b.p.pos("Owenheal")[0], x0 - 20, ("west, the way back", k))
            self.assertEqual([(x["member"], x["stand"]) for x in s.lines("mobbed")], [("Owenlight", "hit")], k)
            self.assertEqual((s.g().memory.get("mobbed_stand") or {}).get("s", 0.0), 0.0, ("never stood", k))

    def test_no_mob_on_it_it_stands_for_the_mobbed_teammate_as_before(self):
        s = self.scene(0)
        self.assertFalse(s.b.p.party["Owenheal"]["attackers"])
        got = acts(s, 3)
        self.assertEqual([(d, b) for d, _sp, b in got[:2]],
                         [("move", MOBBED_ROWS + "C4_heal"), ("cast", MOBBED_ROWS + "C4_heal")], got)
        self.assertIn(got[1][1], BARS)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "yes")

    def test_an_attacker_only_its_status_lists_counts(self):
        """A mob in Owenheal's record attackers that nobody's look shows (no target to read): it is hit, it walks."""
        s = self.scene(0)
        s.b.p.set("Owenheal", attackers=["unseen-1"], combat=True)
        got = full(s, 4)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "hit")

    def test_a_crowd_controlled_mob_on_it_does_not_count(self):
        """A sheep still names Owenheal as its target (issue 8): not hit, it stands for Owenlight as before."""
        s = self.scene(1)
        with mock.patch("decide.trees.shared.controlled", lambda c: {"Owenheal-0"}):
            got = acts(s, 2)
        self.assertEqual([(d, b) for d, _sp, b in got],
                         [("move", MOBBED_ROWS + "C4_heal"), ("cast", MOBBED_ROWS + "C4_heal")], got)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "yes")

    def test_hit_while_it_stands_its_bar_runs_out_then_it_walks_on(self):
        """Standing for Owenlight (the stop, a Heal), a mob turns on Owenheal: the bar runs out (casting), then the
        walk goes on with instants, no new bar while it is hit; its stand ends there."""
        s = self.scene(0)
        got = acts(s, 2)
        self.assertIn(got[1][1], BARS, got)
        s.mob_on("Owenheal", k=1, hp=90, held=False)
        got = full(s, 6)
        self.assertEqual(got[0][3], MOBBED_ROWS + "casting", got)
        walk = next(k for k, g in enumerate(got) if g[3] == "Owenheal/R_retreat/walk")
        self.assertTrue(all(g[3] == MOBBED_ROWS + "casting" for g in got[:walk]), got)
        self.assertFalse([g for g in got[walk:] if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertIn("Owenheal/R_retreat/mobbed_instant", [g[3] for g in got[walk:]], got)
        self.assertIsNone(s.g().memory["mobbed_stand"]["t"], "the stand is over")
        self.assertGreater(s.g().memory["mobbed_stand"]["s"], 0.0)

    def test_the_reason_comes_after_self_and_before_the_others(self):
        """Itself mobbed stays "self"; hit with the main beyond 30 yd is "hit" (its own safety first)."""
        s = Scene()
        s.mob_on("Owenheal", held=False)
        s.mob_on("Owenlight", hp=30)
        s.round()
        self.assertEqual(s.lines("mobbed")[0]["stand"], "self")
        s = self.scene(1)
        hx, hy, hz = s.b.p.pos("Owenheal")
        s.b.p.set("Owentank", pos=(hx - 35.0, hy, hz))
        s.round()
        self.assertEqual(s.lines("mobbed")[0]["stand"], "hit")
        self.assertEqual(H.STAND_HIT_MOBS, 1)

    def test_four_mobs_on_it_at_60_pct_it_walks_with_instants(self):
        """The follow-up review's scratch_b H2 (2026-12-08 18:45:01 it was at 71 % with 4 on it, 27 % 4 s later): 4 mobs
        on Owenheal at 60 % (not "mobbed": not below 50 %), Owenlight mobbed: no stand, no bar, it walks."""
        s = Scene()
        s.mob_on("Owenlight")
        s.mob_on("Owenheal", k=4, hp=60, held=False)
        got = full(s, 6)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertGreaterEqual(sum(1 for g in got if g[0] == "move"), 2, got)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "hit")


class NextRound(unittest.TestCase):
    """Follow-up review item 3: a stop (walking) or a HOLD in the global cooldown is for a bar that starts next round;
    it is made only if that bar can still start then: the main within 30 yd after a round's walk (7 yd) and the bar
    fitting in what is left of the 8 s after this round. Else the walk goes on now."""

    def keep_main(self, s, yd):
        hx, hy, hz = s.b.p.pos("Owenheal")
        s.b.p.set("Owentank", pos=(hx - yd, hy, hz))

    def kept(self, s, yd, rounds):
        s.b.p.walkers["Owentank"] = 0.0
        got = []
        for _ in range(rounds):
            self.keep_main(s, yd)
            got += full(s, 1)
        return got

    def test_the_main_at_24_yd_walking_it_does_not_stop(self):
        """24 + 7 yd > 30: next round the main would be beyond 30 yd (main_far), the stop would be for nothing."""
        s = Scene()
        self.keep_main(s, 24.0)
        s.mob_on("Owenlight")
        got = self.kept(s, 24.0, 4)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "yes", "it may stand: the main is within 30 yd now")
        self.assertEqual((s.g().memory.get("mobbed_stand") or {}).get("s", 0.0), 0.0, "no second stood for nothing")

    def test_the_main_at_23_yd_it_stops_and_heals(self):
        """23 + 7 yd = 30: still within 30 yd next round."""
        s = Scene()
        self.keep_main(s, 23.0)
        s.mob_on("Owenlight")
        got = self.kept(s, 23.0, 2)
        self.assertEqual([(g[0], g[3]) for g in got],
                         [("move", MOBBED_ROWS + "C4_heal"), ("cast", MOBBED_ROWS + "C4_heal")])
        self.assertIn(got[1][1], BARS)

    def test_no_stop_for_a_bar_that_does_not_fit_after_the_stop_round(self):
        """4 s stood earlier in this retreat, walking: 8 - 4 - the stop round - the round after = 2 s, the 2.5 s Heal
        does not fit (it would without the stop round): no stop, it walks with instants."""
        s = Scene()
        s.b.p.walkers["Owentank"] = 2.0
        s.mob_on("Owenlight")
        s.g().memory["mobbed_stand"] = {"since": s.b.p.pipe.retreat.since, "s": 4.0, "t": None, "at": None,
                                        "act": None, "capped": False}
        got = full(s, 4)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertIn(("cast", PWS, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant"), [g[:4] for g in got])
        self.assertEqual(s.g().memory["mobbed_stand"]["s"], 4.0)

    def standing_after_a_shield(self, s, yd=None):
        """Standing between two points (its walk refused once), Owenlight mobbed at 15 %: the shield (C2), then a
        round in the global cooldown with a Heal to come."""
        s.b.p.games["Owenheal"].fail["move_to"] = "ERR no path"
        s.round()
        s.b.p.games["Owenheal"].fail.clear()
        if yd is not None:
            s.b.p.walkers["Owentank"] = 0.0
            self.keep_main(s, yd)
        s.mob_on("Owenlight", hp=15)
        got = full(s, 1)
        self.assertEqual(got[0][:4], ("cast", PWS, IDS["Owenlight"], MOBBED_ROWS + "C2_danger"), got)
        if yd is not None:
            self.keep_main(s, yd)
        return full(s, 1)[0]

    def test_in_the_cooldown_no_hold_when_the_main_will_be_beyond_30_yd(self):
        s = Scene()
        g = self.standing_after_a_shield(s, yd=26.0)
        self.assertEqual((g[0], g[3]), ("move", "Owenheal/R_retreat/walk"), g)

    def test_in_the_cooldown_no_hold_for_a_bar_that_will_not_fit(self):
        s = Scene()
        s.g().memory["mobbed_stand"] = {"since": s.b.p.pipe.retreat.since, "s": 4.0, "t": None, "at": None,
                                        "act": None, "capped": False}
        g = self.standing_after_a_shield(s)
        self.assertEqual((g[0], g[3]), ("move", "Owenheal/R_retreat/walk"), ("8 - 4 - 2 rounds < 2.5 s", g))

    def test_the_main_exactly_30_yd_is_near(self):
        """Standing between points (no stop, no cooldown), the main exactly 30 yd off: it may stand, the bar at once."""
        s = Scene()
        s.b.p.games["Owenheal"].fail["move_to"] = "ERR no path"
        s.round()
        s.b.p.games["Owenheal"].fail.clear()
        s.b.p.walkers["Owentank"] = 0.0
        self.keep_main(s, 30.0)
        s.mob_on("Owenlight")
        g = full(s, 1)[0]
        self.assertEqual((g[0], g[3], g[4]), ("cast", MOBBED_ROWS + "C4_heal", 30.0), g)
        self.assertIn(g[1], BARS)
        self.assertEqual(s.lines("mobbed")[0]["stand"], "yes")


class WalkingInstants(unittest.TestCase):
    """Follow-up review item 4: walking, the rows leave their instants to mobbed_instant after the walk (the walk's
    move goes first); C2's emergency instant still goes out at once (as C2 in a fight)."""

    def test_the_walk_goes_first_the_renew_after(self):
        """Owenlight mobbed 38 yd off (beyond 36: only instants for him from here), Weakened Soul on him: the walk sends
        its moves in the same rounds as without 撤退 b; the Renew goes out in a round the walk leaves free
        (mobbed_instant), never by the rows."""
        def run(off):
            s = Scene(off=off)
            hx, hy, hz = s.b.p.pos("Owenheal")
            s.b.p.set("Owenlight", pos=(hx, hy + 38.0, hz))
            s.mob_on("Owenlight", hp=40)
            s.g().memory["shield"] = {IDS["Owenlight"]: s.b.p.now[0]}
            got = full(s, 6)
            return [k for k, x in enumerate(got) if x[0] == "move"], got
        plain, _ = run(True)
        moves, got = run(False)
        self.assertTrue(plain, "the walk moves in these rounds")
        self.assertEqual(moves, plain, got)
        self.assertIn(("cast", RENEW, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant"), [x[:4] for x in got])
        self.assertFalse([x for x in got if MOBBED_ROWS in x[3]], got)


class Rooted(unittest.TestCase):
    """Follow-up review item 6: with the switch retreat_rooted on, a hold in place (its rooted group decides) is no
    stand of 撤退 b: its seconds do not count into the 8 s. Off: as before."""

    def scene(self, on):
        s = Scene(settings={n: {"retreat_rooted": on} for n in IDS})
        s.b.p.walkers["Owentank"] = 2.0
        s.mob_on("Owenlight")
        full(s, 2)                                   # the stop at t0, the Heal at t0 + 1
        p = s.b.p
        p.party["Owenheal"]["auras"] = [{"name": "Frost Nova", "type": "debuff", "remaining_sec": 8.0}]
        p.walkers["Owenheal"] = 0.0
        return s

    def test_on_the_hold_ends_the_stand(self):
        s = self.scene(True)
        got = full(s, 5)
        self.assertTrue(all("/R_retreat/rooted/" in g[3] for g in got), got)
        st = s.g().memory["mobbed_stand"]
        self.assertEqual((st["t"], st["s"]), (None, 2.0), "the stop and the Heal's round, not the hold")
        s.b.p.party["Owenheal"]["auras"] = []
        s.b.p.walkers["Owenheal"] = 7.0
        full(s, 3)
        self.assertLess(stood(s), 6.0, "5 s held in place are not in it")
        self.assertFalse(s.lines("mobbed_cap"))

    def test_off_as_before(self):
        s = self.scene(False)
        full(s, 5)
        self.assertIsNotNone(s.g().memory["mobbed_stand"]["t"], "the stand goes on (no rooted group)")


class Cap(unittest.TestCase):
    """Decision 2: per retreat it stands to cast at most 8 s in all (from the stop to the walk's next move); then the
    walk goes on with instants between the legs; the use is logged (mobbed_end stood_s) and the cap (mobbed_cap)."""

    def scene(self):
        s = Scene()
        s.b.p.walkers["Owentank"] = 2.0          # the main stays within 30 yd, still walking (no "stuck" end)
        s.mob_on("Owenlight")
        return s

    def test_it_stands_8_s_at_most_then_walks_with_instants(self):
        s = self.scene()
        t0 = s.b.p.now[0]
        got = full(s, 14)
        walk = next(k for k, g in enumerate(got) if g[3] == "Owenheal/R_retreat/walk")
        self.assertTrue(all(MOBBED_ROWS in g[3] for g in got[:walk]), got)
        self.assertEqual(walk, 8, ("the stop at 0, Heals at 1 and 4, its walk at 8", got))
        self.assertFalse([g for g in got[walk:] if MOBBED_ROWS in g[3]], got)
        self.assertIn(("cast", PWS, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant"),
                      [g[:4] for g in got[walk:]], "instants on him between the legs")
        cap = s.lines("mobbed_cap")
        self.assertEqual(len(cap), 1, s.lines())
        self.assertEqual((cap[0]["member"], cap[0]["cap_s"]), ("Owenlight", 8.0))
        self.assertLessEqual(cap[0]["stood_s"], 8.0)
        self.assertGreater(cap[0]["stood_s"], 7.0, "follow-up review item 5: logged at the real cap, no round left")
        self.assertEqual(s.g().memory["mobbed_stand"]["s"], 8.0)
        self.assertLessEqual(s.b.p.now[0] - t0, 14.0)
        s.hp("Owenlight", 80)
        s.round()
        end = s.lines("mobbed_end")
        self.assertEqual([(x["stood_s"], x["retreat_stood_s"]) for x in end], [(8.0, 8.0)], s.lines())
        s.mob_on("Owenfrost", hp=35)              # a new case in the same retreat: its 8 s are used up
        got = full(s, 3)
        self.assertEqual(s.lines("mobbed")[-1]["stand"], "cap")
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3]], got)

    def test_no_bar_that_would_end_past_the_8_s(self):
        """At 7 s of standing a 2.5 s Heal does not fit: only an instant, then the walk."""
        s = self.scene()
        got = full(s, 9)
        bars_at = [k for k, g in enumerate(got) if g[1] in BARS]
        self.assertEqual(bars_at, [1, 4], got)
        self.assertEqual(got[7][1], RENEW, ("an instant standing in the last round", got))

    def test_a_second_case_in_the_same_retreat_has_only_what_is_left(self):
        s = self.scene()
        full(s, 6)                                # stood 6 s: the stop, two Heals (the second runs out at 6.5)
        s.hp("Owenlight", 80)
        full(s, 2)                                # its bar runs out, the case ends, the walk goes on
        self.assertEqual([x["why"] for x in s.lines("mobbed_end")], ["hp"])
        used = s.g().memory["mobbed_stand"]["s"]
        self.assertGreaterEqual(used, 6.0)
        s.mob_on("Owenfrost", hp=35)
        got = full(s, 6)
        self.assertFalse([g for g in got if g[1] in BARS], ("no 2.5 s bar fits in what is left", got))
        self.assertLessEqual(stood(s), 8.0)
        self.assertEqual(s.lines("mobbed_cap"), [], "follow-up review item 5: a bar that does not fit is no cap")
        s.hp("Owenfrost", 80)
        s.round()
        first, second = s.lines("mobbed_end")
        self.assertEqual(first["stood_s"], first["retreat_stood_s"])
        self.assertEqual(second["retreat_stood_s"], round(stood(s), 1))
        self.assertEqual(second["stood_s"], round(second["retreat_stood_s"] - first["retreat_stood_s"], 1),
                         "each case its own seconds, the retreat's in all")

    def test_two_mobbed_teammates_do_not_keep_it_past_8_s(self):
        """Owenlight and Owenfrost both mobbed: once the 8 s are used (instants for one, then the other, would keep
        it standing), it walks on."""
        s = self.scene()
        s.mob_on("Owenfrost", hp=35)
        got = full(s, 14)
        walk = next(k for k, g in enumerate(got) if g[3] == "Owenheal/R_retreat/walk")
        self.assertLessEqual(walk, 8, got)
        self.assertLessEqual(s.g().memory["mobbed_stand"]["s"], 8.0)
        self.assertFalse([g for g in got[walk:] if MOBBED_ROWS in g[3]], got)

    def test_a_new_retreat_has_its_8_s_again(self):
        c = mock.Mock()
        c.memory = {"mobbed_stand": {"since": 1.0, "s": 8.0, "t": None, "at": None, "act": None, "capped": True}}
        c.info = {"retreat": {"on": True, "since": 2.0, "routes": {}}}
        c.now = 5.0
        self.assertEqual(H.stood_s(c), 0.0)
        self.assertFalse(c.memory["mobbed_stand"]["capped"])
        c.memory["mobbed_stand"].update(t=3.0, s=1.5)
        self.assertEqual(H.stood_s(c), 3.5, "the current stand counts")


class MainDistance(unittest.TestCase):
    """Review item 2: it stands to cast only while the main is within 30 yd (SAFE_ANCHOR_YD, as C3 / C4 in a fight);
    beyond, it walks with instants, so the party never runs far from a healer that stopped; the distance is logged."""

    def test_the_main_beyond_30_yd_it_walks_and_shields_him(self):
        """The main kept 35 yd west of the healer (both walk west): no stand, a shield on Owenlight between the legs."""
        s = Scene()
        s.b.p.walkers["Owentank"] = 0.0

        def keep():
            hx, hy, hz = s.b.p.pos("Owenheal")
            s.b.p.set("Owentank", pos=(hx - 35.0, hy, hz))
        keep()
        s.mob_on("Owenlight", hp=40)
        got = []
        for _ in range(5):
            keep()
            got += full(s, 1)
        self.assertFalse([g for g in got if MOBBED_ROWS in g[3] or g[1] in BARS], got)
        self.assertIn(("cast", PWS, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_instant"), [g[:4] for g in got])
        start = s.lines("mobbed")[0]
        self.assertEqual(start["stand"], "main_far")
        self.assertGreater(start["main_yd"], 30)

    def test_standing_until_the_main_is_beyond_30_yd_then_it_walks_on(self):
        """The main walks on 7 yd a round: no bar starts once it is beyond 30 yd; the one running then ends and the
        walk goes on; the healer never falls 50 yd behind."""
        s = Scene()
        s.mob_on("Owenlight")
        got = [g for g in full(s, 12) if g[3].startswith("Owenheal/R_retreat/")]
        bars = [g for g in got if g[0] == "cast" and g[1] in BARS]
        self.assertTrue(bars, got)
        self.assertTrue(all(g[4] <= H.MOBBED_MAIN_YD for g in bars), ("a bar only within 30 yd", got))
        walk = next(k for k, g in enumerate(got) if g[3] == "Owenheal/R_retreat/walk")
        self.assertGreater(got[walk][4], H.MOBBED_MAIN_YD, got)
        self.assertFalse([g for g in got[walk:] if g[1] in BARS], got)
        self.assertLess(max(g[4] for g in got), 50, got)
        self.assertEqual(H.MOBBED_MAIN_YD, H.SAFE_ANCHOR_YD)

    def test_the_lines_say_how_far_the_main_is(self):
        s = Scene()
        s.mob_on("Owenlight")
        full(s, 3)
        s.hp("Owenlight", 80)
        full(s, 4)
        start, end = s.lines("mobbed")[0], s.lines("mobbed_end")[0]
        self.assertLess(start["main_yd"], 10)
        self.assertGreater(end["main_yd"], start["main_yd"], "the main walked on while it stood")


class GlobalCooldown(unittest.TestCase):
    """Review item 4: in the global cooldown the rows hold only while it stands (the bar comes next round); while it
    walks they leave the round to the walk (its move is re-sent)."""

    def test_walking_in_the_global_cooldown_the_walk_goes_on(self):
        """Owenfrost and Owenlight mobbed 37-38 yd off to the north (beyond 36: from here only instants for them), the
        healer walking west: a Renew on Owenfrost (mobbed_instant after the walk: the rows leave walking instants to
        it, follow-up review item 4); the next round, in the global cooldown, the Renew on Owenlight is not sent and the
        walk, due for its re-send, moves on (no HOLD at the rows)."""
        s = Scene()
        hx, hy, hz = s.b.p.pos("Owenheal")
        s.b.p.set("Owenlight", pos=(hx, hy + 38.0, hz))
        s.b.p.set("Owenfrost", pos=(hx, hy + 37.0, hz))
        s.mob_on("Owenlight", hp=40)
        s.mob_on("Owenfrost", hp=35)
        g = s.g()
        now = s.b.p.now[0]
        g.memory["shield"] = {IDS["Owenlight"]: now, IDS["Owenfrost"]: now}   # Weakened Soul: Renew is what is left
        res = s.round()
        self.assertEqual((act(res["Owenheal"]).get("spell"), act(res["Owenheal"]).get("target"), by(res, "Owenheal")),
                         (RENEW, IDS["Owenfrost"], "Owenheal/R_retreat/mobbed_instant"))
        self.assertTrue(g.memory.get("move"), "walking")
        g.memory["move"]["sent"] -= 5.0                               # its re-send is due
        t = s.b.p.now[0]
        res = s.round()
        self.assertGreater(g.memory.get("gcd_until", 0.0), t, "that round was inside the global cooldown")
        self.assertEqual((act(res["Owenheal"]).get("do"), by(res, "Owenheal")), ("move", "Owenheal/R_retreat/walk"))

    def test_standing_in_the_global_cooldown_it_holds_for_the_bar(self):
        """Standing (after its stop), Owenlight in danger: the shield, then in the cooldown a HOLD at the rows (the
        Heal comes next round), not the walk."""
        s = Scene()
        s.b.p.games["Owenheal"].fail["move_to"] = "ERR no path"   # it stands
        s.round()
        s.b.p.games["Owenheal"].fail.clear()
        s.mob_on("Owenlight", hp=15)
        got = full(s, 3)
        self.assertEqual(got[0][:4], ("cast", PWS, IDS["Owenlight"], MOBBED_ROWS + "C2_danger"), got)
        self.assertEqual(got[1][:4], (None, None, None, MOBBED_ROWS + "C2_danger"), ("the cooldown's HOLD", got))
        self.assertIn(got[2][1], BARS, got)


class Stand(unittest.TestCase):
    """The stand's seconds (decision 2): from the stop (or the first bar while it stands) to the walk's next move."""

    def test_stood_s_counts_from_the_stop_to_the_walks_move(self):
        s = Scene()
        s.mob_on("Owenlight")
        t0 = s.b.p.now[0]
        full(s, 3)                                # the stop at t0, the Heal at t0 + 1, its bar
        s.hp("Owenlight", 80)
        got = full(s, 3)                          # the bar runs out (t0 + 3.5), the walk's move at t0 + 4
        k = next(i for i, g in enumerate(got) if g[3] == "Owenheal/R_retreat/walk")
        t_walk = t0 + 3 + k
        end = s.lines("mobbed_end")[0]
        self.assertEqual(end["stood_s"], round(t_walk - t0, 1), (got, end))
        full(s, 1)
        self.assertEqual(s.g().memory["mobbed_stand"]["s"], round(t_walk - t0, 1))
        self.assertIsNone(s.g().memory["mobbed_stand"]["t"])

    def test_a_hold_in_the_cooldown_keeps_the_stand(self):
        """Walking: the stop for the Heal; a round in the global cooldown: HOLD at the rows; the Heal: one stand from
        the stop on, not ended by the stop it sent itself."""
        s = Scene()
        s.mob_on("Owenlight")
        t_stop = s.b.p.now[0]
        got = full(s, 1)
        self.assertEqual((got[0][0], got[0][3]), ("move", MOBBED_ROWS + "C4_heal"), got)
        s.g().memory["gcd_until"] = s.b.p.now[0] + 0.5
        got = full(s, 2)
        self.assertEqual((got[0][0], got[0][3]), (None, MOBBED_ROWS + "C4_heal"), ("the cooldown's HOLD", got))
        self.assertIn(got[1][1], BARS, got)
        st = s.g().memory["mobbed_stand"]
        self.assertEqual((st["t"], st["s"]), (t_stop, 0.0))

    def test_the_leg_is_logged_anew_when_the_walk_goes_on(self):
        """The main walks off beyond 30 yd while it stands (the case still on): the walk goes on and logs its leg again,
        its time from there."""
        s = Scene()
        s.mob_on("Owenlight")
        for _ in range(12):
            t = s.b.p.now[0]
            n = len([x for x in s.lines() if x["retreat"] == "leg"])
            res = s.round()
            if by(res, "Owenheal") == "Owenheal/R_retreat/walk":
                break
        else:
            self.fail("it never walked on")
        self.assertFalse(s.lines("mobbed_end"), "the case is still on (the main far)")
        legs = [x for x in s.lines() if x["retreat"] == "leg"]
        self.assertEqual(len(legs), n + 1, "a leg line in the round the walk goes on")
        self.assertEqual(s.g().memory["retreat_walk"]["leg_t"], t)


class Unchanged(unittest.TestCase):
    """Below the line nothing changes: the healer sends what it sent in the retreat without 撤退 b."""

    def both(self, k=3, hp=40, east_yd=None, rounds=5):
        out = []
        for off in (True, False):
            s = Scene(off=off)
            if east_yd is not None:
                hx, hy, hz = s.b.p.pos("Owenheal")
                s.b.p.set("Owenlight", pos=(hx + east_yd, hy, hz))
            s.mob_on("Owenlight", k=k, hp=hp)
            out.append(([(d, b) for d, _sp, b in acts(s, rounds)], s))
        (plain, _s0), (now, s) = out
        self.assertEqual(plain, now)
        self.assertFalse([b for _d, b in now if "mobbed" in b], now)
        self.assertFalse(s.lines("mobbed"))
        return now

    def test_two_mobs_below_half_the_walk_as_before(self):
        self.assertIn(("move", "Owenheal/R_retreat/walk"), self.both(k=2, hp=40))

    def test_three_mobs_at_60_pct_the_walk_as_before(self):
        self.assertIn(("move", "Owenheal/R_retreat/walk"), self.both(k=3, hp=60))

    def test_three_mobs_at_50_pct_is_not_below_half(self):
        self.both(k=3, hp=50)

    def test_three_mobs_on_him_45_yd_off_the_walk_as_before(self):
        self.both(east_yd=45.0, rounds=4)

    def test_the_other_four_trees_do_the_same(self):
        """The same mobbed paladin: the tank, the paladin, the mage and the rogue send what they sent without 撤退 b."""
        runs = []
        for off in (True, False):
            s = Scene(off=off)
            s.mob_on("Owenlight")
            rounds = []
            for _ in range(5):
                res = s.round()
                rounds.append({n: (res[n]["action"], res[n]["by"]) for n in OTHERS})
            runs.append(rounds)
            if not off:
                self.assertTrue(s.lines("mobbed"), "the healer's case was on")
        self.assertEqual(runs[0], runs[1])
        self.assertTrue(all(str(b).startswith(f"{n}/R_retreat/") for rnd in runs[1] for n, (_a, b) in rnd.items()),
                        runs[1])

    def test_the_other_four_trees_have_no_such_group(self):
        for n in OTHERS:
            r = next(ch for ch in TREES[n].children if ch.name == "R_retreat")
            self.assertNotIn("mobbed_heal", [ch.name for ch in r.children], n)
            self.assertNotIn("mobbed_instant", [ch.name for ch in r.children], n)


class Ends(unittest.TestCase):
    def test_back_above_half_its_bar_runs_out_then_it_walks_on(self):
        s = Scene()
        s.mob_on("Owenlight")
        s.round()
        self.assertIn(act(s.round()["Owenheal"]).get("spell"), BARS, "the Heal's bar starts (2.5 s)")
        s.hp("Owenlight", 80)                               # healed (by the paladin, say): the case is over
        res = s.round()
        self.assertEqual(by(res, "Owenheal"), MOBBED_ROWS + "casting", "its bar runs out first")
        leg = s.g().memory["retreat_walk"]["i"] + 1
        for _ in range(3):
            t = s.b.p.now[0]
            res = s.round()
            if by(res, "Owenheal") != MOBBED_ROWS + "casting":
                break
        self.assertEqual((act(res["Owenheal"]).get("do"), by(res, "Owenheal")), ("move", "Owenheal/R_retreat/walk"))
        self.assertEqual([(x["member"], x["why"], x["hp"]) for x in s.lines("mobbed_end")], [("Owenlight", "hp", 80)])
        got = s.lines()
        after = got[[x["retreat"] for x in got].index("mobbed_end") + 1:]
        self.assertEqual([x["leg"] for x in after if x["retreat"] == "leg"], [leg], "the same leg logged anew")
        self.assertEqual(s.g().memory["retreat_walk"]["leg_t"], t, "its time counted from there (no stand in it)")

    def test_down_to_two_mobs_it_walks_on(self):
        s = Scene()
        s.mob_on("Owenlight")
        s.round()                                          # the stop (no bar yet)
        s.mob_on("Owenlight", k=2)
        res = s.round()
        self.assertEqual((act(res["Owenheal"]).get("do"), by(res, "Owenheal")), ("move", "Owenheal/R_retreat/walk"))
        self.assertEqual([x["why"] for x in s.lines("mobbed_end")], ["mobs"])

    def test_he_dies_it_walks_on(self):
        s = Scene()
        s.mob_on("Owenlight")
        s.round()
        s.b.p.set("Owenlight", alive=False, hp=0)
        res = s.round()
        self.assertEqual(by(res, "Owenheal"), "Owenheal/R_retreat/walk")
        self.assertEqual([x["why"] for x in s.lines("mobbed_end")], ["gone"])

    def test_the_retreat_ends_meanwhile(self):
        s = Scene()
        s.mob_on("Owenlight")
        s.round()
        s.b.p.pipe.retreat.state = "done"                  # module 2 ended it (撤退 a, say)
        s.b.p.pipe.retreat.routes = {}
        res = s.round()
        self.assertFalse(by(res, "Owenheal").startswith("Owenheal/R_retreat"), res["Owenheal"]["by"])
        end = s.lines("mobbed_end")
        self.assertEqual([x["why"] for x in end], ["retreat_over"])
        self.assertEqual((end[0]["stood_s"], end[0]["retreat_stood_s"]), (1.0, 1.0), "the stop round")
        self.assertNotIn("mobbed", s.g().memory)


class NeverStuck(unittest.TestCase):
    """Nothing it can cast: the walk goes on that round (it never stands there waiting)."""

    def test_out_of_mana_it_walks(self):
        s = Scene()
        s.b.p.walkers["Owenheal"] = 0.0                    # (a walker's record is rebuilt each round: mana 90 % again)
        s.b.p.set("Owenheal", mana_pct=10)
        s.mob_on("Owenlight")
        got = acts(s, 3)
        self.assertTrue(all(b in WALKING for _d, _sp, b in got), got)
        self.assertIn("move", [d for d, _sp, _b in got], "its walk is sent again")
        self.assertTrue(s.lines("mobbed"), "the case is on, nothing to cast")

    def test_out_of_sight_it_walks_and_follows_nobody(self):
        s = Scene()
        hx, hy, hz = s.b.p.pos("Owenheal")
        s.b.p.set("Owenlight", pos=(hx + 12.0, hy, hz))   # out of sight counts beyond 5 yd
        s.mob_on("Owenlight")
        got = []
        for _ in range(3):
            s.g().memory.setdefault("los", {})[IDS["Owenlight"]] = [s.b.p.now[0] - 1, s.b.p.now[0] - 0.5]
            res = s.round()
            got.append((act(res["Owenheal"]).get("do"), by(res, "Owenheal")))
        self.assertNotIn("follow", [d for d, _b in got])
        self.assertTrue(all(b in WALKING for _d, b in got), got)

    def test_every_spell_cooling_it_walks(self):
        s = Scene()
        s.mob_on("Owenlight")
        with mock.patch("decide.context.Context.ready", lambda self, name: False):
            got = acts(s, 2)
        self.assertTrue(all(b in WALKING for _d, _sp, b in got), got)


class SelfGuard(unittest.TestCase):
    """Supervisor 2026-12-08, msg_06232534b4a9: "撤退中治疗只要正在被打（1 只以上），就提前护自己——没有 Weakened Soul 且血
    <80% 放盾，血 <70% 补 Renew，绝望祷言照旧只在 <20% 救急。救急线 20% 太晚，挨着打的治疗应该先上盾". R_retreat/self_guard
    (healer.r_self_guard) after instant_heal, before mobbed_instant: instants only, the walk goes on; nobody needs to
    be mobbed."""

    def run_hit(self, hp, k=1, rounds=8):
        s = Scene()
        s.mob_on("Owenheal", k=k, hp=hp, held=False)
        got = full(s, rounds)
        return s, got, [(g[1], g[2]) for g in got if g[0] == "cast" and g[3] == "Owenheal/R_retreat/self_guard"]

    def test_hit_below_80_it_shields_itself_then_below_70_renews(self):
        s, got, mine = self.run_hit(75)
        self.assertEqual(mine, [(PWS, None)], ("75 %: the shield only (renew from < 70 %)", got))
        self.assertFalse(s.b.p.mobs and [g for g in got if MOBBED_ROWS in g[3]], "nobody mobbed: no 撤退 b rows")
        self.assertGreaterEqual(sum(1 for g in got if g[0] == "move"), 3, ("it keeps walking", got))
        s, got, mine = self.run_hit(65)
        self.assertEqual(mine, [(PWS, None), (RENEW, None)], ("65 %: shield, then renew (Weakened Soul)", got))

    def test_not_below_80_or_not_hit_nothing_for_itself(self):
        _s, got, mine = self.run_hit(85)
        self.assertEqual(mine, [], got)
        self.assertFalse([g for g in got if g[0] == "cast" and g[2] is None], ("no cast on itself at 85 %", got))
        s = Scene()
        s.hp("Owenheal", 60)                                  # not hit: only instant_heal's emergencies, as before
        got = full(s, 6)
        self.assertFalse([g for g in got if g[3] == "Owenheal/R_retreat/self_guard"], got)

    def test_desperate_prayer_is_not_its_own(self):
        """At 30 % (above the 20 % emergency line) hit by one mob: shield and renew, never Desperate Prayer."""
        _s, got, mine = self.run_hit(30)
        self.assertEqual([sp for sp, _t in mine], [PWS, RENEW], got)
        self.assertFalse([g for g in got if g[1] == DP], ("no prayer above the emergency line", got))

    def test_low_mana_nothing(self):
        s = Scene()
        s.mob_on("Owenheal", k=1, hp=60)                 # held: a walker's record is rebuilt each round (mana 90 %)
        s.b.p.set("Owenheal", mana_pct=5)
        got = full(s, 5)
        self.assertFalse([g for g in got if g[3] == "Owenheal/R_retreat/self_guard"], got)


class Table(unittest.TestCase):
    def test_the_group_comes_before_the_walk_its_rows_in_order(self):
        r = next(ch for ch in H.TREE.children if ch.name == "R_retreat")
        # no general self_save / casting rows: a bar of before the retreat holds nothing, the walk drops it (Supervisor
        # msg_d1208f0117a9); the group's first two rows hold only 撤退 b's own bars (b_busy; C, msg_93b5c09eaa35);
        # rooted_bar before it holds only a ROOTED row's bar once the root is over (msg_b6ee00c67622 item 1)
        self.assertEqual([ch.name for ch in r.children],
                         ["rooted", "stop_attack", "rooted_bar", "mobbed_heal", "walk", "instant_heal", "self_guard",
                          "mobbed_instant", "hold"])
        grp = r.children[3]
        self.assertIsInstance(grp, Group)
        self.assertEqual([ch.name for ch in grp.children], [n for n, _w, _t in H.MOBBED])
        self.assertEqual([n for n, _w, _t in H.MOBBED], ["self_save", "casting", "adopt_bar", "C2_danger", "C4_heal"])
        self.assertEqual((H.MOBBED[0][1], H.MOBBED[0][2]), (H.b_busy, H.SELF_SAVE_IN_BAR))
        self.assertIs(H.MOBBED[1][1], H.b_busy)
        self.assertIs(H.MOBBED[1][2](None), HOLD)
        # msg_b6ee00c67622 item 2: a bar of the retreat's start on a mobbed teammate, while it may stand
        self.assertEqual((H.MOBBED[2][1], H.MOBBED[2][2]), (H.adoptable, H.b_adopt))
        self.assertEqual([w for _n, w, _t in H.MOBBED[3:]], [H.stand_ok, H.stand_ok], "only while it may stand")
        self.assertEqual([t.__name__ for _n, _w, t in H.MOBBED[3:]], ["b_c2", "b_c4"])
        self.assertIsInstance(r.children[6], Rule)
        self.assertEqual((H.MOBBED_MOBS, H.MOBBED_HP, H.MOBBED_STAND_MAX_S, H.MOBBED_MAIN_YD), (3, 50, 8.0, 30.0))


class Lines(unittest.TestCase):
    def test_one_line_each_with_the_second_pass_on(self):
        s = Scene(settings={n: {"second_action": True} for n in IDS})
        s.mob_on("Owenlight")
        for _ in range(4):
            s.round()
        s.hp("Owenlight", 80)
        for _ in range(4):
            s.round()
        self.assertEqual(len(s.lines("mobbed")), 1, s.lines())
        self.assertEqual(len(s.lines("mobbed_end")), 1, s.lines())
        start, end = s.lines("mobbed")[0], s.lines("mobbed_end")[0]
        self.assertEqual({k for k in start if k not in ("t", "src", "dry_run")},
                         {"retreat", "member", "hp", "mobs", "yd", "main_yd", "stand", "after_s"})
        self.assertEqual({k for k in end if k not in ("t", "src", "dry_run")},
                         {"retreat", "member", "why", "after_s", "hp", "main_yd", "stood_s", "retreat_stood_s"})
        self.assertGreater(start["after_s"], 0)
        self.assertGreater(end["stood_s"], 0)
        self.assertFalse([x for x in s.lines() if "started" in x])


if __name__ == "__main__":
    unittest.main()
