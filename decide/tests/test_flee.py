"""A mob at low hp runs away (user 2026-12-05: "当怪物残血，会逃跑，此时近战要不要跟上去，如果跟上去，可能就拉到其他怪
的仇恨，要有算法判断。对于有其他怪的情况，只能让远程攻击", then "所有近战，都要是一样的逻辑，追的前提是前方没有更多的怪；
治疗不攻击逃跑的怪；没别的就照常追"). All five real guards on one record (decide/tests/party.py).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest

from decide.tests.party import IDS, SPELL, Party, act, mob, node

MELEE = ("Owentank", "Owenblade", "Owenlight")
HOME = {"Owentank": (0, 0, 0), "Owenlight": (0, -3, 0), "Owenblade": (-2, 0, 0), "Owenheal": (-15, 5, 0),
        "Owenfrost": (-10, -5, 0)}


def setup(idle_at, who=tuple(IDS)):
    """A (25 %) on the tank, B on the tank too, I idle at idle_at; every melee attacking A after two rounds."""
    p = Party(who=who)
    for n, pos in HOME.items():
        p.set(n, pos=pos, combat=True)
    p.set("Owentank", target="A")
    p.mobs = [mob("A", (2, 0, 0), "Owentank", hp=25), mob("B", (3, 3, 0), "Owentank")]
    if idle_at is not None:
        p.mobs.append(mob("I", idle_at))
    for n in ("Owenblade", "Owenlight"):
        p.guards[n].memory["threat_held"] = {"A": (p.now[0] - 5, p.now[0], True)}   # the 2-2.5 s wait is over
    if "Owenfrost" in p.guards:
        p.guards["Owenfrost"].memory["threat_held"] = {"A": (p.now[0] - 5, p.now[0])}
    for _ in range(2):
        p.round()
    for n in MELEE:
        assert p.guards[n].memory.get("attacking") == "A", (n, p.guards[n].memory.get("attacking"))
    return p


def flee(p, x):
    """A runs off along +x with no target (seen live: a fleeing mob has none)."""
    a = next(m for m in p.mobs if m["id"] == "A")
    a.update(pos=[float(x), 0.0, 0.0], target=None, attacking=None, hp_pct=12)


def lines(p, who, key="flee"):
    path = p.tmp / "logs" / f"decide_{who}.jsonl"
    return [d for d in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if key in d]


class MobAhead(unittest.TestCase):
    """I stands 12 yd past where A will be in 3 s (A runs 4 yd/s toward it): a mob ahead."""

    def test_no_melee_chases_it_the_mage_shoots_it_the_healer_does_not(self):
        p = setup(idle_at=(30, 0, 0))
        flee(p, 6)
        res = p.round()
        for n in MELEE:
            self.assertEqual((act(res[n]).get("do"), node(res[n])), ("stop_attack", "stop_chase" if n != "Owenblade"
                                                                     else "C0_stop_chase"), n)
        self.assertEqual((act(res["Owenfrost"]).get("spell"), act(res["Owenfrost"]).get("target"), node(res["Owenfrost"])),
                         (SPELL["Owenfrost"]["Fire Blast"], "A", "C4_flee"), "16.8 yd: Fire Blast, no walk")
        self.assertNotEqual(act(res["Owenheal"]).get("target"), "A", "user: 治疗不攻击逃跑的怪")
        start = lines(p, "Owentank")
        self.assertEqual([(x["flee"], x["mob"], x["chase"], [d["name"] for d in x["danger"]]) for x in start],
                         [("start", "A", False, ["Mob I"])])
        self.assertEqual(start[0]["speed"], 4.0)

    def test_no_attack_on_it_again_while_it_flees_the_tank_takes_the_next_mob(self):
        p = setup(idle_at=(30, 0, 0), who=MELEE + ("Owenheal",))   # no mage: it would sheep B
        flee(p, 6)
        p.round()
        p.set("Owentank", target="B")
        flee(p, 10)
        res = p.round()
        self.assertEqual((act(res["Owentank"]).get("do"), act(res["Owentank"]).get("target")), ("attack", "B"))
        self.assertEqual(p.guards["Owentank"].memory["lock_ended"][-1]["why"], "fled")
        for n in MELEE:
            self.assertNotEqual(p.guards[n].memory.get("attacking"), "A", f"{n}: the stop_attack was taken")
        for n in ("Owenblade", "Owenlight"):
            self.assertNotEqual(act(res[n]).get("target"), "A", n)
        for _ in range(3):
            flee(p, 14 + 4 * _)
            res = p.round()
            for n in MELEE:
                self.assertNotEqual((act(res[n]).get("do"), act(res[n]).get("target")), ("attack", "A"), n)

    def test_it_turns_on_someone_again_a_normal_mob(self):
        p = setup(idle_at=(30, 0, 0))
        flee(p, 6)
        p.round()
        a = next(m for m in p.mobs if m["id"] == "A")
        a.update(target={"id": IDS["Owenheal"], "name": "Owenheal"}, attacking="Owenheal")
        p.round()
        self.assertEqual([(x["flee"], x.get("why")) for x in lines(p, "Owenblade")][-1], ("end", "target"))


class NothingAhead(unittest.TestCase):
    def test_melee_chases_as_before(self):
        """User: "没别的就照常追": I is 46 yd behind the path, nothing ahead."""
        p = setup(idle_at=(-40, 0, 0))
        flee(p, 6)
        res = p.round()
        for n in MELEE:
            self.assertNotEqual(act(res[n]).get("do"), "stop_attack", n)
            self.assertEqual(p.guards[n].memory.get("attacking"), "A", n)
        self.assertEqual(p.guards["Owentank"].memory["lock"]["id"], "A", "the lock is kept")
        self.assertEqual([(x["flee"], x["chase"]) for x in lines(p, "Owenlight")], [("start", True)])

    def test_a_mob_ahead_that_fights_the_party_or_is_neutral_does_not_count(self):
        p = setup(idle_at=None)
        p.mobs += [mob("F", (25, 0, 0), "Owenheal"), mob("N", (24, 2, 0), reaction="neutral")]
        flee(p, 6)
        res = p.round()
        self.assertNotEqual(act(res["Owentank"]).get("do"), "stop_attack")


class Detection(unittest.TestCase):
    def fleeing_after(self, **change):
        p = setup(idle_at=(30, 0, 0))
        flee(p, 6)
        a = next(m for m in p.mobs if m["id"] == "A")
        a.update(change)
        res = p.round()
        return act(res["Owentank"]).get("do") == "stop_attack"

    def test_the_signs(self):
        self.assertTrue(self.fleeing_after())
        self.assertFalse(self.fleeing_after(hp_pct=40), "40 %: not a fleeing mob")
        self.assertFalse(self.fleeing_after(pos=[2.5, 0.0, 0.0]), "no target but it stays: stunned, not fleeing")
        self.assertFalse(self.fleeing_after(target={"id": IDS["Owenfrost"], "name": "Owenfrost"},
                                            attacking="Owenfrost"), "it runs to the mage: a normal mob")

    def test_found_while_the_melee_already_run_after_it(self):
        """Live 14:08:38-40, Goblin Shipbuilder: the server's attack kept the tank 2.2-2.4 yd from it while it ran
        4.6 yd/s; measured from the party's centre it is still running away."""
        p = setup(idle_at=(30, 0, 0))
        flee(p, 6)
        for n, pos in (("Owentank", (5, 0, 0)), ("Owenblade", (4.5, 1, 0)), ("Owenlight", (4.5, -1, 0))):
            p.set(n, pos=pos)
        p.round()
        self.assertEqual([(x["flee"], x["mob"]) for x in lines(p, "Owentank")], [("start", "A")])

    def test_a_low_mob_that_never_fought_the_party_is_not_fleeing(self):
        p = Party()
        for n, pos in HOME.items():
            p.set(n, pos=pos, combat=True)
        p.mobs = [mob("W", (20, 0, 0), hp=10), mob("I", (45, 0, 0))]
        p.round()
        p.mobs[0]["pos"] = [25.0, 0.0, 0.0]
        p.round()
        self.assertEqual(lines(p, "Owentank"), [])


