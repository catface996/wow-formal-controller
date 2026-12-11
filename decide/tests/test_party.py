"""Cross-character regression tests: the five real guards together (decide/tests/party.py: one pipeline, one shared
marks directory, a fake game per character that can keep a global cooldown, members that can walk), one test per
scenario of reviews/review-trees-20261204.md (its scripts s1-s9 in %TEMP%\\review_trees) plus the user rules of
2026-12-04 on the mob that hits Owenheal. Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import math
import unittest

from decide.tests.party import IDS, Party, SPELL, act, dmg_targets, mob, node
from decide.trees import shared as S

POLY = SPELL["Owenfrost"]["Polymorph"]


def start_s1(p, healer_attacker="B", b_target="Owenheal"):
    """The s1 layout: A on the tank (its lock), B on Owenheal (or b_target); everybody has waited A's threat."""
    p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
    p.set("Owenlight", pos=(0, -3, 0), combat=True, target="A")
    p.set("Owenheal", pos=(-15, 5, 0), combat=True, attackers=[healer_attacker] if b_target == "Owenheal" else [])
    p.set("Owenfrost", pos=(-5, 15, 0), combat=True)
    p.set("Owenblade", pos=(-2, 0, 0), combat=True, target="A")
    p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-13, 4, 0), b_target)]
    for n in ("Owenfrost", "Owenblade", "Owenlight"):
        if n in p.guards:
            p.guards[n].memory["threat_held"] = {"A": (900.0, 999.0)}


def follow_targets(p):
    """The world: a member's selection is what its guard last attacked."""
    for n, g in p.guards.items():
        if g.memory.get("attacking"):
            p.set(n, target=g.memory["attacking"])


class S1MobOnTheHealer(unittest.TestCase):
    """s1 (paladin and mage on the same mob): user 2026-12-04 "打治疗的怪，如果是tank主抗的，tank自己抢回来，否则，让法师
    攻击"; "不需要等怪的目标是tank再开火，就是要解救heal的". B is not the tank's lock: the mage nukes it at once, the
    paladin rescues, the rogue hits it, nobody sheeps it, the tank keeps its lock."""

    def test_nobody_sheeps_it_the_mage_nukes_it_at_once(self):
        p = Party()
        start_s1(p)
        first = p.round()
        self.assertEqual((node(first["Owenfrost"]), act(first["Owenfrost"]).get("target")), ("C3_rescue", "B"))
        self.assertEqual((node(first["Owenlight"]), act(first["Owenlight"]).get("target")), ("attack", "B"))
        self.assertEqual(act(first["Owenblade"]).get("target"), "B", "the rogue hits it, no Gouge")
        for _ in range(12):
            res = p.round()
            follow_targets(p)
            self.assertNotEqual(act(res["Owenfrost"]).get("spell"), POLY)
            self.assertNotIn("B", p.marks().get("sheep", {}))
            self.assertNotIn("B", p.marks().get("gouge", {}))
            self.assertNotEqual(act(res["Owentank"]).get("target"), "B", "one lock: the tank stays on A")
            self.assertNotEqual(node(res["Owenlight"]), "drop_controlled")

    def test_the_tanks_lock_on_the_healer_is_taunted_back_not_sheeped(self):
        p = Party()
        start_s1(p)
        p.set("Owenheal", pos=(3, 3, 0), attackers=["A"])
        p.mobs = [mob("A", (2, 2, 0), "Owenheal"), mob("C", (6, -4, 0), "Owentank")]   # the lock A turned on the healer
        p.guards["Owentank"].memory.update(attacking="A", attack_t=999.0)
        res = p.round()
        self.assertEqual((node(res["Owentank"]), act(res["Owentank"]).get("spell")), ("taunt", "Taunt"))
        for _ in range(4):
            res = p.round()
            self.assertNotEqual(act(res["Owenfrost"]).get("spell"), POLY)
            self.assertNotEqual(node(res["Owenfrost"]), "C3_rescue", "the tank's lock is the tank's")


