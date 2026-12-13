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
b_follow's refused branch walks to where the main stands (TheFollowNeverMovesIt, AtLongmovesStart). Once the follow
was counted so in this out-of-combat stretch, every later stall walks at once, wherever it is, without the re-sends
(Supervisor msg_7336a6783da6 (1), review-small2-followup2-20261210; within 20 yd of where it was refused before,
msg_19a5fe3bbf60 for review-small2-followup-20261210 item 2: RefusedBefore, A600YdWalk); after a refusal also while
the main stands beyond 5 yd (review-small2-postapproval-20261210 item 1), stood since FOLLOW_REACT_S ago: a main
who just set off is the first rule's, with its 1 s for a working follow (review-small2-postapproval2-20261210); a
re-send to the same main then keeps the first send's time as the window's start (review-small2-postapproval3-20261210
F3: TheKeptWindow).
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


def turn(s):
    """One round. The healer's Sim walks Owenheal s.walk_yd a round toward its last accepted move; the mage's does not
    move Owenfrost at all, so here it walks the same way (s.walk_yd, s.dest; nothing while walk_yd is unset)."""
    d = s.round()
    if not isinstance(s, TM.Sim):
        return d
    a = d["action"] or {}
    if a.get("do") == "move" and (d["result"] or {}).get("ok"):
        s.dest = a["pos"]
    yd, to = getattr(s, "walk_yd", 0.0), getattr(s, "dest", None)
    if yd and to:
        p = s.party["Owenfrost"]["pos"]
        gap = math.dist(p[:2], to[:2])
        k = 1.0 if gap <= yd else yd / gap
        s.set("Owenfrost", pos=(p[0] + (to[0] - p[0]) * k, p[1] + (to[1] - p[1]) * k, p[2]))
        if gap <= yd:
            s.dest = None
    return d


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


