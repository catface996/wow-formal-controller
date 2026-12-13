"""Regression tests for the infra review of 2026-12-04 (reviews/review-infra-20261204.md), guard side:
  item 1   a guard file made from an old collector round is not acted on (source.ts)
  item 2   one unreadable round keeps the tree's memory and marks; 6 s unreadable or a death forgets them
  item 3   "not ready" right after an accepted cast is the global cooldown, not the spell's own cooldown
  item 5   a transport error on a cast ends the fallback chain
  item 6   a dry-run guard does not write the shared marks
  item 8   the guard stops a server-side follow when it exits
  item 9   an old teamfight script running: refuse to start (exit 3), pause while it runs
  item 11  one bad marks file is skipped on its own
  item 19  round errors carry the last frames and are rate-limited
  item 20  the spellbook is read again every 10 minutes
Fake game, temp dirs only: no game, no network, never the real config files. Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from collector import snapshot
from decide import execute as execute_mod
from decide import marks as marks_mod
from decide import runner
from decide.execute import Executor
from decide.tests.spellbooks import WARRIOR
from decide.tests.test_decide import BOOK, FakeGame, guard_info
from decide.tree import HOLD, Group, Rule
from common.tests.test_common import member


def log_of(g):
    return [json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines()]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1000.5]
        self.seq = 0
        self.patch = mock.patch("decide.runner.settings.of", lambda name: {})   # never the live decide/config.json
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def guard(self, tree, executor=None, name="Owenfrost", **kw):
        return runner.Guard(name, tree, executor, in_path=self.tmp / f"{name}.json",
                            out_path=self.tmp / "out" / f"{name}.json", log_dir=self.tmp / "logs",
                            clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None, **kw)

    def info(self, name="Owenfrost", state="alive", **over):
        """A guard file for `name` written at self.now (its collector round 0.2 s earlier)."""
        self.seq += 1
        who = {"alive": member(name), "dead": member(name, alive=False), "unreadable": member(name, ok=False)}[state]
        info = guard_info(name, **{name: who, **over})
        info["seq"] = self.seq
        info["ts"] = self.now[0]
        info["source"] = {**info["source"], "ts": self.now[0] - 0.2, "seq": self.seq}
        return info

    def put(self, info, name="Owenfrost"):
        snapshot.write(info, self.tmp / f"{name}.json")


def sheep_once(c):
    """A tree that sheeps once, remembers it and the fight, and publishes the sheep mark."""
    m = c.memory
    if not m.get("sheeped"):
        m.update(sheeped=True, in_fight=True, fight_t=c.now)
        m.setdefault("marks", {}).setdefault("sheep", {})["777"] = c.now + 40
        return {"do": "cast", "spell": "Renew", "target": "777"}
    return HOLD


SHEEP_TREE = Group("Owenfrost", Rule("sheep", lambda c: True, sheep_once))


class Unreadable(Base):
    """verify_observe.py of the review: alive, unreadable, alive."""

    def test_one_unreadable_round_keeps_memory_and_marks(self):
        g = self.guard(SHEEP_TREE)
        d = g.step(self.info())
        self.assertEqual(d["action"]["do"], "cast")
        fight_t = g.memory["fight_t"]
        self.now[0] += 1
        d = g.step(self.info(state="unreadable"))
        self.assertEqual((d["action"], d["by"], d["observe"]), (None, "observe", "unreadable"))
        self.assertTrue(g.memory["sheeped"])
        self.assertEqual((g.memory["in_fight"], g.memory["fight_t"]), (True, fight_t))   # the fight clock is kept
        self.assertIn("777", marks_mod.read_all(self.now[0], g.marks_dir).get("sheep", {}))  # others still see it
        self.now[0] += 1
        d = g.step(self.info())
        self.assertEqual((d["action"], d["by"]), (None, "Owenfrost/sheep"))   # it remembers the sheep: no second one
        log = log_of(g)
        self.assertEqual([x["observe"] for x in log if "observe" in x], ["unreadable", "end"])
        self.assertFalse(any(x.get("forgot") for x in log))

    def test_unreadable_for_6_s_forgets(self):
        g = self.guard(SHEEP_TREE)
        g.step(self.info())
        self.now[0] += 1
        g.step(self.info(state="unreadable"))       # the spell starts
        for _ in range(int(runner.UNREADABLE_FORGET_S) - 1):
            self.now[0] += 1
            g.step(self.info(state="unreadable"))
            self.assertTrue(g.memory.get("sheeped"))   # 1 .. 5 s: still remembered
        self.now[0] += 1
        g.step(self.info(state="unreadable"))       # 6 s
        self.assertFalse(g.memory.get("sheeped"))
        self.assertEqual(marks_mod.read_all(self.now[0], g.marks_dir), {})   # marks withdrawn
        self.assertEqual(sum(1 for x in log_of(g) if x.get("forgot")), 1)
        self.now[0] += 1
        g.step(self.info(state="unreadable"))
        self.assertEqual(sum(1 for x in log_of(g) if x.get("forgot")), 1)  # once per spell
        self.now[0] += 1
        self.assertEqual(g.step(self.info())["action"]["do"], "cast")   # starts fresh

    def test_a_death_forgets_at_once(self):
        g = self.guard(SHEEP_TREE)
        g.step(self.info())
        self.now[0] += 1
        d = g.step(self.info(state="dead"))
        self.assertEqual((d["action"], d["observe"]), (None, "dead"))
        self.assertEqual(g.memory, {"marks": {}})
        self.assertIsNone(g.last)
        self.assertEqual(marks_mod.read_all(self.now[0], g.marks_dir), {})

    def test_the_executor_sends_nothing_while_unreadable(self):
        game = FakeGame()
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        g = self.guard(Group("T", Rule("a", lambda c: True, lambda c: {"do": "attack", "target": "m1"})), ex)
        g.step(self.info(state="unreadable"))
        self.assertEqual(game.acts(), [])


class Stale(Base):
    def test_old_collector_round_not_acted_on(self):
        g = self.guard(SHEEP_TREE)
        info = self.info()
        info["source"]["ts"] = self.now[0] - 8.9   # the guard file is new, the reads behind it are not
        self.put(info)
        self.assertIsNone(g.step(g.new_info()), "the gate's stale check: no decision")
        self.assertEqual(g.stats["stale"], 1)

    def test_fresh_round_acted_on(self):
        g = self.guard(SHEEP_TREE)
        self.put(self.info())
        self.assertIsNotNone(g.new_info())

    def test_missing_or_future_source_time(self):
        g = self.guard(SHEEP_TREE)
        info = self.info()
        info["source"]["ts"] = None
        self.put(info)
        self.assertIsNone(g.step(g.new_info()))
        info = self.info()
        info["source"]["ts"] = self.now[0] + 5     # clock set back
        self.put(info)
        self.assertIsNone(g.step(g.new_info()))

    def test_source_period_used(self):
        info = self.info()
        info["source"].update(ts=self.now[0] - 4.0, poll_s=2)   # 2 s rounds: 5 s allowed
        self.assertFalse(runner.source_stale(info, self.now[0]))
        info["source"]["poll_s"] = 1
        self.assertTrue(runner.source_stale(info, self.now[0]))


class DryRunMarks(Base):
    """verify_py.py section 4: a dry-run mage's sheep was read by the live guards."""

    def test_dry_run_marks_stay_out_of_the_shared_dir(self):
        dry = Executor("wow_owenzd", client_factory=FakeGame().client, dry_run=True, clock=lambda: self.now[0])
        live_dir = self.tmp / "marks"
        g = self.guard(SHEEP_TREE, dry, marks_dir=live_dir)
        d = g.step(self.info())
        self.assertIsNone(d["result"]["ok"])
        self.assertEqual(marks_mod.read_all(self.now[0], live_dir), {})           # what the live guards read
        self.assertEqual(g.marks_dir, self.tmp / "marks-dry")
        self.assertIn("777", marks_mod.read_all(self.now[0], g.marks_dir)["sheep"])
        self.assertIn("777", d["marks"]["sheep"])                                   # shown in its decision file
        seen = {}
        tree = Group("T", Rule("look", lambda c: seen.update(c.marks) or True, lambda c: HOLD))
        g2 = self.guard(tree, dry, name="Owenfrost", marks_dir=live_dir)
        g2.step(self.info())
        self.assertIn("777", seen.get("sheep", {}))                                  # a dry run reads both

    def test_default_dirs(self):
        self.assertEqual(marks_mod.dry_dir_for(None), marks_mod.DRY_DIR)
        self.assertEqual(marks_mod.dry_dir_for(marks_mod.MARKS_DIR), marks_mod.DRY_DIR)
        g = runner.Guard("Owenfrost", SHEEP_TREE, Executor("x", client_factory=FakeGame().client, dry_run=True))
        self.assertEqual((g.marks_dir, g.marks_read), (marks_mod.DRY_DIR, [marks_mod.MARKS_DIR, marks_mod.DRY_DIR]))
        g = runner.Guard("Owenfrost", SHEEP_TREE, Executor("x", client_factory=FakeGame().client))
        self.assertEqual((g.marks_dir, g.marks_read), (marks_mod.MARKS_DIR, [marks_mod.MARKS_DIR]))


