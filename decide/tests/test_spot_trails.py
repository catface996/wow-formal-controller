"""For a retreat walk a teammate's trail point is a walk destination only when that trail connects to the walker
(decide/trees/realspots.py joined; Supervisor msg_3430340156c4 C; approach / step-in walks are not filtered,
review-spot-trail-cd-20261211 item 1), and the path_plan fallback behind the switch spot_path_check (realspots
path_check, decide/execute.py Executor.path_plan).

The incident (2026-12-11 07:04-07:06 UTC, Gnomeregan): Owenfrost on a ramp at (-718.6, 537.3, -286.1) cast Frost Nova;
its walk-off picked (-678.0, 542.0, -286.3) of Owenlight's trail on the lower path north of the ramp (walk_yd 40.9,
dz 0.2: the other-level filter let it through). The two paths join only at the east end; the walk got "stuck" 28.5 yd
short, next to two mobs, and it died. Run from the project root:
    python -m unittest discover -s decide/tests -t ."""
import json
import math
import time
import unittest
from pathlib import Path
from unittest import mock

from collector import mcp
from decide import context
from decide.execute import Executor
from decide.tests.party import Party
from decide.tests.party import mob as party_mob
from decide.tests.test_healer import Sim as HealerSim
from decide.tests.test_healer import mob as healer_mob
from decide.tests.test_mage import NOVA, Sim, act, mob
from decide.trees import realspots as RS

RAMP = [(-663, 529, -277), (-662, 523, -272), (-675, 527, -272), (-688, 530, -275), (-701, 533, -280.5),
        (-715, 536, -284)]                         # the way the party walked up / along the ramp, east to west
LOWER = [(-659, 526, -272), (-666, 531, -280), (-678, 542, -286.3), (-688, 546, -290.6), (-700, 551, -294),
         (-714, 554, -299)]                        # Owenlight's trail: from the east end down the lower path
FROST = (-718.6, 537.3, -286.1)
LOWER_PICK = [-678.0, 542.0, -286.3]
# Owenheal, the walk-off's anchor, on the ramp (review-spot-trail-cd-20261211 item 2): the live pick line of
# 07:05:14.92 (logs/decide_Owenfrost.jsonl) has the anchor 14.6 yd from the mage (yd_now) and 28.8 yd from the pick
# (yd_from_spot); the point of the ramp line (RAMP) that fits both is (-705.2, 533.9, -281.6) (0.07 yd off in sum; the
# best point of the lower path is 13.6 yd off), and at 07:05:19.77 the mage, stuck at (-705.1, 534.7, -281.4), had
# Owenheal 1.4 yd away
HEAL = (-705.2, 533.9, -281.6)


def ctx(here, own=(), trails=None, settings=None, book=None, mymap=0, jump=60.0, maps=None, now=1000.0):
    """A Context for Owenfrost at `here` with its own trail `own` (oldest first) and the teammates' `trails`
    {name: [pos, ...] oldest first}; maps {name: [map per point]} (default: mymap)."""
    trails = trails or {}
    names = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
    ind = {n: {"state": "alive", "id": str(2135 + k), "pos": [0.0, 0.0, 0.0], "map": mymap, "hp_pct": 100}
           for k, n in enumerate(names)}
    ind["Owenfrost"]["pos"] = [float(v) for v in here]
    for n, pts in trails.items():
        if pts:
            ind[n]["pos"] = [float(v) for v in pts[-1]]

    def q(pts, name=None):
        ms = (maps or {}).get(name) or [mymap] * len(pts)
        return [{"t": 900.0 + i, "pos": [float(v) for v in p], "map": ms[i]} for i, p in enumerate(pts)]

    info = {"self": "Owenfrost", "ts": now,
            "indicators": {"members": ind, "party": {}},
            "collected": {"members": {n: {"ok": True} for n in names}, "mobs": []},
            "trail": {"points": q(own)}, "party_trails": {n: q(p, n) for n, p in trails.items()},
            "trail_settings": {"same_yd": 2.0, "max_points": 100, "jump_yd": jump, "climb_yd": 5.0, "return_yd": 0.0}}
    return context.Context(info, now=now, settings=settings or {}, book=book)


def point(c, member, pos):
    """The gathered point of `member`'s trail at pos."""
    (p,) = [p for p in RS.gather(c, RS.ANY) if p["member"] == member and p["source"] != "member"
            and [round(v, 3) for v in p["pos"]] == [float(v) for v in pos]]
    return p


