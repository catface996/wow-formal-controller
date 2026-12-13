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
        self.assertFalse(orca.send_once(H1, "s", "b", exe="", popen=Bad)["ok"] if orca.orca_exe() is None else False)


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
        heal = [x for x in a["text"].splitlines() if "Owenheal" in x]
        self.assertTrue(heal == [] or "Owenheal" in heal[0])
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

    def req(self, method, path, body=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        c.request(method, path, body=data, headers={"Host": host or f"127.0.0.1:{self.port}",
                                                    "Content-Type": "application/json"})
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

    def test_the_command_line_goes_through_http(self):
        out = orca._call("POST", "/api/orca/register", {"handle": H2, "role": "lizard", "events": ["idle"]},
                         port=self.port)
        self.assertTrue(out["ok"])
        self.assertTrue(orca.notify_http("idle", "x", port=self.port)["ok"])
        self.assertEqual(orca._call("GET", "/api/orca/sessions", port=self.port)["sessions"][0]["handle"], H2)


if __name__ == "__main__":
    unittest.main()
