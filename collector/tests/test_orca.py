"""Orca sessions and the standing-still watch (wow commander 2026-12-13 msg_67bb4cbac3b0 / msg_de7aeecb0fca):
collector/orca.py, collector/idle.py and their HTTP routes. No real orca call: the sender is a fake.
python -m unittest discover -s collector/tests -t ."""
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from collector import idle, orca, sightings_http
from collector.sightings import Sightings

H1 = "term_09c83348-b7ba-43f1-a328-35d3367235b5"
H2 = "term_40b94111-b97a-40d9-8d3d-1c2e3cafcf2d"
H3 = "term_00000000-1111-2222-3333-444444444444"
NAMES = ["Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade"]


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def registry(send=None, clock=None, path=None):
    d = Path(tempfile.mkdtemp())
    lines = []
    sent = []

    def fake(h, subject, body):
        sent.append((h, subject, body))
        return {"ok": True, "message_id": "msg_1"}
    r = orca.Registry(path or d / "orca_sessions.json", send=send or fake, clock=clock or Clock(), log=lines.append)
    return r, sent, lines


class Register(unittest.TestCase):
    def test_bad_handle_role_event(self):
        r, _, _ = registry()
        for h in ("09c83348-b7ba-43f1-a328-35d3367235b5", "term_09c83348", "term_09C83348-B7BA-43F1-A328-35D3367235B5",
                  "term_09c83348-b7ba-43f1-a328-35d3367235b5 ", "term_09c83348-b7ba-43f1-a328-35d3367235b5;rm -rf",
                  "--to", "", None, 5):
            self.assertFalse(r.register(h, "commander")["ok"], h)
        self.assertFalse(r.register(H1, "admin")["ok"])
        self.assertFalse(r.register(H1, "commander", ["idle", "everything"])["ok"])
        self.assertFalse(r.register(H1, "commander", [])["ok"])
        self.assertEqual(r.list()["sessions"], [])

    def test_register_again_replaces_one_entry_a_handle(self):
        r, _, lines = registry()
        a = r.register(H1, "commander")
        self.assertEqual((a["ok"], a["updated"], a["session"]["events"]), (True, False, ["all"]))
        b = r.register(H1, "navigator", ["idle", "grind"])
        self.assertEqual((b["ok"], b["updated"], b["session"]["role"], b["session"]["events"]),
                         (True, True, "navigator", ["grind", "idle"]))
        self.assertEqual(len(r.list()["sessions"]), 1)
        self.assertEqual([x.get("updated") for x in lines if x.get("orca") == "register"], [False, True])

    def test_at_most_16(self):
        r, _, _ = registry()
        for k in range(16):
            self.assertTrue(r.register(f"term_{k:08x}-0000-0000-0000-000000000000", "lizard")["ok"])
        self.assertFalse(r.register(H1, "lizard")["ok"])
        self.assertTrue(r.register("term_00000000-0000-0000-0000-000000000000", "commander")["ok"], "an update is fine")

    def test_unregister(self):
        r, _, _ = registry()
        r.register(H1, "commander")
        self.assertEqual(r.unregister(H1), {"ok": True, "removed": True})
        self.assertEqual(r.unregister(H1), {"ok": True, "removed": False})

    def test_persisted_and_read_back_a_broken_file_is_empty(self):
        d = Path(tempfile.mkdtemp())
        p = d / "orca_sessions.json"
        r, _, _ = registry(path=p)
        r.register(H1, "commander")
        r.register(H2, "lizard", ["idle"])
        r2, _, _ = registry(path=p)
        self.assertEqual([(s["handle"], s["role"], s["events"]) for s in r2.list()["sessions"]],
                         [(H1, "commander", ["all"]), (H2, "lizard", ["idle"])])
        p.write_text("{broken", encoding="utf-8")
        r3, _, lines = registry(path=p)
        self.assertEqual(r3.list()["sessions"], [])
        self.assertTrue([x for x in lines if "orca_error" in x])


