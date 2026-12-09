"""lootplus.items: the orca cache import and lookups. python -m unittest discover -s lootplus/tests -t ."""
import tempfile
import unittest
from pathlib import Path

from lootplus import items
from lootplus.tests.support import FIX, ITEMS


class OrcaImport(unittest.TestCase):
    def test_fixture_is_by_int_id_without_viewer_fields(self):
        self.assertIn(7230, ITEMS)
        self.assertTrue(all(isinstance(k, int) for k in ITEMS))
        self.assertNotIn("usable_by_you", ITEMS[7230])
        self.assertEqual(ITEMS[7230]["name"], "Smite's Mighty Hammer")

    def test_first_good_reply_per_id(self):
        raw = {"a:5": {"id": 5, "ok": False, "name": "bad"}, "b:5": {"id": 5, "ok": True, "name": "good"},
               "c:5": {"id": 5, "ok": True, "name": "later"}, "d:x": "not a reply", "e:0": {"id": 0}}
        got = items.from_orca(raw)
        self.assertEqual(list(got), [5])
        self.assertEqual(got[5]["name"], "good")

    def test_load_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(items.load_orca(Path(d) / "none.json"), {})
            p = Path(d) / "bad.json"
            p.write_text("[", encoding="utf-8")
            self.assertEqual(items.load_orca(p), {})
        self.assertTrue(items.load_orca(FIX / "item_info_cache.json"))

    def test_lookup_and_reply(self):
        self.assertIs(items.info_of(ITEMS, "7230"), ITEMS[7230])
        self.assertIsNone(items.info_of(ITEMS, "nope"))
        self.assertIsNone(items.info_of(ITEMS, 424242))
        new = items.with_reply(ITEMS, {"ok": True, "result": {"id": 424242, "name": "New", "usable_by_you": True}})
        self.assertNotIn(424242, ITEMS)
        self.assertEqual(new[424242], {"id": 424242, "name": "New"})
        self.assertEqual(items.with_reply(ITEMS, {"ok": False, "id": 1}), ITEMS)

    def test_quality_and_price(self):
        self.assertEqual(items.quality_of(ITEMS[7230]), 3)
        self.assertEqual(items.quality_of({"quality": "uncommon"}), 2)
        self.assertEqual(items.quality_of({"quality": 0}), 0)
        self.assertIsNone(items.quality_of(None))
        self.assertEqual(items.quality_of({}, 1), 1)
        self.assertEqual(items.sell_price(ITEMS[3182]), 387)
        self.assertIsNone(items.sell_price({"sell_price": True}))
        self.assertIsNone(items.sell_price(None))


if __name__ == "__main__":
    unittest.main()
