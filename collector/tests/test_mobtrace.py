"""The mob target trace (collector/mobtrace.py, logs/mobtrace.jsonl; Supervisor msg_3430340156c4 D) and its reader
scripts/mobtrace.py. Every test writes into its own temp dir (the collector's log_dir), never a real logs/. Run from
the project root:
    python -m unittest discover -s collector/tests -t ."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from collector import mobtrace
from collector.tests.test_runner import Base, a_look


def agent(target=None, mid="50", pos=(3, 0, 0), hp=80, name="Dark Iron Agent"):
    e = {"id": mid, "kind": "creature", "reaction": "hostile", "name": name, "pos": list(pos), "distance": 3.0,
         "hp": {"pct": hp}, "level": 30}
    if target is not None:
        e["target"] = target
    return e


def body(members=None, mobs=()):
    m = {"Owentank": {"id": "2136", "ok": True, "combat": False, "attacked": False, "attackers": []},
         "Owenheal": {"id": "2137", "ok": True, "combat": False, "attacked": False, "attackers": []}}
    for n, kw in (members or {}).items():
        m[n].update(kw)
    return {"time": "2026-12-11T07:04:00.00Z", "ts": 1000.0, "seq": 7, "members": m, "mobs": list(mobs)}


def mob(target=None, attacking=None, pos=(1.0, 2.0, 3.0), seen_by=None, nearest="Owenheal"):
    return {"id": "50", "name": "Dark Iron Agent", "target": target, "attacking": attacking,
            "pos": list(pos) if pos else None, "hp_pct": 80, "seen_by": seen_by or {"Owenheal": 3.0},
            "nearest": nearest, "distance": 3.0}


class FightRound(unittest.TestCase):
    def test_which_rounds_are_fight_rounds(self):
        cases = [
            (body(), False),
            (body(mobs=[mob()]), False),                                            # a mob near, no target
            (body({"Owentank": {"combat": True}}), True),
            (body({"Owenheal": {"attacked": True}}), True),
            (body(mobs=[mob({"id": "2137", "name": "Owenheal"}, "Owenheal")]), True),
            (body(mobs=[mob({"id": "999", "name": "Stonetusk Boar"})]), True),       # any target
        ]
        for b, want in cases:
            self.assertEqual(bool(mobtrace.fight_round(b)), want, b)

    def test_the_line(self):
        b = body({"Owenheal": {"combat": True, "attacked": True,
                               "attackers": [{"id": "50", "seen": True}, {"id": "51", "seen": False}]},
                  "Owentank": {"ok": False, "combat": None, "attacked": None}},
                 mobs=[mob({"id": "2137", "name": "Owenheal"}, "Owenheal", seen_by={"Owentank": 9.0, "Owenheal": 3.0}),
                       {**mob({"id": "999", "name": "Boar"}, None, pos=None), "id": "52", "name": "Gnome"}])
        ln = mobtrace.line(b)
        self.assertEqual((ln["t"], ln["ts"], ln["seq"]), ("2026-12-11T07:04:00.00Z", 1000.0, 7))
        self.assertEqual(ln["mobs"][0], {"id": "50", "name": "Dark Iron Agent", "target": "2137",
                                         "target_name": "Owenheal", "attacking": "Owenheal", "pos": True, "hp_pct": 80,
                                         "seen_by": ["Owenheal", "Owentank"], "nearest": "Owenheal"})
        self.assertEqual(ln["mobs"][1], {"id": "52", "name": "Gnome", "target": "999", "attacking": None,
                                         "pos": False, "hp_pct": 80, "seen_by": ["Owenheal"], "nearest": "Owenheal"},
                         "no target_name for a target that is no member")
        self.assertEqual(ln["members"]["Owenheal"], {"combat": True, "attacked": True, "attackers": ["50", "51"],
                                                     "unseen": ["51"]})
        self.assertEqual(ln["members"]["Owentank"], {"combat": None, "attacked": None, "attackers": [], "unseen": [],
                                                     "ok": False})


class Rotation(unittest.TestCase):
    def test_rotates_past_max_bytes_keeping_one_previous_file(self):
        d = Path(tempfile.mkdtemp())
        tr = mobtrace.Trace(d, max_bytes=600)
        fight = body({"Owenheal": {"combat": True}}, mobs=[mob({"id": "2137", "name": "Owenheal"}, "Owenheal")])
        sizes = []
        for i in range(12):
            fight["seq"] = i
            self.assertIs(tr.write(fight), True)
            sizes.append((d / mobtrace.FILE).stat().st_size)
        self.assertTrue(all(s < 600 + 400 for s in sizes), sizes)
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["mobtrace.1.jsonl", "mobtrace.jsonl"])
        prev = [json.loads(x)["seq"] for x in (d / mobtrace.PREV).read_text(encoding="utf-8").splitlines()]
        cur = [json.loads(x)["seq"] for x in (d / mobtrace.FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(prev + cur, list(range(prev[0], 12)), "the previous file, then the current one, no gap")
        self.assertGreater(prev[0], 0, "the file before the previous one is gone")
        self.assertGreaterEqual((d / mobtrace.PREV).stat().st_size, 600)

    def test_a_rotation_that_fails_still_writes_the_line(self):
        d = Path(tempfile.mkdtemp())
        tr = mobtrace.Trace(d, max_bytes=10)
        fight = body({"Owenheal": {"combat": True}})
        tr.write(fight)
        with mock.patch("collector.mobtrace.os.replace", side_effect=PermissionError("held open")):
            self.assertIs(tr.write(fight), True)
        self.assertEqual(len((d / mobtrace.FILE).read_text(encoding="utf-8").splitlines()), 2)

    def test_the_default_cap_is_50_mb(self):
        """review-spot-trail-cd-20261211 item 5: 50 MB and one rotated file (was 20 MB)."""
        self.assertEqual(mobtrace.MAX_BYTES, 50 * 1024 * 1024)
        self.assertEqual(mobtrace.Trace(tempfile.mkdtemp()).max_bytes, 50 * 1024 * 1024)

    def test_a_write_error_is_returned_not_raised(self):
        d = Path(tempfile.mkdtemp())
        (d / mobtrace.FILE).mkdir()                        # cannot be opened for appending
        tr = mobtrace.Trace(d)
        self.assertIs(tr.write(body({"Owenheal": {"combat": True}})), False)
        self.assertTrue(tr.error)
        self.assertIsNone(tr.write(body()), "no fight: nothing to write, no error")
        self.assertIs(tr.write({"members": None}), False, "a broken record: also only False")


def marks_file(d, name, marks, ts=1000.0):
    """A guard's marks file as decide/marks.py writes it."""
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"schema": 1, "self": name, "ts": ts, "marks": marks}), encoding="utf-8")


