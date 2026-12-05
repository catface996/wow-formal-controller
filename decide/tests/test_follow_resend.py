"""Fewer follow re-sends (user 2026-12-04 "减少重复跟随"). Live 13:12-13:22 the server follow lagged 5-8 yd behind
a walking main and Owenheal / Owenfrost re-sent follow 90 times while it was on; 83 of them while the follower was
walking within 10 yd. shared.b_follow now re-sends within FOLLOW_RESEND_YD only when the follower stood still for
REFOLLOW_S (the follow broke); farther it re-sends every REFOLLOW_S as before. Run from the project root:
python -m unittest discover -s decide/tests -t ."""
import unittest

from decide.tests.test_healer import Sim, act
from decide.trees import shared as S


def follows(s):
    return [a for a in s.sent if a[0] == "follow"]


class FewerFollowResends(unittest.TestCase):
    def test_walking_behind_the_main_is_not_sent_again(self):
        s = Sim()
        s.set("Owentank", pos=(8, 0, 0))
        self.assertEqual(act(s.round())["do"], "follow")
        for i in range(1, 10):                            # both walk east 3 yd a round, Owenheal 7 yd behind
            s.set("Owenheal", pos=(3.0 * i, 0, 0))
            s.set("Owentank", pos=(3.0 * i + 7, 0, 0))
            d = s.round()
            self.assertIsNone(d["action"], f"round {i}: {d['by']}")

    def test_standing_short_of_the_main_sends_it_again(self):
        s = Sim()
        s.set("Owentank", pos=(8, 0, 0))
        s.round()                                         # follow sent
        self.assertIsNone(s.round()["action"])
        self.assertIsNone(s.round()["action"])
        d = s.round()                                     # 3 s, not moved, still 8 yd: the follow broke
        self.assertEqual(act(d)["do"], "follow")
        self.assertIn("not moving", act(d)["why"])

    def test_stopping_after_walking_counts_from_when_it_stopped(self):
        s = Sim()
        s.set("Owentank", pos=(8, 0, 0))
        s.round()
        for i in range(1, 5):
            s.set("Owenheal", pos=(3.0 * i, 0, 0))
            s.set("Owentank", pos=(3.0 * i + 7, 0, 0))
            s.round()
        stops = [s.round()["action"] for _ in range(2)]   # stands at 12, main at 19: 2 s, still waits
        self.assertEqual(stops, [None, None])
        self.assertEqual(act(s.round())["do"], "follow")  # 3 s still

    def test_far_behind_is_sent_again_every_3_s_even_while_walking(self):
        s = Sim()
        s.set("Owentank", pos=(15, 0, 0))
        s.round()
        acts = []
        for i in range(1, 5):                             # walking, but 15 yd behind
            s.set("Owenheal", pos=(2.0 * i, 0, 0))
            s.set("Owentank", pos=(2.0 * i + 15, 0, 0))
            acts.append(act(s.round()).get("do"))
        self.assertEqual(acts, [None, None, "follow", None])

    def test_within_5_yd_never(self):
        s = Sim()
        s.set("Owentank", pos=(8, 0, 0))
        s.round()
        s.set("Owentank", pos=(3, 0, 0))
        self.assertEqual([s.round()["action"] for _ in range(6)], [None] * 6)

    def test_limits(self):
        self.assertEqual((S.FOLLOW_MAX_YD, S.FOLLOW_RESEND_YD, S.REFOLLOW_S), (5.0, 10.0, 3.0))


if __name__ == "__main__":
    unittest.main()
