"""Offline tests of module 3 (decide/). Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from collector import mcp, snapshot
from common import config as common_config
from common.pipeline import Pipeline
from common.tests.test_common import member, record
from decide import runner, trees
from decide.context import Context
from decide.execute import GCD_HOLD_MAX_S, GCD_STUCK_S, GCD_STUCK_WINDOW_S, GCD_WAIT_S, Executor, classify
from decide.tree import Group, Rule, decide

NAMES = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


def guard_info(name="Owenheal", **over):
    """What module 2 writes for one guard, from a collector-shaped record."""
    rec = record(1, 1000.0, **over)
    return Pipeline(common_config.defaults()).process(rec, 1000.2)["outputs"][name]


class Engine(unittest.TestCase):
    def ctx(self):
        return Context(guard_info())

    def test_first_match_wins_and_only_one_action(self):
        seen = []

        def rule(name, ok, action):
            def when(c):
                seen.append(name)
                return ok
            return Rule(name, when, lambda c: action)

        tree = Group("T", rule("a", False, {"do": "a"}), rule("b", True, {"do": "b"}), rule("c", True, {"do": "c"}))
        res = decide(tree, self.ctx())
        self.assertEqual((res["action"], res["by"]), ({"do": "b"}, "T/b"))
        self.assertEqual(seen, ["a", "b"])  # c is never evaluated: one pass, one action

    def test_nested_groups(self):
        tree = Group("T", Group("defend", Rule("x", lambda c: False, lambda c: {"do": "x"})),
                     Group("attack", Rule("y", lambda c: True, lambda c: {"do": "y", "target": "m1"})))
        res = decide(tree, self.ctx())
        self.assertEqual((res["action"], res["by"]), ({"do": "y", "target": "m1"}, "T/attack/y"))

    def test_then_none_goes_on(self):
        tree = Group("T", Rule("maybe", lambda c: True, lambda c: None), Rule("next", lambda c: True, lambda c: {"do": "n"}))
        self.assertEqual(decide(tree, self.ctx())["by"], "T/next")

    def test_a_broken_rule_is_skipped(self):
        tree = Group("T", Rule("boom", lambda c: 1 / 0, lambda c: {"do": "x"}),
                     Rule("bad", lambda c: True, lambda c: ["cast", "move"]),  # two actions is not an action
                     Rule("ok", lambda c: True, lambda c: {"do": "ok"}))
        res = decide(tree, self.ctx())
        self.assertEqual(res["action"], {"do": "ok"})
        self.assertEqual([e["node"] for e in res["errors"]], ["T/boom", "T/bad"])

    def test_empty_tree_no_action(self):
        res = decide(Group("T"), self.ctx())
        self.assertEqual((res["action"], res["by"], res["errors"]), (None, None, []))

    def test_every_character_has_a_tree(self):
        self.assertEqual(list(trees.TREES), NAMES)


class ContextView(unittest.TestCase):
    def test_short_names(self):
        c = Context(guard_info(Owenheal=member("Owenheal", pos=(5, 5, 0), attackers=["m1"])))
        self.assertEqual(c.name, "Owenheal")
        self.assertEqual((c.my["state"], c.my["attacked"]), ("alive", True))
        self.assertEqual(c.me["attackers"][0]["id"], "m1")
        self.assertEqual(c.main["name"], "Owentank")
        self.assertEqual(set(c.members), set(NAMES))
        self.assertEqual(c.trail.nth(1)["pos"], [5, 5, 0])
        self.assertEqual(c.mobs, [])
        self.assertEqual(c.party["attacked"], ["Owenheal"])


class GuardLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.5]
        self.tree = Group("T", Rule("hit", lambda c: c.my["attacked"], lambda c: {"do": "attack", "target": c.me["attackers"][0]["id"]}))

    def guard(self, name="Owenheal", executor=None):
        return runner.Guard(name, self.tree, executor, in_path=self.tmp / f"{name}.json",
                            out_path=self.tmp / "out" / f"{name}.json", log_dir=self.tmp / "logs",
                            clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None)

    def put(self, info, name="Owenheal"):
        snapshot.write(info, self.tmp / f"{name}.json")

    def test_one_decision_per_round(self):
        g = self.guard()
        self.put(guard_info(Owenheal=member("Owenheal", attackers=["m7"])))
        rec = g.step(g.new_info())
        self.assertEqual((rec["action"], rec["by"], rec["state"]), ({"do": "attack", "target": "m7"}, "T/hit", "alive"))
        self.assertEqual(rec["latency_ms"], 500)  # collector read at 1000.0, decided at 1000.5
        self.assertEqual(snapshot.read(self.tmp / "out" / "Owenheal.json")["action"]["target"], "m7")
        self.assertIsNone(g.new_info())  # the same round is not decided twice
        self.assertIn('"attack"', runner.line(rec))

    def test_not_alive_only_watches(self):
        g = self.guard()
        self.put(guard_info(Owenheal=member("Owenheal", alive=False, attackers=["m7"])))
        rec = g.step(g.new_info())
        self.assertEqual((rec["action"], rec["by"], rec["state"]), (None, "observe", "dead"))
        self.put(guard_info(Owenheal=member("Owenheal", ok=False)))
        g._key = None
        g.last_src = None
        self.assertEqual(g.step(g.new_info())["by"], "observe")
        log = (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8")
        self.assertIn('"observe": "dead"', log)
        self.assertIn('"observe": "unreadable"', log)

    def test_stale_or_foreign_file_ignored(self):
        g = self.guard()
        self.put(guard_info())
        self.now[0] = 1010.0
        self.assertIsNone(g.step(g.new_info()))  # older than 3 s: the gate skips it (decide/gate.py stale)
        self.assertEqual(g.stats["stale"], 1)
        g2 = self.guard("Owenfrost")
        self.put(guard_info("Owenheal"), "Owenfrost")
        self.now[0] = 1000.5
        self.assertIsNone(g2.new_info())         # a file written for somebody else

    def test_blind_rounds_in_the_summary(self):
        """wow commander msg_0e06f5859ea9: 2026-12-14 02:42-02:49 the collector saw none of the five for 35-40 s a
        minute; each round's file was fresh (not "stale"), only every member unread. A round whose collected blind_s
        is over runner.BLIND_S counts in the minute summary's "blind" / "blind_max_s"; the decision is unchanged."""
        g = self.guard()
        for b in (0.0, 1.5, 3.0, 4.2, 9.8, None):
            info = guard_info()
            info["collected"]["blind_s"] = b
            self.put(info)
            g._key = None
            g.last_src = None
            self.assertIsNotNone(g.step(g.new_info()))
        self.assertEqual((g.stats["blind"], g.stats["blind_max_s"]), (2, 9.8), "over 3 s only: 4.2 and 9.8")
        g.summary(force=True)
        s = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()
             if '"summary"' in x][-1]["summary"]
        self.assertEqual((s["blind"], s["blind_max_s"]), (2, 9.8))
        g2 = self.guard("Owenfrost")
        self.put(guard_info("Owenfrost"), "Owenfrost")
        g2.step(g2.new_info())
        g2.summary(force=True)
        s2 = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenfrost.jsonl").read_text(encoding="utf-8").splitlines()
              if '"summary"' in x][-1]["summary"]
        self.assertNotIn("blind", s2, "no blind round: no key")

    def test_run(self):
        g = self.guard()
        self.put(guard_info())
        g.run(rounds=1, quiet=True)
        log = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(log[0]["started"])
        self.assertTrue(any("summary" in x for x in log))
        self.assertTrue(log[-1]["stopped"])

    def test_parent_gone_ends_the_loop(self):
        from collector.runner import ParentWatch
        g = self.guard()
        g.parent = ParentWatch(4242, alive=lambda pid: False, every_s=0)
        g.run(rounds=0, quiet=True)  # no new round and no stop file: only the parent ends it
        log = [json.loads(x) for x in (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(log[0]["parent_pid"], 4242)
        self.assertEqual([x["exit"] for x in log if "exit" in x], ["parent_gone"])
        self.assertTrue(log[-1]["stopped"])

    def test_the_guard_executes_its_one_action(self):
        game = FakeGame()
        g = self.guard(executor=Executor("wow_owenzc", client_factory=game.client, clock=lambda: self.now[0]))
        self.put(guard_info(Owenheal=member("Owenheal", attackers=["m7"])))
        rec = g.step(g.new_info())
        self.assertEqual(game.acts(), [("attack", {"target": "m7"})])  # exactly one call to act
        self.assertEqual((rec["result"]["ok"], rec["result"]["tool"]), (True, "attack"))
        self.assertEqual(snapshot.read(self.tmp / "out" / "Owenheal.json")["result"]["ok"], True)
        self.assertIn("-> ok", runner.line(rec))
        log = (self.tmp / "logs" / "decide_Owenheal.jsonl").read_text(encoding="utf-8")
        self.assertIn('"result"', log)

    def test_a_dead_character_sends_nothing(self):
        game = FakeGame()
        g = self.guard(executor=Executor("wow_owenzc", client_factory=game.client, clock=lambda: self.now[0]))
        self.put(guard_info(Owenheal=member("Owenheal", alive=False, attackers=["m7"])))
        rec = g.step(g.new_info())
        self.assertEqual((rec["action"], rec["result"], game.calls), (None, None, []))

    def test_rules_see_spell_readiness(self):
        game = FakeGame()
        ex = Executor("wow_owenzc", client_factory=game.client, clock=lambda: self.now[0])
        self.tree = Group("T", Rule("heal", lambda c: c.ready("Heal"), lambda c: {"do": "cast", "spell": "Heal", "target": "2136"}))
        g = self.guard(executor=ex)
        self.put(guard_info())
        self.assertEqual(g.step(g.new_info())["result"]["args"], {"spell": 2054, "target": "2136"})
        ex.unavailable["Heal"] = self.now[0] + 5
        self.put(guard_info())
        g._key = g.last_src = None
        self.assertIsNone(g.step(g.new_info())["action"])  # the tree saw Heal is not ready: no action


BOOK = {"spells": [
    {"id": 2050, "name": "Lesser Heal", "rank": "Rank 1", "range": 40, "cooldown_ms": 0},
    {"id": 2052, "name": "Lesser Heal", "rank": "Rank 2", "range": 40, "cooldown_ms": 0},
    {"id": 2054, "name": "Heal", "rank": "Rank 1", "range": 40, "cooldown_ms": 0},
    {"id": 139, "name": "Renew", "rank": "Rank 1", "range": 40, "cooldown_ms": 0},
    {"id": 586, "name": "Fade", "rank": "Rank 1", "range": 0, "cooldown_ms": 30000},
    {"id": 10, "name": "Blizzard", "rank": "Rank 1", "range": 30, "cooldown_ms": 0},
]}


class FakeGame:
    """Answers like the WoW MCP server; `fail` maps a tool (or (tool, spell id)) to an error text. `lines`: what the
    next `events` call answers (then empty: the queue is consumed, like the server's)."""

    def __init__(self, book=BOOK):
        self.book, self.calls, self.fail, self.made, self.drop = book, [], {}, 0, 0
        self.lines = []
        self.stall = 0   # the next this many calls time out (TimeoutError: the answer came too late)
        self.plan = None  # path_plan answers (decide/trees/realspots.py path_check): a function (args) -> reply

    def client(self, server):
        self.made += 1
        game = self

        class C:
            def call(self, tool, **args):
                game.calls.append((tool, args))
                if game.drop:
                    game.drop -= 1
                    raise ConnectionError("reset")
                if game.stall:
                    game.stall -= 1
                    raise TimeoutError("timed out")
                if tool == "spellbook":
                    return game.book
                err = game.fail.get((tool, args.get("spell"))) or game.fail.get((tool, args.get("item"))) \
                    or game.fail.get(tool)
                if err:
                    raise mcp.ToolError(f"{tool}: {err}")
                if tool == "events":
                    out, game.lines = list(game.lines), []
                    return {"events": out}
                if tool == "path_plan" and game.plan is not None:
                    return game.plan(args)
                return f"OK queued {tool}"

            def close(self):
                pass
        return C()

    def acts(self):
        """The calls that act (not the spellbook or events reads)."""
        return [c for c in self.calls if c[0] not in ("spellbook", "events")]

    def reads(self):
        """How many events calls were made."""
        return sum(1 for c in self.calls if c[0] == "events")


class Execute(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame()
        self.ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0])
        self.assertEqual(self.ex.load_spellbook(), 5)

    def test_spellbook_highest_rank_and_ids(self):
        self.assertEqual(self.ex.spell("Lesser Heal")["id"], 2052)
        self.assertEqual(self.ex.spell(2054)["name"], "Heal")
        self.assertTrue(self.ex.ready("Heal"))
        self.assertFalse(self.ex.ready("Smite"))

    def test_empty_spellbook_retried_after_5_s(self):
        game = FakeGame(book={"spells": []})
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        self.assertEqual(ex.load_spellbook(), 0)
        self.assertEqual(ex.load_spellbook(), 0)
        self.assertEqual(len(game.calls), 1)  # not every round
        game.book = BOOK
        self.now[0] += 5
        self.assertEqual(ex.load_spellbook(), 5)

    def test_cast_by_name(self):
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136"})
        self.assertEqual((r["ok"], r["args"]), (True, {"spell": 2054, "target": "2136"}))
        self.ex.execute({"do": "cast", "spell": "Fade", "target": "2136"})
        self.assertEqual(self.game.acts()[-1], ("cast", {"spell": 586}))  # range 0: cast on itself, no target
        self.ex.execute({"do": "cast", "spell": "Blizzard", "target_pos": [1, 2, 3]})
        self.assertEqual(self.game.acts()[-1], ("cast", {"spell": 10, "target_pos": [1.0, 2.0, 3.0]}))

    def test_fallback_after_cooldown(self):
        self.game.fail[("cast", 586)] = "ERR spell not ready (on cooldown)"
        r = self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]})
        self.assertEqual((r["ok"], r["args"]), (True, {"spell": 139, "target": "2137"}))
        self.assertEqual([t["spell"] for t in r["tried"]], ["Fade", "Renew"])
        self.assertEqual(self.ex.unavailable["Fade"], 115.0)  # half of 30 s, at most 15 s
        self.assertFalse(self.ex.ready("Fade"))
        r = self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]})
        self.assertEqual(r["tried"][0], {"spell": "Fade", "skip": "not_ready", "for_s": 15.0})  # not pressed again
        self.assertEqual(sum(1 for c in self.game.acts() if c[1].get("spell") == 586), 1)

    def test_global_cooldown_stops_the_round(self):
        self.game.fail[("cast", 2054)] = "ERR spell not ready (on cooldown)"
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136",
                             "fallback": [{"spell": "Renew", "target": "2136"}]})
        self.assertEqual((r["ok"], r["tried"][-1]["why"], len(self.game.acts())), (False, "gcd", 1))
        self.assertEqual(self.ex.unavailable["Heal"], 100.0 + GCD_WAIT_S)

    def test_a_reply_naming_the_global_cooldown_is_the_gcd_whenever_it_comes(self):
        """2026-12-08 14:17:04: Owenlight's Divine Protection, then Lay on Hands, refused "ERR on the global cooldown
        (598 ms left)" 11 s after the guard's last accepted cast: both were locked 15 s as their own cooldowns and it
        died 5 s later. Fade has its own 30 s cooldown here; no cast was accepted for 60 s."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.game.fail[("cast", 586)] = "cast: ERR on the global cooldown (598 ms left)"
        r = self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]})
        self.assertEqual((r["ok"], [t["why"] for t in r["tried"]], len(self.game.acts())), (False, ["gcd"], 1),
                         "the round ends: the fallback would fail the same way")
        self.assertEqual(self.ex.unavailable["Fade"], 100.0 + GCD_WAIT_S, "free again next round, not 15 s")
        self.now[0] += 1.0
        del self.game.fail[("cast", 586)]
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Fade"})["ok"], "the next round it is cast")

    # ---- the global cooldown that does not run down (Supervisor 2026-12-08 msg_42073a05bf80) ----
    def gcd_rounds(self, lefts, dts):
        """Fade (with Renew as its fallback) refused "on the global cooldown (<left> ms left)" each round; dts: the
        seconds before each next round. -> the results."""
        out = []
        for k, left in enumerate(lefts):
            self.game.fail[("cast", 586)] = f"cast: ERR on the global cooldown ({left} ms left)"
            out.append(self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]}))
            if k < len(dts):
                self.now[0] += dts[k]
        return out

    def test_a_global_cooldown_that_does_not_run_down_tries_the_next_spell(self):
        """18:45:05-07 Owenheal's shield: 1426, 1429, 1428, 1423 ms left a round apart while it died."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        r1, r2 = self.gcd_rounds([1426, 1429], [1.5])
        self.assertEqual([t["why"] for t in r1["tried"]], ["gcd"], "the first time: wait as before")
        self.assertEqual((r2["ok"], [t.get("why") or "ok" for t in r2["tried"]]), (True, ["gcd_stuck", "ok"]))
        self.assertEqual(r2["args"], {"spell": 139, "target": "2137"}, "Renew this round")
        self.assertEqual(self.ex.unavailable["Fade"], self.now[0] + GCD_STUCK_S)
        self.ex.gcd_seen.clear()
        self.ex.unavailable.clear()
        self.now[0] += 10.0
        _r1, r2 = self.gcd_rounds([1429, 1423], [1.5])
        self.assertEqual([t.get("why", "ok") for t in r2["tried"]], ["gcd_stuck", "ok"], "6 ms less in 1.5 s: stuck too")

    def test_a_global_cooldown_that_runs_down_still_ends_the_round(self):
        self.ex.cast_ok_t = self.now[0] - 60.0
        _r1, r2 = self.gcd_rounds([1426, 200], [1.5])
        # 200 ms left: waited out and sent once more (GCD_RETRY_MS); refused again (this fake): the round ends
        self.assertEqual((r2["ok"], [t["why"] for t in r2["tried"]]), (False, ["gcd_retry", "gcd"]))

    def test_the_half_of_the_time_that_passed_is_the_line(self):
        """Review item 5: 1 s apart, 400 ms less is stuck (< 500), 600 ms less is a running GCD."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        _r, r2 = self.gcd_rounds([900, 500], [1.0])
        self.assertEqual([t.get("why", "ok") for t in r2["tried"]], ["gcd_stuck", "ok"])
        self.ex.gcd_seen.clear()
        self.ex.unavailable.clear()
        self.now[0] += 10.0
        _r, r2 = self.gcd_rounds([900, 300], [1.0])
        self.assertEqual([t["why"] for t in r2["tried"]], ["gcd"])

    def test_the_next_spell_refused_too_ends_the_round_and_the_lock_runs_out(self):
        """Review item 5: the fallback refused for the global cooldown as well: its first refusal, the round ends; once
        GCD_STUCK_S has run out the stuck spell is tried again (still stuck: the next spell again)."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.gcd_rounds([900], [1.0])
        self.game.fail[("cast", 139)] = "cast: ERR on the global cooldown (1300 ms left)"
        r2 = self.gcd_rounds([1429], [])[0]
        self.assertEqual((r2["ok"], [t["why"] for t in r2["tried"]]), (False, ["gcd_stuck", "gcd"]))
        self.assertEqual(len([c for c in self.game.acts() if c[0] == "cast"]), 3, "one call more than before")
        del self.game.fail[("cast", 139)]
        t2 = self.now[0]
        self.now[0] = t2 + 1.0
        self.assertFalse(self.ex.ready("Fade"), "Fade still off a round later (the lock is not shorter than 1 s)")
        self.now[0] = t2 + GCD_STUCK_S - 0.1
        self.assertFalse(self.ex.ready("Fade"), "Fade still off")
        self.now[0] = t2 + GCD_STUCK_S + 0.5                            # half a round after the lock ran out
        self.assertTrue(self.ex.ready("Fade"))
        r4 = self.gcd_rounds([1431], [])[0]
        self.assertEqual([t.get("why", "ok") for t in r4["tried"]], ["gcd_stuck", "ok"],
                         "the lock ran out inside the window: the next refusal is stuck again, Renew goes")

    def test_after_a_stuck_lock_a_running_gcd_is_not_stuck_again(self):
        """Follow-up review item 1 (a variant of 17:49): stuck at 1323 ms, the shield off 1.5 s, tried again 1.91 s
        later with 772 ms left (the GCD runs again): a GCD, not stuck, so it is free again half a second later."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.game.fail[("cast", 139)] = "cast: ERR on the global cooldown (1300 ms left)"   # no cast goes through
        self.gcd_rounds([1125, 1323], [1.2])
        self.assertEqual(self.ex.unavailable["Fade"], self.now[0] + GCD_STUCK_S, "the second refusal: stuck")
        t = self.now[0]
        self.now[0] = t + 1.91
        r = self.gcd_rounds([772], [])[0]
        self.assertEqual([x.get("why") or x.get("skip") for x in r["tried"]], ["gcd"])
        self.assertEqual(self.ex.unavailable["Fade"], self.now[0] + GCD_WAIT_S)

    def test_a_transport_error_between_forgets_the_last_refusal(self):
        """Review item 3: the server may have taken the cast whose call failed: a new global cooldown runs."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.gcd_rounds([900], [1.0])
        self.game.fail[("cast", 586)] = "transport: timeout"
        with mock.patch.object(self.ex, "_call", return_value=(False, "timeout", True)):
            self.ex.execute({"do": "cast", "spell": "Fade"})
        self.now[0] += 0.5
        r = self.gcd_rounds([1429], [])[0]
        self.assertEqual([t["why"] for t in r["tried"]], ["gcd"])

    def test_not_stuck_after_an_accepted_cast_a_long_gap_or_without_the_time_left(self):
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.gcd_rounds([900], [1.0])
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})["ok"])
        _r, r2 = self.gcd_rounds([1426, 1426], [1.5])
        self.assertEqual([t["why"] for t in _r["tried"]], ["gcd"], "a cast went through between: counted afresh")
        self.assertEqual([t.get("why", "ok") for t in r2["tried"]], ["gcd_stuck", "ok"], "then the second in a row")
        self.ex.gcd_seen.clear()
        self.now[0] += 10.0
        _r, r2 = self.gcd_rounds([1426, 1426], [GCD_STUCK_WINDOW_S + 0.5])
        self.assertEqual([t["why"] for t in r2["tried"]], ["gcd"], "too far apart")
        self.now[0] += 10.0
        self.game.fail[("cast", 586)] = "cast: ERR on the global cooldown"
        for _ in range(2):
            r = self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]})
            self.now[0] += 1.0
        self.assertEqual([t["why"] for t in r["tried"]], ["gcd"], "no time left in the reply: nothing to compare")

    # ---- nearly over: wait it out and send it again this round (wow commander 2026-12-12 msg_5daf3a17b6bb) ----
    def retry_ex(self):
        slept = []
        ex = Executor("x", client_factory=self.game.client, clock=lambda: self.now[0],
                      sleep=lambda s: (slept.append(round(s, 3)), self.now.__setitem__(0, self.now[0] + s)))
        ex.load_spellbook()
        ex.cast_ok_t = self.now[0] - 60.0
        return ex, slept

    def test_a_gcd_nearly_over_is_waited_out_and_cast_again(self):
        ex, slept = self.retry_ex()
        answers = ["cast: ERR on the global cooldown (61 ms left)"]
        real = self.game.client("x")

        class Once:
            def call(self, tool, **a):
                if tool == "cast" and answers:
                    self_calls.append(tool)
                    raise mcp.ToolError(answers.pop(0))
                return real.call(tool, **a)

            def close(self):
                pass
        self_calls = []
        ex.client_factory = lambda server: Once()
        ex.client = None
        t0 = self.now[0]
        r = ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})
        self.assertTrue(r["ok"])
        self.assertEqual([t.get("why", "ok") for t in r["tried"]], ["gcd_retry", "ok"])
        self.assertEqual(r["tried"][0]["left_ms"], 61)
        self.assertEqual(slept, [0.091])
        self.assertAlmostEqual(ex.cast_at["Renew"], t0 + 0.091)
        self.assertLessEqual(ex.gcd_hold_until, t0, "no hold: it went through")

    def test_one_retry_a_round_then_as_before(self):
        ex, slept = self.retry_ex()
        self.game.fail[("cast", 139)] = "cast: ERR on the global cooldown (150 ms left)"
        n = sum(1 for c in self.game.calls if c[0] == "cast")
        r = ex.execute({"do": "cast", "spell": "Renew", "target": "2137",
                        "fallback": [{"spell": "Renew", "target": "2136"}]})
        self.assertFalse(r["ok"])
        self.assertEqual([t.get("why") for t in r["tried"]], ["gcd_retry", "gcd"])
        self.assertEqual(sum(1 for c in self.game.calls if c[0] == "cast") - n, 2, "the first and one retry")
        self.assertEqual(slept, [0.18])
        self.assertGreater(ex.gcd_hold_until, self.now[0], "the second refusal holds as before")

    def test_more_time_left_is_not_retried(self):
        ex, slept = self.retry_ex()
        self.game.fail[("cast", 139)] = "cast: ERR on the global cooldown (201 ms left)"
        r = ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})
        self.assertEqual(([t.get("why") for t in r["tried"]], slept), (["gcd"], []))
        self.game.fail[("cast", 139)] = "cast: ERR on the global cooldown"
        self.now[0] += 5.0
        ex.gcd_hold_until = 0.0
        r = ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})
        self.assertEqual(([t.get("why") for t in r["tried"]], slept), (["gcd"], []), "no time in the reply")

    # ---- the reported global cooldown holds every spell (Supervisor 2026-12-08 msg_3802a0a2cb2e) ----
    def test_a_reported_gcd_holds_every_spell_that_long_then_it_goes(self):
        """21:21:58 Owenheal: "global cooldown (1114 ms left)": no spell of this guard is sent for 1.114 s (Renew is
        skipped without a call), then it is cast."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.game.fail[("cast", 586)] = "cast: ERR on the global cooldown (1114 ms left)"
        self.ex.execute({"do": "cast", "spell": "Fade"})
        calls = len(self.game.acts())
        self.now[0] += 1.0
        self.assertTrue(self.ex.ready("Renew"), "ready() is not the hold: the trees wait through shared.gcd")
        r = self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})
        self.assertEqual((r["ok"], r["tried"]), (False, [{"spell": "Renew", "skip": "not_ready", "for_s": 0.1, "hold": "gcd"}]))
        self.assertEqual(len(self.game.acts()), calls, "nothing sent meanwhile")
        self.now[0] += 0.2
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})["ok"])

    def test_the_hold_is_capped_and_needs_the_time_left(self):
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.game.fail[("cast", 586)] = "cast: ERR on the global cooldown (5000 ms left)"
        self.ex.execute({"do": "cast", "spell": "Fade"})
        self.assertEqual(self.ex.gcd_hold_until, self.now[0] + GCD_HOLD_MAX_S)
        self.now[0] += GCD_HOLD_MAX_S + 0.05
        self.assertLessEqual(self.ex.gcd_hold_until, self.now[0])
        self.game.fail[("cast", 586)] = "cast: ERR on the global cooldown"
        self.ex.execute({"do": "cast", "spell": "Fade"})
        self.assertLessEqual(self.ex.gcd_hold_until, self.now[0], "no time left in the reply: no hold")
        self.game.fail[("cast", 586)] = "ERR spell not ready (on cooldown)"
        self.now[0] += 1.0
        self.ex.cast_ok_t = self.now[0] - 0.5
        self.ex.execute({"do": "cast", "spell": "Fade"})
        self.assertLessEqual(self.ex.gcd_hold_until, self.now[0], "the old text read as the GCD: no hold either")
        from decide.trees import shared
        self.assertEqual(shared.REPORTED_GCD_MAX_S, GCD_HOLD_MAX_S, "the trees cap it like the executor")

    def test_at_one_round_a_second_a_sticky_reading_is_found_on_the_round_after_the_hold(self):
        """Review-gcd-hold item 1 (Supervisor msg_4588656a789f chose: wait the hold): 1426 ms left at t; t + 1 s still
        inside the hold (nothing sent); t + 2 s the same 1426: stuck, Renew goes in that round."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.gcd_rounds([1426], [1.0])
        calls = len(self.game.acts())
        r = self.ex.execute({"do": "cast", "spell": "Fade", "fallback": [{"spell": "Renew", "target": "2137"}]})
        self.assertEqual((r["ok"], len(self.game.acts())), (False, calls), "inside the hold: no call")
        self.now[0] += 1.0
        r = self.gcd_rounds([1426], [])[0]
        self.assertEqual([t.get("why", "ok") for t in r["tried"]], ["gcd_stuck", "ok"])

    def test_learn_common_turns_the_reported_time_into_the_trees_gcd(self):
        """Review-gcd-hold item 2: shared.gcd is true until the refusal's time ran out (so the cast rules hold the
        whole round, as in any global cooldown); capped; a stuck refusal or one without the time left does not."""
        import types
        from decide.trees import shared

        def learnt(err, why="gcd"):
            c = types.SimpleNamespace(memory={}, now=100.0, name="Owenheal", my={"id": "2137"})
            shared.learn_common(c, {"t": 100.0, "action": {"do": "cast", "spell": 3747},
                                    "result": {"ok": False, "tried": [{"spell": "Power Word: Shield", "ok": False,
                                                                       "why": why, "error": err}]}})
            return c.memory.get("gcd_until")
        self.assertAlmostEqual(learnt("cast: ERR on the global cooldown (1114 ms left)"), 101.114)
        self.assertEqual(learnt("cast: ERR on the global cooldown (5000 ms left)"), 100.0 + GCD_HOLD_MAX_S)
        self.assertIsNone(learnt("cast: ERR on the global cooldown (883 ms left)", why="gcd_stuck"))
        self.assertIsNone(learnt("cast: ERR on the global cooldown"))

    def test_a_stuck_refusal_sets_no_hold(self):
        """The reading does not run down: it is not trusted, the next spell goes this round."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        _r1, r2 = self.gcd_rounds([1426, 1429], [1.5])
        self.assertTrue(r2["ok"])
        self.assertLessEqual(self.ex.gcd_hold_until, self.now[0])

    def test_classify_the_server_texts_of_2026_12_08(self):
        """Review executor-gcd-text 1: the refusal texts in the 2026-12-08 logs; only a reply naming the global cooldown
        is the GCD, the newer real-cooldown text with its "ms left" stays a cooldown (Owentank's Bloodrage)."""
        cases = {"cast: ERR on the global cooldown (598 ms left)": ("gcd", None),
                 "cast: ERR on the global cooldown (1449 ms left)": ("gcd", None),
                 "cast: ERR spell not ready (on cooldown) (22 ms left)": ("cooldown", None),
                 "cast: ERR spell not ready (on cooldown)": ("cooldown", None),
                 "cast: ERR not enough power (mana/rage/energy)": ("power", None),
                 "cast: ERR no line of sight to target": ("target", "sight"),
                 "cast: ERR out of range": ("target", "range"),
                 "cast: ERR invalid target for that spell": ("target", "invalid"),
                 "cast: ERR target is already dead": ("target", "invalid"),
                 "use_item: {'error': \"you don't have that item in your bags\", 'ok': False}": ("other", None)}
        self.assertEqual({t: classify(t) for t in cases}, cases)

    def test_failure_kinds(self):
        self.game.fail[("cast", 2054)] = "ERR not enough power (mana)"
        self.game.fail[("cast", 2052)] = "ERR out of range"
        self.game.fail[("cast", 139)] = "ERR something odd"
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136",
                             "fallback": [{"spell": "Lesser Heal", "target": "2136"}, {"spell": "Renew", "target": "2136"}]})
        self.assertFalse(r["ok"])
        self.assertEqual([t["why"] for t in r["tried"]], ["power", "target", "other"])
        self.assertEqual(self.ex.unavailable, {"Heal": 103.0, "Renew": 102.0})  # range: the spell is fine

    # ---- every reply class with a fallback (Supervisor msg_01d4ec619ba4 batch 1 A1-A4, the 2026-12-11 texts) ----
    CASTING = ("{'casting': {'channel': False, 'left_ms': 1112, 'name': 'Frostbolt', 'spell_id': 837}, "
               "'code': 'spell_in_progress', 'error': 'already casting'}")
    BUSY = ("{'code': 'server_busy', 'error': 'server busy: the game server is at its connection limit and did not run "
            "this request'}")
    SCHOOL = "ERR that spell's school is locked out by an interrupt (5037 ms left)"

    def chain(self, err, fallback=None):
        """Heal on 2136 refused with err; its fallback (default Lesser Heal on 2136) -> (result, the spells sent)."""
        self.ex.cast_ok_t = self.now[0] - 60.0
        self.game.fail[("cast", 2054)] = err
        before = len(self.game.acts())
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136",
                             "fallback": fallback or [{"spell": "Lesser Heal", "target": "2136"}]})
        return r, [c[1]["spell"] for c in self.game.acts()[before:]]

    def test_each_reply_class_second_spell_and_lock(self):
        """(reply, the second spell sent, Heal locked until): the GCD ends the chain (0.5 s mark), gcd_stuck tests
        above, a cooldown / power refusal tries the next and locks; range does not lock; a school lock-out locks its
        N ms; casting ends the chain and locks nothing; the server busy locks nothing and tries the next."""
        rows = [("ERR on the global cooldown (300 ms left)", False, 100.0 + GCD_WAIT_S),
                ("ERR not enough power (mana)", True, 103.0),
                ("ERR out of range", True, None),
                ("ERR facing the wrong way", True, None),
                (self.SCHOOL, True, 105.037),
                (self.CASTING, False, None),
                (self.BUSY, True, None),
                ("ERR something odd", True, 102.0)]
        for err, second, until in rows:
            with self.subTest(err=err):
                self.setUp()
                r, sent = self.chain(err)
                self.assertEqual(sent, [2054, 2052] if second else [2054])
                self.assertEqual(r["ok"], second)
                if until is None:
                    self.assertNotIn("Heal", self.ex.unavailable)
                else:
                    self.assertAlmostEqual(self.ex.unavailable["Heal"], until)

    def test_classify_the_server_texts_of_2026_12_11(self):
        cases = {"cast: " + self.CASTING: ("busy", None),
                 # the spell being cast is named in the reply: Bloodrage is no "not enough rage"
                 "cast: {'casting': {'channel': False, 'left_ms': 998, 'name': 'Bloodrage', 'spell_id': 2687}, "
                 "'code': 'spell_in_progress'}": ("busy", None),
                 "cast: {'casting': {'channel': False, 'left_ms': 2000, 'name': 'Empty Phial', 'spell_id': 11513}, "
                 "'code': 'spell_in_progr...": ("busy", None),
                 "cast: " + self.BUSY: ("server_busy", None),
                 "cast: " + self.SCHOOL: ("school", None),
                 "cast: ERR that ability needs combo points on your target (build them with a combo-builder first": (
                     "other", None)}
        self.assertEqual({t: classify(t) for t in cases}, cases)

    def test_casting_ends_the_chain_locks_nothing_and_holds_its_time(self):
        """A1: 00:01:22.55 Owenfrost's four nukes each refused "casting Frostbolt ... left 1112 ms" and each locked 2 s.
        Now one call, nothing marked, ready() unchanged, every spell held 1.112 s (skip hold "busy"), then cast."""
        r, sent = self.chain(self.CASTING, [{"spell": "Lesser Heal", "target": "2136"}, {"spell": "Renew", "target": "2137"}])
        self.assertEqual((r["ok"], sent), (False, [2054]))
        self.assertEqual(r["tried"][0]["why"], "busy")
        self.assertEqual(r["tried"][0]["left_ms"], 1112)
        self.assertEqual(self.ex.unavailable, {}, "no spell is locked")
        self.assertAlmostEqual(self.ex.gcd_hold_until, 101.112)
        self.assertEqual(self.ex.hold_why, "busy")
        self.assertTrue(self.ex.ready("Heal") and self.ex.ready("Renew"), "the hold is not in ready()")
        self.now[0] += 1.0
        del self.game.fail[("cast", 2054)]
        r = self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})
        self.assertEqual(r["tried"], [{"spell": "Renew", "skip": "not_ready", "for_s": 0.1, "hold": "busy"}])
        self.now[0] += 0.2
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136"})["ok"])

    def test_casting_hold_is_capped_and_needs_the_time_left(self):
        self.chain("{'casting': {'left_ms': 9000, 'name': 'Hearthstone'}, 'code': 'spell_in_progress'}")
        self.assertEqual(self.ex.gcd_hold_until, self.now[0] + GCD_HOLD_MAX_S)
        self.now[0] += 5.0
        r, sent = self.chain("{'code': 'spell_in_progress'}")
        self.assertEqual((sent, r["tried"][0]["why"], "left_ms" in r["tried"][0]), ([2054], "busy", False))
        self.assertLessEqual(self.ex.gcd_hold_until, self.now[0], "no time left in the reply: no hold, the chain still ends")
        self.assertEqual(self.ex.unavailable, {})

    def test_learn_common_holds_the_trees_for_the_cast_bar_reported(self):
        """A1 through the same hold as the reported global cooldown: memory gcd_until and gcd_kept, capped; none
        without left_ms."""
        import types
        from decide.trees import shared

        def learnt(tr):
            c = types.SimpleNamespace(memory={}, now=100.0, name="Owenfrost", my={"id": "2138"})
            shared.learn_common(c, {"t": 100.0, "action": {"do": "cast", "spell": 8412},
                                    "result": {"ok": False, "tried": [{"spell": "Fire Blast", "ok": False, **tr}]}})
            return c.memory.get("gcd_until"), c.memory.get("gcd_kept")
        self.assertEqual(learnt({"why": "busy", "left_ms": 1112}), (101.112, 101.112))
        self.assertEqual(learnt({"why": "busy", "left_ms": 9000}), (100.0 + GCD_HOLD_MAX_S,) * 2)
        self.assertEqual(learnt({"why": "busy"}), (None, None))
        self.assertEqual(learnt({"why": "other", "left_ms": 1112}), (None, None), "only a busy refusal holds")

    def test_school_lock_out_locks_that_spell_its_time(self):
        """A3: 00:34:53 Owenfrost: Scorch, Fireball refused "school is locked out", Frostbolt cast. The fire spell is off
        the 5.037 s the server said (was 2 s), at most SCHOOL_LOCK_MAX_S; no time in the reply: 2 s."""
        from decide.execute import SCHOOL_LOCK_MAX_S
        r, sent = self.chain(self.SCHOOL)
        self.assertEqual((r["ok"], sent), (True, [2054, 2052]))
        self.assertEqual(r["tried"][0]["lock_s"], 5.0)
        self.assertAlmostEqual(self.ex.unavailable["Heal"], 105.037)
        self.setUp()
        self.chain("ERR that spell's school is locked out by an interrupt (60000 ms left)")
        self.assertEqual(self.ex.unavailable["Heal"], 100.0 + SCHOOL_LOCK_MAX_S)
        self.setUp()
        self.chain("ERR that spell's school is locked out by an interrupt")
        self.assertEqual(self.ex.unavailable["Heal"], 102.0)

    def test_server_busy_locks_nothing_and_tries_the_next(self):
        r, sent = self.chain(self.BUSY)
        self.assertEqual((r["ok"], sent, r["tried"][0]["why"]), (True, [2054, 2052], "server_busy"))
        self.assertNotIn("Heal", self.ex.unavailable)
        self.assertTrue(self.ex.ready("Heal"))

    def test_a_school_lock_out_skips_the_chains_same_school_and_locks_it_as_long(self):
        """Review-skill-fallback-batch1-20261211 item 4: Heal (holy) refused "school is locked out (5037 ms)": Lesser
        Heal (holy, the skill file's school) is not sent and is off as long, each would be refused so; Renew (no school
        in the file) and Fade (shadow) are tried as before."""
        self.ex.schools = {"Heal": "holy", "Lesser Heal": "holy", "Fade": "shadow"}
        self.game.fail[("cast", 139)] = "ERR something odd"
        r, sent = self.chain(self.SCHOOL, [{"spell": "Lesser Heal", "target": "2136"}, {"spell": "Renew", "target": "2137"},
                                           {"spell": "Fade"}])
        self.assertEqual((r["ok"], sent), (True, [2054, 139, 586]))
        self.assertEqual(r["tried"][1], {"spell": "Lesser Heal", "skip": "school", "school": "holy", "for_s": 5.0})
        self.assertAlmostEqual(self.ex.unavailable["Lesser Heal"], 105.037)
        self.assertAlmostEqual(self.ex.unavailable["Heal"], 105.037)
        self.setUp()
        self.ex.schools = {"Heal": "holy", "Lesser Heal": "holy"}
        r, sent = self.chain("ERR that spell's school is locked out by an interrupt")   # no ms: 2 s, the same for both
        self.assertEqual((sent, self.ex.unavailable["Lesser Heal"]), ([2054], 102.0))
        self.setUp()
        self.ex.schools = {"Lesser Heal": "holy"}            # the refused spell's own school not known: nothing skipped
        _r, sent = self.chain(self.SCHOOL)
        self.assertEqual(sent, [2054, 2052])

    def test_a_school_skip_holds_for_this_chain_only(self):
        """Only the spells of this chain: a same-school spell in the next action is sent (as before batch 1's fix)."""
        self.ex.schools = {"Heal": "holy", "Renew": "holy"}
        self.chain(self.SCHOOL)
        self.assertNotIn("Renew", self.ex.unavailable)
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Renew", "target": "2137"})["ok"])

    def test_sight_invalid_dead_skip_the_same_target_only(self):
        """A2: after sight / invalid target / already dead on 2136 the rest aimed at 2136 is skipped without a call;
        Renew on 2137 (another target), Fade (range 0: no target sent) and Blizzard on a ground point are tried."""
        fb = [{"spell": "Lesser Heal", "target": "2136"}, {"spell": "Fade", "target": "2136"},
              {"spell": "Blizzard", "target_pos": [1, 2, 3]}, {"spell": "Renew", "target": "2137"}]
        for err, detail in (("ERR no line of sight to target", "sight"), ("ERR invalid target for that spell", "invalid"),
                            ("ERR target is already dead", "invalid")):
            with self.subTest(err=err):
                self.setUp()
                for sid in (586, 10):
                    self.game.fail[("cast", sid)] = "ERR something odd"
                r, sent = self.chain(err, fb)
                self.assertEqual(sent, [2054, 586, 10, 139], "Lesser Heal on 2136 skipped, the others tried")
                self.assertEqual(r["tried"][1], {"spell": "Lesser Heal", "skip": "same_target", "after": detail,
                                                 "target": "2136"})
                self.assertTrue(r["ok"])
                self.assertNotIn("Heal", self.ex.unavailable, "the target is the problem: not marked")

    def test_range_and_facing_still_try_the_same_target(self):
        """A2 leaves out "out of range" (a longer-reaching spell may work) and facing."""
        for err in ("ERR out of range", "ERR facing the wrong way"):
            with self.subTest(err=err):
                self.setUp()
                r, sent = self.chain(err)
                self.assertEqual((r["ok"], sent), (True, [2054, 2052]))

    def test_a_same_target_skip_holds_for_the_rest_of_the_chain_only(self):
        """The skip lasts this action's chain: the next action on that target is sent."""
        self.chain("ERR no line of sight to target", [{"spell": "Lesser Heal", "target": "2136"},
                                                      {"spell": "Renew", "target": "2136"}])
        self.assertEqual([c[1]["spell"] for c in self.game.acts()], [2054])
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Renew", "target": "2136"})["ok"])

    def test_a_transport_error_ends_the_chain_with_a_fallback(self):
        self.game.drop = 1
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136",
                             "fallback": [{"spell": "Lesser Heal", "target": "2136"}]})
        self.assertEqual((r["ok"], r["why"], [t["spell"] for t in r["tried"]]), (False, "transport", ["Heal"]))
        self.assertEqual(self.ex.unavailable, {})

    def test_unknown_spell_rereads_the_book_once_a_minute(self):
        r = self.ex.execute({"do": "cast", "spell": "Smite"})
        self.assertEqual((r["ok"], r["tried"]), (False, [{"spell": "Smite", "skip": "unknown"}]))
        self.ex.execute({"do": "cast", "spell": "Smite"})
        self.assertEqual(sum(1 for c in self.game.calls if c[0] == "spellbook"), 1)  # read at start: not again yet
        self.now[0] += 60
        self.game.book = {"spells": BOOK["spells"] + [{"id": 585, "name": "Smite", "rank": "Rank 1", "range": 30}]}
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Smite", "target": "m1"})["ok"])  # learnt meanwhile
        self.assertEqual(sum(1 for c in self.game.calls if c[0] == "spellbook"), 2)

    def test_simple_actions(self):
        for action, call in [({"do": "attack", "target": "m1"}, ("attack", {"target": "m1"})),
                             ({"do": "stop_attack"}, ("stop_attack", {})),
                             ({"do": "move", "pos": [1, 2, 3]}, ("move_to", {"x": 1.0, "y": 2.0, "z": 3.0})),
                             ({"do": "follow", "target": "2136"}, ("follow", {"target": "2136"})),
                             ({"do": "stop_follow"}, ("stop_follow", {}))]:
            self.assertTrue(self.ex.execute(action)["ok"])
            self.assertEqual(self.game.acts()[-1], call)

    def test_only_known_actions_reach_the_game(self):
        n = len(self.game.calls)
        for bad in ({"do": "destroy_item", "item": "Hearthstone"}, {"do": "status"}, {"do": "move", "pos": [1, 2]},
                    {"do": "attack"}, {"do": "follow", "target": True}):
            self.assertFalse(self.ex.execute(bad)["ok"])
        self.assertEqual(len(self.game.calls), n)  # refused before any call

    def test_failed_simple_action(self):
        self.game.fail["attack"] = "ERR no such target"
        r = self.ex.execute({"do": "attack", "target": "m1"})
        self.assertEqual((r["ok"], r["error"]), (False, "attack: ERR no such target"))

    def test_dropped_connection_reopens(self):
        self.game.drop = 1
        self.assertFalse(self.ex.execute({"do": "stop_attack"})["ok"])
        self.assertTrue(self.ex.execute({"do": "stop_attack"})["ok"])
        self.assertEqual(self.game.made, 2)

    def test_dry_run_sends_nothing(self):
        ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0], dry_run=True)
        ex.load_spellbook()
        n = len(self.game.acts())
        r1 = ex.execute({"do": "cast", "spell": "Heal", "target": "2136"})
        r2 = ex.execute({"do": "attack", "target": "m1"})
        self.assertEqual((r1["ok"], r1["args"], r2["ok"], r2["tool"]), (None, {"spell": 2054, "target": "2136"}, None, "attack"))
        self.assertEqual(len(self.game.acts()), n)


