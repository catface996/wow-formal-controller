"""lootplus.bags: free slots, the forbidden list N1-N12 (checked first), the allowed kinds A1-A3 tiered by sell price
(section 11.1 item 7, review item 4), purpose, the per-run / per-day caps, fail closed on old or missing quest logs
(review item 6), the re-check before each destroy_item (review item 5), and a sweep of every item in the orca cache
(design 5.3, 5.4, 7.5, 9). python -m unittest discover -s lootplus/tests -t ."""
import json
import unittest

from lootplus import bags, config, items as items_mod
from lootplus.tests.support import ITEMS, ORCA_CACHE, T0, cfg, inventory, objective, permissive, quests, stack

CFG = cfg()
NOW = T0 + 5


def plan(*stacks, need=5, purpose="quest", materials=None, q=None, bags_=None, now=NOW, **kw):
    inv = inventory(*stacks) if bags_ is None else inventory(*stacks, bags=bags_)
    return bags.clear_plan("Owentank", inv, quests() if q is None else q, ITEMS, need, kw.pop("c", CFG),
                           purpose=purpose, now=now, materials=materials, **kw)


def ids(p):
    return [e["id"] for e in p["destroy"]]


class FreeSlots(unittest.TestCase):
    def test_free_minus_new_ids_plus_destroyed(self):
        b = {"free": 5, "total": 54, "age_s": 20}
        self.assertEqual(bags.free_slots(b), 5)
        self.assertEqual(bags.free_slots(b, gained_ids=[730, 730, 3716]), 3)          # two new ids
        self.assertEqual(bags.free_slots(b, gained_ids=[730, 3716], had_ids=[730]), 4)  # he had 730 already
        self.assertEqual(bags.free_slots(b, gained_ids=[730], destroyed=2), 6)

    def test_dry_run_frees_nothing(self):
        """Review item 7: a dry run's "would destroy" stacks never count as free slots (11.4 keeps clearing dryrun)."""
        p = plan(stack(990008), stack(990009, slot=1), need=2)
        self.assertEqual(bags.freed(p, "live"), 2)
        self.assertEqual(bags.freed(p, "dryrun"), 0)
        self.assertEqual(bags.freed(p, "off"), 0)
        live, _ = config.parse({"mode": "live", "parts": {"clear": "live"}})
        level, why = config.effective(live, "clear")
        self.assertEqual(bags.freed(p, level), 0)
        self.assertEqual(bags.free_slots({"free": 0, "age_s": 1}, destroyed=bags.freed(p, level)), 0)

    def test_stale_or_missing_is_unknown(self):
        self.assertIsNone(bags.free_slots({"free": 5, "age_s": 301}, max_age_s=300))
        self.assertEqual(bags.free_slots({"free": 5, "age_s": 300}, max_age_s=300), 5)
        self.assertIsNone(bags.free_slots(None))
        self.assertIsNone(bags.free_slots({"free": None}))

    def test_need_free(self):
        self.assertEqual(bags.need_free("first", CFG), 2)
        self.assertEqual(bags.need_free("own", CFG), 1)
        self.assertEqual(bags.need_free("own", CFG, partial=True), 0)
        self.assertEqual(bags.need_free("master", CFG), 2)
        self.assertEqual(bags.need_free("receiver", CFG), 1)
        self.assertEqual(bags.need_free("first", cfg(min_free=3)), 3)

    def test_partial_stack(self):
        inv = inventory(stack(3716, count=4), stack(730, slot=1, count=10))
        self.assertTrue(bags.partial_stack(inv, [3716], ITEMS))          # 4 of 20
        self.assertFalse(bags.partial_stack(inv, [730], ITEMS))          # 10 of 10: full
        self.assertFalse(bags.partial_stack(inv, [3716, 2251], ITEMS))   # no stack of 2251
        self.assertFalse(bags.partial_stack(inv, [], ITEMS))
        self.assertFalse(bags.partial_stack(None, [3716], ITEMS))

    def test_raw_inventory_reply(self):
        raw = {"ok": True, "t": T0, "result": {"containers": [
            {"container": "backpack", "free": 1, "size": 16, "items": [{"count": 3, "id": 878, "quality": 0, "slot": 2}]},
            {"container": "bag1", "free": 2, "id": 5573, "size": 8, "items": []}]}}
        inv = bags.inventory_of(raw)
        self.assertEqual((inv["free"], inv["t"]), (3, T0))
        self.assertEqual(inv["bags"], {"bag1": {"id": 5573, "size": 8}})
        self.assertEqual(inv["items"][0]["container"], "backpack")
        p = bags.clear_plan("Owentank", raw, quests(), ITEMS, 1, CFG, now=NOW)
        self.assertEqual(p["destroy"], [{"id": 878, "name": None, "count": 3, "from": "backpack", "slot": 2,
                                         "rule": "A1", "tier": "cheap", "sell": 56}])
        raw["result"]["containers"][0]["items"] = [{"count": 1, "id": 4496, "quality": 1, "slot": 5}]
        p = bags.clear_plan("Owentank", raw, quests(), ITEMS, 1, CFG, now=NOW)
        self.assertEqual(p["destroy"], [])                     # three bag slots are empty: put the pouch on (N12)
        self.assertEqual(p["notes"], ["可以装包：4496"])
        raw["result"]["containers"] += [{"container": f"bag{i}", "free": 0, "id": 856, "size": 8, "items": []}
                                        for i in (2, 3, 4)]
        p = bags.clear_plan("Owentank", raw, quests(), ITEMS, 1, CFG, now=NOW)
        self.assertEqual([(e["id"], e["rule"], e["slot"]) for e in p["destroy"]], [(4496, "A2", 5)])


