"""grind v1: the pick / ready / trouble rules and the loop (a fake record, fake game, fake long move / loot+)."""
import json
import tempfile
import unittest
from pathlib import Path

from grind import core, runner
from grind.runner import Grind

# the loop's stop file (logs/grind.stop) of these tests: a temp dir, not the live one (an operator's stop file there
# stopped every loop test, 2026-12-13 01:58)
runner.LOGS = Path(tempfile.mkdtemp())

C = dict(core.DEFAULTS)
NAMES = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]
IDS = {n: str(2136 + i) for i, n in enumerate(NAMES)}


def member(n, pos=(0.0, 0.0, 0.0), hp=100, mana=100, combat=False, life="alive"):
    power = {"type": "mana", "pct": mana} if n in ("Owenheal", "Owenfrost", "Owenlight") else {"type": "rage", "pct": 0}
    return {"id": IDS[n], "ok": True, "level": 35, "pos": list(pos), "hp": {"pct": hp}, "power": power,
            "combat": combat, "alive": life == "alive", "life": life}


def mob(i, x, y=0.0, level=35, rank="normal", **kw):
    return dict({"id": str(i), "name": f"Mob{i}", "level": level, "rank": rank, "reaction": "hostile",
                 "kind": "creature", "pos": [float(x), float(y), 0.0], "hp_pct": 100, "target": None,
                 "attacking": None}, **kw)


def record(mobs=(), **over):
    ms = {n: member(n) for n in NAMES}
    for n, m in over.items():
        ms[n].update(m)
    return {"ts": 0, "members": ms, "mobs": list(mobs)}


class Pick(unittest.TestCase):
    def test_the_nearest_alone_one(self):
        m, why = core.pick(record([mob(1, 30, y=60), mob(2, 30)]), "Owentank", C, [0, 0])
        self.assertEqual(m["id"], "2")
        self.assertIn("离主力 30 码", why)

    def test_levels(self):
        for lv, ok in ((37, True), (38, False), (30, True), (29, False)):
            m, _ = core.pick(record([mob(1, 30, level=lv)]), "Owentank", C, [0, 0])
            self.assertEqual(m is not None, ok, lv)

    def test_not_alone_not_on_the_line_not_far(self):
        self.assertIsNone(core.pick(record([mob(1, 30), mob(2, 45)]), "Owentank", C, [0, 0])[0])   # 15 yd apart
        got, _ = core.pick(record([mob(1, 60), mob(2, 30, y=10)]), "Owentank", C, [0, 0])
        self.assertEqual(got["id"], "2")      # 1 is behind 2 (on the line): only 2
        self.assertIsNone(core.pick(record([mob(1, 90)]), "Owentank", C, [0, 0])[0])               # > 80 from centre

    def test_no_elites_npcs_touched_or_skipped(self):
        for m in (mob(1, 30, rank="elite"), mob(1, 30, kind="npc"), mob(1, 30, hp_pct=60),
                  mob(1, 30, target={"id": "2137"}), mob(1, 30, reaction="neutral")):
            self.assertIsNone(core.pick(record([m]), "Owentank", C, [0, 0])[0], m)
        self.assertIsNone(core.pick(record([mob(1, 30)]), "Owentank", C, [0, 0], skip={"1"})[0])

    def test_an_elite_within_60_yd_of_the_main_no_pull(self):
        """wow commander msg_8deacd5ac8d6 (1): a living hostile elite / rare / boss within elite_yd (60) of the main: no
        pull at all, the reason names it; beyond: as before."""
        for rank in ("elite", "rare", "boss"):
            m, why = core.pick(record([mob(1, 30), mob(9, -50, rank=rank, name="Deepstrider Giant", level=39)]),
                               "Owentank", C, [0, 0])
            self.assertIsNone(m, rank)
            self.assertIn("精英 Deepstrider Giant", why)
            self.assertIn("50 码外", why)
            self.assertNotIn("50", why.split("；视野里的怪")[0], "the runner's log key without the distance")
        m, _ = core.pick(record([mob(1, 30), mob(9, -65, rank="elite")]), "Owentank", C, [0, 0])
        self.assertEqual(m["id"], "1")
        m, _ = core.pick(record([mob(1, 30), mob(9, -50, rank="elite", reaction="friendly")]), "Owentank", C, [0, 0])
        self.assertEqual(m["id"], "1", "a friendly elite (a guard) does not count")

    def test_an_elite_within_60_yd_of_the_mob_not_that_mob(self):
        recs = record([mob(1, 40, y=40), mob(2, -40, y=40), mob(9, 70, y=70, rank="elite")])   # 42 yd from 1, 110 from 2
        m, _ = core.pick(recs, "Owentank", C, [0, 0])
        self.assertEqual(m["id"], "2")
        m, why = core.pick(record([mob(1, 40, y=40), mob(9, 70, y=70, rank="elite")]), "Owentank", C, [0, 0])
        self.assertIsNone(m)
        self.assertIn("60 码内有精英 1 只", why)

    def test_two_elites_at_one_distance_no_crash(self):
        """review-elite 1: two elites the same distance from the main (a tie compared the mobs: TypeError)."""
        m, why = core.pick(record([mob(1, -30), mob(8, 30, y=40, rank="elite"), mob(9, 40, y=30, rank="elite")]),
                           "Owentank", C, [0, 0])
        self.assertIsNone(m)
        self.assertIn("50 码外", why)

    def test_an_elite_near_the_way_to_the_mob(self):
        """review-elite 3: the giant 63 yd from the main and from the mob but 32 yd off the way between them."""
        rec = record([mob(1, 80, y=0), mob(9, 25, y=32, rank="elite")])
        rec["members"]["Owentank"]["pos"] = [-30.0, 0.0, 0.0]
        m, why = core.pick(rec, "Owentank", C, [0, 0])
        self.assertIsNone(m)
        self.assertIn("60 码内有精英", why)

    def test_a_neutral_elite_does_not_count(self):
        m, _ = core.pick(record([mob(1, 30), mob(9, -50, rank="elite", reaction="neutral")]), "Owentank", C, [0, 0])
        self.assertEqual(m["id"], "1")

    def test_the_elite_wait_still_names_missing_targets(self):
        """review-elite 5: with targets set, the reason keeps saying which are not in view."""
        c = dict(C, targets=["Kolkar Centaur"])
        m, why = core.pick(record([mob(1, 30), mob(9, -50, rank="elite")]), "Owentank", c, [0, 0])
        self.assertIsNone(m)
        self.assertIn("没有 Kolkar Centaur", why)
        self.assertNotIn("Kolkar", why.split("；视野里的怪")[0])

    def test_elite_yd_0_turns_it_off(self):
        m, _ = core.pick(record([mob(1, 30), mob(9, -50, rank="elite")]), "Owentank", dict(C, elite_yd=0), [0, 0])
        self.assertEqual(m["id"], "1")

    def test_targets_first(self):
        mobs = [mob(1, 20, y=60, name="Jungle Stalker"), mob(2, 60, name="Stranglethorn Tiger")]
        c = dict(C, targets=["stranglethorn tiger"])
        m, why = core.pick(record(mobs), "Owentank", c, [0, 0])
        self.assertEqual(m["id"], "2")
        self.assertIn("任务目标", why)
        m, _ = core.pick(record(mobs[:1]), "Owentank", c, [0, 0])
        self.assertEqual(m["id"], "1")                  # none of them: the others still
        m, _ = core.pick(record(mobs[:1]), "Owentank", dict(c, only_targets=True), [0, 0])
        self.assertIsNone(m)

    def test_a_neutral_one_only_when_named(self):
        shell = mob(1, 30, name="Mudrock Spikeshell", reaction="neutral")
        c = dict(C, targets=["Mudrock Spikeshell"], only_targets=True)
        m, why = core.pick(record([shell]), "Owentank", c, [0, 0])
        self.assertEqual(m["id"], "1")
        self.assertIn("任务目标", why)
        self.assertIsNone(core.pick(record([dict(shell, name="Mudrock Tortoise")]), "Owentank", c, [0, 0])[0])
        got, _ = core.pick(record([shell, mob(2, 40, name="Mudrock Spikeshell", reaction="neutral")]),
                           "Owentank", c, [0, 0])
        self.assertEqual(got["id"], "1")              # a neutral one beside it does not make it "not alone"
        self.assertIsNone(core.pick(record([shell, mob(3, 40)]), "Owentank", c, [0, 0])[0])  # a hostile one does

    def test_a_neutral_one_hitting_back_is_a_fight(self):
        shell = mob(1, 3, name="Mudrock Spikeshell", reaction="neutral", attacking="Owentank")
        self.assertTrue(core.fighting(record([shell])))
        t = core.fight_trouble(record([shell, dict(shell, id="2")]), "Owentank", C)
        self.assertIn("2 只怪在打队伍", t)

    def test_bounds(self):
        mobs = [mob(1, 30, y=10), mob(2, -30, y=-40)]
        c = dict(C, bounds=[-20.0, None, None, 20.0])        # x >= -20, y <= 20
        m, _ = core.pick(record(mobs), "Owentank", c, [0, 0])
        self.assertEqual(m["id"], "1")
        m, _ = core.pick(record(mobs), "Owentank", dict(C, bounds=[None, 0.0, None, None]), [0, 0])
        self.assertEqual(m["id"], "2")                       # x <= 0: only the one at -30
        m, _ = core.pick(record([mob(1, 30, y=30)]), "Owentank", c, [0, 0])
        self.assertIsNone(m)                                 # y 30 > 20

    def test_zones(self):
        z = [{"x": 30.0, "y": 0.0, "r": 10.0}]
        self.assertIsNone(core.pick(record([mob(1, 30)]), "Owentank", C, [0, 0], zones=z)[0])
        z = [{"x": 15.0, "y": 0.0, "r": 5.0}]                   # on the way there
        self.assertIsNone(core.pick(record([mob(1, 30)]), "Owentank", C, [0, 0], zones=z)[0])


