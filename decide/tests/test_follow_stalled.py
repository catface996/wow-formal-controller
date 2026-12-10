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
recorded 1 s lag is pinned below. Run from the project root: python -m unittest discover -s decide/tests -t ."""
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


if __name__ == "__main__":
    unittest.main()
