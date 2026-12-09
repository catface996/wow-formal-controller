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
from decide.tests.party import IDS, SPELL, Party, mob as pmob
from decide.tests.test_healer import DP, HEAL, PWS, Sim, act, mob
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


def ctx(memory, now, me=None, failed=None):
    ind = {"id": "2137", "state": "alive", "pos": [0.0, 0.0, 0.0], "map": 0}
    info = {"self": "Owenheal", "indicators": {"members": {"Owenheal": ind}},
            "collected": {"members": {"Owenheal": {"id": "2137", **(me or {})}}, "mobs": []}}
    return Context(info, memory, book=Book(), now=now, cast_failed=failed)


def learn(m, t, spell=2054, ok=True):
    """The guard learns its cast of `spell`, sent at t and accepted (shared.learn_common) -> the context (its flags)."""
    c = ctx(m, t)
    S.learn_common(c, {"action": {"do": "cast", "spell": spell},
                       "result": {"ok": ok, "tool": "cast", "spell_id": spell, "args": {"spell": spell}}, "t": t},
                   lambda e: BARS.get(e.get("name"), 0.0))
    return c


def follow(m, now, me):
    c = ctx(m, now, me)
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


class HealerRetreatBar(unittest.TestCase):
    """A retreat while its own bar runs (one it started before): only its self-save cuts it; the walk and the
    retreat's instants (r_heal) wait for it."""

    def test_the_walk_waits_for_the_bar(self):
        b = retreat_back()
        g = b.p.guards["Owenheal"]
        g.memory["busy_until"] = b.p.now[0] + 1.6
        b.place(Owentank={"hp": 15, "combat": True, "attackers": ["m0"]})   # r_heal would shield him between legs
        for _ in range(2):
            res = b.round()
            self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), ("Owenheal/R_retreat/casting", []))
        res = b.round()
        self.assertNotEqual(res["Owenheal"]["by"], "Owenheal/R_retreat/casting")
        self.assertTrue(res["Owenheal"]["by"].startswith("Owenheal/R_retreat/"), res["Owenheal"]["by"])

    def test_its_self_save_goes(self):
        b = retreat_back()
        g = b.p.guards["Owenheal"]
        g.memory["busy_until"] = b.p.now[0] + 1.6
        g.memory["gcd_until"] = 0.0
        b.place(Owenheal={"hp": 14, "combat": True, "attackers": ["m0"]})
        res = b.round()
        a = act(res["Owenheal"])
        self.assertEqual((res["Owenheal"]["by"], a.get("spell"), a.get("target")),
                         ("Owenheal/R_retreat/self_save", SPELL["Owenheal"]["Desperate Prayer"], None))
        res = b.round()                                   # the bar is cut: it walks on
        self.assertEqual(act(res["Owenheal"]).get("do"), "move")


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

    def test_a_retreat_waits_for_the_bar_but_its_frost_nova_goes(self):
        b = retreat_back()
        g = b.p.guards["Owenfrost"]
        mx, my = b.p.pos("Owenfrost")[0], b.p.pos("Owenfrost")[1]
        b.p.mobs += [pmob("a", (mx + 2, my, 0), "Owenfrost"), pmob("b", (mx + 1, my + 2, 0), "Owenfrost")]
        b.p.set("Owenfrost", attackers=["a", "b"], combat=True)
        g.memory["busy_until"] = b.p.now[0] + 1.6
        res = b.round()                                   # r_nova would root them, the walk would go: both wait
        self.assertEqual((res["Owenfrost"]["by"], res["Owenfrost"]["sent"]), ("Owenfrost/R_retreat/casting", []))
        b.p.set("Owenfrost", hp=40, attackers=["a", "b"], combat=True)
        b.p.set("Owenheal", pos=(b.p.pos("Owenheal")[0] - 60, 0, 0))   # out of Owenheal's reach: its own emergency
        g.memory["gcd_until"] = 0.0
        res = b.round()
        self.assertEqual((res["Owenfrost"]["by"], act(res["Owenfrost"]).get("spell")),
                         ("Owenfrost/R_retreat/self_save", SPELL["Owenfrost"]["Frost Nova"]))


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