class Forbidden(unittest.TestCase):
    """Design 7.5: one test per forbidden rule; a bag holding only that kind of thing never gets a plan, even with a
    materials table that lists every id and a clearing for a quest item (purpose quest)."""

    def only(self, *stacks, q=None, bags_=None, rule=None, c=CFG):
        p = plan(*stacks, materials=permissive(), q=q, bags_=bags_, c=c)
        self.assertEqual(p["destroy"], [], p)
        self.assertEqual(p["short"], 5)
        if rule:
            ctx = bags.context(bags.inventory_of(inventory(*stacks) if bags_ is None else inventory(*stacks, bags=bags_)),
                               bags.quest_item_ids(quests() if q is None else q), c.get("keep_ids"))
            for s in stacks:
                self.assertEqual(bags.keep_rule(s, ITEMS.get(s["id"]), ctx), rule, s)
        return p

    def test_n1_rare_or_better(self):
        self.only(stack(990007), stack(1156, slot=1), stack(7230, slot=2), rule="N1")   # a rare pouch would be A2
        self.only(stack(878, quality=3), rule="N1")          # the bag says rare: kept even if the cache says gray

    def test_n2_quest_items(self):
        self.only(stack(990001), stack(3716, slot=1), stack(1307, slot=2), stack(9308, slot=3), rule="N2")

    def test_n3_consumables(self):
        self.only(stack(990002), stack(422, slot=1), stack(1127, slot=2), stack(7676, slot=3), stack(858, slot=4),
                  stack(954, slot=5), rule="N3")

    def test_n4_cloth(self):
        self.only(stack(2589), stack(2592, slot=1), stack(4306, slot=2), rule="N4")

    def test_n5_gems(self):
        self.only(stack(818), rule="N5")                     # by the id table (a quality 1 fixture)
        self.only(stack(774), stack(1206, slot=1), rule="N5")   # trade goods of quality 2

    def test_n6_recipes(self):
        self.only(stack(990003), stack(4345, slot=1), rule="N6")

    def test_n7_keys_hearthstone_lockboxes(self):
        self.only(stack(990004), stack(6893, slot=1), stack(6948, slot=2), stack(8492, slot=3), stack(4633, slot=4),
                  stack(4632, slot=5), stack(5060, slot=6), stack(990005, slot=7), rule="N7")

    def test_n7_hearthstone_by_id_even_unbound(self):
        hs = items_mod.with_reply(ITEMS, dict(ITEMS[6948], bind="none"))
        ctx = bags.context(bags.inventory_of(inventory()), set())
        self.assertEqual(bags.keep_rule(stack(6948), hs[6948], ctx), "N7")

    def test_n8_quest_objectives_1208(self):
        """2026-12-08: 1080 / 1081 / 2296 were deleted while Q92 needed them; the progress went to 0."""
        q = quests(Owenheal=[objective(92, 1080, 3, 8), objective(92, 1081, 0, 8), objective(92, 2296, 8, 8, done=True)])
        p = self.only(stack(1080), stack(1081, slot=1), stack(2296, slot=2), q=q, rule="N8")
        self.assertEqual(p["destroy"], [])
        # the same stacks without the quest: A3 takes them (the test above is not empty for another reason)
        self.assertEqual(sorted(ids(plan(stack(1080), stack(1081, slot=1), stack(2296, slot=2)))), [1080, 1081, 2296])

    def test_n8_done_but_not_handed_in(self):
        q = quests(Owenblade=[objective(90, 1015, 8, 8, done=True)])
        self.only(stack(1015), q=q, rule="N8")

    def test_n8_keep_ids(self):
        self.only(stack(878), c=cfg(keep_ids=[878]), rule="N8")

    def test_n8_unknown_quest_log_deletes_nothing(self):
        p = self.only(stack(878), stack(990008, slot=1), q=quests(Owenfrost=None), rule="N8")
        self.assertEqual(p["why"], "任务日志不全：不删")

    def test_n9_only_the_bag_slots_the_inventory_lists(self):
        self.only(stack(990008, container="equipment"), stack(990009, slot=1, container="bank"), rule="N9")
        self.only(stack(990008, slot=None), rule="N9")
        self.only(dict(stack(990008), equipped=True), rule="N9")

    def test_n10_unknown_item_or_price(self):
        self.only(stack(424242, quality=0, name="Unknown gray"), rule="N10")
        bad = items_mod.with_reply(ITEMS, {"id": 424243, "ok": True, "quality_id": 0, "sell_price": 1})
        bad[424243]["ok"] = False
        p = bags.clear_plan("Owentank", inventory(stack(424243, quality=0)), quests(), bad, 1, CFG, now=NOW)
        self.assertEqual(p["destroy"], [])
        # review item 4: a sell price the cache does not have: kept (its tier cannot be told)
        nop = items_mod.with_reply(ITEMS, {k: v for k, v in ITEMS[878].items() if k != "sell_price"})
        p = bags.clear_plan("Owentank", inventory(stack(878)), quests(), nop, 1, CFG, now=NOW)
        self.assertEqual(p["destroy"], [])
        ctx = bags.context(bags.inventory_of(inventory()), set())
        self.assertEqual(bags.keep_rule(stack(878), nop[878], ctx), "N10")

    def test_n11_white_green_gear_reported_to_sell(self):
        p = self.only(stack(1951), stack(1304, slot=1), stack(990211, slot=2), rule="N11")
        self.assertEqual([s["id"] for s in p["sell"]], [1951, 1304, 990211])
        self.assertTrue(all(s["why"] == "白绿装备" for s in p["sell"]))

    def test_n12_bags(self):
        self.only(stack(990006), rule="N12")                         # gray, size unknown: A1 would take it
        p = self.only(stack(804), rule="N12")                        # 10 slots, the smallest worn is 8
        self.assertEqual(p["notes"], ["可以换包：Large Blue Sack"])
        three = (("bag1", 5573, 8), ("bag2", 856, 8), ("bag3", 804, 10))
        p = self.only(stack(4496), bags_=three, rule="N12")          # an empty bag slot: put it on
        self.assertEqual(p["notes"], ["可以装包：Small Brown Pouch"])
        self.only(stack(4496), bags_=(), rule="N12")
        inv = {"t": T0, "free": 0, "items": [stack(4496)]}           # worn bags not known
        self.assertEqual(bags.clear_plan("Owentank", inv, quests(), ITEMS, 1, CFG, now=NOW)["destroy"], [])

    def test_forbidden_before_allowed(self):
        """A gray quest item is A1 by quality and N2 by class: N2 wins (keep_rule runs first)."""
        ctx = bags.context(bags.inventory_of(inventory()), set())
        self.assertEqual(bags.allow_rule(stack(990001), ITEMS[990001], ctx), "A1")
        self.assertEqual(bags.keep_rule(stack(990001), ITEMS[990001], ctx), "N2")

    def test_names_never_matched(self):
        """By id only: a Coarse Stone stack named like an allowed material stays; Murloc Eye named like Coarse Stone
        goes as A3."""
        p = plan(stack(2836, name="Light Leather"), stack(4359, slot=1, name="Murloc Eye"),
                 stack(2453, slot=2, name="Fist-sized Spinneret"))
        self.assertEqual(p["destroy"], [])
        p = plan(stack(730, name="Coarse Stone"), need=1)
        self.assertEqual([(e["id"], e["rule"]) for e in p["destroy"]], [(730, "A3")])


