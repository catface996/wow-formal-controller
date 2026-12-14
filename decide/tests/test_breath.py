"""Under water (user 2026-12-05: "guard中，增加是否在水下的监控，如果是，并且快要溺水死亡，主动浮出水面，否则，不做操作，
无法呼吸时，从正常提示，到重要提示，到警告，三阶段输出日志"): decide/trees/breath.py, the first node of all five trees; and the
drowning fixes W1-W3 of 2026-12-09 (Supervisor msg_9405d7109706; incident 2026-12-09 12:09 UTC Hillsbrad); and
small-4 A (Supervisor msg_5486c43a8f97; incident 2026-12-10 08:39-08:43 UTC Duskwood): a dry point first, up at most
once (Dry, Duskwood20261210); small-4 B: just surfaced, no follow back into the water while the main swims (ShoreWait,
Duskwood20261210 08:40).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import contextlib
import json
import math
import unittest
from unittest import mock

from decide.tests.party import BUFFS, Party, act, mob
from decide.tests.test_travel import Walk
from decide.trees import TREES, breath

HEAL, FROST, TANK = "Owenheal", "Owenfrost", "Owentank"


def under(p, name, left, state="draining", pos=None, max_s=60, age=0.2, swimming=True, **kw):
    """`name` with this breath bar (left = remaining_sec as the status read it, age = status_age_s)."""
    if pos is not None or kw:
        p.set(name, **({"pos": pos} if pos is not None else {}), **kw)
    m = p.party[name]
    m["swimming"] = swimming
    m["breath"] = None if left is None else {"remaining_sec": left, "max_sec": max_s, "state": state}
    m["status_age_s"] = age


def on_land(p, name, pos=None, age=0.2):
    """`name` out of the water (its status says swimming false)."""
    if pos is not None:
        p.set(name, pos=pos)
    p.party[name].update(swimming=False, breath=None, status_age_s=age)


def lines(p, name):
    path = p.tmp / "logs" / f"decide_{name}.jsonl"
    if not path.exists():
        return []
    return [r for r in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) if "breath" in r]


def events(p, name):
    return [r["breath"] for r in lines(p, name)]


def case(d):
    """The A_breath row that decided (<Member>/A_breath/<case>), or None when another node did."""
    parts = (d["by"] or "").split("/")
    return parts[2] if len(parts) > 2 and parts[1] == "A_breath" else None


def tools(p, name, since=0):
    """The tools the game was asked to run for `name` (spellbook / events reads left out), from call `since` on."""
    return [c[1] for c in p.games[name].acts()[since:]]


def buffed(name):
    """Every buff the healer / mage would cast out of combat already on (so their out-of-combat rounds only follow)."""
    return list(BUFFS[name]) + ["Power Word: Fortitude", "Arcane Intellect"] + \
        {HEAL: ["Inner Fire"], FROST: ["Frost Armor"]}.get(name, [])


def surface_start(t, p, name, left, pos, **kw):
    """The first surfacing round: stop_follow (W1), then the first way up the next round; -> that move."""
    under(p, name, left, pos=pos, **kw)
    d = p.round()[name]
    t.assertEqual((case(d), act(d).get("do")), ("unfollow", "stop_follow"))
    under(p, name, left - 1, pos=pos, **kw)
    d = p.round()[name]
    t.assertEqual((case(d), act(d).get("do")), ("surface_first", "move"))
    return act(d)


# msg_7aad48169489 (1): the replays below written for W3's stage-2 timing run with the shallow-water rule off
NO_SHALLOW = mock.patch.object(breath, "SHALLOW_YD", -1.0)


class Stages(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))
        self.p.walked(HEAL, [(0, 0, 0), (5, 0, 0)])

    def test_three_stages_once_each_and_nothing_done_before_the_warning(self):
        p = self.p
        for left in (58, 50, 40, 31, 30, 26, 22, 21):
            under(p, HEAL, left, pos=(0, 0, -12 + left / 10.0))   # it moves: not stuck (W3)
            d = p.round()[HEAL]
            self.assertIsNone(case(d), f"{left} s left: the tree decides as usual")
        self.assertEqual(events(p, HEAL), ["notice", "important"])
        notice, important = lines(p, HEAL)
        self.assertEqual((notice["level"], notice["stage"], notice["left_s"], notice["max_s"]), ("提示", 1, 57.8, 60))
        self.assertEqual((important["level"], important["from"], important["left_s"]), ("重要", 1, 29.8))
        under(p, HEAL, 20, pos=(0, 0, -12))                  # 19.8 s once the status age is counted: warning
        d = p.round()[HEAL]
        self.assertEqual(events(p, HEAL)[2:], ["warning", "unfollow"])
        warning = lines(p, HEAL)[2]
        self.assertEqual((warning["level"], warning["stage"], warning["from"], warning["at"]), ("警告", 3, 2, [0.0, 0.0, -12.0]))
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        under(p, HEAL, 19, pos=(0, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("surface_first", "move"))
        self.assertEqual(events(p, HEAL)[4:], ["surface"])

    def test_the_warning_repeats_every_5_s_while_it_still_cannot_breathe(self):
        p = self.p
        for k in range(11):
            under(p, HEAL, 18 - k, pos=(0, 0, -40 + 3 * k))  # rises 3 yd a round
            p.round()
        warns = [r for r in lines(p, HEAL) if r["breath"] == "warning"]
        self.assertEqual(len(warns), 3)                     # at 0, 5 and 10 s
        self.assertTrue(warns[1]["again"])
        self.assertEqual(warns[2]["risen_yd"], 27.0)        # from the first move (round 1, the stop_follow before it)
        self.assertEqual(warns[2]["how"], "up")

    def test_breathing_again_ends_the_episode_and_the_tree_decides(self):
        p = self.p
        surface_start(self, p, HEAL, 15, (0, 0, -10))
        under(p, HEAL, 13, pos=(0, 0, -4))
        p.round()
        under(p, HEAL, 20, state="recovering", pos=(0, 0, 0.5))
        d = p.round()[HEAL]
        self.assertIsNone(case(d))
        ok = lines(p, HEAL)[-1]
        self.assertEqual(ok["breath"], "ok")
        self.assertEqual((ok["surfaced"], ok["risen_yd"], ok["low_s"], ok["sends"], ok["how"], ok["early"]),
                         (True, 10.5, 12.8, 1, "up", False))
        under(p, HEAL, None, pos=(0, 0, 0.5))               # the bar is gone: nothing more is logged
        p.round()
        self.assertEqual(lines(p, HEAL)[-1]["breath"], "ok")

    def test_out_of_water_nothing_is_logged(self):
        p = self.p
        for _ in range(3):
            under(p, HEAL, None)
            p.round()
        self.assertEqual(lines(p, HEAL), [])

    def test_a_longer_bar_takes_it_back_to_a_lower_stage(self):
        p = self.p
        under(p, HEAL, 15, pos=(0, 0, -10))
        self.assertEqual(case(p.round()[HEAL]), "unfollow")
        under(p, HEAL, 170, max_s=180)                      # a potion of Underwater Breathing
        d = p.round()[HEAL]
        self.assertIsNone(case(d))
        last = lines(p, HEAL)[-1]
        self.assertEqual((last["breath"], last["level"], last["from"]), ("notice", "提示", 3))
        under(p, HEAL, 15)                                  # down to 15 s again: it starts over with the stop_follow
        self.assertEqual(case(p.round()[HEAL]), "unfollow")


class StatusAge(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_an_old_status_counts_down(self):
        under(self.p, HEAL, 22, pos=(0, 0, -10), age=3.0)   # read 3 s ago: 19 s left now
        d = self.p.round()[HEAL]
        self.assertEqual(case(d), "unfollow")
        self.assertEqual(lines(self.p, HEAL)[0]["left_s"], 19.0)

    def test_a_stale_status_is_not_used(self):
        under(self.p, HEAL, 5, pos=(0, 0, -10), age=breath.STALE_S + 1)
        d = self.p.round()[HEAL]
        self.assertIsNone(case(d))
        self.assertEqual(lines(self.p, HEAL), [])

    def test_recovering_is_not_counted_down(self):
        under(self.p, HEAL, 25, state="recovering", pos=(0, 0, 0), age=5.0)
        self.p.round()
        self.assertEqual(lines(self.p, HEAL), [])


class AboardDrowning(unittest.TestCase):
    """wow commander 2026-12-13 msg_368187ba1c48 / msg_617efcead327: 08:19:11-08:20:21 Owenfrost left the ship at
    Menethil into the water (z -12.6), the transport flag went on again 13 s later, the gate's transport stop held every
    round and the bar ran out. Now a draining bar aboard lets the round through to A_breath only: leave_transport,
    then up at once, whatever the stage; aboard without a draining bar: the stop, as always."""

    def setUp(self):
        self.p = Party(who=(FROST,))

    def at(self, left, pos, aboard, swimming=True):
        under(self.p, FROST, left, pos=pos, swimming=swimming)
        self.p.party[FROST]["transport"] = aboard

    def test_left_the_ship_into_the_water_flag_still_on(self):
        p = self.p
        self.at(50, (-3699.4, -576.0, -12.6), True)     # stage 1: 50 s left
        d = p.round()[FROST]
        self.assertEqual((case(d), act(d).get("do")), ("aboard_leave", "leave_transport"))
        self.assertEqual(tools(p, FROST)[-1], "leave_transport")
        self.assertIn("aboard_leave", events(p, FROST))
        self.at(49, (-3699.4, -576.0, -12.6), True)
        d = p.round()[FROST]
        self.assertTrue((d["by"] or "").startswith("Owenfrost/A_breath"), d["by"])
        self.assertNotEqual(act(d).get("do"), "follow")
        for left in (48, 47, 46):                                            # off the ship now, stage 1 still
            self.at(left, (-3699.4, -576.0, -12.6), False)
            d = p.round()[FROST]
            self.assertTrue((d["by"] or "").startswith("Owenfrost/A_breath"), (left, d["by"]))
        self.assertIn("move_to", tools(p, FROST), "it surfaces at stage 1: begun aboard")

    def test_aboard_and_breathing_is_the_stop_as_always(self):
        p = self.p
        self.at(None, (0, 0, 3), True)  # on deck, swimming says nothing
        n = len(p.games[FROST].acts())
        d = p.round()[FROST]
        self.assertEqual((d["by"], d["action"]), ("observe", None))
        self.assertEqual(len(p.games[FROST].acts()), n)

    def test_aboard_draining_holds_every_other_rule(self):
        p = self.p
        self.at(50, (0, 0, -12), True)
        p.round()
        self.at(49, (0, 0, -12), True)
        with mock.patch.object(breath, "w_unfollow", lambda c: False), \
                mock.patch.object(breath, "w_first", lambda c: False), \
                mock.patch.object(breath, "w_refused", lambda c: False):
            d = p.round()[FROST]
        self.assertFalse(act(d).get("do") in ("follow", "move", "cast") and not (d["by"] or "").startswith(
            ("Owenfrost/A_breath", "Owenfrost/aboard_drain")), d)


class Surfacing(unittest.TestCase):
    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_straight_up_then_hold_then_send_again_every_3_s(self):
        p = self.p
        a = surface_start(self, p, HEAL, 18, (10, 20, -15))
        self.assertEqual(a["pos"], [10.0, 20.0, 15.0])                 # its own x, y, z + 30
        self.assertEqual(p.games[HEAL].acts()[-1][1:], ("move_to", {"x": 10.0, "y": 20.0, "z": 15.0}))
        for z in (-12, -9):                                            # rising: the rounds between hold
            under(p, HEAL, 16, pos=(10, 20, z))
            d = p.round()[HEAL]
            self.assertIsNone(d["action"])
            self.assertEqual(d["by"], "Owenheal/A_breath/surface_wait")
        under(p, HEAL, 14, pos=(10, 20, -6))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_on", [10.0, 20.0, 24.0]))   # 3 s on: from where it is
        self.assertEqual(events(p, HEAL), ["warning", "unfollow", "surface"])  # the same way: no new surface line

    def test_no_rise_switches_to_the_last_point_with_air_then_air_again_not_up(self):
        """(review-small4-20261210 medium 1: the air point within reach_yd, 21.9 yd off with 15.8 and 11.8 s left; one
        out of reach is skipped, AirOutOfReach)"""
        p = self.p
        under(p, HEAL, None, pos=(25, 0, 1))                           # at the surface: air
        p.round()
        self.assertEqual(surface_start(self, p, HEAL, 20, (10, 0, -15))["pos"], [10.0, 0.0, 15.0])
        for _ in range(2):
            under(p, HEAL, 18, pos=(10, 0, -15))                       # a ceiling: it does not rise
            p.round()
        under(p, HEAL, 16, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [25.0, 0.0, 1.0]))   # where it last breathed
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["breath"], sw["how"], sw["why"], sw["progress_yd"]), ("surface", "air", "no_progress", 0.0))
        for _ in range(2):
            under(p, HEAL, 14, pos=(10, 0, -15))
            p.round()
        under(p, HEAL, 12, pos=(10, 0, -15))                           # stuck on that way too; no dry point
        d = p.round()[HEAL]
        self.assertEqual(act(d)["pos"], [25.0, 0.0, 1.0], "small-4 A: up only once, the failed air point again")
        last = lines(p, HEAL)[-1]
        self.assertEqual((last["how"], last["again"], last["skipped"]),
                         ("air", True, {"dry_own": "none", "dry_member": "none", "dry_main": "none", "up": "tried"}))

    def test_a_refused_move_tries_the_other_way_next_round(self):
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        self.assertEqual(act(p.round()[HEAL])["do"], "stop_follow")
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 14, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual(case(d), "surface_first")
        self.assertFalse(d["result"]["ok"])
        p.games[HEAL].fail.clear()
        under(p, HEAL, 13, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_refused", [30.0, 0.0, 1.0]))
        sw = lines(p, HEAL)[-1]
        self.assertEqual((sw["how"], sw["why"]), ("air", "refused"))
        self.assertIn("no route", sw["error"])

    def test_an_old_status_gives_no_verdict(self):
        """Status every 3 s: a reading from before the swim may still say "draining" (it is up already); the same
        way is sent again, the switch waits for a status read after RESEND_S."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 15, pos=(10, 0, -15), age=2.5)
            p.round()
        under(p, HEAL, 15, pos=(10, 0, -15), age=2.9)                  # read before the window's 3 s were up
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_unjudged", [10.0, 0.0, 15.0]))
        self.assertEqual(events(p, HEAL), ["warning", "unfollow", "surface"])

    def test_surfacing_beats_a_cast_bar_and_heals(self):
        p = self.p
        p.set("Owentank", hp=30, combat=True, attackers=("m1",))
        p.mobs = [mob("m1", (3, 0, 0), attacking="Owentank")]
        under(p, HEAL, 12, pos=(0, 0, -8), combat=True)
        p.guards[HEAL].memory["busy_until"] = p.now[0] + 2.0          # a cast bar is running
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        under(p, HEAL, 11, pos=(0, 0, -8), combat=True)
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("surface_first", "move"))


class AllFive(unittest.TestCase):
    def test_every_tree_has_the_rule_first_and_surfaces(self):
        for name, tree in TREES.items():
            # the paladin's own save may go before it (Supervisor 2026-12-08: never while surfacing is urgent, 10 s)
            first = tree.children[1] if name == "Owenlight" and tree.children[0].name == "self_save" else tree.children[0]
            self.assertIs(first, breath.RULE, name)
        p = Party()
        p.mobs = [mob("m1", (3, 0, -10), attacking="Owentank")]
        for n in p.party:
            under(p, n, 10, pos=(0, 0, -10), combat=True, attackers=("m1",) if n == "Owentank" else ())
        res = p.round()
        for n, d in res.items():
            self.assertEqual((case(d), act(d).get("do")), ("unfollow", "stop_follow"), n)
        for n in p.party:
            under(p, n, 9, pos=(0, 0, -10), combat=True, attackers=("m1",) if n == "Owentank" else ())
        res = p.round()
        for n, d in res.items():
            self.assertEqual((case(d), act(d).get("do"), act(d).get("pos")), ("surface_first", "move", [0.0, 0.0, 20.0]), n)
            self.assertEqual(events(p, n), ["warning", "unfollow", "surface"], n)


class DryRun(unittest.TestCase):
    def test_breath_lines_of_a_dry_run_are_marked(self):
        p = Party(who=(HEAL,))
        p.guards[HEAL].dry_run = True
        under(p, HEAL, 15, pos=(0, 0, -10))
        p.round()
        under(p, HEAL, 14, pos=(0, 0, -10))
        p.round()
        got = lines(p, HEAL)
        self.assertEqual([r["breath"] for r in got], ["warning", "unfollow", "surface"])
        self.assertTrue(all(r.get("dry_run") for r in got))


