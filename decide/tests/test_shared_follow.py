"""shared.unfollow_first: while the server follow is on, a cast bar waits a round for stop_follow; everything else
passes. Run from the project root: python -m unittest discover -s decide/tests -t ."""
import unittest

from decide.tree import HOLD
from decide.trees import shared as S

BOOK = {1: {"id": 1, "name": "Heal"}, 2: {"id": 2, "name": "Renew"}, 3: {"id": 3, "name": "Power Word: Shield"},
        4: {"id": 4, "name": "Lesser Heal"}}
BAR_S = {"Heal": 3.0, "Lesser Heal": 2.0}


class Ctx:
    def __init__(self, following=True):
        self.memory = {"follow": {"id": "2136", "sent": 0.0}} if following else {}

    def spell(self, sid):
        return BOOK.get(sid)


def secs(c, entry):
    return BAR_S.get(entry.get("name"), 0.0)


def wrap(act):
    return S.unfollow_first(lambda c: act, secs)


class UnfollowFirst(unittest.TestCase):
    def test_cast_bar_first_becomes_stop_follow(self):
        a = wrap({"do": "cast", "spell": 1, "target": "2136", "fallback": [{"spell": 2, "target": "2136"}]})(Ctx())
        self.assertEqual(a["do"], "stop_follow")
        self.assertIn("Heal on 2136", a["why"])

    def test_instant_first_keeps_only_instant_fallbacks(self):
        a = wrap({"do": "cast", "spell": 3, "target": "2136",
                  "fallback": [{"spell": 1, "target": "2136"}, {"spell": 4, "target": "2136"}, {"spell": 2, "target": "2136"}]})(Ctx())
        self.assertEqual((a["do"], a["spell"], a["fallback"]), ("cast", 3, [{"spell": 2, "target": "2136"}]))

    def test_instant_with_only_bar_fallbacks_drops_the_list(self):
        a = wrap({"do": "cast", "spell": 3, "target": "2136", "fallback": [{"spell": 1, "target": "2136"}]})(Ctx())
        self.assertNotIn("fallback", a)

    def test_moves_holds_and_none_pass(self):
        mv = {"do": "move", "pos": [1.0, 2.0, 3.0]}
        self.assertIs(wrap(mv)(Ctx()), mv)
        self.assertIs(wrap(HOLD)(Ctx()), HOLD)
        self.assertIsNone(wrap(None)(Ctx()))

    def test_not_following_leaves_the_cast_alone(self):
        act = {"do": "cast", "spell": 1, "target": "2136", "fallback": [{"spell": 4}]}
        self.assertIs(wrap(act)(Ctx(following=False)), act)

    def test_unknown_spell_counts_as_instant(self):
        a = wrap({"do": "cast", "spell": 99})(Ctx())
        self.assertEqual(a["do"], "cast")

    def test_keeps_the_rule_name(self):
        def c2_danger(c):
            return None
        self.assertEqual(S.unfollow_first(c2_danger, secs).__name__, "c2_danger")


class StopFollowRefused(unittest.TestCase):
    """learn_common: a refused stop_follow must not leave memory["follow"] set for ever."""

    class C:
        def __init__(self):
            self.memory = {"follow": {"id": "2136", "sent": 0.0}}
            self.now = 10.0
            self.my = {"id": "2137", "pos": [0.0, 0.0, 0.0]}

        def spell(self, sid):
            return None

    def learn(self, c, error):
        S.learn_common(c, {"action": {"do": "stop_follow"}, "result": {"ok": False, "error": error}, "t": c.now})

    def test_two_refusals_end_the_follow(self):
        c = self.C()
        self.learn(c, "stop_follow: ERR busy")
        self.assertIsNotNone(c.memory["follow"])
        self.learn(c, "stop_follow: ERR busy")
        self.assertIsNone(c.memory["follow"])
        self.assertEqual(c.memory["stop_follow_fails"], 0)

    def test_not_following_ends_it_at_once(self):
        c = self.C()
        self.learn(c, "stop_follow: ERR not following anyone")
        self.assertIsNone(c.memory["follow"])

    def test_accepted_resets_the_count(self):
        c = self.C()
        self.learn(c, "stop_follow: ERR busy")
        S.learn_common(c, {"action": {"do": "stop_follow"}, "result": {"ok": True}, "t": c.now})
        self.assertEqual((c.memory["follow"], c.memory["stop_follow_fails"]), (None, 0))


if __name__ == "__main__":
    unittest.main()
