"""Tests of a guard's own cast bar against the server's bar (Supervisor for the user, msg_93b5c09eaa35).

A (the guard half of "collector 记队友 look 里看到的读条，守护按服务器读条等"): the cast bar's wait (memory["busy_until"])
follows the bar the teammates' looks show (c.me["cast"] / ["cast_seen"] / ["cast_idle_ts"], collector/README.md
"队员自己的读条"): pushed back -> it waits longer, capped at the cast time + shared.BAR_PUSH_MAX_S; seen ended in two
rounds in a row -> it ends early; nobody sees it -> its own timing as before; its own later cast the server accepted ->
the server cancelled the bar (Southshore 2026-12-08), the wait ends (decide/trees/shared.py follow_cast_bar /
cut_cast_bar). The members get a `cast` the way the collector would build it (collector/record.py _member_cast).
C (the Supervisor's bug-fix ruling in the same message): during its own cast bar only its self-save may cut it (the
healer's C2_danger self-save: Desperate Prayer / Power Word: Shield on itself; the mage's C2_survive Frost Nova), after
the global cooldown; every other cast, walk and follow waits for the bar, in a fight, a retreat and out of combat; the
paladin was checked (its rows unchanged).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import unittest
from types import SimpleNamespace

from decide import skills as skills_mod
from decide.context import Context
from decide.tests import test_mage as TM
from decide.tests import test_paladin as TP
from decide.tests import test_retreat as TR
from decide.tests import test_retreat_mobbed as RB
from decide.tests import test_rooted as TRo
from decide.tests.party import IDS, SPELL, Party, mob as pmob
from decide.tests.test_healer import DP, HEAL, PWS, Sim, act, mob
from decide.tree import HOLD
from decide.trees import healer, mage
from decide.trees import shared as S

SPELLS = {2054: {"id": 2054, "name": "Heal", "rank": "Rank 1"}, 2050: {"id": 2050, "name": "Lesser Heal", "rank": "Rank 1"},
          19236: {"id": 19236, "name": "Desperate Prayer", "rank": "Rank 2"}, 6074: {"id": 6074, "name": "Renew",
                                                                                     "rank": "Rank 2"},
          3140: {"id": 3140, "name": "Fireball", "rank": "Rank 4"}}
BARS = {"Heal": 2.5, "Lesser Heal": 1.5, "Fireball": 3.5}


class Book:
    """Just enough of the executor for learn_common: spells by id or name."""

    def spell(self, k):
        return SPELLS.get(k) or next((s for s in SPELLS.values() if s["name"] == k), None)

    def ready(self, name):
        return True

    def ranks(self, name):
        return []


def seen(left_ms, read_ts, spell_id=2054, name="Heal", viewer="Owentank", idle=None, total_ms=2500):
    """A teammate's look this round shows the member casting (collector/record.py _member_cast)."""
    return {"cast": {"spell_id": spell_id, "name": name, "target": {"id": "2136", "name": "Owentank"},
                     "target_pos": None, "left_ms": left_ms, "channel": False, "interruptible": True,
                     "total_ms": total_ms, "viewer": viewer, "read_ts": read_ts},
            "cast_seen": True, "cast_idle_ts": idle}


def idle(ts):
    """The looks that see the member show it casting nothing; the latest arrived at ts."""
    return {"cast": None, "cast_seen": True, "cast_idle_ts": ts}


UNSEEN = {"cast": None, "cast_seen": False, "cast_idle_ts": None}


def ctx(memory, now, me=None, failed=None, source_ts=None):
    ind = {"id": "2137", "state": "alive", "pos": [0.0, 0.0, 0.0], "map": 0}
    info = {"self": "Owenheal", "indicators": {"members": {"Owenheal": ind}},
            "collected": {"members": {"Owenheal": {"id": "2137", **(me or {})}}, "mobs": []},
            **({"source": {"ts": source_ts}} if source_ts is not None else {})}
    return Context(info, memory, book=Book(), now=now, cast_failed=failed)


def learn(m, t, spell=2054, ok=True):
    """The guard learns its cast of `spell`, sent at t and accepted (shared.learn_common) -> the context (its flags)."""
    c = ctx(m, t)
    S.learn_common(c, {"action": {"do": "cast", "spell": spell},
                       "result": {"ok": ok, "tool": "cast", "spell_id": spell, "args": {"spell": spell}}, "t": t},
                   lambda e: BARS.get(e.get("name"), 0.0))
    return c


def follow(m, now, me, source_ts=None):
    c = ctx(m, now, me, source_ts=source_ts)
    kind = S.follow_cast_bar(c)
    return kind, c.flags.get("cast_bar_log") or []


class Follow(unittest.TestCase):
    """shared.follow_cast_bar on its own: Heal (2.5 s) accepted at 100.0, its own timing ends at 102.5."""

    def setUp(self):
        self.m = {}
        learn(self.m, 100.0)
        self.assertEqual(self.m["busy_until"], 102.5)

    def test_pushed_back_the_wait_goes_to_the_servers_end(self):
        kind, lines = follow(self.m, 102.0, seen(1300, 101.9))
        self.assertEqual(kind, "running")
        self.assertAlmostEqual(self.m["busy_until"], 103.2)
        self.assertEqual(len(lines), 1)
        self.assertEqual({k: lines[0][k] for k in ("cast_bar", "spell", "left_ms", "viewer", "by_s", "wait_s", "capped")},
                         {"cast_bar": "pushed", "spell": "Heal", "left_ms": 1300, "viewer": "Owentank", "by_s": 0.7,
                          "wait_s": 1.2, "capped": False})

    def test_a_small_difference_is_the_readings_own_lag(self):
        kind, lines = follow(self.m, 101.0, seen(1650, 100.95))     # ends 102.6: 0.1 s after its own timing
        self.assertEqual((kind, self.m["busy_until"], lines), ("running", 102.5, []))

    # the reading's look latency (Supervisor msg_4671cefcdf99): read_ts minus the collector round's start (source.ts)
    def test_a_pushback_the_size_of_the_look_latency_is_latency(self):
        # the round's looks went at 101.70, this one came back at 101.96 (0.26 s, the median of 2026-12-09); it says
        # the bar ends at 102.83, 0.33 s after its own timing: within 0.26 + 0.1, no pushback (before: 0.33 > 0.2)
        kind, lines = follow(self.m, 102.0, seen(870, 101.96), source_ts=101.70)
        self.assertEqual((kind, self.m["busy_until"], lines), ("running", 102.5, []))

    def test_a_real_pushback_larger_than_the_latency_still_counts(self):
        kind, lines = follow(self.m, 102.0, seen(1040, 101.96), source_ts=101.70)     # ends 103.0: 0.5 s later
        self.assertEqual(kind, "running")
        self.assertAlmostEqual(self.m["busy_until"], 103.0)
        self.assertEqual({k: lines[0][k] for k in ("cast_bar", "by_s", "lag_s", "wait_s")},
                         {"cast_bar": "pushed", "by_s": 0.5, "lag_s": 0.26, "wait_s": 1.0})

    def test_the_latency_limit_on_both_sides(self):
        # 0.30 s latency: the limit is 0.40 s after the wait (102.9)
        kind, lines = follow(self.m, 102.0, seen(980, 101.90), source_ts=101.60)      # ends 102.88: 0.38 s
        self.assertEqual((self.m["busy_until"], lines), (102.5, []), "0.38 <= 0.30 + 0.1: latency")
        m = {}
        learn(m, 100.0)
        _k, lines = follow(m, 102.0, seen(1050, 101.90), source_ts=101.60)            # ends 102.95: 0.45 s
        self.assertAlmostEqual(m["busy_until"], 102.95)
        self.assertEqual([x["cast_bar"] for x in lines], ["pushed"], "0.45 > 0.30 + 0.1: a pushback")

    def test_a_short_latency_keeps_the_old_floor(self):
        # 0.02 s latency: latency + 0.1 = 0.12 s, but nothing below BAR_PUSH_MIN_S (0.2) counts, as before
        _k, lines = follow(self.m, 102.0, seen(750, 101.90), source_ts=101.88)        # ends 102.65: 0.15 s
        self.assertEqual((self.m["busy_until"], lines), (102.5, []))
        _k, lines = follow(self.m, 103.0, seen(850, 102.40), source_ts=102.38)       # ends 103.25: 0.75 s
        self.assertAlmostEqual(self.m["busy_until"], 103.25)
        self.assertEqual(lines[0]["lag_s"], 0.02)

    def test_without_the_rounds_start_the_old_limit(self):
        # a guard file without source.ts: the latency is not known, 0.2 s as before (0.3 s later counts)
        _k, lines = follow(self.m, 102.0, seen(900, 101.90))                        # ends 102.8
        self.assertAlmostEqual(self.m["busy_until"], 102.8)
        self.assertNotIn("lag_s", lines[0])

    def test_bar_lag(self):
        c = ctx({}, 102.0, source_ts=101.7)
        self.assertAlmostEqual(S.bar_lag(c, 101.96), 0.26)
        self.assertEqual(S.bar_lag(c, 101.5), 0.0, "a reading before the round's start: no negative latency")
        self.assertIsNone(S.bar_lag(ctx({}, 102.0), 101.96), "no source.ts")
        self.assertIsNone(S.bar_lag(c, None))
        self.assertEqual((S.bar_slack(None), S.bar_slack(0.0)), (0.2, 0.2))
        self.assertAlmostEqual(S.bar_slack(0.26), 0.36)

    def test_capped_at_the_cast_time_plus_2_s(self):
        _k, lines = follow(self.m, 103.0, seen(2400, 102.9))       # would end 105.3
        self.assertAlmostEqual(self.m["busy_until"], 100.0 + 2.5 + S.BAR_PUSH_MAX_S)
        self.assertTrue(lines[0]["capped"])
        _k, lines = follow(self.m, 104.0, seen(2400, 103.9))       # pushed again: the cap holds, no line
        self.assertEqual((self.m["busy_until"], lines), (104.5, []))

    def test_seen_ended_two_rounds_in_a_row_ends_the_wait(self):
        _k, lines = follow(self.m, 101.0, idle(100.95))
        self.assertEqual((self.m["busy_until"], lines), (102.5, []), "one round alone: the wait stays")
        _k, lines = follow(self.m, 102.0, idle(101.95))
        self.assertEqual(self.m["busy_until"], 102.0, "the second round that agrees: it ends now")
        self.assertEqual({k: lines[0][k] for k in ("cast_bar", "spell", "early_s", "how", "reads_s")},
                         {"cast_bar": "ended", "spell": "Heal", "early_s": 0.5, "how": ["idle", "idle"],
                          "reads_s": [0.95, 1.95]})
        self.assertNotIn("cast_bar", self.m, "the wait is over: the record goes")

    def test_a_round_that_sees_the_bar_running_starts_the_count_again(self):
        m = {}
        learn(m, 100.0, spell=3140)                                # Fireball 3.5 s: until 103.5
        follow(m, 101.0, idle(100.95))
        follow(m, 102.0, seen(1500, 101.95, spell_id=3140, name="Fireball", total_ms=3500))
        _k, lines = follow(m, 103.0, idle(102.95))
        self.assertEqual((m["busy_until"], lines), (103.5, []), "idle, running, idle: no two in a row")

    def test_a_round_that_sees_nothing_starts_the_count_again(self):
        m = {}
        learn(m, 100.0, spell=3140)
        follow(m, 101.0, idle(100.95))
        follow(m, 102.0, UNSEEN)
        _k, lines = follow(m, 103.0, idle(102.95))
        self.assertEqual(m["busy_until"], 103.5)
        self.assertEqual([x["cast_bar"] for x in lines], [])

    def test_the_same_reading_again_is_not_a_second_round(self):
        follow(self.m, 101.0, idle(100.95))
        _k, lines = follow(self.m, 102.0, idle(100.95))            # a record with nothing newer
        self.assertEqual((self.m["busy_until"], lines), (102.5, []))

    def test_the_second_pass_of_a_round_changes_nothing(self):
        follow(self.m, 101.0, idle(100.95))
        kind, lines = follow(self.m, 101.0, idle(100.99))           # same time: the round's second pass
        self.assertEqual((kind, self.m["busy_until"], lines), (None, 102.5, []))
        kind, lines = follow(self.m, 101.0, seen(2400, 100.99))
        self.assertEqual((kind, self.m["busy_until"], lines), (None, 102.5, []), "nor a push in the second pass")

    def test_an_idle_look_right_after_the_cast_says_nothing(self):
        follow(self.m, 101.0, idle(100.3))                         # within BAR_START_GRACE_S of the cast
        _k, lines = follow(self.m, 102.0, idle(101.95))
        self.assertEqual((self.m["busy_until"], lines), (102.5, []), "only one reading counts")

    def test_another_spell_or_this_one_finished_counts_as_ended(self):
        follow(self.m, 101.0, seen(900, 100.95, spell_id=585, name="Smite"))
        _k, lines = follow(self.m, 102.0, seen(0, 101.95))         # its own Heal read finished (left_ms 0)
        self.assertEqual(self.m["busy_until"], 102.0)
        self.assertEqual(lines[0]["how"], ["other", "done"])

    def test_the_same_spell_by_name_when_the_ids_differ(self):
        follow(self.m, 102.0, seen(1300, 101.9, spell_id=6063))     # another rank's id, the same name: its bar
        self.assertAlmostEqual(self.m["busy_until"], 103.2)

    def test_a_sighting_older_than_the_cast_is_not_its_bar(self):
        kind, lines = follow(self.m, 101.0, seen(2400, 99.9, idle=99.8))
        self.assertEqual((kind, self.m["busy_until"], lines), ("none", 102.5, []))

    def test_nobody_sees_it_the_own_timing(self):
        kind, lines = follow(self.m, 101.0, UNSEEN)
        self.assertEqual((kind, self.m["busy_until"]), ("unseen", 102.5))
        self.assertEqual({k: lines[0][k] for k in ("cast_bar", "spell", "left_s")},
                         {"cast_bar": "unseen", "spell": "Heal", "left_s": 1.5})
        _k, lines = follow(self.m, 102.0, UNSEEN)
        self.assertEqual((self.m["busy_until"], lines), (102.5, []), "one line a bar")
        follow(self.m, 103.0, UNSEEN)
        self.assertNotIn("cast_bar", self.m)

    def test_a_pushback_seen_before_stays_when_nobody_sees_it(self):
        follow(self.m, 102.0, seen(1300, 101.9))
        follow(self.m, 103.0, UNSEEN)
        self.assertAlmostEqual(self.m["busy_until"], 103.2)

    def test_a_record_without_the_fields_changes_nothing(self):
        kind, lines = follow(self.m, 101.0, {})
        self.assertEqual((kind, self.m["busy_until"], lines), ("none", 102.5, []))

    def test_a_failure_the_events_report_still_gives_a_pushed_wait_back(self):
        follow(self.m, 102.0, seen(1300, 101.9))                   # pushed to 103.2
        c = ctx(self.m, 102.5, failed={"t": 100.0, "kind": "other", "spell": "Heal"})
        self.assertEqual(S.undo_failed_cast(c), ["cast_bar"], "the pushed wait is still known as the Heal's")
        self.assertNotIn("busy_until", self.m, "back to before the Heal (no wait)")
        self.assertEqual(follow(self.m, 103.0, seen(500, 102.9))[0], None, "the record goes with it")
        self.assertNotIn("cast_bar", self.m)