class Table(unittest.TestCase):
    """The A_breath table (breath.TABLE, Supervisor msg_9405d7109706: a case table like tank.py FAR_LOCK): one test per
    row (it fails when the row is taken out: the next row decides otherwise), then the order. The node is
    <Member>/A_breath/<case>."""

    def setUp(self):
        self.p = Party(who=(HEAL,))
        self.p.set(HEAL, auras=buffed(HEAL))
        self.p.set(TANK, pos=(20, 0, 0), auras=buffed(TANK))   # the main 20 yd off: the follow is on before it goes under

    def following(self):
        under(self.p, HEAL, None, pos=(10, 0, -2))
        d = self.p.round()[HEAL]
        self.assertEqual(act(d).get("do"), "follow")

    def test_row_unfollow(self):
        """W1: the first step of surfacing is stop_follow (the server follow held them under water), the move only the
        round after; without the row the first round would be the move."""
        self.following()
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        d = self.p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["do"]), ("Owenheal/A_breath/unfollow", "stop_follow"))
        self.assertEqual(tools(self.p, HEAL)[-1], "stop_follow")
        u = lines(self.p, HEAL)[-1]
        self.assertEqual((u["breath"], u["early"], u["following"], u["left_s"]), ("unfollow", False, True, 14.8))
        under(self.p, HEAL, 14, pos=(10, 0, -12))
        self.assertEqual(case(self.p.round()[HEAL]), "surface_first")
        self.assertIsNone(self.p.guards[HEAL].memory.get("follow"), "the follow is over as far as the guard knows")

    def test_row_unfollow_also_when_the_guard_knows_of_no_follow(self):
        """A follow longmove or another hand sent is not in this guard's memory: stop_follow all the same."""
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        self.assertIsNone(self.p.guards[HEAL].memory.get("follow"))
        d = self.p.round()[HEAL]
        self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"))
        self.assertFalse(lines(self.p, HEAL)[-1]["following"])

    def test_row_unfollow_with_the_second_action_on(self):
        """The live guards run a second pass (decide/pairing.py): a move after the stop_follow is two movement orders,
        never paired, so the move goes out the next round as the table says."""
        p = self.p
        p.settings = {HEAL: {"second_action": True}}
        self.following()
        n0 = len(p.games[HEAL].acts())
        under(p, HEAL, 15, pos=(10, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), d["second"]), ("unfollow", None))
        self.assertEqual(tools(p, HEAL, n0), ["stop_follow"])
        under(p, HEAL, 14, pos=(10, 0, -12))
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"], d["second"]), ("surface_first", [10.0, 0.0, 18.0], None))
        self.assertEqual(tools(p, HEAL, n0), ["stop_follow", "move_to"])
        self.assertEqual(events(p, HEAL)[-3:], ["warning", "unfollow", "surface"], "the second pass logged nothing")

    def test_row_surface_first(self):
        """The round after the stop_follow: straight up (without the row the others have no way to judge)."""
        under(self.p, HEAL, 15, pos=(10, 0, -12))
        self.p.round()
        under(self.p, HEAL, 14, pos=(10, 0, -12))
        d = self.p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_first", [10.0, 0.0, 18.0]))
        s = lines(self.p, HEAL)[-1]
        self.assertEqual((s["breath"], s["how"], s["why"]), ("surface", "up", "first"))

    def test_row_surface_refused(self):
        """A refused move: the next way the next round, not 3 s later (without the row: surface_wait holds)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        under(p, HEAL, 15, pos=(10, 0, -15))
        p.round()
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 14, pos=(10, 0, -15))
        p.round()
        p.games[HEAL].fail.clear()
        under(p, HEAL, 13, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_refused", [30.0, 0.0, 1.0]))

    def test_row_surface_wait(self):
        """Less than 3 s since the move: nothing is sent (without the row the move would go out again)."""
        p = self.p
        surface_start(self, p, HEAL, 15, (10, 0, -15))
        under(p, HEAL, 13, pos=(10, 0, -14))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], d["action"]), ("Owenheal/A_breath/surface_wait", None))

    def test_row_surface_unjudged(self):
        """A status from before the way began: the same way again, no verdict (without the row: a switch)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 15, pos=(10, 0, -15), age=2.5)
            p.round()
        under(p, HEAL, 15, pos=(10, 0, -15), age=2.9)
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_unjudged", [10.0, 0.0, 15.0]))

    def test_row_surface_there(self):
        """At the point (within 3 yd in 2-D) with a status read before it first got there (0.4 s older than the look):
        hold, no verdict (without the row: "there without air" on that old status, the next point at once;
        review-small4-20261210 low 3)."""
        p = self.p
        for pt in ((40, 0, 1), (30, 0, 1)):
            on_land(p, HEAL, pos=pt)
            p.round()
        surface_start(self, p, HEAL, 19, (10, 0, -2))
        for x in (16, 22):
            under(p, HEAL, 17, pos=(x, 0, -2))
            p.round()
        under(p, HEAL, 16, pos=(29, 0, -2), age=0.4)
        d = p.round()[HEAL]
        self.assertEqual((d["by"], d["action"]), ("Owenheal/A_breath/surface_there", None))

    def test_row_surface_stalled(self):
        """3 s without a yard up: the next way (without the row it would send the same way again)."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 20, (10, 0, -15))
        for _ in range(2):
            under(p, HEAL, 18, pos=(10, 0, -15))
            p.round()
        under(p, HEAL, 16, pos=(10, 0, -14.5))                         # 0.5 yd: less than RISE_MIN_YD
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_stalled", [30.0, 0.0, 1.0]))
        self.assertEqual(lines(p, HEAL)[-1]["progress_yd"], 0.5)

    def test_row_unstuck(self):
        """wow commander 2026-12-12 msg_b7cea7cbbe26: surfacing due, two ways without progress -> the server's unstuck
        (a warning line); its answer: accepted -> not again for 10 min; refused with ready_in_s -> not before."""
        p = self.p
        under(p, HEAL, None, pos=(30, 0, 1))
        p.round()
        surface_start(self, p, HEAL, 20, (10, 0, -15))
        seen, k = [], 0
        while "unstuck" not in seen and k < 20:
            under(p, HEAL, 18 - k * 0.5, pos=(10, 0, -15))
            seen.append(case(p.round()[HEAL]))
            k += 1
        self.assertIn("unstuck", seen, seen)
        self.assertEqual(tools(p, HEAL)[-1], "unstuck")
        warn = [x for x in lines(p, HEAL) if x["breath"] == "unstuck"][-1]
        self.assertEqual(warn["level"], "警告")
        self.assertGreaterEqual(warn["failed_ways"], 2)
        self.assertLessEqual(seen.count("surface_stalled"), 2, "two failed ways, then unstuck")
        under(p, HEAL, 8, pos=(10, 0, -15))
        d = p.round()[HEAL]
        self.assertNotEqual(case(d), "unstuck", "learnt: on cooldown, the surfacing rows go on")
        u = p.guards[HEAL].memory["breath_unstuck"]
        self.assertGreater(u["until"] - p.now[0], 500, "accepted (the fake says OK): 10 minutes")

    def test_no_unstuck_in_a_fight(self):
        from decide.trees import breath
        import types
        c = types.SimpleNamespace(memory={}, flags={"breath": {"due": "warning"}}, now=100.0, my={"pos": [0, 0, -5]},
                                  me={"attackers": [{"id": "1"}]})
        orig = breath.fighting
        try:
            breath.fighting = lambda c: True
            self.assertFalse(breath.w_unstuck(c))
            breath.fighting = lambda c: False
            c.memory[breath.EPISODE] = {"stalls": 2}
            self.assertTrue(breath.w_unstuck(c))
            c.memory[breath.UNSTUCK_KEY] = {"until": 200.0}
            self.assertFalse(breath.w_unstuck(c), "on cooldown")
        finally:
            breath.fighting = orig

    def test_row_surface_on(self):
        """Progress: the same way again every 3 s (without the row nothing would be sent: the tree goes on)."""
        p = self.p
        surface_start(self, p, HEAL, 16, (10, 0, -15))
        for z in (-13, -11):
            under(p, HEAL, 14, pos=(10, 0, z))
            p.round()
        under(p, HEAL, 12, pos=(10, 0, -9))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], act(d)["pos"]), ("Owenheal/A_breath/surface_on", [10.0, 0.0, 21.0]))

    def test_no_row_holds_outside_surfacing(self):
        """Stage 2 not stuck, stage 1, breathing, a stale status: no row decides, the tree goes on."""
        p = self.p
        for left, kw in ((25, {}), (45, {}), (None, {}), (5, {"age": breath.STALE_S + 1})):
            under(p, HEAL, left, pos=(10, 0, -12 - (left or 0) / 5.0), **kw)
            self.assertIsNone(case(p.round()[HEAL]), left)

    def test_the_table_order(self):
        self.assertEqual([row[0] for row in breath.TABLE],
                         ["aboard_leave", "unfollow", "unstuck", "surface_first", "surface_refused", "surface_wait",
                          "surface_unjudged", "surface_there", "surface_stalled", "surface_on"])
        self.assertEqual(breath.RULE.name, "A_breath")
        self.assertEqual([r.name for r in breath.RULE.children], [row[0] for row in breath.TABLE], "the tree is the table")
        self.assertEqual([r.then for r in breath.RULE.children], [row[2] for row in breath.TABLE])
        self.assertLessEqual({row[2] for row in breath.TABLE} - {breath.t_unstuck, breath.t_aboard_leave},
                             {breath.t_unfollow, breath.t_first, breath.t_refused, breath.t_hold, breath.t_resend_keep,
                              breath.t_stalled, breath.t_resend},
                             "every then gives HOLD or an action, never None (a None would fall through)")
        self.assertIs(breath.RULE.prepare, breath.prepare)


class Stuck(unittest.TestCase):
    """W3 (Supervisor msg_9405d7109706): in water, the bar draining, moved < STUCK_YD in STUCK_S -> surface from stage 2
    (IMPORTANT_S) on, logged as early ("卡住提前"); the follow is not sent again meanwhile."""

    def setUp(self):
        self.p = Party(who=(HEAL,))

    def test_still_for_10_s_it_surfaces_at_30_s_not_20(self):
        p = self.p
        got = []
        for left in range(45, 18, -1):
            under(p, HEAL, left, pos=(5, 5, -20))
            got.append((left, case(p.round()[HEAL])))
        first = next(lf for lf, c in got if c)
        self.assertEqual((first, dict(got)[first]), (30, "unfollow"), "stage 2 (29.8 s), not stage 3")
        stuck = [r for r in lines(p, HEAL) if r["breath"] == "stuck"]
        self.assertEqual(len(stuck), 1, "once an episode")
        self.assertEqual((stuck[0]["stage"], stuck[0]["still_s"], stuck[0]["moved_yd"]), (1, 10.0, 0.0))
        u = next(r for r in lines(p, HEAL) if r["breath"] == "unfollow")
        self.assertTrue(u["early"])
        s = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
        self.assertEqual((s["why"], s.get("early")), ("first", True))

    def test_moving_under_water_is_not_stuck(self):
        p = self.p
        for k, left in enumerate(range(45, 21, -1)):
            under(p, HEAL, left, pos=(5 + 2 * k, 5, -20))            # 2 yd a round
            self.assertIsNone(case(p.round()[HEAL]), left)
        self.assertNotIn("stuck", events(p, HEAL))
        under(p, HEAL, 20, pos=(60, 5, -20))
        self.assertEqual(case(p.round()[HEAL]), "unfollow", "the warning as before")

    def test_still_less_than_10_s_is_not_stuck_yet(self):
        p = self.p
        for k, left in enumerate(range(45, 34, -1)):
            under(p, HEAL, left, pos=(5 + 2 * k, 5, -20))            # moving down to 35 s
            p.round()
        got = []
        for left in range(34, 20, -1):                                 # still from 34 s on
            under(p, HEAL, left, pos=(100, 5, -20))
            got.append((left, case(p.round()[HEAL])))
        first = next(lf for lf, c in got if c)
        self.assertEqual(first, 24, "10 s still: at 23.8 s (stage 2), not at 29.8 s")

    def test_just_under_a_yard_is_still_stuck_a_yard_is_not(self):
        for step, want in ((0.09, "unfollow"), (0.11, None)):
            p = Party(who=(HEAL,))
            for k, left in enumerate(range(45, 29, -1)):
                under(p, HEAL, left, pos=(5 + step * k, 5, -20))     # 10 rounds: 0.9 yd / 1.1 yd in 10 s
                d = p.round()[HEAL]
            self.assertEqual(case(d), want, step)

    def test_it_needs_the_bar_draining(self):
        p = self.p
        for _ in range(14):
            under(p, HEAL, 30, state="recovering", pos=(5, 5, -2))
            self.assertIsNone(case(p.round()[HEAL]))
        under(p, HEAL, None, pos=(5, 5, -2))
        self.assertIsNone(case(p.round()[HEAL]))
        self.assertEqual(lines(p, HEAL), [])

    def test_once_begun_it_goes_on_although_it_moves_again(self):
        """Stuck at stage 2 -> surfacing; the stop_follow frees it and it rises: no longer stuck, still stage 2: it
        goes on surfacing (no tree, no follow) until it breathes."""
        p = self.p
        for left in range(45, 30, -1):
            under(p, HEAL, left, pos=(5, 5, -20))
            p.round()
        under(p, HEAL, 30, pos=(5, 5, -20))
        self.assertEqual(case(p.round()[HEAL]), "unfollow")
        n0 = len(p.games[HEAL].acts())
        for k, left in enumerate(range(29, 23, -1)):
            under(p, HEAL, left, pos=(5, 5, -20 + 3 * k))
            self.assertIn(case(p.round()[HEAL]), ("surface_first", "surface_wait", "surface_on"), left)
        self.assertNotIn("follow", tools(p, HEAL, n0))
        under(p, HEAL, 26, state="recovering", pos=(5, 5, 0))
        self.assertIsNone(case(p.round()[HEAL]))
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["early"], ok["how"]), ("ok", True, "up"))

    def test_in_a_fight_standing_still_is_not_stuck(self):
        """The fix round of review-breath-w1-w5-20261209 (item 6, Supervisor's decision: "卡住提前" only out of a
        fight): the tank holding a mob in place under water and the healer standing in the fight, 10 s and more
        still, surface at 20 s (stage 3) as before W3, not at 30 s; no stuck line. Since the follow-up review (low 2)
        the fight is left out in due() and the stuck line, not in stuck() itself (b_follow's hold, test below)."""
        for name in (TANK, HEAL):
            p = Party(who=(name,))
            first = None
            for left in range(45, 18, -1):
                p.mobs = [mob("m1", (1.0, 0.0, -20.0), attacking=TANK)]
                under(p, name, left, pos=(0.0, 0.0, -20.0), combat=True, attackers=("m1",) if name == TANK else ())
                d = p.round()[name]
                if first is None and case(d):
                    first = (left, case(d))
            self.assertEqual(first, (20, "unfollow"), name)
            self.assertNotIn("stuck", events(p, name), name)

    def test_out_of_the_fight_the_same_stand_is_stuck_again(self):
        """Control of the one above: the fight is over (no mob, nobody in combat) while it still stands: 10 s later it
        is stuck and surfaces from 30 s on."""
        p = Party(who=(TANK,))
        for left in range(50, 40, -1):
            p.mobs = [mob("m1", (1.0, 0.0, -20.0), attacking=TANK)]
            under(p, TANK, left, pos=(0.0, 0.0, -20.0), combat=True, attackers=("m1",))
            self.assertIsNone(case(p.round()[TANK]))
        p.mobs = []
        got = []
        for left in range(40, 25, -1):
            under(p, TANK, left, pos=(0.0, 0.0, -20.0), combat=False, attackers=())
            got.append((left, case(p.round()[TANK])))
        self.assertEqual(next(g for g in got if g[1]), (30, "unfollow"), got)
        self.assertIn("stuck", events(p, TANK))

    def test_in_a_travel_hold_a_stand_under_water_is_stuck(self):
        """Review-breath-w1-w5-followup-20261209 low 2 (the reviewer's probe): module 2's travel hold, the tank chased
        while the party walks on 2 yd a round, the healer / the mage stuck under water at one spot. Their T_travel
        follow_main is b_follow and flags["fight"] is on: 7e163c6 sent the follow every 3 s down to 22 s and surfaced
        at 20 s without a stuck line; now, as 1412b7a: no follow after 10 s still (49 s), one stuck line, surfacing from
        30 s on (early). In a travel hold nobody stands to fight, so it is no standing fight (breath.standing_fight)."""
        for name in (HEAL, FROST):
            w = Walk()
            w.p.set(name, auras=buffed(name))
            w.p.mobs = [mob("A", (w.x - 1.5, 0, 0), TANK)]
            spot = (w.x - 6.0, 0.0, -10.0)
            follows, first, nodes = [], None, set()
            for left in range(58, 15, -1):
                w.x += 2.0
                w.place(Owentank={"combat": True, "attackers": ["A"]})
                for m in w.p.mobs:
                    m["pos"] = [w.x - 1.5, 0.0, 0.0]
                under(w.p, name, left, pos=spot)
                d = w.p.round()[name]
                nodes.add((d["by"] or "").split("/")[1] if d["by"] else None)
                if act(d).get("do") == "follow":
                    follows.append(left)
                if first is None and case(d):
                    first = (left, case(d))
            self.assertIn("T_travel", nodes, (name, "the travel hold decided before A_breath took over"))
            self.assertEqual(follows, [58, 55, 52, 49], name)
            self.assertEqual(first, (30, "unfollow"), name)
            self.assertEqual(events(w.p, name).count("stuck"), 1, name)
            u = next(r for r in lines(w.p, name) if r["breath"] == "unfollow")
            self.assertTrue(u["early"], name)

    def test_in_a_travel_hold_the_paladin_and_the_rogue_stuck_surface_at_30_s(self):
        """Review-breath-w1-w5-postapproval-20261209 low 3: the same travel hold for Owenlight / Owenblade (no b_follow:
        the server follow of longmove), 20 s before 2aa120e, now 30 s like the healer and the mage; one stuck line."""
        for name in ("Owenlight", "Owenblade"):
            w = Walk()
            w.p.mobs = [mob("A", (w.x - 1.5, 0, 0), TANK)]
            spot = (w.x - 6.0, 0.0, -10.0)
            first, nodes = None, set()
            for left in range(58, 15, -1):
                w.x += 2.0
                w.place(Owentank={"combat": True, "attackers": ["A"]})
                for m in w.p.mobs:
                    m["pos"] = [w.x - 1.5, 0.0, 0.0]
                under(w.p, name, left, pos=spot)
                d = w.p.round()[name]
                nodes.add((d["by"] or "").split("/")[1] if d["by"] else None)
                if first is None and case(d):
                    first = (left, case(d))
            self.assertEqual(first, (30, "unfollow"), name)
            self.assertEqual(events(w.p, name).count("stuck"), 1, name)
            self.assertTrue(next(r for r in lines(w.p, name) if r["breath"] == "unfollow")["early"], name)

    def test_it_needs_to_be_in_water(self):
        """Review item 9 (a mutation that survived): the bar draining but its status says swimming false is not
        stuck (the warning as before)."""
        p = self.p
        for left in range(45, 21, -1):
            under(p, HEAL, left, pos=(5, 5, -2), swimming=False)
            self.assertIsNone(case(p.round()[HEAL]), left)
        self.assertNotIn("stuck", events(p, HEAL))

    def test_one_track_point_a_round_with_a_second_action(self):
        """Review item 9 (a mutation that survived): the second pass has the round's time and adds no point to
        memory["breath_track"] (here the paladin's attack + Judgement under water, decide/pairing.py)."""
        p = Party(who=("Owenlight",), gcd_s=1.5, call_dt=0.09)
        p.settings = {"Owenlight": {"second_action": True}}
        p.set("Owenlight", pos=(-3, 0, -5))
        p.set(TANK, pos=(0, 0, -5), combat=True, attackers=["A"], target="A")
        p.mobs = [mob("A", (1.5, 0, -5), TANK)]
        seconds = 0
        for k in range(5):
            under(p, "Owenlight", 50 - k)
            seconds += p.round()["Owenlight"]["second"] is not None
            g = p.guards["Owenlight"]
            if g.memory.get("attacking"):
                p.set("Owenlight", target=g.memory["attacking"], combat=True)
        self.assertGreater(seconds, 0, "a second action went out")
        times = [x[0] for x in p.guards["Owenlight"].memory[breath.TRACK]]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(len(times), 5)


class MainAbove(unittest.TestCase):
    """W6a item 4 (review-breath-w6a-20261209, Supervisor msg_73b10123f57e decision 4): longmove's W5 wait halts the
    main on the water's surface; the healer / mage within 5 yd of it get no follow (shared.FOLLOW_MAX_YD) and stood
    under water until stage 2 (30 s). Stuck (10 s still, W3) while the main breathes in the water above: surface from
    stage 1 on ("main_up", early). Behind the switch breath_main_above (Supervisor msg_92a96be42322, default off): these
    tests set it (on=True); MainAboveSwitch has it off, missing and turned off mid-way."""

    def stand(self, name=HEAL, main_swims=True, main_bar=None, main_z=-7.0, rounds=range(58, 30, -1), on=True,
              main_x=2.0, p=None, **kw):
        p = p or Party(who=(name,))
        if on:
            p.settings = {name: {breath.MAIN_ABOVE_SWITCH: True}}
        got = []
        for left in rounds:
            under(p, name, left, pos=(0.0, 0.0, -10.0), **kw)
            p.set(TANK, pos=(main_x, 0.0, main_z))
            under(p, TANK, main_bar, swimming=main_swims)
            d = p.round()[name]
            got.append((left, case(d), act(d).get("do"), (act(d).get("pos") or [None] * 3)[2]))
        return p, got

    def test_stuck_under_a_main_breathing_above_surfaces_at_stage_1(self):
        for name in (HEAL, FROST, "Owenlight", "Owenblade"):
            p, got = self.stand(name)
            first = next(g for g in got if g[1])
            self.assertEqual(first[:3], (48, "unfollow", "stop_follow"), (name, got))
            nxt = got[got.index(first) + 1]
            self.assertEqual(nxt[1:], ("surface_first", "move", 20.0), (name, "straight up, z + 30"))
            self.assertTrue(all(g[1] for g in got[got.index(first):]), (name, "it goes on at stage 1"))
            u = next(r for r in lines(p, name) if r["breath"] == "unfollow")
            self.assertEqual((u["early"], u.get("main_up")), (True, True), name)
            s = next(r for r in lines(p, name) if r["breath"] == "surface")
            self.assertEqual((s.get("early"), s.get("main_up")), (True, True), name)

    def test_once_begun_it_goes_on_while_it_rises(self):
        """Begun as main_up at stage 1, it goes on when it moves again (no longer stuck) until it breathes, as W3's
        surfacing does at stage 2."""
        p, got = self.stand(rounds=range(58, 46, -1))
        self.assertEqual([g[1] for g in got][-2:], ["unfollow", "surface_first"], got)
        for k, left in enumerate(range(46, 40, -1)):
            under(p, HEAL, left, pos=(0.0, 0.0, -9.0 + 1.5 * k))     # rising 1.5 yd a round
            p.set(TANK, pos=(2.0, 0.0, -2.0))
            under(p, TANK, None)
            self.assertIn(case(p.round()[HEAL]), ("surface_wait", "surface_on", "surface_unjudged"), left)

    def test_it_ends_when_it_breathes_and_says_so(self):
        p, got = self.stand(rounds=range(58, 44, -1))
        under(p, HEAL, 50, state="recovering", pos=(0.0, 0.0, -6.0))
        self.assertIsNone(case(p.round()[HEAL]))
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["early"], ok.get("main_up")), ("ok", True, True))

    def test_not_without_a_main_breathing_above(self):
        for kw, why in (({"main_swims": False}, "the main ashore: W2's shore way at stage 3"),
                        ({"main_bar": 40}, "the main itself short of air"),
                        ({"main_z": -9.5}, "not a yard above it"),
                        ({"main_z": -12.0}, "below it")):
            p, got = self.stand(rounds=range(58, 25, -1), **kw)
            first = next((g for g in got if g[1]), None)
            self.assertEqual(first[:2] if first else None, (30, "unfollow"), (why, got))

    def test_moving_under_a_main_above_is_not_stuck(self):
        p = Party(who=(HEAL,))
        p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: True}}
        got = []
        for k, left in enumerate(range(58, 18, -1)):
            under(p, HEAL, left, pos=(2.0 * k, 0.0, -10.0))          # 2 yd a round
            p.set(TANK, pos=(2.0 * k + 2.0, 0.0, -7.0))
            under(p, TANK, None)
            got.append((left, case(p.round()[HEAL])))
        self.assertEqual(next(g for g in got if g[1]), (20, "unfollow"), got)

    def test_not_in_a_standing_fight(self):
        """The healer standing in a fight under water (a cast bar is no sign of being stuck): stage 3 as before."""
        p = Party(who=(HEAL,))
        p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: True}}
        got = []
        for left in range(58, 18, -1):
            p.mobs = [mob("m1", (3.0, 0.0, -7.0), attacking=TANK)]
            under(p, HEAL, left, pos=(0.0, 0.0, -10.0), combat=True)
            p.set(TANK, pos=(2.0, 0.0, -7.0), combat=True, attackers=["m1"])
            under(p, TANK, None)
            got.append((left, case(p.round()[HEAL])))
        self.assertEqual(next(g for g in got if g[1]), (20, "unfollow"), got)

    # review-breath-w6a-followup-20261209 item 4: main_above's conditions (its d1-d4) and the travel hold (d6)
    def test_main_above_asks_each_condition(self):
        """The function itself (as Shore asks shore_main): through module 2 a main on another map is "away" (state
        away, and the local main takes its place) and a dead one is replaced, so only here can those two be told
        apart from the rest."""
        from types import SimpleNamespace

        def ctx(state="alive", main_map=0, my_map=0, swimming=True, bar=None, age=0.2, at=(2.0, 0.0, -7.0),
                main=TANK):
            me, it = {"state": "alive", "pos": [0.0, 0.0, -10.0], "map": my_map}, list(at)
            return SimpleNamespace(name=HEAL, my=me, main={"name": main, "pos": it} if main else None, now=1000.0,
                                   memory={}, members={HEAL: me, TANK: {"state": state, "pos": it, "map": main_map}},
                                   collected={HEAL: {}, TANK: {"swimming": swimming, "status_age_s": age,
                                                               "breath": bar}},
                                   info={"source": {"ts": 1000.0}}, flags={})
        self.assertEqual(breath.main_above(ctx()), TANK, "control")
        self.assertEqual(breath.main_above(ctx(my_map=None)), TANK, "its own map not known: same_map")
        self.assertEqual(breath.main_above(ctx(at=(39.0, 0.0, -7.0))), TANK, "39.1 yd: within SHORE_MAX_YD")
        self.assertEqual(breath.main_above(ctx(age=breath.STALE_S)), TANK, "a status STALE_S old still counts")
        self.assertEqual(breath.main_above(ctx(bar={"remaining_sec": 50, "max_sec": 60, "state": "recovering"})),
                         TANK, "a bar filling up: it breathes")
        for kw in ({"main_map": 1}, {"state": "dead"}, {"state": "unreadable"}, {"state": "away"},
                   {"at": (41.0, 0.0, -7.0)}, {"age": breath.STALE_S + 0.5}, {"age": None}, {"swimming": False},
                   {"swimming": None}, {"bar": {"remaining_sec": 50, "max_sec": 60, "state": "draining"}},
                   {"at": (2.0, 0.0, -9.5)}, {"main": HEAL}, {"main": None}):
            self.assertIsNone(breath.main_above(ctx(**kw)), kw)

    def test_a_main_farther_than_40_yd_or_with_an_old_status_is_not_above(self):
        """In the guard: the main 45 yd off (but here: within the 100 yd of the local area) and the main's own status
        12 s old: W3 as before, the stage-2 surfacing at 30 s."""
        for kw, why in (({"main_x": 45.0}, "45 yd off"), ({"age": 12.0}, "the main's status 12 s old")):
            p = Party(who=(HEAL,))
            p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: True}}
            got = []
            for left in range(58, 25, -1):
                under(p, HEAL, left, pos=(0.0, 0.0, -10.0))
                p.set(TANK, pos=(kw.get("main_x", 2.0), 0.0, -7.0))
                under(p, TANK, None, age=kw.get("age", 0.2))
                got.append((left, case(p.round()[HEAL])))
            self.assertEqual(next(g for g in got if g[1]), (30, "unfollow"), (why, got))
            self.assertFalse([r for r in lines(p, HEAL) if r.get("main_up")], why)

    def test_in_a_travel_hold_stuck_under_a_main_above_surfaces_at_stage_1(self):
        """Module 2's travel hold (the tree's fight flag on, nobody stands to fight: no standing fight): stuck under a
        main that breathes in the water above, as out of a fight (msg_c0385a19d72d): main_up at stage 1."""
        for name in (HEAL, FROST):
            w = Walk()
            w.p.settings = {name: {breath.MAIN_ABOVE_SWITCH: True}}
            w.p.set(name, auras=buffed(name))
            w.p.mobs = [mob("A", (w.x - 1.5, 0, 0), TANK)]
            spot = (w.x - 6.0, 0.0, -10.0)
            first, nodes = None, set()
            for left in range(58, 25, -1):
                w.x += 2.0
                w.place(Owentank={"combat": True, "attackers": ["A"]})
                for m in w.p.mobs:
                    m["pos"] = [w.x - 1.5, 0.0, 0.0]
                x, y, _z = w.p.party[TANK]["pos"]
                under(w.p, TANK, None, pos=(x, y, -7.0))               # it swims on, breathing, 3 yd above
                under(w.p, name, left, pos=spot)
                d = w.p.round()[name]
                nodes.add((d["by"] or "").split("/")[1] if d["by"] else None)
                if first is None and case(d):
                    first = (left, case(d))
            self.assertIn("T_travel", nodes, (name, "the travel hold decided before A_breath took over"))
            self.assertEqual(first, (48, "unfollow"), name)
            u = next(r for r in lines(w.p, name) if r["breath"] == "unfollow")
            self.assertEqual((u["early"], u.get("main_up")), (True, True), name)


class MainAboveSwitch(unittest.TestCase):
    """Supervisor msg_92a96be42322: main_up (W6a item 4) waits behind the switch breath_main_above (decide/config.json,
    per character, default false; missing or anything but true = off; read every round). Off is W3 as before W6a
    (2d0ffcb): stuck under a main that breathes above, it surfaces at 30 s (stage 2)."""

    def stuck_under_main(self, name=HEAL, settings=None, rounds=range(58, 25, -1), main_bar=None, step=0.0,
                         fight=False, after=4):
        """The MainAbove scene (stuck at (0, 0, -10), the main 3 yd above, swimming), then `after` rounds breathing at
        the surface and on land: every round's (by, action, game calls) and the breath lines."""
        p = Party(who=(name,))
        p.settings = settings or {}
        rec = []
        for k, left in enumerate(rounds):
            if fight:
                p.mobs = [mob("m1", (3.0, 0.0, -7.0), attacking=TANK)]
            under(p, name, left, pos=(step * k, 0.0, -10.0), **({"combat": True} if fight else {}))
            p.set(TANK, pos=(step * k + 2.0, 0.0, -7.0), **({"combat": True, "attackers": ["m1"]} if fight else {}))
            under(p, TANK, main_bar)
            d = p.round()[name]
            rec.append((d["by"], json.dumps(d["action"], sort_keys=True), json.dumps(d["sent"], sort_keys=True)))
        p.mobs = []
        for k in range(after):
            if k < 2:
                under(p, name, 40 + 10 * k, state="recovering", pos=(0.0, 0.0, -6.0))
            else:
                on_land(p, name, pos=(3.0, 0.0, 1.0))
            d = p.round()[name]
            rec.append((d["by"], json.dumps(d["action"], sort_keys=True), json.dumps(d["sent"], sort_keys=True)))
        return p, rec, [{k: v for k, v in r.items() if k != "t"} for r in lines(p, name)]   # t: the wall clock

    def first(self, rec):
        return next(((i, r[0].split("/")[2]) for i, r in enumerate(rec) if "/A_breath/" in (r[0] or "")), None)

    def test_off_by_default_it_waits_for_stage_2_as_w3(self):
        """The review's missing case: the MainAbove scene with the switch off, W3's surfacing at 30 s (left 30 is the
        29th round from 58), no main_up anywhere; main_above is never asked."""
        for name in (HEAL, FROST, "Owenlight", "Owenblade"):
            with mock.patch.object(breath, "main_above", wraps=breath.main_above) as asked:
                p, rec, ln = self.stuck_under_main(name)
            self.assertEqual(self.first(rec), (28, "unfollow"), name)
            self.assertFalse([r for r in ln if r.get("main_up")], name)
            self.assertEqual(asked.call_count, 0, (name, "off: main_above not even asked"))
            u = next(r for r in ln if r["breath"] == "unfollow")
            self.assertEqual((u["early"], u["left_s"]), (True, 29.8), name)

    def test_missing_or_not_true_is_off(self):
        for value in (None, False, 1, "true", "yes"):
            with self.subTest(value):
                cfg = {HEAL: {} if value is None else {breath.MAIN_ABOVE_SWITCH: value}}
                p, rec, ln = self.stuck_under_main(settings=cfg)
                self.assertEqual(self.first(rec), (28, "unfollow"), value)
                self.assertFalse([r for r in ln if r.get("main_up")], value)
        p, rec, ln = self.stuck_under_main(settings={HEAL: {breath.MAIN_ABOVE_SWITCH: True}})
        self.assertEqual(self.first(rec), (10, "unfollow"), "true: main_up at 48 s (control)")

    def test_the_file_has_it_off_for_all_five(self):
        from decide import settings as S
        cfg = json.loads(S.CONFIG.read_text(encoding="utf-8"))
        self.assertEqual({n: cfg[n].get(breath.MAIN_ABOVE_SWITCH) for n in TREES}, {n: False for n in TREES})

    def test_off_is_the_guard_with_main_up_taken_out(self):
        """Off equals W3 exactly: each scene once with the switch off (missing, and false as the file has it) and once
        with main_up taken out of the code (the switch on, main_above answering None: due() as in 2d0ffcb): the same
        decisions, the same game calls, the same breath lines, word for word."""
        scenes = {"stuck under the main": {}, "the main short of air": {"main_bar": 40},
                  "moving under the main": {"step": 2.0, "rounds": range(58, 15, -1)},
                  "in a standing fight": {"fight": True, "rounds": range(58, 15, -1)},
                  "stuck down to stage 3": {"rounds": range(58, 12, -1)}}
        for name in (HEAL, FROST, "Owenlight", "Owenblade"):     # the tank is the main itself
            for scene, kw in scenes.items():
                with mock.patch.object(breath, "main_above", lambda c: None):
                    _p, out_rec, out_ln = self.stuck_under_main(name, {name: {breath.MAIN_ABOVE_SWITCH: True}}, **kw)
                for settings in ({}, {name: {breath.MAIN_ABOVE_SWITCH: False}}):
                    _p, rec, ln = self.stuck_under_main(name, settings, **kw)
                    self.assertEqual(rec, out_rec, (name, scene, settings))
                    self.assertEqual(ln, out_ln, (name, scene, settings))
                    self.assertTrue(ln, (name, scene, "the scene logs breath lines"))

    def test_turned_off_at_stage_1_the_main_up_surfacing_ends_and_w3_takes_over(self):
        """On: main_up at 48 s (stop_follow), the first way up at 47 s. Turned off at 45 s (stage 1, still stuck):
        the next pass ends it as a stage-1 bar ends any surfacing (the tree decides, no move up), and W3 surfaces it
        at 30 s with a stop_follow of its own (early, no main_up)."""
        p = Party(who=(HEAL,))
        p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: True}}
        got = []
        for left in range(58, 25, -1):
            if left == 45:
                p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: False}}
            under(p, HEAL, left, pos=(0.0, 0.0, -10.0))
            p.set(TANK, pos=(2.0, 0.0, -7.0))
            under(p, TANK, None)
            d = p.round()[HEAL]
            got.append((left, case(d), act(d).get("do")))
        on = [g for g in got if g[0] > 45 and g[1]]
        self.assertEqual([g[:2] for g in on][:2], [(48, "unfollow"), (47, "surface_first")], got)
        self.assertEqual([g for g in got if 30 < g[0] <= 45 and g[1]], [], "off at stage 1: the tree decides")
        self.assertEqual(next(g for g in got if g[0] <= 30 and g[1])[:3], (30, "unfollow", "stop_follow"), got)
        self.assertIsNot((p.guards[HEAL].memory.get(breath.EPISODE) or {}).get("surfacing"), "main_up")
        u = [r for r in lines(p, HEAL) if r["breath"] == "unfollow"]
        self.assertEqual([(r["early"], r.get("main_up")) for r in u], [(True, True), (True, None)])

    def test_turned_off_at_stage_2_a_main_up_surfacing_goes_on(self):
        """Begun as main_up at 48 s and still under water at 30 s: turned off at 29 s, it goes on until it breathes,
        as every surfacing at stage 2 does (W3); no second stop_follow."""
        p = Party(who=(HEAL,))
        p.settings = {HEAL: {breath.MAIN_ABOVE_SWITCH: True}}
        got = []
        for left in range(58, 20, -1):
            if left == 29:
                p.settings = {}
            under(p, HEAL, left, pos=(0.0, 0.0, -10.0))
            p.set(TANK, pos=(2.0, 0.0, -7.0))
            under(p, TANK, None)
            got.append((left, case(p.round()[HEAL])))
        self.assertTrue(all(c for lf, c in got if lf <= 48), got)
        self.assertEqual([lf for lf, c in got if c == "unfollow"], [48], got)
        under(p, HEAL, 25, state="recovering", pos=(0.0, 0.0, -6.0))
        p.round()
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["early"], ok.get("main_up")), ("ok", True, True))

    def test_turned_off_at_stage_1_the_paladins_self_save_no_longer_sees_a_surfacing(self):
        """review-breath-w6a-postapproval-20261209 item 3 (its mutant q1; small batch item 8): the paladin's self_save
        is the tree's first node, before A_breath, whose prepare ends a stage-1 main_up surfacing once the switch is
        off; it asks breath.due() (paladin.breath_acting) in the round the switch goes off: a main_up surfacing begun at
        stage 1 is no surfacing there any more (the same round with the switch still on: it is)."""
        from decide.trees import paladin
        name = "Owenlight"
        seen = {}
        for on in (True, False):
            p = Party(who=(name,))
            p.settings = {name: {breath.MAIN_ABOVE_SWITCH: True}}
            for left in range(58, 45, -1):                       # main_up at 48 s, the first way up at 47 s
                under(p, name, left, pos=(0.0, 0.0, -10.0))
                p.set(TANK, pos=(2.0, 0.0, -7.0))
                under(p, TANK, None)
                p.round()
            self.assertEqual((p.guards[name].memory.get(breath.EPISODE) or {}).get("surfacing"), "main_up")
            if not on:
                p.settings = {name: {breath.MAIN_ABOVE_SWITCH: False}}
            under(p, name, 45, pos=(0.0, 0.0, -10.0))            # stage 1, still stuck
            p.set(TANK, pos=(2.0, 0.0, -7.0))
            under(p, TANK, None)
            asked, real = [], paladin.breath_acting
            with mock.patch.object(paladin, "breath_acting", lambda c: asked.append(real(c)) or asked[-1]):
                d = p.round()[name]
            seen[on] = (asked[:1], case(d))
        self.assertEqual(seen[True], ([True], "surface_wait"), "control: the switch still on, it goes on")
        self.assertEqual(seen[False][0], [False], "switched off: the self_save sees no surfacing")
        self.assertIsNone(seen[False][1], "and A_breath ends it: the tree decides")


