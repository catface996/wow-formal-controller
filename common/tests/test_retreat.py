"""The whole party retreats (common/retreat.py, user 2026-12-06: "增加另外一个机制，就是整个team大撤退，发现有大量怪物朝队伍
跑过来，并且基于数量，等级，精英，普通等个数的判断，决定是否大撤退 ... 使用队列里的点位，自动move到对应的下一个点位，直到脱离战斗，
或者[没]有位置可选"; "不同角色的加权值不一样，比如，队伍没了tank，没人抗，不容打赢，没了治疗，也不容易打赢"). Run from the
project root: python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collector import snapshot
from common import config, retreat, runner
from common.pipeline import Pipeline
from common.tests.test_common import IDS, NAMES


def mem(name, pos, hp=100, attackers=(), state="alive", map_=0, level=24, seen=(), yd=None):
    """attackers: the mob ids on it; seen: the ones somebody's look shows (seen: true), the others only its own status
    lists (seen: false), as collector/record.py attackers_of writes them; yd: mob id -> its distance in the entry
    (default 3 yd; None: no distance). state "unreadable": its read failed."""
    if state == "unreadable":
        return {"server": "wow_x", "id": IDS[name], "ok": False, "error": "timeout", "pos": None, "map": None,
                "level": None, "hp": None, "power": None, "alive": None, "life": None, "combat": None,
                "attacked": None, "attackers": []}
    att = [{"id": a, "name": "Mob " + a, "level": level, "seen": a in seen, "distance": (yd or {}).get(a, 3.0)}
           for a in attackers]
    alive = state == "alive"
    return {"server": "wow_x", "id": IDS[name], "ok": True, "error": None, "pos": [float(v) for v in pos],
            "map": map_, "level": level, "hp": {"cur": hp, "max": 100, "pct": hp},
            "power": {"type": "mana", "cur": 90, "max": 100, "pct": 90}, "alive": alive,
            "life": "alive" if alive else state, "combat": bool(att), "attacked": bool(att), "attackers": att}


def mob(mid, pos, rank="normal", level=24, reaction="hostile", seen_by=NAMES):
    """seen_by: the members whose look shows it (the record gives each one's distance); all five by default."""
    return {"id": mid, "name": "Mob " + mid, "level": level, "rank": rank, "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": 100, "target": None, "attacking": None,
            "seen_by": {n: None for n in seen_by}}


class Party:
    """The five stand together at x (they walked along +x before: their trails go back west); mobs move by their own
    speed each record (one a second). maps: member -> its map, where it is not on self.map; combat: member -> its
    combat flag, where it is not bool(attackers). An attacker in self.mobs is seen: true, any other one seen: false.
    att_yd: mob id -> the distance its attackers entries give (default 3 yd; None: none given); away: member -> how
    far west of the others it stands (yd)."""

    def __init__(self, **cfg):
        self.pipe = Pipeline({**config.defaults(), **cfg})
        self.ts, self.seq, self.x, self.map = 1000.0, 0, 0.0, 0
        self.hp, self.att, self.state, self.maps, self.combat = {}, {}, {}, {}, {}
        self.att_yd, self.away = {}, {}
        self.mobs = []          # [mob dict, (vx, vy)]
        self.log, self.out = [], None

    def record(self, step=0.0, main_step=None):
        """The next record (the party moved `step`), not processed yet."""
        self.x += step
        self.seq += 1
        seen = {m["id"] for m, _v in self.mobs}
        members = {n: mem(n, (self.x + (main_step or 0) if n == "Owentank" else self.x - self.away.get(n, 0.0), 0, 0),
                          self.hp.get(n, 100), self.att.get(n, ()), self.state.get(n, "alive"),
                          self.maps.get(n, self.map), seen=seen, yd=self.att_yd)
                   for n in NAMES}
        for n, c in self.combat.items():
            if members[n]["ok"]:
                members[n]["combat"] = c
        if getattr(self, "carried", None):
            for m in members.values():
                m[self.carried] = True
        return {"schema": 1, "seq": self.seq, "ts": self.ts, "pid": 1, "poll_s": 1, "members": members,
                "mobs": [dict(m) for m, _v in self.mobs]}

    def processed(self, res):
        """After the record of this round went through the pipeline (res: its result): the mobs move on."""
        self.ts += 1.0
        for m, (vx, vy) in self.mobs:
            m["pos"] = [m["pos"][0] + vx, m["pos"][1] + vy, 0.0]
        self.log += res["retreat_lines"]
        self.out = res["outputs"]

    def round(self, step=0.0, main_step=None):
        rec = self.record(step, main_step)
        self.processed(self.pipe.process(rec, self.ts))
        return self.out["Owentank"]["retreat"]

    def walk_in(self, rounds=8, step=11.0):
        for _ in range(rounds):
            self.round(step)
        for _ in range(4):
            self.round()            # arrived (no travel hold either)

    def coming(self, n, at=35.0, speed=5.0, side=1, **kw):
        """n mobs at `at` yd east (side 1) or west (-1) of the party, running at it."""
        for k in range(n):
            self.mobs.append((mob(f"m{side}{k}", (self.x + side * at, k * 2.0 - n, 0), **kw), (-side * speed, 0.0)))

    def kinds(self):
        return [x["retreat"] for x in self.log]


def started(**kw):
    p = Party(**kw)
    p.walk_in()
    p.coming(6)
    for _ in range(2):
        r = p.round()
    return p, r


class WinnablePack(unittest.TestCase):
    """wow commander msg_5ff2e7236eac (grind --pack-max 3): three normal mobs at most the party's top level + 1 are
    winnable; two at any level as before; four never; an elite never."""

    def judge(self, levels, rank="normal"):
        r = retreat.Retreat()
        names = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]
        rec = {"members": {n: {"level": 37 if n == "Owentank" else 36} for n in names}, "mobs": []}
        threats = [{"id": str(i), "name": f"m{i}", "rank": rank, "level": lv, "how": "fighting"}
                   for i, lv in enumerate(levels)]
        return r.winnable(threats, rec, names, 5.0, 5.0)[0]

    def test_the_rule(self):
        self.assertTrue(self.judge([38, 38, 37]), "three at top + 1")
        self.assertFalse(self.judge([38, 39, 37]), "one at top + 2")
        self.assertTrue(self.judge([46, 46]), "two: any level, as before (15:01 spiders)")
        self.assertFalse(self.judge([36, 36, 36, 36]), "four")
        self.assertFalse(self.judge([36, 36, 36], rank="elite"))