class Cut(unittest.TestCase):
    """learn_common: a cast of its own the server accepted while the bar's wait ran (after the global cooldown):
    the server cancelled the bar (Southshore 2026-12-08), so the wait ends."""

    def test_an_instant_ends_the_wait(self):
        m = {}
        learn(m, 100.0)
        c = learn(m, 101.8, spell=19236)                           # Desperate Prayer
        self.assertEqual(m["busy_until"], 101.8)
        self.assertNotIn("cast_bar", m)
        self.assertEqual(c.flags["cast_bar_log"], [{"cast_bar": "cut", "spell": "Heal", "by": "Desperate Prayer",
                                                     "left_s": 0.7, "after_s": 1.8}])

    def test_a_failed_cutting_instant_gives_the_bars_wait_back(self):
        """Unknown whether a cast that then fails still cut the bar: the old wait again, the safe side."""
        m = {}
        learn(m, 100.0)
        learn(m, 101.8, spell=19236)
        c = ctx(m, 102.0, failed={"t": 101.8, "kind": "other", "spell": "Desperate Prayer"})
        S.undo_failed_cast(c)
        self.assertEqual(m["busy_until"], 102.5)

    def test_a_new_bar_replaces_it(self):
        m = {}
        learn(m, 100.0)
        c = learn(m, 101.8, spell=2050)                            # Lesser Heal 1.5 s
        self.assertAlmostEqual(m["busy_until"], 103.3)
        self.assertEqual((m["cast_bar"]["spell"], c.flags["cast_bar_log"][0]["by"]), ("Lesser Heal", "Lesser Heal"))

    def test_after_the_wait_nothing_is_cut(self):
        m = {}
        learn(m, 100.0)
        c = learn(m, 102.6, spell=6074)
        self.assertEqual((m["busy_until"], c.flags.get("cast_bar_log")), (102.5, None))

    def test_a_refused_cast_cuts_nothing(self):
        """Inside the global cooldown the server refuses the cast and the bar goes on."""
        m = {}
        learn(m, 100.0)
        c = learn(m, 101.2, spell=19236, ok=False)
        self.assertEqual((m["busy_until"], c.flags.get("cast_bar_log")), (102.5, None))


def learn_move(m, t, pos=(1.0, 2.0, 0.0), ok=True):
    """The guard learns a move to pos, sent at t (accepted, or refused: ok False) -> the context (its flags)."""
    c = ctx(m, t)
    S.learn_common(c, {"action": {"do": "move", "pos": [float(v) for v in pos], "why": "retreat 1/3"},
                       "result": {"ok": ok, "tool": "move_to"}, "t": t})
    return c


def mark_walk(m, now, pos=(1.0, 2.0, 0.0)):
    """The retreat's walk decides a move to pos at `now` (shared.bar_drop_mark) -> the move."""
    return S.bar_drop_mark(ctx(m, now), {"do": "move", "pos": [float(v) for v in pos], "why": "retreat 1/3"})


class Drop(unittest.TestCase):
    """shared.bar_drop_mark / drop_cast_bar (Supervisor msg_d1208f0117a9): the retreat's walk sends its move while
    the bar's wait runs; once the server took that very move the wait ends (as `cut`), one "dropped" line; no other
    move ends a wait (C outside retreats unchanged). Heal (2.5 s) accepted at 100.0."""

    def test_the_marked_move_accepted_ends_the_wait(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0)
        self.assertEqual(m["bar_drop"], {"t": 101.0, "pos": [1.0, 2.0, 0.0], "why": "retreat"})
        c = learn_move(m, 101.05)
        self.assertEqual(m["busy_until"], 101.05)
        self.assertNotIn("cast_bar", m)
        self.assertNotIn("bar_drop", m)
        self.assertEqual(c.flags["cast_bar_log"], [{"cast_bar": "dropped", "why": "retreat", "spell": "Heal",
                                                     "left_s": 1.45, "after_s": 1.05}])
        self.assertEqual(follow(m, 102.0, seen(500, 101.9))[0], None, "follow_cast_bar follows it no more")
        self.assertEqual(m["busy_until"], 101.05)

    def test_the_events_report_of_the_dropped_bar_gives_no_wait_back(self):
        """D: the server reports the Heal interrupted (the walk cut it) in a later events read: no wait comes back."""
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0)
        learn_move(m, 101.05)
        c = ctx(m, 102.0, failed={"t": 100.0, "kind": "interrupted", "spell": "Heal"})
        self.assertEqual(S.undo_failed_cast(c), [])
        self.assertEqual(m["busy_until"], 101.05)

    def test_a_move_not_marked_ends_no_wait(self):
        m = {}
        learn(m, 100.0)
        c = learn_move(m, 101.05)
        self.assertEqual((m["busy_until"], c.flags.get("cast_bar_log")), (102.5, None))
        self.assertIn("cast_bar", m)

    def test_a_refused_move_drops_nothing_and_the_mark_goes(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0)
        c = learn_move(m, 101.05, ok=False)
        self.assertEqual((m["busy_until"], c.flags.get("cast_bar_log")), (102.5, None))
        self.assertNotIn("bar_drop", m)
        learn_move(m, 101.5)                                       # a later move, not marked
        self.assertEqual(m["busy_until"], 102.5)

    def test_the_mark_goes_with_any_action_learnt(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0)
        learn(m, 101.05, spell=19236, ok=False)                    # something else was sent (refused)
        self.assertNotIn("bar_drop", m)
        learn_move(m, 101.5)
        self.assertEqual(m["busy_until"], 102.5)

    def test_no_mark_without_a_running_bar_nor_for_another_action(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 102.6)                                        # the wait is over
        self.assertNotIn("bar_drop", m)
        c = ctx(m, 101.0)
        self.assertEqual(S.bar_drop_mark(c, {"do": "cast", "spell": 6074}), {"do": "cast", "spell": 6074})
        self.assertIsNone(S.bar_drop_mark(c, None))
        self.assertNotIn("bar_drop", m)

    def test_another_move_than_the_marked_one_drops_nothing(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0, pos=(1.0, 2.0, 0.0))
        learn_move(m, 101.05, pos=(9.0, 9.0, 0.0))
        self.assertEqual(m["busy_until"], 102.5)

    def test_the_bar_over_before_the_move_went_out_no_line(self):
        m = {}
        learn(m, 100.0)
        mark_walk(m, 102.4)
        c = learn_move(m, 102.6)
        self.assertEqual((m["busy_until"], c.flags.get("cast_bar_log")), (102.5, None))

    def test_a_move_sent_before_the_mark_is_not_the_marked_one(self):
        """The mark is the walk's of this pass: a move to the same point sent earlier (learnt after it) drops nothing."""
        m = {}
        learn(m, 100.0)
        mark_walk(m, 101.0)
        learn_move(m, 100.9)
        self.assertEqual(m["busy_until"], 102.5)


def bctx(m, now, since=50.0):
    """ctx in a retreat that began at `since`."""
    c = ctx(m, now)
    c.info["retreat"] = {"on": True, "since": since, "routes": {"Owenheal": [[0.0, 0.0, 0.0]]}}
    return c


def heal_act(spell=2054, target="2135", fallback=None):
    return {"do": "cast", "spell": spell, "target": target, "why": "retreat b",
            **({"fallback": fallback} if fallback else {})}


def learn_b(m, t, a=None, ok=True, took=None, since=50.0):
    """The healer's learn of cast `a` sent at t (shared.learn_common, then healer.b_learn); took: the spell the server
    accepted (a fallback), default the action's own."""
    a = a or heal_act()
    sid = took or a["spell"]
    c = bctx(m, t, since)
    last = {"action": a, "result": {"ok": ok, "tool": "cast", "spell_id": sid,
                                    "args": {"spell": sid, "target": a.get("target")}}, "t": t}
    do, ok2, entry, _tid, tt, _r = S.learn_common(c, last, lambda e: BARS.get(e.get("name"), 0.0))
    healer.b_learn(c, last, do, ok2, entry, tt)
    return c


