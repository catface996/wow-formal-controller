"""Regression tests for the infra review of 2026-12-04 (reviews/review-infra-20261204.md), collector side:
items 1 / 4 (deadline, the record's ts, a slow member), 9 / 13 (exclusive_with: the old teamfight files), 10 (parent
handle), 16 (a record from the future), 17 (a dropped session is closed). Fake clients and temp dirs only: no game,
no network, never the real collector/config.json. Run from the project root:
    python -m unittest discover -s collector/tests -t ."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from collector import mcp, runner, snapshot
from collector.tests.test_runner import MEMBERS, a_look

TANK, HEAL = "wow_owenzb", "wow_owenzc"


class World:
    """Fake servers: `hold` maps a server to an Event its look waits for; `slow` maps a server to seconds the
    fake clock jumps during its look (a slow reply without really waiting)."""

    def __init__(self, clock=None):
        self.calls, self.hold, self.slow, self.fail, self.closed, self.made = [], {}, {}, {}, [], []
        self.clock = clock

    def factory(self, server):
        self.made.append(server)
        world = self

        class C:
            def call(self, tool, **args):
                world.calls.append((server, tool))
                if tool == "look" and server in world.hold:
                    world.hold[server].wait(10)
                if tool == "look" and server in world.slow and world.clock is not None:
                    world.clock.t += world.slow[server]
                err = world.fail.get((server, tool))
                if err:
                    raise err
                return a_look() if tool == "look" else {"life": {"state": "alive"}}

            def close(self, timeout=None):
                world.closed.append((server, timeout))
        return C()

    def looks(self, server):
        return sum(1 for s, t in self.calls if s == server and t == "look")


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def collector(tmp, world, clock=time.time, deadline=0.3):
    cfg = Path(tmp) / "config.json"
    cfg.write_text(json.dumps({"poll_s": 1, "status_s": 2, "members": MEMBERS, "sightings_port": 0}), encoding="utf-8")
    c = runner.Collector(cfg, Path(tmp) / "snapshot.json", Path(tmp) / "logs", client_factory=world.factory,
                         clock=clock, sleep=lambda s: None, out=lambda s: None)
    c.deadline_min_s, c.deadline_rounds = deadline, 0.0
    return c


class Deadline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.world = World()
        self.c = collector(self.tmp, self.world)
        self.gate = threading.Event()

    def tearDown(self):
        self.gate.set()
        self.c.close()

    def test_default_deadline(self):
        c = collector(self.tmp, World(), deadline=runner.DEADLINE_MIN_S)
        c.deadline_rounds = runner.DEADLINE_ROUNDS
        self.assertEqual(c.deadline_s, 2.0)        # poll 1 s: max(1.5 x 1, 2)
        c.tun["poll_s"] = 4
        self.assertEqual(c.deadline_s, 6.0)        # max(1.5 x 4, 2)

    def test_a_slow_member_does_not_hold_the_round(self):
        self.world.hold[HEAL] = self.gate          # Owenheal's server hangs
        t0 = time.time()
        rec = self.c.round()
        took = time.time() - t0
        self.assertLess(took, 2.0)                 # the deadline (0.3 s), not the hung call
        self.assertEqual((rec["ok"], rec["failed"]), (["Owentank"], ["Owenheal"]))
        self.assertTrue(rec["members"]["Owenheal"]["error"].startswith("timeout"))
        self.assertIsNone(rec["members"]["Owenheal"]["attacked"])  # unknown, not "not attacked"
        self.assertIn("Owenheal", rec["waiting"])
        self.assertEqual(snapshot.read(self.c.snapshot_path)["seq"], rec["seq"])  # written with what came back

    def test_no_new_call_while_the_late_read_runs(self):
        self.world.hold[HEAL] = self.gate
        self.c.round()
        rec = self.c.round()                       # its first look still hangs
        self.assertEqual(self.world.looks(HEAL), 1)  # no second call to that server
        self.assertEqual(self.world.looks(TANK), 2)
        self.assertEqual(rec["failed"], ["Owenheal"])
        self.assertNotIn("Owenheal", rec["status_read"])
        self.gate.set()                            # the late reply comes in the background ...
        self.c.inflight["Owenheal"][0].result(timeout=5)
        rec = self.c.round()                       # ... and is dropped: this round reads it again
        self.assertEqual(self.world.looks(HEAL), 2)
        self.assertEqual(rec["failed"], [])
        self.assertEqual(rec["waiting"], {})

    def test_timeout_state_logged_once(self):
        self.world.hold[HEAL] = self.gate
        for _ in range(3):
            self.c.round()
        log = (Path(self.tmp) / "logs" / "collector.jsonl").read_text(encoding="utf-8")
        self.assertEqual(log.count('"member": "Owenheal", "state": "timeout'), 1)
        self.c.summary(force=True)
        summary = [json.loads(x) for x in (Path(self.tmp) / "logs" / "collector.jsonl").read_text(encoding="utf-8")
                   .splitlines() if '"summary"' in x][-1]["summary"]
        self.assertEqual((summary["timeouts"], summary["look_failed"]), (3, {"Owenheal": 3}))


class RecordTime(unittest.TestCase):
    """verify_py.py section 1 of the review: one member 6 s slow, the others' data 8.9 s old was still fresh."""

    def test_ts_is_the_round_start_so_old_data_goes_stale(self):
        clock = Clock(1000.0)
        world = World(clock)
        world.slow[HEAL] = 6.0
        c = collector(tempfile.mkdtemp(), world, clock=clock, deadline=10.0)
        try:
            rec = c.round()
        finally:
            c.close()
        self.assertEqual(rec["ts"], 1000.0)          # when the reads were sent, not when the record was written
        self.assertEqual(rec["written_ts"], 1006.0)
        self.assertEqual(rec["round_ms"], 6000)
        tank = rec["members"]["Owentank"]
        self.assertGreaterEqual(tank["read_ts"], rec["ts"])
        self.assertIsNotNone(rec["members"]["Owenheal"]["read_ts"])
        self.assertTrue(snapshot.is_stale(rec, rec["written_ts"] + 2.9))   # the tank's data is then 8.9 s old
        self.assertFalse(snapshot.is_stale(rec, rec["ts"] + 2.9))

    def test_status_age_counts_from_ts(self):
        clock = Clock(1000.0)
        world = World(clock)
        c = collector(tempfile.mkdtemp(), world, clock=clock, deadline=10.0)
        try:
            c.round()
            clock.t += 1.0
            rec = c.round()                          # status_s 2: not read this round
        finally:
            c.close()
        self.assertEqual(rec["status_read"], [])
        st = rec["members"]["Owentank"]
        self.assertEqual(rec["ts"] - st["status_age_s"], 1000.0)  # ts - status_age_s = when that status was read

    def test_a_record_from_the_future_is_stale(self):
        now = 5000.0
        self.assertTrue(snapshot.is_stale({"ts": now + 3600, "poll_s": 1}, now))   # the clock went back
        self.assertTrue(snapshot.is_stale({"ts": now + 1.5, "poll_s": 1}, now))
        self.assertFalse(snapshot.is_stale({"ts": now + 0.5, "poll_s": 1}, now))   # two clocks a little apart
        self.assertFalse(snapshot.is_stale({"ts": now - 2.9, "poll_s": 1}, now))
        self.assertTrue(snapshot.is_stale({"ts": now - 3.1, "poll_s": 1}, now))


