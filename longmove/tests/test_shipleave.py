"""Off a ship into the water (wow commander 2026-12-13 msg_368187ba1c48 / msg_617efcead327: 08:19 Menethil, Owenfrost
left the ship into the water at z -12, the transport flag went on again, and he drowned): after the leave the long
move walks one who swims to the nearest member on dry ground, and a flag that stays on while the ship sails away
from him is stale (position wins). python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove.tests.test_engine import NAMES, Shuttle, World, d3, walk_seg, walker

PIER_A, PIER_B, END = (100.0, 0.0, 0.0), (600.0, 0.0, 0.0), (650.0, 0.0, 0.0)


class Wet(World):
    """The far side: leave_transport puts `wet` 3 yd off the deck into the water (z -12, swimming); `stale` keeps
    his transport flag on after the leave (he does not ride on)."""

    def __init__(self, segs, wet=(), stale=()):
        super().__init__(segs)
        self.wet, self.stale = set(wet), set(stale)

    def call(self, member, tool, **a):
        out = super().call(member, tool, **a)
        m = self.m[member]
        if tool == "leave_transport" and m["pos"][0] > 300:      # the far pier
            if member in self.wet:
                m["pos"] = [m["pos"][0], m["pos"][1], -12.0]
                m["swimming"] = True
            if member in self.stale:
                m["transport"] = True                            # the flag lags; aboard stays None
                self.stale_until = self.now + 40.0               # ... for 40 s (leave_max_s is 20)
        if tool == "move_to" and member in self.wet and m["pos"][2] < 0:
            m["swimming"] = False                                # walked out onto the pier
            m["goal"] = [a["x"], a["y"], a["z"]]
        return out


    def advance(self, dt=1.0):
        super().advance(dt)
        if getattr(self, "stale_until", None) is not None and self.now >= self.stale_until:
            for n in self.stale:
                if not self.m[n]["aboard"]:
                    self.m[n]["transport"] = False
            self.stale_until = None


def ride(**kw):
    segs = [walk_seg(1, (0, 0, 0), PIER_A, "Menethil"),
            {"n": 2, "kind": "boat", "from": {"name": "Menethil", "pos": list(PIER_A), "map": 0},
             "to": {"name": "Auberdine", "pos": list(PIER_B), "map": 0},
             "info": {"path": 293, "transport": "Bravery"}, "seconds": 120},
            walk_seg(3, PIER_B, END, "终点")]
    wd = Wet(segs, **kw)
    wd.vehicle = Shuttle("s1", "ship", (100.0, 25.0, 0.0), (600.0, 25.0, 0.0), 0, wd.now, dock_s=30.0,
                         move_s=60.0, reach=40.0, seen_yd=5000.0)
    w = walker(wd)
    w.start("0:650,0,0")
    return wd, w


class OffIntoTheWater(unittest.TestCase):
    def test_one_off_into_the_water_is_walked_to_dry_ground(self):
        wd, w = ride(wet=("Owenfrost",))
        wd.run(w, 600)
        self.assertEqual(w.phase, "arrived", w.why)
        a = [e for e in wd.events if e["event"] == "leave_ashore"]
        self.assertEqual(len(a), 1)
        self.assertIn("Owenfrost", a[0]["sent"])
        self.assertIn(a[0]["sent"]["Owenfrost"]["ref"], set(NAMES) - {"Owenfrost"})

    def test_all_dry_no_ashore_line(self):
        wd, w = ride()
        wd.run(w, 600)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "leave_ashore"])

    def test_a_stale_flag_after_the_leave_does_not_hold_the_ride(self):
        wd, w = ride(stale=("Owenblade",))
        wd.run(w, 600)
        self.assertEqual(w.phase, "arrived", w.why)          # before: "Owenblade 20 秒没下来" (a split stop)
        self.assertFalse(w.split)
        self.assertLess(d3(wd.m["Owenblade"]["pos"], END), 30.0)


if __name__ == "__main__":
    unittest.main()