class Incident(unittest.TestCase):
    """The ramp + lower path of 2026-12-11 07:04, end to end: Frost Nova, then the walk-off of the next round."""

    def sim(self, settings=None, plan=None):
        s = Sim()
        if settings is not None:
            s.settings = {"Owenfrost": settings}
        if plan is not None:
            s.game.plan = plan
        s.walked("Owenfrost", RAMP)                    # its own trail: along the ramp, east to west
        s.walked("Owenlight", LOWER)                   # Owenlight walked down the lower path and stayed there
        s.set("Owenlight", pos=LOWER[-1])
        s.set("Owenheal", pos=HEAL)                    # the anchor, on the ramp (see HEAL)
        s.set("Owenblade", pos=(-712, 553, -298.5))
        s.fight([mob("A", (-701, 532, -280.3), "Owentank"), mob("X", (-716.8, 538.6, -285.4), "Owenfrost"),
                 mob("Y", (-719.8, 535.6, -286.6), "Owenfrost")], me=FROST)
        s.set("Owentank", pos=(-700, 533, -280))
        self.assertEqual(act(s.round()).get("spell"), NOVA)
        return s

    @staticmethod
    def spot(s, event):
        p = s.guard.log_path
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        return [r for r in rows if r["spot"] == event and r.get("rule") == "C3_walk_off"]

    def test_the_anchor_is_where_the_log_puts_it(self):
        """HEAL against the live pick line: 14.6 yd from the mage, 28.8 yd from the pick; 1.4 yd from where it got
        stuck. The log and HEAL are rounded to 0.1 yd."""
        self.assertAlmostEqual(math.dist(HEAL, FROST), 14.6, delta=0.1)
        self.assertAlmostEqual(math.dist(HEAL, LOWER_PICK), 28.8, delta=0.1)
        self.assertLessEqual(math.dist(HEAL, (-705.1, 534.7, -281.4)), 1.4)

    def test_the_old_code_walked_off_to_the_lower_path(self):
        """Without the connectivity filter (realspots.joined as before: every point passes) the scene picks what the
        live log shows: (-678.0, 542.0, -286.3) of Owenlight's trail, 40.9 yd, 2 candidates ok."""
        with mock.patch.object(RS, "joined", lambda c, p: None):
            s = self.sim()
            d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", LOWER_PICK))
        (pick,) = self.spot(s, "pick")
        self.assertEqual((pick["walk_yd"], pick["source"], pick["candidates"]["ok"]), (40.9, "trail", 2))
        self.assertEqual(pick["candidates"]["picked"]["member"], "Owenlight")

    def test_the_walk_off_no_longer_goes_to_the_lower_path(self):
        """Now: the lower path joins the ramp only at the east end; the walk round there is ~90 yd for 40.9 yd in a
        straight line (limit 61.3): a detour, dropped. No other point qualifies: it stays (none, "stay")."""
        s = self.sim()
        d = s.round()
        self.assertNotEqual(act(d).get("pos"), LOWER_PICK)
        self.assertEqual(self.spot(s, "pick"), [])
        (none,) = self.spot(s, "none")
        self.assertEqual(none["fallback"], "stay")
        cands = none["candidates"]
        self.assertEqual((cands["ok"], cands["dropped"].get("detour")), (0, 2), cands)
        self.assertNotIn("path_check", cands, "the switch is off")
        self.assertFalse([c for c in s.game.calls if c[0] == "path_plan"])

    def test_switch_off_is_the_filter_alone(self):
        """spot_path_check missing, false, or anything but true ("true", 1): the same rounds, no path_plan call."""
        runs = []
        for settings in (None, {"spot_path_check": False}, {"spot_path_check": "true"}, {"spot_path_check": 1}):
            s = self.sim(settings, plan=lambda a: {"reachable": True, "status": "complete", "total_yd": 41.0})
            runs.append([(d["action"], d["by"]) for d in (s.round(), s.round())])
            self.assertFalse([c for c in s.game.calls if c[0] == "path_plan"], settings)
            self.assertNotIn("path_check", self.spot(s, "none")[0]["candidates"])
        self.assertEqual(runs[1:], runs[:1] * 3)

    def test_switch_on_asks_path_plan_and_a_long_route_stays_dropped(self):
        asked = []

        def plan(args):
            asked.append(args)
            return {"reachable": True, "status": "complete", "total_yd": 88.4, "legs": 1}
        s = self.sim({"spot_path_check": True}, plan=plan)
        d = s.round()
        self.assertNotEqual(act(d).get("pos"), LOWER_PICK)
        self.assertEqual(asked, [{"x": -678.0, "y": 542.0, "z": -286.3}], "the cheaper of the two, once")
        (none,) = self.spot(s, "none")
        pc = none["candidates"]["path_check"]
        self.assertEqual((pc["asked"], pc["ok"], pc["total_yd"], pc["limit_yd"], pc["status"]),
                         (True, False, 88.4, 61.3, "complete"))

    def test_switch_on_takes_a_short_complete_route(self):
        """A route the walked lines do not know (path_plan says 45 yd, complete): the point is taken back."""
        s = self.sim({"spot_path_check": True},
                     plan=lambda a: {"reachable": True, "status": "complete", "total_yd": 45.0})
        d = s.round()
        self.assertEqual((act(d).get("do"), act(d).get("pos")), ("move", LOWER_PICK))
        (pick,) = self.spot(s, "pick")
        c = pick["candidates"]
        self.assertEqual((c["ok"], c["dropped"].get("detour"), c["path_check"]["ok"]), (1, 1, True))
        self.assertEqual(c["path_check"]["total_yd"], 45.0)
        self.assertNotIn("way_yd", c["picked"], "not the trails' ~90 yd next to path_plan's 45 (review item 7)")

    def test_switch_on_a_partial_route_is_no_walk(self):
        s = self.sim({"spot_path_check": True},
                     plan=lambda a: {"reachable": False, "status": "partial", "total_yd": 30.0,
                                     "actual_end": {"x": -705.1, "y": 534.7, "z": -281.4}})
        d = s.round()
        self.assertNotEqual(act(d).get("pos"), LOWER_PICK)
        self.assertEqual(self.spot(s, "none")[0]["candidates"]["path_check"]["ok"], False)

    def test_switched_off_mid_way_neither_asks_nor_uses_the_answer_it_kept(self):
        s = self.sim({"spot_path_check": True},
                     plan=lambda a: {"reachable": True, "status": "complete", "total_yd": 45.0})
        self.assertEqual(act(s.round()).get("pos"), LOWER_PICK)
        n = len([c for c in s.game.calls if c[0] == "path_plan"])
        s.settings = {"Owenfrost": {"spot_path_check": False}}
        s.guard.memory["walk_off"] = s.now[0]           # another Frost Nova landed
        s.guard.memory.pop("walk_off_go", None)
        s.guard.memory.pop("move", None)
        d = s.round()
        self.assertNotEqual(act(d).get("pos"), LOWER_PICK, "the kept answer is not used once the switch is off")
        self.assertEqual(len([c for c in s.game.calls if c[0] == "path_plan"]), n)


