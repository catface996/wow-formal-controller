"""lootplus.plan: corpse filter (3.6), not waking living mobs (3.7), the first looter's three rules and the later
looters (5.2, 11.1 items 5-6), drinking, the escort of Owenheal / Owenfrost, the summary line (7.1, 11.2).
python -m unittest discover -s lootplus/tests -t ."""
import unittest

from lootplus import plan
from lootplus.tests.support import ITEMS, cfg, inventory, objective, stack

CFG = cfg()
NOW = 10000.0
POS = {"Owentank": (0, 0, 0), "Owenlight": (2, 0, 0), "Owenheal": (-3, 0, 0), "Owenfrost": (-3, 2, 0),
       "Owenblade": (1, 2, 0)}


def member(pos, life="alive", free=10, age=10, auras=(), map_=0, **kw):
    m = {"pos": list(pos), "life": life, "alive": life == "alive", "map": map_, "combat": False,
         "bags": {"free": free, "total": 54, "age_s": age}, "auras": [{"name": a} for a in auras]}
    m.update(kw)
    return m


def record(mobs=(), corpses=(), **over):
    # Owentank (the main) 14 free: his usable 10 (free - 4, Supervisor msg_33068adefa11) as the others' 10
    members = {n: member(p, free=14 if n == "Owentank" else 10) for n, p in POS.items()}
    for n, m in over.items():
        members[n] = m
    return {"members": members, "mobs": list(mobs), "corpses": list(corpses)}


def corpse(cid, pos, can=("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"), looted=(), seen_by=None,
           owner=None, entry=100, name="Bluegill Forager", map_=0, rank="normal"):
    return {"id": cid, "entry": entry, "name": name, "pos": list(pos), "map": map_, "level": 20, "rank": rank,
            "loot_owner": owner, "can": list(can), "looted": list(looted),
            "seen_by": list(seen_by if seen_by is not None else POS)}


def mob(mid, pos, rank="normal", reaction="hostile", attacking=None, kind="creature", name="Murloc"):
    return {"id": mid, "name": name, "pos": list(pos), "rank": rank, "reaction": reaction, "kind": kind,
            "attacking": attacking, "target": {"id": "1", "name": attacking} if attacking else None}


def party_items(t=NOW - 60, **collect):
    return {"schema": 1, "members": {n: {"quests": {"t": t, "collect": list(c)}} for n, c in collect.items()}}


def needs(**collect):
    pi = party_items(**collect)
    return {n: plan.needs_of(pi, n, NOW, CFG["quests_max_age_s"]) for n in plan.MEMBERS}


class Filter(unittest.TestCase):
    def test_distance_map_party_done(self):
        rec = record(corpses=[corpse("a", (10, 0, 0)), corpse("b", (31, 0, 0)), corpse("c", (5, 0, 0), map_=1),
                              corpse("d", (3, 0, 0), can=()), corpse("e", (4, 0, 0)),
                              corpse("f", (2, 0, 0), can=(), looted=("Owentank",), owner="Owentank"),
                              corpse("g", (6, 0, 0), can=(), owner="Owenblade", seen_by=("Owenheal",))])
        out, skipped = plan.filter_corpses(rec, "Owentank", CFG, done_ids={"e"})
        self.assertEqual([c["id"] for c in out], ["g", "a"])              # nearest first
        self.assertEqual({s["id"]: s["why"] for s in skipped}, {"b": "离主力 31 码", "c": "别的地图"})

    def test_loot_yd_edge(self):
        rec = record(corpses=[corpse("a", (30, 0, 0))])
        self.assertEqual(len(plan.filter_corpses(rec, "Owentank", CFG)[0]), 1)
        self.assertEqual(len(plan.filter_corpses(rec, "Owentank", cfg(loot_yd=29))[0]), 0)

    def test_no_main(self):
        rec = record(corpses=[corpse("a", (3, 0, 0))])
        out, skipped = plan.filter_corpses(rec, "Nobody", CFG)
        self.assertEqual((out, skipped[0]["why"]), ([], "主力位置读不到"))


class Enemies(unittest.TestCase):
    """3.7: no living hostile near the corpse (20 yd; elite / rare elite / boss 40; after a big retreat 40 / 80),
    hostile NPCs too, mobs already on a party member left out."""

    def skip_of(self, mobs, recent=False, at=(10, 0, 0)):
        rec = record(mobs=mobs, corpses=[corpse("a", at)])
        out, skipped = plan.filter_corpses(rec, "Owentank", CFG, recent=recent)
        return skipped[0]["why"] if skipped else None

    def test_normal_20(self):
        self.assertIn("20 码内", self.skip_of([mob("m", (29, 0, 0))]))
        self.assertIsNone(self.skip_of([mob("m", (31, 0, 0))]))

    def test_big_ranks_twice(self):
        for rank in ("elite", "rare_elite", "boss"):
            self.assertIn("40 码内", self.skip_of([mob("m", (45, 0, 0), rank=rank)]), rank)
            self.assertIsNone(self.skip_of([mob("m", (51, 0, 0), rank=rank)]), rank)
        self.assertIsNone(self.skip_of([mob("m", (35, 0, 0), rank="rare")]))

    def test_after_retreat_doubled(self):
        self.assertIn("40 码内", self.skip_of([mob("m", (45, 0, 0))], recent=True))
        self.assertIsNone(self.skip_of([mob("m", (51, 0, 0))], recent=True))
        self.assertIn("80 码内", self.skip_of([mob("m", (85, 0, 0), rank="elite")], recent=True))

    def test_hostile_npc_counts_neutral_does_not(self):
        self.assertIn("码内", self.skip_of([mob("m", (15, 0, 0), kind="npc", name="Deathguard")]))
        self.assertIsNone(self.skip_of([mob("m", (11, 0, 0), reaction="neutral")]))

    def test_mob_on_a_member_left_out(self):
        self.assertIsNone(self.skip_of([mob("m", (11, 0, 0), attacking="Owentank")]))

    def test_retreat_recent(self):
        self.assertTrue(plan.retreat_recent("retreating", None, NOW, CFG))
        self.assertTrue(plan.retreat_recent("idle", NOW - 59, NOW, CFG))
        self.assertFalse(plan.retreat_recent("idle", NOW - 61, NOW, CFG))
        self.assertFalse(plan.retreat_recent(None, None, NOW, CFG))


class Line(unittest.TestCase):
    """3.7's new check: no such mob within line_yd 12 of the straight walk from the looter to the corpse."""

    def test_path_past_a_mob(self):
        # corpse 25 yd north of Owentank; a mob 5 yd west of his walk, 15.8 yd from the corpse (line_yd 6 here)
        c = cfg(enemy_yd=5, line_yd=6)
        rec = record(mobs=[mob("m", (-5, 10, 0))], corpses=[corpse("a", (0, 25, 0))])
        self.assertIsNotNone(plan.line_reason([0, 0, 0], [0, 25, 0], rec["mobs"], c))
        kept = plan.filter_corpses(rec, "Owentank", c)[0]
        self.assertEqual(len(kept), 1)                             # the corpse itself is clear of it
        h = plan.first_looter(kept[0], rec, "Owentank", c)
        self.assertEqual(h["who"], "Owenlight")                    # Owentank's and Owenblade's walks pass the mob
        self.assertIsNone(plan.line_reason([0, 0, 0], [0, 25, 0], [mob("m", (13, 12, 0))], CFG))

    def test_only_who_sees_can_is_first(self):
        """5.2 / review-lootplus-design-followup item 3: without a loot_owner only a member who sees the corpse's can
        is the first looter; one who does not see it (or does not see the corpse at all) is never picked. The beast
        of the review: only Owenheal's own quest share is on it, the tank sees it without can."""
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=("Owentank",))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owentank")
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=("Owenheal",), seen_by=("Owentank", "Owenheal"))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenheal")
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=("Owenheal",), seen_by=("Owenheal",))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenheal",
                         "Owenblade, nearest, does not see it: not picked")
        drops = {"100": {"3716": {"per_person": False}}}
        nd = needs(Owenfrost=[objective(559, 3716, 1, 10)], Owenheal=[objective(559, 3716, 5, 10)])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenheal", "drops"), "rule 2 too: Owenfrost does not see can")
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=())])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["why"], "没有能拾取的人")

    def test_elite_and_retreat_double(self):
        mobs = [mob("m", (20, 12, 0), rank="elite")]
        self.assertIsNotNone(plan.line_reason([0, 0, 0], [0, 25, 0], mobs, CFG))
        self.assertIsNone(plan.line_reason([0, 0, 0], [0, 25, 0], mobs[:0] + [mob("m", (20, 12, 0))], CFG))
        self.assertIsNotNone(plan.line_reason([0, 0, 0], [0, 25, 0], [mob("m", (20, 12, 0))], CFG, recent=True))
        self.assertIsNone(plan.line_reason([0, 0, 0], [0, 25, 0], [mob("m", (25, 12, 0))], CFG, recent=True))

    def test_segment_end(self):
        self.assertAlmostEqual(plan.seg_dist([0, 30, 0], [0, 0, 0], [0, 25, 0]), 5.0)
        self.assertAlmostEqual(plan.seg_dist([3, -4, None], [0, 0, 0], [0, 25, 0]), 5.0)


class Reach(unittest.TestCase):
    def test_walk_yd_and_floor(self):
        far = member((-40, 0, 0))
        self.assertEqual(plan.reach_reason(far, corpse("a", (-5, 0, 0)), CFG), "离他 35 码")
        self.assertIn("别的楼层", plan.reach_reason(member((0, 0, 0)), corpse("a", (3, 0, 6)), CFG))
        self.assertIsNone(plan.reach_reason(member((0, 0, 0)), corpse("a", (3, 0, 5)), CFG))
        self.assertIsNone(plan.reach_reason(member((0, 0, None)), corpse("a", (3, 0, 50)), CFG))

    def test_other_floor_picks_someone_else(self):
        rec = record(corpses=[corpse("a", (1, 1, 8))], Owenlight=member((3, 0, 8)), Owenblade=member((1, 2, 7)))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual(h["who"], "Owenblade")                    # Owentank is 8 yd below it, Owenlight farther

    def test_member_state(self):
        self.assertEqual(plan.member_reason(member((0, 0, 0), life="dead")), "dead")
        self.assertEqual(plan.member_reason(member((0, 0, 0), flying=True)), "在飞 / 在船上")
        self.assertEqual(plan.member_reason(None), "不在记录里")
        self.assertIsNone(plan.member_reason(member((0, 0, 0))))


