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


SW_FP = [-8840.56, 489.7, 109.61]          # the Stormwind flight point (node:Stormwind's end, longmove.jsonl 13:06:48)
IF_FP = [-4821.78, -1155.44, 502.21]       # the Ironforge one, where those moves started
BEAST = (-8783.6, 487.4, 85.9)             # Sewer Beast in the canal, 57 yd from SW_FP (2-D), 24 yd below it


class Capitals(unittest.TestCase):
    """Supervisor 2026-12-08 (msg_1c5743da3e30): Sewer Beast, a level 50 rare crocolisk that swims in Stormwind's
    canals, refused every move to node:Stormwind (the flight point 57 yd from it): in a friendly capital a rare /
    elite creature counts only within the capital radius (15); hostile NPCs and guards keep their rules."""
    L = danger.Levels(7, 3, guards_all=True)
    CAP = danger.Capitals(danger.CAPITALS, 15.0)

    def beast(self, zone="Stormwind City", pos=BEAST, **kw):
        return dict(mob("Sewer Beast", pos, level=50, rank="rare"), zone=zone, **kw)

    def mem(self, *mobs):
        m = danger.Memory()
        self.assertTrue(m.learn(list(mobs), 0, 29, self.L, 1.0))
        return m

    def test_capitals(self):
        cap = self.CAP
        for z in ("Stormwind City", " stormwind city", "Ironforge", "DARNASSUS"):
            self.assertTrue(cap.has(z), z)
        for z in ("Elwynn Forest", "Stormwind", "", None, 3):
            self.assertFalse(cap.has(z), z)
        self.assertFalse(danger.Capitals(danger.CAPITALS, 0).has("Ironforge"), "yd 0: off")
        self.assertFalse(danger.Capitals([], 15).has("Ironforge"), "no capitals: off")
        self.assertFalse(danger.Capitals([" "], 15), "blank names are no capitals")
        for rank in ("rare", "elite", "rare_elite", "rareelite", "boss", "worldboss", "Rare"):
            self.assertTrue(cap.kind(rank), rank)
        self.assertFalse(cap.kind("normal"), "a normal creature: the usual radius")
        self.assertFalse(cap.kind(None))
        self.assertFalse(cap.kind("rare", npc=True), "a hostile NPC keeps its rules")
        self.assertFalse(cap.kind("elite", guard=True), "a guard keeps its rules")
        self.assertEqual(cap.radius(60, "Stormwind City", "rare"), 15)
        self.assertEqual(cap.radius(10, "Stormwind City", "rare"), 10, "the smaller one")
        self.assertEqual(cap.radius(60, "Elwynn Forest", "rare"), 60)
        self.assertEqual(cap.radius(60, "Stormwind City", "rare", npc=True), 60)
        self.assertEqual(cap.to_json(), {"yd": 15.0, "zones": ["Stormwind City", "Ironforge", "Darnassus"]})

    def test_the_stormwind_flight_point_is_not_refused(self):
        m = self.mem(self.beast())
        self.assertEqual(m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80, capitals=self.CAP), [])
        old = m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80)
        self.assertEqual([(h["name"], h["yd"], h.get("capital_yd")) for h in old], [("Sewer Beast", 57, None)],
                         "without the capital rule: refused as on 2026-12-08")
        self.assertEqual(m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80,
                                capitals=danger.Capitals((), 15)), old, "no capitals: the usual radius")

    def test_a_route_right_by_it_still_counts(self):
        """A canal bridge 10 yd beside it: refused / stopped; 20 yd beside it: not (the usual 40 would stop it)."""
        m = self.mem(self.beast())
        bridge = [SW_FP, [-8783.6, 477.4, 95.0], [-8700.0, 477.4, 95.0]]
        hits = m.hits(0, bridge, 40, 29, self.L, here=SW_FP, npc_radius=80, capitals=self.CAP)
        self.assertEqual([(h["name"], h["yd"], h["capital_yd"], h["zone"]) for h in hits],
                         [("Sewer Beast", 10, 15.0, "Stormwind City")])
        self.assertEqual(danger.describe(hits[0], "Owentank", 29),
                         "Sewer Beast（50 级稀有，比主力 Owentank 高 21 级，主城 Stormwind City 里只算 15 码内）")
        wide = [SW_FP, [-8783.6, 467.4, 95.0], [-8700.0, 467.4, 95.0]]
        self.assertEqual(m.hits(0, wide, 40, 29, self.L, here=SW_FP, npc_radius=80, capitals=self.CAP), [])
        self.assertEqual(len(m.hits(0, wide, 40, 29, self.L, here=SW_FP, npc_radius=80)), 1, "the usual 40 yd")
        end = m.hits(0, [[-8783.6, 477.4, 95.0]], 60, 29, self.L, here=IF_FP, capitals=self.CAP)
        self.assertEqual([(h["yd"], h["capital_yd"]) for h in end], [(10, 15.0)], "an end 10 yd from it")

    def test_inside_its_small_range(self):
        """The main 30 yd from it is outside the 15 yd: a route past it at 10 yd counts (with 40 the main was
        'inside' and only the end counted); 10 yd from it, only going deeper counts."""
        m = self.mem(self.beast())
        here = [BEAST[0] - 30.0, BEAST[1], 95.0]
        past = [here, [BEAST[0], BEAST[1] + 10.0, 95.0], [BEAST[0] + 200.0, BEAST[1] + 10.0, 95.0]]
        self.assertEqual(len(m.hits(0, past, 40, 29, self.L, here=here, capitals=self.CAP)), 1)
        self.assertEqual(m.hits(0, past, 40, 29, self.L, here=here), [], "the usual radius: inside, the end is far")
        close = [BEAST[0] - 10.0, BEAST[1], 95.0]
        self.assertEqual(m.hits(0, [close, [BEAST[0] - 200.0, BEAST[1], 95.0]], 40, 29, self.L, here=close,
                                capitals=self.CAP), [], "walking away")
        deeper = m.hits(0, [close, [BEAST[0] - 2.0, BEAST[1], 95.0]], 40, 29, self.L, here=close, capitals=self.CAP)
        self.assertEqual([(h["yd"], h["capital_yd"]) for h in deeper], [(2, 15.0)], "going deeper")

    def test_outside_a_capital_or_unknown_nothing_changes(self):
        for zone in ("Elwynn Forest", None):
            m = self.mem(self.beast(zone=zone))
            hits = m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80, capitals=self.CAP)
            self.assertEqual([(h["yd"], h.get("capital_yd"), h["zone"]) for h in hits], [(57, None, zone)], zone)
            near = m.hits(0, [[BEAST[0], BEAST[1] - 10.0, 95.0]], 60, 29, self.L, here=IF_FP, capitals=self.CAP)
            self.assertEqual([(h["yd"], h.get("capital_yd")) for h in near], [(10, None)], zone)
            here = [BEAST[0] - 30.0, BEAST[1], 95.0]
            past = [here, [BEAST[0], BEAST[1] + 10.0, 95.0], [BEAST[0] + 200.0, BEAST[1] + 10.0, 95.0]]
            self.assertEqual(m.hits(0, past, 40, 29, self.L, here=here, capitals=self.CAP), [],
                             f"{zone}: inside its usual range, the end far off: as before")
        normal = self.mem(dict(mob("Canal Croc", BEAST, level=40, rank="normal"), zone="Stormwind City"))
        self.assertEqual(len(normal.hits(0, [SW_FP], 60, 29, self.L, capitals=self.CAP)), 1,
                         "a normal creature 11 above in a capital: the usual radius")

    def test_guards_and_npcs_in_a_capital_keep_their_rules(self):
        g = dict(mob("Defias Guard", (BEAST[0], BEAST[1] + 20.0, BEAST[2]), level=55, rank="normal"), kind="npc",
                 roles=["gossip"], zone="Stormwind City")          # 60 yd from SW_FP
        hits = self.mem(g).hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80, capitals=self.CAP)
        self.assertEqual([(h["name"], h["guard"], h.get("capital_yd")) for h in hits], [("Defias Guard", True, None)])
        far = dict(g, pos=[BEAST[0] + 15.0, BEAST[1] + 20.0, BEAST[2]])   # 75 yd: the 80 yd guard radius
        self.assertEqual(len(self.mem(far).hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80,
                                                capitals=self.CAP)), 1)
        flag = danger.Memory({"entries": [{"name": "Defias Guard", "map": 0, "level": 55, "rank": "elite", "t": 1.0,
                                           "npc": False, "guard": True,
                                           "pts": [far["pos"] + [1.0, "Stormwind City"]]}]})
        self.assertEqual(len(flag.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80, capitals=self.CAP)), 1,
                         "a guard by its flag alone (learnt from a view mob without kind), elite: still a guard")
        by = flag.hits(0, [SW_FP, [BEAST[0] + 15.0, BEAST[1] - 10.0, 95.0]], 40, 29, self.L, here=SW_FP,
                       npc_radius=80, capitals=self.CAP)
        self.assertEqual([(h["yd"], h.get("capital_yd")) for h in by], [(30, None)],
                         "the main within 80 yd of it: the usual 40, not the capital 15")
        npc = dict(mob("Agent Smith", BEAST, level=40, rank="elite"), kind="npc", roles=["questgiver"],
                   zone="Stormwind City")
        self.assertEqual(len(self.mem(npc).hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, npc_radius=80,
                                                capitals=self.CAP)), 1, "an elite NPC: the usual 60 yd")
        seen = [g, npc]
        self.assertEqual(sorted(h["name"] for h in danger.live_hits(seen, IF_FP, [SW_FP], 60, 29, self.L,
                                                                    npc_radius=80, capitals=self.CAP)),
                         ["Agent Smith", "Defias Guard"], "in view too")

    def test_each_place_by_its_own_zone(self):
        """One name, a place in the city (57 yd from the end) and one outside (50 yd from another end)."""
        m = self.mem(self.beast(), self.beast(zone="Elwynn Forest", pos=(-9000.0, 487.4, 60.0)))
        self.assertEqual(m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP, capitals=self.CAP), [])
        out = m.hits(0, [[-9050.0, 487.4, 60.0]], 60, 29, self.L, here=IF_FP, capitals=self.CAP)
        self.assertEqual([(h["yd"], h["zone"], h.get("capital_yd")) for h in out], [(50, "Elwynn Forest", None)])
        both = m.hits(0, [[-8783.6, 477.4, 95.0], [-9000.0, 450.0, 60.0]], 40, 29, self.L, capitals=self.CAP)
        self.assertEqual([(h["yd"], h["zone"]) for h in both], [(10, "Stormwind City")], "one hit per mob: the nearest")

    def test_the_zone_is_kept_with_the_place_and_saved(self):
        """A place learnt before zones were kept (danger.json today) gets its zone from the next sighting."""
        raw = {"entries": [{"name": "Sewer Beast", "map": 0, "level": 50, "rank": "rare", "t": 1.0,
                            "pts": [list(BEAST) + [1.0]]}]}
        m = danger.Memory(raw)
        self.assertEqual(len(m.hits(0, [SW_FP], 60, 29, self.L, capitals=self.CAP)), 1, "no zone yet: refused")
        self.assertTrue(m.learn([self.beast(pos=(BEAST[0] + 3.0, BEAST[1], BEAST[2]))], 0, 29, self.L, 2.0),
                        "its zone came: worth saving")
        pts = m.entries["0|Sewer Beast"]["pts"]
        self.assertEqual([(len(pts), q[0], q[3], q[4]) for q in pts], [(1, BEAST[0], 2.0, "Stormwind City")])
        self.assertFalse(m.learn([self.beast()], 0, 29, self.L, 3.0), "the same zone again: nothing new")
        self.assertFalse(m.learn([self.beast(zone=None)], 0, 29, self.L, 4.0), "a sighting without one keeps it")
        self.assertEqual(m.entries["0|Sewer Beast"]["pts"][0][4], "Stormwind City")
        back = danger.Memory(m.to_json())
        self.assertEqual(back.entries, m.entries, "saved and read back")
        self.assertEqual(back.hits(0, [SW_FP], 60, 29, self.L, capitals=self.CAP), [])
        m.learn([self.beast(pos=(-8700.0, 487.4, 85.9))], 0, 29, self.L, 5.0)
        self.assertEqual([q[4] for q in m.entries["0|Sewer Beast"]["pts"]], ["Stormwind City", "Stormwind City"],
                         "a new place keeps its own zone")
        self.assertEqual(danger.Memory({"entries": [dict(raw["entries"][0], pts=[[1, 2, 3, 4, 7]])]})
                         .entries["0|Sewer Beast"]["pts"], [[1.0, 2.0, 3.0, 4.0, None]], "a zone that is no text")

    def test_a_later_zone_replaces_an_earlier_one(self):
        """Review-longmove-capital-rares 3: the latest sighting's zone is the place's (both directions)."""
        m = self.mem(self.beast())
        self.assertTrue(m.learn([self.beast(zone="Elwynn Forest")], 0, 29, self.L, 2.0))
        self.assertEqual(m.entries["0|Sewer Beast"]["pts"][0][4], "Elwynn Forest")
        self.assertEqual([h["yd"] for h in m.hits(0, [SW_FP], 60, 29, self.L, capitals=self.CAP)], [57])
        self.assertTrue(m.learn([self.beast()], 0, 29, self.L, 3.0))
        self.assertEqual(m.hits(0, [SW_FP], 60, 29, self.L, capitals=self.CAP), [])

    def test_a_capital_radius_above_the_usual_one_keeps_the_usual_one(self):
        """Review-longmove-capital-rares 3: the smaller of the two, also in view."""
        big = danger.Capitals(danger.CAPITALS, 100.0)
        m = self.mem(self.beast())
        self.assertEqual([(h["yd"], h.get("capital_yd")) for h in m.hits(0, [SW_FP], 60, 29, self.L, here=IF_FP,
                                                                        capitals=big)], [(57, None)])
        beside = [[BEAST[0] - 100.0, BEAST[1] + 50.0, 95.0], [BEAST[0] + 100.0, BEAST[1] + 50.0, 95.0]]
        self.assertEqual(m.hits(0, beside, 40, 29, self.L, capitals=big), [], "50 yd beside a walk: the usual 40")
        mp = [BEAST[0] - 100.0, BEAST[1] + 45.0, 95.0]
        self.assertEqual(danger.live_hits([self.beast()], mp, [[BEAST[0] + 100.0, BEAST[1] + 45.0, 95.0]], 40, 29,
                                          self.L, capitals=big), [], "45 yd beside the path ahead: the usual 40")

    def test_mixed_places_are_judged_per_group(self):
        """Review-longmove-capital-rares 2: a mob with a place in the city (Q1) and one without a zone (Q0, a place
        from before zones were kept). The main 5 yd from Q1 is inside its 15 yd but 55 yd from Q0: a way out passing
        23 yd from Q0 is refused (Q0 is judged on its own, by the route), stricter than judging the whole mob, where
        the main stands inside its range and only the end counts; walking away from both goes."""
        raw = {"entries": [{"name": "Sewer Beast", "map": 0, "level": 50, "rank": "rare", "t": 1.0,
                            "pts": [[0.0, 0.0, 0.0, 1.0, "Stormwind City"], [50.0, 0.0, 0.0, 1.0]]}]}
        m = danger.Memory(raw)
        here = [-5.0, 0.0, 0.0]
        out = [here, [60.0, 30.0, 0.0]]
        self.assertEqual([(h["at"][0], h["yd"], h.get("capital_yd")) for h in m.hits(0, out, 40, 29, self.L,
                                                                                      here=here, capitals=self.CAP)],
                         [(50.0, 23, None)])
        self.assertEqual(m.hits(0, out, 40, 29, self.L, here=here), [], "the capital rule off: inside, the end far")
        self.assertEqual(m.hits(0, [here, [-200.0, 0.0, 0.0]], 40, 29, self.L, here=here, capitals=self.CAP), [])

    def test_in_view(self):
        def ahead(dy, zone="Stormwind City", capitals=self.CAP, **kw):
            mp = [BEAST[0] - 100.0, BEAST[1] + dy, 95.0]
            path = [[BEAST[0], BEAST[1] + dy, 95.0], [BEAST[0] + 100.0, BEAST[1] + dy, 95.0]]
            return [(h["yd"], h.get("capital_yd"), h["zone"]) for h in
                    danger.live_hits([self.beast(zone=zone, **kw)], mp, path, 40, 29, self.L, npc_radius=80,
                                     capitals=capitals)]
        self.assertEqual(ahead(20), [], "20 yd beside the path ahead in Stormwind")
        self.assertEqual(ahead(10), [(10, 15.0, "Stormwind City")], "10 yd: stops")
        self.assertEqual(ahead(20, zone="Elwynn Forest"), [(20, None, "Elwynn Forest")])
        self.assertEqual(ahead(20, zone=None), [(20, None, None)])
        self.assertEqual(ahead(20, kind="npc"), [(20, None, "Stormwind City")], "an NPC: the usual radius")
        self.assertEqual(ahead(20, capitals=None), [(20, None, "Stormwind City")], "without the capital rule")

    def test_state(self):
        m = self.mem(self.beast(), dict(mob("Agent Smith", BEAST, level=40, rank="elite"), kind="npc",
                                        zone="Stormwind City"), mob("Mor'Ladim", (0, 0, 0)))
        st = {s["name"]: (s["zone"], s["capital_places"]) for s in m.state(29, self.L, self.CAP)}
        self.assertEqual(st, {"Sewer Beast": ("Stormwind City", 1), "Agent Smith": ("Stormwind City", 0),
                              "Mor'Ladim": (None, 0)})
        self.assertEqual({s["name"]: s["capital_places"] for s in m.state(29, self.L)},
                         {"Sewer Beast": 0, "Agent Smith": 0, "Mor'Ladim": 0}, "without capitals")
        two = danger.Memory()
        two.learn([self.beast(zone="Elwynn Forest", pos=(-9000.0, 487.4, 60.0))], 0, 29, self.L, 1.0)
        two.learn([self.beast()], 0, 29, self.L, 3.0)
        two.learn([self.beast(zone="Elwynn Forest", pos=(-9100.0, 487.4, 60.0))], 0, 29, self.L, 2.0)
        self.assertEqual([(s["zone"], s["places"], s["capital_places"]) for s in two.state(29, self.L, self.CAP)],
                         [("Stormwind City", 3, 1)], "the zone of the place seen last (not the first or last kept)")


if __name__ == "__main__":
    unittest.main()
