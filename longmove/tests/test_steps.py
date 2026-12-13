"""100 yd steps and no stand between steps or walk segments (wow commander 2026-12-13 msg_f84fd153e78b): step_yd 100,
the next step step_lead_yd (20) before the main reaches the one it walks, a walk segment followed by another walk
handed over as far from its end. Against the simulated party of test_engine: python -m unittest discover -s
longmove/tests -t ."""
import unittest

from longmove import config
from longmove.tests.test_engine import OLD_STEP, START_OFF, World, d3, line, walk_seg, walker


class LateWorld(World):
    """Positions one tick old (live: the collector's 1 s poll, then module 2 and the walker's own tick): the main
    reaches its step point between two readings and stands there until the walker sees it."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.seen = None

    def advance(self, dt=1.0):
        self.seen = {n: list(m["pos"]) for n, m in self.m.items()}
        super().advance(dt)

    def view(self):
        out = super().view()
        if out and self.seen:
            for n, p in self.seen.items():
                out["members"][n]["pos"] = list(p)
        return out


def walk(segments, ticks=200, start=(0.0, 0.0, 0.0), plan=None, late=False, **over):
    """-> the World, the Walker and the main's position after each tick."""
    wd = (LateWorld if late else World)(segments, start=start)
    if plan:
        wd.path_plan = lambda member, target: plan(wd.m[member]["pos"], target)
    w = walker(wd, **dict(START_OFF, **over))
    assert w.start("0:1,2,3")["ok"]
    track = []
    for _ in range(ticks):
        w.tick()
        wd.advance()
        track.append(list(wd.m["Owentank"]["pos"]))
        if w.phase != "moving":
            break
    return wd, w, track


def stands(track):
    """Ticks the main moved less than 1 yd, after its first move and before it reached where the move ends (its
    last position: standing there is the arrival)."""
    moved = [d3(a, b) for a, b in zip(track, track[1:])]
    first = next((k for k, d in enumerate(moved) if d >= 1.0), len(moved))
    return sum(1 for k, d in enumerate(moved) if k >= first and d < 1.0 and d3(track[k + 1], track[-1]) > 5.0)


def mains(wd, tool="move_to"):
    return [c for c in wd.calls if c[1] == "Owentank" and c[2] == tool]


TWO = [walk_seg(1, (0, 0, 0), (150.0, 0.0, 0.0), "中间点"), walk_seg(2, (150.0, 0.0, 0.0), (150.0, 250.0, 0.0))]