class BBar(unittest.TestCase):
    """healer.b_mark / b_learn / b_busy: only a bar a MOBBED row started (marked where it is decided, confirmed when
    the server took it: the cast's own record cast_wait and the wait busy_until agree) holds the retreat
    (msg_d1208f0117a9; review-retreat-ab-final-20261208 item 1)."""

    def test_a_marked_bar_the_server_took_is_retreat_bs_until_its_end(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act())
        learn_b(m, 100.0)
        self.assertEqual(m["b_bar"], {"t": 100.0, "spell": "Heal", "since": 50.0})
        self.assertNotIn("b_cast", m)
        self.assertTrue(healer.b_busy(bctx(m, 101.0)))
        self.assertFalse(healer.b_busy(bctx(m, 102.6)), "its wait is over")

    def test_a_bar_not_marked_is_not_retreat_bs(self):
        m = {}
        learn_b(m, 100.0)
        self.assertNotIn("b_bar", m)
        c = bctx(m, 101.0)
        self.assertEqual((healer.busy(c), healer.b_busy(c)), (True, False))

    def test_a_refused_mark_goes_another_rules_heal_after_it_is_not_retreat_bs(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act())
        learn_b(m, 100.0, ok=False)
        self.assertNotIn("b_cast", m)
        learn_b(m, 101.0)                                          # the same Heal, not a MOBBED row's
        self.assertNotIn("b_bar", m)

    def test_an_instant_is_no_bar(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act(6074))
        learn_b(m, 100.0, a=heal_act(6074))
        self.assertNotIn("b_bar", m)

    def test_a_fallback_bar_the_server_took_counts(self):
        m = {}
        a = heal_act(6074, fallback=[{"spell": 2054, "target": "2135"}])
        healer.b_mark(bctx(m, 99.95), a)
        learn_b(m, 100.0, a=a, took=2054)
        self.assertEqual(m["b_bar"]["spell"], "Heal")

    def test_a_mark_for_another_action_does_not_count(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act(target="2136"))
        learn_b(m, 100.0, a=heal_act(target="2135"))
        self.assertNotIn("b_bar", m)

    def test_a_bar_of_an_earlier_retreat_is_not_this_ones(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act())
        learn_b(m, 100.0)
        self.assertFalse(healer.b_busy(bctx(m, 101.0, since=100.5)))

    def test_a_newer_bar_that_cut_it_is_not_retreat_bs(self):
        m = {}
        healer.b_mark(bctx(m, 99.95), heal_act())
        learn_b(m, 100.0)
        learn_b(m, 101.8, a=heal_act(2050))                        # another rule's Lesser Heal cut it
        c = bctx(m, 102.0)
        self.assertEqual((healer.busy(c), healer.b_busy(c)), (True, False))


def bar_lines(s):
    return [json.loads(x) for x in s.guard.log_path.read_text(encoding="utf-8").splitlines() if '"cast_bar"' in x]


