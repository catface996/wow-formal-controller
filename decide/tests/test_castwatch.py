"""Tests of the events reads after the guard's own accepted casts (decide/castwatch.py; Supervisor msg_93b5c09eaa35,
narrowed msg_061f33073075; review fixes review-events-d-20261208 / msg_5cce61623b71 / msg_47c5b9dc2542): when a guard
reads, which "cast failed" line is the pending cast's, the clearing reads at the start and after a stop of the gate, the
back-off after failed reads, and what a failure cancels in the executor (Executor.cancel_cast) and in the trees
(shared.undo_failed_cast and each tree's own take-backs). The guard tests run the real way: a collector-shaped record
-> module 2 -> the guard -> its executor -> a fake game whose `events` answers the lines a test puts in game.lines.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest
from unittest import mock
from urllib.error import URLError

from decide import castwatch
from decide import execute
from decide import marks
from decide.context import Context
from decide.execute import Executor
from decide.tests import test_mage as TM
from decide.tests import test_paladin as TP
from decide.tests.party import Party, mob as pmob
from decide.tests.test_decide import FakeGame
from decide.tests.test_healer import DP, HEAL, PWS, RENEW, Sim, act, mob
from decide.trees import CAST_TIME
from decide.trees import healer, mage, paladin
from decide.trees import shared as S

BOUNCED = "cast failed: Renew (code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active)"


def lines_of(s):
    return [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines()]


def failed_lines(log):
    return [x for x in log if "cast_failed" in x and "ignored" not in x]


def fight(s, tank_hp=85):
    """The tank fights m1 next to Owenheal (nobody follows, no travel hold: the fight starts where they stand)."""
    s.mobs = [mob("m1", (6, 0, 0), attacking="Owentank")]
    s.set("Owentank", combat=True, hp=tank_hp, pos=(5, 0, 0))


# ---------------------------------------------------------------------------------------------------- the parts
class Parse(unittest.TestCase):
    def test_only_cast_failed_lines(self):
        got = castwatch.parse(["entered combat", BOUNCED, "chat:say:Owentank:hi", "cast failed: Heal (interrupted)",
                               "aggro: Mob switched from Owentank to Owenheal", "cast failed: Fireball (out_of_range)",
                               "Cast failed: Smite (facing)", "cast failed without a reason", None, 7])
        self.assertEqual(got, [
            {"spell": "Renew", "reason": "code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active"},
            {"spell": "Heal", "reason": "interrupted"}, {"spell": "Fireball", "reason": "out_of_range"},
            {"spell": "Smite", "reason": "facing"}])

    def test_kind_and_key(self):
        r = castwatch.parse([BOUNCED])[0]["reason"]
        self.assertEqual((castwatch.kind(r), castwatch.reason_key(r)), ("bounced", "aura_bounced"))
        self.assertEqual((castwatch.kind("interrupted"), castwatch.reason_key("interrupted")), ("interrupted", "interrupted"))
        self.assertEqual((castwatch.kind("out_of_range"), castwatch.reason_key("out_of_range")), ("other", "out_of_range"))
        self.assertEqual(castwatch.reason_key("line of sight"), "line_of_sight")
        self.assertEqual(castwatch.reason_key(""), "unknown")


class ExecutorParts(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.game = FakeGame(book={"spells": [
            {"id": 1, "name": "Renew", "rank": "Rank 1", "range": 40, "cooldown_ms": 0},
            {"id": 2, "name": "Desperate Prayer", "rank": "Rank 1", "range": 0, "cooldown_ms": 600000}]})
        self.ex = Executor("x", client_factory=self.game.client, clock=lambda: self.now[0])
        self.ex.load_spellbook()

    def test_read_events(self):
        self.game.lines = ["a", BOUNCED]
        self.assertEqual(self.ex.read_events(), (True, ["a", BOUNCED]))
        self.assertEqual(self.ex.read_events(), (True, []))               # the queue is consumed
        self.game.fail["events"] = "ERR not in world"
        ok, err = self.ex.read_events()
        self.assertEqual((ok, "not in world" in err, err.startswith("transport")), (False, True, False))
        del self.game.fail["events"]
        self.game.drop = 1
        ok, err = self.ex.read_events()
        self.assertEqual((ok, err.startswith("transport")), (False, True))
        self.assertIsNone(self.ex.client)                                  # the dropped session goes, as for a cast

    def test_a_timeout_keeps_the_session_for_the_next_cast(self):
        """Review item 2: an events answer that comes late is no broken session; the cast after it uses the same one
        (before: dropped, the cast opened a new session, 3 more requests every time the backend was slow)."""
        client, made = self.ex.client, self.game.made
        self.game.stall = 1
        ok, err = self.ex.read_events()
        self.assertEqual((ok, err.startswith("transport: TimeoutError")), (False, True))
        self.assertIs(self.ex.client, client)
        r = self.ex.execute({"do": "cast", "spell": "Renew", "target": "7"})
        self.assertEqual((r["ok"], self.game.made), (True, made), "no new session for the cast")
        self.game.stall = 1                                                # a cast's own timeout: dropped as before
        r = self.ex.execute({"do": "cast", "spell": "Renew", "target": "7"})
        self.assertEqual((r["ok"], r["why"], self.ex.client), (False, "transport", None))

    def test_what_counts_as_a_timeout(self):
        self.assertTrue(execute._timed_out(TimeoutError("timed out")))
        self.assertTrue(execute._timed_out(URLError(TimeoutError("timed out"))))   # urllib's wrap of a connect timeout
        self.assertFalse(execute._timed_out(ConnectionError("reset")))
        self.assertFalse(execute._timed_out(URLError("refused")))

    def test_unreadable_reply_and_dry_run(self):
        class Odd:
            def call(self, tool, **a):
                return "OK queued events" if tool == "events" else {"spells": []}
        ex = Executor("x", client_factory=lambda s: Odd(), clock=lambda: 1.0)
        ok, err = ex.read_events()
        self.assertEqual((ok, err.startswith("unreadable")), (False, True))
        dry = Executor("x", client_factory=self.game.client, clock=lambda: 1.0, dry_run=True)
        n = len(self.game.calls)
        self.assertIsNone(dry.read_events())
        self.assertEqual(len(self.game.calls), n, "a dry run sends nothing")

    def test_cancel_takes_back_the_own_cooldown_and_the_backstop(self):
        self.ex.unavailable["Desperate Prayer"] = 50.0   # an old mark, long run out
        r = self.ex.execute({"do": "cast", "spell": "Desperate Prayer"})
        self.assertTrue(r["ok"])
        self.assertFalse(self.ex.ready("Desperate Prayer"), "10 min from its acceptance")
        acc = self.ex.last_accept
        self.now[0] += 1.0
        self.assertEqual(self.ex.cancel_cast(acc), ["gcd_backstop", "own_cooldown"])
        self.assertTrue(self.ex.ready("Desperate Prayer"))
        self.assertEqual(self.ex.unavailable["Desperate Prayer"], 50.0)
        self.assertIsNone(self.ex.cast_ok_t)
        self.assertNotIn("Desperate Prayer", self.ex.cast_at)

    def test_cancel_leaves_what_came_after(self):
        self.ex.execute({"do": "cast", "spell": "Desperate Prayer"})
        acc = self.ex.last_accept
        self.now[0] += 1.0
        self.ex.execute({"do": "cast", "spell": "Renew", "target": "7"})   # a newer accepted cast: its backstop
        self.ex.unavailable["Desperate Prayer"] = 999.0                    # a refusal marked it since
        self.assertEqual(self.ex.cancel_cast(acc), [])
        self.assertEqual((self.ex.cast_ok_t, self.ex.unavailable["Desperate Prayer"]), (101.0, 999.0))
        self.assertEqual(self.ex.cancel_cast(None), [])

    def test_an_interrupted_bar_keeps_the_backstop(self):
        """Review item 4: the bar began, the global cooldown ran from its start: only the cooldown mark goes."""
        self.ex.execute({"do": "cast", "spell": "Desperate Prayer"})
        acc = self.ex.last_accept
        self.now[0] += 0.5
        self.assertEqual(self.ex.cancel_cast(acc, keep_gcd=True), ["own_cooldown"])
        self.assertEqual(self.ex.cast_ok_t, 100.0)
        self.assertTrue(self.ex.ready("Desperate Prayer"))


class StubEx:
    def __init__(self, *replies):
        self.replies, self.cancelled, self.reads, self.keep_gcd = list(replies), [], 0, []

    def read_events(self, timeout):
        self.reads += 1
        return self.replies.pop(0) if self.replies else (True, [])

    def cancel_cast(self, accept, now, keep_gcd=False):
        self.cancelled.append(accept)
        self.keep_gcd.append(keep_gcd)
        return ["own_cooldown"]


def ok_cast(spell, sid=1):
    return {"tool": "cast", "ok": True, "spell": spell, "spell_id": sid}


def synced(w, now):
    """The watch's clearing read at the guard's start (an empty queue), done: its next reads match (once the start's
    window is over: the classes on PastStart have none)."""
    w.check(StubEx(), now)
    assert w.unclean is None and not w.drain_due
    return w


class PastStart(unittest.TestCase):
    """Tests of the rounds after a guard's first seconds: castwatch.START_LINES_S (review-events-d-followup F1, no
    failure line matched in a read whose read before answered within it of the start) is 0 here, so a failure read in
    the first rounds counts as it would later; StartWindow and StaleLines test the window itself."""

    def setUp(self):
        patcher = mock.patch.object(castwatch, "START_LINES_S", 0.0)
        patcher.start()
        self.addCleanup(patcher.stop)


class Schedule(PastStart):
    """Supervisor msg_061f33073075: one read in the next round, one more in the middle of a cast bar >= 1.5 s."""

    def reads(self, bar, rounds, start=100.0):
        now = [start]
        w = synced(castwatch.CastWatch(lambda rec: None, lambda: now[0]), start)
        ex = StubEx()
        w.note(ok_cast("X"), start, bar, accept={"spell": "X"})
        out = []
        for dt in rounds:
            now[0] = start + dt
            n = ex.reads
            w.check(ex, now[0])
            out.append(ex.reads - n)
        return out

    def test_an_instant_once(self):
        self.assertEqual(self.reads(0.0, [1, 2, 3, 4]), [1, 0, 0, 0])

    def test_a_2_5_s_bar_twice(self):
        self.assertEqual(self.reads(2.5, [1, 2, 3, 4]), [1, 1, 0, 0])

    def test_a_1_5_s_bar_only_when_a_round_falls_in_its_second_half(self):
        self.assertEqual(self.reads(1.5, [1, 2, 3]), [1, 0, 0])            # 1 s rounds: the first read is the middle one
        self.assertEqual(self.reads(1.5, [0.5, 1.0, 1.5]), [1, 1, 0])      # half-second rounds

    def test_mid_read_not_before_the_middle(self):
        self.assertEqual(self.reads(3.0, [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]), [1, 0, 1, 0, 0, 0])

    def test_a_late_first_round_reads_nothing(self):
        self.assertEqual(self.reads(0.0, [castwatch.FIRST_READ_WITHIN_S + 0.5, 7]), [0, 0])

    def test_a_refusal_a_dry_run_and_other_actions_are_not_watched(self):
        w = synced(castwatch.CastWatch(lambda rec: None, lambda: 101.0), 99.0)
        for r in ({"tool": "cast", "ok": False, "why": "target"}, {"tool": "cast", "ok": None, "dry_run": True},
                  {"tool": "move_to", "ok": True}, None):
            w.note(r, 100.0, 0.0)
        ex = StubEx()
        w.check(ex, 101.0)
        self.assertEqual((ex.reads, w.pending), (0, None))

    def test_a_found_failure_ends_the_reads(self):
        now = [100.0]
        w = synced(castwatch.CastWatch(lambda rec: None, lambda: now[0]), 100.0)
        ex = StubEx((True, ["cast failed: X (interrupted)"]))
        w.note(ok_cast("X"), 100.0, 2.5, accept={"spell": "X"})
        now[0] = 101.0
        f = w.check(ex, 101.0)
        self.assertEqual((f["spell"], f["kind"], f["read"], f["cancelled"], f["after_s"]),
                         ("X", "interrupted", "first", ["own_cooldown"], 1.0))
        self.assertEqual(ex.keep_gcd, [True], "interrupted: the executor keeps its global cooldown backstop")
        now[0] = 102.0
        w.check(ex, 102.0)
        self.assertEqual(ex.reads, 1, "no mid read after the failure was found")


class Matching(PastStart):
    def setUp(self):
        super().setUp()
        self.now = [100.0]
        self.logged = []
        self.w = synced(castwatch.CastWatch(self.logged.append, lambda: self.now[0]), 100.0)

    def at(self, t):
        self.now[0] = t
        return t

    def test_another_spell_is_not_the_pending_casts(self):
        self.w.note(ok_cast("Renew"), 100.0, 0.0, accept={"spell": "Renew"})
        ex = StubEx((True, ["cast failed: Heal (interrupted)", "entered combat"]))
        self.assertIsNone(self.w.check(ex, self.at(101.0)))
        self.assertEqual(ex.cancelled, [])
        self.assertEqual(self.logged, [{"cast_failed": "Heal", "reason": "interrupted", "ignored": "not_pending",
                                        "pending": "Renew", "read": "first"}])

    def test_a_line_an_earlier_bar_of_the_same_spell_may_have_sent_is_ambiguous(self):
        """Heal at 100 (2.5 s bar, read at 101 and 102), Heal again at 103: its first read (103-104) may hold the first
        Heal's end-of-bar failure (100 + 2.5 + slack > 102): not taken; its mid read (104-105) is its own."""
        ex = StubEx((True, []), (True, []), (True, ["cast failed: Heal (out_of_range)"]),
                    (True, ["cast failed: Heal (interrupted)"]))
        self.w.note(ok_cast("Heal"), 100.0, 2.5, accept={"spell": "Heal", "n": 1})
        self.w.check(ex, self.at(101.0))
        self.w.check(ex, self.at(102.0))
        self.w.note(ok_cast("Heal"), self.at(103.0), 2.5, accept={"spell": "Heal", "n": 2})
        self.assertIsNone(self.w.check(ex, self.at(104.0)))
        self.assertEqual(self.logged[-1]["ignored"], "ambiguous")
        f = self.w.check(ex, self.at(105.0))
        self.assertEqual((f["read"], f["kind"]), ("mid", "interrupted"))
        self.assertEqual(ex.cancelled, [{"spell": "Heal", "n": 2}])

    def test_an_instant_long_before_is_no_doubt(self):
        ex = StubEx((True, []), (True, [BOUNCED]))
        self.w.note(ok_cast("Renew"), 100.0, 0.0, accept={"spell": "Renew"})
        self.w.check(ex, self.at(101.0))
        self.w.note(ok_cast("Renew"), self.at(103.0), 0.0, accept={"spell": "Renew"})
        self.assertEqual(self.w.check(ex, self.at(104.0))["kind"], "bounced")
        self.assertEqual(ex.keep_gcd, [False])

    def test_a_cast_lost_in_transport_may_still_send_its_line(self):
        ex = StubEx((True, ["cast failed: Renew (out_of_range)"]))
        self.w.note({"tool": "cast", "ok": False, "why": "transport", "tried": [{"spell": "Renew", "why": "transport"}]},
                    100.0, 0.0)
        self.w.note(ok_cast("Renew"), self.at(100.2), 0.0, accept={"spell": "Renew"})
        self.assertIsNone(self.w.check(ex, self.at(101.0)))
        self.assertEqual(self.logged[-1]["ignored"], "ambiguous")

    def test_one_failure_a_read_and_the_counts(self):
        ex = StubEx((True, [BOUNCED, BOUNCED]))
        self.w.note(ok_cast("Renew"), 100.0, 0.0, accept={"spell": "Renew"})
        self.assertEqual(self.w.check(ex, self.at(101.0))["key"], "aura_bounced")
        self.assertEqual(len(ex.cancelled), 1)
        self.assertEqual(self.logged[-1]["ignored"], "repeat")
        st = self.w.take_stats()
        self.assertEqual(st, {"calls": 2, "errors": 0, "matched": {"aura_bounced": 1}, "ignored": 1, "expired": 0,
                              "drains": 1, "skipped": 0}, "the start's clearing read counted too")
        self.assertIsNone(self.w.take_stats(), "reset once taken")


