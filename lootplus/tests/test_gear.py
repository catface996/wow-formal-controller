"""lootplus.gear: who may use an item (armor type, weapon type AND trained skill, the tank's shield), the score copied
from orca gear_optimizer (armor counted), the gain per slot, and master-loot assignment by 5.5 with section 11.1 item
4, 11.4, the design review items 7, 8, 17, 18 and the Supervisor's answers msg_87c366e22745 (the Deadmines table of 5.5
as tests on a fixed equipment fixture). python -m unittest discover -s lootplus/tests -t ."""
import unittest

from lootplus import config, gear, items as items_mod
from lootplus.tests.support import ITEMS, PROFILES, cfg

CFG = cfg()
SKILLS = {
    "Owentank": {"Swords": 100, "Axes": 100, "Maces": 100, "Two-Handed Maces": 90, "Two-Handed Swords": 80,
                 "Daggers": 0, "Bows": 50},
    "Owenlight": {"Maces": 100, "Two-Handed Maces": 100, "Two-Handed Swords": 50, "Swords": 0},
    "Owenheal": {"Staves": 100, "Maces": 100, "Daggers": 80, "Wands": 100},
    "Owenfrost": {"Staves": 100, "Daggers": 90, "Wands": 100, "Swords": 0},
    "Owenblade": {"Daggers": 110, "Maces": 50, "Thrown": 100, "Swords": 0},
}
# the fixed equipment fixture: everybody wears the same plain cloth gloves (990104, armor 6), so the gloves' gains
# differ by the stat weights alone (review item 8: the table needs fixed equipment)
WORN = {
    "Owentank": {"main_hand": 990202, "off_hand": 990203, "hands": 990104, "finger1": 990208, "finger2": 990207},
    "Owenlight": {"main_hand": 990204, "hands": 990104},
    "Owenheal": {"main_hand": 990201, "hands": 990104},
    "Owenfrost": {"main_hand": 990201, "hands": 990104},
    "Owenblade": {"main_hand": 990205, "off_hand": 990206, "hands": 990104},
}


def member(name, worn=None, skills=None, **kw):
    w = dict(WORN[name], **(worn or {}))
    m = {"life": "alive", "level": 25, "eligible": True, "free": 5,
         "skills": {"t": 0, "weapons": dict(SKILLS[name], **(skills or {}))},
         "equipment": {"t": 0, "slots": {s: ({"id": i, "quality": 1, "suffix": None} if i else None)
                                         for s, i in w.items()}}}
    m.update(kw)
    return m


def party(**over):
    p = {n: member(n) for n in SKILLS}
    p.update(over)
    return p


def give(iid, p=None, items=ITEMS, name=None, c=CFG, needs=None):
    return gear.assign({"slot": 0, "id": iid, "name": name or (items.get(iid) or {}).get("name"), "count": 1},
                       items, party() if p is None else p, PROFILES, c, needs)


def made(**kw):
    base = {"ok": True, "bind": "on_pickup", "quality_id": 2, "required_level": 0, "sell_price": 1}
    base.update(kw)
    return items_mod.with_reply(ITEMS, base)


def gloves(iid, name, *stats, **kw):
    return made(id=iid, name=name, **{"class": "armor"}, subclass_id=1, slot="hands",
                stats=[{"stat": s, "value": v} for s, v in stats], **kw)


def rows(r):
    return {c["who"]: c for c in r["candidates"]}


