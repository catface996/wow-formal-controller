"""Out of combat: a server follow the guard believes on but that does not move the character is sent again at once
(Supervisor msg_e36503f2ceac B; shared.follow_stalled, the row B_out_of_combat/follow_stalled of the healer and the
mage, before follow_main).

Live 2026-12-10 00:39:40-00:39:43, Thunder Axe Fortress (Desolace): the five stood on one point (-347.3, 1762.8,
138.4); Owenheal's guard believed its follow on Owentank on, yet Owenheal had not moved for 447 s (the follow had
silently ended; within 5 yd of a standing main nothing is re-sent). 00:39:40.82 longmove's first step sent Owentank
toward (-339.3, 1733.0, 140.1); his trail: 13.9 yd off at 00:39:42.99, 28.4 yd at 00:39:44.99 (7.2 yd/s, so he set
off about 00:39:41.05). 00:39:42.31 the guard re-sent "Owentank 6 yd, not moving 447 s" (follow_main: the 3 s
stand-still in the 5-10 yd band was long over), which did not move Owenheal either; 00:39:43.27 the fight began
(stop_follow). follow_stalled adds what the old rule does not: within FOLLOW_STALL_S of a main walking off it follows
again, also within 5 yd of a walking main and before the 3 s stand-still, and while still stalled every
FOLLOW_STALL_S instead of every REFOLLOW_S. A working follow (the follower moves within about a second) sends nothing
more: the replay of the 12-04 walks (data/observe/rounds-1312 / -1525) gave 26 and 13 follows old and new, and the
recorded 1 s lag is pinned below. When the re-sends do not move it either (Supervisor msg_533b728c48fc,
review-small2-20261210 item 2): after FOLLOW_STALL_TRIES re-sends without a step the follow counts as refused and
b_follow's refused branch walks to where the main stands (TheFollowNeverMovesIt, AtLongmovesStart). A stall within
FOLLOW_REFUSED_HERE_YD of where the follow was counted so before walks at once, without the re-sends (Supervisor
msg_19a5fe3bbf60, review-small2-followup-20261210 item 3: RefusedHereBefore).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import math
import unittest
from unittest import mock

from decide.tests import test_mage as TM
from decide.tests.test_healer import Sim, act, mob
from decide.trees import shared as S

START = (-347.3, 1762.8, 138.4)
STEP = (-339.3, 1733.0, 140.1)      # longmove's first step, 31 yd


def along(frm, to, yd):
    d = math.dist(frm, to)
    return tuple(a + (b - a) * min(1.0, yd / d) for a, b in zip(frm, to))


def follows(d):
    a = d["action"] or {}
    return (d["by"].split("/", 1)[1], a.get("why")) if a.get("do") == "follow" else None


def standing_follower(sim=Sim, at=START, stood_s=440):
    """Everybody on one point, the follow sent (0 yd) and believed on since, stood_s without a step."""
    s = sim()
    for n in s.party:
        s.set(n, pos=at)
    d = s.round()
    assert act(d).get("do") == "follow", d["by"]
    s.now[0] += stood_s
    for _ in range(3):
        d = s.round()
        assert d["action"] is None, d["by"]
    return s


class TheStart_00_39_40(unittest.TestCase):
    def test_the_start_as_it_was(self):
        """Owentank walks off at 7.2 yd/s; the follow does not move Owenheal. 00:39:42 the old rule's follow (it
        stood 447 s), then, still stalled, follow_stalled every 2 s (the old rule: every 3 s beyond 10 yd)."""
        s = standing_follower()
        out = []
        for yd in (0.0, 6.0, 13.9, 21.1, 28.3, 31.0, 31.0):   # 00:39:41.3 .. 00:39:47.3, read per round
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(follows(s.round()))
        self.assertIsNone(out[0])
        self.assertEqual(out[1][0], "B_out_of_combat/follow_main")      # 00:39:42.31 as live
        self.assertIn("6 yd, not moving", out[1][1])
        self.assertIsNone(out[2], "sent 1 s ago: the window has not passed")
        self.assertEqual(out[3][0], "B_out_of_combat/follow_stalled")   # 00:39:44.3; the old rule: 00:39:45.3
        self.assertIn("the follow does not move it", out[3][1])
        self.assertIsNone(out[4])
        self.assertEqual(out[5][0], "B_out_of_combat/follow_stalled")
        self.assertEqual(s.party["Owenheal"]["pos"], list(START))

    def test_within_5_yd_of_a_walking_main_it_does_not_wait(self):
        """The main walks off slowly (2.2 yd a round): the old rule held within 5 yd and waited for the 3 s
        stand-still after; now the follow goes again 2 s after he set off, and every 2 s while it still stands."""
        s = standing_follower()
        out = []
        for yd in (0.0, 2.2, 4.4, 6.6, 8.8):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(follows(s.round()))
        self.assertEqual([o and o[0] for o in out],
                         [None, None, "B_out_of_combat/follow_stalled", None, "B_out_of_combat/follow_stalled"])
        self.assertIn("Owentank 4 yd", out[2][1])

    def test_it_walked_until_a_second_ago(self):
        """Walking behind the main, the follow ends silently; the main walks on at 2.5 yd a round: the old rule
        waited REFOLLOW_S of standing (the follower had just moved), the new one follows again 2 s after it stopped."""
        s = standing_follower()
        for i in range(1, 4):                          # both walk 3 yd a round, the healer 3 yd behind
            s.set("Owenheal", pos=along(START, STEP, 3.0 * i))
            s.set("Owentank", pos=along(START, STEP, 3.0 * i + 3))
            self.assertIsNone(s.round()["action"])
        here = 9.0
        out = []
        for k in range(1, 4):                          # the healer stands at 9 yd, the main walks on
            s.set("Owentank", pos=along(START, STEP, here + 3 + 2.5 * k))
            out.append(follows(s.round()))
        self.assertEqual([o and o[0] for o in out], [None, "B_out_of_combat/follow_stalled", None])


class AWorkingFollowSendsNothingMore(unittest.TestCase):
    def test_the_recorded_one_second_lag(self):
        """data/observe/rounds-1312.jsonl k 480-486 (2026-12-04 13:20): Owentank 12.3 yd in one round while both
        followers stood, then they walked 4.5 and 8.5 yd and stood 2.5 yd behind him: no follow_stalled (with
        FOLLOW_REACT_S 0 it would have fired at 482)."""
        tank0, tank1 = (-6038.6, 43.6, 407.1), (-6026.5, 45.9, 406.7)
        heal0 = along(tank0, (-6060.0, 43.6, 407.1), 2.5)
        s = standing_follower(at=heal0, stood_s=0)
        s.set("Owentank", pos=tank0)
        for _ in range(3):
            self.assertNotEqual(follows(s.round()) and follows(s.round())[0], "B_out_of_combat/follow_stalled")
        moves = [(tank1, heal0), (tank1, along(heal0, tank1, 4.5)), (tank1, along(heal0, tank1, 13.0)),
                 (tank1, along(heal0, tank1, 13.0)), (tank1, along(heal0, tank1, 13.0))]
        out = []
        for t, h in moves:
            s.set("Owentank", pos=t)
            s.set("Owenheal", pos=h)
            out.append(follows(s.round()))
        self.assertNotIn("B_out_of_combat/follow_stalled", [o and o[0] for o in out])

    def test_walking_behind_the_main_nothing(self):
        s = standing_follower(stood_s=0)
        for i in range(1, 12):
            s.set("Owenheal", pos=along(START, STEP, 2.5 * i))
            s.set("Owentank", pos=along(START, STEP, 2.5 * i + 4))
            self.assertIsNone(s.round()["action"])


class Limits(unittest.TestCase):
    def walk_off(self, main_yd, me_yd, s=None):
        """The main, standing, walks main_yd in the first second of the window, then 2 yd more; the follower moves
        me_yd in the window (A: the window's start, B: FOLLOW_REACT_S before C, C: judged)."""
        s = s or standing_follower()
        s.set("Owentank", pos=START)
        self.assertIsNone(s.round()["action"])        # A
        s.set("Owentank", pos=along(START, STEP, main_yd))
        self.assertIsNone(s.round()["action"])        # B
        s.set("Owentank", pos=along(START, STEP, main_yd + 2.0))   # within 5 yd, still walking: the old rule holds
        s.set("Owenheal", pos=along(START, (-400.0, 1762.8, 138.4), me_yd))
        return follows(s.round())                     # C

    def test_main_2_yd_and_follower_below_0_5_yd(self):
        self.assertEqual(self.walk_off(2.05, 0.0)[0], "B_out_of_combat/follow_stalled")
        self.assertEqual(self.walk_off(2.05, 0.45)[0], "B_out_of_combat/follow_stalled")

    def test_main_below_2_yd_is_no_walk(self):
        self.assertIsNone(self.walk_off(1.95, 0.0))

    def test_a_follower_that_moved_over_half_a_yard_follows(self):
        self.assertIsNone(self.walk_off(2.05, 0.55))

    def test_the_numbers(self):
        self.assertEqual((S.FOLLOW_STALL_S, S.FOLLOW_STALL_MAIN_YD, S.FOLLOW_STALL_ME_YD, S.FOLLOW_REACT_S),
                         (2.0, 2.0, 0.5, 1.0))

    def test_within_5_yd_of_a_main_that_stands_never(self):
        """The user's rule (2026-12-04 "减少重复跟随"): the main walked 3 yd up to it and stands 2 yd off."""
        s = standing_follower()
        s.set("Owentank", pos=along(START, STEP, 5.0))
        s.round()
        out = []
        for _ in range(6):
            s.set("Owentank", pos=along(START, STEP, 2.0))
            out.append(follows(s.round()))
        self.assertEqual(out, [None] * 6)

    def test_drinking_never(self):
        """Walking cancels the drink: drinking, the healer's follow_main stops the follow (as before), no resend."""
        s = standing_follower()
        s.set("Owenheal", pos=START, auras=["Drink"])
        out = []
        for yd in (0.0, 4.0, 8.0, 12.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            s.set("Owenheal", pos=START, auras=["Drink"])
            d = s.round()
            out.append((d["by"], (d["action"] or {}).get("do")))
        self.assertNotIn("Owenheal/B_out_of_combat/follow_stalled", [b for b, _ in out])
        self.assertNotIn("follow", [a for _, a in out])

    def test_a_follow_just_sent_has_its_window(self):
        s = standing_follower()
        s.set("Owentank", pos=along(START, STEP, 12.0))
        self.assertEqual(follows(s.round())[0], "B_out_of_combat/follow_main")   # > 10 yd: sent at once, as before
        s.set("Owentank", pos=along(START, STEP, 16.0))
        self.assertIsNone(follows(s.round()), "1 s after the follow: not yet")
        s.set("Owentank", pos=along(START, STEP, 20.0))
        self.assertEqual(follows(s.round())[0], "B_out_of_combat/follow_stalled")

    def test_not_in_a_fight(self):
        s = standing_follower()
        s.mobs = [mob("m1", (-340.0, 1735.0, 140.1), attacking="Owentank")]
        out = []
        for yd in (0.0, 4.0, 8.0, 12.0):
            s.set("Owentank", pos=along(START, STEP, yd), combat=True)
            out.append(s.round()["by"])
        self.assertNotIn("Owenheal/B_out_of_combat/follow_stalled", out)


class TheWindow(unittest.TestCase):
    """shared.follow_stalled on its own (drinking and the water cases patched out): which samples it reads."""

    def ctx(self, watch, sent=100.0, now=103.0, me=(0.0, 0.0, 0.0), main=(9.0, 0.0, 0.0), main_id="2136"):
        class C:
            pass
        c = C()
        c.now, c.name, c.flags = now, "Owenheal", {}
        c.my = {"pos": list(me)}
        c.main = {"id": main_id, "name": "Owentank", "pos": list(main)}
        c.memory = {"follow": {"id": "2136", "sent": sent}, "follow_watch": watch}
        return c

    @staticmethod
    def w(t, me, main, mid="2136"):
        return {"t": t, "me": list(me), "id": mid, "main": list(main) if main else None}

    def stalled(self, c, drinking=False, stuck=False, surfaced=None):
        with mock.patch("decide.trees.shared.drinking", lambda c: drinking), \
                mock.patch("decide.trees.breath.stuck", lambda c: stuck), \
                mock.patch("decide.trees.breath.surfaced_lately", lambda c: surfaced):
            return S.follow_stalled(c)

    def test_not_while_drinking_stuck_under_water_or_just_surfaced(self):
        """b_follow's own cases: walking cancels the drink; stuck under water A_breath decides (W3); just surfaced no
        server follow (review-breath-w1-w5-20261209 item 2)."""
        self.assertIsNotNone(self.stalled(self.ctx(self.watch())))
        self.assertIsNone(self.stalled(self.ctx(self.watch()), drinking=True))
        self.assertIsNone(self.stalled(self.ctx(self.watch()), stuck=True))
        self.assertIsNone(self.stalled(self.ctx(self.watch()), surfaced={"t": 100.0}))

    def watch(self, mid_a="2136", mid_b="2136", main_b=(6.0, 0.0, 0.0)):
        o = (0.0, 0.0, 0.0)
        return [self.w(100.0, o, (3.0, 0.0, 0.0), mid_a), self.w(101.0, o, (3.0, 0.0, 0.0), mid_a),
                self.w(102.0, o, main_b, mid_b), self.w(103.0, o, (9.0, 0.0, 0.0))]

    def test_a_stall(self):
        st = self.stalled(self.ctx(self.watch()))
        self.assertEqual((st["main_yd"], st["me_yd"], st["s"], st["yd"]), (3.0, 0.0, 2.0, 9.0))

    def test_the_main_at_the_window_start_another(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch(mid_a="2135"))))

    def test_the_main_a_second_ago_another(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch(mid_b="2135"))))

    def test_the_follow_sent_inside_the_window(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch(), sent=101.6)))
        self.assertIsNotNone(self.stalled(self.ctx(self.watch(), sent=101.4)), "the window's first round may send it")

    def test_the_main_not_read_a_second_ago(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch(main_b=None))))

    def test_no_sample_old_enough(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch()[2:])))

    def test_the_follow_on_someone_else(self):
        self.assertIsNone(self.stalled(self.ctx(self.watch(mid_a="2135", mid_b="2135"), main_id="2135")))

    def test_watch_keeps_4_s_and_one_sample_a_round(self):
        class C:
            pass
        c = C()
        c.memory, c.main, c.my = {}, {"id": "2136", "pos": [1.0, 0.0, 0.0]}, {"pos": [0.0, 0.0, 0.0]}
        for t in (100.0, 101.0, 101.0, 102.0, 103.0, 104.0, 105.0):
            c.now = t
            S.follow_watch(c)
        self.assertEqual([x["t"] for x in c.memory["follow_watch"]], [101.0, 102.0, 103.0, 104.0, 105.0])