class QuestTargets(unittest.TestCase):
    LOG = {"quests": [
        {"id": 185, "title": "Tiger Mastery", "status": "incomplete", "objectives_progress": [
            {"type": "kill", "entry": 682, "name": "Young Stranglethorn Tiger", "have": 3, "need": 10, "done": False}]},
        {"id": 186, "title": "Done one", "status": "incomplete", "objectives_progress": [
            {"type": "kill", "entry": 1, "name": "Old Kill", "have": 10, "need": 10, "done": True}]},
        {"id": 691, "title": "Worth Its Weight in Gold", "status": "incomplete", "objectives_progress": [
            {"type": "collect", "item": 4503, "name": "Witherbark Tusk", "have": 0, "need": 10, "done": False}]},
        {"id": 9, "title": "Complete", "status": "complete", "objectives_progress": [
            {"type": "kill", "name": "Gone", "have": 0, "need": 1}]}]}

    def test_kills_and_learnt_drops(self):
        drops = {"2554": {"4503": {"per_person": False}}, "2565": {"878": {}}}
        q = core.quest_targets({"Owenheal": self.LOG}, drops, {"2554": "Witherbark Axe Thrower", "2565": "X"})
        self.assertEqual(set(q), {"young stranglethorn tiger", "witherbark axe thrower"})
        self.assertIn("3/10", q["young stranglethorn tiger"])
        self.assertIn("Witherbark Tusk", q["witherbark axe thrower"])

    def test_pick_uses_them(self):
        mobs = [mob(1, 20, y=60, name="Jungle Stalker"), mob(2, 60, name="Young Stranglethorn Tiger")]
        m, why = core.pick(record(mobs), "Owentank", dict(C, _quest=["young stranglethorn tiger"]), [0, 0])
        self.assertEqual(m["id"], "2")

    def test_bad_logs(self):
        self.assertEqual(core.quest_targets({"a": None, "b": {"quests": [None, {"objectives_progress": [None]}]}}), {})


class Ready(unittest.TestCase):
    def test_ready(self):
        self.assertIsNone(core.ready(record(), "Owentank", C))

    def test_not_ready(self):
        self.assertIn("血量", core.ready(record(Owenblade={"hp": {"pct": 69}}), "Owentank", C))
        self.assertIn("蓝", core.ready(record(Owenheal={"power": {"type": "mana", "pct": 59}}), "Owentank", C))
        self.assertIsNone(core.ready(record(Owenlight={"power": {"type": "mana", "pct": 10}}), "Owentank", C))
        self.assertIn("战斗", core.ready(record(Owenfrost={"combat": True}), "Owentank", C))
        self.assertIn("活着", core.ready(record(Owenheal={"life": "ghost", "alive": False}), "Owentank", C))
        self.assertIn("战斗", core.ready(record([mob(1, 30, attacking="Owenheal")]), "Owentank", C))


class Trouble(unittest.TestCase):
    def test_trouble(self):
        self.assertEqual(core.fight_trouble(record([mob(1, 3, attacking="Owentank")]), "Owentank", C), [])
        t = core.fight_trouble(record([mob(1, 3, attacking="Owentank"), mob(2, 4, target={"id": "2137"})]),
                               "Owentank", C)
        self.assertIn("2 只怪在打队伍", t)
        t = core.fight_trouble(record([mob(1, 3, attacking="Owentank", rank="elite")]), "Owentank", C)
        self.assertTrue(any("elite" in x for x in t))
        t = core.fight_trouble(record(Owenheal={"hp": {"pct": 25}}), "Owentank", C)
        self.assertEqual(t, ["Owenheal 血量 25%"])


class Xp(unittest.TestCase):
    def test_gain(self):
        self.assertEqual(core.xp_gain({"level": 35, "cur": 100, "max": 1000}, {"level": 35, "cur": 400, "max": 1000}), 300)
        self.assertEqual(core.xp_gain({"level": 35, "cur": 900, "max": 1000}, {"level": 36, "cur": 50, "max": 1100}), 150)
        self.assertIsNone(core.xp_gain(None, {"level": 35, "cur": 1, "max": 2}))
        self.assertEqual(core.xp_of({"xp": {"cur": 11405, "next": 67100}, "level_num": 35}),
                         {"level": 35, "cur": 11405, "max": 67100})
        self.assertIsNone(core.xp_of({"xp": "x"}))


BADLANDS_QUESTS = {"quests": [
    {"id": 703, "title": "Barbecued Buzzard Wings", "status": "incomplete",
     "objectives_progress": [{"type": "kill", "name": "Buzzard", "have": 1, "need": 4}]},
    {"id": 710, "title": "Study of the Elements: Rock", "status": "incomplete",
     "objectives_progress": [{"type": "kill", "name": "Lesser Rock Elemental", "have": 6, "need": 10}]},
    {"id": 202, "title": "Colonel Kurzen", "status": "incomplete",
     "objectives_progress": [{"type": "kill", "name": "Kurzen Medicine Man", "have": 2, "need": 8}]},
    {"id": 999, "title": "Something New", "status": "incomplete",
     "objectives_progress": [{"type": "kill", "name": "Never Seen Beast", "have": 0, "need": 5}]}]}
SEEN = {"buzzard": ["Badlands"], "lesser rock elemental": ["Badlands", "Searing Gorge"],
        "kurzen medicine man": ["Stranglethorn Vale"]}


class QuestZones(unittest.TestCase):
    """wow commander 2026-12-13 msg_1b34a830e981: quest targets only of the zone the main is in (a target seen only in
    other zones is left out; one never seen anywhere stays). 20:12 STV: Badlands' buzzard and lesser rock elemental
    were in every "没有合适的怪" line."""

    def test_zone_filter(self):
        q = {"buzzard": "a", "lesser rock elemental": "b", "kurzen medicine man": "c", "never seen beast": "d"}
        kept, dropped = core.zone_filter(q, SEEN, "Stranglethorn Vale")
        self.assertEqual(sorted(kept), ["kurzen medicine man", "never seen beast"])
        self.assertEqual(dropped, {"buzzard": ["Badlands"], "lesser rock elemental": ["Badlands", "Searing Gorge"]})
        kept, dropped = core.zone_filter(q, SEEN, "Badlands")
        self.assertEqual(sorted(kept), ["buzzard", "lesser rock elemental", "never seen beast"])
        self.assertEqual(list(dropped), ["kurzen medicine man"])
        self.assertEqual(core.zone_filter(q, SEEN, None), (q, {}), "the zone not known: all kept")

    def run_in(self, zone):
        w = World()
        w.rec = record([mob(1, 30)], **{n: {"zone": zone} for n in NAMES})
        g, log = grind(w, quest_targets=True)
        Path(g.mob_zones_path).write_text(json.dumps({"schema": 1, "mobs": SEEN}), encoding="utf-8")
        g.mob_zones = g._load_mob_zones()
        g.call = lambda member, tool, **a: BADLANDS_QUESTS if tool == "quest_log" else "OK"
        g.read_quests(w.t)
        return g, lines(log)

    def test_stv_no_badlands_targets(self):
        g, out = self.run_in("Stranglethorn Vale")
        self.assertEqual(g.cfg["_quest"], ["kurzen medicine man", "never seen beast"])
        q = [x for x in out if "quest_targets" in x][-1]
        self.assertEqual((q["zone"], sorted(q["other_zones"])), ("Stranglethorn Vale", ["buzzard", "lesser rock elemental"]))

    def test_badlands_lists_them_as_before(self):
        g, out = self.run_in("Badlands")
        self.assertEqual(g.cfg["_quest"], ["buzzard", "lesser rock elemental", "never seen beast"])

    def test_it_learns_where_it_sees_mobs_and_seeds_from_its_log(self):
        w = World()
        w.rec = record([dict(mob(1, 30), name="Jungle Stalker")], **{n: {"zone": "Stranglethorn Vale"} for n in NAMES})
        g, log = grind(w)
        g.learn_zones(w.rec, w.t)
        self.assertEqual(g.mob_zones.get("jungle stalker"), ["Stranglethorn Vale"])
        self.assertEqual(json.loads(Path(g.mob_zones_path).read_text(encoding="utf-8"))["mobs"]["jungle stalker"],
                         ["Stranglethorn Vale"], "saved")
        from grind.runner import seed_mob_zones
        d = Path(tempfile.mkdtemp())
        (d / "grind.jsonl").write_text("\n".join(json.dumps(x) for x in (
            {"t": "x", "started": True, "cfg": {"centers": [[0, -6790.0, -3333.0, 0.0]]}},
            {"t": "x", "pull": "attack", "mob": {"name": "Buzzard", "pos": [-6790.0, -3333.0, 240.0]}})), encoding="utf-8")
        self.assertEqual(seed_mob_zones(d / "grind.jsonl"), {"buzzard": ["Badlands"]})


class LevelBelow(unittest.TestCase):
    """wow commander 2026-12-13 msg_762a6ef1b546: --level-below N (default 5, at most 8) lets the L30 River Crocolisk
    in for a L36 main; a grey mob (the server's grey line, core.grey_level: 28 at 36) never."""

    def pick(self, mlv, **cfg):
        rec = record([dict(mob(1, 30, level=mlv), name="River Crocolisk")], **{n: {"level": 36} for n in NAMES})
        return core.pick(rec, "Owentank", dict(C, **cfg), [0, 0])[0]

    def test_default_5_as_before(self):
        self.assertEqual(C["level_below"], 5)
        self.assertIsNone(self.pick(30), "L30 below 36 - 5")
        self.assertIsNotNone(self.pick(31))

    def test_level_below_6_takes_the_l30_crocolisk(self):
        self.assertIsNotNone(self.pick(30, level_below=6))
        self.assertIsNone(self.pick(29, level_below=6))

    def test_grey_never(self):
        self.assertEqual([core.grey_level(lv) for lv in (5, 10, 36, 39, 40, 59, 60)], [0, 4, 28, 31, 31, 47, 51])
        self.assertIsNone(self.pick(28, level_below=8), "L28 is grey to a L36")
        self.assertIsNotNone(self.pick(29, level_below=8))

    def test_the_argument(self):
        from grind import __main__ as gm
        self.assertEqual(gm.main(["--level-below", "9", "--minutes", "0.01"]), 2, "at most 8")
        self.assertEqual(gm.main(["--level-below", "-1", "--minutes", "0.01"]), 2)


