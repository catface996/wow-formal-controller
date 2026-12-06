"""longmove.http: the API's guards (JSON only, own page only) and its pass-through to the walker."""
import json
import threading
import unittest
import urllib.error
import urllib.request

from longmove.http import make_server, serve_in_thread


class FakeWalker:
    def __init__(self):
        self.calls = []

    def state(self):
        return {"phase": "idle"}

    def make_plan(self, to):
        self.calls.append(("plan", to))
        return {"ok": True, "segments": []}

    def start(self, to):
        self.calls.append(("start", to))
        return {"ok": True}

    def stop(self):
        self.calls.append(("stop",))
        return {"ok": True, "phase": "stopped"}


class Api(unittest.TestCase):
    def setUp(self):
        self.w = FakeWalker()
        self.srv = make_server(self.w, threading.Lock(), 0)
        serve_in_thread(self.srv)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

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

    def test_state_and_page(self):
        with urllib.request.urlopen(self.base + "/api/longmove", timeout=3) as r:
            self.assertEqual(json.loads(r.read())["phase"], "idle")
        with urllib.request.urlopen(self.base + "/", timeout=3) as r:
            self.assertIn("长途移动", r.read().decode("utf-8"))
            self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])

    def test_plan_start_stop_reach_the_walker(self):
        self.assertEqual(self.post("/api/longmove/plan", {"to": "node:Menethil"})[0], 200)
        self.assertEqual(self.post("/api/longmove/start", {"to": " 0:1,2,3 "}, origin=self.base)[0], 200)
        self.assertEqual(self.post("/api/longmove/stop", {})[0], 200)
        self.assertEqual(self.w.calls, [("plan", "node:Menethil"), ("start", "0:1,2,3"), ("stop",)])

    def test_a_form_post_or_another_page_cannot_move_anyone(self):
        code, _ = self.post("/api/longmove/start", {"to": "0:1,2,3"}, ctype="text/plain")
        self.assertEqual(code, 415)
        code, _ = self.post("/api/longmove/start", {"to": "0:1,2,3"}, origin="http://evil.example")
        self.assertEqual(code, 403)
        self.assertEqual(self.w.calls, [])

    def test_a_bad_destination_is_refused(self):
        self.assertEqual(self.post("/api/longmove/start", {"to": ""})[0], 400)
        self.assertEqual(self.post("/api/longmove/start", {"to": "x" * 500})[0], 400)
        self.assertEqual(self.post("/api/longmove/start", {"to": 5})[0], 400)
        self.assertEqual(self.w.calls, [])


if __name__ == "__main__":
    unittest.main()
