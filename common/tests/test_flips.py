"""Stage 3b: a member's own map flipping back and forth (common/flips.py; Supervisor msg_1a21e54db47f D): one
{"map_flip": member, ...} line an episode with "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）", nothing else changes.
A flip needs the other map held at most STAY_MAX_S 5 s (Supervisor msg_69aed679c9ad a, review-small1-20261210 issue
2): a real exit and re-entry within 60 s is none.
Repro: logs/decide_Owenfrost.jsonl 2026-12-09 16:28-16:32 UTC, its own reading at map 90 (-329.1, -3.2, -152.9)
with one-round flips to map 0 (-5162.57, 927.841, 257.177), where the four others stood.
Run from the project root: python -m unittest discover -s common/tests -t ."""
import unittest
from unittest import mock

from common import flips, pipeline
from common.tests.test_common import NAMES, cfg, member, record
from common.tests.test_stage_errors import Module, strip

INSIDE, EXIT = (-329.1, -3.2, -152.9), (-5162.57, 927.841, 257.177)


def ind(**maps):
    """Stage 1's indicators with these members' maps (None: no map read)."""
    return {"members": {n: {"map": m, "pos": [1.0, 2.0, 3.0]} for n, m in maps.items()}}


def feed(f, seq, name="Owenfrost"):
    """seq: [(ts, map)] -> every line the rounds gave, with its round's ts."""
    out = []
    for ts, mp in seq:
        out += [(ts, x) for x in f.step(ind(**{name: mp}), ts)]
    return out


