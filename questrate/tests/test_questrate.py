"""questrate (wow commander 2026-12-13 msg_b21dfa4eeced): the hand-in tracker and the hourly summary, on temp files.
Run from the project root: python -m unittest discover -s questrate/tests -t ."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from questrate import __main__ as cli
from questrate import core


def section(*quests):
    """A party_items quests section with these (id, title, status)."""
    return {"t": 0.0, "collect": [], "log": [{"quest": q, "title": t, "status": s} for q, t, s in quests]}


class Tracking(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.turnins, self.state = d / "turnins.jsonl", d / "state.json"
        self.t = core.Tracker(self.turnins, self.state)

    def lines(self):
        return [json.loads(x) for x in self.turnins.read_text(encoding="utf-8").splitlines()] \
            if self.turnins.exists() else []

    def test_complete_then_gone_is_a_turnin_with_the_xp_gain(self):
        self.t.note("Owenheal", section((660, "Hints of a New Plague?", "complete"), (691, "Worth Its Weight", "incomplete")),
                    {"level_num": 35, "xp": {"cur": 1000, "next": 67100}}, 1000.0)
        out = self.t.note("Owenheal", section((691, "Worth Its Weight", "incomplete")),
                          {"level_num": 35, "xp": {"cur": 4100, "next": 67100}}, 1060.0)
        self.assertEqual([(x["event"], x["quest"], x["xp_gain"], x["gap_s"]) for x in out], [("turnin", 660, 3100, 60.0)])
        self.assertEqual(self.lines(), out)

    def test_a_level_up_gives_no_xp_gain(self):
        self.t.note("Owenheal", section((1, "A", "complete")), {"level_num": 35, "xp": {"cur": 66000}}, 1000.0)
        out = self.t.note("Owenheal", section(), {"level_num": 36, "xp": {"cur": 200}}, 1060.0)
        self.assertEqual((out[0]["event"], out[0]["xp_gain"], out[0]["level"], out[0]["level_before"]),
                         ("turnin", None, 36, 35))

    def test_no_status_no_xp(self):
        self.t.note("Owenheal", section((1, "A", "complete")), None, 1000.0)
        self.assertIsNone(self.t.note("Owenheal", section(), None, 1060.0)[0]["xp_gain"])

    def test_incomplete_or_failed_gone_is_not_a_turnin(self):
        self.t.note("Owenblade", section((1, "A", "incomplete"), (2, "B", "failed")), None, 1000.0)
        out = self.t.note("Owenblade", section(), None, 1060.0)
        self.assertEqual(sorted((x["event"], x["quest"]) for x in out), [("gone", 1), ("gone", 2)])

    def test_first_reading_and_a_section_without_log_say_nothing(self):
        self.assertEqual(self.t.note("Owentank", section((1, "A", "complete")), None, 1000.0), [])
        self.assertEqual(self.t.note("Owentank", {"t": 1.0, "collect": []}, None, 1060.0), [])
        self.assertEqual(self.t.note("Owentank", None, None, 1060.0), [])
        self.assertEqual(self.t.note("Owentank", section((1, "A", "complete")), None, 1120.0), [], "still there")

    def test_members_apart(self):
        self.t.note("Owentank", section((1, "A", "complete")), None, 1000.0)
        self.t.note("Owenlight", section(), None, 1010.0)
        self.assertEqual(self.t.note("Owenlight", section(), None, 1070.0), [])
        self.assertEqual(len(self.t.note("Owentank", section(), None, 1060.0)), 1)

    def test_state_survives_a_restart(self):
        self.t.note("Owentank", section((1, "A", "complete")), None, 1000.0)
        t2 = core.Tracker(self.turnins, self.state)
        self.assertEqual([x["quest"] for x in t2.note("Owentank", section(), None, 1500.0)], [1])


def row(member, t, quest=1, title="A"):
    return {"event": "turnin", "t": t, "time": core.utc(t), "member": member, "quest": quest, "title": title}


class Summary(unittest.TestCase):
    NOW = 1797128000.0

    def test_counts_in_the_window_missing_and_last(self):
        rows = [row("Owentank", self.NOW - 50 * 60, 10, "Old"),
                row("Owentank", self.NOW - 70 * 60, 9, "Too old"),
                row("Owentank", self.NOW - 10 * 60, 11, "New"),
                row("Owenheal", self.NOW - 5 * 60), row("Owenheal", self.NOW - 4 * 60), row("Owenheal", self.NOW - 3 * 60)]
        s = core.summary(self.NOW, turnins=rows, ages={n: 30.0 for n in core.MEMBERS})
        t, h, f = s["members"]["Owentank"], s["members"]["Owenheal"], s["members"]["Owenfrost"]
        self.assertEqual((t["count"], t["missing"], t["ok"], t["last_min"], t["last"]["quest"]), (2, 1, False, 10.0, 11))
        self.assertEqual((h["count"], h["missing"], h["ok"]), (3, 0, True))
        self.assertEqual((f["count"], f["missing"], f["last_min"], f["stale"]), (0, 3, None, False))
        self.assertEqual(s["party"], {"count": 5, "ok_members": 1, "missing": 1 + 3 * 3})

    def test_window_and_need(self):
        rows = [row("Owentank", self.NOW - 25 * 60)]
        s = core.summary(self.NOW, window_min=20, need=1, turnins=rows, ages={})
        self.assertEqual((s["members"]["Owentank"]["count"], s["members"]["Owentank"]["missing"]), (0, 1))

    def test_stale_reading_flagged(self):
        s = core.summary(self.NOW, turnins=[], ages={"Owentank": 900.0, "Owenlight": None})
        self.assertTrue(s["members"]["Owentank"]["stale"])
        self.assertTrue(s["members"]["Owenlight"]["stale"])
        txt = core.text(s)
        self.assertIn("任务日志读数已 900 秒没更新", txt)
        self.assertIn("还差 3", txt)

    def test_read_turnins_skips_bad_lines_and_gone(self):
        d = Path(tempfile.mkdtemp()) / "t.jsonl"
        d.write_text("\n".join([json.dumps(row("Owentank", 1.0)), "{half", json.dumps({"event": "gone", "t": 2.0}),
                                ""]), encoding="utf-8")
        self.assertEqual([x["t"] for x in core.read_turnins(d)], [1.0])
        self.assertEqual(core.read_turnins(d.with_name("none.jsonl")), [])

    def test_read_ages(self):
        p = Path(tempfile.mkdtemp()) / "party_items.json"
        p.write_text(json.dumps({"members": {"Owentank": {"quests": {"t": 900.0}}, "Owenheal": {}}}), encoding="utf-8")
        self.assertEqual(core.read_ages(1000.0, p), {"Owentank": 100.0, "Owenheal": None})


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        rows = [row("Owenheal", 1797128000.0 - 60)]
        buf = io.StringIO()
        with mock.patch.object(core, "read_turnins", lambda: rows), mock.patch.object(core, "read_ages", lambda now: {}), \
                mock.patch.object(core.time, "time", lambda: 1797128000.0), contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(list(args)), 0)
        return buf.getvalue()

    def test_json(self):
        d = json.loads(self.run_cli("--json", "--window", "30"))
        self.assertEqual((d["window_min"], d["members"]["Owenheal"]["count"], d["need"]), (30.0, 1, 3))

    def test_text(self):
        out = self.run_cli()
        self.assertIn("Owenheal: 1 个，还差 2", out)
        self.assertIn("全队：1 个，0/5 人达标", out)

    def test_no_game_call_in_the_package(self):
        src = "".join(p.read_text(encoding="utf-8") for p in Path(core.__file__).parent.glob("*.py"))
        for bad in ("mcp", ".call(", "Client("):
            self.assertNotIn(bad, src, "questrate is read-only: local files only")


if __name__ == "__main__":
    unittest.main()
