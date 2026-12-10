"""Offline tests of the collector loop with fake game clients. Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import itertools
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

    def test_a_members_cast_bar_from_the_others_look_with_its_read_time(self):
        """2026-12-08 (Supervisor msg_93b5c09eaa35): Owenheal's Heal as Owentank's look shows it, timed by the clock
        when that look reply arrived (read_ts), reaches the record on disk; Owenheal's look shows nobody: unknown."""
        heal = {"id": "2137", "kind": "player", "name": "Owenheal", "reaction": "friendly", "pos": [2.5, 0, 0],
                "distance": 2.5, "cast": {"spell_id": 6063, "name": "Heal", "left_ms": 1770, "total_ms": 2500,
                                          "channel": False, "interruptible": True,
                                          "target": {"id": "2137", "name": "Owenheal"}}}
        self.world["look"]["wow_owenzb"] = a_look([heal])
        self.clock.t = 1000.25
        self.c.round()
        on_disk = snapshot.read(self.tmp / "data" / "snapshot.json")["members"]
        self.assertEqual(on_disk["Owenheal"]["cast"],
                         {"spell_id": 6063, "name": "Heal", "target": {"id": "2137", "name": "Owenheal"},
                          "target_pos": None, "left_ms": 1770, "channel": False, "interruptible": True,
                          "total_ms": 2500, "viewer": "Owentank", "read_ts": 1000.25})
        self.assertEqual(on_disk["Owenheal"]["cast"]["read_ts"], on_disk["Owentank"]["read_ts"])
        self.assertTrue(on_disk["Owenheal"]["cast_seen"])
        self.assertEqual((on_disk["Owentank"]["cast"], on_disk["Owentank"]["cast_seen"]), (None, False))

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
        lootplus = {"loot_window_s": 0, "quests_s": 0, "equip_s": 0, "skills_s": 0}   # loot+ phase 0: off by default
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 1, "range_yd": 80, "bags_s": 0, "bags_low_free": 4,
                                      "quest_look_s": 2, **lootplus})
        self.write_cfg(poll_s="fast", status_s=4, range_yd=80)
        self.c.reload_config()
        self.assertEqual(self.c.tun, {"poll_s": 5, "status_s": 4, "range_yd": 80, "bags_s": 0, "bags_low_free": 4,
                                      "quest_look_s": 2, **lootplus},
                         "a bad value keeps the old one")
        self.cfg.write_text("{not json", encoding="utf-8")
        self.c.reload_config()
        self.assertEqual(self.c.tun["poll_s"], 5)

    def test_defaults(self):
        self.cfg.write_text(json.dumps({"members": MEMBERS}), encoding="utf-8")
        self.assertEqual(config.tunables(json.loads(self.cfg.read_text())),
                         {"poll_s": 1, "status_s": 2, "range_yd": 100, "bags_s": 300, "bags_low_free": 4,
                          "quest_look_s": 2, "loot_window_s": 0, "quests_s": 0, "equip_s": 0, "skills_s": 0})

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
    def test_the_summary_counts_the_mcp_connections(self):
        """collector/mcp.py keep-alive (Supervisor msg_e81509ec6635): the minute summary's mcp_conn is what this
        process's clients sent and opened since the last summary (counted by hand here: the fake clients send
        nothing); a minute without any: no mcp_conn."""
        from collector import mcp
        self.c.round()
        for k in ("requests", "requests", "requests", "connects", "closed"):
            mcp.COUNTS.add(k)
        self.c.summary(force=True)
        self.c.round()
        self.c.summary(force=True)
        sums = [json.loads(x)["summary"] for x in (self.tmp / "logs" / "collector.jsonl").read_text(
            encoding="utf-8").splitlines() if '"summary"' in x]
        self.assertEqual(sums[0]["mcp_conn"], {"requests": 3, "connects": 1, "reconnects": 1, "why": {"closed": 1}})
        self.assertNotIn("mcp_conn", sums[1])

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


class RoundTiming(Base):
    """small-11 D (Supervisor msg_93d1da71e80d; osc22 report 2.4: 22:11 had 37-39 rounds a minute while round_ms was
    as always, the time went after the reads): the minute summary's gap_ms_max (the longest time from one round's
    start to the next one's) and post_ms_avg / post_ms_max (a round's time after its reads: the record, the snapshot
    write, the sightings, the console line, the minute summary)."""

    def summaries(self):
        return [json.loads(x)["summary"] for x in (self.tmp / "logs" / "collector.jsonl").read_text(
            encoding="utf-8").splitlines() if '"summary"' in x]

    def test_the_longest_gap_and_the_time_after_the_reads(self):
        """poll_s 2; the reads take 0.25 s, the console line of round 2 2.5 s, the others 0.4 s: round 3 starts 3.05 s
        after round 2 (MIN_GAP_S after it), the others 2 s apart."""
        from unittest import mock
        slow = iter([0.4, 2.5, 0.4, 0.4])

        def out(text):
            self.clock.t += next(slow)
        self.c.out = out
        starts = []
        orig, real_wait = self.c.round, runner.wait

        def round_():
            starts.append(self.clock.t)
            return orig()

        def reads(fs, timeout=None):
            done = real_wait(fs, timeout=timeout)
            self.clock.t += 0.25
            return done
        self.c.round = round_
        with mock.patch.object(runner, "wait", reads):
            self.c.run(rounds=4, quiet=False)
        self.assertEqual([round(b - a, 3) for a, b in zip(starts, starts[1:])], [2.0, 3.05, 2.0])
        s = self.summaries()[-1]
        self.assertEqual(s["rounds"], 4)
        self.assertEqual(s["gap_ms_max"], 3050)
        self.assertEqual((s["post_ms_avg"], s["post_ms_max"]), (925, 2500), "from the end of the reads")
        self.assertEqual(s["round_ms_max"], 250)

    def test_a_minute_of_one_round_or_without_the_loop_says_nothing_it_did_not_measure(self):
        self.c.round()
        self.c.summary(force=True)
        self.clock.t += 2.5
        self.c.round()
        self.c.summary(force=True)
        first, second = self.summaries()
        self.assertNotIn("gap_ms_max", first, "the first round: nothing before it")
        self.assertEqual(second["gap_ms_max"], 2500, "the gap reaches into the minute of the later round")
        self.assertFalse({"post_ms_avg", "post_ms_max"} & (set(first) | set(second)), "no run loop: not measured")
        self.clock.t += 2.0
        self.c.round()
        self.clock.t += 0.3
        self.c.post_done()
        self.clock.t += 0.5
        self.c.post_done()                                  # once a round
        self.c.summary(force=True)
        third = self.summaries()[-1]
        self.assertEqual((third["post_ms_avg"], third["post_ms_max"], third["gap_ms_max"]), (300, 300, 2000))


OPEN_FILES = "look: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"