class Clearing(PastStart):
    """Review item 1 (Supervisor msg_5cce61623b71): lines of unknown age (left in the queue before the guard started, or
    sent while a stop of the gate held its rounds: another hand's casts) never count for a new cast. Only a stop of
    more than STOP_DRAIN_MIN_S drains (Supervisor msg_b58c6bbc6e8c item 1)."""

    def setUp(self):
        super().setUp()
        self.now = [100.0]
        self.logged = []
        self.w = castwatch.CastWatch(self.logged.append, lambda: self.now[0])

    def test_at_the_start_one_read_without_a_cast_and_its_lines_match_nothing(self):
        ex = StubEx((True, ["cast failed: Heal (interrupted)", "entered combat"]))
        self.assertIsNone(self.w.check(ex, 100.0))
        self.assertEqual(ex.reads, 1, "read in the first round, no cast needed")
        self.assertEqual(self.logged, [{"events": "drained", "why": "start", "lines": 2,
                                        "failures": [{"spell": "Heal", "key": "interrupted"}]}])
        self.w.check(ex, 101.0)
        self.assertEqual(ex.reads, 1, "once")
        self.w.note(ok_cast("Heal"), 101.0, 2.5, accept={"spell": "Heal"})
        ex.replies = [(True, ["cast failed: Heal (interrupted)"])]
        self.now[0] = 102.0
        self.assertEqual(self.w.check(ex, 102.0)["kind"], "interrupted", "lines after the clearing read count")

    def test_an_empty_queue_logs_nothing(self):
        self.w.check(StubEx(), 100.0)
        self.assertEqual((self.logged, self.w.take_stats()["drains"]), ([], 1))

    def test_after_a_stop_the_cast_of_before_is_dropped_and_the_queue_cleared(self):
        synced(self.w, 100.0)
        self.w.note(ok_cast("Heal"), 100.0, 2.5, accept={"spell": "Heal"})
        self.assertTrue(self.w.stop_ended(10.0))          # e.g. paused_legacy for a while, then a normal round
        self.assertIsNone(self.w.pending)
        ex = StubEx((True, ["cast failed: Heal (interrupted)"]))   # an old script's Heal during the stop
        self.now[0] = 101.0
        self.assertIsNone(self.w.check(ex, 101.0))
        self.assertEqual((ex.reads, ex.cancelled, self.logged[-1]["why"]), (1, [], "stop"))
        self.w.check(ex, 102.0)
        self.assertEqual(ex.reads, 1, "nothing more to read")

    def test_a_stop_of_3_s_or_less_is_no_drain_and_keeps_the_pending_cast(self):
        """Supervisor msg_b58c6bbc6e8c item 1: a 2 s stop (two "unreadable" rounds) is a late round: no clearing read,
        the Heal of before it keeps its first read (within FIRST_READ_WITHIN_S) and its failure counts; 3.0 s too
        ("more than 3 s" drains); a 4 s one drains as before."""
        self.assertEqual(castwatch.STOP_DRAIN_MIN_S, 3.0)
        for lasted, drains in ((2.0, False), (3.0, False), (4.0, True)):
            self.logged.clear()
            w = synced(castwatch.CastWatch(self.logged.append, lambda: self.now[0]), 100.0)
            w.note(ok_cast("Heal"), 100.0, 2.5, accept={"spell": "Heal"})
            self.assertEqual(w.stop_ended(lasted), drains, lasted)
            self.assertEqual((w.pending is None, w.unclean, w.drain_due), (drains, "stop" if drains else None, drains))
            ex = StubEx((True, ["cast failed: Heal (out of range)"]))
            self.now[0] = 100.0 + lasted + 0.5
            f = w.check(ex, self.now[0])
            self.assertEqual((ex.reads, f is None), (1, drains), lasted)
            if drains:
                self.assertEqual(self.logged[-1]["why"], "stop")
            else:
                self.assertEqual((f["read"], f["key"], ex.cancelled), ("first", "out_of_range", [{"spell": "Heal"}]))
            self.assertEqual(w.take_stats()["drains"], 2 if drains else 1, "the start's + this stop's")

    def test_a_short_stop_leaves_the_starts_drain_due(self):
        w = castwatch.CastWatch(self.logged.append, lambda: self.now[0])
        self.assertFalse(w.stop_ended(1.0))               # the guard started in a one-round stop
        self.assertEqual((w.unclean, w.drain_due), ("start", True))
        ex = StubEx((True, ["cast failed: Heal (interrupted)"]))
        w.check(ex, 101.0)
        self.assertEqual((ex.reads, self.logged[-1]["why"]), (1, "start"))

    def test_a_full_answer_makes_the_next_due_read_clear_too_without_an_extra_call(self):
        full = [f"line {k}" for k in range(castwatch.MAX_LINES - 1)] + ["cast failed: Heal (interrupted)"]
        ex = StubEx((True, full), (True, ["cast failed: Heal (interrupted)"]), (True, ["cast failed: Heal (interrupted)"]))
        self.w.check(ex, 100.0)
        self.assertEqual(self.w.unclean, "full")
        for t in (101.0, 102.0, 103.0):
            self.w.check(ex, t)
        self.assertEqual(ex.reads, 1, "no read without a cast")
        self.w.note(ok_cast("Heal"), 103.0, 0.0, accept={"spell": "Heal"})
        self.now[0] = 104.0
        self.assertIsNone(self.w.check(ex, 104.0), "the cast's read only clears: more old lines may have waited")
        self.assertEqual((ex.reads, self.logged[-1]["why"], self.logged[-1]["pending"]), (2, "full", "Heal"))
        self.w.note(ok_cast("Heal"), 105.0, 0.0, accept={"spell": "Heal"})
        self.now[0] = 106.0
        self.assertEqual(self.w.check(ex, 106.0)["spell"], "Heal")

    def test_the_guard_clears_at_its_start_and_when_a_stop_of_the_gate_ends(self):
        """The runner: Guard.step calls stop_ended when an observe ends (every stop of the gate), with how long the
        stop lasted."""
        s = Sim()
        calls = []
        s.guard.watch.stop_ended = lambda lasted: calls.append((s.now[0], lasted)) or False
        fight(s)
        s.round()
        s.party["Owenheal"] = {**s.party["Owenheal"], "ok": False, "error": "timeout"}
        s.round()
        self.assertEqual(calls, [])
        s.set("Owenheal", hp=100)
        s.round()
        self.assertEqual(calls, [(1002.0, 1.0)])
        end = [x for x in lines_of(s) if x.get("observe") == "end"]
        self.assertEqual([(x["was"], x["after_s"], x["pause_s"], x["drain"]) for x in end], [("unreadable", 1.0, 1.0, False)])

    def test_a_stop_through_several_kinds_counts_from_its_first_round(self):
        """Flying 3 rounds, then one "unreadable" round: the observe end's after_s is the last kind's 1 s, the stop
        lasted 4 s: it drains (observe_since starts again with each kind; pause_since does not)."""
        s = Sim()
        fight(s)
        s.round()                                         # 1000: the start's drain, Renew accepted
        for _ in range(3):
            s.party["Owenheal"]["flying"] = True
            self.assertEqual(s.round()["observe"], "flying")
        s.party["Owenheal"] = {**s.party["Owenheal"], "flying": False, "ok": False, "error": "timeout"}
        self.assertEqual(s.round()["observe"], "unreadable")
        s.set("Owenheal", hp=100)
        s.game.lines = [BOUNCED]
        s.round()                                         # 1005
        end = [x for x in lines_of(s) if x.get("observe") == "end"][-1]
        self.assertEqual((end["was"], end["after_s"], end["pause_s"], end["drain"]), ("unreadable", 1.0, 4.0, True))
        self.assertEqual([x["why"] for x in lines_of(s) if x.get("events") == "drained"], ["stop"])