class Allowed(unittest.TestCase):
    """The three allowed kinds; within the cheap tier the cheapest first whatever the kind (review item 4)."""

    def test_a1_gray_cheapest_first(self):
        p = plan(stack(878), stack(990009, slot=1), stack(990008, slot=2), need=2, purpose="other")
        self.assertEqual([(e["id"], e["rule"]) for e in p["destroy"]], [(990008, "A1"), (990009, "A1")])
        self.assertEqual(p["short"], 0)
        self.assertIsNone(p["why"])

    def test_a1_gray_gear_by_price(self):
        p = plan(stack(990012), stack(1750, slot=1), need=2, purpose="other")   # 4 copper; 298: the sell tier
        self.assertEqual(ids(p), [990012])
        self.assertEqual([(s["id"], s["why"]) for s in p["sell"]], [(1750, "值钱")])
        self.assertEqual(ids(plan(stack(990012), stack(1750, slot=1), need=2, purpose="blue")), [990012, 1750])

    def test_a2_spare_bags_by_price(self):
        p = plan(stack(5573), stack(4496, slot=1), need=2, purpose="other")     # 875 copper: the sell tier
        self.assertEqual([(e["id"], e["rule"]) for e in p["destroy"]], [(4496, "A2")])
        self.assertEqual(ids(plan(stack(5573), stack(4496, slot=1), need=2, purpose="quest")), [4496, 5573])

    def test_a3_materials_cheapest_first(self):
        p = plan(stack(1015), stack(2251, slot=1), stack(17056, slot=2), need=3)
        self.assertEqual([(e["id"], e["rule"]) for e in p["destroy"]], [(17056, "A3"), (2251, "A3"), (1015, "A3")])

    def test_cheapest_first_across_kinds(self):
        """Not A1 -> A2 -> A3 any more: a 4 copper egg goes before a 56 copper gray item."""
        p = plan(stack(878), stack(6889, slot=1), stack(4496, slot=2), stack(2251, slot=3), need=4, purpose="other")
        self.assertEqual([(e["id"], e["rule"], e["sell"]) for e in p["destroy"]],
                         [(4496, "A2", 1), (6889, "A3", 4), (2251, "A3", 12), (878, "A1", 56)])

    def test_not_in_any_list(self):
        """Engineering parts, Coarse Stone, herbs, clams: in no allowed table."""
        p = plan(stack(2836), stack(4359, slot=1), stack(2453, slot=2), stack(5524, slot=3))
        self.assertEqual(p["destroy"], [])
        self.assertEqual(p["why"], "能删的都删了")

    def test_only_what_is_needed(self):
        p = plan(stack(878), stack(990008, slot=1), stack(990009, slot=2), need=1)
        self.assertEqual(ids(p), [990008])
        self.assertEqual(plan(stack(878), need=0)["destroy"], [])

    def test_entry_shape_and_call_args(self):
        p = plan(stack(878, slot=7, container="bag2", count=3), need=1)
        self.assertEqual(p["destroy"], [{"id": 878, "name": "Fist-sized Spinneret", "count": 3, "from": "bag2",
                                         "slot": 7, "rule": "A1", "tier": "cheap", "sell": 56}])
        self.assertEqual(bags.destroy_args(p["destroy"][0]), {"item": 878, "from": "bag2", "slot": 7})
        for bad in ({"id": 878}, {"id": 878, "from": "bag2"}, {"id": 878, "from": "equipment", "slot": 1},
                    {"from": "bag2", "slot": 1}):
            with self.assertRaises(ValueError):
                bags.destroy_args(bad)

    def test_unknown_purpose(self):
        with self.assertRaises(ValueError):
            plan(stack(878), purpose="gold")


