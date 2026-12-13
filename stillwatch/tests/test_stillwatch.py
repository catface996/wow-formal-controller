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


def run(w, t0, t1, step=5.0, make=None, lm=None, loot=None, quests=None, waits=None):
    """Ticks from t0 to t1 -> every alarm."""
    out, t = [], t0
    while t <= t1:
        out += w.judge(t, make(t) if make else snap(t), lm, loot, quests or {}, {}, waits)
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


class IntentionalWait(unittest.TestCase):
    """wow commander msg_a61b06b33905: a maintenance window or a manual hold is no stillness up to 2x its length."""
    MT = {"maintenance": {"start": 0.0, "expect_min": 5, "why": "重启守护"}}

    def test_maintenance_holds_the_still_alarm(self):
        w = core.Watch()
        self.assertEqual(run(w, 0, 600, waits=self.MT), [], "10 min = 2 x 5 min: still within")
        self.assertIn("维护：重启守护", w.waiting["Owentank"])

    def test_past_twice_the_length_it_alarms_at_once_and_says_why(self):
        w = core.Watch()
        run(w, 0, 600, waits=self.MT)
        got = run(w, 605, 605, waits=self.MT)
        self.assertEqual([a["kind"] for a in got], ["still"], "the still time counts from where they stopped")
        d = got[0]["detail"]["Owenheal"]
        self.assertGreaterEqual(d["still_s"], 600)
        self.assertEqual(d["wait_over"], [{"why": "维护：重启守护", "expect_min": 5.0}])
        self.assertIn("有意等待超时：维护：重启守护，预计 5 分钟，已超过 2 倍", core.text(got[0]))

    def test_marker_removed_then_normal_rules(self):
        w = core.Watch()
        run(w, 0, 120, waits=self.MT)
        got = run(w, 125, 300)
        self.assertEqual(len(got), 1, "marker gone: the still time since they stopped (0 s) counts")
        self.assertEqual(got[0]["detail"]["Owentank"]["wait_over"], [])

    def test_a_manual_hold_holds_only_its_member(self):
        w = core.Watch()
        waits = {"manual": {"Owenheal": {"set": 0.0, "until": 300.0}}}
        got = run(w, 0, 400, waits=waits)
        self.assertEqual(len(got), 1)
        self.assertNotIn("Owenheal", got[0]["members"])
        self.assertIn("Owentank", got[0]["members"])
        self.assertIn("人工接管", w.waiting["Owenheal"])
        got = run(w, 405, 605, waits=waits)
        self.assertEqual([a["members"] for a in got], [["Owenheal"]], "past 2 x 5 min: alarmed")

    def test_an_old_expired_hold_is_not_mentioned(self):
        w = core.Watch()
        waits = {"manual": {n: {"set": -20000.0, "until": -19700.0} for n in core.MEMBERS}}
        got = run(w, 0, 200, waits=waits)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["detail"]["Owentank"]["wait_over"], [], "a hold from hours ago: no part of this")

    def test_bad_records_and_the_cap(self):
        self.assertIsNone(core.wait_of({"start": "x"}, "maintenance"))
        self.assertIsNone(core.wait_of({"set": 10, "until": 5}, "manual"))
        self.assertEqual(core.wait_of({"start": 0}, "maintenance")["expect_s"], core.WAIT_DEFAULT_MIN * 60)
        self.assertEqual(core.wait_of({"start": 0, "expect_min": 9999}, "maintenance")["expect_s"],
                         core.WAIT_MAX_MIN * 60)

    def test_a_death_is_still_an_alarm(self):
        w = core.Watch()
        got = run(w, 0, 30, waits=self.MT, make=lambda t: snap(t, Owenheal={"life": "dead"}))
        self.assertEqual([a["kind"] for a in got], ["dead"])

    def test_maintenance_holds_the_longmove_stopped_alarm(self):
        lm = {"phase": "stopped", "why": "停止（请求）", "events": [{"event": "stop", "seq": 3, "t": 0.0}]}
        fight = lambda t: snap(t, **{n: {"combat": True} for n in core.MEMBERS})  # noqa: E731
        w = core.Watch()
        self.assertEqual(run(w, 0, 600, lm=lm, make=fight, waits=self.MT), [])
        self.assertEqual([a["kind"] for a in run(w, 605, 605, lm=lm, make=fight, waits=self.MT)],
                         ["longmove_stopped"])

    def test_the_marker_cli(self):
        from stillwatch import maint
        d = Path(tempfile.mkdtemp())
        rec = maint.on(5, "重启守护", now=100.0, root=d)
        self.assertEqual(maint.show(d), rec)
        self.assertEqual(core.wait_of(rec, "maintenance")["end"], 100.0 + 600.0)
        maint.off(d)
        self.assertIsNone(maint.show(d))