class Backoff(unittest.TestCase):
    """Review item 2: a failed read stops the reads for READ_BACKOFF_S, doubled with each failure in a row up to
    READ_BACKOFF_MAX_S; a read that answers ends it (and, the lines of the failed one being of unknown age, clears)."""

    def setUp(self):
        self.now = [100.0]
        self.logged = []
        self.w = synced(castwatch.CastWatch(self.logged.append, lambda: self.now[0]), 100.0)

    def cast_and_read(self, ex, t):
        """A cast accepted at t, its round 1 s later: -> True when that round read events."""
        self.w.note(ok_cast("Renew"), t, 0.0, accept={"spell": "Renew"})
        self.now[0] = t + 1.0
        n = ex.reads
        self.w.check(ex, t + 1.0)
        return ex.reads > n

    def test_failures_in_a_row_back_off_longer_then_reads_resume(self):
        ex = StubEx(*[(False, "transport: TimeoutError: timed out")] * 3)
        reads = [t for t in range(100, 700, 2) if self.cast_and_read(ex, float(t))]
        # fails at 101 (30 s), 131 (60 s), 191 (120 s); answers at 311 (clears); then every cast is read
        self.assertEqual(reads[:5], [100, 130, 190, 310, 312], reads[:6])
        self.assertEqual([x["backoff_s"] for x in self.logged if x.get("events") == "read_error"], [30.0, 60.0, 120.0])
        st = self.w.take_stats()
        self.assertEqual((st["errors"], st["skipped"]), (3, 14 + 29 + 59))

    def test_the_cap(self):
        ex = StubEx(*[(False, "ERR not in world")] * 9)
        t = 100.0
        for _ in range(9):
            self.w.backoff_until = None          # skip the waits: only the lengths count here
            self.cast_and_read(ex, t)
            t += 2.0
        waits = [x["backoff_s"] for x in self.logged if x.get("events") == "read_error"]
        self.assertEqual(waits, [30.0, 60.0, 120.0, 240.0, 300.0, 300.0, 300.0, 300.0, 300.0])

    def test_the_first_read_after_a_failure_matches_nothing_then_the_next_does(self):
        ex = StubEx((False, "transport: TimeoutError"), (True, ["cast failed: Renew (out of range)"]),
                    (True, ["cast failed: Renew (out of range)"]))
        self.assertTrue(self.cast_and_read(ex, 100.0))
        self.assertEqual(self.w.unclean, "read_error")
        self.assertTrue(self.cast_and_read(ex, 140.0))
        self.assertEqual((ex.cancelled, self.logged[-1]["why"]), ([], "read_error"))
        self.assertTrue(self.cast_and_read(ex, 142.0))
        self.assertEqual(len(ex.cancelled), 1)

    def test_a_clearing_read_that_fails_is_tried_again_after_the_back_off(self):
        ex = StubEx((False, "ERR not in world"), (True, []))
        w = castwatch.CastWatch(self.logged.append, lambda: self.now[0])
        w.check(ex, 100.0)
        for t in range(101, 130):
            w.check(ex, float(t))
        self.assertEqual(ex.reads, 1)
        w.check(ex, 130.0)
        self.assertEqual((ex.reads, w.unclean, w.drain_due), (2, None, False))

    def test_a_read_that_answers_ends_the_back_off(self):
        """After a failure, a read that answers: the next failure waits READ_BACKOFF_S again, not twice as long."""
        ex = StubEx((False, "ERR busy"), (True, []), (False, "ERR busy"))
        self.cast_and_read(ex, 100.0)                     # fails: 30 s
        self.cast_and_read(ex, 140.0)                     # answers
        self.cast_and_read(ex, 150.0)                     # fails again
        self.assertEqual([x["backoff_s"] for x in self.logged if x.get("events") == "read_error"], [30.0, 30.0])

    def test_a_read_slot_in_the_back_off_goes_by_once(self):
        ex = StubEx((False, "ERR busy"))
        self.cast_and_read(ex, 100.0)
        self.w.note(ok_cast("Heal"), 110.0, 2.5, accept={"spell": "Heal"})
        for t in (111.0, 112.0, 113.0, 114.0):
            self.w.check(ex, t)
        self.assertEqual((ex.reads, self.w.take_stats()["skipped"]), (1, 2), "its first and its mid read, once each")

    def test_the_guard_reads_no_events_during_the_back_off(self):
        """A guard whose events calls fail: one failed call, then none for 30 s while it keeps casting."""
        s = Sim()
        fight(s, tank_hp=50)
        s.round()                                         # the start's clearing read, then a cast
        s.game.fail["events"] = "ERR server busy"
        times = []
        for _ in range(110):
            n, t = s.game.reads(), s.now[0]
            s.round()
            if s.game.reads() > n:
                times.append(t - 1000.0)
        casts = sum(1 for c in s.game.acts() if c[0] == "cast")
        self.assertGreater(casts, 20, "it kept casting")
        self.assertEqual(times[0], 1.0)
        self.assertTrue(31.0 <= times[1] <= 36.0, times)  # the first read due after 30 s
        self.assertTrue(times[1] + 60.0 <= times[2] <= times[1] + 65.0, times)
        self.assertEqual(len(times), 3)


