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

    def chased(self, hp=100, mobs=("A",), yd=RUN, tank_target=None, others=(), **kw):
        """A mob on the tank's back while the party runs on. others: mobs around that fight nobody."""
        self.p.mobs = [mob(m, (self.x - 1.5, 0, 0), "Owentank") for m in mobs] + [dict(x) for x in others]
        tank = {"combat": True, "attackers": list(mobs), "hp": hp, **({"target": tank_target} if tank_target else {})}
        return self.step(yd, Owentank=tank, **kw)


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

    def test_an_attack_order_on_a_mob_off_the_fight_is_stopped_once(self):
        """The server would walk the rogue after Z, a mob that fights nobody now."""
        w = Walk()
        z = [mob("Z", (w.x + 20, 10, 0))]
        w.p.guards["Owenblade"].memory["attacking"] = "Z"
        res = w.chased(others=z)
        self.assertEqual((act(res["Owenblade"]).get("do"), by(res, "Owenblade")),
                         ("stop_attack", "Owenblade/T_travel/stop_attack"))
        w.p.guards["Owenblade"].memory["attacking"] = "Z"   # as if the server had refused it
        res = w.chased(others=z)
        self.assertIsNone(res["Owenblade"]["action"], "once a hold, never a loop")

    def test_an_attack_order_on_a_mob_of_this_fight_or_a_dead_one_is_left_alone(self):
        """Review item 2: a stale id (the last fight's dead mob) or an agent's attack on the chaser: no stop_attack."""
        w = Walk()
        w.p.guards["Owenblade"].memory["attacking"] = "A"         # one of this fight's
        w.p.guards["Owentank"].memory["attacking"] = "DEAD"       # gone from every look
        res = w.chased()
        for n in ("Owenblade", "Owentank"):
            self.assertNotEqual(act(res[n]).get("do"), "stop_attack", n)

    def test_a_finished_fight_forgets_its_attack_order(self):
        """Review item 2: the tank kept attacking: "A" after A died, and the next hold sent stop_attack. The paladin
        too (its tree had no fight clock)."""
        w = Walk()
        for _ in range(5):
            w.step(0.0)
        w.chased(yd=0.0)                                           # a fight while standing: the tank attacks A
        w.chased(yd=0.0)
        self.assertEqual(w.p.guards["Owentank"].memory.get("attacking"), "A")
        w.p.guards["Owenlight"].memory["attacking"] = "A"
        w.p.mobs = []
        w.p.set("Owentank", combat=False, attackers=[])
        for _ in range(5):
            w.step(0.0)                                            # A died; 3 s of calm: the fight is over
        self.assertIsNone(w.p.guards["Owentank"].memory.get("attacking"))
        self.assertIsNone(w.p.guards["Owenlight"].memory.get("attacking"))
        for _ in range(4):
            w.step()
        res = w.chased(mobs=("B",))
        self.assertEqual(by(res, "Owentank"), "Owentank/T_travel/hold")

    def test_the_healer_follows_inside_its_global_cooldown(self):
        """Review item 6: not following when the hold began and Renew to give: the GCD rounds must still follow."""
        w = Walk()
        w.p.guards["Owenheal"].memory["follow"] = None
        acts = []
        for _ in range(4):
            res = w.chased(hp=60, Owenlight={"hp": 70}, Owenfrost={"hp": 70}, Owenblade={"hp": 70})
            acts.append(act(res["Owenheal"]).get("do"))
        self.assertIn("follow", acts, acts)

    def test_the_paladin_keeps_its_buffs_up(self):
        w = Walk()
        w.p.set("Owentank", auras=[])   # Blessing of Might ran out just as the mob came
        res = w.chased()
        a = act(res["Owenlight"])
        self.assertEqual((a.get("do"), by(res, "Owenlight")), ("cast", "Owenlight/T_travel/buffs"))
        self.assertEqual(a.get("target"), IDS["Owentank"])

    def test_the_paladins_cast_bar_is_not_broken_by_a_buff(self):
        """Review item 4: a Holy Light running (busy_until) when the hold begins: T_travel/casting holds, the missing
        Blessing waits for the bar's end."""
        w = Walk()
        w.p.set("Owentank", auras=[])
        w.p.guards["Owenlight"].memory["busy_until"] = w.p.now[0] + 1.5
        res = w.chased()
        self.assertEqual((by(res, "Owenlight"), res["Owenlight"]["action"]), ("Owenlight/T_travel/casting", None))
        res = w.chased()                                   # 1 s later: still casting
        self.assertEqual(by(res, "Owenlight"), "Owenlight/T_travel/casting")
        res = w.chased()                                   # the bar is over: the buff
        self.assertEqual((by(res, "Owenlight"), act(res["Owenlight"]).get("target")),
                         ("Owenlight/T_travel/buffs", IDS["Owentank"]))

    def test_the_paladin_saves_itself_in_a_travel_hold_even_with_owenheal_low(self):
        """Follow-up review 2: travel_hold_hp_pct set to 10, all three hit, Owenheal 12 %, the paladin 15 %: the hold
        stays and the rescue never runs there, so its own save must not wait for it."""
        w = Walk()
        w.p.pipe.cfg["travel_hold_hp_pct"] = 10.0
        got = []
        for _ in range(3):
            w.p.mobs = [mob("A", (w.x - 1.5, 0, 0), "Owentank"), mob("B", (w.x - 1.5, 0, 0), "Owenheal")]
            res = w.step(Owentank={"combat": True, "attackers": ["A"]},   # 2 mobs: no "3 mobs" release
                         Owenheal={"hp": 12, "combat": True, "attackers": ["B"]},
                         Owenlight={"hp": 15, "combat": True, "attackers": ["A"]})
            got.append(by(res, "Owenlight"))
        self.assertTrue(any(g.startswith("Owenlight/T_travel") for g in got), got)
        self.assertIn("Owenlight/self_save", got)

