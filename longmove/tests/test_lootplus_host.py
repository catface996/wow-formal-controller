"""The long move hosting loot+ (docs/design-loot-plus-20261209.md 2.2, 3.1 item 2, 3.3, 9): the walker's loot step
handed to loot+ (method 2, longmove_delegate), each refusal (the walker loots itself, loot_scan with
lootplus_refused), the walker's own loot_max_s + 5 s, its pause / stop / abort / start telling loot+ to stop, the
service's tick and exit order; with the switch off (or loot+ off) the long move's loot is event for event the same.
python -m unittest discover -s longmove/tests -t ."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from longmove import __main__ as service
from longmove.tests.test_engine import LONG, World, walker


class FakeLooter:
    def __init__(self, delegating=True, accept=True, why="held"):
        self.deleg, self.accept, self.why = delegating, accept, why
        self.calls, self.done = [], {}

    def delegating(self):
        self.calls.append(("delegating",))
        return self.deleg

    def start_run(self, reason, **k):
        self.calls.append(("start_run", reason, k))
        return {"accepted": self.accept, "why": None if self.accept else self.why, "run": 7 if self.accept else None}

    def run_done(self, run):
        return self.done.get(run)

    def stop(self, why, halt=False):
        self.calls.append(("stop", why, halt))
        return True

    def tick(self):
        self.calls.append(("tick",))


def corpse(n, pos, owner=None):
    return {"id": f"173793910050227{n:05d}", "kind": "creature", "name": f"Plains Creeper {n}", "alive": False,
            "reaction": "hostile", "pos": list(pos), "loot_owner": owner, "can": ["loot"], "looted": False}


def fight(wd, w, corpses, walk=10, looter=None):
    run(wd, w, walk, looter)
    wd.m["Owentank"]["attacked"], wd.travel = True, "released"
    step(wd, w, 3, looter)
    x, y, z = wd.m["Owentank"]["pos"]
    wd.corpses = [corpse(i, (x + dx, y + dy, z), owner) for i, (dx, dy, owner) in enumerate(corpses)]
    wd.m["Owentank"]["attacked"], wd.travel = False, "idle"


def run(wd, w, ticks, looter=None):
    """World.run, with the service's tick (walker, then loot+, each guarded: __main__.tick_both)."""
    for _ in range(ticks):
        service.tick_both(w, looter, wd.log)
        if w.phase != "moving":
            return
        wd.advance()


def step(wd, w, n=1, looter=None):
    for _ in range(n):
        wd.advance()
        service.tick_both(w, looter, wd.log)


def scenario(looter=None, real_looter_cfg=None):
    wd = World(LONG)
    w = walker(wd)
    lp = looter
    if real_looter_cfg is not None:
        from lootplus.runner import Looter
        root = Path(tempfile.mkdtemp(prefix="lootplus-host-"))
        (root / "cfg.json").write_text(json.dumps(real_looter_cfg), encoding="utf-8")
        lp = Looter(wd, w, cfg_path=root / "cfg.json", root=root, clock=lambda: wd.now, items={}, profiles={},
                    drops={})
    w.looter = lp
    assert w.start("0:1,2,3")["ok"]
    fight(wd, w, [(3, 0, "Owentank"), (0, 12, "Owenheal"), (0, -14, "Owenblade")], looter=lp)
    return wd, w, lp


class Off(unittest.TestCase):
    def test_switch_off_or_lootplus_off_is_event_for_event_the_same(self):
        """3.1 item 2 / 3.5: longmove_delegate off (or loot+ off): the walker's loot, its calls and every event are
        exactly what they are without loot+ at all; loot+ itself calls nothing and start_run is never called."""
        runs = []
        for lp in (None, FakeLooter(delegating=False), "off"):
            cfg = {"mode": "off", "longmove_delegate": True} if lp == "off" else None
            wd, w, looter = scenario(None if isinstance(lp, str) else lp, cfg)
            run(wd, w, 260, looter)
            self.assertEqual(w.phase, "arrived", (lp, w.why))
            runs.append((wd, looter))
        base = runs[0][0]
        self.assertEqual(len(base.loots), 3)
        for wd, looter in runs[1:]:
            self.assertEqual(wd.calls, base.calls)
            self.assertEqual(wd.events, base.events)
        self.assertFalse([c for c in runs[1][1].calls if c[0] == "start_run"])
        self.assertEqual([e["event"] for e in base.events if e["event"].startswith("loot")][:1], ["loot_scan"])


