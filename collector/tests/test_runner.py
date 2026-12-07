"""Offline tests of the collector loop with fake game clients. Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from collector import config, runner, snapshot

MEMBERS = {"Owentank": {"server": "wow_owenzb", "id": "2136"}, "Owenheal": {"server": "wow_owenzc", "id": "2137"}}


def a_look(entities=()):
    return {"self": {"level": 22, "pos": [0, 0, 0], "hp_pct": 100, "hp": {"cur": 500, "max": 500},
                     "power": {"type": "mana", "cur": 1, "max": 2, "pct": 50}, "combat": False},
            "entities": list(entities)}


class FakeClient:
    def __init__(self, world, server):
        self.world, self.server = world, server

    def call(self, tool, **args):
        self.world["calls"].append((self.server, tool, args))
        fail = self.world["fail"].get((self.server, tool))
        if fail:
            raise fail
        return self.world.get(tool, {}).get(self.server, a_look() if tool == "look" else {"life": {"state": "alive"}})


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = self.tmp / "config.json"
        self.write_cfg(poll_s=2, status_s=2)
        self.world = {"calls": [], "fail": {}, "look": {}, "status": {}, "made": []}
        self.clock = Clock()

        def factory(server):
            self.world["made"].append(server)
            return FakeClient(self.world, server)

        def sleep(s):
            self.clock.t += s

        self.c = runner.Collector(self.cfg, self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                  client_factory=factory, clock=self.clock, sleep=sleep, out=lambda s: None)

    def tearDown(self):
        self.c.close()

    def write_cfg(self, **tun):
        tun.setdefault("sightings_port", 0)   # no wide looks / page unless a test turns them on (test_sightings.py)
        tun.setdefault("bags_s", 0)           # no bag reads unless a test turns them on (Bags below)
        self.cfg.write_text(json.dumps({**tun, "members": MEMBERS}), encoding="utf-8")

    def calls(self, tool):
        n = [c for c in self.world["calls"] if c[1] == tool]
        self.world["calls"] = [c for c in self.world["calls"] if c[1] != tool]
        return sorted(s for s, _, _ in n)


class Round(Base):
    def test_one_round_writes_one_shared_record(self):
        self.world["look"]["wow_owenzb"] = a_look([{"id": "17", "kind": "creature", "reaction": "neutral",
                                                    "name": "Boar", "pos": [1, 0, 0], "distance": 1.0}])
        rec = self.c.round()
        on_disk = snapshot.read(self.tmp / "data" / "snapshot.json")
        self.assertEqual(on_disk["seq"], rec["seq"])
        self.assertEqual(on_disk["schema"], 1)
        self.assertEqual(list(on_disk["members"]), ["Owentank", "Owenheal"])
        self.assertEqual([m["name"] for m in on_disk["mobs"]], ["Boar"])
        self.assertEqual((on_disk["poll_s"], on_disk["range_yd"]), (2, 100))
        self.assertFalse(snapshot.is_stale(on_disk, now=rec["ts"] + 1))
        self.assertTrue(snapshot.is_stale(on_disk, now=rec["ts"] + 10))
        looks = [c for c in self.world["calls"] if c[1] == "look"]
        self.assertEqual(looks[0][2], runner.LOOK_ARGS)
        self.assertIn("2/2 ok | mobs 1 | attacked: -", runner.line(rec))

    def test_status_every_status_s(self):
        self.write_cfg(poll_s=2, status_s=4)
        self.c.round()
        self.assertEqual(self.calls("status"), ["wow_owenzb", "wow_owenzc"])  # first round: everyone
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("status"), [])
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("status"), ["wow_owenzb", "wow_owenzc"])
        self.assertEqual(len(self.calls("look")), 6)  # look: every member every round

    def test_defaults_read_status_every_round(self):
        for _ in range(3):
            self.c.round()
            self.clock.t += 2
        self.assertEqual(len(self.calls("status")), 6)

    def test_hidden_attacker_reads_status_next_round(self):
        self.write_cfg(poll_s=2, status_s=10)
        self.world["status"]["wow_owenzc"] = {"attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 5.0}]}
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owenheal"]["attackers"][0]["seen"], False)
        self.calls("status")
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("status"), ["wow_owenzc"])

    def test_death_reads_status_next_round(self):
        self.write_cfg(poll_s=2, status_s=10)
        self.c.round()
        self.calls("status")
        dead = a_look()
        dead["self"]["hp_pct"] = 0
        self.world["look"]["wow_owenzb"] = dead
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("status"), [])  # the round that sees it die ...
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("status"), ["wow_owenzb"])  # ... reads its life next round

    def test_a_dropped_session_reconnects_next_round(self):
        self.world["fail"][("wow_owenzc", "look")] = ConnectionError("reset")
        rec = self.c.round()
        self.assertEqual(rec["failed"], ["Owenheal"])
        self.assertIn("reset", rec["members"]["Owenheal"]["error"])
        self.assertEqual(self.c.slow["Owenheal"]["failed"], True)  # its status was not read either
        self.world["fail"].clear()
        self.clock.t += 2
        rec = self.c.round()
        self.assertEqual(rec["failed"], [])
        self.assertEqual(sorted(self.world["made"]), ["wow_owenzb", "wow_owenzc", "wow_owenzc"])
        log = (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8")
        self.assertIn('"state": "ok"', log)  # the recovery is logged

    def test_tool_error_keeps_the_session(self):
        from collector import mcp
        self.world["fail"][("wow_owenzc", "status")] = mcp.ToolError("status: busy")
        rec = self.c.round()
        self.assertEqual(rec["failed"], [])  # vitals come from look
        self.assertEqual(self.world["made"].count("wow_owenzc"), 1)


class Config(Base):
    def test_reload_and_clamp(self):
        self.write_cfg(poll_s=5, status_s=0, range_yd=80)
        self.c.reload_config()
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 1, "range_yd": 80, "bags_s": 0, "bags_low_free": 4})
        self.write_cfg(poll_s="fast", status_s=4, range_yd=80)
        self.c.reload_config()
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 4, "range_yd": 80, "bags_s": 0, "bags_low_free": 4},
                         "a bad value keeps the old one")
        self.cfg.write_text("{not json", encoding="utf-8")
        self.c.reload_config()
        self.assertEqual(self.c.tun["poll_s"], 5)

    def test_defaults(self):
        self.cfg.write_text(json.dumps({"members": MEMBERS}), encoding="utf-8")
        self.assertEqual(config.tunables(json.loads(self.cfg.read_text())),
                         {"poll_s": 1, "status_s": 2, "range_yd": 100, "bags_s": 300, "bags_low_free": 4})

    def test_bad_members_refused(self):
        for bad in ({}, {"members": {}}, {"members": {"A": {"server": "s"}}},
                    {"members": {"A": {"server": "s", "id": "1"}, "B": {"server": "t", "id": "1"}}}):
            self.cfg.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                config.load(self.cfg)

    def test_shipped_config(self):
        cfg = config.load(config.CONFIG)
        self.assertEqual(list(cfg["members"]), ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"])
        for k, (_, lo, hi) in config.TUNABLES.items():  # the app sets poll_s / status_s: any valid value
            self.assertTrue(lo <= cfg[k] <= hi, k)


class Loop(Base):
    def test_run_stops_after_rounds_and_logs(self):
        self.c.run(rounds=2, quiet=True)
        self.assertEqual(snapshot.read(self.tmp / "data" / "snapshot.json")["seq"], 2)
        log = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(log[0]["started"])
        self.assertTrue(log[-1]["stopped"])
        self.assertTrue(any("summary" in x for x in log))

    def test_stop_file(self):
        (self.tmp / "logs").mkdir(exist_ok=True)
        orig = self.c.round

        def round_then_stop():
            rec = orig()
            self.c.stop_file.touch()
            return rec

        self.c.round = round_then_stop
        self.c.run(rounds=0, quiet=True)
        self.assertEqual(self.c.seq, 1)

    def test_running_pid(self):
        p = self.tmp / "other.pid"
        p.write_text(f"{os.getppid()} 2026-12-04T00:00:00Z live", encoding="utf-8")
        self.assertEqual(runner.running_pid(p), os.getppid())
        p.write_text(f"{os.getpid()}", encoding="utf-8")
        self.assertIsNone(runner.running_pid(p))  # this very process
        self.assertIsNone(runner.running_pid(self.tmp / "missing.pid"))

    def test_parent_gone_ends_the_loop(self):
        alive = {"v": True}
        self.c.parent = runner.ParentWatch(4242, alive=lambda pid: alive["v"], every_s=0)
        orig = self.c.round

        def round_then_parent_exits():
            rec = orig()
            alive["v"] = False
            return rec

        self.c.round = round_then_parent_exits
        self.c.run(rounds=0, quiet=True)
        self.assertEqual(self.c.seq, 1)
        log = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(log[0]["parent_pid"], 4242)
        self.assertEqual([x for x in log if "exit" in x][0]["exit"], "parent_gone")
        self.assertEqual(sum(1 for x in log if "exit" in x), 1)  # logged once
        self.assertTrue(log[-1]["stopped"])


class Parent(unittest.TestCase):
    def test_no_parent_never_gone(self):
        self.assertFalse(runner.ParentWatch(0, alive=lambda pid: False).check(0.0))

    def test_checked_at_most_every_period(self):
        asked = []
        w = runner.ParentWatch(7, alive=lambda pid: asked.append(pid) or False, every_s=1.0)
        w.t = 10.0
        self.assertFalse(w.check(10.5))  # too soon: not asked
        self.assertEqual(asked, [])
        self.assertTrue(w.check(11.0))
        self.assertTrue(w.check(11.1))   # stays gone, not asked again
        self.assertEqual(asked, [7])

    def test_real_parent_is_alive(self):
        self.assertFalse(runner.ParentWatch(os.getppid()).check())

    def test_exited_process_is_gone(self):
        import subprocess
        import sys
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertTrue(runner.ParentWatch(p.pid).check())


class Bags(Base):
    """User 2026-12-07: "只检查包裹是不是快满了", "剩4格子": the bag space of each member every bags_s, read only."""

    def setUp(self):
        super().setUp()
        self.write_cfg(poll_s=2, status_s=2, bags_s=60)
        self.world["inventory"] = {"wow_owenzb": {"slots_free": 12, "slots_total": 80, "items": [{"id": 1}]},
                                   "wow_owenzc": {"slots_free": 4, "slots_total": 64, "items": []}}

    def lines(self):
        p = self.tmp / "logs" / "collector.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def test_one_member_a_round_in_turn_then_every_bags_s(self):
        got = []
        for _ in range(4):
            self.c.round()
            got.append(self.calls("inventory"))
            self.clock.t += 2
        self.assertEqual(got, [["wow_owenzb"], ["wow_owenzc"], [], []], "one a round, then not before bags_s")
        self.clock.t = 1000.0 + 60
        self.c.round()
        self.assertEqual(self.calls("inventory"), ["wow_owenzb"])

    def test_the_record_and_the_api_carry_only_the_counts(self):
        self.c.round()
        self.clock.t += 2
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owentank"]["bags"], {"free": 12, "total": 80, "level": "ok", "age_s": 2.0})
        self.assertEqual(rec["members"]["Owenheal"]["bags"], {"free": 4, "total": 64, "level": "low", "age_s": 0.0},
                         "4 free slots or fewer: low (bags_low_free 4)")
        api = self.c.bags_state()
        self.assertEqual((api["every_s"], api["low_free"], api["members"]["Owenheal"]["level"]), (60, 4, "low"))
        self.assertNotIn("items", json.dumps(rec), "no item list kept")

    def test_a_level_change_is_logged_once(self):
        for _ in range(2):
            self.c.round()
            self.clock.t += 2
        low = [x for x in self.lines() if x.get("bags")]
        self.assertEqual(low, [dict(low[0], member="Owenheal", bags="low", free=4, total=64, low_free=4)],
                         "a first ok reading is not logged, a first low one is")
        self.world["inventory"]["wow_owenzc"] = {"slots_free": 9, "slots_total": 64}
        self.clock.t = 1000.0 + 62
        for _ in range(2):
            self.c.round()
            self.clock.t += 2
        self.assertEqual([(x["member"], x["bags"], x["free"]) for x in self.lines() if x.get("bags")],
                         [("Owenheal", "low", 4), ("Owenheal", "ok", 9)])

    def test_nobody_fighting_is_read_and_a_failed_read_keeps_the_last_one(self):
        self.world["look"]["wow_owenzb"] = dict(a_look(), self=dict(a_look()["self"], combat=True))
        self.c.round()                                                  # learns Owentank fights
        self.calls("inventory")
        self.clock.t += 2
        self.c.round()
        self.assertNotIn("wow_owenzb", self.calls("inventory"), "in combat: its bags wait")
        self.world["fail"][("wow_owenzc", "inventory")] = runner.mcp.ToolError("inventory: not in world")
        self.clock.t = 1000.0 + 70
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owenheal"]["bags"]["free"], 4, "the last reading stays")
        self.assertEqual(rec["members"]["Owenheal"]["ok"], True, "a failed bag read is no failed member")

    def test_bags_s_0_reads_nothing(self):
        self.write_cfg(poll_s=2, status_s=2, bags_s=0)
        for _ in range(3):
            self.c.round()
            self.clock.t += 2
        self.assertEqual(self.calls("inventory"), [])
        self.assertIsNone(self.c.round()["members"]["Owentank"]["bags"])


if __name__ == "__main__":
    unittest.main()