class TreeWaits(unittest.TestCase):
    """shared.undo_failed_cast: the waits learn_common set for THIS cast, nothing else."""

    def ctx(self, memory, failed, now=100.5):
        me = {"id": "2137", "state": "alive", "pos": [0.0, 0.0, 0.0], "map": 0}
        info = {"self": "Owenheal", "indicators": {"members": {"Owenheal": me}}, "collected": {"members": {}, "mobs": []}}
        return Context(info, memory, now=now, cast_failed=failed)

    def learn(self, memory, t=100.0, bar=0.0, result=None):
        c = self.ctx(memory, None, now=t)
        res = result or {"ok": True, "tool": "cast", "spell": "Heal", "spell_id": None, "args": {"spell": 1}}
        S.learn_common(c, {"action": {"do": "cast", "spell": 1}, "result": res, "t": t}, lambda e: bar)

    def test_gcd_and_bar_back_to_before(self):
        m = {"gcd_until": 99.0, "busy_until": 98.0}
        self.learn(m, bar=2.5)
        self.assertEqual((m["gcd_until"], m["busy_until"]), (101.5, 102.5))
        c = self.ctx(m, {"t": 100.0})
        self.assertEqual(S.undo_failed_cast(c), ["gcd", "cast_bar"])
        self.assertEqual((m["gcd_until"], m["busy_until"], c.flags["cast_undone"]), (99.0, 98.0, ["gcd", "cast_bar"]))
        self.assertNotIn("cast_wait", m)
        self.assertEqual(S.undo_failed_cast(self.ctx(m, {"t": 100.0})), [], "once")

    def test_an_interrupted_bar_keeps_its_global_cooldown(self):
        """Review item 4: the bar began, the global cooldown ran from its start; only the bar goes."""
        m = {"gcd_until": 99.0}
        self.learn(m, bar=2.5)
        c = self.ctx(m, {"t": 100.0, "kind": "interrupted"})
        self.assertEqual(S.undo_failed_cast(c), ["cast_bar"])
        self.assertEqual((m["gcd_until"], "busy_until" in m), (101.5, False))

    def test_the_cast_and_its_target_for_the_trees(self):
        m = {}
        c = self.ctx(m, None, now=100.0)
        S.learn_common(c, {"action": {"do": "cast", "spell": 1, "target": "77"}, "t": 100.0,
                           "result": {"ok": True, "tool": "cast", "spell": "Heal", "args": {"spell": 1, "target": "77"}}})
        c = self.ctx(m, {"t": 100.0, "kind": "other", "spell": "Heal"})
        S.undo_failed_cast(c)
        self.assertEqual(c.flags["cast_undo"], {"spell": "Heal", "target": "77", "t": 100.0, "kind": "other",
                                                "repeat": False})
        self.assertEqual(S.failed_cast(c, "Heal"), c.flags["cast_undo"])
        self.assertIsNone(S.failed_cast(c, "Renew"), "another spell")
        c.flags["cast_undo"]["kind"] = "bounced"
        self.assertIsNone(S.failed_cast(c, "Heal"), "a bounce: it counts as on")
        S.undo_note(c, "x")
        self.assertEqual(c.flags["cast_undone"][-1], "x")

    def test_a_reported_hold_stays(self):
        m = {}
        refused = {"ok": False, "tool": "cast", "error": "no spell was cast",
                   "tried": [{"spell": "Heal", "ok": False, "why": "gcd", "error": "ERR on the global cooldown (1900 ms left)"}]}
        self.learn(m, t=100.0)                             # the cast, accepted: 101.5
        self.learn(m, t=100.5, result=refused)             # then a refusal named 1.9 s: hold to 102.4
        S.undo_failed_cast(self.ctx(m, {"t": 100.0}, now=100.6))
        self.assertAlmostEqual(m["gcd_until"], 102.4)
        m = {}
        self.learn(m, t=99.8, result=refused)              # a hold from before the cast stays too (101.7)
        self.learn(m, t=100.0)
        S.undo_failed_cast(self.ctx(m, {"t": 100.0}))
        self.assertAlmostEqual(m["gcd_until"], 101.7)

    def test_another_cast_is_left_alone(self):
        m = {}
        self.learn(m, t=100.0)
        self.assertEqual(S.undo_failed_cast(self.ctx(m, {"t": 99.0})), [])
        self.assertEqual(m["gcd_until"], 101.5)
        self.assertEqual(S.undo_failed_cast(self.ctx(m, None)), [])
        self.assertNotIn("cast_undo", self.ctx(m, None).flags)

    # ---- the second failure in a row (Supervisor msg_b58c6bbc6e8c item 2, review-events-d-followup F2)
    def cast(self, m, t, spell="Renew", target="77", ok=True):
        c = self.ctx(m, None, now=t)
        res = ({"ok": True, "tool": "cast", "spell": spell, "args": {"spell": 1, "target": target}} if ok else
               {"ok": False, "tool": "cast", "why": "target", "error": "ERR out of range",
                "tried": [{"spell": spell, "ok": False, "why": "target", "target": target}]})
        with mock.patch.object(c, "spell", lambda sid: {"name": spell}):
            S.learn_common(c, {"action": {"do": "cast", "spell": 1, "target": target}, "result": res, "t": t})

    def fail(self, m, t, kind="other", now=None):
        c = self.ctx(m, {"t": t, "kind": kind}, now=now or t + 1.0)
        S.undo_failed_cast(c)
        return c.flags["cast_undo"]["repeat"]

    def test_the_second_failure_in_a_row_is_a_repeat(self):
        m = {}
        self.cast(m, 100.0)
        self.assertFalse(self.fail(m, 100.0), "the first one")
        self.cast(m, 101.0)
        self.assertTrue(self.fail(m, 101.0), "the next accepted cast of it on him failed too")
        self.cast(m, 105.0)
        self.assertTrue(self.fail(m, 105.0), "and the third")

    def test_what_ends_the_row(self):
        cases = {
            "a bounce between": [("cast", 100.0), ("fail", 100.0), ("cast", 101.0), ("bounce", 101.0), ("cast", 102.0)],
            "one that landed between (no failure read)": [("cast", 100.0), ("fail", 100.0), ("cast", 101.0),
                                                          ("cast", 103.0)],
            "more than REPEAT_FAIL_S": [("cast", 100.0), ("fail", 100.0), ("cast", 110.5)],
            "another target": [("cast", 100.0), ("fail", 100.0), ("cast", 101.0, "Renew", "78")],
            "another spell": [("cast", 100.0), ("fail", 100.0), ("cast", 101.0, "Power Word: Shield")],
        }
        self.assertEqual(S.REPEAT_FAIL_S, 10.0)
        for why, steps in cases.items():
            m = {}
            for step in steps:
                if step[0] == "cast":
                    self.cast(m, step[1], *step[2:])
                else:
                    self.fail(m, step[1], kind="bounced" if step[0] == "bounce" else "other")
            self.assertFalse(self.fail(m, steps[-1][1]), why)
        m = {}                                             # 10 s: still in a row
        self.cast(m, 100.0)
        self.fail(m, 100.0)
        self.cast(m, 110.0)
        self.assertTrue(self.fail(m, 110.0))

    def test_a_refusal_between_keeps_the_row_and_a_bounce_is_never_one(self):
        m = {}
        self.cast(m, 100.0)
        self.fail(m, 100.0)
        self.cast(m, 101.0, ok=False)                      # refused up front: nothing accepted, nothing landed
        self.cast(m, 102.0)
        self.assertTrue(self.fail(m, 102.0))
        m = {}
        self.cast(m, 100.0)
        self.fail(m, 100.0)
        self.cast(m, 101.0)
        self.assertFalse(self.fail(m, 101.0, kind="bounced"))

    def test_old_records_go(self):
        m = {}
        for k in range(30):                                # one cast and failure on each of 30 targets, 1 s apart
            self.cast(m, 100.0 + k, target=str(k))
            self.fail(m, 100.0 + k)
        self.assertLessEqual(len(m["cast_last"]), 11)
        self.assertLessEqual(len(m["cast_fails"]), 11)