class S1bSheepMarks(unittest.TestCase):
    """Issue 1: a sheep mark goes out the round it is chosen (pending), the full time once accepted, and is withdrawn
    when the Polymorph is refused or the sheep wakes (hp below the cast's, from the end of the cast)."""

    def setup(self):
        p = Party()
        start_s1(p, b_target="Owenfrost")               # B on the mage: nobody attacks it, a sheep candidate
        p.set("Owenheal", attackers=[])
        return p

    def test_pending_then_full_then_teammates_keep_off(self):
        p = self.setup()
        res = p.round()
        self.assertEqual((act(res["Owenfrost"]).get("spell"), act(res["Owenfrost"]).get("target")), (POLY, "B"))
        self.assertAlmostEqual(p.marks()["sheep"]["B"], 1000 + 1.5 + 1.0, places=1, msg="pending, the same round")
        p.round()
        self.assertAlmostEqual(p.marks()["sheep"]["B"], 1000 + 1.5 + 20, places=1, msg="accepted: the full time")
        for _ in range(6):
            res = p.round()
            follow_targets(p)
            for n, d in res.items():
                self.assertNotEqual(act(d).get("target"), "B", f"{n} keeps off the sheep: {act(d)}")

    def test_refused_withdrawn_next_round(self):
        p = self.setup()
        p.games["Owenfrost"].fail[("cast", POLY)] = "ERR invalid target for that spell"
        p.round()
        self.assertIn("B", p.marks().get("sheep", {}))
        p.round()
        self.assertNotIn("B", p.marks().get("sheep", {}))

    def test_woken_withdrawn_and_hit(self):
        p = self.setup()
        p.round()                                         # Polymorph B
        p.round()                                         # accepted
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-13, 4, 0), "Owenfrost", hp=95)]   # it was hit: awake
        p.round()
        self.assertNotIn("B", p.marks().get("sheep", {}))
        self.assertIn("B", p.guards["Owenfrost"].memory.get("broken_at", {}))


class S2bUnreadableRound(unittest.TestCase):
    """s2b: one round the mage cannot be read. Its memory and its sheep mark stay (the runner keeps them, infra fix);
    the paladin and the rogue never hit the sheep."""

    def test_the_sheep_mark_survives_one_unreadable_round(self):
        p = Party(who=("Owenlight", "Owenfrost", "Owenblade"))
        start_s1(p, b_target="Owenfrost")
        p.set("Owenheal", attackers=[])
        order = ["Owenfrost", "Owenlight", "Owenblade"]
        p.round(order)                                    # Polymorph B
        p.round(order)
        frost = dict(p.party["Owenfrost"])
        p.set("Owenfrost", ok=False)
        res = p.round(order)
        self.assertEqual(res["Owenfrost"]["by"], "observe")
        self.assertIn("B", p.marks().get("sheep", {}), "kept through the unreadable round")
        p.party["Owenfrost"] = frost
        for _ in range(4):
            res = p.round(order)
            self.assertIn("B", p.marks().get("sheep", {}))
            for n in ("Owenlight", "Owenblade"):
                self.assertNotEqual(act(res[n]).get("target"), "B", n)
        self.assertIn("B", p.guards["Owenfrost"].memory.get("sheep", {}))