@mock.patch.object(breath, "UNSTUCK_FAILS", 99)     # these replay the surfacing ways themselves; the unstuck row
@mock.patch.object(breath, "UNSTUCK_STILL_S", 1e9)  # (2026-12-12) is tested in Table.test_row_unstuck
class Dry(unittest.TestCase):
    """Small-4 A (Supervisor msg_5486c43a8f97, 2026-12-10 Duskwood): the first real step walks to a dry point at least
    MIN_AWAY_YD (8) yd away in 2-D that it can reach (reach_yd), from its own dry trail (newest first), else the
    nearest member on dry ground, else the main's dry trail; "up" only when none has one, once an episode; then the
    last point with air, then any known dry point at another x, y; a point that failed is not taken again until all
    have."""

    def setUp(self):
        self.p = Party(who=(HEAL,))

    def walked_in(self, p, xs=(40, 34, 28, 22), name=HEAL, y=0.0, z=1.0):
        """`name` walked in from the bank: on land one round at each x (its own status: swimming false)."""
        for x in xs:
            on_land(p, name, pos=(x, y, z))
            p.round()

    def first_way(self, p, left, pos, **kw):
        """stop_follow, then the first way -> (that move's action, its surface line)."""
        a = surface_start(self, p, HEAL, left, pos, **kw)
        return a, lines(p, HEAL)[-1]

    def stall(self, p, left, pos):
        """The way of this window made no progress: two holds, then the round that judges it -> its decision."""
        for _ in range(2):
            under(p, HEAL, left, pos=pos)
            p.round()
        under(p, HEAL, left - 1, pos=pos)
        return p.round()[HEAL]

    def test_its_own_way_in_first_and_no_up(self):
        p = self.p
        self.walked_in(p)
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual(a["pos"], [22.0, 0.0, 1.0], "the newest of its own dry points: the way it came")
        self.assertEqual((s["how"], s["why"], s["to_ref"]["source"], s["to_ref"]["yd_2d"], s["to_ref"]["yd"]),
                         ("dry_own", "first", "own_dry", 17.0, 17.3))
        self.assertNotIn("skipped", s)
        self.assertEqual(s["reach_yd"], 46.3)                          # 17.8 s left
        self.assertFalse([c for c in p.games[HEAL].acts() if c[1] == "move_to" and c[2]["z"] > 10],
                         "no move straight up")

    def test_a_dry_point_straight_above_does_not_count(self):
        """2026-12-10 08:41:30: the only dry point near lay 2.5 yd across, 2.5 yd up: under 8 yd in 2-D it is skipped,
        the one before it on its way in is taken."""
        p = self.p
        self.walked_in(p, xs=(22,))
        self.walked_in(p, xs=(7,), y=2.0, z=-6.0)                       # its newest: 2.8 yd across from where it gets stuck
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], a["pos"]), ("dry_own", [22.0, 0.0, 1.0]))
        for x, want in ((12.9, [22.0, 0.0, 1.0]), (13.1, [13.1, 0.0, 1.0])):   # 8 yd in 2-D is the line
            p = Party(who=(HEAL,))
            self.walked_in(p, xs=(22, x))
            a, _s = self.first_way(p, 19, (5, 0, -2))
            self.assertEqual(a["pos"], want, x)

    def test_a_member_on_dry_ground_when_it_has_no_dry_point(self):
        p = self.p
        on_land(p, "Owenlight", pos=(30, 0, 2))
        on_land(p, TANK, pos=(45, 0, 2))
        on_land(p, "Owenblade", pos=(6, 2, 1))                          # on dry ground, but straight above it
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], a["pos"], s["to_ref"]["member"]), ("dry_member", [30.0, 0.0, 2.0], "Owenlight"))
        self.assertEqual(s["skipped"], {"dry_own": "none"})

    def test_on_dry_ground_asks_each_condition(self):
        from types import SimpleNamespace

        def ctx(state="alive", its_map=0, my_map=0, swimming=False, age=0.2, pos=(30.0, 0.0, 2.0)):
            me = {"state": "alive", "pos": [5.0, 0.0, -10.0], "map": my_map}
            return SimpleNamespace(name=HEAL, my=me, now=1000.0, memory={}, info={"source": {"ts": 1000.0}}, flags={},
                                   members={HEAL: me, TANK: {"state": state, "pos": list(pos) if pos else None,
                                                             "map": its_map}},
                                   collected={HEAL: {"swimming": False, "status_age_s": 0.2},
                                              TANK: {"swimming": swimming, "status_age_s": age}})
        self.assertTrue(breath.on_dry_ground(ctx(), TANK), "control")
        self.assertTrue(breath.on_dry_ground(ctx(my_map=None), TANK), "its own map not known: same_map")
        self.assertTrue(breath.on_dry_ground(ctx(age=3.0), TANK), "MEMBER_DRY_FRESH_S 3 s")
        for kw in ({"its_map": 1}, {"state": "dead"}, {"state": "away"}, {"swimming": True}, {"swimming": None},
                   {"age": 3.1}, {"age": None}, {"pos": None}):
            self.assertFalse(breath.on_dry_ground(ctx(**kw), TANK), kw)
        self.assertFalse(breath.on_dry_ground(ctx(), HEAL), "never itself (its own status says dry here)")

    def test_the_mains_dry_trail_when_nobody_stands_on_dry_ground(self):
        p = self.p
        for x in (40, 30):                                             # the main walked in (its own status: dry)
            on_land(p, TANK, pos=(x, 0, 1))
            under(p, HEAL, None, pos=(60, 0, 0))                       # the healer itself not on land (no own point)
            p.round()
        under(p, TANK, None, pos=(10, 0, 0))                           # the main swims now
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], a["pos"]), ("dry_main", [30.0, 0.0, 1.0]))
        self.assertEqual((s["to_ref"]["source"], s["to_ref"]["member"]), ("main_dry", TANK))
        self.assertEqual(s["skipped"], {"dry_own": "none", "dry_member": "none"})

    def test_an_earlier_mains_dry_trail_is_not_the_mains(self):
        """The tank's dry trail, then the tank dies and Owenlight (swimming) is the main: none of the tank's points."""
        p = self.p
        for x in (40, 30):
            on_land(p, TANK, pos=(x, 0, 1))
            under(p, HEAL, None, pos=(60, 0, 0))
            p.round()
        under(p, "Owenlight", None, pos=(12, 0, 0))                    # the next main, swimming
        p.party[TANK].update(alive=False, life="dead")
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], s["skipped"]["dry_main"]), ("up", "none"))

    def test_the_mains_dry_trail_is_kept_like_its_own(self):
        p = self.p
        on_land(p, TANK, pos=(40, 0, 1), age=breath.DRY_FRESH_S + 0.5)  # an old status: not recorded
        p.round()
        self.assertEqual(p.guards[HEAL].memory.get(breath.MAIN_DRY) or [], [])
        for x in (40, 38, 30):                                         # 2 yd: the same point, its time renewed
            on_land(p, TANK, pos=(x, 0, 1))
            p.round()
        got = p.guards[HEAL].memory[breath.MAIN_DRY]
        self.assertEqual([(q["pos"], q["who"], q["map"]) for q in got], [([40.0, 0.0, 1.0], TANK, 0),
                                                                          ([30.0, 0.0, 1.0], TANK, 0)])
        under(p, TANK, None, pos=(20, 0, 0))                           # swimming: nothing more
        p.round()
        self.assertEqual(len(p.guards[HEAL].memory[breath.MAIN_DRY]), 2)
        on_land(p, "Owenlight", pos=(50, 0, 1))                        # the main dies: Owenlight is the main
        p.party[TANK].update(alive=False, life="dead")
        p.round()
        self.assertEqual([q["who"] for q in p.guards[HEAL].memory[breath.MAIN_DRY]], ["Owenlight"])

    def test_a_point_out_of_reach_is_skipped(self):
        """reach_yd: its distance x 1.3 within 4.7 yd/s for the seconds left less 5."""
        self.assertEqual((round(breath.reach_yd(29.5), 1), round(breath.reach_yd(20), 1), round(breath.reach_yd(10), 1),
                          breath.reach_yd(4)), (88.6, 54.2, 18.1, 0.0))
        for left, want in ((15, "far"), (19, "dry_own")):              # 13.8 s left: 31.8 yd; 17.8 s: 46.3 yd
            p = Party(who=(HEAL,))
            self.walked_in(p, xs=(45,))                                # 40.1 yd from where it gets stuck
            a, s = self.first_way(p, left, (5, 0, -2))
            if want == "far":
                self.assertEqual((s["how"], s["skipped"]["dry_own"], a["pos"]), ("up", "far", [5.0, 0.0, 28.0]))
            else:
                self.assertEqual((s["how"], a["pos"]), ("dry_own", [45.0, 0.0, 1.0]))

    def test_up_only_when_no_dry_point_and_only_once(self):
        p = self.p
        under(p, HEAL, None, pos=(-20, 0, 0))                          # the last air, 20 yd off (in water: no dry point)
        p.round()
        a, s = self.first_way(p, 19, (0, 0, -10))
        self.assertEqual((s["how"], a["pos"]), ("up", [0.0, 0.0, 20.0]))
        self.assertEqual(s["skipped"], {"dry_own": "none", "dry_member": "none", "dry_main": "none"})
        d = self.stall(p, 17, (0, 0, -10))                             # a ceiling: up made no progress
        self.assertEqual((case(d), act(d)["pos"], lines(p, HEAL)[-1]["how"]),
                         ("surface_stalled", [-20.0, 0.0, 0.0], "air"))
        self.assertEqual(lines(p, HEAL)[-1]["skipped"]["up"], "tried")
        d = self.stall(p, 14, (0, 0, -10))                             # air does not move it either
        surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
        self.assertEqual((surf[-1]["how"], surf[-1].get("again")), ("air", True), "every point failed: again, not up")
        self.assertEqual(sum(1 for c in p.games[HEAL].acts() if c[1] == "move_to" and c[2]["z"] > 10), 1, "up once")

    def test_nothing_known_holds_and_looks_again(self):
        """No dry point, no other air, up tried: nothing is sent (no follow, no cast) and one line says so; a member
        who reaches dry ground meanwhile is the next way."""
        p = self.p
        surface_start(self, p, HEAL, 19, (0, 0, -10))
        d = self.stall(p, 17, (0, 0, -10))
        self.assertEqual((case(d), d["action"]), ("surface_stalled", None))
        none = lines(p, HEAL)[-1]
        self.assertEqual((none["breath"], none["how"], none["why"], none["to"]), ("surface", "none", "no_progress", None))
        n0 = len(p.games[HEAL].acts())
        for left in (15, 14, 13, 12):
            under(p, HEAL, left, pos=(0, 0, -10))
            d = p.round()[HEAL]
            self.assertIsNone(d["action"], left)
        self.assertEqual(p.games[HEAL].acts()[n0:], [], "nothing sent")
        self.assertEqual([r["how"] for r in lines(p, HEAL) if r["breath"] == "surface"], ["up", "none"], "one line")
        on_land(p, "Owenlight", pos=(10, 0, -6))
        found = None
        for left in (11, 10, 9, 8):
            under(p, HEAL, left, pos=(0, 0, -10))
            d = p.round()[HEAL]
            if act(d).get("do") == "move":
                found = (act(d)["pos"], lines(p, HEAL)[-1])
                break
        self.assertIsNotNone(found, "the member on dry ground is found within a window")
        self.assertEqual((found[0], found[1]["how"], found[1]["why"]), ([10.0, 0.0, -6.0], "dry_member", "found"))

    def test_a_failed_point_is_not_taken_again_the_next_one_is(self):
        p = self.p
        self.walked_in(p, xs=(40, 30, 20))
        a, _s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual(a["pos"], [20.0, 0.0, 1.0])
        d = self.stall(p, 17, (5, 0, -2))                             # no progress toward it (a wall)
        s = lines(p, HEAL)[-1]
        self.assertEqual((case(d), act(d)["pos"], s["how"], s["why"], s["progress_yd"]),
                         ("surface_stalled", [30.0, 0.0, 1.0], "dry_own", "no_progress", 0.0))
        self.assertEqual(p.guards[HEAL].memory[breath.EPISODE]["failed"], [[20.0, 0.0, 1.0]])

    def test_arriving_there_without_air_is_no_progress(self):
        p = self.p
        self.walked_in(p, xs=(30, 20))
        surface_start(self, p, HEAL, 19, (5, 0, -2))
        for x in (12, 18):
            under(p, HEAL, 17, pos=(x, 0, -2))
            p.round()
        under(p, HEAL, 16, pos=(19, 0, -2))                           # there (1.0 yd 2-D, 3 below): still no air
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [30.0, 0.0, 1.0]))

    def test_progress_toward_it_sends_the_same_point_again(self):
        """Also once it is within 8 yd of it in 2-D: the point is kept, not picked again (which would drop it)."""
        p = self.p
        self.walked_in(p, xs=(30,))
        surface_start(self, p, HEAL, 19, (5, 0, -2))
        for x in (12, 18):
            under(p, HEAL, 17, pos=(x, 0, -2))
            p.round()
        under(p, HEAL, 16, pos=(24, 0, -2))                           # 6 yd across from it now
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_on", [30.0, 0.0, 1.0]))
        self.assertEqual(events(p, HEAL)[-1], "surface", "no new line for the same way")
        self.assertEqual([r["how"] for r in lines(p, HEAL) if r["breath"] == "surface"], ["dry_own"])

    def test_a_refused_dry_point_the_next_way_at_once(self):
        p = self.p
        self.walked_in(p, xs=(30,))
        on_land(p, "Owenlight", pos=(-20, 0, 2))
        under(p, HEAL, 19, pos=(5, 0, -2))
        self.assertEqual(act(p.round()[HEAL])["do"], "stop_follow")
        p.games[HEAL].fail["move_to"] = "ERR move: not started — no route"
        under(p, HEAL, 18, pos=(5, 0, -2))
        d = p.round()[HEAL]
        self.assertEqual((case(d), d["result"]["ok"]), ("surface_first", False))
        p.games[HEAL].fail.clear()
        under(p, HEAL, 17, pos=(5, 0, -2))
        d = p.round()[HEAL]
        s = lines(p, HEAL)[-1]
        self.assertEqual((case(d), act(d)["pos"], s["how"], s["why"]), ("surface_refused", [-20.0, 0.0, 2.0],
                                                                       "dry_member", "refused"))
        self.assertEqual(s["skipped"], {"dry_own": "failed"})

    def test_dry_any_takes_a_near_point_at_another_x_y_last(self):
        """After up and air: a dry point nearer than 8 yd in 2-D but more than 3 (08:40:07: 4.5 yd across, it got out
        there); one at the same x, y (within 3 yd across) never."""
        p = self.p
        on_land(p, TANK, pos=(10, 0, 1))                               # the main's dry trail: 5 yd across
        on_land(p, "Owenblade", pos=(6, 0.5, 1))                       # on dry ground 1.1 yd across: never
        under(p, HEAL, 59, pos=(5, 0, -2))                            # under water already (no air point)
        p.round()
        under(p, TANK, None, pos=(10, 0, 0))                           # the main swims now
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], s["skipped"]), ("up", {"dry_own": "none", "dry_member": "near", "dry_main": "near"}))
        d = self.stall(p, 17, (5, 0, -2))
        s = lines(p, HEAL)[-1]
        self.assertEqual((act(d)["pos"], s["how"], s["skipped"]["air"], s["to_ref"]["source"]),
                         ([10.0, 0.0, 1.0], "dry_any", "none", "main_dry"))

    def test_dry_any_takes_the_nearest_of_two_not_the_first(self):
        """review-small4-20261210 low 8 (the reviewer's m3): two dry points under 8 yd across, its own trail newest
        first: (5, 7, 1) the newest, 7.6 yd off, (9.5, 0, 1) older and 5.4 yd off: dry_any takes the older, nearer
        one."""
        p = self.p
        self.walked_in(p, xs=(9.5,))
        self.walked_in(p, xs=(5,), y=7.0)
        under(p, HEAL, None, pos=(5, 0, -2))                          # breathed where it gets stuck: air "here"
        p.round()
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], s["skipped"]["dry_own"]), ("up", "near"))
        d = self.stall(p, 17, (5, 0, -2))
        s = lines(p, HEAL)[-1]
        self.assertEqual((act(d)["pos"], s["how"], s["skipped"]["air"], s["to_ref"]["yd"]),
                         ([9.5, 0.0, 1.0], "dry_any", "here", 5.4))

    def test_dry_any_does_not_take_a_failed_point_again(self):
        """Two members on dry ground under 8 yd across: dry_any takes the nearer (Owenblade, 5.0 yd); it makes no
        progress there: the next pick is the other (Owenlight, 6.7 yd), not the failed one again. (The Hillsbrad
        rebuild checked this until review-small4-20261210 low 4 left it no dry point within 4 yd up.)"""
        p = self.p
        on_land(p, "Owenblade", pos=(9, 0, 1))
        on_land(p, "Owenlight", pos=(5, 6, 1))
        under(p, HEAL, None, pos=(5, 0, -2))                           # breathed here: the air "here"
        p.round()
        a, s = self.first_way(p, 19, (5, 0, -2))
        self.assertEqual((s["how"], s["skipped"]["dry_member"]), ("up", "near"))
        d = self.stall(p, 17, (5, 0, -2))
        self.assertEqual((act(d)["pos"], lines(p, HEAL)[-1]["how"]), ([9.0, 0.0, 1.0], "dry_any"))
        d = self.stall(p, 14, (5, 0, -2))
        s = lines(p, HEAL)[-1]
        self.assertEqual((act(d)["pos"], s["how"], s["to_ref"]["member"], s.get("again")),
                         ([5.0, 6.0, 1.0], "dry_any", "Owenlight", None))

    def test_a_dry_point_needs_a_fresh_status(self):
        p = self.p
        on_land(p, HEAL, pos=(22, 0, 1), age=breath.DRY_FRESH_S + 0.5)
        p.round()
        self.assertEqual(p.guards[HEAL].memory.get(breath.DRY) or [], [])
        on_land(p, HEAL, pos=(22, 0, 1))
        p.round()
        self.assertEqual([q["pos"] for q in p.guards[HEAL].memory[breath.DRY]], [[22.0, 0.0, 1.0]])

    def test_a_main_aboard_a_ship_is_no_shore(self):
        """review-small3-followup3-20261210 item 4 (Supervisor msg_314d55adc34e: a ship's deck, docked or sailing, is no
        dry land): a main on a deck (alive, this map, swimming false by a fresh status of its own) whose transport flag
        is on, by the indicators or by its own status, is not taken; the same main with the flag off or unknown is
        (control). small-3's shore_main took the main's place; after the merge with small-4 (its dry ways replaced
        shore_main) that place is dry_member's (on_dry_ground). Through module 2 such a main is away, so the function
        itself is asked."""
        from types import SimpleNamespace

        def ctx(ind=None, col=None):
            me, main = {"state": "alive", "pos": [5.0, 0.0, -10.0], "map": 0}, [30.0, 0.0, 2.0]
            return SimpleNamespace(name=HEAL, my=me, main={"name": TANK, "pos": main}, now=1000.0, memory={},
                                   members={HEAL: me, TANK: {"state": "alive", "pos": main, "map": 0, "transport": ind}},
                                   collected={HEAL: {}, TANK: {"swimming": False, "status_age_s": 0.2, "transport": col}},
                                   info={"source": {"ts": 1000.0}}, flags={})
        for ind, col in ((None, None), (False, False), (False, None), (None, False)):
            c = ctx(ind, col)
            self.assertTrue(breath.on_dry_ground(c, TANK), ("control", ind, col))
            self.assertEqual([p for p, _r in breath.dry_member(c, c.my["pos"])], [[30.0, 0.0, 2.0]], ("control", ind, col))
        for ind, col in ((True, None), (None, True), (True, True), (True, False), (False, True)):   # docked / sailing:
            c = ctx(ind, col)                                                                       # the same flag
            self.assertFalse(breath.on_dry_ground(c, TANK), (ind, col))
            self.assertEqual(breath.dry_member(c, c.my["pos"]), [], (ind, col))

    def test_own_dry_points_only_on_their_known_map_and_for_10_minutes(self):
        """Review items 8 and 9: a dry point of another map, one taken while the map was not known, one older than
        DRY_FORGET_S (10 minutes): none is used (up); a fresh one on this map is, also 9 minutes old (control)."""
        for case_, want in (("control", [22.0, 0.0, 1.0]), ("other_map", [5.0, 0.0, 28.0]),
                            ("map_unknown", [5.0, 0.0, 28.0]), ("forgotten", [5.0, 0.0, 28.0]),
                            ("9_minutes", [22.0, 0.0, 1.0])):
            p = Party(who=(HEAL,))
            on_land(p, HEAL, pos=(22, 0, 1))
            if case_ == "other_map":
                p.party[HEAL]["map"] = 1
            if case_ == "map_unknown":
                p.party[HEAL]["map"] = None
            p.round()
            if case_ == "map_unknown":
                self.assertEqual(p.guards[HEAL].memory.get(breath.DRY) or [], [], "not recorded")
            if case_ == "forgotten":
                p.now[0] += 601.0                                      # 10 min and 1 s (not the constant: a
            if case_ == "9_minutes":                                   # mutation of it would move the clock too)
                p.now[0] += 540.0
            a, _s = self.first_way(p, 19, (5, 0, -2))
            self.assertEqual(a["pos"], want, case_)

    def test_the_ways_and_their_order(self):
        self.assertEqual(breath.WAYS, ("dry_own", "dry_member", "dry_main", "up", "air", "dry_any", "air_far"))
        self.assertEqual((breath.MIN_AWAY_YD, breath.UP_TRIES), (8.0, 1))

    def test_a_longer_bar_starts_over_and_up_may_be_tried_again(self):
        """A potion takes it back to stage 1 (the surfacing ends); the next stage 3 is a new start: its one up again."""
        p = self.p
        self.assertEqual(surface_start(self, p, HEAL, 19, (0, 0, -10))["pos"], [0.0, 0.0, 20.0])
        under(p, HEAL, 170, max_s=180, pos=(0, 0, -10))
        self.assertIsNone(case(p.round()[HEAL]))
        a = surface_start(self, p, HEAL, 15, (0, 0, -10))
        self.assertEqual((a["pos"], lines(p, HEAL)[-1]["how"]), ([0.0, 0.0, 20.0], "up"))

    def test_own_before_member_before_main(self):
        p = self.p
        for x in (45, 40):
            on_land(p, TANK, pos=(x, 0, 1))
            p.round()
        self.walked_in(p, xs=(35,))
        on_land(p, "Owenlight", pos=(20, 0, 2))
        under(p, TANK, None, pos=(10, 0, 0))
        for drop, want in ((None, "dry_own"), (breath.DRY, "dry_member"), ("light", "dry_main")):
            g = p.guards[HEAL]
            if drop == breath.DRY:
                g.memory[breath.DRY] = []
            if drop == "light":
                p.party["Owenlight"]["swimming"] = True
            g.memory[breath.EPISODE] = None
            a, s = self.first_way(p, 19, (5, 0, -2))
            self.assertEqual(s["how"], want, drop)
            under(p, HEAL, None, pos=(5, 0, -2))                      # it breathes: the episode ends
            p.round()