class FirstLooter(unittest.TestCase):
    def test_rule1_loot_owner(self):
        """Group / round robin (config.loot_method, Supervisor msg_bba252347100): the corpse is its loot_owner's, he
        is the first looter. Master loot (review-lootplus-1b item 2): the config's master looter (default Owentank),
        never the loot_owner (the first to hit); one not in the party closes it."""
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenheal")])
        for m in ("group", "round_robin", "need_before_greed"):
            h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method=m)
            self.assertEqual((h["who"], h["rule"]), ("Owenheal", "owner"), m)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="master")
        self.assertEqual((h["who"], h["rule"]), ("Owentank", "master"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", cfg(master_looter="Owenblade"), method="master")
        self.assertEqual((h["who"], h["rule"]), ("Owenblade", "master"))
        self.assertIn("拾取者 Stranger 不在队伍里", plan.first_looter(rec["corpses"][0], rec, "Owentank",
                                                               cfg(master_looter="Stranger"), method="master")["why"])
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Stranger")])
        self.assertIn("不在队伍里", plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="group")["why"])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="master")["who"], "Owentank")
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenheal")], Owenheal=member((-3, 0, 0), life="dead"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="group")
        self.assertIsNone(h["who"])
        self.assertIn("Owenheal", h["why"])

    def test_corpse_owner(self):
        """12.6 / review-lootplus-1b item 2: nobody's on a free for all (the default), the master looter's on master
        loot, the loot_owner's on group / round robin / need before greed."""
        c = {"loot_owner": "Owenfrost"}
        self.assertEqual([plan.corpse_owner(c, m, CFG) for m in (None, "free_for_all", "master", "group", "round_robin",
                                                                  "need_before_greed")],
                         [None, None, "Owentank", "Owenfrost", "Owenfrost", "Owenfrost"])
        self.assertEqual(plan.corpse_owner({}, "master", cfg(master_looter="Owenlight")), "Owenlight")
        self.assertIsNone(plan.corpse_owner({"loot_owner": None}, "group", CFG))

    def test_free_for_all_never_looks_at_the_loot_owner(self):
        """Phase 1a (13:07-13:57, 13 corpse lines all rule owner): on a free for all the record's loot_owner is the
        first to hit; the first looter is picked by can and 5.2's rules, the owner is no rule (the default method
        too)."""
        rec = record(corpses=[corpse("a", (1.5, 0, 0), owner="Owenheal")])
        for m in (None, "free_for_all"):
            h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method=m)
            self.assertEqual((h["who"], h["rule"]), ("Owenlight", "near_free"), m)   # equal free: the tank side
        rec = record(corpses=[corpse("a", (1.5, 0, 0), owner="Owenheal", can=("Owenfrost",))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenfrost",
                         "only who sees can, the owner or not")
        rec = record(corpses=[corpse("a", (1.5, 0, 0), owner="Stranger")])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenlight")

    def test_stv_tank_full_the_one_with_room_who_sees_can(self):
        """The STV leopards (2026-12-09, free for all, loot_owner Owentank, his bags full; Owenlight 4 free, Owenheal
        13, Owenblade 9, Owenfrost 0): Owenheal (the most free within 15 yd, no escort: Supervisor msg_06691eefe720;
        before, the tank side's nearest with room, Owenlight) is first; on master loot the corpse
        is the master looter's (Owentank, the config's), and with his bags full nobody loots it (loot+ never destroys
        an item, Supervisor msg_6391c15f140f: "包满：尸体归 Owentank", full)."""
        free = {"Owentank": 0, "Owenlight": 4, "Owenheal": 13, "Owenfrost": 0, "Owenblade": 9}
        over = {n: member(POS[n], free=f) for n, f in free.items()}
        rec = record(corpses=[corpse("a", (0.5, 0.2, 0), owner="Owentank")], **over)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="free_for_all")
        self.assertEqual((h["who"], h["rule"], h["why"]), ("Owenheal", "near_free", "选 Owenheal：空格 13 最多（15 码内）"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="master")
        self.assertEqual(h, {"who": None, "why": "包满：尸体归 Owentank", "full": True})
        rec["members"]["Owentank"] = member(POS["Owentank"], free=2)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="master")
        self.assertEqual((h["who"], h["rule"]), ("Owentank", "master"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="group")
        self.assertEqual((h["who"], h["rule"]), ("Owentank", "owner"))
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, method="group",
                                           free={"Owentank": 1})["why"], "包满：尸体归 Owentank")

    def test_room_first_then_not_known_and_never_one_short(self):
        """5.3 (Supervisor msg_bba252347100, msg_6391c15f140f): the free for all's first looter is one with room: free
        slots known and enough (tier 0), then not known (tier 1); one known to be short is never picked (no clearing:
        loot+ never destroys an item); each rule in that order: a single-drop quest item's lowest have / need with
        room beats the nearest with room, and the nearest with room beats a quest item's member without room."""
        drops = {"100": {"3716": {"per_person": False}}}
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)], Owenfrost=[objective(559, 3716, 6, 10)])
        rec = record(corpses=[corpse("a", (1.5, 0, 0))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)["who"], "Owenheal")
        rec = record(corpses=[corpse("a", (1.5, 0, 0))], Owenheal=member(POS["Owenheal"], age=900))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenfrost", "drops"), "known room before a room not known")
        rec = record(corpses=[corpse("a", (1.5, 0, 0))], Owenheal=member(POS["Owenheal"], free=1))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenfrost", "drops"), "the next quest item's member with room")
        rec = record(corpses=[corpse("a", (1.5, 0, 0))], Owenheal=member(POS["Owenheal"], free=1),
                     Owenfrost=member(POS["Owenfrost"], free=0))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenlight", "near_free"), "room before the quest rule")
        short = {n: member(POS[n], free=1) for n in plan.MEMBERS}
        short["Owenfrost"] = member(POS["Owenfrost"], age=900)                    # not known: he may have room
        rec = record(corpses=[corpse("a", (1.5, 0, 0))], **short)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenfrost", "drops"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual(h["who"], "Owenfrost", "not known before short, the tank side or not")
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, free={"Owenfrost": 0})
        self.assertEqual(h, {"who": None, "why": plan.FULL_WHY, "full": True}, "all short: nobody, no clearing")
        self.assertEqual(plan.FULL_WHY, "包满：没有空格够的人能捡")
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, free={"Owenblade": 5})
        self.assertEqual(h["who"], "Owenblade", "free given: over the record's")
        for t in (h, plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)):
            self.assertFalse({"clear", "purpose"} & set(t), "no clearing field in a task")

    def test_the_loot_method_a_reply_shows(self):
        """3.8: master_loot -> master, rolling -> group, a round_robin leftover -> round robin, else nothing; a
        conflict with the run's method, the leftovers below a threshold and need before greed's rolls being none."""
        self.assertEqual(plan.reply_method({"master_loot": [{"slot": 0}], "remaining": []}), "master")
        self.assertEqual(plan.reply_method({"rolling": [{"id": 1}]}), "group")
        self.assertEqual(plan.reply_method({"remaining": [{"id": 1, "reason": "bags_full"},
                                                          {"id": 2, "reason": "round_robin"}]}), "round_robin")
        self.assertIsNone(plan.reply_method({"items": [{"id": 1}], "remaining": [{"id": 2, "reason": "bags_full"}]}))
        self.assertIsNone(plan.reply_method(None))
        for method, shown, conflict in (("free_for_all", "round_robin", True), ("free_for_all", "master", True),
                                        ("free_for_all", "group", True), ("free_for_all", None, False),
                                        ("master", "master", False), ("master", "round_robin", False),
                                        ("master", "group", True), ("group", "round_robin", False),
                                        ("group", "master", True), ("need_before_greed", "group", False),
                                        ("round_robin", "round_robin", False), ("round_robin", "group", True)):
            self.assertEqual(plan.method_conflict(method, shown), conflict, (method, shown))

    def test_rule2_single_drop_quest_item_lowest_have_need(self):
        drops = {"100": {"3716": {"per_person": False}, "730": {"per_person": False}}}
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)], Owenfrost=[objective(559, 3716, 6, 10)],
                   Owentank=[objective(559, 3716, 9, 10)])
        rec = record(corpses=[corpse("a", (1, 0, 0))])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"], h["quest"]), ("Owenheal", "drops", True))
        # one per member: no first-looter preference, the nearest still / tank side
        per = {"100": {"3716": {"per_person": True}}}
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, per)["rule"], "near_free")
        # done objectives and unknown needs do not count
        nd = needs(Owenheal=[objective(559, 3716, 10, 10, done=True)])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)["rule"], "near_free")

    def test_rule2_ratio_not_count(self):
        drops = {"100": {"1015": {"per_person": False}}}
        nd = needs(Owenblade=[objective(90, 1015, 3, 4)], Owenlight=[objective(91, 1015, 5, 10)])
        rec = record(corpses=[corpse("a", (1, 0, 0))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)["who"], "Owenlight")

    def test_rule3_nearest_tank_side_first(self):
        rec = record(corpses=[corpse("a", (1, 1.5, 0))])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual((h["who"], h["rule"]), ("Owenblade", "near_free"))   # equal free: tank side, nearest
        rec = record(corpses=[corpse("a", (-3, 1, 0))])                  # next to Owenheal / Owenfrost
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owentank")

    def test_rule3_skips_drinking_dead_and_full(self):
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], Owenblade=member((1, 2, 0), auras=("Drink",)))
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owentank")
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], Owenblade=member((1, 2, 0), free=1))
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owentank")
        dead = {n: member(POS[n], life="dead") for n in plan.STILL}
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], **dead)
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenfrost")

    def test_rule3_nobody_with_room_is_nobody(self):
        """Supervisor msg_6391c15f140f: everyone full -> no first looter (full, the plan's skip says so); everyone's
        room not known -> the nearest goes as before."""
        full = {n: member(POS[n], free=0) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], **full)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual(h, {"who": None, "why": "包满：没有空格够的人能捡", "full": True})
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW)
        self.assertEqual((p["tasks"], p["skipped"]),
                         ([], [{"id": "a", "name": "Bluegill Forager", "why": "包满：没有空格够的人能捡", "full": True}]))
        stale = {n: member(POS[n], age=900) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], **stale)
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenblade")

    def test_nobody(self):
        dead = {n: member(POS[n], life="dead") for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 0, 0))], **dead)
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["why"], "没有能拾取的人")