class SellTier(unittest.TestCase):
    """11.1 item 7 / review item 4: allowed stacks selling for 100 copper or more only go for purpose "quest" or
    "blue", and only after the whole cheap tier; otherwise the plan lists them as sellable."""

    def test_kept_for_ordinary_loot_and_listed_to_sell(self):
        p = plan(stack(3182), stack(5785, slot=1), stack(4461, slot=2), need=1, purpose="other")
        self.assertEqual(p["destroy"], [])
        self.assertEqual([(s["id"], s["why"]) for s in p["sell"]], [(4461, "值钱"), (3182, "值钱"), (5785, "值钱")])

    def test_for_quest_or_blue_only_after_the_cheap_tier(self):
        for purpose in ("quest", "blue"):
            p = plan(stack(3182), stack(878, slot=1), stack(2251, slot=2), need=1, purpose=purpose)
            self.assertEqual(ids(p), [2251])
            p = plan(stack(3182), stack(878, slot=1), stack(2251, slot=2), need=2, purpose=purpose)
            self.assertEqual(ids(p), [2251, 878])
            p = plan(stack(5785), stack(3182, slot=1), stack(878, slot=2), stack(2251, slot=3), need=3, purpose=purpose)
            self.assertEqual([(e["id"], e["tier"]) for e in p["destroy"]], [(2251, "cheap"), (878, "cheap"),
                                                                           (3182, "sell")])
            self.assertEqual([s["id"] for s in p["sell"]], [5785])

    def test_threshold_is_100_copper_from_the_cache(self):
        mats = {990010: {}, 990011: {}}
        p = plan(stack(990010), stack(990011, slot=1), need=2, purpose="other", materials=mats)
        self.assertEqual(ids(p), [990011])                  # 99 copper: cheap; 100: the sell tier
        self.assertEqual(bags.tier_of(ITEMS[990010], 100), "sell")
        self.assertEqual(bags.tier_of(ITEMS[990011], 100), "cheap")
        self.assertEqual(bags.tier_of(ITEMS[4461], 100), "sell")          # Raptor Hide 208, on the A3 table
        self.assertIsNone(bags.tier_of({}, 100))
        self.assertEqual(ids(plan(stack(990010), need=1, purpose="other", materials=mats, c=cfg(cheap_copper=101))),
                         [990010])

    def test_purpose_of(self):
        """5.3: "blue" only for a rare+ item NOT bound on pickup (a corpse holding a rare+ bind-on-pickup one is closed,
        5.2); "loot" is called "other" now (12.4)."""
        self.assertEqual(bags.purpose_of([3716], ITEMS), "quest")         # quest class
        self.assertEqual(bags.purpose_of([7230], ITEMS), "other")         # rare, bound on pickup: never cleared for
        boe = items_mod.with_reply(ITEMS, dict(ITEMS[7230], bind="on_equip"))
        self.assertEqual(bags.purpose_of([7230], boe), "blue")
        self.assertEqual(bags.purpose_of([7230, 3716], boe), "quest")
        self.assertEqual(bags.purpose_of([1015], ITEMS, quest_ids={1015}), "quest")   # someone's objective
        self.assertEqual(bags.purpose_of([878, 1951, 2589], ITEMS), "other")
        self.assertEqual(bags.purpose_of([424242], ITEMS), "other")
        self.assertEqual(bags.PURPOSES, ("other", "quest", "blue"))

    def test_unit_price_then_stack_price_then_id(self):
        """5.4 (12.4, the Supervisor to confirm): the cheapest UNIT first: a stack of 20 Light Leather 2318 (15 copper
        each, 300 the stack) goes before one Fist-sized Spinneret 878 (56); two stacks of one price: the cheaper
        whole stack first, then the lower id."""
        it = items_mod.with_reply(ITEMS, {"id": 2318, "name": "Light Leather", "class": "trade_goods", "quality_id": 1,
                                          "bind": "none", "sell_price": 15, "stackable": 20})
        it = items_mod.with_reply(it, {"id": 2319, "name": "Twin Leather", "class": "trade_goods", "quality_id": 1,
                                       "bind": "none", "sell_price": 15, "stackable": 20})
        mats = {2318: {}, 2319: {}}
        inv = inventory(stack(878, slot=0), stack(2318, slot=1, count=20, quality=1))
        p = bags.clear_plan("Owentank", inv, quests(), it, 1, CFG, purpose="other", now=NOW, materials=mats)
        self.assertEqual(ids(p), [2318])
        inv = inventory(stack(2318, slot=0, count=20, quality=1), stack(2318, slot=1, count=3, quality=1),
                        stack(2319, slot=2, count=3, quality=1))
        p = bags.clear_plan("Owentank", inv, quests(), it, 3, CFG, purpose="other", now=NOW, materials=mats)
        self.assertEqual([(e["id"], e["slot"]) for e in p["destroy"]], [(2318, 1), (2319, 2), (2318, 0)])

    def test_package_table(self):
        mats = bags.load_materials()
        self.assertEqual(len(mats), 27)
        raw = json.loads((bags.HERE / "materials.json").read_text(encoding="utf-8"))
        self.assertTrue(all(set(e) == {"id", "name", "kind"} for e in raw["items"]))   # no prices or order
        for iid in mats:
            if iid in ITEMS:
                self.assertIn(ITEMS[iid]["class"], ("trade_goods", "misc"))
                self.assertEqual(ITEMS[iid]["quality_id"], 1)


