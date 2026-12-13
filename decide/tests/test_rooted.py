"""Held in place in a retreat (Supervisor for the user 2026-12-08, msg_1f58903c6869: "撤退中身上有定身类 debuff（Frost
Nova 等 root/stun）时，不跳点、不换路，原地反击身边在打自己的怪，定身结束再接着撤；所有职业都适用（治疗定身时照常读条治疗）").
At 17:42 that day Owentank died in a retreat in Hillsbrad: its walk was found stuck and the leg skipped; Torn Fin
Tidehunters' Frost Nova (8 s) held four members at once. The five real guards on one record (decide/tests/party.py),
in the retreat scene of test_retreat.Back.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import types
import unittest
from pathlib import Path

from decide import marks
from decide.tests.party import IDS, SPELL, Party, act, mob
from decide.tests.test_retreat import Back, by, retreating
from decide.trees import healer as H
from decide.trees import mage as M
from decide.trees import shared as S
from decide.tree import Group, Rule

MELEE = ("Owentank", "Owenlight", "Owenblade")
HEAL, LH, RENEW, PWS = 2054, 2053, 6074, 600   # the healer book's ids (decide/tests/test_healer.py PRIEST)
BLAST, BOLT, BALL, NOVA = (SPELL["Owenfrost"][n] for n in ("Fire Blast", "Frostbolt", "Fireball", "Frost Nova"))


def aura(name="Frost Nova", left=8.0, kind="debuff"):
    return {"name": name, "type": kind, "remaining_sec": left}


ON = {n: {"retreat_rooted": True} for n in IDS}   # decide/config.json retreat_rooted (off in the file, 2026-12-08)


def switched(on=True, **more):
    """{member: settings}: retreat_rooted on (or off) for all five, plus more {key: value} for all five."""
    return {n: {"retreat_rooted": on, **more} for n in IDS}


class Scene:
    """A retreat under way: all five walk their ways back (7 yd a round), the tank still fights (the retreat stays
    on), the mobs that came wait 60 yd east of the party (no idle mob near anyone). settings: decide/config.json for
    the five (default: retreat_rooted on)."""

    def __init__(self, tank_attacking=None, settings=None):
        self.b = b = Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.settings = settings if settings is not None else ON
        if tank_attacking:
            b.p.guards["Owentank"].memory["attacking"] = tank_attacking
        b.place(Owentank={"combat": True, "attackers": ["m0"]})
        retreating(b)
        b.speed = 0.0
        for m in b.p.mobs:
            m["pos"][0] += 60.0
        self.res = b.round()   # a leg walked

    def round(self):
        self.res = self.b.round()
        return self.res

    def root(self, name, a="Frost Nova", left=8.0, kind="debuff"):
        p = self.b.p
        p.party[name]["auras"] = [x for x in p.party[name]["auras"] if x.get("name") != a] + [aura(a, left, kind)]
        p.walkers[name] = 0.0   # it cannot move

    def free(self, name, a="Frost Nova"):
        p = self.b.p
        p.party[name]["auras"] = [x for x in p.party[name]["auras"] if x.get("name") != a]
        p.walkers[name] = 7.0

    def near(self, mid, name, dx, dy=0.0, on=True, listed=True):
        """A mob dx, dy yards from `name`: its target is `name` (on), its status lists it (listed)."""
        x, y, z = self.b.p.pos(name)
        m = mob(mid, (x + dx, y + dy, z), name)
        if not on:
            m["target"] = None
        self.b.p.mobs.append(m)
        if listed:
            cur = [a["id"] for a in self.b.p.party[name]["attackers"]]
            self.b.p.set(name, attackers=cur + [mid], combat=True)
        return m

    def lines(self, who, kind=None):
        got = self.b.lines(who)
        return [x for x in got if kind is None or x["retreat"] == kind]

    def g(self, name):
        return self.b.p.guards[name]

    def sheep(self, mid):
        marks.write("Tester", {"sheep": {mid: self.b.p.now[0] + 60}}, self.b.p.now[0], self.b.p.tmp / "marks")


def spot_lines(b, who):
    path = b.p.tmp / "logs" / f"decide_{who}.jsonl"
    return [d for d in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "spot" in d]


class Held(unittest.TestCase):
    """shared.held: which auras hold a character, from its own last status."""

    def ctx(self, auras, age=0.2, now=100.0, src=100.0):
        return types.SimpleNamespace(me={"auras": auras, "status_age_s": age}, info={"source": {"ts": src}}, now=now,
                                     flags={})

    def test_a_root_and_a_stun_by_the_debuff_s_name(self):
        self.assertEqual(S.held(self.ctx([aura("Frost Nova")])), ("root", "Frost Nova"))
        self.assertEqual(S.held(self.ctx([aura("Encasing Webs", 6)])), ("root", "Encasing Webs"))
        self.assertEqual(S.held(self.ctx([aura("Hammer of Justice", 5)])), ("stun", "Hammer of Justice"))
        self.assertEqual(S.held(self.ctx([aura("Frost Nova"), aura("War Stomp", 2)])), ("stun", "War Stomp"),
                         "a stun wins over a root")
        self.assertEqual(S.held(self.ctx([aura("Frost Nova", None)])), ("root", "Frost Nova"), "no end given")

    def test_a_slow_an_unknown_debuff_and_a_buff_of_that_name_are_no_hold(self):
        for auras in ([aura("Dazed", 4)], [aura("Curse of Tongues", 20)], [aura("Frost Nova", kind="buff")],
                      [aura("Hammer of Justice", kind="buff")], [], None):
            self.assertIsNone(S.held(self.ctx(auras)), auras)

    def test_an_aura_run_out_by_the_status_age_is_no_hold(self):
        self.assertIsNone(S.held(self.ctx([aura("Frost Nova", 0.4)], age=0.5)))
        self.assertIsNone(S.held(self.ctx([aura("Hammer of Justice", 0.4)], age=0.5)))
        self.assertEqual(S.held(self.ctx([aura("Frost Nova", 0.6)], age=0.5)), ("root", "Frost Nova"))

    def test_a_stale_status_says_nothing(self):
        self.assertIsNone(S.held(self.ctx([aura("Frost Nova")], age=3.5)))
        self.assertIsNone(S.held(self.ctx([aura("Frost Nova")], age=2.0, now=101.5)), "2 s old + the round's 1.5 s")
        self.assertEqual(S.held(self.ctx([aura("Frost Nova")], age=2.5, now=100.2)), ("root", "Frost Nova"))
        self.assertIsNone(S.held(self.ctx([aura("Frost Nova")], age=None)), "never read")

    def test_dazed_is_no_root_in_a_retreat(self):
        s = Scene()
        s.root("Owenblade", "Dazed", 4)
        s.b.p.walkers["Owenblade"] = 7.0
        for _ in range(3):
            res = s.round()
            self.assertNotIn("/rooted", by(res, "Owenblade"))
        self.assertFalse(s.lines("Owenblade", "rooted"))


class HitBack(unittest.TestCase):
    """The melee hit back the nearest mob attacking them (auto-attack only)."""

    def test_rooted_melee_hit_back_the_nearest_mob_on_them_then_swing_on(self):
        for n in MELEE:
            with self.subTest(n):
                s = Scene()
                s.root(n)
                s.near("far", n, 4.0)
                s.near("a", n, 2.0)
                s.near("other", n, 1.0, on=False, listed=False)   # next to it, hitting nobody here
                res = s.round()
                self.assertEqual((act(res[n]).get("do"), act(res[n]).get("target"), by(res, n)),
                                 ("attack", "a", f"{n}/R_retreat/rooted/hit_back"))
                self.assertFalse(res[n]["sent"][1:], "one order")
                res = s.round()
                self.assertEqual((res[n]["action"], by(res, n)), (None, f"{n}/R_retreat/rooted/hit_back"),
                                 "its swings go on")

    def test_a_mob_only_in_its_status_or_only_targeting_it_counts(self):
        s = Scene()
        s.root("Owenblade")
        s.near("listed", "Owenblade", 2.0, on=False)
        res = s.round()
        self.assertEqual(act(res["Owenblade"]).get("target"), "listed")
        s = Scene()
        s.root("Owenblade")
        s.near("targets", "Owenblade", 2.0, listed=False)
        res = s.round()
        self.assertEqual(act(res["Owenblade"]).get("target"), "targets")

    def test_a_sheep_is_left_alone(self):
        s = Scene()
        s.root("Owentank")
        s.near("sheep", "Owentank", 1.0)
        s.near("a", "Owentank", 3.0)
        s.sheep("sheep")
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("target"), "a")

    def test_nothing_in_reach_it_holds(self):
        s = Scene()
        s.root("Owenlight")
        s.near("far", "Owenlight", 7.0)
        res = s.round()
        self.assertEqual((res["Owenlight"]["action"], by(res, "Owenlight")), (None, "Owenlight/R_retreat/rooted/hold"))

    def test_its_order_on_a_mob_still_in_reach_is_kept(self):
        s = Scene()
        s.root("Owentank")
        s.near("b", "Owentank", 4.0)
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("target"), "b")
        s.near("a", "Owentank", 1.0)   # a nearer one comes: no switch while b still hits it in reach
        res = s.round()
        self.assertEqual((res["Owentank"]["action"], by(res, "Owentank")), (None, "Owentank/R_retreat/rooted/hit_back"))


class Stunned(unittest.TestCase):
    def test_a_stun_sends_nothing(self):
        s = Scene()
        for n in IDS:
            s.root(n, "Hammer of Justice", 5)
        for n in MELEE:
            s.near(f"x{n}", n, 2.0)
        s.b.p.set("Owenblade", hp=50)   # a teammate to heal (no fall to read: no danger)
        s.b.p.pipe.hp_seen.pop("Owenblade", None)
        for _ in range(2):
            res = s.round()
            for n in IDS:
                self.assertEqual((res[n]["action"], by(res, n), res[n]["sent"]), (None, f"{n}/R_retreat/rooted/stunned", []),
                                 n)
        self.assertEqual([x["kind"] for x in s.lines("Owenheal", "rooted")], ["stun"])


class Walk(unittest.TestCase):
    """No stuck_skip / stuck_to because of a hold; the same leg once it ends; its attack order stopped again."""

    def test_the_rogue_keeps_its_leg_through_a_root_seen_two_rounds_late(self):
        s = Scene()
        g = s.g("Owenblade")
        s.b.p.walkers["Owenblade"] = 0.0   # rooted now; the status shows it two rounds later
        s.round()
        s.round()
        s.root("Owenblade")
        leg = g.memory["retreat_walk"]["i"]
        for _ in range(2):
            res = s.round()
            self.assertEqual(by(res, "Owenblade"), "Owenblade/R_retreat/rooted/hold")
        for k in ("move", "move_stuck", "retreat_stopped"):
            self.assertNotIn(k, g.memory, k)
        s.free("Owenblade")
        res = s.round()
        legs = len(s.b.p.pipe.retreat.routes["Owenblade"])
        self.assertEqual((act(res["Owenblade"]).get("do"), act(res["Owenblade"]).get("why")),
                         ("move", f"retreat {leg + 1}/{legs}"), "the same leg again")
        self.assertEqual(g.memory["retreat_walk"]["i"], leg)
        self.assertFalse(s.lines("Owenblade", "stuck_skip"))

    def test_the_tank_turns_to_nobody_while_rooted_and_walks_its_leg_after(self):
        s = Scene()
        g = s.g("Owentank")
        s.root("Owentank")
        leg = g.memory["retreat_walk"]["i"]
        for _ in range(4):
            s.round()
        self.assertFalse(s.lines("Owentank", "stuck_to") + s.lines("Owentank", "stuck_skip"))
        self.assertIsNone(g.memory["retreat_walk"].get("to"))
        s.free("Owentank")
        res = s.round()
        legs = len(s.b.p.pipe.retreat.routes["Owentank"])
        self.assertEqual(act(res["Owentank"]).get("why"), f"retreat {leg + 1}/{legs}")

    def test_a_one_round_root_re_sends_the_leg_at_once(self):
        s = Scene()
        for _ in range(4):
            if act(s.res["Owentank"]).get("do") == "move":
                break
            s.round()
        self.assertEqual(act(s.res["Owentank"]).get("do"), "move", "a move just sent")
        s.root("Owentank")
        res = s.round()
        self.assertEqual(by(res, "Owentank"), "Owentank/R_retreat/rooted/hold")
        s.free("Owentank")
        res = s.round()
        self.assertEqual((act(res["Owentank"]).get("do"), by(res, "Owentank")), ("move", "Owentank/R_retreat/walk"),
                         "sent again, not taken for a walk still going")

    def test_after_the_root_its_hit_back_order_is_stopped_once_more(self):
        s = Scene(tank_attacking="m0")
        self.assertIn("stop_attack", [c[1] for c in s.b.p.games["Owentank"].acts()], "stopped at the start")
        s.root("Owentank")
        s.near("a", "Owentank", 2.0)
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("do"), "attack")
        s.free("Owentank")
        s.b.p.mobs = [m for m in s.b.p.mobs if m["id"] != "a"]
        s.b.p.set("Owentank", attackers=["m0"])
        res = s.round()
        self.assertEqual((act(res["Owentank"]).get("do"), by(res, "Owentank")),
                         ("stop_attack", "Owentank/R_retreat/stop_attack"))
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("do"), "move")


class Lines(unittest.TestCase):
    def test_one_rooted_and_one_rooted_end_line_with_the_second_pass_on(self):
        s = Scene(settings=switched(second_action=True))
        for _ in range(2):
            s.round()   # past its first leg
        g = s.g("Owenblade")
        leg = g.memory["retreat_walk"]["i"] + 1
        s.root("Owenblade")
        s.near("a", "Owenblade", 2.0)
        t0 = s.b.p.now[0]
        for _ in range(3):
            s.round()
        s.free("Owenblade")
        s.b.p.mobs = [m for m in s.b.p.mobs if m["id"] != "a"]
        s.b.p.set("Owenblade", attackers=[])
        t1 = s.b.p.now[0]
        for _ in range(3):
            s.round()
        rooted, ended = s.lines("Owenblade", "rooted"), s.lines("Owenblade", "rooted_end")
        self.assertEqual(len(rooted), 1, rooted)
        self.assertEqual(len(ended), 1, ended)
        self.assertEqual(ended[0]["why"], "free")
        legs = len(s.b.p.pipe.retreat.routes["Owenblade"])
        self.assertGreaterEqual(leg, 2)
        r = rooted[0]
        self.assertEqual({k: r[k] for k in ("kind", "aura", "leg", "legs", "to", "hp", "hit_by")},
                         {"kind": "root", "aura": "Frost Nova", "leg": leg, "legs": legs, "to": None, "hp": 100,
                          "hit_by": 1})
        self.assertEqual((ended[0]["aura"], ended[0]["after_s"]), ("Frost Nova", round(t1 - t0, 1)))

    def test_every_tree_ends_its_hold_with_one_line(self):
        for n in IDS:
            with self.subTest(n):
                s = Scene()
                s.root(n)
                s.round()
                s.free(n)
                for _ in range(2):
                    s.round()
                self.assertEqual([x["why"] for x in s.lines(n, "rooted_end")], ["free"])
                self.assertNotIn("rooted", s.g(n).memory)

    def test_the_paladin_s_save_then_its_rooted_line_from_the_second_pass(self):
        """The first pass casts its self save (before R_retreat); the second reaches the rooted group, its line goes
        out with the sent second action, and only once."""
        s = Scene(settings=switched(second_action=True))
        s.root("Owenlight")
        s.near("a", "Owenlight", 2.0)
        s.b.p.set("Owenlight", hp=14)
        res = s.round()
        self.assertEqual(by(res, "Owenlight"), "Owenlight/self_save")
        self.assertEqual((res["Owenlight"]["second"] or {}).get("by"), "Owenlight/R_retreat/rooted/hit_back")
        for _ in range(2):
            s.round()
        self.assertEqual(len(s.lines("Owenlight", "rooted")), 1)

    def test_a_hold_from_an_earlier_retreat_ends_as_retreat_over_and_a_new_one_has_its_own_line(self):
        s = Scene()
        g = s.g("Owenblade")
        g.memory["rooted"] = {"since": -1.0, "kind": "root", "aura": "Web", "t0": s.b.p.now[0] - 5, "last": ["root", "Web"],
                              "until": s.b.p.now[0] + 30}
        s.round()
        self.assertNotIn("rooted", g.memory)
        self.assertEqual([(x["aura"], x["why"], x["after_s"]) for x in s.lines("Owenblade", "rooted_end")],
                         [("Web", "retreat_over", 5.0)])
        g.memory["rooted"] = {"since": -1.0, "kind": "root", "aura": "Web", "t0": 0.0, "last": ["root", "Web"],
                              "until": None}
        s.root("Owenblade")
        s.round()
        self.assertEqual([x["aura"] for x in s.lines("Owenblade", "rooted")], ["Frost Nova"])

    def test_the_retreat_ends_while_it_is_held(self):
        """Module 2 ends the retreat when the main stood 6 s (common/retreat.py, not changed here): the held tank's
        hold ends with it, its line says so."""
        s = Scene()
        s.root("Owentank")
        for _ in range(10):
            s.round()
            if s.b.p.pipe.retreat.state != "retreat":
                break
        self.assertNotEqual(s.b.p.pipe.retreat.state, "retreat")
        s.round()
        ended = s.lines("Owentank", "rooted_end")
        self.assertEqual([x["why"] for x in ended], ["retreat_over"])
        self.assertNotIn("rooted", s.g("Owentank").memory)

    def test_switched_off_meanwhile_its_hold_goes_without_a_line(self):
        s = Scene()
        s.root("Owenblade")
        s.round()
        s.b.p.settings = switched(False)
        s.round()
        self.assertNotIn("rooted", s.g("Owenblade").memory)
        self.assertFalse(s.lines("Owenblade", "rooted_end"))


class Mage(unittest.TestCase):
    def test_rooted_it_shoots_the_nearest_mob_on_it_fire_blast_first(self):
        s = Scene()
        s.root("Owenfrost")
        s.near("far", "Owenfrost", 18.0)
        s.near("a", "Owenfrost", 15.0)
        res = s.round()
        a = act(res["Owenfrost"])
        self.assertEqual((a.get("spell"), a.get("target"), [f["spell"] for f in a.get("fallback") or []],
                          by(res, "Owenfrost")), (BLAST, "a", [BOLT, BALL], "Owenfrost/R_retreat/rooted/nuke"))

    def test_out_of_fire_blast_s_reach_the_bolts_and_only_what_it_can_pay(self):
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 25.0)
        res = s.round()
        a = act(res["Owenfrost"])
        self.assertEqual((a.get("spell"), [f["spell"] for f in a.get("fallback") or []]), (BOLT, [BALL]))
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 10.0)
        s.b.p.set("Owenfrost", mana_pct=6)   # 60 mana: Frostbolt (50) only
        res = s.round()
        a = act(res["Owenfrost"])
        self.assertEqual((a.get("spell"), a.get("fallback")), (BOLT, None))
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 32.0)   # Fireball's 35 yd only
        res = s.round()
        self.assertEqual(act(res["Owenfrost"]).get("spell"), BALL)
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 40.0)
        res = s.round()
        self.assertEqual((res["Owenfrost"]["action"], by(res, "Owenfrost")), (None, "Owenfrost/R_retreat/rooted/hold"))

    def test_its_cast_bar_runs_then_the_global_cooldown_waits(self):
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 25.0)
        res = s.round()
        self.assertEqual(act(res["Owenfrost"]).get("spell"), BOLT)
        res = s.round()
        self.assertEqual((res["Owenfrost"]["action"], by(res, "Owenfrost")),
                         (None, "Owenfrost/R_retreat/rooted/casting"))
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 15.0)
        res = s.round()
        self.assertEqual(act(res["Owenfrost"]).get("spell"), BLAST)
        res = s.round()
        self.assertEqual((res["Owenfrost"]["action"], by(res, "Owenfrost")), (None, "Owenfrost/R_retreat/rooted/nuke"),
                         "Fire Blast's global cooldown")

    def test_two_mobs_fighting_within_10_yd_frost_nova_first(self):
        s = Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 2.0)
        s.near("b", "Owenfrost", 0.0, 3.0)
        res = s.round()
        self.assertEqual((act(res["Owenfrost"]).get("spell"), by(res, "Owenfrost")),
                         (NOVA, "Owenfrost/R_retreat/rooted/frost_nova"))
        self.assertTrue(s.lines("Owenfrost", "frost_nova"))

    def test_with_the_server_follow_on_a_bar_waits_for_stop_follow(self):
        s = Scene()
        s.root("Owenfrost")
        s.round()   # held, nothing on it: its last move is learnt (a move ends a follow in its memory)
        s.near("a", "Owenfrost", 25.0)
        s.g("Owenfrost").memory["follow"] = {"id": IDS["Owentank"], "sent": s.b.p.now[0] - 5}
        res = s.round()
        self.assertEqual((act(res["Owenfrost"]).get("do"), by(res, "Owenfrost")),
                         ("stop_follow", "Owenfrost/R_retreat/rooted/nuke"))

    def test_the_rows_in_order(self):
        rooted = M.TREE.children[2].children[0]
        self.assertEqual([r.name for r in rooted.children],
                         ["stunned", "unread", "self_save", "casting", "frost_nova", "nuke", "hold"])
        # self_save: its survive Frost Nova may cut its own cast bar (C, Supervisor msg_93b5c09eaa35)
        self.assertEqual([n for n, _w, _t in M.ROOTED], ["self_save", "casting", "frost_nova", "nuke"])


class Healer(unittest.TestCase):
    """"治疗定身时照常读条治疗": its fight heals with cast bars, walking to nobody."""

    def scene(self, tank_hp=50, light_hp=50, light_yd=10.0, tank_yd=45.0, settle=False, speed=7.0):
        """Owenheal rooted, Owentank tank_yd west of it, Owenlight light_yd; settle: one held round with nobody hurt
        first (its last move learnt); speed: how far it walks a round before (3: still on its way to a point when
        the root comes). The hp set without a fall to read (module 2's hp history cleared)."""
        s = Scene()
        s.b.p.walkers["Owenheal"] = speed
        s.round()
        hx, hy, hz = s.b.p.pos("Owenheal")
        s.b.p.walkers.update(Owentank=0.0, Owenlight=0.0)
        s.b.p.set("Owentank", pos=(hx - tank_yd, 0.0, hz))
        s.b.p.set("Owenlight", pos=(hx - light_yd, hy, hz))
        s.root("Owenheal")
        if settle:
            s.round()
        for n, hp in (("Owentank", tank_hp), ("Owenlight", light_hp)):
            s.b.p.set(n, hp=hp)
            s.b.p.pipe.hp_seen.pop(n, None)
        return s

    def test_rooted_it_heals_the_near_paladin_with_a_cast_bar_and_walks_to_nobody(self):
        s = self.scene(speed=3.0)
        mv = s.g("Owenheal").memory.get("move")
        self.assertTrue(mv and math.dist(mv["to"][:2], s.b.p.pos("Owenheal")[:2]) > 4, ("on its way", mv))
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (HEAL, IDS["Owenlight"], "Owenheal/R_retreat/rooted/C4_heal"))
        for _ in range(2):
            res = s.round()
            self.assertNotIn(act(res["Owenheal"]).get("do"), ("move", "follow"))
            self.assertTrue(by(res, "Owenheal").startswith("Owenheal/R_retreat/rooted/"), by(res, "Owenheal"))
        self.assertEqual(by(res, "Owenheal"), "Owenheal/R_retreat/rooted/casting", "its Heal's bar runs")

    def test_in_danger_the_near_one_first_the_far_tank_waits(self):
        s = self.scene(tank_hp=15, light_hp=15)
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (PWS, IDS["Owenlight"], "Owenheal/R_retreat/rooted/C2_danger"))
        self.assertIn(HEAL, [f["spell"] for f in a.get("fallback") or []], "cast bars too")
        res = s.round()
        self.assertEqual((res["Owenheal"]["action"], by(res, "Owenheal")), (None, "Owenheal/R_retreat/rooted/C2_danger"),
                         "the shield's global cooldown")
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target")), (HEAL, IDS["Owenlight"]))
        self.assertFalse([x for x in spot_lines(s.b, "Owenheal") if "approach" in str(x.get("rule"))])

    def test_in_danger_38_yd_away_an_instant(self):
        s = self.scene(tank_hp=100, light_hp=15, light_yd=38.0)
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), [f["spell"] for f in a.get("fallback") or []]), (PWS, [RENEW]))
        self.assertIn("(held, no walk)", a.get("why"))

    def test_out_of_sight_it_follows_nobody(self):
        s = self.scene(tank_hp=100, light_hp=15)
        g = s.g("Owenheal")
        g.memory.setdefault("los", {})[IDS["Owenlight"]] = [s.b.p.now[0] - 1, s.b.p.now[0] - 0.5]
        res = s.round()
        self.assertNotIn(act(res["Owenheal"]).get("do"), ("follow", "move"))
        self.assertEqual(by(res, "Owenheal"), "Owenheal/R_retreat/rooted/hold")
        s = self.scene(tank_hp=100, light_hp=50)
        g = s.g("Owenheal")
        g.memory.setdefault("los", {})[IDS["Owenlight"]] = [s.b.p.now[0] - 1, s.b.p.now[0] - 0.5]
        res = s.round()
        self.assertNotIn(act(res["Owenheal"]).get("do"), ("follow", "move"))

    def test_itself_desperate_prayer_first(self):
        s = self.scene(tank_hp=100, light_hp=100)
        s.b.p.set("Owenheal", hp=12)
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), by(res, "Owenheal")),
                         (SPELL["Owenheal"]["Desperate Prayer"], None, "Owenheal/R_retreat/rooted/C2_danger"))

    def test_with_the_server_follow_on_bars_wait_for_stop_follow(self):
        s = self.scene(settle=True)
        s.g("Owenheal").memory["follow"] = {"id": IDS["Owentank"], "sent": s.b.p.now[0] - 5}
        res = s.round()
        self.assertEqual((act(res["Owenheal"]).get("do"), by(res, "Owenheal")),
                         ("stop_follow", "Owenheal/R_retreat/rooted/C4_heal"))
        s = self.scene(tank_hp=100, light_hp=15, settle=True)
        s.g("Owenheal").memory["follow"] = {"id": IDS["Owentank"], "sent": s.b.p.now[0] - 5}
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), [f["spell"] for f in a.get("fallback") or []]), (PWS, [RENEW]),
                         "the shield, no bar in its fallbacks")

    def test_two_renews_the_second_waits_for_the_global_cooldown(self):
        s = self.scene(tank_hp=100, light_hp=75)
        s.b.p.set("Owenblade", pos=tuple(v + d for v, d in zip(s.b.p.pos("Owenheal"), (-5, 0, 0))), hp=75)
        s.b.p.pipe.hp_seen.pop("Owenblade", None)
        s.b.p.walkers["Owenblade"] = 0.0
        res = s.round()
        self.assertEqual(act(res["Owenheal"]).get("spell"), RENEW)
        res = s.round()
        self.assertEqual((res["Owenheal"]["action"], by(res, "Owenheal")), (None, "Owenheal/R_retreat/rooted/C4_heal"))

    def test_the_rows_in_order(self):
        rooted = H.TREE.children[1].children[0]
        # self_save: its self-save may cut its own cast bar (C, Supervisor msg_93b5c09eaa35)
        self.assertEqual([r.name for r in rooted.children],
                         ["stunned", "unread", "self_save", "casting", "C2_danger", "C4_heal", "hold"])


