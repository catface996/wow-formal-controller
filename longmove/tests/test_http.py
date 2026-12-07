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

    def request_stop(self):
        self.calls.append(("stop",))
        return {"ok": True, "phase": "stopping"}

    def teach(self, discovered, undiscovered):
        self.calls.append(("teach", discovered, undiscovered))
        return {"ok": True}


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

    def post(self, path, body, ctype="application/json", origin=None):
        h = {"Content-Type": ctype}
        if origin:
            h["Origin"] = origin
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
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

    def test_plan_start_stop_reach_the_walker(self):
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Menethil"})[0], 200)
        self.assertEqual(self.post("/api/longmove/start", {"to": " 0:1,2,3 "}, origin=self.base)[0], 200)
        self.assertEqual(self.post("/api/longmove/stop", {})[0], 200)
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Darkshire", "from": "0:-3688.6,-838.1,11.2"})[0], 200)
        self.assertEqual(self.w.calls, [("plan", "node:Menethil"), ("plan", "0:1,2,3"), ("start", "0:1,2,3"), ("stop",),
                                        ("plan", "node:Darkshire", "0:-3688.6,-838.1,11.2", None)])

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
        self.assertEqual(self.w.calls[-1], ("plan", "0:1,2,3", None, None, {"walk_only": True}))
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
        with self.assertRaises(GameError):
            live.call("Owentank", "fly", target="1", destination=4)
        self.assertEqual(len(made), 1, "fly: no second session, no second fly")
        made.clear()
        self.assertEqual(live.call("Owentank", "move_to", x=1, y=2, z=3), "OK")
        self.assertEqual(len(made), 2, "move_to: reopened and sent again")


if __name__ == "__main__":
    unittest.main()