class Rule(unittest.TestCase):
    def test_there_and_back_is_one_line(self):
        got = feed(flips.MapFlips(), [(0, 90), (1, 90), (2, 0), (3, 90), (4, 0), (5, 90)])
        self.assertEqual(len(got), 1)
        ts, line = got[0]
        self.assertEqual(ts, 3, "the second change, back to map 90")
        self.assertEqual(line, {"map_flip": "Owenfrost", "text": "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）", "maps": [90, 0],
                                "changes": 2, "within_s": 1.0, "window_s": 60.0, "map": 90, "pos": [1.0, 2.0, 3.0]})

    def test_one_change_or_a_chain_is_no_flip(self):
        self.assertEqual(feed(flips.MapFlips(), [(0, 0), (10, 90), (20, 90)]), [], "into an instance")
        self.assertEqual(feed(flips.MapFlips(), [(0, 90), (10, 0), (20, 1)]), [], "out, then a hearthstone")

    def test_a_chain_back_to_the_first_map_is_one(self):
        """The stay is the time away from the map it comes back to: B and C together."""
        got = feed(flips.MapFlips(), [(0, 90), (10, 0), (12, 1), (15, 90)])
        self.assertEqual([(ts, x["maps"], x["changes"]) for ts, x in got], [(15, [90, 0, 1], 3)])
        self.assertEqual(feed(flips.MapFlips(), [(0, 90), (10, 0), (13, 1), (16, 90)]), [], "6 s away from 90")

    def test_back_to_any_map_left_in_the_window(self):
        """review-small1-20261210 low 3 (r6): a real change first (into the instance), then B -> C -> B is a flip
        too, at once: not only a return to the first map of the window."""
        got = feed(flips.MapFlips(), [(0, 0), (10, 90), (20, 90), (21, 1), (22, 90)])
        self.assertEqual([(ts, x["maps"], x["changes"], x["within_s"]) for ts, x in got], [(22, [0, 90, 1], 3, 12.0)])

    def test_a_quick_step_into_an_instance_and_out_alerts_with_the_hint(self):
        """review-small1-followup-20261210 issue 1: a portal shows no loading screen, so in at 10 s and out at 13 s is
        a flip by the rule; accepted, the text says so (Supervisor msg_41b8035e4b9a b: "刚进出副本可忽略")."""
        got = feed(flips.MapFlips(), [(0, 1), (10, 90), (13, 1)])
        self.assertEqual([(ts, x["maps"]) for ts, x in got], [(13, [1, 90])])
        self.assertTrue(got[0][1]["text"].endswith("（刚进出副本可忽略）"))
        self.assertEqual(flips.TEXT, "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）")

    def test_the_60_s_window_on_both_sides(self):
        """The episode lasts while its last change is at most WINDOW_S old (the stay is STAY_MAX_S at most anyway)."""
        f = flips.MapFlips()
        self.assertEqual([ts for ts, _ in feed(f, [(0, 90), (1, 0), (2, 90), (62, 90)])], [2])
        self.assertIn("Owenfrost", f.on, "60 s after the last change: still on")
        self.assertEqual(feed(f, [(62.5, 90)]), [])
        self.assertNotIn("Owenfrost", f.on, "60.5 s: over")

    def test_the_other_map_held_at_most_5_s(self):
        """Supervisor msg_69aed679c9ad a) (review-small1-20261210 issue 2): from the change that left map 90 to the
        change back to it, at most STAY_MAX_S."""
        got = feed(flips.MapFlips(), [(0, 90), (10, 0), (15, 90)])
        self.assertEqual([(ts, x["changes"], x["within_s"]) for ts, x in got], [(15, 2, 5.0)], "5 s on map 0")
        self.assertEqual(feed(flips.MapFlips(), [(0, 90), (10, 0), (15.5, 90)]), [], "5.5 s on map 0")

    def test_out_of_the_instance_and_back_in_30_s_later_is_no_flip(self):
        """The Supervisor's case: within 60 s out of the instance and in again, 30 s outside (a reset, a wrong
        portal): no line (the five in module 2: InModule2)."""
        f = flips.MapFlips()
        self.assertEqual(feed(f, [(t, 0 if 10 <= t < 40 else 90) for t in range(70)]), [])
        self.assertEqual(len(f.changes["Owenfrost"]), 2, "both changes within the 60 s")

    def test_the_last_time_it_left_counts(self):
        """Out and in 30 s later (no flip), then a quick flip in the same window: the quick one counts, from the
        second time it left map 90."""
        got = feed(flips.MapFlips(), [(0, 90), (10, 0), (40, 90), (50, 0), (52, 90)])
        self.assertEqual([(ts, x["changes"], x["within_s"]) for ts, x in got], [(52, 4, 42.0)])

    def test_one_line_an_episode_a_new_one_after_60_quiet_seconds(self):
        f = flips.MapFlips()
        seq = [(0, 90), (1, 0), (2, 90)] + [(t, 0 if t % 20 == 0 else 90) for t in range(3, 120)]
        got = feed(f, seq)
        self.assertEqual([ts for ts, _ in got], [2], "flipping on and on: one line")
        quiet = [(t, 90) for t in range(120, 182)]                 # the last change at 101: over at 162
        self.assertEqual(feed(f, quiet), [])
        self.assertNotIn("Owenfrost", f.on)
        got = feed(f, [(182, 0), (183, 90)])
        self.assertEqual([ts for ts, _ in got], [183], "a new episode")

    def test_the_episode_lasts_while_changes_come_within_60_s(self):
        f = flips.MapFlips()
        got = feed(f, [(0, 90), (1, 0), (2, 90), (61, 0), (62, 90)])
        self.assertEqual([ts for ts, _ in got], [2], "the change at 61 keeps the episode on")

    def test_rounds_without_a_map_change_nothing(self):
        got = feed(flips.MapFlips(), [(0, 90), (1, None), (2, 90), (3, None), (4, 90)])
        self.assertEqual(got, [])
        got = feed(flips.MapFlips(), [(0, 90), (1, None), (2, 0), (3, None), (4, 90)])
        self.assertEqual([ts for ts, _ in got], [4], "the readings around a gap still count")

    def test_each_member_on_its_own(self):
        f = flips.MapFlips()
        lines = []
        for ts, (a, b) in enumerate([(90, 0), (0, 0), (90, 0), (0, 90), (0, 90)]):
            lines += f.step(ind(Owenfrost=a, Owenheal=b), ts)
        self.assertEqual([x["map_flip"] for x in lines], ["Owenfrost"], "Owenheal changed once so far")
        lines = f.step(ind(Owenfrost=0, Owenheal=0), 5)
        self.assertEqual([x["map_flip"] for x in lines], ["Owenheal"], "and back: its own episode")

    def test_limits(self):
        self.assertEqual((flips.WINDOW_S, flips.CHANGES, flips.STAY_MAX_S, flips.TEXT),
                         (60.0, 2, 5.0, "位置在两地来回跳，像传送没走完，建议炉石（刚进出副本可忽略）"))