class FollowWhileStuck(unittest.TestCase):
    """W3, the follow half: shared.b_follow sends no follow (and no walk to the main) while stuck under water."""

    def test_no_follow_while_stuck(self):
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(-780.0, -280.0, 20.0), auras=buffed(TANK))   # 12-09 12:09:48: the main 8 yd off, above
        sent = []
        for left in range(60, 36, -1):
            under(p, HEAL, left, pos=SPOT)
            d = p.round()[HEAL]
            if act(d).get("do") == "follow":
                sent.append((left, act(d)["why"]))
        self.assertTrue(sent and all(lf > 50 for lf, _ in sent), sent)
        self.assertEqual(sent[-1][1], "Owentank 8 yd, not moving 3 s", "as live, until it is stuck")

    def test_the_follow_goes_on_when_it_moves_or_breathes(self):
        for moving, bar, state in ((True, 40, "draining"), (False, None, None), (False, 30, "recovering")):
            p = Party(who=(HEAL,))
            p.set(HEAL, auras=buffed(HEAL))
            p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
            n = 0
            for k in range(20):
                under(p, HEAL, bar, state=state, pos=(2 * k if moving else 0, 0, -3))
                n += act(p.round()[HEAL]).get("do") == "follow"
            self.assertGreaterEqual(n, 6, (moving, bar, state))

    def test_b_follow_itself(self):
        """The rule alone: stuck -> HOLD in the round a re-send was due (every 3 s beyond 10 yd)."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
        sent = []
        for left in range(60, 48, -1):
            under(p, HEAL, left, pos=(0, 0, -3))
            sent.append(act(p.round()[HEAL]).get("do") == "follow")
        self.assertEqual(sent, [True, False, False] * 4, "every 3 s until it is stuck")
        under(p, HEAL, 48, pos=(0, 0, -3))
        d = p.round()[HEAL]
        self.assertEqual((d["by"], d["action"]), ("Owenheal/B_out_of_combat/follow_main", None))


class FollowUnderDryMain(unittest.TestCase):
    """wow commander 2026-12-13 msg_5fc309f1d59c (2): the healer / the mage out of a fight, swimming with the bar
    draining, the main out of the water (its own fresh status) and at least 5 yd higher: shared.b_follow sends no
    follow; it walks to a real dry point (breath.dry_point: one A_breath's dry ways would swim to), none: nothing (no
    follow; a follow still on is stopped once), and A_breath surfaces it as usual."""

    PIER = (-3895.6, -596.1, 5.5)   # 17:08 Menethil: the main on the pier, Owenheal 17 yd below it in the water

    def party(self, who=HEAL, main=PIER, light=(-3896.0, -596.4, 5.6)):
        p = Party(who=(who,))
        p.set(who, auras=buffed(who))
        on_land(p, TANK, pos=main)
        p.set(TANK, auras=buffed(TANK))
        if light:
            on_land(p, "Owenlight", pos=light)
        return p

    def test_menethil_17_08_no_follow_under_the_pier(self):
        """The 17:08:00-17:08:39 case: a follow every 3 s from 40 yd down to 16 yd (14 follows) held him 11 yd under
        the pier until the warning. Now: no follow at all; the only dry points are the members on the pier 17 yd up
        (above dry_member's 8 yd cap), so it does nothing itself and A_breath surfaces it at the warning."""
        for who in (HEAL, FROST):
            p = self.party(who)
            dos, first = [], None
            for k, left in enumerate(range(60, 17, -1)):
                under(p, who, left, pos=(-3916.8 + k * 0.6, -581.6 - k * 0.4, -11.5))   # it drifts: not stuck
                on_land(p, TANK)
                on_land(p, "Owenlight")
                d = p.round()[who]
                dos.append(act(d).get("do"))
                if first is None and case(d):
                    first = (left, case(d))
            self.assertNotIn("follow", dos, who)
            self.assertEqual((first, dos[-3:-1]), ((20, "unfollow"), ["stop_follow", "move"]), who)   # A_breath as usual
            hi = [r for r in lines(p, who) if r["breath"] == "no_follow_high"]
            self.assertEqual(len(hi), 1, (who, hi))
            self.assertEqual((hi[0]["main"], hi[0]["up_yd"], hi[0]["to"], hi[0]["skipped"]["dry_member"]),
                             (TANK, 17.0, None, "high"), who)

    def test_a_real_dry_point_is_walked_to_not_the_main(self):
        """A member on the bank 20 yd across and 1.5 yd up: the step goes there (a move, no follow), one line."""
        p = self.party(light=(20.0, 0.0, -4.5))
        moves = []
        for left in range(58, 50, -1):
            under(p, HEAL, left, pos=(0.0, 0.0, -6.0 + (58 - left) * 0.01))
            on_land(p, TANK, pos=(2.0, 0.0, 6.0))
            on_land(p, "Owenlight")
            d = p.round()[HEAL]
            self.assertNotEqual(act(d).get("do"), "follow", left)
            if act(d).get("do") == "move":
                moves.append((act(d)["pos"], act(d)["why"]))
        self.assertTrue(moves and all(m == [20.0, 0.0, -4.5] for m, _ in moves), moves)
        self.assertEqual(moves[0][1], "under water, Owentank 12 yd above on dry ground: no follow, onto dry ground (member)")
        hi = [r for r in lines(p, HEAL) if r["breath"] == "no_follow_high"]
        self.assertEqual([(r["to"], r["source"], r["member"], r["way"]) for r in hi],
                         [([20.0, 0.0, -4.5], "member", "Owenlight", "dry_member")])

    def test_a_follow_on_is_stopped_once(self):
        p = self.party(main=(10.0, 0.0, -3.0), light=None)
        under(p, HEAL, 59, pos=(0.0, 0.0, -6.0))                  # the main 3 yd up: follows as before
        d = p.round()[HEAL]
        self.assertEqual(act(d).get("do"), "follow")
        got = []
        for k, left in enumerate(range(58, 52, -1)):
            under(p, HEAL, left, pos=(0.0, 0.0, -6.0 - 0.5 * k))
            on_land(p, TANK, pos=(10.0, 0.0, 6.0))                # now 12+ yd up: no dry point (8 yd cap)
            got.append(act(p.round()[HEAL]).get("do"))
        self.assertEqual(got[0], "stop_follow")
        self.assertNotIn("follow", got)
        self.assertEqual(got.count("stop_follow"), 1, got)

    def test_as_before_when_the_main_is_not_5_yd_up_or_its_status_is_not_fresh_or_it_swims(self):
        for main_z, age, swims in ((-2.0, 0.2, False), (6.0, 11.0, False), (6.0, 0.2, True)):
            p = self.party(main=(30.0, 0.0, main_z), light=None)
            n = 0
            for left in range(58, 46, -1):
                under(p, HEAL, left, pos=(-(58 - left) * 1.0, 0.0, -6.0))    # it moves: not stuck
                if swims:
                    under(p, TANK, None, pos=(30.0, 0.0, main_z))
                else:
                    on_land(p, TANK, pos=(30.0, 0.0, main_z), age=age)
                n += act(p.round()[HEAL]).get("do") == "follow"
            if swims:   # msg_8adaa2e2ed43: the main at the surface: no follow at all (MainAtTheSurface)
                self.assertEqual(n, 0)
            else:
                self.assertGreaterEqual(n, 3, (main_z, age, swims))
            self.assertFalse([r for r in lines(p, HEAL) if r["breath"] == "no_follow_high"], (main_z, age, swims))


class MainAtTheSurface(unittest.TestCase):
    """wow commander msg_8adaa2e2ed43 (2026-12-14 05:34 Arathi west coast: Owenfrost's server follows every 3 s on
    Owentank swimming at the surface took him along the sea floor to z -28): while the main's own fresh status says it
    swims and breathes, the healer's / the mage's b_follow sends no server follow; a move_to the main's x, y at its z
    (the surface) instead, and under water first a move_to its own x, y up to the surface."""

    def party(self, who=HEAL):
        p = Party(who=(who,))
        p.set(who, auras=buffed(who))
        p.set(TANK, auras=buffed(TANK))
        return p

    def test_arathi_05_34_at_the_surface_it_swims_after_the_main_no_follow(self):
        for who in (HEAL, FROST):
            p = self.party(who)
            n0 = len(p.games[who].acts())
            got = []
            for k in range(12):
                under(p, who, None, pos=(-2400.0 + 3 * k, -1770.0 - 2 * k, -2.0))
                under(p, TANK, None, pos=(-2370.0 + 3 * k, -1792.0 - 2 * k, -1.9))
                d = p.round()[who]
                if act(d).get("do") == "move":
                    got.append(act(d))
            self.assertNotIn("follow", tools(p, who, n0), who)
            self.assertTrue(got, who)
            # the first round: one stop_follow (review-surface2 5: also with no follow in memory), the move next
            self.assertEqual(got[0]["pos"], [-2367.0, -1794.0, -1.9], who)
            self.assertEqual(tools(p, who, n0)[0], "stop_follow", who)
            self.assertEqual(got[0]["why"], "Owentank swims at the surface 37 yd: to it at the surface (no follow)")

    def test_under_water_it_goes_up_where_it_is_first(self):
        p = self.party(FROST)
        for left in (56, 55):                                         # one stop_follow first (review-surface2 5)
            under(p, FROST, left, pos=(-2366.0, -1797.0, -21.3))
            under(p, TANK, None, pos=(-2365.0, -1795.0, -1.9))
            d = p.round()[FROST]
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", [-2366.0, -1797.0, 0.1]))
        self.assertEqual(act(d)["why"], "under water, Owentank swims at the surface: up first (no follow)")

    def test_below_the_surface_before_its_bar_shows(self):
        p = self.party(HEAL)
        for _ in range(2):                                               # one stop_follow first
            under(p, HEAL, None, pos=(0.0, 0.0, -6.0))                   # swimming, 4.1 yd under the main's z
            under(p, TANK, None, pos=(10.0, 0.0, -1.9))
            a = act(p.round()[HEAL])
        self.assertEqual(a.get("pos"), [0.0, 0.0, 0.1])

    def test_the_z_test_only_near_the_main_and_with_a_fresh_status(self):
        """review-surface 2: 2 yd lower 40 yd off (a river stepping down) or its own status stale: not "under", it
        swims to the main."""
        for heal_at, age in (((0.0, 0.0, -6.0), 0.2), ((30.0, 0.0, -6.0), 11.0)):
            p = self.party(HEAL)
            for _ in range(2):                                           # one stop_follow first
                under(p, HEAL, None, pos=heal_at, age=age)
                under(p, TANK, None, pos=(40.0, 0.0, -1.9))
                a = act(p.round()[HEAL])
            self.assertEqual(a.get("pos"), [40.0, 0.0, -1.9], (heal_at, age))

    def test_near_the_main_a_follow_on_is_stopped_then_it_holds(self):
        p = self.party(HEAL)
        on_land(p, HEAL, pos=(0.0, 0.0, 1.0))
        on_land(p, TANK, pos=(20.0, 0.0, 1.0))
        self.assertEqual(act(p.round()[HEAL]).get("do"), "follow")      # on land: as before
        got = []
        for k in range(4):
            under(p, HEAL, None, pos=(17.0, 0.0, -1.9))
            under(p, TANK, None, pos=(20.0, 0.0, -1.9))
            got.append(act(p.round()[HEAL]).get("do"))
        self.assertEqual(got, ["stop_follow", None, None, None])

    def test_a_follow_on_is_stopped_before_the_first_move(self):
        """msg_49e5979142f6 (1): a follow still on drags it to the bottom even after a move_to: stop_follow first."""
        p = self.party(FROST)
        on_land(p, FROST, pos=(0.0, 0.0, 1.0))
        on_land(p, TANK, pos=(20.0, 0.0, 1.0))
        self.assertEqual(act(p.round()[FROST]).get("do"), "follow")
        got = []
        for k in range(3):
            under(p, FROST, 52, pos=(0.0, 0.0, -14.9))
            under(p, TANK, None, pos=(40.0, 0.0, -1.9))
            got.append(act(p.round()[FROST]))
        self.assertEqual([g.get("do") for g in got][:2], ["stop_follow", "move"])
        self.assertEqual(got[1]["pos"], [0.0, 0.0, 0.1], "then up where it is")

    def test_a_rise_that_does_not_move_it_then_to_the_main(self):
        """review-surface 3: the rise stuck (under a pier / a hull: it stays where it is) -> a move to the main at the
        surface (it has air there), before A_breath's stuck surfacing at 10 s."""
        p = self.party(FROST)
        got = []
        for k in range(9):
            under(p, FROST, 58 - k, pos=(0.0, 0.0, -10.0))
            under(p, TANK, None, pos=(12.0, 0.0, -1.9))
            got.append(act(p.round()[FROST]))
        poss = [a.get("pos") for a in got if a.get("do") == "move"]
        self.assertEqual(poss[0], [0.0, 0.0, 0.1])
        self.assertIn([12.0, 0.0, -1.9], poss, got)
        self.assertNotIn("follow", [a.get("do") for a in got])

    def test_arathi_05_59_the_main_s_bar_drains_12_s_at_the_surface_no_follow(self):
        """review-surface2 1 / live 05:59:01-05:59:13: Owentank breathed at z -1.9, then his bar drained 12 s at the
        same z (A_breath's stuck surfacing at 05:59:11); Owenfrost's guard sent five server follows (34-14 yd) that
        took him to z -24. Now: still "at the surface" (the kept z) while within 2 yd of it, SURFACE_KEEP_S."""
        p = self.party(FROST)
        n0 = len(p.games[FROST].acts())
        under(p, FROST, None, pos=(-2226.7, -1856.9, -2.0))
        under(p, TANK, None, pos=(-2258.5, -1848.1, -1.9))           # it breathes at the surface
        p.round()
        for k in range(12):
            under(p, FROST, None, pos=(-2226.7 - k, -1856.9, -2.0))
            under(p, TANK, 59 - k, pos=(-2258.5, -1848.1, -1.9))     # draining at the same z
            p.round()
        self.assertNotIn("follow", tools(p, FROST, n0))
        self.assertIn("move_to", tools(p, FROST, n0))

    def test_a_main_that_really_dives_is_no_longer_at_the_surface(self):
        p = self.party(FROST)
        under(p, FROST, None, pos=(0.0, 0.0, -2.0))
        under(p, TANK, None, pos=(30.0, 0.0, -1.9))
        p.round()
        under(p, FROST, None, pos=(0.0, 0.0, -2.0))
        under(p, TANK, 58, pos=(30.0, 0.0, -6.0))                    # 4.1 yd below its last breath
        d = p.round()[FROST]
        self.assertNotIn("swims at the surface", act(d).get("why") or "")

    def test_deep_with_swimming_false_still_goes_up_first(self):
        """Live 05:59:16: Owenfrost at z -16.3 read swimming false, no bar: the move to the main went along the bottom
        to z -23. The z test no longer asks for swimming."""
        p = self.party(FROST)
        for _ in range(2):                                           # one stop_follow first
            under(p, FROST, None, pos=(-2258.0, -1844.4, -16.3), swimming=False)
            under(p, TANK, None, pos=(-2246.9, -1840.8, -1.9))
            a = act(p.round()[FROST])
        self.assertEqual(a.get("pos"), [-2258.0, -1844.4, 0.1])

    def test_after_a_no_main_stop_it_waits_for_the_main_to_stay(self):
        """review-surface2 6: memory follow_lost (a "no main" stop): the surface branch also waits for main_steady."""
        p = self.party(HEAL)
        under(p, HEAL, None, pos=(0.0, 0.0, -2.0))
        under(p, TANK, None, pos=(30.0, 0.0, -1.9))
        p.round()
        p.guards[HEAL].memory["follow_lost"] = p.now[0]
        under(p, HEAL, None, pos=(0.0, 0.0, -2.0))
        under(p, TANK, None, pos=(30.0, 0.0, -1.9))
        d = p.round()[HEAL]
        self.assertIsNone(d["action"])

    def test_an_accepted_unstuck_forgets_the_shallow_air_point(self):
        """review-surface2 3: a new place after an unstuck: no "up" first again from the old air point."""
        from types import SimpleNamespace
        ep = {"surfacing": "shallow", "shallow": {"air_yd": 1.0, "air_dz": 0.5, "air_age_s": 3.0}, "up_n": 1,
              "up": {"how": "dry_own"}, "stalls": 2, "failed": [1]}
        c = SimpleNamespace(name=HEAL, now=1000.0, flags={}, memory={breath.EPISODE: ep}, my={"pos": [0, 0, 0]})
        self.assertTrue(breath.up_first(ep))
        breath.learn_unstuck(c, {"do": "unstuck"}, {"ok": True, "reply": "ok"})
        self.assertNotIn("shallow", c.memory[breath.EPISODE])
        # msg_268465a7c85b: the pick after the unstuck takes the ways in the usual order (the dry ways first)
        self.assertFalse(breath.up_first(c.memory[breath.EPISODE]))
        self.assertEqual(c.memory[breath.EPISODE]["up_n"], 0)

    def test_the_kept_breath_runs_out_after_30_s(self):
        """msg_268465a7c85b: the main breathed at the surface, then drains at the same z: at the surface until
        SURFACE_KEEP_S after that breath, then not (the main in the water, not known at the surface: it waits)."""
        p = self.party(FROST)
        under(p, FROST, None, pos=(0.0, 0.0, -2.0))
        under(p, TANK, None, pos=(30.0, 0.0, -1.9))
        p.round()
        t0 = p.now[0]
        seen = {}
        for k in range(36):
            under(p, FROST, None, pos=(0.0, 0.0, -2.0))
            under(p, TANK, 59, pos=(30.0, 0.0, -1.9))
            d = p.round()[FROST]
            seen[round(p.now[0] - t0)] = act(d)
        self.assertGreater(max(seen), breath.SURFACE_KEEP_S + 2, "the rounds run past the keep")
        why = {k: (a.get("why") or "") for k, a in seen.items()}
        self.assertTrue(any("swims at the surface" in w for k, w in why.items() if k <= breath.SURFACE_KEEP_S - 2), why)
        self.assertFalse([w for k, w in why.items() if k > breath.SURFACE_KEEP_S + 1 and "swims at the surface" in w],
                         why)
        self.assertNotIn("follow", [a.get("do") for a in seen.values()])

    def test_on_dry_ground_toward_a_main_at_the_surface_a_move_not_a_follow(self):
        p = self.party(HEAL)
        n0 = len(p.games[HEAL].acts())
        for k in range(5):
            on_land(p, HEAL, pos=(0.0, 0.0, 1.0))
            under(p, TANK, None, pos=(30.0, 0.0, -1.9))
            p.round()
        self.assertNotIn("follow", tools(p, HEAL, n0))
        self.assertIn("move_to", tools(p, HEAL, n0))

    def test_a_main_under_water_no_follow_a_stale_status_as_before(self):
        """review-surface3 1: the main in the water and not known at the surface (its bar drains, no breath kept): no
        server follow, it waits. Its status stale (main_wet unknown): the follow as before."""
        for bar, age, follows in ((50, 0.2, False), (None, 11.0, True)):
            p = self.party(HEAL)
            n = 0
            for k in range(6):
                on_land(p, HEAL, pos=(-k * 1.0, 0.0, 1.0))
                under(p, TANK, bar, pos=(30.0, 0.0, -1.9), age=age)
                d = p.round()[HEAL]
                n += act(d).get("do") == "follow"
                self.assertNotIn("swims at the surface", act(d).get("why") or "", (bar, age))
            self.assertEqual(n >= 1, follows, (bar, age))

    def test_arathi_05_59_first_read_in_the_water_already_draining(self):
        """review-surface3 1, the live order: Owentank on dry ground (z 0.6), his first read in the water already
        draining at z -1.9 (no breath to keep): Owenfrost sends no server follow (live: four in 12 s)."""
        p = self.party(FROST)
        on_land(p, TANK, pos=(-2247.0, -1841.0, 0.6))
        under(p, FROST, None, pos=(-2226.7, -1856.9, -2.0))
        p.round()
        n0 = len(p.games[FROST].acts())
        for k in range(12):
            under(p, FROST, None, pos=(-2226.7, -1856.9, -2.0))
            under(p, TANK, 59 - k, pos=(-2258.5, -1848.1, -1.9))
            p.round()
        self.assertNotIn("follow", tools(p, FROST, n0))

    def test_the_kept_breath_only_for_the_same_water(self):
        """review-surface3 2: a kept breath 80 yd off, or a main now 3 yd above the kept z: not at the surface."""
        for later in ((110.0, 0.0, -1.9), (30.0, 0.0, 1.2)):
            p = self.party(FROST)
            under(p, FROST, None, pos=(0.0, 0.0, -2.0))
            under(p, TANK, None, pos=(30.0, 0.0, -1.9))
            p.round()
            under(p, FROST, None, pos=(0.0, 0.0, -2.0))
            under(p, TANK, 58, pos=later)
            d = p.round()[FROST]
            self.assertNotIn("swims at the surface", act(d).get("why") or "", later)

    def test_dry_ground_2_to_5_yd_below_a_swimming_main_is_not_under(self):
        """review-surface3 3: on dry ground 3 yd below the main within 15 yd: no rise (before: walked into it)."""
        p = self.party(HEAL)
        for _ in range(3):
            on_land(p, HEAL, pos=(0.0, 0.0, -5.0))
            under(p, TANK, None, pos=(10.0, 0.0, -1.9))
            a = act(p.round()[HEAL])
            self.assertNotIn("up first", a.get("why") or "")



class FollowAfterSurfacing(unittest.TestCase):
    """Review-breath-w1-w5-20261209 item 2: after a surfacing (A_breath took over: its stop_follow went out) no server
    follow until its own status says it is out of the water with the bar gone or full (breath.surfaced_lately);
    meanwhile b_follow walks to where the main stands (a real point) when it is more than FOLLOW_MAX_YD away, not while
    the main's own bar drains."""

    def surfaced(self):
        """12-09: stuck at SPOT under the main (MAIN_LIVE), surfacing early (stage 2), up works: it breathes at the
        surface, still swimming. -> the party, the call count before the ok round."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=MAIN_LIVE, auras=buffed(TANK))
        on_land(p, TANK)
        for left in range(60, 28, -1):
            under(p, HEAL, left, pos=SPOT)
            p.round()
        self.assertEqual(events(p, HEAL)[-2:], ["unfollow", "surface"], "surfacing began (early: stuck)")
        for z in (14.0, 15.5):
            under(p, HEAL, 28, pos=(SPOT[0], SPOT[1], z))
            p.round()
        n0 = len(p.games[HEAL].acts())
        under(p, HEAL, 29, state="recovering", pos=(SPOT[0], SPOT[1], 16.5))   # at the surface, swimming
        p.round()
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["follow_wait"], ok["early"]), ("ok", True, True))
        return p, n0

    def test_today_no_follow_at_once_and_not_led_back(self):
        p, n0 = self.surfaced()
        for k in range(6):                                             # the main 4.3 yd off: nothing to do
            under(p, HEAL, 30 + 5 * k, state="recovering", pos=(SPOT[0], SPOT[1], 16.5))
            d = p.round()[HEAL]
            self.assertEqual(act(d).get("do"), None, k)
        self.assertNotIn("follow", tools(p, HEAL, n0), "2ffe527..3f4d9e6: the follow in the ok round")
        on_land(p, TANK, pos=(-780.0, -300.0, 20.0))                   # the walk goes on: 20 yd now
        under(p, HEAL, 60, state="recovering", pos=(SPOT[0], SPOT[1], 16.5))
        d = p.round()[HEAL]
        self.assertEqual((act(d)["do"], act(d)["pos"]), ("move", [-780.0, -300.0, 20.0]),
                         "to where the main stands, not a follow that leads back under it")
        self.assertIn("just surfaced", act(d)["why"])
        self.assertNotIn("follow", tools(p, HEAL, n0))
        n1 = len(p.games[HEAL].acts())
        on_land(p, HEAL, pos=(-779.0, -296.0, 19.0))                   # out of the water, the bar gone
        p.round()
        dry = next(r for r in lines(p, HEAL) if r["breath"] == "dry")
        self.assertEqual(dry["walks"], 1)
        self.assertIsNone(breath.surfaced_lately(p.guards[HEAL]))
        for _ in range(3):
            on_land(p, HEAL, pos=(-779.0, -296.0, 19.0))
            p.round()
        self.assertIn("follow", tools(p, HEAL, n1), "the follow is back")

    def test_a_full_bar_out_of_the_water_ends_the_wait_too(self):
        p, _n0 = self.surfaced()
        under(p, HEAL, 50, state="recovering", pos=(SPOT[0], SPOT[1], 17.0), swimming=False)
        p.round()
        self.assertIsNotNone(breath.surfaced_lately(p.guards[HEAL]), "out of the water, the bar not full yet")
        under(p, HEAL, 60, state="recovering", pos=(SPOT[0], SPOT[1], 17.0), swimming=False)
        p.round()
        self.assertEqual(lines(p, HEAL)[-1]["breath"], "dry")
        self.assertIsNone(breath.surfaced_lately(p.guards[HEAL]))

    def test_no_walk_to_a_main_without_air(self):
        p, n0 = self.surfaced()
        under(p, TANK, 40, pos=(-780.0, -300.0, 10.0))                 # the main 20 yd off, its bar draining
        for k in range(4):
            under(p, HEAL, 35 + k, state="recovering", pos=(SPOT[0], SPOT[1], 16.5))
            d = p.round()[HEAL]
            self.assertEqual((d["by"], d["action"]), ("Owenheal/B_out_of_combat/follow_main", None), k)
        on_land(p, TANK, pos=(-780.0, -300.0, 20.0))                   # it breathes again
        under(p, HEAL, 40, state="recovering", pos=(SPOT[0], SPOT[1], 16.5))
        self.assertEqual(act(p.round()[HEAL]).get("do"), "move")

    def test_no_wait_without_a_surfacing(self):
        """Stage 1 only (A_breath never took over) or out of the water when it breathes again: the follow as usual."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
        for k in range(5):
            under(p, HEAL, 55 - k, pos=(2 * k, 0, -3))
            p.round()
        under(p, HEAL, 50, state="recovering", pos=(10, 0, 0))
        p.round()
        self.assertFalse(lines(p, HEAL)[-1]["follow_wait"])
        self.assertIsNone(breath.surfaced_lately(p.guards[HEAL]))
        n0 = len(p.games[HEAL].acts())
        for _ in range(4):
            under(p, HEAL, 55, state="recovering", pos=(10, 0, 0))
            p.round()
        self.assertIn("follow", tools(p, HEAL, n0))


class ShoreWait(unittest.TestCase):
    """Small-4 B (Supervisor msg_5486c43a8f97, 2026-12-10 08:40:49): just surfaced, it does not follow or walk back into
    the water while the main is in it (breath.main_wet: its own status says it swims or its bar drains): still swimming
    it walks onto dry ground (breath.ashore_point), on dry ground it waits; once the main is out it follows as usual."""

    def surfaced(self, main=(10.0, 0.0, 0.0), dry=((30.0, 0.0, 2.0), (12.0, 0.0, 1.0))):
        """It walked in over `dry` (its own dry points), got stuck at (5, 0, -10), surfaced (stage 2, stuck) and breathes
        at the surface at (8, 0, 0), still swimming; the main swims and breathes at `main`. -> the party, the call count
        before the round it breathes again, that round's decision (the tree decides as usual in it: b_follow)."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, auras=buffed(TANK))
        for pt in dry:
            on_land(p, HEAL, pos=pt)
            under(p, TANK, None, pos=main)
            p.round()
        for left in range(60, 28, -1):
            under(p, HEAL, left, pos=(5, 0, -10))
            under(p, TANK, None, pos=main)
            p.round()
        self.assertIn("unfollow", events(p, HEAL))
        n0 = len(p.games[HEAL].acts())
        under(p, HEAL, 29, state="recovering", pos=(8, 0, 0))          # at the surface, swimming
        under(p, TANK, None, pos=main)
        d = p.round()[HEAL]
        ok = next(r for r in lines(p, HEAL) if r["breath"] == "ok")
        self.assertEqual((ok["follow_wait"], ok["main_wet"]), (True, True))
        return p, n0, d

    def test_the_main_swims_no_walk_to_it_onto_dry_ground_instead(self):
        p, n0, d = self.surfaced(main=(-2.0, 0.0, 0.0))                # the main 10 yd off, in the water
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", [12.0, 0.0, 1.0]),
                         "onto its nearest own dry point (A_breath's way out went to (30, 0, 2))")
        self.assertIn("onto dry ground", act(d)["why"])
        a = lines(p, HEAL)[-1]
        self.assertEqual((a["breath"], a["to"], a["source"], a["yd"], a["main"]),
                         ("ashore", [12.0, 0.0, 1.0], "own_dry", 4.1, TANK))
        for k in range(2):                                             # walking there: not sent again within 3 s
            under(p, HEAL, 40 + k, state="recovering", pos=(8, 1.0 + 1.1 * k, 0))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            self.assertIsNone(p.round()[HEAL]["action"], k)
        under(p, HEAL, 42, state="recovering", pos=(8, 3.3, 0))
        under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
        self.assertEqual(act(p.round()[HEAL]).get("pos"), [12.0, 0.0, 1.0], "3 s on: the same step again")
        self.assertNotIn("follow", tools(p, HEAL, n0))
        self.assertFalse([c for c in p.games[HEAL].acts()[n0:] if c[1] == "move_to" and c[2]["x"] < 8], "not toward it")
        self.assertEqual([r["breath"] for r in lines(p, HEAL)].count("ashore"), 1, "one line a point")

    def test_main_8d24529_walked_to_the_main_in_the_water(self):
        """Control: the same rounds with the main on land at the same place: the walk to the main as before."""
        p, n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        under(p, HEAL, 40, state="recovering", pos=(8, 0, 0))
        on_land(p, TANK, pos=(-2.0, 0.0, 0.0))
        d = p.round()[HEAL]
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", [-2.0, 0.0, 0.0]))
        self.assertIn("just surfaced: walk to Owentank", act(d)["why"])

    def test_no_dry_point_known_it_holds(self):
        """Its only dry point 1 yd off: small-4 B holds it there, also with the main at the surface (review-surface 1:
        the surface branch only in open water, else it swam to the main and back, ping-pong)."""
        p, n0, d = self.surfaced(main=(-2.0, 0.0, 0.0), dry=((9.0, 1.0, 1.0),))   # its only dry point 1 yd off
        self.assertEqual((d["by"], d["action"]), ("Owenheal/B_out_of_combat/follow_main", None))
        for k in range(4):
            under(p, HEAL, 40 + k, state="recovering", pos=(8, 0, 0))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            d = p.round()[HEAL]
            self.assertEqual((d["by"], d["action"]), ("Owenheal/B_out_of_combat/follow_main", None), k)
        self.assertEqual(tools(p, HEAL, n0), [])

    def test_open_water_it_swims_to_the_main_at_the_surface(self):
        """msg_8adaa2e2ed43: floating with no dry point within SHORE_MAX_YD and the main at the surface: moves to the
        main at its z, every target the main's spot, never a server follow."""
        p, n0, d = self.surfaced(main=(-2.0, 0.0, 0.0), dry=())
        moves = [act(d)] if act(d).get("do") == "move" else []
        for k in range(6):
            under(p, HEAL, 40 + k, state="recovering", pos=(8 - k, 0, 0))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            a = act(p.round()[HEAL])
            if a.get("do") == "move":
                moves.append(a)
        self.assertTrue(moves)
        self.assertTrue(all(m["pos"] == [-2.0, 0.0, 0.0] and "swims at the surface" in m["why"] for m in moves), moves)
        self.assertNotIn("follow", tools(p, HEAL, n0))

    def test_a_member_on_dry_ground_when_it_has_no_dry_point_of_its_own(self):
        p, n0, d = self.surfaced(main=(-2.0, 0.0, 0.0), dry=())
        self.assertEqual(act(d).get("pos"), [-2.0, 0.0, 0.0], "nothing known to step onto: to the main at the surface "
                                                               "(msg_8adaa2e2ed43)")
        on_land(p, "Owenlight", pos=(25.0, 5.0, 3.0))
        under(p, HEAL, 40, state="recovering", pos=(8, 0, 0))
        under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
        d = p.round()[HEAL]
        self.assertEqual(act(d).get("pos"), [25.0, 5.0, 3.0])
        self.assertEqual((lines(p, HEAL)[-1]["source"], lines(p, HEAL)[-1]["member"]), ("member", "Owenlight"))

    def test_on_dry_ground_it_waits_until_the_main_is_out_then_follows(self):
        p, n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        on_land(p, HEAL, pos=(20.0, 0.0, 2.0))                         # ashore, the bar gone
        under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
        p.round()
        w = lines(p, HEAL)[-1]
        self.assertEqual((w["breath"], w["main"]), ("shore_wait", TANK))
        self.assertIsNotNone(breath.surfaced_lately(p.guards[HEAL]), "the wait goes on")
        for k in range(30):                                            # the main swims about for 30 s
            on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
            under(p, TANK, None, pos=(-2.0 - k, 0.0, 0.0))
            d = p.round()[HEAL]
            self.assertIsNone(d["action"], k)
        self.assertEqual([r["breath"] for r in lines(p, HEAL)].count("shore_wait"), 1, "one line")
        self.assertEqual(tools(p, HEAL, n0), ["move_to"], "the step ashore only: no follow, no walk into the water")
        on_land(p, TANK, pos=(-35.0, 0.0, 2.0))                        # the main is out of the water
        on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
        p.round()
        dry = lines(p, HEAL)[-1]
        self.assertEqual((dry["breath"], dry["main_wait_s"]), ("dry", 31.0))
        self.assertIsNone(breath.surfaced_lately(p.guards[HEAL]))
        for _ in range(2):
            on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
            p.round()
        self.assertIn("follow", tools(p, HEAL, n0), "then it follows as usual")

    def test_out_of_the_water_at_once_while_the_main_swims_it_waits_too(self):
        """It breathes again already on dry ground (before small-4 no follow wait then): the main in the water keeps
        it from following."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, auras=buffed(TANK))
        for left in range(60, 28, -1):
            under(p, HEAL, left, pos=(5, 0, -10))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            p.round()
        on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
        p.round()
        ok = lines(p, HEAL)[-1]
        self.assertEqual((ok["breath"], ok["follow_wait"], ok["main_wet"]), ("ok", True, True))
        n0 = len(p.games[HEAL].acts())
        for _ in range(5):
            on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            p.round()
        self.assertEqual(tools(p, HEAL, n0), [])
        self.assertEqual([r["breath"] for r in lines(p, HEAL)][-1], "shore_wait")

    def test_the_main_on_land_no_wait_ashore(self):
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, pos=(40, 0, 0), auras=buffed(TANK))
        on_land(p, TANK)
        for left in range(60, 28, -1):
            under(p, HEAL, left, pos=(5, 0, -10))
            p.round()
        on_land(p, HEAL, pos=(20.0, 0.0, 2.0))
        p.round()
        self.assertEqual((lines(p, HEAL)[-1]["breath"], lines(p, HEAL)[-1]["follow_wait"]), ("ok", False))
        self.assertNotIn("main_wet", lines(p, HEAL)[-1])

    def test_no_wait_without_a_surfacing_also_with_the_main_in_the_water(self):
        """A crossing at the surface (A_breath never took over): it follows a swimming main as before."""
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        p.set(TANK, auras=buffed(TANK))
        for k in range(5):
            under(p, HEAL, 55 - k, pos=(2 * k, 0, -3))
            under(p, TANK, None, pos=(40, 0, 0))
            p.round()
        on_land(p, HEAL, pos=(10, 0, 1))
        p.round()
        self.assertFalse(lines(p, HEAL)[-1]["follow_wait"])
        n0 = len(p.games[HEAL].acts())
        for _ in range(4):
            on_land(p, HEAL, pos=(10, 0, 1))
            under(p, TANK, None, pos=(40, 0, 0))
            p.round()
        # msg_8adaa2e2ed43: the main at the surface: a move_to there, not a server follow (it goes along the bottom)
        self.assertNotIn("follow", tools(p, HEAL, n0))
        self.assertIn("move_to", tools(p, HEAL, n0))

    def test_main_wet_asks_each_condition(self):
        from types import SimpleNamespace

        def ctx(swimming=True, bar=None, age=0.2):
            return SimpleNamespace(name=HEAL, now=1000.0, info={"source": {"ts": 1000.0}},
                                   collected={TANK: {"swimming": swimming, "breath": bar, "status_age_s": age}})
        self.assertTrue(breath.main_wet(ctx(), TANK), "it swims")
        self.assertTrue(breath.main_wet(ctx(swimming=False, bar={"state": "draining", "remaining_sec": 9}), TANK))
        self.assertTrue(breath.main_wet(ctx(age=10.0), TANK), "STALE_S 10 s")
        for kw in ({"swimming": False}, {"swimming": None}, {"age": 10.1}, {"age": None},
                   {"swimming": False, "bar": {"state": "recovering", "remaining_sec": 50}}):
            self.assertFalse(breath.main_wet(ctx(**kw), TANK), kw)
        self.assertFalse(breath.main_wet(ctx(), None))

    def test_ashore_point_its_own_nearest_then_a_member_3_to_40_yd(self):
        from types import SimpleNamespace

        def ctx(own=(), members=()):
            me = {"state": "alive", "pos": [0.0, 0.0, 0.0], "map": 0}
            mem, col = {HEAL: me}, {HEAL: {"swimming": True, "status_age_s": 0.2}}
            for n, pt in members:
                mem[n], col[n] = {"state": "alive", "pos": list(pt), "map": 0}, {"swimming": False, "status_age_s": 0.2}
            return SimpleNamespace(name=HEAL, my=me, now=1000.0, info={"source": {"ts": 1000.0}}, flags={}, main=None,
                                   memory={breath.DRY: [{"pos": list(pt), "map": 0, "t": 990.0} for pt in own]},
                                   members=mem, collected=col)
        self.assertEqual(breath.ashore_point(ctx(own=[(30, 0, 0), (12, 0, 0)]))[0], [12.0, 0.0, 0.0], "the nearest")
        self.assertEqual(breath.ashore_point(ctx(own=[(2.9, 0, 0)])), (None, None), "where it stands")
        self.assertEqual(breath.ashore_point(ctx(own=[(40.1, 0, 0)])), (None, None), "beyond 40 yd")
        self.assertEqual(breath.ashore_point(ctx(own=[(39.9, 0, 0)]))[0], [39.9, 0.0, 0.0])
        to, ref = breath.ashore_point(ctx(own=[(30, 0, 0)], members=[("Owenlight", (5, 0, 0))]))
        self.assertEqual((to, ref), ([30.0, 0.0, 0.0], {"source": "own_dry", "yd": 30.0}), "its own first")
        to, ref = breath.ashore_point(ctx(own=[(2, 0, 0)], members=[("Owenlight", (5, 0, 0))]))
        self.assertEqual((to, ref), ([5.0, 0.0, 0.0], {"source": "member", "member": "Owenlight", "yd": 5.0}))


class ShallowStuck(unittest.TestCase):
    """wow commander 2026-12-13 msg_7aad48169489 (1): stuck at stage 1 in shallow water (its own last point with air at
    most 20 s old, on this map, within 15 yd, less than 3 yd above and not more than 0.5 yd below it): A_breath
    surfaces then, the usual ways, not at stage 2 (30 s). 17:58 Westfall: Owentank breathed at (-11052.0, 518.5, 19.5),
    1 s later the bar drained at (-11049.4, 522.4, 19.3) (4.7 yd, 0.2 yd lower) and stood there; stuck at 48.8 s,
    surfaced at 29.6 s; the first step of its way in gave it air within 1 s."""
    AIR, STUCK = (-11052.0, 518.5, 19.5), (-11049.4, 522.4, 19.3)

    def replay(self, air=AIR, at=STUCK, gap_s=0, air_map=0, rounds=40):
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        on_land(p, TANK, pos=(-11040.0, 540.0, 22.0))
        p.set(TANK, auras=buffed(TANK))
        for pt in ((-11046.3, 537.2, 21.3), (-11048.0, 528.0, 20.5)):      # its way in, dry
            on_land(p, HEAL, pos=pt)
            p.round()
        under(p, HEAL, None, pos=air)                                       # it breathes here
        p.party[HEAL]["map"] = air_map
        p.round()
        p.party[HEAL]["map"] = 0
        p.now[0] += gap_s
        first = None
        for k in range(rounds):
            under(p, HEAL, 60 - k, pos=at)
            d = p.round()[HEAL]
            if first is None and case(d):
                first = (60 - k, case(d), act(d).get("do"))
        return p, first

    def test_westfall_17_58_surfaces_once_stuck_at_stage_1(self):
        p, first = self.replay()
        self.assertEqual(first, (50, "unfollow", "stop_follow"), "stuck after 10 s still: 50 s left, not 30")
        u = next(r for r in lines(p, HEAL) if r["breath"] == "unfollow")
        self.assertTrue(u["early"])
        self.assertEqual(u["shallow"], {"air_yd": 4.7, "air_dz": 0.2, "air_age_s": 11.0})
        surf = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
        # msg_49e5979142f6 (2): its air 0.2 yd up (under UP_FIRST_DZ): "up" where it is first (was dry_own)
        self.assertEqual((surf["how"], surf["why"], surf["early"], round(surf["left_s"])), ("up", "first", True, 49))
        self.assertFalse([r for r in lines(p, HEAL) if r["breath"] == "warning"], "never down to 20 s")

    def test_air_just_above_up_first_air_2_yd_or_more_up_the_dry_ways_as_before(self):
        """msg_49e5979142f6 (2), 2026-12-14 05:35 / 05:38 Arathi: Owentank stopped a moment mid-swim, its air 1.4 / 0.8
        yd up, was taken back 9-23 yd to where it set off (dry_own). Air under UP_FIRST_DZ above: "up" where it is
        first (a move straight up at its x, y); 2 yd or more (Duskwood 08:41, Menethil: 2.4-2.5): dry_own as before."""
        for air_z, how in ((19.3 + 1.4, "up"), (19.3 + 2.4, "dry_own")):
            p, first = self.replay(air=(-11052.0, 518.5, air_z))
            self.assertEqual(first, (50, "unfollow", "stop_follow"), air_z)
            surf = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
            self.assertEqual(surf["how"], how, air_z)
            if how == "up":
                self.assertEqual(surf["to"][:2], [-11049.4, 522.4], "straight up where it is")

    def test_stage_1_surfacing_goes_on_until_it_breathes(self):
        p, _ = self.replay(rounds=14)
        under(p, HEAL, 46, pos=(-11048.0, 528.0, 19.6))                     # it moved, still draining: stage 1
        d = p.round()[HEAL]
        self.assertIsNotNone(case(d), "the surfacing begun at stage 1 is not dropped")
        under(p, HEAL, None, pos=(-11048.0, 528.0, 20.5))
        p.round()
        ok = next(r for r in lines(p, HEAL) if r["breath"] == "ok")
        self.assertEqual((ok["surfaced"], ok["early"], ok["shallow"]), (True, True, True))

    def test_not_shallow_waits_for_stage_2_as_before(self):
        for kw, why in (({"air": (-11064.5, 522.4, 19.3)}, "15.1 yd off"),
                        ({"air": (-11049.4, 522.4, 22.4)}, "3.1 yd above"),
                        ({"air": (-11049.4, 522.4, 18.7)}, "0.6 yd below"),
                        ({"gap_s": 10}, "21 s old"),
                        ({"air_map": 1}, "another map")):
            p, first = self.replay(**kw)
            self.assertEqual(first, (30, "unfollow", "stop_follow"), why)
            u = next(r for r in lines(p, HEAL) if r["breath"] == "unfollow")
            self.assertNotIn("shallow", u, why)

    def test_hillsbrad_12_09_with_the_rule(self):
        """The 12-09 replay (they breathed where they stand) with the rule on: the surfacing starts once stuck."""
        t = Hillsbrad20261209()
        t.setUp()
        t.run_for(45)
        for n in PAIR:
            k, left, d = t.first(n, lambda d: case(d) is not None)
            self.assertEqual((left, case(d)), (56, "unfollow"), n)


class AshoreLock(unittest.TestCase):
    """wow commander 2026-12-13 msg_39a7304723dc (2): 17:59:13-17:59:21 Westfall, Owenheal turned between its own dry
    points A (-11046.3, 537.2, 21.3) and B (-11038.3, 548.9, 22.3) every 1-2 s (7 ashore walks): the nearest point
    more than 3 yd off changed each time it came within 3 yd of one. Now the point it walks to stays its target until
    it is within 3 yd of it (ashore: no next point) or the point is gone."""
    A, B = (-11046.3, 537.2, 21.3), (-11038.3, 548.9, 22.3)

    def ctx(self, pos, own, after, members=()):
        from types import SimpleNamespace
        me = {"state": "alive", "pos": list(pos), "map": 0}
        mem, col = {HEAL: me}, {HEAL: {"swimming": True, "status_age_s": 0.2}}
        for n, pt in members:
            mem[n], col[n] = {"state": "alive", "pos": list(pt), "map": 0}, {"swimming": False, "status_age_s": 0.2}
        return SimpleNamespace(name=HEAL, my=me, now=1000.0, info={"source": {"ts": 1000.0}}, flags={}, main=None,
                               memory={breath.DRY: [{"pos": list(pt), "map": 0, "t": 990.0} for pt in own],
                                       breath.AFTER: after}, members=mem, collected=col)

    def test_westfall_17_59_no_turning_between_two_points(self):
        after = {"t": 990.0, "walks": 0}
        path = [(-11046.5, 536.4, 20.7), (-11044.4, 540.0, 21.1), (-11046.3, 537.2, 20.8), (-11044.6, 539.6, 21.0)]
        got = []
        for pos in path:                                   # the 17:59 positions, it moves as the server moved it
            c = self.ctx(pos, [self.B, self.A], after)     # (DRY oldest first: A the newest)
            to, ref = breath.ashore_point(c)
            got.append(to)
            if to:
                breath.note_ashore(c, after, to, ref)
        self.assertEqual(got[0], list(self.B), "A is within 3 yd: B, as before")
        self.assertEqual(got[1:], [list(self.B)] * 3, "then B every time (not A again)")
        self.assertEqual(after["ashore_walks"], 4)

    def test_within_3_yd_of_it_is_ashore_and_a_gone_point_is_replaced(self):
        after = {"t": 990.0, "walks": 0, "ashore_to": list(self.B)}
        self.assertEqual(breath.ashore_point(self.ctx((-11039.5, 547.0, 22.0), [self.B, self.A], after)), (None, None))
        to, _ = breath.ashore_point(self.ctx((-11050.0, 530.0, 20.0), [self.A], after))     # B dropped from the trail
        self.assertEqual(to, list(self.A))
        to, ref = breath.ashore_point(self.ctx((0.0, 0.0, 0.0), [], {"t": 990.0, "ashore_to": [10.0, 0.0, 0.0]},
                                               members=[("Owenlight", (11.5, 0.0, 0.0)), ("Owenblade", (5.0, 0.0, 0.0))]))
        self.assertEqual((to, ref["member"]), ([11.5, 0.0, 0.0], "Owenlight"), "a member's spot 1.5 yd on: the same one")


class MainWaitLine(unittest.TestCase):
    """Supervisor msg_a7f6798a3bf4 (2): small-4 B's wait for a main in the water logs one key line ("main_wait":
    "X 在岸上等主力出水，已等 N 秒") after 60 s, then at most one more every 60 s; counted from the first pass of the
    wait that saw the main in the water (also while it floats with no point ashore); it changes no decision."""

    surfaced = ShoreWait.surfaced

    def waits(self, p, rounds, heal=lambda p, k: on_land(p, HEAL, pos=(20.0, 0.0, 2.0)), main_wet=lambda k: True):
        """`rounds` rounds of the wait: the healer as heal(p, k) puts it, the main swimming at (-2, 0, 0) (or on land
        there where main_wet(k) is false) -> [(k, decision, main_wait lines so far)]."""
        out = []
        for k in range(rounds):
            heal(p, k)
            if main_wet(k):
                under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            else:
                on_land(p, TANK, pos=(-2.0, 0.0, 0.0))
            d = p.round()[HEAL]
            out.append((k, d, [r for r in lines(p, HEAL) if r["breath"] == "main_wait"]))
        return out

    def test_one_line_after_60_s_then_one_every_60_s(self):
        p, _n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        got = self.waits(p, 121)
        self.assertEqual([k for k, _d, ln in got if len(ln) != (0 if k < 60 else 1 if k < 120 else 2)], [])
        first, second = got[-1][2]
        self.assertEqual((first["main"], first["wait_s"], first["main_yd"], first["main_at"], first["at"], first["ashore"],
                          first["n"]), (TANK, 60.0, 22.1, [-2.0, 0.0, 0.0], [20.0, 0.0, 2.0], True, 1))
        self.assertEqual((second["wait_s"], second["n"]), (120.0, 2))

    def test_the_main_out_at_70_s_the_wait_ends_and_no_more_lines(self):
        p, n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        got = self.waits(p, 140, main_wet=lambda k: k < 70)
        self.assertEqual(len(got[-1][2]), 1)
        dry = next(r for r in lines(p, HEAL) if r["breath"] == "dry")
        self.assertEqual(dry["main_wait_s"], 70.0)
        self.assertIn("follow", tools(p, HEAL, n0), "then it follows as usual")

    def test_floating_with_no_point_ashore_counts_too_from_the_main_in_the_water(self):
        """Its only dry point 1 yd off (no step ashore: it holds at the surface); the main on land at first, in the
        water from 10 s on: the line 60 s after that (not 60 s after the ok, not from a wait ashore it never had)."""
        p, n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0), dry=((9.0, 1.0, 1.0),))
        float_ = lambda p, k: under(p, HEAL, 40, state="recovering", pos=(8, 0, 0))   # noqa: E731
        got = self.waits(p, 75, heal=float_, main_wet=lambda k: k >= 10)
        self.assertEqual([k for k, _d, ln in got if ln][:1], [70])
        w = got[-1][2][0]
        self.assertEqual((w["wait_s"], w["ashore"], w["main_yd"]), (60.0, False, 10.0))
        self.assertNotIn("shore_wait", events(p, HEAL))
        self.assertNotIn("follow", tools(p, HEAL, n0))
        self.assertEqual([d["action"] for k, d, _ln in got if k >= 10], [None] * 65, "it holds while the main swims")

    def test_two_passes_of_a_round_one_line(self):
        """The second action's pass runs prepare again at the same time: no second line (no TICK_SLACK_S)."""
        from types import SimpleNamespace
        me = {"state": "alive", "pos": [20.0, 0.0, 2.0], "map": 0}
        col = {"swimming": False, "breath": None, "status_age_s": 0.2}
        c = SimpleNamespace(name=HEAL, my=me, me=col, now=1000.0, info={"source": {"ts": 1000.0}}, flags={},
                            memory={breath.AFTER: {"t": 939.0, "walks": 0, "wet_t": 940.0}},
                            main={"name": TANK, "pos": [-2.0, 0.0, 0.0]},
                            members={HEAL: me, TANK: {"state": "alive", "pos": [-2.0, 0.0, 0.0], "map": 0}},
                            collected={HEAL: col, TANK: {"swimming": True, "breath": None, "status_age_s": 0.2}})
        for _ in range(2):
            breath.prepare(c)
        self.assertEqual([r["breath"] for r in c.flags["breath_log"]].count("main_wait"), 1)
        c.now = c.info["source"]["ts"] = 1059.9
        breath.prepare(c)
        self.assertEqual([r["breath"] for r in c.flags["breath_log"]].count("main_wait"), 1, "59.9 s later: none")
        c.now = c.info["source"]["ts"] = 1060.0
        breath.prepare(c)
        self.assertEqual([r["breath"] for r in c.flags["breath_log"]].count("main_wait"), 2)

    def test_a_new_wait_counts_from_0_and_none_while_its_own_bar_drains(self):
        p, _n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        self.waits(p, 30)
        for left in range(60, 26, -1):                                 # under water again (the old wait at 30-63 s)
            under(p, HEAL, left, pos=(5, 0, -10))
            under(p, TANK, None, pos=(-2.0, 0.0, 0.0))
            p.round()
        self.assertEqual([r for r in lines(p, HEAL) if r["breath"] == "main_wait"], [], "not while its bar drains")
        oks = [r for r in lines(p, HEAL) if r["breath"] == "ok"]
        got = self.waits(p, 63)                                       # ashore again: a new wait
        self.assertEqual(len([r for r in lines(p, HEAL) if r["breath"] == "ok"]), len(oks) + 1)
        self.assertEqual([k for k, _d, ln in got if ln][:1], [61], "60 s after the pass after its ok (k 0)")
        self.assertEqual((got[-1][2][0]["wait_s"], got[-1][2][0]["n"]), (60.0, 1))

    def test_the_line_changes_no_decision(self):
        """The same rounds (floating 40 s with a point ashore 6 yd off, then ashore, the main out at 125 s) with the
        line and with _main_wait taken out: the same decisions and game calls, word for word."""
        def heal(p, k):
            if k < 40:
                under(p, HEAL, 40, state="recovering", pos=(8, 0, 0))
            else:
                on_land(p, HEAL, pos=(14.0, 0.0, 1.0))

        def run(off):
            p, _n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0), dry=((30.0, 0.0, 2.0), (14.0, 0.0, 1.0)))
            with mock.patch.object(breath, "_main_wait", lambda *a: None) if off else contextlib.nullcontext():
                out = [(d["by"], d["action"]) for _k, d, _ln in self.waits(p, 130, heal=heal, main_wet=lambda k: k < 125)]
            return out, [c[1:] for c in p.games[HEAL].acts()], [r["breath"] for r in lines(p, HEAL)].count("main_wait")
        on, off = run(False), run(True)
        self.assertEqual((on[2], off[2]), (2, 0))
        self.assertEqual(on[:2], off[:2], "the same decisions and game calls")
        self.assertIn("move_to", [c[0] for c in on[1]])

    def test_a_stale_status_meanwhile(self):
        """Its own status older than 10 s for 20 rounds (prepare returns early): no error, the count goes on."""
        p, _n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        stale = lambda p, k: on_land(p, HEAL, pos=(20.0, 0.0, 2.0), age=breath.STALE_S + 1)   # noqa: E731
        got = self.waits(p, 30) + self.waits(p, 20, heal=stale) + self.waits(p, 15)
        self.assertEqual([k for k, (_k, _d, ln) in enumerate(got) if ln][:1], [60])
        self.assertNotIn("log_error", events(p, HEAL))
        self.assertEqual(got[-1][2][0]["wait_s"], 60.0)

    def test_the_decision_record_says_it_waits_for_longmove(self):
        """review-small4-20261210 medium 2: the wait goes into the guard's decision record (shore_wait; longmove's
        Live.shore_waits reads it and walks the main back beside one waiting ashore): ashore true on dry ground, false
        while it floats, none once the main is out of the water."""
        def rec(p):
            return json.loads((p.tmp / "out" / f"{HEAL}.json").read_text(encoding="utf-8"))
        p, _n0, _d = self.surfaced(main=(-2.0, 0.0, 0.0))
        self.assertNotIn("shore_wait", rec(p), "the round of the ok: not yet")
        t0 = p.now[0]
        self.waits(p, 2)
        self.assertEqual(rec(p)["shore_wait"], {"main": TANK, "since": t0, "ashore": True, "at": [20.0, 0.0, 2.0]})
        self.waits(p, 1, heal=lambda p, k: under(p, HEAL, 40, state="recovering", pos=(8, 0, 0)))
        self.assertEqual((rec(p)["shore_wait"]["ashore"], rec(p)["shore_wait"]["since"]), (False, t0))
        self.waits(p, 2, main_wet=lambda k: False)
        self.assertNotIn("shore_wait", rec(p))