class FirstLooterMostFree(unittest.TestCase):
    """Supervisor msg_06691eefe720 (small-6, the pick only): 1) the free for all's first looter is the one with the
    most free slots among the members within 15 yd of the corpse who need no escort there (free not known after every
    one known; equal free: the rule of before); nobody there: the rule of before (the nearest, an escort as needed);
    a single-drop quest item's have / need first as before. 2) The main with 4 free slots or fewer is no first
    looter, but for a quest item. 3) Each pick says why."""
    LIVE = {"Owentank": 2, "Owenlight": 16, "Owenheal": 23, "Owenfrost": 22, "Owenblade": 19}   # run 13's start line

    def rec(self, free, cpos=(1, 1, 0), pos=None, **over):
        ms = {n: member((pos or POS)[n], free=f) for n, f in free.items()}
        ms.update(over)
        return record(corpses=[corpse("a", cpos)], **ms)

    def pick(self, rec, main="Owentank", **kw):
        return plan.first_looter(rec["corpses"][0], rec, main, CFG, **kw)

    def test_the_most_free_within_15_yd(self):
        h = self.pick(self.rec({"Owentank": 8, "Owenlight": 16, "Owenheal": 22, "Owenfrost": 21, "Owenblade": 19}))
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owenheal", "near_free", "选 Owenheal：空格 22 最多（15 码内）；Owentank 空格 8，可用 4"))
        h = self.pick(self.rec({"Owentank": 30, "Owenlight": 16, "Owenheal": 22, "Owenfrost": 21, "Owenblade": 19}))
        self.assertEqual((h["who"], h["why"]), ("Owentank", "选 Owentank：空格 30，可用 26 最多（15 码内）"),
                         "the main's usable 26 the most")
        h = self.pick(self.rec({"Owentank": 8, "Owenlight": 19, "Owenheal": 12, "Owenfrost": 12, "Owenblade": 19}))
        self.assertEqual(h["who"], "Owenblade", "equal free: the rule of before (tank side, the nearest: 1.0 yd)")
        h = self.pick(self.rec({"Owentank": 8, "Owenlight": 12, "Owenheal": 19, "Owenfrost": 19, "Owenblade": 12},
                               cpos=(-3, 1.5, 0)))
        self.assertEqual(h["who"], "Owenfrost", "equal free among the two: the nearer")

    def test_free_not_known_after_every_one_known(self):
        stale = member(POS["Owenheal"], age=900)
        h = self.pick(self.rec({"Owentank": 12, "Owenlight": 5, "Owenfrost": 3, "Owenblade": 6}, Owenheal=stale))
        self.assertEqual((h["who"], h["why"]), ("Owentank", "选 Owentank：空格 12，可用 8 最多（15 码内）"))
        h = self.pick(self.rec({"Owentank": 3, "Owenlight": 2, "Owenfrost": 3, "Owenblade": 2}, Owenheal=stale))
        self.assertEqual(h["who"], "Owenfrost", "2 or 3 known: before Owenheal not known")
        unknown = {n: member(POS[n], age=900) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 1, 0), can=("Owenheal", "Owenfrost"))], **unknown)
        h = self.pick(rec)
        self.assertEqual((h["who"], h["rule"], h["why"]), ("Owenheal", "near_free", "选 Owenheal：空格读不到（15 码内）"))

    def test_free_not_known_within_15_yd_after_known_room_outside_it(self):
        """review-small5-small6-20261210 low 2 (its probe): the corpse 14 yd from the main; Owenlight 12 yd from it,
        his bag read 900 s old; Owenblade 26 yd, 19 free; Owenheal / Owenfrost 22 / 21 free but they need an escort
        there. The free-slot tier comes first across the rules: Owenblade (known room, the rule of before), not
        Owenlight (33eeb04: "选 Owenlight：空格读不到（15 码内）"). Nobody's room known: Owenlight as before."""
        pos = dict(POS, Owenlight=(2, 0, 0), Owenblade=(-12, 0, 0))
        can = ("Owenlight", "Owenheal", "Owenfrost", "Owenblade")
        ms = {n: member(pos[n], free=f) for n, f in {"Owenheal": 22, "Owenfrost": 21, "Owenblade": 19}.items()}
        rec = record(corpses=[corpse("a", (14, 0, 0), can=can)], Owenlight=member(pos["Owenlight"], age=900), **ms)
        h = self.pick(rec)
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owenblade", "nearest", "选 Owenblade：15 码内不用陪走的人空格都读不到，选空格读得到的里最近的（26 码）"))
        stale = {n: member(pos[n], age=900) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (14, 0, 0), can=can)], **stale)
        h = self.pick(rec)
        self.assertEqual((h["who"], h["rule"], h["why"]), ("Owenlight", "near_free", "选 Owenlight：空格读不到（15 码内）"))
        drops = {"100": {"4875": {"per_person": False}}}
        nd = needs(Owenlight=[objective(1387, 4875, 3, 15)])
        rec = record(corpses=[corpse("a", (14, 0, 0), can=can)], Owenlight=member(pos["Owenlight"], age=900), **ms)
        self.assertEqual(self.pick(rec, needs=nd, drops=drops)["who"], "Owenblade",
                         "the quest rule with his room not known: after known room too (as 5.3 before small-6)")

    def test_15_yd_and_no_escort(self):
        """Within 15 yd counts (15.0 does, 15.1 not); Owenheal / Owenfrost on a corpse more than escort_yd (4) from
        the main need an escort: not in this rule (the most free of the others goes)."""
        pos = dict(POS, Owenlight=(1, 0, 0), Owenblade=(0.9, 0, 0))
        free = {"Owentank": 8, "Owenlight": 10, "Owenheal": 22, "Owenfrost": 21, "Owenblade": 19}
        h = self.pick(self.rec(free, cpos=(16, 0, 0), pos=pos))
        self.assertEqual((h["who"], h["rule"]), ("Owenlight", "near_free"), "Owenlight 15.0 yd, Owenblade 15.1 yd")
        h = self.pick(self.rec(free, cpos=(6, 0, 0)))
        self.assertEqual((h["who"], h["why"]), ("Owenblade", "选 Owenblade：空格 19 最多（15 码内）；Owentank 空格 8，可用 4"),
                         "6 yd from the main: Owenheal / Owenfrost would need an escort")
        h = self.pick(self.rec(free, cpos=(4, 0, 0)))
        self.assertEqual(h["who"], "Owenheal", "4 yd from the main: no escort")

    def test_nobody_within_15_yd_the_rule_of_before(self):
        free = {"Owentank": 8, "Owenlight": 10, "Owenheal": 22, "Owenfrost": 21, "Owenblade": 19}
        h = self.pick(self.rec(free, cpos=(25, 0, 0)))
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owenlight", "nearest",
                          "选 Owenlight：15 码内没有不用陪走的人能拾，选最近的（23 码）；Owentank 空格 8，可用 4"))
        h = self.pick(self.rec(free, cpos=(-20, 0, 0)))
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owentank", "nearest",
                          "选 Owentank：15 码内没有不用陪走的人能拾，选最近的（20 码）；Owentank 空格 8，可用 4"),
                         "the tank side first (Owenheal 17 yd, Owentank 20)")
        rec = record(corpses=[corpse("a", (6, 0, 0), can=("Owenheal", "Owenfrost"))],
                     **{n: member(POS[n], free=f) for n, f in free.items()})
        h = self.pick(rec)
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owenheal", "nearest", "选 Owenheal：15 码内没有不用陪走的人能拾，选最近的（9 码，Owentank 陪走）"))
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW)
        self.assertEqual([(t["who"], t["escort"], t["why"]) for t in p["tasks"]], [("Owenheal", "Owentank", h["why"])])

    def test_the_quest_rule_first(self):
        drops = {"100": {"4875": {"per_person": False}}}
        nd = needs(Owenlight=[objective(1387, 4875, 3, 15)], Owenfrost=[objective(1387, 4875, 9, 15)])
        h = self.pick(self.rec(self.LIVE), needs=nd, drops=drops)
        self.assertEqual((h["who"], h["rule"], h["quest"], h["why"]),
                         ("Owenlight", "drops", True, "选 Owenlight：任务物品 Q1387 3/15 最低"))
        h = self.pick(self.rec(self.LIVE, cpos=(25, 0, 0)), needs=nd, drops=drops)
        self.assertEqual((h["who"], h["rule"]), ("Owenlight", "drops"), "nobody within 15 yd: the quest rule first too")
        # Supervisor msg_adabd22f49ee (a): a full quest (have >= need, done not yet set) is no reason for the rule
        full = needs(Owenlight=[objective(1387, 4875, 15, 15)], Owenfrost=[objective(1387, 4875, 9, 15)])
        h = self.pick(self.rec(self.LIVE), needs=full, drops=drops)
        self.assertEqual((h["who"], h["why"]), ("Owenfrost", "选 Owenfrost：任务物品 Q1387 9/15 最低"))
        full = needs(Owenlight=[objective(1387, 4875, 15, 15)], Owenfrost=[objective(1387, 4875, 16, 15)])
        self.assertEqual(self.pick(self.rec(self.LIVE), needs=full, drops=drops)["rule"], "near_free")

    def test_the_main_keeps_4_slots(self):
        """Rule 2 (Supervisor msg_33068adefa11): the main (the run's, not a name) keeps 4 free slots: his usable ones
        (free - 4) are what the gate (min_free 2) and the ranking look at; the why says his free and usable slots; a
        quest item aside (his free as they are); nobody else: no pick, that why, full (given up for room)."""
        h = self.pick(self.rec({"Owentank": 4, "Owenlight": 3, "Owenheal": 2, "Owenfrost": 3, "Owenblade": 3}))
        self.assertEqual((h["who"], h["why"]),
                         ("Owenblade", "选 Owenblade：空格 3 最多（15 码内）；Owentank 空格 4，可用 0 < 2，主力不拾"))
        h = self.pick(self.rec({"Owentank": 5, "Owenlight": 3, "Owenheal": 2, "Owenfrost": 3, "Owenblade": 3}))
        self.assertEqual((h["who"], h["why"]),
                         ("Owenblade", "选 Owenblade：空格 3 最多（15 码内）；Owentank 空格 5，可用 1 < 2，主力不拾"),
                         "5 free: usable 1, below min_free (33eeb04: the main, 5 the most)")
        h = self.pick(self.rec({"Owentank": 6, "Owenlight": 3, "Owenheal": 2, "Owenfrost": 3, "Owenblade": 5}))
        self.assertEqual((h["who"], h["why"]), ("Owenblade", "选 Owenblade：空格 5 最多（15 码内）；Owentank 空格 6，可用 2"),
                         "the ranking by usable: 2 < 5 (33eeb04: the main, 6 > 5)")
        h = self.pick(self.rec({"Owentank": 6, "Owenlight": 1, "Owenheal": 1, "Owenfrost": 1, "Owenblade": 1}))
        self.assertEqual((h["who"], h["why"]), ("Owentank", "选 Owentank：空格 6，可用 2 最多（15 码内）"),
                         "usable 2 = min_free: he may")
        h = self.pick(self.rec(self.LIVE, cpos=(4.6, 0, 0)))
        self.assertEqual((h["who"], h["why"]),
                         ("Owenblade", "选 Owenblade：空格 19 最多（15 码内）；Owentank 空格 2，可用 0 < 2，主力不拾"),
                         "live run 13")
        h = self.pick(self.rec({"Owentank": 4, "Owenlight": 3, "Owenheal": 2, "Owenfrost": 3, "Owenblade": 3},
                               cpos=(25, 0, 0)))
        self.assertEqual((h["who"], h["rule"]), ("Owenlight", "nearest"), "not by the rule of before either")
        only = record(corpses=[corpse("a", (1, 1, 0), can=("Owentank",))], Owentank=member(POS["Owentank"], free=4))
        why = "Owentank 空格 4，可用 0 < 2，主力不拾"
        self.assertEqual(self.pick(only), {"who": None, "why": why, "full": True})
        p = plan.plan_run(only, "Owentank", CFG, now=NOW)
        self.assertEqual((p["tasks"], p["skipped"]),
                         ([], [{"id": "a", "name": "Bluegill Forager", "why": why, "full": True}]))
        drops = {"100": {"4875": {"per_person": False}}}
        nd = needs(Owentank=[objective(1387, 4875, 3, 15)])
        h = self.pick(only, needs=nd, drops=drops)
        self.assertEqual((h["who"], h["rule"], h["why"]),
                         ("Owentank", "drops", "选 Owentank：任务物品 Q1387 3/15 最低（Owentank 空格 4，可用 0，任务物品不留 4 格）"),
                         "a quest item: he goes, his free as they are")
        h = self.pick(self.rec({"Owentank": 3, "Owenlight": 3, "Owenheal": 2, "Owenfrost": 3, "Owenblade": 2}),
                      main="Owenlight")
        self.assertEqual((h["who"], h["why"]),
                         ("Owentank", "选 Owentank：空格 3 最多（15 码内）；Owenlight 空格 3，可用 0 < 2，主力不拾"),
                         "the run's main (Owenlight, 3) keeps his; Owentank is no main here")
        self.assertEqual(self.pick(only, free={"Owentank": 1}), {"who": None, "why": plan.FULL_WHY, "full": True})
        unknown = record(corpses=[corpse("a", (1, 1, 0), can=("Owentank",))],
                         Owentank=member(POS["Owentank"], age=900))
        h = self.pick(unknown)
        self.assertEqual((h["who"], h["why"]), ("Owentank", "选 Owentank：空格读不到（15 码内）"),
                         "his free slots not known: no reason to keep him")
        drink = self.rec({"Owentank": 8, "Owenlight": 3, "Owenheal": 22, "Owenfrost": 3, "Owenblade": 3},
                         Owenheal=member(POS["Owenheal"], free=22, auras=("Drink",)))
        self.assertEqual(self.pick(drink)["who"], "Owentank", "drinking: not in the rule (as before)")
        self.assertEqual([plan.usable_free(n, "Owentank", f) for n, f in
                          (("Owentank", 10), ("Owentank", 3), ("Owentank", None), ("Owenheal", 3))], [6, 0, None, 3])

    def test_the_main_kept_and_the_others_full(self):
        rec = self.rec({"Owentank": 3, "Owenlight": 1, "Owenheal": 0, "Owenfrost": 1, "Owenblade": 0})
        self.assertEqual(self.pick(rec), {"who": None, "why": "Owentank 空格 3，可用 0 < 2，主力不拾；包满：没有空格够的人能捡",
                                          "full": True})

    def test_another_loot_method_is_as_before(self):
        rec = self.rec({"Owentank": 3, "Owenlight": 16, "Owenheal": 23, "Owenfrost": 22, "Owenblade": 19})
        h = self.pick(rec, method="master")
        self.assertEqual((h["who"], h["rule"], h["why"]), ("Owentank", "master", "选 Owentank：尸体归他（master）"),
                         "master loot: the corpse is the master looter's, his 3 free slots or not")