class BadMarks(Base):
    """verify_py.py section 5: one valid-JSON file of the wrong shape made read_all raise for everybody."""

    def test_bad_files_are_skipped_one_by_one(self):
        d = self.tmp / "marks"
        d.mkdir()
        (d / "A.json").write_text(json.dumps({"marks": {"gouge": []}}), encoding="utf-8")
        (d / "B.json").write_text(json.dumps({"marks": [1]}), encoding="utf-8")
        (d / "C.json").write_text(json.dumps({"marks": {"gouge": ["x"]}}), encoding="utf-8")
        (d / "D.json").write_text("{not json", encoding="utf-8")
        (d / "E.json").write_text(json.dumps([1, 2]), encoding="utf-8")
        (d / "Owenfrost.json").write_text(json.dumps({"marks": {"sheep": {"1": self.now[0] + 30}}}), encoding="utf-8")
        problems = {}
        self.assertEqual(marks_mod.read_all(self.now[0], d, problems), {"sheep": {"1": self.now[0] + 30}})
        self.assertEqual(sorted(Path(p).name for p in problems), ["D.json", "E.json"])

    def test_a_busy_file_is_skipped_quietly_for_the_guards_a_problem_with_busy(self):
        """review-sheep-only-20261211 low 2: a file still being replaced on each of _read's 3 tries (PermissionError)
        is skipped; the guards' read (no busy) puts nothing into problems, as before (they read again next round);
        busy=True (longmove/live.py Live.sheep) lists it, so a busy read is no good read without its sheep."""
        d = self.tmp / "marks"
        d.mkdir()
        marks_mod.write("Owenfrost", {"sheep": {"1": self.now[0] + 30}}, self.now[0], d)
        marks_mod.write("Owenblade", {"gouge": {"2": self.now[0] + 4}}, self.now[0], d)
        real, tries = Path.read_text, []

        def busy(p, *a, **k):
            if p.name == "Owenfrost.json":
                tries.append(1)
                raise PermissionError(13, "being replaced")
            return real(p, *a, **k)
        with mock.patch.object(Path, "read_text", busy):
            problems = {}
            self.assertEqual(marks_mod.read_all(self.now[0], d, problems), {"gouge": {"2": self.now[0] + 4}})
            self.assertEqual((problems, len(tries)), ({}, 3), "the guards: skipped quietly after 3 tries")
            got = marks_mod.read_all(self.now[0], d, problems, busy=True)
        self.assertEqual(got, {"gouge": {"2": self.now[0] + 4}})
        self.assertEqual(problems, {str(d / "Owenfrost.json"):
                                    "busy: still being replaced after 3 reads (PermissionError)"})
        self.assertEqual(marks_mod.read_all(self.now[0], d, busy=True)["sheep"], {"1": self.now[0] + 30},
                         "no longer busy: read")

    def test_clean_of_anything(self):
        for bad in (None, [1], "x", 3, {"sheep": [1]}, {"sheep": "x"}, {"sheep": {"a": "9e9"}}, {"sheep": {"a": True}}):
            self.assertEqual(marks_mod.clean(bad, 0.0), {}, bad)
        self.assertEqual(marks_mod.clean({"sheep": {1: 5}, "zzz": {"a": 9}}, 0.0), {"sheep": {"1": 5.0}})

    def test_guard_logs_a_bad_file_once(self):
        d = self.tmp / "marks"
        d.mkdir()
        (d / "Owenblade.json").write_text("[]", encoding="utf-8")
        g = self.guard(Group("T", Rule("h", lambda c: True, lambda c: HOLD)))
        for _ in range(3):
            self.now[0] += 1
            g.step(self.info())
        self.assertEqual(sum(1 for x in log_of(g) if "marks_error" in x), 1)


