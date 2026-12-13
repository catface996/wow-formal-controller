"""longmove.http: the API's guards (JSON only, own page only, own Host), its pass-through to the walker, and that
state / stop answer while the walker's lock is held (a tick waiting for the game)."""
import http.client
import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from longmove.http import make_server, serve_in_thread


def no_snapshot():
    """A snapshot path with no file: Live's tests never read the project's data/snapshot.json (a running collector's
    backoff would pace their calls)."""
    import tempfile
    from pathlib import Path
    return Path(tempfile.mkdtemp()) / "snapshot.json"


class FakeWalker:
    def __init__(self):
        self.calls = []
        self.phase = "idle"
        self.seq = 0
        self.events = []

    def state(self):
        return {"phase": self.phase, "seq": self.seq}

    def make_plan(self, to, frm=None, avoid=None, **kw):
        self.calls.append(("plan", to) if frm is None and avoid is None and not kw else
                          ("plan", to, frm, avoid, kw) if kw else ("plan", to, frm, avoid))
        return {"ok": True, "segments": []}

    def check_start(self):
        return None

    def start(self, to, plan=None, avoid=None, **kw):
        self.calls.append(("start", to) if avoid is None and not kw else ("start", to, avoid, kw) if kw
                          else ("start", to, avoid))
        return {"ok": True}

    def request_stop(self, exit=False, how="exit"):
        self.calls.append(("stop", how) if exit else ("stop",))
        return {"ok": True, "phase": "stopping"}

    def teach(self, discovered, undiscovered):
        self.calls.append(("teach", discovered, undiscovered))
        return {"ok": True}

    def danger_state(self):
        return {"ok": True, "levels": {"normal": 7, "elite_rare_npc": 3},
                "mobs": [{"name": "Mor'Ladim", "npc": False, "counts_now": True}]}


