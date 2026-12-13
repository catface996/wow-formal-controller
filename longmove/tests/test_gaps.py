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
from longmove.tests.test_engine import LONG, START_OFF, World, d3, line, old_step, walk_seg, walker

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


@old_step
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
        # beside the leg after path[i] (7 yd past it, not within reach of it), 4 yd from the way back that comes 38 yd
        # along the path: on the leg it should be, as before
        path = [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 40.0, 0.0], [5.0, 40.0, 0.0], [5.0, 0.0, 0.0],
                [5.0, -60.0, 0.0]]
        new, old = {"path": copy.deepcopy(path), "i": 1}, {"path": copy.deepcopy(path), "i": 1}
        c, _ = w._carrot([1.0, 27.0, 0.0], new, 40.0)
        ref, _ = old_carrot(w, [1.0, 27.0, 0.0], old, 40.0)
        self.assertEqual((new["i"], c), (old["i"], ref))
        self.assertEqual(new["i"], 2)
        self.assertGreater(c[1], 15.0, "up and round the turn, not down the way back")

    def test_the_first_leg_it_stands_by_not_the_nearest(self):
        """After a gap the main stands 2.5 yd from the leg up and 1.5 yd from the way back of a 4 yd wide hairpin
        (both within CARROT_AHEAD_YD along the path): the leg up, the earlier one (the analyst's draft took the
        nearest)."""
        w = walker(World(LONG))
        path = [[0.0, -40.0, 0.0], [0.0, 0.0, 0.0], [0.0, 8.0, 0.0], [0.0, 20.0, 0.0], [4.0, 20.0, 0.0],
                [4.0, 0.0, 0.0], [4.0, -100.0, 0.0]]
        mp = [2.5, 14.0, 0.0]
        self.assertEqual(Walker._caught_up(mp, path, 1, config.DEFAULTS["reach_yd"]), 2)
        st = {"path": copy.deepcopy(path), "i": 1}
        c, _ = w._carrot(mp, st, 40.0)
        self.assertEqual(st["i"], 3)
        self.assertAlmostEqual(c[1], -9.5, places=1)

    def test_a_leg_it_stands_on_past_the_short_one_is_taken(self):
        """The 22:11 geometry in small: path[i] 20 yd behind the main, a 5 yd leg after it, the main on the next leg
        (its nearest point 22 yd along the path from path[i]): the index goes on; a main 6.5 yd beside that leg is not
        on it (reach_yd 6): the index stays. The look-ahead is CARROT_AHEAD_YD 40 with step_yd 40 and with a shorter
        step_yd (20) as well (it is the longer of the two)."""
        for step_yd in (40.0, 20.0):
            w = walker(World(LONG), step_yd=step_yd)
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
            self.assertEqual(st["i"], 1, (step_yd, "45 yd along the path from path[i]: farther than CARROT_AHEAD_YD"))
            st = {"path": copy.deepcopy(path), "i": 1}
            w._carrot([0.0, 37.0, 0.0], st, 40.0)
            self.assertEqual(st["i"], 4, (step_yd, "37.2 yd along the path: within it"))

    def test_a_longer_step_yd_looks_that_far_ahead(self):
        """review-small11-20261210 low 4: step_yd 80 (its range is 5-140): in a gap the main can walk a whole step past
        path[i], so the index looks 80 yd along the path, also when this tick's step is shorter (it swims now:
        swim_step_yd 8): 60.2 yd along, the index goes on; 85.2 yd, it stays. With step_yd 40: 40 yd, as before."""
        path = [[0.0, -40.0, 0.0], [0.0, 0.0, 0.0], [1.0, 5.0, 0.0], [0.0, 9.0, 0.0], [0.0, 200.0, 0.0]]
        for step_yd, y, i in ((80.0, 60.0, 4), (80.0, 85.0, 1), (40.0, 60.0, 1), (140.0, 120.0, 4)):
            w = walker(World(LONG), step_yd=step_yd)
            st = {"path": copy.deepcopy(path), "i": 1}
            w._carrot([0.5, y, 0.0], st, 8.0)
            self.assertEqual(st["i"], i, (step_yd, y))

    def test_a_gap_on_80_yd_steps_walks_on(self):
        """step_yd 80, the 22:11 shape in small: the first step 80 yd on; ticks 1-4 read one old record, 5-10 stale;
        the next view has the main 47 yd past path[i] and the 5 yd leg after it (more than 40 yd along the path from
        path[i]): the step after the gap goes on and the main never turns back. Before (40 yd fixed): that step went
        back to 33 yd and the main walked back 14 yd first; with step_yd 120 it struck too (no_progress)."""
        path = [(0.0, -30.0, 0.0), (0.0, 0.0, 0.0), (1.0, 5.0, 0.0), (0.0, 9.0, 0.0), (0.0, 400.0, 0.0)]
        for step_yd in (80.0, 120.0):
            wd = Replay(stale=((5, 6),), frozen=(1, 4), path=path, start=path[0], end=path[-1])
            w = walker(wd, **START_OFF, step_yd=step_yd)
            self.assertTrue(w.start("0:1,2,3")["ok"])
            ys = []
            for _ in range(30):
                w.tick()
                ys.append(wd.m["Owentank"]["pos"][1])
                self.assertEqual(w.phase, "moving", w.why)
                wd.advance()
            k0, p0 = next((k, p) for k, p in steps(wd) if k >= 5)
            self.assertGreater(p0[1], ys[k0] + step_yd - 1.0, (step_yd, k0, p0, ys[k0]))
            self.assertTrue(all(b >= a - 0.01 for a, b in zip(ys, ys[1:])), (step_yd, "never back", ys))
            self.assertEqual(strikes(wd), [], step_yd)

    def test_without_a_data_gap_the_steps_are_the_same_as_before(self):
        """Every view fresh: the same move_to calls (time, member, point) and the same events as the walker before
        small-11 A, on the 22:11 path from its start, a straight walk, a switchback and a path of short jagged legs
        (path_plan's every 8 yd): paths where the main walking to its step stays within reach_yd of the legs around
        path[i] (tight turns differ: the next test)."""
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

    def test_a_tight_zigzag_slope_without_a_gap_goes_on_where_it_used_to_strike(self):
        """review-small11-20261210 low 2: without a data gap A changes walks with tight turns. A zigzag slope of 4
        layers 6 yd apart, each 4.5 yd higher, legs of 30 yd, every view fresh: the step point lies across the turn,
        the main walks straight to it and stands more than reach_yd from both legs around path[i]; the walker before
        small-11 A (old_carrot) sent it back, swung, struck once (still) and arrived after 34 s; now no strike and
        20 s (at least 6 s sooner)."""
        path = []
        for k in range(4):
            a, b = (0.0, 30.0) if k % 2 == 0 else (30.0, 0.0)
            path += [(a, 6.0 * k, 4.5 * k), (b, 6.0 * k, 4.5 * k)]
        path.append((path[-1][0] - 60.0, path[-1][1], path[-1][2]))
        out = {}
        for which in ("old", "new"):
            wd, w, _ = replay(80, carrot=old_carrot if which == "old" else None, stale=(), frozen=None, path=path,
                              start=path[0], end=path[-1])
            out[which] = (w.phase, wd.now - wd.t0, strikes(wd), wd.sent("move_to", "Owentank"))
        self.assertEqual(out["new"][0], "arrived")
        self.assertEqual(out["new"][2], [])
        self.assertEqual(out["old"][0], "arrived", "the reference arrives too, after its strike")
        self.assertEqual([how for _t, how in out["old"][2]], ["still"])
        self.assertLessEqual(out["new"][1], out["old"][1] - 6.0, (out["new"][1], out["old"][1]))
        self.assertNotEqual(out["new"][3], out["old"][3])