class S3GlobalCooldown(unittest.TestCase):
    """s3: the server keeps a 1.5 s global cooldown. No tree casts inside it, so nothing is refused and no long
    cooldown spell gets marked unavailable by a refusal (issue 4)."""

    def run_rounds(self, p, n, each=None):
        self.results = {k: [] for k in p.guards}
        for r in range(n):
            if each:
                each(r)
            res = p.round()
            for k, d in res.items():
                self.results[k].append(d)

    def no_refusals(self, name):
        bad = [tr for d in self.results[name] for tr in ((d["result"] or {}).get("tried") or []) if tr.get("ok") is False]
        self.assertEqual(bad, [], f"{name}: refused inside the global cooldown")

    def test_healer_renew_then_danger(self):
        p = Party(who=("Owenheal",), gcd_s=1.5)
        p.set("Owentank", pos=(5, 0, 0), combat=True, hp=85, target="A")
        p.set("Owenheal", pos=(-10, 0, 0), combat=True)
        p.mobs = [mob("A", (6, 0, 0), "Owentank")]

        def each(r):
            if r == 1:                                    # a mob jumps the healer: 15 %
                p.set("Owenheal", hp=15, attackers=["X"])
                p.mobs = [mob("A", (6, 0, 0), "Owentank"), mob("X", (-9, 0, 0), "Owenheal")]
        self.run_rounds(p, 4, each)
        self.no_refusals("Owenheal")
        spells = [act(d).get("spell") for d in self.results["Owenheal"]]
        self.assertEqual(spells[:3], [SPELL["Owenheal"]["Renew"], None, SPELL["Owenheal"]["Desperate Prayer"]])
        ex = p.guards["Owenheal"].executor
        self.assertGreater(ex.unavailable.get("Desperate Prayer", 0) - p.now[0], 500, "its own 10 min, not a refusal")

    def test_mage_fire_blast_then_two_mobs_jump_it(self):
        p = Party(who=("Owenfrost",), gcd_s=1.5)
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-25, 15, 0), combat=True)
        p.set("Owenfrost", pos=(-5, 15, 0), combat=True, hp=80)
        p.mobs = [mob("A", (1, 0, 0), "Owentank")]
        p.guards["Owenfrost"].memory["threat_held"] = {"A": (900.0, 999.0)}

        def each(r):
            if r == 1:
                p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("X", (-4, 13, 0), "Owenfrost"),
                          mob("Y", (-6, 13, 0), "Owenfrost")]
                p.set("Owenfrost", attackers=["X", "Y"])
        self.run_rounds(p, 4, each)
        self.no_refusals("Owenfrost")
        spells = [act(d).get("spell") for d in self.results["Owenfrost"]]
        self.assertEqual(spells[:3], [SPELL["Owenfrost"]["Fire Blast"], None, SPELL["Owenfrost"]["Frost Nova"]])

    def test_paladin_buffs_one_every_other_round(self):
        p = Party(who=("Owenlight",), gcd_s=1.5)
        for n in ("Owentank", "Owenheal"):
            p.set(n, auras=[])
        self.run_rounds(p, 4)
        self.no_refusals("Owenlight")
        got = [(act(d).get("spell"), act(d).get("target")) for d in self.results["Owenlight"]]
        self.assertEqual([g[0] is not None for g in got], [True, False, True, False])