class Packs(unittest.TestCase):
    """wow commander msg_427f1ebd123b: --pack-max 3: after the pair wait, up to three normal mobs at most the main's
    level + 1 pulled together (neighbours within alone_yd <= 2, no elite / rare, no fourth within alone_yd of any);
    pack_max 2 (the default): as before (alone or a pair)."""
    LV = {n: {"level": 37} for n in NAMES}

    def camp(self, extra=(), level=36, rank="normal"):
        ms = [dict(mob("a", 30.0, 0.0, level=36), name="Shadowforge Tunneler"),
              dict(mob("b", 36.0, 4.0, level=level, rank=rank), name="Shadowforge Darkweaver"),
              dict(mob("c", 34.0, -6.0, level=37), name="Shadowforge Tunneler")]
        return record(ms + [dict(mob(k, *p, level=36), name="Shadowforge Tunneler") for k, p in extra], **self.LV)

    def test_three_with_pack_max_3_not_with_2(self):
        self.assertIsNone(core.pick(self.camp(), "Owentank", C, [0, 0], pairs=True)[0], "default 2: three left alone")
        m, why = core.pick(self.camp(), "Owentank", dict(C, pack_max=3), [0, 0], pairs=True)
        self.assertEqual(m["id"], "a")
        self.assertEqual(sorted(x["id"] for x in m["pair"]["pack"]), ["b", "c"])
        self.assertIsNone(core.pick(self.camp(), "Owentank", dict(C, pack_max=3), [0, 0])[0], "not before the wait")

    def test_no_fourth_no_elite_no_one_two_levels_up(self):
        c3 = dict(C, pack_max=3)
        self.assertIsNone(core.pick(self.camp(extra=[("d", (45.0, 0.0))]), "Owentank", c3, [0, 0], pairs=True)[0])
        self.assertIsNone(core.pick(self.camp(rank="elite"), "Owentank", c3, [0, 0], pairs=True)[0])
        self.assertIsNone(core.pick(self.camp(level=39), "Owentank", c3, [0, 0], pairs=True)[0], "39 > 37 + 1")
        self.assertIsNotNone(core.pick(self.camp(level=38), "Owentank", c3, [0, 0], pairs=True)[0], "38 = 37 + 1")

    def test_review_pack_shapes(self):
        c3 = dict(C, pack_max=3)
        spread = record([dict(mob("a", 30.0, 0.0, level=36)), dict(mob("b", 30.0, 19.0, level=36)),
                         dict(mob("c", 30.0, -19.0, level=36))], **self.LV)
        self.assertIsNone(core.pick(spread, "Owentank", c3, [0, 0], pairs=True)[0], "38 yd apart: no pack (2)")
        chain = record([dict(mob("a", 30.0, 0.0, level=36)), dict(mob("b", 42.0, 0.0, level=36)),
                        dict(mob("c", 34.0, 8.0, level=36))], **self.LV)              # b 12 yd off: no pack
        self.assertIsNone(core.pick(chain, "Owentank", c3, [0, 0], pairs=True)[0], "review-pack2 4: 10 yd from it")
        far_one = record([dict(mob("a", 30.0, 0.0, level=36)), dict(mob("b", 30.0, 16.0, level=38))], **self.LV)
        self.assertIsNone(core.pick(far_one, "Owentank", c3, [0, 0], pairs=True)[0], "two: the pair rule (1)")
        el = self.camp(extra=[])
        el["mobs"].append(dict(mob("e", 34.0, -62.0, level=40, rank="elite")))   # 56 yd from c, 62+ from a
        m, why = core.pick(el, "Owentank", c3, [0, 0], pairs=True)
        self.assertIsNone(m, "an elite 56 yd from a companion (3)")
        lv0 = dict(c3, level_above=0)
        self.assertIsNone(core.pick(self.camp(level=38), "Owentank", lv0, [0, 0], pairs=True)[0], "--level-above 0 (5)")

    def test_a_pulled_pack_is_no_abnormal_fight(self):
        rec = record([mob(k, 3.0 * i, attacking="Owentank") for i, k in enumerate("abc")], **self.LV)
        self.assertEqual(core.fight_trouble(rec, "Owentank", C, expect=3), [])
        self.assertTrue(any("3 只怪" in x for x in core.fight_trouble(rec, "Owentank", C)), "one pulled, three on it")

    def test_the_cli_flag(self):
        from grind import __main__ as gm
        self.assertEqual(gm.main(["--pack-max", "4", "--minutes", "0"]), 2, "--pack-max must be 2..3")


class Pairs(unittest.TestCase):
    """wow commander 2026-12-13 msg_79054a65455f: after 60 s with no single mob to pull, a pair may be pulled (the mob
    and one companion within 10 yd, no third hostile within alone_yd 20 of either, both normal and at most the
    main's level). 20:12-20:14 STV Kurzen camp: three Medicine Men 3.3-9.3 yd apart are still left alone."""
    MAIN = {n: {"pos": [-11578.4, -593.4, 28.0], "level": 36} for n in NAMES}
    KURZEN = [dict(mob("a", -11585.4, -615.9, level=32), name="Kurzen Medicine Man"),
              dict(mob("b", -11590.8, -619.7, level=33), name="Kurzen Medicine Man"),
              dict(mob("c", -11594.1, -619.2, level=33), name="Kurzen Medicine Man"),
              dict(mob("d", -11593.2, -627.4, level=33), name="Kurzen Jungle Fighter")]

    def cfg(self, **kw):
        return dict(C, radius_yd=45.0, level_above=0, level_below=5, targets=["Kurzen Medicine Man"], **kw)

    def test_the_kurzen_three_are_still_left_alone(self):
        m, why = core.pick(record(self.KURZEN, **self.MAIN), "Owentank", self.cfg(), [-11578.4, -593.4], pairs=True)
        self.assertIsNone(m, why)
        self.assertIn("旁边还有怪", why)

    def two(self, rank="normal", level=33, third=None):
        ms = [dict(mob("a", 20.0, 0.0, level=33), name="Kurzen Medicine Man"),
              dict(mob("b", 26.0, 0.0, level=level, rank=rank), name="Kurzen Jungle Fighter")]
        if third:
            ms.append(dict(mob("c", *third, level=33), name="Kurzen Jungle Fighter"))
        return record(ms, **{n: {"level": 36} for n in NAMES})

    def test_a_pair_after_the_wait_not_before(self):
        cfg = self.cfg()
        self.assertIsNone(core.pick(self.two(), "Owentank", cfg, [0, 0])[0], "no wait: no pair")
        m, why = core.pick(self.two(), "Owentank", cfg, [0, 0], pairs=True)
        self.assertEqual((m["id"], m["pair"]["id"], m["pair"]["yd"]), ("a", "b", 6.0))
        self.assertIn("和 Kurzen Jungle Fighter（33 级，6 码）一起拉", why)

    def test_no_pair_with_an_elite_a_higher_level_or_a_third(self):
        cfg = self.cfg()
        for kw in ({"rank": "elite"}, {"level": 37}, {"third": (40.0, 0.0)}):   # the third 14 yd from the companion
            self.assertIsNone(core.pick(self.two(**kw), "Owentank", cfg, [0, 0], pairs=True)[0], kw)

    def test_the_loop_waits_60_s_then_pulls_the_pair_with_a_pull_pair_line(self):
        w = World()
        w.rec = self.two()
        g, log = grind(w, radius_yd=45.0, level_above=0, targets=["Kurzen Medicine Man"])
        g.tick()
        self.assertEqual(w.calls, [], "no single one: wait")
        w.t += 59
        g.tick()
        self.assertEqual(w.calls, [], "59 s: still no pair")
        w.t += 2
        g.tick()
        self.assertEqual([(c[1], c[2].get("target")) for c in w.calls], [("attack", "a")])
        pp = [x for x in lines(log) if "pull_pair" in x]
        self.assertEqual(len(pp), 1)
        self.assertEqual([(x["name"], x["level"]) for x in pp[0]["pull_pair"]],
                         [("Kurzen Medicine Man", 33), ("Kurzen Jungle Fighter", 33)])
        self.assertEqual((pp[0]["apart_yd"], pp[0]["waited_s"]), (6.0, 61.0))
        self.assertEqual([x["pull_pair"][0]["yd"] for x in pp], [20.0])


class Game:
    def __init__(self, world):
        self.world = world

    def __call__(self, member):
        world = self.world

        class Cl:
            def call(self, tool, **a):
                world.calls.append((member, tool, a))
                if tool == "status":
                    return {"xp": {"cur": world.xp, "next": 67100}, "level_num": 35}
                return "OK"
        return Cl()