class Score(unittest.TestCase):
    def test_as_gear_optimizer(self):
        self.assertEqual(gear.score(PROFILES, "Owenlight", ITEMS[7230], "main_hand"), 72.14)   # 11 + 2 + 3 x 19.71
        self.assertEqual(gear.score(PROFILES, "Owenlight", ITEMS[5195], "hands"), 5.86)        # 4 + 1.2 + 0.66
        self.assertEqual(gear.score(PROFILES, "Owenblade", ITEMS[2020], "off_hand"), 14.49)    # 1.1 + 1.5 x 8.93
        suffix = {"stats": [{"stat": "stamina", "value": 8}], "bonuses": [{"type": "resistance", "value": 10}]}
        self.assertEqual(gear.stat_points({"stats": [], "armor": 177}, suffix), {"armor": 177, "stamina": 8,
                                                                                "resistance": 10})
        self.assertEqual(gear.score(PROFILES, "Owentank", {"armor": 177}, "chest", suffix), 23.16)

    def test_armor_counts(self):
        """Supervisor msg_87c366e22745: the armor weight multiplies the item's armor value (Owentank 0.08)."""
        thin = dict(ITEMS[3559], armor=50)
        thick = dict(ITEMS[3559], armor=150)
        self.assertGreater(gear.score(PROFILES, "Owentank", thick, "hands"),
                           gear.score(PROFILES, "Owentank", thin, "hands"))
        self.assertEqual(round(gear.score(PROFILES, "Owentank", thick, "hands")
                               - gear.score(PROFILES, "Owentank", thin, "hands"), 2), 8.0)
        self.assertEqual(gear.score(PROFILES, "Owenheal", thick, "hands"), gear.score(PROFILES, "Owenheal", thin, "hands"))

    def test_profiles_fixture(self):
        self.assertEqual(set(PROFILES), set(SKILLS))
        self.assertEqual(gear.load_profiles("C:/nowhere/stat_profiles.json"), {})