class Notify(unittest.TestCase):
    def test_who_gets_what(self):
        r, sent, _ = registry()
        r.register(H1, "commander")                       # all
        r.register(H2, "lizard", ["idle"])
        r.register(H3, "navigator", ["grind"])
        self.assertEqual(r.targets("idle"), sorted([H1, H2]))
        self.assertEqual(r.targets("grind"), sorted([H1, H3]))
        self.assertEqual(r.targets("longmove"), [H1])
        self.assertEqual(r.targets("grind", role="navigator"), [H3])
        out = r.notify("idle", "x")
        self.assertEqual(out["to"], sorted([H1, H2]))
        while not r.q.empty():
            r.send_now(*r.q.get())
        self.assertEqual([s[0] for s in sent], sorted([H1, H2]))
        self.assertFalse(r.notify("all", "x")["ok"])
        self.assertFalse(r.notify("idle", "  ")["ok"])
        self.assertFalse(r.notify("idle", "x", role="boss")["ok"])

    def test_backoff_drops_never_queues_and_clears_on_success(self):
        clock = Clock()
        results = [{"ok": False, "error": "exit 1", "kind": "error"}] * 2 + [{"ok": True, "message_id": "msg_2"}]
        calls = []

        def send(h, s, b):
            calls.append(h)
            return results[len(calls) - 1]
        r, _, lines = registry(send=send, clock=clock)
        r.register(H1, "commander")
        r.send_now(*((H1,) + (None,) * 0), "s", "t", "idle")
        st = r.state[H1]
        self.assertEqual((st["fails"], st["until"]), (1, 1060.0))
        self.assertEqual(r.notify("idle", "again")["dropped"], [H1])
        self.assertEqual((r.q.qsize(), st["dropped"]), (0, 1), "dropped and counted, not queued")
        clock.t = 1061.0
        self.assertEqual(r.notify("idle", "after")["to"], [H1])
        r.send_now(*r.q.get())
        self.assertEqual((st["fails"], st["until"]), (2, 1061.0 + 120.0), "doubled")
        clock.t = 1200.0
        r.notify("idle", "ok now")
        r.send_now(*r.q.get())
        self.assertEqual((st["fails"], st["until"], st["last"]["ok"]), (0, 0.0, True))
        self.assertEqual([x["orca_send"] for x in lines if "orca_send" in x], ["failed", "dropped", "failed", "ok"])

    def test_the_command_is_an_argument_list_the_body_in_a_file(self):
        seen = {}

        class P:
            def __init__(self, argv, **kw):
                seen["argv"], seen["kw"] = argv, kw
                i = argv.index("--body-file") + 1
                seen["body"] = Path(argv[i]).read_text(encoding="utf-8")
                kw["stdout"].write(b"messageId=msg_abc123 ok\n")

            def wait(self, timeout=None):
                return 0
        body = "grind --level-below 6 停了；--to x"
        r = orca.send_once(H1, "-注册测试", body, exe="/usr/bin/orca", popen=P)
        self.assertEqual(r, {"ok": True, "message_id": "msg_abc123"})
        argv = seen["argv"]
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[:8], ["/usr/bin/orca", "orchestration", "send", "--to", H1, "--type", "status", "--subject"])
        self.assertEqual(argv[8], "－注册测试", "a leading - of the subject made full-width")
        self.assertEqual(argv[9], "--body-file")
        self.assertNotIn(body, " ".join(argv), "the body is no argument")
        self.assertEqual(seen["body"], body)
        self.assertIs(seen["kw"].get("shell"), False)
        self.assertFalse(Path(argv[10]).exists(), "the temp file is gone")

    def test_a_failing_or_missing_orca(self):
        class Bad:
            def __init__(self, argv, **kw):
                kw["stderr"].write(b"error: unknown terminal")

            def wait(self, timeout=None):
                return 2
        r = orca.send_once(H1, "s", "b", exe="/usr/bin/orca", popen=Bad)
        self.assertEqual((r["ok"], r["kind"]), (False, "error"))
        self.assertIn("unknown terminal", r["error"])
        real = orca.orca_exe
        orca.orca_exe = lambda: None      # review-524fae4 item 5: no orca on this machine, whatever PATH holds
        try:
            r = orca.send_once(H1, "s", "b", popen=Bad)
        finally:
            orca.orca_exe = real
        self.assertEqual((r["ok"], r["kind"]), (False, "error"))
        self.assertIn("orca CLI not found", r["error"])

    def test_a_timeout_kills_reaps_and_cleans_up(self):
        seen = {}

        class Hang:
            def __init__(self, argv, **kw):
                seen["file"] = Path(argv[argv.index("--body-file") + 1])
                seen["waits"], seen["killed"] = [], False

            def wait(self, timeout=None):
                seen["waits"].append(timeout)
                if not seen["killed"]:
                    raise orca.subprocess.TimeoutExpired("orca", timeout)
                return -9

            def kill(self):
                seen["killed"] = True
        r = orca.send_once(H1, "s", "b", exe="/usr/bin/orca", timeout=0.5, popen=Hang)
        self.assertEqual((r["ok"], r["kind"]), (False, "timeout"))
        self.assertTrue(seen["killed"])
        self.assertEqual(seen["waits"], [0.5, 5], "killed, then reaped")
        self.assertFalse(seen["file"].exists(), "the temp file is gone after a timeout")

        class Boom:
            def __init__(self, argv, **kw):
                seen["file2"] = Path(argv[argv.index("--body-file") + 1])
                raise OSError("exec format error")
        r = orca.send_once(H1, "s", "b", exe="/usr/bin/orca", popen=Boom)
        self.assertFalse(r["ok"])
        self.assertFalse(seen["file2"].exists(), "and after a failure to start")


