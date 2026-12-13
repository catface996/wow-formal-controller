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


class EndLevel(unittest.TestCase):
    """wow commander 2026-12-13 msg_81c854748ec7 (log only): 17:35 Stormwind, segment 2 from the flight master
    (-8840.6, 489.7, 109.6) to (-8839, 492, 81), 2.8 yd across, 28.6 yd lower: one end_level line and a warning."""
    FM, LOW = (-8840.6, 489.7, 109.6), (-8839.0, 492.0, 81.0)

    def walk(self, frm, to, actual=None, ticks=3):
        wd = World([walk_seg(1, frm, to)], start=frm)
        wd.path_plan = lambda member, target: {"status": "truncated" if actual else "complete",
                                               "checkpoints": [dict(zip("xyz", frm)), dict(zip("xyz", actual or to))],
                                               "actual_end": dict(zip("xyz", actual or to))}
        w = walker(wd, **START_OFF)
        assert w.start("0:1,2,3")["ok"]
        wd.run(w, ticks)
        return wd, w

    def test_stormwind_17_35_the_canal_z(self):
        wd, w = self.walk(self.FM, self.LOW, actual=(-8856.8, 474.9, 80.6))
        e = lines(wd, "end_level")
        self.assertEqual([(x["ref"], x["dz"], x["across_yd"]) for x in e], [("start", -28.6, 2.8)], e)
        self.assertEqual(e[0]["why"], "终点 z 81 比起点（z 110）低 29 码，水平只差 3 码：可能是另一层，确认 z")
        self.assertIn(e[0]["why"], w.state()["warnings"])

    def test_the_plan_ending_on_another_level_is_warned_too(self):
        """The plan's actual_end 20 yd above the asked end, 4 yd across (the start far off: not that one)."""
        wd, _ = self.walk((-8700.0, 489.7, 81.0), self.LOW, actual=(-8842.0, 490.0, 101.0))
        self.assertEqual([(x["ref"], x["dz"]) for x in lines(wd, "end_level")], [("actual_end", -20.0)])

    def test_no_line_when_far_across_or_under_15_yd_or_again(self):
        for frm, to in (((-8788.0, 489.7, 109.6), self.LOW),                      # 51 yd across
                        (self.FM, (-8839.0, 492.0, 95.0))):                       # 14.6 yd lower
            wd, _ = self.walk(frm, to)
            self.assertFalse(lines(wd, "end_level"), (frm, to))
        wd, w = self.walk(self.FM, self.LOW)
        for _ in range(3):
            w._end_level(w.segments[0], self.FM, list(self.LOW), None)
        self.assertEqual(len(lines(wd, "end_level")), 1, "once a move per end")


class EndGround(unittest.TestCase):
    """wow commander 2026-12-13 msg_c978cdb08615: 18:59 STV, the end asked at z 0 gave the plan's detour point
    "绕开Se'Jib（50 级）" (-12675.8, -227.9) z 10.2; path_plan answered complete with its end there at z 37.9 (the
    ground). A detour point of ours (key Z, check unknown) takes that z (end_ground); an end the executor gave is
    never changed (end_level only); nor one 2 yd or more across."""
    START, POINT, GROUND = (-12533.4, -273.0, 14.2), (-12675.8, -227.9, 10.2), (-12675.8, -227.9, 37.9)

    def walk(self, detour=True, ground=GROUND, ticks=60):
        seg = walk_seg(1, self.START, self.POINT)
        if detour:
            seg["to"].update(key="Z", kind="point", name="绕开Se'Jib（50 级）")
            seg["check"], seg["basis"] = {"state": "unknown", "detail": "绕开Se'Jib（50 级）的点（走到这里再 path_plan）"}, "detour"
        wd = World([seg], start=self.START)
        wd.path_plan = lambda member, target: {"status": "complete",
                                               "checkpoints": [dict(zip("xyz", wd.m[member]["pos"])), dict(zip("xyz", ground))],
                                               "actual_end": dict(zip("xyz", ground))}
        w = walker(wd, **START_OFF)
        assert w.start("0:1,2,3")["ok"]
        wd.run(w, ticks)
        return wd, w

    def test_stv_18_59_the_detour_point_takes_the_ground_z(self):
        wd, w = self.walk()
        g = lines(wd, "end_ground")
        self.assertEqual([(x["was"], x["to"], x["dz"], x["across_yd"], x["name"]) for x in g],
                         [(list(self.POINT), list(self.GROUND), 27.7, 0.0, "绕开Se'Jib（50 级）")])
        self.assertFalse([x for x in lines(wd, "end_level") if x["ref"] == "actual_end"], "nothing left to warn of")
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertLess(d3(wd.m["Owentank"]["pos"], self.GROUND), 6.0)
        moves = [c[3] for c in wd.sent("move_to", "Owentank")]
        self.assertAlmostEqual(moves[-1]["z"], 37.9, delta=0.5, msg="the last step goes to the ground's z")

    def test_an_end_the_executor_gave_is_not_changed(self):
        wd, w = self.walk(detour=False, ticks=5)
        self.assertFalse(lines(wd, "end_ground"))
        self.assertEqual(w.w["target"], list(self.POINT))
        self.assertEqual([x["ref"] for x in lines(wd, "end_level")], ["actual_end"], "only the warning, as before")

    def test_2_yd_or_more_across_is_not_changed(self):
        wd, w = self.walk(ground=(-12675.8, -225.9, 37.9), ticks=5)   # 2.0 yd across
        self.assertFalse(lines(wd, "end_ground"))
        self.assertEqual(w.w["target"], list(self.POINT))

    def test_less_than_arrive_dz_is_not_changed(self):
        wd, w = self.walk(ground=(-12675.8, -227.9, 25.1), ticks=5)   # 14.9 yd up, arrive_dz 15
        self.assertFalse(lines(wd, "end_ground"))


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
