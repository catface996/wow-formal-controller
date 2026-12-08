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


class ByKind(unittest.TestCase):
    """Supervisor 2026-12-08 16:12: "精英、稀有、敌对 NPC 比主力高 3 级以上就拒绝或停下（Mor'Ladim、Samantha、Brumn
    这类）；普通怪要高 7 级以上才拦"."""
    L = danger.Levels(7, 3)

    def test_levels_of_each_kind(self):
        for rank in ("elite", "rare", "rare_elite", "rareelite", "boss", "worldboss", "Elite"):
            self.assertEqual(self.L.of(rank), 3, rank)
        for rank in ("normal", None, "", "trivial"):
            self.assertEqual(self.L.of(rank), 7, rank)
        self.assertEqual(self.L.of("normal", npc=True), 3, "a hostile NPC")
        self.assertTrue(danger.Levels(0, 3) and danger.Levels(7, 0))
        self.assertFalse(danger.Levels(0, 0))

    def test_counts(self):
        self.assertFalse(danger.counts(35, 29, self.L, "normal"), "6 above")
        self.assertTrue(danger.counts(36, 29, self.L, "normal"), "7 above")
        self.assertFalse(danger.counts(31, 29, self.L, "elite"), "2 above")
        self.assertTrue(danger.counts(32, 29, self.L, "elite"), "3 above")
        self.assertTrue(danger.counts(32, 29, self.L, None, npc=True))
        self.assertFalse(danger.counts(99, 29, danger.Levels(0, 3), "normal"), "normal mobs off")
        self.assertTrue(danger.counts(34, 29, 5), "one number still works for every kind")

    def test_learn_hits_and_state_by_kind(self):
        m = danger.Memory()
        m.learn([mob("Highland Thrasher", (0, 0, 0), level=34, rank="normal"),
                 mob("Witherbark Berserker", (50, 0, 0), level=32, rank="elite"),
                 mob("Rumbling Exile", (100, 0, 0), level=37, rank="normal")], 0, 29, self.L, 1.0)
        self.assertEqual(sorted(e["name"] for e in m.entries.values()), ["Rumbling Exile", "Witherbark Berserker"])
        m.learn([dict(mob("Samantha Swifthoof", (200, 0, 0), level=32, rank=None), kind="npc")], 0, 29, self.L, 2.0)
        hits = m.hits(0, [[-10, 0, 0], [300, 0, 0]], 40, 29, self.L)
        self.assertEqual(sorted(h["name"] for h in hits), ["Rumbling Exile", "Samantha Swifthoof", "Witherbark Berserker"])
        npc = next(h for h in hits if h["name"] == "Samantha Swifthoof")
        self.assertTrue(npc["npc"])
        self.assertEqual(danger.describe(npc, "Owentank", 29), "Samantha Swifthoof（32 级 NPC，比主力 Owentank 高 3 级）")
        self.assertEqual(sorted(h["name"] for h in m.hits(0, [[-10, 0, 0], [300, 0, 0]], 40, 30, self.L)),
                         ["Rumbling Exile"], "main 30: the elite and the NPC are 2 above now")
        st = {s["name"]: s["counts_now"] for s in m.state(30, self.L)}
        self.assertEqual(st, {"Rumbling Exile": True, "Witherbark Berserker": False, "Samantha Swifthoof": False})

    def test_a_known_rank_holds_when_a_sighting_has_none(self):
        """Review item 5: an elite in memory seen again without a rank 3 above is still learnt (its new place)."""
        m = danger.Memory()
        m.learn([mob("Boulderfist Mauler", (0, 0, 0), level=32, rank="elite")], 0, 29, self.L, 1.0)
        self.assertTrue(m.learn([mob("Boulderfist Mauler", (200, 0, 0), level=32, rank=None)], 0, 29, self.L, 2.0))
        self.assertEqual(len(m.entries["0|Boulderfist Mauler"]["pts"]), 2)

    def test_state_counts_an_npc_by_its_line(self):
        m = danger.Memory()
        m.learn([dict(mob("Samantha Swifthoof", (0, 0, 0), level=32, rank=None), kind="npc")], 0, 28, self.L, 1.0)
        self.assertEqual([(s["name"], s["npc"], s["counts_now"]) for s in m.state(28, self.L)],
                         [("Samantha Swifthoof", True, True)], "4 above: counts as an NPC")

    def test_a_known_npc_stays_one_and_its_recent_places_count_in_view(self):
        m = danger.Memory()
        m.learn([dict(mob("Samantha Swifthoof", (0, 0, 0), level=32, rank=None), kind="npc")], 0, 29, self.L, 10.0)
        m.learn([mob("Samantha Swifthoof", (100, 0, 0), level=32, rank=None)], 0, 29, self.L, 20.0)  # the cache, no kind
        self.assertEqual(len(m.entries["0|Samantha Swifthoof"]["pts"]), 2, "learnt as the NPC she is: 3 above counts")
        seen = m.recent(0, 15.0)
        self.assertEqual([s["kind"] for s in seen], ["npc"])
        hits = danger.live_hits(seen, [0, 0, 0], [[200, 0, 0]], 40, 29, self.L)
        self.assertEqual([h["name"] for h in hits], ["Samantha Swifthoof"])
        self.assertTrue(hits[0]["npc"])
        normal = [mob("Highland Thrasher", (100, 0, 0), level=34, rank="normal")]
        self.assertEqual(danger.live_hits(normal, [0, 0, 0], [[200, 0, 0]], 40, 29, self.L), [], "a normal 5 above")


class Npcs(unittest.TestCase):
    """Every hostile NPC counts (npc_all), and NPCs are judged with npc_radius (Supervisor 2026-12-08, Tarren Mill)."""
    L = danger.Levels(7, 3, npc_all=True)

    def test_counts(self):
        self.assertTrue(danger.counts(1, 29, self.L, None, npc=True), "a level 1 NPC")
        self.assertFalse(danger.counts(1, 29, danger.Levels(7, 3), None, npc=True), "npc_all off: the elite line")
        self.assertTrue(danger.counts(32, 29, danger.Levels(7, 3), None, npc=True))
        self.assertFalse(danger.counts(35, 29, self.L, "normal"), "creatures keep their lines")
        self.assertTrue(danger.Levels(0, 0, npc_all=True), "on while NPCs count")

    def test_npc_radius(self):
        m = danger.Memory()
        m.learn([dict(mob("Tarren Mill Deathguard", (100, 70, 0), level=55, rank="normal"), kind="npc"),
                 mob("Witherbark Berserker", (200, 70, 0), level=40, rank="elite")], 0, 29, self.L, 1.0)
        line = [[0, 0, 0], [300, 0, 0]]
        self.assertEqual([h["name"] for h in m.hits(0, line, 40, 29, self.L, npc_radius=80)], ["Tarren Mill Deathguard"])
        self.assertEqual(m.hits(0, line, 40, 29, self.L), [], "without npc_radius: 40 for both")
        seen = [dict(mob("Tarren Mill Deathguard", (100, 70, 0), level=55, rank="normal"), kind="npc"),
                mob("Witherbark Berserker", (100, -70, 0), level=40, rank="elite")]
        self.assertEqual([h["name"] for h in danger.live_hits(seen, [0, 0, 0], [[300, 0, 0]], 40, 29, self.L,
                                                             npc_radius=80)], ["Tarren Mill Deathguard"])


if __name__ == "__main__":
    unittest.main()