class HealerSafeSpot(unittest.TestCase):
    """The healer's C3 safe spot gets the filter too; the drop shows in its positioning log."""

    def lines(self, s, event):
        p = s.guard.log_path
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        return [r for r in rows if r["spot"] == event and r.get("rule") == "C3_safe_spot"]

    def test_a_point_of_a_trail_that_does_not_join_is_logged_not_joined(self):
        s = HealerSim()
        s.mobs = [healer_mob("X", (1, 0, 0), attacking="Owenheal")]
        s.set("Owentank", combat=True, pos=(20, 0, 0))   # the tank's trail: only where it stands, 20 yd off
        s.set("Owenheal", attackers=["X"])
        d = s.round()
        self.assertNotEqual(act(d).get("pos"), [20.0, 0.0, 0.0])
        (none,) = self.lines(s, "none")
        self.assertEqual(none["candidates"]["dropped"].get("not_joined"), 1, none["candidates"])

    def test_joined_it_walks_there(self):
        s = HealerSim()
        s.mobs = [healer_mob("X", (1, 0, 0), attacking="Owenheal")]
        s.set("Owentank", combat=True, pos=(20, 0, 0))
        s.set("Owenheal", attackers=["X"])
        s.walked("Owentank", [(0, 3, 0)])
        self.assertEqual(act(s.round()).get("pos"), [20.0, 0.0, 0.0])
        (pick,) = self.lines(s, "pick")
        self.assertEqual((pick["source"], pick["candidates"]["picked"]["member"]), ("trail", "Owentank"))
        way = pick["candidates"]["picked"]["way_yd"]
        self.assertTrue(math.hypot(20, 3) <= way <= 3 + math.hypot(20, 3), way)   # the gap there + the tank's walk

    def test_switch_on_path_plan_takes_it_back(self):
        """The safe spot is a retreat walk: with spot_path_check on, the not-joined point is asked and taken."""
        s = HealerSim()
        s.settings = {"Owenheal": {"spot_path_check": True}}
        s.game.plan = lambda a: {"reachable": True, "status": "complete", "total_yd": 21.0}
        s.mobs = [healer_mob("X", (1, 0, 0), attacking="Owenheal")]
        s.set("Owentank", combat=True, pos=(20, 0, 0))
        s.set("Owenheal", attackers=["X"])
        self.assertEqual(act(s.round()).get("pos"), [20.0, 0.0, 0.0])
        (pick,) = self.lines(s, "pick")
        self.assertEqual((pick["candidates"]["path_check"]["ok"], pick["candidates"]["dropped"].get("not_joined")),
                         (True, None))
        self.assertEqual([c[1] for c in s.game.calls if c[0] == "path_plan"], [{"x": 20.0, "y": 0.0, "z": 0.0}])