class ShoreWaitPublisher(unittest.TestCase):
    """review-small4-followup-20261210 medium 1, the reviewer's probe (probe_light.py): A_breath, the first node of all
    five trees, keeps the wait for a main in the water after a surfacing, but only b_follow's waiting branch puts it
    into the decision record (breath.publish_shore_wait): the healer's and the mage's trees, the members longmove does
    not follow (its follow_skip). b683005: Owenlight and Owenblade, ashore 40 yd from the swimming main after a
    surfacing, published shore_wait {"ashore": true} too (their nodes assist/idle, buffs, B_out_of_combat), and
    longmove's _shore_back stopped a trip its own follow of them would have finished."""

    def records(self, who, rounds=4):
        """`who` walked in over two dry points, got stuck at (5, 0, -10), surfaced (stage 2, stuck), breathes at the
        surface, then stands ashore at (38, 0, 2) for `rounds` rounds while the main swims at (-2, 0, 0) -> [(node,
        the decision record's shore_wait or None)] of those rounds."""
        p = Party(who=(who,))
        p.set(who, auras=buffed(who))
        p.set(TANK, auras=buffed(TANK))
        main = (-2.0, 0.0, 0.0)
        for pt in ((30.0, 0.0, 2.0), (12.0, 0.0, 1.0)):
            on_land(p, who, pos=pt)
            under(p, TANK, None, pos=main)
            p.round()
        for left in range(60, 28, -1):
            under(p, who, left, pos=(5, 0, -10))
            under(p, TANK, None, pos=main)
            p.round()
        self.assertIn("unfollow", events(p, who), who)
        under(p, who, 29, state="recovering", pos=(8, 0, 0))
        under(p, TANK, None, pos=main)
        p.round()
        ok = next(r for r in lines(p, who) if r["breath"] == "ok")
        self.assertEqual((ok["follow_wait"], ok["main_wet"]), (True, True), f"{who}: its guard waits (A_breath)")
        out = []
        for _ in range(rounds):
            on_land(p, who, pos=(38.0, 0.0, 2.0))
            under(p, TANK, None, pos=main)
            d = p.round()[who]
            rec = json.loads((p.tmp / "out" / f"{who}.json").read_text(encoding="utf-8"))
            out.append((d["by"], rec.get("shore_wait")))
        return out

    def test_the_healer_and_the_mage_publish_it_from_their_wait(self):
        for who in (HEAL, FROST):
            got = self.records(who)
            for by, sw in got:
                self.assertTrue(by.endswith("/follow_main"), (who, by))
                self.assertEqual((sw or {}).get("ashore"), True, (who, by, sw))
                self.assertEqual(((sw or {}).get("main"), (sw or {}).get("at")), (TANK, [38.0, 0.0, 2.0]), who)

    def test_the_paladin_and_the_rogue_publish_none(self):
        """b683005 published it from every tree's A_breath prepare (the reviewer's probe: all four rounds of both)."""
        for who in ("Owenlight", "Owenblade"):
            got = self.records(who)
            self.assertEqual([sw for _by, sw in got], [None] * 4, (who, got))
            self.assertFalse([by for by, _sw in got if by.endswith("/follow_main")], who)

    def test_publish_copies_what_prepare_kept_and_nothing_else(self):
        from types import SimpleNamespace
        kept = {"main": TANK, "since": 990.0, "ashore": True, "at": [1.0, 2.0, 3.0]}
        c = SimpleNamespace(flags={"breath": {"r": None, "due": None, "shore_wait": kept}})
        breath.publish_shore_wait(c)
        self.assertEqual(c.flags["shore_wait"], kept)
        c.flags["shore_wait"]["ashore"] = False
        self.assertIs(kept["ashore"], True, "a copy")
        for flags in ({"breath": {"r": None, "due": None}}, {}, {"breath": None}):
            c = SimpleNamespace(flags=dict(flags))
            breath.publish_shore_wait(c)
            self.assertNotIn("shore_wait", c.flags, flags)


