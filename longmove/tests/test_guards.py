"""longmove.guards and the start's guard check (wow commander 2026-12-12 B): a start is refused while one of the five
guards is not running live; "allow_no_guards": true goes anyway."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from longmove import guards
from longmove.http import make_server, serve_in_thread
from longmove.tests.test_http import FakeWalker

NAMES = ["Owentank", "Owenheal"]


def project(files):
    """A temp project: collector/config.json with NAMES, data/decisions/<m>.json for each entry of files."""
    root = Path(tempfile.mkdtemp())
    (root / "collector").mkdir()
    (root / "collector" / "config.json").write_text(json.dumps({"members": {m: {"server": "s", "id": str(i)}
                                                                          for i, m in enumerate(NAMES)}}))
    (root / "data" / "decisions").mkdir(parents=True)
    for m, d in files.items():
        (root / "data" / "decisions" / f"{m}.json").write_text(d if isinstance(d, str) else json.dumps(d))
    return root


LIVE = {"pid": 11, "ts": 1000.0, "dry_run": False}


class Check(unittest.TestCase):
    def test_all_live(self):
        root = project({m: LIVE for m in NAMES})
        self.assertEqual(guards.check(root, now=1005.0, alive=lambda p: True), [])

    def test_each_problem(self):
        root = project({"Owentank": {**LIVE, "dry_run": True}, "Owenheal": "not json"})
        whys = [(p["member"], p["why"]) for p in guards.check(root, now=1005.0, alive=lambda p: True)]
        self.assertEqual(whys, [("Owentank", "dry_run"), ("Owenheal", "no_file")])
        root = project({"Owentank": LIVE, "Owenheal": {**LIVE, "pid": 12}})
        whys = [(p["member"], p["why"]) for p in guards.check(root, now=1005.0, alive=lambda p: p == 11)]
        self.assertEqual(whys, [("Owenheal", "stopped")])
        whys = [p["why"] for p in guards.check(root, now=1000.0 + guards.FRESH_S + 1, alive=lambda p: True)]
        self.assertEqual(whys, ["stale", "stale"])

    def test_dry_run_missing_is_not_live(self):
        root = project({"Owentank": {"pid": 11, "ts": 1000.0}, "Owenheal": LIVE})
        self.assertEqual([p["why"] for p in guards.check(root, now=1001.0, alive=lambda p: True)], ["dry_run"])

    def test_no_members(self):
        root = Path(tempfile.mkdtemp())
        self.assertEqual([p["why"] for p in guards.check(root)], ["no_members"])

    def test_refusal_text(self):
        self.assertIsNone(guards.refusal([]))
        r = guards.refusal([{"member": "Owenheal", "why": "dry_run", "text": "Owenheal 的守护是演练模式（不发动作）"}])
        self.assertFalse(r["ok"])
        self.assertIn("Owenheal 的守护是演练模式", r["error"])
        self.assertIn("allow_no_guards", r["error"])


class Start(unittest.TestCase):
    def setUp(self):
        self.problems = []
        self.w = FakeWalker()
        self.srv = make_server(self.w, threading.Lock(), 0, guard_check=lambda: self.problems)
        serve_in_thread(self.srv)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_refused_while_a_guard_is_dry(self):
        self.problems = [{"member": "Owenblade", "why": "dry_run", "text": "Owenblade 的守护是演练模式（不发动作）"}]
        code, body = self.post("/api/longmove/start", {"to": "node:Menethil"})
        self.assertEqual((code, body["ok"], body["guards"][0]["member"]), (400, False, "Owenblade"))
        self.assertFalse([c for c in self.w.calls if c[0] in ("start", "plan")])   # nothing planned or started

    def test_allow_no_guards(self):
        self.problems = [{"member": "Owenblade", "why": "stopped", "text": "x"}]
        code, body = self.post("/api/longmove/start", {"to": "node:Menethil", "allow_no_guards": True})
        self.assertEqual((code, body["ok"]), (200, True))
        self.assertIn(("start", "node:Menethil"), [c[:2] for c in self.w.calls])

    def test_allow_no_guards_must_be_bool(self):
        code, body = self.post("/api/longmove/start", {"to": "node:Menethil", "allow_no_guards": "yes"})
        self.assertEqual(code, 400)
        self.assertIn("allow_no_guards", body["error"])

    def test_all_live_starts_and_plan_is_not_checked(self):
        code, body = self.post("/api/longmove/start", {"to": "node:Menethil"})
        self.assertEqual((code, body["ok"]), (200, True))
        self.problems = [{"member": "Owenblade", "why": "dry_run", "text": "x"}]
        code, body = self.post("/api/longmove/plan", {"to": "node:Menethil"})   # a plan moves nobody
        self.assertEqual((code, body["ok"]), (200, True))


if __name__ == "__main__":
    unittest.main()
