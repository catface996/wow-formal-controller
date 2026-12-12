"""lootplus/config.local.json (git-ignored) layered over config.json: the shipped file stays dryrun, the machine's
own overlay turns live on (wow commander 2026-12-12)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lootplus import config


class Overlay(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.base, self.local = d / "config.json", d / "config.local.json"
        self.base.write_text(json.dumps({"mode": "dryrun", "auto": False, "parts": {"loot": "live", "gear": "dryrun"}}))
        p1 = mock.patch.object(config, "CONFIG", self.base)
        p2 = mock.patch.object(config, "LOCAL_CONFIG", self.local)
        p1.start(), p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def test_no_overlay(self):
        c, bad = config.read(self.base)
        self.assertEqual((c["mode"], c["auto"], bad), ("dryrun", False, []))

    def test_overlay_wins_and_merges_nested(self):
        self.local.write_text(json.dumps({"mode": "live", "auto": True, "parts": {"gear": "off"}}))
        c, _ = config.read(self.base)
        self.assertEqual((c["mode"], c["auto"]), ("live", True))
        self.assertEqual(c["parts"]["loot"], "live")      # kept from the shipped file
        self.assertEqual(c["parts"]["gear"], "off")

    def test_a_broken_overlay_keeps_the_last_good_values(self):
        self.local.write_text("{half")
        c, bad = config.read(self.base)
        self.assertIsNone(c)
        self.assertIn("config.local.json", bad[0])
        self.local.write_text("[1]")
        self.assertIsNone(config.read(self.base)[0])

    def test_another_path_has_no_overlay(self):
        self.local.write_text(json.dumps({"mode": "live"}))
        other = self.base.with_name("other.json")
        other.write_text(json.dumps({"mode": "off"}))
        self.assertEqual(config.read(other)[0]["mode"], "off")
        self.assertEqual(config.source_paths(other), (other,))
        self.assertEqual(config.source_paths(self.base), (self.base, self.local))


if __name__ == "__main__":
    unittest.main()