class Start(unittest.TestCase):
    def test_six_normal_mobs_coming_is_a_retreat(self):
        p, r = started()
        self.assertTrue(r["on"], r)
        self.assertEqual((r["score"], r["line"], r["strength"]), (6.0, 6.0, 5.0))
        start = [x for x in p.log if x["retreat"] == "start"][0]
        self.assertEqual(start["main"], "Owentank")
        self.assertEqual({m["how"] for m in start["mobs"]}, {"coming"})
        self.assertAlmostEqual(start["mobs"][0]["closing_yd_s"], 5.0, delta=0.2)
        route = r["routes"]["Owenheal"]
        self.assertEqual([round(pt[0]) for pt in route[:3]], [77, 66, 55], "newest first: the way back, west")
        self.assertEqual(set(r["routes"]), set(NAMES))
        guard = p.out["Owenblade"]["retreat"]
        self.assertEqual(guard, r, "one judgement for all five")

    def test_every_member_takes_the_main_s_way_back(self):
        """retreat_one_route (default 1; wow commander 2026-12-12 msg_bed3986416f3, 17:55 the five split up on their
        own trails): the others walk the main's way from its point nearest to them; 0: their own trails."""
        p, r = started()
        main = r["routes"]["Owentank"]
        for n in NAMES:
            self.assertTrue(r["routes"][n], n)
            self.assertEqual(r["routes"][n][-1], main[-1], f"{n} ends where the main does")
            self.assertTrue(all(pt in main for pt in r["routes"][n]), f"{n}: the main's points only")
        self.assertEqual(retreat.join_route([[0, 0, 0], [10, 0, 0], [20, 0, 0]], [11, 1, 0]), [[20, 0, 0]],
                         "from the nearest (10, 0) on, the one next to him left out")
        self.assertEqual(retreat.join_route([[0, 0, 0], [10, 0, 0]], [50, 0, 0]), [[10, 0, 0]])
        self.assertEqual(retreat.join_route([], [1, 1, 1]), [])

    def test_the_way_back_leaves_out_where_they_swam(self):
        """retreat_skip_water (default 1; wow commander 2026-12-12 msg_9ef44d8b2db5): the trail points recorded while
        swimming are left out of the way back (move_to finds the way to the next dry one); all wet: kept; 0: kept."""
        from common import trail as T
        t = T.Trail()
        for x, swim in ((0, False), (15, False), (30, True), (45, True), (60, False)):
            t.add([x, 0, 0], x, 1, swim)
        self.assertEqual([p.get("swim", False) for p in t.points], [False, False, True, True, False])
        self.assertEqual([p[0] for p in retreat.route_of(t, [61, 0, 0], dry=True)], [15, 0])
        self.assertEqual([p[0] for p in retreat.route_of(t, [61, 0, 0])], [45, 30, 15, 0], "off: every point")
        wet = T.Trail()
        for x in (0, 15, 30):
            wet.add([x, 0, 0], x, 1, True)
        self.assertEqual([p[0] for p in retreat.route_of(wet, [31, 0, 0], dry=True)], [15, 0], "all wet: kept")
        self.assertNotIn("swim", T.Trail(points=[{"t": 0, "pos": [0, 0, 0], "map": 1}]).points[0])

    def test_the_pipeline_records_swimming_on_the_trail(self):
        p = Party()
        p.walk_in(rounds=3)
        rec = p.record(11.0)
        rec["members"]["Owenheal"]["swimming"] = True
        p.processed(p.pipe.process(rec, p.ts))
        heal = p.pipe.queue("Owenheal").queue().points
        self.assertTrue(heal[-1].get("swim"), heal[-1])
        self.assertFalse(p.pipe.queue("Owentank").queue().points[-1].get("swim"))

    def test_own_trails_when_one_route_is_off(self):
        p = Party(retreat_one_route=0)
        p.walk_in()
        p.coming(6)
        for _ in range(2):
            r = p.round()
        self.assertEqual([round(pt[0]) for pt in r["routes"]["Owenheal"][:3]], [77, 66, 55])

    def test_a_forced_retreat_starts_below_the_line(self):
        """collector.reenter's data/retreat_force.json (wow commander 2026-12-12 msg_143ab8e4e5f9): while it lasts any
        threat starts the retreat; over or absent: the line as before."""
        import json as _json
        import tempfile as _tf
        p = Party()
        p.pipe.retreat.force_path = Path(_tf.mkdtemp()) / "retreat_force.json"
        p.walk_in()
        p.coming(2)                                   # score 2 < 6
        for _ in range(3):
            r = p.round()
        self.assertFalse(r["on"], "not forced: the line")
        p = Party()
        f = Path(_tf.mkdtemp()) / "retreat_force.json"
        p.pipe.retreat.force_path = f
        f.write_text(_json.dumps({"until": p.ts + 60}))
        p.walk_in()
        p.coming(2)
        for _ in range(3):
            r = p.round()
        self.assertTrue(r["on"], p.log)
        start = [x for x in p.log if x["retreat"] == "start"][0]
        self.assertIn("forced", start["why"])

    def test_five_normal_mobs_are_not_enough_and_the_episode_is_assessed(self):
        p = Party()
        p.walk_in()
        p.coming(5)
        for _ in range(3):
            self.assertFalse(p.round()["on"])
        p.mobs = []
        for _ in range(4):
            p.round()
        a = [x for x in p.log if x["retreat"] == "assess"]
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["peak"], a[0]["line"], a[0]["ratio"], a[0]["retreated"]), (5.0, 6.0, 0.83, False))

    def test_two_elites(self):
        p = Party()
        p.walk_in()
        p.coming(2, rank="elite")
        p.round()
        self.assertTrue(p.round()["on"])

    def test_elites_count_as_coming_from_60_yd_normal_ones_from_40(self):
        """wow commander msg_8deacd5ac8d6 (2): an elite closing in counts as coming within COMING_BIG_YD (60): two
        elites 55 yd off start a retreat; two normal ones 55 yd off do not (COMING_YD 40)."""
        for rank, on in (("elite", True), ("normal", False)):
            p = Party()
            p.walk_in()
            p.coming(2 if rank == "elite" else 6, at=57.0, speed=5.0, rank=rank)   # 52 then 47 yd: inside 60, outside 40
            p.round()
            r = p.round()
            self.assertEqual(r["on"], on, (rank, r))

    def test_an_elite_running_past_at_50_yd_is_no_retreat(self):
        """review-elite 2: one elite 4 levels up (3 x 1.2^4 = 6.2, the line alone) running past 50 yd off at 7 yd/s:
        it closes only a little of its speed: no retreat. The same one heading straight in from 57 yd: a retreat."""
        p = Party()
        p.walk_in()
        p.mobs.append((mob("e1", (p.x + 40, 50.0, 0), rank="elite", level=28), (-7.0, 0.0)))   # passes, 50 yd off
        for _ in range(4):
            r = p.round()
        self.assertFalse(r["on"], r)
        p = Party()
        p.walk_in()
        p.coming(1, at=57.0, speed=5.0, rank="elite", level=28)
        p.round()
        self.assertTrue(p.round()["on"])

    def test_an_elite_beyond_60_yd_does_not_count_yet(self):
        p = Party()
        p.walk_in()
        p.coming(2, at=75.0, speed=5.0, rank="elite")    # 70, then 65 yd
        p.round()
        self.assertFalse(p.round()["on"])

    def test_the_level_counts(self):
        p = Party()
        p.walk_in()
        p.coming(5, level=26)                         # 5 x 1.2^2 = 7.2
        p.round()
        self.assertTrue(p.round()["on"])
        p = Party()
        p.walk_in()
        p.coming(8, level=21)                         # 8 x 0.8^3 = 4.1
        p.round()
        r = p.round()
        self.assertFalse(r["on"])
        self.assertAlmostEqual(r["score"], 4.1, delta=0.05)

    def test_without_the_tank_the_line_is_lower(self):
        """User: "队伍没了tank，没人抗，不容打赢，没了治疗，也不容易打赢"."""
        for dead, line in (("Owentank", 4.2), ("Owenheal", 4.2), ("Owenfrost", 5.28)):
            p = Party()
            p.walk_in()
            p.state[dead] = "dead"
            p.coming(5)
            p.round()
            r = p.round()
            self.assertEqual((r["line"], r["on"]), (line, line <= 5.0), dead)

    def test_mobs_fighting_the_party_count_also_ones_nobody_sees(self):
        p = Party()
        p.walk_in()
        p.att["Owentank"] = ("a", "b", "c")           # nobody's look shows them (seen: false): only a status lists
        p.att["Owenheal"] = ("d", "e", "f")           # them, no rank: weight 1 each
        r = p.round()
        self.assertEqual((r["score"], r["on"]), (6.0, True))

    def test_the_weights_come_from_the_config(self):
        p = Party(retreat_weights={"Owentank": 1, "Owenheal": 1, "Owenlight": 1, "Owenfrost": 1, "Owenblade": 1})
        p.walk_in()
        p.state["Owentank"] = "dead"
        p.coming(5)
        p.round()
        self.assertEqual(p.round()["line"], 4.8)


class Skip(unittest.TestCase):
    def test_mobs_on_the_way_back(self):
        p = Party()
        p.walk_in()
        p.coming(6, side=-1)                          # from the west: the way the party came
        p.round()
        r = p.round()
        p.round()
        self.assertFalse(r["on"])
        skips = [x for x in p.log if x["retreat"] == "skip"]
        self.assertEqual(len(skips), 1, "logged once while the reason stays")
        self.assertIn("mobs on the way back", skips[0]["why"])

    def test_in_an_instance(self):
        p = Party()
        p.map = 36
        p.walk_in()
        p.coming(6)
        p.round()
        self.assertFalse(p.round()["on"])
        self.assertIn("instance", [x for x in p.log if x["retreat"] == "skip"][0]["why"])
        p = Party(retreat_in_instances=1)
        p.map = 36
        p.walk_in()
        p.coming(6)
        p.round()
        self.assertTrue(p.round()["on"])

    def test_no_way_back(self):
        p = Party()
        for _ in range(4):
            p.round()                                  # never walked: one trail point each
        p.coming(6)
        p.round()
        self.assertFalse(p.round()["on"])
        self.assertIn("no way back", [x for x in p.log if x["retreat"] == "skip"][0]["why"])

    def test_nothing_is_judged_while_the_party_flies_or_sails(self):
        """2026-12-07 05:01-05:02: flying over Searing Gorge / Burning Steppes the party 'met' a Magma Elemental 47
        and a Rogue Black Drake 52 (score 343) on the ground below; only "no way back" kept it from a retreat."""
        for key in ("flying", "transport"):
            p = Party()
            p.walk_in()
            p.carried = key
            p.coming(6, rank="elite", level=40)
            for _ in range(3):
                r = p.round()
                self.assertFalse(r["on"], key)
            self.assertFalse([x for x in p.log if x["retreat"] in ("start", "skip")], (key, p.log))
            p.carried = None                           # landed, a new pack coming: a retreat as usual
            p.mobs = [(mob(f"n{k}", (p.x + 35.0, k * 2.0 - 6, 0)), (-5.0, 0.0)) for k in range(6)]
            for _ in range(2):
                r = p.round()
            self.assertTrue(r["on"], key)


# 2026-12-08 10:51 (logs/common.jsonl): the helmsman walked Owentank (the main) out of Shadowfang Keep to map 0 while
# the other four fought Rethilgore's group inside (map 33), about 480 yd away by raw coordinates; levels and places as
# logged. The score counted them (3.9, then 2.1, against the main's line 1.8) and a retreat started on map 0. The
# Supervisor: "撤退跨地图混算（坦克在 map 0、怪在 map 33）：顺手修，只按同一张地图算".
TANK_OUT = (-274.0, 1649.1, 77.4)
INSIDE = ("Owenlight", "Owenheal", "Owenfrost", "Owenblade")
GROUP = (("w1", "Bleak Worg", 18, (-253.9, 2132.0, 82.0)), ("w2", "Bleak Worg", 19, (-241.1, 2141.7, 88.0)),
         ("r", "Rethilgore", 20, (-250.6, 2139.3, 86.2)), ("s", "Shadowfang Whitescalp", 18, (-227.6, 2145.9, 90.6)))


def sfk_record(seq, ts, tank_pos, tank_att=(), tank_mobs=(), on_tank=(), far=(), far_level=None):
    """The four inside fight the group (one mob on each, all four see them) and Deathstalker Adamant, whom only
    Owenheal's status lists (no position); the tank stands at tank_pos on map 0 with tank_att on it and tank_mobs in
    its own look. on_tank: the group's mobs whose look target still names the tank (it walked out with them on it):
    the record's attackers_of lists them on the tank, though only the four inside see them. far: the group's mobs the
    four see from beyond range_yd (100 yd): not in the record's mobs, still seen: true in the attackers (far_level:
    their level there, else the logged one)."""
    members = {n: mem(n, tank_pos if n == "Owentank" else (-245.0, 2137.0, 87.0), map_=0 if n == "Owentank" else 33,
                      level=29) for n in NAMES}
    members["Owentank"]["attackers"] = list(tank_att)
    mobs = []
    for (mid, name, level, pos), n in zip(GROUP, INSIDE):
        who = "Owentank" if mid in on_tank else n
        x = {**mob(mid, pos, rank="elite", level=level, seen_by=INSIDE), "name": name,
             "target": {"id": IDS[who], "name": who}, "attacking": who}
        if mid not in far:
            mobs.append(x)
        members[who]["attackers"].append({"id": mid, "name": name, "level": far_level if mid in far and far_level
                                          else level, "pos": x["pos"], "distance": 3.0, "seen": True})
    members["Owenheal"]["attackers"].append({"id": "adamant", "name": "Deathstalker Adamant", "level": 18, "pos": None,
                                             "distance": None, "seen": False})
    for m in members.values():
        m["combat"] = m["attacked"] = bool(m["attackers"])
    return {"schema": 1, "seq": seq, "ts": ts, "pid": 1, "poll_s": 1, "members": members,
            "mobs": mobs + list(tank_mobs)}