class HealerGuard(unittest.TestCase):
    """The real way (record -> module 2 -> guard -> fake game): Heal on the tank at 1000 (2.5 s bar)."""

    def heal(self, s):
        s.mobs = [mob("m1", (6, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, hp=50, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual((act(d).get("spell"), d["by"]), (HEAL, "Owenheal/C_fight/C4_heal"))

    def test_a_pushed_back_bar_holds_past_its_own_timing(self):
        got = {}
        for shown in (True, False):
            s = Sim()
            self.heal(s)
            by = []
            for k, look in enumerate(((2200, 1000.95), (1300, 1001.95), (200, 1002.95))):   # ends 1003.15
                s.party["Owenheal"].update(seen(*look) if shown else UNSEEN)
                d = s.round()
                by.append((d["by"], act(d).get("spell")))
            got[shown] = by
            if shown:
                self.assertEqual([x["cast_bar"] for x in bar_lines(s)], ["pushed"])
                self.assertEqual(act(s.round()).get("spell"), HEAL, "1004: the server's bar is over")
            else:
                self.assertEqual([x["cast_bar"] for x in bar_lines(s)], ["unseen"])
        self.assertEqual(got[True], [("Owenheal/C_fight/C0_casting", None)] * 3, "1003: the bar still runs")
        self.assertEqual(got[False][:2], [("Owenheal/C_fight/C0_casting", None)] * 2)
        self.assertEqual(got[False][2], ("Owenheal/C_fight/C4_heal", HEAL), "unseen: its own timing, as before")

    def test_a_pushback_the_size_of_the_look_latency_does_not_hold_it(self):
        """Supervisor msg_4671cefcdf99: the collector sent its looks 0.4 s before the guard decides (record ts =
        now - 0.4) and the viewer's look came back 0.3 s later (read_ts = now - 0.1): a bar seen ending 0.35 s after
        its own timing is that latency (it acts at 1003, as with its own timing), one 0.6 s later a pushback (it
        holds at 1003)."""
        got = {}
        for push in (0.35, 0.6):
            s = Sim()
            orig = s.pipe.process
            s.pipe.process = lambda rec, now, orig=orig: orig({**rec, "ts": rec["ts"] - 0.4}, now)
            self.heal(s)                                           # Heal at 1000: its own timing ends 1002.5
            for _k in range(2):                                    # 1001, 1002
                rt = s.now[0] - 0.1
                s.party["Owenheal"].update(seen(round((1002.5 + push - rt) * 1000), rt))
                self.assertEqual(s.round()["by"], "Owenheal/C_fight/C0_casting")
            s.party["Owenheal"].update(UNSEEN)
            d = s.round()                                          # 1003
            got[push] = (d["by"], act(d).get("spell"), [(x["cast_bar"], x.get("lag_s")) for x in bar_lines(s)])
        self.assertEqual(got[0.35], ("Owenheal/C_fight/C4_heal", HEAL, []), "latency: its own timing")
        self.assertEqual(got[0.6], ("Owenheal/C_fight/C0_casting", None, [("pushed", 0.3), ("unseen", None)]),
                         "a pushback holds")

    def test_seen_ended_it_acts_a_round_early(self):
        s = Sim()
        self.heal(s)
        s.party["Owenheal"].update(idle(1000.95))
        self.assertEqual(s.round()["by"], "Owenheal/C_fight/C0_casting")
        s.party["Owenheal"].update(idle(1001.95))
        d = s.round()                                              # 1002: before 1002.5
        self.assertEqual((d["by"], act(d).get("spell")), ("Owenheal/C_fight/C4_heal", HEAL))
        self.assertEqual([x["cast_bar"] for x in bar_lines(s)], ["ended"])


class MageGuard(unittest.TestCase):
    def test_a_pushed_back_fireball_holds(self):
        got = {}
        for shown in (True, False):
            s = TM.Sim()
            s.ex.unavailable["Fire Blast"] = 1e12
            s.ex.unavailable["Frostbolt"] = 1e12
            s.fight([TM.mob("A", (1, 0, 0), "Owentank")])
            s.hold_threat()
            t = s.now[0]
            d = s.round()
            self.assertEqual(act(d).get("spell"), TM.FBALL)
            bar = mage.cast_time(SimpleNamespace(skill=lambda n: skills_mod.entry(s.guard.skills, n)),
                                 s.ex.spell(TM.FBALL))
            self.assertGreater(bar, 2.0)
            own_end = t + bar
            n = 0
            while s.now[0] < own_end:                          # the rounds inside its own timing
                rt = s.now[0] - 0.05
                left = round((own_end + 0.8 - rt) * 1000)          # pushed back 0.8 s
                s.party["Owenfrost"].update(seen(left, rt, spell_id=TM.FBALL, name="Fireball", viewer="Owenheal",
                                                 total_ms=round(bar * 1000)) if shown else UNSEEN)
                self.assertEqual(s.round()["by"], "Owenfrost/C_fight/C0_casting")
                n += 1
            self.assertGreaterEqual(n, 2)
            s.party["Owenfrost"].update(UNSEEN)
            got[shown] = s.round()["by"]                       # the round after its own timing
        self.assertEqual(got[True], "Owenfrost/C_fight/C0_casting", "the server's bar runs 0.8 s longer")
        self.assertNotEqual(got[False], "Owenfrost/C_fight/C0_casting", "unseen: its own timing")


class PaladinGuard(unittest.TestCase):
    def test_a_pushed_back_holy_light_holds(self):
        got = {}
        for shown in (True, False):
            s = TP.Sim()
            s.round()
            s.set("Owenheal", alive=False)
            s.set("Owenblade", hp=15, pos=(5, 0, 0))
            s.set("Owenfrost", auras=[])                         # a buff missing: what it does once the bar is over
            t = s.now[0]
            self.assertEqual(act(s.round()).get("spell"), TP.HOLY_LIGHT)
            s.set("Owenblade", hp=100)
            for k in (1, 2):                                     # pushed: ends t + 3.3 (its own: t + 2.5)
                rt = t + k - 0.05
                s.party["Owenlight"].update(seen(round((t + 3.3 - rt) * 1000), rt, spell_id=TP.HOLY_LIGHT,
                                                 name="Holy Light", viewer="Owenblade") if shown else UNSEEN)
                self.assertEqual(s.round()["by"], "Owenlight/emergency_heal/casting")
            got[shown] = s.round()["by"]                       # t + 3
        self.assertEqual(got[True], "Owenlight/emergency_heal/casting")
        self.assertEqual(got[False], "Owenlight/buffs", "unseen: the bar is over at t + 2.5, as before")


# ------------------------------------------------------------------------------------------------------------------- C
# Supervisor for the user (msg_93b5c09eaa35, a bug fix): "读条中只有 C2_danger 救自己（Desperate Prayer、Shield）可以在 GCD
# 过后顶掉读条，其他都等读条结束。法师（Frostbolt/Fireball 读条中插 Frost Nova 等）也按同样原则检查一遍".
def sent_kinds(s):
    return [(a[0], a[1].get("spell")) for a in s.sent]


class HealerBar(unittest.TestCase):
    """Owenheal's Heal on the tank at 1000 (2.5 s bar, the tree's global cooldown to 1001.5)."""

    def heal(self, s, hp=50):
        s.mobs = [mob("m1", (6, 0, 0), attacking="Owentank")]
        s.set("Owentank", combat=True, hp=hp, pos=(5, 0, 0))
        d = s.round()
        self.assertEqual(act(d).get("spell"), HEAL)

    def test_an_instant_for_someone_else_in_danger_waits_for_the_bar(self):
        s = Sim()
        self.heal(s)
        s.set("Owentank", hp=15)                          # C2_danger would shield him (an instant)
        for _ in range(2):                                # 1001 (in the global cooldown), 1002 (after it)
            d = s.round()
            self.assertEqual((d["by"], s.sent), ("Owenheal/C_fight/C0_casting", []))
        d = s.round()                                     # 1003: the bar is over
        self.assertEqual((d["by"], act(d).get("spell"), act(d).get("target")),
                         ("Owenheal/C_fight/C2_danger", PWS, "2136"))

    def test_its_self_save_cuts_the_bar_after_the_global_cooldown(self):
        s = Sim()
        self.heal(s)
        s.set("Owenheal", hp=12, combat=True, attackers=["m1"])
        d = s.round()                                     # 1001: inside the global cooldown: nothing, not even it
        self.assertEqual((d["by"], s.sent), ("Owenheal/C_fight/C0_casting", []))
        d = s.round()                                     # 1002: Desperate Prayer, the shield as its fallback
        self.assertEqual((d["by"], act(d).get("spell"), act(d).get("target")),
                         ("Owenheal/C_fight/C0_self_save", DP, None))
        self.assertEqual([f["spell"] for f in act(d)["fallback"]], [PWS])
        d = s.round()                                     # 1003: the server cancelled the Heal: no bar to wait for
        self.assertNotEqual(d["by"], "Owenheal/C_fight/C0_casting")
        self.assertEqual([(x["cast_bar"], x["spell"], x["by"]) for x in bar_lines(s)],
                         [("cut", "Heal", "Desperate Prayer")])

    def test_its_self_save_comes_before_the_main_in_danger(self):
        """Both in danger during the bar (a Heal on the main): only its own save may cut the bar, so that one."""
        s = Sim()
        self.heal(s)
        s.set("Owentank", hp=15)
        s.set("Owenheal", hp=12, combat=True, attackers=["m1"])
        s.round()
        d = s.round()
        self.assertEqual((d["by"], act(d).get("spell")), ("Owenheal/C_fight/C0_self_save", DP))

    def test_no_self_save_when_it_is_not_in_danger(self):
        s = Sim()
        s.set("Owenheal", hp=40)                                  # low, not falling: no danger by C2's line
        self.heal(s)
        s.set("Owenheal", hp=40, combat=True, attackers=["m1"])   # hit, still not in danger
        s.round()
        d = s.round()
        self.assertEqual((d["by"], s.sent), ("Owenheal/C_fight/C0_casting", []))

    def test_a_walk_to_the_safe_spot_waits_for_the_bar(self):
        s = Sim()
        s.walk_in()                                       # trail x = 0 .. 55, following the main
        s.set("Owentank", pos=(55, 0, 0), combat=True, hp=50)
        s.mobs = [mob("m1", (60, 0, 0), attacking="Owentank")]
        for _ in range(3):                                # the fight's first round leaves the follow
            d = s.round()
            if act(d).get("spell") == HEAL:
                break
        self.assertEqual(act(d).get("spell"), HEAL)
        t = s.now[0] - 1.0
        s.set("Owenheal", attackers=["m2"])
        s.mobs.append(mob("m2", (56, 2, 0), attacking="Owenheal"))   # C3 would walk off at once
        while s.now[0] < t + 2.5:
            d = s.round()
            self.assertEqual((d["by"], s.sent), ("Owenheal/C_fight/C0_casting", []))
        d = s.round()
        self.assertEqual((d["by"], act(d).get("do")), ("Owenheal/C_fight/C3_safe_spot", "move"))

    def test_out_of_combat_the_follow_waits_for_the_bar(self):
        s = Sim()
        s.set("Owentank", pos=(3, 0, 0))
        s.set("Owenfrost", hp=60, pos=(10, 0, 0))
        d = s.round()                                     # Lesser Heal (top rank: 2.5 s)
        self.assertEqual(d["by"], "Owenheal/B_out_of_combat/heal_below_70")
        s.set("Owenfrost", hp=100)
        s.set("Owentank", pos=(30, 0, 0))                 # the main walks off: a follow is due
        for _ in range(2):
            d = s.round()
            self.assertEqual((d["by"], s.sent), ("Owenheal/B_out_of_combat/casting", []))
        self.assertEqual(act(s.round()).get("do"), "follow")

    def test_the_tree_holds_a_second_pass_after_a_cast_bar(self):
        """The second action of a round (decide/pairing.py): after a Heal nothing more, the tree's own C0 holds (the
        pass is dropped as "nothing"; pairing's "cast_bar" is the backstop); after its self-save during a bar the
        second pass casts nothing either (one global cooldown)."""
        p = Party(who=("Owenheal",), gcd_s=1.5)
        p.settings = {"Owenheal": {"second_action": True}}
        p.set("Owentank", pos=(5, 0, 0), combat=True, hp=50, target="A", attackers=["A"])
        p.set("Owenheal", pos=(-10, 0, 0), combat=True)
        p.mobs = [pmob("A", (6, 0, 0), "Owentank")]
        g = p.guards["Owenheal"]
        d = p.round()["Owenheal"]
        self.assertEqual((d["action"]["spell"], d["second"]), (HEAL, None))
        self.assertEqual(g.stats["second_skip"], {"nothing": 1})
        p.set("Owenheal", hp=12, combat=True, attackers=["A"])
        d = p.round()["Owenheal"]                          # in the global cooldown: no first action, no second pass
        self.assertEqual((d["action"], d["by"]), (None, "Owenheal/C_fight/C0_casting"))
        d = p.round()["Owenheal"]
        self.assertEqual((d["action"]["spell"], d["by"]), (DP, "Owenheal/C_fight/C0_self_save"))
        self.assertTrue(d["second"] is None or d["second"]["action"]["do"] != "cast", d["second"])


def retreat_back():
    """The party walked east and stood; mobs come from the east until module 2 calls the retreat
    (decide/tests/test_retreat.py)."""
    b = TR.Back()
    b.p.walkers = {n: 7.0 for n in IDS}
    TR.retreating(b)
    return b


# ------------------------------------------------------------------------------------- the retreat exception, 2026-12-09
# Supervisor msg_d1208f0117a9: "撤退例外——大撤退开始时马上走，丢掉正在读的条（撤退是保命，晚 1.5-3 秒起步比丢一个读条代价
# 大）；撤退 b 允许的站着读条照旧". The retreat's walk no longer waits for a bar of before the retreat: its move goes out
# and drops the bar (shared.bar_drop_mark / drop_cast_bar: the wait ends once the server took the move, one
# {"cast_bar": "dropped", "why": "retreat"} line); only a bar a MOBBED row started (撤退 b, healer.b_busy) holds the
# retreat (reviews/review-retreat-ab-final-20261208.md item 1). Outside retreats C is unchanged (the classes above).
def bar_from_before(g, now, spell="Heal", sid=2054, cast_s=2.5, ago=0.9, target="2136"):
    """Its own `spell` accepted `ago` s before `now` (a bar of cast_s): the guard's memory as shared.learn_common
    leaves it (the wait, follow_cast_bar's record, the cast's own record, the global cooldown). -> the cast's time."""
    t = now - ago
    g.memory.update(busy_until=t + cast_s, gcd_until=max(g.memory.get("gcd_until", 0.0), t + 1.5),
                    cast_bar={"t": t, "spell": spell, "id": sid, "own": t + cast_s,
                              "max": t + cast_s + S.BAR_PUSH_MAX_S, "until": t + cast_s},
                    cast_wait={"t": t, "spell": spell, "target": target, "gcd_before": 0.0, "busy_before": None,
                               "busy": t + cast_s, "prev": None})
    return t


def retreat_with_bar(who="Owenheal", settings=None, **bar):
    """retreat_back, `who` casting a bar (bar_from_before: Heal by default) in the round the retreat begins: every
    round before, a bar 0.9 s in. -> (the Back scene, the retreat's first round, the bar's cast time)"""
    b = TR.Back()
    b.p.walkers = {n: 7.0 for n in IDS}
    b.p.settings = settings or {}
    b.coming()
    g = b.p.guards[who]
    for _ in range(3):
        t = bar_from_before(g, b.p.now[0], **bar)
        res = b.round()
        if b.p.pipe.retreat.state == "retreat":
            return b, res, t
    raise AssertionError(f"no retreat: {b.p.pipe.retreat.state}")


def party_bar_lines(b, who):
    path = b.p.tmp / "logs" / f"decide_{who}.jsonl"
    return [d for d in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "cast_bar" in d]


def walk_due(g):
    """Its retreat walk is due this round, as in a retreat's first round (no move of it under way): the last action
    (a move of the scene's walk, or nothing) counts as learnt and no move is remembered, so the walk sends one."""
    a = (g.last or {}).get("action") or {}
    assert a.get("do") in (None, "move"), a
    g.memory["last_t"] = (g.last or {}).get("t")
    g.memory["move"] = None


class HealerRetreatBar(unittest.TestCase):
    """A retreat begins while its own Heal (2.5 s, from the fight) runs: the walk goes the same round and drops it."""

    def test_the_walk_goes_at_once_and_drops_the_bar(self):
        b, res, t = retreat_with_bar()
        d = res["Owenheal"]
        self.assertEqual((d["by"], act(d).get("do")), ("Owenheal/R_retreat/walk", "move"), "not waiting for the bar")
        g = b.p.guards["Owenheal"]
        self.assertGreater(g.memory["busy_until"], b.p.now[0] - 1.0, "the bar still ran when it walked")
        self.assertEqual(party_bar_lines(b, "Owenheal"), [])
        sent = g.last["t"]
        b.round()                                         # learns the accepted move: the move cancelled the bar
        self.assertEqual(g.memory["busy_until"], sent, "the wait ends at the move")
        self.assertNotIn("cast_bar", g.memory, "follow_cast_bar follows it no more")
        self.assertNotIn("bar_drop", g.memory)
        self.assertEqual([(x["cast_bar"], x["why"], x["spell"], x["left_s"], x["after_s"])
                          for x in party_bar_lines(b, "Owenheal")],
                         [("dropped", "retreat", "Heal", round(t + 2.5 - sent, 2), round(sent - t, 2))])

    def test_with_the_second_action_the_emergency_instant_goes_the_same_round(self):
        """The walk first, then (second pass, after it learnt the move: the bar dropped) the retreat's emergency
        instant on the tank in danger (instant_heal: the shield)."""
        b = TR.Back()
        b.place(Owentank={"hp": 15, "combat": True, "attackers": ["m0"]})
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.settings = {"Owenheal": {"second_action": True}}
        b.coming()
        g = b.p.guards["Owenheal"]
        for _ in range(3):
            bar_from_before(g, b.p.now[0], ago=2.0)        # 0.5 s left, out of the global cooldown
            res = b.round()
            if b.p.pipe.retreat.state == "retreat":
                break
        d = res["Owenheal"]
        self.assertEqual((d["by"], act(d).get("do")), ("Owenheal/R_retreat/walk", "move"))
        self.assertEqual(((d["second"] or {}).get("by"), ((d["second"] or {}).get("action") or {}).get("spell")),
                         ("Owenheal/R_retreat/instant_heal", SPELL["Owenheal"]["Power Word: Shield"]), d["second"])
        self.assertEqual([x["cast_bar"] for x in party_bar_lines(b, "Owenheal")], ["dropped"])

    def test_its_own_emergency_comes_between_the_legs(self):
        """In danger itself with a bar of before the retreat: no self-save row holds the walk any more; the walk
        goes, then in a round the walk sends no move the retreat's instant_heal saves it (Desperate Prayer)."""
        b, _res, _t = retreat_with_bar()
        g = b.p.guards["Owenheal"]
        b.p.set("Owenheal", hp=14, combat=True, attackers=["m0"])
        bar_from_before(g, b.p.now[0], ago=2.0)           # out of the global cooldown: its self-save could go
        walk_due(g)
        res = b.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        got = []
        for _ in range(4):                                # the rounds the walk sends no move: its emergency instant
            res = b.round()
            got.append((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")))
            if got[-1][1] is not None:
                break
        self.assertEqual(got[-1], ("Owenheal/R_retreat/instant_heal", SPELL["Owenheal"]["Desperate Prayer"]), got)
        self.assertTrue(all(x == ("Owenheal/R_retreat/walk", None) for x in got[:-1]), got)

    def test_a_refused_walk_drops_nothing(self):
        b = TR.Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.coming()
        g = b.p.guards["Owenheal"]
        b.p.games["Owenheal"].fail["move_to"] = "ERR no path"
        for _ in range(3):
            bar_from_before(g, b.p.now[0])
            res = b.round()
            if b.p.pipe.retreat.state == "retreat":
                break
        self.assertEqual(res["Owenheal"]["by"], "Owenheal/R_retreat/walk")
        end = g.memory["busy_until"]
        b.round()
        self.assertEqual((g.memory["busy_until"], party_bar_lines(b, "Owenheal")), (end, []),
                         "the server refused the move: the bar runs on")


class MageBar(unittest.TestCase):
    """Owenfrost's Fireball on the tank's target (Fire Blast and Frostbolt kept out), Owenheal 60 yd off."""

    def fireball(self, s):
        s.ex.unavailable["Fire Blast"] = 1e12
        s.ex.unavailable["Frostbolt"] = 1e12
        s.set("Owenheal", pos=(-60, 0, 0))
        s.fight([TM.mob("A", (1, 0, 0), "Owentank")], me=(0, 15, 0))
        s.hold_threat()
        t = s.now[0]
        self.assertEqual(act(s.round()).get("spell"), TM.FBALL)
        return t

    def test_its_survive_frost_nova_cuts_the_bar_after_the_global_cooldown(self):
        s = TM.Sim()
        t = self.fireball(s)
        s.mobs.append(TM.mob("X", (1, 15, 0), "Owenfrost"))
        s.set("Owenfrost", hp=40, combat=True, attackers=["X"])
        d = s.round()                                     # t + 1: inside the global cooldown
        self.assertEqual((d["by"], s.sent), ("Owenfrost/C_fight/C0_casting", []))
        d = s.round()                                     # t + 2: Frost Nova
        self.assertEqual((d["by"], act(d).get("spell")), ("Owenfrost/C_fight/C0_self_save", TM.NOVA))
        self.assertLess(s.now[0] - 1.0, t + 3.0, "inside the Fireball's bar")
        d = s.round()
        self.assertNotEqual(d["by"], "Owenfrost/C_fight/C0_casting", "the bar is cut: C2_survive walks / fights on")

    def test_in_owenheals_reach_no_frost_nova_into_the_bar(self):
        """Hit in melee and low, but Owenheal is 20 yd off and sees it: no emergency of its own (C2_survive's own
        condition), the bar runs out."""
        s = TM.Sim()
        t = self.fireball(s)
        s.set("Owenheal", pos=(-20, 15, 0), seen_by=["Owenfrost"])
        s.mobs.append(TM.mob("X", (1, 15, 0), "Owenfrost"))
        s.set("Owenfrost", hp=40, combat=True, attackers=["X"])
        while s.now[0] < t + 3.0:
            d = s.round()
            self.assertEqual((d["by"], s.sent), ("Owenfrost/C_fight/C0_casting", []))

    def test_the_survive_walk_and_fire_blast_wait_for_the_bar(self):
        """Low and far from Owenheal but nothing on it in melee: C2_survive would walk (or Fire Blast): it waits."""
        s = TM.Sim()
        t = self.fireball(s)
        s.walked("Owenfrost", [(x, 15, 0) for x in range(-40, 1, 5)])
        s.mobs.append(TM.mob("X", (1, 35, 0), "Owenfrost"))   # a caster 20 yd off
        s.set("Owenfrost", hp=40, combat=True, attackers=["X"])
        s.ex.unavailable.pop("Fire Blast", None)
        while s.now[0] < t + 3.0:
            d = s.round()
            self.assertEqual((d["by"], s.sent), ("Owenfrost/C_fight/C0_casting", []))
        self.assertEqual(s.round()["by"], "Owenfrost/C_fight/C2_survive")

    def test_a_retreat_does_not_wait_for_the_bar_its_frost_nova_and_walk_go_at_once(self):
        """Supervisor msg_d1208f0117a9: a Frostbolt running at the retreat's start: the retreat's Frost Nova (two
        mobs on it in melee, out of the global cooldown) goes at once and cuts it; inside the global cooldown the
        walk goes and drops it."""
        b = retreat_back()
        g = b.p.guards["Owenfrost"]
        mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
        b.p.mobs += [pmob("a", (mx + 2, my, 0), "Owenfrost"), pmob("b", (mx + 1, my + 2, 0), "Owenfrost")]
        b.p.set("Owenfrost", attackers=["a", "b"], combat=True)
        bar_from_before(g, b.p.now[0], spell="Frostbolt", sid=SPELL["Owenfrost"]["Frostbolt"], ago=2.0)
        res = b.round()
        self.assertEqual((res["Owenfrost"]["by"], act(res["Owenfrost"]).get("spell")),
                         ("Owenfrost/R_retreat/frost_nova", SPELL["Owenfrost"]["Frost Nova"]))
        b.round()
        self.assertEqual([(x["cast_bar"], x["spell"], x["by"]) for x in party_bar_lines(b, "Owenfrost")],
                         [("cut", "Frostbolt", "Frost Nova")])

    def test_a_frostbolt_at_the_retreats_start_the_walk_goes_and_drops_it(self):
        b, res, t = retreat_with_bar("Owenfrost", spell="Frostbolt", sid=SPELL["Owenfrost"]["Frostbolt"])
        self.assertEqual((res["Owenfrost"]["by"], act(res["Owenfrost"]).get("do")), ("Owenfrost/R_retreat/walk", "move"))
        b.round()
        self.assertEqual([(x["cast_bar"], x["why"], x["spell"]) for x in party_bar_lines(b, "Owenfrost")],
                         [("dropped", "retreat", "Frostbolt")])
        self.assertNotIn("cast_bar", b.p.guards["Owenfrost"].memory)

    def test_in_danger_with_a_bar_in_a_retreat_one_mob_on_it_gets_frost_nova_at_once(self):
        """Low, out of Owenheal's reach, one mob on it in melee: in the retreat no row waits for the bar; since
        2026-12-13 (wow commander msg_266b31f88c5c, r_chased) a mob on it in melee gets the retreat's Frost Nova, one
        mob is enough (before: the walk; 15:55 Anathemus killed it walking), which cuts the bar at once."""
        b, _res, _t = retreat_with_bar("Owenfrost", spell="Frostbolt", sid=SPELL["Owenfrost"]["Frostbolt"])
        g = b.p.guards["Owenfrost"]
        mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
        b.p.mobs += [pmob("a", (mx + 2, my, 0), "Owenfrost")]
        b.p.set("Owenfrost", hp=40, attackers=["a"], combat=True)
        b.p.set("Owenheal", pos=(b.p.pos("Owenheal")[0] - 60, 0, 0))
        bar_from_before(g, b.p.now[0], spell="Frostbolt", sid=SPELL["Owenfrost"]["Frostbolt"], ago=2.0)
        walk_due(g)
        res = b.round()
        self.assertEqual((res["Owenfrost"]["by"], act(res["Owenfrost"]).get("spell")),
                         ("Owenfrost/R_retreat/chased", SPELL["Owenfrost"]["Frost Nova"]))


class PaladinBar(unittest.TestCase):
    """Checked, unchanged (the same principle only where the same bug is): its self_save is the tree's first node
    and cuts its own bar after the global cooldown (allowed); the rescue and the retreat break a bar on someone else
    by an earlier Supervisor design (decide/README.md: "救治疗、大撤退、上浮在它前面，照常会打断读条")."""

    def test_its_self_save_cuts_its_holy_light_and_the_wait_ends(self):
        s = TP.Sim()
        s.round()
        s.set("Owenheal", alive=False)
        s.set("Owenblade", hp=15, pos=(5, 0, 0))
        self.assertEqual(act(s.round()).get("spell"), TP.HOLY_LIGHT)
        s.set("Owenblade", hp=100)
        s.mobs = [TP.mob("W", (1, 0, 0), "Owenlight")]
        s.set("Owenlight", hp=12, combat=True, attackers=["W"])
        d = s.round()                                     # in the global cooldown: the bar's hold
        self.assertEqual(d["by"], "Owenlight/emergency_heal/casting")
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/self_save")
        d = s.round()
        self.assertNotEqual(d["by"], "Owenlight/emergency_heal/casting", "cut: no wait for a bar that is gone")

    def test_the_retreat_walk_drops_its_holy_light_and_says_so(self):
        """Its retreat walk broke such a bar before already (its 2026-12-08 design); now the wait ends with it and the
        log says so (shared.bar_drop_mark: every tree's walk)."""
        b, res, _t = retreat_with_bar("Owenlight", spell="Holy Light", sid=SPELL["Owenlight"]["Holy Light"],
                                      target=IDS["Owenblade"])
        self.assertEqual((res["Owenlight"]["by"], act(res["Owenlight"]).get("do")), ("Owenlight/R_retreat/walk", "move"))
        b.round()
        self.assertEqual([(x["cast_bar"], x["why"], x["spell"]) for x in party_bar_lines(b, "Owenlight")],
                         [("dropped", "retreat", "Holy Light")])


class HealerRetreatB(unittest.TestCase):
    """Retreat a/b (main 3cb1ef4: the mobbed_heal group / MOBBED table, self_guard, mobbed_instant) under A and C, and
    the retreat exception (msg_d1208f0117a9): MOBBED's casting row holds on the server's bar like C0, but only for a
    bar a MOBBED row started (healer.b_busy); nothing of the retreat casts into that bar but its self-save; a bar of
    before the retreat holds nothing, the walk drops it (review-retreat-ab-final-20261208 item 1)."""

    def test_the_mobbed_rows_hold_on_the_servers_pushed_bar(self):
        got = {}
        for shown in (True, False):
            s = RB.Scene()
            s.mob_on("Owenlight")
            self.assertEqual(act(s.round()["Owenheal"]).get("do"), "move")          # the stop
            t = s.b.p.now[0]
            res = s.round()
            self.assertEqual((act(res["Owenheal"]).get("spell"), res["Owenheal"]["by"]),
                             (HEAL, RB.MOBBED_ROWS + "C4_heal"))
            by = []
            for k in (1, 2, 3):                                                       # its own timing ends t + 2.5
                rt = t + k - 0.05
                s.b.p.party["Owenheal"].update(seen(round((t + 3.3 - rt) * 1000), rt, viewer="Owenlight")
                                               if shown else UNSEEN)
                by.append(s.round()["Owenheal"]["by"])
            got[shown] = by
        self.assertEqual(got[True], [RB.MOBBED_ROWS + "casting"] * 3, "t + 3: the server's bar still runs (A)")
        self.assertEqual(got[False][:2], [RB.MOBBED_ROWS + "casting"] * 2)
        self.assertNotEqual(got[False][2], RB.MOBBED_ROWS + "casting", "unseen: its own timing, as before")

    def test_a_bar_of_retreat_b_is_known_and_held_to_its_end(self):
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        s.round()                                                                     # the stop
        res = s.round()
        self.assertEqual((act(res["Owenheal"]).get("spell"), res["Owenheal"]["by"]), (HEAL, RB.MOBBED_ROWS + "C4_heal"))
        sent = g.last["t"]
        res = s.round()
        self.assertEqual((g.memory["b_bar"]["t"], g.memory["b_bar"]["spell"]), (sent, "Heal"), "b_learn knew it")
        self.assertEqual(g.memory["b_bar"]["since"], g.memory["mobbed"]["since"], "this retreat's")
        end = g.memory["busy_until"]
        got = [res["Owenheal"]["by"]]
        while s.b.p.now[0] < end:
            got.append(s.round()["Owenheal"]["by"])
        self.assertEqual(got, [RB.MOBBED_ROWS + "casting"] * len(got), "held to its end, the walk waits")
        self.assertNotIn("dropped", [x["cast_bar"] for x in party_bar_lines(s.b, "Owenheal")])
        self.assertNotEqual(s.round()["Owenheal"]["by"], RB.MOBBED_ROWS + "casting", "then it goes on")

    def test_a_bar_of_before_the_retreat_is_not_held_while_it_is_hit(self):
        """Review item 1: a fight's Heal still running, Owenlight mobbed, Owenheal itself hit (it may not stand): the
        walk goes at once (before: MOBBED's casting row read it out standing, not counted in the 8 s)."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        s.mob_on("Owenheal", k=1, hp=90, held=False)
        bar_from_before(g, s.b.p.now[0], target=IDS["Owentank"])
        walk_due(g)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"]) for x in party_bar_lines(s.b, "Owenheal")], [("dropped", "retreat")])
        self.assertEqual(RB.stood(s), 0.0)

    def test_a_bar_of_before_the_retreat_is_not_held_when_it_may_stand(self):
        """Owenlight mobbed and Owenheal free to stand, a bar of before the retreat running: not MOBBED's casting row
        (it does not hold that bar) but its C4 row decides as 撤退 b would without the bar, and that stand counts in
        the 8 s."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        bar_from_before(g, s.b.p.now[0], target=IDS["Owentank"])
        res = s.round()
        self.assertEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "C4_heal")
        self.assertNotIn("b_bar", g.memory)
        s.round()
        self.assertGreater(RB.stood(s), 0.0, "counted")

    def test_self_guard_after_the_walk_with_a_bar_of_before(self):
        s = RB.Scene()
        g = s.g()
        bar_from_before(g, s.b.p.now[0], ago=2.0)                                     # out of the global cooldown
        s.mob_on("Owenheal", k=1, hp=75, held=False)                                  # self_guard would shield it
        walk_due(g)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        got = RB.full(s, 6)
        self.assertIn(("cast", RB.PWS, None, "Owenheal/R_retreat/self_guard"), [g[:4] for g in got], got)

    def test_mobbed_itself_a_bar_of_before_it_walks_and_saves_itself_between_the_legs(self):
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenheal", k=3, hp=15)                                              # itself mobbed and in danger
        bar_from_before(g, s.b.p.now[0], ago=2.0)
        walk_due(g)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")),
                         ("Owenheal/R_retreat/instant_heal", RB.DP))

    def test_its_self_save_cuts_a_bar_of_retreat_b(self):
        s = RB.Scene()
        s.mob_on("Owenlight")
        s.round()                                                                     # the stop
        self.assertEqual(act(s.round()["Owenheal"]).get("spell"), HEAL)               # 撤退 b's bar
        s.hp("Owenheal", 15)                                                          # in danger now
        res = s.round()                                                               # in the global cooldown: hold
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), (RB.MOBBED_ROWS + "casting", []))
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")),
                         (RB.MOBBED_ROWS + "self_save", RB.DP))

    def test_the_case_over_another_bar_does_not_keep_it_on(self):
        """mobbed_track keeps the case on after it is over only while 撤退 b's own bar runs (b_busy): with another bar
        of its own running the case ends at once (its mobbed_end line this round) and the walk drops that bar."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        s.round()                                                                     # the stop: the case is on
        bar_from_before(g, s.b.p.now[0], target=IDS["Owentank"])                      # not a MOBBED row's bar
        s.hp("Owenlight", 80)
        res = s.round()
        self.assertEqual([x["why"] for x in s.lines("mobbed_end")], ["hp"], "over this round")
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))


class RootedBar(unittest.TestCase):
    """Supervisor msg_b6ee00c67622 (reviews/review-castbar-retreat-exception-20261209.md item 1): "定身结束时，按定身表
    读的条读完再走（和 C 的原则一致，只有'大撤退开始那一刻'丢读条）". Switch retreat_rooted on (test_rooted's scenes): a
    bar a ROOTED row started (shared.bar_marked kind "root", bar_learn) still running when the root is over is read out
    (R_retreat/rooted_bar: only its self-save cuts it), then the walk; before: the walk dropped it at the root's end and
    the console said "大撤退开始马上走"."""

    def heal_rooted(self, **kw):
        """test_rooted.Healer.scene (Owenheal rooted, Owenlight 10 yd off at 50 %, still on its way to a point): its
        ROOTED C4 row's Heal (2.5 s) on Owenlight. -> (scene, guard, the Heal's send time)"""
        s = TRo.Healer.scene(self, speed=3.0, **kw)
        res = s.round()
        self.assertEqual((act(res["Owenheal"]).get("spell"), res["Owenheal"]["by"]),
                         (HEAL, "Owenheal/R_retreat/rooted/C4_heal"))
        g = s.g("Owenheal")
        return s, g, g.last["t"]

    def test_the_healer_root_ends_with_1_5_s_left_the_bar_is_read_out_then_the_walk(self):
        s, g, sent = self.heal_rooted()
        s.free("Owenheal")
        got = []
        for _ in range(3):
            d = s.b.p.now[0]
            res = s.round()
            got.append((round(sent + 2.5 - d, 2), res["Owenheal"]["by"], act(res["Owenheal"]).get("do")))
        self.assertEqual(g.memory["root_bar"], {"t": sent, "spell": "Heal", "since": TR_since(s.b)})
        self.assertEqual(got, [(1.5, "Owenheal/R_retreat/rooted_bar/casting", None),
                               (0.5, "Owenheal/R_retreat/rooted_bar/casting", None),
                               (-0.5, "Owenheal/R_retreat/walk", "move")], "read out, then the walk")
        s.round()
        self.assertEqual(party_bar_lines(s.b, "Owenheal"), [], "nothing dropped")
        self.assertEqual([x["why"] for x in s.lines("Owenheal", "rooted_end")], ["free"])

    def test_the_mage_root_ends_with_1_5_s_left_its_fireball_is_read_out_then_the_walk(self):
        s = TRo.Scene()
        s.root("Owenfrost")
        s.near("a", "Owenfrost", 32.0)                                 # Fireball's 35 yd only (3.0 s)
        res = s.round()
        self.assertEqual((act(res["Owenfrost"]).get("spell"), res["Owenfrost"]["by"]),
                         (TM.FBALL, "Owenfrost/R_retreat/rooted/nuke"))
        g = s.g("Owenfrost")
        end = g.last["t"] + 3.0                                        # its Fireball's bar (the skill file's cast_s)
        s.free("Owenfrost")
        s.b.p.now[0] += 0.5                                            # the root ends with 1.5 s of it left
        got = []
        for _ in range(3):
            d = s.b.p.now[0]
            res = s.round()
            got.append((round(end - d, 2), res["Owenfrost"]["by"], act(res["Owenfrost"]).get("do")))
        self.assertEqual(got, [(1.5, "Owenfrost/R_retreat/rooted_bar/casting", None),
                               (0.5, "Owenfrost/R_retreat/rooted_bar/casting", None),
                               (-0.5, "Owenfrost/R_retreat/walk", "move")], "no Frost Nova, no walk into it")
        s.round()
        self.assertEqual(party_bar_lines(s.b, "Owenfrost"), [])

    def test_its_self_save_cuts_a_rooted_bar_after_the_root(self):
        s, g, _sent = self.heal_rooted()
        s.free("Owenheal")
        s.b.p.set("Owenheal", hp=15)                                    # in danger itself (C2's line)
        res = s.round()                                                # inside the Heal's global cooldown
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), ("Owenheal/R_retreat/rooted_bar/casting", []))
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")),
                         ("Owenheal/R_retreat/rooted_bar/self_save", DP))

    def test_retreat_bs_own_heal_after_a_rooted_one_is_held_by_its_own_rows(self):
        """撤退 b's Heal after a ROOTED Heal of the same spell in the same retreat: its own casting row holds it, not
        rooted_bar (the cast time tells the two apart: review N5, b_busy without the cast time); the rooted bar's rest
        is no stand of 撤退 b (its 8 s start with its own Heal)."""
        s = RB.Scene(settings=TRo.switched())
        p, g = s.b.p, s.g()
        p.party["Owenheal"]["auras"] = [TRo.aura("Frost Nova", 3.0)]
        p.walkers["Owenheal"] = 0.0
        s.mob_on("Owenlight")
        got, t = [], {}
        for k in range(5):
            if k == 1:
                p.party["Owenheal"]["auras"] = []                       # the root is over, 1.5 s of the Heal left
                p.walkers["Owenheal"] = 7.0
            t[k] = p.now[0]
            res = s.round()
            got.append((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")))
        self.assertEqual(got, [("Owenheal/R_retreat/rooted/C4_heal", HEAL),
                               ("Owenheal/R_retreat/rooted_bar/casting", None),
                               ("Owenheal/R_retreat/rooted_bar/casting", None),
                               (RB.MOBBED_ROWS + "C4_heal", HEAL),
                               (RB.MOBBED_ROWS + "casting", None)])
        self.assertEqual((g.memory["root_bar"]["t"], g.memory["b_bar"]["t"]), (t[0], t[3]))
        self.assertEqual(g.memory["mobbed_stand"]["t"], t[3], "the stand begins with 撤退 b's own Heal")

    def test_switched_off_during_the_bar_the_walk_drops_it_as_before(self):
        s, g, _sent = self.heal_rooted()
        s.free("Owenheal")
        s.b.p.settings = TRo.switched(False)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"]) for x in party_bar_lines(s.b, "Owenheal")], [("dropped", "retreat")])

    def test_a_bar_of_the_retreats_start_the_root_kept_is_dropped_at_its_end_and_said_so(self):
        """A bar no ROOTED row started (one of the retreat's start, the ROOTED casting row held it while rooted): the
        walk drops it once the root is over; its line says "root_end" (the console: 定身结束), not the retreat's start."""
        s = TRo.Healer.scene(self, speed=3.0)
        g = s.g("Owenheal")
        bar_from_before(g, s.b.p.now[0], ago=0.2, target=IDS["Owenlight"])
        res = s.round()
        self.assertEqual(res["Owenheal"]["by"], "Owenheal/R_retreat/rooted/casting")
        s.free("Owenheal")
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"], x.get("held")) for x in party_bar_lines(s.b, "Owenheal")],
                         [("dropped", "root_end", "root")])

    # --- review-castbar-followups-20261209 (APPROVED, 4 low; Supervisor msg_9760a9a6f6b4 "其他低问题下一批修") ---------
    def test_switched_off_after_the_root_a_rooted_bar_dropped_is_no_root_end(self):
        """Item 1, P1: a ROOTED row's Heal, the root over, one rooted_bar/casting round, then the switch goes off: the
        walk drops it with why "retreat": it began in the hold (its cast time is the hold's first read), so it is no
        bar of the retreat's start."""
        s, g, sent = self.heal_rooted()
        s.free("Owenheal")
        res = s.round()
        self.assertEqual(res["Owenheal"]["by"], "Owenheal/R_retreat/rooted_bar/casting")
        self.assertEqual(g.memory["held_freed"], {"since": TR_since(s.b), "t0": sent, "kind": "root"})
        s.b.p.settings = TRo.switched(False)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"], x.get("held")) for x in party_bar_lines(s.b, "Owenheal")],
                         [("dropped", "retreat", None)])

    def test_a_rooted_bar_through_a_second_root_then_switched_off_is_no_root_end(self):
        """review-lows1-20261209 item 4: a ROOTED row's Heal, the root over, rooted again before the bar is done (a
        second hold, begun after the cast), over again, then the switch goes off: the walk drops it with why "retreat"
        (the bar began in a hold, not before this one: bar_busy(c, "root")), as P1. Rounds 0.4 s apart here so the
        2.5 s bar lasts through both holds."""
        s, g, sent = self.heal_rooted()
        got = []
        for step in ("free", "root", "free", "off"):
            if step == "free":
                s.free("Owenheal")
            elif step == "root":
                s.root("Owenheal")
            else:
                s.b.p.settings = TRo.switched(False)
            s.b.p.now[0] -= 0.6
            res = s.round()
            got.append((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")))
        self.assertEqual(got[0], ("Owenheal/R_retreat/rooted_bar/casting", None))
        self.assertEqual(got[2], ("Owenheal/R_retreat/rooted_bar/casting", None))
        self.assertGreater(g.memory["held_freed"]["t0"], sent, "the second hold began after the cast")
        self.assertEqual(got[3], ("Owenheal/R_retreat/walk", "move"))
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"], x.get("held")) for x in party_bar_lines(s.b, "Owenheal")],
                         [("dropped", "retreat", None)])

    def test_a_bar_of_the_retreats_start_kept_by_a_stun_is_dropped_at_the_stuns_end(self):
        """Item 1, P2: stunned (Hammer of Justice) with the Heal of the retreat's start 0.2 s in: nothing is sent while
        stunned; at the stun's end the walk drops it, why "root_end" with "held": "stun" (the console: 昏迷结束)."""
        s = TRo.Healer.scene(self, speed=3.0)
        p, g = s.b.p, s.g("Owenheal")
        p.party["Owenheal"]["auras"] = [TRo.aura("Hammer of Justice", 2.0)]
        bar_from_before(g, p.now[0], ago=0.2, target=IDS["Owenlight"])
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), ("Owenheal/R_retreat/rooted/stunned", []))
        s.free("Owenheal", "Hammer of Justice")
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        self.assertEqual(g.memory["held_freed"]["kind"], "stun")
        s.round()
        self.assertEqual([(x["cast_bar"], x["why"], x.get("held")) for x in party_bar_lines(s.b, "Owenheal")],
                         [("dropped", "root_end", "stun")])

    def test_rooted_then_stunned_on_top_the_end_is_the_stuns(self):
        """The hold's kind is what held it last: rooted (Frost Nova), a stun on top a round later, both over at once:
        held_freed's kind "stun"."""
        s = TRo.Healer.scene(self, speed=3.0)
        p, g = s.b.p, s.g("Owenheal")
        bar_from_before(g, p.now[0], ago=0.2, target=IDS["Owenlight"])
        self.assertEqual(s.round()["Owenheal"]["by"], "Owenheal/R_retreat/rooted/casting")
        s.root("Owenheal", "Hammer of Justice", 1.0)
        self.assertEqual(s.round()["Owenheal"]["by"], "Owenheal/R_retreat/rooted/stunned")
        s.free("Owenheal", "Hammer of Justice")
        s.free("Owenheal")
        s.round()
        self.assertEqual(g.memory["held_freed"]["kind"], "stun")
        self.assertEqual([x["kind"] for x in s.lines("Owenheal", "rooted")], ["root"], "one hold, begun as a root")

    def test_a_hold_of_an_earlier_retreat_makes_no_root_end(self):
        """Item 3, M9: held_freed of an earlier retreat (its hold began after this bar was cast: a one-round hold just
        before the retreat ended and this one began) says nothing of this retreat: the walk at its start drops the bar
        with why "retreat"."""
        b = TR.Back()
        b.p.walkers = {n: 7.0 for n in IDS}
        b.p.settings = TRo.switched()
        b.coming()
        g = b.p.guards["Owenheal"]
        for _ in range(3):
            t = bar_from_before(g, b.p.now[0])
            g.memory["held_freed"] = {"since": b.p.now[0] - 30.0, "t0": t + 0.5, "kind": "root"}
            res = b.round()
            if b.p.pipe.retreat.state == "retreat":
                break
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        b.round()
        self.assertEqual([(x["cast_bar"], x["why"], x.get("held")) for x in party_bar_lines(b, "Owenheal")],
                         [("dropped", "retreat", None)])

    def test_a_rooted_c2_danger_heal_is_read_out_after_the_root(self):
        """Item 3, M2: the healer's ROOTED C2_danger row marks its bar too. Owenlight at 15 % with a shield of ours on
        him 1 s ago (Weakened Soul: no shield), so C2 reads Heal while rooted; the root is over with its rest left:
        read out (rooted_bar/casting), then the walk, nothing dropped."""
        s = TRo.Healer.scene(self, speed=3.0, light_hp=15, tank_hp=100)
        g = s.g("Owenheal")
        g.memory.setdefault("shield", {})[IDS["Owenlight"]] = s.b.p.now[0] - 1.0
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((a.get("spell"), a.get("target"), res["Owenheal"]["by"]),
                         (HEAL, IDS["Owenlight"], "Owenheal/R_retreat/rooted/C2_danger"))
        sent = g.last["t"]
        s.free("Owenheal")
        got = [s.round()["Owenheal"]["by"] for _ in range(2)]
        self.assertEqual(g.memory["root_bar"], {"t": sent, "spell": "Heal", "since": TR_since(s.b)})
        self.assertEqual(got, ["Owenheal/R_retreat/rooted_bar/casting"] * 2)
        s.round()
        s.round()
        self.assertEqual(party_bar_lines(s.b, "Owenheal"), [], "nothing dropped")

    def test_marks_are_per_kind(self):
        """shared.bar_marked marks only casts; a "b" bar is no "root" bar and the other way round."""
        m = {}
        c = bctx(m, 99.95)
        rule = S.bar_marked(lambda c: heal_act(), "root")
        self.assertEqual(rule.__name__, "<lambda>")
        rule(c)
        self.assertEqual(m["root_cast"]["spell"], 2054)
        self.assertNotIn("b_cast", m)
        self.assertIs(S.bar_marked(lambda c: HOLD, "root")(bctx(m, 99.96)), HOLD)
        c = bctx(m, 100.0)
        last = {"action": heal_act(), "result": {"ok": True, "tool": "cast", "spell_id": 2054,
                                                 "args": {"spell": 2054, "target": "2135"}}, "t": 100.0}
        do, ok, entry, _tid, t, _r = S.learn_common(c, last, lambda e: BARS.get(e.get("name"), 0.0))
        S.bar_learn(c, last, do, ok, entry, t, "root")
        healer.b_learn(c, last, do, ok, entry, t)
        self.assertNotIn("b_bar", m)
        c = bctx(m, 101.0)
        self.assertEqual((S.bar_busy(c, "root"), healer.b_busy(c)), (True, False))


