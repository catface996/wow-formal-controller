"""Bags nearly full (wow commander 2026-12-13 msg_23e599596ca3 / msg_32e795e65d63): collector/bagwatch.py, its HTTP
routes and the send time it shares with the standing-still watch. No real orca call.
python -m unittest discover -s collector/tests -t ."""
import http.client
import json
import tempfile
import unittest
from pathlib import Path

from collector import bagwatch, idle, orca, sightings_http
from collector.sightings import Sightings
from collector.tests.test_orca import H1, H2, NAMES, registry

POS = {n: [100.0 + i, 200.0, 30.0] for i, n in enumerate(NAMES)}


def rec(free=None, total=80, age=5.0, **per):
    """A record: every member with `free` free slots (None: no bag read), per[name] = free (or a bags dict)."""
    out = {}
    for n in NAMES:
        f = per.get(n, free)
        b = f if isinstance(f, dict) or f is None else {"free": f, "total": total, "age_s": age}
        out[n] = {"ok": True, "pos": POS[n], "zone": "Stranglethorn Vale", "bags": b}
    return {"members": out}


def watch(cfg=None, gate=None):
    d = Path(tempfile.mkdtemp())
    return bagwatch.BagWatch(cfg, override_path=d / "bags_config.json", members=NAMES, gate=gate)


def only(n, f, rest=20):
    return rec(rest, **{n: f})


class Threshold(unittest.TestCase):
    def test_equal_to_the_threshold_tells_one_above_does_not(self):
        w = watch()
        self.assertIsNone(w.feed(only("Owenheal", 5), 0.0))
        a = w.feed(only("Owenheal", 4), 100.0)
        self.assertEqual([(x["name"], x["level"], x["free"]) for x in a["members"]], [("Owenheal", "low", 4)])
        self.assertIn("【包裹快满】Owenheal：剩 4/80 格（≤ 4 格算快满），在 Stranglethorn Vale (102,200,30)", a["text"])
        self.assertTrue(a["text"].endswith(bagwatch.HINT))
        self.assertIsNone(w.feed(only("Owenheal", 3), 200.0), "still low: once only")

    def test_per_member_threshold(self):
        w = watch({"low_free": 4, "members": {"Owenfrost": {"low_free": 10}}})
        a = w.feed(rec(9), 0.0)
        self.assertEqual([x["name"] for x in a["members"]], ["Owenfrost"])
        self.assertEqual(a["members"][0]["low_free"], 10)

    def test_hysteresis_reset_at_threshold_plus_two(self):
        w = watch()
        self.assertIsNotNone(w.feed(only("Owenheal", 4), 0.0))
        self.assertIsNone(w.feed(only("Owenheal", 5), 100.0), "threshold + 1: no reset")
        self.assertIsNone(w.feed(only("Owenheal", 4), 200.0), "so no second report")
        self.assertIsNone(w.feed(only("Owenheal", 6), 300.0), "threshold + 2: reset (nothing to tell)")
        self.assertEqual(w.level["Owenheal"], "ok")
        a = w.feed(only("Owenheal", 4), 400.0)
        self.assertEqual(a["members"][0]["level"], "low", "low again after the reset: told again")

    def test_low_then_full_told_once_more(self):
        w = watch()
        self.assertEqual(w.feed(only("Owenheal", 2), 0.0)["members"][0]["level"], "low")
        a = w.feed(only("Owenheal", 0), 100.0)
        self.assertEqual((a["members"][0]["level"], a["members"][0]["free"]), ("full", 0))
        self.assertIn("【包裹已满】Owenheal：剩 0/80 格", a["text"])
        self.assertIsNone(w.feed(only("Owenheal", 0), 200.0), "full stays full: once")
        self.assertIsNone(w.feed(only("Owenheal", 2), 300.0), "back to 2 (low): no report, no reset")
        self.assertIsNone(w.feed(only("Owenheal", 0), 400.0), "and full again is not new")
        self.assertIsNone(w.feed(only("Owenheal", 6), 500.0))
        self.assertEqual(w.feed(only("Owenheal", 0), 600.0)["members"][0]["level"], "full", "straight to full")

    def test_not_read_not_judged(self):
        w = watch()
        self.assertIsNone(w.feed(rec(None), 0.0), "never read")
        self.assertIsNone(w.feed(rec(2, age=361.0), 10.0, bags_s=120), "older than 3 x bags_s")
        self.assertIsNone(w.feed(rec({"free": None, "total": None}), 20.0), "no slot counts")
        self.assertEqual(w.level, {})
        self.assertIsNotNone(w.feed(rec(2, age=359.0), 100.0, bags_s=120), "a fresh enough read: judged")
        # a member low and then unread: its state stays (no reset, no report)
        self.assertIsNone(w.feed(rec(None), 200.0))
        self.assertEqual(w.level["Owenheal"], "low")
        self.assertIsNone(w.feed(rec(2), 300.0))

    def test_disabled(self):
        w = watch({"enabled": False})
        self.assertIsNone(w.feed(rec(0), 0.0))


