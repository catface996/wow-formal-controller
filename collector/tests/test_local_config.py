"""collector/config.local.json (git-ignored) over config.json (wow commander 2026-12-12): this machine's server
names, mcp_config and exclusive_with live there; the shipped config.json keeps the Windows values."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collector import config

BASE = {"poll_s": 1, "quests_s": 60, "members": {"Owentank": {"server": "wow_owenzb", "id": "2136"},
                                                 "Owenheal": {"server": "wow_owenzc", "id": "2137"}},
        "mcp_config": "~/.kiro/settings/mcp.json", "exclusive_with": ["C:/x.pid"]}


class Overlay(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.base, self.local = d / "config.json", d / "config.local.json"
        self.base.write_text(json.dumps(BASE))
        for name, val in (("CONFIG", self.base), ("LOCAL_CONFIG", self.local)):
            p = mock.patch.object(config, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_no_overlay(self):
        c = config.load(self.base)
        self.assertEqual((c["members"]["Owentank"]["server"], c["exclusive_with"]), ("wow_owenzb", ["C:/x.pid"]))

    def test_overlay(self):
        self.local.write_text(json.dumps({"members": {"Owentank": {"server": "wow-owenzb"}},
                                          "mcp_config": "/m.json", "exclusive_with": []}))
        c = config.load(self.base)
        self.assertEqual(c["members"]["Owentank"], {"server": "wow-owenzb", "id": "2136"})   # id kept
        self.assertEqual(c["members"]["Owenheal"]["server"], "wow_owenzc")
        self.assertEqual((c["mcp_config"], c["exclusive_with"], c["quests_s"]), ("/m.json", [], 60))

    def test_a_bad_overlay_raises(self):
        self.local.write_text("[1]")
        with self.assertRaises(ValueError):
            config.load(self.base)
        self.local.write_text("{bad")
        with self.assertRaises(ValueError):
            config.read_raw(self.base)

    def test_another_path_has_no_overlay(self):
        self.local.write_text(json.dumps({"mcp_config": "/m.json"}))
        other = self.base.with_name("other.json")
        other.write_text(json.dumps(BASE))
        self.assertEqual(config.load(other)["mcp_config"], "~/.kiro/settings/mcp.json")
        self.assertEqual(config.source_paths(self.base), (self.base, self.local))


if __name__ == "__main__":
    unittest.main()