def TR_since(b):
    """This retreat's since (module 2's, in the guards' info)."""
    return b.p.pipe.retreat.since


def mobbed_at_start(hit=False, ago=1.6, target="Owenlight"):
    """The party at a standstill, mobs coming (test_retreat.Back); Owenlight at 40 % with 3 mobs on him (撤退 b's
    case); Owenheal's Heal (2.5 s) on `target`, `ago` s in, when the retreat begins (bar_from_before every round
    until then); hit: a mob on Owenheal too (its status lists it; not in the looks, so nobody rescues it before the
    retreat). -> (Back, the retreat's first round, the Heal's cast time, the round's decision time)"""
    b = TR.Back()
    b.p.walkers = {n: 7.0 for n in IDS}
    b.coming()
    p = b.p
    x, y, z = p.pos("Owenlight")
    ids = [f"L{i}" for i in range(3)]
    p.mobs += [pmob(i, (x + 2.0, y + j, z), "Owenlight") for j, i in enumerate(ids)]
    p.set("Owenlight", attackers=ids, combat=True, hp=40)
    p.pipe.hp_seen.pop("Owenlight", None)
    if hit:
        p.set("Owenheal", attackers=["H0"], combat=True)
    g = p.guards["Owenheal"]
    for _ in range(4):
        d = p.now[0]
        t = bar_from_before(g, d, ago=ago, target=IDS[target])
        res = b.round()
        if p.pipe.retreat.state == "retreat":
            return b, res, t, d
    raise AssertionError(f"no retreat: {p.pipe.retreat.state}")