class Trained(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(gear.trained({"weapons": {"Swords": 150, "Daggers": 0, "Cooking": 75}}), {7})
        self.assertEqual(gear.trained({"ok": True, "result": {"skills": [{"name": "Staves", "value": 1},
                                                                          {"name": "Maces", "value": 0}]}}), {10})
        self.assertIsNone(gear.trained(None))
        self.assertIsNone(gear.trained({"t": 0}))


class Usable(unittest.TestCase):
    def test_armor_types(self):
        self.assertIsNone(gear.usable("Owenheal", ITEMS[5195], member("Owenheal")))           # cloth
        self.assertIn("armor 2", gear.usable("Owenheal", ITEMS[1302], member("Owenheal")))     # leather
        self.assertIsNone(gear.usable("Owenblade", ITEMS[1302], member("Owenblade")))
        self.assertIn("armor 3", gear.usable("Owenblade", ITEMS[3559], member("Owenblade")))   # mail
        self.assertIsNone(gear.usable("Owenlight", ITEMS[3559], member("Owenlight")))
        self.assertIsNone(gear.usable("Owenlight", ITEMS[1557], member("Owenlight")))         # shield

    def test_weapon_needs_class_and_trained_skill(self):
        self.assertEqual(gear.usable("Owenlight", ITEMS[1951], member("Owenlight")), "没练 weapon 7")
        self.assertIsNone(gear.usable("Owenlight", ITEMS[1951], member("Owenlight", skills={"Swords": 1})))
        self.assertEqual(gear.usable("Owenheal", ITEMS[1951], member("Owenheal", skills={"Swords": 300})),
                         "职业不能用 weapon 7")
        m = member("Owentank")
        m["skills"] = None
        self.assertEqual(gear.usable("Owentank", ITEMS[1951], m), "读不到武器技能")

    def test_tank_never_two_hand_nor_off_hand_only(self):
        m = member("Owentank", skills={k: 300 for k in gear.SKILL_SUBCLASS})
        for iid, info in ITEMS.items():
            if info.get("class") == "weapon" and info.get("slot") == "two_hand":
                self.assertEqual(gear.usable("Owentank", info, m), "坦克不拿双手武器", iid)
        self.assertEqual(gear.usable("Owentank", ITEMS[990209], m), "坦克不拿只能副手的武器")
        self.assertEqual(gear.usable("Owentank", ITEMS[5611], m), "坦克副手留盾")
        self.assertIsNone(gear.usable("Owentank", ITEMS[1557], m))
        self.assertIsNone(gear.usable("Owenlight", ITEMS[7230], member("Owenlight")))

    def test_level(self):
        self.assertEqual(gear.usable("Owenheal", ITEMS[990210], member("Owenheal")), "等级不够（25 < 40）")
        self.assertIsNone(gear.usable("Owenheal", ITEMS[990210], member("Owenheal", level=40)))

    def test_not_gear(self):
        self.assertEqual(gear.usable("Owenheal", ITEMS[4345], member("Owenheal")), "不是装备")


class Gain(unittest.TestCase):
    """Review item 8: what "this slot scores now" (cur) is for each kind of item."""

    def test_two_hand_against_main_plus_off(self):
        g = gear.gain_of(PROFILES, "Owenlight", ITEMS[7230], member("Owenlight", worn={"off_hand": 1557}), ITEMS)
        # 72.14 - (40.0 main + 1557 Buckler of the Seas: 411 x 0.03 + 3 x 0.15 = 12.78)
        self.assertEqual(g, {"gain": 19.36, "slot": "main_hand", "cur": 52.78})

    def test_owenblade_best_of_both_hands(self):
        g = gear.gain_of(PROFILES, "Owenblade", ITEMS[2020], member("Owenblade"), ITEMS)
        self.assertEqual(g, {"gain": 5.49, "slot": "off_hand", "cur": 9.0})
        g = gear.gain_of(PROFILES, "Owenheal", ITEMS[2020], member("Owenheal"), ITEMS)
        self.assertEqual(g["slot"], "main_hand")

    def test_ring_against_the_worse_one(self):
        g = gear.gain_of(PROFILES, "Owentank", ITEMS[5001], member("Owentank"), ITEMS)
        self.assertEqual(g, {"gain": 3.0, "slot": "finger2", "cur": 2.0})

    def test_trinket_against_the_worse_one(self):
        trinket = dict(ITEMS[5001], slot="trinket")
        m = member("Owentank", worn={"trinket1": 990208, "trinket2": 990207})
        self.assertEqual(gear.gain_of(PROFILES, "Owentank", trinket, m, ITEMS),
                         {"gain": 3.0, "slot": "trinket2", "cur": 2.0})

    def test_empty_slot_and_unknown(self):
        g = gear.gain_of(PROFILES, "Owenlight", ITEMS[5001], member("Owenlight"), ITEMS)
        self.assertEqual(g, {"gain": 4.0, "slot": "finger1", "cur": 0.0})
        m = member("Owenlight")
        m["equipment"] = None
        self.assertEqual(gear.gain_of(PROFILES, "Owenlight", ITEMS[5001], m, ITEMS), {"why": "读不到装备"})
        m = member("Owenlight", worn={"finger1": 424242})
        self.assertEqual(gear.gain_of(PROFILES, "Owenlight", ITEMS[5001], m, ITEMS), {"why": "读不到装备"})


class Deadmines(unittest.TestCase):
    """5.5's 2026-12-08 Deadmines table under 11.1 item 4 and the Supervisor's answers (by score, no main-armor-type
    preference). The three rare bind-on-pickup ones are irreversible: dryrun until the iron rule changes (11.4)."""

    def test_emberstone_staff_to_a_staff_user(self):
        r = give(5201)
        self.assertEqual((r["to"], r["rule"], r["unsure"]), ("Owenheal", "bop_gain", False))
        c = rows(r)
        self.assertEqual((c["Owenheal"]["gain"], c["Owenfrost"]["gain"]), (12.9, 9.8))
        self.assertEqual(c["Owenlight"]["why"], "职业不能用 weapon 10")
        self.assertEqual(c["Owentank"]["why"], "坦克不拿双手武器")
        self.assertTrue(r["irreversible"])

    def test_cruel_barb_only_the_trained_sword(self):
        r = give(5191)
        self.assertEqual((r["to"], r["rule"], r["unsure"], r["spare"]), ("Owentank", "bop_gain", False, False))
        c = rows(r)
        for n in ("Owenlight", "Owenfrost", "Owenblade"):
            self.assertEqual(c[n]["why"], "没练 weapon 7", n)
        self.assertEqual(c["Owenheal"]["why"], "职业不能用 weapon 7")
        self.assertTrue(r["irreversible"])

    def test_cruel_barb_without_gain_is_a_spare_not_unsure(self):
        """Changed by msg_87c366e22745: the old table said "拿不准 -> Owentank + 报告"; somebody can use it, so it
        goes to him as a spare (same receiver, rule bop_spare, not unsure)."""
        r = give(5191, party(Owentank=member("Owentank", worn={"main_hand": 5191})))
        self.assertEqual((r["to"], r["rule"], r["unsure"], r["spare"]), ("Owentank", "bop_spare", False, True))
        self.assertEqual(r["why"], "能用但没有提升（备用）")

    def test_smites_hammer_to_owenlight_never_the_tank(self):
        r = give(7230)
        self.assertEqual((r["to"], r["rule"]), ("Owenlight", "bop_gain"))
        self.assertEqual(rows(r)["Owentank"]["why"], "坦克不拿双手武器")
        self.assertTrue(r["irreversible"])

    def test_blackwater_cutlass_boe_to_owentank(self):
        r = give(1951)
        self.assertEqual((r["to"], r["rule"], r["unsure"]), ("Owentank", "boe_gain", False))
        r = give(1951, party(Owentank=member("Owentank", worn={"main_hand": 5191})))
        self.assertEqual((r["to"], r["rule"], r["spare"]), ("Owentank", "boe_spare", True))
        self.assertFalse(r["irreversible"])

    def test_gold_flecked_gloves_by_score_owenlight(self):
        """Changed by the review / msg_87c366e22745: by score, not by main armor type: Owenlight, not Owenheal or
        Owenfrost."""
        r = give(5195)
        self.assertEqual((r["to"], r["rule"]), ("Owenlight", "bop_gain"))
        c = rows(r)
        self.assertEqual({n: c[n]["gain"] for n in c},
                         {"Owenlight": 5.68, "Owentank": 3.68, "Owenheal": 3.0, "Owenfrost": 3.0, "Owenblade": 2.52})
        self.assertFalse(r["irreversible"])


class BopTies(unittest.TestCase):
    """11.1 item 4: gains within 10 % of the bigger one -> the lower current score in that slot; still level ->
    Owenheal > Owenfrost > Owenlight > Owenblade > Owentank."""

    def test_within_10_pct_lower_slot_wins(self):
        it = gloves(880001, "Tie Gloves", ("intellect", 9), ("spirit", 3))
        r = give(880001, party(Owenheal=member("Owenheal", worn={"hands": 990101})), items=it)
        c = rows(r)
        self.assertEqual((c["Owenheal"]["gain"], c["Owenfrost"]["gain"]), (10.7, 10.2))
        self.assertEqual((r["to"], r["rule"]), ("Owenfrost", "bop_gain:tie_lower_slot"))   # 0 now against 1

    def test_outside_10_pct_biggest_wins(self):
        it = gloves(880002, "Spirit Gloves", ("intellect", 9), ("spirit", 6))
        r = give(880002, party(Owenheal=member("Owenheal", worn={"hands": 990101})), items=it)
        c = rows(r)
        self.assertEqual((c["Owenheal"]["gain"], c["Owenfrost"]["gain"]), (13.4, 11.4))
        self.assertEqual((r["to"], r["rule"]), ("Owenheal", "bop_gain"))

    def test_edge_is_inclusive_and_based_on_the_bigger(self):
        a = {"who": "Owenfrost", "gain": 10.0, "cur": 5.0}
        b = {"who": "Owenheal", "gain": 9.0, "cur": 1.0}
        self.assertEqual(gear.pick([a, b], 10), (b, "tie_lower_slot"))
        b["gain"] = 8.99
        self.assertEqual(gear.pick([a, b], 10), (a, "max"))
        a, b = {"who": "Owenfrost", "gain": -1.0, "cur": 5.0}, {"who": "Owenheal", "gain": -1.1, "cur": 1.0}
        self.assertEqual(gear.pick([a, b], 10), (b, "tie_lower_slot"))         # -1.1 is within 10 % of -1.0
        b["gain"] = -1.2
        self.assertEqual(gear.pick([a, b], 10), (a, "max"))

    def test_an_exact_edge_at_2_decimals_ties(self):
        """review-lootplus-code-20261209 item 5: the threshold is taken to 2 decimals as the gains are: every first
        gain within +-200 whose 10 % edge has 2 decimals ties with a gain exactly at the edge (5.9 / 5.31 and 3.3 /
        2.97 among them; a float threshold left 541 of them out), and one cent below the edge does not."""
        from decimal import Decimal
        a, b = {"who": "Owenfrost", "gain": 5.9, "cur": 5.0}, {"who": "Owenheal", "gain": 5.31, "cur": 1.0}
        self.assertEqual(gear.pick([a, b], 10), (b, "tie_lower_slot"))
        a["gain"], b["gain"] = 3.3, 2.97
        self.assertEqual(gear.pick([a, b], 10), (b, "tie_lower_slot"))
        n = 0
        for cents in list(range(-20000, 0)) + list(range(1, 20001)):
            g0 = Decimal(cents) / 100
            edge = g0 - abs(g0) * Decimal("0.1")
            if edge != edge.quantize(Decimal("0.01")):
                continue
            n += 1
            a, b = {"who": "Owenfrost", "gain": float(g0), "cur": 5.0}, {"who": "Owenheal", "gain": float(edge), "cur": 1.0}
            self.assertEqual(gear.pick([a, b], 10)[1], "tie_lower_slot", (g0, edge))
            b["gain"] = float(edge - Decimal("0.01"))
            self.assertEqual(gear.pick([a, b], 10)[1], "max", (g0, edge))
        self.assertEqual(n, 4000)

    def test_still_level_by_order(self):
        it = gloves(880003, "Int Gloves", ("intellect", 10))
        r = give(880003, items=it)
        self.assertEqual((r["to"], r["rule"]), ("Owenheal", "bop_gain:tie_order"))
        cands = [{"who": n, "gain": 1.0, "cur": 0.0} for n in reversed(gear.ORDER)]
        self.assertEqual([gear.pick(cands[:5 - i], 10)[0]["who"] for i in range(5)],
                         ["Owenheal", "Owenfrost", "Owenlight", "Owenblade", "Owentank"])

    def test_spare_uses_the_same_pick(self):
        it = gloves(880004, "Bare Gloves", armor=1)
        p = party(**{n: member(n, worn={"hands": 990101}) for n in ("Owenheal", "Owenfrost")})
        r = give(880004, p, items=it)                     # everyone loses: Blade -0.1, Light -0.15, Tank -0.4 ...
        c = rows(r)
        self.assertTrue(all(c[n]["gain"] <= 0 for n in c))
        self.assertEqual((r["to"], r["spare"], r["unsure"]), ("Owenblade", True, False))
        self.assertTrue(r["rule"].startswith("bop_spare"))

    def test_two_decimals_before_comparing(self):
        """5.5 item 3: gains and the slot scores now are taken to 2 decimals: 1.231 and 1.234 are both 1.23 (a tie,
        even at 0 %), 1.004 and 1.001 are both 1.0 now (then the order)."""
        a = {"who": "Owenfrost", "gain": 1.234, "cur": 5.0}
        b = {"who": "Owenheal", "gain": 1.231, "cur": 1.0}
        self.assertEqual(gear.pick([a, b], 0), (b, "tie_lower_slot"))
        a = {"who": "Owenfrost", "gain": 2.0, "cur": 1.001}
        b = {"who": "Owenlight", "gain": 2.0, "cur": 1.004}
        self.assertEqual(gear.pick([a, b], 0), (a, "tie_order"))
        self.assertEqual(gear.lower_slot([b, a])[0], a)
        a["gain"] = 2.004
        self.assertEqual(gear.pick([a, b], 0)[1], "tie_order")

    def test_three_or_more_tie_against_the_first(self):
        """5.5 item 4: everyone within 10 % of the FIRST gain is in the group (three here); the lowest score now
        among them, not the fourth's lower one."""
        cands = [{"who": "Owentank", "gain": 10.0, "cur": 5.0}, {"who": "Owenlight", "gain": 9.5, "cur": 4.0},
                 {"who": "Owenblade", "gain": 9.0, "cur": 3.0}, {"who": "Owenheal", "gain": 8.99, "cur": 0.0},
                 {"who": "Owenfrost", "gain": 5.0, "cur": 0.0}]
        self.assertEqual(gear.pick(cands, 10)[0]["who"], "Owenblade")
        self.assertEqual(gear.pick(cands, 10)[1], "tie_lower_slot")
        zero = [{"who": "Owentank", "gain": 0.0, "cur": 2.0}, {"who": "Owenlight", "gain": -0.01, "cur": 0.0}]
        self.assertEqual(gear.pick(zero, 10), (zero[0], "max"), "a first gain of 0: only 0 ties")


class Suffix(unittest.TestCase):
    """Review items 6 / 17: a random-suffix item is one whose loot name differs from the cache's base name."""

    def test_detect_by_name_difference_only(self):
        self.assertTrue(gear.is_random_suffix(ITEMS[14162], "Pagan Mitts of the Owl"))
        self.assertTrue(gear.is_random_suffix(ITEMS[5195], "Gold-flecked Gloves of the Bear"))
        self.assertFalse(gear.is_random_suffix(ITEMS[14162]))                        # no stats, but no other name
        self.assertFalse(gear.is_random_suffix(ITEMS[14162], "Pagan Mitts"))
        self.assertFalse(gear.is_random_suffix(ITEMS[1729], "Gunnysack of the Night Watch"))   # "of the" in the base
        self.assertFalse(gear.is_random_suffix(ITEMS[14162], ""))

    def test_boe_by_type(self):
        """5.5 item 7: cloth / leather / mail / shield by the type table; the types it lacks (a ring here) by the lowest
        score in that slot now, then the order, never by the suffix's name ("of the Monkey" is not Owenblade's)."""
        r = give(14162, name="Pagan Mitts of the Owl")                               # cloth
        self.assertEqual((r["to"], r["rule"], r["suffix"]), ("Owenheal", "boe_suffix_type", True))
        for name in ("Zircon Band of the Monkey", "Zircon Band of Spirit"):
            r = give(11967, name=name)                                               # ring: not in the table
            low = min((c for c in r["candidates"] if c["ok"]), key=lambda c: (c["cur"], gear.ORDER.index(c["who"])))
            self.assertEqual((r["to"], r["rule"]), (low["who"], "boe_suffix_lower_slot"), name)
        self.assertFalse(hasattr(gear, "SUFFIX_STAT") or hasattr(gear, "STAT_OWNER"))

    def test_boe_type_owner_not_a_candidate(self):
        """5.5 item 7: the table's member is no candidate (dead here): the lowest score in that slot now among the
        candidates, then the order."""
        r = give(14162, party(Owenheal=member("Owenheal", life="dead"),
                              Owenfrost=member("Owenfrost", worn={"hands": 990101})), name="Pagan Mitts of the Owl")
        self.assertEqual((r["to"], r["rule"]), ("Owenblade", "boe_suffix_lower_slot"))   # 0.12 now: the lowest left

    def test_bop_lowest_slot_then_order(self):
        it = made(**dict(ITEMS[14162], bind="on_pickup"))
        r = give(14162, items=it, name="Pagan Mitts of the Eagle")
        self.assertEqual((r["to"], r["rule"], r["unsure"]), ("Owenheal", "suffix_lower_slot", False))
        r = give(14162, party(Owenheal=member("Owenheal", worn={"hands": 990101})), items=it,
                 name="Pagan Mitts of the Eagle")
        self.assertEqual(r["to"], "Owenfrost")                                       # 0 now against Owenheal's 1

    def test_bop_only_one_can_use(self):
        it = made(**dict(ITEMS[15249], bind="on_pickup"))
        r = give(15249, items=it, name="Polished Zweihander of the Bear")            # two-hand sword: Owenlight alone
        self.assertEqual((r["to"], r["rule"], r["unsure"]), ("Owenlight", "suffix_lower_slot", False))

    def test_bop_ring_without_the_type_owner(self):
        it = made(**dict(ITEMS[11967], bind="on_pickup"))
        r = give(11967, party(Owenlight=member("Owenlight", life="dead")), items=it, name="Zircon Band of Strength")
        self.assertEqual((r["to"], r["unsure"]), ("Owenheal", False))               # Owentank's worse ring is 2.0


class Unsure(unittest.TestCase):
    """5.5 items 4 and 6 (msg_14ef9eec177f item 3): nobody can use it -> the most free slots, for_sale, not unsure (any
    slot, any binding); only data missing -> Owentank, unsure."""

    def test_nobody_can_use(self):
        it = made(id=880010, name="Plate Helm", **{"class": "armor"}, subclass_id=4, slot="head", quality_id=3,
                  stats=[{"stat": "strength", "value": 9}])
        r = give(880010, items=it)
        self.assertEqual((r["to"], r["rule"], r["unsure"], r["for_sale"], r["why"]),
                         ("Owenheal", "for_sale", False, True, "没人能用：给空格最多的人拿去卖"))
        self.assertTrue(r["irreversible"])
        self.assertFalse(hasattr(gear, "FOR_SALE_SLOTS"))

    def test_data_missing(self):
        p = {n: dict(member(n), skills=None) for n in SKILLS}
        r = give(5191, p)
        self.assertEqual((r["to"], r["rule"], r["unsure"], r["for_sale"], r["why"]),
                         ("Owentank", "unsure", True, False, "读不到数据"))

    def test_level_too_low_for_all(self):
        r = give(990210)
        self.assertEqual((r["to"], r["unsure"], r["for_sale"]), ("Owenheal", False, True))
        self.assertTrue(all("等级不够" in (c["why"] or "") or "armor" in (c["why"] or "") for c in r["candidates"]))

    def test_candidate_state(self):
        p = party(Owenheal=member("Owenheal", free=0))
        self.assertEqual(give(5201, p)["to"], "Owenfrost")
        p = party(Owenheal=member("Owenheal", life="dead"), Owenfrost=member("Owenfrost", eligible=False))
        r = give(5201, p)                                  # a two-hand staff nobody left can use: to sell
        self.assertEqual((r["to"], r["rule"], r["for_sale"], r["unsure"]), ("Owenlight", "for_sale", True, False))
        r = give(5201, {n: member(n, life="dead") for n in SKILLS})
        self.assertEqual((r["to"], r["for_sale"]), (None, True), "nobody can even take it: to people")


class Manual(unittest.TestCase):
    """Review item 7: quality or binding not known -> nobody, "待人工分配", treated as capped."""

    def test_unknown_item(self):
        r = give(424242, name="Mystery Blade")
        self.assertEqual((r["to"], r["rule"], r["irreversible"]), (None, "manual", True))
        self.assertEqual(r["why"], "品质或绑定读不到：待人工分配")

    def test_unknown_quality_or_binding(self):
        for drop in ("quality_id", "bind"):
            it = items_mod.with_reply(ITEMS, {k: v for k, v in ITEMS[5195].items()
                                              if k not in (drop, "quality" if drop == "quality_id" else drop)})
            r = give(5195, items=it)
            self.assertEqual((r["to"], r["rule"], r["irreversible"]), (None, "manual", True), drop)

    def test_capped_item(self):
        self.assertTrue(gear.capped_item(ITEMS[5201]))
        self.assertTrue(gear.capped_item(ITEMS[7230]))
        self.assertTrue(gear.capped_item(None))
        self.assertTrue(gear.capped_item({"quality_id": 2}))
        self.assertFalse(gear.capped_item(ITEMS[5195]))    # green bind on pickup
        self.assertFalse(gear.capped_item(ITEMS[13136] if 13136 in ITEMS else ITEMS[1951]))  # bind on equip

    def test_manual_entry(self):
        r = give(5201)
        self.assertEqual(gear.manual_entry(r, corpse="Defias Pirate"),
                         {"item": 5201, "name": "Emberstone Staff", "corpse": "Defias Pirate", "suggest": "Owenheal",
                          "why": config.IRREVERSIBLE_REASON})
        self.assertEqual(gear.manual_entry(give(424242))["suggest"], None)


class ForSale(unittest.TestCase):
    """msg_87c366e22745: not gear, and a two-hand weapon nobody can use, go to the most free slots (ties by order);
    the tank takes one only when he has the most."""

    def test_most_free(self):
        p = party(Owenheal=member("Owenheal", free=3), Owenblade=member("Owenblade", free=9))
        self.assertEqual(gear.most_free(p), "Owenblade")
        self.assertEqual(gear.most_free(party()), "Owenheal")                       # all 5: the order
        self.assertEqual(gear.most_free(party(Owentank=member("Owentank", free=6))), "Owentank")
        self.assertEqual(gear.most_free(party(Owenheal=member("Owenheal", free=None))), "Owenfrost")
        self.assertIsNone(gear.most_free({n: member(n, life="dead") for n in SKILLS}))

    def test_two_hand_nobody_can_use(self):
        p = party(Owenlight=member("Owenlight", skills={"Two-Handed Swords": 0}))
        r = give(15249, p)                                 # BoE two-hand sword, nobody trained: to sell
        self.assertEqual((r["to"], r["rule"], r["for_sale"], r["unsure"]), ("Owenheal", "for_sale", True, False))
        p["Owentank"] = member("Owentank", free=8)
        self.assertEqual(give(15249, p)["to"], "Owentank")
        r = give(3191)                                     # BoP two-hand axe: Owenlight never trained axes
        self.assertEqual((r["to"], r["for_sale"], r["unsure"]), ("Owenheal", True, False))

    def test_not_gear_and_unwanted_quest_items(self):
        p = party(Owenfrost=member("Owenfrost", free=7))
        r = give(4345, p)
        self.assertEqual((r["to"], r["rule"]), ("Owenfrost", "most_free"))
        r = give(3716, p, needs={})
        self.assertEqual((r["to"], r["rule"]), ("Owenfrost", "quest_most_free"))
        needs = {"Owenheal": {3716: [{"quest": 559, "have": 4, "need": 10}]},
                 "Owenblade": {3716: [{"quest": 559, "have": 2, "need": 10}]}}
        self.assertEqual(give(3716, p, needs=needs)["to"], "Owenblade")              # the lowest have / need

    def test_bind_none_min_gain_only_labels(self):
        """5.5 item 5: min_gain only says upgrade or spare; the receiver is the biggest gain either way."""
        r = give(990211)
        self.assertEqual((r["to"], r["rule"], r["spare"]), ("Owentank", "gain", False))   # 2 + 0.8 for the tank
        self.assertEqual(rows(r)["Owenlight"]["gain"], 1.9)
        r = give(990211, c=cfg(min_gain=3.0))
        self.assertEqual((r["to"], r["rule"], r["for_sale"], r["spare"]), ("Owentank", "spare", False, True))

    def test_not_bop_ties_at_10_pct(self):
        """5.5 item 5: bound on equip / not bound use the same tie group (10 % of the first gain, lower slot score)."""
        it = gloves(880021, "Tie Gloves", ("intellect", 9), ("spirit", 3), bind="on_equip")
        r = give(880021, party(Owenheal=member("Owenheal", worn={"hands": 990101})), items=it)
        c = rows(r)
        self.assertEqual((c["Owenheal"]["gain"], c["Owenfrost"]["gain"]), (10.7, 10.2))
        self.assertEqual((r["to"], r["rule"]), ("Owenfrost", "boe_gain:tie_lower_slot"))   # 0 now against 1

    def test_off_hand_weapon_goes_to_the_rogue(self):
        r = give(990209)
        self.assertEqual((r["to"], r["unsure"], r["for_sale"]), ("Owenheal", False, True))  # nobody trained swords for it
        p = party(Owenblade=member("Owenblade", skills={"Swords": 5}))
        r = give(990209, p)
        self.assertEqual((r["to"], r["rule"]), ("Owenblade", "bop_gain"))
        self.assertEqual(rows(r)["Owentank"]["why"], "坦克不拿只能副手的武器")


class IrreversibleCap(unittest.TestCase):
    """Supervisor msg_3df0b54b540b: a bind-on-pickup rare+ assignment (or one of unknown quality / binding) is flagged
    and runs dryrun under a live config; green and bind-on-equip ones are not flagged."""

    def test_flag_and_level(self):
        live, _ = config.parse({"mode": "live", "parts": {"gear": "live"}})
        for iid in (5201, 5191, 7230, 5195, 1951, 424242):
            r = give(iid)
            info = ITEMS.get(iid)
            want = info is None or (info["bind"] == "on_pickup" and info["quality_id"] >= 3)
            self.assertEqual(r["irreversible"], want, iid)
            self.assertEqual(config.assign_level(live, r), ("dryrun", config.IRREVERSIBLE_REASON) if want
                             else ("live", None), iid)


if __name__ == "__main__":
    unittest.main()
