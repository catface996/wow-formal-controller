"""lootplus.lootmethod: who needs a quest item; the loot method set as the leader (fake game)."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from lootplus import lootmethod as L

ITEMS = {"members": {
    "Owentank": {"quests": {"collect": [{"quest": 1439, "title": "Search for Tyranis", "item": 6767,
                                         "name": "Tyranis' Pendant", "have": 1, "need": 1, "done": True}]}},
    "Owenheal": {"quests": {"collect": [{"quest": 1439, "title": "Search for Tyranis", "item": 6767,
                                         "name": "Tyranis' Pendant", "have": 0, "need": 1, "done": False},
                                        {"quest": 691, "item": 4503, "name": "Witherbark Tusk", "have": 3,
                                         "need": 10, "done": False}]}},
    "Owenfrost": {"quests": {"collect": [{"quest": 691, "item": 4503, "name": "Witherbark Tusk", "have": 1,
                                          "need": 10, "done": False}]}}}}


class FakeGame:
    def __init__(self, leader="Owentank"):
        self.calls, self.leader, self.method = [], leader, "group"

    def party(self, member=None):
        return {"leader": self.leader, "loot_method": self.method}

    def set_method(self, method, threshold=None):
        self.calls.append((method, threshold))
        self.method = method
        return self.leader, f"OK loot method set to {method}"


class Needs(unittest.TestCase):
    def test_open_ones_lowest_first(self):
        self.assertEqual([(r["member"], r["item"]) for r in L.needs(ITEMS)],
                         [("Owenheal", 6767), ("Owenfrost", 4503), ("Owenheal", 4503)])
        self.assertEqual([r["member"] for r in L.needs(ITEMS, 6767)], ["Owenheal"], "Owentank has it (done)")
        self.assertEqual(L.needs({}, 1), [])


class Cli(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data").mkdir()
        (self.root / "data" / "party_items.json").write_text(json.dumps(ITEMS))

    def test_set_and_show(self):
        g, out = FakeGame(), io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(L.main(["--set", "free_for_all", "--item", "6767"], game=g, root=self.root), 0)
        self.assertEqual(g.calls, [("free_for_all", None)])
        text = out.getvalue()
        self.assertIn("Owentank: OK loot method set to free_for_all", text)
        self.assertIn("loot method free_for_all", text)
        self.assertIn("Owenheal: Tyranis' Pendant (6767) 0/1", text)
        self.assertNotIn("Owentank: Tyranis", text)

    def test_the_leader_must_be_one_of_the_five(self):
        class Cfg:
            pass
        g = L.Game(cfg={"members": {"Owentank": {"server": "x"}}, "mcp_config": None},
                   client=lambda m: type("C", (), {"call": lambda self, t, **a: {"leader": "Stranger"}})())
        with self.assertRaises(RuntimeError):
            g.set_method("free_for_all")


if __name__ == "__main__":
    unittest.main()