class Trees(unittest.TestCase):
    def test_the_rooted_group_comes_first_in_every_retreat_group(self):
        from decide.trees import TREES
        for n, tree in TREES.items():
            r = next(ch for ch in tree.children if ch.name == "R_retreat")
            self.assertIsInstance(r.children[0], Group, n)
            self.assertEqual(r.children[0].name, "rooted", n)
            names = [ch.name for ch in r.children[0].children]
            self.assertEqual((names[:2], names[-1]), (["stunned", "unread"], "hold"), n)
            if n in MELEE:
                self.assertEqual(names, ["stunned", "unread", "hit_back", "hold"], n)
            self.assertEqual(r.children[1].name, "stop_attack", n)


class Outside(unittest.TestCase):
    def test_outside_a_retreat_a_root_changes_nothing(self):
        def run(rooted):
            p = Party()
            p.settings = ON
            for k, n in enumerate(IDS):
                p.set(n, pos=(k * 2.0, 0, 0), combat=True)
            p.mobs = [mob("x", (1.0, 1.0, 0), "Owentank")]
            p.set("Owentank", combat=True, attackers=["x"], hp=60)
            if rooted:
                for n in IDS:
                    p.party[n]["auras"] = p.party[n]["auras"] + [aura()]
            out = []
            for _ in range(4):
                res = p.round()
                out.append({n: (res[n]["action"], res[n]["by"]) for n in IDS})
            self.assertEqual(p.pipe.retreat.state, "idle")
            return out

        plain, held = run(False), run(True)
        self.assertEqual(plain, held)
        self.assertFalse([1 for rnd in held for _a, b in rnd.values() if "rooted" in str(b)])

    def test_outside_a_retreat_the_stunned_paladin_still_tries_its_save(self):
        p = Party()
        p.settings = ON
        for k, n in enumerate(IDS):
            p.set(n, pos=(k * 2.0, 0, 0), combat=True)
        p.mobs = [mob("x", (5.0, 1.0, 0), "Owenlight")]
        p.set("Owenlight", pos=(4.0, 0, 0), combat=True, attackers=["x"], hp=12)
        p.party["Owenlight"]["auras"] = p.party["Owenlight"]["auras"] + [aura("Hammer of Justice", 5.0)]
        res = p.round()
        self.assertEqual(p.pipe.retreat.state, "idle")
        self.assertEqual(res["Owenlight"]["by"], "Owenlight/self_save")


