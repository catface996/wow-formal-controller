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
    members = {n: member(p) for n, p in POS.items()}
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

    def test_seen_without_can_not_first(self):
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=("Owentank",))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owentank")
        rec = record(corpses=[corpse("a", (1, 1.5, 0), can=("Owentank",), seen_by=("Owentank",))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["who"], "Owenblade")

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
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenheal")])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual((h["who"], h["rule"]), ("Owenheal", "owner"))
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Stranger")])
        self.assertIn("不在队伍里", plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["why"])
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenheal")], Owenheal=member((-3, 0, 0), life="dead"))
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertIsNone(h["who"])
        self.assertIn("Owenheal", h["why"])

    def test_rule2_single_drop_quest_item_lowest_have_need(self):
        drops = {"100": {"3716": {"per_person": False}, "730": {"per_person": False}}}
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)], Owenfrost=[objective(559, 3716, 6, 10)],
                   Owentank=[objective(559, 3716, 9, 10)])
        rec = record(corpses=[corpse("a", (1, 0, 0))])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)
        self.assertEqual((h["who"], h["rule"], h["quest"]), ("Owenheal", "drops", True))
        # one per member: no first-looter preference, the nearest still / tank side
        per = {"100": {"3716": {"per_person": True}}}
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, per)["rule"], "nearest")
        # done objectives and unknown needs do not count
        nd = needs(Owenheal=[objective(559, 3716, 10, 10, done=True)])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)["rule"], "nearest")

    def test_rule2_ratio_not_count(self):
        drops = {"100": {"1015": {"per_person": False}}}
        nd = needs(Owenblade=[objective(90, 1015, 3, 4)], Owenlight=[objective(91, 1015, 5, 10)])
        rec = record(corpses=[corpse("a", (1, 0, 0))])
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG, nd, drops)["who"], "Owenlight")

    def test_rule3_nearest_tank_side_first(self):
        rec = record(corpses=[corpse("a", (1, 1.5, 0))])
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual((h["who"], h["rule"], h["clear"]), ("Owenblade", "nearest", 0))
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

    def test_rule3_nobody_with_room_clears(self):
        full = {n: member(POS[n], free=0) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], **full)
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)
        self.assertEqual((h["who"], h["clear"]), ("Owenblade", 2))
        stale = {n: member(POS[n], age=900) for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 1.5, 0))], **stale)
        self.assertIsNone(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["clear"])

    def test_nobody(self):
        dead = {n: member(POS[n], life="dead") for n in plan.MEMBERS}
        rec = record(corpses=[corpse("a", (1, 0, 0))], **dead)
        self.assertEqual(plan.first_looter(rec["corpses"][0], rec, "Owentank", CFG)["why"], "没有能拾取的人")


