"""G2 (Supervisor msg_b282b61c5973; the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的时候，不能向下一个目标
移动，要把变羊后的怪物也击杀"): while the live guards' marks show a sheep the long move neither starts walking nor takes its
next step (pause "sheep"), and goes on once none is left. longmove/sheep.py SheepWatch, live.Live.sheep (temporary
folders, never data/marks), the walker against the test_engine World. Run: python -m unittest discover -s
longmove/tests -t ."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decide import marks
from longmove import config
from longmove import live as live_mod
from longmove.sheep import READ_TRIES, SheepWatch
from longmove.tests.test_engine import LONG, World, walker


class SheepWorld(World):
    """The World with the guards' sheep marks as deps.sheep gives them: sheep_marks {mob id: until} (an Exception:
    the read raises it), sheep_problems {file: why} (files read_all could not use)."""

    def __init__(self, segments, **kw):
        super().__init__(segments, **kw)
        self.sheep_marks, self.sheep_problems, self.sheep_reads = {}, {}, 0

    def sheep(self):
        self.sheep_reads += 1
        if isinstance(self.sheep_marks, Exception):
            raise self.sheep_marks
        return {"sheep": dict(self.sheep_marks), "problems": dict(self.sheep_problems)}


def events(wd, kind):
    return [e for e in wd.events if e["event"] == kind]


def busy_file(name):
    """While it lasts the marks file `name` is being replaced: every read of it raises PermissionError (decide/marks.py
    _read tries 3 times, then gives up on it: busy)."""
    real = Path.read_text

    def read_text(p, *a, **k):
        if p.name == name:
            raise PermissionError(13, "being replaced")
        return real(p, *a, **k)
    return mock.patch.object(Path, "read_text", read_text)


class Watch(unittest.TestCase):
    """SheepWatch: the policy alone."""

    def test_a_good_read_its_live_sheep_only(self):
        sw = SheepWatch()
        got = sw.check(100.0, lambda: {"sheep": {"B": 130.0, "C": 99.0, "D": 100.0}, "problems": {}})
        self.assertEqual((got["sheep"], got["unknown"], got["error"], got["fails"]), ({"B": 130.0}, False, None, 0),
                         "a mark at or before now is over")

    def test_once_per_now(self):
        n = []
        sw = SheepWatch()
        read = lambda: n.append(1) or {"sheep": {}, "problems": {}}
        sw.check(100.0, read)
        sw.check(100.0, read)
        sw.check(101.0, read)
        self.assertEqual(len(n), 2)

    def test_failed_reads_wait_read_tries_then_give_up_once(self):
        sw = SheepWatch()

        def bad():
            raise OSError("disk")
        got = [sw.check(100.0 + i, bad) for i in range(READ_TRIES + 3)]
        self.assertEqual([g["unknown"] for g in got], [True] * READ_TRIES + [False] * 3)
        self.assertEqual([g["gave_up"] for g in got], [False] * READ_TRIES + [True, False, False])
        self.assertEqual(got[0]["error"], "OSError: disk")
        self.assertEqual(READ_TRIES, 3)
        got = sw.check(200.0, lambda: {"sheep": {}, "problems": {}})
        self.assertEqual((got["fails"], got["unknown"]), (0, False), "a good read ends the streak")

    def test_a_failed_read_keeps_the_last_good_sheep_until_they_end(self):
        sw = SheepWatch()
        sw.check(100.0, lambda: {"sheep": {"B": 110.0}, "problems": {}})
        bad = lambda: {"sheep": {"C": 120.0}, "problems": {"Owenheal.json": "ValueError: not JSON"}}
        got = sw.check(101.0, bad)
        self.assertEqual((got["sheep"], got["unknown"], got["fails"]), ({"B": 110.0, "C": 120.0}, False, 1),
                         "what the good files show, and the last good read's B")
        self.assertIn("Owenheal.json", got["error"])
        got = sw.check(111.0, bad)
        self.assertEqual(got["sheep"], {"C": 120.0}, "B ran out by itself")
        for t in (121.0, 122.0, 123.0):
            got = sw.check(t, bad)
        self.assertEqual((got["sheep"], got["unknown"]), ({}, False), "past READ_TRIES: as if none were left")


class LiveSheep(unittest.TestCase):
    """live.Live.sheep: data/marks/<member>.json by decide/marks.py read_all, the live folder only (a temporary one)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.dir = self.root / "data" / "marks"
        self.live = SimpleNamespace(marks_dir=self.dir, clock=lambda: 2000.0)

    def test_live_folder_only_expired_dropped_woken_left_out(self):
        self.assertEqual(live_mod.Live.sheep(self.live), {"sheep": {}, "problems": {}}, "no folder: no sheep")
        marks.write("Owenfrost", {"sheep": {"B": 2030.0}}, 1990.0, self.root / "data" / "marks-dry")
        self.assertEqual(live_mod.Live.sheep(self.live)["sheep"], {}, "a dry-run mage's sheep never holds a move")
        marks.write("Owenfrost", {"sheep": {"B": 2030.0, "C": 2001.0, "D": 1999.0}}, 1990.0, self.dir)
        self.assertEqual(live_mod.Live.sheep(self.live)["sheep"], {"B": 2030.0, "C": 2001.0}, "D ran out")
        marks.write("Owentank", {"woken": {"B": 2004.0}, "focus": {"B": 2004.0}}, 1999.0, self.dir)
        self.assertEqual(live_mod.Live.sheep(self.live)["sheep"], {"C": 2001.0}, "the tank opened on B: awake")

    def test_a_bad_file_is_a_problem(self):
        marks.write("Owenfrost", {"sheep": {"B": 2030.0}}, 1990.0, self.dir)
        (self.dir / "Owenheal.json").write_text("{not json", encoding="utf-8")
        got = live_mod.Live.sheep(self.live)
        self.assertEqual(got["sheep"], {"B": 2030.0})
        self.assertEqual(list(got["problems"]), [str(self.dir / "Owenheal.json")])

    def test_a_busy_file_is_a_problem(self):
        """review-sheep-only-20261211 low 2: a file being replaced on each of read_all's tries is no good read without
        its sheep: Live.sheep lists it in problems (busy), so SheepWatch counts a failed read."""
        marks.write("Owenfrost", {"sheep": {"B": 2030.0}}, 1990.0, self.dir)
        marks.write("Owenheal", {"sheep": {"C": 2020.0}}, 1990.0, self.dir)
        with busy_file("Owenfrost.json"):
            got = live_mod.Live.sheep(self.live)
        self.assertEqual(got, {"sheep": {"C": 2020.0}, "problems": {
            str(self.dir / "Owenfrost.json"): "busy: still being replaced after 3 reads (PermissionError)"}})
        got = SheepWatch().check(2000.0, lambda: got)
        self.assertEqual((got["sheep"], got["fails"]), ({"C": 2020.0}, 1), "a failed read")

    def test_the_real_live_reads_data_marks(self):
        lv = live_mod.Live(dict(config.DEFAULTS))
        self.assertEqual(lv.marks_dir, live_mod.ROOT / "data" / "marks", "the live folder, not data/marks-dry")