class AfterLooters(unittest.TestCase):
    def after(self, c, rec=None, nd=None, **kw):
        return plan.after_looters(c, "Owentank", rec or record(), "Owentank", CFG, {} if nd is None else nd, **kw)

    def test_can_and_needs(self):
        """Supervisor msg_adabd22f49ee (b): can alone sends nobody. No drop table for this kind of mob (the learning
        period): one with an open collect objective goes (Owenheal, rule learn); needs empty or not known: not, each
        with why."""
        nd = needs(Owenheal=[objective(290, 7498, 0, 1)], Owenfrost=[], Owenlight=[], Owentank=[objective(1, 2, 0, 1)])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenblade", "Owentank"))
        r = self.after(c, nd=nd, remaining=[878], items=ITEMS)
        self.assertEqual((r["manual"], r["wait"], r["closed"], r["skipped"]), ([], [], False, []))
        self.assertEqual([(t["who"], t["kind"], t["rule"], t["quest"], t["why"]) for t in r["tasks"]],
                         [("Owenheal", "own", "learn", False,
                           "派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到），他有没完成的收集任务")])
        self.assertEqual(r["not_sent"], [{"who": "Owenfrost", "why": "不派：没有没完成的收集任务（剩下的东西不在禁止名单的类别里）"},
                                         {"who": "Owenblade", "why": "不派：任务日志读不到（剩下的东西不在禁止名单的类别里）"}])

    def test_only_the_drop_table_s_per_person_items_or_the_learning_period(self):
        """(b): a per-person item of this kind he needs (have < need): rule per_person; per-person items known but
        none he needs: not sent; no per-person item after 3 corpses in a row tried: the learning period is over, not
        sent; 2 in a row: still learnt; a full quest (have >= need) is no need; no entry: nothing to learn."""
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        nd = needs(Owenheal=[objective(559, 3716, 4, 10, name="Murloc Head")])
        per = {"100": {"3716": {"per_person": True}}}
        r = self.after(c, nd=nd, drops=per, items=ITEMS)
        self.assertEqual([(t["who"], t["rule"], t["quest"], t["why"]) for t in r["tasks"]],
                         [("Owenheal", "per_person", True, "派 Owenheal：掉落表记着这种怪按人掉 Murloc Head，他需要（Q559 4/10）")])
        other = {"100": {"730": {"per_person": True}, "3716": {"per_person": False}}}
        self.assertEqual(self.after(c, nd=nd, drops=other, items=ITEMS)["not_sent"],
                         [{"who": "Owenheal", "why": "不派：掉落表里这种怪按人掉的东西他都不需要"}])
        over = {"100": {"3716": {"per_person": False}, "_learn": {"misses": 3}}}
        self.assertEqual(self.after(c, nd=nd, drops=over, items=ITEMS)["not_sent"],
                         [{"who": "Owenheal", "why": "不派：这种怪没有按人掉的东西（连续 3 具没人拾到，学习期已过）"}])
        two = {"100": {"3716": {"per_person": False}, "_learn": {"misses": 2}}}
        self.assertEqual([t["rule"] for t in self.after(c, nd=nd, drops=two, items=ITEMS)["tasks"]], ["learn"])
        full = needs(Owenheal=[objective(559, 3716, 10, 10)])
        for d in (per, {}):
            self.assertEqual(self.after(c, nd=full, drops=d, items=ITEMS)["not_sent"],
                             [{"who": "Owenheal", "why": "不派：没有没完成的收集任务"}], d)
        self.assertEqual(self.after(dict(c, entry=None), nd=nd, items=ITEMS)["not_sent"],
                         [{"who": "Owenheal", "why": "不派：不知道是哪种怪（没有 entry），学不了掉落表"}])
        self.assertEqual((plan.learning({}, 100), plan.learning(two, 100), plan.learning(over, 100),
                          plan.learning(per, 100), plan.learning({}, None)), (True, True, False, False, False))
        # review-small5-small6-20261210 low 4: this run's corpses already sent for learning count too
        self.assertEqual([plan.learning({}, 100, k) for k in range(4)] + [plan.learning(two, 100, 1)],
                         [True, True, True, False, False])
        one = {"100": {"3716": {"per_person": False}, "_learn": {"misses": 1}}}
        r = self.after(c, nd=nd, drops=one, items=ITEMS, learn_sent=1)
        self.assertEqual([(t["rule"], t["why"]) for t in r["tasks"]],
                         [("learn", "派 Owenheal：学习期（这种怪还没学到按人掉的东西，已连续 1/3 具没人拾到，这一轮已派 1 具），"
                                    "他有没完成的收集任务")])
        self.assertEqual(self.after(c, nd=nd, drops=one, items=ITEMS, learn_sent=2)["not_sent"],
                         [{"who": "Owenheal", "why": "不派：学习期的 3 具这一轮已派满（连续 1 具没人拾到，这一轮又派了 2 具）"}])
        self.assertEqual((plan.learn_misses(over, 100), plan.per_person_ids(other, 100), plan.single_drops(over, 100),
                          plan.drop_ids(over, 100)), (3, {730}, {3716}, {3716}), "the _learn key is no item")

    def test_a_new_collection_quest_after_the_period_closed(self):
        """Supervisor msg_32f5906e5ee8 A: open_set is the party's open collect objectives ("member:quest:item", a
        quest log not known adds none, a full one is not open); learn_new: the ones not in the set recorded when the
        period closed by its misses: a new quest, a new item, the same quest taken by another member, each only for an
        item this kind's drop table has shown (Supervisor msg_73237288b14f, review-small5-small6-followup-20261210 low
        4: 2000 and 3000 recorded, 2001 not: no reopening for it, nor by another kind's record); nothing new, the
        period not closed, a per-person item known, or no set recorded (closed before this rule): none."""
        nd = needs(Owenheal=[objective(1, 2000, 1, 5)], Owenfrost=[objective(1, 2000, 5, 5)])
        self.assertEqual(plan.open_set(nd), ["Owenheal:1:2000"], "Owenfrost's is full, the others not known")
        seen = {"2000": {"per_person": False}, "3000": {"per_person": False}}
        closed = {"100": dict(seen, _learn={"misses": 3, "open": ["Owenheal:1:2000"]})}
        self.assertEqual(plan.learn_new(closed, 100, nd), [])
        for more, want in (([objective(7, 3000, 0, 2)], ["Owenblade:7:3000"]),
                           ([objective(1, 2000, 0, 5)], ["Owenblade:1:2000"])):
            nd2 = needs(Owenheal=[objective(1, 2000, 1, 5)], Owenblade=more)
            self.assertEqual(plan.learn_new(closed, 100, nd2), want, want)
            self.assertEqual(plan.learn_new({"100": dict(seen, _learn={"misses": 2, "open": []})}, 100, nd2), [],
                             "not closed")
            self.assertEqual(plan.learn_new({"100": dict(seen, _learn={"misses": 3})}, 100, nd2), [], "no set recorded")
            per = {"100": dict(seen, _learn={"misses": 3, "open": []}, **{"2000": {"per_person": True}})}
            self.assertEqual(plan.learn_new(per, 100, nd2), [], "learnt: a per-person item known")
            self.assertEqual(plan.learn_new(closed, None, nd2), [])
            self.assertEqual(plan.learn_new({"100": {"_learn": {"misses": 3, "open": ["Owenheal:1:2000"]}}}, 100, nd2),
                             [], "no item of this kind recorded: no reopening")
        nd3 = needs(Owenheal=[objective(1, 2001, 1, 5)], Owenblade=[objective(7, 3000, 0, 2)])
        self.assertEqual(plan.learn_new(closed, 100, nd3), ["Owenblade:7:3000"], "2001 never dropped by this kind: not it")
        nd4 = needs(Owenheal=[objective(1, 2001, 1, 5)])
        self.assertEqual(plan.learn_new(closed, 100, nd4), [], "only an item it never dropped: no reopening")
        self.assertEqual(plan.learn_new(dict(closed, **{"200": {"2001": {"per_person": False}}}), 100, nd4), [],
                         "another kind's record of it does not count")
        self.assertEqual(plan.learn_new({"100": dict(closed["100"], **{"2001": {"per_person": False}})}, 100, nd4),
                         ["Owenheal:1:2001"], "once this kind's table shows it")
        self.assertEqual((plan.learn_reopened({"100": {"_learn": {"misses": 0, "reopened": ["x"]}}}, 100),
                          plan.learn_reopened(closed, 100)), (["x"], None))

    def test_quest_only_with_proof(self):
        """5.2 (review-lootplus-design-followup item 11): a later looter's task is a quest one (it cuts his drink)
        only when the drop table has seen this entry drop an item of his needs or the first looter's remaining holds
        one; needs alone (the can may be a gray leftover): not. Needs not known: not sent at all (msg_adabd22f49ee)."""
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)], Owenfrost=[objective(559, 3716, 6, 10)])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenblade"))
        r = self.after(c, nd=nd, remaining=[878], items=ITEMS)
        self.assertEqual({t["who"]: t["quest"] for t in r["tasks"]}, {"Owenheal": False, "Owenfrost": False})
        drops = {"100": {"3716": {"per_person": True}}}
        r = self.after(c, nd=nd, remaining=[878], items=ITEMS, drops=drops)
        self.assertEqual({t["who"]: t["quest"] for t in r["tasks"]}, {"Owenheal": True, "Owenfrost": True})
        r = self.after(c, nd=nd, remaining=[3716, 878], items=ITEMS)
        self.assertEqual({t["who"]: (t["quest"], t["rule"]) for t in r["tasks"]},
                         {"Owenheal": (True, "learn"), "Owenfrost": (True, "learn"), "Owenblade": (False, "rest")},
                         "the quest item left is worth a walk: the rest to one not sent (needs not known)")
        drops = {"999": {"3716": {"per_person": True}}}                     # another kind of mob
        self.assertFalse(self.after(c, nd=nd, remaining=[878], items=ITEMS, drops=drops)["tasks"][0]["quest"])

    def test_empty_needs_go_only_for_forbidden_kinds_most_free(self):
        nd = needs(Owenheal=[], Owenfrost=[], Owenlight=[], Owenblade=[], Owentank=[])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenlight"))
        rec = record(Owenfrost=member(POS["Owenfrost"], free=12), Owenlight=member(POS["Owenlight"], free=3))
        r = self.after(c, rec, nd, remaining=[4306], items=ITEMS)
        self.assertEqual([(t["who"], t["rule"]) for t in r["tasks"]], [("Owenfrost", "rest")])
        self.assertEqual(self.after(c, rec, nd, remaining=[2251], items=ITEMS)["tasks"], [])
        self.assertEqual(self.after(c, rec, nd, remaining=[], items=ITEMS)["tasks"], [])

    def test_the_main_s_usable_slots_for_the_rest_and_his_own_share(self):
        """Supervisor msg_33068adefa11: the rest goes to the most usable free slots, the main's being free - 4 (the
        review's probe: the main 3, the others 1-2: not the main); free given: over the record's; his own share's why
        has his free and usable slots (whether it fits is the runner's _room), his per-person quest share's says it
        takes them as they are (review-small5-small6-followup-20261210 medium 1: RAW_FREE_RULES)."""
        nd = needs(Owenheal=[], Owenfrost=[], Owenlight=[], Owenblade=[], Owentank=[])
        c = corpse("a", (1, 0, 0), can=("Owentank", "Owenheal", "Owenfrost"))
        rec = record(Owentank=member(POS["Owentank"], free=3), Owenheal=member(POS["Owenheal"], free=1),
                     Owenfrost=member(POS["Owenfrost"], free=2))
        r = plan.after_looters(c, "Owenblade", rec, "Owentank", CFG, nd, remaining=[4306], items=ITEMS)
        self.assertEqual([(t["who"], t["rule"], t["why"]) for t in r["tasks"]],
                         [("Owenfrost", "rest", "派 Owenfrost：剩下的东西值得捡，他空格最多；Owentank 空格 3，可用 0")],
                         "33eeb04: Owentank (3, the most)")
        r = plan.after_looters(c, "Owenblade", rec, "Owentank", CFG, nd, remaining=[4306], items=ITEMS,
                               free={"Owentank": 9})
        self.assertEqual([(t["who"], t["why"]) for t in r["tasks"]],
                         [("Owentank", "派 Owentank：剩下的东西值得捡，他可用空格最多；Owentank 空格 9，可用 5")], "free given")
        per = {"100": {"3716": {"per_person": True}}}
        nd = needs(Owentank=[objective(559, 3716, 4, 10, name="Murloc Head")])
        r = plan.after_looters(c, "Owenblade", rec, "Owentank", CFG, nd, items=ITEMS, drops=per)
        self.assertEqual([(t["who"], t["rule"], t["why"]) for t in r["tasks"]],
                         [("Owentank", "per_person",
                           "派 Owentank：掉落表记着这种怪按人掉 Murloc Head，他需要（Q559 4/10）；Owentank 空格 3，可用 0，"
                           "任务物品不留 4 格")])
        self.assertEqual((plan.RAW_FREE_RULES, plan.usable_free("Owentank", "Owentank", 3)),
                         (("drops", "per_person", "master", "owner"), 0), "learn and rest keep free - 4")
        r = plan.after_looters(c, "Owenblade", rec, "Owentank", CFG, nd, items=ITEMS)
        self.assertEqual([(t["who"], t["rule"], t["why"]) for t in r["tasks"]],
                         [("Owentank", "learn", "派 Owentank：学习期（这种怪还没学到按人掉的东西，已连续 0/3 具没人拾到），"
                                                "他有没完成的收集任务；Owentank 空格 3，可用 0")])

    def test_first_and_done_left_out(self):
        nd = needs(**{n: [objective(1, 2, 0, 1)] for n in plan.MEMBERS})       # all open: the learning period
        r = self.after(corpse("a", (1, 0, 0)), nd=nd, done={"Owenheal"})
        self.assertEqual([t["who"] for t in r["tasks"]], ["Owenlight", "Owenfrost", "Owenblade"])

    def test_own_share_space(self):
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)])
        rec = record(Owenheal=member(POS["Owenheal"], free=0))
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        self.assertIsNone(self.after(c, rec, nd, items=ITEMS)["tasks"][0]["partial"])
        inv = {"Owenheal": inventory(stack(3716, count=4))}
        r = self.after(c, rec, nd, items=ITEMS, inventories=inv)
        self.assertTrue(r["tasks"][0]["partial"])                  # a stack of 4 / 20 Murloc Heads: no slot needed

    def test_unreachable_skipped(self):
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        r = self.after(c, record(Owenheal=member((-3, 0, 0), life="dead")))
        self.assertEqual((r["tasks"], r["skipped"]), ([], [{"who": "Owenheal", "why": "dead"}]))

    def test_capped_leftovers_close_the_corpse(self):
        """5.2 (review-lootplus-design-followup item 4, msg_7de0ed53b6b9): a known rare+ bind-on-pickup leftover (or
        one of unknown quality / binding) would bind to whoever loots: the corpse is closed to everyone, the quest
        shares included; the manual entry has who 5.5 would give it to and the shares given up."""
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)], Owenfrost=[])
        drops = {"100": {"3716": {"per_person": True}}}
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenblade"), name="Murloc")
        for left in ([5201, 878], [424242]):
            r = self.after(c, nd=nd, remaining=left, items=ITEMS, drops=drops, suggest=lambda i: f"to-{i}")
            self.assertEqual((r["tasks"], r["closed"]), ([], True), left)
            self.assertEqual([s["who"] for s in r["skipped"]], ["Owenheal", "Owenfrost", "Owenblade"])
            self.assertEqual([(m["item"], m["corpse"], m["corpse_name"], m["suggest"]) for m in r["manual"]],
                             [(left[0], "a", "Murloc", f"to-{left[0]}")])
            self.assertEqual(r["manual"][0]["forgone"], [{"who": "Owenheal", "items": [3716]}],
                             "Owenfrost needs nothing, Owenblade's needs are not known")
        r = self.after(c, nd=nd, remaining=[5201], items=ITEMS)
        self.assertEqual((r["manual"][0]["suggest"], r["manual"][0]["forgone"]),
                         (None, [{"who": "Owenheal", "items": []}]), "no drop table: only the member")
        r = self.after(c, nd=nd, remaining=[5195, 878], items=ITEMS)   # green bind on pickup: not capped
        self.assertEqual(([(t["who"], t["rule"]) for t in r["tasks"]], r["manual"], r["closed"]),
                         ([("Owenheal", "learn"), ("Owenfrost", "rest")], [], False))   # Owenfrost: the green gear
        self.assertEqual(r["not_sent"], [{"who": "Owenblade", "why": "不派：任务日志读不到（剩下的东西给了 Owenfrost）"}])

    def test_waits_for_item_info(self):
        """5.2: a leftover not in the cache whose item_info is still to come: nobody goes yet; once it is known
        unreadable (no longer pending) the corpse is closed."""
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)])
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        r = self.after(c, nd=nd, remaining=[424242, 878], items=ITEMS, pending=[424242])
        self.assertEqual((r["tasks"], r["manual"], r["wait"], r["closed"]), ([], [], [424242], False))
        self.assertTrue(self.after(c, nd=nd, remaining=[424242], items=ITEMS)["closed"])