class Delegated(unittest.TestCase):
    def test_accepted_the_walker_waits_for_the_run_and_looks_at_nothing(self):
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        starts = [c for c in lp.calls if c[0] == "start_run"]
        self.assertEqual(starts, [("start_run", "longmove", {"loot_yd": 30.0, "enemy_yd": 20.0, "max_s": 30.0})])
        self.assertEqual(wd.sent("look"), [], "the walker looks at nothing itself")
        self.assertEqual(w.wait, ("loot", "loot+ 拾取中"))
        self.assertEqual([e.get("lootplus_run") for e in wd.events if e["event"] == "loot_scan"], [7])
        lp.done[7] = {"how": "done", "summary": "拾取 #7（长途移动，3 具，6.0 秒）：…"}
        run(wd, w, 200, lp)
        self.assertEqual(w.phase, "arrived", w.why)
        done = [e for e in wd.events if e["event"] == "loot_done"]
        self.assertEqual((done[0]["how"], done[0]["lootplus_run"], done[0]["summary"][:6]),
                         ("lootplus: done", 7, "拾取 #7（"))
        self.assertEqual(wd.loots, [])

    def test_each_refusal_the_walker_loots_itself(self):
        for why in ("off", "stale", "held", "yielding", "backoff", "main", "fighting", "retreat", "travel", "running"):
            lp = FakeLooter(accept=False, why=why)
            wd, w, _ = scenario(lp)
            run(wd, w, 260, lp)
            self.assertEqual(w.phase, "arrived", why)
            self.assertEqual(len(wd.loots), 3, why)
            scan = [e for e in wd.events if e["event"] == "loot_scan"]
            self.assertEqual(scan[0]["lootplus_refused"], why)

    def test_the_walker_waits_loot_max_s_plus_5_at_most(self):
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        t0 = None
        for _ in range(60):
            step(wd, w, 1, lp)
            if t0 is None and w.wait and w.wait[0] == "loot":
                t0 = wd.now
            if t0 is not None and not (w.wait and w.wait[0] == "loot"):
                break
        self.assertGreaterEqual(wd.now - t0, 35.0 - 1.0)
        self.assertLessEqual(wd.now - t0, 35.0 + 1.0)
        self.assertIn(("stop", "longmove wait over", False), lp.calls)
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "loot_done"], ["lootplus: wait_over"])

    def test_a_fight_while_it_waits_stops_lootplus_and_the_walker_halts_the_main_once(self):
        """3.1 item 2 / 9: the walker's pause branch judges a fight: loot+ is told to stop (A, it sends nothing); the
        walker's own halt of the main (travel not released / fight, the main not hit) is exactly one move_to."""
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        self.assertEqual(w.wait[0], "loot")
        n = len(wd.sent("move_to", "Owentank"))
        wd.m["Owenheal"]["attacked"] = True
        step(wd, w, 1, lp)
        self.assertEqual(w.wait[0], "fight")
        self.assertIn(("stop", "longmove pause: fight", False), lp.calls)
        self.assertEqual(len(wd.sent("move_to", "Owentank")) - n, 1, "the walker's halt, and only it")
        self.assertEqual(wd.sent("move_to", "Owenheal")[-1:], wd.sent("move_to", "Owenheal")[-1:])

    def test_stop_and_abort_while_it_waits_and_a_start(self):
        for how in ("stop", "abort"):
            lp = FakeLooter()
            wd, w, _ = scenario(lp)
            step(wd, w, 8, lp)
            if how == "stop":
                w.request_stop()
                step(wd, w, 1, lp)
            else:
                w.abort("test")
            self.assertEqual(w.phase, "stopped")
            self.assertIn(("stop", "longmove stop", False), lp.calls, how)
            self.assertIsNone(w.lp)
        lp = FakeLooter()
        wd = World(LONG)
        w = walker(wd)
        w.looter = lp
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertEqual(lp.calls, [("stop", "longmove start", False)], "a start tells loot+ first, no halt")


class Service(unittest.TestCase):
    def test_tick_both_guards_each(self):
        log = []
        w = mock.Mock()
        w.tick.side_effect = RuntimeError("walker boom")
        lp = mock.Mock()
        with mock.patch.object(service, "stop_or_abort") as soa:
            service.tick_both(w, lp, log.append)
        lp.tick.assert_called_once()
        soa.assert_called_once()
        lp.tick.side_effect = RuntimeError("loot boom")
        w.tick.side_effect = None
        service.tick_both(w, lp, log.append)
        self.assertIn("lootplus tick", log[-1]["error"])
        service.tick_both(w, None, log.append)

    def test_exit_order(self):
        """2.2: the walker's stop_or_abort, then loot+'s stop with halt (B), then flush_danger / flush_notify."""
        order = []
        w = mock.Mock()
        w.stop.side_effect = lambda why: order.append("walker.stop")
        w.flush_danger.side_effect = lambda: order.append("flush_danger")
        w.flush_notify.side_effect = lambda: order.append("flush_notify")
        lp = mock.Mock()
        lp.stop.side_effect = lambda why, halt=False: order.append(("looter.stop", why, halt))
        service.shutdown(w, lp, "退出")
        self.assertEqual(order, ["walker.stop", ("looter.stop", "exit", True), "flush_danger", "flush_notify"])
        lp.stop.side_effect = RuntimeError("best effort")
        order.clear()
        service.shutdown(w, lp, "退出")
        self.assertEqual(order[-2:], ["flush_danger", "flush_notify"])

    def test_make_looter_never_stops_the_service(self):
        log = []
        with mock.patch("lootplus.runner.Looter", side_effect=RuntimeError("bad")):
            self.assertIsNone(service.make_looter(object(), mock.Mock(), log.append))
        self.assertIn("lootplus", log[0]["error"])


if __name__ == "__main__":
    unittest.main()
