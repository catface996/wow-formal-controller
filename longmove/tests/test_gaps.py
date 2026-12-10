"""small-11 (Supervisor msg_93d1da71e80d, the analyst's report osc22): the walk across data gaps.

Live 2026-12-10 22:11:03-22:14:53 UTC, Silverpine (the live tree's logs/longmove.jsonl seq 3083-3211, pid 25056 on
f297c2b): the main walked toward its step from (-637.6, -284.0, 43.5); four ticks read one record of a second later,
three ticks had no fresh view (stale), and the next view had it 3 yd short of the step point, past the path's
checkpoint at y -269 and the 5.7 yd leg after it. The path index stayed on that checkpoint, every step went back
through it and landed 3 yd from the main: 62 steps between (-636.2, -251.0) and (-636.1, -247.9) for 218 s, 31 stale
waits in between (each one restarted the 15 s no-progress clock), until the Supervisor stopped it.

A: the index catches up with the main after a gap (engine.Walker._caught_up). Run from the project root:
python -m unittest discover -s longmove/tests -t ."""
import copy
import math
import unittest
from contextlib import nullcontext
from unittest import mock

from longmove import config
from longmove.engine import Walker, lerp
from longmove.tests.test_engine import LONG, START_OFF, World, d3, line, walk_seg, walker

# the analyst's reconstruction (osc22/sim.py, fitted to the logged steps 3083 / 3086 / 3087 within 0.03 yd)
M0 = (-637.6, -284.0, 43.5)        # the main at step 3083, 22:11:03.99
C0 = (-635.9, -244.8, 42.2)        # that step's point
A_MAIN = (-636.1, -247.9, 40.9)    # the main at its north spot (the step 3086 was sent from there)
B_MAIN = (-636.2, -251.0, 40.5)    # ... its south spot (3087)
BP = (-636.2, -251.0, 41.6)        # the step sent from A
PK, PK1 = (-637.4, -269.3, 39.8), (-636.3, -263.8, 41.0)   # path[2], where the index stayed, and the 5.7 yd leg on


def on_line(s):
    """The straight path beyond the short leg: through BP toward C0, s yd from BP."""
    u = [C0[k] - BP[k] for k in range(3)]
    n = math.sqrt(sum(x * x for x in u))
    return tuple(BP[k] + s * u[k] / n for k in range(3))


END = on_line(400.0)
PATH_2211 = [(-643.1, -361.0, 41.6), (-639.0, -315.0, 44.0), PK, PK1, on_line(-8.6), END]
# the stale views after the step from M0 (22:11:03.99 = tick 0): (first tick, ticks) of each logged stale wait up to
# the stop at 22:14:53 (wait -> resume, rounded to the 1 s ticks)
STALE_2211 = [(5, 3), (15, 3), (24, 1), (32, 1), (41, 1), (45, 1), (47, 1), (50, 1), (55, 1), (57, 1), (72, 1),
              (76, 2), (78, 2), (82, 1), (90, 1), (92, 1), (98, 1), (102, 1), (112, 2), (115, 1), (117, 1), (119, 2),
              (122, 2), (134, 3), (148, 1), (164, 1), (169, 1), (176, 1), (193, 1), (200, 2), (214, 1), (224, 1)]
FROZEN_2211 = (1, 4)   # ticks 1-4 read the record of tick 1 (the collector 2.5-2.7 s a round: no wait, an old view)


def old_carrot(self, mp, w, step):
    """Walker._carrot as it was before small-11 A (6669913), word for word: the reference for walks without a gap."""
    path, reach = w["path"], self.cfg["reach_yd"]
    i = w["i"]
    while i < len(path) - 1 and (d3(mp, path[i]) <= reach or d3(mp, path[i + 1]) < d3(path[i], path[i + 1])):
        i += 1
    w["i"] = i
    pos, left = mp, step
    for j in range(i, len(path)):
        d = d3(pos, path[j])
        if d >= left:
            return lerp(pos, path[j], left / d), False
        left -= d
        pos = path[j]
    return path[-1], True


def pts(path):
    return [dict(zip("xyz", p)) for p in path]