class WalkedOut:
    """The tank walked out east to TANK_OUT on map 0, 11 yd a round (its way back there), and stood; the four fought
    inside all the while. kw: sfk_record's, for every round."""

    def __init__(self, **kw):
        self.pipe, self.k, self.log, self.outs, self.kw = Pipeline(config.defaults()), 0, [], [], kw
        for step in range(-8, 1):
            self.round((TANK_OUT[0] + 11.0 * step, TANK_OUT[1], TANK_OUT[2]))
        for _ in range(3):
            self.round()

    def round(self, tank_pos=TANK_OUT, **kw):
        self.k += 1
        res = self.pipe.process(sfk_record(self.k, 1000.0 + self.k, tank_pos, **{**self.kw, **kw}), 1000.0 + self.k)
        self.log += res["retreat_lines"]
        self.outs.append(res["outputs"]["Owentank"]["retreat"])
        return self.outs[-1]


class SameMap(unittest.TestCase):
    """Only the mobs on the main's map count (common/samemap.py): a mob the record lists is on the maps of the members
    that see it (its seen_by), an attacker only a status lists (seen: false, no sighting) on the map of the member
    whose status lists it, and one seen only from beyond range_yd (seen: true, not in the record's mobs) on no known
    map."""

    def test_the_main_out_of_the_instance_scores_nothing_from_the_fight_inside(self):
        w = WalkedOut()
        self.assertTrue(w.pipe.retreat.state == "idle" and not any(r["on"] for r in w.outs), w.log)
        self.assertEqual([x["retreat"] for x in w.log if x["retreat"] in ("start", "skip")], [], w.log)
        self.assertEqual({r["score"] for r in w.outs}, {0.0}, "the four elites and Adamant on map 33 left out")
        self.assertEqual((w.outs[-1]["line"], w.outs[-1]["strength"]), (1.8, 1.5), "the tank alone on map 0")

    def test_the_mobs_inside_still_naming_the_tank_that_walked_out_do_not_count(self):
        """Review review-retreat-same-map-20261208 item 1: the tank walked out with Rethilgore and a worg on it; the
        four inside still read them targeting it, so the record lists them as the tank's attackers."""
        w = WalkedOut(on_tank=("w1", "r"))
        self.assertGreater(len(w.pipe.trails["Owentank"].queue(0).points), 2, "a way back on map 0")
        self.assertFalse(any(r["on"] for r in w.outs), w.log)
        self.assertEqual([x["retreat"] for x in w.log if x["retreat"] in ("start", "skip")], [], w.log)
        self.assertEqual({r["score"] for r in w.outs}, {0.0}, "seen only on map 33: there")

    def test_an_attacker_seen_only_from_beyond_range_yd_does_not_go_by_its_target(self):
        """Follow-up review review-retreat-same-map-followup-20261208 item 1 (Supervisor msg_7bcc777453c9: "离所有人 100
        码外的攻击者，按它的目标定地图" -> the same rule): Rethilgore and a worg, seen by the four inside from beyond
        range_yd (so not in the record's mobs), still name the tank that walked out. Their viewers, so their map, are
        unknown: they do not count. By their target they scored 0.3 each at the logged levels (no rank: normal) and
        1.0 each at the tank's level, a start on map 0 (2.0 / 1.8, the review's probe)."""
        rec = sfk_record(1, 1000.0, TANK_OUT, on_tank=("w1", "r"), far=("w1", "r"))
        self.assertEqual([(a["id"], a["seen"]) for a in rec["members"]["Owentank"]["attackers"]],
                         [("w1", True), ("r", True)], "seen: true, as attackers_of writes them")
        self.assertFalse({"w1", "r"} & {x["id"] for x in rec["mobs"]}, "not in the record's mobs")
        for level in (None, 29):
            w = WalkedOut(on_tank=("w1", "r"), far=("w1", "r"), far_level=level)
            self.assertFalse(any(r["on"] for r in w.outs), (level, w.log))
            self.assertEqual([x["retreat"] for x in w.log if x["retreat"] in ("start", "skip")], [], (level, w.log))
            self.assertEqual({r["score"] for r in w.outs}, {0.0}, level)

    def test_a_mob_on_another_map_naming_the_main_does_not_keep_the_retreat_going(self):
        """Follow-up review item 2 (Supervisor: "撤退结束判断也按地图过滤被攻击标记"): during a retreat on map 0 a mob that
        only Owenheal sees, on map 33, still names the main: the record marks the main attacked (not in combat)."""
        p, _r = started()
        p.mobs = [(mob("z", (p.x, 5.0, 0), seen_by=("Owenheal",)), (-7.0, 0.0))]
        p.maps = {"Owenheal": 33}
        p.att["Owentank"] = ("z",)
        p.combat = {"Owentank": False}
        rounds = []
        for _ in range(4):
            rec = p.record(-7.0)
            self.assertTrue(rec["members"]["Owentank"]["attacked"] and rec["members"]["Owentank"]["attackers"][0]["seen"])
            p.processed(p.pipe.process(rec, p.ts))
            rounds.append(p.out["Owentank"]["retreat"])
        self.assertEqual([r["on"] for r in rounds], [True, True, False, False], p.log)
        self.assertEqual({r["score"] for r in rounds}, {0.0})
        self.assertEqual([x["how"] for x in p.log if x["retreat"] == "end"], ["out of combat"])

    def test_a_mob_on_the_mains_map_naming_the_main_keeps_it_going(self):
        """The same mob seen by the main on its map: fighting, the retreat goes on."""
        p, _r = started()
        p.mobs = [(mob("z", (p.x, 5.0, 0), seen_by=("Owentank",)), (-7.0, 0.0))]
        p.maps = {"Owenheal": 33}
        p.att["Owentank"] = ("z",)
        p.combat = {"Owentank": False}
        for _ in range(4):
            r = p.round(-7.0)
        self.assertEqual((r["on"], r["score"]), (True, 1.0), p.log)

    def test_a_member_whose_map_is_unknown_is_not_on_the_mains_map(self):
        p = Party()
        p.maps = {"Owenheal": None}                   # its status not read yet
        p.walk_in()
        p.coming(6, seen_by=("Owenheal",))
        p.round()
        r = p.round()
        self.assertEqual((r["on"], r["score"], r["line"]), (False, 0.0, 4.2))

    def test_a_fight_on_another_map_does_not_keep_the_retreat_going(self):
        p, _r = started()
        p.mobs = []
        p.maps = {"Owenheal": 33}                     # ported away, two on him there
        p.att["Owenheal"] = ("a", "b")
        for _ in range(4):
            r = p.round(-7.0)
        self.assertFalse(r["on"])
        self.assertEqual([x["how"] for x in p.log if x["retreat"] == "end"], ["out of combat"])

    def test_the_mobs_on_the_mains_map_count_also_one_only_its_status_lists(self):
        w = WalkedOut()
        hound = {**mob("h", (TANK_OUT[0] + 3.0, TANK_OUT[1], TANK_OUT[2]), level=29, seen_by=("Owentank",)),
                 "target": {"id": IDS["Owentank"], "name": "Owentank"}, "attacking": "Owentank"}
        att = [{"id": "h", "name": "Mob h", "level": 29, "pos": hound["pos"], "distance": 3.0, "seen": True},
               {"id": "u", "name": "Unseen", "level": 29, "pos": None, "distance": None, "seen": False}]
        r = w.round(tank_att=att, tank_mobs=[hound])
        self.assertEqual((r["on"], r["score"], r["line"]), (True, 2.0, 1.8), w.log)
        start = [x for x in w.log if x["retreat"] == "start"][0]
        self.assertEqual((start["map"], start["here"]), (0, ["Owentank"]))
        self.assertEqual(sorted((m["id"], m["how"], m["w"]) for m in start["mobs"]),
                         [("h", "fighting", 1.0), ("u", "fighting", 1.0)], "nothing from map 33")

    def test_raw_coordinates_near_on_another_map_are_not_coming(self):
        """Two maps' coordinates can overlap: the four on map 33 stand where the tank stands on map 0."""
        for seen_by, on in ((INSIDE, False), (("Owentank",), True)):
            p = Party()
            p.maps = {n: 33 for n in INSIDE}
            p.walk_in()
            p.coming(6, seen_by=seen_by)
            p.round()
            r = p.round()
            self.assertEqual((r["on"], r["score"], r["line"]), (on, 6.0 if on else 0.0, 1.8), seen_by)

    def test_on_one_map_a_mob_the_main_does_not_see_counts(self):
        p = Party()
        p.walk_in()
        p.coming(6, seen_by=("Owenheal",))
        p.round()
        r = p.round()
        self.assertEqual((r["on"], r["score"], r["line"]), (True, 6.0, 6.0))

    def test_the_mains_map_unknown_every_mob_counts(self):
        p = Party()
        p.maps = {"Owentank": None}                   # its status not read yet
        p.walk_in()
        p.coming(6, seen_by=INSIDE)
        p.round()
        r = p.round()
        self.assertEqual((r["on"], r["score"]), (False, 6.0))
        self.assertIn("unknown map", [x for x in p.log if x["retreat"] == "skip"][0]["why"])


class End(unittest.TestCase):
    def test_out_of_combat(self):
        p, _r = started()
        p.mobs = []
        for _ in range(4):
            r = p.round(-7.0)
        self.assertFalse(r["on"])
        end = [x for x in p.log if x["retreat"] == "end"][0]
        self.assertEqual(end["how"], "out of combat")
        self.assertTrue([x for x in p.log if x["retreat"] == "assess"][0]["retreated"])

    def test_no_more_points_then_fought_there(self):
        p, r = started()
        last = r["routes"]["Owentank"][-1]
        p.x = last[0]
        r = p.round()
        self.assertEqual((r["on"], r["state"]), (False, "done"))
        self.assertEqual([x for x in p.log if x["retreat"] == "end"][0]["how"], "no more points")
        for _ in range(3):
            self.assertFalse(p.round()["on"], "no second retreat in this episode")

    def test_stuck(self):
        p, _r = started()
        p.mobs = [(m, (0.0, 0.0)) for m, _v in p.mobs]   # they caught up and fight: the episode goes on
        p.att["Owentank"] = tuple(m["id"] for m, _v in p.mobs)
        for _ in range(7):
            r = p.round()
        self.assertEqual(r["state"], "done")
        self.assertEqual([x for x in p.log if x["retreat"] == "end"][0]["how"], "stuck")

    def test_a_tick_every_5_s(self):
        p, _r = started()
        for _ in range(6):
            p.round(-7.0)
        ticks = [x for x in p.log if x["retreat"] == "tick"]
        self.assertEqual(len(ticks), 1)
        self.assertIn("main_left", ticks[0])