class Gcd(unittest.TestCase):
    """verify_py.py section 2: Taunt and Shield Bash hit the global cooldown and were locked 5 / 6 s."""

    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame(book=WARRIOR)
        self.ex = Executor("wow_owenzb", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()

    def casts(self):
        return [c for c in self.game.acts() if c[0] == "cast"]

    def test_not_ready_right_after_a_cast_is_the_gcd(self):
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heroic Strike", "target": "m1"})["ok"])
        self.now[0] += 0.8
        self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"   # Taunt, own cd 10 s
        self.game.fail[("cast", 72)] = "ERR spell not ready (on cooldown)"    # Shield Bash, own cd 12 s
        r = self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1", "fallback": [{"spell": "Shield Bash", "target": "m1"}]})
        self.assertEqual([(t["spell"], t.get("why")) for t in r["tried"]], [("Taunt", "gcd")])
        self.assertEqual({k: round(v - self.now[0], 1) for k, v in self.ex.unavailable.items()}, {"Taunt": execute_mod.GCD_WAIT_S})
        self.assertEqual(len(self.casts()), 2)   # Heroic Strike + one Taunt: the fallback is not sent into the GCD
        self.now[0] += 1.0
        self.assertTrue(self.ex.ready("Taunt"))

    def test_refused_for_the_gcd_it_goes_again_on_the_next_round(self):
        # live 2026-12-06 11:35: Renew refused 2.0 s after Shadow Word: Pain, the next round came 0.9 s later and
        # still found it marked (1 s), so the heal went out a round later again. No cast was refused >= 2.5 s after
        # the last accepted one.
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heroic Strike", "target": "m1"})["ok"])
        self.now[0] += 2.0
        self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"
        self.assertEqual(self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1"})["tried"][0]["why"], "gcd")
        del self.game.fail[("cast", 355)]
        self.now[0] += 0.9
        self.assertTrue(self.ex.ready("Taunt"), "the next round (0.9-1.1 s later) may cast it")
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1"})["ok"])

    def test_a_spells_own_cooldown_is_timed_from_the_send_plus_the_pad(self):
        """wow commander 2026-12-13 msg_07bace904e5d: 14:48-14:51 Owenfrost's Fire Blast (8 s) went out 7.95 s after the
        last one, "ERR spell not ready (on cooldown)", 4 times. Its own cooldown is timed COOLDOWN_PAD_S (0.3) longer:
        Taunt (10 s) is not ready 10.1 s after the cast, ready at 10.3 s."""
        self.assertEqual(execute_mod.COOLDOWN_PAD_S, 0.3)
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1"})["ok"])
        self.assertAlmostEqual(self.ex.unavailable["Taunt"] - self.now[0], 10.3)
        self.now[0] += 10.1
        self.assertFalse(self.ex.ready("Taunt"))
        self.now[0] += 0.2
        self.assertTrue(self.ex.ready("Taunt"))

    def test_not_ready_later_is_the_spells_own_cooldown(self):
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heroic Strike", "target": "m1"})["ok"])
        self.now[0] += execute_mod.GCD_S + 0.1
        self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"
        r = self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1", "fallback": [{"spell": "Mocking Blow", "target": "m1"}]})
        self.assertTrue(r["ok"])
        self.assertEqual([(t["spell"], t.get("why"), t.get("ok")) for t in r["tried"]],
                         [("Taunt", "cooldown", False), ("Mocking Blow", None, True)])
        self.assertEqual(round(self.ex.unavailable["Taunt"] - self.now[0], 1), 5.0)   # half of 10 s

    def test_no_cast_yet_own_cooldown(self):
        self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"
        r = self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1"})
        self.assertEqual(r["tried"][0]["why"], "cooldown")

    def test_spell_without_cooldown_is_always_gcd(self):
        self.game.fail[("cast", 285)] = "ERR spell not ready (on cooldown)"   # Heroic Strike, no own cd
        r = self.ex.execute({"do": "cast", "spell": "Heroic Strike", "target": "m1", "fallback": [{"spell": "Rend", "target": "m1"}]})
        self.assertEqual([(t["spell"], t.get("why")) for t in r["tried"]], [("Heroic Strike", "gcd")])

    def test_the_servers_gcd_runs_about_2_s(self):
        # fix-round review item 1, live 2026-12-04: 1.8-2.2 s after an accepted cast 29 of 137 casts were refused
        # "not ready", after 2.6 s none of 81; at 1.5 s the executor locked Lay on Hands / Hammer of Justice 15 s
        for after in (1.8, 2.0, 2.4):
            self.setUp()
            self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heroic Strike", "target": "m1"})["ok"])
            self.now[0] += after
            self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"
            r = self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1",
                                 "fallback": [{"spell": "Mocking Blow", "target": "m1"}]})
            self.assertEqual([(t["spell"], t.get("why")) for t in r["tried"]], [("Taunt", "gcd")], after)
            self.assertEqual(round(self.ex.unavailable["Taunt"] - self.now[0], 1), execute_mod.GCD_WAIT_S, after)

    def test_own_cooldown_it_timed_is_nearly_over(self):
        # Taunt cast by this guard; 10 s later the server still says "not ready" (its cooldown runs a little longer):
        # 1 s, not half the cooldown again (live: Taunt 7x, Fire Blast 6x refused just after their time)
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1"})["ok"])
        self.now[0] += 10.3
        self.game.fail[("cast", 355)] = "ERR spell not ready (on cooldown)"
        r = self.ex.execute({"do": "cast", "spell": "Taunt", "target": "m1",
                             "fallback": [{"spell": "Mocking Blow", "target": "m1"}]})
        self.assertEqual([(t["spell"], t.get("why"), t.get("ok")) for t in r["tried"]],
                         [("Taunt", "cooldown", False), ("Mocking Blow", None, True)])
        self.assertEqual(round(self.ex.unavailable["Taunt"] - self.now[0], 1), execute_mod.COOLDOWN_END_S)