class AdoptBar(unittest.TestCase):
    """Supervisor msg_b6ee00c67622 (review item 2): "撤退开始时治疗正在读、目标恰好被围且治疗能站，就把这个旧读条当作
    撤退 b 的读条读完，不重读". At the retreat's start the healer's Heal on Owenlight runs, Owenlight is mobbed and it may
    stand (stand_ok): R_retreat/mobbed_heal/adopt_bar keeps that bar as 撤退 b's (b_bar, no new Heal), its stand
    begins (its rest counts in the 8 s), one {"cast_bar": "adopted"} line; before: C4 cut it with a new Heal on him (the
    first heal 1.6 s later). Otherwise the retreat's start drops it as before."""

    def test_a_heal_on_the_mobbed_paladin_1_6_s_in_is_adopted_not_cast_again(self):
        b, res, t, d = mobbed_at_start()
        g = b.p.guards["Owenheal"]
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["action"], res["Owenheal"]["sent"]),
                         (RB.MOBBED_ROWS + "adopt_bar", None, []), "no new Heal, no walk")
        self.assertEqual(g.memory["b_bar"], {"t": t, "spell": "Heal", "since": TR_since(b)})
        self.assertEqual(g.memory["mobbed_stand"]["t"], d, "its stand begins: the bar's rest counts in the 8 s")
        self.assertEqual([{k: x[k] for k in ("cast_bar", "spell", "member", "hp", "left_s", "after_s")}
                          for x in party_bar_lines(b, "Owenheal")],
                         [{"cast_bar": "adopted", "spell": "Heal", "member": "Owenlight", "hp": 40, "left_s": 0.9,
                           "after_s": 1.6}])
        heals = []
        for _ in range(3):
            d2 = b.p.now[0]
            res = b.round()
            if act(res["Owenheal"]).get("spell") == HEAL:
                heals.append(d2)
        self.assertTrue(heals and min(heals) >= t + 2.5, ("the next Heal only after its end", heals, t))
        self.assertNotIn("dropped", [x["cast_bar"] for x in party_bar_lines(b, "Owenheal")])
        st = g.memory["mobbed_stand"]
        self.assertGreaterEqual(st["s"] + (b.p.now[0] - st["t"] if st["t"] is not None else 0.0), b.p.now[0] - d - 1.0,
                                "standing since the adoption")

    def test_its_longer_rest_is_held_by_the_casting_row_to_its_end(self):
        b, res, t, d = mobbed_at_start(ago=0.4)                       # 2.1 s left
        g = b.p.guards["Owenheal"]
        self.assertEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar")
        got = []
        while b.p.now[0] < t + 2.5:
            res = b.round()
            got.append((res["Owenheal"]["by"], res["Owenheal"]["sent"]))
        self.assertEqual(got, [(RB.MOBBED_ROWS + "casting", [])] * 2, "held to its end, the walk waits")
        self.assertEqual([x["cast_bar"] for x in party_bar_lines(b, "Owenheal")], ["adopted"], "one line")
        self.assertEqual(g.memory["mobbed_stand"]["t"], d)

    def test_hit_itself_it_is_dropped_as_before(self):
        b, res, _t, _d = mobbed_at_start(hit=True)
        g = b.p.guards["Owenheal"]
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("do")), ("Owenheal/R_retreat/walk", "move"))
        self.assertNotIn("b_bar", g.memory)
        b.round()
        self.assertEqual([(x["cast_bar"], x["why"]) for x in party_bar_lines(b, "Owenheal")], [("dropped", "retreat")])

    def test_a_heal_on_the_tank_is_not_adopted(self):
        """Its bar on someone not mobbed: not 撤退 b's; C4 heals the mobbed paladin (cutting it), as before."""
        b, res, _t, _d = mobbed_at_start(target="Owentank")
        self.assertNotEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar")
        self.assertNotIn("b_bar", b.p.guards["Owenheal"].memory)
        self.assertNotIn("adopted", [x["cast_bar"] for x in party_bar_lines(b, "Owenheal")])

    def test_records_of_two_casts_are_not_its_bar(self):
        """follow_cast_bar's record and the cast's own (its target) must be of the same cast."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        bar_from_before(g, s.b.p.now[0], ago=0.4, target=IDS["Owenlight"])
        g.memory["cast_wait"]["t"] -= 0.5
        res = s.round()
        self.assertNotEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar")
        self.assertNotIn("b_bar", g.memory)

    def test_not_when_its_rest_does_not_fit_in_the_8_s(self):
        """6.5 s of this retreat already stood: room_s 0.5 s, the Heal's rest 2.1 s: not adopted."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        since = TR_since(s.b)
        g.memory["mobbed_stand"] = {"since": since, "s": 6.5, "t": None, "at": None, "act": None, "capped": False}
        bar_from_before(g, s.b.p.now[0], ago=0.4, target=IDS["Owenlight"])
        res = s.round()
        self.assertNotEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar")
        self.assertNotIn("b_bar", g.memory)
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        g.memory["mobbed_stand"] = {"since": TR_since(s.b), "s": 4.5, "t": None, "at": None, "act": None,
                                    "capped": False}
        bar_from_before(g, s.b.p.now[0], ago=0.4, target=IDS["Owenlight"])
        g.memory["busy_until"] += 1.5                                  # pushed back: not counted (msg_7f8ca3161ddc)
        g.memory["cast_bar"]["until"] = g.memory["busy_until"]
        res = s.round()
        self.assertEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar",
                         "room_s 2.5 s: its rest by the cast time (2.1 s) fits, the pushback (3.6 s in all) not counted")
        self.assertEqual([x["left_s"] for x in party_bar_lines(s.b, "Owenheal")], [3.6], "the line: the real wait")

    # --- review-castbar-followups-20261209 items 2, 3 --------------------------------------------------------------
    def test_the_round_after_the_bar_counts_in_the_8_s(self):
        """Item 3, M6: room_s(c, 0) keeps the round after the bar for the walk's move: 5.5 s stood, the Heal's rest
        2.1 s: 8 - 5.5 - 1 = 1.5 s is too little (one round more, 2.5 s, would take it): not adopted."""
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenlight")
        g.memory["mobbed_stand"] = {"since": TR_since(s.b), "s": 5.5, "t": None, "at": None, "act": None,
                                    "capped": False}
        bar_from_before(g, s.b.p.now[0], ago=0.4, target=IDS["Owenlight"])
        res = s.round()
        self.assertNotEqual(res["Owenheal"]["by"], RB.MOBBED_ROWS + "adopt_bar")
        self.assertNotIn("b_bar", g.memory)
        self.assertNotIn("adopted", [x["cast_bar"] for x in party_bar_lines(s.b, "Owenheal")])

    def rooted_mobbed(self):
        """Switch on, Owenheal rooted (Frost Nova) in a retreat under way, Owenlight mobbed at 40 %. -> (scene, party,
        guard)"""
        s = RB.Scene(settings=TRo.switched())
        p, g = s.b.p, s.g()
        p.party["Owenheal"]["auras"] = [TRo.aura("Frost Nova", 3.0)]
        p.walkers["Owenheal"] = 0.0
        s.mob_on("Owenlight")
        return s, p, g

    def free(self, p):
        p.party["Owenheal"]["auras"] = []
        p.walkers["Owenheal"] = 7.0

    def test_a_bar_of_the_retreats_start_kept_by_the_root_is_adopted_once_it_is_over(self):
        """Item 2, P6: its Heal on mobbed Owenlight 0.2 s in when the root comes: the ROOTED casting row keeps it while
        rooted; the root over, it may stand and Owenlight is mobbed: adopt_bar reads it out as 撤退 b's (no new Heal,
        nothing dropped, one adopted line)."""
        s, p, g = self.rooted_mobbed()
        t = bar_from_before(g, p.now[0], ago=0.2, target=IDS["Owenlight"])
        res = s.round()
        self.assertEqual(res["Owenheal"]["by"], "Owenheal/R_retreat/rooted/casting")
        self.free(p)
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), (RB.MOBBED_ROWS + "adopt_bar", []))
        self.assertEqual(g.memory["b_bar"], {"t": t, "spell": "Heal", "since": TR_since(s.b)})
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), (RB.MOBBED_ROWS + "casting", []))
        s.round()
        self.assertEqual([x["cast_bar"] for x in party_bar_lines(s.b, "Owenheal")], ["adopted"])

    def test_a_rooted_rows_bar_is_not_adopted_when_the_switch_goes_off_at_the_roots_end(self):
        """Item 2, P3: its ROOTED C4 row's Heal on mobbed Owenlight; the round the root is over the switch goes off:
        that bar began in the root, it is no bar of the retreat's start: adopt_bar leaves it (as before
        msg_b6ee00c67622: the walk drops it or C4 decides). No adopted line, no b_bar of it."""
        s, p, g = self.rooted_mobbed()
        res = s.round()
        a = act(res["Owenheal"])
        self.assertEqual((res["Owenheal"]["by"], a.get("spell"), a.get("target")),
                         ("Owenheal/R_retreat/rooted/C4_heal", HEAL, IDS["Owenlight"]))
        sent = g.last["t"]
        self.free(p)
        p.settings = TRo.switched(False)
        got = [s.round()["Owenheal"]["by"] for _ in range(3)]
        self.assertNotIn(RB.MOBBED_ROWS + "adopt_bar", got)
        self.assertNotEqual((g.memory.get("b_bar") or {}).get("t"), sent)
        lines = [x["cast_bar"] for x in party_bar_lines(s.b, "Owenheal")]
        self.assertNotIn("adopted", lines)
        self.assertTrue({"dropped", "cut"} & set(lines), (got, lines))


