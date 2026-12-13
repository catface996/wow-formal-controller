"""The move's end on another level (wow commander 2026-12-13 msg_8a9fe2021053: 02:45:53 Ironforge, a walk to
(-4647, -1120, 513.8) whose last 25 yd climbed from the street, z 501.3, to z 513.7; the next walk from there got
no_path): end_high (a warning when the plan's last end_check_yd rise more than end_rise_yd) and end_probe (at the
move's end a path_plan back to the route's point end_check_yd before it; not complete -> end_trap).
python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove.engine import brief_of
from longmove.tests.test_engine import START_OFF, World, d3, walk_seg, walker

STREET = (-4628.9, -1136.7, 501.3)
END = (-4647.0, -1120.0, 513.7)


def route(start, end, rise_at=25.0):
    """Flat at the start's z, then the last rise_at yd straight up to the end's z."""
    sx, sy, sz = start
    ex, ey, ez = end
    d = d3((sx, sy, 0), (ex, ey, 0))
    pts, k = [], 0
    while k * 10.0 < d - rise_at:
        f = k * 10.0 / d
        pts.append([sx + (ex - sx) * f, sy + (ey - sy) * f, sz])
        k += 1
    f = (d - rise_at) / d
    pts.append([sx + (ex - sx) * f, sy + (ey - sy) * f, sz])
    pts.append(list(end))
    return [dict(zip("xyz", p)) for p in pts]


def run(end, back_status="complete", ticks=80, **over):
    start = (STREET[0] - 120.0, STREET[1], STREET[2])
    wd = World([walk_seg(1, start, end)], start=start)
    probes = []

    def plan(member, target):
        here = wd.m[member]["pos"]
        if d3(here, end) < 6.0:                          # the end probe: from the end back along the route
            probes.append(list(target))
            return {"status": back_status, "checkpoints": [dict(zip("xyz", here)), dict(zip("xyz", target))],
                    "actual_end": dict(zip("xyz", target if back_status == "complete" else here))}
        return {"status": "complete", "checkpoints": route(here, end), "actual_end": dict(zip("xyz", end))}
    wd.path_plan = plan
    w = walker(wd, **dict(START_OFF, **over))
    assert w.start("0:1,2,3")["ok"]
    wd.run(w, ticks)
    return wd, w, probes


def lines(wd, ev):
    return [e for e in wd.events if e["event"] == ev]


class EndHigh(unittest.TestCase):
    def test_a_climb_in_the_last_25_yd_is_warned(self):
        wd, w, _ = run(END)
        self.assertEqual(w.phase, "arrived", w.why)
        h = lines(wd, "end_high")
        self.assertEqual(len(h), 1)
        self.assertAlmostEqual(h[0]["rise_yd"], 12.4, delta=0.2)
        self.assertTrue(any("终点比路线 25 码前高 12 码" in x for x in w.state()["warnings"]))

    def test_a_flat_end_no_warning(self):
        flat = (END[0], END[1], STREET[2] + 2.0)
        wd, w, _ = run(flat)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse(lines(wd, "end_high"))


    def test_warned_once_a_move_per_end(self):
        """05:19-05:20 Dustwallow: every detour planned the last segment again, seven end_high lines in one move."""
        wd, w, _ = run(END, ticks=3)
        for _ in range(3):
            w._end_high(w.w)
        self.assertEqual(len(lines(wd, "end_high")), 1)


class EndProbe(unittest.TestCase):
    def test_no_way_back_marks_the_end_a_trap(self):
        wd, w, probes = run(END, back_status="no_path")
        self.assertEqual(w.phase, "arrived")
        self.assertEqual(len(probes), 1)
        self.assertLess(abs(d3(probes[0], END) - 25.0), 6.0, "the route's point 25 yd before the end")
        p = lines(wd, "end_probe")
        self.assertEqual((len(p), p[0]["ok"], p[0]["status"]), (1, False, "no_path"))
        st = w.state()
        self.assertEqual(st["end_trap"]["status"], "no_path")
        self.assertIn("注意：从终点回不到路线 25 码前的点", w.why)
        self.assertEqual(brief_of(st)["end_trap"]["status"], "no_path")
        self.assertEqual(lines(wd, "end")[0]["end_trap"]["status"], "no_path")

    def test_a_way_back_is_fine(self):
        wd, w, probes = run(END)
        self.assertEqual((w.phase, w.why, len(probes)), ("arrived", "到达目的地", 1))
        self.assertTrue(lines(wd, "end_probe")[0]["ok"])
        self.assertNotIn("end_trap", w.state())

    def test_off(self):
        wd, w, probes = run(END, back_status="no_path", end_check_yd=0.0)
        self.assertEqual((w.phase, probes, lines(wd, "end_probe"), lines(wd, "end_high")), ("arrived", [], [], []))

    def test_a_new_move_forgets_the_trap(self):
        wd, w, _ = run(END, back_status="no_path")
        self.assertIsNotNone(w.state().get("end_trap"))
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertNotIn("end_trap", w.state())


if __name__ == "__main__":
    unittest.main()