class Merge(unittest.TestCase):
    def test_several_in_one_message(self):
        w = watch()
        a = w.feed(rec(20, Owenheal=3, Owenfrost=0), 0.0)
        self.assertEqual([(x["name"], x["level"]) for x in a["members"]], [("Owenfrost", "full"), ("Owenheal", "low")])
        self.assertEqual(a["text"].count("\n"), 2, "two lines and the hint")

    def test_rate_limit_waits_and_merges_never_drops(self):
        w = watch()
        self.assertIsNotNone(w.feed(only("Owenheal", 3), 0.0, gap=60))
        self.assertIsNone(w.feed(rec(20, Owenheal=3, Owenfrost=2), 30.0, gap=60), "inside the gap: held")
        self.assertIsNone(w.feed(rec(20, Owenheal=3, Owenfrost=2, Owenblade=1), 50.0, gap=60))
        a = w.feed(rec(20, Owenheal=3, Owenfrost=2, Owenblade=1), 60.0, gap=60)
        self.assertEqual([x["name"] for x in a["members"]], ["Owenblade", "Owenfrost"], "both held ones, merged")

    def test_one_recovered_while_held_is_not_sent(self):
        w = watch()
        w.feed(only("Owenheal", 3), 0.0, gap=60)
        w.feed(only("Owenfrost", 2), 10.0, gap=60)
        self.assertIsNone(w.feed(only("Owenfrost", 20), 20.0, gap=60))
        self.assertIsNone(w.feed(rec(20), 70.0, gap=60), "nothing left to tell")

    def test_shared_gap_with_the_idle_watch(self):
        gate = idle.Gate()
        d = Path(tempfile.mkdtemp())
        iw = idle.IdleWatch({"after_s": 30}, override_path=d / "idle_config.json", members=NAMES, gate=gate)
        bw = watch(gate=gate)
        r0 = rec(20)
        for t in range(0, 31, 5):
            a = iw.feed(r0, float(t))
        self.assertIsNotNone(a, "idle told at 30 s")
        self.assertIsNone(bw.feed(only("Owenheal", 3), 31.0, gap=60), "bags waits for the shared gap")
        self.assertIsNone(bw.feed(only("Owenheal", 3), 89.0, gap=60))
        b = bw.feed(only("Owenheal", 3), 90.0, gap=60)
        self.assertEqual([x["name"] for x in b["members"]], ["Owenheal"])
        self.assertEqual(gate.last, 90.0)