def rec(**over):
    ms = {n: {"ok": True, "pos": [0.0, float(i) * 10, 0.0], "alive": True, "combat": False, "attacked": False,
              "flying": False, "transport": False, "zone": "Stranglethorn Vale"} for i, n in enumerate(NAMES)}
    for n, kw in over.items():
        ms[n].update(kw)
    return {"members": ms}


class Idle(unittest.TestCase):
    def watch(self, **cfg):
        d = Path(tempfile.mkdtemp())
        return idle.IdleWatch(cfg or None, override_path=d / "idle_config.json", members=NAMES)

    def run_for(self, w, secs, step=10.0, t0=0.0, mk=lambda t: rec(), state=lambda: {}):
        out, t = [], t0
        while t <= t0 + secs:
            a = w.feed(mk(t), t, state=state)
            if a:
                out.append((t, a))
            t += step
        return out

    def test_exactly_t_then_once(self):
        w = self.watch()
        got = self.run_for(w, 179, step=1.0)
        self.assertEqual(got, [], "179 s: nothing")
        a = w.feed(rec(), 180.0)
        self.assertEqual(sorted(x["name"] for x in a["members"]), sorted(NAMES), "at 180 s: all five in one message")
        self.assertEqual(self.run_for(w, 600, t0=181.0), [], "the same stand: once")

    def test_moving_resets_a_small_step_does_not(self):
        w = self.watch()
        self.run_for(w, 180, step=1.0)
        moved = lambda t: rec(Owenheal={"pos": [5.0, 20.0, 0.0]}, Owenblade={"pos": [0.0, 41.0, 0.0]})
        self.assertEqual(self.run_for(w, 100, t0=200.0, mk=moved), [], "within min_gap / not yet again")
        got = self.run_for(w, 200, t0=300.0, mk=moved)
        self.assertEqual([[x["name"] for x in a["members"]] for _, a in got], [["Owenheal"]],
                         "Owenheal moved 5 yd: reset, then reported again; Owenblade 1 yd: not reset")

    def test_merge_and_rate_limit(self):
        w = self.watch(members={"Owenheal": {"after_s": 60.0}})
        got = self.run_for(w, 200, step=10.0)
        self.assertEqual([(t, sorted(x["name"] for x in a["members"])) for t, a in got],
                         [(60.0, ["Owenheal"]), (180.0, sorted(n for n in NAMES if n != "Owenheal"))])
        w2 = self.watch(min_gap_s=120.0, members={"Owenheal": {"after_s": 60.0}})
        got = self.run_for(w2, 300, step=10.0)
        self.assertEqual([(t, len(a["members"])) for t, a in got], [(60.0, 1), (180.0, 4)])
        w3 = self.watch(min_gap_s=300.0, members={"Owenheal": {"after_s": 60.0}})
        got = self.run_for(w3, 400, step=10.0)
        self.assertEqual([(t, len(a["members"])) for t, a in got], [(60.0, 1), (360.0, 4)], "held until the gap is over")

    def test_combat_dead_ride_or_unread_not_counted(self):
        for kw in ({"combat": True}, {"attacked": True}, {"alive": False}, {"flying": True}, {"transport": True},
                   {"ok": False}):
            w = self.watch()
            got = self.run_for(w, 400, mk=lambda t, kw=kw: rec(**{n: kw for n in NAMES}))
            self.assertEqual(got, [], kw)
        w = self.watch()
        got = self.run_for(w, 300, mk=lambda t: rec(Owenheal={"combat": t < 100}))
        names = [x["name"] for _, a in got for x in a["members"]]
        self.assertNotIn("Owenheal", names[:4], "the fight restarted its clock")
        w = self.watch(report_dead=True, report_combat=True)
        got = self.run_for(w, 200, mk=lambda t: rec(Owenheal={"alive": False}, Owenblade={"combat": True}))
        self.assertEqual(len(got[0][1]["members"]), 5, "both reported when asked for")

    def test_the_text(self):
        w = self.watch()
        self.run_for(w, 179, step=1.0)
        a = w.feed(rec(Owenheal={"pos": [-11544.4, -591.2, 29.0]}), 180.0,
                   state=lambda: {"travel": "idle", "longmove": "idle", "grind": True})
        # review-524fae4 item 5: Owenheal moved away at 180 s (his clock starts again), the other four are told
        self.assertEqual(sorted(x["name"] for x in a["members"]), sorted(n for n in NAMES if n != "Owenheal"))
        self.assertNotIn("Owenheal", a["text"])
        w = self.watch()
        w.feed(rec(Owenheal={"pos": [-11544.4, -591.2, 29.0]}), 0.0)
        a = w.feed(rec(Owenheal={"pos": [-11544.4, -591.2, 29.0]}), 192.0,
                   state=lambda: {"travel": "idle", "longmove": "idle", "grind": True})
        self.assertIn("【静止】Owenheal 在 Stranglethorn Vale (-11544,-591,29) 已经 3 分 12 秒没动（3 码内）；不在战斗、活着",
                      a["text"])
        self.assertIn("travel idle；longmove idle；grind 在跑", a["text"])
        self.assertTrue(a["text"].endswith(idle.HINT))
        self.assertNotIn("--", a["text"])

    def test_config_api_ranges_and_persisted(self):
        d = Path(tempfile.mkdtemp())
        w = idle.IdleWatch({"after_s": 240}, override_path=d / "idle_config.json", members=NAMES)
        self.assertEqual(w.config()["after_s"], 240.0)
        self.assertFalse(w.set_config({"after_s": 5})["ok"])
        self.assertFalse(w.set_config({"distance_yd": "3"})["ok"])
        self.assertFalse(w.set_config({"members": {"Nobody": {"after_s": 60}}})["ok"])
        self.assertFalse(w.set_config({"size": 1})["ok"])
        self.assertTrue(w.set_config({"after_s": 300, "members": {"Owenheal": {"distance_yd": 5}}})["ok"])
        w2 = idle.IdleWatch({"after_s": 240}, override_path=d / "idle_config.json", members=NAMES)
        c = w2.config()
        self.assertEqual((c["after_s"], c["members"]["Owenheal"]["distance_yd"], c["report_dead"], c["report_combat"]),
                         (300.0, 5.0, False, False), "the API's values over config.local.json, kept")