class Drinking(unittest.TestCase):
    def test_drinker_last_in_the_plan(self):
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenfrost"), corpse("b", (3, 0, 0))],
                     Owenfrost=member(POS["Owenfrost"], auras=("Drink",)))
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW, method="group")             # a loot_owner: his
        self.assertEqual([(t["corpse"], t["who"], t["drinking"]) for t in p["tasks"]],
                         [("b", "Owenlight", False), ("a", "Owenfrost", True)])

    def test_drink_step(self):
        q, money = {"quest": True}, {"quest": False}
        self.assertEqual(plan.drink_step(money, False, True, 0, CFG), "go")
        self.assertEqual(plan.drink_step(q, True, True, 30, CFG), "wait")      # the others first
        self.assertEqual(plan.drink_step(q, True, False, 19, CFG), "wait")
        self.assertEqual(plan.drink_step(q, True, False, 20, CFG), "go")       # a quest item cuts the drink
        self.assertEqual(plan.drink_step(money, True, False, 20, CFG), "skip")  # money does not

    def test_drinking_flag(self):
        self.assertTrue(plan.drinking({"auras": [{"name": "Refreshment"}]}))
        self.assertTrue(plan.drinking({"drinking": True}))
        self.assertFalse(plan.drinking({"auras": [{"name": "Arcane Intellect"}]}))