class Config(unittest.TestCase):
    def test_read_change_ranges_and_kept(self):
        d = Path(tempfile.mkdtemp())
        p = d / "bags_config.json"
        w = bagwatch.BagWatch({"low_free": 6}, override_path=p, members=NAMES)
        self.assertEqual(w.config()["low_free"], 6, "config.local.json")
        for bad in ({"low_free": 31}, {"low_free": -1}, {"low_free": 2.5}, {"low_free": True}, {"enabled": 1},
                    {"members": {"Nobody": {"low_free": 3}}}, {"members": {"Owenheal": {"after_s": 3}}},
                    {"members": {"Owenheal": {"low_free": 40}}}, {"x": 1}, [1]):
            self.assertFalse(w.set_config(bad)["ok"], bad)
        self.assertTrue(w.set_config({"low_free": 0})["ok"])
        self.assertTrue(w.set_config({"low_free": 30, "members": {"Owenheal": {"low_free": 8}}})["ok"])
        w2 = bagwatch.BagWatch({"low_free": 6}, override_path=p, members=NAMES)
        self.assertEqual((w2.config()["low_free"], w2.config()["members"]), (30, {"Owenheal": {"low_free": 8}}),
                         "kept in bags_config.json, over config.local.json")

    def test_bad_local_config_uses_defaults(self):
        lines = []
        d = Path(tempfile.mkdtemp())
        w = bagwatch.BagWatch({"low_free": 99}, override_path=d / "b.json", members=NAMES, log=lines.append)
        self.assertEqual(w.config()["low_free"], 4)
        self.assertIn("bags_watch_error", lines[0])


class Wiring(unittest.TestCase):
    def test_bags_event_and_all(self):
        r, sent, _ = registry()
        r.register(H1, "commander")
        r.register(H2, "navigator", ["bags"])
        self.assertEqual(r.targets("bags"), sorted([H1, H2]))
        self.assertTrue(r.notify("bags", "x")["ok"])
        self.assertIn("bags", orca.EVENTS)

    def test_routes(self):
        reg, _, _ = registry()
        d = Path(tempfile.mkdtemp())
        bw = bagwatch.BagWatch(None, override_path=d / "bags_config.json", members=NAMES)
        srv = sightings_http.start(Sightings(), 0, orca=reg, bagwatch=bw)
        port = srv.server_address[1]
        try:
            def req(method, path, body=None):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request(method, path, body=None if body is None else json.dumps(body).encode(),
                          headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
                r = c.getresponse()
                out = (r.status, json.loads(r.read().decode() or "{}"))
                c.close()
                return out
            self.assertEqual(req("GET", "/api/bags/config"), (200, {"ok": True, "config": bagwatch.DEFAULTS}))
            st, d2 = req("POST", "/api/bags/config", {"low_free": 6})
            self.assertEqual((st, d2["config"]["low_free"]), (200, 6))
            self.assertEqual(req("POST", "/api/bags/config", {"low_free": 31})[0], 400)
            self.assertEqual(req("GET", "/api/bags/config")[1]["config"]["low_free"], 6)
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)   # cross-site (review-batch2 item 10)
            c.request("POST", "/api/bags/config", body=b'{"enabled": false}',
                      headers={"Host": f"127.0.0.1:{port}", "Content-Type": "text/plain", "Origin": "https://evil.example"})
            self.assertEqual(c.getresponse().status, 403)
            c.close()
            self.assertTrue(bw.config()["enabled"])
        finally:
            srv.shutdown()
            srv.server_close()


