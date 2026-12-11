"""decide/trees/shared.py helpers added 2026-12-04 (reviews/review-trees-20261204.md issues 3, 4, 5, 6 and the dead
mobs): spot_ok / clear_spot, walk_state, no_cast_in_gcd, idle_near, drop_dead, learn_common's global cooldown.
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import math
import unittest

from decide.tree import HOLD
from decide.trees import shared as S

ME = "2137"


class Ctx:
    """Just what the helpers read: my pos, mobs, the members' records (attackers), marks, memory, flags, now."""

    def __init__(self, pos=(0.0, 0.0, 0.0), mobs=(), marks=None, now=100.0):
        self.now = now
        self.memory, self.flags = {}, {}
        self.my = {"id": ME, "pos": list(pos)}
        self.info = {"collected": {"mobs": [dict(m) for m in mobs], "members": {}}}
        self.marks = marks or {}

    @property
    def mobs(self):
        return self.info["collected"]["mobs"]

    @property
    def collected(self):
        return self.info["collected"]["members"]

    def marked(self, *kinds):
        return {k for kind in kinds for k in (self.marks.get(kind) or {})}

    def spell(self, sid):
        return {"id": sid, "name": "X"}


def mob(mid, pos, attacking=None, reaction="hostile", hp=100):
    return {"id": mid, "pos": [float(v) for v in pos], "attacking": attacking, "reaction": reaction, "hp_pct": hp,
            "target": {"id": "2136"} if attacking else None}


class Spots(unittest.TestCase):
    def test_spot_ok_reasons(self):
        c = Ctx(mobs=[mob("F", (20, 0, 0), "Owentank"), mob("I", (0, 30, 0))])
        self.assertEqual(S.spot_ok(c, [25, 0, 0]), "fight_mob")
        self.assertEqual(S.spot_ok(c, [5, 25, 0]), "idle_mob")
        self.assertEqual(S.spot_ok(c, [0, 50, 0]), "idle_path", "the straight walk passes the idle mob")
        self.assertIsNone(S.spot_ok(c, [-20, 0, 0]))
        self.assertIsNone(S.spot_ok(c, [25, 0, 0], skip={"F"}), "its own target does not count")

    def test_a_controlled_mob_counts_as_idle(self):
        c = Ctx(mobs=[mob("S", (0, 20, 0), "Owenheal")], marks={"sheep": {"S": 1e9}})
        self.assertEqual(S.spot_ok(c, [0, 7, 0]), "idle_mob", "13 yd from a sheep: 15 wanted")
        self.assertEqual(S.spot_ok(c, [0, 30, 0], idle_yd=0), "idle_path", "and no walk past it")

    def test_clear_spot_shortest_walk_or_none(self):
        c = Ctx(pos=(-50, 0, 0), mobs=[mob("T", (0, 0, 0), "Owentank")])
        p = S.clear_spot(c, [0, 0, 0], 28)
        self.assertAlmostEqual(math.dist(p[:2], (0, 0)), 28, places=3)
        self.assertEqual([round(v, 1) for v in p[:2]], [-28.0, 0.0], "straight in when nothing is in the way")
        c = Ctx(pos=(-50, 0, 0), mobs=[mob("T", (0, 0, 0), "Owentank"), mob("I", (-28, 0, 0))])
        p = S.clear_spot(c, [0, 0, 0], 28)
        self.assertGreaterEqual(math.dist(p[:2], (-28, 0)), 15)
        self.assertGreaterEqual(S.seg_dist((-28, 0), (-50, 0), p[:2]), 10)
        c = Ctx(pos=(-50, 0, 0), mobs=[mob("T", (0, 0, 0), "Owentank"), mob("I", (-45, 0, 0))])
        self.assertIsNone(S.clear_spot(c, [0, 0, 0], 28), "every walk passes the idle mob: no spot, no fallback")
        self.assertIn("idle_path", c.flags["spot_why"])

    def test_clear_spot_near_the_anchor(self):
        c = Ctx(pos=(-50, 0, 0), mobs=[mob("T", (0, 0, 0), "Owentank")])
        self.assertIsNone(S.clear_spot(c, [0, 0, 0], 28, near=[60, 0, 0], near_yd=30))
        self.assertIsNotNone(S.clear_spot(c, [0, 0, 0], 28, near=[-10, 0, 0], near_yd=30))


