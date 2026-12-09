"""Hostile NPCs are mobs (Supervisor 2026-12-08: "敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile 的；
打队员或盯着队员的敌对 NPC，按普通怪处理（坦克锁、骑士救治疗、盗贼保护）").

Live 2026-12-08 10:51:30-10:53:11 UTC, Shadowfang Keep: Deathstalker Adamant (level 18, a hostile NPC with gossip)
chased and hit Owenheal for ~100 s; Owenlight held assist / idle, Owenblade never protected the healer: the record's
mobs held creatures only, so he was only in Owenheal's status attackers (no position), and every tree reads c.mobs.

Each test builds the mob the way the collector does (collector.record.build_record from a member's look entity,
kind "npc" or "creature", the same fields otherwise) and runs the role's own Sim (decide/tests/test_<role>.py: record
-> module 2's pipeline -> the guard -> its executor). The NPC must give the decisions the creature gives."""
import math
import unittest

from collector import record
from decide.tests import test_paladin as TP
from decide.tests import test_rogue as TR
from decide.tests import test_tank as TT

IDS = TP.IDS
MEMBERS = {n: {"server": "x", "id": i} for n, i in IDS.items()}
ADAMANT = "17379391026601548469"   # Deathstalker Adamant's id in the 10:51 logs


def via_record(kind, mid, pos, target=None, viewer="Owentank", viewer_pos=(0.0, 0.0, 0.0), hp=95, reaction="hostile",
               facing=0.0):
    """The record's mobs from one look entity seen by `viewer` (kind npc: Deathstalker Adamant as the look shows an
    NPC, the creature's fields and roles [gossip]; kind creature: the same entity as a creature). [] when the record
    keeps no mob."""
    e = {"id": mid, "kind": kind, "name": "Deathstalker Adamant", "level": 18, "rank": "normal", "reaction": reaction,
         "alive": True, "pos": [float(v) for v in pos], "hp": {"pct": hp}, "facing": facing, "roles": ["gossip"],
         "can": ["attack", "talk"]}
    if target:
        e["target"] = {"id": IDS[target], "name": target}
    lk = {"self": {"level": 29, "pos": [float(v) for v in viewer_pos], "hp_pct": 100, "hp": {"cur": 900, "max": 900},
                   "power": {"type": "mana", "cur": 800, "max": 900, "pct": 89}, "combat": True},
          "entities": [e]}
    looks = {viewer: lk}
    if target and target != viewer:   # its victim fights (a neutral NPC counts only on a member in combat)
        looks[target] = {"self": dict(lk["self"], pos=[float(v) for v in pos]), "entities": []}
    return record.build_record(MEMBERS, looks, {}, {}, 100, 5.0)["mobs"]


class TheRecord(unittest.TestCase):
    def test_the_neutral_keep_is_the_flee_window(self):
        """Review neutral follow-up 3: a kept neutral NPC must outlive the trees' flee window (shared.FLEE_FOUGHT_S) or
        a fleeing one leaves the mobs while the melee guards still chase it."""
        from decide.trees import shared
        self.assertGreaterEqual(record.NEUTRAL_KEEP_S, shared.FLEE_FOUGHT_S)

    def test_the_npc_is_a_mob_the_creature_fields_plus_kind_and_roles(self):
        (n,), (c,) = via_record("npc", ADAMANT, (3, 0, 0), "Owenheal"), via_record("creature", ADAMANT, (3, 0, 0),
                                                                                  "Owenheal")
        self.assertEqual((n["kind"], n["roles"], n["attacking"]), ("npc", ["gossip"], "Owenheal"))
        self.assertEqual({k: v for k, v in n.items() if k not in ("kind", "roles")},
                         {k: v for k, v in c.items() if k != "kind"})

    def test_neutral_and_friendly_npcs_are_no_mobs(self):
        self.assertEqual(via_record("npc", ADAMANT, (3, 0, 0), "Owenheal", reaction="friendly"), [], "friendly")
        for reaction in ("neutral", "friendly"):
            self.assertEqual(via_record("npc", ADAMANT, (3, 0, 0), None, reaction=reaction), [], reaction)
        self.assertEqual(len(via_record("npc", ADAMANT, (3, 0, 0), "Owenheal", reaction="neutral")), 1,
                         "a neutral NPC on a party member is one (Supervisor 2026-12-08, later the same day)")
        self.assertEqual(len(via_record("creature", ADAMANT, (3, 0, 0), "Owenheal", reaction="neutral")), 1,
                         "a neutral creature stays a mob, as before")