class Http(unittest.TestCase):
    def setUp(self):
        self.reg, self.sent, _ = registry()
        d = Path(tempfile.mkdtemp())
        self.idle = idle.IdleWatch(None, override_path=d / "idle_config.json", members=NAMES)
        self.srv = sightings_http.start(Sightings(), 0, orca=self.reg, idle=self.idle)
        self.port = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, body=None, host=None, ctype="application/json", origin=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if ctype:
            h["Content-Type"] = ctype
        if origin:
            h["Origin"] = origin
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = (r.status, json.loads(r.read().decode() or "{}"))
        c.close()
        return out

    def test_routes(self):
        self.assertEqual(self.req("POST", "/api/orca/register", {"handle": H1, "role": "commander"})[0], 200)
        self.assertEqual(self.req("POST", "/api/orca/register", {"handle": "term_x", "role": "commander"})[0], 400)
        st, d = self.req("GET", "/api/orca/sessions")
        self.assertEqual((st, [s["handle"] for s in d["sessions"]]), (200, [H1]))
        st, d = self.req("POST", "/api/orca/notify", {"event": "idle", "text": "测试"})
        self.assertEqual((st, d["to"]), (200, [H1]))
        self.assertEqual(self.req("POST", "/api/orca/notify", {"event": "x", "text": "t"})[0], 400)
        st, d = self.req("DELETE", f"/api/orca/register/{H1}")
        self.assertEqual((st, d["removed"]), (200, True))
        st, d = self.req("GET", "/api/idle/config")
        self.assertEqual((st, d["config"]["after_s"]), (200, 180.0))
        self.assertEqual(self.req("POST", "/api/idle/config", {"after_s": 240})[1]["config"]["after_s"], 240.0)
        self.assertEqual(self.req("POST", "/api/idle/config", {"after_s": 1})[0], 400)

    def test_host_and_body_checks(self):
        self.assertEqual(self.req("POST", "/api/orca/register", {"handle": H1, "role": "commander"},
                                  host="evil.example:80")[0], 403)
        self.assertEqual(self.req("GET", "/api/orca/sessions", host="evil.example:80")[0], 403)
        self.assertEqual(self.req("POST", "/api/orca/register", b"{not json")[0], 400)
        self.assertEqual(self.req("POST", "/api/orca/register", b"[1,2]")[0], 400)
        self.assertEqual(self.req("POST", "/api/nothing", {})[0], 404)

    def test_cross_site_writes_refused(self):
        """review-524fae4 item 1: a browser page's no-preflight POST (text/plain, its own Origin) is refused; nothing
        is queued or saved. The server's own Origin and no Origin (the CLI, grind) still work."""
        self.reg.register(H1, "commander")
        evil = "https://evil.example"
        for path, body in (("/api/orca/notify", {"event": "idle", "text": "做点坏事"}),
                           ("/api/idle/config", {"enabled": False}),
                           ("/api/orca/register", {"handle": H2, "role": "lizard"})):
            self.assertEqual(self.req("POST", path, body, ctype="text/plain", origin=evil)[0], 403, path)
            self.assertEqual(self.req("POST", path, body, ctype="text/plain")[0], 415, path)
            self.assertEqual(self.req("POST", path, body, ctype=None)[0], 415, path)
            self.assertEqual(self.req("POST", path, body, origin=evil)[0], 403, path)
            self.assertEqual(self.req("POST", path, body, origin="http://localhost:1")[0], 403, "another port")
        self.assertEqual(self.req("POST", "/api/orca/notify", {"event": "idle", "text": "x"}, origin="null")[0], 403,
                         "a sandboxed page's Origin: null")
        self.assertEqual(self.req("DELETE", f"/api/orca/register/{H1}", origin=evil)[0], 403)
        self.assertEqual(self.req("DELETE", f"/api/orca/register/{H1}", origin="null")[0], 403)
        self.assertTrue(self.reg.q.empty(), "nothing queued")
        self.assertTrue(self.idle.config()["enabled"], "nothing saved")
        self.assertEqual([s["handle"] for s in self.reg.list()["sessions"]], [H1])
        self.assertEqual(self.req("POST", "/api/idle/config", {"after_s": 200}, ctype="application/json; charset=utf-8",
                                  origin=f"http://127.0.0.1:{self.port}")[0], 200, "its own page")
        self.assertEqual(self.req("POST", "/api/orca/notify", {"event": "idle", "text": "ok"})[0], 200, "no Origin")

    def test_the_command_line_goes_through_http(self):
        out = orca._call("POST", "/api/orca/register", {"handle": H2, "role": "lizard", "events": ["idle"]},
                         port=self.port)
        self.assertTrue(out["ok"])
        self.assertTrue(orca.notify_http("idle", "x", port=self.port)["ok"])
        self.assertEqual(orca._call("GET", "/api/orca/sessions", port=self.port)["sessions"][0]["handle"], H2)