# ---------------------------------------------------------------------------------------------------- the guard
class HealerGuard(PastStart):
    def test_a_bounced_renew_leaves_no_gcd_wait_and_is_not_cast_again_at_once(self):
        got = {}
        for bounce in (False, True):
            s = Sim()
            fight(s)
            s.set("Owenfrost", hp=70, pos=(3, 0, 0))       # below his Renew line too: next after the tank
            d = s.round()
            self.assertEqual((act(d)["spell"], act(d)["target"]), (RENEW, "2136"))
            if bounce:
                s.game.lines = ["entered combat", BOUNCED]
            d = s.round()
            got[bounce] = (act(d).get("do"), act(d).get("target"), d["by"])
            if bounce:
                self.assertLessEqual(s.guard.memory["gcd_until"], s.now[0] - 1.0, "no global cooldown left")
                self.assertIn("2136", s.guard.memory["renew"], "his Renew still counts as on")
                for _ in range(4):                          # not again on the tank for a while
                    a = act(s.round())
                    self.assertFalse(a.get("spell") == RENEW and a.get("target") == "2136", a)
                line = failed_lines(lines_of(s))
                self.assertEqual(len(line), 1)
                self.assertEqual((line[0]["cast_failed"], line[0]["kind"], line[0]["read"], line[0]["cancelled"]),
                                 ("Renew", "bounced", "first", ["gcd_backstop", "gcd"]))
        self.assertEqual(got[False], (None, None, "Owenheal/C_fight/C4_heal"), "without it: waits the GCD")
        self.assertEqual(got[True][:2], ("cast", "2138"), "with it: renews the mage this round")

    def test_an_interrupted_heal_frees_c0_casting(self):
        got = {}
        for cut in (False, True):
            s = Sim()
            s.guard.cast_time = CAST_TIME["Owenheal"]
            fight(s, tank_hp=50)
            d = s.round()
            self.assertEqual(act(d)["spell"], HEAL)
            self.assertEqual(s.round()["by"], "Owenheal/C_fight/C0_casting")   # read 1: nothing yet
            if cut:
                s.game.lines = ["cast failed: Heal (interrupted)"]
            d = s.round()                                                      # read 2, mid-bar
            got[cut] = (act(d).get("spell"), d["by"])
            self.assertEqual(s.game.reads(), 3, "the start's clearing read, then the Heal's two")
        self.assertEqual(got[False], (None, "Owenheal/C_fight/C0_casting"))
        self.assertEqual(got[True], (HEAL, "Owenheal/C_fight/C4_heal"), "cast again at once")

    def test_a_bar_interrupted_in_its_first_second_keeps_the_global_cooldown(self):
        """Review item 4: Heal at 1000 (2.5 s bar, the tree's global cooldown to 1001.5), interrupted, read at 1001:
        the bar's wait goes, its global cooldown (the tree's and the executor's backstop) stays; Heal again at 1002."""
        s = Sim()
        s.guard.cast_time = CAST_TIME["Owenheal"]
        fight(s, tank_hp=50)
        self.assertEqual(act(s.round())["spell"], HEAL)
        ok_t = s.ex.cast_ok_t
        s.game.lines = ["cast failed: Heal (interrupted)"]
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C4_heal"), "no cast bar wait, the GCD runs")
        self.assertEqual(s.ex.cast_ok_t, ok_t)
        self.assertNotIn("busy_until", s.guard.memory)
        self.assertEqual(failed_lines(lines_of(s))[0]["cancelled"], ["cast_bar"])
        self.assertEqual(act(s.round()).get("spell"), HEAL)

    def test_a_failed_desperate_prayer_is_not_locked_ten_minutes(self):
        s = Sim()
        fight(s)
        s.set("Owenheal", hp=15, combat=True, attackers=["m1"])
        d = s.round()
        self.assertEqual(act(d)["spell"], DP)
        self.assertFalse(s.ex.ready("Desperate Prayer"))
        s.game.lines = ["cast failed: Desperate Prayer (silenced)"]
        d = s.round()
        self.assertEqual(act(d)["spell"], DP, "free again, and the global cooldown is over: cast again at once")
        self.assertEqual(failed_lines(lines_of(s))[0]["cancelled"], ["gcd_backstop", "own_cooldown", "gcd"])

    def test_a_shield_failed_out_of_range_is_cast_again_at_once(self):
        """Supervisor msg_5cce61623b71: no 15 s without a shield for him (nor a Weakened Soul assumed)."""
        s = Sim()
        fight(s, tank_hp=15)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (PWS, "2136"))
        s.game.lines = ["cast failed: Power Word: Shield (out of range)"]
        d = s.round()
        self.assertEqual((act(d).get("spell"), act(d).get("target")), (PWS, "2136"))
        line = failed_lines(lines_of(s))[0]
        self.assertEqual(line["cancelled"], ["gcd_backstop", "own_cooldown", "gcd", "shield_timer"])
        self.assertNotIn("repeat", line, "the first failure: cast again at once, as before")

    def test_a_shield_failing_twice_in_a_row_waits_3_s_and_heals_meanwhile(self):
        """Supervisor msg_b58c6bbc6e8c item 2 (review-events-d-followup F2): the server accepts the shield on the tank at
        15 % and then reports it failed, every time. The first failure: shield again at once (1001); the second
        (read 1002): his shield timer ends 3 s from now (1005) instead of going, so C2 heals him with Heal meanwhile
        (before: a shield every round, no Heal); at 1005 the shield again, the third failure waits 3 s again."""
        s = Sim()
        fight(s, tank_hp=15)
        seq = []
        for _ in range(8):
            d = s.round()
            a = act(d)
            seq.append((round(s.now[0] - 1.0 - 1000.0), a.get("spell"), a.get("target")))
            if a.get("spell") == PWS:
                s.game.lines = ["cast failed: Power Word: Shield (out of range)"]
        shields = [t for t, sp, tg in seq if sp == PWS and tg == "2136"]
        self.assertEqual(shields[:3], [0, 1, 5], seq)
        self.assertIn((2, HEAL, "2136"), seq, "the round of the second failure heals him instead")
        lines = failed_lines(lines_of(s))
        self.assertEqual([x.get("repeat", False) for x in lines[:3]], [False, True, True])
        second = lines[1]
        self.assertEqual((second["wait_s"], second["waited"]), (3.0, ["shield_timer"]))
        self.assertNotIn("shield_timer", second["cancelled"], "not taken back: it waits")
        self.assertAlmostEqual(s.guard.memory["shield"]["2136"], 1006.0 - healer.SHIELD_EVERY_S + 3.0)

    def test_a_renew_failing_twice_in_a_row_waits_3_s(self):
        s = Sim()
        fight(s)
        s.round()                                           # Renew on the tank at 85 %
        for t in (1001.0, 1002.0):
            s.game.lines = ["cast failed: Renew (line of sight)"]
            d = s.round()
        self.assertNotEqual((act(d).get("spell"), act(d).get("target")), (RENEW, "2136"), "the second: not again now")
        self.assertAlmostEqual(s.guard.memory["renew"]["2136"], 1002.0 - healer.RENEW_EVERY_S + 3.0)
        line = failed_lines(lines_of(s))[-1]
        self.assertEqual((line["repeat"], line["wait_s"], line["waited"]), (True, 3.0, ["renew_timer"]))
        got = [act(s.round()) for _ in range(4)]            # 1003-1006: Renew on him from 1005
        self.assertEqual([round(s.now[0] - 4 + k) for k, a in enumerate(got)
                          if a.get("spell") == RENEW and a.get("target") == "2136"][:1], [1005])

    def test_a_failed_shadow_word_pain_drops_its_dot_mark(self):
        """Supervisor msg_777e679c135d (review-events-d-followup F3): the dot mark goes (data/marks: the mage may sheep
        the mob), and its own 18 s timer, so it may dot the mob again; a bounce keeps both; the second failure in a row
        drops the mark all the same, the timer ends in 3 s."""
        from decide.tests.test_healer import SWP
        got = {}
        for line in ("cast failed: Shadow Word: Pain (line of sight)", "cast failed: Shadow Word: Pain (code 7 "
                     "SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active)"):
            s = Sim()
            s.set("Owentank", combat=True, pos=(10, 0, 0))
            s.mobs = [mob("m1", (11, 0, 0), attacking="Owentank")]
            for _ in range(3):
                s.round()
            d = s.round()
            self.assertEqual((act(d)["spell"], act(d)["target"]), (SWP, "m1"))
            s.game.lines = [line]
            d = s.round()
            got["sight" if "sight" in line else "bounce"] = ("m1" in marks.read_all(s.now[0], s.guard.marks_dir).get("dot", {}),
                              "m1" in s.guard.memory.get("swp", {}), act(d).get("spell"),
                              (failed_lines(lines_of(s)) or [{}])[0].get("cancelled"))
            if "sight" in line:                             # cast again at once: fails again, the second in a row
                s.game.lines = [line]
                s.round()
                last = failed_lines(lines_of(s))[-1]
                self.assertEqual((last["repeat"], last["waited"], "dot_mark" in last["cancelled"]),
                                 (True, ["swp_timer"], True))
                self.assertNotIn("m1", marks.read_all(s.now[0], s.guard.marks_dir).get("dot", {}))
                self.assertAlmostEqual(s.guard.memory["swp"]["m1"], s.now[0] - 1.0 - healer.SWP_EVERY_S + 3.0)
        self.assertEqual(got["sight"],
                         (False, False, SWP, ["gcd_backstop", "gcd", "dot_mark", "swp_timer"]), "dotted again at once")
        self.assertEqual(got["bounce"][:2], (True, True), "a bounce: it counts as on")

    def test_a_renew_failed_out_of_sight_is_cast_again_at_once_a_bounced_one_not(self):
        got = {}
        for line in ("cast failed: Renew (line of sight)", BOUNCED):
            s = Sim()
            fight(s)
            s.set("Owenfrost", hp=70, pos=(3, 0, 0))
            self.assertEqual(act(s.round())["target"], "2136")
            s.game.lines = [line]
            d = s.round()
            got[line] = (act(d).get("spell"), act(d).get("target"), "2136" in s.guard.memory.get("renew", {}))
        self.assertEqual(got["cast failed: Renew (line of sight)"], (RENEW, "2136", False), "his timer went")
        self.assertEqual(got[BOUNCED], (RENEW, "2138", True), "he has one: the next in line")

    def test_a_short_stop_keeps_the_pending_cast_watched(self):
        """Supervisor msg_b58c6bbc6e8c item 1, the guard: Renew at 1000, two "unreadable" rounds (1001, 1002), through
        at 1003 (a 2 s stop): no clearing read; the Renew's first read (3 s after it) finds its bounce and counts it.
        Four rounds (a 4 s stop): a drain, the Renew is no longer watched."""
        got = {}
        for rounds in (2, 4):
            s = Sim()
            fight(s)
            s.set("Owenfrost", hp=70, pos=(3, 0, 0))
            d = s.round()
            self.assertEqual((act(d).get("spell"), act(d).get("target")), (RENEW, "2136"))
            s.party["Owenheal"] = {**s.party["Owenheal"], "ok": False, "error": "timeout"}
            for _ in range(rounds):
                self.assertEqual(s.round()["observe"], "unreadable")
            s.set("Owenheal", hp=100)
            s.game.lines = [BOUNCED]
            s.round()
            log = lines_of(s)
            got[rounds] = (s.game.reads(), [x["kind"] for x in failed_lines(log)],
                           [x["why"] for x in log if x.get("events") == "drained"],
                           [(x["pause_s"], x["drain"]) for x in log if x.get("observe") == "end"])
        self.assertEqual(got[2], (2, ["bounced"], [], [(2.0, False)]), "the start's drain, then the Renew's read")
        self.assertEqual(got[4], (2, [], ["stop"], [(4.0, True)]), "the start's drain, then this stop's")

    def test_read_counts(self):
        # an instant: one read, in the next round (and the start's clearing read)
        s = Sim()
        fight(s)
        for _ in range(5):
            s.round()
        self.assertEqual([c[1].get("spell") for c in s.game.acts()], [RENEW])
        self.assertEqual(s.game.reads(), 2)
        # a 2.5 s Heal: two
        s = Sim()
        s.guard.cast_time = CAST_TIME["Owenheal"]
        fight(s, tank_hp=50)
        for _ in range(4):                                  # Heal, its bar (reads 1 and 2), then Heal again
            s.round()
        self.assertEqual([c[1].get("spell") for c in s.game.acts()], [HEAL, HEAL])
        self.assertEqual(s.game.reads(), 3, "none in the round after the bar")

    def test_no_read_after_a_refusal_in_a_dry_run_or_without_a_cast(self):
        s = Sim()
        s.game.fail["cast"] = "ERR out of range"
        fight(s)
        for _ in range(3):
            s.round()
        self.assertEqual(s.game.reads(), 1, "refused: only the start's clearing read")
        s = Sim()
        s.ex.dry_run = True
        s.guard.dry_run = True
        fight(s)
        dry = [s.round()["result"] for _ in range(3)]
        self.assertTrue(any((r or {}).get("dry_run") and r.get("tool") == "cast" for r in dry), dry)
        self.assertEqual(s.game.reads(), 0, "dry run: not even the clearing read")
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        for _ in range(3):
            s.round()                                       # out of combat: follows, casts nothing
        self.assertEqual(s.game.reads(), 1, "no cast: only the start's clearing read")

    def test_no_read_while_the_gate_stops_the_round(self):
        s = Sim()
        fight(s)
        s.round()                                           # the start's clearing read, Renew accepted
        s.party["Owenheal"] = {**s.party["Owenheal"], "ok": False, "error": "timeout"}
        for _ in range(4):                                  # 1001-1004: a stop of more than STOP_DRAIN_MIN_S
            d = s.round()
            self.assertEqual((d["observe"], s.game.reads()), ("unreadable", 1))
        s.set("Owenheal", hp=100)
        s.party["Owenheal"]["ok"] = True
        s.game.lines = [BOUNCED]
        s.round()
        self.assertEqual(s.game.reads(), 2, "the next round the gate lets through reads once, to clear")
        self.assertEqual(failed_lines(lines_of(s)), [], "the Renew of before the stop is no longer watched")
        s = Sim()
        fight(s)
        s.round()
        s.set("Owenheal", alive=False)
        for _ in range(4):
            self.assertEqual(s.round()["observe"], "dead")
        self.assertEqual(s.game.reads(), 1)
        s.set("Owenheal", alive=True)
        s.round()
        self.assertEqual(s.game.reads(), 2, "alive again: one clearing read")

    def test_a_failed_events_call_changes_nothing(self):
        s = Sim()
        fight(s)
        s.set("Owenfrost", hp=70, pos=(3, 0, 0))
        s.round()                                           # Renew on the tank
        s.game.drop = 1                                     # the events call: connection reset
        s.game.lines = [BOUNCED]
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C4_heal"), "the GCD wait stands")
        log = lines_of(s)
        err = [x for x in log if x.get("events") == "read_error"]
        self.assertEqual((len(err), err[0]["count"], err[0]["backoff_s"], failed_lines(log)), (1, 1, 30.0, []))
        s.guard.summary(force=True)
        summ = [x["summary"] for x in lines_of(s) if "summary" in x][-1]
        self.assertEqual((summ["events"]["calls"], summ["events"]["errors"]), (2, 1))

    def test_a_cast_right_after_an_events_timeout_keeps_its_session(self):
        """Review item 2: Renew on the tank, 2 s later the events read times out; the Renew on the mage the same
        round goes out on the same session (before: a new one, 3 more requests)."""
        s = Sim()
        fight(s)
        s.set("Owenfrost", hp=70, pos=(3, 0, 0))
        s.round(dt=2.0)                                     # Renew on the tank; the next round past the GCD
        made = s.game.made
        s.game.stall = 1
        d = s.round()
        self.assertEqual((act(d).get("spell"), act(d).get("target"), d["result"]["ok"]), (RENEW, "2138", True))
        self.assertEqual(s.game.made, made, "no new session")
        self.assertTrue([x for x in lines_of(s) if x.get("events") == "read_error"][0]["error"].startswith(
            "transport: TimeoutError"))

    def test_a_failure_of_another_spell_is_logged_and_ignored(self):
        s = Sim()
        fight(s)
        s.round()                                           # Renew pending
        s.game.lines = ["cast failed: Heal (interrupted)"]
        s.round()
        log = lines_of(s)
        self.assertEqual([(x["cast_failed"], x["ignored"], x["pending"]) for x in log if "ignored" in x],
                         [("Heal", "not_pending", "Renew")])
        self.assertGreater(s.guard.memory["gcd_until"], s.now[0] - 1.0, "its wait stands")

    def test_the_summary_counts_reads_and_failures(self):
        s = Sim()
        fight(s)
        s.round()
        s.game.lines = [BOUNCED]
        s.round()
        s.guard.summary(force=True)
        summ = [x["summary"] for x in lines_of(s) if "summary" in x][-1]
        self.assertEqual(summ["events"], {"calls": 2, "errors": 0, "matched": {"aura_bounced": 1}, "ignored": 0,
                                          "expired": 0, "drains": 1, "skipped": 0})


