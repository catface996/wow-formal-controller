"""stillwatch (wow commander 2026-12-13 msg_fd89cb7e1b81): the still / dead / long-move-stopped alarms, their good
reasons, one alarm until things change, the message gap. Run from the project root:
python -m unittest discover -s stillwatch/tests -t ."""
import tempfile
import unittest
from pathlib import Path

from stillwatch import __main__ as runner
from stillwatch import core


def member(pos=(0.0, 0.0, 0.0), **kw):
    return dict({"ok": True, "life": "alive", "map": 1, "zone": "Darkshore", "pos": list(pos), "combat": False,
                 "attacked": False, "auras": [], "flying": False, "transport": False}, **kw)


def snap(t, **over):
    ms = {n: member() for n in core.MEMBERS}
    for n, kw in over.items():
        ms[n] = member(**kw)
    return {"ts": t, "members": ms}


def run(w, t0, t1, step=5.0, make=None, lm=None, loot=None, quests=None):
    """Ticks from t0 to t1 -> every alarm."""
    out, t = [], t0
    while t <= t1:
        out += w.judge(t, make(t) if make else snap(t), lm, loot, quests or {}, {})
        t += step
    return out


class Still(unittest.TestCase):
    def test_three_minutes_still_is_one_party_alarm(self):
        w = core.Watch()
        got = run(w, 0, 300)
        self.assertEqual(len(got), 1)
        a = got[0]
        self.assertEqual((a["kind"], a["all"], sorted(a["members"])), ("still", True, sorted(core.MEMBERS)))
        self.assertGreaterEqual(a["detail"]["Owentank"]["still_s"], 180)
        self.assertIn("全队静止", core.text(a, {"phase": "stopped", "why": "停止（请求）"}))

    def test_moving_resets_and_alarms_again_later(self):
        w = core.Watch()
        self.assertEqual(len(run(w, 0, 200)), 1)
        got = run(w, 205, 205, make=lambda t: snap(t, Owentank={"pos": (10, 0, 0)}))
        self.assertEqual(got, [], "Owentank moved: re-armed; the others still alarmed already")
        got = run(w, 210, 400, make=lambda t: snap(t, Owentank={"pos": (10, 0, 0)}))
        self.assertEqual([a["members"] for a in got], [["Owentank"]])

    def test_a_small_shuffle_is_no_move(self):
        w = core.Watch()
        got = run(w, 0, 200, make=lambda t: snap(t, Owentank={"pos": ((t % 10) / 5.0, 0, 0)}))
        self.assertIn("Owentank", got[0]["members"])

    def test_good_reasons(self):
        for kw in ({"combat": True}, {"attacked": True}, {"flying": True}, {"transport": True},
                   {"auras": [{"name": "Drink"}]}):
            w = core.Watch()
            got = run(w, 0, 400, make=lambda t, kw=kw: snap(t, **{n: kw for n in core.MEMBERS}))
            self.assertEqual(got, [], kw)
        w = core.Watch()
        self.assertEqual(run(w, 0, 400, lm={"phase": "moving"}), [], "the long move moving: its own timeouts")
        w = core.Watch()
        self.assertEqual(run(w, 0, 400, loot={"status": "running"}), [])

    def test_a_reason_that_ends_counts_from_its_end(self):
        w = core.Watch()
        got = run(w, 0, 100, make=lambda t: snap(t, **{n: {"combat": True} for n in core.MEMBERS}))
        self.assertEqual(got, [])
        self.assertEqual(run(w, 105, 270), [], "170 s after the fight: not yet")
        got = run(w, 275, 300)
        self.assertEqual(len(got), 1)
        self.assertIn("战斗", got[0]["detail"]["Owentank"]["last_reason"])

    def test_a_quest_log_change_is_a_reason(self):
        w = core.Watch()
        q1 = {n: {"log": [{"quest": 1, "status": "complete"}]} for n in core.MEMBERS}
        q2 = {n: {"log": []} for n in core.MEMBERS}
        run(w, 0, 100, quests=q1)
        self.assertEqual(run(w, 105, 250, quests=q2), [], "handed in at 105 s: talking to an NPC")
        self.assertEqual(len(run(w, 255, 400, quests=q2)), 1)

    def test_a_one_tick_death_reading_is_no_alarm(self):
        w = core.Watch()
        got = run(w, 0, 0, make=lambda t: snap(t, Owenheal={"life": "dead"})) + run(w, 5, 30)
        self.assertEqual([a for a in got if a["kind"] == "dead"], [])

    def test_dead_once(self):
        w = core.Watch()
        got = run(w, 0, 30, make=lambda t: snap(t, Owenheal={"life": "dead"}))
        self.assertEqual([(a["kind"], a["members"]) for a in got], [("dead", ["Owenheal"])])

    def test_a_stale_snapshot_judges_nothing(self):
        w = core.Watch()
        self.assertEqual(run(w, 0, 400, make=lambda t: snap(t - 60)), [])


class Longmove(unittest.TestCase):
    def test_stopped_five_minutes_is_one_alarm_a_stop(self):
        w = core.Watch()
        lm = {"phase": "stopped", "why": "方向不对：…", "events": [{"event": "stop", "seq": 7, "t": 0.0}]}
        got = [a for a in run(w, 0, 400, lm=lm, make=lambda t: snap(t, **{n: {"combat": True} for n in core.MEMBERS}))]
        self.assertEqual([(a["kind"], a["why"]) for a in got], [("longmove_stopped", "方向不对：…")])
        self.assertIn("longmove 停下 5 分钟没有新动作", core.text(got[0]))
        lm2 = {"phase": "stopped", "why": "x", "events": [{"event": "stop", "seq": 9, "t": 500.0}]}
        got = run(w, 500, 850, lm=lm2, make=lambda t: snap(t, **{n: {"combat": True} for n in core.MEMBERS}))
        self.assertEqual(len([a for a in got if a["kind"] == "longmove_stopped"]), 1, "a new stop: again")

    def test_idle_or_arrived_is_no_alarm(self):
        w = core.Watch()
        for ph in ("idle", "arrived", "moving"):
            lm = {"phase": ph, "events": [{"event": "end", "seq": 1, "t": 0.0}]}
            self.assertFalse([a for a in run(w, 0, 400, lm=lm) if a["kind"] == "longmove_stopped"], ph)


class RunnerTests(unittest.TestCase):
    def test_messages_are_spaced_and_logged(self):
        t = {"now": 1000.0}
        sent = []
        d = Path(tempfile.mkdtemp())
        files = {d / "snapshot.json": None}

        def read(p):
            if p.name == "snapshot.json":
                return snap(t["now"])
            return None
        r = runner.Runner(cfg={"min_gap_s": 300, "notify_to": "x"}, clock=lambda: t["now"], read=read,
                          http=lambda url: None, send=lambda s, b: sent.append((s, b)) or True,
                          log_path=d / "stillwatch.jsonl", data=d)
        for _ in range(80):                      # 400 s
            r.tick()
            t["now"] += 5
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0][0].startswith("静止检测："))
        lines = (d / "stillwatch.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any('"alarm": "still"' in x for x in lines))
        self.assertTrue(any('"notify": "sent"' in x for x in lines))
        del files

    def test_no_game_call_in_the_package(self):
        src = "".join(p.read_text(encoding="utf-8") for p in Path(core.__file__).parent.glob("*.py"))
        for bad in ("mcp", ".call(", "Client(", "move_to"):
            self.assertNotIn(bad, src)

    def test_the_tick_never_sleeps_over_5_s(self):
        self.assertLessEqual(runner.TICK_S, 5.0)


if __name__ == "__main__":
    unittest.main()