class Joined(unittest.TestCase):
    """realspots.joined / way_yd on laid-out trails (2 yd apart as in the tree tests; live they are ~10 yd apart and
    the lines are judged every LINE_STEP_YD)."""

    def test_the_incident_lines(self):
        c = ctx(FROST, own=RAMP, trails={"Owenlight": LOWER})
        self.assertEqual(RS.joined(c, point(c, "Owenlight", LOWER_PICK)), "detour")
        self.assertAlmostEqual(RS.way_yd(c, point(c, "Owenlight", LOWER_PICK)), 90.6, delta=0.5)
        self.assertIsNone(RS.joined(c, point(c, "Owenlight", LOWER[0])), "the east end, where the two join")
        for p in RAMP:
            self.assertIsNone(RS.joined(c, point(c, "Owenfrost", p)), "its own trail is never judged so")

    def test_a_trail_through_where_it_stands_is_used(self):
        c = ctx((0, 0, 0), trails={"Owentank": [(x, 0, 0) for x in range(-20, 1, 2)]})
        p = point(c, "Owentank", (-20, 0, 0))
        self.assertIsNone(RS.joined(c, p))
        self.assertAlmostEqual(RS.way_yd(c, p), 20.0, places=6)
        best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None if q["pos"][0] <= -15 else "anchor_range",
                                retreat=True)
        self.assertEqual((best["member"], best["pos"], cands["picked"]["way_yd"]), ("Owentank", [-16.0, 0.0, 0.0], 16.0))

    def test_junction_through_its_own_trail(self):
        own = [(-20, 0, 0), (-10, 0, 0)]                  # it came from the west
        tank = [(-20, 3, 0), (-20, 20, 0)]                # the tank's trail touches its own trail's oldest point
        c = ctx((0, 0, 0), own=own, trails={"Owentank": tank})
        p = point(c, "Owentank", (-20, 20, 0))
        # the lines are judged every 2 yd: the best junction is its own way's station at (-18, 0) to (-20, 3)
        self.assertAlmostEqual(RS.way_yd(c, p), 18 + math.hypot(2, 3) + 17, places=6)
        self.assertIsNone(RS.joined(c, p), "38.6 yd round, 28.3 straight: limit 42.4")
        c = ctx((0, 0, 0), trails={"Owentank": tank})     # without its own trail: no junction
        self.assertEqual(RS.joined(c, point(c, "Owentank", (-20, 20, 0))), "not_joined")

    def test_join_distance_on_the_flat_and_in_height(self):
        line = lambda y, z: [(x, y, z) for x in range(-10, 11, 2)]   # noqa: E731
        for (y, z), want in (((3.9, 0), None), ((4.0, 0), None), ((4.1, 0), "not_joined"), ((0, 2.9), None),
                             ((0, 3.0), None), ((0, 3.1), "not_joined"), ((0, -2.9), None), ((0, -3.1), "not_joined")):
            c = ctx((0, 0, 0), trails={"Owenlight": line(y, z)})
            self.assertEqual(RS.joined(c, point(c, "Owenlight", (10, y, z))), want, (y, z))
        c = ctx((0, 0, 0), trails={"Owenlight": line(0, 2.9)})
        # the best junction is its station (4, 0, 2.9): 4.9 yd across (height counted), then 6 along the trail
        self.assertAlmostEqual(RS.way_yd(c, point(c, "Owenlight", (10, 0, 2.9))), math.hypot(4, 2.9) + 6, places=6,
                               msg="the gap at the junction counts its height")

    def test_detour_limit_slack_and_factor(self):
        """A U-shaped trail from beside it: north L, east D, south L to (D, 0): the walk D + 2L for D straight.
        D 10: the slack decides (limit 20); D 40: the factor (limit 60). Both sides of each."""
        def u(d, l):
            return [(0, 1, 0), (0, l, 0), (d, l, 0), (d, 0, 0)]
        for d, l, want in ((10, 4.9, None), (10, 5.0, None), (10, 5.1, "detour"), (40, 9.9, None), (40, 10.1, "detour")):
            c = ctx((0, 0, 0), trails={"Owenlight": u(d, l)})
            p = point(c, "Owenlight", (d, 0, 0))
            self.assertAlmostEqual(RS.way_yd(c, p), d + 2 * l, places=6)
            self.assertEqual(RS.joined(c, p), want, (d, l))
        # the straight line is 3D: a U 2.5 yd up, (10, 0, 2.5) is 10.31 yd away (limit 20.31, 20.0 on the flat); the
        # one junction (0, 3.5, 2.5) is 4.30 yd across, then 1.2 + 10 + 4.7 along: 20.20
        c = ctx((0, 0, 0), trails={"Owenlight": [(0, 3.5, 2.5), (0, 4.7, 2.5), (10, 4.7, 2.5), (10, 0, 2.5)]})
        p = point(c, "Owenlight", (10, 0, 2.5))
        self.assertAlmostEqual(RS.way_yd(c, p), math.hypot(3.5, 2.5) + 1.2 + 10 + 4.7, places=6)
        self.assertIsNone(RS.joined(c, p))

    def test_the_nearest_way_back_counts(self):
        """Its own way comes back beside where it stands (43 yd round): the teammate's trail there is joined at where it
        stands, not 43 yd back."""
        c = ctx((0, 0, 0), own=[(-3, 0, 0), (-3, 20, 0), (0, 20, 0)], trails={"Owenlight": [(-2, 0, 0), (-2, -20, 0)]})
        self.assertAlmostEqual(RS.way_yd(c, point(c, "Owenlight", (-2, -20, 0))), math.hypot(2, 2) + 18, places=6)

    def test_the_shortest_junction_counts(self):
        """Two junctions (where it stands and its own trail's far end): the estimate takes the shorter way."""
        own = [(40, 0, 0), (20, 0, 0)]
        c = ctx((0, 0, 0), own=own, trails={"Owenlight": [(40, 2, 0), (40, 30, 0), (0, 30, 0), (0, 2, 0)]})
        self.assertAlmostEqual(RS.way_yd(c, point(c, "Owenlight", (0, 30, 0))), 2 + 28, places=6)
        # (40, 30): from the far junction (its own way's station (38, 0) to (40, 2)) 38 + 2.8 + 28, shorter than
        # from where it stands round by (0, 30) (2 + 28 + 40)
        self.assertAlmostEqual(RS.way_yd(c, point(c, "Owenlight", (40, 30, 0))), 38 + math.hypot(2, 2) + 28, places=6)

    def test_a_jump_breaks_a_line(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [(0, 1, 0), (0, 70, 0), (0, 72, 0)]})
        self.assertIsNone(RS.joined(c, point(c, "Owenlight", (0, 1, 0))))
        self.assertEqual(RS.joined(c, point(c, "Owenlight", (0, 72, 0))), "not_joined", "69 yd leg: a teleport")
        c = ctx((0, 0, 0), own=[(0, 70, 0)], trails={"Owenlight": [(0, 71, 0), (0, 75, 0)]})
        self.assertEqual(RS.joined(c, point(c, "Owenlight", (0, 75, 0))), "not_joined", "its own way breaks too")
        c = ctx((0, 0, 0), own=[(0, 50, 0)], trails={"Owenlight": [(0, 51, 0), (0, 55, 0)]})
        self.assertIsNone(RS.joined(c, point(c, "Owenlight", (0, 55, 0))), "50 yd: still one walk")

    def test_own_and_member_points_are_not_judged(self):
        c = ctx((0, 0, 0), own=[(-30, 0, 0), (-15, 0, 0)], trails={"Owenlight": [(50, 50, 0)]})
        pts = RS.gather(c, RS.ANY)
        by = {(p["source"], p["member"]): RS.joined(c, p) for p in pts if p["member"] in ("Owenfrost", "Owenlight")}
        self.assertEqual(by, {("own", "Owenfrost"): None, ("trail", "Owenlight"): "not_joined",
                              ("member", "Owenlight"): None})
        best, cands = RS.choose(c, [p for p in pts if p["member"] == "Owenlight"], lambda q: None, retreat=True)
        self.assertEqual((best["source"], cands["dropped"]), ("member", {"not_joined": 1}))
        self.assertNotIn("way_yd", cands["picked"])

    def test_an_empty_trail_or_one_on_another_map(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [], "Owentank": [(0, 1, 0), (0, 9, 0)]},
                maps={"Owentank": [36, 36]})
        best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=True)
        self.assertIsNone(best)
        self.assertEqual(cands["dropped"], {"other_map": 2}, "another map is dropped as before, not not_joined")
        self.assertEqual(RS.way_yd(c, {"member": "Owenlight", "n": 1}), math.inf)
        c = ctx((0, 0, 0), trails={"Owentank": [(0, 1, 0), (0, 9, 0), (0, 20, 0)]}, maps={"Owentank": [0, 36, 0]})
        best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=True)
        self.assertEqual(cands["dropped"], {"other_map": 1, "not_joined": 1}, "a map change breaks the line")
        self.assertEqual(best["pos"], [0.0, 1.0, 0.0])

    def test_only_points_the_rules_test_accepts_are_judged(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [(30, 30, 0), (40, 40, 0)]})
        best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: "anchor_range" if q["pos"][0] > 35 else None,
                                retreat=True)
        self.assertEqual(cands["dropped"], {"anchor_range": 1, "not_joined": 1})
        self.assertIsNone(best)

    def test_built_once_per_pass(self):
        c = ctx((0, 0, 0), trails={n: [(x, 1, 0) for x in range(0, 40, 2)] for n in ("Owenlight", "Owentank")})
        with mock.patch.object(RS, "_walker", wraps=RS._walker) as w:
            RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=True)
            RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=True)
        self.assertEqual(w.call_count, 1)
        self.assertEqual(sorted(c.flags[RS.WAYS]["est"]), ["Owenlight", "Owentank"])

    def test_timing_five_trails_of_100_points(self):
        """Live spacing (10 yd): its own trail and four teammates' of 100 points each, ~500 candidates, the four
        sharing its way for 50 points: measured 2026-12-11 ~6 ms for a full choose() (worktree, Idle priority)."""
        def walk(x0, y0, a0, n=100, step=10.0):
            pts, x, y, a = [], x0, y0, a0
            for i in range(n):
                a += 0.3 * math.sin(i / 7.0)
                x, y = x + step * math.cos(a), y + step * math.sin(a)
                pts.append((round(x, 2), round(y, 2), 0.0))
            return pts
        own = walk(0, 0, 0.0)
        trails = {n: own[:50] + walk(own[49][0], own[49][1], k + 1.0, 50) for k, n in
                  enumerate(("Owentank", "Owenheal", "Owenlight", "Owenblade"))}
        best_s = math.inf
        for _ in range(3):
            c = ctx(own[-1], own=own, trails=trails)
            pts = RS.gather(c, RS.RETREAT)
            t0 = time.perf_counter()
            RS.choose(c, pts, lambda q: None, retreat=True)
            best_s = min(best_s, time.perf_counter() - t0)
        self.assertEqual(len(pts), 500)
        self.assertLess(best_s, 0.25, f"{best_s * 1000:.1f} ms")


