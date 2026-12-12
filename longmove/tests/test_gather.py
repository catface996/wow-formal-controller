"""Gathering (wow commander 2026-12-12): a member farther than group_yd from the main walks to it (move_to, the
healer / the mage too), the main waits regroup_max_s at most, then the stop names everyone still off."""
import unittest

from longmove import config
from longmove.engine import brief_of
from longmove.tests.test_engine import LONG, START_OFF, World, walker


def far_start(**over):
    wd = World(LONG)
    wd.m["Owenblade"]["pos"] = [-150.0, 0.0, 0.0]      # 150 yd behind, out of a follow's reach
    wd.m["Owenheal"]["pos"] = [-60.0, 0.0, 0.0]        # the healer: its guard's follow (follow_skip) fails too
    w = walker(wd, **dict(START_OFF, **over))
    assert w.start("0:400,0,0")["ok"]
    return wd, w


class Gather(unittest.TestCase):
    def test_the_far_ones_walk_to_the_main_and_the_move_goes_on(self):
        wd, w = far_start()
        wd.run(w, 1)
        self.assertEqual(w.wait_key if hasattr(w, "wait_key") else w.wait[0], "group")
        self.assertIn("Owenblade", w.wait[1])
        self.assertTrue(wd.sent("move_to", "Owenblade"), "a walk to the main, not a follow")
        self.assertTrue(wd.sent("move_to", "Owenheal"))
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertIsNone(w.state()["stragglers"])

    def test_one_who_cannot_come_stops_it_with_the_list(self):
        wd, w = far_start()
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, int(config.DEFAULTS["regroup_max_s"]) + 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("没到齐：Owenblade 离主力 150 码", w.why)
        st = w.state()["stragglers"]
        self.assertEqual([x["member"] for x in st], ["Owenblade"])
        self.assertEqual(brief_of(w.state())["stragglers"][0]["yd"], 150)

    def test_the_default_is_60_s_and_the_flight_gather_keeps_its_own(self):
        self.assertEqual((config.DEFAULTS["regroup_max_s"], config.DEFAULTS["gather_max_s"]), (60.0, 30.0))

    def test_it_waits_regroup_max_s_not_straggle_max_s(self):
        wd, w = far_start(regroup_max_s=60.0, straggle_max_s=20.0)
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, 30)
        self.assertEqual(w.phase, "moving")
        wd.run(w, 40)
        self.assertEqual(w.phase, "stopped")


if __name__ == "__main__":
    unittest.main()
