"""A failing stage is switched off for its round; the five guard files are written all the same.

Supervisor msg_9e5b77e04755 (decides for the user): "common 处理记录时，某一步出错只关掉那一步（赶路或撤退），其余照样写文件，
并把出错写进日志和事件，让我们能看到，不要因为一处出错让五个守护整轮停摆。都带测试". Before: an exception in any stage reached
runner.Common.run, which logged a round_error and wrote none of the five files, so every guard saw a stale round
(decide/gate.py "stale") and did nothing.

Each test runs module 2 through its own loop (snapshot file -> run -> the five guard files), most of them beside a
twin that is fed the same records and does not fail: "everything else as usual" is the twin's file. The module's
clock is LAG_S past the record's ts (a round is processed a little after the collector sent its reads), so a line's
ts (the record's) can be told from the module's time."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collector import snapshot
from common import indicators, lead, pipeline, retreat, runner, trail, travel
from common.tests import test_retreat as TR
from common.tests import test_travel as TT
from common.tests.test_common import NAMES

LAG_S = 0.5      # the module's clock: the record's ts plus this (exact in binary: the 60 s boundary stays exact)


def boom(*_a, **_k):
    raise TypeError("boom")


def breaking(exc):
    """A stage's step that changes its state half way, then raises exc."""
    def step(self, *_a, **_k):
        self.state = "released" if isinstance(self, travel.Travel) else "done"
        raise exc
    return step


def text(exc):
    return f"{type(exc).__name__}: {exc}"


ERRORS = (TypeError("boom"), KeyError("boom"))   # two kinds: the stage catches any error, not one type