class Rows(unittest.TestCase):
    """Which record mobs get a row (review-spot-trail-cd-20261211 item 5): a target, attacking, a mark, or within 50 yd
    of a member (a viewer's distance or a member's position); the far idle critters are left out and counted."""

    def rec(self, *mobs, heal=(0.0, 0.0, 0.0), tank=None):
        b = body({"Owenheal": {"combat": True, "pos": list(heal) if heal else None},
                  "Owentank": {"pos": list(tank) if tank else None}}, mobs=mobs)
        return b

    @staticmethod
    def far(mid, d, **kw):
        """An idle mob d yd east of (0, 0, 0), seen by Owentank at d (or as kw say)."""
        x = {**mob(pos=(d, 0, 0), seen_by={"Owentank": d}), "id": mid, "name": f"Critter {mid}"}
        x.update(kw)
        return x

    def ids(self, ln):
        return [m["id"] for m in ln["mobs"]]

    def test_a_far_idle_critter_is_left_out_and_counted(self):
        ln = mobtrace.line(self.rec(self.far("1", 60.0), self.far("2", 10.0)))
        self.assertEqual((self.ids(ln), ln["far_mobs"]), (["2"], 1))
        self.assertNotIn("far_mobs", mobtrace.line(self.rec(self.far("2", 10.0))), "none left out: no far_mobs")

    def test_50_yd_itself_is_near(self):
        for d, want in ((49.9, ["1"]), (50.0, ["1"]), (50.1, [])):
            self.assertEqual(self.ids(mobtrace.line(self.rec(self.far("1", d), heal=None))), want, d)
            x = self.far("1", d, seen_by={"Owentank": 99.0})
            self.assertEqual(self.ids(mobtrace.line(self.rec(x))), want, f"{d}: by Owenheal's position")

    def test_a_viewer_near_or_a_member_near(self):
        x = self.far("1", 70.0, seen_by={"Owentank": 70.0, "Owenblade": 45.0})
        self.assertEqual(self.ids(mobtrace.line(self.rec(x, heal=None))), ["1"], "one viewer 45 yd off")
        x = self.far("1", 70.0, seen_by={"Owentank": 70.0})
        self.assertEqual(self.ids(mobtrace.line(self.rec(x, heal=(30, 0, 0)))), ["1"],
                         "Owenheal does not see it (line of sight) but stands 40 yd from it")
        self.assertEqual(self.ids(mobtrace.line(self.rec(x, heal=(30, 0, 0), tank=None))), ["1"])
        self.assertEqual(self.ids(mobtrace.line(self.rec(x, heal=None, tank=(0, 0, 0)))), [], "70 yd from both")
        x = self.far("1", 70.0, seen_by={"Owentank": None}, pos=None)
        self.assertEqual(self.ids(mobtrace.line(self.rec(x))), [], "no position, no distance: far")

    def test_a_target_attacking_or_a_mark_keeps_a_far_mob(self):
        tgt = self.far("1", 80.0, target={"id": "999", "name": "Boar"})
        att = self.far("2", 80.0, attacking="Owenheal")
        marked = self.far("3", 80.0)
        idle = self.far("4", 80.0)
        ln = mobtrace.line(self.rec(tgt, att, marked, idle), marks={"sheep": {"3": 1010.0}})
        self.assertEqual((self.ids(ln), ln["far_mobs"]), (["1", "2", "3"], 1))
        self.assertEqual(ln["mobs"][2]["marks"], {"sheep": 10.0})

    def test_fight_round_still_judges_every_record_mob(self):
        """A round whose only mob with a target is far still is a fight round, and that mob has its row."""
        b = body(mobs=[self.far("1", 90.0, target={"id": "999", "name": "Boar"})])
        self.assertTrue(mobtrace.fight_round(b))
        self.assertEqual(self.ids(mobtrace.line(b)), ["1"])

    def test_the_line_shrinks_in_the_open_world(self):
        """35 idle critters 55-90 yd out and 3 mobs in the fight: the line keeps the 3 (~1 KB instead of ~6 KB)."""
        critters = [self.far(str(100 + i), 55.0 + i) for i in range(35)]
        fight = [{**mob({"id": "2137", "name": "Owenheal"}, "Owenheal"), "id": str(k)} for k in (1, 2, 3)]
        ln = mobtrace.line(self.rec(*fight, *critters))
        self.assertEqual((len(ln["mobs"]), ln["far_mobs"]), (3, 35))
        self.assertLess(len(json.dumps(ln, separators=(",", ":"))), 1200)