class Inputs(unittest.TestCase):
    """Review item 6: fail closed on quest logs; a dry run marks old inputs."""

    def test_ages_recorded(self):
        p = plan(stack(878), need=1, q=quests(ages={"Owenfrost": 30}))
        self.assertEqual(p["ages"]["inventory"], 5.0)
        self.assertEqual(p["ages"]["quests"]["Owenfrost"], 35.0)
        self.assertEqual(p["stale_inputs"], [])
        self.assertEqual(ids(p), [878])

    def test_old_quest_log_live_deletes_nothing(self):
        p = plan(stack(878), need=1, q=quests(ages={"Owenfrost": 116}))           # 121 s old at NOW
        self.assertEqual(p["destroy"], [])
        self.assertEqual(p["stale_inputs"], ["quests:Owenfrost"])
        self.assertIn("输入超过 120 秒：不删", p["why"])
        self.assertEqual(ids(plan(stack(878), need=1, q=quests(ages={"Owenfrost": 115}))), [878])   # 120 s: fresh

    def test_old_inventory_live_deletes_nothing(self):
        p = bags.clear_plan("Owentank", inventory(stack(878), t=T0 - 200), quests(), ITEMS, 1, CFG, now=NOW)
        self.assertEqual((p["destroy"], p["stale_inputs"]), ([], ["inventory"]))

    def test_dry_run_plans_but_marks_stale(self):
        p = plan(stack(878), need=1, q=quests(ages={"Owenfrost": 500}), dry_run=True)
        self.assertEqual(ids(p), [878])
        self.assertEqual(p["stale_inputs"], ["quests:Owenfrost"])
        self.assertIsNone(p["why"])

    def test_dry_run_counts_toward_the_30_with_every_input_within_600_s(self):
        """5.4 / 7.5 (msg_14ef9eec177f item 1): counted when every input is dryrun_fresh_s (600) old at most: 599 s
        counts, 601 s does not (the ages are written either way); a live plan is never "counted"."""
        p = plan(stack(878), need=1, q=quests(ages={"Owenfrost": 594}), dry_run=True)    # 599 s at NOW
        self.assertEqual((p["counted"], p["ages"]["quests"]["Owenfrost"], p["stale_inputs"]),
                         (True, 599.0, ["quests:Owenfrost"]))
        p = plan(stack(878), need=1, q=quests(ages={"Owenfrost": 596}), dry_run=True)    # 601 s
        self.assertEqual((p["counted"], ids(p)), (False, [878]))
        p = bags.clear_plan("Owentank", inventory(stack(878), t=NOW - 601), quests(), ITEMS, 1, CFG, now=NOW,
                            dry_run=True)
        self.assertFalse(p["counted"])
        self.assertFalse(plan(stack(878), need=1)["counted"], "live")
        self.assertTrue(plan(stack(878), need=1, dry_run=True)["counted"])
        self.assertFalse(bags.fresh_for_review({"inventory": 5.0, "quests": {"Owenheal": None}}, 600))

    def test_missing_quest_log_fails_closed_also_in_dry_run(self):
        p = plan(stack(878), need=1, q=quests(Owenblade=None), dry_run=True)
        self.assertEqual((p["destroy"], p["why"]), ([], "任务日志不全：不删"))
        self.assertIn("quests:Owenblade", p["stale_inputs"])

    def test_unknown_now_is_stale(self):
        p = plan(stack(878), need=1, now=None)
        self.assertEqual(p["destroy"], [])
        self.assertEqual(len(p["stale_inputs"]), 6)

    def test_trading_member_not_cleared(self):
        p = plan(stack(878), need=1, trading=True)
        self.assertEqual((p["destroy"], p["why"]), ([], "在交水：不清理"))