def decisions(s, n, mobs, key):
    """n rounds of a Sim with `mobs` (a list, or a function of the round number) -> [key(decision)]."""
    out = []
    for i in range(n):
        s.mobs = mobs(i) if callable(mobs) else list(mobs)
        out.append(key(s.round()))
    return out


def step(d):
    a = d["action"] or {}
    return d["by"], a.get("do"), a.get("spell"), a.get("target")


def targets(s, d):
    """Every mob id this round's action and what the executor sent name."""
    a = d["action"] or {}
    return {a.get("target")} | {f.get("target") for f in a.get("fallback") or []} | \
        {c[1].get("target") for c in s.sent}


class Paladin(unittest.TestCase):
    """Rule 2 of the paladin (wow-paladin-guard-rules): a mob on Owenheal is rescued first (paladin.rescue_target)."""

    def rescue(self, kind, reaction="hostile"):
        s = TP.Sim()
        s.set("Owenheal", hp=80, combat=True, attackers=[ADAMANT])
        s.set("Owenlight", pos=(-8, 4, 0))
        return decisions(s, 3, via_record(kind, ADAMANT, (-11, 5, 0), "Owenheal", viewer="Owenlight",
                                          viewer_pos=(-8, 4, 0), reaction=reaction), step)

    def test_a_hostile_npc_hitting_owenheal_is_the_rescue_target(self):
        got = self.rescue("npc")
        self.assertEqual(got[:2], [("Owenlight/rescue/hammer_of_justice", "cast", TP.HOJ, ADAMANT),
                                   ("Owenlight/rescue/attack", "attack", None, ADAMANT)])
        self.assertEqual(got, self.rescue("creature"), "the same as for a creature")

    def test_a_neutral_npc_hitting_owenheal_is_the_rescue_target_too(self):
        """Supervisor 2026-12-08: "正在打队员或者盯着队员的中立 NPC 也收进怪物列表，按普通怪处理"."""
        self.assertEqual(self.rescue("npc", reaction="neutral"), self.rescue("creature"))

    def test_a_hostile_npc_that_fights_nobody_is_neither_rescued_nor_attacked(self):
        """The tank fights A; the NPC stands next to Owenheal and fights nobody: the paladin assists on A only."""
        def run(kind):
            s = TP.Sim()
            s.set("Owentank", combat=True, target="A")
            s.set("Owenlight", pos=(2, 0, 0))
            idle = via_record(kind, ADAMANT, (-11, 5, 0), None, viewer="Owenlight", viewer_pos=(2, 0, 0))
            got = []
            for i in range(6):
                s.mobs = [TP.mob("A", (1, 0, 0), "Owentank")] + idle
                d = s.round()
                self.assertNotIn(ADAMANT, targets(s, d), f"{kind} round {i}: {d['by']}")
                self.assertNotIn("/rescue/", d["by"] or "")
                got.append(step(d))
            return got
        got = run("npc")
        self.assertIn(("Owenlight/assist/attack", "attack", None, "A"), got, got)
        self.assertEqual(got, run("creature"))


class Rogue(unittest.TestCase):
    """Rule 3 of the rogue (wow-rogue-guard-rules): a mob hitting Owenheal is hit at once (C3_protect_healer)."""

    def protect(self, kind):
        s = TR.Sim()
        s.set("Owentank", combat=True)
        s.set("Owenblade", pos=(-17, 0, 0))
        return decisions(s, 4, via_record(kind, ADAMANT, (-19, 0, 0), "Owenheal", viewer="Owenblade",
                                          viewer_pos=(-17, 0, 0), facing=math.pi), step)

    def test_a_hostile_npc_hitting_owenheal_is_the_one_it_protects_the_healer_from(self):
        got = self.protect("npc")
        self.assertEqual(got[0], ("Owenblade/C_fight/C3_protect_healer/hit", "attack", None, ADAMANT))
        self.assertTrue(all(t == ADAMANT for _, _, _, t in got if t), got)
        self.assertEqual(got, self.protect("creature"), "the same as for a creature")

    def test_a_hostile_npc_that_fights_nobody_is_not_attacked(self):
        def run(kind):
            s = TR.Sim()
            s.set("Owentank", combat=True, target="A")
            s.set("Owenblade", pos=(-2, 0, 0))
            s.skip_threat_wait("A")
            idle = via_record(kind, ADAMANT, (-3, 2, 0), None, viewer="Owenblade", viewer_pos=(-2, 0, 0))
            got = []
            for i in range(6):
                s.mobs = [TR.mob("A", (1, 0, 0), "Owentank")] + idle
                d = s.round()
                self.assertNotIn(ADAMANT, targets(s, d), f"{kind} round {i}: {d['by']}")
                got.append(step(d))
            return got
        got = run("npc")
        self.assertIn("A", {t for _, _, _, t in got}, "it fights the tank's mob meanwhile")
        self.assertEqual(got, run("creature"))