class UnderWater(unittest.TestCase):
    """wow commander 2026-12-13 msg_0b6b1de2af6c: 23:15-23:30 STV grind pulled Snapjaw Crocolisks in the river
    (23:29 one at (-12142.1, -341.1, -0.9)); the five held their breath at about z 8.0 there (Owenheal 23:29:13 at
    (-12152.6, -340.2, 8.0)), down to 15.5 s. A mob within WET_NEAR_YD of an under-water point and at most WET_DZ above
    it is not pulled; one on the bank above is."""
    MAIN = (-12109.8, -305.7, 11.2)
    WET = [[-12152.6, -340.2, 8.0], [-12149.1, -348.6, 8.0]]

    def rec(self, *mobs):
        r = record(list(mobs))
        for n in NAMES:
            r["members"][n]["pos"] = list(self.MAIN)
        return r

    def croc(self):
        return dict(mob(1, -12142.1, -341.1), name="Snapjaw Crocolisk", pos=[-12142.1, -341.1, -0.9])

    def basilisk(self, z=12.5):
        """On the bank: 24 yd from the croc (not its neighbour), 24 yd from the second under-water point, 4.5 yd above."""
        return dict(mob(2, -12128.0, -360.0), name="Cold Eye Basilisk", pos=[-12128.0, -360.0, z])

    def test_the_rule(self):
        self.assertTrue(core.under_water([-12142.1, -341.1, -0.9], self.WET))
        self.assertTrue(core.under_water([-12142.1, -341.1, 9.0], self.WET), "8.0 + WET_DZ 1: still the water")
        self.assertFalse(core.under_water([-12142.1, -341.1, 9.1], self.WET), "above: the bank")
        self.assertFalse(core.under_water([-12100.0, -341.1, -0.9], self.WET), "farther than 25 yd: not known")
        self.assertFalse(core.under_water([-12142.1, -341.1, -0.9], []))

    def test_the_croc_in_the_river_is_skipped_the_basilisk_on_the_bank_pulled(self):
        center = [-12140.0, -335.0]
        m, why = core.pick(self.rec(self.croc()), "Owentank", C, center, wet=self.WET)
        self.assertIsNone(m)
        self.assertIn("在水下 1 只", why)
        m, why = core.pick(self.rec(self.croc(), self.basilisk()), "Owentank", C, center, wet=self.WET)
        self.assertEqual(m["name"], "Cold Eye Basilisk", why)
        m, why = core.pick(self.rec(self.basilisk(z=9.0)), "Owentank", C, center, wet=self.WET)
        self.assertIsNone(m, "the same place 1 yd above the under-water point: the water")
        m, _ = core.pick(self.rec(self.croc()), "Owentank", dict(C, water_ok=True), center, wet=self.WET)
        self.assertEqual(m["name"], "Snapjaw Crocolisk", "--water-ok")
        m, _ = core.pick(self.rec(self.croc()), "Owentank", C, center)
        self.assertEqual(m["name"], "Snapjaw Crocolisk", "no under-water point known: as before")

    def test_the_points_from_the_guards_logs_the_long_move_and_the_record(self):
        w = World()
        g, _ = grind(w, center=(-12140.0, -335.0))
        logs = Path(tempfile.mkdtemp())
        g.seed_logs = logs
        now = runner.utc(w.t)
        old = runner.utc(w.t - runner.WET_LOG_S - 10)
        (logs / "decide_Owenheal.jsonl").write_text("\n".join(json.dumps(x) for x in [
            {"t": now, "breath": "notice", "at": [-12152.6, -340.2, 8.0]},
            {"t": now, "breath": "surface", "from": [-12155.4, -339.4, 8.0], "to": [-12156.1, -356.9, 10.4]},
            {"t": now, "breath": "ok", "at": [-12109.0, -326.2, 10.2]},           # surfaced: not under water
            {"t": old, "breath": "notice", "at": [-1.0, -1.0, 1.0]},                # older than WET_LOG_S
        ]) + "\nnot json\n", encoding="utf-8")
        g.water = lambda: [{"id": 8, "map": 0, "dives": [[-12261.3, -331.5, 8.2]]},
                           {"id": 9, "map": 1, "dives": [[5.0, 5.0, 5.0]]}]
        rec = self.rec()
        for n in NAMES:
            rec["members"][n]["map"] = 0
        rec["members"]["Owenfrost"].update(breath={"remaining_sec": 40, "state": "draining"}, swimming=True,
                                           pos=[-12150.0, -345.0, 7.5], status_age_s=0.4)
        rec["members"]["Owenheal"].update(breath={"remaining_sec": 50, "state": "recovering"}, swimming=False,
                                          pos=[-12109.0, -326.2, 10.2], status_age_s=0.4)   # refilling on the bank
        rec["members"]["Owenlight"].update(breath={"remaining_sec": 20, "state": "draining"}, swimming=True,
                                           pos=[-12120.0, -322.0, 10.8], status_age_s=30.0)   # stale: he is out
        rec["members"]["Owenblade"].update(breath={"remaining_sec": 20, "state": "draining"}, swimming=None,
                                           pos=[-12151.0, -352.0, 7.9], status_age_s=1.0)     # swimming unknown
        g.learn_wet(rec, w.t)
        pts = g.wet_points(w.t, rec)
        self.assertIn([-12152.6, -340.2, 8.0], pts)
        self.assertIn([-12155.4, -339.4, 8.0], pts)
        self.assertIn([-12261.3, -331.5, 8.2], pts)
        self.assertIn([-12150.0, -345.0, 7.5], pts, "the one holding his breath now")
        self.assertNotIn([-1.0, -1.0, 1.0], pts)
        self.assertNotIn([5.0, 5.0, 5.0], pts, "another map's dives")
        self.assertNotIn([-12109.0, -326.2, 10.2], pts, "a bar refilling ashore (review-grind-water 2)")
        self.assertNotIn([-12120.0, -322.0, 10.8], pts, "a 30 s old status (review-grind-water2 1)")
        self.assertIn([-12151.0, -352.0, 7.9], pts, "draining, swimming unknown: counted")

    def test_a_pair_with_its_companion_in_the_water_is_not_pulled(self):
        """review-grind-water 1: a bank croc pulled with its companion 9 yd away in the river: no."""
        center = [-12140.0, -335.0]
        bank = dict(mob(3, -12134.0, -337.0), name="Snapjaw Crocolisk", pos=[-12134.0, -337.0, 12.5])   # 9.1 yd
        m, why = core.pick(self.rec(bank, self.croc()), "Owentank", dict(C, water_ok=True), center, pairs=True,
                           wet=self.WET)
        self.assertEqual((m or {}).get("pair", {}).get("name"), "Snapjaw Crocolisk", ("a pair without the rule", why))
        river = self.croc()
        m, why = core.pick(self.rec(bank, river), "Owentank", C, center, pairs=True, wet=self.WET)
        self.assertIsNone(m, why)
        self.assertIn("在水下", why)

    def test_points_kept_across_runs_and_learnt_while_fighting(self):
        """review-grind-water 3-4: learnt on every tick (here while pulling), saved per map, read by the next run."""
        w = World()
        w.rec = self.rec(self.basilisk())
        for n in NAMES:
            w.rec["members"][n]["map"] = 0
        g, _ = grind(w, center=(-12140.0, -335.0))
        g.state = "pulling"
        w.rec["members"]["Owenheal"].update(breath={"state": "draining", "remaining_sec": 30}, swimming=True,
                                            pos=[-12152.6, -340.2, 8.0], status_age_s=0.5)
        g.tick()
        self.assertIn([-12152.6, -340.2, 8.0], [x[:3] for x in g.wet_kept["0"]])
        g.wet_save_t = -1e18
        g._save_wet(w.t + 100)
        g2, _ = grind(w)
        g2.wet_path = g.wet_path
        g2.wet_kept = g2._load_wet()
        self.assertIn([-12152.6, -340.2, 8.0], g2.wet_points(w.t, w.rec))

    def test_dedupe_per_member_and_bad_numbers(self):
        w = World()
        g, _ = grind(w)
        rec = self.rec()
        for i, n in enumerate(NAMES):
            rec["members"][n].update(map=0, swimming=True, breath={"state": "draining"}, status_age_s=0.5,
                                     pos=[-12150.0 + 10 * i, -340.0, 8.0])
        g.learn_wet(rec, w.t)
        g.learn_wet(rec, w.t + 1)                     # nobody moved: nothing new
        self.assertEqual(len(g.wet_kept["0"]), 5)
        rec["members"]["Owenheal"]["pos"] = [-12150.5, -340.4, 8.1]   # into Owentank's 3 yd cell: nothing new
        g.learn_wet(rec, w.t + 2)
        self.assertEqual(len(g.wet_kept["0"]), 5, "one point a cell of the map (review-grind-water2 nit 3)")
        g.wet_path.write_text(json.dumps({"0": [["1", "2", "3", "4"], [1, 2], [5.0, 6.0, 7.0, 8.0]]}))
        self.assertEqual(g._load_wet(), {"0": [[1.0, 2.0, 3.0, 4.0], [5.0, 6.0, 7.0, 8.0]]}, "numbers (nit 4)")
        g.wet_path.write_text('{"0": [[NaN, 1, 2, 3], [1, Infinity, 2, 3], [5.0, 6.0, 7.0, 8.0]]}')
        self.assertEqual(g._load_wet(), {"0": [[5.0, 6.0, 7.0, 8.0]]}, "no NaN / inf (review-grind-water3 nit 2)")
        self.assertFalse(core.under_water([1.0, 2.0, 3.0], [["x", 2.0, 3.0]]), "a bad number is no water")
        g.water = lambda: [{"map": 0, "dives": [[1.0, "z", None]]}]
        self.assertIsInstance(g.wet_points(w.t, rec), list)

    def test_the_stop_saves_the_newest_points(self):
        """review-grind-water2 item 2: grind stops (here at once: the stop file) -> wet.json has the points."""
        w = World()
        g, _ = grind(w)
        g.wet_kept = {"0": [[1.0, 2.0, 3.0, 4.0]]}
        g.wet_dirty, g.wet_save_t = True, w.t        # saved a moment ago: the 60 s would hold it back
        (runner.LOGS / "grind.stop").write_text("")
        try:
            g.run()
        finally:
            (runner.LOGS / "grind.stop").unlink()
        self.assertEqual(json.loads(g.wet_path.read_text()), {"0": [[1.0, 2.0, 3.0, 4.0]]})

    def test_water_ok_in_the_loop(self):
        w = World()
        w.rec = self.rec(self.croc())
        g, _ = grind(w, center=(-12140.0, -335.0))
        g.cfg["water_ok"] = True
        g.wet_points = lambda now, rec: list(self.WET)
        for _ in range(3):
            g.tick()
            w.t += 1
        self.assertTrue([c for c in w.calls if c[1] == "attack"], "--water-ok: the croc is pulled")

    def test_unreadable_sources_are_none(self):
        w = World()
        g, _ = grind(w)
        g.seed_logs = Path("/nonexistent/logs")

        def boom():
            raise OSError("gone")
        g.water = boom
        self.assertEqual(g.wet_points(w.t, record()), [])

    def test_the_loop_skips_it(self):
        w = World()
        w.rec = self.rec(self.croc())
        g, log = grind(w, center=(-12140.0, -335.0))
        g.wet_points = lambda now, rec: list(self.WET)
        for _ in range(3):
            g.tick()
            w.t += 1
        self.assertFalse([c for c in w.calls if c[1] == "attack"], w.calls)
        self.assertTrue(any("在水下" in str(x.get("wait") or x.get("why") or "") for x in lines(log)))