class Caps(unittest.TestCase):
    def grays(self, n):
        return [stack(990008, slot=i) for i in range(n)]

    def test_four_a_run(self):
        p = plan(*self.grays(8), need=6)
        self.assertEqual(len(p["destroy"]), 4)
        self.assertEqual((p["short"], p["capped"], p["why"]), (2, "run", "达到删除上限"))
        p = plan(*self.grays(8), need=3, used_run=2)
        self.assertEqual(len(p["destroy"]), 2)
        self.assertEqual(len(plan(*self.grays(8), need=3, used_run=4)["destroy"]), 0)

    def test_thirty_a_day(self):
        p = plan(*self.grays(8), need=4, used_day=28)
        self.assertEqual(len(p["destroy"]), 2)
        self.assertEqual(p["capped"], "day")
        self.assertEqual(len(plan(*self.grays(8), need=1, used_day=30)["destroy"]), 0)

    def test_not_capped_when_nothing_more_to_delete(self):
        p = plan(*self.grays(2), need=3)
        self.assertEqual((len(p["destroy"]), p["capped"], p["why"]), (2, None, "能删的都删了"))

    def test_skip_ids(self):
        self.assertEqual(ids(plan(stack(990008), stack(878, slot=1), need=1, skip_ids=[990008])), [878])