class Marks(unittest.TestCase):
    """The live guards' marks per mob (review-spot-trail-cd-20261211 item 4: the rogue's protect_plan and the
    paladin's rescue_target pass over a sheeped / gouged mob, and the record does not show that)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.marks = self.root / "data" / "marks"
        self.logs = self.root / "logs"
        self.fight = body({"Owenheal": {"combat": True}},
                          mobs=[mob({"id": "2137", "name": "Owenheal"}, "Owenheal"), {**mob(), "id": "60", "name": "Gnome"}])

    def written(self, tr):
        self.assertIs(tr.write(self.fight), True)
        return json.loads((self.logs / mobtrace.FILE).read_text(encoding="utf-8").splitlines()[-1])

    def test_marks_per_mob_merged_live_only_expired_dropped(self):
        marks_file(self.marks, "Owenfrost", {"sheep": {"50": 1006.3}})
        marks_file(self.marks, "Owenblade", {"gouge": {"50": 1002.0}, "stun": {"60": 999.0}})
        marks_file(self.marks, "Owenlight", {"stun": {"50": 1003.0}, "sheep": {"50": 1004.0}, "focus": {"60": 1000.0}})
        marks_file(self.root / "data" / "marks-dry", "Owenheal", {"dot": {"60": 1010.0}, "sheep": {"50": 1009.0}})
        ln = self.written(mobtrace.Trace(self.logs, marks_dir=self.marks))
        self.assertEqual(ln["mobs"][0]["marks"], {"gouge": 2.0, "sheep": 6.3, "stun": 3.0},
                         "seconds left at the round's ts; the later sheep of two guards; not the dry-run sheep")
        self.assertNotIn("marks", ln["mobs"][1], "an expired stun, a focus ending now, a dry-run guard's dot: none")
        self.assertNotIn("marks_error", ln)

    def test_judged_at_the_rounds_ts(self):
        marks_file(self.marks, "Owenfrost", {"sheep": {"50": 1005.0}})
        tr = mobtrace.Trace(self.logs, marks_dir=self.marks)
        self.fight["ts"] = 1004.0
        self.assertEqual(self.written(tr)["mobs"][0]["marks"], {"sheep": 1.0})
        self.fight["ts"] = 1005.0
        self.assertNotIn("marks", self.written(tr)["mobs"][0])

    def test_without_a_marks_dir_no_marks(self):
        marks_file(self.marks, "Owenfrost", {"sheep": {"50": 1005.0}})
        ln = self.written(mobtrace.Trace(self.logs))
        self.assertNotIn("marks", ln["mobs"][0])
        self.assertNotIn("marks_error", ln)

    def test_no_marks_files_no_marks_no_error(self):
        ln = self.written(mobtrace.Trace(self.logs, marks_dir=self.marks))   # data/marks does not exist
        self.assertNotIn("marks", ln["mobs"][0])
        self.assertNotIn("marks_error", ln)

    def test_a_bad_file_is_named_and_the_others_kept(self):
        marks_file(self.marks, "Owenfrost", {"sheep": {"50": 1005.0}})
        (self.marks / "Owenlight.json").write_text("not json", encoding="utf-8")
        ln = self.written(mobtrace.Trace(self.logs, marks_dir=self.marks))
        self.assertEqual(ln["mobs"][0]["marks"], {"sheep": 5.0})
        self.assertTrue(ln["marks_error"].startswith("Owenlight.json: "), ln["marks_error"])

    def test_the_read_failing_writes_the_line_without_marks(self):
        marks_file(self.marks, "Owenfrost", {"sheep": {"50": 1005.0}})
        tr = mobtrace.Trace(self.logs, marks_dir=self.marks)
        with mock.patch("decide.marks.read_all", side_effect=RuntimeError("boom")):
            ln = self.written(tr)
        self.assertEqual(ln["marks_error"], "RuntimeError: boom")
        self.assertNotIn("marks", ln["mobs"][0])
        self.assertEqual((ln["mobs"][0]["attacking"], ln["members"]["Owenheal"]["combat"]), ("Owenheal", True),
                         "the rest of the line as always")
        self.assertIsNone(tr.error, "not a failed write")


class InTheCollector(Base):
    """The collector writes the line after the snapshot, in fight rounds only, into its own log_dir."""

    def trace(self):
        p = self.tmp / "logs" / "mobtrace.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def fight(self):
        look = a_look([agent({"id": "you", "name": "you"})])
        look["self"]["combat"] = True
        self.world["look"]["wow_owenzc"] = look          # Owenheal: the agent's target is "you"

    def test_out_of_a_fight_no_line(self):
        self.world["look"]["wow_owenzb"] = a_look([agent()])
        self.c.round()
        self.assertEqual(self.trace(), [])
        self.assertFalse((self.tmp / "logs" / "mobtrace.jsonl").exists())

    def test_a_fight_round_one_line_with_the_record_fields(self):
        self.fight()
        rec = self.c.round()
        (ln,) = self.trace()
        self.assertEqual((ln["seq"], ln["ts"], ln["t"]), (rec["seq"], rec["ts"], rec["time"]))
        (m,) = ln["mobs"]
        self.assertEqual((m["id"], m["target"], m["target_name"], m["attacking"], m["pos"], m["hp_pct"], m["seen_by"],
                          m["nearest"]), ("50", "2137", "Owenheal", "Owenheal", True, 80, ["Owenheal"], "Owenheal"))
        self.assertEqual(ln["members"]["Owenheal"], {"combat": True, "attacked": True, "attackers": ["50"], "unseen": []})
        self.c.round()
        self.assertEqual(len(self.trace()), 2, "one line a round")
        self.c.summary(force=True)
        s = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
             if '"summary"' in x][-1]["summary"]
        self.assertEqual(s["mobtrace"], {"lines": 2, "failed": 0})

    def test_a_minute_without_a_fight_has_no_mobtrace_in_its_summary(self):
        self.c.round()
        self.c.summary(force=True)
        s = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
             if '"summary"' in x][-1]["summary"]
        self.assertNotIn("mobtrace", s)

    def test_a_write_that_fails_leaves_the_round_as_it_was(self):
        self.fight()
        ref = self.c.round()
        (self.tmp / "logs" / "mobtrace.jsonl").unlink()
        (self.tmp / "logs" / "mobtrace.jsonl").mkdir()     # cannot be opened for appending
        rec = self.c.round()
        self.assertEqual((rec["seq"], rec["mobs"][0]["attacking"]), (ref["seq"] + 1, "Owenheal"))
        on_disk = json.loads((self.tmp / "data" / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["seq"], rec["seq"], "the snapshot was written")
        self.assertEqual(self.c.stats["rounds"], 2, "the round counted as always")
        with mock.patch.object(self.c.trace, "write", side_effect=RuntimeError("bug")):
            rec = self.c.round()                           # even an exception the trace did not catch itself
        self.assertEqual(json.loads((self.tmp / "data" / "snapshot.json").read_text(encoding="utf-8"))["seq"], rec["seq"])
        self.c.summary(force=True)
        s = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
             if '"summary"' in x][-1]["summary"]
        self.assertEqual((s["mobtrace"]["lines"], s["mobtrace"]["failed"]), (1, 2))
        self.assertIn("RuntimeError: bug", s["mobtrace"]["error"])

    def test_written_into_the_collectors_log_dir(self):
        self.assertEqual(self.c.trace.path, self.tmp / "logs" / "mobtrace.jsonl")

    def test_the_marks_next_to_its_snapshot(self):
        """data/marks beside data/snapshot.json (the live guards' directory), never data/marks-dry."""
        self.assertEqual(self.c.trace.marks_dir, self.tmp / "data" / "marks")
        self.fight()
        marks_file(self.tmp / "data" / "marks", "Owenfrost", {"sheep": {"50": self.clock.t + 30}})
        marks_file(self.tmp / "data" / "marks-dry", "Owenblade", {"gouge": {"50": self.clock.t + 30}})
        rec = self.c.round()
        (ln,) = self.trace()
        m = ln["mobs"][0]
        self.assertEqual(sorted(m["marks"]), ["sheep"])
        self.assertTrue(0 < m["marks"]["sheep"] <= 30, m["marks"])
        self.assertNotIn("marks", rec["mobs"][0], "the record is not touched")

    def test_a_marks_read_failure_leaves_the_round_as_it_was(self):
        self.fight()
        marks_file(self.tmp / "data" / "marks", "Owenfrost", {"sheep": {"50": self.clock.t + 30}})
        with mock.patch("decide.marks.read_all", side_effect=OSError("disk")):
            rec = self.c.round()
        on_disk = json.loads((self.tmp / "data" / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual((on_disk["seq"], rec["mobs"][0]["attacking"]), (rec["seq"], "Owenheal"))
        (ln,) = self.trace()
        self.assertEqual(ln["marks_error"], "OSError: disk")
        self.c.summary(force=True)
        s = [json.loads(x) for x in (self.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
             if '"summary"' in x][-1]["summary"]
        self.assertEqual(s["mobtrace"], {"lines": 1, "failed": 0}, "the line was written")


def load_script():
    here = Path(__file__).resolve().parents[2] / "scripts" / "mobtrace.py"
    spec = importlib.util.spec_from_file_location("mobtrace_script_under_test", here)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Script(unittest.TestCase):
    """scripts/mobtrace.py: the flicker of 2026-12-11 07:04 as it would show."""

    def setUp(self):
        self.logs = Path(tempfile.mkdtemp())
        self.mod = load_script()
        base = self.mod.epoch("2026-12-11T07:04:00Z")
        rows = []
        for i in range(6):
            on_heal = i % 2 == 0                               # the target flips every round
            m = mob({"id": "2137", "name": "Owenheal"} if on_heal else {"id": "2136", "name": "Owentank"},
                    "Owenheal" if on_heal else "Owentank", pos=None if i == 3 else (1, 2, 3))
            b = body({"Owenheal": {"combat": True, "attacked": on_heal,
                                   "attackers": [{"id": "50", "seen": True}] if on_heal else []}},
                     mobs=[m] + ([] if i == 4 else [{**mob(), "id": "60", "name": "Bystander"}]))
            b.update(ts=base + i, seq=i, time=f"2026-12-11T07:04:0{i}.00Z")
            # a sheep on the agent in rounds 2-3; round 5's marks could not all be read
            rows.append(json.dumps(mobtrace.line(b, {"sheep": {"50": base + 8}} if i in (2, 3) else None,
                                                 "Owenlight.json: ValueError: bad" if i == 5 else None)))
        (self.logs / "mobtrace.1.jsonl").write_text("\n".join(rows[:3]) + "\n", encoding="utf-8")
        (self.logs / "mobtrace.jsonl").write_text("\n".join(rows[3:]) + "\nnot json\n", encoding="utf-8")

    def run_main(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.mod.main(["--logs", str(self.logs), *args]), 0)
        return buf.getvalue()

    def test_the_flicker_of_one_mob(self):
        out = self.run_main("--since", "2026-12-11T07:04", "--until", "2026-12-11T07:04:05Z", "--mob", "agent")
        self.assertIn("6 rounds 07:04:00.00 - 07:04:05.00 UTC", out)
        self.assertIn("mob 50 Dark Iron Agent", out)
        self.assertNotIn("Bystander", out)
        rows = [x for x in out.splitlines() if x.startswith("  07:04:")]
        self.assertEqual(len(rows), 6)
        self.assertIn("target=Owenheal", rows[0])
        self.assertIn("target=Owentank    * attacking=Owentank  *", rows[1])
        self.assertIn("pos=-*", rows[3])
        self.assertIn("changes: target 5, attacking 5, pos 2, seen_by 0, marks 2, missing rounds 0", out)
        self.assertTrue(rows[1].endswith("marks=-"), rows[1])
        self.assertTrue(rows[2].endswith("marks=sheep 6.0s*"), rows[2])
        self.assertTrue(rows[3].endswith("marks=sheep 5.0s"), rows[3] + "|: the seconds tick, the kinds stay")
        self.assertTrue(rows[4].endswith("marks=-*"), rows[4])
        self.assertIn("marks not all read in 1 rounds (the last: Owenlight.json: ValueError: bad)", out)

    def test_both_files_older_first_and_the_time_window(self):
        out = self.run_main("--since", "2026-12-11 07:04:02", "--until", "2026-12-11T07:04:03", "--mob", "50")
        rows = [x for x in out.splitlines() if x.startswith("  07:04:")]
        self.assertEqual([r.split()[0] for r in rows], ["07:04:02.00", "07:04:03.00"], "one from each file")

    def test_a_round_the_mob_is_missing_and_the_member(self):
        out = self.run_main("--mob", "Bystander", "--member", "Owenheal")
        self.assertIn("(not in this round's line)", out)
        self.assertIn("missing rounds 1", out)
        mem = out.split("member Owenheal")[1].split("mob ")[0]
        self.assertIn("combat=Y attacked=Y attackers=50", mem)
        self.assertIn("attacked=-", mem)
        self.assertIn("  *", mem, "its row changes are marked")

    def test_member_alone_shows_the_mobs_on_it(self):
        out = self.run_main("--member", "Owenheal")
        self.assertIn("mob 50 Dark Iron Agent", out)
        self.assertNotIn("Bystander", out, "never on Owenheal")

    def test_nothing_in_that_time(self):
        out = self.run_main("--since", "2026-12-12T00:00")
        self.assertIn("no trace lines", out)

    def extra(self, *seqs):
        """Trace lines of later rounds (seq = i, ts = 07:04:00 + i)."""
        base = self.mod.epoch("2026-12-11T07:04:00Z")
        out = []
        for i in seqs:
            b = body({"Owenheal": {"combat": True}}, mobs=[mob({"id": "2137", "name": "Owenheal"}, "Owenheal")])
            b.update(ts=base + i, seq=i)
            out.append(json.dumps(mobtrace.line(b)))
        return "\n".join(out) + "\n"

    def rotating(self, every_try):
        """The script's file read, with the collector rotating right after the first read (every_try: the first read of
        every try): the current file becomes mobtrace.1.jsonl (the one before is dropped), a new one has 2 more rounds."""
        orig, calls, nxt = self.mod._text, [0], [6]
        cur, prev = self.logs / "mobtrace.jsonl", self.logs / "mobtrace.1.jsonl"

        def text(p):
            out = orig(p)
            calls[0] += 1
            if calls[0] == 1 or (every_try and calls[0] % 2 == 1):
                os.replace(cur, prev)
                cur.write_text(self.extra(nxt[0], nxt[0] + 1), encoding="utf-8")
                nxt[0] += 2
            return out
        return mock.patch.object(self.mod, "_text", text)

    @staticmethod
    def seqs(lines):
        return [r["seq"] for r in lines]

    def test_a_rotation_between_the_two_reads_misses_no_file(self):
        """review-spot-trail-cd-20261211 item 6: the current file (3-5) is read, then rotated to .1 (the old .1, 0-2,
        is gone) and a new one (6, 7) begins: 3-5 are there, read once, and the new file too (read again)."""
        with self.rotating(every_try=False):
            got = self.seqs(self.mod.read(self.logs))
        self.assertEqual(got, [3, 4, 5, 6, 7])

    def test_rotating_on_every_try_still_keeps_the_file_now_in_dot_1(self):
        """Rotated after the first read of each of the TRIES tries: the last try read the current file (8, 9), which
        is mobtrace.1.jsonl at the end; it is there, once (the other order read the old .1 and the new current file
        and missed it)."""
        with self.rotating(every_try=True):
            got = self.seqs(self.mod.read(self.logs))
        self.assertEqual(self.mod.TRIES, 3)
        at_end = [json.loads(x)["seq"] for x in (self.logs / "mobtrace.1.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(at_end, [8, 9])
        self.assertEqual(got, [8, 9], "the current file of the last try, read twice, listed once")

    def test_the_current_file_is_read_first(self):
        names = []
        orig = self.mod._text

        def text(p):
            names.append(p.name)
            return orig(p)
        with mock.patch.object(self.mod, "_text", text):
            self.mod.read(self.logs)
        self.assertEqual(names, ["mobtrace.jsonl", "mobtrace.1.jsonl"], "nothing changed: one try")

    def test_no_files(self):
        out = self.mod.report(self.mod.read(Path(tempfile.mkdtemp())))
        self.assertEqual(len(out), 1)


if __name__ == "__main__":
    unittest.main()