class StopMyMove(unittest.TestCase):
    """wow commander msg_99ecea5d7eac: 2026-12-14 02:46:36 grind stopped; the long move it had started at 02:46:11
    (to 0:-12006,-706) walked on and gathered members who had hearthed to Booty Bay, 2,765 yd off. Now grind's end
    stops the long move only when it moves to the "to" grind itself started."""
    TO = "0:-12006,-706,14.49"

    def setup(self, phase, to):
        w = World()
        g, log = grind(w)
        g.my_move = self.TO
        w.lm = {"phase": phase, "to": to}
        w.posts.clear()
        return w, g, log

    def stops(self, w):
        return [u for u, _ in w.posts if u.endswith("/api/longmove/stop")]

    def test_its_own_move_is_stopped(self):
        w, g, log = self.setup("moving", self.TO)
        self.assertTrue(g.stop_my_move())
        self.assertEqual(len(self.stops(w)), 1)
        self.assertTrue(any(x.get("stop_move") == "sent" for x in lines(log)))

    def test_another_ones_move_is_left_alone(self):
        w, g, _ = self.setup("moving", "0:-14466,421,24.09")     # the navigator's own move to Booty Bay
        self.assertFalse(g.stop_my_move())
        self.assertEqual(self.stops(w), [])

    def test_not_moving_nothing_sent(self):
        for phase in ("arrived", "stopped", "idle"):
            w, g, _ = self.setup(phase, self.TO)
            self.assertFalse(g.stop_my_move(), phase)
            self.assertEqual(self.stops(w), [], phase)

    def test_never_started_one(self):
        w, g, _ = self.setup("moving", self.TO)
        g.my_move = None
        self.assertFalse(g.stop_my_move())
        self.assertEqual(self.stops(w), [])

    def test_the_long_move_unreadable(self):
        w, g, log = self.setup("moving", self.TO)

        def boom(url, timeout=1.5):
            raise OSError("connection refused")
        g.http = boom
        self.assertFalse(g.stop_my_move())
        self.assertEqual(self.stops(w), [])
        self.assertTrue(any(x.get("stop_move") == "unknown" for x in lines(log)))

    def test_a_centre_move_is_recorded_and_the_end_stops_it(self):
        """The real path: go_center records its "to"; the stop file ends grind -> run() stops that move."""
        w = World()
        g, _ = grind(w, center=None, centers=[[0, -11590.0, -620.0, 28.5], [0, -12006.0, -706.0, 14.49]])
        self.assertIsNone(g.go_center(1, w.t, "test"))
        self.assertEqual(g.my_move, "0:-12006,-706,14.49")
        w.lm = {"phase": "moving", "to": g.my_move}
        w.posts.clear()
        (runner.LOGS / "grind.stop").write_text("")
        try:
            g.run()
        finally:
            (runner.LOGS / "grind.stop").unlink()
        self.assertEqual(len(self.stops(w)), 1)
        self.assertEqual([b for u, b in w.posts if u.endswith("/api/longmove/stop")], [{}], "no exit: true")

    def test_the_start_move_to_the_centre_too(self):
        """review-grind-stopmove 3: move_to_center (grind's start, the main far off) records its "to" as well."""
        w = World()
        g, _ = grind(w, center=None, centers=[[0, -12006.0, -706.0, 14.49]])
        mm = w.rec["members"]["Owentank"]
        self.assertIsNone(g.move_to_center(w.t, mm, [0.0, 0.0, 0.0]))
        self.assertEqual(g.my_move, "0:-12006,-706,14.49")
        w.lm = {"phase": "moving", "to": g.my_move}
        w.posts.clear()
        self.assertTrue(g.stop_my_move())

    def test_after_arrival_it_is_not_ours_any_more(self):
        """review-grind-stopmove 1: once its move is over, a later move to the same "to" is someone else's."""
        w = World()
        g, _ = grind(w, centers=[[0, -12006.0, -706.0, 14.49]])
        g.go_center(0, w.t, "test")
        w.lm = {"phase": "arrived", "to": g.my_move}
        w.t += 5
        g.tick()
        self.assertIsNone(g.my_move)
        w.lm = {"phase": "moving", "to": "0:-12006,-706,14.49"}      # the navigator, the same target
        w.posts.clear()
        self.assertFalse(g.stop_my_move())


class CentreHere(unittest.TestCase):
    """wow commander msg_38fe9cacc14f (17:03 Alterac, the 4th time today): the move to a centre stopped short for a
    fight / crowd at it ("终点附近有怪(堆)", near_target): the main's spot becomes this centre; grind goes on there."""

    def run_to(self, first):
        w = World()
        far = [0.0, 300.0, 5.0]
        w.rec = record([], **{n: {"pos": list(far), "level": 37} for n in NAMES})
        g, log = grind(w, center=None, centers=[[0, 0.0, 0.0, 1.0], [0, 900.0, 0.0, 2.0]])
        if first:
            self.assertIsNone(g.move_to_center(w.t, w.rec["members"]["Owentank"], far))
        else:
            self.assertIsNone(g.go_center(1, w.t, "test"))
        w.lm = {"phase": "stopped", "why": "终点附近有怪堆：离终点 85 码时打了一架", "near_target": {"left_yd": 85, "crowd": 4}}
        w.t += 5
        return w, g, log, far

    def test_the_first_move_goes_on_at_the_main(self):
        w, g, log, far = self.run_to(True)
        self.assertIsNone(g.tick())
        self.assertEqual(g.state, "idle")
        self.assertEqual(g.center, far[:2])
        self.assertEqual(g.cfg["centers"][0], [0, 0.0, 0.0, 1.0], "review 1: the configured centre stays")
        m = [x for x in lines(log) if x.get("center") == "moved_here"][-1]
        self.assertEqual((m["old"], m["new"], m["left_yd"]), ([0.0, 0.0], far[:2], 85))
        self.assertIn("中心改为当前位置", m["text"])
        self.assertFalse([x for x in lines(log) if x.get("move_to_center") == "not_arrived"])

    def test_a_later_centre_too(self):
        w, g, log, far = self.run_to(False)
        self.assertIsNone(g.tick())
        self.assertEqual((g.state, g.ci, g.center), ("idle", 1, far[:2]))
        self.assertEqual(g.moved_fail, 0)

    def test_a_retreat_or_someone_elses_move_does_not_move_it(self):
        """review-grind-centre-here 2, 3."""
        w, g, log, far = self.run_to(True)
        w.lm = dict(w.lm, retreated={"n": 1})
        self.assertIn("没走到中心", g.tick())
        w, g, log, far = self.run_to(True)
        w.lm = dict(w.lm, to="0:5,5,5")
        self.assertIn("没走到中心", g.tick())

    def test_another_stop_still_ends_the_first_move(self):
        w, g, log, far = self.run_to(True)
        w.lm = {"phase": "stopped", "why": "前方有高等级怪：X"}
        self.assertIn("没走到中心", g.tick())