class ReviewFixes(unittest.TestCase):
    """review-524fae4 items 2-4, 6, 8, 9."""

    def test_queued_messages_respect_a_backoff_that_began_after_queueing(self):
        clock = Clock()
        calls = []

        def send(h, s, b):
            calls.append(b)
            return {"ok": False, "error": "exit 1", "kind": "error"}
        r, _, lines = registry(send=send, clock=clock)
        r.register(H1, "commander")
        for i in range(5):
            r.notify("idle", f"m{i}")
        while not r.q.empty():
            r.send_now(*r.q.get())
        self.assertEqual(calls, ["【采集自动通知】m0"], "one try; the other four meet the backoff")
        st = r.state[H1]
        self.assertEqual((st["fails"], st["dropped"], st["until"]), (1, 4, 1060.0))
        self.assertEqual([x.get("why") for x in lines if x.get("orca_send") == "dropped"], ["backoff"] * 4)

    def test_backoff_doubles_up_to_900(self):
        clock = Clock()
        r, _, _ = registry(send=lambda h, s, b: {"ok": False, "error": "x"}, clock=clock)
        r.register(H1, "commander")
        waits = []
        for _ in range(7):
            clock.t = r.state.get(H1, {}).get("until", clock.t) + 1
            r.send_now(H1, "s", "t", "idle")
            waits.append(r.state[H1]["until"] - clock.t)
        self.assertEqual(waits, [60.0, 120.0, 240.0, 480.0, 900.0, 900.0, 900.0])

    def test_unregistered_not_sent_and_no_state_inherited(self):
        r, sent, lines = registry()
        r.register(H1, "commander")
        r.notify("idle", "a")
        r.notify("idle", "b")
        r.state[H1]["until"] = 0.0
        r.unregister(H1)
        while not r.q.empty():
            self.assertIsNone(r.send_now(*r.q.get()))
        self.assertEqual(sent, [])
        self.assertNotIn(H1, r.state)
        r.register(H1, "commander")
        self.assertEqual(r.list()["sessions"][0]["send"], {}, "a fresh start")
        self.assertEqual([x.get("why") for x in lines if x.get("orca_send") == "dropped"], ["unregistered"] * 2)

    def test_unregistered_while_sending_keeps_no_state(self):
        r = None

        def send(h, s, b):
            r.unregister(h)
            return {"ok": False, "error": "x"}
        r, _, _ = registry(send=send)
        r.register(H1, "commander")
        r.notify("idle", "a")
        r.send_now(*r.q.get())
        self.assertNotIn(H1, r.state)

    def test_queue_full_drops_and_counts(self):
        r, _, lines = registry()
        r.register(H1, "commander")
        for i in range(orca.QUEUE_MAX):
            self.assertEqual(r.notify("idle", f"m{i}")["to"], [H1])
        out = r.notify("idle", "one too many")
        self.assertEqual((out["to"], out["dropped"]), ([], [H1]))
        self.assertEqual(r.state[H1]["dropped"], 1)

    def test_sender_thread_sends_and_close_counts_what_is_left(self):
        done = threading.Event()
        sent = []

        def send(h, s, b):
            sent.append(b)
            done.set()
            return {"ok": True, "message_id": "msg_9"}
        r, _, lines = registry(send=send)
        r.register(H1, "commander")
        r.start()
        r.notify("idle", "hello")
        self.assertTrue(done.wait(5))
        self.assertEqual(sent, ["【采集自动通知】hello"])
        r.close()
        r.thread.join(5)
        self.assertFalse(r.thread.is_alive(), "the sender stops")
        r2, _, lines2 = registry()     # not started: close counts what is still queued
        r2.register(H1, "commander")
        r2.notify("idle", "x")
        r2.notify("idle", "y")
        r2.close()
        self.assertEqual([(x["count"], x["why"]) for x in lines2 if x.get("orca_send") == "dropped"], [(2, "close")])

    def test_register_and_unregister_edge_cases(self):
        r, _, _ = registry()
        self.assertFalse(r.unregister("garbage")["ok"])
        self.assertFalse(r.unregister("../../etc/passwd")["ok"])
        self.assertFalse(r.notify("idle", "x", subject=5)["ok"])
        out = r.register(H1, "commander")
        self.assertEqual(out["session"]["handle"], H1)
        out["session"]["role"] = "changed"
        self.assertEqual(r.list()["sessions"][0]["role"], "commander", "the answer is a copy")

    def test_a_failed_save_registers_nothing(self):
        r, _, _ = registry()
        r.register(H1, "commander")

        def boom():
            raise OSError("disk full")
        r.save = boom
        self.assertFalse(r.register(H2, "lizard")["ok"])
        self.assertFalse(r.register(H1, "navigator")["ok"])
        self.assertEqual([(s["handle"], s["role"]) for s in r.list()["sessions"]], [(H1, "commander")])
        self.assertFalse(r.unregister(H1)["ok"])
        self.assertEqual(len(r.list()["sessions"]), 1, "memory = file")

    def test_one_bad_entry_keeps_the_others_a_broken_file_is_kept(self):
        d = Path(tempfile.mkdtemp())
        p = d / "orca_sessions.json"
        p.write_text(json.dumps({"schema": 1, "sessions": [
            {"handle": H1, "role": "commander", "events": ["all"], "registered_t": 1.0}, "junk",
            {"handle": "term_x", "role": "lizard"}, {"handle": H2, "role": "lizard", "events": ["idle"]}]}))
        r, _, lines = registry(path=p)
        self.assertEqual(sorted(r.sessions), sorted([H1, H2]))
        self.assertTrue(any("跳过 2 条" in x.get("orca_error", "") for x in lines))
        p.write_text("{not json")
        r, _, lines = registry(path=p)
        self.assertEqual(r.sessions, {})
        self.assertEqual(p.with_suffix(".bad").read_text(), "{not json", "kept before a save replaces it")

    def test_http_bodies(self):
        reg, _, _ = registry()
        srv = sightings_http.start(Sightings(), 0, orca=reg)
        port = srv.server_address[1]
        try:
            def post(body, n=None):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.putrequest("POST", "/api/orca/register", skip_host=True)
                c.putheader("Host", f"127.0.0.1:{port}")
                c.putheader("Content-Type", "application/json")
                c.putheader("Content-Length", str(len(body) if n is None else n))
                c.endheaders()
                if body:
                    c.send(body)
                st = c.getresponse().status
                c.close()
                return st
            self.assertEqual(post(b""), 400, "no body")
            self.assertEqual(post(b"x" * 16385), 400, "over 16 KB")
            self.assertEqual(post(json.dumps({"handle": H1, "role": "commander"}).encode()), 200)
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("DELETE", "/api/orca/register/garbage", headers={"Host": f"127.0.0.1:{port}"})
            self.assertEqual(c.getresponse().status, 400)
            c.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_cli_main(self):
        reg, _, _ = registry()
        srv = sightings_http.start(Sightings(), 0, orca=reg)
        port = srv.server_address[1]
        real = orca._port
        orca._port = lambda: port
        import contextlib
        import io
        try:
            def run(*argv):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = orca.main(list(argv))
                return rc, json.loads(buf.getvalue())
            self.assertEqual(run("register", H1, "navigator", "--events", "idle,bags")[0], 0)
            rc, out = run("list")
            self.assertEqual((rc, out["sessions"][0]["events"]), (0, ["bags", "idle"]))
            self.assertEqual(run("notify", "bags", "--x 测试")[1]["to"], [H1])
            self.assertEqual(run("unregister", H1)[1]["removed"], True)
            self.assertEqual(run("unregister", "nope")[0], 1)
        finally:
            orca._port = real
            srv.shutdown()
            srv.server_close()