class Walk(unittest.TestCase):
    """The walker: pause "sheep" (a fight pause), nothing sent meanwhile, the rest after it as after a fight."""

    def test_no_start_while_a_sheep_is_live_then_it_walks(self):
        wd = SheepWorld(LONG)
        wd.sheep_marks = {"B": wd.now + 60}
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"], "the start is taken: it waits")
        wd.run(w, 8)
        self.assertEqual((wd.sent("move_to"), wd.sent("follow"), wd.sent("path_plan")), ([], [], []),
                         "no step, no follow, no plan while the sheep is live")
        st = w.state()
        self.assertEqual(st["wait_key"], "sheep")
        self.assertEqual(st["wait"], "还有 1 只被变羊的怪没杀（变羊最多还剩 53 秒）：等它被杀了再走")
        self.assertEqual([e["key"] for e in events(wd, "pause")], ["sheep"], "one pause line")
        wd.sheep_marks = {}                             # it died / the tank opened on it (woken): none left
        t = wd.now
        wd.run(w, 3)
        self.assertEqual(wd.sent("move_to", "Owentank", since=t), [], "calm_s first, as after a fight")
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertTrue(events(wd, "calm"))

    def test_mid_walk_a_sheep_holds_the_next_step_until_it_ends(self):
        wd = SheepWorld(LONG)
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 10)
        self.assertTrue(wd.sent("move_to", "Owentank"))
        wd.sheep_marks = {"B": wd.now + 20}             # it runs out by itself 20 s on
        t = wd.now
        wd.run(w, 19)
        self.assertEqual(wd.sent("move_to", "Owentank", since=t), [], "no next step while it lasts")
        self.assertEqual(w.state()["wait_key"], "sheep")
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)
        self.assertGreater(min(c[0] for c in wd.sent("move_to", "Owentank", since=t)), t + 20, "after its end")
        done = events(wd, "segment_done")[0]
        self.assertGreaterEqual(done["paused_s"], 20, "a fight pause: its time is the walk's fight time")

    def test_a_fight_with_a_sheep_is_a_fight_pause_then_the_sheep_pause(self):
        """The fight reasons first (its halt, its wake-up): the sheep pause only once the fight is over."""
        wd = SheepWorld(LONG)
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 10)
        wd.m["Owenheal"]["attacked"], wd.travel = True, "released"
        wd.sheep_marks = {"B": wd.now + 60}
        wd.step(w, 3)
        self.assertEqual([e["key"] for e in events(wd, "pause")], ["fight"])
        wd.m["Owenheal"]["attacked"], wd.travel = False, "idle"
        t = wd.now
        wd.step(w, 5)
        self.assertEqual([e["key"] for e in events(wd, "pause")], ["fight", "sheep"], "the fight over, a sheep left")
        self.assertEqual(wd.sent("move_to", "Owentank", since=t + 1), [], "no step, no halt")
        wd.sheep_marks = {}
        wd.run(w, 200)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_no_swim_text_in_the_sheep_pause(self):
        """review-sheep-only-20261211 nit 3: the main swimming under a known floor, then a sheep pause: the walk does
        not run, so the state / brief say nothing of "按水面 z … 游" (SWIM_QUIET, as in a fight pause); on after it."""
        wd = SheepWorld(LONG)
        w = walker(wd)
        self.assertTrue(w.start("0:400,0,0")["ok"])
        wd.run(w, 3)
        for m in wd.m.values():
            m.update(swimming=True, breath=None)
        wd.m["Owentank"]["pos"][2] = -2.5               # as test_engine SwimFixRound.swimming_main
        wd.m["Owenheal"]["pos"][2] = 0.5
        w.tick()
        self.assertEqual(w.w["swim_floor"], -0.5)
        self.assertIn("swim", w.state())
        wd.sheep_marks = {"B": wd.now + 30}
        wd.now += 1.0                                   # the next tick (SheepWatch reads once a now)
        w.tick()
        self.assertEqual(w.wait[0], "sheep")
        self.assertNotIn("swim", w.state())

    def test_an_expired_mark_does_not_hold_it(self):
        wd = SheepWorld(LONG)
        wd.sheep_marks = {"B": wd.now - 1.0, "C": wd.now}
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 2)
        self.assertTrue(wd.sent("move_to", "Owentank"))
        self.assertFalse(events(wd, "pause"))

    def test_a_dry_run_sheep_does_not_hold_it(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        lv = SimpleNamespace(marks_dir=root / "data" / "marks", clock=lambda: wd.now)
        wd = SheepWorld(LONG)
        marks.write("Owenfrost", {"sheep": {"B": wd.now + 60}}, wd.now, root / "data" / "marks-dry")
        wd.sheep = lambda: live_mod.Live.sheep(lv)
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 2)
        self.assertTrue(wd.sent("move_to", "Owentank"), "data/marks-dry is a dry-run guard's: never read")
        marks.write("Owenfrost", {"sheep": {"B": wd.now + 60}}, wd.now, root / "data" / "marks")
        t = wd.now
        wd.run(w, 5)
        self.assertEqual(w.state()["wait_key"], "sheep", "the same mark in data/marks holds it")
        self.assertEqual(wd.sent("move_to", "Owentank", since=t + 1), [])

    def test_a_read_that_fails_waits_read_tries_then_goes_on(self):
        wd = SheepWorld(LONG)
        wd.sheep_marks = OSError("marks folder gone")
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, READ_TRIES)
        self.assertEqual(wd.sent("move_to"), [], f"{READ_TRIES} reads: it waits")
        self.assertEqual(w.state()["wait"], f"读不到变羊标记（第 {READ_TRIES}/{READ_TRIES} 次）：先等一下")
        wd.run(w, 60)
        self.assertEqual(w.phase, "moving", "never a stop")
        self.assertTrue(wd.sent("move_to", "Owentank"), "then as if no sheep were left")
        lines = events(wd, "sheep_read")
        self.assertEqual([x["how"] for x in lines], ["failed", "gave_up"])
        self.assertEqual(lines[0]["error"], "OSError: marks folder gone")

    def test_a_read_that_fails_keeps_a_known_sheep_to_its_end(self):
        wd = SheepWorld(LONG)
        wd.sheep_marks = {"B": wd.now + 12}
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 2)
        wd.sheep_marks = OSError("busy")
        wd.run(w, 9)                                    # 1011: B still runs, the failed reads do not end the wait
        self.assertEqual(wd.sent("move_to"), [])
        self.assertTrue(w.state()["wait"].startswith("还有 1 只被变羊的怪没杀"))
        wd.run(w, 60)
        self.assertTrue(wd.sent("move_to", "Owentank"), "B over: it goes on")

    def test_a_busy_marks_file_is_a_failed_read_the_known_sheep_holds_the_walk(self):
        """review-sheep-only-20261211 low 2: the mage's marks file busy (being replaced) longer than calm_s: the walk
        stays paused on the sheep the last good read showed (before: each busy read was a good read without sheep, the
        pause ended and after calm_s the main stepped on); one sheep_read failed line names the busy file."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        d = root / "data" / "marks"
        wd = SheepWorld(LONG)
        lv = SimpleNamespace(marks_dir=d, clock=lambda: wd.now)
        marks.write("Owenfrost", {"sheep": {"B": wd.now + 60}}, wd.now, d)
        wd.sheep = lambda: live_mod.Live.sheep(lv)
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 2)
        self.assertEqual(w.state()["wait_key"], "sheep")
        t = wd.now
        with busy_file("Owenfrost.json"):
            wd.run(w, 8)
        self.assertEqual(wd.sent("move_to", "Owentank", since=t), [], "no step while the file is busy")
        self.assertTrue(w.state()["wait"].startswith("还有 1 只被变羊的怪没杀"), w.state()["wait"])
        line = events(wd, "sheep_read")[0]
        self.assertEqual((line["how"], line["known"]), ("failed", 1))
        self.assertIn("Owenfrost.json: busy", line["error"])
        marks.write("Owenfrost", {}, wd.now, d)          # B was killed
        wd.run(w, 120)
        self.assertEqual(w.phase, "arrived", w.why)

    def test_an_old_deps_without_sheep_walks_as_before(self):
        wd = World(LONG)
        w = walker(wd)
        w.start("0:400,0,0")
        wd.run(w, 2)
        self.assertTrue(wd.sent("move_to", "Owentank"))
        self.assertFalse(events(wd, "pause"))


if __name__ == "__main__":
    unittest.main()