class TypeRestricted(unittest.TestCase):
    """Supervisor msg_dd11195372cd option B (review-skill-fallback-batch1-20261211): a spell the skill file flags
    "type_restricted" (Polymorph) refused "invalid target for that spell" on X: not sent at X again, by name after 2
    mobs, and the chain goes on at X the same round. Every other spell: the batch-1 same-target skip (this server says so
    for a mob that just died too)."""
    BOOK = {"spells": [{"id": 118, "name": "Polymorph", "rank": "Rank 1", "range": 30, "cooldown_ms": 0},
                       {"id": 116, "name": "Frostbolt", "rank": "Rank 1", "range": 30, "cooldown_ms": 0},
                       {"id": 133, "name": "Fireball", "rank": "Rank 1", "range": 35, "cooldown_ms": 0}]}
    INVALID = "ERR invalid target for that spell"
    POLY, FROST, FIRE = 118, 116, 133

    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame(book=self.BOOK)
        self.ex = Executor("wow_owenzd", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()
        self.ex.type_restricted = {"Polymorph"}   # as python -m decide sets it from decide/skills/Owenfrost.json

    def cast(self, first, target, then=("Frostbolt",), then_target=None):
        before = len(self.game.acts())
        r = self.ex.execute({"do": "cast", "spell": first, "target": target,
                             "fallback": [{"spell": n, "target": then_target or target} for n in then]})
        return r, [c[1]["spell"] for c in self.game.acts()[before:]]

    @staticmethod
    def mobs(*rows):
        return [{"id": i, "name": n} for i, n in rows]

    def test_polymorph_invalid_then_the_damage_spell_at_the_same_mob_this_round(self):
        self.game.fail[("cast", self.POLY)] = self.INVALID
        r, sent = self.cast("Polymorph", "m1")
        self.assertEqual((r["ok"], sent), (True, [self.POLY, self.FROST]), "Frostbolt still tried at m1")
        self.assertEqual(r["tried"][0], {"spell": "Polymorph", "ok": False, "why": "target", "detail": "invalid",
                                         "target": "m1", "marked": "type", "error": "cast: " + self.INVALID})
        self.assertFalse(self.ex.usable_on("Polymorph", "m1"))
        self.assertTrue(self.ex.usable_on("Frostbolt", "m1"), "an unflagged spell is never marked")
        self.assertNotIn("Polymorph", self.ex.unavailable, "the mob is the problem: the spell is not locked")

    def test_an_unflagged_spell_invalid_skips_the_rest_at_that_mob(self):
        """The reverse: Frostbolt refused "invalid target" (a mob that just died, today's every case): Polymorph and
        Fireball at that mob are skipped as in batch 1; at another mob still tried."""
        self.game.fail[("cast", self.FROST)] = self.INVALID
        r, sent = self.cast("Frostbolt", "m1", then=("Polymorph", "Fireball"))
        self.assertEqual((r["ok"], sent), (False, [self.FROST]))
        self.assertEqual([t.get("skip") for t in r["tried"]], [None, "same_target", "same_target"])
        self.assertTrue(self.ex.usable_on("Polymorph", "m1") and self.ex.usable_on("Frostbolt", "m1"), "nothing marked")
        self.ex.type_restricted = set()                       # Polymorph not flagged: its invalid target skips too
        self.game.fail = {("cast", self.POLY): self.INVALID}
        r, sent = self.cast("Polymorph", "m2")
        self.assertEqual((sent, r["tried"][1]["skip"]), ([self.POLY], "same_target"))
        r, sent = self.cast("Polymorph", "m3", then=("Frostbolt",), then_target="m4")
        self.assertEqual(sent, [self.POLY, self.FROST], "another mob: tried")

    def test_only_the_invalid_target_text_marks_dead_or_sight_skip_as_before(self):
        for err in ("ERR target is already dead", "ERR no such target", "ERR no line of sight to target"):
            with self.subTest(err=err):
                self.setUp()
                self.game.fail[("cast", self.POLY)] = err
                r, sent = self.cast("Polymorph", "m1")
                self.assertEqual((sent, r["tried"][1]["skip"], "marked" in r["tried"][0]), ([self.POLY], "same_target", False))
                self.assertTrue(self.ex.usable_on("Polymorph", "m1"))

    def test_the_marked_mob_is_skipped_by_that_spell_only(self):
        """The next round: Polymorph at m1 is skipped without a call (invalid_on by id), the chain goes on; Polymorph at
        another mob is sent."""
        self.game.fail[("cast", self.POLY)] = self.INVALID
        self.cast("Polymorph", "m1")
        del self.game.fail[("cast", self.POLY)]
        self.now[0] += 1.0
        self.ex.see_mobs(self.mobs(("m1", "Remote-Controlled Golem")))
        r, sent = self.cast("Polymorph", "m1")
        self.assertEqual(r["tried"][0], {"spell": "Polymorph", "skip": "invalid_on", "by": "id", "target": "m1"})
        self.assertEqual((r["ok"], sent), (True, [self.FROST]))
        r, sent = self.cast("Polymorph", "m2")
        self.assertEqual(sent, [self.POLY])

    def test_two_mobs_of_one_name_ban_the_name_a_mob_gone_next_round_does_not_count(self):
        G, O = "Skeletal Healer", "Defias Pirate"
        self.game.fail[("cast", self.POLY)] = self.INVALID
        self.ex.see_mobs(self.mobs(("a", G), ("b", G), ("c", G), ("z", O)))
        self.cast("Polymorph", "a")
        self.ex.see_mobs(self.mobs(("a", G), ("b", G), ("c", G), ("z", O)))      # a still here: 1 of that name
        self.assertTrue(self.ex.usable_on("Polymorph", "c"), "one mob of the name is not enough (it may have died)")
        self.cast("Polymorph", "b")
        self.ex.see_mobs(self.mobs(("a", G), ("c", G), ("z", O)))                # b gone (it had just died): not counted
        self.assertTrue(self.ex.usable_on("Polymorph", "c"))
        self.assertFalse(self.ex.usable_on("Polymorph", "b"), "its id stays marked")
        self.cast("Polymorph", "c")
        self.ex.see_mobs(self.mobs(("c", G), ("d", G), ("z", O)))                # c still here: 2 of the name
        self.assertFalse(self.ex.usable_on("Polymorph", "d"), "a new mob of that name")
        self.assertTrue(self.ex.usable_on("Polymorph", "z"), "another name")
        self.assertTrue(self.ex.usable_on("Frostbolt", "d"))
        del self.game.fail[("cast", self.POLY)]
        r, sent = self.cast("Polymorph", "d")
        self.assertEqual((r["tried"][0]["skip"], r["tried"][0]["by"], sent), ("invalid_on", "name", [self.FROST]))

    def test_the_runner_shows_the_executor_the_rounds_mobs(self):
        """decide/runner.py: every round the tree runs, the record's living mobs go to see_mobs before the decision."""
        seen = []
        tmp = Path(tempfile.mkdtemp())
        ex = Executor("x", client_factory=FakeGame().client, clock=lambda: 1000.5)
        ex.see_mobs = lambda mobs: seen.append([m["id"] for m in mobs])
        g = runner.Guard("Owenheal", Group("T", Rule("idle", lambda c: True, lambda c: None)), ex,
                         in_path=tmp / "in.json", out_path=tmp / "out.json", log_dir=tmp / "logs",
                         clock=lambda: 1000.5, sleep=lambda s: None, out=lambda s: None)
        info = guard_info(mobs=[{"id": "m1", "name": "Mob", "pos": [1.0, 0.0, 0.0], "hp_pct": 50, "reaction": "hostile"}])
        with mock.patch("decide.runner.settings.of", lambda name: {}):
            g.step(info)
        self.assertEqual(seen, [["m1"]])


class SkillFileFlags(unittest.TestCase):
    """decide/skills.py "type_restricted" / "school" (review-skill-fallback-batch1-20261211, Supervisor
    msg_dd11195372cd): which spells of the five files carry them, and the shape check."""

    def test_the_type_restricted_spells_of_the_five_files(self):
        from decide import skills
        got = {n: sorted(skills.type_restricted(skills.load(n)[0])) for n in NAMES}
        self.assertEqual(got, {"Owentank": [], "Owenlight": ["Exorcism", "Turn Undead"],
                               "Owenheal": ["Mind Control", "Mind Soothe", "Shackle Undead"],
                               "Owenfrost": ["Polymorph"], "Owenblade": ["Sap"]})

    def test_schools(self):
        from decide import skills
        sc = {n: skills.schools(skills.load(n)[0]) for n in NAMES}
        self.assertEqual({k: sc["Owenfrost"][k] for k in ("Fireball", "Fire Blast", "Scorch", "Frostbolt", "Polymorph")},
                         {"Fireball": "fire", "Fire Blast": "fire", "Scorch": "fire", "Frostbolt": "frost",
                          "Polymorph": "arcane"})
        self.assertEqual(set(sc["Owenlight"].values()), {"holy"})
        self.assertNotIn("Turn Undead", sc["Owenlight"])
        self.assertEqual({k: sc["Owenheal"][k] for k in ("Heal", "Renew", "Fade", "Mind Blast")},
                         {"Heal": "holy", "Renew": "holy", "Fade": "shadow", "Mind Blast": "shadow"})
        self.assertEqual((sc["Owentank"], sc["Owenblade"]), ({}, {}))

    def test_validate_checks_the_two_fields(self):
        from decide import skills
        self.assertIsNone(skills.validate({"skills": {"A": {"type_restricted": True, "school": "fire"}, "B": {}}}))
        self.assertIn("type_restricted", skills.validate({"skills": {"A": {"type_restricted": "yes"}}}))
        self.assertIn("school", skills.validate({"skills": {"A": {"school": "Fire"}}}))
        self.assertEqual(skills.type_restricted({"skills": {"A": {"type_restricted": False}, "B": {}}}), [])


class ItemReplyClasses(unittest.TestCase):
    """Review-skill-fallback-batch1-20261211 item 1: use_item answered "casting" (busy) stops like the cast chain, free
    again next round; server busy marks nothing and tries the next item; a school lock-out is the item's own reported
    time; all three used to lock the item ITEM_MISSING_S (5 min)."""
    CASTING = "use_item: {'casting': {'channel': False, 'left_ms': 1200, 'name': 'Heal', 'spell_id': 2054}, 'code': 'spell_in_progress'}"
    BUSY = "use_item: {'code': 'server_busy', 'error': 'server busy: the game server is at its connection limit'}"

    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame()
        self.ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0])

    def use(self):
        return self.ex.execute({"do": "use_item", "item": "Mana Potion", "fallback": [{"item": "Lesser Mana Potion"}]})

    def test_casting_ends_the_chain_free_again_next_round(self):
        self.game.fail[("use_item", "Mana Potion")] = self.CASTING
        r = self.use()
        self.assertEqual([{k: v for k, v in t.items() if k != "error"} for t in r["tried"]],
                         [{"item": "Mana Potion", "ok": False, "why": "busy", "left_ms": 1200}])
        self.assertEqual([c[1]["item"] for c in self.game.acts()], ["Mana Potion"], "no other item now")
        self.assertEqual(self.ex.unavailable["item:Mana Potion"], 100.0 + GCD_WAIT_S)
        self.now[0] += 1.0
        self.assertTrue(self.ex.item_ready("Mana Potion"))

    def test_server_busy_marks_nothing_and_tries_the_next(self):
        self.game.fail[("use_item", "Mana Potion")] = self.BUSY
        r = self.use()
        self.assertEqual([(t["item"], t.get("why") or "ok") for t in r["tried"]],
                         [("Mana Potion", "server_busy"), ("Lesser Mana Potion", "ok")])
        self.assertTrue(r["ok"])
        self.assertTrue(self.ex.item_ready("Mana Potion"))

    def test_a_school_lock_out_is_the_reported_time(self):
        self.game.fail[("use_item", "Mana Potion")] = "use_item: ERR that spell's school is locked out by an interrupt (5037 ms left)"
        r = self.use()
        self.assertEqual([(t["item"], t.get("why") or "ok") for t in r["tried"]],
                         [("Mana Potion", "school"), ("Lesser Mana Potion", "ok")])
        self.assertAlmostEqual(self.ex.unavailable["item:Mana Potion"], 105.037)
        self.setUp()
        self.game.fail[("use_item", "Mana Potion")] = "use_item: ERR that spell's school is locked out by an interrupt"
        self.use()
        self.assertEqual(self.ex.unavailable["item:Mana Potion"], 102.0)


