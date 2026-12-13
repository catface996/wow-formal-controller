"""D': the start of a walk segment goes slower (Supervisor msg_9399531c52e9, 2026-12-10): steps of at most start_step_yd
and no step while a companion is farther than start_group_yd (at least follow_yd) from the main, until the main is
start_yd from where the segment began or has walked start_s (waits and pauses left out). Each 0: that part off. Only
for the move's first walk and the walk after a ride, not a walk after a walk (OnlyAtTheStartOfAMove).

Live 2026-12-10 00:39:40, Thunder Axe Fortress (Desolace), the live tree's logs/longmove.jsonl: the five stood on
(-347.3, 1762.8, 138.4); path_plan complete, 41 checkpoints, 293.6 yd; the first step went to (-339.3, 1733.0, 140.1),
31 yd off (40 yd along the path). Owenheal's server follow had silently ended: it stood there. 00:39:43 a fight,
00:40:01 Owentank died at (-339.5, 1732.9, 140.1). Run from the project root: python -m unittest discover -s
longmove/tests -t ."""
import math
import unittest
from unittest import mock

from longmove import config
from longmove.tests import test_engine as TE
from longmove.tests.test_engine import (LONG, START_OFF, World, d3, drowning, line, old_step, started, walk_seg,
                                        walker)

S = (-347.3, 1762.8, 138.4)          # where the five stood
A = (-339.3, 1733.0, 140.1)          # the first step 00:39:40.82, 31 yd straight, 40 yd along the path
END = (-305.9, 1709.5, 127.4)


def bend():
    """The path's corner B with |SB| = |BA| = 20 yd: the point 40 yd along S -> B -> A is A, as live."""
    m = [(s + a) / 2 for s, a in zip(S, A)]
    dx, dy = A[0] - S[0], A[1] - S[1]
    n = math.hypot(dx, dy)
    h = math.sqrt(20.0 ** 2 - (d3(S, A) / 2) ** 2)
    return (m[0] - dy / n * h, m[1] + dx / n * h, m[2])


B = bend()


def thunder_axe(stuck=("Owenheal",), **over):
    """The 00:39:40 start: the five on S, the walk to END along S -> B -> A -> END; `stuck` never moves."""
    wd = World([walk_seg(1, S, END)], start=S)
    for m in wd.m.values():
        m["pos"] = list(S)
    for n in stuck:
        wd.m[n]["stuck"] = True

    def plan(member, target):
        here = wd.m[member]["pos"]
        if d3(here, S) < 1.0:
            return {"status": "complete", "checkpoints": [dict(zip("xyz", p)) for p in (S, B, A)] + line(A, target)[1:],
                    "actual_end": dict(zip("xyz", target))}
        return {"status": "complete", "checkpoints": line(here, target), "actual_end": dict(zip("xyz", target))}
    wd.path_plan = plan
    w = walker(wd, **over)
    assert w.start("0:-305.9,1709.5,127.4")["ok"]
    return wd, w


def steps(wd):
    return [e for e in wd.events if e["event"] == "step"]