class AfterLooters(unittest.TestCase):
    def test_can_and_needs(self):
        nd = needs(Owenheal=[objective(290, 7498, 0, 1)], Owenfrost=[], Owenlight=[], Owentank=[objective(1, 2, 0, 1)])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenblade", "Owentank"))
        tasks, skipped, manual = plan.after_looters(c, "Owentank", record(), "Owentank", CFG, nd, remaining=[878],
                                                    items=ITEMS)
        self.assertEqual(manual, [])
        self.assertEqual([(t["who"], t["kind"], t["quest"]) for t in tasks],
                         [("Owenheal", "own", True), ("Owenblade", "own", False)])   # Owenblade: needs not known
        self.assertEqual([s["who"] for s in skipped], ["Owenfrost"])                 # nothing needed, gray left

    def test_empty_needs_go_only_for_forbidden_kinds_most_free(self):
        nd = needs(Owenheal=[], Owenfrost=[], Owenlight=[], Owenblade=[], Owentank=[])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost", "Owenlight"))
        rec = record(Owenfrost=member(POS["Owenfrost"], free=12), Owenlight=member(POS["Owenlight"], free=3))
        tasks, _, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, nd, remaining=[4306], items=ITEMS)
        self.assertEqual([(t["who"], t["rule"]) for t in tasks], [("Owenfrost", "rest")])
        tasks, _, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, nd, remaining=[2251], items=ITEMS)
        self.assertEqual(tasks, [])
        tasks, _, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, nd, remaining=[], items=ITEMS)
        self.assertEqual(tasks, [])

    def test_first_and_done_left_out(self):
        c = corpse("a", (1, 0, 0))
        tasks, _, _ = plan.after_looters(c, "Owentank", record(), "Owentank", CFG, {}, done={"Owenheal"})
        self.assertEqual([t["who"] for t in tasks], ["Owenlight", "Owenfrost", "Owenblade"])

    def test_own_share_space(self):
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)])
        rec = record(Owenheal=member(POS["Owenheal"], free=0))
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        tasks, _, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, nd, items=ITEMS)
        self.assertEqual(tasks[0]["clear"], 1)
        inv = {"Owenheal": inventory(stack(3716, count=4))}
        tasks, _, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, nd, items=ITEMS, inventories=inv)
        self.assertEqual(tasks[0]["clear"], 0)                     # a stack of 4 / 20 Murloc Heads already

    def test_unreachable_skipped(self):
        c = corpse("a", (1, 0, 0), can=("Owenheal",))
        rec = record(Owenheal=member((-3, 0, 0), life="dead"))
        tasks, skipped, _ = plan.after_looters(c, "Owentank", rec, "Owentank", CFG, {})
        self.assertEqual((tasks, skipped), ([], [{"who": "Owenheal", "why": "dead"}]))

    def test_capped_leftovers_nobody_goes(self):
        """11.4 / review item 7: a known rare+ bind-on-pickup leftover (or one of unknown quality / binding) would
        bind to whoever loots: nobody else goes, it is reported for people."""
        nd = needs(Owenheal=[objective(559, 3716, 4, 10)])
        c = corpse("a", (1, 0, 0), can=("Owenheal", "Owenfrost"))
        for left in ([5201, 878], [424242]):
            tasks, skipped, manual = plan.after_looters(c, "Owentank", record(), "Owentank", CFG, nd, remaining=left,
                                                        items=ITEMS)
            self.assertEqual(tasks, [], left)
            self.assertEqual([s["who"] for s in skipped], ["Owenheal", "Owenfrost"])
            self.assertEqual([(m["item"], m["corpse"]) for m in manual], [(left[0], "a")])
        tasks, _, manual = plan.after_looters(c, "Owentank", record(), "Owentank", CFG, nd, remaining=[5195, 878],
                                              items=ITEMS)                          # green bind on pickup: not capped
        self.assertEqual(([t["who"] for t in tasks], manual), (["Owenheal", "Owenfrost"], []))   # Owenfrost: not known