class Tank(unittest.TestCase):
    """The tank's lock (wow-tank-guard-rules): one mob fighting the party at a time; on Owenheal it goes at once."""

    def lock(self, kind, map_=0, n=3, pos=(-14, 5, 0)):
        s = TT.Sim()
        s.map_ = map_
        s.set("Owentank", combat=True)
        got = decisions(s, n, via_record(kind, ADAMANT, pos, "Owenheal"), lambda d: (step(d), s.lock()))
        return s, got

    def test_a_hostile_npc_hitting_owenheal_gets_the_lock(self):
        _, got = self.lock("npc")
        self.assertEqual(got, [(("Owentank/C_fight/far_lock/coming", None, None, None), ADAMANT)] * 2
                         + [(("Owentank/C_fight/far_lock/on_healer", "attack", None, ADAMANT), ADAMANT)],
                         "locked from the first round; on the healer: goes once it stopped coming")
        self.assertEqual(got, self.lock("creature")[1], "the same as for a creature")

    def test_in_an_instance_it_waits_2_s_then_walks_to_it(self):
        """10:51 was in Shadowfang Keep (map 33): the instance rule holds a far lock while the tank watches it; one that
        fights a member and does not come is walked to after 2 s (G2, the user's scorecard decision 2026-12-08,
        Supervisor msg_55b3a13596e0: this test used to pin 3 rounds of waiting), one that comes into reach first is
        attacked there."""
        for kind in ("npc", "creature"):
            _, got = self.lock(kind, map_=33)
            self.assertEqual(got, [(("Owentank/C_fight/far_lock/in_instance", None, None, None), ADAMANT)] * 2
                             + [(("Owentank/C_fight/far_lock/instance_on_member", "attack", None, ADAMANT), ADAMANT)],
                             kind)
            s, got = self.lock(kind, map_=33, n=2)
            self.assertEqual(got, [(("Owentank/C_fight/far_lock/in_instance", None, None, None), ADAMANT)] * 2, kind)
            s.mobs = via_record(kind, ADAMANT, (3, 0, 0), "Owenheal")
            d = s.round()
            self.assertEqual(step(d), ("Owentank/C_fight/attack", "attack", None, ADAMANT), kind)

    def test_a_hostile_npc_that_fights_nobody_is_never_pulled(self):
        def run(kind):
            s = TT.Sim()
            s.set("Owentank", combat=True)
            idle = via_record(kind, ADAMANT, (2, 0, 0), None)
            got = []
            for i in range(8):
                s.mobs = [TT.mob("A", (20, 0, 0), "Owenfrost")] + idle
                d = s.round()
                self.assertEqual(s.lock(), "A", f"{kind} round {i}")
                self.assertNotIn(ADAMANT, targets(s, d), f"{kind} round {i}: {d['by']}")
                got.append(step(d))
            return got
        self.assertEqual(run("npc"), run("creature"))

    def test_an_idle_hostile_npc_keeps_the_next_lock_off_the_mob_beside_it(self):
        """NextLock.test_not_one_that_stirs_an_idle_mob with the idle mob an NPC: C would bring the tank within 15 yd
        of it, so B is the next lock."""
        def next_lock(kind):
            s = TT.Sim()
            idle = via_record(kind, ADAMANT, (0, 20, 0), None)
            others = [TT.mob("B", (2, 0, 0), "Owentank", hp=80), TT.mob("C", (0, 7, 0), "Owenlight", hp=20)] + idle
            s.fight([TT.mob("A", (2, 0, 0), "Owentank", hp=10)] + others)
            s.round()
            s.mobs = list(others)                                     # A died next to the tank
            s.round()
            return s.lock()
        self.assertEqual((next_lock("npc"), next_lock("creature")), ("B", "B"))


if __name__ == "__main__":
    unittest.main()
