"""lootplus/http.py through the long move's server (longmove/http.py forwards /api/loot*): 127.0.0.1, the Host and
Origin checks, JSON only, no game call from a handler, run with wait_s answered at the run's end with its summary,
hold / release (design 3.1, 3.4, 7.3, 7.5). python -m unittest discover -s lootplus/tests -t ."""
import http.client
import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from longmove.http import make_server, serve_in_thread
from longmove.tests.test_http import FakeWalker
from lootplus.tests.world import make, step


class Api(unittest.TestCase):
    def setUp(self, looter=True):
        self.w, self.live, self.lp = make()
        step(self.w, self.lp, 6)
        self.lock = threading.Lock()
        self.srv = make_server(FakeWalker(), self.lock, 0, looter=self.lp if looter else None)
        serve_in_thread(self.srv)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def post(self, path, body, ctype="application/json", origin=None, timeout=5):
        h = {"Content-Type": ctype}
        if origin:
            h["Origin"] = origin
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=3) as r:
            return r.status, json.loads(r.read())

    def test_state(self):
        code, st = self.get("/api/loot")
        self.assertEqual((code, st["status"], st["mode"], st["levels"]["gear"]["level"]), (200, "idle", "live",
                                                                                          "dryrun"))
        self.assertEqual((st["need_vendor"], "clear" in st["levels"], "dry_counted" in st), (None, False, False))

    def test_state_is_read_under_the_lock(self):
        """review-lootplus-code-20261209 item 10: GET /api/loot waits for the service's lock (a tick holds it)."""
        out = {}
        with self.lock:
            t = threading.Thread(target=lambda: out.setdefault("r", self.get("/api/loot")), daemon=True)
            t.start()
            t.join(0.5)
            self.assertTrue(t.is_alive(), "answered while a tick held the lock")
        t.join(3.0)
        self.assertEqual(out["r"][0], 200)

    def test_checks_as_every_request_here(self):
        self.assertEqual(self.post("/api/loot/run", {}, ctype="text/plain")[0], 415)
        self.assertEqual(self.post("/api/loot/run", {}, origin="http://evil.example")[0], 403)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        c.putrequest("GET", "/api/loot", skip_host=True)
        c.putheader("Host", "evil.example")
        c.endheaders()
        self.assertEqual(c.getresponse().status, 403)
        for body in ({"wait_s": 121}, {"wait_s": "5"}, {"why": ""}, {"by": 3}):
            self.assertEqual(self.post("/api/loot/run", body)[0], 400, body)
        self.assertEqual(self.post("/api/loot/hold", {"s": 10})[0], 400, "a hold names who holds")
        self.assertEqual(self.post("/api/loot/hold", {"by": "x", "s": 901})[0], 400)
        self.assertEqual(self.live.calls, [], "a handler never calls the game")

    def test_run_refused_and_accepted_and_hold(self):
        self.w.corpse("c1", (8, 0, 0))
        code, r = self.post("/api/loot/hold", {"by": "舵手", "s": 60, "why": "自己捡"})
        self.assertEqual((code, r["hold"]["by"]), (200, "舵手"))
        code, r = self.post("/api/loot/run", {"by": "大副"})
        self.assertEqual((code, r["accepted"], r["why"]), (200, False, "held"))
        self.assertEqual(self.post("/api/loot/release", {"by": "舵手"})[1]["released"], True)
        code, r = self.post("/api/loot/run", {"by": "大副", "why": "打完了"})
        self.assertEqual((r["accepted"], r["run"]), (True, 1))
        self.assertEqual(self.live.calls, [], "the calls come from the ticks only")
        self.assertEqual(self.get("/api/loot")[1]["status"], "running")

    def test_run_wait_s_answers_with_the_summary(self):
        self.w.corpse("c1", (8, 0, 0), loot={"Owenlight": {"gold": 37, "items": [{"id": 730, "name": "Murloc Eye"}],
                                                           "remaining": []}})
        stop = threading.Event()

        def ticks():
            while not stop.is_set():
                with self.lock:
                    self.w.advance()
                    self.lp.tick()
                time.sleep(0.02)
        t = threading.Thread(target=ticks, daemon=True)
        t.start()
        try:
            code, r = self.post("/api/loot/run", {"by": "舵手", "wait_s": 10}, timeout=15)
        finally:
            stop.set()
            t.join(2)
        self.assertEqual((code, r["accepted"], r["done"]["how"]), (200, True, "done"))
        self.assertIn("Owenlight 拾 Bluegill Forager (L20)：37 铜、Murloc Eye", r["summary"])


class NoLooter(unittest.TestCase):
    def test_503(self):
        lock = threading.Lock()
        srv = make_server(FakeWalker(), lock, 0)
        serve_in_thread(srv)
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                urllib.request.urlopen(base + "/api/loot", timeout=3)
                self.fail("no 503")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 503)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
