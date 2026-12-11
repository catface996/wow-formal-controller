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

    def test_the_default_cap_is_20_mb(self):
        self.assertEqual(mobtrace.MAX_BYTES, 20 * 1024 * 1024)
        self.assertEqual(mobtrace.Trace(tempfile.mkdtemp()).max_bytes, 20 * 1024 * 1024)

    def test_a_write_error_is_returned_not_raised(self):
        d = Path(tempfile.mkdtemp())
        (d / mobtrace.FILE).mkdir()                        # cannot be opened for appending
        tr = mobtrace.Trace(d)
        self.assertIs(tr.write(body({"Owenheal": {"combat": True}})), False)
        self.assertTrue(tr.error)
        self.assertIsNone(tr.write(body()), "no fight: nothing to write, no error")
        self.assertIs(tr.write({"members": None}), False, "a broken record: also only False")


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
            rows.append(json.dumps(mobtrace.line(b)))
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
        self.assertIn("changes: target 5, attacking 5, pos 2, seen_by 0, missing rounds 0", out)

    def test_both_files_older_first_and_the_time_window(self):
        out = self.run_main("--since", "2026-12-11 07:04:02", "--until", "2026-12-11T07:04:03", "--mob", "50")
        rows = [x for x in out.splitlines() if x.startswith("  07:04:")]
        self.assertEqual([r.split()[0] for r in rows], ["07:04:02.00", "07:04:03.00"], "one from each file")

    def test_a_round_the_mob_is_missing_and_the_member(self):
        out = self.run_main("--mob", "Bystander", "--member", "Owenheal")
        self.assertIn("(not in the record)", out)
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

    def test_no_files(self):
        out = self.mod.report(self.mod.read(Path(tempfile.mkdtemp())))
        self.assertEqual(len(out), 1)


if __name__ == "__main__":
    unittest.main()
