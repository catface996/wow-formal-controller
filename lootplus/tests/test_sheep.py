"""G2 (Supervisor msg_b282b61c5973; the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的时候，不能向下一个目标
移动，要把变羊后的怪物也击杀"): while the live guards' marks show a sheep loot+ starts no run (refusal / no automatic run)
and a running one ends A; it starts once none is left. The fake Live of lootplus/tests/world.py with a sheep read
(Live.sheep as longmove/live.py has it; through NeverDestroy). Run: python -m unittest discover -s lootplus/tests -t ."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decide import marks
from longmove import live as live_mod
from longmove.sheep import READ_TRIES
from lootplus import runner
from lootplus.tests.world import calm, lines, make, step


def sheep_read(live, sheep):
    """The fake Live answers its sheep read from the dict `sheep` ({mob id: until}; an Exception: raised)."""
    def read():
        if isinstance(sheep, Exception):
            raise sheep
        return {"sheep": dict(sheep), "problems": {}}
    live.sheep = read


def runs(lp):
    return lines(lp, "start")


def busy_file(name):
    """While it lasts the marks file `name` is being replaced: every read of it raises PermissionError (decide/marks.py
    _read tries 3 times, then gives up on it: busy)."""
    real = Path.read_text

    def read_text(p, *a, **k):
        if p.name == name:
            raise PermissionError(13, "being replaced")
        return real(p, *a, **k)
    return mock.patch.object(Path, "read_text", read_text)


class AutoRun(unittest.TestCase):
    def test_no_automatic_run_while_a_sheep_is_live_it_starts_once_none_is(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        left = {"B": w.t + 1000}
        sheep_read(live, left)
        step(w, lp, 6)
        calm(w, lp, 10)                                 # a fight, then past calm_s
        self.assertEqual((runs(lp), live.calls, live.now_calls), ([], [], []), "nobody walks to the corpse")
        left.clear()                                    # the sheep was killed (or the tank opened on it: woken)
        step(w, lp, 2)
        self.assertEqual(len(runs(lp)), 1, "the fight's automatic run, not spent while it waited")
        self.assertTrue([c for c in live.calls if c[2] in ("move_to", "loot")], live.calls)

    def test_it_runs_out_by_itself(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        sheep_read(live, {"B": w.t + 20})
        step(w, lp, 6)
        calm(w, lp, 10)
        self.assertEqual(runs(lp), [])
        step(w, lp, 6)                                  # past its end (w.t + 20)
        self.assertEqual(len(runs(lp)), 1)

    def test_an_expired_mark_does_not_hold_it(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        sheep_read(live, {"B": w.t - 1.0})
        step(w, lp, 6)
        calm(w, lp, 7)
        self.assertEqual(len(runs(lp)), 1)

    def test_a_dry_run_sheep_does_not_hold_it(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        lv = SimpleNamespace(marks_dir=root / "data" / "marks", clock=lambda: w.t)
        marks.write("Owenfrost", {"sheep": {"B": w.t + 1000}}, w.t, root / "data" / "marks-dry")
        live.sheep = lambda: live_mod.Live.sheep(lv)
        step(w, lp, 6)
        calm(w, lp, 7)
        self.assertEqual(len(runs(lp)), 1, "data/marks-dry is a dry-run guard's: never read")
        w2, live2, lp2 = make()
        w2.corpse("c1", (8, 0, 0))
        lv2 = SimpleNamespace(marks_dir=root / "data" / "marks", clock=lambda: w2.t)
        marks.write("Owenfrost", {"sheep": {"B": w2.t + 1000}}, w2.t, root / "data" / "marks")
        live2.sheep = lambda: live_mod.Live.sheep(lv2)
        step(w2, lp2, 6)
        calm(w2, lp2, 7)
        self.assertEqual(runs(lp2), [], "the same mark in data/marks holds it")

    def test_a_busy_marks_file_does_not_spend_the_automatic_run(self):
        """review-sheep-only-20261211 low 2: the mage's marks file busy (being replaced) on the tick the fight's
        automatic run may start: a failed read, the last good read's sheep still counts, no run (before: a good read
        without sheep, the run started and the next tick ended it A sheep, so the fight's run was spent); the sheep
        killed, the run starts and loots."""
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        d = root / "data" / "marks"
        lv = SimpleNamespace(marks_dir=d, clock=lambda: w.t)
        marks.write("Owenfrost", {"sheep": {"B": w.t + 1000}}, w.t, d)
        live.sheep = lambda: live_mod.Live.sheep(lv)
        step(w, lp, 6)
        calm(w, lp, 7)                                  # calm_s over: the sheep read, no run
        self.assertEqual(runs(lp), [])
        with busy_file("Owenfrost.json"):
            step(w, lp, 2)
        self.assertEqual((runs(lp), live.calls), ([], []), "a busy read is no read without sheep")
        got = lines(lp, "sheep_read")
        self.assertEqual([(x["how"], x["known"]) for x in got], [("failed", 1)])
        self.assertIn("Owenfrost.json: busy", got[0]["error"])
        step(w, lp, 2)
        self.assertEqual(runs(lp), [], "read again: the sheep is still there")
        marks.write("Owenfrost", {}, w.t, d)            # B was killed
        step(w, lp, 2)
        self.assertEqual(len(runs(lp)), 1, "the fight's automatic run, not spent")
        self.assertFalse([x for x in lines(lp, "stop") if x.get("how") == "sheep"])
        self.assertTrue([c for c in live.calls if c[2] in ("move_to", "loot")], live.calls)

    def test_a_read_that_fails_waits_read_tries_then_runs(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        sheep_read(live, OSError("marks folder gone"))
        step(w, lp, 6)
        w.combat.add("Owentank")
        step(w, lp)
        w.combat.discard("Owentank")
        step(w, lp, 5)                                  # calm_s 5 not over yet: the marks not read so far
        self.assertEqual(lines(lp, "sheep_read"), [])
        step(w, lp, READ_TRIES)                         # from the first tick a run may start: three failed reads
        self.assertEqual(runs(lp), [], f"{READ_TRIES} failed reads: it waits")
        step(w, lp, 2)
        self.assertEqual(len(runs(lp)), 1, "then as if none were left: never stuck")
        got = lines(lp, "sheep_read")
        self.assertEqual([x["how"] for x in got], ["failed", "gave_up"])
        self.assertEqual(got[0]["error"], "OSError: marks folder gone")


class Requests(unittest.TestCase):
    def test_a_request_and_the_walker_are_refused_sheep(self):
        w, live, lp = make({"longmove_delegate": True})
        w.corpse("c1", (8, 0, 0))
        sheep_read(live, {"B": w.t + 1000})
        step(w, lp, 6)
        self.assertEqual(lp.start_run("api", by="舵手")["why"], "sheep")
        self.assertEqual(lp.start_run("longmove")["why"], "sheep")
        self.assertEqual([x["why"] for x in lines(lp, "refuse")], ["sheep", "sheep"])
        self.assertEqual(live.calls, [])

    def test_a_running_run_ends_a_on_a_sheep_no_call(self):
        w, live, lp = make()
        left = {}
        sheep_read(live, left)
        w.speed["Owenlight"] = 2.0
        w.corpse("c1", (0, 25, 0), can=("Owenlight",))
        step(w, lp, 6)
        self.assertTrue(lp.start_run("api", by="舵手")["accepted"])
        step(w, lp, 2)
        self.assertEqual([c[1:3] for c in live.calls], [("Owenlight", "move_to")])
        n = len(live.calls)
        left["B"] = w.t + 30
        step(w, lp)
        self.assertEqual((len(live.calls), live.now_calls), (n, []), "A: nothing sent")
        done = lp.run_done(1)
        self.assertEqual(done["how"], "sheep")
        stop = lines(lp, "stop")[-1]
        self.assertEqual((stop["kind"], stop["how"]), ("A", "sheep"))
        self.assertEqual(stop["why"], "还有 1 只被变羊的怪没杀，杀完再去捡")

    def test_never_destroy_lets_the_sheep_read_through(self):
        self.assertIn("sheep", runner.NeverDestroy.READS)
        stub = SimpleNamespace(sheep=lambda: {"sheep": {"B": 1.0}, "problems": {}})
        self.assertEqual(runner.NeverDestroy(stub).sheep(), {"sheep": {"B": 1.0}, "problems": {}})

    def test_an_old_live_without_sheep_runs_as_before(self):
        w, live, lp = make()
        w.corpse("c1", (8, 0, 0))
        step(w, lp, 6)
        calm(w, lp, 7)
        self.assertEqual(len(runs(lp)), 1)


if __name__ == "__main__":
    unittest.main()
