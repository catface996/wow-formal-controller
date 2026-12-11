"""Mutation runs for the route dead-point fixes (Supervisor msg_1a611ef148a4 b, after 2026-12-11: node:Ironforge could
not be planned from anywhere because one no_path that ended 0.5 yd from the flight master had marked it dead). Not a
test module (unittest discover only collects test*.py): run it by hand from the project root,
    python route/tests/mutations_routefix.py [--keep] [NAME ...]
The harness is decide/tests/mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of
the selected mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: 1 a no_path that ends within the place's tolerance is not "off" (verify.reached), and an old off_side entry
whose actual_end lies within ON_POINT_YD of its point marks nothing (Components.note, on_point); 2 flight nodes,
docks and both ends of every link (and points within their tolerance) are never dead (Components.protect / spared,
EdgeCache.protect / clear, RouteService.fixed / knowledge; link ends after review-route-dead-fix-20261211 medium 1:
the Deeprun Tram's Ironforge end was dead); 3 a walk shorter than SAME_SPOT_YD is never blocked (EdgeCache.blocked).
Left out as equivalent in the tests: the 1 yd edge itself (< or <=) of 3 (no test walk is exactly 1 yd long)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

T = ["route.tests.test_route"]
V, S = "route/verify.py", "route/service.py"
WITHIN = "        if end is not None and dist(end, place.pos) <= place.tol:\n            # no_path answers"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # 1: within the tolerance no "off" (88365a4)
    ("1a no_path is off whatever its end (038d18b)", V, WITHIN, "        if False:\n            # no_path answers", T),
    ("1b on the point counts as reached", V, '            return "unknown"\n        return "off"',
     '            return "yes"\n        return "off"', T),
    ("1c on the point counts as apart", V, '            return "unknown"\n        return "off"',
     '            return "no"\n        return "off"', T),
    ("1d the end judged flat (z ignored)", V, WITHIN, WITHIN.replace("dist(end", "flat(end"), T),
    ("1e twice the tolerance", V, WITHIN, WITHIN.replace("<= place.tol", "<= 2 * place.tol"), T),
    ("1f flight nodes only", V, WITHIN, WITHIN.replace("if end is not None", 'if place.kind == "flight" and end'
                                                       ' is not None'), T),
    ("1g old entries not judged by their end (038d18b)", V,
     '                if not on_point(p, verdict.get("actual_end")) and not self.spared(p):\n',
     "                if not self.spared(p):\n", T),
    ("1h ON_POINT_YD 30", V, "ON_POINT_YD = 2.0 ", "ON_POINT_YD = 30.0", T),
    ("1i ON_POINT_YD 0.5", V, "ON_POINT_YD = 2.0 ", "ON_POINT_YD = 0.5 ", T),
    ("1j ON_POINT_YD 1.5", V, "ON_POINT_YD = 2.0 ", "ON_POINT_YD = 1.5 ", T),
    ("1k ON_POINT_YD 2.5", V, "ON_POINT_YD = 2.0 ", "ON_POINT_YD = 2.5 ", T),
    ("1l an old entry's end judged flat", V, "dist(c[1], tuple(float(v) for v in end)) <= ON_POINT_YD",
     "flat(c[1], tuple(float(v) for v in end)) <= ON_POINT_YD", T),
    ("1m an old entry's end judged against b", V,
     '                if not on_point(p, verdict.get("actual_end"))',
     '                if not on_point(b, verdict.get("actual_end"))', T),
    ("1n a spared entry made apart", V,
     "                    self.dead.add(p)\n            else:\n",
     "                    self.dead.add(p)\n                else:\n                    self.apart.add((a, b))\n"
     "            else:\n", T),
    # 2: flight nodes and docks (ad8838f), link ends (review-route-dead-fix-20261211 medium 1) are never dead
    ("2a note() ignores the safe places", V,
     '                if not on_point(p, verdict.get("actual_end")) and not self.spared(p):\n',
     '                if not on_point(p, verdict.get("actual_end")):\n', T),
    ("2b protect() keeps the dead points noted before", V,
     "        self.dead = {k for k in self.dead if not self.spared(k)}\n", "", T),
    ("2c the place's point only", V, "any(dist(c[1], q) <= tol for", "any(dist(c[1], q) <= 0.9 for", T),
    ("2d twice the tolerance", V, "any(dist(c[1], q) <= tol for", "any(dist(c[1], q) <= 2 * tol for", T),
    ("2e judged flat (z ignored)", V, "any(dist(c[1], q) <= tol for", "any(flat(c[1], q) <= tol for", T),
    ("2f any map", V, "for q, tol in self.safe.get(c[0], ()))",
     "for q, tol in [x for v in self.safe.values() for x in v])", T),
    ("2g the configured faction only", S, 'for f in ("alliance", "horde")', 'for f in (self.cfg["faction"],)', T),
    ("2h flight nodes only", S, 'if p.kind in ("flight", "dock", "link")]', 'if p.kind == "flight"]', T),
    ("2i the service's cache unprotected (038d18b)", S, "        self.cache.protect(self.fixed)\n", "", T),
    ("2j the --fresh cache unprotected", S, "        kb.protect(self.fixed)\n", "", T),
    ("2k clear() forgets the safe places", V, "            self.comp = Components(self.comp.safe)\n",
     "            self.comp = Components()\n", T),
    ("2l docks unprotected", S, 'if p.kind in ("flight", "dock", "link")]', 'if p.kind in ("flight", "link")]', T),
    ("2m link ends unprotected (0083aa9)", S, 'if p.kind in ("flight", "dock", "link")]',
     'if p.kind in ("flight", "dock")]', T),
    # 3: a 0 yd walk is never blocked (e83bd79)
    ("3a no same-spot rule (038d18b)", V,
     "        if a.map_id == b.map_id and dist(a.pos, b.pos) < SAME_SPOT_YD:\n            return False\n", "", T),
    ("3b the same key only", V, "        if a.map_id == b.map_id and dist(a.pos, b.pos) < SAME_SPOT_YD:\n",
     "        if self.point(a) == self.point(b):\n", T),
    ("3c any map", V, "        if a.map_id == b.map_id and dist(a.pos, b.pos) < SAME_SPOT_YD:\n",
     "        if dist(a.pos, b.pos) < SAME_SPOT_YD:\n", T),
    ("3d 2 yd counts as the same spot", V, "dist(a.pos, b.pos) < SAME_SPOT_YD:\n",
     "dist(a.pos, b.pos) < 2 * SAME_SPOT_YD:\n", T),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-routefix-"))