class HealerRetreatB(unittest.TestCase):
    """Retreat a/b (main 3cb1ef4: the mobbed_heal group / MOBBED table, self_guard, mobbed_instant) under A and C:
    MOBBED's casting row holds on the server's bar like C0; nothing of the retreat casts into its own bar but its
    self-save (main's retreat a/b tests, decide/tests/test_retreat_mobbed.py, pass unchanged but for the row order)."""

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

    def test_self_guard_and_instant_heal_wait_for_its_bar(self):
        s = RB.Scene()
        g = s.g()
        g.memory["busy_until"] = s.b.p.now[0] + 1.6                                  # a bar from before the retreat
        s.mob_on("Owenheal", k=1, hp=75, held=False)                                  # self_guard would shield it
        for _ in range(2):
            res = s.round()
            self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), ("Owenheal/R_retreat/casting", []))
        got = RB.full(s, 6)
        self.assertIn(("cast", RB.PWS, None, "Owenheal/R_retreat/self_guard"), [g[:4] for g in got], got)

    def test_mobbed_itself_mobbed_instant_waits_its_self_save_does_not(self):
        s = RB.Scene()
        g = s.g()
        s.mob_on("Owenheal", k=3, hp=40)                                              # itself mobbed: instants only
        g.memory["busy_until"] = s.b.p.now[0] + 1.6
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], res["Owenheal"]["sent"]), (RB.MOBBED_ROWS + "casting", []))
        g.memory["busy_until"] = s.b.p.now[0] + 1.6
        g.memory["gcd_until"] = 0.0
        s.hp("Owenheal", 15)                                                          # in danger now
        res = s.round()
        self.assertEqual((res["Owenheal"]["by"], act(res["Owenheal"]).get("spell")),
                         (RB.MOBBED_ROWS + "self_save", RB.DP))


class Rows(unittest.TestCase):
    """Where the self-save row sits: first, before the hold, in every place the bar is held in a fight or retreat."""

    def test_healer(self):
        fight = next(n for n in healer.TREE.children if n.name == "C_fight")
        self.assertEqual([n.name for n in fight.children[:3]], ["C0_self_save", "C0_casting", "C1_sight_follow"])
        r = next(n for n in healer.TREE.children if n.name == "R_retreat")
        self.assertEqual([n.name for n in r.children], ["rooted", "stop_attack", "mobbed_heal", "self_save", "casting",
                                                         "walk", "instant_heal", "self_guard", "mobbed_instant", "hold"])
        self.assertEqual([n for n, _w, _t in healer.ROOTED][:2], ["self_save", "casting"])
        self.assertEqual([n for n, _w, _t in healer.MOBBED][:2], ["self_save", "casting"])   # retreat b's own rows
        self.assertIs(healer.MOBBED[0][2], healer.SELF_SAVE_IN_BAR)
        self.assertIs(fight.children[0].then, healer.SELF_SAVE_IN_BAR)
        self.assertIs(r.children[3].then, healer.SELF_SAVE_IN_BAR)
        self.assertIs(healer.ROOTED[0][2], healer.SELF_SAVE_IN_BAR)
        self.assertIs(healer.TREE.children[0].name, "A_breath", "surfacing wins over its own bar")

    def test_mage(self):
        fight = next(n for n in mage.TREE.children if n.name == "C_fight")
        self.assertEqual([n.name for n in fight.children[:3]], ["C0_self_save", "C0_casting", "C2_survive"])
        r = next(n for n in mage.TREE.children if n.name == "R_retreat")
        self.assertEqual([n.name for n in r.children], ["rooted", "stop_attack", "self_save", "casting", "frost_nova",
                                                         "walk", "hold"])
        self.assertEqual([n for n, _w, _t in mage.ROOTED][:2], ["self_save", "casting"])
        self.assertIs(fight.children[0].then, mage.SELF_SAVE_IN_BAR)
        self.assertIs(r.children[2].then, mage.SELF_SAVE_IN_BAR)
        self.assertIs(mage.ROOTED[0][2], mage.SELF_SAVE_IN_BAR)

    def test_the_travel_hold_and_out_of_combat_hold_for_the_bar_first(self):
        for tree in (healer.TREE, mage.TREE):
            for g in ("T_travel", "B_out_of_combat"):
                grp = next(n for n in tree.children if n.name == g)
                names = [n.name for n in grp.children]
                self.assertIn("casting", names[:2], (tree.name, g, names))   # T_travel: after its stop_attack


if __name__ == "__main__":
    unittest.main()