class TheMage(unittest.TestCase):
    def test_the_mage_follows_again_too(self):
        s = standing_follower(sim=TM.Sim)
        out = []
        for yd in (0.0, 2.2, 4.4, 6.6):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(follows(s.round()))
        self.assertEqual([o and o[0] for o in out], [None, None, "B_out_of_combat/follow_stalled", None])

    def test_the_mage_walks_after_two_resends_too(self):
        s = standing_follower(sim=TM.Sim)
        out = []
        for yd in (0.0, 6.0, 13.9, 21.1, 28.3, 31.0, 31.0, 31.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        self.assertEqual([(d["by"], (d["action"] or {}).get("do")) for d in out[3::2]],
                         [("Owenfrost/B_out_of_combat/follow_stalled", "follow")] * 2
                         + [("Owenfrost/B_out_of_combat/follow_stalled", "move")])
        self.assertEqual(out[7]["action"]["pos"], [round(v, 2) for v in STEP])


def moves(d):
    a = d["action"] or {}
    return (d["by"].split("/", 1)[1], a["pos"], a.get("why")) if a.get("do") == "move" else None


class TheFollowNeverMovesIt(unittest.TestCase):
    """Supervisor msg_533b728c48fc (review-small2-20261210 item 2): follow_stalled sent the follow again twice and the
    character still has not moved: the follow counts as refused, b_follow's refused branch walks to where the main
    stands (FOLLOW_MOVE_S re-sends, FOLLOW_REFUSED_S), then the follow again. The live 00:39:42 (follow_main), 00:39:55
    and 00:41:35 (the fight's sight follows) Thunder Axe follows never moved Owenheal, move_to from the same spot walked:
    the Sim moves it only for an accepted move_to (walk_yd), as the server did that day."""

    def test_the_start_as_it_was_then_the_walk(self):
        """Owentank's 31 yd step at 7.2 yd/s as live; 00:39:42.3 follow_main, 44.3 and 46.3 follow_stalled, 48.3 the
        walk to where he stands (31 yd), and Owenheal gets there (the old rule: a follow every 3 s for ever)."""
        s = standing_follower()
        s.walk_yd = 7.2
        out = []
        for yd in (0.0, 6.0, 13.9, 21.1, 28.3, 31.0, 31.0, 31.0, 31.0, 31.0, 31.0, 31.0, 31.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        self.assertEqual(follows(out[1])[0], "B_out_of_combat/follow_main")
        self.assertEqual([follows(d) and follows(d)[0] for d in out[2:7]],
                         [None, "B_out_of_combat/follow_stalled", None, "B_out_of_combat/follow_stalled", None])
        by, pos, why = moves(out[7])
        self.assertEqual((by, pos), ("B_out_of_combat/follow_stalled", [round(v, 2) for v in STEP]))
        self.assertIn("the follow sent again 2 times did not move it", why)
        self.assertIn("as refused: walk to the main", why)
        self.assertNotIn("follow_stall", s.guard.memory)
        self.assertIsNone(s.guard.memory["follow"])
        later = [moves(d) for d in out[8:]]
        self.assertTrue(all(m is None or m[0] == "B_out_of_combat/follow_main" for m in later), later)
        self.assertIn("follow refused: walk to the main", [m[2] for m in later if m])
        self.assertNotIn("follow", [(d["action"] or {}).get("do") for d in out[7:]], "no follow in FOLLOW_REFUSED_S")
        self.assertLessEqual(math.dist(s.party["Owenheal"]["pos"], STEP), S.FOLLOW_MAX_YD, "it got there")

    def test_after_follow_refused_s_the_follow_again(self):
        s = standing_follower()
        s.walk_yd = 7.2
        out = []
        for yd in (0.0, 6.0, 13.9, 21.1, 28.3, 31.0) + (31.0,) * 14:
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        walk = next(i for i, d in enumerate(out) if moves(d))
        again = [i for i, d in enumerate(out) if follows(d)]
        self.assertTrue([i for i in again if i > walk], again)
        first = min(i for i in again if i > walk)
        self.assertGreaterEqual(first - walk, S.FOLLOW_REFUSED_S)
        self.assertEqual(follows(out[first])[0], "B_out_of_combat/follow_main")

    def test_a_follow_that_moves_it_after_the_first_resend_no_walk(self):
        """The first re-send works (it walks behind the main): the stall's count goes (follow_watch), no walk."""
        s = standing_follower()
        out = []
        for yd in (0.0, 6.0, 13.9, 21.1):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        self.assertEqual(follows(out[3])[0], "B_out_of_combat/follow_stalled")
        self.assertEqual(s.guard.memory["follow_stall"]["n"], 1)
        for i, yd in enumerate((28.3, 31.0, 31.0, 31.0, 31.0, 31.0, 31.0), 1):
            s.set("Owentank", pos=along(START, STEP, yd))
            s.set("Owenheal", pos=along(START, STEP, min(yd - 2.5, 7.0 * i)))
            out.append(s.round())
        self.assertNotIn("follow_stall", s.guard.memory)
        self.assertFalse([moves(d) for d in out if moves(d)])
        self.assertNotIn("B_out_of_combat/follow_stalled", [follows(d) and follows(d)[0] for d in out[4:]])

    def test_a_short_step_after_the_first_resend_ends_the_count(self):
        """review-small2-followup-20261210 item 2 (the reviewer's x5, Supervisor msg_19a5fe3bbf60): after the first
        re-send the character moves 1.2 yd (FOLLOW_STALL_ME_YD 0.5 yd from where it stood at the re-send: the follow
        moved it after all, the count goes) and stops 7 yd from a main who stands: the old rule's 3 s stand-still
        before the follow goes again (follow_main), not a second re-send 2 s later and the walk after it."""
        s = standing_follower()
        out = []
        for yd in (0.0, 3.0, 6.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        self.assertEqual(follows(out[2])[0], "B_out_of_combat/follow_stalled")
        self.assertEqual(s.guard.memory["follow_stall"]["n"], 1)
        s.set("Owenheal", pos=along(START, STEP, 1.2))
        for _ in range(4):
            s.set("Owentank", pos=along(START, STEP, 8.2))
            out.append(s.round())
        self.assertNotIn("follow_stall", s.guard.memory)
        self.assertEqual([follows(d) or moves(d) for d in out[3:6]], [None] * 3, "nothing for 3 s after the step")
        self.assertEqual(follows(out[6])[0], "B_out_of_combat/follow_main")
        self.assertIn("Owentank 7 yd, not moving 3 s", follows(out[6])[1])

    def test_within_5_yd_of_the_main_after_a_stall_no_resend(self):
        """The main stops 4 yd off after the first re-send: within FOLLOW_MAX_YD of a main who stands, never (the
        user's "减少重复跟随"), stalled or not."""
        s = standing_follower()
        out = []
        for yd in (0.0, 3.0, 6.0, 4.0, 4.0, 4.0, 4.0, 4.0, 4.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        self.assertEqual(follows(out[2])[0], "B_out_of_combat/follow_stalled")
        self.assertEqual([follows(d) or moves(d) for d in out[4:]], [None] * 5)

    def test_a_follow_over_ends_the_count(self):
        """A stop_follow (here: it starts to drink) ends the follow: the stall's count goes with it (follow_watch), a
        later stall counts from 1 again."""
        s = standing_follower()
        for yd in (0.0, 6.0, 13.9, 21.1):
            s.set("Owentank", pos=along(START, STEP, yd))
            d = s.round()
        self.assertEqual(follows(d)[0], "B_out_of_combat/follow_stalled")
        self.assertIn("follow_stall", s.guard.memory)
        s.set("Owenheal", pos=START, auras=["Drink"])
        d = s.round()
        self.assertEqual((d["action"] or {}).get("do"), "stop_follow")
        s.round()
        self.assertNotIn("follow_stall", s.guard.memory)


class AtLongmovesStart(unittest.TestCase):
    """longmove's D' (Supervisor msg_9399531c52e9): the main's first step at a walk's start is 15 yd, then it stands
    at that point until every companion is within start_group_yd 8 yd of it (straggle_max_s 40 s at most, then the
    move stops). A follow that never moves Owenheal (the Thunder Axe case): a090135 sent it every REFOLLOW_S while
    the main stood 15 yd off, so D' waited its 40 s and stopped the move; now the two re-sends and then the walk
    bring Owenheal within 8 yd seconds after the main stopped. The end-to-end run (longmove's Walker with this tree
    driving Owenheal) is in the fix round's report."""

    def test_within_8_yd_of_the_main_well_before_40_s(self):
        s = standing_follower()
        s.walk_yd = 7.0
        main = [0.0, 7.0, 14.0] + [15.0] * 20                # 7 yd/s, then it stands at its step point
        t, near, out = None, None, []
        for k, yd in enumerate(main):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
            if t is None and yd == 15.0:
                t = k                                      # the round the main stands and D' starts to wait
            if t is not None and math.dist(s.party["Owenheal"]["pos"], s.party["Owentank"]["pos"]) <= 8.0:
                near = k
                break
        self.assertIsNotNone(near, "Owenheal never came within 8 yd")
        self.assertLessEqual(near - t, 10, "D' waits about this long, not its 40 s")
        acts = [(d["by"].split("/", 1)[1], d["action"]["do"]) for d in out
                if (d["action"] or {}).get("do") in ("follow", "move")]
        stalled = [a for b, a in acts if b == "B_out_of_combat/follow_stalled"]
        self.assertEqual(stalled, ["follow", "follow", "move"], acts)


class RefusedHereBefore(unittest.TestCase):
    """Supervisor msg_19a5fe3bbf60 (review-small2-followup-20261210 item 3): once the follow was counted as refused
    (two re-sends without a step, then the walk to the main), a stall within FOLLOW_REFUSED_HERE_YD (20 yd) of where
    the character stood then walks to the main at once, without the two re-sends, for the rest of this out-of-combat
    stretch: a fight forgets the places, and so does a follow sent again elsewhere that moves the character. The follow
    never moves Owenheal (the Sim moves it only for an accepted move_to, 7.2 yd a round)."""

    def scene(self, path):
        s = standing_follower()
        s.walk_yd = 7.2
        out = []
        for yd in path:
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        return s, out

    @staticmethod
    def walks(out):
        return [i for i, d in enumerate(out) if moves(d) and moves(d)[0] == "B_out_of_combat/follow_stalled"]

    def test_the_next_stall_there_walks_at_once(self):
        """The main walks 9 yd off and stands: two re-sends, the walk to him (9 yd), FOLLOW_REFUSED_S later the follow
        again (round 16), the main walks on: 9 yd from where it was refused, the first stall walks (round 19; the
        re-sends' way: follows rounds 19 and 21, the walk round 23)."""
        s, out = self.scene((0.0, 3.0, 6.0) + (9.0,) * 15 + (12.0, 15.0, 18.0, 21.0))
        self.assertEqual(self.walks(out), [6, 19])
        self.assertIn("the follow sent again 2 times did not move it", moves(out[6])[2])
        self.assertEqual(follows(out[16])[0], "B_out_of_combat/follow_main", "the follow again after FOLLOW_REFUSED_S")
        self.assertEqual([follows(d) for d in out[17:20]], [None] * 3, "no re-send there")
        self.assertIn("the follow was refused 9 yd from here 13 s ago, as refused: walk to the main", moves(out[19])[2])
        self.assertEqual(moves(out[19])[1], [round(v, 2) for v in along(START, STEP, 15.0)], "to where the main stands")
        places = s.guard.memory["follow_refused_at"]
        self.assertEqual((len(places), places[0]["at"]), (2, list(START)))

    def test_beyond_20_yd_the_re_sends_as_before(self):
        """Refused at the start with the main 25 yd off: walked there, the next stall is 25 yd from that place."""
        s, out = self.scene((0.0, 3.0, 6.0, 9.0, 12.0, 15.0) + (25.0,) * 12 + (28.0, 31.0))
        self.assertEqual(self.walks(out), [6])
        self.assertGreater(math.dist(s.party["Owenheal"]["pos"], START), S.FOLLOW_REFUSED_HERE_YD)
        self.assertEqual(follows(out[19])[0], "B_out_of_combat/follow_stalled")
        self.assertIn("the follow does not move it", follows(out[19])[1])
        self.assertEqual(s.guard.memory["follow_stall"]["n"], 1)
        self.assertIn("follow_refused_at", s.guard.memory)

    def test_a_re_sent_follow_that_moves_it_forgets_the_places(self):
        """... and that re-send moves it 1.2 yd (follow_watch: the follow works again): the places go, the count too."""
        s, _out = self.scene((0.0, 3.0, 6.0, 9.0, 12.0, 15.0) + (25.0,) * 12 + (28.0, 31.0))
        here = s.party["Owenheal"]["pos"]
        s.set("Owenheal", pos=along(here, STEP, 1.2))
        s.round()
        self.assertNotIn("follow_stall", s.guard.memory)
        self.assertNotIn("follow_refused_at", s.guard.memory)

    def test_a_follow_over_keeps_the_places(self):
        """... but a follow that is over (here a drink's stop_follow) ends only the count: it says nothing of the
        server follow moving it."""
        s, _out = self.scene((0.0, 3.0, 6.0, 9.0, 12.0, 15.0) + (25.0,) * 12 + (28.0, 31.0))
        self.assertIn("follow_stall", s.guard.memory)
        s.set("Owenheal", pos=s.party["Owenheal"]["pos"], auras=["Drink"])
        self.assertEqual((s.round()["action"] or {}).get("do"), "stop_follow")
        s.round()
        self.assertNotIn("follow_stall", s.guard.memory)
        self.assertEqual(len(s.guard.memory["follow_refused_at"]), 1)

    def test_a_fight_forgets_the_places(self):
        s, _out = self.scene((0.0, 3.0, 6.0) + (9.0,) * 4)
        self.assertEqual(len(s.guard.memory["follow_refused_at"]), 1)
        s.mobs = [mob("m1", along(START, STEP, 10.0), attacking="Owentank")]
        s.set("Owentank", pos=along(START, STEP, 9.0), combat=True)
        s.round()
        self.assertNotIn("follow_refused_at", s.guard.memory)

    def test_the_numbers(self):
        self.assertEqual((S.FOLLOW_REFUSED_HERE_YD, S.FOLLOW_REFUSED_KEEP), (20.0, 8))

    def test_the_mage_too(self):
        """The mage's B row is the same (its Sim does not move it at all: the walks do not either)."""
        s = standing_follower(sim=TM.Sim)
        out = []
        for yd in (0.0, 3.0, 6.0) + (9.0,) * 15 + (12.0, 15.0, 18.0, 21.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(s.round())
        walks = [i for i, d in enumerate(out) if (d["action"] or {}).get("do") == "move"
                 and d["by"] == "Owenfrost/B_out_of_combat/follow_stalled"]
        self.assertEqual(len(walks), 2, [(d["by"], (d["action"] or {}).get("do")) for d in out])
        self.assertIn("the follow was refused 0 yd from here", out[walks[1]]["action"]["why"])
        self.assertFalse([d for d in out[walks[0] + 1:walks[1]] if follows(d)
                          and follows(d)[0] == "B_out_of_combat/follow_stalled"], "no re-send there")


if __name__ == "__main__":
    unittest.main()