class TheKeptWindow(unittest.TestCase):
    """review-small2-postapproval3-20261210 F3 on its own: learn_common keeps the first send's time as the window's
    start (memory["follow"]["window"]) for a re-send of the follow to the same one while the refusal of this
    out-of-combat stretch is held, and follow_stalled reads it. TheWindow's watch: the main 2136 walked 3 yd by 102.0,
    the follower stood; judged at 103.0, so a window from 102.0 has not had its time and one from 100.0 has."""

    def judged(self, learnt, refused=True):
        """learnt: (t, action, ok) learnt in turn by learn_common -> (follow_stalled at 103.0, memory["follow"])."""
        tw = TheWindow()
        c = tw.ctx(tw.watch())
        c.memory.pop("follow")
        if refused:
            c.memory["follow_refused_once"] = {"at": [0.0, 0.0, 0.0], "t": 90.0}
        for t, a, ok in learnt:
            S.learn_common(c, {"t": t, "action": a, "result": {"ok": ok}})
        return tw.stalled(c), c.memory.get("follow")

    @staticmethod
    def on(mid="2136"):
        return {"do": "follow", "target": mid}

    def test_a_resend_to_the_same_main_keeps_the_first_send(self):
        st, f = self.judged([(98.0, self.on(), True), (100.0, self.on(), True), (102.0, self.on(), True)])
        self.assertEqual((f["sent"], f["window"]), (102.0, 98.0))
        self.assertEqual((st["main_yd"], st["me_yd"], st["yd"]), (3.0, 0.0, 9.0))
        st, f = self.judged([(100.0, self.on(), True), (102.0, self.on(), True)])
        self.assertIsNotNone(st, "the re-send at 102.0 does not restart it (fd6a4a1: None)")

    def test_a_follow_on_someone_else_before_it_starts_fresh(self):
        """Per main: the first send was on 2135 (another main then); the follow on 2136 at 102.0 has its own time."""
        st, f = self.judged([(100.0, self.on("2135"), True), (102.0, self.on(), True)])
        self.assertIsNone(st)
        self.assertNotIn("window", f)

    def test_without_the_refusal_fresh(self):
        """No refusal held (none in this stretch, or forgotten: a fight, the follow moving it again): each send its own
        time, as before F3."""
        st, f = self.judged([(100.0, self.on(), True), (102.0, self.on(), True)], refused=False)
        self.assertIsNone(st)
        self.assertNotIn("window", f)

    def test_a_follow_over_in_between_starts_fresh(self):
        """A move (any move_to ends the server follow), a stop_follow or a refused follow between the sends."""
        for a, ok in (({"do": "move", "pos": [1.0, 0.0, 0.0]}, True), ({"do": "stop_follow"}, True),
                      (self.on(), False)):
            with self.subTest(between=a["do"], ok=ok):
                st, f = self.judged([(100.0, self.on(), True), (101.0, a, ok), (102.0, self.on(), True)])
                self.assertIsNone(st)
                self.assertNotIn("window", f)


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
        """review-small2-followup-20261210 item 3 (the reviewer's x5, Supervisor msg_19a5fe3bbf60): after the first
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


class RefusedBefore(unittest.TestCase):
    """Supervisor msg_7336a6783da6 (1) (review-small2-followup2-20261210): once the follow was counted as refused (two
    re-sends without a step, then the walk to the main), every later stall walks to the main at once, without the two
    re-sends, wherever it is (msg_19a5fe3bbf60 for review-small2-followup-20261210 item 2 had it within 20 yd of where
    it was refused), for the rest of this out-of-combat stretch: a fight forgets it, and so does the server follow seen
    to move the character again, counted from where it stood FOLLOW_STALL_S still under that follow (the rest of an
    earlier move_to is not the follow's). The follow never moves Owenheal (the Sim moves it only toward its last
    accepted move_to, and on after a follow: the server's move_to is not stopped by it either). After a refusal a
    follow that has not moved it is a stall also while the main stands beyond FOLLOW_MAX_YD
    (review-small2-postapproval-20261210 item 1: longmove waiting for Owenheal, the follow sent every 3 s without a
    step until the move stopped after 40 s), within FOLLOW_MAX_YD of a main who stands still never. That main stands
    since the FOLLOW_REACT_S sample (review-small2-postapproval2-20261210): one who just set off is the first rule's,
    and a working follow that moves it a round late is no refusal. A re-send of the follow to the same main keeps the
    first send's time as the window's start while the refusal is held (review-small2-postapproval3-20261210 F3)."""

    @staticmethod
    def walks(out):
        return [i for i, d in enumerate(out) if moves(d) and moves(d)[0] == "B_out_of_combat/follow_stalled"]

    @staticmethod
    def resends(out):
        return [i for i, d in enumerate(out) if follows(d) and follows(d)[0] == "B_out_of_combat/follow_stalled"]

    def refused_at_the_start(self, walk_yd=7.2, sim=Sim):
        """The main walks 9 yd off and stands: two re-sends (rounds 2, 4), the walk to him (round 6)."""
        s = standing_follower(sim=sim)
        s.walk_yd = walk_yd
        out = []
        for yd in (0.0, 3.0, 6.0, 9.0, 9.0, 9.0, 9.0):
            s.set("Owentank", pos=along(START, STEP, yd))
            out.append(turn(s))
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4], [6]))
        self.assertEqual(s.guard.memory["follow_refused_once"]["at"], list(START))
        return s, out

    def on(self, s, out, path):
        for p in path:
            s.set("Owentank", pos=tuple(p))
            out.append(turn(s))
        return out

    @staticmethod
    def east(p, yd):
        return [p[0] + yd, p[1], p[2]]

    def far_away(self, sim=Sim):
        """... then the main goes 92 yd farther east (rounds 7-10) and stands; the refused walk (12 yd a round) gets
        Owenheal to him before FOLLOW_REFUSED_S is over (round 15), the follow again round 16 (0 yd), and Owenheal
        stands under it from then on: the place it stands is noted 2 s on (follow_still). sim: the mage's, Owenfrost
        the same way."""
        s, out = self.refused_at_the_start(walk_yd=12.0, sim=sim)
        p = along(START, STEP, 9.0)
        far = self.east(p, 92.0)
        self.on(s, out, [self.east(p, 23.0 * k) for k in range(1, 5)] + [far] * 6)
        self.assertEqual(follows(out[16]), ("B_out_of_combat/follow_main", "Owentank 0 yd"))
        self.assertGreater(math.dist(s.party["Owenfrost" if sim is TM.Sim else "Owenheal"]["pos"], START), 90.0)
        self.on(s, out, [far] * 3)
        self.assertEqual(s.guard.memory["follow_still"]["at"][:2], [round(v, 2) for v in far[:2]])
        return s, out, far

    def test_the_next_stall_walks_at_once(self):
        """FOLLOW_REFUSED_S after the walk the follow again (round 16), the main walks on: the first stall walks
        (round 19; the re-sends' way: follows rounds 19 and 21, the walk round 23)."""
        s, out = self.refused_at_the_start()
        self.on(s, out, [along(START, STEP, yd) for yd in (9.0,) * 11 + (12.0, 15.0, 18.0, 21.0)])
        self.assertEqual(self.walks(out), [6, 19])
        self.assertEqual(follows(out[16])[0], "B_out_of_combat/follow_main", "the follow again after FOLLOW_REFUSED_S")
        self.assertEqual([follows(d) for d in out[17:20]], [None] * 3, "no re-send there")
        self.assertIn("the follow was refused 13 s ago in this out-of-combat stretch (9 yd from here), as refused: "
                      "walk to the main", moves(out[19])[2])
        self.assertEqual(moves(out[19])[1], [round(v, 2) for v in along(START, STEP, 15.0)], "to where the main stands")
        once = s.guard.memory["follow_refused_once"]
        self.assertEqual((once["at"][:2], once["t"]), ([round(v, 2) for v in along(START, STEP, 9.0)[:2]], s.now[0] - 3),
                         "the last refusal: where it stood, when")

    def test_90_yd_from_where_it_was_refused_the_first_stall_walks(self):
        """The main walks off from where Owenheal stands under the follow, 95 yd from where the follow was refused:
        the first stall walks (6104c14: beyond its 20 yd, two re-sends first)."""
        s, out, far = self.far_away()
        self.on(s, out, [self.east(far, 3.0 * k) for k in range(1, 4)])
        self.assertEqual(self.walks(out), [6, 21])
        self.assertEqual(self.resends(out), [2, 4])
        self.assertIn("the follow was refused 15 s ago in this out-of-combat stretch (95 yd from here)", moves(out[21])[2])

    def test_the_rest_of_a_move_to_does_not_forget_it(self):
        """The main walks on faster than Owenheal (9 yd a round) while the refused walk goes, then stands: the follow
        again (round 16) finds Owenheal 10 yd short of the walk's last point, and it walks that rest under the follow
        (rounds 16-17). That step is not the follow's: the refusal stays, and when the main walks on again the first
        stall walks (round 24). Counted from the follow's send (the first sample after it) the step forgot it, and two
        re-sends came first."""
        s, out = self.refused_at_the_start()
        p = along(START, STEP, 9.0)
        stop = self.east(p, 9.0 * 9)
        self.on(s, out, [self.east(p, 9.0 * k) for k in range(1, 10)])
        self.on(s, out, [stop])
        self.assertEqual(follows(out[16])[0], "B_out_of_combat/follow_main")
        self.assertGreater(math.dist(s.party["Owenheal"]["pos"][:2], s.dest[:2]), 7.0, "the move's rest after it")
        self.on(s, out, [stop] * 6 + [self.east(stop, 3.0 * k) for k in range(1, 4)])
        self.assertIn("follow_refused_once", s.guard.memory)
        self.assertEqual(self.walks(out), [6, 24])
        self.assertEqual(self.resends(out), [2, 4])

    def test_the_follow_moving_it_again_forgets_it(self):
        """Owenheal stood under the follow, then the follow moves it 0.4 yd (kept) and 1.2 yd more (FOLLOW_STALL_ME_YD
        0.5 yd from where it stood): the server follow works again, the refusal goes, and the next stall is re-sent
        twice first again."""
        s, out, far = self.far_away()
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 0.4))
        self.on(s, out, [far])
        self.assertIn("follow_refused_once", s.guard.memory, "0.4 yd: no step of the follow yet")
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 1.2))
        self.on(s, out, [far])
        self.assertNotIn("follow_refused_once", s.guard.memory)
        self.assertNotIn("follow_still", s.guard.memory)
        self.on(s, out, [self.east(far, 3.0 * k) for k in range(1, 7)])
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4, 23, 25], [6, 27]))
        self.assertIn("(the follow does not move it)", follows(out[23])[1])
        self.assertIn("the follow sent again 2 times did not move it", moves(out[27])[2])

    def test_a_step_of_0_6_yd_forgets_it(self):
        """The reviewer's z8 (review-small2-postapproval-20261210 item 3): FOLLOW_STALL_ME_YD 0.5 yd from where it stood
        is the follow's step, so one of 0.6 yd forgets the refusal already (the test above: 0.4 yd and 1.2 yd)."""
        s, out, far = self.far_away()
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 0.6))
        self.on(s, out, [far])
        self.assertNotIn("follow_refused_once", s.guard.memory)

    def main_stands_beyond_5_yd(self, sim=Sim, rounds=36):
        """Refused at the start (it walks 5 yd a round); the main walks on east 7 yd a round from round 7 while the
        refused walk goes, and stands from round 16 on, the round the follow goes again (27 yd): it walks the rest
        of its last move_to (to where he stood round 15) under the follow and stops 7 yd short of him round 20."""
        s, out = self.refused_at_the_start(walk_yd=5.0, sim=sim)
        p = along(START, STEP, 9.0)
        self.on(s, out, [self.east(p, 7.0 * min(k, 10)) for k in range(1, rounds - 6)])
        return s, out, self.east(p, 70.0)

    def test_a_main_who_stands_beyond_5_yd_walks_at_once(self):
        """review-small2-postapproval-20261210 item 1: the follow again (round 16) and follow_main's re-send 3 s later
        (round 19, 12 yd) find the main standing; it stands 7 yd short of him from round 20. Round 22, FOLLOW_STALL_S
        after that re-send without a step, it walks to him; the follow again FOLLOW_REFUSED_S later, 0 yd. a68cb8a:
        the stall needed a walking main, and follow_main sent the follow every 3 s ("Owentank 7 yd, not moving 3 s",
        rounds 23, 26, ...) without a step, as while longmove waits for it until straggle_max_s 40 s stop the move."""
        s, out, stop = self.main_stands_beyond_5_yd()
        self.assertEqual(self.walks(out), [6, 22])
        self.assertEqual([i for i, d in enumerate(out) if i > 6 and follows(d)], [16, 19, 32])
        self.assertEqual(follows(out[19]), ("B_out_of_combat/follow_main", "Owentank 12 yd"))
        by, pos, why = moves(out[22])
        self.assertEqual(pos, [round(v, 2) for v in stop], "to where the main stands")
        self.assertIn("Owentank 7 yd: it 0.0 yd in 2 s, the follow was refused 16 s ago in this out-of-combat stretch",
                      why)
        self.assertEqual(follows(out[32]), ("B_out_of_combat/follow_main", "Owentank 0 yd"))
        self.assertLessEqual(math.dist(s.party["Owenheal"]["pos"], stop), S.FOLLOW_MAX_YD)

    def test_within_5_yd_of_a_main_who_stands_never_after_a_refusal_too(self):
        """The user's "no re-send within 5 yd" of a main who stands holds after a refusal too: it stands under the
        follow (far_away), the main steps 4 yd off and stands: no follow, no walk, no follow_stalled round, the follow
        sent round 16 stays on (a stall there cleared it and sent it again after FOLLOW_REFUSED_S)."""
        s, out, far = self.far_away()
        sent = s.guard.memory["follow"]["sent"]
        self.on(s, out, [self.east(far, 4.0)] * 14)
        self.assertEqual([follows(d) or moves(d) for d in out[20:]], [None] * 14)
        self.assertNotIn("Owenheal/B_out_of_combat/follow_stalled", [d["by"] for d in out[20:]])
        self.assertEqual(s.guard.memory["follow"]["sent"], sent)
        self.assertIn("follow_refused_once", s.guard.memory)

    def test_a_follow_over_keeps_it(self):
        """A follow that is over (here a drink's stop_follow) says nothing of the server follow moving it."""
        s, out, far = self.far_away()
        s.set("Owenheal", pos=s.party["Owenheal"]["pos"], auras=["Drink"])
        self.assertEqual((s.round()["action"] or {}).get("do"), "stop_follow")
        s.round()
        self.assertNotIn("follow_still", s.guard.memory)
        self.assertIn("follow_refused_once", s.guard.memory)

    def test_a_change_of_main_does_not_forget_it(self):
        """Owenheal stood under the follow on Owentank; Owentank dies, Owenlight is the main, and Owenheal moves 1.2 yd
        in that round (the old follow on Owentank): that is no follow on the main moving it, the refusal stays, and
        Owenlight's first stall walks at once."""
        s, out, far = self.far_away()
        lead = self.east(far, -3.0)
        s.set("Owenlight", pos=lead)
        s.set("Owentank", pos=far, hp=0, alive=False)
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 1.2))
        out.append(s.round())
        self.assertIn("follow_refused_once", s.guard.memory)
        for k in range(1, 6):
            s.set("Owenlight", pos=self.east(lead, -3.0 * k))
            out.append(s.round())
        self.assertEqual(follows(out[20])[0], "B_out_of_combat/follow_main")
        self.assertEqual(out[20]["action"]["target"], "2135", "the follow on the new main")
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4], [6, 22]))
        self.assertIn("Owenlight 10 yd: it 0.0 yd in 2 s, the follow was refused 16 s ago", moves(out[22])[2])

    def test_a_fight_forgets_it(self):
        s, _out = self.refused_at_the_start()
        s.mobs = [mob("m1", along(START, STEP, 10.0), attacking="Owentank")]
        s.set("Owentank", pos=along(START, STEP, 9.0), combat=True)
        s.round()
        self.assertNotIn("follow_refused_once", s.guard.memory)

    def test_the_mage_too(self):
        """The mage's B row is the same: test_a_main_who_stands_beyond_5_yd_walks_at_once's scene, Owenfrost walking
        5 yd a round toward its last accepted move (turn). a68cb8a's version let it stand (its Sim does not move it)
        9 yd from the main who stood after the refused walk, and counted on the stall waiting for him to walk on."""
        s, out, stop = self.main_stands_beyond_5_yd(sim=TM.Sim)
        self.assertEqual(self.walks(out), [6, 22])
        self.assertEqual([i for i, d in enumerate(out) if i > 6 and follows(d)], [16, 19, 32])
        self.assertEqual(out[22]["by"], "Owenfrost/B_out_of_combat/follow_stalled")
        by, pos, why = moves(out[22])
        self.assertEqual(pos, [round(v, 2) for v in stop])
        self.assertIn("Owentank 7 yd: it 0.0 yd in 2 s, the follow was refused 16 s ago in this out-of-combat stretch",
                      why)
        self.assertLessEqual(math.dist(s.party["Owenfrost"]["pos"], stop), S.FOLLOW_MAX_YD)

    def set_off(self, short=False, late=False):
        """The refusal kept, Owenheal stands under the follow on the main (no move_to of its own from here); the main
        sets off 7 yd in one round from a stand. short: the follow again round 16 (FOLLOW_REFUSED_S after the walk) on
        him, he stands, sets off round 18; else far_away, he steps 2 yd off and stands rounds 20-23, sets off round 24
        (the follow sent round 16, so b_follow's 3 s re-send comes that round). late: the server follow works and
        moves Owenheal a round late, 2 yd behind him, and he stands; else it never moves it and he walks on 7 yd a
        round. -> s, out, the set-off round, (follow_refused_once, follow_refused) before it."""
        if short:
            s, out = self.refused_at_the_start()
            base = list(along(START, STEP, 9.0))
            self.on(s, out, [base] * 11)
        else:
            s, out, far = self.far_away()
            base = self.east(far, 2.0)
            self.on(s, out, [base] * 4)
        s.walk_yd, s.dest = 0.0, None
        m, t0 = s.guard.memory, len(out)
        before = (dict(m["follow_refused_once"]), m["follow_refused"])
        for k in range(1, 6):
            if late and k >= 2:
                s.set("Owenheal", pos=tuple(self.east(base, 5.0)))
            self.on(s, out, [self.east(base, 7.0 if late else 7.0 * k)])
        return s, out, t0, before

    def test_a_follow_a_round_late_as_the_main_sets_off_is_no_refusal(self):
        """review-small2-postapproval2-20261210: the main stood 2 yd ahead and sets off round 24, the server follow
        works and moves Owenheal round 25. Round 24 is no stall: the main stood until a second ago, and a main who
        just set off is the first rule's, whose FOLLOW_REACT_S gives a working follow its round. Only b_follow's re-send
        (3 s since the last), the follow on him kept, the refusal not noted again, nothing after. 8eb6c37 walked to him
        round 24 (no step in 2 s, 9 yd, refused before), noted the refusal again and left the follow for move_to
        FOLLOW_REFUSED_S long; so each such start of the main counted it as refused again."""
        s, out, t0, before = self.set_off(late=True)
        m = s.guard.memory
        self.assertEqual(t0, 24)
        self.assertEqual(follows(out[24]), ("B_out_of_combat/follow_main", "Owentank 9 yd, not moving 8 s"))
        self.assertEqual([moves(d) for d in out[24:]], [None] * 5)
        self.assertNotIn("stop_follow", [(d["action"] or {}).get("do") for d in out[24:]])
        self.assertEqual([follows(d) for d in out[25:]], [None] * 4)
        self.assertEqual(self.walks(out), [6])
        self.assertEqual(m["follow"]["id"], out[24]["action"]["target"], "the follow on the main kept")
        self.assertEqual((m["follow_refused_once"], m["follow_refused"]), before, "the refusal not noted again")

    def test_a_main_who_walks_on_past_follow_react_s_walks_at_once(self):
        """The same start with a follow that never moves Owenheal, the main walking on 7 yd a round: the round after he
        set off (FOLLOW_REACT_S: the first rule sees him walk 7 yd a second ago, Owenheal 0 yd in 2 s) it walks to
        him, as refused at once (Supervisor msg_7336a6783da6 (1): no re-send first). He sets off round 18, 2 s after
        the follow went again (round 16): nothing round 18, the walk round 19. 8eb6c37: the walk round 18."""
        s, out, t0, before = self.set_off(short=True)
        self.assertEqual(t0, 18)
        self.assertEqual([follows(d) or moves(d) for d in out[16:19]],
                         [("B_out_of_combat/follow_main", "Owentank 0 yd"), None, None])
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4], [6, 19]))
        by, pos, why = moves(out[19])
        self.assertIn("Owentank 14 yd: it 0.0 yd in 2 s, the follow was refused 13 s ago in this out-of-combat stretch",
                      why)
        self.assertEqual(pos, [round(v, 2) for v in self.east(along(START, STEP, 9.0), 14.0)], "where he stands")
        self.assertEqual(s.guard.memory["follow_refused_once"]["t"], s.now[0] - (len(out) - 19), "noted again")

    def test_after_b_follows_resend_at_the_start_the_walk_after_its_window(self):
        """The long stand of the first test, the follow never moving Owenheal, the main walking on: b_follow re-sends
        the follow the round he sets off (24, 3 s since the last). Once refused, a re-send to the same main keeps the
        first send's time (round 16) as the window's start (review-small2-postapproval3-20261210 F3): the walk round
        25, the round after he set off, as refused at once, no re-send of follow_stalled (ad58008: round 26, the
        re-send's own FOLLOW_STALL_S first; 8eb6c37 walked round 24)."""
        s, out, t0, before = self.set_off()
        self.assertEqual(follows(out[24]), ("B_out_of_combat/follow_main", "Owentank 9 yd, not moving 8 s"))
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4], [6, 25]))
        self.assertIn("Owentank 16 yd: it 0.0 yd in 2 s, the follow was refused 19 s ago in this out-of-combat stretch",
                      moves(out[25])[2])

    def test_after_a_long_stand_the_walk_the_round_after_he_set_off(self):
        """review-small2-postapproval3-20261210 F3: the refusal kept, the follower under the follow on the main (sent
        round 16, far_away), the main 2 yd off stands 20 s (rounds 20-39: within 5 yd, nothing), sets off round 40 and
        walks on; the follow never moves it. b_follow re-sends the follow round 40 (24 s since the last; 7 yd a round:
        9 yd off, standing over 3 s; 12 yd: beyond 10 yd), and the walk comes round 41, the round after he set off
        (fd6a4a1: round 42, the re-send's own FOLLOW_STALL_S first). The mage the same."""
        for sim, who, step in ((Sim, "Owenheal", 7.0), (Sim, "Owenheal", 12.0), (TM.Sim, "Owenfrost", 7.0)):
            with self.subTest(who=who, step=step):
                s, out, far = self.far_away(sim=sim)
                base = self.east(far, 2.0)
                self.on(s, out, [base] * 20 + [self.east(base, step * k) for k in range(1, 5)])
                self.assertEqual([follows(d) or moves(d) for d in out[20:40]], [None] * 20, "he stands within 5 yd")
                self.assertEqual(follows(out[40])[0], "B_out_of_combat/follow_main")
                self.assertEqual(out[41]["by"], f"{who}/B_out_of_combat/follow_stalled")
                self.assertEqual((self.resends(out), self.walks(out)), ([2, 4], [6, 41]))
                by, pos, why = moves(out[41])
                self.assertEqual(pos, [round(v, 2) for v in self.east(base, 2 * step)], "to where he stands")
                self.assertIn("the follow was refused 35 s ago in this out-of-combat stretch", why)

    def test_the_kept_window_while_the_main_stands_beyond_5_yd(self):
        """review-small2-postapproval4-20261210 item 1 (the low test gap): F3's kept window in _stall_goes_on (the main
        stands beyond FOLLOW_MAX_YD after a refusal), the reviewer's sweep row: the scene of main_stands_beyond_5_yd
        with the main 12 yd a round (rounds 7-16, then it stands), the follower's refused walk 10 yd a round. The follow
        again round 16 (30 yd), follow_main's re-send round 19 (12 yd), the walk round 20: its window from round 16's
        first send; from round 19's re-send (f["sent"], fd6a4a1's time; mutations_small2 b50) round 21. The mage the
        same."""
        for sim, who in ((Sim, "Owenheal"), (TM.Sim, "Owenfrost")):
            with self.subTest(who=who):
                s, out = self.refused_at_the_start(walk_yd=10.0, sim=sim)
                p = along(START, STEP, 9.0)
                self.on(s, out, [self.east(p, 12.0 * min(k, 10)) for k in range(1, 30)])
                sent = [i for i, d in enumerate(out) if follows(d)]
                self.assertEqual(sent[:4], [2, 4, 16, 19])
                self.assertEqual([follows(out[i]) for i in (16, 19)], [("B_out_of_combat/follow_main", "Owentank 30 yd"),
                                                                        ("B_out_of_combat/follow_main", "Owentank 12 yd")])
                self.assertEqual(self.walks(out), [6, 20])
                self.assertEqual(out[20]["by"], f"{who}/B_out_of_combat/follow_stalled")
                self.assertIn("the follow was refused", moves(out[20])[2])

    def test_the_kept_window_goes_with_the_refusal(self):
        """F3 only while the refusal is held: the follow moves Owenheal again (0.4 yd, then 1.2 yd: round 21, as in
        test_the_follow_moving_it_again_forgets_it) and the refusal goes; the main stands, then sets off 13 yd in one
        round (26) and walks on. b_follow's re-send that round has its own window again (sent round 26, not the first
        send of round 16): the first re-send of follow_stalled round 28, the second round 30, the walk after them
        round 32 (with round 16's time kept: re-sends rounds 27 and 28, the walk round 29)."""
        s, out, far = self.far_away()
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 0.4))
        self.on(s, out, [far])
        s.set("Owenheal", pos=self.east(s.party["Owenheal"]["pos"], 1.2))
        self.on(s, out, [far])
        self.assertNotIn("follow_refused_once", s.guard.memory)
        self.on(s, out, [far] * 4 + [self.east(far, 13.0 + 7.0 * k) for k in range(2)])
        self.assertEqual(follows(out[26]), ("B_out_of_combat/follow_main", "Owentank 11 yd"))
        self.assertNotIn("window", s.guard.memory["follow"], "its own send's time")
        self.on(s, out, [self.east(far, 13.0 + 7.0 * k) for k in range(2, 7)])
        self.assertEqual((self.resends(out), self.walks(out)), ([2, 4, 28, 30], [6, 32]))
        self.assertIn("the follow sent again 2 times did not move it", moves(out[32])[2])

    def recorded_start(self, sim, who, rows):
        """rows (ts, Owentank, the follower) of data/observe/rounds-1312.jsonl, the follower under its follow on
        Owentank from the first row on, everybody out of combat; the refusal put back before every round (a refusal
        kept while the server follow works: the reviewer's replay_stale.py) -> the rounds' decisions."""
        s = standing_follower(sim=sim, at=rows[0][2], stood_s=30)
        out = []
        for i, (ts, main, me) in enumerate(rows):
            s.set("Owentank", pos=main)
            s.set(who, pos=me)
            s.guard.memory["follow_refused_once"] = {"at": list(me), "t": s.now[0] - 30.0}
            out.append(s.round(dt=(rows[i + 1][0] - ts) if i + 1 < len(rows) else 1.0))
        return out

    def no_stall(self, out, who):
        self.assertEqual([d["by"] for d in out if d["by"].endswith("follow_stalled")], [], who)
        self.assertEqual([moves(d) for d in out], [None] * len(out), who)

    def test_the_recorded_starts_with_a_refusal_kept(self):
        """review-small2-postapproval2-20261210: in the 12-04 recordings 3 of the main's 71 walks off 5 yd found the
        follower not moved yet that round (rounds-1312 at 482 s, Owentank 12.3 yd in one round: Owenheal and
        Owenfrost; at 545 s, 5.7 yd: Owenfrost); the server follow moved them the round after. With the refusal put
        back before every round 8eb6c37 walked in all 3 (follow_stalled, the round he set off), now in none. 545 s:
        the recording has Owentank in combat from 546 s; here everybody stays out of it."""
        t0, t1 = (-6038.6, 43.6, 407.1), (-6026.5, 45.9, 406.7)
        h0, f0 = (-6041.1, 43.6, 407.8), (-6041.2, 43.9, 407.7)
        x1, x2 = (-6036.7, 42.5, 407.5), (-6029.0, 46.0, 405.7)
        ts = (479.25, 480.35, 481.23, 482.34, 483.25, 484.36, 485.24, 486.36)
        for sim, who, me0 in ((Sim, "Owenheal", h0), (TM.Sim, "Owenfrost", f0)):
            with self.subTest(at=482, who=who):
                mes = (me0, me0, me0, me0, x1, x2, x2, x2)
                mains = (t0, t0, t0, t1, t1, t1, t1, t1)
                self.no_stall(self.recorded_start(sim, who, list(zip(ts, mains, mes))), who)
        a, b, c = (-5887.9, -104.8, 368.5), (-5884.0, -108.7, 367.2), (-5880.3, -112.6, 365.6)
        f1, f2, f3 = (-5888.9, -101.7, 369.9), (-5890.4, -104.6, 369.1), (-5884.0, -108.7, 366.4)
        rows = [(539.27, a, f1), (540.37, a, f1), (541.25, a, f1), (542.34, a, f2), (543.29, a, f2), (544.34, a, f2),
                (545.29, b, f2), (546.35, c, f3)]
        with self.subTest(at=545, who="Owenfrost"):
            self.no_stall(self.recorded_start(TM.Sim, "Owenfrost", rows), "Owenfrost")