class EliteOk(unittest.TestCase):
    """wow commander msg_9e4a4e5dc2e3: --elite-ok NAME: an elite / rare of that name is pulled, alone only, at most
    the main's level + 3; other elites hold off as before; its fight is no abnormal one; grind's walks ignore it."""

    def cfg(self, **kw):
        return dict(C, elite_ok=["Kurzen Elite"], **kw)

    def test_a_named_elite_alone_is_picked(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite")], **{n: {"level": 37} for n in NAMES})
        m, why = core.pick(rec, "Owentank", self.cfg(), [0, 0])
        self.assertEqual(m["id"], "1", why)

    def test_not_without_the_flag_or_another_name(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite")], **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", C, [0, 0])[0])
        rec = record([mob(1, 30, level=38, rank="elite", name="Other Elite")], **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_level_cap_is_main_plus_three(self):
        for lv, ok in ((40, True), (41, False)):
            rec = record([mob(1, 30, level=lv, rank="elite", name="Kurzen Elite")], **{n: {"level": 37} for n in NAMES})
            self.assertEqual(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0] is not None, ok, lv)

    def test_alone_only_even_with_pairs(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite"), mob(2, 35, level=35)],
                     **{n: {"level": 37} for n in NAMES})
        got = core.pick(rec, "Owentank", self.cfg(), [0, 0], pairs=True)[0]
        self.assertTrue(got is None or got["id"] != "1")

    def test_another_elite_still_holds_off(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite"),
                      mob(2, -40, level=38, rank="elite", name="Other Elite")], **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_named_elite_is_no_reason_to_hold_off_a_normal_pull(self):
        """review-grind-elite-ok tests: the elite 50 yd from the main, more than 60 from the normal one."""
        rec = record([mob(1, 30, level=36), mob(2, -40, level=38, rank="elite", name="Kurzen Elite", y=30)],
                     **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", C, [0, 0])[0], "without the flag it holds off")
        self.assertIsNotNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_a_named_elite_too_high_still_holds_off(self):
        rec = record([mob(1, 30, level=36), mob(2, -40, level=43, rank="elite", name="Kurzen Elite", y=30)],
                     **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_a_normal_mob_near_a_named_elite_is_not_pulled(self):
        rec = record([mob(1, 30, level=36), mob(2, 30, level=38, rank="elite", name="Kurzen Elite", y=25)],
                     **{n: {"level": 37} for n in NAMES})
        got = core.pick(rec, "Owentank", self.cfg(), [0, 0])[0]
        self.assertTrue(got is None or got["id"] != "1")

    def test_two_named_elites_near_each_other_none(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite"),
                      mob(2, 30, level=38, rank="elite", name="Kurzen Elite", y=25)], **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_an_npc_with_the_name_is_not_picked(self):
        rec = record([mob(1, 30, level=38, rank="elite", name="Kurzen Elite", kind="npc")],
                     **{n: {"level": 37} for n in NAMES})
        self.assertIsNone(core.pick(rec, "Owentank", self.cfg(), [0, 0])[0])

    def test_its_fight_is_not_abnormal_but_another_elite_is(self):
        on = {"attacking": "Owentank"}
        rec = record([mob(1, 3, level=38, rank="elite", name="Kurzen Elite", **on)], **{n: {"level": 37} for n in NAMES})
        self.assertEqual(core.fight_trouble(rec, "Owentank", self.cfg()), [])
        rec = record([mob(1, 3, level=38, rank="elite", name="Other Elite", **on)])
        self.assertTrue(core.fight_trouble(rec, "Owentank", self.cfg()))
        rec = record([mob(1, 3, level=45, rank="elite", name="Kurzen Elite", **on)], **{n: {"level": 37} for n in NAMES})
        self.assertTrue(core.fight_trouble(rec, "Owentank", self.cfg()), "review 2: too high")
        rec = record([mob(1, 3, level=38, rank="elite", name="Kurzen Elite", **on), mob(2, 4, **on)],
                     **{n: {"level": 37} for n in NAMES})
        self.assertTrue(any("Kurzen Elite" in x for x in core.fight_trouble(rec, "Owentank", self.cfg(), expect=2)),
                        "review 2: with another mob on the party")

    def test_walks_ignore_it(self):
        w = World()
        w.rec = record([], **{n: {"level": 37} for n in NAMES})
        g, _log = grind(w, targets=["Kurzen Elite"], elite_ok=["Kurzen Elite"])
        g.last_rec = w.rec
        self.assertIn("Kurzen Elite", g.start_body("0:1,2,3")["ignore_danger"])
        g2, _ = grind(w, elite_ok=["Kurzen Elite"])
        g2.last_rec = w.rec
        self.assertEqual(g2.own_targets_ignored(), ["Kurzen Elite"])


class World:
    def __init__(self):
        self.t = 1000.0
        self.rec = record([mob(1, 30)])
        self.calls = []
        self.xp = 1000
        self.lm = {"phase": "idle"}
        self.lp = {"status": "idle", "hold": None}
        self.posts, self.post_answer = [], {"ok": True}
        self.sheep = {}
        self.danger = {"ok": True, "mobs": []}

    def http(self, url, timeout=1.5):
        if url.endswith("/api/longmove/danger"):
            return self.danger
        return self.lp if url.endswith("/api/loot") else self.lm

    def post(self, url, body):
        self.posts.append((url, body))
        if self.post_answer.get("ok"):
            self.lm = {"phase": "moving"}
        return self.post_answer


def grind(world, center=(0.0, 0.0), **cfg):
    d = Path(tempfile.mkdtemp())
    log = d / "grind.jsonl"
    g = Grind(dict({"calm_s": 0.0}, **cfg), center=list(center) if center else None, clock=lambda: world.t,
              sleep=lambda s: None, client=Game(world), http=world.http, record=lambda: world.rec, log_path=log,
              zones=[], pull_mark=d / "pull.json", post=world.post, sheep=lambda: dict(world.sheep),
              mob_zones_path=d / "mob_zones.json", seed_logs=d,   # never the live data/grind, never the live logs
              wet_path=d / "wet.json")
    g.calm_t = world.t - 100
    g.xp_t = world.t                                  # no xp line in the middle of a test
    return g, log


def lines(log):
    return [json.loads(x) for x in log.read_text().splitlines()]


class Loop(unittest.TestCase):
    def test_pull_fight_end(self):
        w = World()
        g, log = grind(w)
        self.assertIsNone(g.tick())
        self.assertEqual([c[1:] for c in w.calls], [("attack", {"target": "1"})])
        self.assertEqual(g.state, "pulling")
        w.t += 2
        w.rec = record([mob(1, 2, attacking="Owentank", hp_pct=80)], Owentank={"combat": True})
        g.tick()
        self.assertEqual(g.state, "fight")
        w.t += 5
        w.rec = record([])
        g.tick()                                       # calm for < 1 s
        w.t += 1.5
        g.tick()
        self.assertEqual((g.state, g.kills, g.abnormal), ("idle", 1, 0))
        self.assertTrue(any(x.get("fight") == "end" for x in lines(log)))

    def test_a_live_sheep_no_new_pull(self):
        w = World()
        w.sheep = {"9": w.t + 25}
        g, log = grind(w)
        self.assertIsNone(g.tick())
        self.assertEqual(w.calls, [])
        self.assertIn("被变羊", lines(log)[-1]["wait"])
        w.sheep = {}                                   # the tank killed it
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])

    def test_marks_unreadable_goes_on(self):
        w = World()
        g, _ = grind(w)
        g.sheep = lambda: 1 / 0
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])

    def test_a_pull_marks_it_for_loot_plus(self):
        w = World()
        g, _ = grind(w)
        g.tick()
        m = json.loads(g.pull_mark.read_text())
        self.assertEqual((m["member"], m["t"], m["until"]), ("Owentank", w.t, w.t + 20.0))

    def test_a_long_fight_keeps_the_mark_and_the_end_adds_its_tail(self):
        """wow commander 2026-12-13 msg_7fd0c11ec4a3: a 22 s fight with an add ran past the pull's fixed 20 s; the mark
        now holds MARK_TAIL_S (5) past every fighting tick, its t the pull's, and 5 s past the fight's end."""
        w = World()
        g, _ = grind(w)
        t0 = w.t
        g.tick()
        fight = record([mob(1, 2, attacking="Owentank", hp_pct=80)], Owentank={"combat": True})
        w.t += 2
        w.rec = fight
        g.tick()
        self.assertEqual(g.state, "fight")
        for _ in range(30):                            # 30 s of fighting, one tick a second
            w.t += 1
            g.tick()
            m = json.loads(g.pull_mark.read_text())
            self.assertEqual(m["t"], t0)
            self.assertGreaterEqual(m["until"], w.t + 2.5, (w.t - t0, m))
        self.assertLess(json.loads(g.pull_mark.read_text())["until"], w.t + 5.01, "never more than the tail ahead")
        w.rec = record([])
        end = None
        for _ in range(3):                             # the fight ends on the first tick calm for 1 s
            w.t += 1
            g.tick()
            if g.state == "idle" and end is None:
                end = w.t
        self.assertIsNotNone(end)
        m = json.loads(g.pull_mark.read_text())
        self.assertEqual((m["t"], m["until"]), (t0, end + 5.0))

    def test_a_short_fight_leaves_the_pull_s_mark(self):
        """A fight within the pull's 20 s writes nothing new while fighting (more than 2.5 s left) and at its end
        keeps the later of the two."""
        w = World()
        g, _ = grind(w)
        t0 = w.t
        g.tick()
        w.t += 2
        w.rec = record([mob(1, 2, attacking="Owentank", hp_pct=80)], Owentank={"combat": True})
        g.tick()
        w.t += 3
        g.tick()
        self.assertEqual(json.loads(g.pull_mark.read_text())["until"], t0 + 20.0)
        w.rec = record([])
        w.t += 1
        g.tick()
        w.t += 1.5
        g.tick()
        self.assertEqual(g.state, "idle")
        self.assertEqual(json.loads(g.pull_mark.read_text())["until"], t0 + 20.0)

    def test_a_pull_that_does_not_start_is_given_up(self):
        w = World()
        g, log = grind(w)
        g.tick()
        w.t += 16
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack", "stop_attack"])
        self.assertIn("1", g.skip)
        self.assertEqual(g.state, "idle")
        g.tick()                                       # the only mob is skipped now
        self.assertEqual([c[1] for c in w.calls], ["attack", "stop_attack"])

    def test_after_a_fight_it_waits_for_loot_plus(self):
        w = World()
        w.lp = {"status": "idle", "hold": None, "summaries": ["#1"]}
        g, _ = grind(w)
        g.tick()
        w.rec = record([mob(1, 2, attacking="Owentank")], Owentank={"combat": True})
        w.t += 1
        g.tick()
        w.rec = record([mob(2, 30)])
        w.t += 2
        g.tick()                                       # the fight ends: loot+'s summary #1 noted
        self.assertEqual(g.state, "idle")
        w.t += 1
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])     # no new summary yet: no pull
        w.lp = {"status": "yielded", "hold": None, "summaries": ["#1", "#2"]}
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack", "attack"])

    def test_it_waits_no_longer_than_loot_wait_s(self):
        w = World()
        w.lp = {"status": "idle", "hold": None, "summaries": ["#1"]}
        g, _ = grind(w)
        g.loot_mark, g.calm_t = "#1", w.t - 21
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])

    def test_centres_rotate_when_one_runs_dry(self):
        w = World()
        w.rec = record([])                                  # nothing to pull here
        cs = [[0, 0.0, 0.0, 0.0], [0, 500.0, 0.0, 10.0]]
        g, log = grind(w, center=None, centers=cs, empty_s=60.0)
        self.assertEqual(g.center, [0.0, 0.0])
        g.tick()
        w.t += 59
        g.tick()
        self.assertEqual(w.posts, [])
        w.t += 2
        g.tick()
        self.assertEqual(w.posts[0][1]["to"], "0:500,0,10")
        self.assertEqual(w.posts[0][1]["near_fight_yd"], 40.0, "msg_c80c16075d5c (1): a fight only within 40 yd stops it")
        self.assertEqual((g.state, g.center), ("moving", [500.0, 0.0]))
        w.t += 5
        g.tick()
        self.assertEqual(g.state, "moving")                 # still walking
        w.lm = {"phase": "arrived"}
        g.tick()
        self.assertEqual(g.state, "idle")
        w.rec = record([mob(1, 530)])
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])

    def test_a_centre_reached_on_another_floor_is_warned(self):
        w = World()
        w.rec = record([])
        g, log = grind(w, center=None, centers=[[0, 0.0, 0.0, 0.0], [0, 500.0, 0.0, 56.0]], empty_s=10.0)
        g.tick()
        w.t += 11
        g.tick()                                            # dry: to centre 2
        w.lm = {"phase": "arrived"}
        w.rec = record([], Owentank={"pos": [500.0, 0.0, 140.0]})
        w.t += 4
        g.tick()
        z = [x for x in lines(log) if x.get("center") == "z_far"]
        self.assertEqual((len(z), z[0]["dz"], z[0]["center_n"]), (1, 84.0, 2))
        self.assertIn("上面", z[0]["warning"])
        self.assertEqual(g.state, "idle")                   # a warning only

    def test_a_centre_z_within_30_or_left_out_no_warning(self):
        for cz, mz in ((56.0, 70.0), (0.0, 140.0)):
            w = World()
            w.rec = record([])
            g, log = grind(w, center=None, centers=[[0, 0.0, 0.0, 0.0], [0, 500.0, 0.0, cz]], empty_s=10.0)
            g.tick()
            w.t += 11
            g.tick()
            w.lm = {"phase": "arrived"}
            w.rec = record([], Owentank={"pos": [500.0, 0.0, mz]})
            w.t += 4
            g.tick()
            self.assertFalse([x for x in lines(log) if x.get("center") == "z_far"], (cz, mz))

    def test_it_walks_to_the_first_centre_when_far_from_it(self):
        w = World()                                         # the main stands at 0,0; a mob 30 yd off
        g, log = grind(w, center=None, centers=[[1, 500.0, 0.0, 5.0], [1, 900.0, 0.0, 5.0]], empty_s=60.0)
        g.tick()
        self.assertEqual(w.calls, [])                       # no pull round the start
        self.assertEqual(w.posts[0][1]["to"], "1:500,0,5")
        self.assertEqual(w.posts[0][1]["near_fight_yd"], 40.0)
        self.assertEqual((g.state, g.ci, g.center), ("moving", 0, [500.0, 0.0]))
        self.assertTrue(any(x.get("move_to_center") == "start" and x.get("to") == "1:500,0,5" for x in lines(log)))
        w.lm = {"phase": "arrived"}
        w.t += 4
        g.tick()
        self.assertEqual(g.state, "idle")
        w.rec = record([mob(1, 520)])
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])
        self.assertEqual(len(w.posts), 1)                   # only once

    def test_a_single_centre_far_off_the_party_walks_there_first(self):
        """wow commander msg_acadce7ef10c: 11:25 Swamp of Sorrows, --center 145 yd off the five, grind idled."""
        w = World()
        w.rec = record([mob(1, 30)], Owentank={"pos": [0.0, 0.0, 12.0], "map": 0})
        g, log = grind(w, center=(145.0, 0.0))
        g.tick()
        self.assertEqual(w.calls, [], "no pull round where it stands")
        self.assertEqual(w.posts[0][1]["to"], "0:145,0,12", "the main's z: --center gives none")
        self.assertEqual(g.state, "moving")
        st = [x for x in lines(log) if x.get("move_to_center") == "start"][0]
        self.assertEqual((st["from_yd"], st["radius_yd"]), (145, 80.0))
        w.lm = {"phase": "arrived"}
        w.rec = record([mob(1, 160)], Owentank={"pos": [145.0, 0.0, 12.0]})
        w.t += 4
        g.tick()
        self.assertTrue(any(x.get("move_to_center") == "arrived" for x in lines(log)))
        g.tick()
        self.assertEqual([c[1] for c in w.calls], ["attack"])

    def test_within_the_radius_no_walk(self):
        w = World()
        g, _ = grind(w, center=(70.0, 0.0))
        g.tick()
        self.assertEqual((w.posts, [c[1] for c in w.calls]), ([], ["attack"]))

    def test_a_centre_in_the_water_ends_grind(self):
        w = World()
        g, log = grind(w, center=(145.0, 0.0))
        g.water = lambda: [{"id": 8, "map": 0, "dives": [[150.0, 5.0, -3.0]]}]
        why = g.tick()
        self.assertIn("在水里（长途移动的水下记忆第 8 处", why)
        self.assertEqual(w.posts, [])
        self.assertTrue(any(x.get("move_to_center") == "refused" for x in lines(log)))

    def test_not_getting_there_ends_grind(self):
        w = World()
        g, log = grind(w, center=(145.0, 0.0))
        g.tick()
        w.lm = {"phase": "stopped", "why": "path_plan 回答 no_path"}
        w.t += 4
        why = g.tick()
        self.assertEqual(why, "没走到中心 (145, 0)：path_plan 回答 no_path")
        w2 = World()
        w2.post_answer = {"ok": False, "error": "没有出发：守护不在实战"}
        g2, _ = grind(w2, center=(145.0, 0.0))
        self.assertIn("长途移动去不了中心：没有出发：守护不在实战", g2.tick())

    def test_arriving_swimming_ends_grind(self):
        w = World()
        g, _ = grind(w, center=(145.0, 0.0))
        g.tick()
        w.lm = {"phase": "arrived"}
        w.rec = record([], Owentank={"pos": [145.0, 0.0, -5.0], "swimming": True})
        w.t += 4
        self.assertIn("主力在游泳：中心在水里", g.tick())

    def test_the_empty_reason_names_the_missing_targets(self):
        rec = record([mob(1, 200, name="Sorrow Crocolisk"), mob(2, 30, level=50)])
        m, why = core.pick(rec, "Owentank", dict(C, targets=["Sorrow Crocolisk"], only_targets=False), [0, 0])
        self.assertIsNone(m)
        self.assertIn("半径 80 码内没有 Sorrow Crocolisk（视野里最近的在中心 200 码外）", why)
        self.assertIn("等级不合适 1 只", why)
        m, why = core.pick(record([]), "Owentank", dict(C, targets=["Marsh Murloc"]), [0, 0])
        self.assertIn("半径 80 码内没有 Marsh Murloc（视野里也没有）", why)
        self.assertIn("视野里没有敌对的怪", why)

    def test_no_first_walk_when_at_the_first_centre(self):
        w = World()
        g, _ = grind(w, center=None, centers=[[0, 10.0, 0.0, 0.0], [0, 500.0, 0.0, 0.0]])
        g.tick()
        self.assertEqual((w.posts, [c[1] for c in w.calls]), ([], ["attack"]))

    def test_a_stop_beside_the_centre_counts_as_there(self):
        w = World()
        w.rec = record([])
        g, log = grind(w, center=None, centers=[[0, 0, 0, 0], [0, 10.0, 0.0, 0.0]], empty_s=10.0)
        g.tick()                                             # nothing to pick: the dry clock starts
        w.t += 11
        g.tick()
        self.assertEqual(g.state, "moving")
        w.lm = {"phase": "stopped", "why": "终点附近有怪"}       # stopped 10 yd off: the main stands at 0,0
        w.t += 4
        g.tick()
        self.assertEqual((g.state, g.moved_fail), ("idle", 0))
        self.assertTrue(any(x.get("stopped_near") for x in lines(log)))

    def test_centre_moves_that_fail_stop_it(self):
        w = World()
        w.rec = record([])
        w.post_answer = {"ok": False, "error": "守护没有全部在实战模式运行"}
        g, _ = grind(w, center=None, centers=[[0, 0, 0, 0], [0, 500, 0, 0]], empty_s=10.0)
        why = None
        for _ in range(5):
            w.t += 11
            why = g.tick() or why
        self.assertIn("去不了下一个中心点", why)

    def test_others_lead(self):
        for lm, lp in (({"phase": "moving"}, {"status": "idle"}), ({"phase": "idle"}, {"status": "running"}),
                       ({"phase": "idle"}, {"status": "idle", "hold": {"by": "helmsman"}}), (None, {"status": "idle"})):
            w = World()
            w.lm, w.lp = lm, lp
            g, _ = grind(w)
            g.tick()
            self.assertEqual(w.calls, [], (lm, lp))

    def test_abnormal_fights_stop_it(self):
        w = World()
        g, log = grind(w, abnormal_max=2)
        why = None
        for _ in range(2):
            w.rec = record([mob(1, 30)])
            g.tick()
            w.t += 1
            w.rec = record([mob(1, 2, attacking="Owentank"), mob(2, 3, attacking="Owenheal")],
                           Owentank={"combat": True})
            g.tick()
            g.tick()
            w.t += 2
            w.rec = record([])
            why = g.tick() or why
            w.t += 2
            why = g.tick() or why
        self.assertIn("连续 2 场异常战斗", why)

    def test_a_death_stops_it(self):
        w = World()
        g, _ = grind(w)
        g.tick()
        w.rec = record([mob(1, 2, attacking="Owentank")], Owentank={"combat": True})
        g.tick()
        w.rec = record([mob(1, 2, attacking="Owentank")], Owentank={"combat": True},
                       Owenblade={"life": "dead", "alive": False})
        self.assertIn("Owenblade 死了", g.tick())

    def test_minutes_and_xp_lines(self):
        w = World()
        g, log = grind(w, minutes=1.0, xp_every_s=30.0)
        g.xp_line(w.t)
        w.xp += 500
        w.t += 31
        w.rec = record([])
        g.tick()
        xs = [x for x in lines(log) if "xp" in x]
        self.assertEqual(xs[-1]["members"]["Owentank"]["gain"], 500)
        self.assertGreater(xs[-1]["members"]["Owentank"]["per_hour"], 0)
        w.t += 30
        self.assertIn("运行满", g.tick())