class Transport(unittest.TestCase):
    """verify_py.py section 3: a dropped / timed-out cast went on to the next spell over a new session."""

    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame(book=BOOK)
        self.ex = Executor("wow_owenzc", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()

    def test_transport_error_ends_the_chain(self):
        made = self.game.made
        self.game.drop = 1
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136", "fallback": [{"spell": "Renew", "target": "2136"}]})
        self.assertEqual((r["ok"], r["why"]), (False, "transport"))
        self.assertEqual([(t["spell"], t["why"]) for t in r["tried"]], [("Heal", "transport")])
        self.assertEqual(len([c for c in self.game.calls if c[0] == "cast"]), 1)
        self.assertEqual(self.game.made, made)        # no new session in this action
        self.assertEqual(self.ex.unavailable, {})     # nothing marked
        self.assertEqual(self.ex.cast_ok_t, 100.0)    # it may have run: a "not ready" right after is the GCD
        self.assertTrue(self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136"})["ok"])  # next round: new one
        self.assertEqual(self.game.made, made + 1)

    def test_tool_error_is_not_transport(self):
        self.game.fail[("cast", 2054)] = "ERR something odd"
        r = self.ex.execute({"do": "cast", "spell": "Heal", "target": "2136", "fallback": [{"spell": "Renew", "target": "2136"}]})
        self.assertTrue(r["ok"])
        self.assertNotIn("why", r)

    def test_simple_action_transport(self):
        self.game.drop = 1
        r = self.ex.execute({"do": "move", "pos": [1, 2, 3]})
        self.assertEqual((r["ok"], r["why"]), (False, "transport"))

    def test_dropped_client_closed(self):
        closed = []

        class C:
            def call(self, tool, **a):
                raise TimeoutError("timed out")

            def close(self, timeout=None):
                closed.append(timeout)
        ex = Executor("x", client_factory=lambda s: C(), clock=lambda: self.now[0])
        ex.execute({"do": "stop_attack"})
        for _ in range(100):
            if closed:
                break
            time.sleep(0.01)
        self.assertEqual(len(closed), 1)
        self.assertIsNone(ex.client)


class Spellbook(unittest.TestCase):
    def test_read_again_every_10_minutes(self):
        now = [100.0]
        game = FakeGame(book=BOOK)
        ex = Executor("x", client_factory=game.client, clock=lambda: now[0])
        ex.load_spellbook()
        reads = lambda: sum(1 for c in game.calls if c[0] == "spellbook")  # noqa: E731
        now[0] += execute_mod.BOOK_FORCE_S - 1
        ex.load_spellbook()
        self.assertEqual(reads(), 1)
        game.book = {"spells": BOOK["spells"] + [{"id": 6063, "name": "Heal", "rank": "Rank 2", "range": 40, "cooldown_ms": 0}]}
        now[0] += 1
        ex.load_spellbook()
        self.assertEqual(reads(), 2)
        self.assertEqual(ex.spell("Heal")["id"], 6063)   # the new rank is used without a restart
        self.assertEqual(ex.book_news, ["Heal Rank 2"])
        ex.load_spellbook()
        self.assertEqual(reads(), 2)

    def test_failed_periodic_read_keeps_the_book_and_retries_later(self):
        now = [100.0]
        game = FakeGame(book=BOOK)
        ex = Executor("x", client_factory=game.client, clock=lambda: now[0])
        ex.load_spellbook()
        now[0] += execute_mod.BOOK_FORCE_S
        game.drop = 1
        self.assertEqual(ex.load_spellbook(), 5)
        now[0] += 1
        ex.load_spellbook()
        self.assertEqual(sum(1 for c in game.calls if c[0] == "spellbook"), 2)  # not every round
        now[0] += execute_mod.BOOK_REFRESH_S
        ex.load_spellbook()
        self.assertEqual(sum(1 for c in game.calls if c[0] == "spellbook"), 3)

    def test_guard_logs_new_spells(self):
        tmp = Path(tempfile.mkdtemp())
        now = [1000.5]
        game = FakeGame(book=BOOK)
        ex = Executor("x", client_factory=game.client, clock=lambda: now[0])
        ex.load_spellbook()
        ex.book_news = ["Heal Rank 2"]
        g = runner.Guard("Owenheal", Group("T"), ex, in_path=tmp / "in.json", out_path=tmp / "out.json",
                         log_dir=tmp / "logs", clock=lambda: now[0], out=lambda s: None)
        with mock.patch("decide.runner.settings.of", lambda name: {}):
            g.step(guard_info())
        self.assertEqual([x["new"] for x in log_of(g) if x.get("spellbook")], [["Heal Rank 2"]])
        self.assertEqual(ex.book_news, [])


class FollowAtExit(Base):
    def follow_tree(self):
        return Group("T", Rule("f", lambda c: not c.memory.get("sent"),
                               lambda c: c.memory.update(sent=True) or {"do": "follow", "target": "2136"}))

    def run_once(self, ex, info=None):
        g = self.guard(self.follow_tree(), ex, name="Owenheal")
        self.put(info or self.info("Owenheal"), "Owenheal")
        g.run(rounds=1, quiet=True)
        return g

    def test_exit_stops_the_follow(self):
        game = FakeGame()
        g = self.run_once(Executor("x", client_factory=game.client, clock=lambda: self.now[0]))
        self.assertEqual(game.acts(), [("follow", {"target": "2136"}), ("stop_follow", {})])
        rec = [x for x in log_of(g) if x.get("follow") == "stop"]
        self.assertEqual((len(rec), rec[0]["result"]["ok"]), (1, True))

    def test_follow_in_memory_counts(self):
        game = FakeGame()
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        g = self.guard(Group("T", Rule("h", lambda c: True, lambda c: HOLD)), ex, name="Owenheal")
        g.memory["follow"] = {"id": "2136", "sent": 1.0}
        self.assertTrue(g.following())
        g.last = {"action": {"do": "move", "pos": [1, 2, 3]}, "result": {"ok": True}, "t": 2.0}
        self.assertFalse(g.following())          # a move not learnt yet ended it

    def test_a_failed_stop_is_only_logged(self):
        game = FakeGame()
        game.fail["stop_follow"] = "ERR not following"
        g = self.run_once(Executor("x", client_factory=game.client, clock=lambda: self.now[0]))
        rec = [x for x in log_of(g) if x.get("follow") == "stop"]
        self.assertEqual(rec[0]["result"]["ok"], False)
        self.assertTrue(log_of(g)[-1]["stopped"])

    def test_dry_run_sends_nothing_at_exit(self):
        game = FakeGame()
        self.run_once(Executor("x", client_factory=game.client, clock=lambda: self.now[0], dry_run=True))
        self.assertEqual(game.acts(), [])

    def test_not_following_sends_nothing(self):
        game = FakeGame()
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        g = self.guard(Group("T", Rule("h", lambda c: True, lambda c: HOLD)), ex, name="Owenheal")
        self.put(self.info("Owenheal"), "Owenheal")
        g.run(rounds=1, quiet=True)
        self.assertEqual(game.acts(), [])

    def test_short_timeout(self):
        seen = []

        class C:
            timeout = 2.5

            def call(self, tool, **a):
                seen.append((tool, self.timeout))
                return "OK"
        ex = Executor("x", client_factory=lambda s: C(), clock=lambda: self.now[0])
        self.assertTrue(ex.stop_follow_now()["ok"])
        self.assertEqual(seen, [("stop_follow", execute_mod.STOP_FOLLOW_TIMEOUT_S)])
        self.assertEqual(ex.client.timeout, 2.5)   # put back for the next calls


class LegacyPause(Base):
    def setUp(self):
        super().setUp()
        self.lock = self.tmp / ".lock"
        self.lock.write_text(f"{os.getppid()} 2026-12-04T00:00:00Z fight", encoding="utf-8")   # a live holder

    def test_pause_while_an_old_script_runs(self):
        game = FakeGame()
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        g = self.guard(SHEEP_TREE, ex, legacy_files=[str(self.lock), str(self.tmp / "missing.pid")])
        g.memory["in_fight"] = True
        d = g.step(self.info())
        self.assertEqual((d["action"], d["observe"], d["state"]), (None, "paused_legacy", "alive"))
        self.assertEqual(game.acts(), [])
        self.assertTrue(g.memory["in_fight"])         # not forgotten
        self.lock.unlink()
        self.now[0] += 1
        self.assertEqual(g.step(self.info())["observe"], "paused_legacy")   # looked at every 3 s, not every round
        self.now[0] += runner.LEGACY_CHECK_S
        d = g.step(self.info())
        self.assertEqual(d["action"]["do"], "cast")
        log = [x for x in log_of(g) if "observe" in x]
        self.assertEqual([x["observe"] for x in log], ["paused_legacy", "end"])
        self.assertEqual(log[0]["legacy"][0]["pid"], os.getppid())

    def test_paused_long_does_not_forget(self):
        g = self.guard(SHEEP_TREE, legacy_files=[str(self.lock)])
        g.memory["in_fight"] = True
        for _ in range(10):
            g.step(self.info(state="unreadable"))
            self.now[0] += 1
        self.assertTrue(g.memory["in_fight"])

    def test_no_stop_follow_while_paused(self):
        game = FakeGame()
        ex = Executor("x", client_factory=game.client, clock=lambda: self.now[0])
        g = self.guard(SHEEP_TREE, ex, legacy_files=[str(self.lock)])
        g.memory["follow"] = {"id": "2136", "sent": 1.0}
        self.put(self.info())
        g.run(rounds=1, quiet=True)
        self.assertEqual(game.acts(), [])
        self.assertTrue(any(x.get("follow") == "kept" for x in log_of(g)))

    def test_decide_refuses_to_start(self):
        from decide import __main__ as dmain
        logs = self.tmp / "mainlogs"
        cfg = {"members": {"Owenheal": {"server": "wow_owenzc", "id": "2137"}}, "mcp_config": "none",
               "exclusive_with": [str(self.lock)], "poll_s": 1, "status_s": 2, "range_yd": 100}

        def no_game(server):
            raise AssertionError("must not call the game")
        with mock.patch.object(dmain.collector_config, "load", lambda *a: cfg), \
                mock.patch.object(dmain, "Guard", partial(runner.Guard, log_dir=logs, in_path=self.tmp / "none.json",
                                                          out_path=self.tmp / "o.json")), \
                mock.patch.object(dmain, "Executor", lambda server, **kw: Executor(server, client_factory=no_game, **kw)), \
                mock.patch.object(runner.Guard, "run", lambda self, **kw: 0), \
                mock.patch("sys.stderr"):
            self.assertEqual(dmain.main(["Owenheal", "--rounds", "1"]), 3)
            self.assertFalse((logs / "decide_Owenheal.pid").exists())
            self.assertEqual(dmain.main(["Owenheal", "--rounds", "1", "--allow-parallel"]), 0)


class RoundErrors(Base):
    def test_frames_and_rate_limit(self):
        g = self.guard(SHEEP_TREE)
        info = self.info()
        g.new_info = lambda: info

        def boom(_info):
            return {}["missing"]
        g.step = boom
        g.run(rounds=12, quiet=True)
        errs = [x for x in log_of(g) if "round_error" in x]
        self.assertEqual([x["count"] for x in errs], [1, 10])
        self.assertTrue(errs[0]["round_error"].startswith("KeyError"))
        self.assertTrue(0 < len(errs[0]["at"]) <= 3 and "test_infra.py" in errs[0]["at"][-1], errs[0]["at"])


class LegacyHelperProcess(unittest.TestCase):
    def test_a_dead_holder_is_no_holder(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        tmp = Path(tempfile.mkdtemp())
        (tmp / ".lock").write_text(f"{p.pid} 2026-12-04T00:00:00Z fight", encoding="utf-8")
        g = runner.Guard("Owenheal", SHEEP_TREE, None, in_path=tmp / "in.json", log_dir=tmp / "logs",
                         legacy_files=[str(tmp / ".lock")])
        self.assertIsNone(g.legacy_running(0.0))


if __name__ == "__main__":
    unittest.main()