class DroppedSession(unittest.TestCase):
    def test_a_dropped_client_is_closed_in_the_background(self):
        world = World()
        world.fail[(HEAL, "look")] = ConnectionError("reset")
        c = collector(tempfile.mkdtemp(), world, deadline=5.0)
        try:
            rec = c.round()
            for _ in range(100):
                if world.closed:
                    break
                time.sleep(0.01)
        finally:
            c.close()
        self.assertEqual(rec["failed"], ["Owenheal"])
        self.assertEqual(world.closed[0], (HEAL, mcp.CLOSE_TIMEOUT_S))  # short timeout, not the call's

    def test_discard_never_raises(self):
        class Bad:
            def close(self, timeout=None):
                raise OSError("gone")

        class Old:
            def __init__(self):
                self.closed = False

            def close(self):
                self.closed = True
        mcp.discard(Bad()).join(1)
        old = Old()
        mcp.discard(old).join(1)
        self.assertTrue(old.closed)
        self.assertIsNone(mcp.discard(object()))

    def test_timeouts(self):
        self.assertLessEqual(mcp.TIMEOUT_S, 3.0)
        self.assertGreaterEqual(mcp.TIMEOUT_S, 2.0)
        import inspect
        self.assertEqual(inspect.signature(mcp.Client.__init__).parameters["timeout"].default, mcp.TIMEOUT_S)