class S5IdleMobs(unittest.TestCase):
    """s5: mobs that have not started. No walk to or past them, no AoE that reaches them, no interrupt that pulls one
    (issues 5, 6, 7)."""

    def far(self, p_pos, idle, path_from=None):
        self.assertGreaterEqual(math.dist(p_pos[:2], idle[:2]), S.SPOT_IDLE_YD)
        if path_from is not None:
            self.assertGreaterEqual(S.seg_dist(idle[:2], path_from[:2], p_pos[:2]), S.SPOT_PATH_YD)

    def test_healer_walk_in_spot(self):
        p = Party(who=("Owenheal",))
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-50, 0, 0), combat=True)
        p.set("Owenblade", pos=(0, 0, 0), combat=True, hp=55)
        p.walked("Owenblade", [(x, 0, 0) for x in range(-45, 1, 5)] + [(x, 22, 0) for x in range(-45, 1, 5)])
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("I1", (-28, 0, 0)), mob("I2", (-27, 2, 0))]
        a = act(p.round()["Owenheal"])
        self.assertEqual(a.get("do"), "move")
        for idle in ((-28, 0, 0), (-27, 2, 0)):
            self.far(a["pos"], idle, (-50, 0, 0))

    def test_mage_step_in_spot(self):
        p = Party(who=("Owenfrost",))
        p.set("Owentank", pos=(60, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-5, 5, 0), combat=True)
        p.set("Owenfrost", pos=(0, 0, 0), combat=True)
        # the tank walked in by the idle mob (y = 0) and along a path north of it (y = 20): real points only
        p.walked("Owentank", [(x, 0, 0) for x in range(0, 61, 5)] + [(x, 20, 0) for x in range(30, 61, 5)])
        p.mobs = [mob("A", (61, 0, 0), "Owentank"), mob("I1", (31, 1, 0))]
        p.guards["Owenfrost"].memory["threat_held"] = {"A": (900.0, 999.0)}
        a = act(p.round()["Owenfrost"])
        self.assertEqual(a.get("do"), "move", a)
        self.assertEqual(a["pos"][1], 20.0, "a point of the northern path")
        self.far(a["pos"], (31, 1, 0), (0, 0, 0))

    def test_mage_survive_spot(self):
        """Back along its own trail only (user 2026-12-04 "后退只能用走过的"), clear of the fighting and idle mobs."""
        p = Party(who=("Owenfrost",))
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-45, 0, 0), combat=True)
        p.set("Owenfrost", pos=(0, 10, 0), combat=True, hp=40)
        p.walked("Owenfrost", [(x, 25, 0) for x in range(-40, 1, 5)] + [(0, 10, 0)])
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("P1", (-21, 5, 0), "Owentank"), mob("I1", (-22, 8, 0))]
        a = act(p.round()["Owenfrost"])
        self.assertEqual(a.get("do"), "move", a)
        self.assertEqual(a["pos"][:2], [-30.0, 25.0], "its own trail point 15-30 yd from Owenheal")
        self.assertGreaterEqual(math.dist(a["pos"][:2], (-21, 5)), S.SPOT_FIGHT_YD)
        self.far(a["pos"], (-22, 8, 0), (0, 10, 0))

    def test_tank_no_thunder_clap_with_an_idle_mob_near(self):
        p = Party(who=("Owentank",))
        p.set("Owentank", pos=(0, 0, 0), combat=True)
        p.mobs = [mob("A", (2, 0, 0), "Owentank"), mob("C", (0, 3, 0), "Owentank"), mob("I1", (-6, -3, 0))]
        for _ in range(4):
            d = p.round()["Owentank"]
            sent = [c[2].get("spell") for c in d["sent"]]
            self.assertNotIn(SPELL["Owentank"]["Thunder Clap"], sent)
            self.assertNotIn(SPELL["Owentank"]["Demoralizing Shout"], sent)

    def test_rogue_leaves_an_idle_self_buffing_caster_alone(self):
        p = Party(who=("Owenblade",))
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenblade", pos=(2, 0, 0), combat=True)
        buff = {"spell_id": 1, "name": "Demon Skin", "target": {"id": "I1", "name": "Mob I1"}, "target_pos": None,
                "left_ms": 1200, "channel": False, "interruptible": True}
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("I1", (5, 3, 0), cast=buff)]
        d = p.round()["Owenblade"]
        self.assertNotEqual(act(d).get("target"), "I1")
        p.set("Owenblade", pos=(-20, 0, 0))
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("I1", (-12, 20, 0), cast=dict(buff, left_ms=3000))]
        d = p.round()["Owenblade"]
        self.assertNotEqual(act(d).get("do"), "move")