class ZeroHp(unittest.TestCase):
    """Supervisor msg_a988fd77cfd8 F1 (Gnomeregan 2026-12-11 03:55:28: a Caverndeep Burrower fled at 1 %, read 0 % and
    left every guard's list, flee "end" "gone"): the record lists no corpses, so a fleeing mob read with hp 0 still
    flees and is still a target, by the same rules as at 12 %."""

    def flee0(self, p, x):
        flee(p, x)
        next(m for m in p.mobs if m["id"] == "A")["hp_pct"] = 0

    def test_nothing_ahead_the_melee_chase_it_the_mage_shoots_it(self):
        p = setup(idle_at=(-40, 0, 0))
        self.flee0(p, 6)
        res = p.round()
        for n in MELEE:
            self.assertNotEqual(act(res[n]).get("do"), "stop_attack", n)
            self.assertEqual(p.guards[n].memory.get("attacking"), "A", n)
        self.assertEqual(p.guards["Owentank"].memory["lock"]["id"], "A", "the lock is kept")
        self.assertEqual((node(res["Owenfrost"]), act(res["Owenfrost"]).get("target")), ("C4_flee", "A"))
        self.assertEqual([(x["flee"], x["hp"]) for x in lines(p, "Owentank")], [("start", 0)])

    def test_a_mob_ahead_no_melee_chases_it_the_mage_shoots_it(self):
        p = setup(idle_at=(30, 0, 0))
        self.flee0(p, 6)
        res = p.round()
        for n in MELEE:
            self.assertEqual(act(res[n]).get("do"), "stop_attack", n)
        self.assertEqual((act(res["Owenfrost"]).get("spell"), act(res["Owenfrost"]).get("target"), node(res["Owenfrost"])),
                         (SPELL["Owenfrost"]["Fire Blast"], "A", "C4_flee"))
        flee(p, 10)
        next(m for m in p.mobs if m["id"] == "A")["hp_pct"] = 0
        p.round()
        self.assertFalse([x for x in lines(p, "Owenfrost") if x["flee"] == "end"], "still fleeing, not gone")


if __name__ == "__main__":
    unittest.main()
