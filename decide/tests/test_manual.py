"""The operator's manual hold (decide/manual.py; wow commander 2026-12-12 msg_35ffffe5fa6c): no move / follow from
the guard while it lasts, its follow stopped once, casts go on."""
import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from decide import manual
from decide.execute import Executor
from decide.tests.test_decide import FakeGame


class Hold(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.game = FakeGame()
        self.ex = Executor("x", client_factory=self.game.client, clock=time.time)
        self.ex.load_spellbook()
        self.ex.manual_path = manual.path_of("Owenheal", self.root)

    def tools(self):
        return [c[0] for c in self.game.acts()]

    def test_no_hold_as_before(self):
        self.assertTrue(self.ex.execute({"do": "follow", "target": "2136"})["ok"])
        self.assertEqual(self.tools(), ["follow"])

    def test_held_move_and_follow_are_not_sent_and_the_follow_stops_once(self):
        manual.hold("Owenheal", 5, root=self.root)
        r = self.ex.execute({"do": "follow", "target": "2136"})
        self.assertEqual((r["ok"], r["why"], r["stop_follow"]), (False, "manual", "ok"))
        r = self.ex.execute({"do": "move", "x": 1, "y": 2, "z": 3})
        self.assertEqual((r["ok"], r["why"]), (False, "manual"))
        self.assertNotIn("stop_follow", r, "once a hold")
        self.assertEqual(self.tools(), ["stop_follow"])
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})["ok"], "casts go on")
        self.assertTrue(self.ex.execute({"do": "attack", "target": "9"})["ok"])

    def test_over_or_cleared_or_bad(self):
        manual.hold("Owenheal", 5, now=time.time() - 400, root=self.root)      # ended 100 s ago
        self.assertTrue(self.ex.execute({"do": "follow", "target": "2136"})["ok"])
        manual.hold("Owenheal", 5, root=self.root)
        manual.clear("Owenheal", root=self.root)
        self.assertTrue(self.ex.execute({"do": "follow", "target": "2136"})["ok"])
        manual.path_of("Owenheal", self.root).write_text("{bad")
        self.assertTrue(self.ex.execute({"do": "follow", "target": "2136"})["ok"])

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(manual.main(["Owenheal", "Owenfrost", "--minutes", "5"], root=self.root, now=1000.0), 0)
        self.assertIn("held: Owenheal, Owenfrost", out.getvalue())
        self.assertEqual(json.loads(manual.path_of("Owenfrost", self.root).read_text())["until"], 1300.0)
        self.assertEqual(manual.show(now=1100.0, root=self.root), {"Owenheal": 200, "Owenfrost": 200})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(manual.main(["all", "--clear"], root=self.root), 0)
            self.assertEqual(manual.main(["Nobody", "--minutes", "1"], root=self.root), 2)
            self.assertEqual(manual.main(["Owenheal", "--minutes", "90"], root=self.root), 2)
        self.assertEqual(manual.show(root=self.root), {})


if __name__ == "__main__":
    unittest.main()
