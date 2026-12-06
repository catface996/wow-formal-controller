"""Travelling, hold fire (user 2026-12-06: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断 ... 只要没有低于50%且在
运动中，就不发起攻击，这个是可以做统一判断的"; agreed: any attacked member below 50 % -> all fight, 3 mobs or an elite ->
fight, the healer only instants). Module 2 judges it (common/travel.py); here the five real guards act on it, all on
one record (decide/tests/party.py). Run from the project root: python -m unittest discover -s decide/tests -t ."""
import unittest

from decide.tests.party import IDS, SPELL, Party, act, dmg_targets, mob

RUN = 7.0
OFF = {"Owentank": (0, 0), "Owenlight": (-2, 1), "Owenblade": (-2, -1), "Owenheal": (-4, 0), "Owenfrost": (-4, 2)}
BARS = {SPELL["Owenheal"][n] for n in ("Heal", "Lesser Heal") if n in SPELL["Owenheal"]}
INSTANT = {SPELL["Owenheal"]["Renew"], SPELL["Owenheal"]["Power Word: Shield"]}


class Walk:
    """The party runs along +x, one record a second (an agent's move_to: no guard sends these moves)."""

    def __init__(self, who=tuple(IDS)):
        self.p = Party(who=who)
        self.x = 0.0
        for _ in range(4):
            self.step()

    def place(self, **kw):
        for n, (dx, dy) in OFF.items():
            self.p.set(n, pos=(self.x + dx, dy, 0), **kw.get(n, {}))

    def step(self, yd=RUN, **kw):
        self.x += yd
        self.place(**kw)
        for m in self.p.mobs:   # the chasers keep up behind the tank
            m["pos"] = [self.x - 1.5, 0.0, 0.0]
        return self.p.round()

    def chased(self, hp=100, mobs=("A",), yd=RUN, **kw):
        """A mob on the tank's back while the party runs on."""
        self.p.mobs = [mob(m, (self.x - 1.5, 0, 0), "Owentank") for m in mobs]
        return self.step(yd, Owentank={"combat": True, "attackers": list(mobs), "hp": hp}, **kw)


def by(res, n):
    return res[n]["by"] or ""


class Held(unittest.TestCase):
    def test_nobody_fights_back_the_healer_and_mage_keep_following(self):
        w = Walk()
        for _ in range(4):
            res = w.chased()
            self.assertEqual(dmg_targets(res), {}, "no attack, no damage spell")
            for n in IDS:
                self.assertTrue(by(res, n).startswith(f"{n}/T_travel"), (n, res[n]["by"]))
                self.assertNotIn(act(res[n]).get("do"), ("attack", "stop_follow", "move"), n)
        self.assertTrue(w.p.guards["Owenheal"].memory.get("follow"), "still following the main")
        self.assertTrue(w.p.guards["Owenfrost"].memory.get("follow"))
        self.assertEqual(by(res, "Owentank"), "Owentank/T_travel/hold")

    def test_the_healer_casts_instants_only(self):
        w = Walk()
        spells = []
        for _ in range(5):
            res = w.chased(hp=60)
            a = act(res["Owenheal"])
            if a.get("do") == "cast":
                spells.append(a["spell"])
                self.assertEqual(by(res, "Owenheal"), "Owenheal/T_travel/instant_heal")
                self.assertEqual(a["target"], IDS["Owentank"])
        self.assertEqual(spells[0], SPELL["Owenheal"]["Power Word: Shield"], "attacked, below his Heal line")
        self.assertIn(SPELL["Owenheal"]["Renew"], spells)
        self.assertTrue(set(spells) <= INSTANT and not set(spells) & BARS, spells)

    def test_an_attack_order_is_stopped_once(self):
        w = Walk()
        w.p.guards["Owenblade"].memory["attacking"] = "A"
        res = w.chased()
        self.assertEqual((act(res["Owenblade"]).get("do"), by(res, "Owenblade")),
                         ("stop_attack", "Owenblade/T_travel/stop_attack"))
        w.p.guards["Owenblade"].memory["attacking"] = "A"   # as if the server had refused it
        res = w.chased()
        self.assertIsNone(res["Owenblade"]["action"], "once a hold, never a loop")

    def test_the_paladin_keeps_its_buffs_up(self):
        w = Walk()
        w.p.set("Owentank", auras=[])   # Blessing of Might ran out just as the mob came
        res = w.chased()
        a = act(res["Owenlight"])
        self.assertEqual((a.get("do"), by(res, "Owenlight")), ("cast", "Owenlight/T_travel/buffs"))
        self.assertEqual(a.get("target"), IDS["Owentank"])


class Released(unittest.TestCase):
    def test_the_tank_below_50_the_party_fights(self):
        w = Walk()
        w.chased()
        hit = {}
        for _ in range(3):
            res = w.chased(hp=45)
            for n in IDS:
                self.assertFalse(by(res, n).startswith(f"{n}/T_travel"), (n, res[n]["by"]))
            hit.update(dmg_targets(res))
            if act(res["Owentank"]).get("do") in ("attack", "cast"):
                hit.setdefault("Owentank", act(res["Owentank"]).get("target"))
        self.assertEqual(hit.get("Owentank"), "A", hit)

    def test_a_fight_while_standing_is_fought_as_before(self):
        w = Walk()
        for _ in range(5):
            w.step(0.0)            # arrived
        res = w.chased(yd=0.0)
        for n in IDS:
            self.assertFalse(by(res, n).startswith(f"{n}/T_travel"), (n, res[n]["by"]))


if __name__ == "__main__":
    unittest.main()