class Walking(unittest.TestCase):
    def test_stuck_after_two_still_rounds(self):
        c = Ctx()
        c.memory["move"] = {"to": [30.0, 0.0, 0.0], "sent": 100.0, "started": 100.0}
        for t in (100.0, 101.0):
            c.now = t
            S.walk_state(c)
            self.assertTrue(c.flags["walking"])
        c.now = 102.0
        S.walk_state(c)
        self.assertFalse(c.flags["walking"])
        self.assertEqual(c.memory["move_stuck"]["to"], [30.0, 0.0, 0.0])
        self.assertIsNone(S.go(c, [30.0, 1.0, 0.0], "again"), "the same walk is not sent again at once")
        self.assertTrue(c.flags.get("stuck"))
        self.assertEqual(S.go(c, [0.0, 30.0, 0.0], "elsewhere")["do"], "move")

    def test_walking_while_it_advances(self):
        c = Ctx()
        c.memory["move"] = {"to": [30.0, 0.0, 0.0], "sent": 100.0, "started": 100.0}
        for i, t in enumerate((100.0, 101.0, 102.0, 103.0)):
            c.now, c.my["pos"] = t, [5.0 * i, 0.0, 0.0]
            S.walk_state(c)
            self.assertTrue(c.flags["walking"], t)

    def test_stop_here(self):
        c = Ctx(pos=(1.234, 2.0, 3.0))
        self.assertEqual(S.stop_here(c, "x"), {"do": "move", "pos": [1.23, 2.0, 3.0], "why": "x"})


class GlobalCooldown(unittest.TestCase):
    def test_any_accepted_cast_starts_it(self):
        c = Ctx()
        S.learn_common(c, {"action": {"do": "cast", "spell": 1}, "result": {"ok": True, "spell_id": 1}, "t": 100.0})
        self.assertEqual(c.memory["gcd_until"], 100.0 + S.GCD_S)
        c.now = 101.0
        self.assertTrue(S.gcd(c))
        c.now = 101.6
        self.assertFalse(S.gcd(c))

    def test_a_refused_cast_does_not(self):
        c = Ctx()
        S.learn_common(c, {"action": {"do": "cast", "spell": 1}, "result": {"ok": False, "tried": []}, "t": 100.0})
        self.assertNotIn("gcd_until", c.memory)

    def test_the_wrapper(self):
        cast = {"do": "cast", "spell": 1}
        move = {"do": "move", "pos": [1.0, 1.0, 1.0]}
        c = Ctx()
        c.memory["gcd_until"] = c.now + 1
        self.assertIs(S.no_cast_in_gcd(lambda c: cast)(c), HOLD)
        self.assertIsNone(S.no_cast_in_gcd(lambda c: cast, hold=False)(c))
        self.assertIs(S.no_cast_in_gcd(lambda c: move)(c), move)
        c.memory["gcd_until"] = 0
        self.assertIs(S.no_cast_in_gcd(lambda c: cast)(c), cast)


class AroundAndDead(unittest.TestCase):
    def test_idle_near(self):
        c = Ctx(mobs=[mob("F", (3, 0, 0), "Owentank"), mob("I", (9, 0, 0)), mob("N", (5, 0, 0), reaction="neutral")])
        self.assertEqual([x["id"] for x in S.idle_near(c, [0, 0, 0], 8)], ["I"], "8 + 2 yd, hostile, not fighting")
        self.assertEqual(S.idle_near(c, [0, 0, 0], 6), [])

    def test_drop_dead(self):
        """Only the server's word makes a mob dead: a mob read with hp 0 is alive (the record lists no corpses;
        Supervisor msg_a988fd77cfd8 F1, Gnomeregan 2026-12-11 03:55: a 0 % elite hit the tank ~95 s while every
        guard left it out)."""
        c = Ctx(mobs=[mob("A", (1, 0, 0), "Owentank", hp=0), mob("B", (2, 0, 0), "Owentank")])
        self.assertEqual(S.drop_dead(c), set(), "hp 0 is alive")
        self.assertEqual([x["id"] for x in c.mobs], ["A", "B"])
        self.assertIn("A", S.fighting_ids(c))
        c = Ctx(mobs=[mob("A", (1, 0, 0), hp=0)])
        self.assertEqual((S.drop_dead(c), [x["id"] for x in c.mobs]), (set(), ["A"]), "with no target too")
        c = Ctx(mobs=[mob("B", (2, 0, 0), "Owentank")])
        S.learn_common(c, {"action": {"do": "attack", "target": "B"},
                           "result": {"ok": False, "error": "attack: ERR target is already dead"}, "t": 100.0})
        S.drop_dead(c)
        self.assertEqual(c.mobs, [], "the server said so")
        self.assertNotIn("B", S.fighting_ids(c))
        c = Ctx(mobs=[mob("B", (2, 0, 0), "Owentank", hp=0)])
        c.memory["dead"] = {"B": 100.0 - S.DEAD_FORGET_S - 1}
        self.assertEqual((S.drop_dead(c), c.memory["dead"]), (set(), {}), "the server's word is forgotten after 60 s")


if __name__ == "__main__":
    unittest.main()
