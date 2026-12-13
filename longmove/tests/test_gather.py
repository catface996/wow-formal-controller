"""Gathering (wow commander 2026-12-12): a member farther than group_yd from the main walks to it (move_to; the
healer / the mage, follow_skip, only beyond gather_guarded_yd: commander 2026-12-13 msg_919519359d8a), the main waits
regroup_max_s at most, then the stop names everyone still off."""
import unittest

from longmove import config
from longmove.engine import brief_of
from longmove.tests.test_engine import LONG, START_OFF, World, walker


def far_start(**over):
    wd = World(LONG)
    wd.m["Owenblade"]["pos"] = [-150.0, 0.0, 0.0]      # 150 yd behind, out of a follow's reach
    wd.m["Owenheal"]["pos"] = [-80.0, 0.0, 0.0]        # the healer beyond gather_guarded_yd: its guard's follow fails too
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

    def test_the_healer_and_the_mage_within_gather_guarded_yd_are_left_to_their_guards(self):
        """45 yd behind (beyond group_yd 30, within gather_guarded_yd 60): the rogue gets the gather's move_to, the
        healer and the mage none (their guards follow; a move_to every few seconds hid that follow's stall from
        decide's follow_stalled, A600YdWalk); the main waits for them all the same, and the move arrives."""
        wd = World(LONG)
        for n in ("Owenblade", "Owenheal", "Owenfrost"):
            wd.m[n]["pos"] = [-45.0, 0.0, 0.0]
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 1)
        self.assertEqual(w.wait[0], "group")
        self.assertTrue(wd.sent("move_to", "Owenblade"))
        self.assertEqual((wd.sent("move_to", "Owenheal"), wd.sent("move_to", "Owenfrost")), ([], []))
        self.assertEqual(sorted(e["member"] for e in wd.events if e["event"] == "gather"), ["Owenblade"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_gather_guarded_yd_below_group_yd_counts_as_group_yd(self):
        """Set below group_yd it is group_yd: the healer 45 yd off gets the move_to as anyone."""
        wd = World(LONG)
        wd.m["Owenheal"]["pos"] = [-45.0, 0.0, 0.0]
        w = walker(wd, **dict(START_OFF, gather_guarded_yd=10.0))
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 1)
        self.assertTrue(wd.sent("move_to", "Owenheal"))

    def test_the_default_is_60_s_and_the_flight_gather_keeps_its_own(self):
        self.assertEqual(config.DEFAULTS["gather_guarded_yd"], 60.0)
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