class OwnTargetsIgnored(unittest.TestCase):
    """wow commander msg_baf7804a09c9 (10:12-10:13: the long move refused grind's centre move twice for its own
    targets, Shadowforge Tunnelers L36 in a group): grind's starts carry ignore_danger for its target names whose every
    mob in view is normal and at most the main's level + 1; an elite / rare / higher one with that name: none."""

    def g(self, mobs, **cfg):
        w = World()
        w.rec = record(mobs, **{n: {"level": 37} for n in NAMES})
        g, _log = grind(w, targets=["Shadowforge Tunneler", "Shadowforge Darkweaver"], **cfg)
        g.last_rec = w.rec
        return g

    def test_normal_targets_ignored(self):
        g = self.g([dict(mob("a", 30, level=36), name="Shadowforge Tunneler"),
                    dict(mob("b", 33, level=38), name="Shadowforge Darkweaver"),
                    dict(mob("c", 60, level=40), name="Rock Elemental")])
        b = g.start_body("0:1,2,3")
        self.assertEqual(b["ignore_danger"], ["Shadowforge Darkweaver", "Shadowforge Tunneler"])
        self.assertIs(b["ignore_danger_in_view"], True, "review-ignore 1: the ones in view too (09:55:18)")

    def test_the_centre_move_posts_it_and_logs_it(self):
        w = World()
        w.rec = record([dict(mob("a", 30, level=36), name="Shadowforge Tunneler")], **{n: {"level": 37} for n in NAMES})
        g, log = grind(w, targets=["Shadowforge Tunneler"], centers=[(0, 0.0, 0.0, 0.0), (0, 500.0, 0.0, 0.0)])
        g.last_rec = w.rec
        g.go_center(1, w.t, "test")
        url, body = w.posts[-1]
        self.assertTrue(url.endswith("/api/longmove/start"))
        self.assertEqual((body["ignore_danger"], body["ignore_danger_in_view"]), (["Shadowforge Tunneler"], True))
        self.assertEqual([x for x in lines(log) if x.get("center") == "move"][-1]["ignore_danger"], ["Shadowforge Tunneler"])

    def test_the_only_centre_dry_twice_stops_without_a_walk(self):
        """review-ignore 4: one centre, the party at it: no walk back to it; the second dry round stops grind."""
        w = World()
        w.rec = record([], **{n: {"level": 37} for n in NAMES})
        g, log = grind(w, centers=[(0, 0.0, 0.0, 0.0)])
        g.last_rec = w.rec
        n0 = len(w.posts)
        self.assertIsNone(g.go_center(0, w.t, "dry"))
        self.assertIn("唯一的中心点连续 2 次", g.go_center(0, w.t, "dry"))
        self.assertEqual(len(w.posts), n0, "no walk")

    def test_not_an_elite_a_higher_one_or_others(self):
        g = self.g([dict(mob("a", 30, level=36), name="Shadowforge Tunneler"),
                    dict(mob("b", 33, level=36, rank="elite"), name="Shadowforge Tunneler"),
                    dict(mob("c", 40, level=39), name="Shadowforge Darkweaver")])
        self.assertNotIn("ignore_danger", g.start_body("0:1,2,3"))

    def gm(self, mobs, danger, targets):
        w = World()
        w.rec = record(mobs, **{n: {"level": 37} for n in NAMES})
        w.danger = danger
        g, _log = grind(w, targets=targets)
        g.last_rec = w.rec
        return g

    def test_a_target_out_of_view_counts_from_the_danger_memory(self):
        """wow commander msg_0b88be0bd567 (16:36 Alterac: the Shadow Mages 187 yd out, none in view, no ignore_danger)."""
        dm = {"ok": True, "mobs": [
            {"name": "Argus Shadow Mage", "map": 0, "level": 36.0, "rank": "normal", "npc": False, "guard": False},
            {"name": "Syndicate Sentry", "map": 0, "level": 37.0, "rank": "normal", "npc": False, "guard": False},
            {"name": "Tarren Mill Deathguard", "map": 0, "level": 55.0, "rank": "normal", "npc": True, "guard": True}]}
        g = self.gm([], dm, ["Argus Shadow Mage", "Syndicate Wizard"])
        b = g.start_body("0:1,2,3")
        self.assertEqual(b["ignore_danger"], ["Argus Shadow Mage"], "a target only; Sentry is not one, Wizard unknown")
        self.assertIs(b["ignore_danger_in_view"], True)

    def test_the_memory_does_not_pass_elites_higher_ones_npcs_or_guards(self):
        dm = {"ok": True, "mobs": [
            {"name": "A", "level": 36.0, "rank": "elite", "npc": False, "guard": False},
            {"name": "B", "level": 39.0, "rank": "normal", "npc": False, "guard": False},
            {"name": "C", "level": 36.0, "rank": "normal", "npc": True, "guard": False},
            {"name": "D", "level": 36.0, "rank": "normal", "npc": False, "guard": True},
            {"name": "E", "level": 36.0, "rank": "normal", "npc": False, "guard": False},
            {"name": "E", "level": 40.0, "rank": "normal", "npc": False, "guard": False}]}
        self.assertNotIn("ignore_danger", self.gm([], dm, ["A", "B", "C", "D", "E"]).start_body("0:1,2,3"))

    def test_in_view_decides_over_the_memory(self):
        """A name in view: the view's mobs decide (an elite one in view: not ignored, whatever the memory says)."""
        dm = {"ok": True, "mobs": [{"name": "Shadowforge Tunneler", "level": 36.0, "rank": "normal"}]}
        g = self.gm([dict(mob("a", 30, level=36, rank="elite"), name="Shadowforge Tunneler")], dm,
                    ["Shadowforge Tunneler"])
        self.assertNotIn("ignore_danger", g.start_body("0:1,2,3"))

    def test_memory_on_the_main_map_only_boundary_and_case(self):
        """review-ignore-memory 1, 4 and the main + 1 boundary: another map's entry is neither proof nor veto;
        level 38 for a 37 main passes, 39 does not; two casings of one name share one verdict."""
        w = World()
        w.rec = record([], **{n: {"level": 37, "map": 0} for n in NAMES})
        w.danger = {"mobs": [{"name": "Far", "map": 1, "level": 36.0, "rank": "normal"},
                             {"name": "Edge", "map": 0, "level": 38.0, "rank": "normal"},
                             {"name": "Over", "map": 0, "level": 39.0, "rank": "normal"},
                             {"name": "Mixed", "map": 0, "level": 36.0, "rank": "normal"},
                             {"name": "mixed", "map": 0, "level": 36.0, "rank": "elite"},
                             {"name": "Local", "map": 0, "level": 36.0, "rank": "normal"},
                             {"name": "Local", "map": 1, "level": 36.0, "rank": "elite"}]}
        g, _log = grind(w, targets=["Far", "Edge", "Over", "Mixed", "Local"])
        g.last_rec = w.rec
        self.assertEqual(g.own_targets_ignored(), ["Edge", "Local"])

    def test_in_view_names_come_first_under_the_cap(self):
        w = World()
        w.rec = record([dict(mob("a", 30, level=36), name="Zed")], **{n: {"level": 37} for n in NAMES})
        w.danger = {"mobs": [{"name": f"A{i}", "level": 36.0, "rank": "normal"} for i in range(12)]}
        g, _log = grind(w, targets=["Zed"] + [f"A{i}" for i in range(12)])
        g.last_rec = w.rec
        got = g.own_targets_ignored()
        self.assertEqual((len(got), got[0]), (10, "Zed"))

    def test_no_memory_read_when_every_target_is_in_view(self):
        w = World()
        w.rec = record([dict(mob("a", 30, level=36), name="Zed")], **{n: {"level": 37} for n in NAMES})
        urls = []
        h = w.http
        w.http = lambda url, timeout=1.5: (urls.append(url), h(url))[1]
        g, _log = grind(w, targets=["Zed"])
        g.last_rec = w.rec
        self.assertEqual(g.own_targets_ignored(), ["Zed"])
        self.assertFalse([u for u in urls if u.endswith("/api/longmove/danger")])

    def test_no_memory_answer_is_no_change(self):
        for dm in (None, {"ok": False}, {"mobs": "x"}, {"mobs": [1, None]}, {"mobs": 5}, {"mobs": True}):
            self.assertNotIn("ignore_danger", self.gm([], dm, ["Argus Shadow Mage"]).start_body("0:1,2,3"))


