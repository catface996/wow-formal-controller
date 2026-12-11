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

    def test_a_refusal_s_own_loot_picks_by_loot_plus_rule_with_level_and_quality(self):
        """Supervisor msg_32f5906e5ee8 B (msg_499b7a04d9e2): loot+ declined (yielding): the walker's own loot picks as
        loot+ would (its config: a free for all on the continent, so Owentank's loot_owner is no owner; the most usable
        free slots within 15 yd, the main's free - 4): Owenblade (19), not Owentank (6, usable 2); the loot line says
        why, the corpse's level and the item's quality (loot+'s item cache, no call). loot+'s config on group loot:
        the owner as before. Not handed over at all (the switch off): exactly as before, the owner. (33eeb04: the
        owner, no why / level / quality.)"""
        from lootplus import config as lp_config
        bat = {"id": 6293, "name": "Dried Bat Blood", "count": 1}
        for method, deleg, who in (("free_for_all", True, "Owenblade"), ("group", True, "Owentank"),
                                   ("free_for_all", False, "Owentank")):
            lp = FakeLooter(delegating=deleg, accept=False, why="yielding")
            lp.cfg = dict(lp_config.DEFAULTS, loot_method={"continent": method, "instance": "master"})
            lp.items = {6293: {"id": 6293, "name": "Dried Bat Blood", "class": "trade_goods", "quality_id": 1}}
            wd = World(LONG)
            w = walker(wd)
            w.looter = lp
            assert w.start("0:1,2,3")["ok"]
            for n, f in {"Owentank": 6, "Owenlight": 3, "Owenheal": 3, "Owenfrost": 3, "Owenblade": 19}.items():
                wd.m[n]["bags"] = {"free": f, "total": 54, "age_s": 10}
            fight(wd, w, [(3, 0, "Owentank")], looter=lp)
            x, y, z = wd.m["Owentank"]["pos"]
            wd.m["Owenblade"]["pos"] = [x + 1.0, y + 1.0, z]
            wd.corpses[0]["level"] = 11
            wd.loot_answers[wd.corpses[0]["id"]] = {"gold": 3, "items": [dict(bat)], "remaining": [], "all_stored": True}
            run(wd, w, 60, lp)
            loot = [e for e in wd.events if e["event"] == "loot"]
            self.assertEqual([(e["who"], e["ok"]) for e in loot], [(who, True)], (method, deleg))
            self.assertEqual((loot[0]["level"], loot[0]["quality"]),
                             (11, [{"id": 6293, "name": "Dried Bat Blood", "quality": 1, "class": "trade_goods"}]))
            self.assertEqual(loot[0].get("why"), "选 Owenblade：空格 19 最多（15 码内）；Owentank 空格 6，可用 2"
                             if who == "Owenblade" else None, (method, deleg))

    def test_a_refusal_s_own_loot_counts_what_each_loot_took(self):
        """Review-small5-small6-followup-20261210 low 2 (as loot+'s running count and _room): loot+ declined; the main
        10 free (usable 6), everyone else 1: the scan gives him all three corpses (10, 8, 6 by its count); before each
        one the walker counts what this stage's loots gave him (one slot per item, against the scan's read): after 4
        and 3 items he has 3 (usable 0 < 2), so the third is not looted into his kept slots (bea88af: looted): skipped
        when nobody else has room, given to Owenblade when he has 2. A newer bag read (6 after the first loot) is not
        counted against: the scan's 10 less 4. Group loot, his own corpses (no why): looted at 3 free as before."""
        def items(n, k):
            return [{"id": 9000 + 10 * n + i, "name": f"thing {n}{i}", "count": 1} for i in range(k)]
        scan = "选 Owentank：空格 6，可用 2 最多（15 码内；读到 10 格，这次扫描已派他 2 具，每具按 2 格算）"
        kept = "Owentank 空格 3，可用 0 < 2，主力不拾（扫描时读到 10 格，这次已拾 7 件）"
        skip = ("Owentank", False, scan, f"Owentank 包满：{kept}；包满：没有空格够的人能捡")
        for blade, refresh, third in ((1, False, skip), (1, True, skip),
                                      (2, False, ("Owenblade", True,
                                                  f"Owentank 包满，换人：选 Owenblade：空格 2 最多（15 码内）；{kept}", None))):
            lp = FakeLooter(delegating=True, accept=False, why="yielding")
            wd = World(LONG)
            w = walker(wd)
            w.looter = lp
            assert w.start("0:1,2,3")["ok"]
            for n in wd.m:
                wd.m[n]["bags"] = {"free": 1, "total": 54, "age_s": 10}
            wd.m["Owentank"]["bags"]["free"] = 10
            wd.m["Owenblade"]["bags"]["free"] = blade
            fight(wd, w, [(3, 0, None), (4, 1, None), (5, -1, None)], looter=lp)
            x, y, z = wd.m["Owentank"]["pos"]
            wd.m["Owenblade"]["pos"] = [x + 3.0, y + 9.0, z]
            for i, k in enumerate((4, 3, 2)):
                wd.loot_answers[wd.corpses[i]["id"]] = {"gold": 1, "items": items(i, k), "remaining": [], "all_stored": True}
            for _ in range(80):
                run(wd, w, 1, lp)
                if refresh and len(wd.loots) == 1:
                    wd.m["Owentank"]["bags"] = {"free": 6, "total": 54, "age_s": 1}
            loot = [e for e in wd.events if e["event"] == "loot"]
            case = (blade, refresh)
            self.assertEqual([(e["who"], e["ok"]) for e in loot[:2]], [("Owentank", True)] * 2, case)
            self.assertEqual([(e["who"], e["ok"], e.get("why"), e.get("error")) for e in loot[2:]], [third], case)
            self.assertEqual([m for _, m, _ in wd.loots], ["Owentank", "Owentank"] + (["Owenblade"] if blade == 2 else []))
        from lootplus import config as lp_config
        lp = FakeLooter(delegating=True, accept=False, why="yielding")
        lp.cfg = dict(lp_config.DEFAULTS, loot_method={"continent": "group", "instance": "master"})
        wd = World(LONG)
        w = walker(wd)
        w.looter = lp
        assert w.start("0:1,2,3")["ok"]
        for n in wd.m:
            wd.m[n]["bags"] = {"free": 3 if n == "Owentank" else 1, "total": 54, "age_s": 10}
        fight(wd, w, [(3, 0, "Owentank"), (4, 1, "Owentank"), (5, -1, "Owentank")], looter=lp)
        run(wd, w, 80, lp)
        self.assertEqual([(e["who"], e["ok"], e.get("why")) for e in wd.events if e["event"] == "loot"],
                         [("Owentank", True, None)] * 3, "his own corpses: no count, as before")

    def test_without_loot_plus_rules_the_walker_starts_and_loots_as_before(self):
        """Review-small5-small6-followup-20261210 low 3: lootplus failing to import (bags / config / plan; here the
        package itself) leaves longmove.engine loadable (LP_RULES_ERROR); loot+ declines (yielding): the walker loots by
        its rule of before, the loot_owner of each corpse (as with loot+ not hosted at all, here with lootplus
        there), no why / level / quality; its first loot_scan line says loot+'s rules are unavailable, the next
        fight's does not. (bea88af: the engine does not import.)"""
        import importlib.util
        import sys
        from longmove import config as cfgmod
        from longmove import engine
        with mock.patch.dict(sys.modules, {"lootplus": None}):
            spec = importlib.util.spec_from_file_location("longmove.engine_without_lootplus", engine.__file__)
            eng = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(eng)
        self.assertEqual((eng.lp_bags, eng.lp_config, eng.lp_plan), (None, None, None))
        self.assertEqual(eng.LP_RULES_ERROR, "ModuleNotFoundError: import of lootplus halted; None in sys.modules")
        picks = []
        for lp in (FakeLooter(accept=False, why="yielding"), None):
            wd = World(LONG)
            w = eng.Walker(wd, dict(cfgmod.DEFAULTS)) if lp is not None else walker(wd)
            w.looter = lp
            assert w.start("0:1,2,3")["ok"]
            for n in wd.m:
                wd.m[n]["bags"] = {"free": 20, "total": 54, "age_s": 10}
            fight(wd, w, [(3, 0, "Owentank"), (0, 12, "Owenheal"), (0, -14, "Owenblade")], looter=lp)
            wd.corpses[0]["level"] = 11
            for _ in range(120):
                run(wd, w, 1, lp)
                if len(wd.loots) == 3 and w.lt is None:
                    break
            fight(wd, w, [(2, 1, "Owenlight")], walk=2, looter=lp)
            wd.corpses[0]["id"] = "17379391005022799999"           # another corpse (fight() numbers them from 0)
            run(wd, w, 60, lp)
            picks.append(sorted((m, c) for _, m, c in wd.loots))
            loot = [e for e in wd.events if e["event"] == "loot"]
            self.assertEqual(len(loot), 4, lp)
            scans = [e for e in wd.events if e["event"] == "loot_scan"]
            self.assertEqual(len(scans), 2, lp)
            if lp is not None:
                self.assertFalse(any("level" in e or "quality" in e or "why" in e for e in loot), loot)
                self.assertEqual([e["lootplus_refused"] for e in scans], ["yielding", "yielding"])
                self.assertEqual([e.get("lootplus_rules") for e in scans],
                                 [f"loot+ 的拾取规则读不到（{eng.LP_RULES_ERROR}），自己捡按原来的规则：归属的人，没有归属就最近的人",
                                  None])
        self.assertEqual(picks[0], picks[1], "the owners, as without loot+")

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
        heal = len(wd.sent("move_to", "Owenheal"))
        wd.m["Owenheal"]["attacked"] = True
        step(wd, w, 1, lp)
        self.assertEqual(w.wait[0], "fight")
        self.assertIn(("stop", "longmove pause: fight", False), lp.calls)
        self.assertEqual(len(wd.sent("move_to", "Owentank")) - n, 1, "the walker's halt, and only it")
        self.assertEqual(len(wd.sent("move_to", "Owenheal")), heal, "loot+'s looter is not stopped by the walker")

    def test_a_retreat_or_a_ride_while_it_waits_stops_lootplus_too(self):
        """3.1 item 2 (host review item 5, X9): the pause branch's other keys, retreat and transport, end the handed-
        over run as a fight does (A: stop without halt)."""
        for key in ("retreat", "transport"):
            lp = FakeLooter()
            wd, w, _ = scenario(lp)
            step(wd, w, 8, lp)
            self.assertEqual(w.wait[0], "loot", key)
            if key == "retreat":
                wd.retreat = True
            else:
                wd.m["Owenlight"]["transport"] = True
            step(wd, w, 1, lp)
            self.assertEqual(w.wait[0], key)
            self.assertIn(("stop", f"longmove pause: {key}", False), lp.calls, key)
            self.assertIsNone(w.lp, key)

    def test_a_data_gap_while_it_waits_keeps_the_fight_time_open(self):
        """_resumed (host review item 5, X3): the view breaks for a round while the walker waits for loot+ and comes
        back: the fight's pause time stays open (closed when the walk goes on), as inside the walker's own loot."""
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        self.assertEqual(w.wait[0], "loot")
        self.assertIsNotNone(w.pause_t0)
        wd.fresh = False
        step(wd, w, 3, lp)                  # small-11 C: the stale wait on the 3rd tick in a row
        self.assertEqual(w.wait[0], "stale")
        wd.fresh = True
        step(wd, w, 1, lp)
        self.assertEqual(w.wait[0], "loot")
        self.assertIsNotNone(w.pause_t0, "not closed by the end of the data gap")

    def test_refused_with_no_corpses_still_writes_loot_scan(self):
        """Host review item 5 (X8): loot+ refuses and the walker's own look finds nothing: one loot_scan with
        lootplus_refused all the same."""
        lp = FakeLooter(accept=False, why="backoff")
        wd = World(LONG)
        w = walker(wd)
        w.looter = lp
        self.assertTrue(w.start("0:1,2,3")["ok"])
        fight(wd, w, [], looter=lp)
        run(wd, w, 260, lp)
        scan = [e for e in wd.events if e["event"] == "loot_scan"]
        self.assertEqual([(e.get("lootplus_refused"), e.get("corpses")) for e in scan], [("backoff", [])])

    def test_lootplus_answers_that_are_not_dicts_never_stop_the_move(self):
        """Host review item 7: start_run / run_done answering something else than a dict: refused (the walker loots
        itself) / an error result; the move arrives."""
        class Odd(FakeLooter):
            def start_run(self, reason, **k):
                self.calls.append(("start_run", reason, k))
                return "yes" if self.accept else None
        lp = Odd(accept=False)
        wd, w, _ = scenario(lp)
        run(wd, w, 260, lp)
        self.assertEqual((w.phase, len(wd.loots)), ("arrived", 3), w.why)
        self.assertEqual([e["lootplus_refused"] for e in wd.events if e["event"] == "loot_scan"][:1],
                         ["error: NoneType answer"])
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        lp.done[7] = ["not", "a", "dict"]
        run(wd, w, 200, lp)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual([e["how"] for e in wd.events if e["event"] == "loot_done"], ["lootplus: error"])

    def test_the_corpses_lootplus_looted_count_as_looted(self):
        """Host review item 9: the move's state counts the corpses of the handed-over run (run_done's looted)."""
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        lp.done[7] = {"how": "done", "summary": "拾取 #7", "looted": ["c1", "c2"]}
        step(wd, w, 1, lp)
        self.assertEqual((w.looted, w.state()["looted"]), (2, 2))
        self.assertEqual([e.get("looted") for e in wd.events if e["event"] == "loot_done"], [2])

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
        """Supervisor msg_50a4f69a2f1f (host review item 3): loot+'s stop with halt (B) first, then the walker's
        stop_or_abort, then flush_danger / flush_notify."""
        order = []
        w = mock.Mock()
        w.stop.side_effect = lambda why: order.append("walker.stop")
        w.flush_danger.side_effect = lambda: order.append("flush_danger")
        w.flush_notify.side_effect = lambda: order.append("flush_notify")
        lp = mock.Mock()
        lp.stop.side_effect = lambda why, halt=False: order.append(("looter.stop", why, halt))
        service.shutdown(w, lp, "退出")
        self.assertEqual(order, [("looter.stop", "exit", True), "walker.stop", "flush_danger", "flush_notify"])
        lp.stop.side_effect = RuntimeError("best effort")
        order.clear()
        service.shutdown(w, lp, "退出")
        self.assertEqual(order, ["walker.stop", "flush_danger", "flush_notify"])

    def test_the_exit_during_a_handed_over_run_is_b_for_lootplus(self):
        """Host review item 3's scenario: longmove_delegate on, the walker waits for loot+'s run, the service exits:
        loot+ gets stop("exit", halt=True) before the walker's own stop (then "longmove stop", A, finds no run)."""
        lp = FakeLooter()
        wd, w, _ = scenario(lp)
        step(wd, w, 8, lp)
        self.assertEqual(w.wait[0], "loot")
        lp.done[7] = {"how": "exit", "summary": "拾取 #7", "looted": ["c9"]}   # what loot+'s exit stop leaves
        service.shutdown(w, lp, "长途移动程序退出（stop_file）")
        stops = [c for c in lp.calls if c[0] == "stop" and c[1] != "longmove start"]
        self.assertEqual(stops, [("stop", "exit", True), ("stop", "longmove stop", False)])
        self.assertEqual(w.phase, "stopped")
        self.assertEqual(w.looted, 1, "what it looted counts (host review item 9)")

    def test_main_s_finally_is_shutdown(self):
        """Host review item 5: main()'s exit goes through shutdown (so test_exit_order is main's order): a service with
        mocks for the game, the server and loot+, a stop file already there."""
        root = Path(tempfile.mkdtemp(prefix="longmove-main-"))
        (root / "logs").mkdir()
        (root / "logs" / "longmove.stop").write_text("", encoding="utf-8")
        walker_obj, looter_obj = mock.Mock(), mock.Mock()
        with mock.patch.object(service.config, "ROOT", root), \
                mock.patch.object(service, "Live", return_value=mock.Mock()), \
                mock.patch.object(service, "Walker", return_value=walker_obj), \
                mock.patch.object(service, "make_looter", return_value=looter_obj), \
                mock.patch.object(service, "running_pid", return_value=None), \
                mock.patch.object(service, "lock_holder", return_value=None), \
                mock.patch("longmove.http.make_server", return_value=mock.Mock(server_address=("127.0.0.1", 1))), \
                mock.patch("longmove.http.serve_in_thread"), \
                mock.patch.object(service, "shutdown") as sd:
            self.assertEqual(service.main(["serve", "--quiet", "--port", "1"]), 0)
        sd.assert_called_once()
        self.assertEqual(sd.call_args[0][:2], (walker_obj, looter_obj))
        self.assertIn("stop_file", sd.call_args[0][2])

    def test_make_looter_never_stops_the_service(self):
        log = []
        with mock.patch("lootplus.runner.Looter", side_effect=RuntimeError("bad")):
            self.assertIsNone(service.make_looter(object(), mock.Mock(), log.append))
        self.assertIn("lootplus", log[0]["error"])

    def test_without_lootplus_http_the_long_move_serves_and_api_loot_answers_503(self):
        """Host review item 7: longmove/http.py with lootplus/http.py not importable (a syntax error, an import of
        its own that fails): the long move's server runs as always, /api/loot* answer 503."""
        import importlib.util
        import sys
        import threading
        import urllib.error
        import urllib.request
        import lootplus
        from longmove import http as lm_http           # its own imports loaded first
        from longmove.tests.test_http import FakeWalker
        with mock.patch.dict(sys.modules, {"lootplus.http": None}), mock.patch.dict(lootplus.__dict__):
            lootplus.__dict__.pop("http", None)
            spec = importlib.util.spec_from_file_location("longmove.http_noloot", lm_http.__file__)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        self.assertIsNone(mod.loot_http)
        self.assertIn("Error", mod.LOOT_HTTP_ERROR)
        srv = mod.make_server(FakeWalker(), threading.Lock(), 0, looter=object())
        mod.serve_in_thread(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/api/longmove", timeout=3) as r:
                self.assertEqual(r.status, 200)
            for method, path in (("GET", "/api/loot"), ("POST", "/api/loot/run"), ("POST", "/api/loot/hold")):
                req = urllib.request.Request(base + path, method=method, data=b"{}" if method == "POST" else None,
                                             headers={"Content-Type": "application/json"})
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(req, timeout=3)
                self.assertEqual(cm.exception.code, 503, path)
        finally:
            srv.shutdown()
            srv.server_close()


class ConsoleExit(unittest.TestCase):
    """review-lootplus-code-followup-20261209 item 1 (Supervisor msg_bba252347100): the console's quit / stop all
    posts its stop with {"exit": true} (request_stop(exit=True)): the walker's next tick stops loot+ first as at the
    service's exit (looter.stop("exit", halt=True): B), then itself; the console then writes the stop file and the
    service's shutdown finds no run. A stop without the flag is as always (A for loot+)."""

    def test_the_console_s_exit_stop_is_lootplus_s_b_first_then_the_main(self):
        for exit_ in (True, False):
            lp = FakeLooter()
            wd, w, _ = scenario(lp)
            step(wd, w, 8, lp)
            self.assertEqual(w.wait[0], "loot")
            seen, real = [], lp.stop

            def stop(why, halt=False, real=real, seen=seen, wd=wd):
                seen.append((why, halt, len(wd.sent("move_to", "Owentank"))))
                return real(why, halt)
            lp.stop = stop
            n0 = len(wd.sent("move_to", "Owentank"))
            self.assertEqual(w.request_stop(exit=exit_)["phase"], "stopping")
            step(wd, w, 1, lp)                                   # the walker's tick
            service.shutdown(w, lp, "长途移动程序退出（stop_file）")   # the stop file
            first = [("exit", True, n0)] if exit_ else []
            self.assertEqual(seen, first + [("longmove stop", False, n0 + 1), ("exit", True, n0 + 1)], exit_)
            self.assertEqual(w.phase, "stopped")

    def test_an_exit_stop_while_the_walker_is_idle_stops_lootplus_s_own_run(self):
        """Stop all while no move runs (loot+ may run its own run: api / auto): the next tick stops loot+ as at the
        exit, once; a plain stop then does nothing to loot+."""
        lp = FakeLooter()
        wd = World(LONG)
        w = walker(wd)
        w.looter = lp
        self.assertEqual(w.request_stop()["phase"], "idle")
        step(wd, w, 1, lp)
        self.assertEqual([c for c in lp.calls if c[0] == "stop"], [])
        self.assertEqual(w.request_stop(exit=True)["phase"], "idle")
        step(wd, w, 3, lp)
        self.assertEqual([c for c in lp.calls if c[0] == "stop"], [("stop", "exit", True)])

    def test_the_console_s_order_with_a_real_looter(self):
        """The console's real order, request_stop(exit) -> one tick -> shutdown, with loot+ itself in its fake world
        (lootplus/tests/world.py): the handed-over run has sent Owenlight walking to a corpse 20 yd away; he is
        stopped once (call_now_once at his position, the stop line B, how exit, halted Owenlight), the main never by
        loot+. 一键停止全部 / 结束全部 (how stop_all / kill_all, Supervisor msg_b3ad6ef05219): the same stop, its line
        says so. A plain request_stop: loot+ ends A (how longmove), nobody stopped by it."""
        from lootplus.tests import world as lw
        for exit_ in ("exit", "stop_all", "kill_all", None):
            lwd, llive, lp = lw.make({"longmove_delegate": True, "auto": False})
            lwd.speed["Owenlight"] = 1.0
            lwd.corpse("c1", (0, 20, 0), can=("Owenlight",))
            lw.step(lwd, lp, 6)
            wd = World(LONG)
            w = walker(wd)
            w.looter, lp.walker = lp, w
            self.assertTrue(w.start("0:1,2,3")["ok"])
            fight(wd, w, [(3, 0, "Owentank")], looter=lp)
            for _ in range(12):
                wd.advance()
                lwd.advance()
                service.tick_both(w, lp, wd.log)
                if llive.calls:
                    break
            self.assertEqual((w.wait[0], [c[1:3] for c in llive.calls]), ("loot", [("Owenlight", "move_to")]), exit_)
            wd.advance()
            lwd.advance()
            if exit_:
                w.request_stop(exit=True, how=exit_)
            else:
                w.request_stop()
            service.tick_both(w, lp, wd.log)
            service.shutdown(w, lp, "长途移动程序退出（stop_file）")
            stops = lw.lines(lp, "stop")
            if exit_:
                self.assertEqual([c[1:3] for c in llive.now_calls], [("Owenlight", "move_to")], exit_)
                self.assertEqual(llive.once_limits[0] is not None, True, "call_now_once, the exit's 1 s")
                self.assertEqual([(s["how"], s["kind"], s.get("halted")) for s in stops],
                                 [(exit_, "B", ["Owenlight"])])
            else:
                self.assertEqual(llive.now_calls, [])
                self.assertEqual([(s["how"], s["kind"], s.get("halted")) for s in stops], [("longmove", "A", None)])
            self.assertEqual(w.phase, "stopped")
            self.assertEqual(len([c for c in llive.calls if c[1] == "Owentank"]), 0, "loot+ never moved the main")

    def test_a_start_right_after_an_idle_stop_all_does_that_stop_first_and_once(self):
        """review-lootplus-1b item 1: stop all while the walker is idle and loot+ runs its own run (api), a start
        before the walker's next tick: loot+'s run is stopped as at the exit (B, how stop_all, Owenlight stopped
        once), not ended A by the start; a plain stop later in that move stops nobody of loot+'s again."""
        from lootplus.tests import world as lw
        lwd, llive, lp = lw.make({"auto": False})
        lwd.speed["Owenlight"] = 1.0
        lwd.corpse("c1", (0, 20, 0), can=("Owenlight",))
        lw.step(lwd, lp, 6)
        wd = World(LONG)
        w = walker(wd)
        w.looter, lp.walker = lp, w
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])
        lw.step(lwd, lp, 2)
        self.assertEqual([c[1:3] for c in llive.calls], [("Owenlight", "move_to")])
        self.assertEqual(w.request_stop(exit=True, how="stop_all")["phase"], "idle")
        self.assertTrue(w.start("0:1,2,3")["ok"])                  # before the walker's next tick
        self.assertEqual(w.exit_req, None)
        self.assertEqual([c[1:3] for c in llive.now_calls], [("Owenlight", "move_to")])
        self.assertEqual([(s["how"], s["kind"], s.get("halted")) for s in lw.lines(lp, "stop")],
                         [("stop_all", "B", ["Owenlight"])])
        step(wd, w, 5, lp)
        self.assertEqual(w.request_stop()["phase"], "stopping")
        step(wd, w, 1, lp)
        self.assertEqual(w.phase, "stopped")
        self.assertEqual(len(llive.now_calls), 1, "the move's own stop: nothing of loot+'s again")
        self.assertEqual(len(lw.lines(lp, "stop")), 1)

    def test_a_start_after_an_idle_exit_stop_tells_lootplus_once(self):
        """The same with the fake looter: stop("stop_all", halt=True), then the start's "longmove start" (A, no run
        left); the move's plain stop later: no exit-like stop of loot+ again."""
        lp = FakeLooter()
        wd = World(LONG)
        w = walker(wd)
        w.looter = lp
        self.assertEqual(w.request_stop(exit=True, how="stop_all")["phase"], "idle")
        self.assertTrue(w.start("0:1,2,3")["ok"])
        step(wd, w, 5, lp)
        w.request_stop()
        step(wd, w, 1, lp)
        self.assertEqual(w.phase, "stopped")
        self.assertEqual([c for c in lp.calls if c[0] == "stop"],
                         [("stop", "stop_all", True), ("stop", "longmove start", False)])


