"""Offline tests of the collector loop with fake game clients. Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import json
import os
import tempfile
import time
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
        block = self.world.get("block", {}).get((self.server, tool))
        if block is not None:
            block.wait(5)               # a slow reply: the round's deadline passes first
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
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 1, "range_yd": 80, "bags_s": 0, "bags_low_free": 4,
                                      "quest_look_s": 5})
        self.write_cfg(poll_s="fast", status_s=4, range_yd=80)
        self.c.reload_config()
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 4, "range_yd": 80, "bags_s": 0, "bags_low_free": 4,
                                      "quest_look_s": 5},
                         "a bad value keeps the old one")
        self.cfg.write_text("{not json", encoding="utf-8")
        self.c.reload_config()
        self.assertEqual(self.c.tun["poll_s"], 5)

    def test_defaults(self):
        self.cfg.write_text(json.dumps({"members": MEMBERS}), encoding="utf-8")
        self.assertEqual(config.tunables(json.loads(self.cfg.read_text())),
                         {"poll_s": 1, "status_s": 2, "range_yd": 100, "bags_s": 300, "bags_low_free": 4,
                          "quest_look_s": 5})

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

    def rounds(self, n):
        """n rounds, 2 s apart; -> the members whose bags each one read."""
        got = []
        for _ in range(n):
            self.c.round()
            got.append(self.calls("inventory"))
            self.clock.t += 2
        return got

    def test_one_member_a_round_in_turn_then_every_bags_s(self):
        self.assertEqual(self.rounds(5), [[], ["wow_owenzb"], ["wow_owenzc"], [], []],
                         "none before the first record (who fights is not known yet), then one a round, then not "
                         "before bags_s")
        self.clock.t = 1002.0 + 59      # less than half a round early: due (else it slips a whole round)
        self.c.round()
        self.assertEqual(self.calls("inventory"), ["wow_owenzb"])

    def test_the_inventory_comes_after_the_look(self):
        self.rounds(1)
        self.world["calls"] = []
        self.c.round()
        mine = [t for s, t, _ in self.world["calls"] if s == "wow_owenzb"]
        self.assertEqual(mine[0], "look")
        self.assertEqual(mine[-1], "inventory", "last: the look and status the guards need go first")

    def test_the_record_and_the_api_carry_only_the_counts(self):
        self.rounds(3)
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owentank"]["bags"], {"free": 12, "total": 80, "level": "ok", "age_s": 4.0})
        self.assertEqual(rec["members"]["Owenheal"]["bags"], {"free": 4, "total": 64, "level": "low", "age_s": 2.0},
                         "4 free slots or fewer: low (bags_low_free 4)")
        api = self.c.bags_state()
        self.assertEqual((api["every_s"], api["low_free"], api["members"]["Owenheal"]["level"]), (60, 4, "low"))
        self.assertNotIn("items", json.dumps(rec), "no item list kept")

    def test_a_level_change_is_logged_once(self):
        self.rounds(3)
        low = [x for x in self.lines() if x.get("bags")]
        self.assertEqual(low, [dict(low[0], member="Owenheal", bags="low", free=4, total=64, low_free=4)],
                         "a first ok reading is not logged, a first low one is")
        self.world["inventory"]["wow_owenzc"] = {"slots_free": 9, "slots_total": 64}
        self.clock.t = 1004.0 + 60
        self.rounds(2)
        self.assertEqual([(x["member"], x["bags"], x["free"]) for x in self.lines() if x.get("bags")],
                         [("Owenheal", "low", 4), ("Owenheal", "ok", 9)])

    def test_a_member_in_combat_waits_and_the_next_one_is_read(self):
        """Review 2026-12-07: Owentank is due and its turn comes first, but it fights: Owenheal is read."""
        self.world["look"]["wow_owenzb"] = dict(a_look(), self=dict(a_look()["self"], combat=True))
        self.assertEqual(self.rounds(3), [[], ["wow_owenzc"], []], "in combat: its bags wait")
        self.world["look"]["wow_owenzb"] = a_look()
        self.assertEqual(self.rounds(2), [[], ["wow_owenzb"]], "the fight is over in the last record: read")

    def test_a_member_only_attacked_waits_too(self):
        self.world["status"]["wow_owenzb"] = {"attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 5.0}]}
        self.assertEqual(self.rounds(3), [[], ["wow_owenzc"], []], "attacked, not in combat yet: its bags wait")

    def test_an_unread_member_waits(self):
        """Review 2026-12-07: a member whose look failed may be fighting: no bag read for it."""
        self.world["fail"][("wow_owenzb", "look")] = runner.mcp.ToolError("look: server busy")
        self.assertEqual(self.rounds(3), [[], ["wow_owenzc"], []])

    def test_busy_wide_and_slow_rounds_are_skipped(self):
        self.rounds(1)                                      # the first record: nobody fights
        t = self.clock.t
        self.assertEqual(self.c.bags_due(t, busy={"Owentank"}), "Owenheal", "a read still running: the next one")
        self.c.bags_turn = 0
        self.assertEqual(self.c.bags_due(t, skip=("Owentank",)), "Owenheal", "the wide-look member: the next one")
        self.c.bags_turn = 0
        self.c.last_round_ms = self.c.deadline_s * 1000 / 2 + 1
        self.assertIsNone(self.c.bags_due(t), "after a round slower than half the deadline: none")
        self.c.last_round_ms = 0
        self.assertEqual(self.c.bags_due(t), "Owentank")

    def test_a_slow_round_puts_the_read_off(self):
        self.rounds(1)
        self.c.last_round_ms = 10_000
        self.c.round()
        self.assertEqual(self.calls("inventory"), [], "a slow round: no bag read in the next")
        self.clock.t += 2
        self.c.round()
        self.assertEqual(self.calls("inventory"), ["wow_owenzb"], "the round was fast again")

    def test_a_failed_read_keeps_the_last_one_and_is_logged_once(self):
        self.rounds(3)
        self.world["fail"][("wow_owenzc", "inventory")] = runner.mcp.ToolError("inventory: not in world")
        self.clock.t = 1004.0 + 60
        self.rounds(2)
        self.clock.t += 60
        self.assertEqual(self.rounds(2), [["wow_owenzb"], ["wow_owenzc"]], "tried again bags_s later")
        rec = self.c.round()
        self.calls("inventory")
        self.assertEqual(rec["members"]["Owenheal"]["bags"]["free"], 4, "the last reading stays")
        self.assertEqual(rec["members"]["Owenheal"]["ok"], True, "a failed bag read is no failed member")
        self.assertEqual(self.c.stats["bags_failed"], 2)
        errs = [x for x in self.lines() if x.get("bags_error")]
        self.assertEqual([(x["member"], x["bags_error"], x["again_s"]) for x in errs],
                         [("Owenheal", "inventory: not in world", 60)], "the first of a run of failures")
        del self.world["fail"][("wow_owenzc", "inventory")]
        self.world["inventory"]["wow_owenzc"] = {"slots_free": 4, "slots_total": 64}
        self.clock.t += 62
        self.rounds(2)
        back = [x for x in self.lines() if x.get("recovered")]
        self.assertEqual([(x["member"], x["bags"], x["free"]) for x in back], [("Owenheal", "low", 4)],
                         "the next good read is logged, though the level did not change")

    def test_a_reply_without_counts_is_a_failed_read(self):
        self.world["inventory"]["wow_owenzb"] = {"items": []}
        self.rounds(2)
        self.assertEqual(self.c.stats["bags_failed"], 1)
        self.assertIn("no slots_free", [x for x in self.lines() if x.get("bags_error")][0]["bags_error"])

    def test_a_bag_read_that_misses_the_deadline(self):
        """Review 2026-12-07: the member is late this round (as with any slow call); its bags are tried again
        bags_s later, the reading stays as it was."""
        import threading
        self.rounds(1)
        gate = threading.Event()
        self.world["block"] = {("wow_owenzb", "inventory"): gate}
        self.c.deadline_min_s, self.c.deadline_rounds = 0.3, 0.0
        t0 = self.clock.t
        rec = self.c.round()
        gate.set()
        self.assertEqual(rec["members"]["Owentank"]["ok"], False)
        self.assertEqual(self.c.bags_tried["Owentank"], t0)
        self.assertIsNone(self.c.bags.get("Owentank"))
        self.assertEqual(self.c.stats["bags_failed"], 1)
        self.assertIn("timeout", [x for x in self.lines() if x.get("bags_error")][0]["bags_error"])
        self.c.inflight["Owentank"][0].result(timeout=5)
        self.clock.t += 2
        self.c.round()
        self.calls("inventory")
        self.clock.t += 2
        self.c.round()
        self.assertNotIn("wow_owenzb", self.calls("inventory"), "not again before bags_s")

    def test_settings_change_at_run_time(self):
        self.rounds(3)
        self.write_cfg(poll_s=2, status_s=2, bags_s=60, bags_low_free=12)
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owentank"]["bags"]["level"], "low", "the new threshold at once")
        self.assertEqual(self.c.bags_state()["low_free"], 12)
        self.write_cfg(poll_s=2, status_s=2, bags_s=0)
        self.clock.t += 120
        self.assertEqual(self.rounds(3), [[], [], []], "bags_s 0: no more reads")
        self.write_cfg(poll_s=2, status_s=2, bags_s=60)
        self.assertEqual(self.rounds(2), [["wow_owenzb"], ["wow_owenzc"]], "back on: the due ones again")

    def test_bags_s_0_reads_nothing(self):
        self.write_cfg(poll_s=2, status_s=2, bags_s=0)
        self.assertEqual(self.rounds(3), [[], [], []])
        self.assertIsNone(self.c.round()["members"]["Owentank"]["bags"])


QUEST_MEMBERS = {"Owentank": {"server": "wow_owenzb", "id": "2136"}, "Owenheal": {"server": "wow_owenzc", "id": "2137"},
                 "Owenfrost": {"server": "wow_owenzd", "id": "2138"}}
BY_SERVER = {m["server"]: n for n, m in QUEST_MEMBERS.items()}
GIVER = "17379390999402396617"     # Lieutenant Farren Orinelle, Southshore (entry 2228; live atlas 2026-12-08)


def a_giver(status="available", dist=20.0):
    return {"id": GIVER, "kind": "npc", "name": "Lieutenant Farren Orinelle", "level": 30, "reaction": "friendly",
            "alive": True, "pos": [-845.6, -580.2, 11.7], "distance": dist, "roles": ["questgiver"],
            "can": ["talk", "quest"], "quest_status": status}


class QuestLook(Base):
    """Supervisor 2026-12-08 ("今天交任务慢，一个大原因是找任务 NPC 太费时间"): one member a round, in turn, also looks at
    the NPCs alone (QUEST_LOOK_ARGS) every quest_look_s, so every member's quest marker of the quest givers near it
    reaches the sightings cache; never for a member that fights or may fight, nor the round's wide-look member or bag
    reader; the record and LOOK_ARGS stay as they were."""

    def setUp(self):
        super().setUp()
        self.c.close()
        self.world["npc"] = {}       # server -> the NPC-only look's reply (default: the quest giver, available)
        self.c = self.collector(quest_look_s=3)

    def collector(self, **tun):
        tun = {"poll_s": 1, "status_s": 2, "sightings_port": 8999, "bags_s": 0, **tun}   # the cache on; round()
        self.cfg.write_text(json.dumps({**tun, "members": QUEST_MEMBERS}), encoding="utf-8")   # opens no port
        world = self.world

        class Client(FakeClient):
            def call(self, tool, **args):
                if tool == "look" and args in (runner.QUEST_LOOK_ARGS, runner.WIDE_LOOK_ARGS):
                    kind = "npc_look" if args == runner.QUEST_LOOK_ARGS else "wide_look"
                    world["calls"].append((self.server, kind, args))
                    if world["fail"].get((self.server, kind)):
                        raise world["fail"][(self.server, kind)]
                    return world["npc"].get(self.server, a_look([a_giver()])) if kind == "npc_look" else a_look()
                return super().call(tool, **args)

        return runner.Collector(self.cfg, self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                client_factory=lambda server: Client(world, server), clock=self.clock,
                                sleep=lambda s: None, out=lambda s: None)

    def rounds(self, n):
        """n rounds, 1 s apart; -> [(members given the NPC-only look, the wide-look member)] per round."""
        got = []
        for _ in range(n):
            self.world["calls"] = []
            self.c.round()
            got.append(tuple([BY_SERVER[s] for s, t, _ in self.world["calls"] if t == kind]
                             for kind in ("npc_look", "wide_look")))
            self.clock.t += 1
        return got

    def npc_looks(self, n):
        return [npc for npc, _ in self.rounds(n)]

    def test_one_member_a_round_in_turn_then_every_quest_look_s(self):
        got = self.rounds(7)
        self.assertEqual([npc for npc, _ in got], [[], ["Owentank"], ["Owenheal"], ["Owenfrost"], ["Owentank"],
                                                   ["Owenheal"], ["Owenfrost"]],
                         "none before the first record (who fights is not known yet), then one a round in turn, "
                         "each member again quest_look_s (3 s) later")
        for npc, wide in got:
            self.assertFalse(set(npc) & set(wide), "never the round's wide-look member")
        self.c.close()
        self.c = self.collector(quest_look_s=10)
        self.clock.t = 1000.0
        self.assertEqual(self.npc_looks(14), [[], ["Owentank"], ["Owenheal"], ["Owenfrost"]] + [[]] * 7
                         + [["Owentank"], ["Owenheal"], ["Owenfrost"]], "not again before quest_look_s")

    def test_the_wide_look_member_is_skipped_for_the_next_one(self):
        self.rounds(1)
        self.c.wide_turn, self.c.quest_turn = 1, 1      # Owenheal's turn for both
        ((npc, wide),) = self.rounds(1)
        self.assertEqual((npc, wide), (["Owenfrost"], ["Owenheal"]), "the wide-look member: the next one")
        heal = [t for s, t, _ in self.world["calls"] if s == "wow_owenzc"]
        self.assertEqual((heal[0], heal[-1]), ("look", "wide_look"))
        self.assertNotIn("npc_look", heal, "no extra call for the wide-look member")
        self.assertEqual(self.npc_looks(2), [["Owentank"], ["Owenheal"]], "its turn comes once it is not the wide one")

    def test_not_for_the_bag_reader(self):
        self.c.close()
        self.c = self.collector(quest_look_s=3, bags_s=60)
        self.world["inventory"] = {s: {"slots_free": 9, "slots_total": 64} for s in BY_SERVER}
        for _ in range(6):
            self.world["calls"] = []
            self.c.round()
            calls = {}
            for s, t, _ in self.world["calls"]:
                calls.setdefault(BY_SERVER[s], []).append(t)
            bag = [n for n, ts in calls.items() if "inventory" in ts]
            npc = [n for n, ts in calls.items() if "npc_look" in ts]
            self.assertFalse(set(bag) & set(npc), f"the bag reader gets no NPC-only look too: {calls}")
            self.assertTrue(all(len(ts) <= 3 for ts in calls.values()), calls)
            self.clock.t += 1
        self.assertEqual(self.c.stats["bags"], 3)
        self.assertEqual(self.c.stats["quest"], 5)

    def test_not_while_a_member_fights_or_is_unread(self):
        self.world["look"]["wow_owenzb"] = dict(a_look(), self=dict(a_look()["self"], combat=True))   # Owentank
        self.world["fail"][("wow_owenzd", "look")] = runner.mcp.ToolError("look: server busy")       # Owenfrost
        got = self.npc_looks(9)
        self.assertEqual(sorted({n for npc in got for n in npc}), ["Owenheal"], "in combat, unread: no NPC-only look")
        self.assertEqual(sum(len(npc) for npc in got), 3, "Owenheal every 3 s meanwhile (not as the wide-look member)")
        self.world["status"]["wow_owenzc"] = {"attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 5.0}]}
        self.clock.t += 3
        self.npc_looks(1)          # the round that reads its status (and so learns it is attacked)
        self.assertEqual(self.npc_looks(4), [[]] * 4, "attacked, not in combat yet: none either")
        self.world["look"]["wow_owenzb"] = a_look()
        self.world["status"]["wow_owenzc"] = {"life": {"state": "alive"}}
        self.assertIn(["Owentank"], self.npc_looks(4), "the fight is over in the last record: looked at again")

    def test_the_record_and_the_every_round_look_are_unchanged(self):
        boar = {"id": "17", "kind": "creature", "reaction": "hostile", "name": "Boar", "level": 30, "alive": True,
                "pos": [1, 0, 0], "distance": 1.0, "target": {"id": "2137", "name": "Owenheal"}}
        bandit = dict(a_giver(), id="18", name="Bandit", reaction="hostile", roles=[], distance=2.0, quest_status=None)
        for s in BY_SERVER:
            self.world["npc"][s] = a_look([a_giver(), bandit, boar])

        def records(quest_look_s):
            self.c.close()
            self.c = self.collector(quest_look_s=quest_look_s)
            self.clock.t = 1000.0
            self.world["calls"] = []
            out = []
            for _ in range(5):
                rec = self.c.round()
                out.append({k: v for k, v in rec.items() if k not in ("time", "ts", "written_ts", "round_ms", "pid")})
                self.clock.t += 1
            return out

        on = records(3)
        self.assertEqual(self.c.stats["quest"], 4, "the NPC-only looks did happen")
        firsts = {}
        for s, t, args in self.world["calls"]:
            if t == "look":
                firsts.setdefault(s, []).append(args)
        self.assertTrue(all(a == runner.LOOK_ARGS for v in firsts.values() for a in v))
        self.assertEqual(runner.LOOK_ARGS, {"kinds": ["creature", "player"], "reaction": ["hostile", "neutral",
                                                                                          "friendly"],
                                            "alive": True, "limit": 40}, "the guards' look as it was")
        self.assertEqual(on, records(0), "the record is the same with the NPC-only look on or off")
        self.assertEqual(on[-1]["mobs"], [], "the NPC-only look's mobs never reach the record")

    def test_each_members_marker_reaches_the_cache_and_the_atlas(self):
        self.world["npc"]["wow_owenzc"] = a_look([a_giver(status="completable")])
        self.rounds(4)
        hints = self.c.sightings.items[GIVER]["marker_hint"]
        self.assertEqual(hints, {"Owentank": {"marker": "available", "seen_t": 1001.0},
                                 "Owenheal": {"marker": "completable", "seen_t": 1002.0},
                                 "Owenfrost": {"marker": "available", "seen_t": 1003.0}})
        (rec,) = self.c.atlas.records()
        self.assertEqual(rec["marker_hint"], hints)
        (it,) = self.c.sightings.quest_givers(now=1004.0)["items"]
        self.assertEqual((it["name"], it["members"]), ("Lieutenant Farren Orinelle", ["Owenfrost", "Owentank"]))

    def test_a_failed_npc_look_is_no_failed_member(self):
        self.world["fail"][("wow_owenzb", "npc_look")] = runner.mcp.ToolError("look: busy")
        self.rounds(1)
        rec = self.c.round()
        self.assertEqual(rec["ok"], ["Owentank", "Owenheal", "Owenfrost"], "the record does not care")
        self.assertEqual(self.c.quest_tried["Owentank"], 1001.0)
        self.clock.t += 1
        self.c.quest_turn = 0
        self.assertEqual(self.npc_looks(2), [["Owenheal"], ["Owenfrost"]], "tried again quest_look_s later, not at once")
        self.assertNotIn("Owentank", self.c.sightings.items[GIVER]["marker_hint"])

    def test_off_with_0_without_the_cache_and_after_a_slow_round(self):
        self.c.close()
        self.c = self.collector(quest_look_s=0)
        self.assertEqual(self.npc_looks(4), [[]] * 4, "quest_look_s 0: never")
        self.cfg.write_text(json.dumps({"poll_s": 1, "status_s": 2, "range_yd": 100, "sightings_port": 8999,
                                        "bags_s": 0, "quest_look_s": 3, "members": QUEST_MEMBERS}), encoding="utf-8")
        self.assertEqual(self.npc_looks(2), [["Owentank"], ["Owenheal"]], "turned on at run time")
        t = self.clock.t
        self.c.quest_tried = dict.fromkeys(QUEST_MEMBERS)
        self.c.quest_turn = 0
        self.assertEqual(self.c.quest_due(t, busy={"Owentank"}), "Owenheal", "a read still running: the next one")
        self.c.quest_turn = 0
        self.assertEqual(self.c.quest_due(t, skip=("Owentank", None)), "Owenheal", "the wide-look member: the next")
        self.c.quest_turn = 0
        self.c.last_round_ms = self.c.deadline_s * 1000 / 2 + 1
        self.assertIsNone(self.c.quest_due(t), "after a round slower than half the deadline: none")
        self.c.last_round_ms = 0
        self.assertEqual(self.c.quest_due(t), "Owentank")
        self.c.close()
        self.c = self.collector(quest_look_s=3, sightings_port=0)
        self.assertEqual(self.npc_looks(4), [[]] * 4, "no cache (sightings_port 0): nobody would read it")

    def test_the_minute_summary_counts_it(self):
        self.rounds(4)
        self.c.stats["t0"] = time.time() - 100.0      # as if the minute were 100 s
        self.c.summary(force=True)
        line = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                if '"summary"' in x][-1]["summary"]
        self.assertEqual((line["quest_look"], line["quest_look_s"]), (3, 3))
        calls = line["look"] + line["status"] + line["wide_look"] + line["bags"] + line["quest_look"]
        self.assertAlmostEqual(line["calls_per_s"], calls / 100.0, places=2, msg="calls_per_s counts the NPC-only look")


if __name__ == "__main__":
    unittest.main()