class Replay(World):
    """The 22:11 walk: the five on M0, the first path_plan the reconstructed path (later ones from where the main
    stands, as the live plan after a strike), the step to C0 at tick 0; then `frozen` ticks read one old record and
    `stale` ticks have no view."""

    def __init__(self, stale=STALE_2211, frozen=FROZEN_2211, path=PATH_2211, start=M0, end=END):
        super().__init__([walk_seg(1, start, end)], start=start)
        for n, m in self.m.items():
            if n != self.main:
                m["follow"] = self.main     # live: the four 2-5 yd behind it, following (trail_cut's at)
        self.t0 = self.now
        self.stale_ticks = {k + j for k, n in stale for j in range(n)}
        self.frozen, self.kept, self.plans = frozen, None, 0
        straight = self.path_plan

        def plan(member, target):
            self.plans += 1
            if self.plans == 1:
                return {"status": "complete", "checkpoints": pts(path), "actual_end": dict(zip("xyz", target))}
            return straight(member, target)
        self.path_plan = plan

    def tick_no(self):
        return round(self.now - self.t0)

    def view(self):
        k = self.tick_no()
        if k in self.stale_ticks:
            return None
        if self.frozen and self.frozen[0] <= k <= self.frozen[1]:
            if self.kept is None:
                self.kept = super().view()
            return copy.deepcopy(self.kept)
        return super().view()


def replay(ticks, carrot=None, **kw):
    """-> (world, walker, the main's y each tick) after `ticks` ticks of the 22:11 replay (carrot: _carrot's
    stand-in, e.g. old_carrot)."""
    with mock.patch.object(Walker, "_carrot", carrot) if carrot else nullcontext():
        wd = Replay(**kw)
        w = walker(wd, **START_OFF)
        assert w.start("0:1,2,3")["ok"]
        ys = []
        for _ in range(ticks):
            w.tick()
            ys.append(wd.m["Owentank"]["pos"][1])
            if w.phase != "moving":
                break
            wd.advance()
    return wd, w, ys


def steps(wd):
    return [(round(t - wd.t0), [a["x"], a["y"], a["z"]]) for t, _m, _tool, a in wd.sent("move_to", "Owentank")]


def flips(seq):
    """How many steps in a row (from the first) go back to within 1.5 yd of the one before the last."""
    n = 0
    for k in range(2, len(seq)):
        if d3(seq[k], seq[k - 2]) < 1.5 and d3(seq[k], seq[k - 1]) > 0.5:
            n += 1
        elif n:
            break
    return n


