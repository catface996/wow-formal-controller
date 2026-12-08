"""collector/drinks.py: the drinks of an inventory reply (counts for the mage's rest, ids and stacks for the water
hand-off, 2026-12-08). Run from the project root: python -m unittest discover -s collector/tests -t ."""
import unittest

from collector import drinks


class Stacks(unittest.TestCase):
    def test_each_drink_its_template_id_and_stacks_in_bag_order(self):
        reply = {"items": [{"name": "Conjured Purified Water", "count": 8, "id": 2136, "container": "backpack", "slot": 3},
                           {"name": "Hearthstone", "count": 1, "id": 6948},
                           {"name": "Conjured Purified Water", "count": 4, "id": 2136, "container": "bag1", "slot": 0},
                           {"name": "Melon Juice", "id": 1205}]}
        self.assertEqual(drinks.stacks(reply), {"Conjured Purified Water": {"id": 2136, "stacks": [8, 4]},
                                                "Melon Juice": {"id": 1205, "stacks": [1]}},
                         "no count = one; not a drink: left out")
        self.assertEqual(drinks.counts(reply), {"Conjured Purified Water": 12, "Melon Juice": 1}, "the counts unchanged")

    def test_an_id_that_is_not_a_positive_number_is_not_kept(self):
        reply = {"items": [{"name": "Conjured Water", "count": 2, "id": "2136"},
                           {"name": "Conjured Water", "count": 3, "id": True},
                           {"name": "Conjured Water", "count": 1, "id": 5350}]}
        self.assertEqual(drinks.stacks(reply), {"Conjured Water": {"id": 5350, "stacks": [2, 3, 1]}},
                         "the first usable id of a name")
        self.assertEqual(drinks.stacks({"items": [{"name": "Conjured Water", "count": 2}]}),
                         {"Conjured Water": {"id": None, "stacks": [2]}}, "no id given: None (nothing to offer by)")

    def test_no_item_list_knows_nothing(self):
        for reply in (None, {"slots_free": 3}, {"items": "x"}, "ERR"):
            self.assertIsNone(drinks.stacks(reply), reply)
        self.assertEqual(drinks.stacks({"items": []}), {})


if __name__ == "__main__":
    unittest.main()