class Kept(unittest.TestCase):
    """Review item 4: a status not read for a while does not end the hold the last one showed while that hold has
    time left."""

    def stale(self, s, name, age=5.0):
        s.b.p.party[name]["status_age_s"] = age

    def test_an_unread_status_keeps_the_hold_no_stuck_skip(self):
        s = Scene()
        g = s.g("Owenblade")
        s.root("Owenblade", left=6.0)
        s.round()
        leg = g.memory["retreat_walk"]["i"]
        for _ in range(3):
            self.stale(s, "Owenblade")
            res = s.round()
            self.assertEqual((res["Owenblade"]["action"], by(res, "Owenblade")), (None, "Owenblade/R_retreat/rooted/unread"))
        self.assertFalse(s.lines("Owenblade", "stuck_skip") + s.lines("Owenblade", "rooted_end"))
        for _ in range(3):   # 6 s after the read: the hold has run out, the walk is judged again
            self.stale(s, "Owenblade")
            res = s.round()
        self.assertNotIn("/rooted", by(res, "Owenblade"))
        self.assertEqual([x["why"] for x in s.lines("Owenblade", "rooted_end")], ["free"])
        self.assertEqual(g.memory["retreat_walk"]["i"], leg, "not skipped while it was held")

    def test_the_kept_hold_ends_by_the_time_left_at_its_read(self):
        """6 s left in a status 1 s old: 5 s from that round, not 6."""
        s = Scene()
        s.root("Owenblade", left=6.0)
        s.b.p.party["Owenblade"]["status_age_s"] = 1.0
        s.round()
        got = []
        for _ in range(5):
            self.stale(s, "Owenblade")
            got.append(by(s.round(), "Owenblade"))
        self.assertEqual(got[:4], ["Owenblade/R_retreat/rooted/unread"] * 4)
        self.assertNotIn("/rooted", got[4])

    def test_a_hold_with_no_end_given_is_not_kept(self):
        s = Scene()
        s.root("Owenblade", left=None)
        s.round()
        self.stale(s, "Owenblade")
        res = s.round()
        self.assertNotIn("/rooted", by(res, "Owenblade"))
        self.assertEqual([x["why"] for x in s.lines("Owenblade", "rooted_end")], ["free"])

    def test_a_fresh_status_without_it_ends_the_hold_at_once(self):
        s = Scene()
        s.root("Owenblade", left=8.0)
        s.round()
        s.free("Owenblade")
        res = s.round()
        self.assertNotIn("/rooted", by(res, "Owenblade"))
        self.assertEqual(len(s.lines("Owenblade", "rooted_end")), 1)

    def test_the_kept_hold_is_this_retreat_s(self):
        s = Scene()
        g = s.g("Owenblade")
        s.root("Owenblade")
        s.round()
        g.memory["rooted"]["since"] = -1.0   # as if from an earlier retreat
        self.stale(s, "Owenblade")
        res = s.round()
        self.assertNotIn("/rooted", by(res, "Owenblade"))
        self.assertEqual([x["why"] for x in s.lines("Owenblade", "rooted_end")], ["retreat_over"])