# ---------- the incident: 2026-12-09 12:09-12:11 UTC, Hillsbrad (Supervisor msg_65f987b845e3) ----------
SPOT = (-777.6, -280.8, 12.6)      # Owenheal and Owenfrost from 12:09:50 until they died, under water
# Owentank on land 7.8 yd from them (2.5 yd across, 7.4 yd above): "Owentank 8 yd" for 45 s, longmove's start point at
# 12:10:36; W5 keeps it there (review-breath-w1-w5-20261209 item 1: the W2 tests had it 33 yd off at (-764, -311, 16),
# where the walk of 2ffe527 took it at 12:10:45)
MAIN_LIVE = (-780.0, -280.0, 20.0)
PAIR = (HEAL, FROST)


@mock.patch.object(breath, "UNSTUCK_FAILS", 99)     # these replay the surfacing ways themselves; the unstuck row
@mock.patch.object(breath, "UNSTUCK_STILL_S", 1e9)  # (2026-12-12) is tested in Table.test_row_unstuck
class Hillsbrad20261209(unittest.TestCase):
    """Rebuilt from logs/decide_Owenheal.jsonl, decide_Owenfrost.jsonl, longmove.jsonl: both stood at SPOT (they
    breathed there until 12:09:56, so the last point with air is where they stand), the bar from 60 s down, the server
    follow accepted and nobody moving for 75 s; every move answered OK and rose 0 yd; the main on land at MAIN_LIVE,
    not in water. main 2ffe527: follow re-sent every 3 s, the first surfacing at 19.8 s, ten moves up, 0.0 yd,
    drowned."""

    def setUp(self):
        p = self.p = Party(who=PAIR)
        for n, pos in ((TANK, MAIN_LIVE), ("Owenlight", (-782.0, -282.0, 20.0)), ("Owenblade", (-783.0, -278.0, 20.0))):
            p.set(n, pos=pos, auras=buffed(n))
            on_land(p, n)
        for n in PAIR:
            p.set(n, pos=SPOT, auras=buffed(n))
        self.got = []   # [(t, raw seconds left or None, {member: decision})]

    def run_for(self, seconds, breathe_s=6):
        """breathe_s rounds at SPOT with air (12:09:50-56), then the bar drains 1 s a round from 60."""
        p = self.p
        for k in range(seconds):
            left = None if k < breathe_s else 60 - (k - breathe_s)
            for n in PAIR:
                under(p, n, max(left, 0) if left is not None else None)
            self.got.append((k, left, p.round()))

    def first(self, name, pred):
        return next((k, left, res[name]) for k, left, res in self.got if pred(res[name]))

    def test_w1_stop_follow_before_surfacing(self):
        self.run_for(45)
        for n in PAIR:
            k, left, d = self.first(n, lambda d: case(d) is not None)
            self.assertEqual((case(d), act(d)["do"]), ("unfollow", "stop_follow"), n)
            nxt = self.got[k + 1][2][n]
            self.assertEqual((case(nxt), act(nxt)["do"], act(nxt)["pos"]),
                             ("surface_first", "move", [-777.6, -280.8, 42.6]), n)
            later = [res[n] for kk, _l, res in self.got if kk > k]
            self.assertFalse([d for d in later if act(d).get("do") == "follow"], f"{n}: no follow after the stop")
        self.assertIn("stop_follow", tools(self.p, HEAL))

    def test_up_once_then_dry_any_to_the_teammates_7_4_yd_up(self):
        """Small-4 A: the main (2.5 yd across), Owenlight (4.6) and Owenblade (6.1) stand on dry ground, none 8 yd off in
        2-D (dry_member: near), they have no own dry trail and the air is where they stand: up once (one window). Then
        dry_any: all three stand 7.4 yd above them; a point where a teammate stands now counts up to
        DRY_MEMBER_MAX_UP_YD (8) in every tier (Supervisor msg_b573c176f050 (1) as refined in msg_f00e1f36899d,
        review-small4-followup-20261210 low 3), so dry_any takes Owenlight (8.7 yd), then Owenblade (9.6 yd), in turn
        every 3 s (no move moved them on 12-09: each makes no progress); the main, 2.5 yd across, is no step (within
        ARRIVE_YD). 77c5a1d (a 4 yd cap for dry_any, also with dry_member's 8): up, then none (HOLD) until they drowned;
        9a1942c (no cap): as now; W2 before: up, shore_main, up, shore_main ..."""
        self.run_for(66)
        for n in PAIR:
            surf = [r for r in lines(self.p, n) if r["breath"] == "surface"]
            self.assertEqual([(r["how"], r["why"]) for r in surf[:4]],
                             [("up", "first")] + [("dry_any", "no_progress")] * 3, n)
            self.assertEqual([r["to_ref"]["member"] for r in surf[1:4]], ["Owenlight", "Owenblade", "Owenlight"], n)
            self.assertEqual((surf[1]["to"], surf[1]["to_ref"]["yd"], surf[1]["to_ref"]["yd_2d"], surf[2]["to"]),
                             ([-782.0, -282.0, 20.0], 8.7, 4.6, [-783.0, -278.0, 20.0]), n)
            # msg_49e5979142f6 (2): a shallow surfacing with its air level with it: "up" is tried first, no dry way
            # looked at before it (was: skipped dry_own none, dry_member / dry_main near; the same pick)
            self.assertNotIn("skipped", surf[0], n)
            self.assertEqual({k: surf[1]["skipped"][k] for k in ("up", "air")}, {"up": "tried", "air": "here"}, n)
            self.assertNotIn("none", [r["how"] for r in surf], f"{n}: never without a way (77c5a1d: none after the up)")
            moves = [c[2] for c in self.p.games[n].acts() if c[1] == "move_to"]
            self.assertEqual(moves[0], {"x": -777.6, "y": -280.8, "z": 42.6}, n)
            self.assertEqual(len([m for m in moves if m["z"] > 30]), 1, f"{n}: up only once")
            self.assertGreaterEqual(len(moves), 8, f"{n}: a teammate's point every 3 s")

    @NO_SHALLOW   # the stage-2 way as before (shallow water surfaces at stage 1: ShallowStuck)
    def test_w3_stuck_10_s_it_starts_at_30_s_not_20_and_no_follow_meanwhile(self):
        self.run_for(45)
        for n in PAIR:
            k, left, d = self.first(n, lambda d: case(d) is not None)
            self.assertEqual(left, 30, f"{n}: at stage 2 (29.8 s), main 2ffe527: at 20 s")
            st = next(r for r in lines(self.p, n) if r["breath"] == "stuck")
            self.assertEqual((st["stage"], st["still_s"], st["moved_yd"], st["left_s"]), (1, 10.0, 0.0, 55.8), n)
            u = next(r for r in lines(self.p, n) if r["breath"] == "unfollow")
            self.assertTrue(u["early"], n)
            follows = [(kk, l) for kk, l, res in self.got if act(res[n]).get("do") == "follow"]
            self.assertTrue(follows, n)
            self.assertLess(max(kk for kk, _l in follows), 10, f"{n}: no follow once stuck (10 s after 12:09:50)")

    def test_w3_the_same_rounds_without_being_stuck_wait_for_the_warning(self):
        """Control: the same bar, but they move 2 yd a round (not stuck): nothing until 20 s, as before."""
        p = self.p
        for k in range(47):
            left = None if k < 6 else 60 - (k - 6)
            for n in PAIR:
                under(p, n, left, pos=(SPOT[0] + 2 * k, SPOT[1], SPOT[2]))
            res = p.round()
            for n in PAIR:
                if left is not None and left > 20:
                    self.assertIsNone(case(res[n]), (n, left))
        self.assertEqual((left, case(res[HEAL]), case(res[FROST])), (20, "unfollow", "unfollow"))
        self.assertNotIn("stuck", events(p, HEAL))


# ---------- the incident: 2026-12-10 08:39-08:43 UTC, the Duskwood river (Supervisor msg_5486c43a8f97, small-4) ----------
# Rebuilt from logs/decide_Owenheal.jsonl, decide_Owenfrost.jsonl, longmove.jsonl. The server keeps a swimmer's z at
# 19.2 there (just under the breath line: they breathed at 19.5, drained at 19.2): a move straight up never rose, a move
# to another x, y swims there at that z. DuskRiver below: deep water west of DK_DEEP_X, the shallows (swimming, the head
# above water) up to DK_LAND_X, the east bank (dry) from there; the rock DK_ROCK is dry for one standing on it (the tank,
# paladin and rogue stood there 08:41:26-08:42:30) and no way up for a swimmer under it.
DK_DEEP_X, DK_LAND_X = -10987.5, -10984.5
DK_SWIM_Z, DK_SHALLOW_Z, DK_BANK_Z = 19.2, 20.0, 20.4
DK_SWIM_YD = 4.7                                   # a round (1 s): the classic swim speed
# the way they walked in from the east bank, dry (the last one is the 08:40:07 shore_own point, 47 s old then)
DK_WALK_IN = [(-10948.2, 542.3, 30.8), (-10967.2, 537.0, 28.0), (-10977.0, 534.5, 24.0), (-10985.8, 533.27, 20.36)]
DK_AIR = (-10990.1, 533.28, 19.54)                 # 08:39:23: they breathed here, at the surface
DK_HELD1 = (-10999.7, 531.5, 19.2)                 # 08:39:26-08:39:55: held under water by the follow
DK_ROCK = (-11020.0, 504.5, 21.7)                  # 08:41:30: dry, 2.5 yd across from where they were held next
DK_HELD3 = (-11018.4, 506.4, 19.2)                 # 08:41:32-08:42:36: held under water again
DK_MAIN = (-10998.0, 533.3, 21.0)                  # 08:39:22: the main at longmove's W5 halt, the others with it


class DuskRiver:
    """The server of 2026-12-10 for `names`: after each round each moves toward its last accepted move_to (Party.dest),
    DK_SWIM_YD a round in 2-D (7 yd on the bank); a point straight above (within 0.5 yd in 2-D) moves nobody; then its
    status by where it is: deep (z DK_SWIM_Z, the bar draining a second a round from 60), shallows (swimming,
    breathing), bank (not swimming). A follow moves nobody (it held them). low: the least seconds left seen."""

    def __init__(self, p, names):
        self.p, self.names, self.bar, self.low = p, names, {}, {n: 60.0 for n in names}

    @staticmethod
    def zone(pos):
        return "bank" if pos[0] >= DK_LAND_X else "shallows" if pos[0] >= DK_DEEP_X else "deep"

    def place(self, name, pos):
        """An outside hand (the follow, 08:41:13's move of all five) puts `name` there."""
        self.p.dest.pop(name, None)
        self.status(name, list(pos))

    def status(self, n, pos):
        z = self.zone(pos)
        if z == "deep":
            pos[2] = DK_SWIM_Z
            self.bar[n] = left = self.bar.get(n, 61.0) - 1.0
            self.low[n] = min(self.low[n], left)
            under(self.p, n, max(left, 0.0), pos=tuple(pos))
            return
        self.bar.pop(n, None)
        if z == "shallows":
            pos[2] = DK_SHALLOW_Z
            under(self.p, n, None, pos=tuple(pos))
        else:
            pos[2] = max(pos[2], DK_BANK_Z)
            on_land(self.p, n, pos=tuple(pos))

    def tick(self):
        for n in self.names:
            pos, to = list(self.p.party[n]["pos"]), self.p.dest.get(n)
            if to is not None:
                d2 = math.hypot(to[0] - pos[0], to[1] - pos[1])
                step = 7.0 if self.zone(pos) == "bank" else DK_SWIM_YD
                if d2 >= 0.5:
                    f = min(1.0, step / d2)
                    pos = [pos[0] + (to[0] - pos[0]) * f, pos[1] + (to[1] - pos[1]) * f, pos[2]]
                if d2 <= step:
                    self.p.dest.pop(n, None)
            self.status(n, pos)


def ups(p, name):
    """move_to straight up (z 10 yd or more above the water) sent for `name`."""
    return [c for c in p.games[name].acts() if c[1] == "move_to" and c[2]["z"] >= DK_SWIM_Z + 10]


class Duskwood20261210(unittest.TestCase):
    """A (Supervisor msg_5486c43a8f97): no drowning, air within seconds, no move straight up first. main 8d24529: up
    first in both episodes; in the first the shore point 4.5 yd across got them out at 16.6 s left, in the last (their
    way in 42 yd off, beyond SHORE_MAX_YD, the only dry point near straight above) only up was left and they drowned."""

    def setUp(self):
        p = self.p = Party(who=PAIR)
        for n in (TANK, "Owenlight", "Owenblade") + PAIR:
            p.set(n, auras=buffed(n))
        self.river = DuskRiver(p, PAIR)

    def walk_in(self):
        """08:38:46-08:39:23: down the east bank (dry), into the water, one breath at the surface."""
        p = self.p
        for n in (TANK, "Owenlight", "Owenblade"):
            under(p, n, None, pos=DK_MAIN)                            # longmove's W5 halt: they swim at the surface
        for pt in DK_WALK_IN:
            for n in PAIR:
                on_land(p, n, pos=pt)
            p.round()
        for n in PAIR:
            under(p, n, None, pos=DK_AIR)
        p.round()

    def run_until_out(self, rounds):
        """Rounds (the river moving them after each) until both breathe again after a surfacing -> [(k, decisions)]."""
        got = []
        for k in range(rounds):
            got.append((k, self.p.round()))
            self.river.tick()
            if all(any(r["breath"] == "ok" and r["surfaced"] for r in lines(self.p, n)) for n in PAIR):
                break
        return got

    @NO_SHALLOW   # the stage-2 way as before (shallow water surfaces at stage 1: ShallowStuck)
    def test_08_39_their_way_in_first_air_within_seconds(self):
        p = self.p
        self.walk_in()
        for n in PAIR:
            self.river.place(n, DK_HELD1)
        got = self.run_until_out(45)
        for n in PAIR:
            k0 = next(k for k, res in got if case(res[n]) == "surface_first")
            k_ok = next(k for k, res in got if k > k0 and case(res[n]) is None)
            first = next(r for r in lines(p, n) if r["breath"] == "surface")
            self.assertEqual((first["how"], first["to"], first["early"], first["to_ref"]["source"]),
                             ("dry_own", [-10985.8, 533.3, 20.4], True, "own_dry"), n)
            self.assertEqual(ups(p, n), [], f"{n}: no move straight up (main 8d24529: up first, then the air point)")
            ok = next(r for r in lines(p, n) if r["breath"] == "ok" and r["surfaced"])
            self.assertLessEqual(k_ok - k0, 3, f"{n}: air 3 s after the first move")
            self.assertGreaterEqual(ok["low_s"], 25.0, f"{n}: (main 8d24529: 16.6 s)")
            self.assertEqual(ok["how"], "dry_own", n)
            self.assertGreaterEqual(self.river.low[n], 25.0, n)
            u = next(r for r in lines(p, n) if r["breath"] == "unfollow")
            self.assertEqual((u["early"], round(u["left_s"])), (True, 30), f"{n}: W3's timing unchanged")

    def test_08_41_the_dry_point_above_is_skipped_their_way_in_42_yd_off_is_taken(self):
        p = self.p
        self.walk_in()
        p.now[0] += 120.0                                             # 08:39:23 -> 08:41:23 (the points 2 min old)
        for n in (TANK, "Owenlight", "Owenblade") + PAIR:             # 08:41:26-30: all five on the rock, dry
            on_land(p, n, pos=DK_ROCK)
        p.round()
        p.round()
        for n in PAIR:
            self.river.place(n, DK_HELD3)                             # 08:41:32: the follow took them in
        self.run_until_out(50)
        for n in PAIR:
            first = next(r for r in lines(p, n) if r["breath"] == "surface")
            self.assertEqual((first["how"], first["to"], first["to_ref"]["yd"]),
                             ("dry_own", [-10985.8, 533.3, 20.4], 42.3), n)
            self.assertNotIn("skipped", first, "its own trail has it: the rock (2.5 yd across) is passed over")
            self.assertGreaterEqual(first["reach_yd"], first["to_ref"]["yd"], n)
            self.assertEqual(ups(p, n), [], f"{n}: no move straight up (main 8d24529: 11)")
            ok = [r for r in lines(p, n) if r["breath"] == "ok" and r["surfaced"]]
            self.assertTrue(ok, n)
            self.assertNotEqual(self.river.zone(ok[0]["at"]), "deep", f"{n}: it breathes in the shallows of the bank")
            self.assertGreater(self.river.low[n], 15.0, f"{n}: no drowning (main 8d24529: 0 s left, drowned)")

    def test_08_40_just_surfaced_it_waits_ashore_while_the_main_swims(self):
        """B: 08:40:08 they breathed in the shallows of the bank, still swimming; at 08:40:49 the main swam 6 yd off at
        (-10991.8, 533.1, 19.5), breathing, and main 8d24529 sent both "just surfaced: walk to Owentank 6 yd" back into
        the river (draining again 2 s later). Now: onto dry ground, wait there while the main swims, follow once it is
        out."""
        p = self.p
        self.walk_in()
        for n in PAIR:
            self.river.place(n, DK_HELD1)
        self.run_until_out(45)
        for n in PAIR:
            ok = next(r for r in lines(p, n) if r["breath"] == "ok" and r["surfaced"])
            self.assertEqual((self.river.zone(ok["at"]), ok["follow_wait"], ok.get("main_wet")), ("shallows", True, True), n)
        n0 = {n: len(p.games[n].acts()) for n in PAIR}
        for k in range(40):                                           # 08:40:09-08:40:49: the main swims, breathing
            under(p, TANK, None, pos=DK_MAIN if k < 30 else (-10991.8, 533.12, 19.51))
            p.round()
            self.river.tick()
        for n in PAIR:
            sent = p.games[n].acts()[n0[n]:]
            self.assertNotIn("follow", [c[1] for c in sent], f"{n}: no follow while the main swims")
            self.assertFalse([c for c in sent if c[1] == "move_to" and c[2]["x"] < DK_DEEP_X],
                             f"{n}: no walk into the river (main 8d24529: to the main)")
            ash = next(r for r in lines(p, n) if r["breath"] == "ashore")
            self.assertEqual((ash["to"], ash["source"]), ([-10977.0, 534.5, 24.0], "own_dry"), n)
            self.assertEqual([r["breath"] for r in lines(p, n)].count("shore_wait"), 1, n)
            self.assertEqual(self.river.zone(p.party[n]["pos"]), "bank", f"{n}: it waits on dry ground")
        for k in range(3):                                            # the main is out of the water
            on_land(p, TANK, pos=(-10980.0, 533.0, 22.0))
            p.round()
            self.river.tick()
        for n in PAIR:
            dry = next(r for r in lines(p, n) if r["breath"] == "dry")
            self.assertGreaterEqual(dry["main_wait_s"], 35.0, n)
            self.assertIn("follow", tools(p, n, n0[n]), f"{n}: then it follows as usual")
            self.assertEqual(list(self.river.bar), [], "nobody under water again")


# ---------- the fix round of review-small4-20261210 ----------
class Strip(DuskRiver):
    """DuskRiver's server on a straight bank: dry ground from y STRIP_BANK_Y north, deep water south of it (z
    DK_SWIM_Z, the bar draining a second a round)."""

    @staticmethod
    def zone(pos):
        return "bank" if pos[1] >= STRIP_BANK_Y else "deep"


STRIP_BANK_Y = 3.0


class AirOutOfReach(unittest.TestCase):
    """review-small4-20261210 medium 1: the last point with air ("air") lies farther than the air left swims
    (reach_yd, as for the dry points): skipped "far", so dry_any's near point is next. The reviewer's probe: its way in
    and its last breath 60 yd off, Owenlight on the bank 6 yd off; 930baf1 sent it 15 s toward the air point (it kept
    coming closer, so it was never judged without progress) and it drowned with Owenlight never tried."""

    def setUp(self):
        p = self.p = Party(who=(HEAL,))
        on_land(p, HEAL, pos=(2, 0, 21))                              # its way in: 60 yd west
        p.round()
        under(p, HEAL, None, pos=(2, 0, 19.6))                        # its last breath, at the surface there
        p.round()
        on_land(p, "Owenlight", pos=(62, 6, 20))                      # on the bank, 6 yd across
        under(p, TANK, None, pos=(80, -30, 19.5))                     # the main swims (no dry trail of it)
        self.river = Strip(p, (HEAL,))
        self.river.bar[HEAL] = 22.0
        self.river.status(HEAL, [62.0, 0.0, 19.2])                    # 21 s left, 6 yd off the bank

    def test_the_air_point_out_of_reach_is_skipped_the_member_6_yd_off_is_next(self):
        p = self.p
        for _ in range(30):
            p.round()
            self.river.tick()
            if any(r["breath"] == "ok" for r in lines(p, HEAL)):
                break
        surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
        self.assertEqual([(r["how"], r["why"]) for r in surf], [("up", "first"), ("dry_any", "no_progress")])
        self.assertEqual((surf[0]["left_s"], surf[0]["skipped"]),
                         (18.8, {"dry_own": "far", "dry_member": "near", "dry_main": "none"}))
        self.assertEqual((surf[1]["left_s"], surf[1]["skipped"]["air"], surf[1]["to"], surf[1]["to_ref"]["member"]),
                         (15.8, "far", [62.0, 6.0, 20.0], "Owenlight"))
        self.assertLess(surf[1]["reach_yd"], 60.0)
        ok = [r for r in lines(p, HEAL) if r["breath"] == "ok"]
        self.assertTrue(ok and ok[0]["surfaced"], "it breathes again (930baf1: 0 s left, drowned)")
        self.assertGreater(self.river.low[HEAL], 10.0)
        self.assertEqual(self.river.zone(p.party[HEAL]["pos"]), "bank")

    def test_air_within_reach_is_still_taken_before_dry_any(self):
        """Control: the same, the air point 30 yd off (within the 39 yd of 15.8 s): air, as before."""
        p = Party(who=(HEAL,))
        under(p, HEAL, None, pos=(32, 0, 19.6))
        p.round()
        on_land(p, "Owenlight", pos=(62, 6, 20))
        under(p, TANK, None, pos=(80, -30, 19.5))
        river = Strip(p, (HEAL,))
        river.bar[HEAL] = 22.0
        river.status(HEAL, [62.0, 0.0, 19.2])
        for _ in range(8):
            p.round()
            river.tick()
        surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
        self.assertEqual([r["how"] for r in surf[:2]], ["up", "air"])
        self.assertEqual(surf[1]["to"], [32.0, 0.0, 19.6])


LAKE_AIR = (2.0, 0.0, 19.6)


class Lake(DuskRiver):
    """DuskRiver's server, deep water everywhere but a breathable spot (a shallow, a gap in the ice) within 2.5 yd of
    LAKE_AIR (the reviewer's probe_airfar.py)."""

    @staticmethod
    def zone(pos):
        return "shallows" if math.hypot(pos[0] - LAKE_AIR[0], pos[1] - LAKE_AIR[1]) <= 2.5 else "deep"