class StaleLines(unittest.TestCase):
    """Review item 1, the guard: the reviewer's reproduction (an interrupted Heal in the queue before the guard started,
    taken for the new Heal's failure: its bar freed, the next Heal cut it) and the same after a stop of the gate."""

    def heal_sim(self):
        s = Sim()
        s.guard.cast_time = CAST_TIME["Owenheal"]
        fight(s, tank_hp=50)
        return s

    def test_lines_from_before_the_start(self):
        s = self.heal_sim()
        s.game.lines = ["cast failed: Heal (interrupted)"]   # in the queue before the guard started
        self.assertEqual(act(s.round())["spell"], HEAL)
        d = s.round()                                        # its first read
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C0_casting"), "its bar runs on")
        log = lines_of(s)
        self.assertEqual(failed_lines(log), [])
        drained = [x for x in log if x.get("events") == "drained"]
        self.assertEqual([(x["why"], x["lines"], x["failures"]) for x in drained],
                         [("start", 1, [{"spell": "Heal", "key": "interrupted"}])])

    def test_lines_from_a_stop_of_the_gate(self):
        for stop in ("unreadable", "paused_legacy"):
            s = self.heal_sim()
            self.assertEqual(act(s.round())["spell"], HEAL)  # at 1000, its bar to 1002.5
            if stop == "unreadable":
                s.party["Owenheal"] = {**s.party["Owenheal"], "ok": False, "error": "timeout"}
            else:
                s.guard.legacy_running = lambda now: [{"file": "teamfight/.lock", "pid": 1}]
            for _ in range(4):                                   # 1001-1004: more than STOP_DRAIN_MIN_S
                self.assertEqual(s.round()["observe"], stop)
            s.game.lines = ["cast failed: Heal (interrupted)"]   # an old script's / another hand's Heal meanwhile
            if stop == "unreadable":
                s.set("Owenheal", hp=100)
            else:
                s.guard.legacy_running = lambda now: None
            d = s.round()                                        # 1005: the stop ended, cleared; Heal again
            self.assertEqual(act(d).get("spell"), HEAL, stop)
            d = s.round()
            self.assertEqual(d["by"], "Owenheal/C_fight/C0_casting", stop)
            log = lines_of(s)
            self.assertEqual(failed_lines(log), [], stop)
            self.assertEqual([x["why"] for x in log if x.get("events") == "drained"], ["stop"], stop)

    def test_a_previous_process_bar_cut_after_the_start(self):
        """review-events-d-followup F1, the reviewer's reproduction: restarted while the previous process's Heal bar
        ran; the start's drain finds the queue empty, the new Heal (1000) cuts that bar on the server and its
        "Heal (interrupted)" comes in the new Heal's first read (1001): not this Heal's (ignored "start"), its bar runs
        on (before: freed, and the Heal cast at 1002 cut its own bar)."""
        s = self.heal_sim()
        self.assertEqual(act(s.round())["spell"], HEAL)
        s.game.lines = ["cast failed: Heal (interrupted)"]
        d = s.round()
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C0_casting"), "its bar runs on")
        d = s.round()                                        # 1002: its mid read, the bar still runs
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C0_casting"))
        log = lines_of(s)
        self.assertEqual(failed_lines(log), [])
        self.assertEqual([(x["cast_failed"], x["ignored"], x["pending"]) for x in log if "ignored" in x],
                         [("Heal", "start", "Heal")])
        self.assertEqual([c[1].get("spell") for c in s.game.acts()], [HEAL])