class Backoff(Base):
    """Supervisor msg_e81509ec6635: "采集器看到 'Too many open files' 或 502 时自动退避……恢复正常 60 秒后回到 1 秒，日志和
    控制台各记一行"; what it slows: msg_06198deb6b23 ("选 b+c", review-mcp-keepalive-20261209 items 1-3, 7): the rounds
    and every look as configured, only the extra reads (status, wide, NPC-only look, bags) at most every 3 s, and only
    while nobody fights; a late read's error counts; the minute summary shows it."""

    def setUp(self):
        super().setUp()
        self.write_cfg(poll_s=1, status_s=1)
        self.c.reload_config()

    def lines(self, key="backoff"):
        p = self.tmp / "logs" / "collector.jsonl"
        if not p.exists():
            return []
        return [x for x in map(json.loads, p.read_text(encoding="utf-8").splitlines()) if key in x]

    def step(self, dt):
        """The next round dt seconds later -> its record."""
        self.clock.t += dt
        return self.c.round()

    def statuses(self):
        """The servers asked for status since the last call (and forget the calls)."""
        return self.calls("status")

    def test_too_many_open_files_holds_the_extra_reads_for_60_s_the_looks_and_the_period_stay(self):
        rec = self.c.round()
        self.assertEqual((rec["poll_s"], self.statuses()), (1, ["wow_owenzb", "wow_owenzc"]))
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        rec = self.step(1)
        t_err = self.clock.t
        self.assertEqual((rec["poll_s"], self.c.poll_s, self.c.deadline_s, rec["deadline_s"]), (1, 1, 2.0, 2.0),
                         "the period and the deadline as configured (review item 2)")
        self.assertTrue(snapshot.is_stale(rec, now=rec["ts"] + 3.1), "a record as old as always (3 s), not 7.5")
        (start,) = self.lines()
        self.assertEqual({k: start[k] for k in ("backoff", "why", "poll_s", "extra_s", "slowed", "combat",
                                                "configured_s", "member", "call")},
                         {"backoff": "start", "why": "open_files", "poll_s": 1, "extra_s": 3,
                          "slowed": ["status", "wide", "quest", "bags"], "combat": False, "configured_s": 1,
                          "member": "Owenheal", "call": "look"})
        self.assertIn("Too many open files", start["error"])
        self.assertNotIn("late", start)
        started = self.clock.t
        self.c.wait_next(started)                         # the next round a period (1 s) later, as always
        self.assertAlmostEqual(self.clock.t - started, 1.0)
        self.world["fail"].clear()
        self.calls("look")
        self.statuses()                                   # the error round's (planned before it)
        got = []
        while self.clock.t + 1 - t_err < runner.BACKOFF_CLEAR_S:
            rec = self.step(1)
            got.append((self.statuses(), self.calls("look"), rec["status_s"]))
        self.assertEqual({tuple(lk) for _, lk, _ in got}, {("wow_owenzb", "wow_owenzc")}, "both looks every round")
        self.assertEqual([bool(s) for s, _, _ in got][:6], [False, True, False, False, True, False],
                         "status in one round of three: 3 s apart (the first one 3 s after the error round's)")
        self.assertEqual(sum(1 for s, _, _ in got if s), len(got) // 3)
        self.assertEqual({st for _, _, st in got}, {3}, "the record says how often status comes now")
        self.assertEqual(len(self.lines()), 1, "no line while it stays")
        rec = self.step(1)                               # 60 s after the last one
        self.assertEqual((rec["backoff"], self.c.backoff, rec["status_s"]), (None, None, 1))
        end = self.lines()[1]
        self.assertEqual((end["backoff"], end["after_s"], end["poll_s"], end["error_rounds"], end["held_rounds"]),
                         ("end", 60.0, 1, 1, len(got) - len(got) // 3))
        self.statuses()
        self.step(1)
        self.assertEqual(self.statuses(), ["wow_owenzb", "wow_owenzc"], "status every round again")

    def test_the_loop_keeps_the_configured_period(self):
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        ts, orig = [], self.c.round

        def recorded():
            rec = orig()
            ts.append(rec["ts"])
            return rec
        self.c.round = recorded
        self.c.run(rounds=4, quiet=True)
        self.assertIsNotNone(self.c.backoff)
        self.assertEqual([round(b - a, 2) for a, b in zip(ts, ts[1:])], [1.0, 1.0, 1.0])

    def test_nothing_is_held_while_somebody_fights(self):
        """Review item 1: in a fight the guards' status reads (attackers nobody sees, auras, life) come as always."""
        self.c.round()
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        self.step(1)
        self.world["fail"].clear()
        self.statuses()
        fight = a_look()
        fight["self"]["combat"] = True
        self.world["look"]["wow_owenzb"] = fight          # Owentank fights from this round on
        rec = self.step(1)                                # this round was planned on the last record: held
        self.assertEqual((self.statuses(), rec["backoff"]["slowed"], rec["backoff"]["combat"]), ([], [], True))
        self.assertEqual(rec["status_s"], 1, "status as configured while somebody fights")
        for _ in range(4):
            self.step(1)
            self.assertEqual(self.statuses(), ["wow_owenzb", "wow_owenzc"], "every round while he fights")
        attacked = a_look([{"id": "17", "kind": "creature", "reaction": "hostile", "name": "Boar", "level": 20,
                            "alive": True, "pos": [1, 0, 0], "distance": 1.0, "target": {"id": "2137"}}])
        self.world["look"]["wow_owenzb"] = attacked       # nobody in combat by its own look, Owenheal attacked
        self.step(1)
        self.assertEqual(len(self.statuses()), 2)
        self.step(1)
        self.assertEqual(len(self.statuses()), 2, "attacked counts as fighting")
        del self.world["look"]["wow_owenzb"]              # over
        rec = self.step(1)
        self.assertEqual((rec["backoff"]["slowed"], rec["backoff"]["combat"]), (["status", "wide", "quest", "bags"],
                                                                              False))
        self.statuses()
        held = []
        for _ in range(6):
            self.step(1)
            held.append(not self.statuses())
        self.assertEqual(held.count(True), 4, "held again: one round of three")
        # an unread member is no fight: its own reads fail, that is what the backoff is for
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        self.step(1)
        self.assertFalse(self.c.combat)

    def test_each_new_error_restarts_the_60_s(self):
        self.world["fail"][("wow_owenzb", "status")] = runner.mcp.ToolError(
            "status: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)")
        self.c.round()                                   # status is due in the first round
        t0 = self.clock.t
        self.world["fail"].clear()
        self.step(30)
        self.world["fail"][("wow_owenzb", "look")] = runner.mcp.ToolError(OPEN_FILES)
        self.step(3)                                     # t0 + 33: the last error
        self.world["fail"].clear()
        self.step(56)                                    # t0 + 89: 56 s without one
        self.assertIsNotNone(self.c.backoff)
        self.step(4)                                     # t0 + 93: 60 s
        self.assertIsNone(self.c.backoff)
        self.assertEqual([(x["backoff"], x.get("after_s"), x.get("error_rounds")) for x in self.lines()],
                         [("start", None, None), ("end", 93.0, 2)])
        self.assertEqual(self.lines()[0]["call"], "status")
        self.assertEqual(self.clock.t - t0, 93)

    def test_a_502_backs_off_too_also_when_the_session_cannot_start(self):
        import urllib.error
        self.world["fail"][("wow_owenzb", "look")] = urllib.error.HTTPError("https://x", 502, "Bad Gateway", {}, None)
        self.c.round()
        self.assertEqual((self.lines()[0]["why"], self.lines()[0]["member"]), ("http_502", "Owentank"))
        self.assertIn("HTTP Error 502: Bad Gateway", self.lines()[0]["error"])
        self.c.backoff = None
        self.world["fail"].clear()

        def refused(server):
            raise urllib.error.HTTPError("https://x", 502, "Bad Gateway", {}, None)
        self.c.clients.clear()
        self.c.client_factory = refused
        self.step(1)
        self.assertIsNotNone(self.c.backoff)
        self.assertTrue(self.lines()[-1]["error"].startswith("connect: HTTPError: HTTP Error 502"))

    def test_a_late_read_that_comes_back_with_one_backs_off(self):
        """Review item 3: a read past the deadline that ends with a 502 / Too many open files; the next round drops
        its reply, its error still starts the backoff (and keeps one going)."""
        import threading
        gate = threading.Event()
        world = self.world

        class Slow(FakeClient):
            def call(self, tool, **args):
                if self.server == "wow_owenzc" and tool == "look" and world.get("slow"):
                    gate.wait(5)
                    raise runner.mcp.ToolError(OPEN_FILES)
                return super().call(tool, **args)
        self.c.client_factory = lambda server: Slow(world, server)
        self.c.clients.clear()
        self.c.deadline_min_s, self.c.deadline_rounds = 0.2, 0.0   # the deadline passes quickly (real time)
        world["slow"] = True
        rec = self.c.round()
        self.assertEqual((rec["waiting"].keys() >= {"Owenheal"}, self.c.backoff), (True, None), "late, not seen yet")
        world["slow"] = False
        gate.set()
        self.c.inflight["Owenheal"][0].result(timeout=5)
        self.step(1)
        self.assertIsNotNone(self.c.backoff)
        (start,) = self.lines()
        self.assertEqual((start["member"], start["call"], start["late"]), ("Owenheal", "look", True))
        # one going on: a late one moves its 60 s on as well
        t_late = self.clock.t + 50
        gate.clear()
        world["slow"] = True
        self.clock.t += 49
        self.c.round()
        world["slow"] = False
        gate.set()
        self.c.inflight["Owenheal"][0].result(timeout=5)
        self.step(1)                                      # t_late: the late error counted now
        self.step(59)
        self.assertIsNotNone(self.c.backoff, "59 s after the late one")
        self.step(1)
        self.assertIsNone(self.c.backoff)
        self.assertEqual(self.clock.t - t_late, 60)

    def test_the_configured_period_is_kept_also_a_slower_one(self):
        """Never slower or faster rounds than configured; with 5 s rounds nothing is held (3 s already passed), with
        2 s rounds every second one reads the extras (4 s apart)."""
        self.write_cfg(poll_s=5, status_s=1)
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        rec = self.c.round()
        self.assertEqual((rec["poll_s"], self.c.poll_s, self.lines()[0]["poll_s"], rec["deadline_s"]), (5, 5, 5, 7.5))
        self.world["fail"].clear()
        self.statuses()
        for _ in range(3):
            self.step(5)
            self.assertEqual(len(self.statuses()), 2, "5 s rounds: the extras every round")
        self.write_cfg(poll_s=2, status_s=1)              # the app changes poll_s during the backoff
        got = []
        for _ in range(4):
            rec = self.step(2)
            got.append(bool(self.statuses()))
        self.assertEqual((rec["poll_s"], got.count(True)), (2, 2))
        self.assertTrue(got[0] != got[1] and got[1] != got[2], got)

    def test_other_errors_do_not_back_off(self):
        for err in (runner.mcp.ToolError("look: server busy"), ConnectionError("reset"),
                    runner.mcp.ToolError("look: sidecar transport error (127.0.0.1:8889): connection refused"),
                    runner.mcp.McpError("wow_owenzc: no answer to tools/call"), TimeoutError("timed out")):
            self.world["fail"][("wow_owenzc", "look")] = err
            self.step(1)
            self.assertIsNone(self.c.backoff, err)
        self.assertEqual(self.lines(), [])
        self.assertEqual(self.c.backoff_hits({"Owenheal": {"look": {"_error": runner.timeout_text(2.0)},
                                                           "status": None, "bags": {"free": 1}}}), [])

    def test_the_round_calls_all_count(self):
        hits = self.c.backoff_hits({
            "Owentank": {"look": {"ok": 1}, "wide": {"_error": "look: x Too Many Open Files"}},
            "Owenheal": {"look": {"_error": "HTTPError: HTTP Error 502: Bad Gateway"}, "status": {"_error": "not read"},
                         "quest": {"_error": "look: (os error 24)"}, "bags": {"_error": "inventory: 502 Bad Gateway"}}})
        self.assertEqual([(w, n, k) for w, n, k, _ in hits],
                         [("open_files", "Owentank", "wide"), ("http_502", "Owenheal", "look"),
                          ("open_files", "Owenheal", "quest"), ("http_502", "Owenheal", "bags")])

    def test_every_record_publishes_the_backoff_while_it_lasts(self):
        """Supervisor msg_c559a8784f0f "统一一个退避状态": the record (data/snapshot.json, what everyone reads) carries it,
        the long move follows it; null before, after, and in every record without one."""
        on_disk = lambda: snapshot.read(self.c.snapshot_path)["backoff"]   # noqa: E731
        rec = self.c.round()
        self.assertIn("backoff", rec)
        self.assertIsNone(rec["backoff"])
        self.assertIsNone(on_disk(), "null in the file as well (the key is always there)")
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        rec = self.step(1)
        t1 = self.clock.t
        want = {"on": True, "since": t1, "why": "open_files", "poll_s": 1, "configured_s": 1, "pace_s": 3,
                "extra_s": 3, "slowed": ["status", "wide", "quest", "bags"], "combat": False, "clear_s": 60.0,
                "last": t1, "error_rounds": 1, "held_rounds": 0}
        self.assertEqual(rec["backoff"], want)
        self.assertEqual(on_disk(), want)
        self.assertEqual(rec["backoff"]["poll_s"], rec["poll_s"], "the period the record itself was written with")
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError("look: HTTP Error 502: Bad Gateway")
        rec = self.step(1)                                # a later error (another kind): keeps the first why
        self.assertEqual(rec["backoff"], dict(want, last=t1 + 1, error_rounds=2, held_rounds=1))
        self.world["fail"].clear()
        held = 1
        while self.clock.t + 1 - (t1 + 1) < runner.BACKOFF_CLEAR_S:
            rec = self.step(1)
            held += not rec["status_read"]
            self.assertEqual(rec["backoff"], dict(want, last=t1 + 1, error_rounds=2, held_rounds=held))
        rec = self.step(1)                               # 60 s after the last one: over
        self.assertEqual((rec["poll_s"], rec["backoff"], on_disk()), (1, None, None))

    def test_the_minute_summary_says_so(self):
        """Review item 7: rounds in the backoff this minute, how many read the looks only, for how long it is on."""
        def summaries():
            return [x["summary"] for x in self.lines("summary")]
        self.c.round()
        self.c.summary(force=True)
        self.assertNotIn("backoff", summaries()[-1], "a minute without one")
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        self.step(1)
        t_on = self.clock.t
        self.world["fail"].clear()
        for _ in range(9):
            self.step(1)
        self.c.summary(force=True)
        self.assertEqual(summaries()[-1]["backoff"], {"rounds": 9, "held_rounds": 6, "extra_s": 3, "since_s": 9.0},
                         "the error round itself was planned before it")
        self.clock.t = t_on + 59
        self.step(1)
        self.c.summary(force=True)
        self.assertEqual(summaries()[-1]["backoff"]["since_s"], None, "ended within the minute")
        self.assertEqual(summaries()[-1]["poll_s"], 1)
        self.step(1)
        self.c.summary(force=True)
        self.assertNotIn("backoff", summaries()[-1])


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
        self.world["inventory"] = {"wow_owenzb": {"slots_free": 12, "slots_total": 80, "items": [
                                       {"id": 1}, {"name": "Conjured Fresh Water", "count": 5, "id": 2288},
                                       {"name": "Linen Cloth", "count": 3, "id": 2589},
                                       {"name": "Conjured Fresh Water", "count": 2}]},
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
        """And the drinks counted (collector/drinks.py, 2026-12-08: the mage drinks and conjures from them), every stack
        of one name summed; no item list."""
        self.rounds(3)
        rec = self.c.round()
        self.assertEqual(rec["members"]["Owentank"]["bags"], {"free": 12, "total": 80, "level": "ok", "age_s": 4.0,
                                                              "drinks": {"Conjured Fresh Water": 7},
                                                              "drink_stacks": {"Conjured Fresh Water": {
                                                                  "id": 2288, "stacks": [5, 2]}}},
                         "each drink's item id (the first one given) and its stacks: the water hand-off (2026-12-08)")
        self.assertEqual(rec["members"]["Owenheal"]["bags"], {"free": 4, "total": 64, "level": "low", "age_s": 2.0,
                                                              "drinks": {}, "drink_stacks": {}},
                         "4 free slots or fewer: low (bags_low_free 4)")
        api = self.c.bags_state()
        self.assertEqual((api["every_s"], api["low_free"], api["members"]["Owenheal"]["level"]), (60, 4, "low"))
        self.assertEqual(api["members"]["Owentank"]["drinks"], {"Conjured Fresh Water": 7})
        self.assertNotIn("items", json.dumps(rec), "no item list kept")
        self.assertNotIn("Linen Cloth", json.dumps(rec), "only drinks are counted")

    def test_a_reply_without_an_item_list_knows_no_drinks(self):
        self.world["inventory"]["wow_owenzb"] = {"slots_free": 12, "slots_total": 80}
        self.rounds(3)
        bags = self.c.round()["members"]["Owentank"]["bags"]
        self.assertIsNone(bags["drinks"])
        self.assertIsNone(bags["drink_stacks"], "no item list: no ids either")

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


QUEST_MEMBERS = {"Owentank": {"server": "wow_owenzb", "id": "2136"}, "Owenlight": {"server": "wow_owenza", "id": "2135"},
                 "Owenheal": {"server": "wow_owenzc", "id": "2137"}, "Owenfrost": {"server": "wow_owenzd", "id": "2138"},
                 "Owenblade": {"server": "wow_owenze", "id": "2139"}}
NAMES = list(QUEST_MEMBERS)
BY_SERVER = {m["server"]: n for n, m in QUEST_MEMBERS.items()}
GIVER = "17379390999402396617"     # Lieutenant Farren Orinelle, Southshore (entry 2228; live atlas 2026-12-08)
DEATHGUARD = str((0xF130 << 48) | (2405 << 24) | 7)   # a Tarren Mill Deathguard (entry 2405): the 10:15 death


def a_giver(status="available", dist=20.0):
    return {"id": GIVER, "kind": "npc", "name": "Lieutenant Farren Orinelle", "level": 30, "reaction": "friendly",
            "alive": True, "pos": [-845.6, -580.2, 11.7], "distance": dist, "roles": ["questgiver"],
            "can": ["talk", "quest"], "quest_status": status}


def a_deathguard(dist=60.0):
    return {"id": DEATHGUARD, "kind": "npc", "name": "Tarren Mill Deathguard", "level": 55, "reaction": "hostile",
            "alive": True, "pos": [-40.2, -910.5, 55.6], "distance": dist, "can": ["attack"]}


class QuestLook(Base):
    """Supervisor 2026-12-08 ("今天交任务慢，一个大原因是找任务 NPC 太费时间"; then, after the 10:15 death to the Tarren
    Mill Deathguards, the hostile NPCs' early warning): every round the two members that waited the most rounds
    also look at the NPCs alone (QUEST_LOOK_ARGS, no reaction filter), so each member that does not fight gets one at
    least every third round, also right after others came back from a fight (under 5 s while three rounds take less);
    never the round's wide-look member, the bag reader is another one (in a party of five); the record stays as it was
    (the NPC-only look never reaches it), the NPCs go into the cache like the wide look's. (The every-round look
    asks for NPCs too since the hostile NPCs became mobs: EveryRoundNpcs below.)"""

    def setUp(self):
        super().setUp()
        self.c.close()
        self.world["npc"] = {}       # server -> the NPC-only look's reply (default: the quest giver, available)
        self.c = self.collector()    # quest_look_s: the default (2)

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

        def factory(server):
            world["made"].append(server)
            return Client(world, server)

        return runner.Collector(self.cfg, self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                client_factory=factory, clock=self.clock, sleep=lambda s: None, out=lambda s: None)

    def rounds(self, n, step=1.0):
        """n rounds, step s apart; -> [(members given the NPC-only look, the wide-look member)] per round, in member
        order (the reads run in parallel)."""
        got = []
        for _ in range(n):
            self.world["calls"] = []
            self.c.round()
            got.append(tuple([m for m in NAMES if any(BY_SERVER[s] == m and t == kind for s, t, _ in self.world["calls"])]
                             for kind in ("npc_look", "wide_look")))
            self.clock.t += step
        return got

    def npc_looks(self, n):
        return [npc for npc, _ in self.rounds(n)]

    def calls_of(self, name):
        return [t for s, t, _ in self.world["calls"] if BY_SERVER[s] == name]

    def test_two_a_round_the_longest_unlooked_first(self):
        got = self.rounds(31)
        self.assertEqual(got[0], ([], ["Owentank"]), "none before the first record (who fights is not known yet)")
        self.assertEqual(got[1], (["Owentank", "Owenheal"], ["Owenlight"]),
                         "never asked: in member order, two (QUEST_PER_ROUND), not the wide-look member")
        for k, (npc, wide) in enumerate(got[1:], 1):
            self.assertEqual(len(npc), 2, f"round {k}: two a round, no more")
            self.assertNotIn(wide[0], npc, f"round {k}: never the wide-look member")
        at = {n: [k for k, (npc, _) in enumerate(got) if n in npc] for n in NAMES}
        self.assertEqual({n: ks[0] for n, ks in at.items()},
                         {"Owentank": 1, "Owenheal": 1, "Owenlight": 2, "Owenfrost": 2, "Owenblade": 3},
                         "never asked first: everyone has had one by the third round")
        self.assertEqual({b - a for ks in at.values() for a, b in zip(ks, ks[1:])}, {2, 3},
                         "each member every second or third round")
        self.assertEqual(runner.QUEST_PER_ROUND, 2)

    def test_every_member_at_least_every_5_s_walking_and_through_slow_rounds(self):
        """The early warning: rounds a little over 1 s and slow ones (1.4 s + the 0.3 s gap: the next round 1.7 s
        later), the party walking 7 yd a round: no member goes 5 s without an NPC-only look."""
        steps = [1.03, 1.03, 1.7, 1.03, 1.7, 1.7, 1.03] * 9
        times = {n: [] for n in NAMES}
        at = {n: [] for n in NAMES}
        for k, step in enumerate(steps):
            for s in BY_SERVER:
                self.world["look"][s] = dict(a_look(), self=dict(a_look()["self"], pos=[-200.0 + 7 * k, -900.0, 50.0]))
            self.world["calls"] = []
            self.c.round()
            for n in NAMES:
                if "npc_look" in self.calls_of(n):
                    times[n].append(self.clock.t)
                    at[n].append(k)
            if step > 1.5:
                self.c.last_round_ms = 1400    # this round was slow: the next one sends its NPC-only looks anyway
            self.clock.t += step
        gaps = [b - a for ts in times.values() for a, b in zip(ts, ts[1:])]
        self.assertLessEqual(max(gaps), 5.0, f"the longest gap {max(gaps):.2f} s")
        self.assertLessEqual(max(b - a for ks in at.values() for a, b in zip(ks, ks[1:])), 3,
                             "at most three rounds, slow ones too (they make a member due a round early)")
        self.assertTrue(all(len(ts) >= 20 for ts in times.values()), {n: len(ts) for n, ts in times.items()})

    def test_not_again_before_quest_look_s_half_a_period_early_counts(self):
        self.c.close()
        self.c = self.collector(quest_look_s=10)
        self.assertEqual(self.npc_looks(13), [[], ["Owentank", "Owenheal"], ["Owenlight", "Owenfrost"], ["Owenblade"]]
                         + [[]] * 7 + [["Owentank", "Owenheal"], ["Owenlight", "Owenfrost"]],
                         "each member again 10 s later, not before")
        self.c.quest_tried = dict.fromkeys(NAMES, 1000.0)
        self.c.quest_round = dict.fromkeys(NAMES, 0)
        self.assertEqual(self.c.quest_due(1009.5), ["Owentank", "Owenlight"], "9.5 s of 10 (half a round early): due")
        self.assertEqual(self.c.quest_due(1009.4), [], "9.4 s: not yet")

    def test_the_wide_look_member_waits_a_round(self):
        self.rounds(1)
        self.c.quest_tried = dict.fromkeys(NAMES, 990.0)       # all due; the rounds of their last ones:
        self.c.quest_round = {"Owentank": -10, "Owenlight": -2, "Owenheal": -4, "Owenfrost": -5, "Owenblade": -3}
        self.c.wide_turn = 0                          # Owentank, the longest without one, looks wide this round
        ((npc, wide),) = self.rounds(1)
        self.assertEqual((npc, wide), (["Owenheal", "Owenfrost"], ["Owentank"]),
                         "the longest waits first (Owenfrost, Owenheal), but not the wide-look member")
        self.assertEqual(self.calls_of("Owentank")[-1], "wide_look")
        self.assertNotIn("npc_look", self.calls_of("Owentank"), "no fourth call for the wide-look member")
        self.assertEqual(self.npc_looks(1), [["Owentank", "Owenblade"]], "first the round after")

    def test_one_back_from_a_fight_does_not_push_the_others_past_3_rounds(self):
        """Follow-up review 2026-12-08: Owentank unread in rounds 4-6 and Owenheal in round 5 made Owenblade wait
        from round 5 to 10. That case and every pair of members unread in one round (rounds 4-10): each member read in
        every record gets an NPC-only look at least every third round."""
        cases = [{4: ("Owentank",), 5: ("Owentank", "Owenheal"), 6: ("Owentank",)}]
        cases += [{k: pair} for pair in itertools.combinations(NAMES, 2) for k in range(4, 11)]
        for case in cases:
            self.c.close()
            self.c = self.collector()
            self.clock.t = 1000.0
            at = {n: [] for n in NAMES}
            for k in range(20):
                self.world["fail"] = {(QUEST_MEMBERS[n]["server"], "look"): runner.mcp.ToolError("look: busy")
                                      for n in case.get(k, ())}
                self.world["calls"] = []
                self.c.round()
                for n in NAMES:
                    if "npc_look" in self.calls_of(n):
                        at[n].append(k)
                self.clock.t += 1
            unread = {n for ns in case.values() for n in ns}
            for n in set(NAMES) - unread:
                gaps = [b - a for a, b in zip(at[n], at[n][1:])]
                self.assertLessEqual(max(gaps), 3, f"{n} with {case}: rounds {at[n]}")

    def test_a_party_of_two_still_reads_its_bags(self):
        """Follow-up review 2026-12-08 (item 4): with two members the wide look and the NPC-only look take both every
        round; a bag read that is due goes first, that member's NPC-only look the round after."""
        self.c.close()
        two = {n: QUEST_MEMBERS[n] for n in ("Owentank", "Owenheal")}
        self.cfg.write_text(json.dumps({"poll_s": 1, "status_s": 2, "sightings_port": 8999, "bags_s": 60,
                                        "members": two}), encoding="utf-8")
        world = self.world
        world["inventory"] = {m["server"]: {"slots_free": 9, "slots_total": 64} for m in two.values()}
        self.c = runner.Collector(self.cfg, self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                  client_factory=lambda server: FakeClient(world, server), clock=self.clock,
                                  sleep=lambda s: None, out=lambda s: None)
        got = []
        for _ in range(6):
            world["calls"] = []
            self.c.round()
            mine = {n: [t if a != runner.QUEST_LOOK_ARGS else "npc_look" for s, t, a in world["calls"]
                        if BY_SERVER[s] == n] for n in two}
            self.assertTrue(all(len(v) <= 3 for v in mine.values()), mine)
            got.append(([n for n in two if "inventory" in mine[n]], [n for n in two if "npc_look" in mine[n]]))
            self.clock.t += 1
        self.assertEqual(got, [([], []), (["Owentank"], []), (["Owenheal"], []), ([], ["Owentank"]),
                               ([], ["Owenheal"]), ([], ["Owentank"])],
                         "the bag reads first (each once), then the NPC-only looks go on")

    def test_the_bag_reader_is_none_of_them(self):
        self.c.close()
        self.c = self.collector(bags_s=60)
        self.world["inventory"] = {s: {"slots_free": 9, "slots_total": 64} for s in BY_SERVER}
        for k in range(6):
            self.world["calls"] = []
            self.c.round()
            calls = {n: self.calls_of(n) for n in NAMES}
            self.assertFalse([n for n, ts in calls.items() if "inventory" in ts and ("npc_look" in ts or
                                                                                    "wide_look" in ts)],
                             f"round {k}: the bag reader does neither look: {calls}")
            self.assertTrue(all(len(ts) <= 3 for ts in calls.values()), calls)
            self.clock.t += 1
        self.assertEqual((self.c.stats["bags"], self.c.stats["quest"]), (5, 10),
                         "a bag read a round as before, two NPC-only looks a round")
        self.c.bags_tried = {n: self.clock.t for n in NAMES}
        self.c.bags_tried["Owentank"] = 0.0                    # only Owentank's bags are due ...
        self.c.quest_round["Owentank"] = -100                  # ... and it waited longest for an NPC-only look
        self.c.wide_turn = 1
        self.world["calls"] = []
        self.c.round()
        self.assertEqual(self.calls_of("Owentank")[-1], "npc_look",
                         "five members: the NPC-only look goes first, the bag read waits for a round it is free")

    def test_not_while_a_member_fights_or_is_unread(self):
        self.world["look"]["wow_owenzb"] = dict(a_look(), self=dict(a_look()["self"], combat=True))   # Owentank
        self.world["fail"][("wow_owenzd", "look")] = runner.mcp.ToolError("look: server busy")       # Owenfrost
        self.world["status"]["wow_owenzc"] = {"attacker_details": [{"id": "W", "name": "Wall Mob", "distance": 5.0}]}
        got = self.npc_looks(9)                                                                       # Owenheal
        self.assertEqual(sorted({n for npc in got for n in npc}), ["Owenblade", "Owenlight"],
                         "in combat, unread, attacked (not in combat yet): no NPC-only look")
        self.world["look"]["wow_owenzb"] = a_look()
        self.world["status"]["wow_owenzc"] = {"life": {"state": "alive"}}
        got = self.npc_looks(4)
        self.assertEqual(sorted({n for npc in got for n in npc} & {"Owentank", "Owenheal"}), ["Owenheal", "Owentank"],
                         "the fight is over in the last record: looked at again")
        self.assertNotIn("Owenfrost", {n for npc in got for n in npc})

    def test_the_npc_look_leaves_the_record_as_it_is_the_npcs_go_to_the_cache(self):
        """Written for the rule before 2026-12-08 ("the record and LOOK_ARGS unchanged"); since the hostile NPCs became
        mobs LOOK_ARGS asks for NPCs (pinned here and in EveryRoundNpcs), and the NPC-only look still never changes
        the record: the same records with it on or off, its hostile NPC, its quest giver and its boar in the cache
        only."""
        boar = {"id": "17", "kind": "creature", "reaction": "hostile", "name": "Boar", "level": 30, "alive": True,
                "pos": [1, 0, 0], "distance": 1.0, "target": {"id": "2137", "name": "Owenheal"}}
        for s in BY_SERVER:
            self.world["npc"][s] = a_look([a_giver(), a_deathguard(), boar])
            self.world["status"][s] = {"life": {"state": "alive"}, "map": 0, "zone": "Hillsbrad Foothills"}
        self.assertEqual(runner.QUEST_LOOK_ARGS, {"kinds": ["npc"], "limit": 40}, "no reaction filter: hostile NPCs too")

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

        on = records(2)
        self.assertEqual(self.c.stats["quest"], 8, "the NPC-only looks did happen")
        self.assertTrue(all(args == runner.LOOK_ARGS for _, t, args in self.world["calls"] if t == "look"))
        self.assertEqual(runner.LOOK_ARGS, {"kinds": ["creature", "player", "npc"], "reaction": ["hostile", "neutral",
                                                                                                 "friendly"],
                                            "alive": True, "limit": 40},
                         "the guards' look: creatures, players and (since 2026-12-08) NPCs, one call")
        dg = self.c.sightings.items[DEATHGUARD]
        self.assertEqual((dg["category"], dg["state"]["kind"], dg["state"]["reaction"], dg["state"]["level"],
                          dg["pos"], dg["map"], dg["zone"], dg["last_seen"]),
                         ("npc", "npc", "hostile", 55, [-40.2, -910.5, 55.6], 0, "Hillsbrad Foothills", 1004.0),
                         "a hostile NPC in the cache as the wide look puts it there, last seen this round")
        danger = self.c.sightings.query(cat="npc", alive=True, atlas="also")["items"]      # longmove danger_sightings
        self.assertIn(DEATHGUARD, [x["id"] for x in danger if x["state"].get("reaction") == "hostile"])
        self.assertEqual(on, records(0), "the record is the same with the NPC-only look on or off")
        self.assertEqual(on[-1]["mobs"], [], "the NPC-only look's units never reach the record's mobs")

    def test_each_members_marker_reaches_the_cache_and_the_atlas(self):
        self.world["npc"]["wow_owenzc"] = a_look([a_giver(status="completable")])
        self.rounds(4)
        hints = self.c.sightings.items[GIVER]["marker_hint"]
        self.assertEqual(hints, {"Owentank": {"marker": "available", "seen_t": 1003.0},
                                 "Owenlight": {"marker": "available", "seen_t": 1002.0},
                                 "Owenheal": {"marker": "completable", "seen_t": 1001.0},
                                 "Owenfrost": {"marker": "available", "seen_t": 1002.0},
                                 "Owenblade": {"marker": "available", "seen_t": 1003.0}})
        (rec,) = self.c.atlas.records()
        self.assertEqual(rec["marker_hint"], hints)
        (it,) = self.c.sightings.quest_givers(now=1004.0)["items"]
        self.assertEqual((it["name"], it["members"]),
                         ("Lieutenant Farren Orinelle", ["Owenblade", "Owenfrost", "Owenlight", "Owentank"]))

    def test_the_npc_look_comes_last_a_dropped_session_keeps_the_status(self):
        self.c.close()
        self.c = self.collector(status_s=1)
        self.rounds(1)
        self.world["fail"][("wow_owenzb", "npc_look")] = ConnectionError("reset")
        ((npc, _),) = self.rounds(1)
        self.assertIn("Owentank", npc)
        self.assertEqual(self.calls_of("Owentank"), ["look", "status", "npc_look"],
                         "after the look and the status the guards need")
        self.assertEqual((self.c.slow["Owentank"]["ok_t"], self.c.slow["Owentank"]["failed"]), (1001.0, False),
                         "its status of this round was read before the session dropped")
        self.assertEqual(self.c.stats["status_failed"], 0)
        del self.world["fail"][("wow_owenzb", "npc_look")]
        rec = self.c.round()
        self.assertIn("Owentank", rec["ok"])
        self.assertEqual(self.world["made"].count("wow_owenzb"), 2, "a new session the round after")

    def test_a_failed_npc_look_is_no_failed_member(self):
        self.world["fail"][("wow_owenzb", "npc_look")] = runner.mcp.ToolError("look: busy")
        self.rounds(1)
        rec = self.c.round()
        self.assertEqual(rec["ok"], NAMES, "the record does not care")
        self.assertEqual(self.c.quest_tried["Owentank"], 1001.0)
        self.c.quest_tried.update(Owenlight=1001.0, Owenfrost=1001.0, Owenblade=1001.0)   # as if all had one then
        self.c.quest_round.update(Owenlight=1, Owenfrost=1, Owenblade=1)
        self.clock.t += 1
        self.assertEqual(self.npc_looks(2), [[], ["Owentank", "Owenblade"]],
                         "tried again quest_look_s later (with Owenblade, next round's wide-look member), not at once")
        self.assertNotIn("Owentank", self.c.sightings.items[GIVER]["marker_hint"], "its failed look brought nothing")

    def test_off_with_0_without_the_cache_busy_and_after_a_slow_round(self):
        self.c.close()
        self.c = self.collector(quest_look_s=0)
        self.assertEqual(self.npc_looks(4), [[]] * 4, "quest_look_s 0: never")
        self.cfg.write_text(json.dumps({"poll_s": 1, "status_s": 2, "range_yd": 100, "sightings_port": 8999,
                                        "bags_s": 60, "quest_look_s": 2, "members": QUEST_MEMBERS}), encoding="utf-8")
        self.assertEqual(self.npc_looks(1), [["Owentank", "Owenlight"]], "turned on at run time")
        t = self.clock.t
        self.c.quest_tried = dict.fromkeys(NAMES)
        self.c.quest_round = {}
        self.assertEqual(self.c.quest_due(t, busy={"Owentank"}), ["Owenlight", "Owenheal"], "a read still running")
        self.assertEqual(self.c.quest_due(t, skip=("Owentank",)), ["Owenlight", "Owenheal"], "the wide-look member")
        self.c.last_round_ms = self.c.deadline_s * 1000 / 2 + 1
        self.assertEqual(self.c.quest_due(t), ["Owentank", "Owenlight"],
                         "after a round slower than half the deadline too (as the wide look; the bag read waits)")
        self.assertIsNone(self.c.bags_due(t))
        self.c.close()
        self.c = self.collector(sightings_port=0)
        self.assertEqual(self.npc_looks(4), [[]] * 4, "no cache (sightings_port 0): nobody would read it")

    def test_the_minute_summary_counts_it(self):
        self.rounds(4)
        self.c.stats["t0"] = time.time() - 100.0      # as if the minute were 100 s
        self.c.summary(force=True)
        line = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                if '"summary"' in x][-1]["summary"]
        self.assertEqual((line["quest_look"], line["quest_look_s"]), (6, 2))
        calls = line["look"] + line["status"] + line["wide_look"] + line["bags"] + line["quest_look"]
        self.assertAlmostEqual(line["calls_per_s"], calls / 100.0, places=2, msg="calls_per_s counts the NPC-only look")


class BackoffExtras(Base):
    """All the extra reads of five members (status, the wide look, the NPC-only look, bags) are held in the rounds
    between, the five looks never (review-mcp-keepalive-20261209 item 1, Supervisor msg_06198deb6b23)."""

    def setUp(self):
        super().setUp()
        self.c.close()
        self.world["npc"] = {}
        self.world["inventory"] = {m["server"]: {"slots_free": 9, "slots_total": 16} for m in QUEST_MEMBERS.values()}
        self.c = QuestLook.collector(self, status_s=1, bags_s=4)

    def kinds(self):
        """{call kind: servers} of the round just read; the calls forgotten."""
        out = {}
        for s, tool, _ in self.world["calls"]:
            out.setdefault(tool, set()).add(s)
        self.world["calls"] = []
        return out

    def test_held_rounds_read_the_five_looks_only(self):
        normal = []
        for _ in range(6):
            self.c.round()
            normal.append(self.kinds())
            self.clock.t += 1
        self.assertTrue(all(k.get("status") and k.get("wide_look") for k in normal), "every round as always")
        self.assertTrue(sum(1 for k in normal if k.get("npc_look")) >= 5 and any(k.get("inventory") for k in normal))
        self.world["fail"][("wow_owenzc", "look")] = runner.mcp.ToolError(OPEN_FILES)
        self.c.round()
        self.world["fail"].clear()
        self.kinds()
        got = []
        for _ in range(12):
            self.clock.t += 1
            self.c.round()
            got.append(self.kinds())
        five = set(BY_SERVER)
        self.assertTrue(all(k["look"] == five for k in got), "the five looks every round")
        held = [k for k in got if set(k) == {"look"}]
        extra = [k for k in got if set(k) != {"look"}]
        self.assertEqual((len(held), len(extra)), (8, 4))
        self.assertEqual([set(k) == {"look"} for k in got][:3], [True, True, False])
        self.assertTrue(all(k.get("status") == five and k.get("wide_look") for k in extra), extra)
        self.assertTrue(sum(1 for k in extra if k.get("npc_look")) >= 2 and any(k.get("inventory") for k in extra))
        wide = [BY_SERVER[next(iter(k["wide_look"]))] for k in extra]
        i0 = NAMES.index(wide[0])
        self.assertEqual(wide, [NAMES[(i0 + j) % len(NAMES)] for j in range(4)],
                         "the wide look goes to the next member at each extra-read round (a held round takes no turn)")


class EveryRoundNpcs(Base):
    """Supervisor 2026-12-08: "敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile 的". The
    every-round look asks for NPCs too (no second call: its filters are global, the party's friendly players must
    come, so friendly and neutral NPCs come along); the record keeps the hostile ones as mobs."""
    ADAMANT = "17379391026601548469"

    def setUp(self):
        super().setUp()
        self.c.close()
        self.write_cfg(poll_s=1, status_s=1, sightings_port=8999, quest_look_s=0)   # the cache on, no NPC-only look
        self.c = runner.Collector(self.cfg, self.tmp / "data" / "snapshot.json", self.tmp / "logs",
                                  client_factory=lambda server: FakeClient(self.world, server), clock=self.clock,
                                  sleep=lambda s: None, out=lambda s: None)

    def test_one_look_a_member_brings_the_npcs_the_record_keeps_the_hostile_ones(self):
        adamant = {"id": self.ADAMANT, "kind": "npc", "name": "Deathstalker Adamant", "level": 18, "reaction": "hostile",
                   "alive": True, "pos": [4, 0, 0], "distance": 4.0, "hp": {"pct": 95}, "roles": ["gossip"],
                   "target": {"id": "2137", "name": "Owenheal"}}
        inn = {"id": "901", "kind": "npc", "name": "Innkeeper", "level": 30, "reaction": "friendly", "alive": True,
               "pos": [2, 0, 0], "distance": 2.0, "roles": ["innkeeper"], "target": {"id": "2137", "name": "Owenheal"}}
        vendor = {"id": "902", "kind": "npc", "name": "Goblin Vendor", "level": 30, "reaction": "neutral", "alive": True,
                  "pos": [3, 0, 0], "distance": 3.0, "roles": ["vendor"], "target": {"id": "999", "name": "Someone"}}
        boar = {"id": "17", "kind": "creature", "reaction": "neutral", "name": "Boar", "pos": [6, 0, 0], "distance": 6.0}
        heal = {"id": "2137", "kind": "player", "name": "Owenheal", "reaction": "friendly", "pos": [5, 0, 0]}
        self.world["look"]["wow_owenzb"] = a_look([inn, vendor, adamant, heal, boar])
        self.world["status"]["wow_owenzc"] = {"attacker_details": [{"id": self.ADAMANT, "name": "Deathstalker Adamant",
                                                                     "level": 18, "pos": [4, 1, 0], "distance": 1.0}]}
        rec = self.c.round()
        looks = [(s, a) for s, t, a in self.world["calls"] if t == "look"]
        self.assertEqual(sorted(s for s, a in looks if a == runner.LOOK_ARGS), ["wow_owenzb", "wow_owenzc"],
                         "one every-round look a member")
        self.assertEqual([a for _, a in looks if a != runner.LOOK_ARGS], [runner.WIDE_LOOK_ARGS],
                         "no extra call: besides it only the round's wide look, as before")
        self.assertIn("npc", runner.LOOK_ARGS["kinds"])
        self.assertEqual(runner.LOOK_ARGS, {"kinds": ["creature", "player", "npc"],
                                            "reaction": ["hostile", "neutral", "friendly"], "alive": True, "limit": 40})
        self.assertEqual([(m["id"], m["kind"], m.get("roles")) for m in rec["mobs"]],
                         [(self.ADAMANT, "npc", ["gossip"]), ("17", "creature", None)],
                         "the hostile NPC and the creature; the friendly and the neutral NPC are no mobs")
        self.assertEqual(rec["mobs"][0]["attacking"], "Owenheal")
        self.assertEqual(rec["members"]["Owenheal"]["attackers"],
                         [{"id": self.ADAMANT, "name": "Deathstalker Adamant", "level": 18, "pos": [4, 0, 0],
                           "distance": 4.0, "seen": True}], "seen by the tank's look: a seen attacker, once")
        self.assertEqual(rec["members"]["Owenheal"]["seen_by"], ["Owentank"], "the party as before")
        cats = {k: v["category"] for k, v in self.c.sightings.items.items()}
        self.assertEqual(cats, {self.ADAMANT: "npc", "901": "npc", "902": "npc", "17": "mob_neutral"},
                         "every NPC of the every-round look reaches the cache, as its creatures do")

    def test_a_neutral_npc_on_a_member_in_combat_is_kept_10_s(self):
        """Review neutral 1 / 2 (approved by the Supervisor): a neutral NPC on Owenheal in combat is a mob; with no
        target (fleeing, stunned) it stays one NEUTRAL_KEEP_S after the last round it was on him, then goes; one
        facing Owenheal out of combat never is."""
        vendor = {"id": "902", "kind": "npc", "name": "Goblin Vendor", "level": 30, "reaction": "neutral",
                  "alive": True, "pos": [3, 0, 0], "distance": 3.0, "roles": ["vendor"],
                  "target": {"id": "2137", "name": "Owenheal"}}
        fighting = dict(a_look(), self=dict(a_look()["self"], combat=True))
        self.world["look"]["wow_owenzc"] = fighting
        self.world["look"]["wow_owenzb"] = a_look([vendor])
        ids = lambda rec: [m["id"] for m in rec["mobs"]]   # noqa: E731
        self.assertEqual(ids(self.c.round()), ["902"])
        self.world["look"]["wow_owenzb"] = a_look([{k: v for k, v in vendor.items() if k != "target"}])
        kept = []
        for _ in range(12):
            self.clock.t += 1
            kept.append(ids(self.c.round()) == ["902"])
        self.assertEqual(kept, [True] * 10 + [False] * 2, "kept 10 s after the last round on him")
        self.world["look"]["wow_owenzc"] = a_look()
        self.world["look"]["wow_owenzb"] = a_look([vendor])
        self.clock.t += 1
        self.assertEqual(ids(self.c.round()), [], "facing Owenheal out of combat (talking): no mob, not kept")
        self.clock.t += 1
        self.world["look"]["wow_owenzb"] = a_look([{k: v for k, v in vendor.items() if k != "target"}])
        self.assertEqual(ids(self.c.round()), [])

    def test_look_full_counts_the_looks_cut_at_40_and_their_npcs(self):
        """Review hostile-npc-mobs 2026-12-08 item 4: friendly NPCs share the 40 slots; the minute summary says how
        often a look came back full (per member) and the most NPCs that are no mobs in one of them."""
        def unit(k, kind, reaction):
            return {"id": str(5000 + k), "kind": kind, "name": f"U{k}", "reaction": reaction, "alive": True,
                    "pos": [k, 0, 0], "distance": float(k)}
        town = ([unit(k, "npc", "friendly") for k in range(25)] + [unit(25 + k, "npc", "neutral") for k in range(3)]
                + [unit(30 + k, "npc", "hostile") for k in range(2)] + [unit(40 + k, "creature", "neutral")
                                                                        for k in range(8)]
                + [unit(48, "creature", "friendly"), unit(49, "player", "friendly")])
        self.assertEqual(len(town), runner.LOOK_ARGS["limit"])
        self.world["look"]["wow_owenzb"] = a_look(town)
        self.world["look"]["wow_owenzc"] = a_look(town[:39])                 # one short of the limit: not full
        for _ in range(3):
            self.c.round()
            self.clock.t += 1
        self.world["fail"][("wow_owenzb", "look")] = runner.mcp.ToolError("look: busy")
        self.c.round()                                                       # a failed look counts nothing
        self.c.stats["t0"] = time.time() - 60.0
        self.c.summary(force=True)
        line = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                if '"summary"' in x][-1]["summary"]
        self.assertEqual((line["look_full"], line["look_full_npcs_max"]), ({"Owentank": 3}, 28),
                         "3 full looks of Owentank's; 28 friendly / neutral NPCs (the 2 hostile ones are mobs, the "
                         "friendly creature and the player are no NPCs)")
        self.assertEqual((self.c.stats["look_full"], self.c.stats["look_full_npcs_max"]), ({}, 0),
                         "a new minute starts from nothing")


if __name__ == "__main__":
    unittest.main()