class Rows(unittest.TestCase):
    """Where the self-save row sits: first, before the hold, in every place the bar is held in a fight or retreat;
    R_retreat holds no bar of before the retreat (msg_d1208f0117a9): only the healer's MOBBED rows, for 撤退 b's own."""

    def test_healer(self):
        fight = next(n for n in healer.TREE.children if n.name == "C_fight")
        self.assertEqual([n.name for n in fight.children[:3]], ["C0_self_save", "C0_casting", "C1_sight_follow"])
        r = next(n for n in healer.TREE.children if n.name == "R_retreat")
        self.assertEqual([n.name for n in r.children], ["rooted", "stop_attack", "rooted_bar", "mobbed_heal", "walk",
                                                         "instant_heal", "self_guard", "mobbed_instant", "hold"])
        rb = r.children[2]
        self.assertEqual([n.name for n in rb.children], ["self_save", "casting"])   # a ROOTED row's bar, root over
        self.assertIs(rb.children[0].then, healer.SELF_SAVE_IN_BAR)
        self.assertIs(rb.when, S.rooted_bar_on)
        self.assertEqual([n for n, _w, _t in healer.ROOTED][:2], ["self_save", "casting"])
        self.assertEqual([n for n, _w, _t in healer.MOBBED][:2], ["self_save", "casting"])   # retreat b's own rows
        self.assertEqual([w for _n, w, _t in healer.MOBBED[:2]], [healer.b_busy, healer.b_busy], "only 撤退 b's bars")
        self.assertIs(healer.MOBBED[0][2], healer.SELF_SAVE_IN_BAR)
        self.assertIs(fight.children[0].then, healer.SELF_SAVE_IN_BAR)
        self.assertIs(healer.ROOTED[0][2], healer.SELF_SAVE_IN_BAR)
        self.assertIs(healer.TREE.children[0].name, "A_breath", "surfacing wins over its own bar")

    def test_mage(self):
        fight = next(n for n in mage.TREE.children if n.name == "C_fight")
        self.assertEqual([n.name for n in fight.children[:3]], ["C0_self_save", "C0_casting", "C2_survive"])
        r = next(n for n in mage.TREE.children if n.name == "R_retreat")
        self.assertEqual([n.name for n in r.children], ["rooted", "stop_attack", "rooted_bar", "frost_nova", "chased",
                                                         "walk", "hold"])
        rb = r.children[2]
        self.assertEqual([n.name for n in rb.children], ["self_save", "casting"])
        self.assertIs(rb.children[0].then, mage.SELF_SAVE_IN_BAR)
        self.assertIs(rb.when, S.rooted_bar_on)
        self.assertEqual([n for n, _w, _t in mage.ROOTED][:2], ["self_save", "casting"])
        self.assertIs(fight.children[0].then, mage.SELF_SAVE_IN_BAR)
        self.assertIs(mage.ROOTED[0][2], mage.SELF_SAVE_IN_BAR)

    def test_the_travel_hold_and_out_of_combat_hold_for_the_bar_first(self):
        for tree in (healer.TREE, mage.TREE):
            for g in ("T_travel", "B_out_of_combat"):
                grp = next(n for n in tree.children if n.name == g)
                names = [n.name for n in grp.children]
                self.assertIn("casting", names[:2], (tree.name, g, names))   # T_travel: after its stop_attack