class Chased(unittest.TestCase):
    """撤退 a (Supervisor msg_55b3a13596e0 for the user, scorecard orca/scorecard-guard-changes-20261208.md #3:
    "撤退超过 20 秒、追兵仍在打同一个人 → 结束撤退，回到正常战斗"; 2026-12-08: 8 retreats of 45 s or more, 6 with deaths):
    a member here attacked now by a mob that was already attacking him in a round retreat_chase_s (20) or more earlier
    in this retreat ends it ("chased"); the party then fights, no second retreat in the episode."""

    def retreat(self, on=("Owenheal", "x"), **cfg):
        """A retreat on a long way back (20 points, 11 yd apart), walked 3 yd a round; mob `on[1]` already attacks
        `on[0]` in the start round (only his status lists it), the six that came are gone after the start."""
        p = Party(**cfg)
        p.walk_in(rounds=20)
        p.coming(6)
        if on:
            p.att[on[0]] = (on[1],)
        for _ in range(2):
            r = p.round()
        self.assertTrue(r["on"], p.log)
        p.mobs = []
        return p

    def until_off(self, p, rounds=40, each=None):
        """Rounds (walking back 3 yd each) until the retreat is off; each(k) before round k (1 = the first after
        the start). -> the after_s of the last round it was on."""
        since = p.pipe.retreat.since
        for k in range(1, rounds + 1):
            if each:
                each(k)
            ts = p.ts
            if not p.round(-3.0)["on"]:
                return ts - since
        raise AssertionError(f"still on after {rounds} rounds: {p.log}")

    def ends(self, p):
        return [x for x in p.log if x["retreat"] == "end"]

    def test_the_same_chaser_on_the_same_member_for_20_s_ends_it(self):
        p = self.retreat()
        since = p.pipe.retreat.since
        on = []
        for _ in range(25):
            r = p.round(-3.0)
            on.append((round(p.ts - 1.0 - since), r["on"]))
            if not r["on"]:
                break
        self.assertEqual(on[-1], (20, False), on)
        self.assertTrue(all(o for _s, o in on[:-1]), "on every round before 20 s")
        end = self.ends(p)
        self.assertEqual(len(end), 1, p.log)
        self.assertEqual((end[0]["how"], end[0]["after_s"], end[0]["member"], end[0]["chase_s"]),
                         ("chased", 20.0, "Owenheal", 20.0))
        self.assertEqual(end[0]["mobs"], [{"id": "x", "name": "Mob x", "for_s": 20.0, "yd": 3.0}])
        self.assertEqual((end[0]["line"], end[0]["strength"], end[0]["party_level"]), (6.0, 5.0, 24.0),
                         "review item 5: the line, the strength and the party level in the end line")
        self.assertNotIn("started", end[0], "formatCommon reads r.started as the module start line")
        self.assertEqual((r["state"], r["routes"]), ("done", {}))
        for _ in range(4):
            self.assertFalse(p.round(-3.0)["on"], "the party fights: no second retreat in this episode")
        self.assertEqual(len(self.ends(p)), 1)

    def test_a_hopeless_fight_is_not_stopped_for(self):
        """retreat_chase_hopeless (2026-12-12 17:41, 10 Mirefin murlocs, threat 9.8 against 6.0: 撤退 a ended it and the
        five died): while the threat is still that many times the line, the chased end is withheld; once the most of
        them are shed it ends as before. 0: as before (the default is 1.5, the commander msg_17d2245a01b6)."""
        many = ("x",) + tuple(f"m{i}" for i in range(10))
        p = self.retreat(retreat_chase_hopeless=1.5)
        p.att["Owenheal"] = many
        on = []
        for k in range(30):
            if k == 25:
                p.att["Owenheal"] = ("x",)          # shed all but the one on him
            on.append(p.round(-3.0)["on"])
            if not on[-1]:
                break
        held = [x for x in p.log if x["retreat"] == "chase_withheld" and x.get("why") == "hopeless"]
        self.assertTrue(held, p.log)
        self.assertGreaterEqual(held[0]["score"], held[0]["line"] * 1.5)
        self.assertEqual(held[0]["member"], "Owenheal")
        self.assertTrue(all(on[:25]), "running on while it is hopeless (past 20 s)")
        self.assertEqual([x["how"] for x in self.ends(p)], ["chased"], "then 撤退 a ends it as before")
        p = self.retreat(retreat_chase_hopeless=0)
        p.att["Owenheal"] = many
        self.until_off(p)
        self.assertEqual([x["how"] for x in self.ends(p)], ["chased"], "off: as before")
        self.assertFalse([x for x in p.log if x.get("why") == "hopeless"])

    def test_less_than_20_s_does_not_end_it(self):
        """The chaser drops off after 15 s: the retreat ends out of combat, 3 s later, not chased."""
        p = self.retreat()
        p.att["Owentank"] = ("y",)             # a second one keeps the fight going until 15 s too

        def each(k):
            if k == 15:
                p.att = {}
        self.until_off(p, each=each)
        self.assertEqual([x["how"] for x in self.ends(p)], ["out of combat"])

    def test_a_chaser_that_changed_targets_does_not_end_it(self):
        """x on Owenheal for 12 s, then on Owentank for 12 s: 24 s on the party, never 20 s on one member."""
        p = self.retreat()

        def each(k):
            if k == 12:
                p.att = {"Owentank": ("x",)}
            if k == 25:
                p.att = {}
        self.until_off(p, each=each)
        self.assertEqual([x["how"] for x in self.ends(p)], ["out of combat"])

    def test_chasers_that_stopped_and_new_ones_on_others_do_not_end_it(self):
        """x stops after 10 s (evaded, died); y on Owenblade from 10 s, z on Owenfrost from 15 s: 29 s of chasers, none
        20 s on its member yet."""
        p = self.retreat()

        def each(k):
            if k == 10:
                p.att = {"Owenblade": ("y",)}
            if k == 15:
                p.att["Owenfrost"] = ("z",)
            if k == 29:
                p.att = {}
        self.until_off(p, each=each)
        self.assertEqual([x["how"] for x in self.ends(p)], ["out of combat"])

    def test_a_new_chaser_counts_from_its_own_first_round(self):
        """y on Owenblade from 10 s: it ends the retreat at 30 s, by y (x stopped at 10 s)."""
        p = self.retreat()

        def each(k):
            if k == 10:
                p.att = {"Owenblade": ("y",)}
        self.assertEqual(round(self.until_off(p, each=each)), 30)
        end = self.ends(p)[0]
        self.assertEqual((end["how"], end["member"], [m["id"] for m in end["mobs"]]), ("chased", "Owenblade", ["y"]))

    def test_one_that_comes_back_after_more_than_5_s_counts_anew(self):
        """x on Owenheal 0-12 s, on Owentank 12-22 s, back on Owenheal at 22 s: a 10 s gap on him (more than
        CHASE_GAP_S) starts that pair again, so it ends the retreat 20 s later, at 42 s, not at 22 s."""
        p = self.retreat()

        def each(k):
            if k == 12:
                p.att = {"Owentank": ("x",)}
            if k == 22:
                p.att = {"Owenheal": ("x",)}
        self.assertEqual(round(self.until_off(p, rounds=50, each=each)), 42)
        end = self.ends(p)[0]
        self.assertEqual((end["how"], end["member"], end["mobs"][0]["for_s"]), ("chased", "Owenheal", 20.0))

    def test_a_gap_of_up_to_5_s_keeps_the_pair(self):
        """x on Owenheal, missing from his attackers at 11-14 s and back at 15 s, 5 s after its last counted round
        (10 s): not more than CHASE_GAP_S, the pair is kept and ends the retreat at 20 s (y on Owentank from 1 s keeps
        the fight going meanwhile)."""
        p = self.retreat()
        p.att["Owentank"] = ("y",)              # the fight goes on meanwhile

        def each(k):
            if k == 11:
                p.att["Owenheal"] = ()
            if k == 15:
                p.att["Owenheal"] = ("x",)
        self.assertEqual(round(self.until_off(p, each=each)), 20)
        self.assertEqual(self.ends(p)[0]["member"], "Owenheal")

    def test_a_gap_of_6_s_starts_it_again(self):
        """The same, back 6 s after its last counted round (missing at 11-15 s): it starts again at 16 s, ends at 36 s;
        y on Owentank from the first round after the start ends it first, at 21 s."""
        p = self.retreat()

        def each(k):
            if k == 1:
                p.att["Owentank"] = ("y",)
            if k == 11:
                p.att["Owenheal"] = ()
            if k == 16:
                p.att["Owenheal"] = ("x",)
        self.assertEqual(round(self.until_off(p, each=each)), 21)
        end = self.ends(p)[0]
        self.assertEqual((end["member"], [m["id"] for m in end["mobs"]]), ("Owentank", ["y"]))
        ticks = [x for x in p.log if x["retreat"] == "tick"]
        self.assertEqual([(x["after_s"], x["chased"], x["chased_s"]) for x in ticks][2:4],
                         [(15.0, "Owentank", 14.0), (20.0, "Owentank", 19.0)], "x on Owenheal: 4 s at 20 s")

    def test_a_chaser_farther_than_10_yd_does_not_count(self):
        """Decision 3 (review item 5): x on Owenheal 12 yd off (rooted by a Frost Nova, a sheep, one that cannot keep
        up) for 30 s: no chased end; within 10 yd from 15 s it counts from then and ends it at 35 s."""
        p = self.retreat()
        p.att_yd["x"] = 12.0

        def each(k):
            if k == 15:
                p.att_yd["x"] = 10.0
        self.assertEqual(round(self.until_off(p, rounds=50, each=each)), 35)
        self.assertEqual((self.ends(p)[0]["how"], self.ends(p)[0]["mobs"][0]["yd"]), ("chased", 10.0))

    def test_a_far_chaser_keeps_the_retreat_but_never_ends_it(self):
        """x 40 yd off Owenheal all the time: the fight goes on (the threat counts it), 撤退 a never ends it."""
        p = self.retreat()
        p.att_yd["x"] = 40.0
        for _ in range(30):
            self.assertTrue(p.round(-3.0)["on"])
        self.assertEqual(self.ends(p), [])
        self.assertTrue(all(x["chased"] is None for x in p.log if x["retreat"] == "tick"))

    def test_a_chaser_without_a_distance_is_counted_by_the_positions(self):
        """An entry without a distance: from its position and his; with neither, not counted."""
        self.assertEqual(retreat.chase_yd({"distance": 4.5}, [0, 0, 0]), 4.5)
        self.assertEqual(retreat.chase_yd({"distance": None, "pos": [3.0, 4.0, 0.0]}, [0.0, 0.0, 0.0]), 5.0)
        self.assertIsNone(retreat.chase_yd({"distance": None, "pos": None}, [0, 0, 0]))
        self.assertIsNone(retreat.chase_yd({"distance": None, "pos": [1, 1, 1]}, None))
        p = self.retreat()
        p.att_yd["x"] = None
        for _ in range(25):
            self.assertTrue(p.round(-3.0)["on"])
        self.assertEqual(self.ends(p), [])

    def test_a_member_farther_than_100_yd_from_the_main_is_not_counted(self):
        """Review item 2 / 6: Owenheal left 200 yd behind with x on it: beyond retreat_here_yd (160 since 2026-12-12),
        not here, so 撤退 a does not see it (its mob still keeps the fight going); the same mob on it within range
        ends the retreat at 20 s."""
        p = self.retreat()
        p.away["Owenheal"] = 200.0
        for _ in range(30):
            self.assertTrue(p.round(-3.0)["on"])
        self.assertEqual(self.ends(p), [])
        p = self.retreat()
        p.away["Owenheal"] = 90.0
        self.assertEqual(round(self.until_off(p)), 20)

    def test_a_far_member_gets_a_way_to_the_main(self):
        """wow commander 2026-12-12 msg_143ab8e4e5f9 (22:34 Owenblade 135 yd off died alone): a member beyond
        retreat_here_yd but within FAR_YD runs to the main, then along his way back; 150 yd is here now."""
        p = Party()
        p.walk_in(rounds=20)
        p.away["Owenblade"] = 250.0
        p.away["Owenheal"] = 150.0
        p.coming(6)
        for _ in range(2):
            r = p.round()
        self.assertTrue(r["on"], p.log)
        start = [x for x in p.log if x["retreat"] == "start"][0]
        self.assertIn("Owenheal", start["here"], "150 yd: within retreat_here_yd 160")
        self.assertNotIn("Owenblade", start["here"])
        way = r["routes"]["Owenblade"]
        self.assertEqual(way[0][0], p.x, "first to where the main stands")
        self.assertTrue(len(way) > 1)

    def test_the_mobs_on_him_that_long_are_named_the_longest_member_first(self):
        p = self.retreat()
        p.att = {"Owenheal": ("x", "w"), "Owentank": ("v",)}   # w, v from the first round after the start
        p.att_yd["x"] = 2.4
        self.assertEqual(round(self.until_off(p)), 20)
        end = self.ends(p)[0]
        self.assertEqual((end["member"], end["mobs"]), ("Owenheal", [{"id": "x", "name": "Mob x", "for_s": 20.0,
                                                                      "yd": 2.4}]))

    def test_a_dead_member_s_chaser_does_not_count(self):
        """"有人" is a living member here: Owenheal dies at 15 s (its status still lists x), Owentank fights on."""
        p = self.retreat()
        p.att["Owentank"] = ("y",)

        def each(k):
            if k == 15:
                p.state["Owenheal"] = "dead"
                p.att["Owentank"] = ("z",)
            if k == 30:
                p.att = {"Owenheal": ("x",)}
        self.until_off(p, each=each)
        self.assertEqual([x["how"] for x in self.ends(p)], ["out of combat"])

    def test_a_chaser_on_another_map_does_not_count(self):
        """Owenheal ports to map 33 at 5 s with x still on it there (common/samemap.py: not on the main's map);
        Owentank fights y from 5 s, and stops at 22 s."""
        p = self.retreat()

        def each(k):
            if k == 5:
                p.maps = {"Owenheal": 33}
                p.att["Owentank"] = ("y",)
            if k == 22:
                p.att = {"Owenheal": ("x",)}
        self.until_off(p, each=each)
        self.assertEqual([x["how"] for x in self.ends(p)], ["out of combat"])

    def test_the_limit_comes_from_the_config(self):
        p = self.retreat(retreat_chase_s=10)
        self.assertEqual(round(self.until_off(p)), 10)
        self.assertEqual((self.ends(p)[0]["how"], self.ends(p)[0]["chase_s"]), ("chased", 10.0))
        self.assertEqual(config.parse({"retreat_chase_s": 1})["retreat_chase_s"], 5.0, "at least 5 s")
        self.assertEqual(config.defaults()["retreat_chase_s"], 20.0)

    def test_the_ticks_say_who_the_same_mob_has_had_the_longest(self):
        p = self.retreat()
        for _ in range(11):
            p.round(-3.0)
        ticks = [x for x in p.log if x["retreat"] == "tick"]
        self.assertEqual([(x["after_s"], x["chased"], x["chased_s"]) for x in ticks],
                         [(5.0, "Owenheal", 5.0), (10.0, "Owenheal", 10.0)])
        p = self.retreat(on=None)
        p.att = {"Owentank": ("y",)}
        for _ in range(6):
            p.round(-3.0)
        p.att = {}
        tick = [x for x in p.log if x["retreat"] == "tick"][0]
        self.assertEqual((tick["chased"], tick["chased_s"]), ("Owentank", 4.0))

    def test_the_other_ends_come_first(self):
        """The main at its last point in the very round x has had Owenheal 20 s: "no more points" (checked first)."""
        p = Party()
        p.walk_in()                              # 8 rounds of 11 yd: its way back from 88 ends at 11
        p.coming(6)
        p.att["Owenheal"] = ("x",)
        for _ in range(2):
            p.round()
        p.mobs = []
        for _ in range(30):
            if not p.round(-3.7)["on"]:          # within 4 yd of 11 at the 20th round (14.0), not at the 19th (17.7)
                break
        self.assertEqual([(x["how"], x["after_s"]) for x in self.ends(p)], [("no more points", 20.0)])