class Api(unittest.TestCase):
    def setUp(self):
        self.w = FakeWalker()
        self.lock = threading.Lock()
        self.srv = make_server(self.w, self.lock, 0, info={"pid": 1, "parent_pid": 2})
        serve_in_thread(self.srv)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def post(self, path, body, ctype="application/json", origin=None, timeout=3):
        h = {"Content-Type": ctype}
        if origin:
            h["Origin"] = origin
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def raw(self, method, path, headers, body=b""):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in headers.items():
            c.putheader(k, v)
        c.endheaders(body)
        r = c.getresponse()
        return r.status, r.read()

    def test_state_and_page(self):
        with urllib.request.urlopen(self.base + "/api/longmove", timeout=3) as r:
            st = json.loads(r.read())
            self.assertEqual((st["phase"], st["service"]), ("idle", {"pid": 1, "parent_pid": 2}))
        with urllib.request.urlopen(self.base + "/", timeout=3) as r:
            self.assertIn("长途移动", r.read().decode("utf-8"))
            self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])

    def get(self, path, timeout=10):
        try:
            with urllib.request.urlopen(self.base + path, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_wait_answers_at_once_when_nothing_moves(self):
        """User 2026-12-07 (via the Supervisor): fewer polls, fewer tokens; one call waits for the next event."""
        t0 = time.monotonic()
        code, body = self.get("/api/longmove/wait?timeout=30")
        self.assertEqual((code, body["woke"], body["phase"]), (200, "phase", "idle"))
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(self.get("/api/longmove/wait?timeout=x")[0], 400)

    def test_wait_wakes_on_the_next_event_and_honours_since(self):
        self.w.phase, self.w.seq = "moving", 5
        self.w.events = [{"event": "segment_done", "seq": 4}, {"event": "step", "seq": 5}]

        def later():
            time.sleep(0.6)
            self.w.events.append({"event": "step", "seq": 6})
            self.w.events.append({"event": "pause", "key": "fight", "seq": 7})
            self.w.seq = 7
        threading.Thread(target=later, daemon=True).start()
        t0 = time.monotonic()
        code, body = self.get("/api/longmove/wait?timeout=20")     # since = now (seq 5): the old segment_done is past
        took = time.monotonic() - t0
        self.assertEqual((code, body["woke"], body["event"]["seq"]), (200, "event", 7), body)
        self.assertTrue(0.4 < took < 3.0, took)
        code, body = self.get("/api/longmove/wait?since=3&timeout=20")   # a cursor before it: at once
        self.assertEqual((body["woke"], body["event"]["seq"]), ("event", 4))
        t0 = time.monotonic()
        code, body = self.get("/api/longmove/wait?since=7&timeout=1")
        self.assertEqual(body["woke"], "timeout")
        self.assertGreaterEqual(time.monotonic() - t0, 0.9)
        self.w.events = [{"event": "step", "seq": 50}]
        self.assertEqual(self.get("/api/longmove/wait?since=7&timeout=20")[1]["woke"], "cursor_old")

    def test_brief_state_is_the_short_one(self):
        """Supervisor 2026-12-07: brief=1, ~400 bytes instead of the full state."""
        self.w.state = lambda: {"phase": "moving", "seq": 9, "segments": [{"n": 1}] * 3, "events": [{"seq": 9}] * 20,
                                "segment": {"n": 2, "kind": "fly", "to": "Ironforge", "left_s": 80, "check": None},
                                "remaining_eta_s": 300, "warnings": ["x" * 300], "known_nodes": list(range(20))}
        code, b = self.get("/api/longmove?brief=1")
        self.assertEqual(code, 200)
        self.assertEqual(b, {"ok": True, "phase": "moving", "done": False, "seq": 9, "remaining_eta_s": 300,
                             "segment": {"n": 2, "kind": "fly", "to": "Ironforge", "left_s": 80, "of": 3}})
        code, full = self.get("/api/longmove")
        self.assertIn("events", full)
        self.assertIn("service", full, "without brief: unchanged")

    def test_wait_until_end_sleeps_through_segments_and_fights(self):
        """The sync mode (user 2026-12-07: "同步就相当于到达目的地会返回结果")."""
        self.w.phase, self.w.seq = "moving", 5

        def later():
            time.sleep(0.4)
            self.w.events.append({"event": "segment_done", "seq": 6})
            self.w.events.append({"event": "pause", "key": "fight", "seq": 7})
            time.sleep(0.8)
            self.w.events.append({"event": "end", "seq": 8, "why": "到达目的地", "after_s": 99.0,
                                  "segments": [{"n": 1}]})
            self.w.phase = "arrived"
        threading.Thread(target=later, daemon=True).start()
        t0 = time.monotonic()
        code, b = self.get("/api/longmove/wait?since=5&timeout=20&until=end&brief=1")
        took = time.monotonic() - t0
        self.assertEqual((code, b["woke"], b["event"]), (200, "event", {"event": "end", "seq": 8, "why": "到达目的地",
                                                                         "after_s": 99.0}), b)
        self.assertTrue(1.0 < took < 4.0, took)
        self.assertEqual((b["phase"], b["done"]), ("arrived", True))
        self.assertNotIn("service", b)
        self.w.phase = "moving"
        t0 = time.monotonic()
        self.assertEqual(self.get("/api/longmove/wait?since=8&timeout=1&until=end")[1]["woke"], "timeout")
        self.assertGreaterEqual(time.monotonic() - t0, 0.9)
        self.w.events = [{"event": "step", "seq": 50}]
        self.assertEqual(self.get("/api/longmove/wait?since=8&timeout=1&until=end")[1]["woke"], "timeout",
                         "until=end reads the phase, not cursor_old")
        self.assertEqual(self.get("/api/longmove/wait?until=soon")[0], 400)

    def started_walker(self, end_after=None):
        """start answers like the real walker and the move ends end_after seconds later (None: never)."""
        def start(to, plan=None, avoid=None, **kw):
            self.w.calls.append(("start", to, kw))
            self.w.phase, self.w.seq = "moving", 3
            if end_after is not None:
                def end():
                    time.sleep(end_after)
                    self.w.events.append({"event": "end", "seq": 4, "why": "到达目的地"})
                    self.w.seq, self.w.phase = 4, "arrived"
                threading.Thread(target=end, daemon=True).start()
            return {"ok": True, "seq": 3, "eta_s": 70, "segment_eta_s": [70], "next_check_in_s": 49,
                    "plan": {"ok": True, "segments": [{"n": 1, "kind": "walk", "to": {"name": "终点"}, "seconds": 60}],
                             "warnings": ["w1"], "big": "x" * 2000}}
        self.w.start = start

    def test_start_with_wait_s_answers_at_the_end(self):
        self.started_walker(end_after=0.8)
        t0 = time.monotonic()
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3", "wait_s": 20, "brief": True}, timeout=30)
        took = time.monotonic() - t0
        self.assertEqual((code, b["woke"], b["phase"], b["done"], b["event"]["event"]), (200, "event", "arrived", True,
                                                                                          "end"), b)
        self.assertTrue(0.6 < took < 3.5, took)
        self.assertEqual(b["started"], {"ok": True, "eta_s": 70, "next_check_in_s": 49, "seq": 3, "warnings": ["w1"],
                                        "segments": [{"n": 1, "kind": "walk", "to": "终点", "eta_s": 70}]})
        self.assertLess(len(json.dumps(b, ensure_ascii=False).encode("utf-8")), 600)

    def test_start_with_wait_s_answers_still_moving_at_wait_s(self):
        self.started_walker(end_after=None)
        t0 = time.monotonic()
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3", "wait_s": 1}, timeout=30)
        self.assertGreaterEqual(time.monotonic() - t0, 0.9)
        self.assertEqual((b["woke"], b["phase"], b["started"]["plan"]["big"][:1]), ("timeout", "moving", "x"),
                         "without brief: the full start answer and state")
        self.assertIn("service", b)

    def test_wait_s_counts_from_the_request_with_the_plans_seconds(self):
        """Review 4: wait_s bounds the whole call (the caller's own timeout is set from it)."""
        self.started_walker(end_after=None)
        slow_plan = self.w.make_plan

        def make_plan(*a, **k):
            time.sleep(1.0)
            return slow_plan(*a, **k)
        self.w.make_plan = make_plan
        t0 = time.monotonic()
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3", "wait_s": 2, "brief": True}, timeout=30)
        took = time.monotonic() - t0
        self.assertEqual(b["woke"], "timeout")
        self.assertTrue(1.8 < took < 2.7, took)

    def test_until_end_with_an_older_since_waits_for_the_move_that_runs_now(self):
        """Review 8: the end of an earlier move (still among the kept events) does not answer for this one."""
        self.w.phase, self.w.seq = "moving", 6
        self.w.events = [{"event": "end", "seq": 4}, {"event": "start", "seq": 5}, {"event": "step", "seq": 6}]
        t0 = time.monotonic()
        code, b = self.get("/api/longmove/wait?since=3&timeout=1&until=end")
        self.assertEqual(b["woke"], "timeout", b)
        self.assertGreaterEqual(time.monotonic() - t0, 0.9)
        self.w.events.append({"event": "stop", "seq": 7})
        self.assertEqual(self.get("/api/longmove/wait?since=3&timeout=5&until=end")[1]["event"]["seq"], 7)

    def test_start_without_the_new_fields_answers_as_before(self):
        self.started_walker(end_after=None)
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3"})
        self.assertEqual((code, b["seq"], b["plan"]["big"][:1]), (200, 3, "x"))
        self.assertNotIn("woke", b)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", {}), "no notify / wait reaches the walker")
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3", "brief": 1})
        self.assertNotIn("plan", b)

    def test_bad_brief_and_wait_s_are_refused(self):
        for bad in ({"wait_s": True}, {"wait_s": -1}, {"wait_s": 301}, {"wait_s": "60"}, {"brief": "yes"},
                    {"brief": 2}):
            self.assertEqual(self.post("/api/longmove/start", dict({"to": "0:1,2,3"}, **bad))[0], 400, bad)
        self.assertFalse([c for c in self.w.calls if c[0] == "start"])

    def test_notify_reaches_the_walker_and_bad_ones_are_refused(self):
        """User 2026-12-07 via the Supervisor: an Orca message at the end, as an extension."""
        good = {"to": "term_f7d20604-b198-4dff-bb20-484b84301f1b", "reply_to": "msg_1985e51c8fc2",
                "subject_prefix": "[Pi 3] ", "cc": True}
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "notify": good})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"notify": good}))
        self.post("/api/longmove/start", {"to": "0:1,2,3", "notify": {"to": "term_abcd", "cc": False}})
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"notify": {"to": "term_abcd"}}))
        n = len(self.w.calls)
        for bad in ("term_x", {"to": "bot:pi"}, {"to": "term_abcd; rm -rf"}, {"to": "term_abcd", "reply_to": "42"},
                    {"to": "term_abcd", "subject_prefix": "a\nb"}, {"to": "term_abcd", "subject_prefix": "x" * 41},
                    {"to": "term_abcd", "cc": "Supervisor"}, {"to": "term_abcd", "type": "status"}, {}):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "notify": bad})[0], 400, bad)
        self.assertEqual(len(self.w.calls), n, "nothing planned or started")

    def test_a_notify_terminal_orca_does_not_know_is_refused_before_anything_moves(self):
        """2026-12-07 07:26: a start named a mistyped handle; its end notice could not be delivered."""
        seen = []
        self.w.notify_target_ok = lambda h: seen.append(h) or (False if "b194" in h else None)
        bad = {"to": "term_f7d20604-b194-4dff-bb20-484b84301f1b"}
        code, b = self.post("/api/longmove/start", {"to": "0:1,2,3", "notify": bad})
        self.assertEqual(code, 400)
        self.assertIn("term_f7d20604-b194-4dff-bb20-484b84301f1b", b["error"])
        self.assertFalse([c for c in self.w.calls if c[0] in ("plan", "start")], "nothing planned or started")
        good = {"to": "term_f7d20604-b198-4dff-bb20-484b84301f1b", "cc": "term_other-0002"}
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "notify": good})[0], 200,
                         "None (could not tell) does not block a start")
        self.assertEqual(seen[-2:], [good["to"], "term_other-0002"], "both handles checked")

    def test_ignore_danger_reaches_the_walker_and_bad_values_are_refused(self):
        """Supervisor 2026-12-08: a start near a high-level mob is refused unless the executor names it."""
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "ignore_danger": [" Mor'Ladim "]})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"ignore_danger": ["Mor'Ladim"]}))
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "ignore_danger": ["A"],
                                                           "ignore_danger_in_view": True})[0], 200)
        self.assertEqual(self.w.calls[-1][3], {"ignore_danger": ["A"], "ignore_danger_in_view": True})
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "ignore_danger_in_view": 1})[0], 400)
        for bad in ("Mor'Ladim", [1], [""], ["x"] * 11, {"a": 1}):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "ignore_danger": bad})[0], 400, bad)

    def test_the_danger_memory_is_served(self):
        code, body = self.get("/api/longmove/danger")
        self.assertEqual((code, body["mobs"][0]["name"]), (200, "Mor'Ladim"))

    def test_loot_false_reaches_the_walker_and_bad_values_are_refused(self):
        """User 2026-12-07 "注意，打完怪，要loot": on by default (config loot 1), a start can turn it off."""
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "loot": False})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"loot": False}))
        self.post("/api/longmove/start", {"to": "0:1,2,3"})
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3"), "not given: the walker's default")
        for bad in ("no", 0, 1, [True]):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "loot": bad})[0], 400, bad)

    def test_plan_start_stop_reach_the_walker(self):
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Menethil"})[0], 200)
        self.assertEqual(self.post("/api/longmove/start", {"to": " 0:1,2,3 "}, origin=self.base)[0], 200)
        self.assertEqual(self.post("/api/longmove/stop", {})[0], 200)
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Darkshire", "from": "0:-3688.6,-838.1,11.2"})[0], 200)
        self.assertEqual(self.w.calls, [("plan", "node:Menethil", None, None, {"refuse_note": True}), ("plan", "0:1,2,3"),
                                        ("start", "0:1,2,3"), ("stop",),
                                        ("plan", "node:Darkshire", "0:-3688.6,-838.1,11.2", None, {"refuse_note": True})],
                         "POST plan asks for the 出发会被拒 note (W-D fix round), a start's plan does not")

    def test_the_console_s_exit_stop_reaches_the_walker(self):
        """Supervisor msg_bba252347100 (review-lootplus-code-followup-20261209 item 1): the console's quit / stop all
        posts {"exit": true}: request_stop(exit=True); false or no key: the stop as always; anything else 400."""
        self.assertEqual(self.post("/api/longmove/stop", {"exit": True})[0], 200)
        self.assertEqual(self.post("/api/longmove/stop", {"exit": False})[0], 200)
        self.assertEqual(self.post("/api/longmove/stop", {})[0], 200)
        for bad in ("yes", 1, None, [True]):
            self.assertEqual(self.post("/api/longmove/stop", {"exit": bad})[0], 400, bad)
        self.assertEqual(self.w.calls, [("stop", "exit"), ("stop",), ("stop",)])

    def test_stop_all_and_kill_all_say_so_to_lootplus(self):
        """Supervisor msg_b3ad6ef05219: 一键停止全部 / 结束全部 post {"exit": true, "how": "stop_all" | "kill_all"}:
        request_stop(exit=True, how=...) (loot+'s stop line says it, not exit: the service goes on); "how": "exit"
        is the quit's; another how, one that is no string, or one without exit true: 400, nothing asked."""
        for how in ("stop_all", "kill_all", "exit"):
            self.assertEqual(self.post("/api/longmove/stop", {"exit": True, "how": how})[0], 200, how)
        for body in ({"exit": True, "how": "quit"}, {"exit": True, "how": None}, {"exit": True, "how": ["stop_all"]},
                     {"exit": False, "how": "stop_all"}, {"how": "kill_all"}):
            self.assertEqual(self.post("/api/longmove/stop", body)[0], 400, body)
        self.assertEqual(self.post("/api/longmove/stop", {"exit": False, "how": "exit"})[0], 200)
        self.assertEqual(self.w.calls, [("stop", "stop_all"), ("stop", "kill_all"), ("stop", "exit"), ("stop",)])

    def test_avoided_flight_points_reach_the_planner(self):
        """Field test 1: the executor knows the party never discovered Thorium Point / Morgan's Vigil."""
        self.assertEqual(self.post("/api/longmove/start", {"to": "node:Lakeshire", "avoid": ["Thorium Point", 75]})[0], 200)
        self.assertEqual(self.w.calls, [("plan", "node:Lakeshire", None, ["Thorium Point", 75]),
                                        ("start", "node:Lakeshire", ["Thorium Point", 75])])

    def test_stop_short_yd_reaches_the_walker_and_bad_values_are_refused(self):
        """Field report 5: a trip to a mob camp should end at its edge, not its centre."""
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "stop_short_yd": 40})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"stop_short_yd": 40.0}))
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "stop_short_yd": 0})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3"))
        n = len(self.w.calls)
        for bad in (-1, 201, "40", True, [40]):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "stop_short_yd": bad})[0], 400, bad)
        self.assertEqual(len(self.w.calls), n, "a refused start reaches neither the planner nor the walker")

    def test_near_fight_yd_reaches_the_walker_and_bad_values_are_refused(self):
        """wow commander msg_c80c16075d5c (1): grind's moves to its centres ask for near_fight_yd 40."""
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "near_fight_yd": 40})[0], 200)
        self.assertEqual(self.w.calls[-1], ("start", "0:1,2,3", None, {"near_fight_yd": 40.0}))
        n = len(self.w.calls)
        for bad in (-1, 401, "40", True, [40]):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "near_fight_yd": bad})[0], 400, bad)
        self.assertEqual(len(self.w.calls), n)

    def test_nodes_teaches_the_walker_and_allow_reaches_the_planner(self):
        """Field note 8: plans fly only to nodes all five have; the executor says which ones it knows."""
        self.assertEqual(self.post("/api/longmove/nodes", {"discovered": ["Menethil", 26], "undiscovered": [19]})[0], 200)
        self.assertEqual(self.w.calls[-1], ("teach", ["Menethil", 26], [19]))
        n = len(self.w.calls)
        for bad in ({}, {"discovered": "Menethil"}, {"undiscovered": [True]}, {"discovered": []}):
            self.assertEqual(self.post("/api/longmove/nodes", bad)[0], 400, bad)
        self.assertEqual(len(self.w.calls), n)
        self.assertEqual(self.post("/api/longmove/start", {"to": "node:Astranaar", "allow": ["Auberdine"]})[0], 200)
        self.assertEqual(self.w.calls[-2:], [("plan", "node:Astranaar", None, None, {"allow": ["Auberdine"]}),
                                             ("start", "node:Astranaar", None, {"allow": ["Auberdine"]})])
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Astranaar", "allow": "Auberdine"})[0], 400)

    def test_walk_only_reaches_plan_and_start(self):
        """Field report 7: the executor can ask for a plain walk when route picks a flight detour."""
        self.assertEqual(self.post("/api/longmove/plan", {"to": "0:1,2,3", "walk_only": True})[0], 200)
        self.assertEqual(self.w.calls[-1], ("plan", "0:1,2,3", None, None, {"refuse_note": True, "walk_only": True}))
        self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "walk_only": True})[0], 200)
        self.assertEqual(self.w.calls[-2:], [("plan", "0:1,2,3", None, None, {"walk_only": True}),
                                             ("start", "0:1,2,3", None, {"walk_only": True})])
        n = len(self.w.calls)
        for bad in ("yes", 1, None):
            self.assertEqual(self.post("/api/longmove/start", {"to": "0:1,2,3", "walk_only": bad})[0], 400, bad)
        self.assertEqual(len(self.w.calls), n)
        for bad in ("Thorium", [True], [""], ["x" * 61], list(range(1, 40))):
            self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Lakeshire", "avoid": bad})[0], 400, bad)

    def test_an_error_inside_answers_500_not_an_empty_reply(self):
        """Field test 1: Live had no clock(); the start crashed inside the handler and the client got nothing."""
        def boom(*a, **k):
            raise AttributeError("'Live' object has no attribute 'clock'")
        self.w.start = boom
        code, body = self.post("/api/longmove/start", {"to": "node:Lakeshire"})
        self.assertEqual(code, 500)
        self.assertIn("clock", body["error"])

    def test_state_and_stop_answer_while_a_tick_holds_the_lock(self):
        """review item 11: a tick waiting for the game must not hold up a stop or the page."""
        with self.lock:
            t0 = time.time()
            self.assertEqual(self.post("/api/longmove/stop", {})[0], 200)
            with urllib.request.urlopen(self.base + "/api/longmove", timeout=3) as r:
                self.assertEqual(r.status, 200)
            self.assertLess(time.time() - t0, 2.0)

    def test_a_form_post_or_another_page_cannot_move_anyone(self):
        code, _ = self.post("/api/longmove/start", {"to": "0:1,2,3"}, ctype="text/plain")
        self.assertEqual(code, 415)
        code, _ = self.post("/api/longmove/start", {"to": "0:1,2,3"}, origin="http://evil.example")
        self.assertEqual(code, 403)
        code, _ = self.post("/api/longmove/stop", {}, origin="http://evil.example")
        self.assertEqual(code, 403)
        self.assertEqual(self.w.calls, [])

    def test_another_host_name_is_refused(self):
        """DNS rebinding: a page on evil.example resolving to 127.0.0.1 sends Host evil.example."""
        code, _ = self.raw("GET", "/api/longmove", {"Host": f"evil.example:{self.port}"})
        self.assertEqual(code, 403)
        code, _ = self.raw("GET", "/api/longmove", {"Host": f"localhost:{self.port}"})
        self.assertEqual(code, 200)

    def test_a_bad_body_is_refused(self):
        self.assertEqual(self.post("/api/longmove/start", {"to": ""})[0], 400)
        self.assertEqual(self.post("/api/longmove/start", {"to": "x" * 500})[0], 400)
        self.assertEqual(self.post("/api/longmove/start", {"to": 5})[0], 400)
        code, _ = self.raw("POST", "/api/longmove/start", {"Host": f"127.0.0.1:{self.port}",
                                                           "Content-Type": "application/json", "Content-Length": "-1"})
        self.assertEqual(code, 400)
        self.assertEqual(self.w.calls, [])