if __name__ == "__main__":
    unittest.main()


class MageChased(unittest.TestCase):
    """wow commander 2026-12-13 msg_266b31f88c5c: 15:55:19 Badlands, Anathemus (rare elite 45) chased Owenfrost in the
    retreat, 100 -> 52 -> 32 % -> dead in 11 s, nothing cast (r_nova wants 2 mobs; Blink and Mana Shield were off).
    Now r_chased: one mob on it in melee -> Frost Nova; it cooling and the mob still on it NOVA_HOLD_S later -> Blink;
    below 50 % -> Mana Shield."""

    def chased(self, hp=100):
        b = retreat_back()
        g = b.p.guards["Owenfrost"]
        mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
        a = pmob("a", (mx + 2, my, 0), "Owenfrost")
        a.update(name="Anathemus", rank="rare_elite", level=45)
        b.p.mobs += [a]
        b.p.set("Owenfrost", hp=hp, attackers=["a"], combat=True)
        return b, g

    def spells(self, res):
        return res["Owenfrost"]["by"], act(res["Owenfrost"]).get("spell") if res["Owenfrost"].get("action") else None

    def test_the_15_55_scene_frost_nova_then_blink_then_mana_shield(self):
        b, g = self.chased()
        res = b.round()
        self.assertEqual(self.spells(res), ("Owenfrost/R_retreat/chased", SPELL["Owenfrost"]["Frost Nova"]))
        # resisted: Anathemus keeps up with it in melee; Frost Nova cooling (25 s): Blink once the global cooldown is over
        a = next(m for m in b.p.mobs if m["id"] == "a")

        def stick():
            mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
            a["pos"] = [mx + 2, my, 0.0]
        got = []
        for _ in range(4):
            stick()
            got.append(self.spells(b.round()))
        self.assertIn(("Owenfrost/R_retreat/chased", SPELL["Owenfrost"]["Blink"]), got, got)
        b.p.set("Owenfrost", hp=40)
        got = []
        for _ in range(4):
            stick()
            got.append(self.spells(b.round()))
        self.assertIn(("Owenfrost/R_retreat/chased", SPELL["Owenfrost"]["Mana Shield"]), got, got)
        lines = [x["how"] for x in TR.Back.lines(b, "Owenfrost") if x["retreat"] == "chased_save"]
        self.assertEqual(lines[:3], ["frost_nova", "blink", "mana_shield"], lines)

    def test_blink_off_in_the_skill_file_is_never_cast(self):
        b, g = self.chased()
        g.skills["skills"]["Blink"]["enabled"] = False
        got = [self.spells(b.round()) for _ in range(6)]
        self.assertNotIn(SPELL["Owenfrost"]["Blink"], [s for _b, s in got], got)

    def test_nobody_on_it_it_walks(self):
        b = retreat_back()
        res = b.round()
        self.assertNotEqual(res["Owenfrost"]["by"], "Owenfrost/R_retreat/chased")