class S7StuckWalk(unittest.TestCase):
    """s7: Owenheal walks in to a far teammate but the move does not get anywhere (move_to says OK, events say no
    path); the tank, 5 yd away, drops to 50 % then 18 %. The big heal must go out (issue 3)."""

    def test_the_main_gets_the_big_heal(self):
        p = Party(who=("Owenheal",))
        p.walkers["Owenheal"] = 0.0                       # accepted moves, no progress
        p.set("Owentank", pos=(5, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(0, 0, 0), combat=True)
        p.set("Owenblade", pos=(45, 0, 0), combat=True, hp=60)
        p.walked("Owenblade", [(x, 0, 0) for x in range(0, 46, 5)])
        p.mobs = [mob("A", (6, 0, 0), "Owentank"), mob("Z", (46, 0, 0), "Owenblade")]
        heal = SPELL["Owenheal"]["Heal"]
        got = []
        for r in range(10):
            if r == 1:
                p.set("Owentank", hp=50)
            if r == 4:
                p.set("Owentank", hp=18)
            d = p.round()["Owenheal"]
            got.append((r, act(d).get("do"), act(d).get("spell"), node(d)))
        self.assertEqual(got[0][1], "move", "walking in to Owenblade")
        heals = [r for r, do, sp, _ in got if sp == heal]
        self.assertTrue(heals, got)
        self.assertLessEqual(heals[0], 4, f"the big heal within a few rounds, not after the 12 s walk limit: {got}")
        holds = [r for r, do, sp, n in got if do is None and n == "C2_danger"]
        self.assertLessEqual(len(holds), 3, got)

    def test_walking_for_real_stops_first(self):
        p = Party(who=("Owenheal",))
        p.walkers["Owenheal"] = 3.0
        p.set("Owentank", pos=(5, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(0, 0, 0), combat=True)
        p.set("Owenblade", pos=(45, 0, 0), combat=True, hp=60)
        p.walked("Owenblade", [(x, 0, 0) for x in range(0, 46, 5)])
        p.mobs = [mob("A", (6, 0, 0), "Owentank"), mob("Z", (46, 0, 0), "Owenblade")]
        self.assertEqual(act(p.round()["Owenheal"]).get("do"), "move")
        p.set("Owentank", hp=15, auras=["Weakened Soul"])
        d = p.round()["Owenheal"]
        self.assertEqual((act(d).get("do"), node(d)), ("move", "C2_danger"), "stop here")
        self.assertEqual(act(p.round()["Owenheal"]).get("spell"), SPELL["Owenheal"]["Heal"])


class S9SafeSpotAndWalkIn(unittest.TestCase):
    """s9: Owenheal is hit, goes to a safe spot; the rogue 45 yd off the other way is below its Renew line. While it
    is hit (and 6 s after it arrived) it does not walk across the fight to him and back (issue 9)."""

    def test_no_ping_pong(self):
        p = Party(who=("Owenheal",))
        p.walkers["Owenheal"] = 50.0                      # moves arrive at once
        for i in range(12):                               # walk in: trail x = 0 .. 55
            for n in ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"):
                p.set(n, pos=(i * 5.0, 0.0, 0.0))
            p.round()
        p.set("Owentank", pos=(60, 0, 0), combat=True, target="A")
        p.set("Owenblade", pos=(100, 0, 0), combat=True, hp=70)
        p.set("Owenheal", pos=(55, 0, 0), combat=True, attackers=["X"])
        p.mobs = [mob("A", (61, 0, 0), "Owentank"), mob("X", (56, 1, 0), "Owenheal"), mob("Z", (101, 0, 0), "Owenblade")]
        xs = []
        for r in range(16):
            d = p.round()["Owenheal"]
            hx = p.pos("Owenheal")
            xs.append(round(hx[0], 1))
            if r % 3 == 2:                                # X catches up now and then
                p.mobs[1] = mob("X", (hx[0] + 1, hx[1] + 1, 0), "Owenheal")
        self.assertTrue(all(x <= 60 for x in xs), f"never across the fight toward the rogue while hit: {xs}")
        moves = sum(1 for a, b in zip(xs, xs[1:]) if abs(a - b) > 1)
        self.assertLessEqual(moves, 4, xs)


class S4S6S8Others(unittest.TestCase):
    def test_s4_a_sheep_next_to_the_healer_does_not_move_it(self):
        p = Party(who=("Owenheal",))
        p.walkers["Owenheal"] = 50.0
        for i in range(12):
            for n in ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"):
                p.set(n, pos=(i * 5.0, 0.0, 0.0))
            p.round()
        p.set("Owentank", pos=(60, 0, 0), combat=True, target="A", hp=60)
        p.set("Owenheal", pos=(55, 0, 0), combat=True, attackers=["B"])
        p.mobs = [mob("A", (61, 0, 0), "Owentank"), mob("B", (53, 3, 0), "Owenheal")]
        from decide import marks
        marks.write("Owenfrost", {"sheep": {"B": p.now[0] + 30}}, p.now[0], p.tmp / "marks")
        got = [act(p.round()["Owenheal"]) for _ in range(12)]
        self.assertFalse([a for a in got if a.get("do") == "move"])
        self.assertIn(SPELL["Owenheal"]["Heal"], [a.get("spell") for a in got])

    def test_s6_the_interrupt_gouge_freezes_nobody(self):
        p = Party()
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenlight", pos=(0, -2, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-15, 5, 0), combat=True)
        p.set("Owenfrost", pos=(-5, 15, 0), combat=True)
        p.set("Owenblade", pos=(2, 0, 0), combat=True, target="A")
        cast = {"spell_id": 1, "name": "Shadow Bolt", "target": {"id": "2136", "name": "Owentank"}, "target_pos": None,
                "left_ms": 1000, "channel": False, "interruptible": True}
        p.mobs = [mob("A", (1, 0, 0), "Owentank", cast=cast)]
        for n in ("Owenfrost", "Owenblade", "Owenlight"):
            p.guards[n].memory["threat_held"] = {"A": (900.0, 999.0)}
        for n in ("Owentank", "Owenlight", "Owenblade"):
            p.guards[n].memory.update(attacking="A", attack_t=999.5)
        p.guards["Owenblade"].memory["engaged"] = "A"
        p.guards["Owenblade"].executor.unavailable["Kick"] = 1e12
        res = p.round()
        self.assertEqual(act(res["Owenblade"]).get("spell"), SPELL["Owenblade"]["Gouge"])
        p.mobs = [mob("A", (1, 0, 0), "Owentank")]
        for _ in range(4):
            res = p.round()
            self.assertFalse(p.marks().get("gouge"))
            for n in ("Owentank", "Owenlight", "Owenblade"):
                self.assertNotEqual(act(res[n]).get("do"), "stop_attack", n)

    def test_s8c_a_cast_refused_for_facing_is_not_repeated_every_round(self):
        p = Party(who=("Owenblade",))
        p.set("Owentank", pos=(0, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-20, 0, 0), combat=True)
        p.set("Owenblade", pos=(-17, 0, 0), combat=True)
        p.mobs = [mob("A", (1, 0, 0), "Owentank"), mob("B", (-19, 1, 0), "Owenheal", facing=0.0)]
        for name in ("Sinister Strike", "Backstab", "Gouge"):
            p.games["Owenblade"].fail[("cast", SPELL["Owenblade"][name])] = "ERR target needs to be in front (facing)"
        dos = [act(p.round()["Owenblade"]).get("do") for _ in range(8)]
        self.assertGreaterEqual(dos.count("attack"), 3, f"refused for facing: attack (turn) between casts: {dos}")
        self.assertLessEqual(dos.count("cast"), 4, dos)


class DeadMobs(unittest.TestCase):
    """Supervisor msg_a988fd77cfd8 F1: the record lists living units only (the collector's look asks alive: true), so a
    mob read with hp 0 is alive with less than 1 % left. Replay of Gnomeregan 2026-12-11 03:55:28-03:57:03: Caverndeep
    Burrower 747 (elite 27) fled from 7 % to 1 %, read 0 %, turned on Owentank and hit it ~95 s while all five guards
    left it out of their mob lists (shared.drop_dead) and idled: tank C_fight/no_target, rogue C5_assist/no_target,
    mage C6_nothing (tank_target_not_fighting), paladin assist/idle."""

    def burrower(self, hp=0, at=(2.5, 0, 0), on="Owentank"):
        m = mob("747", at, on, hp=hp)
        m.update(name="Caverndeep Burrower", level=27, rank="elite")
        return m

    def test_the_0355_burrower_at_0_percent_on_the_tank_is_locked_and_hit(self):
        p = Party()
        for n, pos in (("Owentank", (0, 0, 0)), ("Owenlight", (0, -3, 0)), ("Owenblade", (-2, 0, 0)),
                       ("Owenheal", (-15, 5, 0)), ("Owenfrost", (-10, -5, 0))):
            p.set(n, pos=pos, combat=True)
        p.set("Owentank", hp=88, attackers=["747"])
        p.mobs = [self.burrower()]
        res = p.round()
        self.assertEqual((node(res["Owentank"]), act(res["Owentank"]).get("do"), act(res["Owentank"]).get("target")),
                         ("attack", "attack", "747"), "the tank locks it and attacks it the same round")
        self.assertEqual(p.guards["Owentank"].memory["lock"]["id"], "747")
        hit = {}
        for _ in range(8):
            follow_targets(p)    # the world: the tank's selection is the mob it attacks
            res = p.round()
            for n, t in dmg_targets(res).items():
                if t in IDS.values():
                    continue     # a heal or buff on a member
                self.assertEqual(t, "747", f"{n}: {act(res[n])}")
                hit.setdefault(n, node(res[n]))
            self.assertEqual(p.guards["Owentank"].memory["lock"]["id"], "747", "one lock, kept")
        for n in ("Owenblade", "Owenfrost", "Owenlight"):
            self.assertIn(n, hit, f"{n} assists the tank as usual: {hit}")

    def test_it_fled_at_1_percent_then_turned_on_the_tank_at_0(self):
        """03:55:26.89 it fled at 7 % with Burrower 765 (not started) near its path ahead: the melee stopped (no chase,
        user 2026-12-05) and the mage shot it; 03:55:27.73 1 %, 03:55:28.75 0 % (until now: gone from every list,
        flee "end" "gone"), then it turned on the tank."""
        p = Party(who=("Owentank", "Owenblade", "Owenfrost"))
        for n, pos in (("Owentank", (0, 0, 0)), ("Owenblade", (-2, 0, 0)), ("Owenfrost", (-10, -5, 0))):
            p.set(n, pos=pos, combat=True)
        p.set("Owentank", attackers=["747"], target="747")
        p.mobs = [self.burrower(hp=20), mob("765", (30, 0, 0))]
        p.guards["Owenblade"].memory["threat_held"] = {"747": (p.now[0] - 5, p.now[0], True)}
        for _ in range(2):
            p.round()
            follow_targets(p)
        mage = []
        for hp, x in ((7, 5), (1, 7), (0, 9)):    # running off along +x toward 765 with no target, 2 yd a second
            p.mobs = [self.burrower(hp=hp, at=(x, 0, 0), on=None), mob("765", (30, 0, 0))]
            p.set("Owentank", attackers=[])
            res = p.round()
            follow_targets(p)
            mage.append((node(res["Owenfrost"]), act(res["Owenfrost"]).get("target")))
        self.assertEqual(mage[-1][0], "C4_flee", f"at 0 % it still flees: the mage is on it (ranged only): {mage}")
        self.assertIn(("C4_flee", "747"), mage, mage)
        self.assertIn(mage[-1][1], ("747", None), mage)
        ends = [json.loads(x) for x in (p.tmp / "logs" / "decide_Owentank.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertFalse([x for x in ends if x.get("flee") == "end" and x.get("why") == "gone"], "it never left the list")
        p.mobs = [self.burrower(hp=0, at=(2.5, 0, 0)), mob("765", (30, 0, 0))]   # it turns on the tank, 2.5 yd off
        p.set("Owentank", attackers=["747"])
        res = p.round()
        self.assertEqual((act(res["Owentank"]).get("do"), act(res["Owentank"]).get("target")), ("attack", "747"),
                         "locked and attacked the round it turns on the tank")


class SheepOnlyParty(unittest.TestCase):
    """Supervisor msg_b282b61c5973 G1 with the five real guards (the user's rule via msg_15b81ba90095: "当还有被变羊后的
    怪没有击杀的时候，不能向下一个目标移动，要把变羊后的怪物也击杀"): the mage's sheep B is the only mob left; the tank opens on
    it at once, nobody else hits it before the tank's hit lands (its woken mark), then the mage withdraws its sheep and
    the paladin, the rogue and the mage join in on the tank's lock as on any mob (their threat waits). While the tank
    cannot open on it (a not-started mob next to it) the fight is not over: no guard follows the main (B_out_of_combat
    never runs while the sheep shows a member as its target, shared.fight_clock)."""

    def setup(self, idle=()):
        p = Party()
        start_s1(p, b_target="Owenfrost")               # B on the mage: the mage sheeps it
        p.set("Owenheal", attackers=[])
        p.round()                                       # Polymorph B
        p.round()                                       # accepted: B asleep for 20 s
        self.assertIn("B", p.marks().get("sheep", {}))
        p.mobs = [mob("B", (-13, 4, 0), "Owenfrost")] + list(idle)   # A died next to the tank
        return p

    def test_the_tank_opens_on_it_the_others_follow_its_lock(self):
        p = self.setup()
        res = p.round()
        follow_targets(p)
        self.assertEqual((node(res["Owentank"]), act(res["Owentank"]).get("target")), ("sheep_only", "B"),
                         "13.6 yd off: far_lock/sheep_only, the server walks the tank")
        self.assertIn("far_lock/sheep_only", res["Owentank"]["by"])
        early = [dict(dmg_targets(res))]
        res = p.round()                                 # walking there: not opened yet
        follow_targets(p)
        early.append(dmg_targets(res))
        self.assertIn("B", p.marks().get("sheep", {}), "still asleep for everyone")
        p.set("Owentank", pos=(-12, 3, 0))              # the server walked it in
        res = p.round()                                 # opened: the woken mark
        follow_targets(p)
        early.append(dmg_targets(res))
        for got in early:
            self.assertFalse({n for n, t in got.items() if t == "B" and n != "Owentank"},
                             f"nobody but the tank before its hit lands: {early}")
        self.assertNotIn("B", p.marks().get("sheep", {}), "woken: no sheep for anyone")
        self.assertIn("B", p.guards["Owenfrost"].memory.get("broken_at", {}), "the mage withdrew its sheep")
        p.mobs = [mob("B", (-13, 4, 0), "Owentank")]   # awake, on the tank (its taunt)
        hit = set()
        for _ in range(8):
            res = p.round()
            follow_targets(p)
            hit |= {n for n, t in dmg_targets(res).items() if t == "B"}
            self.assertNotEqual(act(res["Owenfrost"]).get("spell"), POLY, "no new sheep on the tank's lock")
        self.assertLessEqual({"Owentank", "Owenlight", "Owenblade", "Owenfrost"}, hit, hit)

    def test_a_sheep_the_tank_cannot_open_on_keeps_the_party_in_the_fight(self):
        p = self.setup(idle=[mob("I", (-20, 4, 0))])   # a not-started mob 7 yd from the sheep
        for n in IDS:
            p.set(n, combat=False)                      # even with nobody in combat: the sheep shows its victim
        for _ in range(6):                              # past FIGHT_CALM_S
            res = p.round()
            self.assertEqual(node(res["Owentank"]), "no_target", "it waits as before")
            for n in ("Owenheal", "Owenfrost"):
                self.assertNotIn("B_out_of_combat", res[n]["by"] or "", n)
                self.assertNotEqual(act(res[n]).get("do"), "follow", n)
            self.assertNotEqual(act(res["Owenfrost"]).get("spell"), POLY, "only the sheep fights: no refresh")
        self.assertIn("B", p.marks().get("sheep", {}))


if __name__ == "__main__":
    unittest.main()