class Recheck(unittest.TestCase):
    def setUp(self):
        self.inv = inventory(stack(1080, slot=3, count=2), stack(878, slot=4))
        self.p = bags.clear_plan("Owentank", self.inv, quests(), ITEMS, 2, CFG, now=NOW)
        self.assertEqual(ids(self.p), [878, 1080])

    def check(self, e, inv=None, read_t=NOW - 0.5, now=NOW, q=None):
        return bags.recheck(e, self.inv if inv is None else inv, read_t, now, quests() if q is None else q, ITEMS, CFG)

    def test_ok(self):
        for e in self.p["destroy"]:
            self.assertIsNone(self.check(e))

    def test_inventory_from_this_tick_only(self):
        e = self.p["destroy"][0]
        self.assertEqual(self.check(e, read_t=NOW - 1.6), "背包不是这一轮刚读的")
        self.assertEqual(self.check(e, read_t=None), "背包不是这一轮刚读的")
        self.assertEqual(self.check(e, read_t=NOW + 1), "背包不是这一轮刚读的")
        self.assertIsNone(self.check(e, read_t=NOW - 1.5))

    def test_fresh_quest_log_blocks(self):
        e = next(e for e in self.p["destroy"] if e["id"] == 1080)
        self.assertEqual(self.check(e, q=quests(Owenlight=[objective(92, 1080, 8, 8, done=True)])), "禁止名单 N8")
        self.assertEqual(self.check(e, q=quests(Owenlight=None)), "禁止名单 N8")

    def test_slot_changed(self):
        e = self.p["destroy"][0]
        self.assertIn("不是计划的 878", self.check(e, inv=inventory(stack(3716, slot=4), stack(1080, slot=3))))
        self.assertIn("空了", self.check(e, inv=inventory(stack(1080, slot=3))))
        self.assertIn("计划是 1 个", self.check(e, inv=inventory(stack(878, slot=4, count=2))))
        self.assertEqual(self.check(e, inv="x"), "背包读不到")

    def test_allowed_rule_changed(self):
        self.assertIn("允许名单变了", self.check(dict(self.p["destroy"][0], rule="A3")))
        self.assertIn("允许名单变了", self.check(dict(self.p["destroy"][0], tier="sell")))

    def test_destroy_reply(self):
        e = {"id": 878}
        self.assertIsNone(bags.check_destroy_reply(e, {"ok": True, "item": 878, "count": 3}))
        self.assertIsNone(bags.check_destroy_reply(e, {"ok": True, "result": {"item": {"id": 878, "name": "x"}}}))
        self.assertIsNone(bags.check_destroy_reply(e, {"ok": True, "item_id": "878"}))
        self.assertIn("不是计划的", bags.check_destroy_reply(e, {"ok": True, "item": 1080}))
        self.assertIn("没有物品 id", bags.check_destroy_reply(e, {"ok": True}))
        self.assertIn("失败", bags.check_destroy_reply(e, {"ok": False, "error": "busy"}))
        self.assertIn("回复不对", bags.check_destroy_reply(e, "ERR"))