class Grind(unittest.TestCase):
    """wow commander msg_ec97549c1082: grind at work is a reason (still and the long move stopped); stuck 3 min is not."""
    LM = {"phase": "stopped", "why": "停止（请求）", "events": [{"event": "stop", "seq": 4, "t": 0.0}]}

    def ticks(self, w, t0, t1, grind):
        out, t = [], t0
        while t <= t1:
            out += w.judge(t, snap(t), self.LM, None, {}, {}, None, grind(t))
            t += 5.0
        return out

    def test_at_work_no_alarm(self):
        w = core.Watch()
        got = self.ticks(w, 0, 900, lambda t: {"alive": True, "last_t": t - 20})
        self.assertEqual(got, [])
        self.assertIn("grind 刷怪中", w.reason["Owentank"])

    def test_stuck_three_minutes_the_alarms_go(self):
        w = core.Watch()
        got = self.ticks(w, 0, 700, lambda t: {"alive": True, "last_t": 0.0})
        kinds = [a["kind"] for a in got]
        self.assertIn("still", kinds)
        self.assertIn("longmove_stopped", kinds)
        still = [a for a in got if a["kind"] == "still"][0]
        self.assertGreaterEqual(still["detail"]["Owentank"]["still_s"], 180)

    def test_the_longmove_stop_counts_from_grinds_last_work(self):
        w = core.Watch()
        self.assertEqual(self.ticks(w, 0, 600, lambda t: {"alive": True, "last_t": t}), [])
        got = self.ticks(w, 605, 880, lambda t: {"alive": False, "last_t": None})
        self.assertFalse([a for a in got if a["kind"] == "longmove_stopped"], "275 s after grind ended: not yet")
        got = self.ticks(w, 885, 920, lambda t: {"alive": False, "last_t": None})
        self.assertEqual([a["kind"] for a in got if a["kind"] == "longmove_stopped"], ["longmove_stopped"])

    def test_a_log_without_the_process_is_no_reason(self):
        w = core.Watch()
        got = self.ticks(w, 0, 300, lambda t: {"alive": False, "last_t": t})
        self.assertIn("still", [a["kind"] for a in got])

    def test_the_log_reader(self):
        d = Path(tempfile.mkdtemp())
        log = d / "grind.jsonl"
        log.write_text('{"t": "2026-12-13T10:34:38.61Z", "pull": "attack"}\n', encoding="utf-8")
        self.assertEqual(runner.grind_last(log), 1797158078.0)
        with open(log, "a", encoding="utf-8") as f:
            f.write('{"t": "2026-12-13T10:34:57.25Z", "stopped": "停止文件"}\n')
        self.assertIsNone(runner.grind_last(log), "it ended")
        self.assertIsNone(runner.grind_last(d / "none.jsonl"))
        self.assertIn(runner.grind_alive(), (True, False))


class Unreadable(unittest.TestCase):
    """wow commander msg_aa15907a3f19: 11:33 the gateway's 502, then every member "not in world"."""
    LM = {"phase": "stopped", "why": "x", "events": [{"event": "stop", "seq": 4, "t": 0.0}]}

    def down(self, t):
        return snap(t, **{n: {"ok": False, "error": "look: not in world — enter_world first"} for n in core.MEMBERS})

    def test_one_alarm_no_still_or_longmove_alarm_then_back(self):
        w = core.Watch()
        got = []
        t = 0.0
        while t <= 900:
            got += w.judge(t, self.down(t), self.LM, None, {}, {})
            t += 5
        self.assertEqual([a["kind"] for a in got], ["unreadable"])
        self.assertIn("python3 -m collector.reenter", core.text(got[0]))
        self.assertIn("都是：look: not in world", core.text(got[0]))
        back = w.judge(905, snap(905), self.LM, None, {}, {})
        self.assertEqual([a["kind"] for a in back], ["readable"])
        got = run(w, 910, 1080, lm=self.LM)
        self.assertEqual(got, [], "the still and the long move's times start again at 905")
        got = run(w, 1085, 1300, lm=self.LM)
        self.assertIn("still", [a["kind"] for a in got])

    def test_a_short_gap_no_alarm(self):
        w = core.Watch()
        got = []
        for t in range(0, 100, 5):
            got += w.judge(float(t), self.down(float(t)), None, None, {}, {})
        got += w.judge(100.0, snap(100.0), None, None, {}, {})
        self.assertEqual(got, [])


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
                          log_path=d / "stillwatch.jsonl", data=d, grind=lambda: {"alive": False, "last_t": None})
        for _ in range(80):                      # 400 s
            r.tick()
            t["now"] += 5
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0][0].startswith("[stillwatch] 静止检测："))
        lines = (d / "stillwatch.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any('"alarm": "still"' in x for x in lines))
        self.assertTrue(any('"notify": "sent"' in x for x in lines))
        del files

    def test_the_runner_reads_the_marker_and_the_manual_holds(self):
        t = {"now": 1000.0}
        sent = []
        d = Path(tempfile.mkdtemp())
        files = {"maintenance.json": {"start": 1000.0, "expect_min": 5}}

        def read(p):
            if p.name == "snapshot.json":
                return snap(t["now"])
            return files.get(p.name)
        r = runner.Runner(cfg={"min_gap_s": 300, "notify_to": "x"}, clock=lambda: t["now"], read=read,
                          http=lambda url: None, send=lambda s, b: sent.append((s, b)) or True,
                          log_path=d / "stillwatch.jsonl", data=d, run=d,
                          grind=lambda: {"alive": False, "last_t": None})
        for _ in range(80):                      # 400 s within the 5 min window (x2)
            r.tick()
            t["now"] += 5
        self.assertEqual(sent, [])

    def test_no_game_call_in_the_package(self):
        src = "".join(p.read_text(encoding="utf-8") for p in Path(core.__file__).parent.glob("*.py"))
        for bad in ("mcp", ".call(", "Client(", "move_to"):
            self.assertNotIn(bad, src)

    def test_the_tick_never_sleeps_over_5_s(self):
        self.assertLessEqual(runner.TICK_S, 5.0)


if __name__ == "__main__":
    unittest.main()