class Escort(unittest.TestCase):
    def test_follower_far_from_main(self):
        rec = record()
        self.assertEqual(plan.escort_for("Owenheal", [5, 0, 0], "Owentank", rec, CFG), "Owentank")
        self.assertIsNone(plan.escort_for("Owenheal", [4, 0, 0], "Owentank", rec, CFG))
        self.assertEqual(plan.escort_for("Owenfrost", [0, -6, 0], "Owentank", rec, CFG), "Owentank")
        self.assertIsNone(plan.escort_for("Owenblade", [20, 0, 0], "Owentank", rec, CFG))

    def test_plan_task_carries_escort(self):
        rec = record(corpses=[corpse("a", (-3, 9, 0), owner="Owenheal")])
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW, method="group")
        self.assertEqual((p["tasks"][0]["who"], p["tasks"][0]["escort"]), ("Owenheal", "Owentank"))

    def test_escorts_walk_checked(self):
        """The main walks along too: a mob next to its walk keeps Owenheal from that corpse."""
        rec = record(mobs=[mob("m", (-24, 6, 0))], corpses=[corpse("a", (-10, 14, 0), owner="Owenheal")],
                     Owenheal=member((-10, 0, 0)), Owentank=member((-30, 0, 0)))
        self.assertIsNone(plan.line_reason([-10, 0, 0], [-10, 14, 0], rec["mobs"], CFG))   # his own walk is clear
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", cfg(enemy_yd=5), method="group")
        self.assertIsNone(h["who"])
        self.assertIn("陪走的 Owentank", h["why"])


class Needs(unittest.TestCase):
    def test_needs_of(self):
        pi = party_items(Owenheal=[objective(559, 3716, 4, 10), objective(92, 1080, 8, 8, done=True)], Owenfrost=[])
        self.assertEqual(plan.needs_of(pi, "Owenheal", NOW, 1200),
                         {3716: [{"quest": 559, "title": "t", "name": "x", "have": 4, "need": 10}]})
        self.assertEqual(plan.needs_of(pi, "Owenfrost", NOW, 1200), {})
        self.assertIsNone(plan.needs_of(pi, "Owenblade", NOW, 1200))
        self.assertIsNone(plan.needs_of(party_items(t=NOW - 1201, Owenheal=[]), "Owenheal", NOW, 1200))