class ReviewFixes(unittest.TestCase):
    """review-bagwatch items 1-3, 7; commander msg_894bf3392719 (wait for all five at the start)."""

    def test_threshold_zero_only_full(self):
        w = watch({"low_free": 0})
        self.assertIsNone(w.feed(only("Owenheal", 1), 0.0))
        self.assertEqual(w.feed(only("Owenheal", 0), 100.0)["members"][0]["level"], "full")
        self.assertIsNone(w.feed(only("Owenheal", 1), 200.0), "1 = 0 + 1: no reset")
        self.assertIsNone(w.feed(only("Owenheal", 2), 300.0), "2 = 0 + 2: reset")
        self.assertEqual(w.level["Owenheal"], "ok")

    def test_held_low_then_full_is_one_full_line(self):
        w = watch()
        w.feed(only("Owenfrost", 3), 0.0, gap=60)            # sent: the gap starts
        self.assertIsNone(w.feed(only("Owenheal", 3), 10.0, gap=60))
        self.assertIsNone(w.feed(only("Owenheal", 0), 20.0, gap=60))
        a = w.feed(only("Owenheal", 0), 60.0, gap=60)
        self.assertEqual([(x["name"], x["level"], x["free"]) for x in a["members"]], [("Owenheal", "full", 0)])

    def test_held_full_then_freed_says_what_is_true(self):
        w = watch()
        w.feed(only("Owenfrost", 3), 0.0, gap=60)
        w.feed(only("Owenheal", 0), 10.0, gap=60)
        w.feed(only("Owenheal", 2), 30.0, gap=60)             # sold some: 2 free (still <= 4)
        a = w.feed(only("Owenheal", 2), 60.0, gap=60)
        self.assertEqual([(x["level"], x["free"]) for x in a["members"]], [("low", 2)])
        self.assertIn("【包裹快满】Owenheal：剩 2/80 格", a["text"])
        self.assertNotIn("已满", a["text"])
        w2 = watch()
        w2.feed(only("Owenfrost", 3), 0.0, gap=60)
        w2.feed(only("Owenheal", 0), 10.0, gap=60)
        w2.feed(only("Owenheal", 5), 30.0, gap=60)            # threshold + 1: no reset, but nothing true to say
        self.assertIsNone(w2.feed(only("Owenheal", 5), 60.0, gap=60))
        self.assertEqual(w2.level["Owenheal"], "ok", "never told: back to what was told (review-batch2 item 1)")
        self.assertEqual(w2.feed(only("Owenheal", 4), 120.0, gap=60)["members"][0]["level"], "low", "so low is told")

    def test_told_low_held_full_back_to_low_then_full_is_told(self):
        """review-batch2 item 1: t0 low told; t10 full held; t30 back to 3 (low, as told): nothing; t130 full: told."""
        w = watch()
        self.assertEqual(w.feed(only("Owenheal", 3), 0.0, gap=60)["members"][0]["level"], "low")
        self.assertIsNone(w.feed(only("Owenheal", 0), 10.0, gap=60))
        self.assertIsNone(w.feed(only("Owenheal", 3), 30.0, gap=60))
        self.assertIsNone(w.feed(only("Owenheal", 3), 60.0, gap=60), "no second 快满")
        self.assertEqual(w.level["Owenheal"], "low")
        a = w.feed(only("Owenheal", 0), 130.0, gap=60)
        self.assertEqual([(x["name"], x["level"]) for x in a["members"]], [("Owenheal", "full")])

    def test_disable_then_enable_tells_again(self):
        w = watch()
        self.assertIsNotNone(w.feed(only("Owenheal", 3), 0.0))
        w.set_config({"enabled": False})
        self.assertIsNone(w.feed(only("Owenheal", 3), 100.0))
        w.set_config({"enabled": True})
        self.assertIsNotNone(w.feed(only("Owenheal", 3), 200.0), "a fresh start")

    def test_per_member_threshold_changed_while_low(self):
        w = watch()
        self.assertIsNotNone(w.feed(only("Owenheal", 4), 0.0))
        w.set_config({"members": {"Owenheal": {"low_free": 1}}})
        self.assertIsNone(w.feed(only("Owenheal", 4), 100.0), "4 >= 1 + 2: back to ok, nothing said")
        self.assertEqual(w.level["Owenheal"], "ok")
        self.assertEqual(w.feed(only("Owenheal", 1), 200.0)["members"][0]["low_free"], 1)

    def test_start_waits_for_all_five_or_two_periods(self):
        w = watch()
        one = rec(None, Owenfrost=2)
        self.assertIsNone(w.feed(one, 0.0, bags_s=120), "only one read so far")
        self.assertIsNone(w.feed(rec(None, Owenfrost=2, Owenheal=3), 1.0, bags_s=120))
        a = w.feed(rec(20, Owenfrost=2, Owenheal=3), 4.0, bags_s=120)
        self.assertEqual([x["name"] for x in a["members"]], ["Owenfrost", "Owenheal"], "one message for both")
        w = watch()
        self.assertIsNone(w.feed(one, 0.0, bags_s=120))
        self.assertIsNone(w.feed(one, 239.0, bags_s=120))
        self.assertIsNotNone(w.feed(one, 240.0, bags_s=120), "2 x bags_s: whoever it has")

    def test_a_failed_save_changes_nothing(self):
        d = Path(tempfile.mkdtemp())
        blocker = d / "file"
        blocker.write_text("x")
        w = bagwatch.BagWatch(None, override_path=blocker / "bags_config.json", members=NAMES)
        self.assertFalse(w.set_config({"low_free": 9})["ok"])
        self.assertEqual(w.config()["low_free"], 4)
        iw = idle.IdleWatch(None, override_path=blocker / "idle_config.json", members=NAMES)
        self.assertFalse(iw.set_config({"after_s": 300})["ok"])
        self.assertEqual(iw.config()["after_s"], 180.0)

    def test_concurrent_posts_both_kept(self):
        import threading
        w = watch()
        ts = [threading.Thread(target=w.set_config, args=({"members": {n: {"low_free": 7}}},)) for n in NAMES]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        w2 = bagwatch.BagWatch(None, override_path=w.override_path, members=NAMES)
        self.assertEqual(sorted(w2.config()["members"]), sorted(NAMES))


