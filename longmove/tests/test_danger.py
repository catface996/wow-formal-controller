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


class Guards(unittest.TestCase):
    """A hostile NPC guard (roles gossip alone or none) counts at any level (guards_all), other hostile NPCs keep the
    3-level line; a guard is judged with npc_radius while the main is farther than it (Supervisor 2026-12-08)."""
    L = danger.Levels(7, 3, guards_all=True)

    def npc(self, name, pos, level, roles):
        return dict(mob(name, pos, level=level, rank="normal"), kind="npc", roles=roles)

    def test_is_guard(self):
        self.assertTrue(danger.is_guard(self.npc("Tarren Mill Deathguard", (0, 0, 0), 55, ["gossip"])))
        self.assertTrue(danger.is_guard(self.npc("Southshore Guard", (0, 0, 0), 55, [])))
        self.assertFalse(danger.is_guard(self.npc("Deathstalker Lesh", (0, 0, 0), 25, ["questgiver"])))
        self.assertFalse(danger.is_guard(self.npc("Brumn Winterhoof", (0, 0, 0), 50, ["gossip", "trainer"])))
        self.assertFalse(danger.is_guard(dict(mob("Gray Bear", (0, 0, 0)), roles=[])), "a creature")
        self.assertFalse(danger.is_guard(dict(mob("Deathguard", (0, 0, 0)), kind="npc")), "roles unknown")
        self.assertTrue(danger.is_guard(dict(mob("Deathguard", (0, 0, 0)), kind="npc", guard=True)), "flag")
        self.assertFalse(danger.is_guard(dict(self.npc("X", (0, 0, 0), 5, ["vendor"]), guard=True)),
                         "its own roles win over a flag")

    def test_counts(self):
        self.assertTrue(danger.counts(1, 29, self.L, None, npc=True, guard=True), "a level 1 guard")
        self.assertFalse(danger.counts(25, 29, self.L, None, npc=True), "a quest NPC below the main (Lesh)")
        self.assertTrue(danger.counts(32, 29, self.L, None, npc=True), "a quest NPC 3 above (Samantha's line)")
        self.assertFalse(danger.counts(1, 29, danger.Levels(7, 3), None, npc=True, guard=True),
                         "guards_all off: the elite line")
        self.assertTrue(danger.counts(32, 29, danger.Levels(7, 3), None, npc=True, guard=True))
        self.assertFalse(danger.counts(35, 29, self.L, "normal"), "creatures keep their lines")
        self.assertTrue(danger.Levels(0, 0, guards_all=True), "on while guards count")
        self.assertFalse(danger.Levels(0, 0), "all three off")
        self.assertTrue(danger.counts(32, 29, danger.Levels(7, 3), "normal", guard=True), "a guard is an NPC: 3 above")

    def test_a_guard_flag_without_kind_is_an_npc_in_view(self):
        seen = [dict(mob("Tarren Mill Deathguard", (100, 10, 0), level=33, rank="normal"), guard=True)]
        hits = danger.live_hits(seen, [0, 0, 0], [[300, 0, 0]], 40, 29, danger.Levels(7, 3))
        self.assertEqual([h["name"] for h in hits], ["Tarren Mill Deathguard"], "4 above: the NPC line, not 7")
        self.assertTrue(hits[0]["npc"])

    def test_learn_keeps_the_guard_flag(self):
        m = danger.Memory()
        m.learn([self.npc("Tarren Mill Deathguard", (0, 0, 0), 20, ["gossip"])], 0, 29, self.L, 1.0)
        self.assertTrue(m.entries["0|Tarren Mill Deathguard"]["guard"])
        m.learn([dict(mob("Tarren Mill Deathguard", (100, 0, 0), level=20, rank="normal"))], 0, 29, self.L, 2.0)
        self.assertTrue(m.entries["0|Tarren Mill Deathguard"]["guard"], "a sighting without roles keeps it")
        self.assertEqual(len(m.entries["0|Tarren Mill Deathguard"]["pts"]), 2)
        self.assertTrue(danger.Memory(m.to_json()).entries["0|Tarren Mill Deathguard"]["guard"], "saved")
        self.assertEqual([x["guard"] for x in m.recent(0, 0.0)], [True, True])
        m.learn([self.npc("Deathstalker Lesh", (0, 0, 0), 25, ["questgiver"])], 0, 29, self.L, 1.0)
        self.assertNotIn("0|Deathstalker Lesh", m.entries, "a quest NPC below the main is not learnt")
        self.assertEqual([x["name"] for x in m.state(29, self.L) if x["counts_now"]], ["Tarren Mill Deathguard"])

    def test_roles_clear_the_guard_flag_also_when_it_does_not_count(self):
        """Follow-up review: Lesh (25, a level 29 main) once read without roles, then with ["questgiver"]."""
        m = danger.Memory()
        m.learn([self.npc("Deathstalker Lesh", (0, 0, 0), 25, [])], 0, 29, self.L, 1.0)
        self.assertTrue(m.entries["0|Deathstalker Lesh"]["guard"])
        self.assertTrue(m.learn([self.npc("Deathstalker Lesh", (0, 0, 0), 25, ["questgiver"])], 0, 29, self.L, 2.0))
        self.assertFalse(m.entries["0|Deathstalker Lesh"]["guard"])
        self.assertEqual([x["name"] for x in m.state(29, self.L) if x["counts_now"]], [])

    def test_the_80_yd_radius_is_chosen_per_place(self):
        """Follow-up review: one name holds many guards' places; within 80 yd of one (A) a route 60 yd beside
        another (B, 300 yd off) still counts; B within 80 yd of the main: the usual 40."""
        m = danger.Memory()
        for p in ((-60.0, 0.0, 0.0), (300.0, 60.0, 0.0)):
            m.learn([self.npc("Tarren Mill Deathguard", p, 55, ["gossip"])], 0, 29, self.L, 1.0)
        here = [0.0, 0.0, 0.0]
        hits = m.hits(0, [here, [400.0, 0.0, 0.0]], 40, 29, self.L, here=here, npc_radius=80)
        self.assertEqual([h["at"][:2] for h in hits], [[300.0, 60.0]])
        self.assertEqual(m.hits(0, [here, [-30.0, 55.0, 0.0], [-300.0, 55.0, 0.0]], 40, 29, self.L, here=here,
                                npc_radius=80), [], "A 60 yd off (within 80): a route 53 yd from it passes")

    def test_npc_radius_for_guards_only(self):
        m = danger.Memory()
        m.learn([self.npc("Tarren Mill Deathguard", (100, 70, 0), 55, ["gossip"]),
                 self.npc("Samantha Swifthoof", (200, 70, 0), 40, ["questgiver"]),
                 mob("Witherbark Berserker", (300, 70, 0), level=40, rank="elite")], 0, 29, self.L, 1.0)
        line = [[0, 0, 0], [400, 0, 0]]
        self.assertEqual([h["name"] for h in m.hits(0, line, 40, 29, self.L, npc_radius=80)],
                         ["Tarren Mill Deathguard"])
        self.assertEqual(m.hits(0, line, 40, 29, self.L), [], "without npc_radius: 40 for all")
        seen = [self.npc("Tarren Mill Deathguard", (100, 70, 0), 55, ["gossip"]),
                self.npc("Samantha Swifthoof", (200, 70, 0), 40, ["questgiver"]),
                mob("Witherbark Berserker", (100, -70, 0), level=40, rank="elite")]
        hits = danger.live_hits(seen, [0, 0, 0], [[400, 0, 0]], 40, 29, self.L, npc_radius=80)
        self.assertEqual([h["name"] for h in hits], ["Tarren Mill Deathguard"])
        self.assertTrue(hits[0]["guard"] and hits[0]["npc"])

    def test_within_npc_radius_the_usual_radius(self):
        """Review npc 2 / 3: once the main is within 80 yd of a guard, it is judged with the usual radius."""
        m = danger.Memory()
        m.learn([self.npc("Tarren Mill Deathguard", (0, 0, 0), 55, ["gossip"])], 0, 29, self.L, 1.0)
        here = [-70.0, 0.0, 0.0]
        self.assertEqual([h["name"] for h in m.hits(0, [here, [0, 0, 0], [200, 0, 0]], 40, 29, self.L, here=here,
                                                     npc_radius=80)], ["Tarren Mill Deathguard"],
                         "70 yd off, the route through it: refused (it was 'inside' with 80)")
        beside = [here, [0.0, 50.0, 0.0], [200.0, 50.0, 0.0]]     # 50 yd beside it
        self.assertEqual(m.hits(0, beside, 40, 29, self.L, here=here, npc_radius=80), [],
                         "within 80 of it: the usual 40 yd")
        far = [-100.0, 0.0, 0.0]
        self.assertEqual([h["name"] for h in m.hits(0, [far, [0.0, 50.0, 0.0], [200.0, 50.0, 0.0]], 40, 29, self.L,
                                                     here=far, npc_radius=80)], ["Tarren Mill Deathguard"],
                         "from 100 yd: 80 yd")
        seen = [self.npc("Tarren Mill Deathguard", (0, 0, 0), 55, ["gossip"])]
        self.assertEqual(danger.live_hits(seen, here, [[0.0, 50.0, 0.0], [200.0, 50.0, 0.0]], 40, 29, self.L,
                                          npc_radius=80), [], "in view, within 80 of it: the usual 40 yd")
        self.assertEqual(len(danger.live_hits(seen, far, [[0.0, 50.0, 0.0], [200.0, 50.0, 0.0]], 40, 29, self.L,
                                              npc_radius=80)), 1, "in view from 100 yd: 80 yd")

    def test_describe(self):
        g = {"name": "Tarren Mill Deathguard", "level": 20, "rank": "normal", "npc": True, "guard": True,
             "any_level": True}
        self.assertEqual(danger.describe(dict(g, rank=None), "Owentank", 28),
                         "Tarren Mill Deathguard（20 级 NPC 守卫，比主力 Owentank 低 8 级，守卫不论等级都算）")
        self.assertEqual(danger.describe(dict(g, rank=None, level=32, any_level=False), "Owentank", 28),
                         "Tarren Mill Deathguard（32 级 NPC 守卫，比主力 Owentank 高 4 级）", "guards_all off: no tail")
        self.assertEqual(danger.describe({"name": "X", "level": 28, "npc": True}, "Owentank", 28),
                         "X（28 级 NPC，和主力 Owentank 同级）")
        self.assertEqual(danger.describe({"name": "X", "level": 31, "npc": True}, "Owentank", 28),
                         "X（31 级 NPC，比主力 Owentank 高 3 级）")


if __name__ == "__main__":
    unittest.main()