class More(unittest.TestCase):
    def test_a_root_then_a_stun_the_stun_takes_over(self):
        s = Scene()
        s.root("Owentank")
        s.near("a", "Owentank", 2.0)
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("do"), "attack")
        s.root("Owentank", "War Stomp", 2.0)
        res = s.round()
        self.assertEqual((res["Owentank"]["action"], by(res, "Owentank")), (None, "Owentank/R_retreat/rooted/stunned"))
        self.assertEqual(len(s.lines("Owentank", "rooted")), 1)

    def test_walking_to_owenheal_when_rooted_it_goes_on_toward_him_after(self):
        s = Scene(settings={n: {"retreat_rooted": True, "retreat_stuck_to": True} for n in IDS})
        g = s.g("Owentank")
        s.b.p.walkers["Owentank"] = 0.0
        for _ in range(6):
            s.round()
            if g.memory["retreat_walk"].get("to"):
                break
        self.assertEqual(g.memory["retreat_walk"].get("to"), "Owenheal")
        s.root("Owentank")
        res = s.round()
        self.assertEqual(by(res, "Owentank"), "Owentank/R_retreat/rooted/hold")
        self.assertEqual(s.lines("Owentank", "rooted")[0]["to"], "Owenheal")
        s.round()
        s.free("Owentank")
        res = s.round()
        self.assertEqual(act(res["Owentank"]).get("why"), "retreat: stuck, to Owenheal", "at once, the same way")

    def test_the_stunned_paladin_saves_itself_only_once_the_stun_ends(self):
        s = Scene()
        s.root("Owenlight", "Hammer of Justice", 5.0)
        s.near("a", "Owenlight", 2.0)
        s.b.p.set("Owenlight", hp=12)
        res = s.round()
        self.assertEqual((res["Owenlight"]["action"], by(res, "Owenlight"), res["Owenlight"]["sent"]),
                         (None, "Owenlight/R_retreat/rooted/stunned", []))
        s.free("Owenlight", "Hammer of Justice")
        res = s.round()
        self.assertEqual((by(res, "Owenlight"), act(res["Owenlight"]).get("spell")),
                         ("Owenlight/self_save", SPELL["Owenlight"]["Divine Protection"]))

    def test_after_the_hold_its_leg_is_logged_anew(self):
        """Review item 8: a new leg line (leg_t / leg_from from there) for the same leg: the hold is no walk time."""
        s = Scene()
        g = s.g("Owenblade")
        s.root("Owenblade")
        s.round()
        leg = g.memory["retreat_walk"]["i"] + 1
        s.free("Owenblade")
        s.b.p.walkers["Owenblade"] = 0.0   # not on its way yet when the move goes out
        t_end = s.b.p.now[0]
        res = s.round()
        self.assertEqual(act(res["Owenblade"]).get("do"), "move")
        got = s.b.lines("Owenblade")
        end = next(k for k, x in enumerate(got) if x["retreat"] == "rooted_end")
        legs = [x for x in got[end + 1:] if x["retreat"] == "leg"]
        self.assertEqual([x["leg"] for x in legs], [leg])
        self.assertEqual(g.memory["retreat_walk"]["leg_t"], t_end)

    def test_at_the_end_of_its_way_the_leg_is_its_last(self):
        s = Scene()
        g = s.g("Owenblade")
        s.b.p.walkers["Owenblade"] = 30.0
        for _ in range(10):
            s.round()
            if g.memory["retreat_walk"]["done"]:
                break
        self.assertTrue(g.memory["retreat_walk"]["done"])
        s.root("Owenblade")
        s.round()
        r = s.lines("Owenblade", "rooted")[0]
        self.assertEqual(r["leg"], r["legs"])