@mock.patch.object(breath, "UNSTUCK_FAILS", 99)     # these replay the surfacing ways themselves; the unstuck row
@mock.patch.object(breath, "UNSTUCK_STILL_S", 1e9)  # (2026-12-12) is tested in Table.test_row_unstuck
class AirFarLastWay(unittest.TestCase):
    """review-small4-followup-20261210 medium 2: the air point out of reach is skipped "far" only to put the other ways
    first; when nothing else is known it is the last way ("air_far", WAYS' last). The reviewer's probe: it breathed last
    at LAKE_AIR, the four others swim 40-55 yd east (no dry ground known to anyone), it is stuck in deep water east of
    the air point with 18 / 22 / 26 s left: b683005 went up once, then "none" (HOLD every round) and drowned in all
    three; without the reach check it swam there with 2-4 s left."""

    def run_lake(self, dist_x, bar):
        p = Party(who=(HEAL,))
        for n, q in ((TANK, (dist_x + 40, -30, 19.5)), ("Owenlight", (dist_x + 45, -30, 19.5)),
                     ("Owenblade", (dist_x + 50, -30, 19.5)), ("Owenfrost", (dist_x + 55, -30, 19.5))):
            under(p, n, None, pos=q)                                  # everyone else swims (no dry ground known)
        under(p, HEAL, None, pos=LAKE_AIR)                            # its last breath
        p.round()
        lake = Lake(p, (HEAL,))
        lake.bar[HEAL] = bar
        lake.status(HEAL, [dist_x, 0.0, 19.2])
        for _ in range(40):
            p.round()
            lake.tick()
            if any(r["breath"] == "ok" for r in lines(p, HEAL)) or lake.bar.get(HEAL, 1) <= 0:
                break
        return p, lake

    def test_the_air_point_out_of_reach_is_still_taken_when_it_is_the_only_one(self):
        for yd, bar in ((50, 18.0), (60, 22.0), (70, 26.0)):
            p, lake = self.run_lake(LAKE_AIR[0] + yd, bar)
            surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
            self.assertEqual([(r["how"], r["why"]) for r in surf], [("up", "first"), ("air_far", "no_progress")], yd)
            self.assertEqual((surf[1]["to"], surf[1]["skipped"]["air"], surf[1]["skipped"]["dry_any"]),
                             (list(LAKE_AIR), "far", "none"), yd)
            self.assertLess(surf[1]["reach_yd"], yd, f"{yd}: out of reach_yd")
            ok = [r for r in lines(p, HEAL) if r["breath"] == "ok"]
            self.assertTrue(ok and ok[0]["surfaced"] and ok[0]["how"] == "air_far", (yd, ok))
            self.assertGreater(lake.low[HEAL], 0.0, f"{yd}: it breathes again (b683005: 0 s left, drowned)")
            self.assertNotIn("none", [r["how"] for r in surf], yd)

    def test_a_failed_dry_any_point_then_the_air_point_out_of_reach(self):
        """AirOutOfReach's case without its way in (Owenlight on the bank 6 yd off, the air point 60 yd off): dry_any
        first; when that point makes no progress (a wall between), the air point is next, not "none"."""
        p = Party(who=(HEAL,))
        under(p, HEAL, None, pos=(2, 0, 19.6))
        p.round()
        on_land(p, "Owenlight", pos=(62, 6, 20))
        under(p, TANK, None, pos=(80, -30, 19.5))
        for left in (19, 18, 17, 16, 15, 14, 13, 12, 11, 10):
            under(p, HEAL, left, pos=(62, 0, 19.2))                    # nothing moves it
            p.round()
        surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
        self.assertEqual([r["how"] for r in surf], ["up", "dry_any", "air_far"])
        self.assertEqual((surf[2]["why"], surf[2]["to"], surf[2]["skipped"]["air"], surf[2]["skipped"]["dry_any"]),
                         ("no_progress", [2.0, 0.0, 19.6], "far", "none"), "dry_any's one point failed")


class HighDryPoint(unittest.TestCase):
    """Review-small4-20261210 low 4 (Supervisor msg_ce1b1a40d89b): a dry point counts only up to DRY_MAX_UP_YD (4) above
    where it is now, from its own way in and the main's, in every tier (dry_own, dry_main, dry_any); a point where a
    teammate stands right now up to DRY_MEMBER_MAX_UP_YD (8), as dry_member's and as dry_any's (Supervisor
    msg_b573c176f050 (1) as refined in msg_f00e1f36899d, review-small4-followup-20261210 low 3). The reviewer's probe:
    it walked over a bridge (its own trail all on the deck, z 28) and fell in under it (z 19.2): 930baf1 tried seven deck
    points, up, two deck points again (dry_any) and drowned (8d24529 too)."""

    def test_its_way_over_a_bridge_is_skipped_a_member_on_the_bank_is_taken(self):
        p = Party(who=(HEAL,))
        for x in (0, 10, 20, 30):                                      # over the bridge, dry
            on_land(p, HEAL, pos=(x, 0, 28))
            p.round()
        on_land(p, "Owenlight", pos=(30, 30, 20))                      # on the bank 32 yd off, 0.8 yd up
        a = surface_start(self, p, HEAL, 19, (30, -2, 19.2))           # fell in under the bridge
        s = lines(p, HEAL)[-1]
        self.assertEqual((s["how"], a["pos"], s["skipped"]), ("dry_member", [30.0, 30.0, 20.0], {"dry_own": "high"}))

    def test_4_yd_up_from_the_trails_8_yd_from_a_teammate(self):
        for src, up, counts in (("dry_own", 4.0, True), ("dry_own", 4.1, False), ("dry_main", 4.0, True),
                                ("dry_main", 4.1, False), ("dry_member", 8.0, True), ("dry_member", 8.1, False)):
            with self.subTest(src=src, up=up):
                p = Party(who=(HEAL,))
                pt = (30.0, 0.0, round(-2.0 + up, 1))
                if src == "dry_own":
                    on_land(p, HEAL, pos=pt)
                elif src == "dry_member":
                    on_land(p, "Owenlight", pos=pt)
                else:
                    on_land(p, TANK, pos=pt)
                    under(p, HEAL, None, pos=(60, 0, 0))
                p.round()
                if src == "dry_main":
                    under(p, TANK, None, pos=(70, 0, 0))               # the main swims now
                a = surface_start(self, p, HEAL, 19, (5, 0, -2))
                s = lines(p, HEAL)[-1]
                if counts:
                    self.assertEqual((s["how"], a["pos"]), (src, list(pt)), (up, src))
                else:
                    self.assertEqual((s["how"], s["skipped"][src]), ("up", "high"), (up, src))
        self.assertEqual((breath.DRY_MAX_UP_YD, breath.DRY_MEMBER_MAX_UP_YD), (4.0, 8.0))

    def test_a_teammate_7_4_yd_up_9_yd_across_is_taken_its_own_way_in_there_is_not(self):
        """The reviewer's two cases: where a teammate stands, 7.4 yd up and 9 yd across -> dry_member; its own way in at
        the same place -> high (then up)."""
        for src in ("dry_member", "dry_own"):
            p = Party(who=(HEAL,))
            pt = (14.0, 0.0, 5.4)                                      # 9 yd across from (5, 0, -2), 7.4 yd up
            on_land(p, "Owenlight" if src == "dry_member" else HEAL, pos=pt)
            p.round()
            a = surface_start(self, p, HEAL, 19, (5, 0, -2))
            s = lines(p, HEAL)[-1]
            if src == "dry_member":
                self.assertEqual((s["how"], a["pos"], s["to_ref"]["member"]), ("dry_member", list(pt), "Owenlight"))
            else:
                self.assertEqual((s["how"], s["skipped"]["dry_own"]), ("up", "high"))

    def test_dry_any_takes_a_teammate_7_4_yd_up_not_the_mains_trail_there(self):
        """After up (the air where it is), under 8 yd across: Owenblade standing 7.4 yd up (6.0 across) -> dry_any; the
        main's trail at the same place (the main swims now) -> none (HOLD)."""
        for who in ("Owenblade", TANK):
            p = Party(who=(HEAL,))
            under(p, HEAL, None, pos=(5, 0, -2))                       # breathes here: the air "here"
            on_land(p, who, pos=(11, 0, 5.4))
            p.round()
            if who == TANK:
                under(p, TANK, None, pos=(30, 0, -1))                  # the main swims now: its trail is left
            surface_start(self, p, HEAL, 19, (5, 0, -2))
            for _ in range(2):
                under(p, HEAL, 17, pos=(5, 0, -2))
                p.round()
            under(p, HEAL, 16, pos=(5, 0, -2))
            d = p.round()[HEAL]
            s = lines(p, HEAL)[-1]
            if who == TANK:
                self.assertEqual((s["how"], d["action"]), ("none", None), who)
            else:
                self.assertEqual((s["how"], act(d)["pos"], s["to_ref"]["member"]), ("dry_any", [11.0, 0.0, 5.4], who))

    def test_dry_any_skips_a_high_point_for_a_lower_one_and_has_none_without_it(self):
        """After up (the air where it is): two dry points under 8 yd across, the main's trail 5 yd up (6.4 yd off) and
        Owenblade 3 yd up (6.7 yd off): dry_any takes Owenblade; without Owenblade it has none (HOLD)."""
        for blade in (True, False):
            p = Party(who=(HEAL,))
            on_land(p, TANK, pos=(9, 0, 3))
            under(p, HEAL, None, pos=(5, 0, -2))                       # breathes here: the air "here"
            p.round()
            under(p, TANK, None, pos=(9, 0, -1))                       # the main swims now
            if blade:
                on_land(p, "Owenblade", pos=(11, 0, 1))
            surface_start(self, p, HEAL, 19, (5, 0, -2))
            for _ in range(2):
                under(p, HEAL, 17, pos=(5, 0, -2))
                p.round()
            under(p, HEAL, 16, pos=(5, 0, -2))
            d = p.round()[HEAL]
            s = lines(p, HEAL)[-1]
            if blade:
                self.assertEqual((s["how"], act(d)["pos"], s["to_ref"]["member"]), ("dry_any", [11.0, 0.0, 1.0],
                                                                                    "Owenblade"))
            else:
                self.assertEqual((s["how"], d["action"], s["skipped"]["dry_any"]), ("none", None, "none"))


class LateStatusAtTheBank(unittest.TestCase):
    """review-small4-20261210 low 3, the reviewer's probe: deep water west of x -3, 3 yd of shallows (swimming,
    breathing), the bank from x 0; its way in ends at the bank edge (BANK_EDGE), the point before it 12 yd inland; it
    is stuck in deep water d yd west of BANK_EDGE; every round's status is read `age` s before the look (where it was
    then: it swims 4.7 yd a second toward its move). 930baf1: within 3 yd of the bank point with a status still read in
    deep water, the point was judged "there without air" and the next one sent (0.3 s late: 6 of 73 distances 9-45
    yd, 0.6 s: 5, 0.9 s: 8); now the verdict waits for a status read after it got there (surface_there): 0 of 73 (the
    whole sweep was run by hand; here the distances that failed)."""

    BANK_EDGE, INLAND = (0.5, 0.0, 20.4), (12.5, 0.0, 20.4)

    @staticmethod
    def zone(x):
        return "bank" if x >= 0.0 else "shallows" if x >= -3.0 else "deep"

    @staticmethod
    def step(pos, to, s):
        d2 = math.hypot(to[0] - pos[0], to[1] - pos[1])
        if d2 < 0.5:
            return list(pos), False
        f = min(1.0, s / d2)
        return [pos[0] + (to[0] - pos[0]) * f, pos[1] + (to[1] - pos[1]) * f, pos[2]], d2 <= s

    def run_at(self, d, age):
        p = Party(who=(HEAL,))
        under(p, TANK, None, pos=(-60, 20, 19.5))
        for pt in (self.INLAND, self.BANK_EDGE):
            on_land(p, HEAL, pos=pt)
            p.round()
        pos, bar = [self.BANK_EDGE[0] - d, 0.0, 19.2], 21.0
        under(p, HEAL, bar, pos=tuple(pos), age=age)
        for _ in range(40):
            p.round()
            to, prev, seen = p.dest.get(HEAL), list(pos), list(pos)
            if to is not None:
                pos, done = self.step(pos, to, DK_SWIM_YD)
                seen, _ = self.step(prev, to, DK_SWIM_YD * (1.0 - age))    # where the status was read
                if done:
                    p.dest.pop(HEAL, None)
            pos[2] = {"deep": 19.2, "shallows": 20.0, "bank": 20.4}[self.zone(pos[0])]
            z = self.zone(seen[0])
            if z == "deep":
                bar -= 1.0
                under(p, HEAL, max(bar, 0.0), pos=tuple(pos), age=age)
            elif z == "shallows":
                under(p, HEAL, None, pos=tuple(pos), age=age)
            else:
                on_land(p, HEAL, pos=tuple(pos), age=age)
            if bar <= 0 or any(r["breath"] == "ok" for r in lines(p, HEAL)):
                break
        return p, bar

    def test_the_bank_point_is_not_judged_on_a_status_from_before(self):
        for age, d in ((0.6, 29.0), (0.6, 30.0), (0.6, 31.0), (0.3, 16.5), (0.3, 30.5), (0.3, 44.5)):
            p, bar = self.run_at(d, age)
            surf = [r for r in lines(p, HEAL) if r["breath"] == "surface"]
            self.assertEqual([(r["how"], r["to"]) for r in surf], [("dry_own", [0.5, 0.0, 20.4])], (age, d))
            ok = [r for r in lines(p, HEAL) if r["breath"] == "ok"]
            self.assertTrue(ok and ok[0]["surfaced"] and bar > 0, (age, d))
            self.assertIn("surface_there", [json.loads(x).get("hold", "").split("/")[-1] for x in
                                            (p.tmp / "logs" / f"decide_{HEAL}.jsonl").read_text("utf-8").splitlines()],
                          (age, d))

    def test_there_without_air_on_a_status_read_after_it_got_there_is_still_no_progress(self):
        """Control (the 12-10 rock): at the point, a status read after it got there still drains: the next point."""
        p = Party(who=(HEAL,))
        for pt in ((40, 0, 1), (30, 0, 1)):
            on_land(p, HEAL, pos=pt)
            p.round()
        surface_start(self, p, HEAL, 19, (10, 0, -2))
        for x in (16, 22):
            under(p, HEAL, 17, pos=(x, 0, -2))
            p.round()
        under(p, HEAL, 16, pos=(29, 0, -2), age=0.4)                  # there, the status 0.4 s older than the look
        d = p.round()[HEAL]
        self.assertEqual((case(d), d["action"]), ("surface_there", None))
        under(p, HEAL, 15, pos=(29, 0, -2))                           # read after it got there: still no air
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [40.0, 0.0, 1.0]))

    def test_a_resend_of_the_same_point_keeps_when_it_got_there(self):
        """A slow status (2.2 s): the round it gets there the status predates the window (surface_unjudged: the same
        point again); that resend keeps there_t, so the verdict comes 3 s later on a status read after it."""
        p = Party(who=(HEAL,))
        for pt in ((40, 0, 1), (30, 0, 1)):
            on_land(p, HEAL, pos=pt)
            p.round()
        surface_start(self, p, HEAL, 19, (10, 0, -2))
        for x in (16, 22):
            under(p, HEAL, 17, pos=(x, 0, -2))
            p.round()
        under(p, HEAL, 17, pos=(29, 0, -2), age=2.2)
        t_there = p.now[0]
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_unjudged", [30.0, 0.0, 1.0]))
        self.assertEqual(p.guards[HEAL].memory[breath.EPISODE]["up"]["there_t"], t_there)
        for _ in range(2):
            under(p, HEAL, 15, pos=(29, 0, -2), age=2.2)
            self.assertEqual(case(p.round()[HEAL]), "surface_wait")
        under(p, HEAL, 14, pos=(29, 0, -2), age=2.2)                  # read 0.8 s after it got there
        d = p.round()[HEAL]
        self.assertEqual((case(d), act(d)["pos"]), ("surface_stalled", [40.0, 0.0, 1.0]))


# ---------- the incident: 2026-12-10 17:36-17:37 UTC, Menethil Harbor's north pier (Supervisor msg_d6a82e1f14ae) ----------
# Rebuilt from the live logs (read-only copies): logs/decide_Owen*.jsonl, logs/longmove.jsonl and the trails of
# data/guards/<member>.json. The ship Proudmore's Treasure docked at the north pier; longmove's ride_stage "leave" at
# 17:36:22.59 ([-3905.2, -585.8, 0.0]); all five guards' "observe end transport" at 17:36:23.57 (164 s aboard).
# Owentank was under water at once (MN_FELL; notice 59.7 s at 17:36:23.61), longmove's W5 halt took him to the surface
# where he breathed (MN_SURF, "ok" at 17:36:30.56), at 17:36:32.49 he drained again at MN_STUCK and never moved again:
# "stuck" at 17:36:42.59 (stage 1), stop_follow at 30 s left (17:37:02.59), then the live tree (main f297c2b) sent
# "surface (up)" 14 times and he drowned at 17:37:43. The other four: the first trail points after the ship (module 2
# records none aboard) put Owenheal and Owenblade at MN_PIER (17:36:23.28), 27.9 yd across and 7.5 yd above MN_STUCK; no
# breath line for any of them before 17:37:45 (dry; their swimming is not logged: dry ground at pier height assumed).
# Owenblade's trail (MN_ROAD) walks south-east off the pier from 17:36:32-34, 95.7 yd off at 17:36:42, 234 yd at
# 17:37:02. Owenheal / Owenfrost: "follow Owentank 39 / 50 / 62 / 75 / 96 yd" 17:36:23.69-17:36:35.64, then Owenlight
# as their main (Owentank away); Owenfrost's trail from 17:36:53 is on Owenblade's road 169-212 yd off. Owenlight's
# trail of that time is gone (the newest 100 points start at 17:53): taken with Owenblade (both at (-3752, -943) at
# 17:37:55). Owentank's own dry points before the ship are on map 1 (Theramore; MN_THERAMORE stands for them).
MN_FELL = (-3925.33, -576.89, -11.73)
MN_MID = (-3918.26, -576.25, -2.85)                # 17:36:29.29, his trail
MN_SURF = (-3915.6, -576.0, 0.5)
MN_STUCK = (-3915.6, -576.0, -1.9)
MN_PIER = (-3897.6, -597.33, 5.56)
MN_SHIP = (-3905.2, -585.8, 3.0)                   # aboard (the ride's "leave" point; the deck's height is not known)
MN_THERAMORE = [(-3830.0, -4520.0, 10.0), (-3840.0, -4530.0, 10.0)]
# Owenblade's trail, seconds after 17:36:00 (at MN_PIER until he left its 10 yd, between 32.3 and 34.3)
MN_ROAD = [(23.28, MN_PIER), (32.3, MN_PIER), (34.29, (-3897.45, -613.25, 5.25)), (36.29, (-3897.2, -627.21, 4.89)),
           (38.29, (-3891.46, -638.04, 6.75)), (40.29, (-3884.21, -650.69, 8.2)), (42.29, (-3877.12, -663.05, 8.25)),
           (44.3, (-3869.95, -675.55, 8.13)), (46.3, (-3862.71, -687.84, 8.3)), (48.3, (-3855.49, -699.76, 8.19)),
           (50.3, (-3849.14, -710.09, 8.4)), (52.3, (-3841.76, -722.4, 8.69)), (54.3, (-3835.16, -735.09, 8.75)),
           (56.3, (-3828.53, -748.32, 8.47)), (58.3, (-3822.16, -761.04, 8.25)), (60.31, (-3814.01, -772.36, 8.22)),
           (62.31, (-3804.1, -781.63, 9.01)), (64.31, (-3795.17, -791.62, 10.03)), (66.31, (-3792.72, -801.36, 10.12)),
           (69.31, (-3790.15, -815.15, 9.97)), (72.31, (-3787.55, -829.14, 10.21))]
# Owenheal / Owenfrost: yd from MN_STUCK on that road (their follow lines' distances to Owentank, Owenfrost's trail)
MN_HEAL_YD = [(23.28, 28.9), (35.6, 96.0), (38.6, 96.0), (53.3, 168.8), (59.31, 211.5), (72.31, 280.0)]


def _lerp(table, s):
    """Linear in s over [(s, value or point)], held at both ends."""
    if s <= table[0][0]:
        return table[0][1]
    for (s0, a), (s1, b) in zip(table, table[1:]):
        if s <= s1:
            f = (s - s0) / (s1 - s0)
            return a + (b - a) * f if isinstance(a, float) else tuple(x + (y - x) * f for x, y in zip(a, b))
    return table[-1][1]


def _road_at(yd):
    """The point of Owenblade's road MN_ROAD that lies `yd` from MN_STUCK (the road heads away from it)."""
    pts = [p for _s, p in MN_ROAD]
    for a, b in zip(pts, pts[1:]):
        da, db = math.dist(a, MN_STUCK), math.dist(b, MN_STUCK)
        if da <= yd <= db and db > da:
            f = (yd - da) / (db - da)
            return tuple(x + (y - x) * f for x, y in zip(a, b))
    return pts[0] if yd <= math.dist(pts[0], MN_STUCK) else pts[-1]


@mock.patch.object(breath, "UNSTUCK_FAILS", 99)     # these replay the surfacing ways themselves; the unstuck row
@mock.patch.object(breath, "UNSTUCK_STILL_S", 1e9)  # (2026-12-12) is tested in Table.test_row_unstuck
class Menethil20261210(unittest.TestCase):
    """Supervisor msg_d6a82e1f14ae: what small-4's tree does for Owentank with that day's data, one round a second from
    17:36:20.5. As it happened: nothing until 17:37:02 (stage 1, then stuck at stage 1: surfacing is due at 30 s left,
    W3), when every teammate is more than 100 yd off ("away", not "here": no dry_member point), he is the main himself
    (no dry_main trail), his own dry points are on map 1 (none on this map: from the deck he went straight into the
    water, and the tree does not run aboard), his last air is straight above (MN_SURF: "here"): up once, then none
    (HOLD). With the four still standing on the pier (as at 17:36:23-17:36:32) the first way is dry_member to them:
    7.5 yd up is within DRY_MEMBER_MAX_UP_YD (8; with 77c5a1d's 4 yd it was "high", then up); still aboard the docked
    ship (transport on) they are away and never a dry point (the merge rule: a ship's deck is not dry land)."""

    def replay(self, mates="as_happened", until=93.5):
        """-> (party, {s: Owentank's decision}); self.mate_yd {s: {teammate: yd from MN_STUCK}}. mates: "as_happened" (MN_ROAD, MN_HEAL_YD), "pier" (all four stay on
        dry ground at MN_PIER), "aboard" (all four stay at MN_PIER but aboard the ship)."""
        p = Party(who=(TANK,))
        for n in IDS_FIVE:
            p.set(n, auras=buffed(n))
        for pt in MN_THERAMORE:                                       # before the ship: dry ground on map 1
            for n in IDS_FIVE:
                on_land(p, n, pos=pt)
                p.party[n]["map"] = 1
            p.round()
        for n in IDS_FIVE:                                            # the crossing: aboard (the gate keeps memory)
            p.set(n, pos=MN_SHIP)
            p.party[n].update(transport=True, swimming=False, breath=None, status_age_s=0.2)
        p.round()
        p.now[0] += 160.0
        got, self.mate_yd = {}, {}
        s = 20.5
        while s <= until:
            if s < 23.5:                                              # still aboard
                for n in IDS_FIVE:
                    p.set(n, pos=MN_SHIP)
                    p.party[n].update(transport=True, swimming=False, breath=None, status_age_s=0.2)
            elif s < 30.5:                                            # under water, longmove's W5 halt to the surface
                under(p, TANK, 60.0 - (s - 23.5), pos=_lerp([(23.5, MN_FELL), (29.3, MN_MID), (30.5, MN_SURF)], s),
                      age=0.3)
            elif s < 32.5:
                under(p, TANK, None, pos=MN_SURF)                     # 17:36:30.56 "ok": it breathes at the surface
            else:
                under(p, TANK, max(0.0, 60.0 - (s - 32.5)), pos=MN_STUCK)
            if s >= 23.5:
                for n in ("Owenlight", "Owenblade", HEAL, FROST):
                    if mates == "as_happened":
                        at = (_road_at(_lerp(MN_HEAL_YD, s)) if n in (HEAL, FROST) else _lerp(MN_ROAD, s))
                        if n == "Owenlight":
                            at = (at[0] + 1.0, at[1], at[2])
                    else:
                        at = MN_PIER
                    on_land(p, n, pos=at)
                    if mates == "aboard":
                        p.party[n]["transport"] = True
                self.mate_yd[s] = {n: round(math.dist(p.party[n]["pos"], MN_STUCK), 1)
                                   for n in ("Owenlight", "Owenblade", HEAL, FROST)}
            got[s] = p.round()[TANK]
            s += 1.0
        return p, got

    def surface_lines(self, p):
        return [r for r in lines(p, TANK) if r["breath"] == "surface"]

    @NO_SHALLOW   # the stage-2 way as before (shallow water surfaces at stage 1: ShallowStuck)
    def test_as_it_happened_nothing_before_17_37_02_then_up_once_and_no_dry_point_known(self):
        p, got = self.replay()
        self.assertFalse([s for s, d in got.items() if s < 62.5 and case(d)], "stage 1 (and stuck at stage 1): no row")
        st = next(r for r in lines(p, TANK) if r["breath"] == "stuck")
        self.assertEqual((st["stage"], st["at"]), (1, list(MN_STUCK)))
        self.assertAlmostEqual(st["left_s"], 50.7, delta=1.0, msg="live 17:36:42.59: 50.7 s")
        self.assertEqual((case(got[62.5]), act(got[62.5])["do"]), ("unfollow", "stop_follow"),
                         "17:37:02: 30 s left, stuck (live: the same round)")
        self.assertTrue(all(yd > 100.0 for yd in self.mate_yd[62.5].values()), self.mate_yd[62.5])
        self.assertTrue(all(self.mate_yd[30.5][n] < 30.0 for n in ("Owenlight", "Owenblade")),
                        "Owenblade on the pier until ~17:36:32 (Owenheal / Owenfrost left from 17:36:24: 50 yd at 26.7)")
        self.assertEqual(min(s for s, yd in self.mate_yd.items() if all(v > 100.0 for v in yd.values())), 43.5,
                         "all four away from 17:36:43 (Owenblade's trail: 95.7 yd at 17:36:42.29, 110 at 17:36:44.30)")
        surf = self.surface_lines(p)
        self.assertEqual([(r["how"], r["why"]) for r in surf], [("up", "first"), ("none", "no_progress")])
        self.assertEqual(surf[0]["skipped"], {"dry_own": "none", "dry_member": "none", "dry_main": "none"})
        self.assertEqual(surf[1]["skipped"], {"dry_own": "none", "dry_member": "none", "dry_main": "none", "up": "tried",
                                              "air": "here", "dry_any": "none", "air_far": "here"})
        self.assertEqual(round(surf[0]["left_s"]), 29, "17:37:03: the first way (live: up too)")
        moves = [c[2] for c in p.games[TANK].acts() if c[1] == "move_to"]
        self.assertEqual(moves, [{"x": -3915.6, "y": -576.0, "z": 28.1}], "one up, then HOLD (live: 14 ups)")
        mem = p.guards[TANK].memory
        self.assertEqual({d["map"] for d in mem.get(breath.DRY) or []}, {1}, "its own dry points: map 1 only")
        self.assertEqual(mem[breath.AIR]["pos"], list(MN_SURF), "its last air straight above")

    @NO_SHALLOW   # the stage-2 way as before (shallow water surfaces at stage 1: ShallowStuck)
    def test_the_four_still_on_the_pier_dry_member_7_5_yd_up(self):
        """As at 17:36:23-17:36:32, the four on dry ground at MN_PIER when his surfacing is due: the first way is the
        point where they stand, not up."""
        p, got = self.replay(mates="pier", until=64.5)
        self.assertEqual(case(got[62.5]), "unfollow")
        self.assertEqual((case(got[63.5]), act(got[63.5])["pos"]), ("surface_first", list(MN_PIER)))
        first = self.surface_lines(p)[0]
        self.assertEqual((first["how"], first["to_ref"]["source"], first["to_ref"]["yd"], first["to_ref"]["yd_2d"],
                          first["skipped"]), ("dry_member", "member", 28.9, 27.9, {"dry_own": "none"}))
        self.assertGreater(first["reach_yd"], 28.9)
        self.assertAlmostEqual(MN_PIER[2] - MN_STUCK[2], 7.46, places=2)
        with mock.patch.object(breath, "DRY_MEMBER_MAX_UP_YD", breath.DRY_MAX_UP_YD):    # 77c5a1d's 4 yd for them
            p, got = self.replay(mates="pier", until=64.5)
        first = self.surface_lines(p)[0]
        self.assertEqual((first["how"], first["skipped"]["dry_member"]), ("up", "high"))

    def test_the_four_aboard_the_docked_ship_are_no_dry_point(self):
        """The same place, but still aboard (transport on): away for his guard, never a dry point (a ship's deck is not
        dry land, Supervisor msg_d6a82e1f14ae / msg_314d55adc34e)."""
        p, got = self.replay(mates="aboard", until=64.5)
        first = self.surface_lines(p)[0]
        self.assertEqual((first["how"], first["skipped"]["dry_member"]), ("up", "none"))