class TheIndexCatchesUp(unittest.TestCase):
    def test_the_two_spots_of_22_11_step_40_yd_on(self):
        """fix_sim.txt: from A and from B, index 2: before 3.2 / 3.3 yd (to the other spot), now 40 yd ahead, index 5."""
        w = walker(World(LONG))
        for mp in (A_MAIN, B_MAIN):
            st = {"path": [list(p) for p in PATH_2211], "i": 2}
            c, end = w._carrot(list(mp), st, 40.0)
            self.assertFalse(end)
            self.assertAlmostEqual(d3(mp, c), 40.0, places=3)
            self.assertGreater(c[1], mp[1] + 39.0, "ahead along the path (+y)")
            self.assertEqual(st["i"], 5)
            st = {"path": [list(p) for p in PATH_2211], "i": 2}
            c, _ = old_carrot(w, list(mp), st, 40.0)
            self.assertLess(d3(mp, c), 3.5, "the reference: the step to the other spot")

    def test_the_22_11_replay_walks_on_after_the_gap(self):
        """Ticks 1-4 an old record, 5-7 stale, 8 the main on C0 (the step point): it walks on, every step forward,
        none of the logged swing; with the walker before small-11 A (old_carrot) the same replay swings."""
        wd, w, ys = replay(40)
        self.assertEqual(w.phase, "moving", w.why)
        after = [p for k, p in steps(wd) if k >= 8]
        self.assertTrue(after, steps(wd))
        self.assertTrue(all(q[1] > p[1] + 30.0 for p, q in zip([C0] + after, after)), after)
        self.assertGreater(ys[-1], C0[1] + 150.0, "about 30 s on: well past the place")
        self.assertEqual(flips([p for _k, p in steps(wd)]), 0)
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"], "nothing to strike")
        old, _w, oys = replay(40, carrot=old_carrot)
        back = [p for k, p in steps(old) if k >= 8]
        self.assertGreaterEqual(flips(back), 4, ("the reference swings", back))
        self.assertLess(max(oys[8:20]), C0[1] + 2.0, "... and gets nowhere")

    def test_a_hairpin_further_on_is_not_cut(self):
        """The main 1 yd from the way back of a hairpin, 50 yd along it from path[i] (the leg up is 30 yd, the turn 4
        yd): not within CARROT_AHEAD_YD along the path, so the index stays (as before): the step goes up the first leg."""
        w = walker(World(LONG))
        path = [[0.0, -10.0, 0.0], [0.0, 0.0, 0.0], [0.0, 30.0, 0.0], [4.0, 30.0, 0.0], [4.0, -30.0, 0.0],
                [4.0, -100.0, 0.0]]
        mp = [5.0, -20.0, 0.0]
        new, old = {"path": copy.deepcopy(path), "i": 1}, {"path": copy.deepcopy(path), "i": 1}
        c, _ = w._carrot(mp, new, 40.0)
        self.assertEqual((new["i"], c), (1, old_carrot(w, mp, old, 40.0)[0]))
        self.assertEqual(new["i"], old["i"])
        self.assertAlmostEqual(c[0], 0.0)
        self.assertGreater(c[1], 15.0, "on the leg up")

    def test_a_hairpin_beside_the_leg_it_walks_is_not_cut(self):
        """The main on the leg up to path[i], 4 yd beside the way back that comes 12 yd along the path from path[i]
        (within CARROT_AHEAD_YD): it stands on the leg it should, the index stays."""
        w = walker(World(LONG))
        path = [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [4.0, 20.0, 0.0], [4.0, 0.0, 0.0], [4.0, -60.0, 0.0]]
        for mp in ([0.0, 12.0, 0.0], [1.5, 16.0, 0.0]):
            new, old = {"path": copy.deepcopy(path), "i": 1}, {"path": copy.deepcopy(path), "i": 1}
            c, _ = w._carrot(list(mp), new, 40.0)
            ref, _ = old_carrot(w, list(mp), old, 40.0)
            self.assertEqual((new["i"], c), (old["i"], ref), mp)
        self.assertEqual(new["i"], 3, "4.3 yd from path[i] and 4.7 from the next: both reached, as before")
        new = {"path": copy.deepcopy(path), "i": 1}
        w._carrot([0.0, 12.0, 0.0], new, 40.0)
        self.assertEqual(new["i"], 1, "8 yd short of path[i]")

    def test_a_leg_it_stands_on_past_the_short_one_is_taken(self):
        """The 22:11 geometry in small: path[i] 20 yd behind the main, a 5 yd leg after it, the main on the next leg
        (its nearest point 22 yd along the path from path[i]): the index goes on; a main 6.5 yd beside that leg is not
        on it (reach_yd 6): the index stays."""
        w = walker(World(LONG))
        path = [[0.0, -40.0, 0.0], [0.0, 0.0, 0.0], [1.0, 5.0, 0.0], [0.0, 9.0, 0.0], [0.0, 200.0, 0.0]]
        st = {"path": copy.deepcopy(path), "i": 1}
        c, _ = w._carrot([0.5, 22.0, 0.0], st, 40.0)
        self.assertEqual(st["i"], 4)
        self.assertAlmostEqual(c[1], 62.0, places=2)
        st = {"path": copy.deepcopy(path), "i": 1}
        w._carrot([6.5, 22.0, 0.0], st, 40.0)
        self.assertEqual(st["i"], 1)
        st = {"path": copy.deepcopy(path), "i": 1}
        w._carrot([0.0, 45.0, 0.0], st, 40.0)
        self.assertEqual(st["i"], 1, "45 yd along the path from path[i]: farther than CARROT_AHEAD_YD")

    def test_without_a_data_gap_the_steps_are_the_same_as_before(self):
        """Every view fresh: the same move_to calls (time, member, point) and the same events as the walker before
        small-11 A, on the 22:11 path from its start, a straight walk, a switchback and a path of short jagged legs
        (path_plan's every 8 yd)."""
        bend = [(0, 0, 0), (0, 60, 0), (60, 60, 0), (60, -60, 0), (400, 0, 0)]
        jag = [(8.0 * k, 2.5 * math.sin(k * 1.7) + (3.0 if k % 5 == 0 else 0.0), 0.4 * math.sin(k / 3.0))
               for k in range(76)]
        scenes = [("22:11 from its start", dict(stale=(), frozen=None, start=PATH_2211[0]), 260),
                  ("straight", dict(stale=(), frozen=None, path=[(p["x"], p["y"], p["z"]) for p in
                                                                 line((0, 0, 0), (400.0, 0.0, 0.0))],
                                    start=(0, 0, 0), end=(400.0, 0.0, 0.0)), 120),
                  ("switchback", dict(stale=(), frozen=None, path=bend, start=(0, 0, 0), end=(400.0, 0.0, 0.0)), 200),
                  ("jagged", dict(stale=(), frozen=None, path=jag, start=jag[0], end=jag[-1]), 200)]
        for name, kw, ticks in scenes:
            out = {}
            for which in ("old", "new"):
                wd, w, _ = replay(ticks, carrot=old_carrot if which == "old" else None, **kw)
                out[which] = (w.phase, [c[:3] + (c[3],) for c in wd.calls],
                              [{k: v for k, v in e.items() if k not in ("t", "seq")} for e in wd.events])
            self.assertEqual(out["new"][0], "arrived", name)
            self.assertGreater(len([c for c in out["new"][1] if c[2] == "move_to" and c[1] == "Owentank"]), 5, name)
            self.assertEqual(out["old"], out["new"], name)


if __name__ == "__main__":
    unittest.main()