class Simulate(unittest.TestCase):
    """commander msg_4aadfe710fe6: the console's 发送模拟消息 and the fixed source mark of every message."""

    def setUp(self):
        self.clock = Clock()
        self.results = []
        self.sent = []

        def send(h, subject, body):
            self.sent.append((h, subject, body))
            return self.results.pop(0) if self.results else {"ok": True, "message_id": "msg_5"}
        self.r, _, self.lines = registry(send=send, clock=self.clock)
        self.r.register(H1, "commander")
        self.r.register(H2, "navigator", ["grind"])

    def test_every_auto_message_says_where_it_is_from(self):
        self.r.notify("idle", "【静止】x")
        self.assertEqual(self.r.q.get()[2], "【采集自动通知】【静止】x")

    def test_one_handle_by_name_and_unregistered_404(self):
        out = self.r.notify("idle", "x", handle=H2)        # H2 does not take idle: by name it still gets it
        self.assertEqual(out["to"], [H2])
        out = self.r.notify("idle", "x", handle=H3)
        self.assertEqual((out["ok"], out["code"]), (False, 404))
        self.assertEqual(self.r.notify("idle", "x", handle="nope")["code"], 400)
        out = self.r.simulate("idle", "x", handle=H3)
        self.assertEqual((out["ok"], out["code"]), (False, 404))

    def test_the_mark_cannot_be_removed(self):
        out = self.r.simulate("idle", "随便写", subject="模拟消息测试", handle=H1)
        self.assertEqual(out["results"][0]["ok"], True)
        self.assertEqual(out["results"][0]["message_id"], "msg_5")
        self.assertEqual(self.sent[-1], (H1, "模拟消息测试", "【采集自动通知·模拟】随便写"))
        self.clock.t += 11
        self.r.simulate("idle", "", handle=H1)
        self.assertEqual(len(self.sent), 1, "an empty text is refused")
        self.r.simulate("idle", "【采集自动通知·模拟】", handle=H1)
        self.assertTrue(self.sent[-1][2].startswith("【采集自动通知·模拟】【采集自动通知·模拟】"), "always put first")

    def test_ten_seconds_a_session(self):
        self.assertTrue(self.r.simulate("idle", "a", handle=H1)["results"][0]["ok"])
        self.clock.t += 9.9
        res = self.r.simulate("idle", "b", handle=H1)["results"][0]
        self.assertEqual(res["ok"], False)
        self.assertIn("10 秒内只发一条", res["error"])
        self.assertTrue(self.r.simulate("idle", "c", handle=H2)["results"][0]["ok"], "another session: its own 10 s")
        self.clock.t += 0.1
        self.assertTrue(self.r.simulate("idle", "d", handle=H1)["results"][0]["ok"])
        self.assertEqual([b for _, _, b in self.sent], ["【采集自动通知·模拟】a", "【采集自动通知·模拟】c", "【采集自动通知·模拟】d"])

    def test_to_every_subscriber(self):
        out = self.r.simulate("grind", "g")
        self.assertEqual([x["handle"] for x in out["results"]], sorted([H1, H2]))
        self.assertEqual(self.r.simulate("longmove", "x", handle=None)["results"][0]["handle"], H1)
        r2, _, _ = registry()
        self.assertEqual(r2.simulate("idle", "x")["code"], 404, "nobody takes it")

    def test_failure_and_backoff_shown(self):
        self.results = [{"ok": False, "error": "exit 1: unknown terminal", "kind": "error"}]
        res = self.r.simulate("idle", "a", handle=H1)["results"][0]
        self.assertEqual((res["ok"], res["error"]), (False, "exit 1: unknown terminal"))
        self.clock.t += 11
        res = self.r.simulate("idle", "b", handle=H1)["results"][0]
        self.assertFalse(res["ok"])
        self.assertIn("退避中", res["error"])
        self.assertEqual(len(self.sent), 1, "not tried while backing off")

    def test_not_the_shared_send_time(self):
        """A simulated message in a running collector leaves the idle / bags send time alone."""
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            c = b.c
            c.orca.send = lambda h, s, t: {"ok": True, "message_id": "msg_s"}
            c.orca.register(H1, "commander")
            c.idle.gate.mark(1000.0)
            self.assertTrue(c.orca.simulate("idle", "a", handle=H1)["results"][0]["ok"])
            self.assertEqual((c.idle.gate.last, c.bagwatch.gate.last), (1000.0, 1000.0))
        finally:
            b.tearDown()

    def test_http(self):
        srv = sightings_http.start(Sightings(), 0, orca=self.r)
        port = srv.server_address[1]
        try:
            def post(body):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("POST", "/api/orca/notify", body=json.dumps(body).encode(),
                          headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
                resp = c.getresponse()
                out = (resp.status, json.loads(resp.read().decode()))
                c.close()
                return out
            st, d = post({"event": "idle", "text": "t", "simulate": True, "handle": H1})
            self.assertEqual((st, d["results"][0]["ok"]), (200, True))
            self.assertEqual(post({"event": "idle", "text": "t", "simulate": True, "handle": H3})[0], 404)
            self.assertEqual(post({"event": "idle", "text": "t", "handle": H3})[0], 404)
            self.assertEqual(post({"event": "idle", "text": "t", "simulate": "yes"})[0], 400)
            self.assertEqual(post({"event": "idle", "text": "t", "simulate": 1})[0], 400, "1 is no true")
        finally:
            srv.shutdown()
            srv.server_close()


class RunnerIdle(unittest.TestCase):
    """collector/runner.py idle_tick: an alert goes to notify("idle") and the log; never breaks the round."""

    def test_idle_tick(self):
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            c = b.c
            sent = []
            c.orca.notify = lambda ev, text, subject=None, role=None: sent.append((ev, subject)) or {"ok": True,
                                                                                                "to": [H1]}
            c.idle_state = lambda: {"travel": "idle", "longmove": "idle", "grind": False}
            r = {"members": {"Owenheal": {"ok": True, "pos": [1.0, 2.0, 3.0], "zone": "Z", "alive": True}}}
            self.assertIsNone(c.idle_tick(r, now=0.0))
            self.assertIsNotNone(c.idle_tick(r, now=180.0))
            self.assertEqual(sent, [("idle", "角色静止")])
            line = [json.loads(x) for x in (b.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                    if '"idle": "alert"' in x][-1]
            self.assertEqual((line["members"][0]["name"], line["sent_to"]), ("Owenheal", [H1]))
            self.assertIsNone(c.idle_tick({"members": "broken"}, now=400.0))
        finally:
            b.tearDown()

    def test_sender_starts_without_the_http_side(self):
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            self.assertEqual(b.c.sightings_port, 0)
            b.c.start_sightings_http()
            self.assertIsNotNone(b.c.orca.thread, "review-524fae4 item 6")
        finally:
            b.tearDown()

    def test_longmove_port_from_its_config(self):
        from collector import runner
        self.assertIsInstance(runner.longmove_port(), int)


if __name__ == "__main__":
    unittest.main()