class Runner(unittest.TestCase):
    """collector/runner.py: bags_tick after idle_tick, the shared gate, the log line, the Orca send."""

    def test_bags_tick(self):
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            c = b.c
            self.assertIs(c.bagwatch.gate, c.idle.gate)
            sent = []
            c.orca.notify = lambda ev, text, subject=None, role=None: sent.append((ev, subject, text)) or {"ok": True,
                                                                                                      "to": [H1]}
            r = {"members": {"Owenheal": {"ok": True, "pos": [1.0, 2.0, 3.0], "zone": "Z",
                                          "bags": {"free": 0, "total": 80, "age_s": 1.0}}}}
            self.assertIsNotNone(c.bags_tick(r, now=1000.0))
            self.assertEqual((sent[0][0], sent[0][1]), ("bags", "包裹已满"))
            line = [json.loads(x) for x in (b.tmp / "logs" / "collector.jsonl").read_text(encoding="utf-8").splitlines()
                    if "bags_watch" in x][-1]
            self.assertEqual((line["bags_watch"], line["members"][0]["level"], line["sent_to"]), ("alert", "full", [H1]))
            self.assertIsNone(c.bags_tick({"members": "broken"}, now=2000.0), "a bad record never breaks the loop")
        finally:
            b.tearDown()

    def test_idle_and_bags_in_one_round_and_nobody_subscribed(self):
        """Idle first, bags waits the shared gap; an alert that reached no session does not hold the gate."""
        from collector.tests import test_runner
        b = test_runner.Base("setUp")
        b.setUp()
        try:
            c = b.c
            sent = []
            answer = {"to": [H1]}
            c.orca.notify = lambda ev, text, subject=None, role=None: sent.append(ev) or dict(ok=True, **answer)
            c.idle_state = lambda: {}
            def r(free):
                return {"members": {n: {"ok": True, "pos": [1.0, 2.0, 3.0], "zone": "Z", "alive": True,
                                        "bags": {"free": free, "total": 80, "age_s": 1.0}} for n in c.members}}
            c.idle_tick(r(3), now=0.0)
            c.bags_tick(r(3), now=0.0)
            self.assertEqual(sent, ["bags"], "bags at once: idle not due yet")
            c.idle_tick(r(3), now=180.0)
            self.assertEqual(sent, ["bags", "idle"])
            sent.clear()
            c2 = c.bagwatch
            c2.level, c2.told = {}, {}
            c.idle_tick(r(3), now=200.0)
            c.bags_tick(r(3), now=200.0)
            self.assertEqual(sent, [], "inside the shared gap")
            c.bags_tick(r(3), now=240.0)
            self.assertEqual(sent, ["bags"], "the gap from the idle message at 180")
            answer["to"] = []
            sent.clear()
            c2.level, c2.told = {}, {}
            c.bags_tick(r(3), now=400.0)
            self.assertEqual(sent, ["bags"])
            self.assertEqual(c.idle.gate.last, 240.0, "reached nobody: the gate is released")
        finally:
            b.tearDown()


if __name__ == "__main__":
    unittest.main()