class Dark(World):
    """World with ticks that have no fresh view (self.dark: the clock times)."""

    def __init__(self, segments, **kw):
        super().__init__(segments, **kw)
        self.dark = set()

    def view(self):
        return None if round(self.now) in self.dark else super().view()


def swinging(dark_from=None, dark=()):
    """LONG, the main swings between x 96 and 100 once it gets there (test_engine's Stormwind swing, 4 yd: more than
    stuck_yd); `dark`: offsets from the swing's first tick (+ dark_from) with no fresh view. -> (world, walker, run,
    the swing's first tick in a list once it began)."""
    wd = Dark(LONG)
    w = walker(wd)
    assert w.start("0:1,2,3")["ok"]
    began = []

    def swing(x):
        m = x.m["Owentank"]
        if m["pos"][0] >= 96.0:
            if not began:
                began.append(round(x.now))
                x.dark = {began[0] + (dark_from or 0) + k for k in dark}
            x.flip = not getattr(x, "flip", False)
            m["pos"], m["goal"] = ([100.0, 0.0, 0.0] if x.flip else [96.0, 0.0, 0.0]), None
    return wd, w, (lambda ticks: wd.run(w, ticks, each=swing)), began


def strikes(wd):
    """The stuck events: (the clock rounded, how)."""
    return [(round(e["t"]), e["how"]) for e in wd.events if e["event"] == "stuck"]


