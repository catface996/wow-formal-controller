"""Offline tests of the high-level mob memory (longmove/danger.py). Run from the project root:
    python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove import danger


def mob(name, pos, level=35, reaction="hostile", rank="elite"):
    return {"name": name, "pos": list(pos), "level": level, "reaction": reaction, "rank": rank}


class Memory(unittest.TestCase):
    def test_a_patrol_leaves_a_trail_of_places(self):
        m = danger.Memory(merge_yd=25.0, points_max=3)
        self.assertTrue(m.learn([mob("Mor'Ladim", (0, 0, 0))], 0, 28, 5, 1.0))
        self.assertFalse(m.learn([mob("Mor'Ladim", (10, 0, 0))], 0, 28, 5, 2.0), "within merge_yd: same place")
        for i, x in enumerate((40, 80, 120)):
            self.assertTrue(m.learn([mob("Mor'Ladim", (x, 0, 0))], 0, 28, 5, 3.0 + i))
        pts = m.entries["0|Mor'Ladim"]["pts"]
        self.assertEqual([p[0] for p in pts], [40.0, 80.0, 120.0], "points_max: the oldest place goes")

    def test_what_counts(self):
        m = danger.Memory()
        m.learn([mob("A", (0, 0, 0), level=33), mob("B", (0, 0, 0), level=32), mob("C", (0, 0, 0), reaction="neutral"),
                 {"name": "D", "pos": [0, 0, 0], "reaction": "hostile"}, mob("E", (0, 0, 0), level=True)], 0, 28, 5, 1.0)
        self.assertEqual(sorted(e["name"] for e in m.entries.values()), ["A"])
        self.assertFalse(danger.Memory().learn([mob("A", (0, 0, 0))], 0, 28, 0, 1.0), "levels 0: off")
        self.assertFalse(danger.Memory().learn([mob("A", (0, 0, 0))], None, 28, 5, 1.0), "map unknown")

    def test_hits_near_a_line_and_only_when_the_route_comes_nearer(self):
        m = danger.Memory()
        m.learn([mob("A", (100, 30, 0))], 0, 28, 5, 1.0)
        self.assertEqual(m.hits(0, [[0, 0, 0], [200, 0, 0]], 40, 28, 5)[0]["yd"], 30)
        self.assertEqual(m.hits(0, [[0, 0, 0], [200, 0, 0]], 20, 28, 5), [], "radius")
        self.assertEqual(m.hits(1, [[0, 0, 0], [200, 0, 0]], 40, 28, 5), [], "another map")
        self.assertEqual(m.hits(0, [[0, 0, 0], [200, 0, 0]], 40, 31, 5), [], "outgrown")
        self.assertEqual(m.hits(0, [[0, 0, 0], [200, 0, 0]], 40, 28, 5, ignore=["a"]), [], "ignored (any case)")
        self.assertEqual(m.hits(0, [[100, 25, 0], [300, 0, 0]], 40, 28, 5, here=[100, 25, 0]), [],
                         "the main stands next to it and walks off")
        self.assertEqual(m.hits(0, [[100, 0, 0], [100, 28, 0]], 40, 28, 5, here=[100, 0, 0])[0]["yd"], 2,
                         "... and walks deeper in")
        self.assertEqual(m.hits(0, [[0, -100, 0], [0, 100, 0], [200, 100, 0]], 40, 28, 5, here=[0, -100, 0]), [],
                         "a route passing 100 yd off")

    def test_a_bad_file_entry_costs_only_itself(self):
        m = danger.Memory({"entries": [{"name": "A", "map": 0, "level": 35, "pts": [[1, 2, 3, 4]]},
                                       {"name": "B"}, "x", {"name": "C", "map": "?", "level": 35}]})
        self.assertEqual(list(m.entries), ["0|A"])
        self.assertEqual(danger.Memory("junk").entries, {})
        for raw in ({"entries": None}, {"entries": 3}, {"entries": "abc"}):
            self.assertEqual(danger.Memory(raw).entries, {}, raw)
        back = danger.Memory(m.to_json())
        self.assertEqual(back.entries, m.entries)

    def test_the_view_mobs_ahead(self):
        mobs = [mob("A", (50, 10, 0)), mob("B", (-30, 0, 0)), mob("C", (50, 10, 0), level=30)]
        hits = danger.live_hits(mobs, [0, 0, 0], [[100, 0, 0]], 40, 28, 5)
        self.assertEqual([(h["name"], h["yd"]) for h in hits], [("A", 10)], "B is behind, C not 5 above")
        self.assertEqual(danger.live_hits(mobs, [0, 0, 0], [], 40, 28, 5), [], "no path ahead")

    def test_cut_short(self):
        cut = danger.cut_short([[0, 0, 0], [100, 0, 0]], 30)
        self.assertEqual(len(cut), 2)
        self.assertAlmostEqual(cut[-1][0], 70.0, places=3)
        self.assertEqual(danger.cut_short([[0, 0, 0], [100, 0, 0]], 0), [[0, 0, 0], [100, 0, 0]])
        self.assertEqual(danger.cut_short([[90, 0, 0], [100, 0, 0]], 30), [[90, 0, 0]], "already within: the start")

    def test_recent_places(self):
        m = danger.Memory()
        m.learn([dict(mob("A", (0, 0, 0)), kind="npc")], 0, 28, 5, 10.0)
        m.learn([dict(mob("A", (100, 0, 0)), kind="npc")], 0, 28, 5, 50.0)
        m.learn([mob("B", (100, 0, 0))], 0, 28, 5, 50.0)
        self.assertEqual([(r["name"], r["pos"][0]) for r in m.recent(0, 40.0)], [("A", 100.0)], "NPCs only")
        self.assertEqual(m.recent(1, 0.0), [])
        self.assertTrue(danger.Memory(m.to_json()).entries["0|A"]["npc"], "kept in the file")

    def test_distances(self):
        self.assertAlmostEqual(danger.seg_d2([5, 5], [0, 0], [10, 0]), 5.0)
        self.assertAlmostEqual(danger.seg_d2([-3, 4], [0, 0], [10, 0]), 5.0)
        self.assertAlmostEqual(danger.line_d2([5, 5], [[0, 0, 0]]), 50 ** 0.5)
        self.assertIsNone(danger.line_d2([5, 5], []))


if __name__ == "__main__":
    unittest.main()
