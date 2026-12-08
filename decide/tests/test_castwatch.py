"""Tests of the events reads after the guard's own accepted casts (decide/castwatch.py; Supervisor msg_93b5c09eaa35,
narrowed msg_061f33073075): when a guard reads, which "cast failed" line is the pending cast's, and what a failure
cancels in the executor (Executor.cancel_cast) and in the trees (shared.undo_failed_cast). The guard tests run the
real way: a collector-shaped record -> module 2 -> the guard -> its executor -> a fake game whose `events` answers the
lines a test puts in game.lines.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest

from decide import castwatch
from decide.context import Context
from decide.execute import Executor
from decide.tests.party import Party, mob as pmob
from decide.tests.test_decide import FakeGame
from decide.tests.test_healer import DP, HEAL, PWS, RENEW, Sim, act, mob
from decide.trees import CAST_TIME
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


class StubEx:
    def __init__(self, *replies):
        self.replies, self.cancelled, self.reads = list(replies), [], 0

    def read_events(self, timeout):
        self.reads += 1
        return self.replies.pop(0) if self.replies else (True, [])

    def cancel_cast(self, accept, now):
        self.cancelled.append(accept)
        return ["own_cooldown"]


def ok_cast(spell, sid=1):
    return {"tool": "cast", "ok": True, "spell": spell, "spell_id": sid}


class Schedule(unittest.TestCase):
    """Supervisor msg_061f33073075: one read in the next round, one more in the middle of a cast bar >= 1.5 s."""

    def reads(self, bar, rounds, start=100.0):
        now = [start]
        w = castwatch.CastWatch(lambda rec: None, lambda: now[0])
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
        w = castwatch.CastWatch(lambda rec: None, lambda: 101.0)
        for r in ({"tool": "cast", "ok": False, "why": "target"}, {"tool": "cast", "ok": None, "dry_run": True},
                  {"tool": "move_to", "ok": True}, None):
            w.note(r, 100.0, 0.0)
        ex = StubEx()
        w.check(ex, 101.0)
        self.assertEqual((ex.reads, w.pending), (0, None))

    def test_a_found_failure_ends_the_reads(self):
        now = [100.0]
        w = castwatch.CastWatch(lambda rec: None, lambda: now[0])
        ex = StubEx((True, ["cast failed: X (interrupted)"]))
        w.note(ok_cast("X"), 100.0, 2.5, accept={"spell": "X"})
        now[0] = 101.0
        f = w.check(ex, 101.0)
        self.assertEqual((f["spell"], f["kind"], f["read"], f["cancelled"], f["after_s"]),
                         ("X", "interrupted", "first", ["own_cooldown"], 1.0))
        now[0] = 102.0
        w.check(ex, 102.0)
        self.assertEqual(ex.reads, 1, "no mid read after the failure was found")


class Matching(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.logged = []
        self.w = castwatch.CastWatch(self.logged.append, lambda: self.now[0])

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
        self.assertEqual(st, {"calls": 1, "errors": 0, "matched": {"aura_bounced": 1}, "ignored": 1, "expired": 0})
        self.assertIsNone(self.w.take_stats(), "reset once taken")

    def test_a_failed_read_changes_nothing_and_is_logged_rate_limited(self):
        ex = StubEx(*[(False, "transport: TimeoutError")] * 12)
        for k in range(12):
            self.w.note(ok_cast("Renew"), self.at(100.0 + 2 * k), 0.0, accept={"spell": "Renew"})
            self.assertIsNone(self.w.check(ex, self.at(101.0 + 2 * k)))
        self.assertEqual(ex.cancelled, [])
        self.assertEqual([x["count"] for x in self.logged if x.get("events") == "read_error"], [1, 10])
        self.assertEqual(self.w.take_stats()["errors"], 12)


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


# ---------------------------------------------------------------------------------------------------- the guard
class HealerGuard(unittest.TestCase):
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
            self.assertEqual(s.game.reads(), 2)
        self.assertEqual(got[False], (None, "Owenheal/C_fight/C0_casting"))
        self.assertEqual(got[True], (HEAL, "Owenheal/C_fight/C4_heal"), "cast again at once")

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

    def test_a_failed_shield_is_not_locked_by_its_own_cooldown(self):
        s = Sim()
        fight(s, tank_hp=15)
        d = s.round()
        self.assertEqual((act(d)["spell"], act(d)["target"]), (PWS, "2136"))
        s.game.lines = ["cast failed: Power Word: Shield (out_of_range)"]
        s.round()
        self.assertTrue(s.ex.ready("Power Word: Shield"))
        self.assertIn("2136", s.guard.memory["shield"], "the tree's own shield timer stays (open question)")

    def test_read_counts(self):
        # an instant: one read, in the next round
        s = Sim()
        fight(s)
        for _ in range(5):
            s.round()
        self.assertEqual([c[1].get("spell") for c in s.game.acts()], [RENEW])
        self.assertEqual(s.game.reads(), 1)
        # a 2.5 s Heal: two
        s = Sim()
        s.guard.cast_time = CAST_TIME["Owenheal"]
        fight(s, tank_hp=50)
        for _ in range(4):                                  # Heal, its bar (reads 1 and 2), then Heal again
            s.round()
        self.assertEqual([c[1].get("spell") for c in s.game.acts()], [HEAL, HEAL])
        self.assertEqual(s.game.reads(), 2, "none in the round after the bar")

    def test_no_read_after_a_refusal_in_a_dry_run_or_without_a_cast(self):
        s = Sim()
        s.game.fail["cast"] = "ERR out of range"
        fight(s)
        for _ in range(3):
            s.round()
        self.assertEqual(s.game.reads(), 0, "refused")
        s = Sim()
        s.ex.dry_run = True
        s.guard.dry_run = True
        fight(s)
        dry = [s.round()["result"] for _ in range(3)]
        self.assertTrue(any((r or {}).get("dry_run") and r.get("tool") == "cast" for r in dry), dry)
        self.assertEqual(s.game.reads(), 0, "dry run")
        s = Sim()
        s.set("Owentank", pos=(10, 0, 0))
        for _ in range(3):
            s.round()                                       # out of combat: follows, casts nothing
        self.assertEqual(s.game.reads(), 0, "no cast")

    def test_no_read_while_the_gate_stops_the_round(self):
        s = Sim()
        fight(s)
        s.round()                                           # Renew accepted
        s.party["Owenheal"] = {**s.party["Owenheal"], "ok": False, "error": "timeout"}
        d = s.round()
        self.assertEqual((d["observe"], s.game.reads()), ("unreadable", 0))
        s.set("Owenheal", hp=100)
        s.party["Owenheal"]["ok"] = True
        s.round()
        self.assertEqual(s.game.reads(), 1, "the next round the gate lets through reads")
        s = Sim()
        fight(s)
        s.round()
        s.set("Owenheal", alive=False)
        self.assertEqual(s.round()["observe"], "dead")
        s.set("Owenheal", alive=True)
        s.round()
        self.assertEqual(s.game.reads(), 0, "dead: the memory and the cast are forgotten")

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
        self.assertEqual((len(err), err[0]["count"], failed_lines(log)), (1, 1, []))
        s.guard.summary(force=True)
        summ = [x["summary"] for x in lines_of(s) if "summary" in x][-1]
        self.assertEqual((summ["events"]["calls"], summ["events"]["errors"]), (1, 1))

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
        self.assertEqual(summ["events"], {"calls": 1, "errors": 0, "matched": {"aura_bounced": 1}, "ignored": 0,
                                          "expired": 0})


class SecondAction(unittest.TestCase):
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


class EveryTree(unittest.TestCase):
    def test_each_tree_gives_the_waits_back_in_its_prepare(self):
        p = Party()
        p.set("Owentank", pos=(0, 0, 0))
        t = p.now[0] - 0.5
        for n, g in p.guards.items():
            g.watch.note({"tool": "cast", "ok": True, "spell": "Zap", "spell_id": 1}, t, 0.0)
            g.memory.update(gcd_until=t + 1.5, cast_wait={"t": t, "spell": "Zap", "gcd_before": 0.0,
                                                          "busy_before": None, "busy": None})
            p.games[n].lines = ["cast failed: Zap (out_of_range)"]
        p.round()
        for n, g in p.guards.items():
            self.assertEqual(g.memory["gcd_until"], 0.0, n)
            self.assertNotIn("cast_wait", g.memory, n)


if __name__ == "__main__":
    unittest.main()
