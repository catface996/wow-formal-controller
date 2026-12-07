"""The whole party retreats (common/retreat.py, user 2026-12-06: "增加另外一个机制，就是整个team大撤退，发现有大量怪物朝队伍
跑过来，并且基于数量，等级，精英，普通等个数的判断，决定是否大撤退 ... 使用队列里的点位，自动move到对应的下一个点位，直到脱离战斗，
或者[没]有位置可选"; "不同角色的加权值不一样，比如，队伍没了tank，没人抗，不容打赢，没了治疗，也不容易打赢"). Run from the
project root: python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from common import config, runner
from common.pipeline import Pipeline
from common.tests.test_common import IDS, NAMES


def mem(name, pos, hp=100, attackers=(), state="alive", map_=0, level=24):
    att = [{"id": a, "name": "Mob " + a, "level": level, "seen": True} for a in attackers]
    alive = state == "alive"
    return {"server": "wow_x", "id": IDS[name], "ok": True, "error": None, "pos": [float(v) for v in pos],
            "map": map_, "level": level, "hp": {"cur": hp, "max": 100, "pct": hp},
            "power": {"type": "mana", "cur": 90, "max": 100, "pct": 90}, "alive": alive,
            "life": "alive" if alive else state, "combat": bool(att), "attacked": bool(att), "attackers": att}


def mob(mid, pos, rank="normal", level=24, reaction="hostile"):
    return {"id": mid, "name": "Mob " + mid, "level": level, "rank": rank, "reaction": reaction,
            "pos": [float(v) for v in pos], "hp_pct": 100, "target": None, "attacking": None}


class Party:
    """The five stand together at x (they walked along +x before: their trails go back west); mobs move by their own
    speed each record (one a second)."""

    def __init__(self, **cfg):
        self.pipe = Pipeline({**config.defaults(), **cfg})
        self.ts, self.seq, self.x, self.map = 1000.0, 0, 0.0, 0
        self.hp, self.att, self.state = {}, {}, {}
        self.mobs = []          # [mob dict, (vx, vy)]
        self.log, self.out = [], None

    def round(self, step=0.0, main_step=None):
        self.x += step
        self.seq += 1
        members = {n: mem(n, (self.x + (main_step or 0) if n == "Owentank" else self.x, 0, 0), self.hp.get(n, 100),
                          self.att.get(n, ()), self.state.get(n, "alive"), self.map) for n in NAMES}
        if getattr(self, "carried", None):
            for m in members.values():
                m[self.carried] = True
        rec = {"schema": 1, "seq": self.seq, "ts": self.ts, "pid": 1, "poll_s": 1, "members": members,
               "mobs": [dict(m) for m, _v in self.mobs]}
        res = self.pipe.process(rec, self.ts)
        self.ts += 1.0
        for m, (vx, vy) in self.mobs:
            m["pos"] = [m["pos"][0] + vx, m["pos"][1] + vy, 0.0]
        self.log += res["retreat_lines"]
        self.out = res["outputs"]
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
        p.att["Owentank"] = ("a", "b", "c")
        p.att["Owenheal"] = ("d", "e", "f")           # status only: not in any look, weight 1 each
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