IDS_FIVE = (TANK, HEAL, FROST, "Owenlight", "Owenblade")


def _gate_without_transport():
    """The gate missing a transport flag: its transport check left out of the chain (decide/gate.py first_stop), so
    the tree runs aboard and the bookkeeping's own aboard checks are what keeps the deck out."""
    from decide import gate
    real = gate.first_stop
    chain = tuple(x for x in gate.CHAIN if x is not gate.transport)
    return mock.patch.object(gate, "first_stop", lambda guard, info, now: real(guard, info, now, chain=chain))


class DeckNoDryLand(unittest.TestCase):
    """The hard rule after small-3 and small-4 (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a): a ship's deck, docked
    or sailing, never counts as dry land, and no dry or air point is kept while aboard (review-small4-followup2-20261210
    merge items 3 and 6). A member aboard is away for every other guard (decide/context.py _area: the indicators'
    transport flag), so it is no dry_member point, no main (another one is the main here) and leaves no dry_main trail;
    the guard's own tree does not run aboard (decide/gate.py transport), so it keeps no own dry or air point there.
    breath.aboard says the same in the bookkeeping itself (the indicators' flag or the member's own status's)."""

    DECK, PIER, LAND = (100.0, 0.0, 5.0), (95.0, -6.0, 5.0), (60.0, 0.0, 1.0)

    def contexts(self, p):
        """-> (the round's decisions, the Contexts the guards built in it)."""
        from decide import context, runner
        seen, real = [], context.Context

        def grab(*a, **kw):
            seen.append(real(*a, **kw))
            return seen[-1]
        with mock.patch.object(runner, "Context", grab):
            got = p.round()
        return got, seen

    def test_a_main_aboard_the_docked_ship_is_away_no_main_and_leaves_no_trail_point(self):
        p = Party(who=(HEAL,))
        p.set(HEAL, auras=buffed(HEAL))
        for n in ("Owenlight", "Owenblade", FROST):
            on_land(p, n, pos=(55.0, 5.0, 1.0))
        for _ in range(4):
            on_land(p, HEAL, pos=self.LAND)
            on_land(p, TANK, pos=self.DECK)                            # on the deck: swimming false, a fresh status
            p.party[TANK]["transport"] = True                          # docked: the flag is on all the same
            _d, seen = self.contexts(p)
            c = seen[-1]
            self.assertIn(TANK, c.away, "context.py _area: aboard = not here")
            self.assertEqual(c.members[TANK]["state"], "away")
            self.assertNotEqual((c.main or {}).get("name"), TANK, "another one is the main here")
            self.assertNotIn(TANK, [r["member"] for _q, r in breath.dry_member(c, list(self.LAND))])
        mem = p.guards[HEAL].memory
        self.assertFalse([q for q in mem.get(breath.MAIN_DRY) or [] if q.get("who") == TANK], "no point of the deck")
        self.assertFalse([q for q in mem.get(breath.MAIN_DRY) or [] if math.dist(q["pos"], self.DECK) < 1.0])
        for _ in range(2):                                             # off the ship onto the pier: the trail goes on
            on_land(p, HEAL, pos=self.LAND)
            on_land(p, TANK, pos=self.PIER)
            p.party[TANK]["transport"] = False
            _d, seen = self.contexts(p)
        self.assertEqual(seen[-1].main["name"], TANK, "control: the main again")
        self.assertEqual([(q["pos"], q["who"]) for q in mem[breath.MAIN_DRY] if q.get("who") == TANK],
                         [(list(self.PIER), TANK)])

    def test_keep_main_dry_asks_both_flags(self):
        """The function itself (through module 2 a main aboard is away): the indicators' flag or its own status's."""
        from types import SimpleNamespace

        def ctx(ind=None, col=None):
            me = {"state": "alive", "pos": [5.0, 0.0, 1.0], "map": 0}
            return SimpleNamespace(name=HEAL, my=me, main={"name": TANK, "pos": list(self.DECK)}, now=1000.0, memory={},
                                   members={HEAL: me, TANK: {"state": "alive", "pos": list(self.DECK), "map": 0,
                                                             "transport": ind}},
                                   collected={HEAL: {}, TANK: {"swimming": False, "status_age_s": 0.2, "transport": col}},
                                   info={"source": {"ts": 1000.0}}, flags={})
        for ind, col in ((None, None), (False, False), (False, None), (None, False)):
            c = ctx(ind, col)
            breath._keep_main_dry(c)
            self.assertEqual([q["pos"] for q in c.memory[breath.MAIN_DRY]], [list(self.DECK)], ("control", ind, col))
        for ind, col in ((True, None), (None, True), (True, True), (True, False), (False, True)):
            c = ctx(ind, col)
            breath._keep_main_dry(c)
            self.assertEqual(c.memory.get(breath.MAIN_DRY) or [], [], (ind, col))

    def test_no_own_dry_or_air_point_on_a_deck_also_when_the_gate_misses_the_flag(self):
        for missed in (False, True):
            p = Party(who=(HEAL,))
            p.set(HEAL, auras=buffed(HEAL))
            on_land(p, HEAL, pos=self.LAND)
            p.round()
            mem = p.guards[HEAL].memory
            self.assertEqual(([q["pos"] for q in mem[breath.DRY]], mem[breath.AIR]["pos"]),
                             ([list(self.LAND)], list(self.LAND)), "control: on land")
            with (_gate_without_transport() if missed else contextlib.nullcontext()):
                for _ in range(3):
                    on_land(p, HEAL, pos=self.DECK)
                    p.party[HEAL]["transport"] = True
                    d = p.round()[HEAL]
                    if not missed:
                        self.assertEqual((d["by"], d["observe"]), ("observe", "transport"))
            self.assertEqual(([q["pos"] for q in mem[breath.DRY]], mem[breath.AIR]["pos"]),
                             ([list(self.LAND)], list(self.LAND)), ("no point on the deck", missed))
            on_land(p, HEAL, pos=self.PIER)                            # off the ship: points again
            p.party[HEAL]["transport"] = False
            p.round()
            self.assertEqual(([q["pos"] for q in mem[breath.DRY]][-1], mem[breath.AIR]["pos"]),
                             (list(self.PIER), list(self.PIER)), ("control: off the ship", missed))

    def test_aboard_asks_both_flags(self):
        """breath.aboard: this character (its indicators' flag or its own status's) or a member (the same two)."""
        from types import SimpleNamespace
        for my, me in ((None, None), (False, False), (True, None), (None, True), (True, True)):
            c = SimpleNamespace(name=HEAL, my={"transport": my}, me={"transport": me}, members={}, collected={})
            self.assertIs(breath.aboard(c), bool(my or me), (my, me))
        for ind, col in ((None, None), (False, False), (True, None), (None, True), (True, True)):
            c = SimpleNamespace(name=HEAL, my={}, me={}, members={TANK: {"transport": ind}},
                                collected={TANK: {"transport": col}})
            self.assertIs(breath.aboard(c, TANK), bool(ind or col), (ind, col))
        c = SimpleNamespace(name=HEAL, my={}, me={}, members={}, collected={})
        self.assertIs(breath.aboard(c, TANK), False, "a member not known")

    def test_the_wait_is_not_ashore_on_a_deck(self):
        """small-4 B's wait (its decision record's shore_wait, what longmove's _shore_back trusts): "ashore" only out of
        the water and not aboard. With the gate the tree does not run on the deck (no record of a wait at all); a gate
        that missed the flag gets ashore false; the same rounds on land: true (control)."""
        for deck, missed in ((False, False), (True, True), (True, False)):
            p = Party(who=(HEAL,))
            p.set(HEAL, auras=buffed(HEAL))
            p.set(TANK, auras=buffed(TANK))
            main = (-2.0, 0.0, 0.0)
            for pt in ((30.0, 0.0, 2.0), (12.0, 0.0, 1.0)):
                on_land(p, HEAL, pos=pt)
                under(p, TANK, None, pos=main)
                p.round()
            for left in range(60, 28, -1):
                under(p, HEAL, left, pos=(5, 0, -10))
                under(p, TANK, None, pos=main)
                p.round()
            under(p, HEAL, 29, state="recovering", pos=(8, 0, 0))
            under(p, TANK, None, pos=main)
            p.round()
            got = []
            with (_gate_without_transport() if missed else contextlib.nullcontext()):
                for _ in range(3):
                    on_land(p, HEAL, pos=(38.0, 0.0, 2.0))
                    p.party[HEAL]["transport"] = deck                  # a docked ship's deck beside the bank
                    under(p, TANK, None, pos=main)
                    d = p.round()[HEAL]
                    rec = json.loads((p.tmp / "out" / f"{HEAL}.json").read_text(encoding="utf-8"))
                    got.append((d["by"], (rec.get("shore_wait") or {}).get("ashore")))
            if not deck:
                self.assertEqual(got, [(f"{HEAL}/B_out_of_combat/follow_main", True)] * 3, "control: ashore")
            elif missed:
                self.assertEqual(got, [(f"{HEAL}/B_out_of_combat/follow_main", False)] * 3, "on the deck: not ashore")
            else:
                self.assertEqual(got, [("observe", None)] * 3, "the gate: the tree does not run")




# small-3's group 5 (review-small3-followup2-20261210 Details, "要哪些测试" 5; review-small3-followup4-20261210 merge
# item 4), with small-4's breath.due() and dry ways: one handed to the guards by longmove (deck_handoff: in the water
# beside the docked ship, his transport flag off, swimming, his bar draining) while the other four stand on its deck
# (their flag on). The ship as on 2026-12-10 02:09 at Auberdine (longmove/tests/test_engine.py AUB_DOCK, DECK_DZ 3,
# UNDER_Z -2.2); the pier's boards he walked in on are made up (the live route swam the shore).
SHIP_AT = (6400.7, 805.6, 0.0)
SHIP_DECK = [(SHIP_AT[0] + dx, SHIP_AT[1], SHIP_AT[2] + 3.0) for dx in (-3.0, -1.5, 0.0, 1.5)]
SHIP_BESIDE = (6392.0, 806.0, -2.2)                 # in the water under the hull's side: 8.7 yd across, 5.2 below a deck
SHIP_PIER = [(6395.0, 770.0, 1.0), (6397.0, 780.0, 1.0), (6398.0, 788.0, 1.0)]   # his way in, dry


class BesideTheShip(unittest.TestCase):
    """small-3's group 5 after the merge with small-4. In the water beside the docked ship, the four on its deck: it
    surfaces at 30 s left once stuck 10 s, else at 20 s (breath.due), to real dry ground (its own way in on the pier:
    dry_own), never to the deck or anyone on it (they are away, decide/context.py _area: dry_member none; the main
    aboard is no main here: dry_main none). Ashore with the main on the deck, small-4 B's "the main is still in the
    water: wait ashore" does not hold (the main is not in the water: no shore_wait), the follow wait ends ("dry"), and
    the healer's and the mage's b_follow do not take it back into the water beside the ship: with the three of the lead
    chain (common/config.json lead_order) aboard there is no main here at all ("no main": nothing sent); with
    Owenlight ashore he is the main and it follows him on dry ground."""

    def party(self, who, walked_in=True, aboard=True):
        """`who` walked in along the pier (or not), then the four board: on the deck with their flag on (aboard False:
        the same places, the flag off). -> the party."""
        p = Party(who=(who,))
        for n in IDS_FIVE:
            p.set(n, auras=buffed(n))
        for k, pt in enumerate(SHIP_PIER if walked_in else ()):
            for j, n in enumerate([who] + [n for n in IDS_FIVE if n != who]):
                on_land(p, n, pos=(pt[0] + 1.5 * j, pt[1], pt[2]))      # `who` on the boards' points themselves
            p.round()
        self.deck(p, who, aboard)
        return p

    def deck(self, p, who, aboard=True):
        for n, at in zip([n for n in IDS_FIVE if n != who], SHIP_DECK):
            on_land(p, n, pos=at)
            p.party[n]["transport"] = aboard

    def hold_under(self, p, who, frm, to, pos=lambda k: SHIP_BESIDE):
        """Rounds with `left` from frm down to `to` + 1 beside the hull (pos(k): where, k from 0); -> the decisions."""
        out = []
        for k, left in enumerate(range(frm, to, -1)):
            under(p, who, left, pos=pos(k))
            self.deck(p, who)
            out.append(p.round()[who])
        return out

    def no_deck_move(self, p, who):
        deck = [c[2] for c in p.games[who].acts() if c[1] == "move_to"
                and any(math.dist((c[2]["x"], c[2]["y"], c[2]["z"]), q) < 2.0 for q in SHIP_DECK)]
        self.assertEqual(deck, [], f"{who}: no move onto the deck")

    def test_stuck_at_30_s_left_it_walks_its_way_in_never_to_the_deck(self):
        for who in (HEAL, FROST, "Owenblade"):
            p = self.party(who)
            before = self.hold_under(p, who, 60, 30)                 # 60 .. 31 s left: stage 1, the tree as usual
            self.assertFalse([d for d in before if case(d)], who)
            under(p, who, 30, pos=SHIP_BESIDE)
            self.deck(p, who)
            d = p.round()[who]
            self.assertEqual((case(d), act(d).get("do")), ("unfollow", "stop_follow"), (who, "30 s left, stuck 10 s"))
            under(p, who, 29, pos=SHIP_BESIDE)
            self.deck(p, who)
            d = p.round()[who]
            s = lines(p, who)[-1]
            self.assertEqual((case(d), act(d)["pos"], s["how"], s["to_ref"]["source"]),
                             ("surface_first", list(SHIP_PIER[-1]), "dry_own", "own_dry"), who)
            self.assertNotIn("skipped", s, who)
            self.no_deck_move(p, who)

    def test_swimming_about_it_surfaces_at_20_s_left(self):
        for who in (HEAL, "Owenblade"):
            p = self.party(who)
            zig = lambda k: (SHIP_BESIDE[0] - 2.0 * (k % 3), SHIP_BESIDE[1], SHIP_BESIDE[2])   # noqa: E731  not stuck
            before = self.hold_under(p, who, 60, 20, pos=zig)
            self.assertFalse([d for d in before if case(d)], (who, "not stuck: nothing at 30 s"))
            under(p, who, 20, pos=SHIP_BESIDE)
            self.deck(p, who)
            self.assertEqual(case(p.round()[who]), "unfollow", who)
            under(p, who, 19, pos=SHIP_BESIDE)
            self.deck(p, who)
            d = p.round()[who]
            self.assertEqual((case(d), act(d)["pos"], lines(p, who)[-1]["how"]),
                             ("surface_first", list(SHIP_PIER[-1]), "dry_own"), who)
            self.no_deck_move(p, who)

    def test_no_way_in_of_its_own_the_deck_is_no_dry_member(self):
        """Without its own dry points (it swam in): the four on the deck are no dry_member point and the main aboard
        leaves no dry_main trail: up first. Control: the same places with the flag off: the deck is taken
        (dry_member, 5.2 yd up is within DRY_MEMBER_MAX_UP_YD); the four ashore on the pier: their point."""
        for aboard, want in ((True, ("up", {"dry_own": "none", "dry_member": "none", "dry_main": "none"})),
                             (False, ("dry_member", {"dry_own": "none"}))):
            p = self.party(HEAL, walked_in=False, aboard=aboard)
            for left in range(60, 19, -1):
                under(p, HEAL, left, pos=SHIP_BESIDE)
                self.deck(p, HEAL, aboard)
                p.round()
            s = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
            self.assertEqual((s["how"], s["skipped"]), want, aboard)
            if aboard:
                self.no_deck_move(p, HEAL)
            else:
                self.assertEqual((s["to"][2], s["to_ref"]["source"]), (3.0, "member"), "control: the deck")
        p = self.party(HEAL, walked_in=False)
        for left in range(60, 19, -1):
            under(p, HEAL, left, pos=SHIP_BESIDE)
            for n in ("Owenlight", "Owenblade", FROST, TANK):
                on_land(p, n, pos=SHIP_PIER[-1])                      # all four ashore on the pier
                p.party[n]["transport"] = False
            p.round()
        s = next(r for r in lines(p, HEAL) if r["breath"] == "surface")
        self.assertEqual((s["how"], s["to"], s["to_ref"]["source"]), ("dry_member", list(SHIP_PIER[-1]), "member"),
                         "control: the four ashore")

    def ashore(self, who, lead_ashore=False):
        """Surfaced to the pier (as in the stuck test), then on the pier, its bar gone; the main on the deck. ->
        (party, the call count when it stood ashore, the decisions of 10 rounds ashore)."""
        p = self.party(who)
        self.hold_under(p, who, 60, 30)
        for left in (30, 29):
            under(p, who, left, pos=SHIP_BESIDE)
            self.deck(p, who)
            p.round()
        under(p, who, 35, state="recovering", pos=(6397.5, 792.0, 0.0))   # at the surface by the pier
        self.deck(p, who)
        p.round()
        ok = lines(p, who)[-1]
        self.assertEqual((ok["breath"], ok["follow_wait"]), ("ok", True), who)
        self.assertNotIn("main_wet", ok, f"{who}: the main on the deck is not in the water")
        n0 = len(p.games[who].acts())
        out = []
        for k in range(10):
            on_land(p, who, pos=SHIP_PIER[-1])
            self.deck(p, who)
            if lead_ashore:
                on_land(p, "Owenlight", pos=SHIP_PIER[0])
                p.party["Owenlight"]["transport"] = False
            out.append(p.round()[who])
        return p, n0, out

    def test_ashore_with_the_main_on_the_deck_no_wait_and_no_way_back_into_the_water(self):
        for who in (HEAL, FROST):
            p, n0, _out = self.ashore(who)
            ev = [r["breath"] for r in lines(p, who)]
            self.assertNotIn("shore_wait", ev, f"{who}: the main on the deck is not in the water")
            self.assertEqual(ev[-1], "dry", f"{who}: the follow wait is over on the pier")
            self.assertNotIn("main_wait_s", lines(p, who)[-1], who)
            self.assertFalse([c for c in p.games[who].acts()[n0:] if c[1] in ("follow", "move_to")],
                             f"{who}: no main here (Owentank, Owenlight, Owenblade aboard): nothing sent")
            rec = json.loads((p.tmp / "out" / f"{who}.json").read_text(encoding="utf-8"))
            self.assertNotIn("shore_wait", rec, who)

    def test_ashore_with_owenlight_on_the_pier_it_follows_him_on_dry_ground(self):
        for who in (HEAL, FROST):
            p, n0, _out = self.ashore(who, lead_ashore=True)
            sent = [c for c in p.games[who].acts()[n0:] if c[1] in ("follow", "move_to")]
            self.assertTrue(sent, who)
            self.assertTrue(all(c[1] == "follow" and c[2]["target"] == p.party["Owenlight"]["id"] for c in sent),
                            (who, sent))


@mock.patch.object(breath, "UNSTUCK_FAILS", 99)     # these replay the surfacing ways themselves; the unstuck row
@mock.patch.object(breath, "UNSTUCK_STILL_S", 1e9)  # (2026-12-12) is tested in Table.test_row_unstuck
class AirPointMap(unittest.TestCase):
    """Supervisor msg_8cbe952e2525 (review-small4-followup2-20261210 low 3, the reviewer's probe_airmap.py): the last
    point with air carries the map it was taken on, and air / air_far (and every dry way) take only a point of the
    member's current map, both known. An older point without "map" (or one taken while the map was not known) counts
    as of a map not known and is never taken: it cannot be told apart from one of another map. The probe: the five
    on map 1 at Theramore, aboard (the gate keeps the memory), then Owentank in deep water under the Menethil pier
    (map 0) with 60 s of air, the four more than 100 yd off: up once, then air_far every 3 s toward the Theramore
    point 3,954 yd off. Now: up once, then nothing known (HOLD; with that day's data no way is left, as b683005)."""

    FAR = (-3760.0, -700.0, 5.0)                      # the four on the road, more than AREA_YD (100) off on map 0

    def menethil(self, until_left=1):
        p = Party(who=(TANK,))
        for n in IDS_FIVE:
            p.set(n, auras=buffed(n))
        for pt in MN_THERAMORE:
            for n in IDS_FIVE:
                on_land(p, n, pos=pt)
                p.party[n]["map"] = 1
            p.round()
        for n in IDS_FIVE:
            p.set(n, pos=MN_SHIP)
            p.party[n].update(transport=True, swimming=False, breath=None, status_age_s=0.2)
        p.round()
        p.now[0] += 160.0
        for n in IDS_FIVE:
            p.party[n].update(transport=False, map=0)
        for left in range(60, until_left - 1, -1):
            under(p, TANK, float(left), pos=MN_FELL)
            p.party[TANK]["map"] = 0
            for n in IDS_FIVE[1:]:
                on_land(p, n, pos=self.FAR)
                p.party[n]["map"] = 0
            p.round()
        return p

    def test_the_theramore_air_point_is_no_way_at_menethil(self):
        p = self.menethil()
        mem = p.guards[TANK].memory
        self.assertEqual((mem[breath.AIR]["pos"], mem[breath.AIR]["map"]), (list(MN_THERAMORE[-1]), 1))
        moves = [c[2] for c in p.games[TANK].acts() if c[1] == "move_to"]
        self.assertEqual(moves, [{"x": MN_FELL[0], "y": MN_FELL[1], "z": round(MN_FELL[2] + breath.UP_YD, 2)}],
                         "one up, no move_to toward Theramore (c9f5b8c..6e7d36c: air_far every 3 s, 3,954 yd)")
        surf = [r for r in lines(p, TANK) if r["breath"] == "surface"]
        self.assertEqual([(r["how"], r["why"]) for r in surf], [("up", "first"), ("none", "no_progress")])
        self.assertEqual((surf[1]["skipped"]["air"], surf[1]["skipped"]["air_far"]), ("map", "map"))

    def test_on_its_own_map_the_air_point_counts(self):
        """Control: the same rounds with the last air on map 0 (the Theramore points read as map 0): air_far to it."""
        p = Party(who=(TANK,))
        for n in IDS_FIVE:
            p.set(n, auras=buffed(n))
        under(p, TANK, None, pos=(MN_FELL[0] + 60.0, MN_FELL[1], 0.5))  # breathed 60 yd east, map 0
        p.round()
        for left in range(29, 9, -1):
            under(p, TANK, float(left), pos=MN_FELL)
            for n in IDS_FIVE[1:]:
                on_land(p, n, pos=self.FAR)
            p.round()
        surf = [r for r in lines(p, TANK) if r["breath"] == "surface"]
        self.assertEqual([(r["how"], r["to"]) for r in surf if r["how"] in ("air", "air_far")][:1],
                         [("air_far", [-3865.3, -576.9, 0.5])], surf)                     # the line rounds to 0.1

    def test_target_asks_both_maps(self):
        from types import SimpleNamespace

        def target(how, air_map="none", my_map=0):
            air = {"pos": [40.0, 0.0, 0.0], "t": 990.0}
            if air_map != "none":
                air["map"] = air_map                                  # "none": an older point without "map"
            c = SimpleNamespace(name=TANK, my={"pos": [0.0, 0.0, 0.0], "map": my_map}, now=1000.0,
                                memory={breath.AIR: air})
            return breath._target(c, how, [0.0, 0.0, 0.0], {"left_s": 25.0}, {})
        for how in ("air", "air_far"):
            self.assertEqual(target(how, 0)[0], [40.0, 0.0, 0.0], (how, "control: the same map"))
            for air_map, my_map in ((1, 0), ("none", 0), (None, 0), (0, None), (None, None), ("none", None)):
                self.assertEqual(target(how, air_map, my_map), (None, "map"), (how, air_map, my_map))

    def test_the_air_point_is_kept_with_its_map(self):
        p = Party(who=(HEAL,))
        under(p, HEAL, None, pos=(5.0, 0.0, 0.5))
        p.round()
        self.assertEqual(p.guards[HEAL].memory[breath.AIR]["map"], 0)
        under(p, HEAL, None, pos=(6.0, 0.0, 0.5))
        p.party[HEAL]["map"] = 1
        p.round()
        self.assertEqual((p.guards[HEAL].memory[breath.AIR]["pos"], p.guards[HEAL].memory[breath.AIR]["map"]),
                         ([6.0, 0.0, 0.5], 1))

    def test_a_dry_trail_needs_this_map_known(self):
        from types import SimpleNamespace

        def own(points, my_map=0):
            c = SimpleNamespace(name=HEAL, my={"pos": [0.0, 0.0, 0.0], "map": my_map}, now=1000.0,
                                memory={breath.DRY: points})
            return [q for q, _r in breath.dry_own(c, [0.0, 0.0, 0.0])]
        pt = {"pos": [20.0, 0.0, 1.0], "map": 0, "t": 990.0}
        self.assertEqual(own([pt]), [[20.0, 0.0, 1.0]], "control")
        self.assertEqual(own([pt], my_map=1), [], "another map")
        self.assertEqual(own([pt], my_map=None), [], "this map not known")
        self.assertEqual(own([{"pos": [20.0, 0.0, 1.0], "t": 990.0}], my_map=None), [], "neither known")
        self.assertEqual(own([{"pos": [20.0, 0.0, 1.0], "t": 990.0}]), [], "an older point without map")


if __name__ == "__main__":
    unittest.main()
