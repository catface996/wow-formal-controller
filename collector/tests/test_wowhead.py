"""collector.wowhead: a Wowhead Classic page -> spawns -> world -> grind centres (offline, a cut-down real page)."""
import io
import unittest
from contextlib import redirect_stdout

from collector import wowhead
from collector.mapcoord import Zones

PAGE = ('<html><head><title>Mudrock Tortoise - NPC - Classic World of Warcraft</title></head><body>'
        '<div>Level: 36 - 37</div><script>var g_mapperData = {"15":[{"count":4,"coords":[[61.4,27.4],[61.6,27.8],'
        '[61.8,26.6],[64.6,40]],"uiMapId":1445,"uiMapName":"Dustwallow Marsh"}]};</script></body></html>')


class Parse(unittest.TestCase):
    def test_page(self):
        p = wowhead.parse(PAGE)
        self.assertEqual((p["name"], p["levels"]), ("Mudrock Tortoise", [36, 37]))
        self.assertEqual(p["zones"][15][0], [61.4, 27.4])
        self.assertEqual(len(p["zones"][15]), 4)

    def test_one_level_and_no_map(self):
        p = wowhead.parse("<title>Captain Garran Vimes - NPC - Classic</title> Level: 57")
        self.assertEqual((p["name"], p["levels"], p["zones"]), ("Captain Garran Vimes", [57, 57], {}))
        self.assertEqual(wowhead.parse("")["zones"], {})
        self.assertEqual(wowhead.parse("<title>Black Shield - Object - Classic WoW</title>")["name"], "Black Shield")
        self.assertEqual(wowhead.parse("g_mapperData = {bad json};")["zones"], {})


class World(unittest.TestCase):
    def test_dustwallow(self):
        row, w = wowhead.to_world(Zones(), 15, [[61.4, 27.4]])
        self.assertEqual(row["zone"], "Dustwallow Marsh")
        # x = -2033.33 - 27.4 * 35, y = -975 - 61.4 * 52.5
        self.assertAlmostEqual(w[0][0], -2992.3, delta=0.2)
        self.assertAlmostEqual(w[0][1], -4198.5, delta=0.2)


class Centres(unittest.TestCase):
    def test_densest_first_then_a_walk(self):
        pts = [[0, 0], [10, 0], [0, 10], [500, 0], [505, 5], [1000, 0]]
        cs = wowhead.centres(pts, radius=50, k=2)
        self.assertEqual([c["count"] for c in cs], [3, 2])
        self.assertEqual((cs[0]["x"], cs[0]["y"]), (3, 3))
        walk = wowhead.centres(pts, radius=50, k=3, near=(990, 0))
        self.assertEqual([(c["x"], c["y"]) for c in walk][0], (1000, 0))
        self.assertEqual(wowhead.centers_arg(1, walk[:1]), "1:1000,0,0")

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = wowhead.main(["4396", "--radius", "80", "--k", "2"], fetch=lambda i: PAGE)
        text = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("4396 Mudrock Tortoise L36-37: 4 spawns in Dustwallow Marsh (map 1)", text)
        self.assertIn('--centers="1:', text)

    def test_cli_no_data(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(wowhead.main(["1"], fetch=lambda i: "<title>X - NPC - C</title>"), 1)


if __name__ == "__main__":
    unittest.main()