class Steps(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual((config.DEFAULTS["step_yd"], config.DEFAULTS["step_lead_yd"], config.DEFAULTS["swim_step_yd"],
                          config.DEFAULTS["start_step_yd"]), (100.0, 20.0, 8.0, 15.0))

    def test_steps_of_100_yd_and_no_stand_on_a_long_walk(self):
        wd, w, track = walk([walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))])
        self.assertEqual(w.phase, "arrived", w.why)
        steps = [e for e in wd.events if e["event"] == "step"]
        self.assertTrue(any(d3(e["at"], e["to"]) > 95 for e in steps), "100 yd steps")
        self.assertTrue(all(d3(e["at"], e["to"]) <= 100.5 for e in steps))
        self.assertEqual(stands(track), 0, "the next step went before the main stood at its step point")
        self.assertLessEqual(len(steps), 9, "600 yd in 100 yd steps, sent 20 yd early")

    def test_with_readings_a_tick_old_the_old_steps_stood_the_new_ones_do_not(self):
        """The same 600 yd walk with positions one tick old (LateWorld): the way before (40 yd, the next step at
        reach_yd 6) stood at most step points; now it never stands and arrives sooner."""
        seg = [walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))]
        _wd, w_new, new = walk(seg, late=True)
        _wd, w_old, old = walk(seg, late=True, **OLD_STEP)
        self.assertEqual((w_new.phase, w_old.phase), ("arrived", "arrived"))
        self.assertEqual(stands(new), 0)
        self.assertGreaterEqual(stands(old), 5)
        self.assertLess(len(new), len(old))
        self.__class__.measured = (len(old), len(new), stands(old))

    def test_two_walk_segments_hand_over_without_a_stand(self):
        wd, w, track = walk(TWO, late=True)
        self.assertEqual(w.phase, "arrived", w.why)
        done = next(k for k, e in enumerate(wd.events) if e["event"] == "segment_done")
        at_done = next(e for e in wd.events[done:] if e["event"] == "step")["at"]
        self.assertGreater(d3(at_done, (150.0, 0.0, 0.0)), 6.0, "handed over before it reached the first end")
        self.assertLessEqual(d3(at_done, (150.0, 0.0, 0.0)), 20.5)
        self.assertEqual(stands(track), 0)

    def test_the_old_way_stands_at_the_first_end(self):
        wd, w, track = walk(TWO, **OLD_STEP)
        self.assertEqual(w.phase, "arrived", w.why)
        done = next(k for k, e in enumerate(wd.events) if e["event"] == "segment_done")
        at_done = next(e for e in wd.events[done:] if e["event"] == "step")["at"]
        self.assertLessEqual(d3(at_done, (150.0, 0.0, 0.0)), 6.0, "before: within its tolerance of the end")

    def test_no_early_hand_over_before_a_flight(self):
        seg = [walk_seg(1, (0, 0, 0), (150.0, 0.0, 0.0), "飞行管理员"),
               {"n": 2, "kind": "fly", "from": {"name": "A", "pos": [150.0, 0.0, 0.0]}, "to": {"name": "B", "pos": [5000.0, 0.0, 0.0]},
                "seconds": 60, "node_from": 4, "node_to": 5}]
        wd = World(seg)
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        for _ in range(60):
            w.tick()
            wd.advance()
            if any(e["event"] == "segment_done" for e in wd.events):
                break
        self.assertLessEqual(d3(wd.m["Owentank"]["pos"], (150.0, 0.0, 0.0)), 10.5, "at the flight master (tol 10)")

    def test_a_truncated_plan_plans_its_rest_before_its_end(self):
        def plan(p, target):
            if d3(p, target) > 260.0:
                mid = [p[0] + 200.0, 0.0, 0.0]
                return {"status": "truncated", "checkpoints": line(p, mid), "actual_end": dict(zip("xyz", mid))}
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        wd, w, track = walk([walk_seg(1, (0, 0, 0), (500.0, 0.0, 0.0))], plan=plan)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertGreaterEqual(len([e for e in wd.events if e["event"] == "path"]), 2)
        self.assertEqual(stands(track), 0)

    def test_a_stop_halts_the_main_at_once_mid_step(self):
        wd = World([walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))])
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        for _ in range(8):
            w.tick()
            wd.advance()
        before = len(mains(wd))
        w.request_stop("测试")
        w.tick()
        self.assertEqual(w.phase, "stopped")
        last = mains(wd)[before:]
        self.assertEqual(len(last), 1)
        here = wd.m["Owentank"]["pos"]
        self.assertLess(d3([last[0][3]["x"], last[0][3]["y"], last[0][3]["z"]], here), 1.0, "a move_to where it stands")
        wd.advance()
        wd.advance()
        self.assertLess(d3(wd.m["Owentank"]["pos"], here), 1.0, "it stands: not on to the 100 yd step")

    def test_a_fight_pause_halts_the_main(self):
        wd = World([walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))])
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        for _ in range(5):
            w.tick()
            wd.advance()
        wd.m["Owenheal"]["attacked"] = True
        w.tick()
        here = list(wd.m["Owentank"]["pos"])
        for _ in range(3):
            wd.advance()
            w.tick()
        self.assertEqual(w.wait[0], "fight")
        self.assertLess(d3(wd.m["Owentank"]["pos"], here), 1.0, "halted where the fight began")

    def test_lead_bounds(self):
        wd = World([walk_seg(1, (0, 0, 0), (600.0, 0.0, 0.0))])
        mem = {"Owentank": {"swimming": False}}
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        self.assertEqual(w._lead(mem), 20.0)
        self.assertEqual(w._lead({"Owentank": {"swimming": True}}), config.DEFAULTS["reach_yd"], "swim steps: reach_yd")
        w2 = walker(wd, step_lead_yd=0.0, **START_OFF)
        self.assertTrue(w2.start("0:1,2,3")["ok"])
        self.assertEqual(w2._lead(mem), config.DEFAULTS["reach_yd"], "0: as before")


if __name__ == "__main__":
    unittest.main()