@old_step
class ThunderAxe_00_39_40(unittest.TestCase):
    def test_as_it_was_the_first_step_went_31_yd_off(self):
        wd, w = thunder_axe(**START_OFF)
        wd.run(w, 1)
        first = steps(wd)[0]
        self.assertLess(d3(first["to"], A), 0.2)
        self.assertAlmostEqual(d3(S, first["to"]), 30.9, delta=0.2)

    def test_now_15_yd_and_no_second_step_before_owenheal_is_with_it(self):
        wd, w = thunder_axe()
        wd.run(w, 1)
        (first,) = steps(wd)
        self.assertLessEqual(d3(S, first["to"]), 15.0 + 0.1)
        self.assertLess(d3(first["to"], B), d3(S, B), "along the path, toward its corner")
        wd.run(w, 12)
        self.assertEqual(len(steps(wd)), 1, "Owenheal stands 15 yd back: no second step")
        self.assertEqual(w.wait[0], "start")
        self.assertIn("等 Owenheal 跟上", w.wait[1])
        self.assertLess(d3(wd.m["Owentank"]["pos"], first["to"]), 1.0, "the main stands at its step point")
        self.assertTrue(all(d3(wd.m[n]["pos"], wd.m["Owentank"]["pos"]) <= 8.0 for n in ("Owenlight", "Owenblade",
                                                                                        "Owenfrost")))

    def test_he_never_comes_the_stragglers_stop(self):
        wd, w = thunder_axe()
        wd.run(w, 60)
        self.assertEqual(w.phase, "stopped")
        self.assertIn(f"Owenheal 掉队 15 码，等了 {config.DEFAULTS['straggle_max_s']:.0f} 秒没跟上，停在 [-347.3, 1762.8, 138.4]",
                      w.why)
        self.assertEqual(len(steps(wd)), 1)

    def test_he_comes_the_walk_goes_on(self):
        wd, w = thunder_axe()
        wd.run(w, 6)
        self.assertEqual(w.wait[0], "start")
        wd.m["Owenheal"]["stuck"] = False                 # his follow again (decide B): he walks up
        wd.run(w, 6)
        self.assertGreaterEqual(len(steps(wd)), 2)
        second = steps(wd)[1]
        self.assertLessEqual(d3(wd.m["Owenheal"]["pos"], wd.m["Owentank"]["pos"]), 15.0)
        resume = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "start"]
        self.assertEqual(len(resume), 1)
        self.assertLessEqual(resume[0]["t"], second["t"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)


class TheStartEnds(unittest.TestCase):
    def test_after_start_yd_the_steps_are_step_yd_again(self):
        wd, w = started(LONG, 0)
        wd.run(w, 30)
        end = [e for e in wd.events if e["event"] == "start_end"]
        self.assertEqual(len(end), 1)
        self.assertEqual(end[0]["why"], "yd")
        self.assertGreaterEqual(end[0]["walked_yd"], config.DEFAULTS["start_yd"])
        self.assertLess(end[0]["walked_yd"], config.DEFAULTS["start_yd"] + 8.0, "the tick it got there")
        self.assertLess(end[0]["walked_s"], config.DEFAULTS["start_s"] - 5.0, "60 yd come before 20 s here")
        st = steps(wd)
        before = [e for e in st if e["t"] < end[0]["t"]]
        after = [e for e in st if e["t"] > end[0]["t"]]
        self.assertTrue(before and after)
        self.assertTrue(all(d3(e["at"], e["to"]) <= config.DEFAULTS["start_step_yd"] + 0.1 for e in before))
        self.assertTrue(any(d3(e["at"], e["to"]) > 30.0 for e in after), "40 yd steps again")

    def test_after_start_s_of_walking(self):
        wd, w = started(LONG, 0, start_yd=0.0, start_s=5.0)
        wd.run(w, 20)
        (end,) = [e for e in wd.events if e["event"] == "start_end"]
        self.assertEqual(end["why"], "s")
        self.assertGreaterEqual(end["walked_s"], 5.0)
        self.assertLess(end["walked_s"], 7.0)

    def test_the_wait_at_the_start_is_not_walking_time(self):
        """The start's own wait can last straggle_max_s: it does not count for start_s."""
        wd, w = thunder_axe(start_s=10.0)
        wd.run(w, 25)                                     # 25 s, nearly all of them waiting for Owenheal
        self.assertEqual(w.wait[0], "start")
        self.assertFalse([e for e in wd.events if e["event"] == "start_end"])
        self.assertLess(w.w["start_used_s"], 5.0)
        wd.m["Owenheal"]["stuck"] = False
        wd.run(w, 6)
        self.assertLessEqual(d3(steps(wd)[1]["at"], steps(wd)[1]["to"]), config.DEFAULTS["start_step_yd"] + 0.1,
                             "still the start: a short step")

    def test_a_fight_starts_the_wait_again(self):
        """As the straggler's far_since (review item 7): a fight while it waits at the start does not count."""
        wd, w = thunder_axe(straggle_max_s=20.0, near_fight_yd=0.0)
        wd.run(w, 15)
        self.assertEqual(w.wait[0], "start")
        wd.m["Owenlight"]["attacked"], wd.travel = True, "fight"
        wd.step(w, 30)
        wd.m["Owenlight"]["attacked"], wd.travel = False, "idle"
        wd.step(w, 8)                                     # calm, rest: nobody low; the wait at the start again
        self.assertEqual(w.phase, "moving", w.why)
        self.assertEqual(w.wait[0], "start")
        wd.run(w, 25)
        self.assertEqual(w.phase, "stopped")

    def test_a_water_wait_starts_the_wait_again(self):
        """As far_since (W5 item 5): nobody short of air any more, the wait at the start counts from then."""
        wd, w = thunder_axe(straggle_max_s=20.0)
        wd.run(w, 15)
        self.assertEqual(w.wait[0], "start")
        drowning(wd, "Owenfrost")
        wd.run(w, 15)
        self.assertEqual(w.wait[0], "water")
        wd.m["Owenfrost"]["swimming"], wd.m["Owenfrost"]["breath"] = False, None
        wd.m["Owenfrost"]["stuck"] = False
        wd.run(w, 10)
        self.assertEqual((w.phase, w.wait[0]), ("moving", "start"), w.why)
        wd.run(w, 15)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenheal 掉队", w.why)


@old_step
class OffIsAsBefore(unittest.TestCase):
    """Each 0 turns its part off (Supervisor msg_9399531c52e9 "每个设成 0 就是关掉这部分，回到原来的做法")."""

    def test_no_start_at_all_is_start_off(self):
        a_wd, a = thunder_axe(**START_OFF)
        b_wd, b = thunder_axe(start_yd=0.0, start_s=0.0)
        a_wd.run(a, 50)
        b_wd.run(b, 50)
        self.assertEqual(a_wd.calls, b_wd.calls)
        self.assertEqual([{k: v for k, v in e.items()} for e in a_wd.events],
                         [{k: v for k, v in e.items()} for e in b_wd.events])
        self.assertFalse([e for e in b_wd.events if e["event"] in ("start_end",) or e.get("key") == "start"])
        self.assertEqual(a.why, b.why)

    def test_off_steps_are_step_yd_and_nobody_is_waited_for_short_of_group_yd(self):
        wd, w = thunder_axe(**START_OFF)
        wd.run(w, 4)
        self.assertGreaterEqual(len(steps(wd)), 1)
        self.assertNotEqual((w.wait or ("",))[0], "start")
        wd.run(w, 3)
        self.assertEqual(w.wait[0], "group", "the old straggler wait, beyond group_yd")

    def test_start_step_off_the_wait_stays(self):
        wd, w = thunder_axe(start_step_yd=0.0)
        wd.run(w, 1)
        self.assertLess(d3(steps(wd)[0]["to"], A), 0.2, "a step_yd step")
        wd.run(w, 4)
        self.assertTrue([e for e in wd.events if e["event"] == "wait" and e["key"] == "start"])
        self.assertEqual(len(steps(wd)), 1)

    def test_start_group_off_short_steps_no_wait(self):
        wd, w = thunder_axe(start_group_yd=0.0)
        wd.run(w, 8)
        self.assertGreaterEqual(len(steps(wd)), 2)
        self.assertTrue(all(d3(e["at"], e["to"]) <= 15.1 for e in steps(wd)))
        self.assertFalse([e for e in wd.events if e.get("key") == "start"])

    def test_a_shorter_step_yd_wins(self):
        wd, w = thunder_axe(stuck=(), step_yd=10.0)
        wd.run(w, 1)
        self.assertAlmostEqual(d3(S, steps(wd)[0]["to"]), 10.0, delta=0.1)

    def test_the_numbers(self):
        self.assertEqual({k: config.DEFAULTS[k] for k in ("start_step_yd", "start_group_yd", "start_yd", "start_s")},
                         {"start_step_yd": 15.0, "start_group_yd": 8.0, "start_yd": 60.0, "start_s": 20.0})
        cfg, bad = config.load(path="no such file")
        self.assertEqual(bad, [])
        for k in ("start_step_yd", "start_group_yd", "start_yd", "start_s"):
            self.assertTrue(config._ok(k, 0), k)


class WhoIsWaitedFor(unittest.TestCase):
    def test_the_radius_is_at_least_follow_yd(self):
        """Closer than follow_yd nobody is told to follow: a smaller radius would wait for one who never moves."""
        wd, w = thunder_axe(stuck=(), start_group_yd=3.0)
        wd.m["Owenblade"]["pos"] = [S[0] - 7.0, S[1], S[2]]
        wd.m["Owenblade"]["stuck"] = True
        wd.run(w, 2)
        self.assertNotEqual((w.wait or ("",))[0], "start")
        self.assertEqual(len(steps(wd)), 1)

    def test_one_on_another_map_is_not_waited_for(self):
        for key, value in (("map", 1),):   # flying / aboard outside a fly segment: a pause before any of this
            wd, w = thunder_axe(stuck=())
            wd.m["Owenblade"]["pos"] = [S[0] - 12.0, S[1], S[2]]
            wd.m["Owenblade"][key] = value
            wd.m["Owenblade"]["stuck"] = True
            wd.run(w, 1)
            self.assertEqual(len(steps(wd)), 1, key)
            self.assertNotEqual((w.wait or ("",))[0], "start", key)

    def test_the_first_step_waits_too(self):
        wd, w = thunder_axe(stuck=("Owenblade",))
        wd.m["Owenblade"]["pos"] = [S[0] - 12.0, S[1], S[2]]
        wd.run(w, 3)
        self.assertEqual(steps(wd), [], "12 yd off at the start: not even the first step")
        self.assertEqual(w.wait[0], "start")
        self.assertIn("Owenblade", w.wait[1])
        self.assertTrue(w.w["path"], "the path is planned, its first step waits")

    def test_the_wait_and_the_stop_name_the_farthest(self):
        """review-small2-20261210 item 5 (the reviewer's r8): two companions beyond the radius, 12 and 20 yd (both
        inside group_yd 30): the wait text and the straggler's stop name the farther one, with his distance."""
        wd, w = thunder_axe(stuck=("Owenblade", "Owenlight"), straggle_max_s=10.0)
        wd.m["Owenblade"]["pos"] = [S[0] - 12.0, S[1], S[2]]
        wd.m["Owenlight"]["pos"] = [S[0] - 20.0, S[1], S[2]]
        wd.run(w, 3)
        self.assertEqual(w.wait[0], "start")
        self.assertIn("等 Owenlight 跟上（离主力 20 码", w.wait[1])
        self.assertNotIn("Owenblade", w.wait[1])
        wd.run(w, 20)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("Owenlight 掉队 20 码，等了 10 秒没跟上，停在 [-367.3, 1762.8, 138.4]", w.why)


class TheRestAsBefore(unittest.TestCase):
    """Swimming steps, W5 / W6a under water, the straggler's wait: as before (msg_9399531c52e9 "照旧")."""

    def test_swimming_at_the_start_steps_are_swim_step_yd(self):
        wd = World(LONG)
        for m in wd.m.values():
            m["swimming"] = True
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 1)
        first = steps(wd)[0]
        self.assertAlmostEqual(math.dist(first["at"][:2], first["to"][:2]), config.DEFAULTS["swim_step_yd"], delta=0.2)

    def test_short_of_air_at_the_start_is_the_water_wait(self):
        texts = []
        for over in ({}, START_OFF):
            wd = World(LONG)
            drowning(wd, "Owenheal", pos=(-3.0, 0.0, -2.0))
            w = walker(wd, **over)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            wd.run(w, 3)
            self.assertEqual(w.wait[0], "water", over)
            self.assertEqual(steps(wd), [], over)
            texts.append(w.wait[1])
        self.assertEqual(texts[0], texts[1])

    def test_a_straggler_beyond_group_yd_is_the_old_wait_and_stop(self):
        out = []
        for over in ({}, START_OFF):
            wd = World(LONG)
            wd.m["Owenblade"]["pos"] = [-40.0, 0.0, 0.0]
            wd.m["Owenblade"]["stuck"] = True
            w = walker(wd, **over)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            wd.run(w, 3)
            first_wait = w.wait
            wd.run(w, 60)
            out.append((first_wait, w.phase, w.why))
        self.assertEqual(out[0], out[1])
        self.assertEqual(out[0][0][0], "group")
        self.assertIn("Owenblade 掉队", out[0][2])