class Module:
    """One module 2 (runner.Common) in a temp dir. run(rec): the record where the collector writes it, one round of
    the loop, then the five guard files (None: not written this round; last round's files are removed first)."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "config.json").write_text("{}", encoding="utf-8")
        self.now = [0.0]
        self.c = runner.Common(self.tmp / "config.json", self.tmp / "snapshot.json", self.tmp / "guards",
                               self.tmp / "logs", clock=lambda: self.now[0], sleep=lambda s: None, out=lambda s: None)

    def run(self, rec):
        for n in NAMES:
            runner.guard_file(n, self.tmp / "guards").unlink(missing_ok=True)
        snapshot.write(rec, self.tmp / "snapshot.json")
        self.c._snap_key = None        # the file is new (two writes in one clock tick look the same)
        self.now[0] = rec["ts"] + LAG_S
        self.c.run(rounds=1, quiet=True)
        return {n: snapshot.read(runner.guard_file(n, self.tmp / "guards")) for n in NAMES}

    def log(self, key=None):
        path = self.tmp / "logs" / "common.jsonl"
        lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [x for x in lines if key is None or key in x]


def strip(files, *keys):
    """The guard files without these keys (the part a failed stage changes)."""
    return {n: {k: v for k, v in (f or {}).items() if k not in keys} for n, f in files.items()}


class Walk:
    """The five run along +x on map 0, one record a second (test_travel's members). att: member -> the mob ids on it,
    each one in the record's mobs and seen by all five."""

    def __init__(self, step=TT.RUN):
        self.ts, self.seq, self.x, self.step, self.att = 1000.0, 0, 0.0, step, {}

    def record(self):
        self.seq += 1
        self.x += self.step
        ids = [m for ms in self.att.values() for m in ms]
        mobs = [{"id": m, "name": "Mob " + m, "rank": "normal", "reaction": "hostile", "pos": [self.x, 1.0, 0.0],
                 "seen_by": {n: 1.0 for n in NAMES}} for m in ids]
        members = {n: TT.mem(n, (self.x, 0, 0), attackers=self.att.get(n, ()), seen=set(ids)) for n in NAMES}
        rec = {"schema": 1, "seq": self.seq, "ts": self.ts, "pid": 1, "poll_s": 1.0, "members": members, "mobs": mobs}
        self.ts += 1.0
        return rec


class TravelFails(unittest.TestCase):
    """The travel judgement (stage 4) raises in a hold: that round has no hold, everything else is the twin's."""

    def setUp(self):
        self.a, self.b, self.w = Module(), Module(), Walk()
        for _ in range(4):
            self.both()
        self.w.att = {"Owentank": ("m1",)}
        self.assertTrue(self.both()[0]["Owentank"]["travel"]["hold"], "attacked while travelling: the hold")

    def both(self, fail=None):
        rec = self.w.record()
        twin = self.b.run(rec)
        with mock.patch.object(travel.Travel, "step", breaking(fail)) if fail else contextlib.nullcontext():
            files = self.a.run(rec)
        return files, twin, rec

    def test_the_five_files_are_written_with_no_hold(self):
        for exc in ERRORS:
            self.setUp()
            files, twin, rec = self.both(fail=exc)
            for n, g in files.items():
                self.assertIsNotNone(g, (n, exc))
                self.assertEqual((g["self"], g["source"]["seq"], g["main"]["name"]), (n, rec["seq"], "Owentank"))
                t = g["travel"]
                self.assertEqual((t["hold"], t["state"], t["since"], t["error"]), (False, "error", None, text(exc)))
            self.assertTrue(twin["Owentank"]["travel"]["hold"], "the twin still holds")
            self.assertEqual(strip(files, "travel"), strip(twin, "travel"),
                             "the rest as usual: indicators, main, trails, the retreat")
            self.assertEqual(files["Owentank"]["retreat"]["threats"], 1, "the retreat judged the mob on the tank")
            self.assertGreater(len(files["Owentank"]["trail"]["points"]), 0)
            self.assertEqual(self.a.log("round_error"), [])

    def test_one_line_then_one_a_minute_then_back_and_no_hold_again(self):
        exc = ERRORS[0]
        first = self.both(fail=exc)[2]
        for _ in range(5):
            self.both(fail=exc)
        self.w.ts = first["ts"] + 59.0
        self.both(fail=exc)                      # 59 s after the first line: none yet
        self.w.ts = first["ts"] + 60.0
        late = self.both(fail=exc)[2]            # a minute: the second line, with the count
        self.both(fail=exc)
        lines = self.a.log("stage_error")
        self.assertEqual([(x["stage_error"], x["error"], x["ts"], x["seq"], x["count"], x["failing_s"], x["state"])
                          for x in lines],
                         [("travel", "TypeError: boom", first["ts"], first["seq"], 1, 0.0, "hold"),
                          ("travel", "TypeError: boom", late["ts"], late["seq"], 8, 60.0, "idle")],
                         "ts, seq: the record's; state: the one it was in (not the half-done released)")
        self.assertTrue(any("pipeline.py" in f for f in lines[0]["at"]), lines[0]["at"])
        self.assertNotIn("started", lines[0])
        # the stage works again: back to normal, one line; it started over in the fight, so it is fought
        files, twin, rec = self.both()
        t = files["Owentank"]["travel"]
        self.assertNotIn("error", t)
        self.assertEqual((t["hold"], t["state"]), (False, "fight"), "a fight going on: fought, no hold again")
        self.assertEqual([(x["stage_ok"], x["count"], x["failing_s"], x["ts"], x["seq"]) for x in self.a.log("stage_ok")],
                         [("travel", 9, 62.0, rec["ts"], rec["seq"])])
        for _ in range(3):
            files, twin, _rec = self.both()
            self.assertFalse(files["Owentank"]["travel"]["hold"], "until that fight is over")
            self.assertEqual(strip(files, "travel"), strip(twin, "travel"))
        self.assertEqual((len(self.a.log("stage_error")), len(self.a.log("stage_ok"))), (2, 1))
        # failing again later: its first line at once
        again = self.both(fail=exc)[2]
        self.assertEqual([(x["ts"], x["count"]) for x in self.a.log("stage_error")][-1], (again["ts"], 1))

    def test_a_round_that_breaks_off_later_still_logs_the_stage(self):
        """Review review-common-stage-errors-20261208 item 3: the travel fails, and putting the outputs together fails
        too: no file (a round_error), but the travel's line is there (it was reset that round)."""
        with mock.patch.object(travel.Travel, "step", breaking(ERRORS[0])), \
                mock.patch.object(pipeline, "for_guard", boom):
            files = self.a.run(self.w.record())
        self.assertEqual(files, {n: None for n in NAMES})
        self.assertEqual([(x["stage_error"], x["state"]) for x in self.a.log("stage_error")], [("travel", "hold")])
        self.assertEqual([x["round_error"] for x in self.a.log("round_error")], ["TypeError: boom"])
        files = self.a.run(self.w.record())
        self.assertEqual(files["Owentank"]["travel"]["state"], "fight")
        self.assertEqual([x["stage_ok"] for x in self.a.log("stage_ok")], ["travel"])
        # a round that breaks off before any stage ran logs no stage line of the round before
        with mock.patch.object(travel.Travel, "step", breaking(ERRORS[0])):
            self.a.run(self.w.record())
        with mock.patch.object(indicators, "compute", boom):
            self.assertEqual(self.a.run(self.w.record()), {n: None for n in NAMES})
        self.assertEqual(len(self.a.log("stage_error")), 2)


class RetreatFails(unittest.TestCase):
    """The retreat (stage 5) raises while the party retreats: that round no retreat, the travel and the rest as the
    twin's; then it starts over (a new retreat while the danger is still there)."""

    def setUp(self):
        self.a, self.b, self.p = Module(), Module(), TR.Party()
        for step in [11.0] * 8 + [0.0] * 4:     # walked in along +x: the way back goes west
            self.both(step=step)
        self.p.coming(6, at=40.0, speed=3.0)    # slow enough to be 28 yd off (not on the way back) at the restart
        self.both()
        r = self.both()[0]["Owentank"]["retreat"]
        self.assertTrue(r["on"], r)
        self.since = r["since"]

    def both(self, fail=None, step=0.0):
        rec = self.p.record(step)
        twin = self.b.run(rec)
        with mock.patch.object(retreat.Retreat, "step", breaking(fail)) if fail else contextlib.nullcontext():
            files = self.a.run(rec)
        self.p.processed({"retreat_lines": [], "outputs": {}})     # the mobs move on, the clock too
        return files, twin, rec

    def test_the_five_files_are_written_with_no_retreat_then_it_starts_over(self):
        for exc in reversed(ERRORS):
            self.setUp()
            files, twin, rec = self.both(fail=exc)
            for n, g in files.items():
                self.assertIsNotNone(g, (n, exc))
                self.assertEqual((g["self"], g["source"]["seq"]), (n, rec["seq"]))
                r = g["retreat"]
                self.assertEqual((r["on"], r["state"], r["routes"], r["error"]), (False, "error", {}, text(exc)))
            self.assertTrue(twin["Owentank"]["retreat"]["on"], "the twin still retreats")
            self.assertEqual(strip(files, "retreat"), strip(twin, "retreat"), "the rest as usual, the travel judged")
            self.assertEqual([(x["stage_error"], x["count"], x["state"], x["ts"]) for x in self.a.log("stage_error")],
                             [("retreat", 1, "retreat", rec["ts"])])
            # the stage works again: it starts over (no track of the mobs yet), then retreats anew from where they stand
            files, _twin, rec = self.both()
            r = files["Owentank"]["retreat"]
            self.assertNotIn("error", r)
            self.assertEqual((r["on"], r["state"]), (False, "idle"), "started over: the mobs' tracks are new")
            self.assertEqual([(x["stage_ok"], x["count"]) for x in self.a.log("stage_ok")], [("retreat", 1)])
            files = self.both()[0]
            r = files["Owentank"]["retreat"]
            self.assertTrue(r["on"], r)
            self.assertGreater(r["since"], self.since, "a new retreat (new routes; the guards stop their attacks again)")
            self.assertEqual(set(r["routes"]), set(NAMES))
            self.assertEqual([x["retreat"] for x in self.a.log("retreat")], ["start", "start"])

    def test_a_retreat_that_had_ended_stays_ended_for_the_episode(self):
        """Review review-common-stage-errors-20261208 item 1: the retreat ended stuck (the mobs fight the tank, it
        does not move), the stage fails one round: no second retreat in this danger episode ("这一波打完之前不会再撤
        第二次"); the new Retreat used to start again and end stuck again."""
        p, _r = TR.started()
        p.mobs = [(m, (0.0, 0.0)) for m, _v in p.mobs]
        p.att["Owentank"] = tuple(m["id"] for m, _v in p.mobs)
        for _ in range(7):
            r = p.round()
        self.assertEqual(r["state"], "done")
        with mock.patch.object(retreat.Retreat, "step", breaking(ERRORS[0])):
            self.assertEqual(p.round()["state"], "error")
        for _ in range(8):
            r = p.round()
            self.assertEqual((r["on"], r["state"]), (False, "done"), "no second retreat in this episode")
        self.assertEqual(p.kinds().count("start"), 1, p.kinds())
        p.mobs, p.att = [], {}                     # the episode is over (3 s calm): idle, assessed as retreated
        for _ in range(4):
            r = p.round()
        self.assertEqual(r["state"], "idle")
        self.assertTrue([x for x in p.log if x["retreat"] == "assess"][-1]["retreated"])


class TrailFails(unittest.TestCase):
    """The trail (stage 3) raises for two members: their queues stay as they were, the other three record this round;
    the line names both with their own errors."""

    def test_the_others_record_and_their_queues_are_kept(self):
        a, b, w = Module(), Module(), Walk(step=11.0)      # 11 yd a record: a point every round
        for _ in range(3):
            rec = w.record()
            a.run(rec), b.run(rec)
        real = trail.MapTrails.add
        bad = {"Owenheal": KeyError("heal"), "Owenfrost": ValueError("bad point")}

        def add(q, *args, **kw):
            for n, exc in bad.items():
                if q is a.c.pipe.trails.get(n):
                    raise exc
            return real(q, *args, **kw)

        rec = w.record()
        twin = b.run(rec)
        with mock.patch.object(trail.MapTrails, "add", add):
            files = a.run(rec)
        for n, g in files.items():
            self.assertIsNotNone(g, n)
        self.assertEqual(strip(files, "trail", "party_trails"), strip(twin, "trail", "party_trails"))
        for n in NAMES:
            if n in bad:
                self.assertEqual(len(twin[n]["trail"]["points"]), 4)
                self.assertEqual(files[n]["trail"], {"points": twin[n]["trail"]["points"][:-1]},
                                 "kept as it was: this round's point is not recorded")
            else:
                self.assertEqual(files[n]["trail"], twin[n]["trail"], n)
                self.assertEqual(files[n]["party_trails"]["Owenfrost"], twin[n]["party_trails"]["Owenfrost"][:-1], n)
        self.assertEqual([(x["stage_error"], x["error"], x["members"]) for x in a.log("stage_error")],
                         [("trail", "KeyError: 'heal'", {"Owenheal": "KeyError: 'heal'",
                                                        "Owenfrost": "ValueError: bad point"})])
        files = a.run(w.record())
        self.assertEqual(len(files["Owenfrost"]["trail"]["points"]), 4, "recorded again")
        self.assertEqual([x["stage_ok"] for x in a.log("stage_ok")], ["trail"])

    def test_its_queues_never_made_the_files_still_go_out(self):
        """The stage fails in a member's first round, before its queues exist."""
        a, w = Module(), Walk()
        real = pipeline.Pipeline.queue

        def queue(pipe, name):
            if name == "Owenfrost":
                raise ValueError("no queue")
            return real(pipe, name)

        with mock.patch.object(pipeline.Pipeline, "queue", queue):
            files = a.run(w.record())
        for n, g in files.items():
            self.assertIsNotNone(g, n)
            self.assertEqual(g["party_trails"].get("Owenfrost", []), [], n)
        self.assertEqual(files["Owenfrost"]["trail"], {"points": []})
        self.assertEqual(len(files["Owenheal"]["trail"]["points"]), 1)


class RequiredStage(unittest.TestCase):
    """The basic indicators (stage 1) and the main (stage 2) the files cannot do without: the round is skipped as
    before (a round_error line), and no stage line is written."""

    def test_the_indicators_or_the_main_failing_skip_the_round(self):
        for target, name in ((indicators, "compute"), (lead, "pick_main")):
            a, w = Module(), Walk()
            a.run(w.record())
            with mock.patch.object(target, name, boom):
                files = a.run(w.record())
            self.assertEqual(files, {n: None for n in NAMES}, name)
            self.assertEqual([x["round_error"] for x in a.log("round_error")], ["TypeError: boom"], name)
            self.assertEqual(a.log("stage_error"), [], name)
            files = a.run(w.record())
            self.assertIsNotNone(files["Owenheal"], name)


if __name__ == "__main__":
    unittest.main()
