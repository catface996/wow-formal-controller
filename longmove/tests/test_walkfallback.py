"""Walk fallback (wow commander 2026-12-13 msg_e419e2e5559b: 12:15 in Ironforge's Mystic Ward, node:Menethil Harbor
was planned as one walk straight through the mountain; its path_plan went partial 938 yd short and the move stopped;
node:Ironforge then node:Menethil Harbor flew): a walk whose plan cannot get there is planned again with no walk that
long, and a plan that flies takes over. Run from the project root: python -m unittest discover -s longmove/tests -t ."""
import unittest

from longmove import config
from longmove.tests.test_engine import START_OFF, World, line, walk_seg, walker

WARD = (-4604.0, -902.0, 503.0)            # Mystic Ward
IF_FP = (-4821.8, -1155.4, 502.2)          # the Ironforge flight master
MENETHIL = (-3792.3, -783.3, 9.1)          # the Menethil Harbor flight master


class City(World):
    """path_plan from the ward toward Menethil goes partial at the ward's wall; to the flight master it is complete.
    plans(req): with no max_walk_yd the one walk (route's 12:15 answer); with one under 1,245 yd walk + fly."""

    def __init__(self, fallback_plan_ok=True):
        super().__init__([walk_seg(1, WARD, MENETHIL, "Menethil Harbor, Wetlands")], start=WARD)
        self.reqs = []
        self.landing = list(MENETHIL)
        self.known = {n: {7} for n in self.m}
        self.flight_masters = lambda member: [{"id": "fm1", "name": "Gryth Thurden", "pos": list(IF_FP)}]
        end = {"key": "f:7", "kind": "flight", "name": "Menethil Harbor, Wetlands", "map": 0, "pos": list(MENETHIL)}

        def plans(req):
            self.reqs.append(dict(req))
            here = self.m[self.main]["pos"]
            if not req.get("max_walk_yd") or not fallback_plan_ok:
                return {"ok": True, "total_s": 178, "warnings": [], "to": end,
                        "segments": [walk_seg(1, here, MENETHIL, "Menethil Harbor, Wetlands")]}
            return {"ok": True, "total_s": 215, "warnings": [], "to": end,
                    "segments": [walk_seg(1, here, IF_FP, "Ironforge, Dun Morogh"),
                                 {"n": 2, "kind": "fly", "from": {"name": "Ironforge, Dun Morogh", "pos": list(IF_FP),
                                                                  "map": 0},
                                  "to": end, "yd": 3861, "seconds": 145, "info": {"node": 7}}]}
        self.plans = plans

        def path_plan(member, target):
            p = self.m[member]["pos"]
            if abs(target[0] - MENETHIL[0]) < 1 and abs(target[1] - MENETHIL[1]) < 1 and p[2] > 400:
                wall = [-4577.6, -899.2, 508.3]
                return {"status": "partial", "checkpoints": [dict(zip("xyz", p)), dict(zip("xyz", wall))],
                        "actual_end": dict(zip("xyz", wall))}
            return {"status": "complete", "checkpoints": line(p, target), "actual_end": dict(zip("xyz", target))}
        self.path_plan = path_plan


class Fallback(unittest.TestCase):
    def test_the_ward_walks_to_the_flight_master_and_flies(self):
        wd = City()
        w = walker(wd, **START_OFF, start_jump=0)
        self.assertTrue(w.start("node:Menethil Harbor")["ok"])
        wd.run(w, 300)
        self.assertEqual(w.phase, "arrived", w.why)
        fb = [e for e in wd.events if e["event"] == "walk_fallback"]
        self.assertEqual(len(fb), 1)
        self.assertTrue(fb[0]["ok"])
        self.assertEqual(fb[0]["walk_yd"], 820)
        self.assertAlmostEqual(wd.reqs[-1]["max_walk_yd"], 0.8 * 820, delta=1.0, msg="80 % of the walk")
        self.assertEqual([e["status"] for e in wd.events if e["event"] == "path"][0], "partial", "its plan logged")
        self.assertIn("fly", [s["kind"] for s in w.plan["segments"]])
        self.assertTrue([e for e in wd.events if e["event"] == "fly"])

    def test_no_flying_plan_stops_as_before_and_says_so(self):
        wd = City(fallback_plan_ok=False)
        w = walker(wd, **START_OFF, start_jump=0)
        self.assertTrue(w.start("node:Menethil Harbor")["ok"])
        wd.run(w, 120)
        self.assertEqual(w.phase, "stopped")
        self.assertIn("改走飞行重新规划也不行（新方案还是只有步行）", w.why)
        self.assertEqual(len([e for e in wd.events if e["event"] == "walk_fallback"]), 1, "once a move")

    def test_off_and_walk_only(self):
        for over, kw in (({"walk_fallback": 0}, {}), ({}, {"walk_only": True})):
            wd = City()
            w = walker(wd, **START_OFF, start_jump=0, **over)
            self.assertTrue(w.start("node:Menethil Harbor", **kw)["ok"] if not kw else
                            w.start("0:-3792.3,-783.3,9.1", **kw)["ok"])
            wd.run(w, 120)
            self.assertEqual(w.phase, "stopped", (over, kw))
            self.assertFalse([e for e in wd.events if e["event"] == "walk_fallback"], (over, kw))

    def test_the_defaults(self):
        self.assertEqual((config.DEFAULTS["walk_fallback"], config.DEFAULTS["walk_fallback_min_yd"]), (1, 150.0))


if __name__ == "__main__":
    unittest.main()
