"""longmove.waypoints: walks from the log -> thinned, joined routes; the walker through them (offline)."""
import tempfile
import unittest
from pathlib import Path

from longmove import waypoints as W


def log(*runs):
    out = []
    for t, pts, end in runs:
        out.append({"event": "start", "t": f"2026-12-12T{t}.00Z", "to": "1:0,0,0"})
        out += [{"event": "step", "at": list(p)} for p in pts]
        out.append({"event": "end", "why": end})
    return out


class Make(unittest.TestCase):
    def test_runs_thin_join_reverse(self):
        a = [[float(x), 0.0, 0.0] for x in range(0, 201, 10)]           # a straight walk east, 21 points
        b = [[200.0, float(y), 0.0] for y in range(0, 201, 10)]         # then north
        rs = W.runs(log(("10:00:00", a, "到达目的地"), ("10:05:00", list(reversed(b)), "到达目的地")))
        self.assertEqual([r["t"] for r in rs], ["10:00:00", "10:05:00"])
        self.assertEqual((rs[0]["map"], len(rs[0]["points"])), (1, 21))
        self.assertEqual(W.thin(a), [[0.0, 0.0, 0.0], [200.0, 0.0, 0.0]], "a straight line: its ends")
        d = Path(tempfile.mkdtemp())
        route = W.make("r", [("10:00:00", False), ("10:05:00", True)], rs, routes=d)
        self.assertEqual(route["points"][0], [0.0, 0.0, 0.0])
        self.assertEqual(route["points"][-1], [200.0, 200.0, 0.0])
        self.assertIn([200.0, 0.0, 0.0], route["points"], "the corner kept")
        self.assertEqual(W.load("r", d)["points"], route["points"])
        with self.assertRaises(ValueError):
            W.make("x", [("09:00:00", False)], rs, routes=d)

    def test_zone_check(self):
        zs = [{"map": 1, "x": 0.0, "y": 0.0, "r": 50.0, "name": "Z"}]
        self.assertEqual(W.in_zones([10.0, 0.0], zs, 1), ["Z"])
        self.assertEqual(W.in_zones([10.0, 0.0], zs, 0), [])
        self.assertEqual(W.in_zones([60.0, 0.0], zs, 1), [])


class Walk(unittest.TestCase):
    def test_point_by_point_and_a_stop_ends_it(self):
        route = {"map": 1, "points": [[0, 0, 0], [100, 0, 0], [200, 0, 0]]}
        calls, phases = [], ["arrived", "arrived", "stopped"]

        def http(method, path, body=None):
            calls.append((method, path, body))
            if path.endswith("/start"):
                return {"ok": True}
            return {"phase": phases.pop(0), "why": "前方有高等级怪"}
        ok, why = W.walk(route, http=http, sleep=lambda s: None, log=lambda m: None)
        self.assertFalse(ok)
        self.assertIn("point 3/3", why)
        self.assertEqual([c[2]["to"] for c in calls if c[1].endswith("/start")], ["1:0,0,0", "1:100,0,0", "1:200,0,0"])
        phases[:] = ["arrived"]
        calls.clear()
        ok, _ = W.walk(route, http=http, sleep=lambda s: None, log=lambda m: None, main_pos=[190, 5, 0])
        self.assertTrue(ok)
        self.assertEqual([c[2]["to"] for c in calls if c[1].endswith("/start")], ["1:200,0,0"], "from the nearest")


if __name__ == "__main__":
    unittest.main()