class Released(unittest.TestCase):
    def test_the_tank_below_50_the_party_fights(self):
        """Review item 8: all four damage dealers take the fight up again, not only the tank."""
        w = Walk()
        w.chased()
        hit = {}
        for _ in range(6):
            res = w.chased(hp=45, tank_target="A")
            for n in IDS:
                self.assertFalse(by(res, n).startswith(f"{n}/T_travel"), (n, res[n]["by"]))
            for n, tgt in dmg_targets(res).items():
                hit.setdefault(n, tgt)
            if act(res["Owentank"]).get("do") in ("attack", "cast"):
                hit.setdefault("Owentank", act(res["Owentank"]).get("target"))
        self.assertEqual({n: hit.get(n) for n in ("Owentank", "Owenlight", "Owenblade", "Owenfrost")},
                         {n: "A" for n in ("Owentank", "Owenlight", "Owenblade", "Owenfrost")}, hit)

    def test_the_healer_hit_below_50_is_released_into_its_fight_rules(self):
        """Review item 8: walking, hit, held; the healer drops below 50 %: the party is released and the healer's own
        C2 / C3 rules take over (the most dangerous step of the release)."""
        w = Walk()
        w.chased()
        w.p.mobs.append(mob("H", (w.x - 4.0, 1.5, 0), "Owenheal"))
        heal = {"attackers": ["H"], "combat": True, "hp": 60}
        tank = {"combat": True, "attackers": ["A"]}
        self.assertTrue(by(w.step(Owenheal=heal, Owentank=tank), "Owenheal").startswith("Owenheal/T_travel"),
                        "60 %, walking on: still held")
        res = w.step(Owenheal={**heal, "hp": 45}, Owentank=tank)
        self.assertRegex(by(res, "Owenheal"), r"^Owenheal/C_fight/C[23]_", res["Owenheal"])
        self.assertEqual(w.p.pipe.travel.release_why, "Owenheal below 50 %")

    def test_a_fight_while_standing_is_fought_as_before(self):
        w = Walk()
        for _ in range(5):
            w.step(0.0)            # arrived
        res = w.chased(yd=0.0)
        for n in IDS:
            self.assertFalse(by(res, n).startswith(f"{n}/T_travel"), (n, res[n]["by"]))


if __name__ == "__main__":
    unittest.main()