class OpenTerrain(unittest.TestCase):
    def test_a_long_walk_takes_only_the_start_longer(self):
        """400 yd on open ground: the slower start costs a few seconds, the rest walks as before."""
        took = {}
        for name, over in (("new", {}), ("old", START_OFF)):
            wd = World([walk_seg(1, (0, 0, 0), (400.0, 0.0, 0.0))])
            w = walker(wd, **over)
            self.assertTrue(w.start("0:400,0,0")["ok"])
            t0 = wd.now
            wd.run(w, 200)
            self.assertEqual(w.phase, "arrived", (name, w.why))
            took[name] = wd.now - t0
        extra = took["new"] - took["old"]
        self.assertGreaterEqual(extra, 0.0, took)
        self.assertLessEqual(extra, 6.0, took)


def by_segment(wd):
    """The walker's events grouped by the segment they came in: {n: [event, ...]}."""
    out, n = {}, None
    for e in wd.events:
        if e["event"] == "segment":
            n = e["n"]
        out.setdefault(n, []).append(e)
    return out


class OnlyAtTheStartOfAMove(unittest.TestCase):
    """D' at the move's first walk and at the walk after a ride has landed (a flight, a ship / zeppelin, a tram /
    elevator link), not at a walk that goes on from a walk (make_plan's second half of a direct walk whose path_plan
    was cut short: the party walks together already). review-small2-20261210, the reviewer's note; the Supervisor to
    be told (the rule is engine.START_AFTER / Walker._start_due, easy to revert)."""

    def test_the_second_half_of_a_split_walk_is_no_start(self):
        mid, end = (200.0, 0.0, 0.0), (400.0, 0.0, 0.0)
        wd = World([walk_seg(1, (0, 0, 0), mid, "直接 path_plan 的终点"), walk_seg(2, mid, end)])
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        seg = by_segment(wd)
        one = [e for e in seg[1] if e["event"] == "step"]
        self.assertLessEqual(d3(one[0]["at"], one[0]["to"]), config.DEFAULTS["start_step_yd"] + 0.1,
                             "the move's first walk: the start")
        self.assertEqual(len([e for e in seg[1] if e["event"] == "start_end"]), 1)
        two = [e for e in seg[2] if e["event"] == "step"]
        self.assertGreater(d3(two[0]["at"], two[0]["to"]), 30.0, "the second half: step_yd from its first step")
        self.assertFalse([e for e in seg[2] if e["event"] == "start_end" or e.get("key") == "start"])

    def test_the_second_half_does_not_wait_for_one_8_to_30_yd_behind(self):
        """The start's wait would hold the second half for a follower 8-30 yd back; the old group_yd 30 wait only
        beyond 30 yd (as on any walk)."""
        mid, end = (200.0, 0.0, 0.0), (400.0, 0.0, 0.0)
        wd = World([walk_seg(1, (0, 0, 0), mid, "直接 path_plan 的终点"), walk_seg(2, mid, end)])
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])

        def lag(x):
            if w.seg_i == 1 and not x.m["Owenblade"]["stuck"]:
                main = x.m["Owentank"]["pos"]
                x.m["Owenblade"]["pos"] = [main[0] - 15.0, main[1], main[2]]
                x.m["Owenblade"]["stuck"] = True
        wd.run(w, 40, each=lag)
        seg = by_segment(wd)
        self.assertTrue(seg.get(2), "the second half began")
        self.assertFalse([e for e in seg[2] if e.get("key") == "start"], "no start wait for Owenblade 15 yd back")
        self.assertTrue([e for e in seg[2] if e["event"] == "step"])

    def test_after_a_flight_the_walk_starts_slow_again(self):
        wd = TE.Flying.flight_world(TE.Flying())
        w = walker(wd)
        w.start("0:5100,100,10")
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        seg = by_segment(wd)
        three = [e for e in seg[3] if e["event"] == "step"]
        self.assertTrue(three)
        self.assertLessEqual(d3(three[0]["at"], three[0]["to"]), config.DEFAULTS["start_step_yd"] + 0.1,
                             "landed: the walk on starts with a short step")
        self.assertEqual(len([e for e in seg[3] if e["event"] == "start_end"]), 1)

    def test_after_a_ship_the_walk_starts_slow_again(self):
        wd, deck, seen, end = TE.Riding.deck_world(TE.Riding(), dock_s=18.0)
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 900, each=deck)
        self.assertEqual(w.phase, "arrived", w.why)
        seg = by_segment(wd)
        three = [e for e in seg[3] if e["event"] == "step"]
        self.assertTrue(three)
        self.assertTrue(all(d3(e["at"], e["to"]) <= config.DEFAULTS["start_step_yd"] + 0.1 for e in three),
                        "50 yd from the pier: start steps all the way")

    def test_which_segments_get_a_start(self):
        """Walker._start_due on its own: the first segment, after fly / boat / link; not after a walk."""
        wd = World(LONG)
        w = walker(wd)
        for kinds, i, want in ((["walk"], 0, True), (["walk", "walk"], 1, False), (["fly", "walk"], 1, True),
                               (["boat", "walk"], 1, True), (["link", "walk"], 1, True),
                               (["walk", "fly", "walk", "walk"], 3, False)):
            w.segments, w.seg_i = [{"kind": k} for k in kinds], i
            self.assertEqual(w._start_due(), want, (kinds, i))