class ApproachNotFiltered(unittest.TestCase):
    """Only retreat walks are filtered (review-spot-trail-cd-20261211 item 1, Supervisor msg_3430340156c4 C: "后退 /
    安全点"): an approach or a step-in still walks to a teammate's trail point that the retreat filter drops, as on
    301d393 (there no point left would be no walk at all, and the long way still gets nearer to whom it must reach)."""

    def test_choose_without_retreat_is_the_old_choose(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [(20, 0, 0), (25, 0, 0)]})
        with mock.patch.object(RS, "joined", wraps=RS.joined) as j:
            best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None)
        self.assertEqual((best["source"], best["pos"], cands["ok"], cands["dropped"]),
                         ("trail", [20.0, 0.0, 0.0], 2, {}))
        self.assertNotIn("way_yd", cands["picked"])
        self.assertEqual(j.call_count, 0, "nothing judged")
        self.assertNotIn(RS.WAYS, c.flags, "no walked lines built")
        best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=True)
        self.assertEqual((best, cands["dropped"]), (None, {"not_joined": 2}), "the same points for a retreat")

    @staticmethod
    def spot(guard, event, rule):
        rows = [json.loads(x) for x in guard.log_path.read_text(encoding="utf-8").splitlines() if '"spot"' in x]
        return [r for r in rows if r["spot"] == event and r.get("rule") == rule]

    def test_the_healer_approach_walks_to_a_point_the_retreat_filter_drops(self):
        """test_healer Fixes20261204.test_5's scene: Owenblade (55 %) 50 yd off, its trail starts 5 yd from the healer
        (JOIN_YD 4): for a retreat every point of it is not_joined; the approach still walks to one."""
        trail = [(x, 0, 0) for x in range(-45, 1, 5)] + [(x, 22, 0) for x in range(-45, 1, 5)]
        s = HealerSim()
        s.mobs = [healer_mob("m1", (1, 0, 0), attacking="Owentank"), healer_mob("I1", (-28, 0, 0)),
                  healer_mob("I2", (-27, 2, 0))]
        s.set("Owentank", combat=True)
        s.set("Owenheal", pos=(-50, 0, 0))
        s.set("Owenblade", hp=55)
        s.walked("Owenblade", trail)
        d = s.round()
        self.assertEqual(act(d).get("do"), "move", d["by"])
        (pick,) = self.spot(s.guard, "pick", "C4_heal/approach")
        self.assertEqual((pick["source"], pick["candidates"]["picked"]["member"]), ("trail", "Owenblade"))
        self.assertFalse({"not_joined", "detour"} & set(pick["candidates"]["dropped"]), pick["candidates"])
        self.assertNotIn("way_yd", pick["candidates"]["picked"])
        c = ctx((-50, 0, 0), trails={"Owenblade": trail})
        self.assertEqual(RS.joined(c, point(c, "Owenblade", act(d)["pos"])), "not_joined",
                         "a retreat would have dropped it")

    def test_the_mage_step_in_walks_to_a_point_the_retreat_filter_drops(self):
        """test_party S5IdleMobs.test_mage_step_in_spot's scene: the tank's trail goes east 60 yd and comes back along
        a northern path; the step-in point there is ~96 yd along the trail for ~36 yd straight: a detour for a
        retreat, taken by the step-in."""
        trail = [(x, 0, 0) for x in range(0, 61, 5)] + [(x, 20, 0) for x in range(30, 61, 5)]
        p = Party(who=("Owenfrost",))
        p.set("Owentank", pos=(60, 0, 0), combat=True, target="A")
        p.set("Owenheal", pos=(-5, 5, 0), combat=True)
        p.set("Owenfrost", pos=(0, 0, 0), combat=True)
        p.walked("Owentank", trail)
        p.mobs = [party_mob("A", (61, 0, 0), "Owentank"), party_mob("I1", (31, 1, 0))]
        p.guards["Owenfrost"].memory["threat_held"] = {"A": (900.0, 999.0)}
        a = act(p.round()["Owenfrost"])
        self.assertEqual((a.get("do"), a["pos"][1]), ("move", 20.0), a)
        (pick,) = self.spot(p.guards["Owenfrost"], "pick", "C4_step_in")
        self.assertFalse({"not_joined", "detour"} & set(pick["candidates"]["dropped"]), pick["candidates"])
        c = ctx((0, 0, 0), trails={"Owentank": trail})
        self.assertEqual(RS.joined(c, point(c, "Owentank", a["pos"])), "detour", "a retreat would have dropped it")


