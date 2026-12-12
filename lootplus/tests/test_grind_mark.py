"""grind's pull mark (data/grind/pull.json): the main walking to the mob grind gave him is not someone else moving
him, so loot+ does not yield for it (wow commander 2026-12-12)."""
import json
import tempfile
import types
import unittest
from pathlib import Path

from lootplus.runner import Looter


def looter(root):
    lp = Looter.__new__(Looter)          # only _since / _grind_pulls are used: no full set-up
    lp.root = Path(root)
    lp.live = types.SimpleNamespace(sent_t={}, mono=lambda: 0.0)
    return lp


class Mark(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data" / "grind").mkdir(parents=True)
        self.mark = self.root / "data" / "grind" / "pull.json"

    def test_no_mark(self):
        self.assertFalse(looter(self.root)._since("Owentank", 1000.0))

    def test_within_the_mark(self):
        self.mark.write_text(json.dumps({"member": "Owentank", "t": 1000.0, "until": 1020.0}))
        lp = looter(self.root)
        self.assertTrue(lp._since("Owentank", 1010.0))
        self.assertFalse(lp._since("Owentank", 1021.0))
        self.assertFalse(lp._since("Owentank", 990.0))
        self.assertTrue(lp._since("Owenlight", 1010.0))      # a companion walking into grind's fight
        self.assertTrue(lp._since("Owenblade", 1019.0))
        self.assertFalse(lp._since("Owenlight", 1021.0))
        self.assertFalse(lp._since("Somebody", 1010.0))       # not one of the five

    def test_a_mark_by_no_member(self):
        self.mark.write_text(json.dumps({"member": "Stranger", "t": 1000.0, "until": 1020.0}))
        self.assertFalse(looter(self.root)._since("Owenlight", 1010.0))

    def test_a_broken_mark(self):
        for bad in ("{", "[1]", json.dumps({"member": "Owentank", "t": "x", "until": 2})):
            self.mark.write_text(bad)
            self.assertFalse(looter(self.root)._since("Owentank", 1.5))


if __name__ == "__main__":
    unittest.main()