class Live(unittest.TestCase):
    def test_a_terminal_handle_is_looked_up_without_sending_anything(self):
        import subprocess
        import sys
        from longmove import config
        from longmove.live import orca_terminal_ok
        cfg = dict(config.DEFAULTS, orca_exe=sys.executable)
        h = "term_f7d20604-b198-4dff-bb20-484b84301f1b"
        seen = []

        def answer(text, rc=0):
            def run(args, body, limit):
                seen.append(args)
                return rc, text.encode("utf-8"), b""
            return run
        ok = '{"ok": true, "result": {"terminal": {"handle": "%s"}}}' % h
        self.assertIs(orca_terminal_ok(cfg, h, run=answer(ok)), True)
        self.assertEqual(seen[-1], [sys.executable, "terminal", "show", "--terminal", h, "--json"])
        exited = '{"ok": true, "result": {"terminal": {"handle": "%s", "orphaned": true, "connected": false}}}' % h
        self.assertIs(orca_terminal_ok(cfg, h, run=answer(exited)), False, "an exited terminal is still listed")
        stale = '{"ok": false, "error": {"code": "terminal_handle_stale"}}'
        self.assertIs(orca_terminal_ok(cfg, h, run=answer(stale, 1)), False)
        self.assertIsNone(orca_terminal_ok(cfg, h, run=answer('{"ok": false, "error": {"code": "runtime_down"}}', 1)))
        self.assertIsNone(orca_terminal_ok(cfg, h, run=answer("not json")))

        def slow(a, b, t):
            raise subprocess.TimeoutExpired(a, t)
        self.assertIsNone(orca_terminal_ok(cfg, h, run=slow))
    def test_the_outbox_file_round_trips_and_a_missing_or_bad_one_is_empty(self):
        import tempfile
        from pathlib import Path
        from longmove import config
        from longmove.live import Live as LiveDeps
        lv = LiveDeps(dict(config.DEFAULTS))
        with tempfile.TemporaryDirectory() as d:
            lv.outbox_path = Path(d) / "sub" / "notify_outbox.json"
            self.assertEqual(lv.load_outbox(), [])
            lv.save_outbox([{"id": "a", "state": "armed", "to": "node:Darkshire", "body": "第一行 “q”"}])
            self.assertEqual(lv.load_outbox(), [{"id": "a", "state": "armed", "to": "node:Darkshire", "body": "第一行 “q”"}])
            lv.outbox_path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                lv.load_outbox()
            self.assertEqual(len(list(lv.outbox_path.parent.glob("notify_outbox.bad-*.json"))), 1, "kept, not lost")
            self.assertEqual(lv.load_outbox(), [], "moved aside")
            self.assertEqual(list(lv.outbox_path.parent.glob("*.tmp")), [], "no temp file left")
        lv.close()
    def test_orca_notify_sends_a_handoff_or_a_reply_as_an_argument_list_with_the_body_in_a_file(self):
        """User 2026-12-07 via the Supervisor: orca.exe, argument list, no shell, 10 s timeout."""
        import subprocess
        import sys
        from longmove import config
        from longmove.live import orca_notify
        cfg = dict(config.DEFAULTS, orca_exe=sys.executable, orca_from="term_from-0001")
        seen = []

        def run(args, body, limit):
            seen.append((args, body, limit))
            return 0, b'messageId=msg_30af06a44454 warnings="..."\n', b""
        r = orca_notify(cfg, "term_exec-0001", "longmove arrived: 0:1,2,3", "line 1\n“quotes” & | <\n", run=run)
        self.assertEqual(r, {"ok": True, "message_id": "msg_30af06a44454"})
        args, body, limit = seen[-1]
        self.assertEqual(args, [sys.executable, "orchestration", "send", "--to", "term_exec-0001", "--from",
                                "term_from-0001", "--type", "handoff", "--subject", "longmove arrived: 0:1,2,3",
                                "--body-file", "-"])
        self.assertEqual((body, limit), ("line 1\n“quotes” & | <\n", 10.0))
        orca_notify(cfg, "term_exec-0001", "s", "b", reply_to="msg_ab12cd34", run=run)
        self.assertEqual(seen[-1][0], [sys.executable, "orchestration", "reply", "--id", "msg_ab12cd34", "--from",
                                       "term_from-0001", "--body-file", "-"])
        bad = orca_notify(cfg, "term_x", "s", "b", run=lambda a, b, t: (1, b"", b"no such terminal"))
        self.assertEqual((bad["ok"], bad["error"], bad["kind"]), (False, "orca exit 1: no such terminal", "error"))
        self.assertEqual(orca_notify(cfg, "term_x", "s", "b", run=lambda a, b, t: (0, b"sent", b"")),
                         {"ok": True, "message_id": None}, "exit 0 counts as delivered (review 2)")
        gone = orca_notify(cfg, "term_x", "s", "b", run=lambda a, b, t: (1, b"", b"error: terminal_not_found: x"))
        self.assertEqual(gone["kind"], "gone")

        def slow(a, b, t):
            raise subprocess.TimeoutExpired(a, t)
        self.assertEqual(orca_notify(cfg, "term_x", "s", "b", run=slow)["error"], "orca did not answer in 10 s")
        self.assertEqual(orca_notify(cfg, "term_x", "s", "b", run=slow)["kind"], "timeout")
        gone = dict(cfg, orca_exe=r"C:\nowhere\orca.exe")
        from unittest import mock
        with mock.patch("longmove.live.shutil.which", return_value=None):
            self.assertFalse(orca_notify(gone, "term_x", "s", "b", run=run)["ok"])

    def test_bounded_run_passes_the_body_file_and_stops_at_the_limit_even_with_a_grandchild(self):
        """Review 2026-12-07 issue 1: orca.exe is a launcher; its Orca.exe child inherited the output pipes, so
        subprocess.run(capture_output, timeout=1) returned only after the child's 8 s.
        Not flaky any more (review-danger-fresh-followup-20261209 item 6, small batch item 5): the stand-in child
        writes UTF-8 itself (its stdout is a file: without PYTHONIOENCODING it was cp1252 and printing the body
        failed), and only the body file this run made must be gone (a parallel run's longmove-notify-* file in the
        same %TEMP% made it fail; one is put there on purpose)."""
        import os
        import subprocess
        import sys
        import tempfile
        import time as tm
        from unittest import mock
        from longmove.live import bounded_run
        echo = ("import sys; sys.stdout.reconfigure(encoding='utf-8'); print('messageId=msg_abcd1234'); "
                "print('body-file=' + sys.argv[2]); print(open(sys.argv[2], encoding='utf-8').read())")
        fd, other = tempfile.mkstemp(prefix="longmove-notify-", suffix=".txt")   # another run's body file
        os.close(fd)
        try:
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
            with mock.patch.dict(os.environ, env, clear=True):     # the child as the service starts it
                rc, out, err = bounded_run([sys.executable, "-c", echo, "--body-file", "-"], "第一行 “q” & |\n", 10)
            self.assertEqual(rc, 0, err)
            text = out.decode("utf-8")
            self.assertIn("msg_abcd1234", text)
            self.assertIn("第一行 “q” & |", text)
            mine = text.split("body-file=", 1)[1].splitlines()[0]
            self.assertTrue(os.path.basename(mine).startswith("longmove-notify-"), mine)
            self.assertFalse(os.path.exists(mine), "the body file is removed")
            self.assertTrue(os.path.exists(other), "another run's file is not this one's business")
        finally:
            os.unlink(other)
        hang = ("import subprocess, sys, time; "
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)']); time.sleep(20)")
        t0 = tm.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            bounded_run([sys.executable, "-c", hang], "b", 1)
        self.assertLess(tm.monotonic() - t0, 6.0, "bounded: the launcher and its child are killed")

    def test_the_real_deps_have_everything_the_walker_uses(self):
        """Field test 1: the walker called deps.clock(), which only the test world had."""
        import inspect
        import re
        import time as _time
        from longmove import config, engine
        from longmove.live import Live as LiveDeps
        used = set(re.findall(r"self\.deps\.(\w+)", inspect.getsource(engine)))
        self.assertTrue({"clock", "view", "call", "plan", "flight_masters", "log"} <= used, used)
        live = LiveDeps(dict(config.DEFAULTS))
        missing = [n for n in used if not callable(getattr(live, n, None))]
        self.assertEqual(missing, [])
        self.assertLess(abs(live.clock() - _time.time()), 1.0)
        for n in ("load_nodes", "save_nodes", "load_fights", "save_fights"):
            self.assertTrue(callable(getattr(live, n, None)), n)

    def test_route_plans_with_the_walkers_walking_speed_for_that_request_only(self):
        """User 2026-12-07: shortest real travel time, flights wherever they save it (walker.walk_cost)."""
        from longmove import config
        from longmove.live import Live as LiveDeps
        seen = []

        class Route:
            cfg = {"speeds": {"run_yd_s": 7.0}, "faction": "alliance"}
            data = {"flight_nodes": []}

            def route(self, req):
                seen.append((self.cfg["speeds"]["run_yd_s"], "walk_yd_s" in req))
                return {"ok": True, "segments": []}

        live = LiveDeps(dict(config.DEFAULTS))
        live.route = Route()
        live.plan({"from": "char:Owentank", "to": "0:1,2,3", "walk_yd_s": 3.5})
        self.assertEqual(seen[-1], (3.5, False), "route sees the speed, not the extra key")
        self.assertEqual(live.route.cfg["speeds"]["run_yd_s"], 7.0, "route's own speed is back")
        for bad in (0, 50, True, "3"):
            live.plan({"from": "char:Owentank", "to": "0:1,2,3", "walk_yd_s": bad})
            self.assertEqual(seen[-1][0], 7.0, bad)
        live.plan({"from": "char:Owentank", "to": "0:1,2,3"})
        self.assertEqual(seen[-1][0], 7.0)

    def test_known_only_flies_to_what_all_five_have_plus_a_master_near_the_start(self):
        """Field note 8: Booty Bay / Ratchet / Talrendis Point were planned although none of the five had them."""
        from longmove.live import known_only
        nodes = [{"id": 2, "name": "Stormwind, Elwynn", "faction": "alliance", "map_id": 0, "x": -8835, "y": 490, "z": 109},
                 {"id": 5, "name": "Lakeshire, Redridge", "faction": "alliance", "map_id": 0, "x": -9435, "y": -2234, "z": 69},
                 {"id": 6, "name": "Ironforge, Dun Morogh", "faction": "alliance", "map_id": 0, "x": -4821, "y": -1152, "z": 502},
                 {"id": 12, "name": "Darkshire, Duskwood", "faction": "alliance", "map_id": 0, "x": -10515, "y": -1262, "z": 41},
                 {"id": 19, "name": "Booty Bay, Stranglethorn", "faction": "both", "map_id": 0, "x": -14444, "y": 509, "z": 26},
                 {"id": 80, "name": "Ratchet, The Barrens", "faction": "both", "map_id": 1, "x": -898, "y": -3769, "z": 11},
                 {"id": 11, "name": "Undercity, Tirisfal", "faction": "horde", "map_id": 0, "x": 1567, "y": 267, "z": -43}]
        known, note = known_only(nodes, "alliance", [2, 5, 11], ["Ironforge"], ["Lakeshire"],
                                 (0, [-10530.0, -1200.0, 30.0]), 600.0)
        self.assertEqual(known, [2, 6, 12], "discovered + allowed + the master 65 yd away - avoided; no horde node")
        self.assertIn("Darkshire", note)
        self.assertIn("Ironforge", note)
        self.assertEqual(known_only(nodes, "alliance", [], [], [], None, 600.0)[0], [], "nothing known: no flights")
        with self.assertRaises(ValueError):
            known_only(nodes, "alliance", [], ["Atlantis"], [], None, 600.0)

    def test_live_plan_turns_discovered_into_routes_known_list(self):
        from longmove import config
        from longmove.live import Live as LiveDeps
        seen = []

        class Route:
            cfg = {"speeds": {"run_yd_s": 7.0}, "faction": "alliance"}
            data = {"flight_nodes": [
                {"id": 2, "name": "Stormwind, Elwynn", "faction": "alliance", "map_id": 0, "x": 0, "y": 0, "z": 0},
                {"id": 19, "name": "Booty Bay, Stranglethorn", "faction": "both", "map_id": 0, "x": 9000, "y": 0, "z": 0}]}

            def route(self, req):
                seen.append(dict(req))
                return {"ok": True, "segments": [], "warnings": []}

        live = LiveDeps(dict(config.DEFAULTS))
        live.route = Route()
        out = live.plan({"from": "0:5000,0,0", "to": "0:1,2,3", "discovered": [2], "depart_yd": 600.0})
        self.assertEqual(seen[-1]["known"], [2])
        self.assertFalse({"discovered", "allow", "depart_yd"} & set(seen[-1]), "route sees only its own keys")
        self.assertIn("只飞五个人都开过的飞行点", out["warnings"][0])
        self.assertEqual(live.node_ids(["Booty", 2]), [19, 2])

    def test_member_view_has_every_member_field_the_walker_reads(self):
        """review rides 1: member_view dropped transports, the tests' world bypassed it (like field test 1)."""
        import inspect
        import re
        from collector import record
        from longmove import engine
        from longmove.live import member_view
        keys = set(re.findall(r'(?:mem\[[^\]]+\]|\bm|\bmm|\bh)\.get\("([a-z_]+)"', inspect.getsource(engine)))
        self.assertTrue({"life", "pos", "map", "transport", "transports", "flying", "combat"} <= keys, keys)
        sample = dict.fromkeys(record.MEMBER_KEYS)
        sample.update(id="2136", pos=[1, 2, 3], map=0, life="alive", hp={"pct": 90}, power={"type": "mana", "pct": 50},
                      transports=[{"id": "177", "type": "tram", "pos": [1, 2, 3], "state": "docked"}])
        mv = member_view(sample)
        self.assertEqual(keys - set(mv), set(), "fields the walker reads that the real view never fills")
        self.assertEqual(mv["transports"][0]["id"], "177")

    def test_member_view_passes_the_bag_read(self):
        """Supervisor msg_32f5906e5ee8 B: the walker's own looting picks by the free slots (engine.loot_pick), so
        member_view passes the record's bag read (free, total, age_s); none read: None."""
        from longmove.live import member_view
        mv = member_view({"pos": [1, 2, 3], "life": "alive", "bags": {"free": 6, "total": 54, "age_s": 12.5, "x": 1}})
        self.assertEqual(mv["bags"], {"free": 6, "total": 54, "age_s": 12.5})
        self.assertIsNone(member_view({"pos": [1, 2, 3], "life": "alive"})["bags"])

    def test_member_view_passes_the_breath_bar_and_its_age(self):
        """Review-breath-w1-w5-20261209 item 9: W5 gets the breath only through member_view (the tests' world bypasses
        it): the bar's value and the status age (item 7), not only the keys."""
        from collector import record
        from longmove import engine
        from longmove.live import member_view
        bar = {"remaining_sec": 23.5, "max_sec": 60, "state": "draining"}
        sample = dict.fromkeys(record.MEMBER_KEYS)
        sample.update(id="2137", pos=[1, 2, 3], map=0, life="alive", swimming=True, breath=dict(bar), status_age_s=1.4)
        mv = member_view(sample)
        self.assertEqual((mv["breath"], mv["swimming"], mv["status_age_s"]), (bar, True, 1.4))
        self.assertEqual(engine.air_of(mv, 0.5, 10.0), "short")
        self.assertIsNone(member_view(dict(sample, breath="?"))["breath"], "not a bar")
        self.assertIsNone(member_view(dict(sample, status_age_s=None))["status_age_s"])

    def test_the_tram_link_is_planned_with_the_triggers_coordinates(self):
        """longmove/links.json: the Deeprun Tram between the two entrances of AreaTrigger.dbc (2175 / 2173)."""
        import csv
        from route.world import load_links
        from longmove.live import LINKS
        tram = [ln for ln in load_links(LINKS) if ln.get("type") == "tram"]
        self.assertEqual(len(tram), 1)
        with open("data/coords-1.12.1/coords/out/area_triggers.csv", encoding="utf-8") as f:
            rows = {r["id"]: r for r in csv.DictReader(f)}
        for side, tid in (("a", "2175"), ("b", "2173")):
            e, row = tram[0][side], rows[tid]
            self.assertEqual((e["map"], e["x"], e["y"], e["z"]), (0, float(row["x"]), float(row["y"]), float(row["z"])))
            self.assertLess(e["tol"], float(row["radius"]), "the walk ends inside the trigger")

    def test_the_planner_gets_route_links_and_the_tram(self):
        from unittest import mock
        from longmove import live
        seen = {}

        class FakeService:
            def __init__(self, cfg=None, links=None, **k):
                seen["links"] = [ln["name"] for ln in links]
        with mock.patch("route.service.RouteService", FakeService):
            live.make_route()
        self.assertIn("Deeprun Tram", seen["links"])

    def test_avoided_flight_points_become_the_known_list(self):
        from longmove.live import known_without
        nodes = [{"id": 6, "name": "Ironforge, Dun Morogh", "faction": "alliance"},
                 {"id": 74, "name": "Thorium Point, Searing Gorge", "faction": "alliance"},
                 {"id": 75, "name": "Thorium Point, Searing Gorge", "faction": "horde"},
                 {"id": 2, "name": "Stormwind, Elwynn", "faction": "alliance"},
                 {"id": 9, "name": "Booty Bay", "faction": "both"},
                 {"id": 1, "name": "Northshire Abbey", "faction": "none"}]
        known, names = known_without(nodes, "alliance", ["thorium point", 2])
        self.assertEqual(known, [6, 9])
        self.assertEqual(names, ["Thorium Point, Searing Gorge", "Stormwind, Elwynn"])
        with self.assertRaises(ValueError):
            known_without(nodes, "alliance", ["Atlantis"])

    def test_module_2_output_that_is_old_gives_no_view(self):
        from longmove.live import compose
        rec = {"ts": 1.0, "status_s": 1, "members": {"Owentank": {"id": "2136", "life": "alive", "pos": [1, 2, 3],
                                                                  "hp": {"pct": 90}, "power": {"pct": 0, "type": "rage"}}}}
        party = {"ok": True, "age_s": 0.4, "main": "Owentank", "travel": {"state": "hold"}, "retreat": {"on": False}}
        v = compose(rec, party, 5.0)
        self.assertEqual((v["main"], v["travel"], v["members"]["Owentank"]["hp_pct"], v["members"]["Owentank"]["mana_pct"]),
                         ("Owentank", "hold", 90, None))
        self.assertIsNone(compose(rec, dict(party, age_s=40.0), 5.0), "module 2 stopped: its travel state is frozen")
        self.assertIsNone(compose(rec, dict(party, age_s=None), 5.0))
        self.assertIsNone(compose(rec, {"ok": False}, 5.0))

    def test_a_bad_danger_file_is_copied_aside_and_reported(self):
        """Review 7: the seeded places must not vanish without a word."""
        import tempfile
        from pathlib import Path
        from longmove.live import Live as LiveDeps
        d = Path(tempfile.mkdtemp())
        deps = LiveDeps.__new__(LiveDeps)
        deps.danger_path = d / "danger.json"
        self.assertIsNone(deps.load_danger(), "no file yet")
        deps.danger_path.write_text("[1, 2]", encoding="utf-8")
        with self.assertRaises(ValueError):
            deps.load_danger()
        self.assertEqual(len(list(d.glob("danger.bad-*.json"))), 1)
        deps.danger_path.write_text('{"entries": []}', encoding="utf-8")
        self.assertEqual(deps.load_danger(), {"entries": []})

    def test_danger_sightings_keeps_hostile_ones_that_can_attack(self):
        """Samantha Swifthoof (npc, hostile, can attack; the atlas copy has no can) is kept; a friendly NPC, a
        hostile one that cannot attack, a dead one and one without a map are not."""
        from longmove.live import Live as LiveDeps
        deps = LiveDeps.__new__(LiveDeps)
        items = {"mob_hostile": [{"map": 0, "pos": [1, 2, 3], "last_seen": 5.0, "zone": "Stormwind City",
                                  "state": {"name": "Mor'Ladim", "level": 35, "rank": "elite", "reaction": "hostile"}}],
                 "npc": [{"map": 0, "pos": [4, 5, 6], "last_seen": 6.0, "state": {"name": "Samantha Swifthoof", "level": 40,
                                                                              "reaction": "hostile", "can": ["attack", "talk"],
                                                                              "roles": ["questgiver"]}},
                         {"map": 0, "pos": [4, 5, 6], "state": {"name": "Atlas Samantha", "level": 40, "reaction": "hostile",
                                                                "roles": ["questgiver"]}},
                         {"map": 0, "pos": [7, 8, 9], "state": {"name": "Tarren Mill Deathguard", "level": 55,
                                                                "reaction": "hostile", "can": ["attack"],
                                                                "roles": ["gossip"]}},
                         {"map": 0, "pos": [7, 8, 9], "state": {"name": "Southshore Guard", "level": 55,
                                                                "reaction": "hostile", "can": ["attack"]}},
                         {"map": 0, "pos": [1, 1, 1], "state": {"name": "Guard", "level": 55, "reaction": "friendly"}},
                         {"map": 0, "pos": [1, 1, 1], "state": {"name": "Talker", "level": 55, "reaction": "hostile",
                                                                "can": ["talk"]}},
                         {"map": 0, "pos": [1, 1, 1], "state": {"name": "Dead", "level": 55, "reaction": "hostile",
                                                                "alive": False}},
                         {"map": None, "pos": [1, 1, 1], "state": {"name": "Nowhere", "level": 55, "reaction": "hostile"}}]}
        asked = []

        def get(path, **q):
            asked.append((path, q))
            return {"items": items[q["category"]]}
        deps._get = get
        got = deps.danger_sightings()
        self.assertEqual(sorted(m["name"] for m in got[0]), ["Atlas Samantha", "Mor'Ladim", "Samantha Swifthoof",
                                                             "Southshore Guard", "Tarren Mill Deathguard"])
        self.assertEqual({m["name"]: m["kind"] for m in got[0]},
                         {"Atlas Samantha": "npc", "Mor'Ladim": "creature", "Samantha Swifthoof": "npc",
                          "Southshore Guard": "npc", "Tarren Mill Deathguard": "npc"},
                         "the NPC line goes by this kind (danger.Levels)")
        self.assertEqual({m["name"]: m["roles"] for m in got[0] if m["kind"] == "npc"},
                         {"Atlas Samantha": ["questgiver"], "Samantha Swifthoof": ["questgiver"],
                          "Southshore Guard": [], "Tarren Mill Deathguard": ["gossip"]},
                         "the roles make a guard (danger.is_guard); none given (the cache leaves an empty list out): []")
        self.assertEqual([q.get("atlas") for _, q in asked], [None, 1], "the NPCs from the atlas too")
        self.assertEqual({m["name"]: m["zone"] for m in got[0] if m["name"] in ("Mor'Ladim", "Samantha Swifthoof")},
                         {"Mor'Ladim": "Stormwind City", "Samantha Swifthoof": None},
                         "the cache's zone (its nearest viewer's) goes along (danger.Capitals); none: None")

    def test_the_view_carries_the_records_mobs_and_the_members_level(self):
        """danger.py reads both (Supervisor 2026-12-08); a mob's zone is its nearest viewer's (danger.Capitals,
        Supervisor 2026-12-08 msg_1c5743da3e30: Sewer Beast in Stormwind's canals)."""
        from longmove.live import compose
        rec = {"ts": 1.0, "members": {"Owentank": {"id": "2136", "life": "alive", "pos": [1, 2, 3], "level": 28,
                                                   "zone": "Elwynn Forest"},
                                      "Owenheal": {"id": "2137", "life": "alive", "pos": [1, 2, 3],
                                                   "zone": "Stormwind City"}},
               "mobs": [{"id": "9", "name": "Mor'Ladim", "level": 35, "rank": "elite", "reaction": "hostile",
                         "pos": [4, 5, 6], "cast": {"x": 1}},
                        {"id": "10", "name": "Sewer Beast", "level": 50, "rank": "rare", "reaction": "hostile",
                         "pos": [7, 8, 9], "nearest": "Owenheal", "seen_by": {"Owenheal": 20.0, "Owentank": 25.0}},
                        {"id": "11", "name": "X", "level": 50, "rank": "rare", "reaction": "hostile",
                         "pos": [7, 8, 9], "nearest": "Nobody"}]}
        v = compose(rec, {"ok": True, "age_s": 0.1, "main": "Owentank", "travel": {"state": "idle"},
                          "retreat": {"on": False}}, 5.0)
        self.assertEqual(v["members"]["Owentank"]["level"], 28)
        self.assertEqual(v["mobs"][0], {"id": "9", "name": "Mor'Ladim", "level": 35, "rank": "elite",
                                        "reaction": "hostile", "pos": [4, 5, 6], "zone": None})
        self.assertEqual([m["zone"] for m in v["mobs"]], [None, "Stormwind City", None],
                         "the nearest viewer's zone (not the main's), none without a known nearest viewer")

    def test_a_stale_viewer_status_gives_a_mob_no_zone(self):
        """Review-longmove-capital-rares 4: the record keeps a member's last good status; one older than
        ZONE_MAX_AGE_S (10 s) may say a city it has left, so the mob gets no zone (the usual radius)."""
        from longmove.live import ZONE_MAX_AGE_S, compose
        def zone(age):
            rec = {"ts": 1.0, "members": {"Owenheal": {"id": "2137", "life": "alive", "pos": [1, 2, 3],
                                                       "zone": "Stormwind City", "status_age_s": age}},
                   "mobs": [{"id": "10", "name": "Sewer Beast", "level": 50, "rank": "rare", "reaction": "hostile",
                             "pos": [7, 8, 9], "nearest": "Owenheal"}]}
            return compose(rec, {"ok": True, "age_s": 0.1, "main": "Owenheal", "travel": {"state": "idle"},
                                 "retreat": {"on": False}}, 5.0)["mobs"][0]["zone"]
        self.assertEqual(ZONE_MAX_AGE_S, 10.0)
        self.assertEqual([zone(a) for a in (None, 1.5, 10.0, 10.5, 60.0)],
                         ["Stormwind City", "Stormwind City", "Stormwind City", None, None])

    def test_the_view_passes_on_a_record_mobs_kind_and_roles(self):
        """2026-12-08: the record's mobs carry kind (hostile NPCs are mobs now) and an NPC its roles: danger.py judges a
        hostile NPC in view by the NPC line (kind npc). A record without them gives the view as before."""
        from longmove.live import compose
        rec = {"ts": 1.0, "members": {"Owentank": {"id": "2136", "life": "alive", "pos": [1, 2, 3], "level": 28}},
               "mobs": [{"id": "7", "name": "Tarren Mill Deathguard", "level": 55, "rank": None, "reaction": "hostile",
                         "pos": [4, 5, 6], "kind": "npc", "roles": ["gossip"], "seen_by": {"Owentank": 9.0}},
                        {"id": "8", "name": "Boar", "level": 20, "rank": "normal", "reaction": "neutral",
                         "pos": [7, 8, 9], "kind": "creature"}]}
        v = compose(rec, {"ok": True, "age_s": 0.1, "main": "Owentank", "travel": {"state": "idle"},
                          "retreat": {"on": False}}, 5.0)
        self.assertEqual(v["mobs"], [{"id": "7", "name": "Tarren Mill Deathguard", "level": 55, "rank": None,
                                      "reaction": "hostile", "pos": [4, 5, 6], "zone": None, "kind": "npc",
                                      "roles": ["gossip"]},
                                     {"id": "8", "name": "Boar", "level": 20, "rank": "normal", "reaction": "neutral",
                                      "pos": [7, 8, 9], "zone": None, "kind": "creature"}],
                         "kind / roles beside the capital rule's zone (no nearest viewer here: None)")

    def test_the_view_carries_module_2s_retreat_reason(self):
        """Field report 6: the stop after a retreat names it (module 2's /api/party retreat.why)."""
        from longmove.live import compose
        rec = {"ts": 1.0, "members": {"Owentank": {"id": "2136", "life": "alive", "pos": [1, 2, 3]}}}
        why = "threat 15.48 >= 6.0 (strength 5.0 of 5.0)"
        v = compose(rec, {"ok": True, "age_s": 0.1, "main": "Owentank", "travel": {"state": "fight"},
                          "retreat": {"on": True, "why": why}}, 5.0)
        self.assertEqual((v["retreat"], v["retreat_why"]), (True, why))

    def test_a_lost_fly_answer_is_not_sent_again_but_a_move_is(self):
        """review item 12: the first fly may have started the flight; a second one fails and grounds the rest."""
        from collector import mcp
        from longmove import config
        from longmove.live import GameError, Live as LiveDeps
        made = []

        class Flaky:
            def __init__(self, server):
                made.append(server)
                self.n = 0

            def call(self, tool, **a):
                self.n += 1
                if len(made) == 1:
                    raise mcp.McpError("read timed out")
                return "OK"

            def close(self, timeout=None):
                pass

        live = LiveDeps(dict(config.DEFAULTS), client_factory=Flaky)
        live.snapshot_path = no_snapshot()     # never the project's: a running collector's backoff would pace these
        with self.assertRaises(GameError):
            live.call("Owentank", "fly", target="1", destination=4)
        self.assertEqual(len(made), 1, "fly: no second session, no second fly")
        made.clear()
        self.assertEqual(live.call("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.assertEqual(len(made), 2, "move_to: reopened and sent again")

    def _busy_live(self, answers):
        """A Live whose game answers come from `answers` (an exception is raised, anything else returned);
        -> live, the tools sent, the pauses slept, the sessions opened."""
        from longmove import config
        from longmove.live import Live as LiveDeps
        sent, slept, opened = [], [], []

        class Busy:
            def __init__(self, server):
                opened.append(server)

            def call(self, tool, **a):
                sent.append(tool)
                a = answers.pop(0)
                if isinstance(a, Exception):
                    raise a
                return a

            def close(self, timeout=None):
                pass

        live = LiveDeps(dict(config.DEFAULTS), client_factory=Busy)
        live.snapshot_path = no_snapshot()
        live.sleep = slept.append
        live.log = lambda e: self.fail(f"Live itself logs nothing here: {e}")
        return live, sent, slept, opened

    def test_a_busy_server_refusal_is_sent_again_after_a_pause(self):
        """2026-12-07 12:50:02 UTC: one "move_to: ERR server busy" stopped a walk 116 yd short of Lakeshire."""
        from collector import mcp
        live, sent, slept, opened = self._busy_live([
            mcp.ToolError("move_to: ERR server busy"),
            mcp.ToolError("move_to: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"),
            "OK"])
        asked = []
        self.assertEqual(live.call_patient("Owentank", "move_to", on_busy=lambda **k: asked.append(k), x=1, y=2, z=3),
                         "OK")
        self.assertEqual((sent, slept, len(opened)), (["move_to"] * 3, [1.0, 2.0], 1), "the same session")
        self.assertEqual([(k["member"], k["tool"], k["retry"], k["wait_s"]) for k in asked],
                         [("Owentank", "move_to", 1, 1.0), ("Owentank", "move_to", 2, 2.0)])
        self.assertIn("Too many open files", asked[1]["error"])
        # an "ERR server busy" text answer (not isError) and a dict answer count as well; on_busy is optional
        live, sent, slept, _ = self._busy_live(["ERR server busy", {"ok": False, "error": "server busy"},
                                                {"status": "complete"}])
        self.assertEqual(live.call_patient("Owentank", "path_plan", x=1, y=2, z=3), {"status": "complete"})
        self.assertEqual(slept, [1.0, 2.0])

    def test_a_server_still_busy_after_the_last_pause_fails_as_before(self):
        from collector import mcp
        from longmove.live import GameError
        live, sent, slept, _ = self._busy_live([mcp.ToolError("move_to: ERR server busy")] * 4)
        with self.assertRaises(GameError) as cm:
            live.call_patient("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual(str(cm.exception), "move_to: ERR server busy")
        self.assertEqual((len(sent), slept), (4, [1.0, 2.0, 3.0]))

    def test_a_stop_ends_a_pause_within_a_slice(self):
        """review busy-retry follow-up item 3: the console POSTs stop and kills the service ~4.5 s later."""
        from collector import mcp
        from longmove.live import GameError, PAUSE_SLICE_S
        live, sent, slept, _ = self._busy_live([mcp.ToolError("move_to: ERR server busy"), "OK"])
        with self.assertRaises(GameError):
            live.call_patient("Owentank", "move_to", cancelled=lambda: len(slept) >= 2)
        self.assertEqual((sent, slept), (["move_to"], [PAUSE_SLICE_S] * 2), "no resend after the stop")
        live, sent, slept, _ = self._busy_live([mcp.ToolError("move_to: ERR server busy"), "OK"])
        with self.assertRaises(GameError):
            live.call_patient("Owentank", "move_to", cancelled=lambda: True)
        self.assertEqual((sent, slept), (["move_to"], []), "a stop already asked for: no pause")
        live, sent, slept, _ = self._busy_live([mcp.ToolError("move_to: ERR server busy"), "OK"])
        self.assertEqual(live.call_patient("Owentank", "move_to", cancelled=lambda: False), "OK")
        self.assertEqual((len(sent), sum(slept)), (2, 1.0), "not cancelled: the whole pause, in slices")

    def test_on_busy_false_means_no_pause(self):
        """The walker's answer once a stop is asked for or the service exits: the refusal fails at once."""
        from collector import mcp
        from longmove.live import GameError
        live, sent, slept, _ = self._busy_live([mcp.ToolError("move_to: ERR server busy"), "OK"])
        with self.assertRaises(GameError) as cm:
            live.call_patient("Owentank", "move_to", on_busy=lambda **k: False, x=1, y=2, z=3)
        self.assertEqual((str(cm.exception), sent, slept), ("move_to: ERR server busy", ["move_to"], []))

    def test_busy_is_not_retried_by_call_for_unsafe_tools_or_for_other_errors(self):
        """call (rides, gathering, loot, follow, halt) sends once; call_patient does not wait for fly /
        board_transport / leave_transport / loot / follow (may have been done, or sent again later anyway), nor for
        any other refusal, nor for a bare sidecar transport error (the sidecar is down: no load shedding)."""
        from collector import mcp
        from longmove.live import GameError
        cases = [("call", "move_to", "move_to: ERR server busy")]
        cases += [("call_patient", t, f"{t}: ERR server busy")
                  for t in ("fly", "board_transport", "leave_transport", "loot", "follow")]
        cases += [("call_patient", "move_to", "move_to: ERR target unreachable"),
                  ("call_patient", "move_to", "move_to: sidecar transport error (127.0.0.1:8889): connection refused")]
        for how, tool, err in cases:
            live, sent, slept, _ = self._busy_live([mcp.ToolError(err), "OK"])
            with self.assertRaises(GameError) as cm:
                getattr(live, how)("Owentank", tool)
            self.assertEqual((str(cm.exception), sent, slept), (err, [tool], []), (how, tool, err))

    def test_error_answers_keep_their_texts(self):
        from longmove.live import GameError
        for ans, text in (({"ok": False, "error": "out of range"}, "move_to: out of range"),
                          ({"ok": False}, "move_to: {'ok': False}"),
                          ("  ERR not here ", "move_to: ERR not here")):
            for how in ("call", "call_patient"):
                live, sent, slept, _ = self._busy_live([ans, "OK"])
                with self.assertRaises(GameError) as cm:
                    getattr(live, how)("Owentank", "move_to")
                self.assertEqual((str(cm.exception), len(sent), slept), (text, 1, []), (how, ans))

    def test_busy_and_lost_answers_mixed_reopen_once_only(self):
        """busy -> lost answer (reopened) -> busy -> lost answer: the one reopen is used up, the lost answer's text."""
        from collector import mcp
        from longmove.live import GameError
        live, sent, slept, opened = self._busy_live([mcp.ToolError("move_to: ERR server busy"), mcp.McpError("t1"),
                                                     mcp.ToolError("move_to: ERR server busy"), mcp.McpError("t2")])
        with self.assertRaises(GameError) as cm:
            live.call_patient("Owentank", "move_to")
        self.assertEqual((str(cm.exception), len(sent), slept, len(opened)), ("Owentank move_to: t2", 4, [1.0, 2.0], 2))


class Backoff(unittest.TestCase):
    """Supervisor msg_c559a8784f0f ("longmove 也跟着采集器的退避放慢……统一一个退避状态，别各自乱重试加重 sidecar 负担"): Live
    follows the record's "backoff" (collector/runner.py backoff_state): each member's game calls at least pace_s (3 s)
    apart, a busy refusal sent again once after pace_s; a stale or missing record: no backoff."""

    def live(self, answers=None):
        """A Live with a fake game (answers popped in turn, an exception raised; "OK" when there are none), a fake wall
        clock and monotonic clock moved by its sleep, its own snapshot in a temp dir (none yet). -> live, clk, sent
        [(mono, server, tool)], slept, opened."""
        import tempfile
        from pathlib import Path
        from longmove import config
        from longmove.live import Live as LiveDeps
        clk = {"t": 1_796_000_000.0, "m": 50.0}
        sent, slept, opened = [], [], []
        answers = [] if answers is None else answers

        class Game:
            def __init__(self, server):
                self.server = server
                opened.append(server)

            def call(self, tool, **a):
                sent.append((round(clk["m"], 3), self.server, tool))
                a = answers.pop(0) if answers else "OK"
                if isinstance(a, Exception):
                    raise a
                return a

            def close(self, timeout=None):
                pass

        live = LiveDeps(dict(config.DEFAULTS), client_factory=Game)
        live.snapshot_path = Path(tempfile.mkdtemp()) / "snapshot.json"
        live.clock = lambda: clk["t"]
        live.mono = lambda: clk["m"]

        def sleep(s):
            slept.append(round(s, 3))
            clk["t"] += s
            clk["m"] += s
            if clk.get("pub"):                            # the collector writes a record every round meanwhile
                self.publish(live, clk, *clk["pub"][0], keep_cache=True, **clk["pub"][1])
        live.sleep = sleep
        live.log = lambda e: self.fail(f"Live itself logs nothing here: {e}")
        return live, clk, sent, slept, opened

    def publish(self, live, clk, backoff=None, age=0.5, poll_s=1, keep_cache=False, **rec):
        """A collector record `age` s old, with this backoff; Live reads it at its next read (at once unless
        keep_cache). The record stays `age` s old while the fake clock moves on (a collector that runs)."""
        from collector import snapshot
        on = {"on": True, "since": clk["t"] - 10, "why": "open_files", "poll_s": poll_s, "configured_s": poll_s,
              "pace_s": 3, "extra_s": 3, "slowed": ["status", "wide", "quest", "bags"], "combat": False,
              "clear_s": 60.0, "last": clk["t"] - 10, "error_rounds": 1, "held_rounds": 6}
        snapshot.write(dict({"ts": clk["t"] - age, "poll_s": poll_s, "backoff": on if backoff is True else backoff},
                            **rec), live.snapshot_path)
        clk["pub"] = ((backoff, age, poll_s), rec)
        if not keep_cache:
            live.bo_read_t = None

    def test_backoff_of_the_record(self):
        from collector import snapshot
        from longmove.live import backoff_of, record_stub
        now = 1000.0
        slowed = ["status", "wide", "quest", "bags"]
        b = {"on": True, "since": 990.0, "why": "open_files", "poll_s": 1, "configured_s": 1, "pace_s": 3,
             "extra_s": 3, "slowed": slowed, "combat": False, "clear_s": 60.0, "last": 995.0, "error_rounds": 2,
             "held_rounds": 4}
        on = backoff_of({"ts": now - 1, "poll_s": 1, "backoff": b}, now)
        self.assertEqual(on, {"on": True, "since": 990.0, "why": "open_files", "poll_s": 1, "configured_s": 1,
                              "slowed": slowed, "pace_s": 3.0})
        self.assertEqual(backoff_of(record_stub({"ts": now - 1, "poll_s": 1, "backoff": b, "members": {}}), now), on)
        fight = {"ts": now - 1, "poll_s": 1, "backoff": dict(b, slowed=[], combat=True)}
        self.assertEqual(backoff_of(fight, now)["pace_s"], 3.0, "somebody fights: the collector reads, the pace stays")
        self.assertEqual(backoff_of({"ts": now - 1, "poll_s": 1, "backoff": None}, now), {"on": False, "stale": False})
        self.assertEqual(backoff_of({"ts": now - 1, "poll_s": 1}, now), {"on": False, "stale": False}, "an old one")
        self.assertEqual(backoff_of({"ts": now - 1, "poll_s": 1, "backoff": dict(b, on="yes")}, now)["on"], False)
        for old in (3.1, 60.0, -2.0):          # older than snapshot.is_stale allows a 1 s period, or from the future
            self.assertTrue(snapshot.is_stale({"ts": now - old, "poll_s": 1}, now), old)
            self.assertEqual(backoff_of({"ts": now - old, "poll_s": 1, "backoff": b}, now), {"on": False, "stale": True},
                             old)
        self.assertEqual(backoff_of({"ts": now - 2.9, "poll_s": 1, "backoff": b}, now)["on"], True)
        self.assertEqual((backoff_of(None, now), record_stub(None)), ({"on": False, "stale": True}, None))
        self.assertEqual(backoff_of({"ts": now - 1, "poll_s": 5, "backoff": dict(b, poll_s=5)}, now)["pace_s"], 3.0,
                         "the collector's own 5 s period: the pace still 3 s")
        self.assertEqual(backoff_of({"ts": now - 1, "poll_s": 1, "backoff": dict(b, pace_s=5)}, now)["pace_s"], 5.0)
        for bad in (2, 0, -1, "3", None, True, 61, float("nan")):
            rec = {"ts": now - 1, "poll_s": 1, "backoff": dict(b, pace_s=bad)}
            self.assertEqual(backoff_of(rec, now)["pace_s"], 3.0, bad)
    def test_each_member_s_calls_3_s_apart_while_the_collector_backs_off(self):
        live, clk, sent, slept, _ = self.live()
        self.publish(live, clk, True)
        live.call("Owentank", "path_plan", x=1, y=2, z=3)
        live.call("Owentank", "move_to", x=1, y=2, z=3)        # the step right after its path_plan
        self.assertEqual(slept, [3.0])
        live.call("Owenheal", "move_to", x=1, y=2, z=3)        # another member: its own spacing
        self.assertEqual(slept, [3.0])
        clk["t"] += 1.0
        clk["m"] += 1.0
        self.assertAlmostEqual(live.pace_wait("Owentank"), 2.0)
        self.assertEqual(live.pace_wait("Owenlight"), 0.0, "no call yet")
        live.call_patient("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual(slept, [3.0, 2.0])
        tank_server = sent[0][1]                             # Owentank's server in collector/config.json
        tank = [m for m, s, _ in sent if s == tank_server]
        self.assertEqual([round(b - a, 3) for a, b in zip(tank, tank[1:])], [3.0, 3.0])

    def test_call_now_is_not_held_by_the_backoff_and_counts_for_the_next(self):
        """Supervisor msg_931eb11493bf: the halt of the main (call_now) goes at once while the collector backs off; the
        next call to that member is paced from it."""
        live, clk, sent, slept, _ = self.live()
        self.publish(live, clk, True)
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        clk["t"] += 2.0
        clk["m"] += 2.0
        live.call_now("Owentank", "move_to", x=1, y=2, z=3)    # 2 s after: no wait (a paced call would wait 1 s)
        self.assertEqual(slept, [])
        live.call("Owentank", "look")                          # the next one waits pace_s from the halt, not 1 s
        self.assertEqual(slept, [3.0])
        self.assertEqual([t for _m, _s, t in sent], ["move_to", "move_to", "look"])

    def test_call_now_s_resend_after_a_lost_answer_goes_at_once_too(self):
        """review-mcp-keepalive-final-20261209 item 5 (W): a stop whose answer was lost is sent again once (move_to is
        in RETRY_TOOLS), on a new session, without waiting for the pace either; the next call is paced from it."""
        from collector import mcp
        live, clk, sent, slept, opened = self.live([mcp.McpError("read timed out"), "OK"])
        self.publish(live, clk, True)
        live.sent_t["Owentank"] = clk["m"] - 1.0              # its last call a second ago: a paced one waits 2 s
        self.assertEqual(live.call_now("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.assertEqual((len(sent), len(opened), slept), (2, 2, []), "sent again at once, on a new session")
        self.assertEqual(live.sent_t["Owentank"], clk["m"])
        live.call("Owentank", "look")
        self.assertEqual(slept, [3.0])
        # a lost answer twice: GameError, two sends, no wait
        from longmove.live import GameError
        live, clk, sent, slept, _ = self.live([mcp.McpError("read timed out")] * 2)
        self.publish(live, clk, True)
        live.sent_t["Owentank"] = clk["m"]
        with self.assertRaises(GameError):
            live.call_now("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual((len(sent), slept), (2, []))

    def test_route_s_own_checks_are_paced_like_the_walker_s_calls(self):
        """review-mcp-keepalive-final-20261209 item 2: route's Prober (route/verify.py) runs its path_plan checks of a
        plan's walks (and a status when the snapshot is old) on its own sessions. Live builds it with a client that asks
        Live.route_pace first: while the collector backs off each one waits pace_s after that member's last game call
        (its session's initialize after the wait too) and counts as its last call; without the backoff nothing waits.
        route/ itself is unchanged (RouteService(prober=), Prober(client_factory=))."""
        from unittest import mock
        from longmove import live as live_mod
        live, clk, sent, slept, opened = self.live()
        made, inits, paced = {}, [], []

        class FakeService:
            def __init__(self, cfg=None, links=None, prober=None, **k):
                made["prober"], made["cfg"] = prober, cfg

        class Recorded(live_mod.PacedClient):                 # the sessions make_route hands route (no Prober internals)
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                paced.append(self)

        class RouteSession:                                   # collector.mcp.Client as route's Prober opens it
            def __init__(self, server, config_path=None, timeout=None):
                self.server = server
                inits.append((round(clk["m"], 3), server, timeout))

            def call(self, tool, **a):
                sent.append((round(clk["m"], 3), self.server, "route:" + tool))
                return {"status": "complete"}

            def close(self, timeout=None):
                inits.append(("closed", self.server))
        with mock.patch("route.service.RouteService", FakeService), \
                mock.patch.object(live_mod.mcp, "Client", RouteSession), \
                mock.patch.object(live_mod, "PacedClient", Recorded):
            live_mod.make_route(pace=live.route_pace)
            prober = made["prober"]
            self.assertEqual(prober.members["Owentank"], live.members["Owentank"])
            self.publish(live, clk, True)
            t0 = clk["m"]
            live.call("Owentank", "move_to", x=1, y=2, z=3)    # the walker's step
            prober.call("Owentank", "path_plan", x=1, y=2, z=3)   # route's check right after it: 3 s later
            self.assertEqual(inits, [(t0 + 3.0, live.members["Owentank"], made["cfg"]["plan_timeout_s"])],
                             "its session opens after the wait, with route's own timeout")
            live.call("Owentank", "path_plan", x=1, y=2, z=3)  # the walker's next one: 3 s after route's
            prober.call("Owenheal", "status", fields=["pos"])  # another member: its own spacing
            self.assertEqual(slept, [3.0, 3.0])
            self.assertEqual([(round(t - t0, 3), tool) for t, _s, tool in sent],
                             [(0.0, "move_to"), (3.0, "route:path_plan"), (6.0, "path_plan"), (6.0, "route:status")])
            self.publish(live, clk, None)                     # the backoff ended: nothing waits
            prober.call("Owentank", "path_plan", x=1, y=2, z=3)
            live.call("Owentank", "move_to", x=1, y=2, z=3)
            self.assertEqual(slept, [3.0, 3.0])
            [c for c in paced if c.member == "Owentank" and c.client is not None][0].close(timeout=0.5)
            self.assertEqual(inits[-1], ("closed", live.members["Owentank"]))

    def test_no_pacing_wait_holds_a_member_s_lock(self):
        """review-lows1-20261209 item 1: while the collector backs off, route's check (route_pace, POST /plan's thread)
        and a paced call from another thread (call: a plan's path_plan) wait for the member's pace without its lock,
        so the halt of the main (call_now) goes out at once meanwhile; the waiting one then waits pace_s from it.
        (Before: route_pace slept under the lock and the halt waited for it, 2.9 s; one pace per check in line.)"""
        import threading
        for waiter in ("route_pace", "call"):
            live, clk, sent, slept, _ = self.live()
            self.publish(live, clk, True)
            live.call("Owentank", "move_to", x=1, y=2, z=3)  # the main's step: the next call waits 3 s
            entered, go, real = threading.Event(), threading.Event(), live.sleep

            def sleep(s, entered=entered, go=go, real=real):
                entered.set()
                go.wait(5.0)
                real(s)
            live.sleep = sleep
            if waiter == "route_pace":
                w = threading.Thread(target=live.route_pace, args=("Owentank", "path_plan"), daemon=True)
            else:
                w = threading.Thread(target=live.call, args=("Owentank", "path_plan"), kwargs={"x": 1, "y": 2, "z": 3},
                                     daemon=True)
            w.start()
            try:
                self.assertTrue(entered.wait(5.0), waiter)
                halt = threading.Thread(target=live.call_now, args=("Owentank", "move_to"),
                                        kwargs={"x": 1, "y": 2, "z": 3}, daemon=True)
                halt.start()
                halt.join(2.0)
                self.assertFalse(halt.is_alive(), f"{waiter}: the halt waited for the pace's lock")
                self.assertEqual([t for _m, _s, t in sent], ["move_to", "move_to"], waiter)
            finally:
                go.set()
                w.join(5.0)
            self.assertFalse(w.is_alive(), waiter)
            t_halt = sent[1][0]
            self.assertGreaterEqual(live.sent_t["Owentank"] - t_halt, 3.0 - 1e-6, f"{waiter}: pace_s after the halt")
            if waiter == "call":
                self.assertEqual((sent[2][2], sent[2][0] - t_halt >= 3.0 - 1e-6), ("path_plan", True))

    def _gated(self, live, clk, slept):
        """A sleep whose first call blocks until go is set (entered set first); that first sleep ends where a real one
        would: at its start + s, however far the test moved the clock meanwhile (the rest of the wait only). The later
        ones are the fake sleep. -> (entered, go)."""
        import threading
        entered, go, real, first = threading.Event(), threading.Event(), live.sleep, [True]

        def sleep(s):
            if not first[0]:
                return real(s)
            first[0] = False
            t_in = clk["m"]
            entered.set()
            go.wait(5.0)
            slept.append(round(s, 3))
            rest = max(0.0, t_in + s - clk["m"])
            clk["t"] += rest
            clk["m"] += rest
            if clk.get("pub"):
                self.publish(live, clk, *clk["pub"][0], keep_cache=True, **clk["pub"][1])
        live.sleep = sleep
        return entered, go

    def test_a_waiting_call_looks_again_after_its_sleep(self):
        """review-lows1-followup-20261209 item 2: the halt (call_now) goes out while route's check / a paced call waits
        for its pace, 1.5 s after the step; the waiter wakes 3 s after the step, looks again, sees the halt only 1.5 s
        old and sleeps the 1.5 s left: its call goes pace_s after the halt (a "sleep once and go" waiter sent it 1.5 s
        after the halt)."""
        import threading
        for waiter in ("route_pace", "call"):
            live, clk, sent, slept, _ = self.live()
            self.publish(live, clk, True)
            live.call("Owentank", "move_to", x=1, y=2, z=3)    # the step at 50.0
            entered, go = self._gated(live, clk, slept)
            target = (live.route_pace, ("Owentank", "path_plan"), {}) if waiter == "route_pace" else \
                (live.call, ("Owentank", "path_plan"), {"x": 1, "y": 2, "z": 3})
            w = threading.Thread(target=target[0], args=target[1], kwargs=target[2], daemon=True)
            w.start()
            try:
                self.assertTrue(entered.wait(5.0), waiter)
                clk["t"] += 1.5
                clk["m"] += 1.5
                live.call_now("Owentank", "move_to", x=1, y=2, z=3)   # the halt at 51.5
            finally:
                go.set()
                w.join(5.0)
            self.assertFalse(w.is_alive(), waiter)
            t_halt = sent[1][0]
            self.assertEqual((sent[1][2], t_halt), ("move_to", 51.5), waiter)
            self.assertEqual(slept, [3.0, 1.5], f"{waiter}: one more sleep after the look again")
            self.assertGreaterEqual(live.sent_t["Owentank"] - t_halt, 3.0 - 1e-6, f"{waiter}: pace_s after the halt")
            if waiter == "call":
                self.assertEqual((sent[2][2], sent[2][0]), ("path_plan", 54.5))

    def test_a_lost_answer_s_resend_waits_for_its_pace_outside_the_lock(self):
        """review-lows1-followup-20261209 item 1: a paced call (POST /plan's path_plan from the HTTP thread) whose first
        answer is lost at once waits pace_s for its resend outside the member's lock: the halt of the main (call_now)
        goes out meanwhile (it waited 2.70 s under the lock before), and the resend is paced from the halt."""
        import threading
        from collector import mcp
        live, clk, sent, slept, opened = self.live([mcp.McpError("sidecar transport error"), "OK", "OK"])
        self.publish(live, clk, True)
        entered, go = self._gated(live, clk, slept)
        out = {}
        w = threading.Thread(target=lambda: out.setdefault("a", live.call("Owentank", "path_plan", x=1, y=2, z=3)),
                             daemon=True)
        w.start()
        try:
            self.assertTrue(entered.wait(5.0), "the resend waits for its pace")
            self.assertEqual([t for _m, _s, t in sent], ["path_plan"])
            clk["t"] += 0.3
            clk["m"] += 0.3
            halt = threading.Thread(target=live.call_now, args=("Owentank", "move_to"), kwargs={"x": 1, "y": 2, "z": 3},
                                    daemon=True)
            halt.start()
            halt.join(2.0)
            self.assertFalse(halt.is_alive(), "the halt waited for the resend's pace under the lock")
        finally:
            go.set()
            w.join(5.0)
        self.assertFalse(w.is_alive())
        self.assertEqual(out.get("a"), "OK")
        self.assertEqual([(m, t) for m, _s, t in sent], [(50.0, "path_plan"), (50.3, "move_to"), (53.3, "path_plan")],
                         "the resend pace_s after the halt, on a new session")
        self.assertEqual((slept, len(opened)), ([3.0, 0.3], 2))

    def test_call_once_never_waits_and_defers_while_the_pace_is_not_due(self):
        """docs/design-loot-plus-20261209.md 2.2: loot+'s call_once while the collector backs off: pace not due ->
        Deferred (wait_s, why pace; not a GameError), nothing sent, sent_t untouched, no sleep; once due, one send that
        marks sent_t. Without the backoff it never defers."""
        from longmove.live import Deferred, GameError
        live, clk, sent, slept, _ = self.live()
        self.assertEqual(live.call_once("Owentank", "move_to", x=1, y=2, z=3), "OK")   # no snapshot: no backoff
        self.assertEqual(live.call_once("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.publish(live, clk, True)
        live.sent_t["Owentank"] = clk["m"] - 1.0
        with self.assertRaises(Deferred) as cm:
            live.call_once("Owentank", "loot", target="9")
        self.assertFalse(isinstance(cm.exception, GameError))
        self.assertEqual((cm.exception.why, round(cm.exception.wait_s, 3), cm.exception.member, cm.exception.tool),
                         ("pace", 2.0, "Owentank", "loot"))
        self.assertEqual((len(sent), slept, live.sent_t["Owentank"]), (2, [], clk["m"] - 1.0))
        self.assertEqual(live.call_once("Owenheal", "move_to", x=1, y=2, z=3), "OK", "another member: its own pace")
        clk["t"] += 2.0
        clk["m"] += 2.0
        self.assertEqual(live.call_once("Owentank", "loot", target="9"), "OK")
        self.assertEqual((live.sent_t["Owentank"], [t for _m, _s, t in sent][-1], slept), (clk["m"], "loot", []))
        with self.assertRaises(Deferred):
            live.call_once("Owentank", "loot", target="9")         # paced from that one
        with self.assertRaises(Deferred):
            live.call_once("Owenheal", "move_to")                  # its own call 2 s ago

    def test_call_once_defers_when_another_call_holds_the_member_s_lock(self):
        from longmove.live import Deferred
        live, clk, sent, slept, _ = self.live()
        with live.locks["Owentank"]:
            with self.assertRaises(Deferred) as cm:
                live.call_once("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual((cm.exception.why, cm.exception.wait_s, sent, slept, live.sent_t.get("Owentank")),
                         ("lock", None, [], [], None))
        self.assertEqual(live.call_once("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.assertFalse(live.locks["Owentank"].locked())

    def test_call_once_never_sends_twice(self):
        """A lost answer (McpError, OSError) is not sent again, even for a RETRY_TOOLS tool and with the backoff off:
        the session is dropped, GameError(lost=True); a busy refusal and an error answer: GameError (not lost), one
        send, no pause."""
        from collector import mcp
        from longmove.live import GameError
        for lost in (mcp.McpError("read timed out"), OSError("reset")):
            live, clk, sent, slept, opened = self.live([lost, "OK"])
            with self.assertRaises(GameError) as cm:
                live.call_once("Owentank", "move_to", x=1, y=2, z=3)
            self.assertEqual((cm.exception.lost, len(sent), slept, len(opened)), (True, 1, [], 1), type(lost).__name__)
            self.assertNotIn("Owentank", live.clients, "the session is dropped")
            self.assertEqual(live.call_once("Owentank", "move_to", x=1, y=2, z=3), "OK")
            self.assertEqual(len(opened), 2, "a new session next time")
        for answer in (mcp.ToolError("move_to: ERR server busy"), {"ok": False, "error": "not in range"}, "ERR busy"):
            live, clk, sent, slept, opened = self.live([answer])
            self.publish(live, clk, True)
            with self.assertRaises(GameError) as cm:
                live.call_once("Owentank", "loot", target="9")
            self.assertEqual((cm.exception.lost, len(sent), slept), (False, 1, []), answer)
        live, *_ = self.live()
        with self.assertRaises(GameError):
            live.call_once("Nobody", "look")

    def test_a_busy_refusal_s_pause_holds_no_lock(self):
        """review-lootplus-host-20261209 item 1 (X1): call_patient's first answer is busy; while it pauses before the
        resend, another thread's halt (call_now) goes out at once, with and without the backoff; the resend comes
        after the pause (and, backing off, pace_s after the halt)."""
        import threading
        from collector import mcp
        busy = "move_to: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"
        for backoff in (False, True):
            live, clk, sent, slept, _ = self.live([mcp.ToolError(busy), "OK", "OK"])
            if backoff:
                self.publish(live, clk, True)
            entered, go = self._gated(live, clk, slept)
            out = {}
            a = threading.Thread(target=lambda: out.setdefault("a", live.call_patient("Owentank", "move_to", x=1, y=2,
                                                                                      z=3)), daemon=True)
            a.start()
            try:
                self.assertTrue(entered.wait(5.0), backoff)
                halt = threading.Thread(target=live.call_now, args=("Owentank", "move_to"),
                                        kwargs={"x": 1, "y": 2, "z": 3}, daemon=True)
                halt.start()
                halt.join(2.0)
                self.assertFalse(halt.is_alive(), f"backoff {backoff}: the halt waited for the busy pause's lock")
                self.assertEqual(len(sent), 2, backoff)
            finally:
                go.set()
                a.join(5.0)
            self.assertFalse(a.is_alive())
            self.assertEqual(out.get("a"), "OK")
            self.assertEqual([t for _m, _s, t in sent], ["move_to"] * 3)
            if backoff:
                self.assertGreaterEqual(round(sent[2][0] - sent[1][0], 3), 3.0, "the resend pace_s after the halt")

    def test_a_mark_between_the_wait_and_the_lock_is_waited_for(self):
        """review-lootplus-host-20261209 item 1 (X2): _enter looks at pace_wait again under the lock: another thread's
        call marked between the wait outside the lock and the lock (injected at the first pace_wait): this call goes
        pace_s after that mark, not with it."""
        live, clk, sent, slept, _ = self.live()
        self.publish(live, clk, True)
        orig, n = live.pace_wait, [0]

        def pace_wait(m):
            n[0] += 1
            w = orig(m)
            if n[0] == 1:
                live.sent_t[m] = clk["m"]          # route_pace / call_now of another thread marks right after the look
            return w
        live.pace_wait = pace_wait
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual((sent[0][0], slept), (53.0, [3.0]))

    def test_a_pace_wait_that_raises_lets_go_of_the_lock(self):
        """review-lootplus-host-20261209 item 2: _enter's look under the lock raising (a snapshot is_stale cannot
        take) never keeps the member's lock: the next call and call_once go out."""
        live, clk, sent, slept, _ = self.live()
        orig, n = live.pace_wait, [0]

        def pace_wait(m):
            n[0] += 1
            if n[0] == 2:                          # the second look: the one under the lock
                raise OverflowError("cannot convert float infinity to integer")
            return orig(m)
        live.pace_wait = pace_wait
        with self.assertRaises(OverflowError):
            live.call("Owentank", "move_to", x=1, y=2, z=3)
        self.assertFalse(live.locks["Owentank"].locked())
        self.assertEqual(live.call_once("Owentank", "move_to", x=1, y=2, z=3), "OK")

    def test_call_now_once_is_never_paced_and_never_sent_twice(self):
        """Supervisor msg_50a4f69a2f1f (the exit's B stop of loot+'s walkers): call_now_once goes at once while the
        collector backs off, marks sent_t, a lost answer is not sent again (GameError lost, the session dropped); with
        limit_s the lock is waited that long at most (Deferred "lock"), no new session is opened, and the session's
        timeout is lowered for that call only."""
        import threading
        from collector import mcp
        from longmove.live import Deferred, GameError
        live, clk, sent, slept, opened = self.live([mcp.McpError("read timed out"), "OK"])
        self.publish(live, clk, True)
        live.sent_t["Owentank"] = clk["m"] - 1.0
        with self.assertRaises(GameError) as cm:
            live.call_now_once("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual((cm.exception.lost, len(sent), slept, live.sent_t["Owentank"]), (True, 1, [], clk["m"]))
        self.assertNotIn("Owentank", live.clients)
        with self.assertRaises(GameError):
            live.call_now_once("Owentank", "move_to", limit_s=0.5, x=1, y=2, z=3)
        self.assertEqual((len(sent), len(opened)), (1, 1), "the exit opens no new session")
        self.assertEqual(live.call_now_once("Owentank", "move_to", x=1, y=2, z=3), "OK")
        c = live.clients["Owentank"]
        c.timeout, seen = 5.0, []
        real = c.call
        c.call = lambda tool, **a: (seen.append(c.timeout), real(tool, **a))[1]
        self.assertEqual(live.call_now_once("Owentank", "move_to", limit_s=0.4, x=1, y=2, z=3), "OK")
        self.assertEqual((seen, c.timeout), ([0.4], 5.0))
        held, go = threading.Event(), threading.Event()

        def hold():
            with live.locks["Owentank"]:
                held.set()
                go.wait(5.0)
        t = threading.Thread(target=hold, daemon=True)
        t.start()
        try:
            self.assertTrue(held.wait(5.0))
            with self.assertRaises(Deferred) as cm:
                live.call_now_once("Owentank", "move_to", limit_s=0.05, x=1, y=2, z=3)
            self.assertEqual(cm.exception.why, "lock")
        finally:
            go.set()
            t.join(5.0)

    def test_record_is_the_raw_snapshot_record(self):
        live, clk, *_ = self.live()
        self.assertIsNone(live.record())
        self.publish(live, clk, True, corpses=[{"id": "7"}], members={"Owentank": {"corpse_view": True}})
        rec = live.record()
        self.assertEqual((rec["corpses"], rec["members"]["Owentank"]["corpse_view"]), ([{"id": "7"}], True))
        self.assertTrue(live.backoff()["on"], "the read counts for the backoff too")

    def test_make_route_passes_route_s_sessions_per_member_when_it_has_one(self):
        """review-lows1-20261209 item 3: a route whose config has sessions_per_member (several sessions a member,
        parallel checks) gets it in the Prober make_route builds; a route without it (HEAD's) gets nothing extra."""
        from unittest import mock
        from longmove import live as live_mod
        from route import config as route_config
        seen = []

        class FakeProber:
            def __init__(self, *a, **k):
                seen.append(k)

        class FakeService:
            def __init__(self, **k):
                pass
        base = route_config.load()
        for extra, want in (({"sessions_per_member": 2}, 2), ({}, None)):
            cfg = dict({k: v for k, v in base.items() if k != "sessions_per_member"}, **extra)
            with mock.patch("route.service.RouteService", FakeService), mock.patch("route.verify.Prober", FakeProber), \
                    mock.patch.object(route_config, "load", lambda cfg=cfg: cfg):
                live_mod.make_route(pace=lambda m, t: None)
            self.assertEqual(seen[-1].get("sessions_per_member"), want, extra)
            self.assertIsNotNone(seen[-1].get("client_factory"))

    def test_live_makes_route_with_its_pace(self):
        from unittest import mock
        from longmove import live as live_mod
        live, *_ = self.live()
        seen = []

        class Route:
            cfg = {"speeds": {"run_yd_s": 7.0}, "faction": "alliance"}
            data = {"flight_nodes": []}

            def route(self, req):
                return {"ok": True, "segments": []}
        with mock.patch.object(live_mod, "make_route", lambda **k: seen.append(k) or Route()):
            live.plan({"to": "0:1,2,3"})
            live.plan({"to": "0:1,2,3"})
            live.route = None
            live.node_ids([])
        self.assertEqual(seen, [{"pace": live.route_pace}] * 2, "made on first use, with Live's pace (plan, node_ids)")

    def test_normal_pacing_without_it_after_it_and_with_a_stale_record(self):
        live, clk, sent, slept, _ = self.live()
        for _ in range(3):
            live.call("Owentank", "move_to", x=1, y=2, z=3)    # no snapshot at all
        self.assertEqual((len(sent), slept), (3, []))
        self.assertEqual(live.backoff(), {"on": False, "stale": True})
        self.publish(live, clk, True)
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual(slept, [3.0])
        self.publish(live, clk, None)                         # the collector's record says it ended
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual(slept, [3.0], "back to normal pacing")
        self.publish(live, clk, True, age=30.0)               # a backoff in a stale record: the collector stopped
        self.assertEqual(live.backoff(), {"on": False, "stale": True})
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        self.assertEqual(slept, [3.0], "a stale record is no backoff")

    def test_the_snapshot_is_read_at_most_once_a_second_and_view_reads_it_too(self):
        live, clk, _, slept, _ = self.live()
        self.publish(live, clk, True)
        self.assertTrue(live.backoff()["on"])
        self.publish(live, clk, None)
        live.bo_read_t = clk["m"] - 0.5                       # read half a second ago
        self.assertTrue(live.backoff()["on"], "the copy read 0.5 s ago")
        clk["m"] += 0.5
        self.assertFalse(live.backoff()["on"], "a second old: read again")
        live._get = lambda path, **q: {"ok": True, "age_s": 0.5, "main": "Owentank", "travel": {}, "retreat": {}}
        import time as _time
        clk["t"] = _time.time()
        self.publish(live, clk, True, members={}, mobs=[])
        live.bo_read_t = None
        self.assertIsNotNone(live.view())
        self.assertTrue(live.bo_read_t is not None and live.backoff()["on"], "view's read serves backoff()")

    def test_a_busy_refusal_is_sent_again_once_after_3_s(self):
        from collector import mcp
        from longmove.live import GameError
        tmof = "move_to: sidecar transport error (127.0.0.1:8889): Too many open files (os error 24)"
        live, clk, sent, slept, _ = self.live([mcp.ToolError(tmof), "OK"])
        self.publish(live, clk, True)
        asked = []
        self.assertEqual(live.call_patient("Owentank", "move_to", on_busy=lambda **k: asked.append(k)), "OK")
        self.assertEqual((len(sent), slept), (2, [3.0]), "one resend, 3 s later (no 1 / 2 s)")
        self.assertEqual([(k["retry"], k["wait_s"]) for k in asked], [(1, 3.0)])
        self.assertGreaterEqual(sent[1][0] - sent[0][0], 3.0)
        live, clk, sent, slept, _ = self.live([mcp.ToolError(tmof), mcp.ToolError("move_to: ERR server busy"), "OK"])
        self.publish(live, clk, True)
        with self.assertRaises(GameError) as cm:
            live.call_patient("Owentank", "path_plan")
        self.assertEqual((str(cm.exception), len(sent), slept), ("move_to: ERR server busy", 2, [3.0]))
        # the backoff begins after the first refusal: its resend no sooner than 3 s after the first send, and no other
        live, clk, sent, slept, _ = self.live([mcp.ToolError(tmof), mcp.ToolError(tmof), "OK"])
        with self.assertRaises(GameError):
            live.call_patient("Owentank", "move_to", on_busy=lambda **k: self.publish(live, clk, True))
        self.assertEqual((len(sent), slept, sent[1][0] - sent[0][0]), (2, [1.0, 2.0], 3.0))
        # without the backoff: 1, 2, 3 s as before
        live, clk, sent, slept, _ = self.live([mcp.ToolError(tmof)] * 3 + ["OK"])
        self.assertEqual(live.call_patient("Owentank", "move_to"), "OK")
        self.assertEqual(slept, [1.0, 2.0, 3.0])

    def test_a_lost_answer_s_resend_and_its_new_session_wait_too(self):
        from collector import mcp
        live, clk, sent, slept, opened = self.live([mcp.McpError("read timed out"), "OK"])
        self.publish(live, clk, True)
        self.assertEqual(live.call("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.assertEqual((len(sent), len(opened), slept), (2, 2, [3.0]))

    def test_a_stop_ends_the_wait_and_the_call_is_not_sent(self):
        from longmove.live import GameError, PAUSE_SLICE_S
        live, clk, sent, slept, _ = self.live()
        self.publish(live, clk, True)
        live.call("Owentank", "move_to", x=1, y=2, z=3)
        with self.assertRaises(GameError) as cm:
            live.call_patient("Owentank", "move_to", cancelled=lambda: len(slept) >= 2, x=1, y=2, z=3)
        self.assertIn("not sent", str(cm.exception))
        self.assertEqual((len(sent), slept), (1, [PAUSE_SLICE_S] * 2))
        live.call("Owentank", "move_to", x=1, y=2, z=3)        # a halt (plain call): the whole wait, then sent
        self.assertEqual((len(sent), round(sum(slept), 3)), (2, 3.0))


class DangerPlan(unittest.TestCase):
    """W-D fix round (Supervisor msg_fdda1f22866f): POST /api/longmove/plan says when the danger memory refuses a start
    now; the plan is otherwise the same, the start judges again (the real walker on test_engine's simulated party)."""

    def test_post_plan_says_a_start_would_be_refused(self):
        from longmove.tests.test_engine import LONG, World, sam_entry, walker
        wd = World(LONG)
        wd.danger_in = {"entries": [sam_entry((400.0, 20.0, 0.0, wd.now - 30.0))]}
        srv = make_server(walker(wd), threading.Lock(), 0)
        serve_in_thread(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def post(path, body):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())
        try:
            p = post("/api/longmove/plan", {"to": "0:1,2,3"})
            self.assertTrue(p["ok"], p)
            self.assertEqual(p["segments"], LONG)
            self.assertTrue(p["warnings"][0].startswith("按现在的危险记忆，出发会被拒（终点附近有高等级怪：Samantha Swifthoof"),
                            p["warnings"])
            self.assertEqual(p["would_refuse"]["text"], p["warnings"][0])
            s = post("/api/longmove/start", {"to": "0:1,2,3"})
            self.assertFalse(s["ok"])
            self.assertTrue(s["error"].startswith("没有出发：终点附近有高等级怪：Samantha Swifthoof"), s["error"])
            self.assertNotIn("would_refuse", post("/api/longmove/plan", {"to": "0:1,2,3", "from": "0:5,5,5"}),
                             "not from somewhere else than the main")
            # Supervisor msg_2aa2bbba7b6f: plan takes ignore_danger as start does
            p = post("/api/longmove/plan", {"to": "0:1,2,3", "ignore_danger": [" Samantha Swifthoof "]})
            self.assertEqual((p["ok"], p.get("warnings"), "would_refuse" in p), (True, [], False), p)
            for bad in ("Samantha Swifthoof", [""], [1], ["x"] * 11):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    post("/api/longmove/plan", {"to": "0:1,2,3", "ignore_danger": bad})
                self.assertEqual(cm.exception.code, 400, bad)
                self.assertIn("'ignore_danger' must be a list", json.loads(cm.exception.read())["error"])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