class ItemNotInTheBags(unittest.TestCase):
    """2026-12-08 (skills audit H7): an item the server says is not in the bags is off 10 min, doubling to 1 h, until
    it is used once; other refusals keep the 5 min."""
    ABSENT = "use_item: {'error': \"you don't have that item in your bags\", 'ok': False}"

    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame()
        self.ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0])

    def use(self):
        return self.ex.execute({"do": "use_item", "item": "Mana Potion"})

    def test_10_min_doubling_to_1_h_reset_by_a_use(self):
        self.game.fail["use_item"] = self.ABSENT
        waits = []
        for _ in range(5):
            r = self.use()
            self.assertEqual((r["ok"], r["tried"][0]["why"]), (False, "absent"))
            waits.append(r["tried"][0]["retry_in_s"])
            self.now[0] += waits[-1] - 1
            self.assertFalse(self.ex.item_ready("Mana Potion"), "still off 1 s before its end")
            self.now[0] += 1
            self.assertTrue(self.ex.item_ready("Mana Potion"))
        self.assertEqual(waits, [600.0, 1200.0, 2400.0, 3600.0, 3600.0])
        self.game.fail.clear()
        self.assertTrue(self.use()["ok"], "bought some: used")
        self.game.fail["use_item"] = self.ABSENT
        self.assertEqual(self.use()["tried"][0]["retry_in_s"], 600.0, "a use resets the doubling")

    def test_the_next_item_is_still_tried(self):
        self.game.fail[("use_item", "Mana Potion")] = self.ABSENT
        r = self.ex.execute({"do": "use_item", "item": "Mana Potion", "fallback": [{"item": "Lesser Mana Potion"}]})
        self.assertEqual([(t["item"], t["ok"]) for t in r["tried"]], [("Mana Potion", False), ("Lesser Mana Potion", True)])

    def test_an_item_on_the_global_cooldown_is_tried_again_next_round(self):
        """2026-12-08: a reply naming the global cooldown is never the potions' 30 s cooldown."""
        self.game.fail["use_item"] = "use_item: ERR on the global cooldown (420 ms left)"
        r = self.ex.execute({"do": "use_item", "item": "Mana Potion", "fallback": [{"item": "Lesser Mana Potion"}]})
        self.assertEqual([(t["item"], t["why"]) for t in r["tried"]], [("Mana Potion", "gcd")], "no other item now")
        self.now[0] += 1.0
        self.assertTrue(self.ex.item_ready("Mana Potion"))

    def test_another_refusal_keeps_5_min(self):
        self.game.fail["use_item"] = "ERR you are not high enough level"
        r = self.use()
        self.assertEqual(r["tried"][0]["why"], "other")
        self.now[0] += 299
        self.assertFalse(self.ex.item_ready("Mana Potion"))
        self.now[0] += 1
        self.assertTrue(self.ex.item_ready("Mana Potion"))


if __name__ == "__main__":
    unittest.main()
