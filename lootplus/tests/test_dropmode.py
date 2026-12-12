"""lootplus.dropmode: one per member or one per corpse, from loot+'s drop table and log (wow commander 2026-12-12)."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from lootplus import dropmode


def start(cid, entry, name, can):
    return {"loot": "start", "corpses": [{"id": cid, "entry": entry, "name": name, "can": can}]}


def corpse(cid, who, *items, dry=False):
    r = {"loot": "corpse", "id": cid, "who": who, "ok": True, "items": [{"id": i, "name": f"Item{i}"} for i in items]}
    if dry:
        r["dry_run"] = True
    return r


class Mode(unittest.TestCase):
    def test_round_robin_kind_is_single(self):
        lines = [start(f"c{i}", 4397, "Mudrock Spikeshell", [n]) for i, n in enumerate("ABC")]
        lines.append(corpse("c2", "C", 5883))
        m = dropmode.mode(5883, {}, dropmode.scan(lines))
        self.assertEqual(m["mode"], "single")
        self.assertIn("Mudrock Spikeshell 的 3 具尸体每具最多一人能拾", m["why"])
        self.assertEqual(m["kinds"], [{"entry": 4397, "name": "Mudrock Spikeshell", "corpses": 3, "max_can": 1}])

    def test_items_left_for_the_one_whose_turn_it_is_are_single(self):
        five = ["Owenblade", "Owenfrost", "Owenheal", "Owenlight", "Owentank"]
        lines = [start("c1", 2555, "Witherbark Witch Doctor", five),
                 dict(corpse("c1", "Owenlight"), remaining=[{"id": 4522, "name": "Witherbark Medicine Pouch",
                                                             "reason": "round_robin"}]),
                 corpse("c1", "Owentank", 4522)]
        seen = dropmode.scan(lines)
        m = dropmode.mode(4522, {}, seen)
        self.assertEqual(m["mode"], "single")
        self.assertIn("只有 Owentank 拿到", m["why"])
        self.assertTrue(dropmode.round_robin(dict(seen, cans=[1, 1, 1])))
        lines.append(corpse("c1", "Owenheal", 4522))         # two got one from it after all: per member
        self.assertEqual(dropmode.mode(4522, {}, dropmode.scan(lines))["mode"], "per_person")

    def test_two_members_from_one_corpse_is_per_person(self):
        lines = [start("c1", 3, "Murloc", ["A", "B"]), corpse("c1", "A", 730), corpse("c1", "B", 730)]
        self.assertEqual(dropmode.mode(730, {}, dropmode.scan(lines))["mode"], "per_person")

    def test_the_drop_table_first(self):
        seen = dropmode.scan([])
        self.assertEqual(dropmode.mode(730, {"3": {"730": {"per_person": True}}}, seen)["mode"], "per_person")
        drops = {"3": {"730": {"per_person": False}, "_learn": {"misses": 3}}}
        self.assertEqual(dropmode.mode(730, drops, seen)["mode"], "single")

    def test_unknown(self):
        lines = [start("c1", 9, "Raptor", ["A", "B"]), corpse("c1", "A", 1)]
        m = dropmode.mode(1, {}, dropmode.scan(lines))
        self.assertEqual((m["mode"], m["round_robin"]), ("unknown", False))
        self.assertEqual(dropmode.mode(2, {}, dropmode.scan(lines))["why"], "没见过它掉")
        rr = [start(f"c{i}", 9, "Raptor", ["A"]) for i in range(3)]
        m = dropmode.mode(2, {}, dropmode.scan(rr))
        self.assertTrue(m["round_robin"])
        self.assertIn("大概率一只怪一份", m["why"])

    def test_dry_runs_and_repeats_do_not_count(self):
        lines = [start("c1", 3, "Murloc", ["A", "B"]), start("c1", 3, "Murloc", ["A"]),
                 corpse("c1", "A", 730), corpse("c1", "B", 730, dry=True)]
        seen = dropmode.scan(lines)
        self.assertEqual(seen["kinds"][3]["corpses"], 1)
        self.assertEqual(dropmode.mode(730, {}, seen)["mode"], "unknown")


class Report(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data" / "lootplus").mkdir(parents=True)
        (self.root / "logs").mkdir()
        (self.root / "data" / "lootplus" / "drops.json").write_text(json.dumps({"4397": {"5883": {"per_person": False}}}))
        q = {"collect": [{"quest": 1204, "title": "Mudrock Soup and Bugs", "item": 5883,
                          "name": "Forked Mudrock Tongue", "have": 1, "need": 8, "done": False}]}
        party = {"members": {"Owenblade": {"quests": q}, "Owentank": {"quests": {"collect": []}}}}
        (self.root / "data" / "party_items.json").write_text(json.dumps(party))
        lines = [start(f"c{i}", 4397, "Mudrock Spikeshell", [n]) for i, n in enumerate(["Owentank", "Owenheal",
                                                                                       "Owenblade"])]
        lines.append(corpse("c2", "Owenblade", 5883))
        (self.root / "logs" / "lootplus.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")

    def test_open_objectives(self):
        rows = dropmode.report(self.root)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["item"], r["name"], r["mode"], r["need"]), (5883, "Forked Mudrock Tongue", "single",
                                                                         ["Owenblade"]))
        self.assertEqual(r["quests"], {1204: "Mudrock Soup and Bugs"})

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(dropmode.main(["--item", "5883"], root=self.root), 0)
        self.assertIn("5883 Forked Mudrock Tongue：一只怪一份", out.getvalue())
        self.assertIn("需要 1 人", out.getvalue())

    def test_nothing_there(self):
        empty = Path(tempfile.mkdtemp())
        self.assertEqual(dropmode.report(empty), [])


if __name__ == "__main__":
    unittest.main()