def flip_record(seq, ts, inside):
    """Owenfrost's own reading inside (map 90) or at the exit with the others (map 0)."""
    others = {n: member(n, pos=EXIT, map_=0) for n in NAMES if n != "Owenfrost"}
    me = member("Owenfrost", pos=INSIDE if inside else EXIT, map_=90 if inside else 0)
    return record(seq, ts, poll_s=1, Owenfrost=me, **others)


# the live rounds (1 s): at the exit, then inside from 16:28:05 (t 1) with one-round flips to the exit at 16:29:48
# (t 104), 16:30:11 (t 127), 16:30:31 (t 147), two rounds at 16:31:52 (t 228, 229)
LIVE = [False] + [t not in (104, 127, 147, 228, 229) for t in range(1, 240)]


class InModule2(unittest.TestCase):
    def test_the_live_pattern_gives_one_line_an_episode(self):
        p = pipeline.Pipeline(cfg())
        got = []
        for t, inside in enumerate(LIVE):
            got += [(t, x["map_flip"], x["maps"]) for x in p.process(flip_record(t + 1, 1000.0 + t, inside),
                                                                     1000.0 + t)["flip_lines"]]
        self.assertEqual(got, [(105, "Owenfrost", [90, 0]), (230, "Owenfrost", [90, 0])],
                         "16:29:49, and 16:31:53 after more than 60 s without a change")

    def test_the_five_out_and_in_again_30_s_later_give_no_line(self):
        """Supervisor msg_69aed679c9ad (review-small1-20261210 issue 2): the five inside (map 90), out at the exit
        (map 0) for 30 s, in again: no map_flip line; 5 s outside: one line each."""
        for out_s, want in ((30, []), (5, sorted(NAMES))):
            p = pipeline.Pipeline(cfg())
            got = []
            for t in range(100):
                inside = not 10 <= t < 10 + out_s
                members = {n: member(n, pos=INSIDE if inside else EXIT, map_=90 if inside else 0) for n in NAMES}
                got += [x["map_flip"] for x in p.process(record(t + 1, 1000.0 + t, poll_s=1, **members),
                                                         1000.0 + t)["flip_lines"]]
            self.assertEqual(sorted(got), want, out_s)

    def test_the_guard_files_are_the_same_with_or_without_it(self):
        """It does not stop anything: what the five guards get is what they got before."""
        a, b = pipeline.Pipeline(cfg()), pipeline.Pipeline(cfg())
        lines = 0
        with mock.patch.object(b, "flips", mock.Mock(step=lambda *_a: [])):
            for t, inside in enumerate(LIVE[100:110]):
                rec = flip_record(t + 1, 1000.0 + t, inside)
                ra, rb = a.process(rec, 1000.0 + t), b.process(rec, 1000.0 + t)
                lines += len(ra["flip_lines"])
                self.assertEqual(ra["outputs"], rb["outputs"], t)
        self.assertEqual(lines, 1)

    def test_the_line_reaches_common_jsonl(self):
        m = Module()
        for t, inside in enumerate([False, True, False, True]):
            m.run(flip_record(t + 1, 1000.0 + t, inside))
        self.assertEqual([(x["map_flip"], x["text"], x["maps"], x["changes"]) for x in m.log("map_flip")],
                         [("Owenfrost", flips.TEXT, [0, 90], 2)])

    def test_a_failing_step_is_switched_off_for_its_round(self):
        a, b = Module(), Module()
        a.run(flip_record(1, 1000.0, False)), b.run(flip_record(1, 1000.0, False))
        rec = flip_record(2, 1001.0, True)
        twin = b.run(rec)
        with mock.patch.object(flips.MapFlips, "step", side_effect=TypeError("boom")):
            files = a.run(rec)
        for n, g in files.items():
            self.assertIsNotNone(g, n)
        self.assertEqual(strip(files, "seq", "time", "ts"), strip(twin, "seq", "time", "ts"))
        self.assertEqual([(x["stage_error"], x["error"]) for x in a.log("stage_error")], [("map_flip", "TypeError: boom")])
        self.assertIsNot(a.c.pipe.flips, b.c.pipe.flips)
        self.assertEqual(a.c.pipe.flips.last, {}, "it starts over: a new MapFlips")
        a.run(flip_record(3, 1002.0, False))
        self.assertEqual([x["stage_ok"] for x in a.log("stage_ok")], ["map_flip"])


if __name__ == "__main__":
    unittest.main()