class DropModes(unittest.TestCase):
    def test_a_drop_mode_line(self):
        root = Path(tempfile.mkdtemp())
        (root / "data" / "lootplus").mkdir(parents=True)
        (root / "logs").mkdir()
        q = {"collect": [{"quest": 1204, "title": "Mudrock Soup and Bugs", "item": 5883, "name": "Forked Mudrock Tongue",
                          "have": 1, "need": 8, "done": False}, {"quest": 2, "item": 9, "name": "Never Seen", "need": 1}]}
        (root / "data" / "party_items.json").write_text(json.dumps({"members": {"Owenblade": {"quests": q}}}))
        lines = [{"loot": "start", "corpses": [{"id": f"c{i}", "entry": 4397, "name": "Mudrock Spikeshell", "can": ["A"]}]}
                 for i in range(3)]
        lines.append({"loot": "corpse", "id": "c1", "who": "A", "ok": True, "items": [{"id": 5883}]})
        (root / "logs" / "lootplus.jsonl").write_text("\n".join(json.dumps(x) for x in lines))
        w = World()
        g, log = grind(w)
        g.log_drop_modes(root)
        line = [x for x in lines_of(log) if "drop_mode" in x][0]
        self.assertEqual([(r["item"], r["mode"], r["need"]) for r in line["drop_mode"]], [(5883, "single", 1)])


def lines_of(log):
    return [json.loads(x) for x in log.read_text().splitlines()]


class Cli(unittest.TestCase):
    def test_level_above_out_of_range_is_refused(self):
        from unittest import mock
        from grind import __main__ as cli
        with mock.patch.object(cli, "running_pid", return_value=None), mock.patch("sys.stderr"):
            for bad in ("5", "-1"):
                self.assertEqual(cli.main(["--level-above", bad, "--minutes", "1"]), 2, bad)

    def test_level_above_widens_the_pick(self):
        m = mob(1, 30, level=38, name="Mudrock Spikeshell", reaction="neutral")
        c = dict(C, targets=["Mudrock Spikeshell"])
        self.assertIsNone(core.pick(record([m]), "Owentank", c, [0, 0])[0])
        self.assertEqual(core.pick(record([m]), "Owentank", dict(c, level_above=3), [0, 0])[0]["id"], "1")


if __name__ == "__main__":
    unittest.main()