class PathPlan(unittest.TestCase):
    """The fallback (switch spot_path_check): only for a retreat walk the filter left without a point."""

    def setUp(self):
        self.now = [1000.0]
        self.calls, self.answer = [], {"reachable": True, "status": "complete", "total_yd": 22.0}

        def client(server):
            test = self

            class C:
                def call(self, tool, **args):
                    test.calls.append((tool, args))
                    if isinstance(test.answer, Exception):
                        raise test.answer
                    return test.answer
            return C()
        self.ex = Executor("x", client_factory=client, clock=lambda: self.now[0])

    def c(self, on=True, here=(0, 0, 0)):
        return ctx(here, trails={"Owenlight": [(20, 0, 0), (25, 0, 0)]}, book=self.ex, now=self.now[0],
                   settings={"spot_path_check": True} if on else {})

    def choose(self, c, retreat=True):
        return RS.choose(c, RS.gather(c, RS.RETREAT), lambda q: None, retreat=retreat)

    def test_off_nothing_is_asked(self):
        best, cands = self.choose(self.c(on=False))
        self.assertEqual((best, cands["dropped"], self.calls), (None, {"not_joined": 2}, []))
        self.assertNotIn("path_check", cands)

    def test_on_the_best_dropped_point_is_asked_and_taken(self):
        best, cands = self.choose(self.c())
        self.assertEqual(best["pos"], [20.0, 0.0, 0.0])
        self.assertEqual(self.calls, [("path_plan", {"x": 20.0, "y": 0.0, "z": 0.0})])
        self.assertEqual((cands["ok"], cands["dropped"]), (1, {"not_joined": 1}))
        self.assertNotIn("way_yd", cands["picked"], "its route length is path_check's total_yd, not the trails' estimate")
        self.assertEqual(cands["path_check"], {"to": [20.0, 0.0, 0.0], "asked": True, "status": "complete",
                                               "total_yd": 22.0, "limit_yd": 30.0, "ok": True, "cached": False})

    def test_a_route_over_the_limit_or_not_complete_is_not_taken(self):
        for ans in ({"reachable": True, "status": "complete", "total_yd": 30.5},
                    {"reachable": False, "status": "partial", "total_yd": 12.0},
                    {"reachable": False, "status": "complete", "total_yd": 20.0},
                    {"reachable": True, "status": "complete"},
                    {"reachable": True, "status": "truncated", "total_yd": 20.0},
                    {"reachable": True, "status": "complete", "total_yd": True}):
            self.setUp()
            self.answer = ans
            best, cands = self.choose(self.c())
            self.assertIsNone(best, ans)
            self.assertEqual((cands["path_check"]["ok"], len(self.calls)), (False, 1), ans)
        self.setUp()
        self.answer = {"reachable": True, "status": "complete", "total_yd": 30.0}
        self.assertIsNotNone(self.choose(self.c())[0], "30.0 is the limit itself")

    def test_one_call_per_10_s_and_the_answer_kept(self):
        self.answer = {"reachable": True, "status": "complete", "total_yd": 99.0}
        self.assertIsNone(self.choose(self.c())[0])
        self.now[0] += 5
        best, cands = self.choose(self.c())
        self.assertIsNone(best)
        self.assertEqual(len(self.calls), 1, "the kept answer for (20, 0) is used, (25, 0) waits for the rate limit")
        self.assertEqual(cands["path_check"]["cached"], True)
        self.now[0] += 5
        self.answer = {"reachable": True, "status": "complete", "total_yd": 26.0}
        best, cands = self.choose(self.c())
        self.assertEqual((best["pos"], len(self.calls), self.calls[-1][1]["x"]), ([25.0, 0.0, 0.0], 2, 25.0))

    def test_not_for_other_walks(self):
        """retreat=False (an approach, a step-in): neither the filter nor the fallback; the point is taken as before."""
        best, cands = self.choose(self.c(), retreat=False)
        self.assertEqual((best["pos"], cands["dropped"], self.calls), ([20.0, 0.0, 0.0], {}, []))
        self.assertNotIn("path_check", cands)

    def test_not_asked_while_a_point_is_left(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [(20, 0, 0)], "Owentank": [(0, 1, 0), (0, 8, 0)]}, book=self.ex,
                now=self.now[0], settings={"spot_path_check": True})
        best, cands = self.choose(c)
        self.assertEqual((best["member"], self.calls), ("Owentank", []))
        self.assertNotIn("path_check", cands)

    def test_a_dry_run_asks_nothing(self):
        self.ex.dry_run = True
        best, cands = self.choose(self.c())
        self.assertEqual((best, self.calls, cands["path_check"]["asked"]), (None, [], False))

    def test_a_failed_call_is_not_kept(self):
        self.answer = mcp.ToolError("path_plan: ERR not in world")
        best, cands = self.choose(self.c())
        self.assertIsNone(best)
        self.assertIn("not in world", cands["path_check"]["error"])
        self.now[0] += 10
        self.answer = {"reachable": True, "status": "complete", "total_yd": 21.0}
        self.assertIsNotNone(self.choose(self.c())[0])
        self.assertEqual(len(self.calls), 2)

    def test_executor_cache_from_where_it_asked(self):
        ex = self.ex
        self.assertEqual(ex.path_plan((0, 0, 0), (20, 0, 0), 1000.0)["cached"], False)
        self.assertEqual(ex.path_plan((2.9, 0, 0), (20.3, 0, 0), 1001.0)["cached"], True, "same point, 2.9 yd off")
        self.assertIsNone(ex.path_plan((3.1, 0, 0), (20, 0, 0), 1002.0), "moved 3.1 yd: asked again, rate limit")
        self.assertEqual(ex.path_plan((3.1, 0, 0), (20, 0, 0), 1010.0)["cached"], False)
        self.assertEqual(ex.path_plan((3.1, 0, 0), (20, 0, 0), 1070.0)["cached"], True, "60 s: still kept")
        self.assertEqual(ex.path_plan((3.1, 0, 0), (20, 0, 0), 1070.1)["cached"], False, "60.1 s old: asked again")
        self.assertEqual(len(self.calls), 3)
        self.answer = "OK queued path_plan"
        self.assertIn("unreadable", ex.path_plan((0, 0, 0), (5, 5, 0), 1100.0)["error"])
        self.assertIsNone(ex.path_plan((0, 0, 0), (5, 5, 0), 1105.0), "not kept: asked again only after 10 s")
        self.answer = {"error": "no such tool"}
        self.assertIn("unreadable", ex.path_plan((0, 0, 0), (5, 5, 0), 1110.0)["error"], "a dict that is no route")

    def test_an_exception_in_the_query_is_a_failed_call(self):
        class Boom:
            def path_plan(self, here, to, now):
                raise RuntimeError("boom")
        c = ctx((0, 0, 0), trails={"Owenlight": [(20, 0, 0)]}, settings={"spot_path_check": True}, book=Boom())
        best, cands = self.choose(c)
        self.assertIsNone(best)
        self.assertIn("RuntimeError: boom", cands["path_check"]["error"])

    def test_context_without_an_executor(self):
        c = ctx((0, 0, 0), trails={"Owenlight": [(20, 0, 0)]}, settings={"spot_path_check": True})
        best, cands = self.choose(c)
        self.assertIsNone(best)
        self.assertEqual(cands["path_check"], {"to": [20.0, 0.0, 0.0], "asked": False})

    def test_the_shipped_config_has_it_off(self):
        cfg = json.loads((Path(RS.__file__).parents[1] / "config.json").read_text(encoding="utf-8"))
        self.assertEqual({n: cfg[n].get(RS.SWITCH) for n in ("Owenheal", "Owenfrost")},
                         {"Owenheal": False, "Owenfrost": False})
        self.assertFalse([n for n, part in cfg.items() if part.get(RS.SWITCH) is True])


if __name__ == "__main__":
    unittest.main()
