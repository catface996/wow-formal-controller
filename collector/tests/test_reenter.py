"""collector.reenter: enter_world only for those out of the world, a forced retreat when a fight is on, the loot
method back to free_for_all; nothing forbidden is ever called (fake game)."""
import json
import tempfile
import unittest
from pathlib import Path

from collector import reenter as R


class Fake:
    def __init__(self, out=(), fight=(), chars=None):
        self.calls, self.out, self.fight, self.chars = [], set(out), set(fight), chars or {}

    def client(self, member):
        game = self

        class C:
            def call(self, tool, **a):
                game.calls.append((member, tool, a))
                if tool == "status":
                    if member in game.out:
                        raise RuntimeError("status: not in world")
                    return {"combat": member in game.fight}
                if tool == "list_characters":
                    return {"characters": [{"name": n} for n in game.chars.get(member, [member])]}
                if tool == "enter_world":
                    game.out.discard(member)
                    return f"entered world as {a['character']}"
                return "OK"
        return C()


class Loot:
    def __init__(self):
        self.set = []

    def set_method(self, m):
        self.set.append(m)
        return "Owentank", f"OK loot method set to {m}"


CFG = {"members": {n: {"server": n} for n in ("Owentank", "Owenheal", "Owenblade")}, "mcp_config": None}


def make(fake, now=1000.0):
    d = Path(tempfile.mkdtemp())
    return R.Reenter(cfg=CFG, client=fake.client, clock=lambda: now, sleep=lambda s: None, log=lambda m: None,
                     force_path=d / "retreat_force.json"), d / "retreat_force.json"


class Run(unittest.TestCase):
    def test_enters_the_ones_out_forces_a_retreat_and_sets_the_loot_method(self):
        fake, loot = Fake(out={"Owentank", "Owenheal"}, fight={"Owenheal"}), Loot()
        r, force = make(fake)
        res, hot, lm = r.run(list(CFG["members"]), force_s=60, loot=loot)
        self.assertEqual(res, {"Owentank": "entered", "Owenheal": "entered", "Owenblade": "in world"})
        self.assertEqual(hot, ["Owenheal"])
        self.assertEqual(json.loads(force.read_text())["until"], 1060.0)
        self.assertEqual(loot.set, ["free_for_all"])
        self.assertIn("free_for_all", lm)
        entered = [c for c in fake.calls if c[1] == "enter_world"]
        self.assertEqual([(c[0], c[2]["character"]) for c in entered], [("Owentank", "Owentank"), ("Owenheal", "Owenheal")])
        self.assertFalse([c for c in fake.calls if c[1] in R.FORBIDDEN])

    def test_no_fight_no_force_and_a_wrong_account_is_left_alone(self):
        fake = Fake(out={"Owenblade"}, chars={"Owenblade": ["Someone"]})
        r, force = make(fake)
        res, hot, _ = r.run(list(CFG["members"]), loot=Loot())
        self.assertIn("not on its account", res["Owenblade"])
        self.assertEqual(hot, [])
        self.assertFalse(force.exists())
        self.assertFalse([c for c in fake.calls if c[1] == "enter_world"])

    def test_dry_run_and_the_forbidden_tools(self):
        fake = Fake(out={"Owentank"})
        r, _ = make(fake)
        res, _, _ = r.run(["Owentank"], dry=True)
        self.assertEqual(res, {"Owentank": "would enter"})
        self.assertFalse([c for c in fake.calls if c[1] == "enter_world"])
        for t in R.FORBIDDEN:
            with self.assertRaises(RuntimeError):
                r.call("Owentank", t)


if __name__ == "__main__":
    unittest.main()