class StartWindow(unittest.TestCase):
    """review-events-d-followup F1: until a read whose read before answered START_LINES_S after the guard started, a
    failure line of the pending cast's spell is not taken (ignored "start"): it may be the previous process's."""

    def setUp(self):
        self.now = [100.0]
        self.logged = []
        self.w = castwatch.CastWatch(self.logged.append, lambda: self.now[0])   # started at 100: the window to 104

    def at(self, t):
        self.now[0] = t
        return t

    def test_a_line_in_the_first_4_s_is_not_matched_then_lines_count(self):
        self.assertEqual(castwatch.START_LINES_S, 4.0)
        ex = StubEx((True, []), (True, ["cast failed: Heal (interrupted)"]), (True, ["cast failed: Renew (out of range)"]),
                    (True, ["cast failed: Renew (out of range)"]))
        self.w.check(ex, self.at(100.0))                   # the start's drain: empty
        self.w.note(ok_cast("Heal"), self.at(100.5), 2.5, accept={"spell": "Heal"})
        self.assertIsNone(self.w.check(ex, self.at(101.5)))
        self.assertEqual(self.logged[-1], {"cast_failed": "Heal", "reason": "interrupted", "ignored": "start",
                                           "pending": "Heal", "read": "first"})
        self.w.note(ok_cast("Renew"), self.at(103.5), 0.0, accept={"spell": "Renew"})
        self.assertIsNone(self.w.check(ex, self.at(104.0)), "the read before answered at 101.5: in the window")
        self.assertEqual(self.logged[-1]["ignored"], "start")
        self.w.note(ok_cast("Renew"), self.at(104.5), 0.0, accept={"spell": "Renew"})
        f = self.w.check(ex, self.at(105.0))
        self.assertEqual((f["spell"], f["key"]), ("Renew", "out_of_range"), "the read before answered at 104")
        self.assertEqual(ex.cancelled, [{"spell": "Renew"}])
        self.assertEqual(self.w.take_stats()["ignored"], 2)

    def test_another_spells_line_is_still_not_pending(self):
        ex = StubEx((True, []), (True, ["cast failed: Heal (interrupted)"]))
        self.w.check(ex, self.at(100.0))
        self.w.note(ok_cast("Renew"), self.at(100.5), 0.0, accept={"spell": "Renew"})
        self.w.check(ex, self.at(101.0))
        self.assertEqual(self.logged[-1]["ignored"], "not_pending")

    def test_counted_from_the_start_not_from_a_late_drain(self):
        """Started in a stop (flying) for 10 s: the drain at 110 took every line the previous process could send (by
        104); the casts after it are matched at once."""
        ex = StubEx((True, []), (True, ["cast failed: Renew (out of range)"]))
        self.w.check(ex, self.at(110.0))
        self.w.note(ok_cast("Renew"), self.at(110.0), 0.0, accept={"spell": "Renew"})
        self.assertEqual(self.w.check(ex, self.at(111.0))["spell"], "Renew")