class WalkerLoots(unittest.TestCase):
    """Supervisor msg_37f4bd51eda8 item 2: the walker notes each corpse it sends a loot for (id, time); loot+ leaves
    those of the last 10 s out of its plan (the 1a run 1 at 13:25:23.06 planned the corpse the walker had looted at
    13:25:22.23)."""

    def test_the_walker_s_loots_are_left_out_of_loot_plus_s_plan_for_10_s(self):
        """The real walker loots a fight's three corpses itself (loot+ not delegating); recent_loots gives them with
        their age by its own clock. loot+ (its fake world showing the same corpse ids and one more) plans only the
        other one within 10 s, the start line names the three; once 10 s have passed on the walker's clock it plans
        them. The walker keeps its loot times 60 s."""
        from lootplus.tests import world as lw
        wd, w, fake = scenario(FakeLooter(delegating=False))
        for _ in range(200):
            if len(wd.loots) == 3:
                break
            run(wd, w, 1, fake)
        ids = sorted(cid for _, _, cid in wd.loots)
        self.assertEqual(len(ids), 3)
        ages = w.recent_loots(10.0)
        self.assertEqual(sorted(ages), ids)
        self.assertTrue(all(0.0 <= a <= 10.0 for a in ages.values()), ages)
        w.request_stop()
        step(wd, w, 1, fake)                                  # stopped: loot+ may run
        lwd, llive, lp = lw.make({"auto": False})
        lp.walker = w
        for i, cid in enumerate(ids + ["c9"]):
            lwd.corpse(cid, (2, 1 + 0.5 * i, 0), can=("Owenlight",))
        lw.step(lwd, lp, 6)
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])
        start = lw.lines(lp, "start")[-1]
        self.assertEqual(([t["corpse"] for t in start["tasks"]], start["longmove_looted"]), (["c9"], ids))
        lw.step(lwd, lp, 4)
        self.assertIsNone(lp.run)
        wd.now += 10.5                                        # the walker's clock
        self.assertEqual(w.recent_loots(10.0), {})
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])
        start = lw.lines(lp, "start")[-1]
        self.assertEqual((sorted(t["corpse"] for t in start["tasks"]), start.get("longmove_looted")), (ids, None))
        wd.now += 50.0
        w._loot_seen("x")
        self.assertEqual(list(w.loot_seen), ["x"], "kept 60 s")

    def test_a_loot_that_fails_is_noted_too(self):
        """review-lootplus-1b-postapproval item 5 (its mutant Y4): the walker's loot of one corpse answers an error;
        it is in recent_loots all the same (each loot sent, answered or not: the server may have looted it)."""
        wd, w, fake = scenario(FakeLooter(delegating=False))
        bad = sorted(c["id"] for c in wd.corpses)[1]
        wd.loot_answers[bad] = RuntimeError("loot: ERR something went wrong")
        for _ in range(200):
            if len([c for c in wd.calls if c[2] == "loot"]) == 3:
                break
            run(wd, w, 1, fake)
        sent = sorted(c[3]["target"] for c in wd.calls if c[2] == "loot")
        self.assertEqual(len(sent), 3)
        self.assertNotIn(bad, [cid for _, _, cid in wd.loots], "its loot failed")
        self.assertEqual(sorted(w.recent_loots(10.0)), sent)
        self.assertIn(bad, w.recent_loots(10.0))


if __name__ == "__main__":
    unittest.main()