class A600YdWalk(unittest.TestCase):
    """Supervisor msg_7336a6783da6 (1) (review-small2-followup2-20261210): longmove's Walker (D' at its defaults) on
    600 yd of open ground, Owenheal driven by this tree (the reviewer's probe_cycle.py; move_to walks at 7 yd/s).
    Its server follow never moves it: 101 s, the two re-sends only at the start, then a walk at the first stall each
    time, and longmove waits for Owenheal 5 times about 2 s (6104c14: 125 s, two re-sends before every walk and 6
    waits of 4-6 s; each refusal 71-91 yd from the last, beyond its 20 yd). A follow that works, starting 0-3 s after
    the call (a re-sent one does not restart it): 86-88 s, no walk, as before. With group_yd 24 (the reviewer's
    cycle_trace.py, review-small2-postapproval-20261210 item 1) 102 s (107 s before review-small2-postapproval3-20261210
    F3: once refused, follow_main's re-send in the round the main set off restarted the stall's window); a68cb8a
    stopped at 74 s ("Owenheal 掉队 28 码，
    等了 40 秒没跟上"): follow_main's 3 s re-send came in the round longmove stood the main to wait for Owenheal, and
    with the main standing no stall was seen after the refusal."""

    def run_walk(self, works, react=0.0, yd=600.0, **over):
        from longmove.tests import test_engine as TE
        with mock.patch.object(TE, "GUARD_FOLLOW", ("Owenfrost",)):   # Owenheal: only its tree's follow / move
            wd = TE.World([TE.walk_seg(1, (0, 0, 0), (yd, 0.0, 0.0))])
            for m in wd.m.values():
                m["pos"] = [0.0, 0.0, 0.0]
            w = TE.walker(wd, **over)
            self.assertTrue(w.start(f"0:{yd},0,0")["ok"])
            s = standing_follower(at=(0.0, 0.0, 0.0))
            pending, by, t0 = None, {}, wd.now
            for _ in range(400):
                w.tick()
                for n, m in wd.m.items():
                    s.set(n, pos=tuple(m["pos"]))
                d = s.round()
                a = d["action"] or {}
                if a.get("do") == "move":
                    wd.m["Owenheal"]["goal"], wd.m["Owenheal"]["follow"], pending = list(a["pos"]), None, None
                if a.get("do") == "follow" and works:
                    pending = wd.now + react if pending is None else pending
                    wd.m["Owenheal"]["goal"] = None
                if a.get("do") in ("move", "follow"):
                    k = (d["by"].split("/", 1)[1], a["do"])
                    by[k] = by.get(k, 0) + 1
                if pending is not None and wd.now >= pending:
                    wd.m["Owenheal"]["follow"], pending = "Owentank", None
                if w.phase != "moving":
                    break
                wd.advance()
        waits = [e for e in wd.events if e["event"] == "wait" and e.get("key") == "group"]
        return w.phase, round(wd.now - t0), by, waits

    # 2026-12-13 (wow commander msg_31a7a72d0a53 / msg_919519359d8a): two later longmove changes moved these numbers.
    # 770a013 (its gather, msg_28ab035621b4): a move_to to Owenheal every 6 s once 30 yd off kept her moving, the stall
    # was never seen, no follow_stalled walk at all, the main waited 15 times (113 s); now the gather leaves the healer /
    # the mage to their guards up to gather_guarded_yd (60), and the walks are back. 3332f04 (the start's nudge,
    # msg_b3fd5f376696): during the start (20 s) a move_to at 5 / 11 / 17 s to the still Owenheal, its guard re-sending
    # the follow in the same rounds: the first stall shows at 27 s (before: earlier), 2 more stalled re-sends (4 not
    # 2), one walk less (6 not 7), one wait more (6 not 5), 113 s not 101 (group_yd 24: 116 s not 102, 7 walks). The
    # nudge is meant for her (the 14:28 Menethil case: her follow said OK and she stood), kept.
    def test_the_follow_never_moves_it(self):
        phase, secs, by, waits = self.run_walk(False)
        self.assertEqual(phase, "arrived")
        self.assertLessEqual(abs(secs - 113), 2, secs)
        self.assertEqual(by.get(("B_out_of_combat/follow_stalled", "follow")), 4, by)
        self.assertEqual(by.get(("B_out_of_combat/follow_stalled", "move")), 6, by)
        self.assertEqual(len(waits), 6, waits)

    def test_the_follow_never_moves_it_group_yd_24(self):
        phase, secs, by, _waits = self.run_walk(False, group_yd=24.0)
        self.assertEqual(phase, "arrived")
        self.assertLessEqual(abs(secs - 116), 2, secs)
        self.assertEqual(by.get(("B_out_of_combat/follow_stalled", "follow")), 4, by)
        self.assertEqual(by.get(("B_out_of_combat/follow_stalled", "move")), 7, by)

    def test_a_follow_that_works(self):
        for react in (0.0, 1.0, 2.0, 3.0):
            with self.subTest(react=react):
                phase, secs, by, _waits = self.run_walk(True, react)
                self.assertEqual(phase, "arrived")
                self.assertTrue(86 <= secs <= 88, secs)
                self.assertNotIn(("B_out_of_combat/follow_stalled", "move"), by)
                self.assertLessEqual(by.get(("B_out_of_combat/follow_stalled", "follow"), 0), 1, by)


if __name__ == "__main__":
    unittest.main()
