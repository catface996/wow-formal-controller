"""The paladin's and the rogue's far follow (decide/trees/farfollow.py; wow commander 2026-12-13 msg_89a4076ab030):
out of combat, more than 40 yd from the main and loot+ with nothing waiting -> a walk to the main; within 40 yd as
before. Each round goes the real way (module 2's pipeline -> the guard -> its executor on a fake game).
Run from the project root: python -m unittest discover -s decide/tests -t ."""
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from decide.tests import test_paladin as TP
from decide.tests import test_rogue as TR
from decide.trees import farfollow


class Files:
    """farfollow's two files in a temp dir (none written: nothing waits)."""

    def __init__(self):
        d = Path(tempfile.mkdtemp())
        self.req, self.snap = d / "corpse_request.json", d / "snapshot.json"
        self.p = [mock.patch.object(farfollow, "REQUEST_PATH", self.req),
                  mock.patch.object(farfollow, "SNAPSHOT_PATH", self.snap)]
        for p in self.p:
            p.start()

    def stop(self):
        for p in self.p:
            p.stop()

    def request(self, until, mtime=None):
        self.req.write_text(json.dumps({"until": until, "why": "fight", "run": 7}))
        if mtime is not None:
            os.utime(self.req, (mtime, mtime))

    def window(self, until, can):
        self.snap.write_text(json.dumps({"loot_window": {"until": until, "by": ["fight"]},
                                         "corpses": [{"id": "9", "can": can, "looted": []}]}))


def moves(sim):
    return [a for t, a in sim.sent if t == "move_to"]


class Base(unittest.TestCase):
    def setUp(self):
        self.files = Files()
        self.addCleanup(self.files.stop)


class Rogue(Base):
    def sim(self, tank_at):
        s = TR.Sim()
        s.set("Owentank", pos=tank_at)
        return s

    def test_walks_to_a_main_beyond_40_yd(self):
        s = self.sim((60, 0, 0))
        d = s.round()
        self.assertEqual(TR.by(d), "far_follow/walk")
        self.assertEqual(TR.act(d)["do"], "move")
        self.assertEqual(TR.act(d)["pos"][:2], [60.0, 0.0])
        self.assertIn("far follow: walk to Owentank", TR.act(d)["why"])
        self.assertEqual(len(moves(s)), 1)

    def test_within_40_yd_as_before(self):
        s = self.sim((35, 0, 0))
        d = s.round()
        self.assertEqual(TR.by(d), "B_out_of_combat")
        self.assertEqual(moves(s), [])

    def test_goes_on_until_8_yd_then_as_before(self):
        s = self.sim((60, 0, 0))
        self.assertEqual(TR.by(s.round()), "far_follow/walk")
        s.set("Owenblade", pos=(30, 0, 0))     # inside 40 yd now, the walk still goes
        s.set("Owentank", pos=(60, 10, 0))     # the main moved: a new walk at once
        d = s.round()
        self.assertEqual(TR.by(d), "far_follow/walk")
        self.assertEqual(TR.act(d)["pos"][:2], [60.0, 10.0])
        s.set("Owenblade", pos=(55, 8, 0))     # within 8 yd: over
        d = s.round()
        self.assertEqual(TR.by(d), "B_out_of_combat")
        self.assertNotIn("far_follow", s.guard.memory)
        s.set("Owenblade", pos=(35, 10, 0))    # 25 yd: no new walk starts below 40
        self.assertEqual(TR.by(s.round()), "B_out_of_combat")

    def test_no_resend_of_the_same_walk_within_1_5_s(self):
        s = self.sim((60, 0, 0))
        s.round(dt=0.5)
        d = s.round(dt=0.5)
        self.assertEqual(TR.by(d), "far_follow/walk")
        self.assertIsNone(d["action"])         # HOLD: the walk goes on
        self.assertEqual(moves(s), [])

    def test_loot_run_requested_no_walk(self):
        s = self.sim((60, 0, 0))
        self.files.request(s.now[0] + 30, mtime=s.now[0])
        self.assertEqual(TR.by(s.round()), "B_out_of_combat")

    def test_old_request_file_does_not_hold(self):
        s = self.sim((60, 0, 0))
        self.files.request(s.now[0] + 300, mtime=s.now[0] - 200)   # mtime + 120 s is over
        self.assertEqual(TR.by(s.round()), "far_follow/walk")

    def test_ended_request_does_not_hold(self):
        s = self.sim((60, 0, 0))
        self.files.request(s.now[0] - 5, mtime=s.now[0])
        self.assertEqual(TR.by(s.round()), "far_follow/walk")

    def test_corpse_to_loot_no_walk(self):
        s = self.sim((60, 0, 0))
        self.files.window(s.now[0] + 60, ["Owentank"])
        self.assertEqual(TR.by(s.round()), "B_out_of_combat")

    def test_looted_corpse_or_closed_window_walks(self):
        s = self.sim((60, 0, 0))
        self.files.window(s.now[0] + 60, [])
        self.assertEqual(TR.by(s.round()), "far_follow/walk")
        s2 = self.sim((60, 0, 0))
        self.files.window(s2.now[0] - 1, ["Owentank"])
        self.assertEqual(TR.by(s2.round()), "far_follow/walk")

    def test_unreadable_file_waits(self):
        s = self.sim((60, 0, 0))
        self.files.snap.write_text("{half")
        self.assertEqual(TR.by(s.round()), "B_out_of_combat")

    def test_corpse_appears_mid_walk_ends_it(self):
        s = self.sim((60, 0, 0))
        s.round()
        self.files.window(s.now[0] + 60, ["Owenblade"])
        self.assertEqual(TR.by(s.round()), "B_out_of_combat")
        self.assertNotIn("far_follow", s.guard.memory)

    def test_fight_no_walk(self):
        s = self.sim((60, 0, 0))
        s.round()
        s.fight([TR.mob("m1", (62, 0, 0), attacking="Owentank")], tank_target="m1")
        d = s.round()
        self.assertNotIn("far_follow", TR.by(d))
        self.assertNotIn("far_follow", s.guard.memory)

    def test_main_beyond_the_area_is_walked_to(self):
        s = self.sim((150, 0, 0))   # farther than context.AREA_YD: c.main is a local one, the party's main is used
        d = s.round()
        self.assertEqual(TR.by(d), "far_follow/walk")
        self.assertEqual(TR.act(d)["pos"][:2], [150.0, 0.0])

    def test_beyond_400_yd_left_alone(self):
        s = self.sim((450, 0, 0))
        self.assertNotIn("far_follow", TR.by(s.round()))
        self.assertEqual(moves(s), [])


class Paladin(Base):
    def test_walks_beyond_40_yd(self):
        s = TP.Sim()
        s.set("Owentank", pos=(60, 0, 0))
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/far_follow/walk")
        self.assertEqual(TP.act(d)["pos"][:2], [60.0, 0.0])

    def test_within_40_yd_as_before(self):
        s = TP.Sim()
        s.set("Owentank", pos=(30, 0, 0))
        d = s.round()
        self.assertEqual(d["by"], "Owenlight/assist/idle")
        self.assertEqual(moves(s), [])


class Switch(unittest.TestCase):
    def test_default_on_false_turns_it_off(self):
        ctx = lambda v: types.SimpleNamespace(setting=lambda k, d=None: d if v is None else v)  # noqa: E731
        self.assertTrue(farfollow.on(ctx(None)))
        self.assertTrue(farfollow.on(ctx(True)))
        self.assertFalse(farfollow.on(ctx(False)))


if __name__ == "__main__":
    unittest.main()
