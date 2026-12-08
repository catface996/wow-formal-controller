"""撤退 b (Supervisor msg_55b3a13596e0 for the user, who decided by the scorecard
orca/scorecard-guard-changes-20261208.md #4: "撤退中有人被 ≥3 只追打且血 <50% → 治疗照常加血（不只救急）"; it overrides
his "暂时不需要优化撤退方案"). 2026-12-08 18:44:56 Owenheal itself 42 % with 3 mobs on it, 19:11:17 Owenfrost 39 % with
5 on him 2-12 yd away: it cast only instants between the legs and both died. In a retreat, while someone within 40 yd
has 3 or more mobs on him and is below 50 %, R_retreat/mobbed_heal (decide/trees/healer.py MOBBED, before the walk)
heals as C_fight does, cast bars included. The five real guards on one record (decide/tests/party.py), in the retreat
scene of test_retreat.Back.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import math
import unittest
from unittest import mock

from decide.tests.party import IDS, act, mob
from decide.tests.test_retreat import Back, by, retreating
from decide.tree import HOLD, Group
from decide.trees import healer as H
from decide.trees import TREES

BARS = {2050, 2052, 2053, 2054}           # Lesser Heal 1-3, Heal 1 (decide/tests/test_healer.py PRIEST)
HEAL, PWS = 2054, 600
OTHERS = ("Owentank", "Owenlight", "Owenfrost", "Owenblade")
WALKING = ("Owenheal/R_retreat/walk", "Owenheal/R_retreat/hold")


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

    def mob_on(self, name, k=3, hp=40, yd=2.0):
        """k mobs on member `name` (yd off, their target him, his status lists them; earlier ones of this helper taken
        off him), his hp set without a fall to read (module 2's hp history cleared); he stops walking (they hold
        him)."""
        p = self.b.p
        x, y, z = p.pos(name)
        ids = [f"{name}-{i}" for i in range(k)]
        p.mobs = [m for m in p.mobs if not m["id"].startswith(name + "-")] + \
            [mob(i, (x + yd, y + j, z), name) for j, i in enumerate(ids)]
        keep = [a["id"] for a in p.party[name]["attackers"] if not a["id"].startswith(name + "-")]
        p.set(name, attackers=keep + ids, combat=True, hp=hp)
        p.pipe.hp_seen.pop(name, None)
        p.walkers[name] = 0.0

    def hp(self, name, hp):
        self.b.p.set(name, hp=hp)
        self.b.p.pipe.hp_seen.pop(name, None)

    def g(self, name="Owenheal"):
        return self.b.p.guards[name]

    def lines(self, kind=None):
        return [x for x in self.b.lines("Owenheal") if kind is None or x["retreat"] == kind]


def acts(s, rounds, who="Owenheal"):
    """[(do, spell, by)] of `who` for `rounds` rounds."""
    out = []
    for _ in range(rounds):
        res = s.round()
        a = act(res[who])
        out.append((a.get("do"), a.get("spell"), by(res, who)))
    return out


class Heals(unittest.TestCase):
    def test_three_on_the_paladin_below_half_it_stops_and_heals_with_a_bar(self):
        s = Scene()
        s.mob_on("Owenlight")
        self.assertTrue(s.g().memory.get("move"), "on its way to a point of its way back")
        got = acts(s, 4)
        self.assertEqual((got[0][0], got[0][2]), ("move", "Owenheal/R_retreat/mobbed_heal/C4_heal"), got)
        self.assertEqual((got[1][0], got[1][2]), ("cast", "Owenheal/R_retreat/mobbed_heal/C4_heal"), got)
        self.assertIn(got[1][1], BARS)
        self.assertEqual(got[2], (None, None, "Owenheal/R_retreat/mobbed_heal/casting"), "its bar runs")
        self.assertEqual([(x["member"], x["hp"], x["mobs"]) for x in s.lines("mobbed")], [("Owenlight", 40, 3)])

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
                         ("cast", HEAL, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_heal/C4_heal"))

    def test_itself_mobbed_it_heals_itself_with_a_bar(self):
        s = Scene()
        s.mob_on("Owenheal")
        self.assertEqual(act(s.round()["Owenheal"]).get("do"), "move")
        a = act(s.round()["Owenheal"])
        self.assertIn(a.get("spell"), BARS)
        self.assertIsNone(a.get("target"), "on itself")
        self.assertEqual(s.lines("mobbed")[0]["member"], "Owenheal")

    def test_in_danger_the_instant_first_without_bars_while_walking_then_a_bar(self):
        s = Scene()
        s.mob_on("Owenlight", hp=15)
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (PWS, IDS["Owenlight"], "Owenheal/R_retreat/mobbed_heal/C2_danger"))
        self.assertFalse({f["spell"] for f in a.get("fallback") or []} & BARS, "walking: no bar in the fallbacks")
        got = acts(s, 4)
        self.assertTrue(any(sp in BARS for _d, sp, _b in got), ("then a bar on him", got))
        self.assertTrue(all("/mobbed_heal/" in b for _d, _sp, b in got), got)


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


class Ends(unittest.TestCase):
    def test_back_above_half_its_bar_runs_out_then_it_walks_on(self):
        s = Scene()
        s.mob_on("Owenlight")
        s.round()
        self.assertIn(act(s.round()["Owenheal"]).get("spell"), BARS, "the Heal's bar starts (2.5 s)")
        s.hp("Owenlight", 80)                               # healed (by the paladin, say): the case is over
        res = s.round()
        self.assertEqual(by(res, "Owenheal"), "Owenheal/R_retreat/mobbed_heal/casting", "its bar runs out first")
        leg = s.g().memory["retreat_walk"]["i"] + 1
        for _ in range(3):
            t = s.b.p.now[0]
            res = s.round()
            if by(res, "Owenheal") != "Owenheal/R_retreat/mobbed_heal/casting":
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
        self.assertEqual([x["why"] for x in s.lines("mobbed_end")], ["retreat_over"])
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


class Table(unittest.TestCase):
    def test_the_group_comes_before_the_walk_its_rows_in_order(self):
        r = next(ch for ch in H.TREE.children if ch.name == "R_retreat")
        self.assertEqual([ch.name for ch in r.children],
                         ["rooted", "stop_attack", "mobbed_heal", "walk", "instant_heal", "hold"])
        grp = r.children[2]
        self.assertIsInstance(grp, Group)
        self.assertEqual([ch.name for ch in grp.children], [n for n, _w, _t in H.MOBBED])
        self.assertEqual([n for n, _w, _t in H.MOBBED], ["casting", "C2_danger", "C4_heal"])
        self.assertIs(H.MOBBED[0][2](None), HOLD)
        self.assertEqual([t.__name__ for _n, _w, t in H.MOBBED[1:]], ["c2_danger", "c4_heal"])
        self.assertEqual((H.MOBBED_MOBS, H.MOBBED_HP), (3, 50))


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
        start = s.lines("mobbed")[0]
        self.assertEqual({k for k in start if k not in ("t", "src", "dry_run")},
                         {"retreat", "member", "hp", "mobs", "yd", "after_s"})
        self.assertGreater(start["after_s"], 0)


if __name__ == "__main__":
    unittest.main()