@old_step
class TheNoProgressClockAcrossGaps(unittest.TestCase):
    """B: a data gap ("stale" / "unread" waits) pauses the noprog_s clock instead of restarting it."""

    def test_the_22_11_replay_with_the_old_index_ends_the_swing_within_20_s(self):
        """The swing itself (old_carrot): before, every stale wait restarted the clock and it went on until a strike
        at 192 s; now no_progress 14 s after the first step back (tick 8), a plan from where the main stands, and on."""
        wd, w, ys = replay(70, carrot=old_carrot)
        back = [(k, p) for k, p in steps(wd) if k >= 8]
        self.assertEqual(back[0][0], 8)
        self.assertLess(back[0][1][1], C0[1], "the first step after the gap goes back")
        stuck = [e for e in wd.events if e["event"] == "stuck"]
        self.assertTrue(stuck, steps(wd)[:12])
        self.assertEqual(stuck[0]["how"], "no_progress")
        at = round(stuck[0]["t"] - wd.t0) if isinstance(stuck[0]["t"], (int, float)) else None
        self.assertIsNotNone(at, stuck[0])
        self.assertLessEqual(at - 8, 20, stuck[0])
        self.assertGreaterEqual(at - 8, 5, "not at once either")
        self.assertGreater(ys[-1], C0[1] + 100.0, "after the strike's plan it walks on")

    def test_a_swing_with_three_tick_gaps_still_strikes(self):
        """The swing with 3 ticks of no fresh view out of every 6 (each one a stale wait, also with C's tolerance):
        before, each wait restarted the clock (no strike in 60 s); now the 3 fresh seconds of each 6 add up."""
        wd, w, run, began = swinging(dark_from=2, dark=[k for k in range(0, 80) if k % 6 < 3])
        run(80)
        self.assertTrue(began)
        st = strikes(wd)
        self.assertTrue(st and st[0][1] == "no_progress", st)
        self.assertLessEqual(st[0][0] - began[0], 2 + 2 * config.DEFAULTS["noprog_s"] + 6, st)

    def test_the_seconds_of_a_gap_are_not_counted(self):
        """The swing 5 s, then 12 s without a fresh view (the main swings on, unseen), then fresh again: the strike
        comes about noprog_s of fresh time after the swing began, not at the first tick after the gap (that would
        count the 12 s) and not noprog_s after the gap (before: the gap restarted the clock)."""
        wd, w, run, began = swinging(dark_from=5, dark=range(12))
        run(70)
        st = strikes(wd)
        self.assertTrue(st, wd.events[-5:])
        gap_end = began[0] + 5 + 12
        self.assertEqual(st[0][1], "no_progress")
        self.assertGreater(st[0][0], gap_end + 3, (st, began))
        self.assertLess(st[0][0], gap_end + config.DEFAULTS["noprog_s"] - 2, (st, began))

    def test_a_group_wait_then_a_gap_still_starts_the_clock_again(self):
        """Every wait but a data gap restarts the clock, also when a gap follows before the walk goes on: Owenblade
        stuck, the group wait 18 s, then he is beside the main again and 3 ticks have no view: no strike when the walk
        goes on (the 18 s were the wait's, not the walk's)."""
        wd = Dark(LONG)
        w = walker(wd, **START_OFF)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 6)
        wd.m["Owenblade"]["stuck"] = True
        for _ in range(20):
            wd.run(w, 1)
            if w.wait and w.wait[0] == "group":
                break
        self.assertEqual(w.wait[0], "group")
        wd.run(w, 18)
        self.assertEqual((w.phase, w.wait[0]), ("moving", "group"))
        b, m = wd.m["Owenblade"], wd.m["Owentank"]
        x0 = m["pos"][0]
        b["stuck"], b["pos"] = False, [m["pos"][0] - 2.0, m["pos"][1], m["pos"][2]]
        t = round(wd.now)
        wd.dark = {t, t + 1, t + 2}
        wd.run(w, 12)
        self.assertEqual(stale_waits(wd), [t + 2])
        self.assertEqual(strikes(wd), [])
        self.assertGreater(wd.m["Owentank"]["pos"][0], x0 + 40.0, "walking on")

    def test_a_group_wait_inside_a_swing_then_a_gap_counts_from_the_walk_again(self):
        """The swing 4 s, then a group wait of 12 s (Owenblade 40 yd back, stuck; the main swings on, halted), then he
        is beside it again and 3 ticks have no view: the clock starts at the first walking tick after them (the strike
        about noprog_s later), not at the swing's start (that would strike at once: 4 + 12 s of no progress)."""
        wd, w, run, began = swinging()
        run(20)
        self.assertTrue(began)
        b, m = wd.m["Owenblade"], wd.m["Owentank"]
        b["stuck"], b["pos"] = True, [m["pos"][0] - 40.0, 0.0, 0.0]
        run(12)
        self.assertEqual(w.wait[0], "group")
        self.assertEqual(strikes(wd), [])
        b["stuck"], b["pos"] = False, [m["pos"][0] - 2.0, 0.0, 0.0]
        t = round(wd.now)
        wd.dark = {t, t + 1, t + 2}
        run(30)
        st = strikes(wd)
        self.assertTrue(st, wd.events[-6:])
        self.assertEqual(st[0][1], "no_progress")
        self.assertGreaterEqual(st[0][0], t + 3 + config.DEFAULTS["noprog_s"] - 2, (st, t))