class Corpses(unittest.TestCase):
    def test_worth_space(self):
        for i in (3716, 7230, 1951, 2589, 774, 422, 4345, 424242):
            self.assertTrue(bags.worth_space(i, ITEMS), i)
        for i in (878, 2251, 5785, 990012):
            self.assertFalse(bags.worth_space(i, ITEMS), i)
        self.assertTrue(bags.worth_space(1015, ITEMS, quest_ids={1015}))

    def test_kept_kind(self):
        self.assertEqual(bags.kept_kind(4306, ITEMS), "N4")
        self.assertEqual(bags.kept_kind(3716, ITEMS), "N2")
        self.assertEqual(bags.kept_kind(5573, ITEMS), "N12")
        self.assertIsNone(bags.kept_kind(878, ITEMS))
        self.assertIsNone(bags.kept_kind(2251, ITEMS))
        self.assertEqual(bags.kept_kind(2251, ITEMS, quest_ids={2251}), "N8")


SWEEP_KEEP = ("quest", "consumable", "recipe")


def sweep(test, cache):
    """Every item alone in a full bag, for a quest item (the widest purpose), with the package tables and with a table
    of every id: rare+, quest, consumables, cloth, gems and recipes never get into a plan."""
    for mats in (None, {i: {"kind": "x"} for i in cache}):
        for iid, info in cache.items():
            q = items_mod.quality_of(info, 0)
            p = bags.clear_plan("Owentank", inventory(stack(iid, quality=q)), quests(), cache, 1, CFG,
                                purpose="quest", now=NOW, materials=mats)
            bad = (q >= 3 or info.get("class") in SWEEP_KEEP or info.get("bind") == "quest" or iid in bags.CLOTH_IDS
                   or iid in bags.GEM_IDS or (info.get("class") == "trade_goods" and q >= 2))
            if bad:
                test.assertEqual(p["destroy"], [], (iid, info.get("name")))
            if p["destroy"]:
                test.assertIn(p["destroy"][0]["rule"], ("A1", "A2", "A3"))


class Sweep(unittest.TestCase):
    def test_fixture_items(self):
        sweep(self, ITEMS)

    @unittest.skipUnless(ORCA_CACHE.exists(), "orca item_info_cache.json not here")
    def test_every_orca_item(self):
        cache = items_mod.load_orca(ORCA_CACHE)
        self.assertGreater(len(cache), 200)
        sweep(self, cache)
        planned = set()
        for iid in cache:
            p = bags.clear_plan("Owentank", inventory(stack(iid, quality=items_mod.quality_of(cache[iid], 0))),
                                quests(), cache, 1, CFG, purpose="quest", now=NOW)
            planned |= {(e["id"], e["rule"]) for e in p["destroy"]}
        allowed = {i for i in bags.MATERIALS} | {i for i, v in cache.items() if items_mod.quality_of(v) == 0} | \
            {i for i, s in bags.BAG_SIZES.items() if s <= 8}
        self.assertTrue(planned)
        self.assertTrue({i for i, _ in planned} <= allowed, planned)


if __name__ == "__main__":
    unittest.main()
