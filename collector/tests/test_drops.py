"""collector.drops (wow commander 2026-12-13 msg_ca18b11a0fe1): who drops an item, from Wowhead pages (offline here:
fixture pages, no fetch). Run from the project root: python -m unittest discover -s collector/tests -t ."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from collector import drops, quests


def item_page(name, rows):
    return (f"<title>{name} - Item - Classic World of Warcraft</title>\n<script>new Listview({{\n template: 'npc',\n"
            f" id: 'dropped-by',\n name: WH.TERMS.droppedby,\n data: {json.dumps(rows)},\n}});</script>")


def npc_page(name, area, pts):
    return (f"<title>{name} - NPC - Classic</title> Level: 33 - 34 "
            f"<script>var g_mapperData = {json.dumps({str(area): [{'count': len(pts), 'coords': pts}]})};</script>")


ROWS = [
    {"classification": 0, "id": 587, "location": [33], "minlevel": 33, "maxlevel": 34, "name": "Bloodscalp Warrior",
     "count": 513, "outof": 55952},
    {"classification": 4, "id": 14487, "location": [33], "minlevel": 37, "maxlevel": 37, "name": "Gluggle",
     "count": 1, "outof": 2},
    {"classification": 0, "id": 937, "location": [33], "minlevel": 32, "maxlevel": 33, "name": "Kurzen Jungle Fighter",
     "count": 562, "outof": 42284},
    {"classification": 0, "id": 1144, "location": [33], "minlevel": 36, "maxlevel": 37, "name": "Mosh'Ogg Witch Doctor",
     "count": 167, "outof": 10178},
    {"classification": 1, "id": 1494, "location": [33], "minlevel": 52, "maxlevel": 52, "name": "Negolash",
     "count": 1, "outof": 11},
    {"classification": 0, "id": 46, "location": [10], "minlevel": 20, "maxlevel": 21, "name": "Elsewhere Mob",
     "count": 50, "outof": 1000},
]
# a pack: three spawns within a few yards, twice; one alone (map percents in Stranglethorn Vale, area 33)
PACK = [[40.0, 20.0], [40.05, 20.05], [40.1, 20.0], [60.0, 50.0], [60.05, 50.05], [60.1, 50.0], [20.0, 80.0]]
ALONE = [[30.0, 30.0], [50.0, 50.0], [70.0, 70.0]]


def finder(pages):
    d = Path(tempfile.mkdtemp())
    got = []

    def fetch(url):
        got.append(url)
        for k, v in pages.items():
            if url.endswith(k):
                return v
        raise AssertionError(url)
    c = quests.Cache(d, fetch=fetch)
    return drops.Finder(c, fetch=fetch), got


PAGES = {"item=2725": item_page("Green Hills of Stranglethorn - Page 1", ROWS),
         "npc=587": npc_page("Bloodscalp Warrior", 33, PACK),
         "npc=937": npc_page("Kurzen Jungle Fighter", 33, ALONE),
         "npc=1144": npc_page("Mosh'Ogg Witch Doctor", 33, ALONE),
         "npc=14487": npc_page("Gluggle", 33, ALONE), "npc=1494": npc_page("Negolash", 33, ALONE),
         "npc=46": npc_page("Elsewhere Mob", 10, ALONE),
         "q=Green%20Hills%20of%20Stranglethorn%20-%20Page%201": json.dumps({"results": [
             {"type": 3, "id": 2738, "name": "Green Hills of Stranglethorn - Page 14"},
             {"type": 3, "id": 2725, "name": "Green Hills of Stranglethorn - Page 1"}]})}


class Parse(unittest.TestCase):
    def test_the_dropped_by_list(self):
        it = drops.parse_item(PAGES["item=2725"])
        self.assertEqual(it["name"], "Green Hills of Stranglethorn - Page 1")
        r = it["dropped_by"][0]
        self.assertEqual((r["id"], r["levels"], r["class"], r["zones"], r["pct"]), (587, [33, 34], 0, [33], 0.92))
        self.assertEqual(drops.parse_item("<html>nothing</html>")["dropped_by"], [])

    def test_groups_and_spawns(self):
        self.assertEqual(drops.groups([[0, 0], [5, 0], [10, 0], [100, 0]]), [3, 3, 3, 1])
        f, _ = finder(PAGES)
        sp = drops.spawns_of(drops.parse_npc(PAGES["npc=587"]), f.zones)
        self.assertEqual((sp[0]["zone"], sp[0]["spawns"], sp[0]["pack"]), ("Stranglethorn Vale", 7, True))
        sp = drops.spawns_of(drops.parse_npc(PAGES["npc=937"]), f.zones)
        self.assertFalse(sp[0]["pack"])

    def test_wilson(self):
        self.assertLess(drops.wilson(1, 2), 0.5)
        self.assertGreater(drops.wilson(513, 55952), 0.008)
        self.assertEqual(drops.wilson(5, 0), 0.0)
        self.assertLessEqual(drops.wilson(7, 3), 1.0, "a count over outof (stacks) is clamped")


class Item(unittest.TestCase):
    def test_sorted_small_samples_last_zone_filter_and_the_common_line(self):
        f, _ = finder(PAGES)
        r = f.item(2725, zone="Stranglethorn Vale", top=None)
        names = [n["name"] for n in r["npcs"]]
        self.assertNotIn("Elsewhere Mob", names, "another zone")
        self.assertEqual(names[-2:], ["Gluggle", "Negolash"], "1/2 and 1/11: small samples last")
        self.assertEqual(names[:2], ["Mosh'Ogg Witch Doctor", "Kurzen Jungle Fighter"], "1.64% / 1.33%, big samples")
        self.assertEqual(r["common"], (3, 1.33), "the three normal mobs with 100+ kills")
        t = drops.text(r)
        self.assertIn("3 种普通怪都掉", t)
        self.assertIn("Bloodscalp Warrior（587）33-34 级  掉率 0.92%（513/55952）  Stranglethorn Vale 刷新点 7，成群", t)
        self.assertIn("Gluggle（14487）37 级 稀有  掉率 50%（1/2，样本少）", t)
        self.assertIn("Negolash（1494）52 级 精英", t)

    def test_top_reads_only_those_npc_pages(self):
        f, got = finder(PAGES)
        f.item(2725, top=2)
        self.assertEqual(sorted(u.split("/")[-1] for u in got if "npc=" in u), ["npc=1144", "npc=46"],
                         "no zone asked: Elsewhere Mob's 5% counts")

    def test_cached_second_run_fetches_nothing(self):
        f, got = finder(PAGES)
        f.item(2725, top=2)
        n = len(got)
        f.item(2725, top=2)
        self.assertEqual(len(got), n)

    def test_search_by_name(self):
        f, _ = finder(PAGES)
        self.assertEqual(f.search("Green Hills of Stranglethorn - Page 1"), 2725, "the exact one, not the first")
        with self.assertRaises(ValueError):
            finder({"q=Page": json.dumps({"results": [{"type": 3, "id": 1, "name": "A"},
                                                     {"type": 3, "id": 2, "name": "B"}]})})[0].search("Page")

    def test_cli(self):
        f, _ = finder(PAGES)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = drops.main(["--item", "Green Hills of Stranglethorn - Page 1", "--top", "3", "--json"], finder=f)
        self.assertEqual(rc, 0)
        d = json.loads(out.getvalue())
        self.assertEqual((d["items"][0]["id"], d["items"][0]["shown"]), (2725, 3))


if __name__ == "__main__":
    unittest.main()
