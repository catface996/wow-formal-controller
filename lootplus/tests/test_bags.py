"""lootplus.bags: free slots and the slots a loot needs (design 5.3), the kinds worth a second looter (kept_kind,
5.2), a sweep of every item in the orca cache, and that the clearing is gone (loot+ never destroys an item: the
user's decision, Supervisor msg_6391c15f140f; rule wow:team:owen-five:rule:loot-never-destroy:v1).
python -m unittest discover -s lootplus/tests -t ."""
import unittest

from lootplus import bags, items as items_mod
from lootplus.tests.support import ITEMS, ORCA_CACHE, T0, cfg, inventory, stack

CFG = cfg()


class FreeSlots(unittest.TestCase):
    def test_free_minus_new_ids(self):
        b = {"free": 5, "total": 54, "age_s": 20}
        self.assertEqual(bags.free_slots(b), 5)
        self.assertEqual(bags.free_slots(b, gained_ids=[730, 730, 3716]), 3)          # two new ids
        self.assertEqual(bags.free_slots(b, gained_ids=[730, 3716], had_ids=[730]), 4)  # he had 730 already

    def test_stale_or_missing_is_unknown(self):
        self.assertIsNone(bags.free_slots({"free": 5, "age_s": 301}, max_age_s=300))
        self.assertEqual(bags.free_slots({"free": 5, "age_s": 300}, max_age_s=300), 5)
        self.assertIsNone(bags.free_slots(None))
        self.assertIsNone(bags.free_slots({"free": None}))

    def test_need_free(self):
        self.assertEqual(bags.need_free("first", CFG), 2)
        self.assertEqual(bags.need_free("own", CFG), 1)
        self.assertEqual(bags.need_free("own", CFG, partial=True), 0)
        self.assertEqual(bags.need_free("master", CFG), 2)
        self.assertEqual(bags.need_free("receiver", CFG), 1)
        self.assertEqual(bags.need_free("first", cfg(min_free=3)), 3)

    def test_partial_stack(self):
        inv = inventory(stack(3716, count=4), stack(730, slot=1, count=10))
        self.assertTrue(bags.partial_stack(inv, [3716], ITEMS))          # 4 of 20
        self.assertFalse(bags.partial_stack(inv, [730], ITEMS))          # 10 of 10: full
        self.assertFalse(bags.partial_stack(inv, [3716, 2251], ITEMS))   # no stack of 2251
        self.assertFalse(bags.partial_stack(inv, [], ITEMS))
        self.assertFalse(bags.partial_stack(None, [3716], ITEMS))

    def test_raw_inventory_reply(self):
        raw = {"ok": True, "t": T0, "result": {"containers": [
            {"container": "backpack", "free": 1, "size": 16, "items": [{"count": 3, "id": 878, "quality": 0, "slot": 2}]},
            {"container": "bag1", "free": 2, "id": 5573, "size": 8, "items": []}]}}
        inv = bags.inventory_of(raw)
        self.assertEqual((inv["free"], inv["t"]), (3, T0))
        self.assertEqual(inv["bags"], {"bag1": {"id": 5573, "size": 8}})
        self.assertEqual(inv["items"][0]["container"], "backpack")
        self.assertTrue(bags.partial_stack(raw, [878], items_mod.with_reply(ITEMS, dict(ITEMS[878], stackable=10))))


class KeptKind(unittest.TestCase):
    """5.2 / 5.3: what the first looter left (or what did not fit) is worth someone else's walk when it is of a kind
    the old forbidden list kept; gray items and plain materials are not. By item id and the cache's fields only."""

    def test_each_kind(self):
        for iid, rule in ((990007, "N1"), (7230, "N1"), (3716, "N2"), (990001, "N2"), (9308, "N2"), (422, "N3"),
                          (858, "N3"), (2589, "N4"), (4306, "N4"), (818, "N5"), (774, "N5"), (4345, "N6"),
                          (6948, "N7"), (4632, "N7"), (5060, "N7"), (424242, "N10"), (1951, "N11"), (1304, "N11"),
                          (5573, "N12"), (4496, "N12")):
            self.assertEqual(bags.kept_kind(iid, ITEMS), rule, iid)

    def test_quest_objectives(self):
        self.assertIsNone(bags.kept_kind(2251, ITEMS))
        self.assertEqual(bags.kept_kind(2251, ITEMS, quest_ids={2251}), "N8")
        self.assertEqual(bags.kept_kind(2251, ITEMS, quest_ids=None), "N8")      # a quest log not known: kept

    def test_gray_and_materials_are_not(self):
        for iid in (878, 990008, 990012, 1015, 2251, 6889):
            self.assertIsNone(bags.kept_kind(iid, ITEMS), iid)

    def test_hearthstone_by_id_even_unbound_and_no_price(self):
        self.assertEqual(bags.kept_kind(6948, items_mod.with_reply(ITEMS, dict(ITEMS[6948], bind="none"))), "N7")
        nop = items_mod.with_reply(ITEMS, {k: v for k, v in ITEMS[878].items() if k != "sell_price"})
        self.assertEqual(bags.kept_kind(878, nop), "N10")
        bad = items_mod.with_reply(ITEMS, {"id": 424243, "ok": True, "quality_id": 0, "sell_price": 1})
        bad[424243]["ok"] = False                                 # its item_info failed: not known, kept
        self.assertEqual(bags.kept_kind(424243, bad), "N10")


SWEEP_KEEP = ("quest", "consumable", "recipe")


def sweep(test, cache):
    """Every item of the cache: rare+, quest, consumables, cloth, gems and recipes are always kept kinds."""
    for iid, info in cache.items():
        q = items_mod.quality_of(info, 0)
        if (q >= 3 or info.get("class") in SWEEP_KEEP or info.get("bind") == "quest" or iid in bags.CLOTH_IDS
                or iid in bags.GEM_IDS or (info.get("class") == "trade_goods" and q >= 2)):
            test.assertIsNotNone(bags.kept_kind(iid, cache), (iid, info.get("name")))


class Sweep(unittest.TestCase):
    def test_fixture_items(self):
        sweep(self, ITEMS)

    @unittest.skipUnless(ORCA_CACHE.exists(), "orca item_info_cache.json not here")
    def test_every_orca_item(self):
        cache = items_mod.load_orca(ORCA_CACHE)
        self.assertGreater(len(cache), 200)
        sweep(self, cache)


class NoClearing(unittest.TestCase):
    """Supervisor msg_6391c15f140f: the clearing is gone from bags (its plan, tiers, caps, re-check, destroy
    arguments and package tables), not only switched off."""

    def test_nothing_of_the_clearing_is_left(self):
        for name in ("clear_plan", "destroy_args", "recheck", "check_destroy_reply", "allow_rule", "tier_of",
                     "purpose_of", "fresh_for_review", "freed", "MATERIALS", "BAG_SIZES", "PURPOSES", "KIND_LABEL"):
            self.assertFalse(hasattr(bags, name), name)
        here = bags.__file__.replace("bags.py", "")
        for f in ("materials.json", "bag_sizes.json"):
            with self.assertRaises(OSError):
                open(here + f, encoding="utf-8").close()


if __name__ == "__main__":
    unittest.main()