class Drinking(unittest.TestCase):
    def test_drinker_last_in_the_plan(self):
        rec = record(corpses=[corpse("a", (1, 0, 0), owner="Owenfrost"), corpse("b", (3, 0, 0))],
                     Owenfrost=member(POS["Owenfrost"], auras=("Drink",)))
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW)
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
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW)
        self.assertEqual((p["tasks"][0]["who"], p["tasks"][0]["escort"]), ("Owenheal", "Owentank"))

    def test_escorts_walk_checked(self):
        """The main walks along too: a mob next to its walk keeps Owenheal from that corpse."""
        rec = record(mobs=[mob("m", (-24, 6, 0))], corpses=[corpse("a", (-10, 14, 0), owner="Owenheal")],
                     Owenheal=member((-10, 0, 0)), Owentank=member((-30, 0, 0)))
        self.assertIsNone(plan.line_reason([-10, 0, 0], [-10, 14, 0], rec["mobs"], CFG))   # his own walk is clear
        h = plan.first_looter(rec["corpses"][0], rec, "Owentank", cfg(enemy_yd=5))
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
               "destroyed": [{"who": "Owentank", "name": "Fist-sized Spinneret", "count": 3, "rule": "A1"}],
               "skipped": [{"name": "Bluegill Forager", "who": "Owenblade", "why": "20 码内有活着的敌人"}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #12（自动，3 具，8.4 秒）：Owentank 37 铜、Murloc Eye x2；Owenheal Murloc Head（Q559 4→5/10）；"
                         "Owenfrost Murloc Head（Q559 6→7/10）；清理 Owentank：Fist-sized Spinneret x3（灰）；"
                         "没拾取：Bluegill Forager（Owenblade：20 码内有活着的敌人）")

    def test_dry_run_sell_unsure(self):
        run = {"n": 3, "why": "api", "corpses": 1, "dry_run": True,
               "destroyed": [{"who": "Owenheal", "name": "Spider's Silk", "count": 5, "rule": "A3", "tier": "sell"}],
               "sell": [{"who": "Owentank", "name": "Thick Murloc Scale", "count": 2}],
               "unsure": [{"name": "Plate Helm", "to": "Owentank", "why": "没人能用"}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #3（演练，按请求，1 具）：会清理 Owenheal：Spider's Silk x5（材料，值钱）；"
                         "可以卖 Owentank：Thick Murloc Scale x2；拿不准：Plate Helm 给 Owentank（没人能用）")
        self.assertEqual(plan.summary_text({"n": 4, "why": "longmove", "corpses": 0}),
                         "拾取 #4（长途移动，0 具）：没捡到东西")

    def test_manual_and_sell_tier_lines(self):
        run = {"n": 5, "why": "api", "corpses": 1,
               "destroyed": [{"who": "Owentank", "name": "Raptor Hide", "count": 2, "rule": "A3", "tier": "sell"}],
               "manual": [{"item": 5201, "name": "Emberstone Staff", "corpse": "Defias Pirate", "suggest": "Owenheal"},
                          {"item": 424242, "name": None, "corpse": None, "suggest": None}]}
        self.assertEqual(plan.summary_text(run),
                         "拾取 #5（按请求，1 具）：清理 Owentank：Raptor Hide x2（材料，值钱）；"
                         "待人工分配：Emberstone Staff（尸体 Defias Pirate，建议给 Owenheal）；待人工分配：424242")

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
        p = plan.plan_run(rec, "Owentank", CFG, now=NOW, trades=trades)
        self.assertEqual([(t["corpse"], t["who"]) for t in p["tasks"]], [("b", "Owentank")])
        self.assertEqual([(s["id"], s["why"]) for s in p["skipped"]], [("a", "Owenblade：在交水")])
        self.assertIs(plan.with_trades(rec, {}), rec)


class PlanRun(unittest.TestCase):
    def test_one_run(self):
        drops = {"100": {"3716": {"per_person": False}}}
        pi = party_items(Owenfrost=[objective(559, 3716, 2, 10)], Owenheal=[objective(559, 3716, 5, 10)])
        rec = record(mobs=[mob("m", (60, 0, 0))],
                     corpses=[corpse("far", (40, 0, 0)), corpse("a", (6, 0, 0)), corpse("b", (2, 1, 0), owner="Owenlight"),
                              corpse("c", (50, 0, 0), map_=1)])
        p = plan.plan_run(rec, "Owentank", CFG, party_items=pi, now=NOW, drops=drops, done_ids={"zzz"})
        self.assertEqual([(t["corpse"], t["who"], t["rule"], t["escort"]) for t in p["tasks"]],
                         [("b", "Owenlight", "owner", None), ("a", "Owenfrost", "drops", "Owentank")])
        self.assertEqual({s["id"] for s in p["skipped"]}, {"far", "c"})
        self.assertEqual(plan.queues(p["tasks"]), {"Owenlight": [p["tasks"][0]], "Owenfrost": [p["tasks"][1]]})


if __name__ == "__main__":
    unittest.main()
