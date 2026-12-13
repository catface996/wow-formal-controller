"""The shallow-water swim (wow commander 2026-12-13 msg_7aad48169489 (2)): 17:46 / 17:58 / 18:01 Westfall, the main
went 1-2 yd under the swim floor in a narrow river, longmove halted it and waited (W5), the five stood and sank, the bar
drained, the 2nd dive stopped the move ("这段路线在水下"); once anyone moved again it breathed within 1-2 s. Now in
shallow water (the main at most shallow_dz_yd under the floor, the route's next shallow_ahead_yd not more than
shallow_deep_yd under it) the walk swims on in its swim steps while every one short of air has shallow_min_air_s (40)
left and the main makes shallow_progress_yd (2) in each shallow_check_s (3); else the W5 wait as before.
python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove.tests.test_engine import NAMES, START_OFF, World, d3, walk_seg, walker

# today's three places: (where the main went under, the floor / air z over it, the river bed's lowest z on the route)
W1746 = ((-10148.0, 514.0, 19.3), 20.7, 19.3)
W1758 = ((-11049.4, 522.4, 19.2), 20.3, 19.2)
W1801 = ((-11046.4, 528.3, 19.0), 20.9, 17.9)      # water_detour "swim": deepest 17.9, swim_surface z 21.9 (floor 20.9)


class River(World):
    """A river across the route, `wide` yd in x around `at`; its bed at `bed` (the path's checkpoints there), the
    banks at bank z. In it a member swims; its bar drains while it dives in (its first 2 s in the water), while it
    stands (moved under 0.3 yd in the tick) or always (`always`), else it breathes (moving at the surface)."""

    def __init__(self, at, floor, bed, wide=30.0, left0=60.0, always=False, main_stuck=False):
        self.at, self.bank = at, floor + 1.0                   # the bank's z: the entry floor (z less the 1 yd margin)
        self.x0, self.x1 = at[0] - wide / 2, at[0] + wide / 2
        self.bed, self.left0, self.always, self.main_stuck = bed, left0, always, main_stuck
        self.start_pt = (self.x1 + 40.0, at[1], self.bank)
        self.end_pt = (self.x0 - 60.0, at[1], self.bank)
        super().__init__([walk_seg(1, self.start_pt, self.end_pt)], start=self.start_pt)
        for m in self.m.values():
            m["pos"] = [m["pos"][0] + 6.0, m["pos"][1], m["pos"][2]]   # all on the east bank
        self.entry, self.left, self.prev = {}, {}, {n: list(m["pos"]) for n, m in self.m.items()}
        self.path_plan = self._plan

    def wet(self, p):
        return self.x0 <= p[0] <= self.x1

    def _plan(self, member, target):
        here = self.m[member]["pos"]
        pts, x = [], here[0]
        while x > target[0]:
            p = [x, target[1], self.bed if self.wet((x, 0, 0)) else self.bank]
            pts.append(dict(zip("xyz", p)))
            x -= 3.0
        pts.append(dict(zip("xyz", target)))
        return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", target))}

    def advance(self, dt=1.0):
        super().advance(dt)
        for n, m in self.m.items():
            p = m["pos"]
            if not self.wet(p):
                m["swimming"], m["breath"] = False, None
                if m["pos"][2] < self.bank - 0.1:
                    m["pos"] = [p[0], p[1], self.bank]
                self.entry.pop(n, None)
                self.left.pop(n, None)
            else:
                if n == "Owentank" and self.main_stuck:
                    m["stuck"] = True
                m["swimming"] = True
                self.entry.setdefault(n, self.now)
                moved = d3(p, self.prev[n])
                if self.always or self.now - self.entry[n] < 2.0 or moved < 0.3:
                    self.left[n] = self.left.get(n, self.left0 + 1.0) - 1.0
                    m["breath"] = {"remaining_sec": self.left[n], "max_sec": 60, "state": "draining"}
                else:
                    self.left.pop(n, None)
                    m["breath"] = None
            self.prev[n] = list(m["pos"])


def go(place, ticks=120, **kw):
    at, floor, bed = place
    over = kw.pop("over", {})
    wd = River(at, floor, bed, **kw)
    w = walker(wd, **dict(START_OFF, **dict({"shallow_swim": 1}, **over)))
    assert w.start(f"0:{wd.end_pt[0]},{wd.end_pt[1]},{wd.end_pt[2]}")["ok"]
    wd.run(w, ticks)
    return wd, w


def ev(wd, name):
    return [e for e in wd.events if e["event"] == name]


class ShallowSwim(unittest.TestCase):
    def test_today_s_three_places_are_swum_across(self):
        for place in (W1746, W1758, W1801):
            wd, w = go(place)
            self.assertEqual(w.phase, "arrived", (place, w.why))
            sh = ev(wd, "shallow_swim")
            self.assertEqual([e["state"] for e in sh][:1], ["on"], (place, sh))
            self.assertIn("done", [e["state"] for e in sh], place)
            self.assertFalse(ev(wd, "dive"), (place, "no dive counted"))
            self.assertFalse([e for e in ev(wd, "wait") if e["key"] == "water"], (place, "no water wait"))
            self.assertFalse(ev(wd, "water_learned"), place)
            on = sh[0]
            self.assertLessEqual(on["ref_z"] - on["at"][2], 2.0, place)
            self.assertGreaterEqual(min(wd.left.values(), default=60.0), 40.0, place)

    def test_deep_water_waits_and_stops_as_before(self):
        at, floor, _bed = W1758
        wd, w = go((at, floor, floor - 6.0), always=True)
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("潜到水下没气", w.why)
        no = ev(wd, "shallow_swim")
        self.assertEqual([(e["state"], e["why"]) for e in no][:1], [("no", "deep_ahead")], no)
        self.assertTrue([e for e in ev(wd, "wait") if e["key"] == "water"])
        self.assertEqual(len(ev(wd, "dive")), 2)

    def test_under_40_s_of_air_it_falls_back_to_the_wait(self):
        wd, w = go(W1758, ticks=8, left0=39.0)
        sh = ev(wd, "shallow_swim")
        self.assertEqual([(e["state"], e["why"]) for e in sh][:1], [("no", "air")], sh)
        self.assertEqual((w.wait or ("",))[0], "water", w.wait)

    def test_no_progress_in_3_s_falls_back_to_the_wait(self):
        wd, w = go(W1758, ticks=30, main_stuck=True)
        sh = ev(wd, "shallow_swim")
        self.assertEqual([e["state"] for e in sh][:2], ["on", "off"], sh)
        self.assertEqual(sh[1]["why"], "no_progress")
        self.assertTrue(ev(wd, "dive"), "the W5 wait counts its dive again")

    def test_air_running_low_while_swimming_falls_back(self):
        """Every one swims but the bar drains all the way (not shallow after all): off at 39 s left."""
        wd, w = go(W1758, ticks=40, always=True, wide=300.0)
        sh = ev(wd, "shallow_swim")
        self.assertEqual([e["state"] for e in sh][:2], ["on", "off"], sh)
        self.assertEqual(sh[1]["why"], "air")
        self.assertTrue(all(v >= 38.0 for v in sh[1]["wet"].values() if v is not None), sh[1])

    def test_switch_off_is_the_wait_as_before(self):
        wd, w = go(W1758, ticks=20, over={"shallow_swim": 0})
        self.assertFalse(ev(wd, "shallow_swim"))
        self.assertTrue([e for e in ev(wd, "wait") if e["key"] == "water"])


if __name__ == "__main__":
    unittest.main()
