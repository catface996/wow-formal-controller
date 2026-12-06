"""Travelling, hold fire (common/travel.py, user 2026-12-06: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断，
是否可以设置受到攻击的血量上限的检查，比如50%，只要没有低于50%且在运动中，就不发起攻击", agreed refinements: any attacked
member below 50 % -> all fight; 3 mobs or an elite -> fight; the healer only instants). Run from the project root:
    python -m unittest discover -s common/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path

from common import config, runner
from common.pipeline import Pipeline
from common.tests.test_common import IDS, NAMES

RUN = 7.0   # yd a round: a run, one record a second


def mem(name, pos, hp=100, attackers=(), combat=None, alive=True, map_=0):
    att = [{"id": a, "name": "Mob " + a, "seen": True} for a in attackers]
    return {"server": "wow_x", "id": IDS[name], "ok": True, "error": None, "pos": [float(v) for v in pos], "map": map_,
            "hp": {"cur": hp, "max": 100, "pct": hp}, "power": {"type": "mana", "cur": 90, "max": 100, "pct": 90},
            "alive": alive, "life": "alive" if alive else "dead", "combat": bool(att) if combat is None else combat,
            "attacked": bool(att), "attackers": att}


class Party:
    """Records one second apart through a real module-2 pipeline; everybody stands at x (the party walks along +x)."""

    def __init__(self, **cfg):
        self.pipe = Pipeline({**config.defaults(), **cfg})
        self.ts, self.seq, self.x, self.map = 1000.0, 0, 0.0, 0
        self.hp, self.att, self.mobs = {}, {}, []
        self.log = []

    def round(self, step=0.0):
        self.x += step
        self.seq += 1
        members = {n: mem(n, (self.x, 0, 0), self.hp.get(n, 100), self.att.get(n, ()), map_=self.map) for n in NAMES}
        rec = {"schema": 1, "seq": self.seq, "ts": self.ts, "pid": 1, "poll_s": 1, "members": members,
               "mobs": list(self.mobs)}
        res = self.pipe.process(rec, self.ts)
        self.ts += 1.0
        self.log += res["travel_changes"]
        outs = res["outputs"]
        for o in outs.values():
            assert o["travel"] == outs["Owentank"]["travel"]  # one judgement, the same for all five
        return outs["Owentank"]["travel"]

    def walk(self, rounds, step=RUN):
        for _ in range(rounds):
            t = self.round(step)
        return t

    def attacked(self, name, *mobs, rank="normal"):
        self.att[name] = mobs
        self.mobs = [{"id": m, "name": "Mob " + m, "rank": rank, "reaction": "hostile", "pos": [self.x, 1.0, 0.0]}
                     for m in mobs]

    def calm(self):
        self.att, self.mobs = {}, []


def held(**cfg):
    """The party walked 4 s, then a mob hits the tank while it walks on: the hold."""
    p = Party(**cfg)
    t = p.walk(4)
    assert t["state"] == "travelling", t
    p.attacked("Owentank", "m1")
    return p, p.round(RUN)


class Hold(unittest.TestCase):
    def test_attacked_while_travelling_nobody_fights_back(self):
        p, t = held()
        self.assertEqual((t["hold"], t["state"], t["attackers"]), (True, "hold", 1))
        self.assertIn("Owentank attacked while travelling", t["why"])
        self.assertEqual([x["travel"] for x in p.log], ["hold"])
        self.assertEqual(p.log[0]["mobs"], ["Mob m1"])
        p.attacked("Owentank", "m1", "m2")
        for _ in range(5):
            self.assertTrue(p.round(RUN)["hold"], "2 mobs, full hp, walking on")

    def test_dazed_is_still_walking(self):
        """Classic Dazed: a run at half speed (~3.5 yd/s)."""
        p, _t = held()
        for _ in range(5):
            self.assertTrue(p.round(3.5)["hold"])

    def test_a_low_member_who_is_not_attacked_changes_nothing(self):
        p, _t = held()
        p.hp["Owenfrost"] = 30
        self.assertTrue(p.round(RUN)["hold"])

    def test_a_fight_that_begins_while_standing_is_fought(self):
        p = Party()
        p.walk(4)
        p.walk(4, step=0.0)                     # arrived
        p.attacked("Owentank", "m1")
        t = p.round()
        self.assertEqual((t["hold"], t["state"]), (False, "fight"))
        self.assertEqual(p.log, [])
        for _ in range(3):
            self.assertFalse(p.round(RUN)["hold"], "a walk inside a fight does not start a hold")


class Release(unittest.TestCase):
    def test_an_attacked_member_below_50_and_it_stays_released(self):
        p, _t = held()
        p.attacked("Owenheal", "m1")
        p.hp["Owenheal"] = 45
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["state"]), (False, "released"))
        self.assertEqual(t["why"], "Owenheal below 50 %")
        self.assertEqual((p.log[-1]["travel"], p.log[-1]["low"]), ("release", {"Owenheal": 45}))
        p.hp["Owenheal"] = 90
        for _ in range(3):
            self.assertFalse(p.round(RUN)["hold"], "no flip-flop: fought until the fight is over")

    def test_three_mobs(self):
        p, _t = held()
        p.attacked("Owentank", "m1", "m2", "m3")
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["why"]), (False, "3 mobs on the party (fight at 3)"))

    def test_an_elite(self):
        p = Party()
        p.walk(4)
        p.attacked("Owentank", "e1", rank="elite")
        t = p.round(RUN)
        self.assertEqual((t["hold"], t["state"], t["why"]), (False, "released", "elite: Mob e1 (elite)"))
        self.assertEqual([x["travel"] for x in p.log], ["hold", "release"], "held for no round")

    def test_a_short_pause_keeps_the_hold_a_stop_ends_it(self):
        """A pause between two move_to of the agent is not the end of the walk; standing > 3 s is."""
        p, _t = held()
        p.walk(2, step=0.0)
        self.assertTrue(p.walk(3)["hold"], "2 s still, then on")
        rounds = 0
        while p.round()["hold"]:
            rounds += 1
            self.assertLess(rounds, 10)
        self.assertEqual(p.pipe.travel.state, "released")
        self.assertIn("Owentank stopped", p.log[-1]["why"])
        self.assertEqual(rounds, 4, "the speed over 2 s falls below 1.5 yd/s a round after the stop, then 3 s")

    def test_max_attackers_1_turns_it_off(self):
        p = Party(travel_max_attackers=1)
        p.walk(4)
        p.attacked("Owentank", "m1")
        self.assertFalse(p.round(RUN)["hold"])

    def test_not_in_an_instance(self):
        """cmangos turns the leash off in dungeons: running never sheds the mobs there (user asked 2026-12-06 "如果在
        副本中，要多远的距离，才能脱离怪物的攻击")."""
        for inside, want in ((0, False), (1, True)):
            p = Party(travel_hold_in_instances=inside)
            p.map = 36                                   # the Deadmines
            p.walk(4)
            p.attacked("Owentank", "m1")
            t = p.round(RUN)
            self.assertEqual(t["hold"], want, inside)
            if not want:
                self.assertEqual(t["state"], "fight")
                self.assertIn("instance", t["why"])

    def test_no_main(self):
        p, _t = held()
        p.pipe.travel.step({"members": {}, "party": {}}, {"members": {}, "mobs": []}, None, p.ts, p.pipe.cfg)
        self.assertEqual(p.pipe.travel.state, "released")


class End(unittest.TestCase):
    def test_outran_them_then_the_next_fight_on_the_way_holds_again(self):
        p, _t = held()
        p.walk(2)
        p.calm()
        t = p.walk(3)
        self.assertEqual((t["hold"], t["state"]), (False, "travelling"), "3 s calm: the fight is over")
        end = p.log[-1]
        self.assertEqual((end["travel"], end["how"], end["held_s"]), ("end", "outran", 5.0))
        p.attacked("Owentank", "m4")
        self.assertTrue(p.round(RUN)["hold"])

    def test_fought_then_over(self):
        p, _t = held()
        p.hp["Owentank"] = 40
        p.round(RUN)
        p.calm()
        p.walk(4, step=0.0)
        self.assertEqual((p.log[-1]["travel"], p.log[-1]["how"], p.log[-1]["held_s"]), ("end", "fought", 1.0))
        self.assertEqual(p.pipe.travel.state, "idle")


class Logged(unittest.TestCase):
    def test_changes_go_to_common_jsonl(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "config.json").write_text(json.dumps({}), encoding="utf-8")
        c = runner.Common(tmp / "config.json", tmp / "snapshot.json", tmp / "guards", tmp / "logs",
                          clock=lambda: 0.0, sleep=lambda s: None, out=lambda s: None)
        for i in range(6):
            ms = {n: mem(n, (i * RUN, 0, 0), attackers=("m1",) if i == 5 and n == "Owentank" else ()) for n in NAMES}
            c.step({"schema": 1, "seq": i, "ts": 1000.0 + i, "pid": 1, "poll_s": 1, "members": ms, "mobs": []})
        lines = [json.loads(x) for x in (tmp / "logs" / "common.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["travel"] for x in lines if "travel" in x], ["hold"])
        guard = json.loads((tmp / "guards" / "Owenblade.json").read_text(encoding="utf-8"))
        self.assertTrue(guard["travel"]["hold"])


if __name__ == "__main__":
    unittest.main()
