"""A guard sees only its own part of the party (decide/context.py AREA_YD, live 2026-12-04 14:30: the party split
about 11 000 yd apart; Owenheal and Owenfrost walked toward the far tank into Defias Workers and the healer died
alone; the tank and the paladin attacked mobs they could not see). Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import unittest

from decide import context
from decide.tests.test_healer import Sim, act, mob

FAR = (11000.0, 0.0, 0.0)


class Context(unittest.TestCase):
    def info(self):
        def m(name, mid, pos, state="alive", attacked=False):
            return {"state": state, "id": mid, "pos": list(pos), "map": 0, "hp_pct": 100, "combat": attacked,
                    "attacked": attacked}
        ind = {"Owentank": m("Owentank", "2136", FAR, attacked=True), "Owenlight": m("Owenlight", "2135", (3, 0, 0)),
               "Owenheal": m("Owenheal", "2137", (0, 0, 0)), "Owenfrost": m("Owenfrost", "2138", (2, 2, 0)),
               "Owenblade": m("Owenblade", "2139", (90, 0, 0))}
        mobs = [{"id": "far", "pos": [11005.0, 0.0, 0.0], "attacking": "Owentank"},
                {"id": "near", "pos": [10.0, 0.0, 0.0], "attacking": None}]
        return {"self": "Owenheal", "indicators": {"members": ind, "party": {"attacked": ["Owentank"]}},
                "collected": {"members": {}, "mobs": mobs},
                "main": {"name": "Owentank", "id": "2136", "pos": list(FAR), "since": 0}}

    def test_far_member_is_away_far_mob_left_out_main_is_local(self):
        c = context.Context(self.info(), now=1000.0)
        self.assertEqual(c.away, {"Owentank"})
        self.assertEqual(c.members["Owentank"]["state"], "away")
        self.assertEqual(c.members["Owenblade"]["state"], "alive", "90 yd: still here")
        self.assertEqual([x["id"] for x in c.mobs], ["near"])
        self.assertEqual((c.main["name"], c.main["id"], c.main.get("local")), ("Owenlight", "2135", True))

    def test_another_map_is_away_too(self):
        info = self.info()
        info["indicators"]["members"]["Owenfrost"]["map"] = 36
        c = context.Context(info, now=1000.0)
        self.assertIn("Owenfrost", c.away)

    def test_main_here_is_the_partys_main(self):
        info = self.info()
        info["indicators"]["members"]["Owentank"]["pos"] = [5.0, 0.0, 0.0]
        info["main"]["pos"] = [5.0, 0.0, 0.0]
        c = context.Context(info, now=1000.0)
        self.assertEqual((c.main["name"], c.main.get("local")), ("Owentank", None))

    def test_own_position_unknown_judges_nothing(self):
        info = self.info()
        info["indicators"]["members"]["Owenheal"]["pos"] = None
        c = context.Context(info, now=1000.0)
        self.assertEqual((c.away, len(c.mobs)), (set(), 2))


class HealerWithTheTankFarAway(unittest.TestCase):
    def test_follows_the_local_main_never_walks_toward_the_far_tank(self):
        s = Sim()
        s.set("Owentank", pos=FAR)
        s.set("Owenlight", pos=(10, 0, 0))
        for _ in range(6):
            d = s.round()
            a = act(d)
            if a.get("do") == "move":
                self.assertLess(abs(a["pos"][0]), 100, a)
            if a.get("do") == "follow":
                self.assertEqual(a["target"], "2135", "the paladin here is the main for this guard")

    def test_a_far_member_attacked_is_no_fight_here(self):
        s = Sim()
        s.set("Owentank", pos=FAR, combat=True, attackers=["m9"])
        s.mobs = [mob("m9", (11003, 0, 0), attacking="Owentank")]
        s.set("Owentank", hp=30)
        for _ in range(3):
            d = s.round()
            self.assertFalse(d["by"].startswith("Owenheal/C_fight"), d["by"])
            self.assertNotEqual(act(d).get("target"), "2136", "no heal on the tank 11 000 yd away")


if __name__ == "__main__":
    unittest.main()
