"""Start jump (wow commander 2026-12-13 msg_cc656844fa69: 10:15 the five stood on a ledge at z 15 over ground at
z 11 in a camp; path_plan went 5.7-8.9 yd and answered partial, the move stopped three times; jumped down, the same
end planned through): a walk whose plan cannot leave the start, with someone 3 yd or more above the lowest point known
near, jumps those forward toward it once and plans again; still not -> the stop says a jump was tried. No place is
special-cased. Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import math
import unittest

from longmove import config
from longmove.tests.test_engine import NAMES, START_OFF, World, line, walk_seg, walker

LEDGE_Z, GROUND_Z = 15.0, 11.0
END = (300.0, 0.0, GROUND_Z)


class Ledge(World):
    """Whoever stands above LEDGE_Z - 1 is on the ledge: path_plan from there goes 6 yd and answers partial (unless
    `opens`); jump forward lands 6 yd along the facing on the ground."""

    def __init__(self, on_ledge=NAMES, jump_fails=(), opens=True):
        super().__init__([walk_seg(1, (0.0, 0.0, LEDGE_Z), END)], start=(0.0, 0.0, LEDGE_Z))
        for n in NAMES:
            if n not in on_ledge:
                self.m[n]["pos"][2] = GROUND_Z
        self.jumps, self.jump_fails, self.opens = [], set(jump_fails), opens
        self.plans = lambda req: {"ok": True, "total_s": 60, "warnings": [],
                                  "to": {"key": "E", "kind": "end", "name": "终点", "map": 0, "pos": list(END)},
                                  "segments": [walk_seg(1, self.m[self.main]["pos"], END)]}

        def path_plan(member, target):
            p = self.m[member]["pos"]
            if p[2] > LEDGE_Z - 1 or not self.opens:
                e = [p[0] + 6.0, p[1], p[2]]
                return {"status": "partial", "checkpoints": [dict(zip("xyz", p)), dict(zip("xyz", e))],
                        "actual_end": dict(zip("xyz", e))}
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        self.path_plan = path_plan

    def call(self, member, tool, **a):
        if tool == "jump":
            self.jumps.append((member, a))
            if member in self.jump_fails:
                raise RuntimeError("no room to jump here (ceiling or wall in the way, or no ground to land on)")
            m = self.m[member]
            f = a["facing"]
            m["pos"] = [m["pos"][0] + 6.0 * math.cos(f), m["pos"][1] + 6.0 * math.sin(f), GROUND_Z]
            return {"ok": True}
        return super().call(member, tool, **a)


def go(wd, **over):
    w = walker(wd, **dict(START_OFF, **over))
    return w


class StartJump(unittest.TestCase):
    def test_a_member_on_the_ground_shows_the_ledge_the_main_jumps_and_the_move_goes(self):
        wd = Ledge(on_ledge=("Owentank", "Owenlight"))
        wd.m["Owenheal"]["pos"] = [-8.0, 0.0, GROUND_Z]          # below, 8 yd west
        w = go(wd)
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        jumped = sorted(n for n, _a in wd.jumps)
        self.assertEqual(jumped, ["Owenlight", "Owentank"], "the two on the ledge, nobody else")
        e = [x for x in wd.events if x["event"] == "start_jump"][0]
        self.assertEqual(sorted(e["high"]), ["Owenlight", "Owentank"])
        self.assertEqual(e["high"]["Owentank"], 4.0)
        f = dict(wd.jumps)["Owentank"]["facing"]
        self.assertAlmostEqual(f, round(math.pi, 2), places=2, msg="toward the low point (west)")
        self.assertEqual(dict(wd.jumps)["Owentank"]["mode"], "forward")

    def test_all_five_on_the_ledge_the_mains_own_walked_points_show_the_ground(self):
        wd = Ledge()
        w = go(wd)
        w.main_trail = [(0, [10.0, 5.0, GROUND_Z]), (0, [4.0, 2.0, 13.0])]   # it walked up from the ground
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(sorted(n for n, _a in wd.jumps), sorted(NAMES), "each once")

    def test_still_no_way_stops_once_and_says_a_jump_was_tried(self):
        wd = Ledge(on_ledge=("Owentank",), opens=False)
        w = go(wd)
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("起点可能在高处或卡位，已尝试 jump（Owentank 已跳）", w.why)
        self.assertEqual(len(wd.jumps), 1, "once a walk")

    def test_a_jump_that_fails_is_named(self):
        wd = Ledge(on_ledge=("Owentank",), jump_fails=("Owentank",))
        w = go(wd)
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("已尝试 jump（没人跳成；Owentank：no room to jump here", w.why)

    def test_nobody_higher_is_the_stop_as_before(self):
        wd = Ledge(opens=False, on_ledge=())
        w = go(wd)
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertFalse(wd.jumps)
        self.assertNotIn("jump", w.why)

    def test_off(self):
        wd = Ledge(on_ledge=("Owentank",))
        w = go(wd, start_jump=0)
        self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
        wd.run(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertFalse(wd.jumps)

    def test_each_jump_logs_its_result_and_the_review_tool_reads_it(self):
        import io
        import json
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from longmove import jumps
        for opens, ok in ((True, True), (False, False)):
            wd = Ledge(on_ledge=("Owentank",), opens=opens)
            w = go(wd)
            self.assertTrue(w.start("0:300,0,11", walk_only=True)["ok"])
            wd.run(w, 30)
            res = [e for e in wd.events if e["event"] == "start_jump_result"]
            self.assertEqual([e["ok"] for e in res], [ok], opens)
            log = Path(tempfile.mkdtemp()) / "longmove.jsonl"
            log.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in wd.events), encoding="utf-8")
            rows = jumps.read(log)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["result"]["ok"], ok)
            self.assertEqual(rows[0]["high"], {"Owentank": 4.0})
            out = io.StringIO()
            with redirect_stdout(out):
                jumps.main([], path=log)
            self.assertIn(f"共 1 次，跳后规划通 {1 if ok else 0} 次", out.getvalue())

    def test_the_defaults(self):
        self.assertEqual((config.DEFAULTS["start_jump"], config.DEFAULTS["start_jump_yd"],
                          config.DEFAULTS["start_jump_dz"]), (1, 10.0, 2.0))

    def test_the_10_15_numbers(self):
        """10:15:19: the main at (-11623.4, -47.0, 14.0), its plan's end (-11629.1, -40.3) 8.8 yd off, its halt at
        10:14:47 (-11622.8, -50.3, 11.7) 3.4 yd away and 2.3 yd lower: it jumps (toward that point)."""
        wd = Ledge(on_ledge=("Owentank",))
        for n in NAMES:
            wd.m[n]["pos"] = [-11623.4 - 2.0 * NAMES.index(n), -47.0, 14.0]   # all five up there
        w = go(wd)
        w.main_trail = [(0, [-11629.9, -62.6, 11.6]), (0, [-11622.8, -50.3, 11.7])]
        mem = {n: dict(m, pos=list(m["pos"])) for n, m in wd.m.items()}
        w.main, w.w = "Owentank", {"jumped": None}
        self.assertTrue(w._jump_off(mem, [-11623.4, -47.0, 14.0], "partial", [-11629.1, -40.3, 14.6]))
        self.assertIn("Owentank", [n for n, _a in wd.jumps])


if __name__ == "__main__":
    unittest.main()