class SheepStunForbearance(PastStart):
    """Review item 3, Supervisor msg_5cce61623b71 / msg_47c5b9dc2542: what a failed cast of the mage / paladin leaves
    behind in their own bookkeeping goes with it (a bounce keeps it: shared.failed_cast)."""

    def test_a_failed_new_sheep_drops_its_mark_and_may_be_tried_again(self):
        s = TM.Sim()
        s.fight([TM.mob("A", (1, 0, 0), "Owentank"), TM.mob("B", (-12, 4, 0), "Owenfrost")])
        d = s.round()
        self.assertEqual((TM.act(d)["spell"], TM.act(d)["target"]), (TM.POLY, "B"))
        s.game.lines = ["cast failed: Polymorph (interrupted)"]
        s.round()
        self.assertNotIn("B", marks.read_all(s.now[0], s.guard.marks_dir).get("sheep", {}), "the others see it free")
        self.assertNotIn("B", s.guard.memory.get("sheep", {}))
        line = failed_lines(lines_of(s))[0]
        self.assertEqual((line["cast_failed"], line["cancelled"]), ("Polymorph", ["cast_bar", "sheep_mark"]))
        d = s.round()                                         # the global cooldown over: sheep it again
        self.assertEqual((TM.act(d).get("spell"), TM.act(d).get("target")), (TM.POLY, "B"))

    def test_a_failed_refresh_goes_back_to_the_held_sheeps_end(self):
        """The refresh (in the last 3 s of the sheep held until 1021.5) is accepted (held its time + 1.5 + 20) and then
        cut: back to 1021.5, the end of the sheep that still holds (not dropped: that one is real); the mark is the one
        the refresh rule keeps while the next refresh waits for the global cooldown, never the cut one's 20 s."""
        got = {}
        for cut in (False, True):
            s = TM.Sim()
            s.fight([TM.mob("A", (1, 0, 0), "Owentank"), TM.mob("B", (-12, 4, 0), "Owenfrost")])
            s.round()
            s.round()                                             # learns: B until 1021.5
            for _ in range(25):                                   # it nukes A (each cast read) until the refresh
                if TM.act(s.round()).get("spell") == TM.POLY:
                    break
            self.assertGreaterEqual(s.now[0], 1019.0, "the refresh, in the sheep's last 3 s")
            if cut:
                s.game.lines = ["cast failed: Polymorph (interrupted)"]
            s.round()                                             # 1020: learnt (and failed)
            mark = marks.read_all(s.now[0], s.guard.marks_dir)["sheep"]["B"]
            got[cut] = (round(s.guard.memory["sheep_info"]["B"]["held_until"], 1), mark < 1030.0)
            if cut:
                self.assertIn("sheep_mark", failed_lines(lines_of(s))[0]["cancelled"])
        self.assertEqual(got[True], (1021.5, True))
        self.assertGreaterEqual(got[False][0], 1040.5, "uncut: the refresh's 20 s")
        self.assertFalse(got[False][1])

    def test_a_bounced_polymorph_keeps_its_mark(self):
        s = TM.Sim()
        s.fight([TM.mob("A", (1, 0, 0), "Owentank"), TM.mob("B", (-12, 4, 0), "Owenfrost")])
        s.round()
        s.game.lines = ["cast failed: Polymorph (code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active)"]
        s.round()
        self.assertIn("B", s.guard.memory.get("sheep", {}))

    def test_a_failed_hammer_of_justice_drops_its_stun_mark(self):
        s = TP.Sim()
        s.mobs = [TP.mob("W", (-11, 5, 0), "Owenheal")]
        s.set("Owenheal", hp=80, combat=True, attackers=["W"], auras=[TP.aura("Blessing of Wisdom")])
        s.set("Owenlight", pos=(-8, 4, 0))
        d = s.round()
        self.assertEqual((TP.act(d)["spell"], TP.act(d)["target"]), (TP.HOJ, "W"))
        s.game.lines = ["cast failed: Hammer of Justice (out of range)"]
        d = s.round()
        self.assertNotIn("W", s.marks().get("stun", {}), "the others see it free")
        self.assertIn("stun_mark", failed_lines(lines_of(s))[0]["cancelled"])
        self.assertEqual((TP.act(d).get("spell"), TP.act(d).get("target")), (TP.HOJ, "W"), "stunned again at once")

    def test_a_failed_divine_protection_leaves_no_forbearance_window(self):
        """msg_47c5b9dc2542: below 20 % and hit, its Divine Protection failed (stunned): the self save is there again
        (before: 60 s without Divine Protection nor Lay on Hands on itself)."""
        s = TP.Sim()
        s.mobs = [TP.mob("M", (1, 0, 0), "Owenlight")]
        s.set("Owenlight", hp=15, combat=True, attackers=["M"], auras=TP.full_buffs()["Owenlight"])
        self.assertEqual(TP.act(s.round())["spell"], 5573)
        s.game.lines = ["cast failed: Divine Protection (code 40 SPELL_FAILED_STUNNED — Can't do that while stunned)"]
        d = s.round()
        self.assertEqual((d["by"], TP.act(d).get("spell")), ("Owenlight/self_save", 5573))
        self.assertIn("forbearance", failed_lines(lines_of(s))[0]["cancelled"])

    def test_a_bounced_divine_protection_keeps_its_window(self):
        s = TP.Sim()
        s.mobs = [TP.mob("M", (1, 0, 0), "Owenlight")]
        s.set("Owenlight", hp=15, combat=True, attackers=["M"], auras=TP.full_buffs()["Owenlight"])
        s.round()
        s.game.lines = ["cast failed: Divine Protection (code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active)"]
        d = s.round()
        self.assertNotEqual(d["by"], "Owenlight/self_save")
        self.assertIn("forbearance_until", s.guard.memory)

    def test_a_failed_lay_on_hands_gives_its_cooldown_record_back(self):
        """Supervisor msg_777e679c135d (review-events-d-followup F3): Lay on Hands on Owenheal at 10 % accepted, then
        reported failed: loh_t goes back to what it was, so at 40 % the rescue keeps Lay on Hands for his last 15 %
        (the user's rule: no Holy Light on him while it is there); uncut, its hour runs and the rescue heals him with
        Holy Light (test_paladin.RescueHeal)."""
        got = {}
        for cut, before in ((False, None), (True, None), (True, 1000.0 - 7200.0)):
            s = TP.RescueHeal().sim(hp=10, forbearance=False, warm=False)
            if before is not None:
                s.guard.memory["loh_t"] = before              # its last Lay on Hands 2 h ago: over
            d = s.round()
            self.assertEqual((d["by"], TP.act(d)["spell"]), ("Owenlight/rescue/save_healer", TP.LOH))
            s.set("Owenheal", hp=40)
            if cut:
                s.game.lines = ["cast failed: Lay on Hands (out of range)"]
            spells = [TP.act(s.round()).get("spell") for _ in range(3)]
            got[(cut, before)] = (TP.HOLY_LIGHT in spells, s.guard.memory.get("loh_t"))
            if cut:
                self.assertIn("loh_cooldown", failed_lines(lines_of(s))[0]["cancelled"])
        self.assertEqual(got[(False, None)][0], True, "accepted: cooling, Holy Light on him")
        self.assertEqual(got[(True, None)], (False, None), "failed: Lay on Hands is there, kept for 15 %")
        self.assertEqual(got[(True, 1000.0 - 7200.0)], (False, 1000.0 - 7200.0), "back to the one before")

    def test_a_bounced_lay_on_hands_keeps_its_record(self):
        s = TP.RescueHeal().sim(hp=10, forbearance=False, warm=False)
        s.round()
        s.game.lines = ["cast failed: Lay on Hands (code 7 SPELL_FAILED_AURA_BOUNCED — A more powerful spell is already active)"]
        s.round()
        self.assertIn("loh_t", s.guard.memory)


class SecondAction(PastStart):
    def test_a_cast_in_the_second_slot_is_watched(self):
        """The paladin's attack, then Judgement / a seal in the same round (test_second's scene): its failure, read next
        round, gives its waits back."""
        p = Party(gcd_s=1.5, call_dt=0.09)
        p.settings = {n: {"second_action": True} for n in p.guards}
        for n in p.guards:
            p.set(n, pos=(-15, 0, 0) if n in ("Owenheal", "Owenfrost") else (-3, 0, 0))
        p.set("Owentank", pos=(0, 0, 0), combat=True, attackers=["A"], target="A")
        p.mobs = [pmob("A", (1.5, 0, 0), "Owentank")]
        g, game = p.guards["Owenlight"], p.games["Owenlight"]
        for _ in range(6):
            d = p.round()["Owenlight"]
            if d["second"] and d["second"]["result"]["ok"]:
                break
        self.assertTrue(d["second"] and d["second"]["action"]["do"] == "cast", d)
        spell = d["second"]["result"]["spell"]
        self.assertEqual(g.watch.pending["spell"], spell)
        game.lines = [f"cast failed: {spell} (out_of_range)"]
        d = p.round()["Owenlight"]
        self.assertEqual(d["reads"], 1)
        line = [x for x in (json.loads(x) for x in g.log_path.read_text(encoding="utf-8").splitlines())
                if x.get("cast_failed") == spell and "ignored" not in x]
        self.assertEqual(len(line), 1, line)
        self.assertIn("gcd", line[0]["cancelled"])


class EveryTree(PastStart):
    def test_each_tree_gives_the_waits_back_in_its_prepare(self):
        p = Party()
        p.set("Owentank", pos=(0, 0, 0))
        t = p.now[0] - 0.5
        for n, g in p.guards.items():
            g.watch.check(g.executor, t - 1.0)                # its start's clearing read
            g.watch.note({"tool": "cast", "ok": True, "spell": "Zap", "spell_id": 1}, t, 0.0)
            g.memory.update(gcd_until=t + 1.5, cast_wait={"t": t, "spell": "Zap", "gcd_before": 0.0,
                                                          "busy_before": None, "busy": None})
            p.games[n].lines = ["cast failed: Zap (out_of_range)"]
        p.round()
        for n, g in p.guards.items():
            self.assertEqual(g.memory["gcd_until"], 0.0, n)
            self.assertNotIn("cast_wait", g.memory, n)

    def test_each_tree_with_its_own_take_back_calls_it_in_its_prepare(self):
        """The healer's, the mage's and the paladin's take-backs run in their prepare (not only their helpers)."""
        for tree, fn in ((mage, "sheep_failed"), (paladin, "cast_failed_marks")):
            with mock.patch.object(tree, fn) as called:
                p = Party()
                p.round()
                self.assertTrue(called.called, fn)
        with mock.patch.object(healer, "hot_failed") as called:
            Party().round()
            self.assertTrue(called.called)
        with mock.patch.object(healer, "dot_failed") as called:
            Party().round()
            self.assertTrue(called.called)


if __name__ == "__main__":
    unittest.main()