class Legacy(unittest.TestCase):
    """exclusive_with: the old teamfight pid files ("<pid> <utc> live") and the team lock ("<pid> <utc> <mode>")."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.dead = p.pid

    def files(self):
        live = os.getppid()
        (self.tmp / "heal_guard.pid").write_text(f"{live} 2026-12-04T00:00:00Z live", encoding="utf-8")
        (self.tmp / "tank_guard.pid").write_text(f"{self.dead} 2026-12-04T00:00:00Z live", encoding="utf-8")
        (self.tmp / ".lock").write_text(f"{live} 2026-12-04T00:00:00Z fight", encoding="utf-8")
        (self.tmp / "bad.pid").write_text("not a pid", encoding="utf-8")
        return [str(self.tmp / n) for n in ("heal_guard.pid", "tank_guard.pid", ".lock", "bad.pid", "missing.pid")]

    def test_others_running(self):
        found = runner.others_running(self.files())
        self.assertEqual([(Path(p).name, pid) for p, pid in found], [("heal_guard.pid", os.getppid()), (".lock", os.getppid())])
        self.assertEqual(runner.others_running([]), [])

    def test_collector_refuses_to_start(self):
        from collector import __main__ as cmain
        cfg = self.tmp / "config.json"
        cfg.write_text(json.dumps({"members": MEMBERS, "exclusive_with": self.files(), "sightings_port": 0}),
                       encoding="utf-8")
        logs = self.tmp / "logs"

        def no_game(server):
            raise AssertionError("must not call the game")
        made = partial(runner.Collector, snapshot_path=self.tmp / "snap.json", log_dir=logs, client_factory=no_game)
        with mock.patch.object(cmain, "Collector", made), \
                mock.patch.object(runner.Collector, "run", lambda self, **kw: 0), \
                mock.patch("sys.stderr"):
            self.assertEqual(cmain.main(["--config", str(cfg), "--rounds", "1"]), 3)
            self.assertFalse((logs / "collector.pid").exists())
            self.assertEqual(cmain.main(["--config", str(cfg), "--rounds", "1", "--allow-parallel"]), 0)


class ParentHandle(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process handles")
    def test_the_handle_decides_not_the_pid(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            w = runner.ParentWatch(p.pid, every_s=0)
            self.assertIsNotNone(w.handle)
            self.assertFalse(w.check())
            p.kill()
            p.wait()
            with mock.patch.object(runner, "pid_alive", lambda pid: True):  # as if the pid were reused
                self.assertTrue(w.check())
        finally:
            if p.poll() is None:
                p.kill()

    def test_injected_alive_still_used(self):
        w = runner.ParentWatch(4242, alive=lambda pid: False, every_s=0)
        self.assertIsNone(w.handle)
        self.assertTrue(w.check())


if __name__ == "__main__":
    unittest.main()
