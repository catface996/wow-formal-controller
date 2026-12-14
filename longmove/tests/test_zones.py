"""No-go zones and detours (zones.py; wow commander 2026-12-12): kept zones, a move's avoid_zones and the danger
check's places are gone round, at the plan and while walking; no way round refuses / stops as before."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from longmove import config
from longmove import zones as Z
from longmove.engine import Walker, d3
from longmove.http import make_server, serve_in_thread
from longmove.tests.test_engine import World, d2, walk_seg


def zone(x, y, r, **kw):
    return dict({"map": 0, "x": float(x), "y": float(y), "r": float(r)}, **kw)


class Geometry(unittest.TestCase):
    A, B = [0.0, 0.0, 0.0], [200.0, 0.0, 10.0]

    def clear(self, a, pts, b, zones):
        legs = [a] + pts + [b]
        return all(not Z.line_hits(p, q, zones) for p, q in zip(legs, legs[1:]))

    def test_a_line_that_misses(self):
        self.assertEqual(Z.detour_line(self.A, self.B, [zone(100, 80, 30)]), [])

    def test_one_zone(self):
        zs = [zone(100, 0, 30)]
        pts = Z.detour_line(self.A, self.B, zs)
        self.assertEqual(len(pts), 1)
        self.assertAlmostEqual(abs(pts[0][1]), 40.0)                 # r + margin beside the centre
        self.assertAlmostEqual(pts[0][2], 5.0)                       # z along the line
        self.assertTrue(self.clear(self.A, pts, self.B, zs))

    def test_the_other_side_when_one_is_blocked(self):
        zs = [zone(100, 0, 30), zone(100, 45, 20)]
        pts = Z.detour_line(self.A, self.B, zs)
        self.assertLess(pts[0][1], 0)
        self.assertTrue(self.clear(self.A, pts, self.B, zs))

    def test_two_in_a_row(self):
        zs = [zone(60, 0, 25), zone(140, 0, 25)]
        pts = Z.detour_line(self.A, self.B, zs)
        self.assertGreaterEqual(len(pts), 2)
        self.assertTrue(self.clear(self.A, pts, self.B, zs))

    def test_no_way_round(self):
        wall = [zone(100, y, 30) for y in range(-600, 601, 40)]
        self.assertIsNone(Z.detour_line(self.A, self.B, wall))

    def test_a_zone_holding_an_end_does_not_count(self):
        self.assertEqual(Z.detour_line(self.A, self.B, [zone(200, 0, 30)]), [])
        self.assertEqual(Z.detour_line(self.A, self.B, [zone(0, 0, 30)]), [])

    def test_detour_points_may_lie_in_a_zone_it_stands_in(self):
        """2026-12-12 18:26 north of Theramore (wow commander msg_3bfc6bf9aa70): the main stood inside the operator's
        r250 avoid zone, a danger place lay ahead; every point beside it was in the big zone too -> "找不到绕开的路".
        A zone holding the start is walked out of anyway: its inside is no obstacle for the detour points."""
        big = zone(50, 0, 250)                      # holds A
        small = zone(100, 0, 30)
        pts = Z.detour_line(self.A, self.B, [big, small])
        self.assertTrue(pts, "a way round the small one")
        self.assertTrue(self.clear(self.A, pts, self.B, [small]))
        self.assertIsNone(Z.detour_line(self.A, [400.0, 0.0, 0.0], [zone(50, 0, 30), small,
                                                                     *[zone(100, y, 30) for y in range(-600, 601, 40)]]),
                          "a zone it does not stand in still blocks the points")

    def test_force_a_zone_the_line_misses(self):
        z = zone(100, 35, 30)                                   # the line passes 35 yd off: misses r 30
        self.assertEqual(Z.detour_line(self.A, self.B, [z]), [])
        pts = Z.detour_line(self.A, self.B, [z], force=z)
        self.assertTrue(pts)

    def test_path_hits(self):
        path = [[0, 0, 0], [100, 0, 0], [200, 0, 0]]
        got = Z.path_hits(path, [zone(100, 20, 30, name="a"), zone(0, 0, 10, name="here"), zone(300, 0, 10)])
        self.assertEqual([z["name"] for z in got], ["a"])          # not the one the main stands in


class Store(unittest.TestCase):
    def test_add_remove_and_kept(self):
        p = Path(tempfile.mkdtemp()) / "zones.json"
        no_seed = p.with_name("no-seed.json")
        s = Z.Store(p, clock=lambda: 1000.0, seed=no_seed)
        r = s.add({"map": 0, "x": -1345, "y": -2755, "r": 45, "name": "Thundering Exile 营地"})
        self.assertTrue(r["ok"])
        self.assertEqual(Z.Store(p, seed=no_seed).zones[0]["name"], "Thundering Exile 营地")
        self.assertEqual(Z.Store(p, seed=no_seed).on(1), [])
        self.assertTrue(s.remove(r["zone"]["id"])["ok"])
        self.assertEqual(Z.Store(p, seed=no_seed).zones, [])

    def test_bad_input(self):
        s = Z.Store()
        for bad in ({"x": 1, "y": 2, "r": 30}, {"map": 0, "x": 1, "y": 2, "r": 1}, {"map": 0, "x": "1", "y": 2, "r": 30},
                    {"map": True, "x": 1, "y": 2, "r": 30}, None):
            self.assertFalse(s.add(bad)["ok"], bad)
        self.assertFalse(s.remove(99)["ok"])
        self.assertFalse(s.remove("1")["ok"])

    def test_a_broken_file_is_not_written_over(self):
        p = Path(tempfile.mkdtemp()) / "zones.json"
        p.write_text("{not json")
        s = Z.Store(p)
        self.assertTrue(s.error)
        self.assertFalse(s.add(zone(1, 2, 30))["ok"])
        self.assertEqual(p.read_text(), "{not json")

    def test_seed_zones_are_merged_once_and_a_dropped_one_stays_out(self):
        d = Path(tempfile.mkdtemp())
        seed = d / "seed.json"
        seed.write_text(json.dumps({"zones": [{"map": 0, "x": 1, "y": 2, "r": 30, "name": "营地"},
                                              {"map": 0, "x": 9, "y": 9, "r": 1, "name": "坏的"}]}))
        p = d / "zones.json"
        s = Z.Store(p, seed=seed)
        self.assertEqual([(z["name"], z.get("seed")) for z in s.zones], [("营地", True)])   # r 1: not a zone
        s.add({"map": 0, "x": 5, "y": 5, "r": 20, "name": "手加的"})          # a change writes the seed one too
        again = Z.Store(p, seed=seed)
        self.assertEqual(sorted(z["name"] for z in again.zones), ["手加的", "营地"])
        camp = next(z for z in again.zones if z["name"] == "营地")
        self.assertTrue(again.remove(camp["id"])["ok"])
        self.assertEqual([z["name"] for z in Z.Store(p, seed=seed).zones], ["手加的"])   # dropped stays out

    def test_the_shipped_seed_file(self):
        names = [z["name"] for z in json.loads(Z.SEED.read_text(encoding="utf-8"))["zones"]]
        self.assertIn("暮色森林河段·呼吸线", names)
        self.assertEqual(len(Z.Store(Path(tempfile.mkdtemp()) / "zones.json").zones), len(names))

    def test_avoid_zones_of_a_request(self):
        zs, err = Z.norm_zones([{"x": 1, "y": 2, "r": 30}])
        self.assertIsNone(err)
        self.assertIsNone(zs[0]["map"])                         # the engine puts the main's map there
        self.assertTrue(Z.norm_zones([{"x": 1}])[1])
        self.assertTrue(Z.norm_zones("x")[1])
        self.assertTrue(Z.norm_zones([zone(1, 2, 30)] * 21)[1])


def walker(world, **over):
    return Walker(world, dict(config.DEFAULTS, **over))


ACROSS = [walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))]


class DetourPointCheck(unittest.TestCase):
    """wow commander 2026-12-13 msg_891c0eb736c3: 19:22-19:23 STV, a plan "verified" (only its last walk was) went
    round the Grom'gol camp (-12407, 147, r 200) through (-12419.6, 356.6), the camp's sea side; at the walk path_plan
    answered shortcut and the move stopped. A: every detour point is path_plan'd from the main at plan time; shortcut /
    no_path -> the other side; neither -> no move (msg_666d77ec56aa A; a partial within detour_partial_yd, a far point
    or a failed call are taken: msg_666d77ec56aa B).
    B: a plan is verified only when every walk is (verified / connected / portal)."""
    MAIN, END = (-13009.8, 310.8, 18.5), (-11628.0, -51.0, 10.9)
    CAMP = {"map": 0, "x": -12407.0, "y": 147.0, "r": 200.0, "name": "Grom'gol 部落营地"}

    def plan(self, bad=lambda p: p[1] > 147.0, end_check="verified", zones=True):
        seg = walk_seg(1, self.MAIN, self.END)
        seg["check"] = {"state": end_check}
        wd = World([seg], start=self.MAIN)
        wd.m["Owentank"]["pos"] = list(self.MAIN)
        wd.plans = lambda req: {"ok": True, "segments": [dict(seg)], "total_s": 600, "warnings": [], "verified": True}
        asked = []

        def pp(member, t):
            asked.append(list(t))
            st = "shortcut" if bad(t) else "complete"
            return {"status": st, "checkpoints": [dict(zip("xyz", self.MAIN)), dict(zip("xyz", t))],
                    "actual_end": dict(zip("xyz", t))}
        wd.path_plan = pp
        w = walker(wd)
        w.zones.zones = [dict(self.CAMP)] if zones else []
        return w.make_plan(f"0:{self.END[0]},{self.END[1]},{self.END[2]}"), asked

    def test_stv_19_23_the_sea_side_point_is_replaced_by_the_inland_one(self):
        p, asked = self.plan()
        self.assertTrue(p["ok"])
        mids = [s["to"]["pos"] for s in p["segments"][:-1]]
        self.assertTrue(mids and all(q[1] < 147.0 for q in mids), mids)     # the inland side (y less than the camp's)
        self.assertTrue(any(q[1] > 147.0 for q in asked), "the sea side was tried first and refused")
        self.assertEqual([s["check"]["state"] for s in p["segments"]], ["connected"] * len(mids) + ["verified"])
        self.assertIs(p["verified"], True)
        d = p["detours"][0]
        self.assertIn("shortcut", [c["status"] for c in d["checked"]])
        self.assertNotIn("unverified", d)

    def test_both_sides_off_the_ground_the_move_is_refused_with_the_reason(self):
        """wow commander msg_666d77ec56aa A (2026-12-13 23:03:33: the unchecked point was walked to and answered no_path
        811 yd on): both sides refused at plan time -> no move; the reason names each point and its answer."""
        p, _ = self.plan(bad=lambda t: d2(t, self.MAIN) > 1.0 and d2(t, self.END) > 1.0)
        self.assertIn("两侧的绕路点 path_plan 都不行", " ".join(p["warnings"]))
        seg = [x for x in p["segments"] if x.get("zone_blocked")]
        self.assertTrue(seg and "两侧的绕路点 path_plan 都不行" in seg[0]["zone_why"], p["segments"])
        wd = World([walk_seg(1, self.MAIN, self.END)], start=self.MAIN)
        wd.m["Owentank"]["pos"] = list(self.MAIN)
        w = walker(wd)
        r = w._zone_start(p, {"members": {"Owentank": {"map": 0, "pos": list(self.MAIN)}}}, "Owentank", [])
        self.assertFalse(r["ok"])
        self.assertIn("找不到绕开的路（两侧的绕路点 path_plan 都不行：", r["error"])
        self.assertIn("shortcut", r["error"])

    def test_23_03_33_a_partial_close_to_the_point_passes_and_takes_its_end(self):
        """wow commander msg_666d77ec56aa B (2026-12-13 23:03:33 STV: the King Bangalash points answered no_path /
        partial, all refused, the unchecked one walked to and no_path): a partial ending within detour_partial_yd (20)
        of the point passes at plan time and the point becomes that end."""
        from longmove.tests.test_engine import line
        seg = walk_seg(1, self.MAIN, self.END)
        seg["check"] = {"state": "verified"}
        wd = World([seg], start=self.MAIN)
        wd.m["Owentank"]["pos"] = list(self.MAIN)
        wd.plans = lambda req: {"ok": True, "segments": [dict(seg)], "total_s": 600, "warnings": [], "verified": True}

        def pp(member, t):
            if d2(t, self.MAIN) < 1.0 or d2(t, self.END) < 1.0:
                return {"status": "complete", "checkpoints": line(self.MAIN, t), "actual_end": dict(zip("xyz", t))}
            end = [t[0] + 12.0, t[1], t[2] + 3.0]                  # 12 yd short: partial
            return {"status": "partial", "checkpoints": line(self.MAIN, end), "actual_end": dict(zip("xyz", end))}
        wd.path_plan = pp
        w = walker(wd)
        w.zones.zones = [dict(self.CAMP)]
        p = w.make_plan(f"0:{self.END[0]},{self.END[1]},{self.END[2]}")
        self.assertTrue(p["ok"], p)
        mids = p["segments"][:-1]
        self.assertTrue(mids)
        for s in mids:
            self.assertEqual(s["check"]["state"], "connected")
            self.assertIn("partial_from", s["check"])
            a = s["check"]["partial_from"]
            self.assertEqual(s["to"]["pos"], [round(a[0] + 12.0, 1), round(a[1], 1), round(a[2] + 3.0, 1)])
        self.assertFalse(any(x.get("zone_blocked") for x in p["segments"]))

    def partial_plan(self, short_yd=None, inside=False, fail=False):
        """The plan with every detour point answering partial short_yd short (inside: ending in the camp), or failing."""
        from longmove.tests.test_engine import line
        seg = walk_seg(1, self.MAIN, self.END)
        seg["check"] = {"state": "verified"}
        wd = World([seg], start=self.MAIN)
        wd.m["Owentank"]["pos"] = list(self.MAIN)
        wd.plans = lambda req: {"ok": True, "segments": [dict(seg)], "total_s": 600, "warnings": [], "verified": True}

        def pp(member, t):
            if d2(t, self.MAIN) < 1.0 or d2(t, self.END) < 1.0:
                return {"status": "complete", "checkpoints": line(self.MAIN, t), "actual_end": dict(zip("xyz", t))}
            if fail:
                raise RuntimeError("server busy")
            if inside:
                c = self.CAMP
                dx, dy = c["x"] - t[0], c["y"] - t[1]
                k = 15.0 / (dx * dx + dy * dy) ** 0.5           # 15 yd towards the camp: 5 yd inside (r 200, margin 10)
                end = [t[0] + dx * k, t[1] + dy * k, t[2]]
            else:
                end = [t[0] + short_yd, t[1], t[2]]
            return {"status": "partial", "checkpoints": line(self.MAIN, end), "actual_end": dict(zip("xyz", end))}
        wd.path_plan = pp
        w = walker(wd)
        w.zones.zones = [dict(self.CAMP)]
        return w.make_plan(f"0:{self.END[0]},{self.END[1]},{self.END[2]}"), w

    def test_23_03_33_a_partial_too_far_is_refused(self):
        p, _ = self.partial_plan(short_yd=25.0)
        seg = [x for x in p["segments"] if x.get("zone_blocked")]
        self.assertTrue(seg, p["segments"])
        self.assertIn("partial", seg[0]["zone_why"])

    def test_a_partial_end_inside_a_zone_is_refused(self):
        """review-plan-detour item 2: B never takes an end inside a no-go zone (the camp itself here)."""
        p, _ = self.partial_plan(inside=True)
        took = [x for x in p["segments"] if "partial_from" in (x.get("check") or {})]
        for x in took:                   # the 2 x margin candidates (20 yd out) end 5 yd outside: those may be taken
            self.assertFalse(Z.inside(x["to"]["pos"], self.CAMP), x["to"])
        refused = [c for d in p.get("detours") or [] for c in d.get("checked") or [] if c["status"] == "partial"]
        self.assertTrue(refused, "the 10 yd ones end 5 yd inside: refused (status stays partial)")

    def test_a_failed_check_at_plan_time_never_refuses(self):
        """review-plan-detour item 1: every point's path_plan fails (server busy): the move goes, those walks are
        checked when walked to."""
        p, w = self.partial_plan(fail=True)
        self.assertTrue(p["ok"])
        self.assertFalse(any(x.get("zone_blocked") for x in p["segments"]))
        mids = p["segments"][:-1]
        self.assertTrue(mids and all("检查失败" in s["check"]["detail"] for s in mids), mids)
        r = w._zone_start(p, {"members": {"Owentank": {"map": 0, "pos": list(self.MAIN)}}}, "Owentank", [])
        self.assertIsNone(r)

    def test_a_point_far_from_the_main_is_left_to_the_walk(self):
        """msg_666d77ec56aa: a detour point farther than PLAN_CHECK_FAR_YD from the main is not path_plan'd at plan time
        (one long path_plan fails by distance); its walk is marked to check it when near."""
        from longmove import engine
        real = engine.PLAN_CHECK_FAR_YD
        engine.PLAN_CHECK_FAR_YD = 100.0
        try:
            p, asked = self.plan(bad=lambda t: True)
        finally:
            engine.PLAN_CHECK_FAR_YD = real
        self.assertTrue(p["ok"])
        self.assertEqual(asked, [], "no plan-time path_plan of a far point")
        self.assertTrue(all("走到附近再查" in s["check"]["detail"] for s in p["segments"][:-1]), p["segments"])
        self.assertTrue(all(s["to"].get("detour_zone") for s in p["segments"][:-1]), "the zone kept for the walk")

    def test_a_complete_plan_is_untouched(self):
        p, asked = self.plan(zones=False)
        self.assertEqual(len(p["segments"]), 1)
        self.assertIs(p["verified"], True)
        self.assertNotIn("unverified", p)
        self.assertEqual(asked, [], "no detour, no extra path_plan")
        p, _ = self.plan(bad=lambda t: False)                                # a detour, every point on the ground
        self.assertIs(p["verified"], True)
        self.assertTrue(all(s["check"]["state"] in ("connected", "verified") for s in p["segments"]))

    def test_b_a_walk_route_left_unconfirmed_makes_the_plan_unverified(self):
        p, _ = self.plan(zones=False, end_check="unknown")
        self.assertIs(p["verified"], False)
        self.assertEqual([(u["n"], u["state"]) for u in p["unverified"]], [(1, "unknown")])


class DetourGround(unittest.TestCase):
    """wow commander 2026-12-13 msg_c45577553b67: 21:34:45 STV, a grind centre move to (-11611, -119, 16.6) went round
    Samantha Swifthoof through (-11599.2, -307.8) at the end's z 16.6; the ground there is z 39.6 (path_plan's
    actual_end, end_level dz -23 across 0). Owentank stood on that x,y at z 39.6, every step sent z 16.6: "23 yd left",
    3 x still, stuck, stop. A detour point of ours takes the z of its plan-time path_plan actual_end; an end the
    executor gives is never changed."""
    MAIN, END = (-11659.3, -328.9, 16.6), (-11611.0, -119.0, 16.6)
    SAM = {"map": 0, "x": -11630.0, "y": -250.0, "r": 40.0, "name": "Samantha Swifthoof"}

    def plan(self, ground_z=39.6):
        seg = walk_seg(1, self.MAIN, self.END)
        seg["check"] = {"state": "verified"}
        wd = World([seg], start=self.MAIN)
        wd.m["Owentank"]["pos"] = list(self.MAIN)
        wd.plans = lambda req: {"ok": True, "segments": [dict(seg)], "total_s": 60, "warnings": [], "verified": True}

        def pp(member, t):
            end = (t[0], t[1], ground_z) if d2(t, self.END) > 1.0 else tuple(t)
            return {"status": "complete", "checkpoints": [dict(zip("xyz", self.MAIN)), dict(zip("xyz", end))],
                    "actual_end": dict(zip("xyz", end))}
        wd.path_plan = pp
        w = walker(wd)
        w.zones.zones = [dict(self.SAM)]
        return w.make_plan(f"0:{self.END[0]},{self.END[1]},{self.END[2]}"), w, wd

    def test_the_detour_point_takes_the_ground_z(self):
        p, _, _ = self.plan()
        self.assertTrue(p["ok"])
        mids = p["segments"][:-1]
        self.assertTrue(mids)
        self.assertEqual([q[2] for q in p["detours"][0]["points"]], [39.6] * len(mids), "the note follows")
        for s in p["segments"]:
            a, b = s["from"]["pos"], s["to"]["pos"]
            self.assertEqual(s["yd"], round(d3(a, b) * 1.15), "yd from the new z")
        for i, s in enumerate(mids):
            self.assertEqual(s["to"]["pos"][2], 39.6, s["to"])
            self.assertEqual(s["check"]["ground_from"], 16.6)
            self.assertEqual(p["segments"][i + 1]["from"]["pos"], s["to"]["pos"], "the next walk starts there")
        self.assertEqual(p["segments"][-1]["to"]["pos"], list(self.END), "the executor's end is untouched")

    def test_a_truncated_answer_or_a_far_end_keeps_the_z(self):
        p, _, _ = self.plan(ground_z=16.6)
        self.assertTrue(all("ground_from" not in s["check"] for s in p["segments"]), "the same ground: nothing changes")

    def test_the_walk_arrives_at_the_detour_point(self):
        """The 21:35 case at the walk: the main on the point's x,y at the ground's z: arrived, not stuck."""
        p, w, wd = self.plan()
        first = p["segments"][0]
        x, y, z = first["to"]["pos"]
        self.assertEqual(z, 39.6)
        self.assertLess(abs(39.6 - z), w.cfg["arrive_dz"], "the main standing at z 39.6 is within arrive_dz of it")

    def test_a_walk_time_check_too(self):
        """Should a point still carry a guessed z (plan made before this fix), _end_ground at the walk takes the
        ground for a connected point of ours as well."""
        _, w, _ = self.plan()
        w.w = {"target": [-11599.2, -307.8, 16.6]}
        seg = {"n": 1, "to": {"key": "Z", "name": "绕开Samantha Swifthoof", "pos": [-11599.2, -307.8, 16.6]},
               "check": {"state": "connected"}}
        self.assertTrue(w._end_ground(seg, [-11599.2, -307.8, 16.6], [-11599.2, -307.8, 39.6]))
        self.assertEqual(w.w["target"], [-11599.2, -307.8, 39.6])
        seg["to"] = {"key": "P", "pos": [-11599.2, -307.8, 16.6]}         # an end the executor gave
        w.w = {"target": [-11599.2, -307.8, 16.6]}
        self.assertFalse(w._end_ground(seg, [-11599.2, -307.8, 16.6], [-11599.2, -307.8, 39.6]))


class Plan(unittest.TestCase):
    def test_a_kept_zone_on_the_walk_is_gone_round(self):
        wd = World(ACROSS)
        w = walker(wd)
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        p = w.make_plan("0:400,0,0")
        self.assertTrue(p["ok"])
        self.assertEqual([s["kind"] for s in p["segments"]], ["walk", "walk"])
        mid = p["segments"][0]["to"]["pos"]
        self.assertAlmostEqual(abs(mid[1]), 50.0)
        self.assertIn("绕开 营地", " ".join(p["warnings"]))
        self.assertEqual(p["detours"][0]["zone"], "营地")
        self.assertEqual([s["n"] for s in p["segments"]], [1, 2])

    def test_avoid_zones_without_a_map_take_the_mains(self):
        wd = World(ACROSS)
        w = walker(wd)
        zs, _ = Z.norm_zones([{"x": 200, "y": 0, "r": 40}])
        p = w.make_plan("0:400,0,0", avoid_zones=zs)
        self.assertEqual(len(p["segments"]), 2)
        self.assertEqual(zs[0]["map"], 0)

    def test_a_zone_on_another_map_is_left_alone(self):
        wd = World(ACROSS)
        w = walker(wd)
        w.zones.add({"map": 1, "x": 200, "y": 0, "r": 40})
        self.assertEqual(len(w.make_plan("0:400,0,0")["segments"]), 1)

    def test_the_end_in_a_zone_refuses_the_start(self):
        wd = World(ACROSS)
        w = walker(wd)
        w.zones.add({"map": 0, "x": 400, "y": 0, "r": 30, "name": "营地"})
        r = w.start("0:400,0,0")
        self.assertFalse(r["ok"])
        self.assertIn("终点在禁行区 营地 里", r["error"])
        self.assertEqual(w.phase, "idle")

    def test_no_way_round_refuses_the_start(self):
        wd = World([walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0)), walk_seg(2, (100.0, 0.0, 0.0), (400.0, 0.0, 0.0))])
        w = walker(wd)
        for y in range(-600, 601, 40):
            w.zones.add({"map": 0, "x": 250, "y": y, "r": 30, "name": "墙"})
        r = w.start("0:400,0,0")
        self.assertFalse(r["ok"])
        self.assertIn("找不到绕开的路", r["error"])

    def test_a_danger_place_on_a_later_walk_is_gone_round(self):
        from longmove.tests.test_engine import remembered
        segs = [walk_seg(1, (0, 0, 0), (100.0, 0.0, 0.0)), walk_seg(2, (100.0, 0.0, 0.0), (500.0, 0.0, 0.0))]
        wd = World(segs)
        wd.danger_in = remembered(("Mor'Ladim", 35, (300.0, 0.0, 0.0)))
        refused = walker(wd, zone_detour_danger=0).start("0:500,0,0")
        self.assertFalse(refused["ok"])                       # as before: refused
        w = walker(wd)
        r = w.start("0:500,0,0")
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(w.segments), 3)
        self.assertGreater(abs(w.segments[1]["to"]["pos"][1]), 40.0)


class Walking(unittest.TestCase):
    def test_a_route_through_a_zone_goes_round_and_arrives(self):
        wd = World(ACROSS)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])           # no zone yet: one walk
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving")
        self.assertEqual(len(w.segments), 2, [s.get("to") for s in w.segments])
        self.assertEqual(w.zone_detours, 1)
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_no_way_round_stops(self):
        wd = World(ACROSS)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        for y in range(-600, 601, 40):
            w.zones.add({"map": 0, "x": 200, "y": y, "r": 30, "name": "墙"})
        wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("穿过禁行区", w.why)

    def walk_time(self, side_bad, ground=None):
        """wow commander msg_789573b16f5a: 22:06:49 STV, a walk-time detour point (-13198.8, -152.8) at the main's z
        30.9 got no_path and the move stopped. Here: the walk across (0,0,0) -> (400,0,0), a zone added on the way;
        path_plan to a detour point answers no_path when side_bad(point), else complete with the ground at `ground`."""
        from longmove.tests.test_engine import line
        wd = World(ACROSS)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})

        def pp(member, target):
            here = wd.m[member]["pos"]
            if d2(target, [400.0, 0.0, 0.0]) > 1.0 and d2(target, here) > 1.0:   # a detour point
                if side_bad(target):
                    return {"status": "no_path", "checkpoints": [], "actual_end": dict(zip("xyz", target))}
                end = [target[0], target[1], ground if ground is not None else target[2]]
                return {"status": "complete", "checkpoints": line(here, end), "actual_end": dict(zip("xyz", end))}
            return {"status": "complete", "checkpoints": line(here, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = pp
        return wd, w

    def test_walk_time_detour_one_side_no_path_takes_the_other(self):
        wd, w = self.walk_time(side_bad=lambda p: p[1] > 0, ground=6.5)
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        mids = [s["to"]["pos"] for s in w.segments if s.get("basis") == "detour" and (s.get("to") or {}).get("kind") == "point"]
        self.assertTrue(mids and all(q[1] < 0 for q in mids), mids)
        self.assertTrue(all(q[2] == 6.5 for q in mids), "the ground's z from path_plan")
        d = [e for e in wd.events if e["event"] == "detour"][-1]
        self.assertTrue(all(q[1] < 0 for q in d["points"]), d)

    def test_walk_time_detour_both_sides_off_the_ground_stops_naming_them(self):
        wd, w = self.walk_time(side_bad=lambda p: True)
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("走路中要绕开", w.why)
        self.assertIn("no_path", w.why)
        ref = [e for e in wd.events if e["event"] == "detour_refused"]
        self.assertEqual(len(ref), 1)
        self.assertTrue(ref[0]["checked"] and all(c["status"] == "no_path" for c in ref[0]["checked"]))

    def test_walk_time_detour_widens_when_both_sides_are_refused(self):
        """review-detour-bc item 6: the zone r 40, margin 10: zones._candidates tries 50 and 60 yd off on both sides
        (refused here), the x3 margin 70 yd (on the ground)."""
        wd, w = self.walk_time(side_bad=lambda p: abs(p[1]) < 65.0)
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        d = [e for e in wd.events if e["event"] == "detour"][-1]
        self.assertTrue(all(abs(q[1]) >= 70.0 for q in d["points"]), d["points"])

    def test_walk_time_errors_are_no_refusal(self):
        """review-detour-bc item 2: a busy / failed path_plan of a point: taken unchecked, as before the check."""
        wd, w = self.walk_time(side_bad=lambda p: False)
        real = w._call

        def call(member, tool, patient=False, now=False, **args):
            if tool == "path_plan" and not patient and abs(args.get("y", 0.0)) > 1.0:
                raise RuntimeError("server_busy")       # the point checks (not patient); the walk's own plan answers
            return real(member, tool, patient=patient, now=now, **args)
        w._call = call
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving", w.why)
        self.assertEqual(w.zone_detours, 1)
        self.assertNotIn("detour_refused", [e["event"] for e in wd.events])

    def test_walk_time_checks_are_capped(self):
        """review-detour-bc item 3: at most WALK_POINT_CHECKS path_plans of points in one detour."""
        from longmove import engine
        wd, w = self.walk_time(side_bad=lambda p: True)
        n = {"k": 0}
        real = w._call

        def call(member, tool, patient=False, now=False, **args):
            if tool == "path_plan" and abs(args.get("y", 0.0)) > 1.0:
                n["k"] += 1
            return real(member, tool, patient=patient, now=now, **args)
        w._call = call
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertLessEqual(n["k"], engine.WALK_POINT_CHECKS)

    def test_a_water_detour_with_via_checks_no_point(self):
        """review-detour-bc item 4: with via (walk back to the dry point first) the points are not path_plan'd."""
        wd, w = self.walk_time(side_bad=lambda p: False)
        w.zones.zones = []                          # no zone on the walk: nothing before the call below
        wd.run(w, 1)
        asked = []
        real = w._call

        def call(member, tool, patient=False, now=False, **args):
            if tool == "path_plan" and not patient:
                asked.append(args)
            return real(member, tool, patient=patient, now=now, **args)
        w._call = call
        mp = list(wd.m["Owentank"]["pos"])
        seg = w.segments[w.seg_i]
        zone = {"map": 0, "x": mp[0] + 60.0, "y": 0.0, "r": 20.0, "name": "水"}
        before = len(asked)
        w.w["target"] = [400.0, 0.0, 0.0]
        w._detour_now(mp, seg, force=zone, why="水域", via=[mp[0] - 5.0, mp[1], mp[2]])
        self.assertEqual(asked[before:], [], "no point check with via")
        self.assertNotEqual(w.phase, "stopped")

    def test_a_stop_asked_during_the_checks_is_that_stop(self):
        """review-detour-bc2 item 1: the operator's stop lands while the points are checked: the stop as asked, not a
        detour_refused."""
        wd, w = self.walk_time(side_bad=lambda p: True)
        real = w._call
        n = {"k": 0}

        def call(member, tool, patient=False, now=False, **args):
            if tool == "path_plan" and not patient:
                n["k"] += 1
                if n["k"] == 3:
                    w.request_stop("停止（请求）") if hasattr(w, "request_stop") else setattr(w, "stop_req", "停止（请求）")
            return real(member, tool, patient=patient, now=now, **args)
        w._call = call
        wd.run(w, 3)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("停止", w.why)
        self.assertNotIn("detour_refused", [e["event"] for e in wd.events])
        self.assertLessEqual(n["k"], 3, "no check after the stop was asked")

    def test_walk_time_detour_all_on_the_ground_unchanged(self):
        wd, w = self.walk_time(side_bad=lambda p: False)
        wd.run(w, 3)
        self.assertEqual(w.phase, "moving")
        self.assertEqual(w.zone_detours, 1)
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)

    def partial_walk(self, short_yd, ours=True):
        """wow commander msg_c5a6f7c701cc c): 2026-12-13 14:09 Dustwallow (15 yd short of "绕开水域"), 16:40 Badlands
        (12 yd short of "绕开高等级怪 Rock Elemental"), 19:03 STV (11 yd short of "绕开King Bangalash elite"): path_plan
        to a detour point of ours answered partial ending short_yd before it; each stopped the move. ours False: the
        executor's own end answers so (never treated so)."""
        from longmove.tests.test_engine import line
        wd = World(ACROSS)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        if ours:
            w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        w._point_check = lambda *a, **k: None     # c) alone (review-detour-bc item 6: not tied to b)'s calls)

        def pp(member, target):
            here = wd.m[member]["pos"]
            point = d2(target, [400.0, 0.0, 0.0]) > 1.0 and d2(target, here) > 1.0
            if (point and ours) or (not ours and not point):
                if True:
                    dx, dy = target[0] - here[0], target[1] - here[1]
                    k = max(0.0, 1.0 - short_yd / max(1e-6, (dx * dx + dy * dy) ** 0.5))
                    end = [here[0] + dx * k, here[1] + dy * k, target[2]]
                    return {"status": "partial", "checkpoints": line(here, end), "actual_end": dict(zip("xyz", end))}
            return {"status": "complete", "checkpoints": line(here, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = pp
        return wd, w

    def test_detour_point_partial_close_goes_on(self):
        for short in (11.0, 12.0, 15.0, 19.5):
            wd, w = self.partial_walk(short)
            wd.run(w, 3)
            self.assertEqual(w.phase, "moving", (short, w.why))
            e = [x for x in wd.events if x["event"] == "detour_partial"]
            self.assertGreaterEqual(len(e), 1, short)
            self.assertAlmostEqual(e[0]["short_yd"], short, delta=0.5)
            wd.run(w, 200)
            self.assertEqual(w.phase, "arrived", (short, w.why))

    def test_detour_point_partial_far_still_stops(self):
        wd, w = self.partial_walk(25.0)
        wd.run(w, 3)
        wd.run(w, 60)
        self.assertNotIn("detour_partial", [x["event"] for x in wd.events])
        self.assertEqual(w.phase, "stopped")
        self.assertIn("只能走到", w.why)

    def test_a_partial_end_inside_the_place_gone_round_is_not_taken(self):
        """review-detour-bc2 item 6: the partial end lies inside the place the point goes round (here the camp
        itself, as for a danger place): not taken, the stop as before."""
        wd, w = self.partial_walk(15.0)
        wd.run(w, 3)
        e = [x for x in wd.events if x["event"] == "detour_partial"]
        self.assertTrue(e)
        seg = {"n": 1, "to": {"key": "Z", "name": "绕开高等级怪 X", "pos": [200.0, 60.0, 0.0],
                              "detour_zone": [200.0, 50.0, 20.0]}}
        w.w = dict(w.w, target=[200.0, 60.0, 0.0])
        before = len([x for x in wd.events if x["event"] == "detour_partial"])
        # a direct check of the condition: an end 12 yd short, inside the r 20 place round (200, 50)
        from longmove.tests.test_engine import line
        wd.path_plan = lambda member, target: {"status": "partial", "checkpoints": line(wd.m[member]["pos"], [200.0, 48.0, 0.0]),
                                               "actual_end": {"x": 200.0, "y": 48.0, "z": 0.0}}
        w._plan_walk({}, list(wd.m["Owentank"]["pos"]), seg)
        self.assertEqual(len([x for x in wd.events if x["event"] == "detour_partial"]), before)

    def test_after_a_detour_partial_the_next_walk_starts_there(self):
        """review-detour-bc item 9: the next walk's from is the partial end."""
        wd, w = self.partial_walk(15.0)
        wd.run(w, 3)
        (e, *_) = [x for x in wd.events if x["event"] == "detour_partial"]
        nxt = w.segments[e["segment"]] if e["segment"] < len(w.segments) else None
        self.assertIsNotNone(nxt)
        self.assertEqual(nxt["from"]["pos"], [round(v, 1) for v in e["to"]])

    def test_the_executors_end_partial_is_not_taken(self):
        wd, w = self.partial_walk(11.0, ours=False)
        wd.run(w, 200)
        self.assertNotIn("detour_partial", [x["event"] for x in wd.events])
        self.assertEqual(w.phase, "stopped", w.why)
        self.assertIn("只能走到", w.why)

    def test_a_plan_time_point_refused_at_the_walk_goes_round_from_here(self):
        """msg_666d77ec56aa: a plan-time detour point (unchecked then, far) answers no_path when its walk starts: from
        here round the same zone again (_detour_same: wider points to the next walk, each checked), not the stop."""
        from longmove.tests.test_engine import line
        wd = World(ACROSS)
        w = walker(wd)
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        from longmove import engine
        real = engine.PLAN_CHECK_FAR_YD
        engine.PLAN_CHECK_FAR_YD = 10.0                       # every plan-time point is "far": unchecked
        try:
            self.assertTrue(w.start("0:400,0,0")["ok"])
        finally:
            engine.PLAN_CHECK_FAR_YD = real
        first = [s["to"]["pos"] for s in w.segments[:-1]]
        self.assertTrue(first)

        def pp(member, target):
            here = wd.m[member]["pos"]
            if any(d2(target, q) < 1.0 for q in first):
                return {"status": "no_path", "checkpoints": [], "actual_end": dict(zip("xyz", target))}
            return {"status": "complete", "checkpoints": line(here, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = pp
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue([e for e in wd.events if e["event"] == "detour_same"])

    def test_a_plan_time_point_refused_and_no_way_round_says_why(self):
        """review-plan-detour item 3: the go-round finds nothing: the stop names the point and path_plan's answer."""
        from longmove.tests.test_engine import line
        wd = World(ACROSS)
        w = walker(wd)
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        from longmove import engine
        real = engine.PLAN_CHECK_FAR_YD
        engine.PLAN_CHECK_FAR_YD = 10.0
        try:
            self.assertTrue(w.start("0:400,0,0")["ok"])
        finally:
            engine.PLAN_CHECK_FAR_YD = real

        def pp(member, target):
            here = wd.m[member]["pos"]
            if d2(target, [400.0, 0.0, 0.0]) > 1.0 and d2(target, here) > 1.0:
                return {"status": "no_path", "checkpoints": [], "actual_end": dict(zip("xyz", target))}
            return {"status": "complete", "checkpoints": line(here, target), "actual_end": dict(zip("xyz", target))}
        wd.path_plan = pp
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("时 path_plan 回答 no_path", w.why)
        self.assertNotIn("服务器寻路切进了区域边缘", w.why)
        self.assertLessEqual(w.zone_detours, w.cfg["zone_detour_max"])

    def danger_loop(self, wider_ok):
        """wow commander msg_7731a455687b: 2026-12-14 01:13:51-56 STV, a walk round Kurzen Commando (a danger place,
        r danger_path_yd 40): the detour point up the slope got a path_plan route through the same place again, the
        same point was inserted 5 times, all six detours used, the main never moved. Here: every route to the first
        (10 yd margin) point passes the mob; wider_ok: the routes to the x3 / x9 points do not."""
        from longmove.tests.test_engine import line
        wd = World(ACROSS)
        w = walker(wd)
        mob = [200.0, 0.0, 0.0]
        w._danger_levels = lambda: True
        r = w.cfg["danger_path_yd"]
        state = {"first": None}

        def danger_path(mp, path, seg):
            to = (seg.get("to") or {})
            tp = to.get("pos")
            # the route to the first detour point passes the mob; one to a wider point (or the end, after it) does not
            if to.get("key") == "Z" and tp is not None and abs(abs(tp[1]) - (r + w.cfg["zone_detour_margin"])) < 1.0:
                hit = True
            elif to.get("key") == "Z":
                hit = not wider_ok
            else:
                hit = state["first"] is None or not wider_ok
            if not hit:
                return None
            state["first"] = state["first"] or True
            # the sighting shifts a little each time (the mob moves): 0-3 yd
            at = [mob[0] + (len(wd.events) % 4), mob[1], 0.0]
            w.danger_hit = {"where": "path", "hits": [{"name": "Kurzen Commando", "at": at}]}
            return "规划的路线上有高等级怪：Kurzen Commando"
        w._danger_path = danger_path
        self.assertTrue(w.start("0:400,0,0")["ok"])
        return wd, w

    def test_a_danger_detour_to_the_same_point_widens_not_loops(self):
        wd, w = self.danger_loop(wider_ok=True)
        wd.run(w, 400)
        ds = [e for e in wd.events if e["event"] == "detour"]
        same = [e for e in wd.events if e["event"] == "detour_same"]
        self.assertTrue(same, [e["event"] for e in wd.events][:40])
        self.assertEqual(same[0]["ok"], True)
        firsts = [d["points"][0] for d in ds]
        self.assertEqual(len([p for p in firsts if abs(abs(p[1]) - 50.0) < 1.0]), 1, "the 50 yd point once, not 5 times")
        self.assertLess(w.zone_detours, w.cfg["zone_detour_max"])
        self.assertEqual(w.phase, "arrived", w.why)

    def test_a_danger_detour_with_no_wider_way_stops_saying_so(self):
        wd, w = self.danger_loop(wider_ok=False)
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertLess(w.zone_detours, w.cfg["zone_detour_max"], "not all six used on one point")
        self.assertIn("余量", w.why)
        self.assertIn('ignore_danger: ["Kurzen Commando"]', w.why)
        self.assertNotIn("区域边缘", w.why)

    def test_a_detour_to_where_the_main_stands_stops_at_once(self):
        """2026-12-13 05:20:18-05:20:28 Dustwallow: the detour point lay 1 yd from the main, the same plan crossed the
        same zone again, five detours every 2 s, then the stop. Now no such detour: the stop the first time."""
        from unittest import mock
        from longmove import zones as zones_mod
        wd = World(ACROSS)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        here = lambda frm, to, zs, margin, force=None, accept=None: [[frm[0] + 1.0, frm[1], frm[2]]]  # noqa: E731
        with mock.patch.object(zones_mod, "detour_line", here):
            wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("穿过禁行区", w.why)
        self.assertEqual(w.zone_detours, 0)
        self.assertEqual(len([e for e in wd.events if e["event"] == "detour_here"]), 1)

    def clipping(self, clip_yd):
        """A world whose path_plan to a point within clip_yd of the camp's centre (200, 0, r 40) cuts its edge: a
        checkpoint 5 yd inside the edge on the way from the centre to the point, then the point (2026-12-13 14:04:58
        Dustwallow, the Mirefin camp: the route to a detour point 10 yd outside cut in before it)."""
        from longmove.tests.test_engine import d3, line
        wd = World(ACROSS)

        def plan(member, target):
            p = wd.m[member]["pos"]
            dx, dy = 200.0 - target[0], 0.0 - target[1]
            far = (dx * dx + dy * dy) ** 0.5
            if 0.5 < far <= clip_yd and d3(p, target) > 20.0:
                cut = [200.0 - dx / far * 35.0, 0.0 - dy / far * 35.0, target[2]]
                pts = line(p, cut) + [dict(zip("xyz", target))]
            else:
                pts = line(p, target)
            return {"status": "complete", "checkpoints": pts, "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        return wd, w

    def test_the_same_detour_point_again_takes_a_wider_one_and_arrives(self):
        """wow commander 2026-12-13 msg_fc1ff4085858: the route to the detour point (50 yd from the centre) cuts the
        edge; the next detour would be the same point -> margin 30 (70 yd): its route stays out, the walk arrives,
        one detour_same line (ok), the first detour point skipped, two detours used."""
        wd, w = self.clipping(clip_yd=55.0)
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        (e,) = [x for x in wd.events if x["event"] == "detour_same"]
        self.assertEqual((e["ok"], e["margins"]), (True, [10.0, 30.0]))
        self.assertGreater(abs(e["points"][0][1]), 65.0, e)
        self.assertEqual(w.zone_detours, 2)
        legs = [e for e in wd.events if e["event"] == "detour"]
        self.assertEqual([abs(x["points"][0][1]) for x in legs], [50.0, 70.0], "the 50 yd point, then the 70 yd one")

    def test_the_same_detour_point_with_point_checks_still_arrives(self):
        """review-detour-bc item 1 (blocker): the clipping(55) world where path_plan answers no_path for every point
        but the first detour point (50 yd), the end and the 70 yd one _detour_same picks: _detour_same decides first
        (as before the checks) and the walk arrives; no detour_refused."""
        from longmove.tests.test_engine import d3
        wd, w = self.clipping(clip_yd=55.0)
        inner = wd.path_plan

        def plan(member, target):
            p = wd.m[member]["pos"]
            ok = d2(target, [400.0, 0.0, 0.0]) < 1.0 or d3(p, target) < 1.0 or abs(abs(target[1]) - 50.0) < 1.0 \
                or abs(abs(target[1]) - 70.0) < 1.0
            return inner(member, target) if ok else {"status": "no_path", "checkpoints": [],
                                                     "actual_end": dict(zip("xyz", target))}
        wd.path_plan = plan
        wd.run(w, 400)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertNotIn("detour_refused", [e["event"] for e in wd.events])
        self.assertEqual(len([e for e in wd.events if e["event"] == "detour_same"]), 1)

    def test_no_wider_detour_stops_with_its_reason(self):
        """Every detour point (50, 70, 130 yd) gets a route cutting the edge: each crossing takes the next wider one
        (no ordinary detour in between), after the 90 yd one the stop with the reason: 3 detours (one a margin),
        not zone_detour_max (6)."""
        wd, w = self.clipping(clip_yd=140.0)
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("去绕行点", w.why)
        self.assertIn("余量 10、30、90 码", w.why)
        self.assertEqual([abs(x["points"][0][1]) for x in wd.events if x["event"] == "detour"], [50.0, 70.0, 130.0])
        same = [x for x in wd.events if x["event"] == "detour_same"]
        self.assertEqual([(x["ok"], x["margins"]) for x in same],
                         [(True, [10.0, 30.0]), (True, [10.0, 30.0, 90.0]), (False, [10.0, 30.0, 90.0])])
        self.assertEqual(w.zone_detours, 3)

    def test_detours_are_capped(self):
        wd = World(ACROSS)
        w = walker(wd, zone_detour_max=0)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        w.zones.add({"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"})
        wd.run(w, 5)
        self.assertEqual(w.phase, "stopped")


class Http(unittest.TestCase):
    def setUp(self):
        self.wd = World(ACROSS)
        self.w = walker(self.wd)
        self.srv = make_server(self.w, threading.Lock(), 0)
        serve_in_thread(self.srv)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json"},
                                   method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(r, timeout=5) as x:
                return x.status, json.loads(x.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_zones_api(self):
        code, r = self.req("/api/longmove/zones", {"add": {"map": 0, "x": 200, "y": 0, "r": 40, "name": "营地"}})
        self.assertEqual((code, r["ok"]), (200, True))
        code, st = self.req("/api/longmove/zones")
        self.assertEqual([z["name"] for z in st["zones"]], ["营地"])
        self.assertEqual(self.req("/api/longmove/zones", {"add": {"x": 1}})[0], 400)
        self.assertEqual(self.req("/api/longmove/zones", {})[0], 400)
        code, r = self.req("/api/longmove/zones", {"remove": st["zones"][0]["id"]})
        self.assertEqual((code, r["ok"]), (200, True))

    def test_plan_with_avoid_zones(self):
        code, p = self.req("/api/longmove/plan", {"to": "0:400,0,0", "avoid_zones": [{"x": 200, "y": 0, "r": 40}]})
        self.assertEqual((code, len(p["segments"])), (200, 2))
        code, p = self.req("/api/longmove/plan", {"to": "0:400,0,0", "avoid_zones": [{"x": 200}]})
        self.assertEqual(code, 400)




class RoadCheck(unittest.TestCase):
    """wow commander msg_9fb277f6b966 (1)/(2), after zone 26 (Uldaman's dig site) lay on the only road from Loch Modan
    into Badlands and its plan-time detour point led onto a ridge (2026-12-14 08:33)."""

    def test_a_zone_on_a_checked_road_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "verify_cache.json"
            cache.write_text(json.dumps({"edges": {
                "0:-5855,-3030,336>-6421,-3285,242": {"state": "verified", "yd": 700.0},      # through it
                "0:-5422,-2930,324>-5300,-2900,320": {"state": "verified", "yd": 125.0},      # far off
                "1:-5422,-2930,324>-6632,-2728,243": {"state": "verified", "yd": 1927.0},     # another map
                "0:-6000,-3300,260>-6632,-2728,243": {"state": "unverified"}}}), encoding="utf-8")
            zone = {"map": 0, "x": -6072.0, "y": -3239.0, "r": 130.0}
            got = Z.roads_crossed(zone, cache)
            self.assertEqual([(g["from"], g["to"]) for g in got], [([-5855, -3030, 336], [-6421, -3285, 242])])
            self.assertEqual(Z.roads_crossed(dict(zone, r=10.0), cache), [])
            one_in = Z.roads_crossed(dict(zone, x=-5855.0, y=-3030.0, r=20.0), cache)   # an end inside it
            self.assertEqual([g["pass_yd"] for g in one_in], [0], "review-roadcheck 8: one end inside counts")
            self.assertEqual(Z.roads_crossed(zone, Path(d) / "none.json"), [], "no cache: nothing")

    def test_a_detour_point_whose_way_ends_far_above_or_below_it_is_not_taken(self):
        """08:33 Loch Modan (a walk-time detour): truncated at the ridge, its end 119 yd above the point: refused, also
        while walking, with its own status (no fallback takes it); a complete or truncated answer ending at the point's
        height passes, whatever the main's height (review-roadcheck 5/6)."""
        w = Walker.__new__(Walker)
        w.cfg, w.stop_req = dict(config.DEFAULTS), False
        answers = {(-6049.8, -3100.8): {"status": "truncated", "actual_end": {"x": -6090.7, "y": -3053.6, "z": 402.1}},
                   (-5600.0, -2950.0): {"status": "complete", "actual_end": {"x": -5600.0, "y": -2950.0, "z": 401.0}},
                   (-5700.0, -2950.0): {"status": "truncated", "actual_end": {"x": -5690.0, "y": -2950.0, "z": 300.0}}}
        w._call = lambda member, tool, **a: answers[(a["x"], a["y"])]
        for walk in (False, True):
            seen = {}
            acc = Walker._point_check(w, "Owentank", 0, 0, seen, {}, walk=walk, origin=[-5346.0, -2934.0, 326.0])
            self.assertFalse(acc([-6049.8, -3100.8, 283.6]), walk)
            self.assertEqual(seen[(-6049.8, -3100.8, 283.6)], "truncated_z+118")
            self.assertTrue(acc([-5600.0, -2950.0, 401.0]), "a pass 75 yd above the main: complete, at its height")
            self.assertTrue(acc([-5700.0, -2950.0, 290.0]), "truncated, still closing in at the point's height")


if __name__ == "__main__":
    unittest.main()