class TheLiftAtTheStart(unittest.TestCase):
    """review-small2-20261210 item 3: the tick the main starts to swim, W6a sends the step it walks (sent on land, under
    the water line) again at the floor (lift). The start's wait for a companion returned before it, so the main walked
    on to the step under the line. Now the lift goes while the start waits: that step again at the floor, no step on."""

    def scene(self, **over):
        wd = TE.World(LONG)
        w = walker(wd, **over)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        main = wd.m["Owentank"]["pos"]
        for m in wd.m.values():
            m["swimming"] = True                       # in water now; Owenheal breathes 3 yd above the path (z 0)
        wd.m["Owenheal"]["pos"][2] = 3.0
        wd.m["Owenblade"]["pos"] = [main[0] - 10.0, main[1], main[2]]
        wd.m["Owenblade"]["stuck"] = True              # 10 yd behind the main: the start waits for him
        before = steps(wd)[-1]
        wd.advance()
        w.tick()
        return wd, w, before

    def test_the_lift_goes_while_the_start_waits(self):
        wd, w, before = self.scene()
        self.assertEqual(w.wait[0], "start")
        self.assertIn("Owenblade", w.wait[1])
        floor = w.w["swim_floor"]
        self.assertIsNotNone(floor)
        self.assertLess(before["to"][2], floor, "the step walked lies under the floor")
        lift = [e for e in steps(wd) if e.get("lift")]
        self.assertEqual(len(lift), 1)
        self.assertEqual((lift[0]["t"], lift[0]["again"]), (wd.now, True))
        self.assertEqual(lift[0]["to"][:2], before["to"][:2], "the step it walked, not one farther")
        self.assertAlmostEqual(lift[0]["to"][2], floor, delta=0.06)
        mv = wd.last_move("Owentank")
        self.assertAlmostEqual(mv[2], floor, delta=0.06)
        self.assertNotIn("swim_start", w.w)
        wd.advance()
        w.tick()
        self.assertEqual(len([e for e in steps(wd) if e.get("lift")]), 1, "once")
        self.assertEqual(steps(wd)[-1]["t"], lift[0]["t"], "still no step on while it waits")

    def test_the_lift_waits_for_the_backoff_at_the_start_too(self):
        """Held for the collector's backoff (_held): not this tick; swim_start stays for the next one."""
        wd = TE.World(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        main = wd.m["Owentank"]["pos"]
        for m in wd.m.values():
            m["swimming"] = True
        wd.m["Owenheal"]["pos"][2] = 3.0
        wd.m["Owenblade"]["pos"] = [main[0] - 10.0, main[1], main[2]]
        wd.m["Owenblade"]["stuck"] = True
        wd.advance()
        with mock.patch.object(TE.Walker, "_held", lambda self_, n: True):
            w.tick()
        self.assertFalse([e for e in steps(wd) if e.get("lift")])
        self.assertTrue(w.w.get("swim_start"))
        wd.advance()
        w.tick()
        self.assertEqual(len([e for e in steps(wd) if e.get("lift")]), 1)


class UnderTheDefaults(unittest.TestCase):
    """review-small2-20261210 item 4: the scenes test_engine.py runs with D' off (START_OFF: their old step geometry and
    timing), again under the default settings (D' on), for W5, W6a, the loot after a fight and the ship. Each asserts
    what the scene is about, not the start's step lengths."""

    def test_w5_a_draining_bar_waits_before_the_start_a_recovering_one_does_not(self):
        """test_engine Water.test_a_recovering_bar_is_no_reason_...: W5 comes before the start's wait and before the
        first plan; a recovering bar is no reason (the walk sets off, its start may wait for a follower)."""
        for name, pos, state, water in (("Owenheal", TE.SPOT, "recovering", False),
                                        ("Owenheal", (-781.0, -282.0, 17.0), "draining", True),
                                        ("Owentank", TE.HB_START, "draining", True),
                                        ("Owenlight", TE.SPOT, "draining", True)):
            wd = TE.World(TE.HB, start=TE.HB_START)
            drowning(wd, name, pos=pos, state=state)
            w = walker(wd)
            self.assertTrue(w.start("0:-780,-340,19.5")["ok"])
            wd.run(w, 3)
            self.assertEqual((w.wait or (None,))[0] == "water", water, (name, pos, state, w.wait))
            if water:
                self.assertFalse(wd.sent("path_plan"), (name, state))
                self.assertEqual(steps(wd), [], (name, state))

    def test_w5_an_old_status_says_nothing_about_the_air(self):
        """test_engine Water.test_an_old_status_says_nothing_about_the_air."""
        for status_age, view_age, water in ((0.2, 0.0, True), (10.5, 0.0, False), (6.0, 4.5, False),
                                            (None, 0.0, False)):
            wd = TE.World(TE.HB, start=TE.HB_START)
            drowning(wd, "Owenheal", pos=TE.SPOT)
            wd.m["Owenheal"]["status_age_s"] = status_age
            wd.age = view_age
            w = walker(wd)
            self.assertTrue(w.start("0:-780,-340,19.5")["ok"])
            wd.run(w, 3)
            self.assertEqual((w.wait or (None,))[0] == "water", water, (status_age, view_age, w.wait))

    def test_w5_duskwood_the_main_goes_back_to_where_it_last_breathed(self):
        """test_engine WaterDuskwood (W6a taken out, W5's own way up), D' on: the walk takes the main under (later
        than with 40 yd steps), it goes back to its last point with air, no step while short of air, on again."""
        with mock.patch.object(TE.Walker, "_swim_floor", TE.no_floor):
            wd = TE.World(TE.DK, start=TE.DK_RIVER[0])
            wd.path_plan = TE.river_plan
            w = walker(wd)
            self.assertTrue(w.start("0:-11186,287,30.6")["ok"])
            first = None
            for _ in range(11):
                w.tick()
                TE.river(wd)
                if first is None and w.wait and w.wait[0] == "water":
                    first = wd.now
                    self.assertIn("Owentank 在水下（主力自己", w.wait[1])
                    self.assertIn("主力回到最后能呼吸的点", w.wait[1])
                wd.advance()
        self.assertIsNotNone(first, "the walk took them under")
        halt = next(e for e in wd.events if e["event"] == "halt" and e["t"] >= first)
        self.assertTrue(halt["air"])
        self.assertGreaterEqual(halt["at"][2], TE.DK_SURFACE_Z - 1.0)
        self.assertEqual([e for e in steps(wd) if first <= e["t"] < wd.now - 2], [], "no step while short of air")
        resume = [e for e in wd.events if e["event"] == "resume" and e.get("key") == "water"]
        self.assertTrue(resume)
        self.assertLessEqual(resume[0]["after_s"], 5.0)

    def check_bank(self, site, line_z):
        """test_engine WaterBankEntry: the river crossed at the surface, nobody under water more than 2 s, no guard
        surfacing; D' on, the first step (15 yd) stays on the bank."""
        wd = TE.BankWorld(site)
        w = walker(wd)
        wd.cross(w)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertGreater(steps(wd)[0]["to"][2], line_z, "the start's 15 yd step stays on the bank")
        sets = [e for e in wd.events if e["event"] == "swim_surface" and e["state"] == "set"]
        self.assertEqual((sets[0]["how"], sets[0]["src"]), ("entry", "dry"), sets[0])
        self.assertGreaterEqual(sets[0]["floor_z"], line_z + 0.5)
        self.assertLessEqual(max(wd.under.values()), 2, wd.under)
        self.assertEqual(wd.surfacings, 0)
        swim = [e for e in steps(wd) if e["t"] >= sets[0]["t"] and wd.wet(e["to"])]
        self.assertTrue(swim)
        self.assertGreaterEqual(min(e["to"][2] for e in swim), line_z + 0.5, "no step under the breath line")
        return wd

    def test_w6a_bank_entry_1280(self):
        """Its step from the bank goes again at the floor (lift) while the start waits for a follower: a090135 skipped
        it there (review-small2-20261210 item 3)."""
        wd = self.check_bank(1280, 19.3)
        lift = [e for e in steps(wd) if e.get("lift")]
        self.assertEqual(len(lift), 1, "its step from the bank, again at the floor")

    def test_w6a_bank_entry_1331(self):
        self.check_bank(1331, 17.9)

    def test_loot_the_rest_comes_first_then_the_loot(self):
        """test_engine Loot.test_the_rest_comes_first_then_the_loot (D' on adds the start's own resume before the
        fight: only the events after the rest count)."""
        L = TE.Loot()
        wd, w = TE.started(LONG, 0)
        L.fight(wd, w, [(0, 12, "Owenheal")])
        wd.m["Owenlight"]["hp_pct"] = 50
        wd.step(w, 8)
        self.assertEqual(w.wait[0], "rest")
        self.assertEqual(wd.loots, [])
        wd.m["Owenlight"]["hp_pct"] = 90
        t_ok = wd.now
        wd.run(w, 40)
        self.assertEqual([m for _t, m, _c in wd.loots], ["Owenheal"])
        self.assertGreaterEqual(wd.loots[0][0], t_ok)
        order = [e["event"] for e in wd.events if e["event"] in ("loot", "resume") and e["t"] >= t_ok]
        self.assertEqual(order[:2], ["loot", "resume"], "loot, then the resume event and the walk")
        self.assertEqual(w.phase, "moving", w.why)

    def test_ship_under_the_backoff(self):
        """test_engine Backoff.test_on_deck_too_early_under_the_backoff's world (Menethil -> Auberdine), D' on: all
        five on one ship, off at the far pier, the walk after it (the start again after the ride) to the end, the
        calls spaced by the pace."""
        wd, deck, seen, end = TE.Riding.deck_world(TE.Riding(), dock_s=18.0)
        st = TE.backing_off(wd, period=0, now=True)
        w = walker(wd)
        w.start("0:650,0,0")
        wd.run(w, 900, each=deck)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertEqual(seen["split"], [])
        boards = [e for e in wd.events if e["event"] == "board"]
        self.assertEqual(boards[-1]["members"], sorted(TE.NAMES))
        self.assertLess(d3(wd.m["Owentank"]["pos"], end), 10.0)
        self.assertFalse(any(m["aboard"] for m in wd.m.values()))
        segs = [e["n"] for e in wd.events if e["event"] == "segment"]
        self.assertEqual(segs, [1, 2, 3])
        self.assertEqual((TE.short_gaps(wd, st=st), st["blocked"]), ([], []))


if __name__ == "__main__":
    unittest.main()


class StepWorld(World):
    """2026-12-12 14:28 Menethil: Owenheal 11 yd off on a step, her guard's follow answers OK but she does not move;
    a move_to walks her over (path_plan complete). Here: `on_step` moves only while it has a move_to goal."""

    on_step = ()

    def advance(self, *a, **k):
        for n in self.on_step:
            self.m[n]["stuck"] = not self.m[n]["goal"]
        return super().advance(*a, **k)


class GuardWalkWorld(StepWorld):
    """... and her guard's follow_stalled (decide/trees/shared.py): a follow that has not moved her for 3 s and the
    main more than 8 yd off -> a walk (here: a move_to goal) to where the main stands."""

    def advance(self, *a, **k):
        main = self.m["Owentank"]["pos"]
        for n in self.on_step:
            m = self.m[n]
            st = m.setdefault("still", [list(m["pos"]), self.now])
            if d3(m["pos"], st[0]) > 1.0:
                m["still"] = [list(m["pos"]), self.now]
            elif not m["goal"] and self.now - st[1] >= 3.0 and d3(m["pos"], main) > 8.0:
                m["goal"], m["still"] = list(main), [list(m["pos"]), self.now]
        return super().advance(*a, **k)


class NudgeTheStill(unittest.TestCase):
    def start(self, world=StepWorld, **over):
        wd = world(LONG)
        wd.on_step = ("Owenheal",)
        wd.m["Owenheal"]["pos"] = [-11.0, 0.0, 0.0]          # 11 yd behind the main at the start
        # no guard here: after the start nothing but the long move walks her (gather); the healer is a follow_skip
        # member, gathered only beyond gather_guarded_yd (wow commander 2026-12-13 msg_919519359d8a), here from
        # group_yd on as before (GuardWalkWorld: the default, her guard walks her)
        w = walker(wd, **(over if world is not StepWorld else dict({"gather_guarded_yd": 30.0}, **over)))
        self.assertTrue(w.start("0:400,0,0")["ok"])
        return wd, w

    def test_with_her_guard_s_walk_the_default_needs_no_gather(self):
        """gather_guarded_yd 60 (the default) and her guard walking her when the follow stalls: the move arrives,
        the nudge at the start as before, no gather move_to to her."""
        wd, w = self.start(GuardWalkWorld)
        wd.run(w, 8)
        self.assertEqual([e["member"] for e in wd.events if e["event"] == "nudge"][:1], ["Owenheal"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertFalse([e for e in wd.events if e["event"] == "gather"])

    def test_one_who_does_not_move_is_walked_over_and_the_move_goes_on(self):
        wd, w = self.start()
        wd.run(w, 2)
        self.assertEqual(w.wait[0], "start")
        self.assertFalse([e for e in wd.events if e["event"] == "nudge"], "not before 3 s still")
        wd.run(w, 6)
        nudges = [e for e in wd.events if e["event"] == "nudge"]
        self.assertEqual([e["member"] for e in nudges][:1], ["Owenheal"])
        self.assertTrue(wd.sent("move_to", "Owenheal"))
        self.assertFalse(any(e["member"] == "Owentank" for e in nudges), "never the main")
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_one_who_walks_gets_nothing(self):
        wd = World(LONG)
        wd.m["Owenheal"]["pos"] = [-11.0, 0.0, 0.0]          # her guard's follow walks her in
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 10)
        self.assertFalse([e for e in wd.events if e["event"] == "nudge"])