def stale_waits(wd):
    return [round(e["t"]) for e in wd.events if e["event"] == "wait" and e.get("key") == "stale"]


class StaleTolerance(unittest.TestCase):
    """C: the stale wait on the 3rd tick in a row without a usable view; /api/party's failures reuse its last answer
    (age-checked); the walker's snapshot_max_age_s is the record's limit (live.view)."""

    def walking(self, dark):
        """LONG with the five walking, 10 ticks in; `dark`: offsets from then with no fresh view."""
        wd = Dark(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:1,2,3")["ok"])
        wd.run(w, 10)
        t = round(wd.now)
        wd.dark = {t + k for k in dark}
        return wd, w, t

    def test_one_or_two_ticks_without_a_view_neither_wait_nor_send(self):
        for n in (1, 2):
            wd, w, t = self.walking(range(n))
            calls = len(wd.calls)
            hist = list(w.w["hist"])
            for _ in range(n):
                w.tick()
                self.assertIsNone(w.wait, n)
                wd.advance()
            self.assertEqual(len(wd.calls), calls, (n, "no order in the gap"))
            self.assertEqual(w.w["hist"], hist, (n, "the walk's history as it was"))
            self.assertEqual(w.stale_n, n)
            wd.run(w, 200)
            self.assertEqual(w.phase, "arrived", w.why)
            self.assertEqual(stale_waits(wd), [], n)
            self.assertEqual(w.stale_n, 0)

    def test_the_third_tick_in_a_row_waits(self):
        wd, w, t = self.walking(range(4))
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(stale_waits(wd), [t + 2], "one wait, on the 3rd tick")
        resumed = [round(e["t"]) for e in wd.events if e["event"] == "resume" and e.get("key") == "stale"]
        self.assertEqual(resumed, [t + 4])

    def test_two_short_gaps_with_a_fresh_tick_between_do_not_add_up(self):
        wd, w, t = self.walking([0, 1, 3, 4])
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(stale_waits(wd), [])

    def test_the_stop_after_stale_max_s_counts_from_the_first_tick(self):
        wd, w, t = self.walking(range(100))
        moves = len(wd.sent("move_to", "Owentank"))
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("数据断了", w.why)
        stop = next(e for e in wd.events if e["event"] == "stop")
        self.assertEqual(round(stop["t"]) - t, int(config.DEFAULTS["stale_max_s"]) + 1, stop)
        self.assertEqual(len(wd.sent("move_to", "Owentank")), moves + 1, "the main halted at its last known place")
        self.assertEqual(stale_waits(wd), [t + 2])


class LiveCase(unittest.TestCase):
    """A Live with a fake clock (t: the wall clock, m: mono), its snapshot in a temp folder and /api/party's answers
    from a list (an exception is raised; ("late", s, answer): the clocks move s on before it comes)."""

    def live(self, **cfg):
        import tempfile
        from pathlib import Path
        from longmove.live import Live
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        live = Live(dict(config.DEFAULTS, **cfg))
        self.addCleanup(live.close)
        live.snapshot_path = Path(tmp.name) / "snapshot.json"
        clk = {"t": 5000.0, "m": 100.0}
        live.clock, live.mono = (lambda: clk["t"]), (lambda: clk["m"])
        answers = []

        def get(path, **q):
            self.assertEqual(path, "/api/party")
            a = answers.pop(0)
            if isinstance(a, tuple) and a[0] == "late":
                clk["t"] += a[1]
                clk["m"] += a[1]
                a = a[2]
            if isinstance(a, Exception):
                raise a
            return a
        live._get = get
        return live, clk, answers

    @staticmethod
    def party(age=0.5):
        return {"ok": True, "age_s": age, "main": "Owentank", "travel": {"state": "travelling"}, "retreat": {}}

    def write(self, live, clk, age, **extra):
        from collector import snapshot
        snapshot.write(dict({"ts": clk["t"] - age, "poll_s": 1, "members": {}, "mobs": []}, **extra),
                       live.snapshot_path)


class LiveView(LiveCase):
    """C in live.view: the record's age by the walker's snapshot_max_age_s; /api/party's last answer reused."""

    def test_the_walker_s_own_age_limit(self):
        live, clk, answers = self.live()
        for age, fresh in ((0.5, True), (3.5, True), (4.9, True), (5.2, False), (-0.5, True), (-1.5, False)):
            self.write(live, clk, age)
            answers.append(self.party())
            v = live.view()
            self.assertEqual(v is not None, fresh, age)
            if not fresh:
                answers.clear()
        live, clk, answers = self.live(snapshot_max_age_s=2.0)
        self.write(live, clk, 2.5)
        answers.append(self.party())
        self.assertIsNone(live.view(), "2.5 s old with the setting at 2: too old (snapshot.is_stale's 3 s let it in)")

    def test_a_failed_party_read_reuses_the_last_answer_while_it_is_young_enough(self):
        import http.client
        live, clk, answers = self.live()
        self.write(live, clk, 0.5)
        answers.append(self.party(age=0.8))
        v = live.view()
        self.assertEqual((v["main"], v["travel"]), ("Owentank", "travelling"))
        for err, dt in ((OSError("timed out"), 1.0), (ValueError("bad json"), 1.0),
                        (http.client.RemoteDisconnected("gone"), 1.0)):
            clk["t"] += dt
            clk["m"] += dt
            self.write(live, clk, 0.5)
            answers.append(err)
            v = live.view()
            self.assertIsNotNone(v, err)
            self.assertEqual((v["main"], v["travel"]), ("Owentank", "travelling"))
        clk["t"] += 1.5
        clk["m"] += 1.5                               # 0.8 + 4.5 s: 5.3 s, more than snapshot_max_age_s
        self.write(live, clk, 0.5)
        answers.append(OSError("timed out"))
        self.assertIsNone(live.view())
        answers.append(self.party(age=0.3))           # a good answer again: it is the one kept from now on
        self.assertIsNotNone(live.view())
        clk["m"] += 2.0
        answers.append(OSError("timed out"))
        self.assertIsNotNone(live.view())
        answers.append({"ok": False, "error": "no guard file yet"})
        self.assertIsNone(live.view(), "module 2 not running: not an HTTP failure, nothing reused")
        answers.append(OSError("timed out"))
        self.assertIsNotNone(live.view(), "... and that answer was not kept either")

    def test_no_party_answer_yet_and_a_failure_is_no_view(self):
        live, clk, answers = self.live()
        self.write(live, clk, 0.5)
        answers.append(OSError("refused"))
        self.assertIsNone(live.view())


BACKOFF = {"on": True, "since": 990.0, "why": "open_files", "poll_s": 1, "configured_s": 1, "pace_s": 3,
           "slowed": ["status", "wide", "quest", "bags"]}


class TheBackoffOnTheWalkersRecords(LiveCase):
    """review-small11-20261210 medium: live.view takes a record up to snapshot_max_age_s (5 s) old since C, so
    backoff_of judges it by that limit too (snapshot.is_stale's 3 s still counts: loot+ acts on a record by it); a
    3-5 s old record with the collector's backoff keeps the walker paced."""

    def test_pace_wait_on_every_record_the_view_takes(self):
        """The reviewer's probe: the backoff on, Owentank's last call 0.5 s ago: pace_wait 2.5 s on records 1.0 / 2.9
        / 3.2 / 4.5 / 4.9 s old (each one a view); 5.2 s old or 1.5 s in the future: no view, no backoff."""
        live, clk, answers = self.live()
        for age, fresh in ((1.0, True), (2.9, True), (3.2, True), (4.5, True), (4.9, True), (5.2, False),
                           (-0.5, True), (-1.5, False)):
            self.write(live, clk, age, backoff=dict(BACKOFF))
            answers[:] = [self.party()]
            live.sent_t["Owentank"] = clk["m"] - 0.5
            self.assertEqual(live.view() is not None, fresh, age)
            b = live.backoff()
            self.assertEqual(b["on"], fresh, (age, b))
            self.assertEqual(b.get("stale", False), not fresh, (age, b))
            self.assertAlmostEqual(live.pace_wait("Owentank"), 2.5 if fresh else 0.0, msg=age)

    def test_is_stale_s_standard_still_counts(self):
        """snapshot_max_age_s 2: a 2.5 s old record is no view for the walker, but loot+ (Live.record) acts on it by
        snapshot.is_stale's 3 s: its calls stay paced."""
        live, clk, answers = self.live(snapshot_max_age_s=2.0)
        self.write(live, clk, 2.5, backoff=dict(BACKOFF))
        answers.append(self.party())
        self.assertIsNone(live.view())
        self.assertIsNotNone(live.record())
        live.sent_t["Owenblade"] = clk["m"] - 1.0
        self.assertTrue(live.backoff()["on"])
        self.assertAlmostEqual(live.pace_wait("Owenblade"), 2.0)

    def test_a_walk_on_records_4_s_old_keeps_its_spacing(self):
        """The five walk LONG while the collector backs off, every view 4 s old (live.Live's backoff / pace_wait on
        that record; World's calls spaced as live.Live._enter does): each member's calls 3 s apart with no tick
        waiting (_held puts them on a later tick), no step sent again on a reading from before it (again: the
        reading's time), one backoff line (start), arrived. On ea211a4 the backoff read as stale: no spacing."""
        from collector import snapshot
        from longmove.live import Live
        from longmove.tests.test_engine import short_gaps
        wd = World(LONG)
        wd.age = 4.0
        live = Live(dict(config.DEFAULTS))
        self.addCleanup(live.close)
        live.clock = live.mono = lambda: wd.now
        blocked, call0 = [], wd.call

        def call(member, tool, **a):
            w = live.pace_wait(member)
            if w > 1e-9:
                blocked.append((wd.now, member, tool, round(w, 2)))
                wd.now += w
            live.sent_t[member] = wd.now
            return call0(member, tool, **a)
        wd.backoff, wd.pace_wait, wd.call = live.backoff, live.pace_wait, call
        rec = (lambda *_a, **_k: {"ts": wd.now - wd.age, "poll_s": 1, "backoff": dict(BACKOFF)})
        with mock.patch.object(snapshot, "read", rec):
            w = walker(wd)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(short_gaps(wd), [])
        self.assertEqual(blocked, [], "no tick waited: a held call went on a later tick")
        self.assertFalse([e for e in wd.events if e["event"] == "step" and e["again"]])
        self.assertFalse([e for e in wd.events if e["event"] == "stuck"])
        self.assertEqual([e["backoff"] for e in wd.events if e["event"] == "backoff"], ["start"])


class ThePartyWaitCounts(LiveCase):
    """review-small11-20261210 low 1: the record's age once /api/party has answered or failed (live.view checks it
    again; the walker's clock for the tick is read after the view)."""

    def test_a_timeout_before_the_reuse_ages_the_record(self):
        """A good answer first; then a 1.5 s timeout and the reuse: a record 4.9 s old when view began is 6.4 s old
        by then: no view; one 3.4 s old (4.9 s by then): the view, with the reused answer."""
        live, clk, answers = self.live()
        self.write(live, clk, 0.5)
        answers.append(self.party(age=0.3))
        self.assertIsNotNone(live.view())
        self.write(live, clk, 4.9)
        answers.append(("late", 1.5, OSError("timed out")))
        self.assertIsNone(live.view(), "6.4 s old once the reuse came")
        self.write(live, clk, 3.4)
        answers.append(("late", 1.5, OSError("timed out")))
        v = live.view()
        self.assertIsNotNone(v)
        self.assertEqual(v["main"], "Owentank")

    def test_a_slow_good_answer_too(self):
        live, clk, answers = self.live()
        self.write(live, clk, 4.0)
        answers.append(("late", 1.5, self.party()))
        self.assertIsNone(live.view(), "5.5 s old once the answer came")
        self.write(live, clk, 3.0)
        answers.append(("late", 1.5, self.party()))
        self.assertIsNotNone(live.view())

    def test_the_walker_s_clock_after_the_view(self):
        """World's view taking 1.5 s (the clock moves on inside it): a record 3 s old is 4.5 s old for the walker
        (view_age_s, air_of's age); one 4 s old is 5.5 s old: no usable view (the 1st stale tick)."""
        class SlowView(World):
            slow = 0.0

            def view(self):
                v = super().view()
                self.now += self.slow
                return v
        wd = SlowView(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 5)
        self.assertEqual((w.phase, w.stale_n), ("moving", 0))
        wd.slow, wd.age = 1.5, 3.0
        w.tick()
        self.assertAlmostEqual(w.view_age_s, 4.5)
        self.assertEqual(w.stale_n, 0)
        wd.advance()
        wd.age = 4.0
        w.tick()
        self.assertEqual(w.stale_n, 1)
        self.assertAlmostEqual(w.view_age_s, 4.5, msg="the last usable view's")


def frozen_walk(n, start=5, **over):
    """A straight 400 yd walk, every view fresh but the record of tick `start` read n ticks in a row (the collector's
    rounds slowing down) -> (world, walker) after it ended or 120 ticks."""
    path = [(p["x"], p["y"], p["z"]) for p in line((0, 0, 0), (400.0, 0.0, 0.0))]
    wd = Replay(stale=(), frozen=(start, start + n - 1), path=path, start=(0, 0, 0), end=(400.0, 0.0, 0.0))
    w = walker(wd, **START_OFF, **over)
    assert w.start("0:1,2,3")["ok"]
    for _ in range(120):
        w.tick()
        if w.phase != "moving":
            break
        wd.advance()
    return wd, w


class TheSnapshotAgeLimit(unittest.TestCase):
    """review-small11-20261210 low 3: since C snapshot_max_age_s governs the walk; one record read unchanged that
    long must stay short of stuck_s, or it looks like a main standing still."""

    def test_the_setting_is_2_to_5_s(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            for v, ok in ((2, True), (3.5, True), (5, True), (1.5, False), (5.5, False), (6, False), (10, False),
                          (30, False)):
                p.write_text(json.dumps({"snapshot_max_age_s": v}), encoding="utf-8")
                cfg, bad = config.load(p)
                self.assertEqual(cfg["snapshot_max_age_s"], v if ok else 5.0, v)
                self.assertEqual(bool(bad), not ok, (v, bad))

    def test_a_frozen_record_does_not_strike(self):
        """The defaults (5 s, stuck_s 6): one record read 4-9 ticks in a row: no strike, arrived. 10 s set past
        config.load (the reviewer's probe: 8 ticks of it struck, still, planned again from the old place): the walk
        still takes the record at most stuck_s - 1 = 5 s old, no strike."""
        for n in range(4, 10):
            wd, w = frozen_walk(n)
            self.assertEqual(w.phase, "arrived", (n, w.why))
            self.assertEqual(strikes(wd), [], n)
        wd, w = frozen_walk(8, snapshot_max_age_s=10.0)
        self.assertEqual((w.phase, strikes(wd)), ("arrived", []))

    def test_a_lower_stuck_s_lowers_the_walk_s_limit(self):
        """stuck_s 4: the walk takes a record at most 3 s old (stuck_s - 1), so one read 4-9 ticks in a row does not
        strike either (with the 5 s alone: still from 6 ticks on)."""
        for n in range(4, 10):
            wd, w = frozen_walk(n, stuck_s=4.0)
            self.assertEqual(w.phase, "arrived", (n, w.why))
            self.assertEqual(strikes(wd), [], n)


if __name__ == "__main__":
    unittest.main()