class Summary(unittest.TestCase):
    def test_design_example(self):
        run = {"n": 12, "why": "auto", "corpses": 3, "secs": 8.4,
               "got": [{"who": "Owentank", "gold": 37, "items": [{"id": 730, "name": "Murloc Eye", "count": 2}]},
                       {"who": "Owenheal", "items": [{"id": 3716, "name": "Murloc Head", "count": 1,
                                                      "quest": {"quest": 559, "have": 4, "need": 10}}]},
                       {"who": "Owenfrost", "items": [{"id": 3716, "name": "Murloc Head", "count": 1,
                                                       "quest": {"quest": 559, "have": 6, "need": 10}}]}],
               "skipped": [{"name": "Bluegill Forager", "who": "Owenblade", "why": "20 码内有活着的敌人"}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #12（自动，3 具，8.4 秒）：Owentank 37 铜、Murloc Eye x2；Owenheal Murloc Head（Q559 4→5/10）；"
                         "Owenfrost Murloc Head（Q559 6→7/10）；没拾取：Bluegill Forager（Owenblade：20 码内有活着的敌人）")

    def test_dry_run_unsure(self):
        run = {"n": 3, "why": "api", "corpses": 1, "dry_run": True,
               "unsure": [{"name": "Plate Helm", "to": "Owentank", "why": "没人能用"}]}
        self.assertEqual(plan.summary_text(run), "拾取 #3（演练，按请求，1 具）：拿不准：Plate Helm 给 Owentank（没人能用）")
        self.assertEqual(plan.summary_text({"n": 4, "why": "longmove", "corpses": 0}),
                         "拾取 #4（长途移动，0 具）：没捡到东西")

    def test_old_clearing_fields_say_nothing(self):
        """Supervisor msg_6391c15f140f: a run never has destroyed / sell lists any more; were they given, the summary
        says nothing of them (no 清理 / 会删 / 可以卖)."""
        run = {"n": 6, "why": "api", "corpses": 1,
               "destroyed": [{"who": "Owentank", "name": "Small Egg", "count": 3, "rule": "A3", "dry_run": True}],
               "sell": [{"who": "Owentank", "name": "Thick Murloc Scale", "count": 2}]}
        self.assertEqual(plan.summary_text(run), "拾取 #6（按请求，1 具）：没捡到东西")

    def test_the_need_for_a_vendor(self):
        """5.3 (Supervisor msg_6391c15f140f): nobody had room: the summary ends with the vendor text."""
        run = {"n": 7, "why": "auto", "corpses": 2,
               "skipped": [{"name": "Murloc", "who": None, "why": "包满：没有空格够的人能捡"}],
               "vendor": "需要卖店：五个人的空格都不够这次拾取（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、Owenblade 0）"}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #7（自动，2 具）：没拾取：Murloc（包满：没有空格够的人能捡）；需要卖店：五个人的空格都不够这次拾取"
                         "（要 2 格；Owentank 0、Owenlight 1、Owenheal 0、Owenfrost 0、Owenblade 0）")

    def test_manual_lines(self):
        run = {"n": 5, "why": "api", "corpses": 1,
               "manual": [{"item": 5201, "name": "Emberstone Staff", "corpse": "Defias Pirate", "suggest": "Owenheal"},
                          {"item": 424242, "name": None, "corpse": None, "suggest": None}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #5（按请求，1 具）：待人工分配：Emberstone Staff（尸体 Defias Pirate，建议给 Owenheal）；待人工分配：424242")

    def test_quest_text_and_money(self):
        self.assertEqual(plan.quest_text("Murloc Head", 559, 4, 10), "Murloc Head（Q559 4→5/10）")
        self.assertEqual(plan.quest_text("Murloc Head", 559, 9, 10, count=3), "Murloc Head（Q559 9→10/10）")
        self.assertEqual(plan.money_text(12345), "1 金 23 银 45 铜")
        self.assertEqual(plan.money_text(300), "3 银")
        self.assertEqual(plan.money_text(0), "")

    def test_match_quests_lowest_ratio(self):
        nd = {3716: [{"quest": 559, "have": 8, "need": 10}, {"quest": 560, "have": 1, "need": 10}]}
        got = plan.match_quests([{"id": 3716, "name": "Murloc Head", "count": 1}, {"id": 730, "name": "Murloc Eye"}],
                                nd)
        self.assertEqual(got[0]["quest"], {"quest": 560, "have": 1, "need": 10})
        self.assertNotIn("quest", got[1])


# the live item cache's fields (data/lootplus/items.json of 2026-12-10, read only) of the items in the live examples
LIVE_ITEMS = {2589: {"id": 2589, "name": "Linen Cloth", "class": "trade_goods", "quality": "common", "quality_id": 1},
              2672: {"id": 2672, "name": "Stringy Wolf Meat", "class": "trade_goods", "quality": "common",
                     "quality_id": 1},
              3299: {"id": 3299, "name": "Fractured Canine", "class": "misc", "quality": "poor", "quality_id": 0},
              6549: {"id": 6549, "name": "Soldier's Cloak", "class": "armor", "quality": "common", "quality_id": 1,
                     "slot": "back"}}


def marked(items, cache=LIVE_ITEMS):
    """A corpse line's items as the runner gives them to the summary (plan.item_marks from the item cache)."""
    return [dict(i, **plan.item_marks(i, cache)) for i in items]


class SummaryPerCorpse(unittest.TestCase):
    """Supervisor msg_beb3531da368 (display only): one part per corpse looted, "<who> 拾 <mob> (L<level>)：<money>、
    <items with counts>", equipment with its quality "[灰] / [白] / [绿] / [蓝] / [紫]"; parts joined with "；"; not
    looted: the reasons as before with the corpse's level; what is not known is left out (no "(L?)", no "[?]")."""

    def test_the_request_s_example(self):
        run = {"n": 5, "why": "auto", "corpses": 1, "secs": 2.0,
               "got": [{"who": "Owenblade", "corpse": "Worg", "id": "c1", "level": 18,
                        "items": [{"id": 1, "name": "Worg Fang", "count": 2},
                                  {"id": 2, "name": "Feral Leggings", "count": 1, "quality": 2, "class": "armor"}]}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #5（自动，1 具，2.0 秒）：Owenblade 拾 Worg (L18)：Worg Fang x2、[绿] Feral Leggings")

    def test_with_and_without_level(self):
        for level, want in ((18, "Worg (L18)"), (None, "Worg"), (0, "Worg"), (True, "Worg"), ("18", "Worg"),
                            (-3, "Worg"), (60, "Worg (L60)")):
            run = {"n": 1, "why": "api", "corpses": 1,
                   "got": [{"who": "Owentank", "corpse": "Worg", "id": "c1", "level": level, "gold": 5}]}
            self.assertEqual(plan.summary_text(run), f"拾取 #1（按请求，1 具）：Owentank 拾 {want}：5 铜", level)
        self.assertEqual(plan.corpse_text(None, 7, "1737"), "1737 (L7)", "no name: its id")
        self.assertEqual(plan.corpse_text(None), "?")

    def test_equipment_with_and_without_quality(self):
        tags = {0: "[灰] ", 1: "[白] ", 2: "[绿] ", 3: "[蓝] ", 4: "[紫] "}
        for cls in ("armor", "weapon"):
            for q, tag in tags.items():
                self.assertEqual(plan.quality_tag({"class": cls, "quality": q}), tag, (cls, q))
            for q in (None, 5, 6, -1, True, "2", 2.5, [2]):
                self.assertEqual(plan.quality_tag({"class": cls, "quality": q}), "", (cls, q))
        for cls in ("trade_goods", "misc", "quest", "consumable", None):
            self.assertEqual(plan.quality_tag({"class": cls, "quality": 2}), "", cls)
        run = {"n": 1, "why": "api", "corpses": 1,
               "got": [{"who": "Owentank", "corpse": "Worg", "id": "c1",
                        "items": [{"id": 3, "name": "Rusty Axe", "count": 1, "quality": 0, "class": "weapon"},
                                  {"id": 4, "name": "Odd Boots", "count": 1, "class": "armor"},
                                  {"id": 5, "name": "Epic Blade", "count": 1, "quality": 4, "class": "weapon"},
                                  {"id": 6, "name": "Ring", "count": 2, "quality": 3, "class": "armor"},
                                  {"id": 7, "name": "Fractured Canine", "count": 1, "quality": 0, "class": "misc"}]}]}
        self.assertEqual(plan.summary_text(run), "拾取 #1（按请求，1 具）：Owentank 拾 Worg：[灰] Rusty Axe、Odd Boots、"
                                                 "[紫] Epic Blade、[蓝] Ring x2、Fractured Canine")

    def test_item_marks_from_the_reply_or_the_cache(self):
        self.assertEqual(plan.item_marks({"id": 6549, "name": "Soldier's Cloak"}, LIVE_ITEMS),
                         {"quality": 1, "class": "armor"})
        self.assertEqual(plan.item_marks({"id": 6549, "quality": 3}, LIVE_ITEMS), {"quality": 3, "class": "armor"},
                         "the reply's own quality first")
        self.assertEqual(plan.item_marks({"id": 6549, "quality": "uncommon"}, {}), {"quality": 2})
        self.assertEqual(plan.item_marks({"id": 999999, "name": "New"}, LIVE_ITEMS), {}, "not in the cache: nothing")
        self.assertEqual(plan.item_marks({"id": 6549}, None), {})
        self.assertEqual(plan.item_marks(None, LIVE_ITEMS), {})
        self.assertEqual(plan.item_marks({"id": 7230}, ITEMS), {"quality": 3, "class": "weapon"})

    def test_money_and_several_corpses(self):
        run = {"n": 8, "why": "longmove", "corpses": 2, "secs": 3.0,
               "got": [{"who": "Owentank", "corpse": "Vile Fin Tidehunter", "id": "a", "level": 14, "gold": 24,
                        "items": []},
                       {"who": "Owentank", "corpse": "Vile Fin Shredder", "id": "b", "level": 12, "gold": 12345,
                        "items": [{"id": 5523, "name": "Small Barnacled Clam", "count": 1}]},
                       {"who": "Owenheal", "corpse": "Vile Fin Shredder", "id": "b", "level": 12, "items": []}],
               "skipped": [{"name": "Vile Fin Shredder", "id": "c", "level": 13, "who": None, "why": "离主力 57 码"}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #8（长途移动，2 具，3.0 秒）：Owentank 拾 Vile Fin Tidehunter (L14)：24 铜；"
                         "Owentank 拾 Vile Fin Shredder (L12)：1 金 23 银 45 铜、Small Barnacled Clam；"
                         "没拾取：Vile Fin Shredder (L13)（离主力 57 码）")

    def test_nothing_looted(self):
        for level, want in ((18, "Worg (L18)"), (None, "Worg")):
            run = {"n": 11, "why": "longmove", "corpses": 0, "secs": 0.0,
                   "skipped": [{"name": "Worg", "id": "c1", "level": level, "who": None,
                                "why": "20 码内有活着的敌人 Worg"},
                               {"name": "Worg", "id": "c2", "level": level, "who": "Owenblade",
                                "why": "离他 70 码"}]}
            self.assertEqual(plan.summary_text(run), f"拾取 #11（长途移动，0 具，0.0 秒）：没拾取：{want}（20 码内有活着的敌人 Worg）、"
                                                     f"{want}（Owenblade：离他 70 码）")
        self.assertEqual(plan.summary_text({"n": 4, "why": "longmove", "corpses": 1}), "拾取 #4（长途移动，1 具）：没捡到东西")

    def test_items_of_one_id_together_and_quest_progress(self):
        self.assertEqual(plan.merged_items([{"id": 1, "name": "Worg Fang", "count": 1}, {"id": 2, "name": "B"},
                                            {"id": 1, "name": "Worg Fang", "count": 2}, {"id": None, "name": "C"},
                                            {"id": None, "name": "C"}, "x"]),
                         [{"id": 1, "name": "Worg Fang", "count": 3}, {"id": 2, "name": "B", "count": 1},
                          {"id": None, "name": "C", "count": 1}, {"id": None, "name": "C", "count": 1}])
        q = {"quest": 559, "have": 4, "need": 10}
        run = {"n": 3, "why": "api", "corpses": 1,
               "got": [{"who": "Owenheal", "corpse": "Murloc", "id": "c1", "level": 9,
                        "items": [{"id": 3716, "name": "Murloc Head", "count": 1, "quest": q, "quality": 1,
                                   "class": "quest"},
                                  {"id": 3716, "name": "Murloc Head", "count": 1, "quest": q}]}]}
        self.assertEqual(plan.summary_text(run), "拾取 #3（按请求，1 具）：Owenheal 拾 Murloc (L9)：Murloc Head（Q559 4→6/10）")

    def test_manual_names_the_corpse_with_its_level(self):
        run = {"n": 5, "why": "api", "corpses": 1,
               "manual": [{"item": 5201, "name": "Emberstone Staff", "corpse": "1737", "corpse_name": "Defias Pirate",
                           "level": 16, "suggest": "Owenheal"},
                          {"item": 5202, "name": "X", "corpse": "1738", "suggest": None}]}
        self.assertEqual(plan.summary_text(run), "拾取 #5（按请求，1 具）：待人工分配：Emberstone Staff（尸体 Defias Pirate (L16)，"
                                                 "建议给 Owenheal）；待人工分配：X（尸体 1738）")

    def test_the_live_examples(self):
        """logs/lootplus.jsonl 2026-12-10 (live, read only): run 10 (12:11:58-12:12:00), run 2 (12:05:54), run 11
        (12:12:24), the levels as the record has them (Worg 10, Ravenclaw Servant 14: logs/common.jsonl's retreat
        assessments of those fights; the loot+ lines of that time carry none)."""
        run10 = {"n": 10, "why": "longmove", "corpses": 2, "secs": 2.0,
                 "got": [{"who": "Owentank", "corpse": "Worg", "id": "17379390991634574746", "level": 10,
                          "items": marked([{"id": 2672, "name": "Stringy Wolf Meat", "count": 1},
                                           {"id": 3299, "name": "Fractured Canine", "count": 1}])},
                         {"who": "Owentank", "corpse": "Worg", "id": "17379390991634548410", "level": 10,
                          "items": marked([{"id": 2672, "name": "Stringy Wolf Meat", "count": 1}])}]}
        self.assertEqual(plan.summary_text(run10), "拾取 #10（长途移动，2 具，2.0 秒）：Owentank 拾 Worg (L10)：Stringy Wolf Meat、"
                                                   "Fractured Canine；Owentank 拾 Worg (L10)：Stringy Wolf Meat")
        run2 = {"n": 2, "why": "longmove", "corpses": 1, "secs": 1.9,
                "got": [{"who": "Owenlight", "corpse": "Ravenclaw Servant", "id": "17379390993362610903", "level": 14,
                         "gold": 16, "items": marked([{"id": 2589, "name": "Linen Cloth", "count": 1},
                                                      {"id": 6549, "name": "Soldier's Cloak", "count": 1}])}]}
        self.assertEqual(plan.summary_text(run2), "拾取 #2（长途移动，1 具，1.9 秒）：Owenlight 拾 Ravenclaw Servant (L14)：16 铜、"
                                                  "Linen Cloth、[白] Soldier's Cloak")
        run11 = {"n": 11, "why": "longmove", "corpses": 0, "secs": 0.0,
                 "skipped": [{"name": "Worg", "id": "x", "level": 10, "who": None, "why": "20 码内有活着的敌人 Worg"}]}
        self.assertEqual(plan.summary_text(run11), "拾取 #11（长途移动，0 具，0.0 秒）：没拾取：Worg (L10)（20 码内有活着的敌人 Worg）")


class Trades(unittest.TestCase):
    """Review items 5 / 20: a member in a water hand-off (data/trade/<m>.json state still running) is not sent."""

    def test_trading_members(self):
        trades = {"Owenfrost": {"schema": 1, "self": "Owenfrost", "trade": {"to": "Owenheal", "state": "offered"}},
                  "Owenlight": {"schema": 1, "self": "Owenlight", "trade": {"from": "Owenfrost", "state": "done"}},
                  "Owenblade": {"schema": 1, "self": "Owenblade", "trade": None}}
        self.assertEqual(plan.trading_members(trades), {"Owenfrost", "Owenheal"})
        for st in plan.TRADE_BUSY:
            self.assertEqual(plan.trading_members({"Owenheal": {"self": "Owenheal", "trade": {"state": st,
                                                                                            "from": "Owenfrost"}}}),
                             {"Owenheal", "Owenfrost"}, st)
        for st in ("done", "cancel", "timeout", "declined", "end"):
            self.assertEqual(plan.trading_members({"Owenheal": {"self": "Owenheal", "trade": {"state": st}}}), set())

    def test_not_sent(self):
        trades = {"Owenblade": {"self": "Owenblade", "trade": {"to": "Owenheal", "state": "opening"}}}
        rec = record(corpses=[corpse("a", (1, 1.5, 0), owner="Owenblade"), corpse("b", (1, 1.6, 0))])
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW, trades=trades, method="group")
        self.assertEqual([(t["corpse"], t["who"]) for t in p["tasks"]], [("b", "Owentank")])
        self.assertEqual([(s["id"], s["why"]) for s in p["skipped"]], [("a", "Owenblade：在交水")])
        self.assertIs(plan.with_trades(rec, {}), rec)


class Steps(unittest.TestCase):
    """3.7 item 1-2: the escort's step points: step_yd (10) from the main toward the corpse, z interpolated, the corpse
    itself within 10 yd; about ceil(d / 10) steps; at the point = within 2 yd."""

    def test_step_point(self):
        p, last = plan.step_point([0, 0, 0], [30, 0, 6], 10)
        self.assertFalse(last)
        self.assertEqual([round(v, 3) for v in p], [9.806, 0.0, 1.961])           # 10 yd along the 3-d line
        self.assertAlmostEqual(plan.d3(plan.pt([0, 0, 0]), plan.pt(p)), 10.0)
        p, last = plan.step_point([0, 0, 0], [30, 0, None], 10)
        self.assertEqual((p, last), ([10.0, 0.0, None], False))
        p, last = plan.step_point([25, 0, 0], [30, 0, 1], 10)
        self.assertEqual((p, last), ([30.0, 0.0, 1], True))
        p, last = plan.step_point([20, 0, 0], [30, 0, 0], 10)
        self.assertEqual((p, last), ([30.0, 0.0, 0.0], True), "exactly 10 yd: the corpse")

    def test_steps_and_arrival(self):
        self.assertEqual([plan.steps_of([0, 0, 0], [d, 0, 0], 10) for d in (4, 10, 10.5, 20, 30, 31)],
                         [1, 1, 2, 2, 3, 4])
        self.assertTrue(plan.at_point([1.9, 0, 0], [0, 0, 0]))
        self.assertTrue(plan.at_point([2.0, 0, 0], [0, 0, 0]))
        self.assertFalse(plan.at_point([2.1, 0, 0], [0, 0, 0]))
        self.assertFalse(plan.at_point(None, [0, 0, 0]))


class Deviation(unittest.TestCase):
    """3.4 Y2 (b) / Y3 (b) by the target of THIS move_to (review-lootplus-design-followup item 2)."""

    order = {"t": 100.0, "target": [10, 0, 0], "d0": 10.0}

    def test_two_records_farther_from_the_second_on(self):
        rs = [(101, [0, 0, 0]), (102, [-2.5, 0, 0]), (103, [-5, 0, 0])]
        self.assertEqual(plan.deviation(self.order, rs, CFG), "away")
        self.assertIsNone(plan.deviation(self.order, rs[:2], CFG), "one record farther is not enough")
        rs = [(101, [0, 0, 0]), (102, [-1.5, 0, 0]), (103, [-4, 0, 0])]
        self.assertIsNone(plan.deviation(self.order, rs, CFG), "1.5 yd is less than 2")
        rs = [(101, [5, 0, 0]), (102, [8, 0, 0]), (103, [9.5, 0, 0])]
        self.assertIsNone(plan.deviation(self.order, rs, CFG), "walking to it")

    def test_stopped_short_after_the_expected_time(self):
        rs = [(101.5, [3, 0, 0]), (102.5, [3.2, 0, 0])]            # expected by 100 + 10 / 7 + 1 = 102.43
        self.assertEqual(plan.deviation(self.order, rs, CFG), "stopped")
        rs = [(101.5, [3, 0, 0]), (102.0, [3.2, 0, 0])]
        self.assertIsNone(plan.deviation(self.order, rs, CFG), "not yet due")
        rs = [(103, [6.5, 0, 0]), (104, [6.6, 0, 0])]
        self.assertIsNone(plan.deviation(self.order, rs, CFG), "within reach_yd 4")
        rs = [(103, [3, 0, 0]), (104, [3.6, 0, 0])]
        self.assertIsNone(plan.deviation(self.order, rs, CFG), "still moving")

    def test_waiting_at_the_step_point_is_no_deviation(self):
        o = {"t": 100.0, "target": [10, 0, 0], "d0": 10.0}
        rs = [(101, [8, 0, 0]), (102, [9.5, 0, 0]), (103, [9.6, 0, 0]), (106, [9.6, 0, 0])]
        self.assertIsNone(plan.deviation(o, rs, CFG))

    def test_thirty_yards_in_three_steps(self):
        """3.7 / followup item 2: a 30 yd escort in three 10 yd steps never looks like a deviation against its own
        step point (it would against the corpse while it waits at a step point)."""
        corpse_at = [30, 0, 0]
        pos, t = [0.0, 0.0, 0.0], 100.0
        for k in range(3):
            target, _ = plan.step_point(pos, corpse_at, 10)
            o = {"t": t, "target": target, "d0": plan.d3(plan.pt(pos), plan.pt(target))}
            rs = []
            for _ in range(4):                                    # 7 yd/s, then standing at the point
                t += 1.0
                d = plan.d3(plan.pt(pos), plan.pt(target))
                f = min(1.0, 7.0 / d) if d else 1.0
                pos = [pos[i] + (target[i] - pos[i]) * f for i in range(3)]
                rs.append((t, list(pos)))
                self.assertIsNone(plan.deviation(o, rs, CFG), (k, rs))
        self.assertTrue(plan.at_point(pos, corpse_at))


class GoneAndHand(unittest.TestCase):
    """3.6 / 7.4: "the corpse is gone" counts only records with a corpse_view member within loot_yd; 3.4 Y4 needs the
    "saw can" baseline."""

    def rec(self, corpses=(), views=None, pos=None):
        r = record(corpses=corpses)
        for n, m in r["members"].items():
            m["corpse_view"] = (views or {}).get(n, False)
            if pos and n in pos:
                m["pos"] = list(pos[n])
        return r

    def test_gone_count(self):
        c = corpse("a", (5, 0, 0))
        self.assertEqual(plan.gone_count(2, c, self.rec([c], {"Owentank": True}), CFG), 0, "seen: back to 0")
        self.assertEqual(plan.gone_count(1, c, self.rec([], {"Owentank": True}), CFG), 2)
        self.assertEqual(plan.gone_count(2, c, self.rec([], {}), CFG), 2, "nobody views: not counted, not reset")
        far = self.rec([], {"Owentank": True}, pos={"Owentank": (50, 0, 0)})
        self.assertEqual(plan.gone_count(2, c, far, CFG), 2, "the viewer is farther than loot_yd")
        self.assertEqual(plan.GONE_ROUNDS, 3)

    def test_saw_can_only_with_corpse_view(self):
        c = corpse("a", (5, 0, 0), can=("Owenheal", "Owenfrost"))
        self.assertEqual(plan.saw_can(self.rec([c], {"Owenheal": True})), [("a", "Owenheal")])

    def test_hand_looted(self):
        seen = self.rec([corpse("a", (5, 0, 0), can=("Owenheal",))], {"Owenheal": True})
        now = self.rec([corpse("a", (5, 0, 0), can=(), seen_by=("Owenheal",))], {"Owenheal": True})
        self.assertTrue(plan.hand_looted("a", "Owenheal", now, 100.0, None))
        self.assertFalse(plan.hand_looted("a", "Owenheal", now, None, None), "never saw its can: not Y4")
        self.assertFalse(plan.hand_looted("a", "Owenheal", now, 100.0, 101.0), "loot+ had someone loot it since")
        self.assertTrue(plan.hand_looted("a", "Owenheal", now, 100.0, 99.0), "loot+'s loot came before he saw can")
        self.assertFalse(plan.hand_looted("a", "Owenheal", seen, 100.0, None), "he still sees can")
        looted = self.rec([corpse("a", (5, 0, 0), can=("Owenheal",), looted=("Owenheal",), seen_by=("Owenheal",))],
                          {"Owenheal": True})
        self.assertTrue(plan.hand_looted("a", "Owenheal", looted, 100.0, None))
        no_view = self.rec([corpse("a", (5, 0, 0), can=(), seen_by=("Owenheal",))], {"Owenheal": False})
        self.assertFalse(plan.hand_looted("a", "Owenheal", no_view, 100.0, None), "no corpse_view this round")
        unseen = self.rec([corpse("a", (5, 0, 0), can=(), seen_by=("Owentank",))], {"Owenheal": True})
        self.assertFalse(plan.hand_looted("a", "Owenheal", unseen, 100.0, None), "he does not see it at all")


class PlanRun(unittest.TestCase):
    def test_one_run(self):
        drops = {"100": {"3716": {"per_person": False}}}
        pi = party_items(Owenfrost=[objective(559, 3716, 2, 10)], Owenheal=[objective(559, 3716, 5, 10)])
        rec = record(mobs=[mob("m", (60, 0, 0))],
                     corpses=[corpse("far", (40, 0, 0)), corpse("a", (6, 0, 0)), corpse("b", (2, 1, 0), owner="Owenlight"),
                              corpse("c", (50, 0, 0), map_=1)])
        p = plan.plan_run(rec, "Owentank", CFG, party_items=pi, now=NOW, drops=drops, done_ids={"zzz"},
                          method="group")
        self.assertEqual([(t["corpse"], t["who"], t["rule"], t["escort"]) for t in p["tasks"]],
                         [("b", "Owenlight", "owner", None), ("a", "Owenfrost", "drops", "Owentank")])
        self.assertEqual({s["id"] for s in p["skipped"]}, {"far", "c"})
        self.assertEqual(plan.queues(p["tasks"]), {"Owenlight": [p["tasks"][0]], "Owenfrost": [p["tasks"][1]]})


if __name__ == "__main__":
    unittest.main()