class Off(unittest.TestCase):
    """The switch retreat_rooted off (decide/config.json, the default): exactly the retreat of before."""

    def run_off(self, rooted, who="Owenblade", rounds=5):
        s = Scene(settings=switched(False))
        s.b.p.walkers[who] = 0.0
        if rooted:
            s.root(who)
            s.near("a", who, 2.0)
        else:
            s.near("a", who, 2.0)
        out = [{n: (r[n]["action"], r[n]["by"]) for n in IDS} for r in (s.round() for _ in range(rounds))]
        lines = {n: [{k: v for k, v in x.items() if k not in ("debuffs", "t")} for x in s.b.lines(n)] for n in IDS}
        return out, lines, s

    def test_off_a_root_changes_nothing(self):
        for who in ("Owenblade", "Owenheal", "Owentank"):
            with self.subTest(who):
                plain, plain_lines, _ = self.run_off(False, who)
                held_, held_lines, s = self.run_off(True, who)
                self.assertEqual(plain, held_)
                self.assertEqual(plain_lines, held_lines)
                self.assertFalse([1 for rnd in held_ for _a, b in rnd.values() if "rooted" in str(b)])
                self.assertFalse(s.lines(who, "rooted") + s.lines(who, "rooted_end"))

    def test_off_a_rooted_rogue_skips_its_leg_as_before(self):
        _out, _lines, s = self.run_off(True, "Owenblade")
        skip = s.lines("Owenblade", "stuck_skip")
        self.assertTrue(skip)
        self.assertEqual(skip[0]["debuffs"], ["Frost Nova"])

    def test_off_the_stunned_paladin_saves_itself_as_before(self):
        s = Scene(settings=switched(False))
        s.root("Owenlight", "Hammer of Justice", 5.0)
        s.b.p.set("Owenlight", hp=12)
        res = s.round()
        self.assertEqual(by(res, "Owenlight"), "Owenlight/self_save")

    def test_missing_or_not_true_is_off(self):
        for value in (None, 1, "true", "yes"):
            with self.subTest(value):
                cfg = {n: ({} if value is None else {"retreat_rooted": value}) for n in IDS}
                s = Scene(settings=cfg)
                s.root("Owenblade")
                s.near("a", "Owenblade", 2.0)
                res = s.round()
                self.assertNotIn("/rooted", by(res, "Owenblade"))
                self.assertFalse(s.lines("Owenblade", "rooted"))

    def test_the_file_has_it_on_for_the_healer_and_the_mage_only(self):
        # wow commander 2026-12-13 msg_a9c2fea8663b: on for Owenheal and Owenfrost (15:01 Glassweb Spider webs);
        # the tank, the paladin and the rogue as before (off)
        cfg = json.loads((Path(S.__file__).parents[1] / "config.json").read_text(encoding="utf-8"))
        self.assertEqual({n: cfg[n].get("retreat_rooted") for n in IDS},
                         {n: n in ("Owenheal", "Owenfrost") for n in IDS})


if __name__ == "__main__":
    unittest.main()