class Strong(unittest.TestCase):
    """Supervisor msg_f64cda038366 decision 4: 撤退 a does not end the retreat while a mob fighting the party on the
    main's map is above the party's average level by longmove's danger line (a normal mob 7+, an elite / rare / rare
    elite / boss or an NPC 3+: longmove/config.py danger_levels / danger_levels_elite, longmove/danger.py counts)."""

    def retreat(self, rank="elite", level=27, kind=None, on="Owentank", yd=30.0, roles=None, reaction="hostile"):
        """Chased's retreat (x on Owenheal from the start round, 3 yd off), plus mob e (rank, level, kind, its look
        roles, reaction) in the record fighting `on` from the first round after the start, `yd` off him (far: not one
        撤退 a counts)."""
        p = Chased.retreat(self)
        e = mob("e", (p.x + yd, 0, 0), rank=rank, level=level, reaction=reaction)
        if kind:
            e["kind"] = kind
        if roles is not None:
            e["roles"] = list(roles)
        p.mobs = [(e, (0.0, 0.0))]
        p.att[on] = ("e",)
        p.att_yd["e"] = yd
        return p

    def lines(self, p, kind):
        return [x for x in p.log if x["retreat"] == kind]

    def rounds(self, p, n):
        """n rounds walking back; -> the after_s of the round that ended it (None: still on)."""
        since = p.pipe.retreat.since
        for _ in range(n):
            ts = p.ts
            if not p.round(-3.0)["on"]:
                return round(ts - since)
        return None

    def test_the_numbers_and_the_ranks_equal_longmoves(self):
        from longmove import config as lm
        from longmove import danger
        self.assertEqual((retreat.DANGER_LEVELS, retreat.DANGER_LEVELS_ELITE, retreat.DANGER_GUARDS_ALL),
                         (lm.DEFAULTS["danger_levels"], lm.DEFAULTS["danger_levels_elite"],
                          lm.DEFAULTS["danger_guards_all"]),
                         "common's copies must equal longmove's defaults")
        self.assertEqual(retreat.BIG_RANKS, danger.BIG_RANKS)
        d = config.defaults()
        self.assertEqual((d["retreat_danger_levels"], d["retreat_danger_levels_elite"], d["retreat_danger_guards_all"]),
                         (7, 3, 1))

    def test_too_strong_judges_as_longmoves_counts(self):
        from longmove import danger
        for normal, big in ((7, 3), (5, 0), (0, 2), (0, 0)):
            for guards_all in (False, True, 0, 1):
                for guard in (False, True):
                    for rank in (None, "normal", "elite", "rare", "rare_elite", "rareelite", "boss", "worldboss",
                                 "Elite"):
                        for npc in (False, True):
                            for level in (10, 20, 26, 27, 28, 30, 31, 32, 40, None):
                                for party in (24, 24.6, None):
                                    self.assertEqual(
                                        retreat.too_strong(level, rank, npc, party, normal, big, guard, guards_all),
                                        danger.counts(level, party, danger.Levels(normal, big, guards_all), rank, npc,
                                                      guard),
                                        (normal, big, guards_all, guard, rank, npc, level, party))

    def test_a_guard_is_judged_by_longmoves_own_functions(self):
        """retreat.hostile_guard is longmove's hostile_mobs + is_guard (imported: longmove/danger.py has no side
        effects), so both agree on every kind of record mob."""
        from longmove import danger
        self.assertIs(retreat.longmove_is_guard, danger.is_guard)
        self.assertIs(retreat.longmove_hostile_mobs, danger.hostile_mobs)
        base = mob("g", (0, 0, 0), rank="normal", level=20)
        cases = {   # name: (changes to a hostile mob, a guard?)
            "npc, roles gossip (the Tarren Mill Deathguard)": ({"kind": "npc", "roles": ["gossip"]}, True),
            "npc, no roles (the Southshore Guard)": ({"kind": "npc", "roles": []}, True),
            "npc vendor": ({"kind": "npc", "roles": ["vendor"]}, False),
            "npc gossip + questgiver": ({"kind": "npc", "roles": ["gossip", "questgiver"]}, False),
            "npc, roles not read": ({"kind": "npc"}, False),
            "a creature": ({"kind": "creature", "roles": []}, False),
            "no kind": ({}, False),
            "neutral npc guard": ({"kind": "npc", "roles": ["gossip"], "reaction": "neutral"}, False),
            "dead npc guard": ({"kind": "npc", "roles": [], "alive": False}, False),
            "npc guard without a level": ({"kind": "npc", "roles": [], "level": None}, False),
            "npc guard without a position": ({"kind": "npc", "roles": [], "pos": None}, False),
            "a guard flag (longmove's memory)": ({"guard": True}, True),
            "npc vendor with a guard flag": ({"kind": "npc", "roles": ["vendor"], "guard": True}, False),
        }
        for name, (change, want) in cases.items():
            x = {**base, **change}
            self.assertEqual(retreat.hostile_guard(x), want, name)
            self.assertEqual(retreat.hostile_guard(x), bool(danger.hostile_mobs([x])) and danger.is_guard(x), name)
        self.assertFalse(retreat.hostile_guard(None), "an attacker only a status lists: no record mob")

    def test_longmove_lines_come_from_longmoves_loader(self):
        tmp = Path(tempfile.mkdtemp())
        f = tmp / "config.json"
        f.write_text(json.dumps({"danger_levels": 9, "danger_levels_elite": 2}), encoding="utf-8")
        lines, src = config.longmove_lines(f)
        self.assertEqual(lines, {"retreat_danger_levels": 9, "retreat_danger_levels_elite": 2,
                                 "retreat_danger_guards_all": 1})
        self.assertIn("longmove (config.json)", src)
        self.assertNotIn("no mob is a guard", src)
        f.write_text(json.dumps({"danger_guards_all": 0}), encoding="utf-8")
        lines, src = config.longmove_lines(f)
        self.assertEqual(lines, {"retreat_danger_levels": 7, "retreat_danger_levels_elite": 3,
                                 "retreat_danger_guards_all": 0}, "longmove's setting off: guards by level only")
        lines, src = config.longmove_lines(tmp / "missing.json")
        self.assertEqual(lines, {"retreat_danger_levels": 7, "retreat_danger_levels_elite": 3,
                                 "retreat_danger_guards_all": 1})
        self.assertIn("its defaults", src)
        f.write_text(json.dumps({"danger_levels": "x", "danger_levels_elite": 4, "danger_guards_all": 2}),
                     encoding="utf-8")
        lines, src = config.longmove_lines(f)
        self.assertEqual(lines, {"retreat_danger_levels": 7, "retreat_danger_levels_elite": 4,
                                 "retreat_danger_guards_all": 1}, "longmove's own rule")
        self.assertIn("bad value for danger_levels", src)
        self.assertIn("bad value for danger_guards_all", src)
        f.write_text(json.dumps({"danger_guards_all": 0}), encoding="utf-8")
        with mock.patch("longmove.config.load", side_effect=RuntimeError("boom")):
            lines, src = config.longmove_lines(f)
        self.assertEqual(lines, {"retreat_danger_levels": 7, "retreat_danger_levels_elite": 3,
                                 "retreat_danger_guards_all": 1})
        self.assertIn("common's copy", src)
        with mock.patch.object(retreat, "longmove_is_guard", None):
            _lines, src = config.longmove_lines(f)
        self.assertIn("no mob is a guard", src, "without longmove's guard test the start line says so")

    def test_the_module_takes_them_at_start_and_says_where_from(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "config.json").write_text(json.dumps({"retreat_danger_levels": 1, "retreat_danger_guards_all": 1}),
                                         encoding="utf-8")
        (tmp / "lm.json").write_text(json.dumps({"danger_levels": 9, "danger_levels_elite": 2,
                                                 "danger_guards_all": 0}), encoding="utf-8")
        c = runner.Common(tmp / "config.json", tmp / "snapshot.json", tmp / "guards", tmp / "logs",
                          clock=lambda: 0.0, sleep=lambda s: None, out=lambda s: None, longmove_config=tmp / "lm.json")
        self.assertEqual((c.cfg["retreat_danger_levels"], c.cfg["retreat_danger_levels_elite"],
                          c.cfg["retreat_danger_guards_all"]), (9, 2, 0), "longmove's, not common/config.json's")
        (tmp / "logs").mkdir()
        c.sleep = lambda s: c.stop_file.write_text("", encoding="utf-8")   # no record: the first wait stops it
        c.run(quiet=True)
        log = [json.loads(x) for x in (tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        start = next(x for x in log if x.get("started"))
        self.assertEqual((start["retreat_danger_levels"], start["retreat_danger_levels_elite"],
                          start["retreat_danger_guards_all"]), (9, 2, 0))
        self.assertIn("longmove (lm.json)", start["retreat_danger_from"])

    def test_only_mobs_fighting_the_party_count_not_coming_ones(self):
        """strong() reads the threat's "fighting" mobs; a strong one only coming at the party (not on anybody yet) does
        not withhold the end."""
        m = {"id": "c", "name": "Mob c", "level": 40, "rank": "elite", "yd": 30.0, "w": 9.0}
        r = retreat.Retreat()
        self.assertEqual(r.strong([{**m, "how": "coming"}], {"mobs": []}, 24.0, 7, 3), [])
        self.assertEqual([s["id"] for s in r.strong([{**m, "how": "fighting"}], {"mobs": []}, 24.0, 7, 3)], ["c"])

    def test_an_elite_3_levels_above_withholds_the_end(self):
        """e (elite 27, party 24) fights Owentank 30 yd off: at 20 s x has had Owenheal 20 s, the end is withheld and
        the retreat runs on; one line names e; e stops at 26 s: it still withholds the end for CHASE_GAP_S (5 s: the
        follow-up review item 1, one round without it must not end the retreat), the round after ends it (chased)."""
        p = self.retreat()
        self.assertIsNone(self.rounds(p, 25))
        w = self.lines(p, "chase_withheld")
        self.assertEqual(len(w), 1, "rate-limited: one line in 20-24 s")
        self.assertEqual((w[0]["after_s"], w[0]["member"], w[0]["too_strong"], w[0]["party_level"]),
                         (20.0, "Owenheal", 1, 24.0))
        self.assertEqual({k: w[0]["strongest"][k] for k in ("id", "name", "level", "rank", "npc", "over", "line")},
                         {"id": "e", "name": "Mob e", "level": 27, "rank": "elite", "npc": False, "over": 3.0,
                          "line": 3})
        self.assertEqual(w[0]["mobs"], [{"id": "x", "name": "Mob x", "for_s": 20.0, "yd": 3.0}])
        self.assertEqual(w[0]["danger_levels"], {"normal": 7, "elite_rare_npc": 3, "every_hostile_guard": True})
        self.assertEqual((w[0]["guards"], w[0]["strongest"]["guard"], w[0]["strongest"]["any_level"]),
                         ([], False, False))
        self.assertNotIn("started", w[0])
        self.assertEqual(w[0]["strongest"]["seen_s_ago"], 0.0)
        self.assertEqual(self.lines(p, "end"), [])
        p.att.pop("Owentank")
        p.mobs = []
        self.assertEqual(self.rounds(p, 8), 31, "last seen at 25 s: withheld up to 30 s")
        w = self.lines(p, "chase_withheld")
        self.assertEqual([(x["after_s"], x["strongest"]["id"], x["strongest"]["seen_s_ago"]) for x in w],
                         [(20.0, "e", 0.0), (30.0, "e", 5.0)])
        end = self.lines(p, "end")[0]
        self.assertEqual((end["how"], end["member"], end["mobs"][0]["for_s"]), ("chased", "Owenheal", 31.0))

    def test_withheld_lines_every_10_s(self):
        p = self.retreat()
        self.rounds(p, 35)
        self.assertEqual([x["after_s"] for x in self.lines(p, "chase_withheld")], [20.0, 30.0])

    def test_another_strongest_logs_at_once(self):
        p = self.retreat()
        self.rounds(p, 22)
        f = mob("f", (p.x + 20, 0, 0), rank="boss", level=30)
        p.mobs.append((f, (0.0, 0.0)))
        p.att["Owenlight"] = ("f",)
        self.rounds(p, 2)
        got = [(x["after_s"], x["strongest"]["id"], x["too_strong"]) for x in self.lines(p, "chase_withheld")]
        self.assertEqual(got, [(20.0, "e", 1), (23.0, "f", 2)], "the boss weighs more")

    def test_an_elite_2_levels_above_does_not_withhold(self):
        p = self.retreat(level=26)
        self.assertEqual(self.rounds(p, 25), 20)
        self.assertEqual(self.lines(p, "chase_withheld"), [])

    def test_a_normal_mob_7_levels_above_withholds_6_does_not(self):
        p = self.retreat(rank="normal", level=31)
        self.assertIsNone(self.rounds(p, 25))
        self.assertEqual(self.lines(p, "chase_withheld")[0]["strongest"]["line"], 7)
        p = self.retreat(rank="normal", level=30)
        self.assertEqual(self.rounds(p, 25), 20)

    def test_a_hostile_npc_3_levels_above_withholds(self):
        p = self.retreat(rank="normal", level=27, kind="npc")
        self.assertIsNone(self.rounds(p, 25))
        self.assertTrue(self.lines(p, "chase_withheld")[0]["strongest"]["npc"])
        p = self.retreat(rank="normal", level=27)
        self.assertEqual(self.rounds(p, 25), 20, "the same mob as a creature: the normal line, 7")

    def test_the_counted_chaser_itself_too_strong_withholds(self):
        """x itself, seen in the record as an elite 3 levels above the party (Chased's x is only in a status: no rank,
        level 24), withholds the end it would make."""
        p = Chased.retreat(self)
        x = mob("x", (p.x + 3, 0, 0), rank="elite", level=27)
        p.mobs = [(x, (0.0, 0.0))]
        self.assertIsNone(self.rounds(p, 25))
        self.assertEqual(self.lines(p, "chase_withheld")[0]["strongest"]["id"], "x")

    def test_the_lines_come_from_the_config(self):
        p = self.retreat(level=27)
        p.pipe.cfg = {**p.pipe.cfg, "retreat_danger_levels_elite": 4}
        self.assertEqual(self.rounds(p, 25), 20, "4 levels for an elite: 27 is not too strong for 24")
        p = self.retreat(rank="normal", level=27)
        p.pipe.cfg = {**p.pipe.cfg, "retreat_danger_levels": 3}
        self.assertIsNone(self.rounds(p, 25))
        p = self.retreat(level=40)
        p.pipe.cfg = {**p.pipe.cfg, "retreat_danger_levels_elite": 0, "retreat_chase_hopeless": 0}   # (one level-40 elite is hopeless)
        self.assertEqual(self.rounds(p, 25), 20, "0: that kind never counts (longmove's rule)")

    # Supervisor msg_fc2927e4bdde no. 2: a hostile NPC guard counts whatever its level, as longmove counts it
    # (longmove/config.py danger_guards_all, longmove/danger.py is_guard: roles gossip alone or none)
    GUARD = {"rank": "normal", "kind": "npc", "roles": ["gossip"]}

    def test_a_low_level_hostile_guard_fighting_the_party_withholds_the_end(self):
        """e, a level 20 hostile guard (party 24, 4 below), fights Owentank: no chased end; the line names it as a
        guard counted whatever its level; once it stops, the end comes CHASE_GAP_S (5 s) later."""
        p = self.retreat(level=20, **self.GUARD)
        self.assertIsNone(self.rounds(p, 25))
        w = self.lines(p, "chase_withheld")
        self.assertEqual([x["after_s"] for x in w], [20.0])
        s = w[0]["strongest"]
        self.assertEqual({k: s[k] for k in ("id", "level", "npc", "guard", "any_level", "over")},
                         {"id": "e", "level": 20, "npc": True, "guard": True, "any_level": True, "over": -4.0})
        self.assertEqual([{k: g[k] for k in ("id", "name", "level")} for g in w[0]["guards"]],
                         [{"id": "e", "name": "Mob e", "level": 20}])
        self.assertGreater(w[0]["guards"][0]["yd"], 30, "it stays where it was, the party walked on")
        self.assertEqual(w[0]["danger_levels"], {"normal": 7, "elite_rare_npc": 3, "every_hostile_guard": True})
        self.assertEqual(self.lines(p, "end"), [])
        p.att.pop("Owentank")
        p.mobs = []
        self.assertEqual(self.rounds(p, 8), 31)
        self.assertEqual(self.lines(p, "end")[0]["how"], "chased")

    def test_the_chaser_itself_a_low_level_guard_withholds(self):
        """x, the counted chaser on Owenheal, seen as a level 20 hostile guard (roles none): no chased end."""
        p = Chased.retreat(self)
        x = mob("x", (p.x + 3, 0, 0), rank="normal", level=20)
        x.update(kind="npc", roles=[])
        p.mobs = [(x, (0.0, 0.0))]
        self.assertIsNone(self.rounds(p, 25))
        w = self.lines(p, "chase_withheld")[0]
        self.assertEqual((w["member"], w["mobs"][0]["id"], w["strongest"]["id"], w["strongest"]["any_level"]),
                         ("Owenheal", "x", "x", True))

    def test_a_low_level_mob_that_is_no_hostile_guard_ends_it_as_before(self):
        """Level 20 (4 below the party): an NPC vendor, a creature, a neutral NPC guard on the party, an NPC whose roles
        the look did not give: none is a hostile guard; 撤退 a ends the retreat at 20 s as before."""
        for kw in ({"rank": "normal", "kind": "npc", "roles": ["vendor"]}, {"rank": "normal"},
                   {"rank": "normal", "kind": "creature", "roles": []},
                   {**self.GUARD, "reaction": "neutral"}, {"rank": "normal", "kind": "npc"}):
            p = self.retreat(level=20, **kw)
            self.assertEqual(self.rounds(p, 25), 20, kw)
            self.assertEqual([x["how"] for x in self.lines(p, "end")], ["chased"], kw)
            self.assertEqual(self.lines(p, "chase_withheld"), [], kw)

    def test_the_setting_off_in_longmove_guards_count_by_their_level_only(self):
        """retreat_danger_guards_all 0 (longmove's danger_guards_all 0): a level 20 guard ends it as before; a level 27
        guard (3 above: the NPC line) still withholds it, not counted "whatever its level"."""
        p = self.retreat(level=20, **self.GUARD)
        p.pipe.cfg = {**p.pipe.cfg, "retreat_danger_guards_all": 0}
        self.assertEqual(self.rounds(p, 25), 20)
        self.assertEqual([x["how"] for x in self.lines(p, "end")], ["chased"])
        self.assertEqual(self.lines(p, "chase_withheld"), [])
        p = self.retreat(level=27, **self.GUARD)
        p.pipe.cfg = {**p.pipe.cfg, "retreat_danger_guards_all": 0}
        self.assertIsNone(self.rounds(p, 25))
        w = self.lines(p, "chase_withheld")[0]
        self.assertEqual((w["strongest"]["guard"], w["strongest"]["any_level"], w["strongest"]["line"], w["guards"]),
                         (True, False, 3, []))
        self.assertFalse(w["danger_levels"]["every_hostile_guard"])

    def test_without_longmoves_guard_test_no_mob_is_a_guard(self):
        """longmove/danger.py not importable (its functions None): a level 20 guard ends it as before (a chased end, not
        a stage error)."""
        p = self.retreat(level=20, **self.GUARD)
        with mock.patch.object(retreat, "longmove_is_guard", None):
            self.assertEqual(self.rounds(p, 25), 20)
        self.assertEqual([x["how"] for x in self.lines(p, "end")], ["chased"])
        self.assertEqual(self.lines(p, "chase_withheld"), [])

    # the follow-up review item 1 (Supervisor msg_2bc12abbf6b8): a per-retreat memory of the too strong mobs, the same
    # CHASE_GAP_S as the pair counting, so one round without the strong mob does not end the retreat by chased

    def test_one_round_without_the_strong_mob_does_not_end_it(self):
        """e (elite 27) missing for one round at 23 s (no look, no status: say the look missed it): withheld on."""
        p = self.retreat()
        e = p.mobs[0]
        self.assertIsNone(self.rounds(p, 22))
        p.att.pop("Owentank")
        p.mobs = []
        self.assertIsNone(self.rounds(p, 1), "the scratch_a_flap case: it ended here")
        p.att["Owentank"], p.mobs = ("e",), [e]
        self.assertIsNone(self.rounds(p, 10))
        self.assertEqual(self.lines(p, "end"), [])
        self.assertEqual([x["after_s"] for x in self.lines(p, "chase_withheld")], [20.0, 30.0])

    def test_the_round_it_killed_its_target_does_not_end_it(self):
        """e fights Owenlight; at 23 s Owenlight is dead and e still names him (a dead member's attackers do not
        count: e is in no fighting list that round); the next round e is on Owenfrost: withheld throughout."""
        p = self.retreat(on="Owenlight")
        self.assertIsNone(self.rounds(p, 22))
        p.state["Owenlight"] = "dead"
        self.assertIsNone(self.rounds(p, 1), "the scratch_a_kill case: it ended here, dead: [Owenlight]")
        held = p.pipe.retreat.strong_seen["e"]
        self.assertEqual((held["rank"], held["level"]), ("elite", 27))
        p.att.pop("Owenlight")
        p.att["Owenfrost"] = ("e",)
        self.assertIsNone(self.rounds(p, 10))
        self.assertEqual(self.lines(p, "end"), [])

    def test_only_its_status_listing_it_keeps_what_was_seen_of_it(self):
        """From 23 s nobody's look shows e, only Owentank's status lists it (no rank, its level 24 there): for 8 s,
        longer than CHASE_GAP_S, it is still the elite 27 seen before: withheld throughout."""
        p = self.retreat()
        self.assertIsNone(self.rounds(p, 22))
        p.mobs = []
        self.assertIsNone(self.rounds(p, 8))
        w = self.lines(p, "chase_withheld")[-1]
        self.assertEqual((w["after_s"], w["strongest"]["id"], w["strongest"]["rank"], w["strongest"]["level"],
                          w["strongest"]["seen_s_ago"]), (30.0, "e", "elite", 27, 0.0))
        self.assertEqual(self.lines(p, "end"), [])

    def test_a_new_retreat_starts_with_no_strong_mobs(self):
        p = Party()
        p.walk_in(rounds=20)
        p.coming(6)
        p.att["Owenheal"] = ("x",)
        old = {"id": "old", "name": "Mob old", "level": 40, "rank": "elite", "npc": False, "guard": False,
               "any_level": False, "over": 16.0, "line": 3, "yd": 5.0, "w": 9.0}
        p.pipe.retreat.strong_seen = {"old": {"t": p.ts, "rank": "elite", "npc": False, "guard": False, "level": 40,
                                              "entry": old}}
        for _ in range(2):
            r = p.round()
        self.assertTrue(r["on"])
        self.assertNotIn("old", p.pipe.retreat.strong_seen)

    def test_the_start_round_notes_the_strong_mobs(self):
        """e (elite 27) fights Owentank in the round the retreat starts: remembered from that round on (as the
        pairs)."""
        p = Party()
        p.walk_in(rounds=20)
        p.coming(6)
        p.att["Owenheal"] = ("x",)
        p.mobs.append((mob("e", (p.x + 30, 0, 0), rank="elite", level=27), (0.0, 0.0)))
        p.att["Owentank"] = ("e",)
        p.att_yd["e"] = 30.0
        for _ in range(2):
            ts = p.ts
            r = p.round()
            if r["on"]:
                break
        self.assertTrue(r["on"])
        self.assertEqual(p.pipe.retreat.since, ts)
        self.assertEqual(p.pipe.retreat.strong_seen["e"]["t"], ts)


class MainUnreadable(unittest.TestCase):
    """Supervisor msg_7bcc777453c9 item 3 ("读不到主力时，走不动检查会抛异常，导致五个守护整轮不写文件，这会让守护停摆"): in a
    retreat older than STUCK_S (6 s) the stuck check measured the main's last positions against its position of this
    round, None while it is unreadable: TypeError. runner.Common.run caught it, but none of the five guard files was
    written that round, so every guard saw a stale round."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "config.json").write_text(json.dumps({}), encoding="utf-8")
        self.now = [0.0]
        self.c = runner.Common(self.tmp / "config.json", self.tmp / "snapshot.json", self.tmp / "guards",
                               self.tmp / "logs", clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None)
        self.p = p = Party()
        p.pipe = self.c.pipe
        p.walk_in()
        p.coming(6)
        p.round()
        self.assertTrue(p.round()["on"])
        p.mobs = []
        p.att["Owenblade"] = ("a",)                  # only its status lists it: the fight goes on
        for _ in range(7):
            self.assertTrue(p.round(-7.0)["on"], "walking back, 7 yd a second")
        self.assertGreaterEqual(p.ts - p.pipe.retreat.since, retreat.STUCK_S)

    def run_round(self, rec):
        """One record through the module's own loop (snapshot file -> step -> the five guard files)."""
        snapshot.write(rec, self.tmp / "snapshot.json")
        self.now[0] = rec["ts"]
        self.c.run(rounds=1, quiet=True)
        self.p.ts += 1.0
        return {n: snapshot.read(runner.guard_file(n, self.tmp / "guards")) for n in NAMES}

    def test_a_round_without_the_main_writes_all_five_files(self):
        p = self.p
        for k in range(2):                            # two rounds in a row, the second one with nothing new either
            p.state["Owentank"] = "unreadable"
            rec = p.record(-7.0)
            guards = self.run_round(rec)
            for n, g in guards.items():
                self.assertIsNotNone(g, n)
                self.assertEqual((g["self"], g["source"]["seq"], g["main"]["name"]), (n, rec["seq"], "Owentank"), n)
                self.assertEqual(g["indicators"]["members"]["Owentank"]["state"], "unreadable")
                self.assertTrue(g["retreat"]["on"], (k, n))
                self.assertEqual(set(g["retreat"]["routes"]), set(NAMES))
                self.assertIn("travel", g)
        log = [json.loads(x) for x in (self.tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x for x in log if "round_error" in x], [])
        self.assertEqual([x["errors"] for x in log if x.get("stopped")], [0, 0])

    def test_read_again_and_standing_it_is_stuck(self):
        p = self.p
        p.state["Owentank"] = "unreadable"
        self.run_round(p.record(-7.0))
        p.state = {}
        rounds = 0
        while p.round()["on"]:
            rounds += 1
            self.assertLess(rounds, 10)
        self.assertEqual([x["how"] for x in p.log if x["retreat"] == "end"], ["stuck"])
        self.assertEqual(rounds, 5, "it moved last in the unread round: 5 s (STUCK_S less a poll) from its next position")


class Logged(unittest.TestCase):
    def test_lines_go_to_common_jsonl(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "config.json").write_text(json.dumps({}), encoding="utf-8")
        c = runner.Common(tmp / "config.json", tmp / "snapshot.json", tmp / "guards", tmp / "logs",
                          clock=lambda: 0.0, sleep=lambda s: None, out=lambda s: None)
        p = Party()
        p.pipe = c.pipe
        p.walk_in()
        for i in range(2):
            p.seq += 1
            ms = {n: mem(n, (p.x, 0, 0)) for n in NAMES}
            mobs = [mob(f"k{k}", (p.x + 35 - 5 * i, k, 0)) for k in range(6)]
            c.step({"schema": 1, "seq": p.seq, "ts": p.ts, "pid": 1, "poll_s": 1, "members": ms, "mobs": mobs})
            p.ts += 1
        lines = [json.loads(x) for x in (tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["retreat"] for x in lines if "retreat" in x], ["start"])


if __name__ == "__main__":
    unittest.main()


class NeverAbandon(unittest.TestCase):
    """wow commander 2026-12-13 msg_a9c2fea8663b (the user: "两只蜘蛛能打过，为什么要撤退"; ontology rule
    fight-if-winnable-never-abandon-chased:v1). 15:01:32 Searing Gorge: two normal Glassweb Spiders 44 / 45, 9 levels over
    the party (threat 9.81 against 6.0), on Owenheal, webbed; the four ran on, 撤退 a was withheld at 20 s ("too
    strong"), he died at 15:02. Now: winnable (all five here, at most 2 mobs, all normal, whatever their level) and
    the same mob on him 8 s while his hp drops -> the retreat ends (chased_normal); a member rooted / stunned and hit:
    winnable -> it ends at once (held); not winnable -> the others wait within 30 yd (hold_for) and it ends after 15 s
    held or once his hp is below 25 %."""

    def retreat(self, mobs=("x", "y"), level=33, rank="normal", n_mobs_in_record=True):
        """Chased's retreat, then `mobs` (in the record: level, rank) on Owenheal 3 yd off."""
        p = Chased.retreat(Chased(), on=None)
        p.att["Owenheal"] = tuple(mobs)
        if n_mobs_in_record:
            p.mobs = [(mob(m, (p.x, 0, 0), rank=rank, level=level), (0.0, 0.0)) for m in mobs]
        p.auras = {}
        rec0 = p.record

        def record(step=0.0, main_step=None):
            r = rec0(step, main_step)
            for n, a in p.auras.items():
                r["members"][n]["auras"] = a
                r["members"][n]["status_age_s"] = 0.2
            return r
        p.record = record
        return p

    def walk(self, p, rounds, each=None):
        """Rounds walking back 3 yd each (each(k) before round k): -> [(after_s, on, hold_for)]."""
        since = p.pipe.retreat.since
        out = []
        for k in range(1, rounds + 1):
            if each:
                each(k)
            ts = p.ts
            r = p.round(-3.0)
            out.append((round(ts - since), r["on"], r.get("hold_for")))
            if not r["on"]:
                break
        return out

    def ends(self, p):
        return [x for x in p.log if x["retreat"] == "end"]

    def dropping(self, p):
        return lambda k: p.hp.__setitem__("Owenheal", max(5, 90 - 4 * k))

    def test_the_15_01_scene_two_normal_9_levels_over_hp_dropping_ends_at_8_s(self):
        p = self.retreat()
        out = self.walk(p, 30, each=self.dropping(p))
        self.assertEqual(out[-1][:2], (9, False), out)   # on him from the round after the start: 8 s of it
        (end,) = self.ends(p)
        self.assertEqual((end["how"], end["member"]), ("chased_normal", "Owenheal"))
        self.assertEqual(end["winnable_why"], "2 normal")
        self.assertGreater(end["hp_loss_per_s"], 0)
        self.assertFalse([x for x in p.log if x["retreat"] == "chase_withheld"], "not withheld as too strong")

    def test_hp_not_dropping_waits_for_20_s_as_before(self):
        p = self.retreat(mobs=("x",), n_mobs_in_record=False, level=24)
        out = self.walk(p, 30)
        self.assertEqual(out[-1][:2], (21, False), out)  # on him from the round after the start: 20 s of it
        self.assertEqual(self.ends(p)[0]["how"], "chased")

    def test_an_elite_or_three_mobs_are_not_winnable(self):
        for kw in ({"rank": "elite", "mobs": ("x", "y")}, {"mobs": ("x", "y", "z")}):
            with self.subTest(**kw):
                p = self.retreat(**kw)
                out = self.walk(p, 30, each=self.dropping(p))
                self.assertTrue(all(on for _s, on, _h in out), (kw, out[-1], self.ends(p)))
                self.assertFalse(self.ends(p))
                self.assertTrue([x for x in p.log if x["retreat"] == "chase_withheld"], "撤退 a withheld as before")

    def test_one_not_here_is_not_winnable(self):
        p = self.retreat()
        p.state["Owenblade"] = "dead"
        out = self.walk(p, 12, each=self.dropping(p))
        self.assertTrue(all(on for _s, on, _h in out), out)

    def test_rooted_and_hit_winnable_ends_at_once(self):
        p = self.retreat()
        p.auras["Owenheal"] = [{"name": "Web", "type": "debuff", "remaining_sec": 6.0}]
        out = self.walk(p, 5)
        self.assertEqual(out[-1][:2], (1, False), out)
        (end,) = self.ends(p)
        self.assertEqual((end["how"], end["member"], end["held"], end["aura"], end["why"]),
                         ("held", "Owenheal", "root", "Web", "winnable"))

    def test_rooted_and_hit_by_an_elite_the_others_wait_then_15_s_ends_it(self):
        p = self.retreat(rank="elite")
        p.auras["Owenheal"] = [{"name": "Web", "type": "debuff", "remaining_sec": 60.0}]
        out = self.walk(p, 30)
        self.assertEqual(out[-1][:2], (16, False), out)
        held = [h for _s, on, h in out if on]
        self.assertTrue(held and all(h and h["member"] == "Owenheal" and h["aura"] == "Web" for h in held), held)
        self.assertEqual(len([x for x in p.log if x["retreat"] == "hold_for"]), 1)
        (end,) = self.ends(p)
        self.assertEqual((end["how"], end["why"], end["winnable"]), ("held", "held too long", False))

    def test_rooted_hp_below_25_ends_it_whatever_the_mobs(self):
        p = self.retreat(rank="elite")
        p.auras["Owenheal"] = [{"name": "Web", "type": "debuff", "remaining_sec": 60.0}]
        out = self.walk(p, 30, each=lambda k: p.hp.__setitem__("Owenheal", 60 if k < 4 else 20))
        self.assertEqual(out[-1][:2], (4, False), out)
        self.assertEqual(self.ends(p)[0]["why"], "hp low")

    def test_the_web_gone_the_wait_ends(self):
        p = self.retreat(rank="elite")
        p.auras["Owenheal"] = [{"name": "Web", "type": "debuff", "remaining_sec": 60.0}]
        out = self.walk(p, 6, each=lambda k: p.auras.__setitem__("Owenheal", [] if k >= 4 else p.auras["Owenheal"]))
        self.assertTrue(out[2][2] and not out[3][2], out)
        self.assertEqual([x["retreat"] for x in p.log if x["retreat"].startswith("hold_for")], ["hold_for", "hold_for_end"])

    def test_dazed_or_an_old_status_is_no_hold(self):
        p = self.retreat(rank="elite")
        p.auras["Owenheal"] = [{"name": "Dazed", "type": "debuff", "remaining_sec": 4.0}]
        self.assertFalse(any(h for _s, _on, h in self.walk(p, 5)))
