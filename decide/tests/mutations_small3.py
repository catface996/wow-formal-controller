"""Mutation runs for the small batch small-3 (Supervisor msg_e1fbdb931e51 / msg_62793c5505ad, answer msg_b388942eb71d:
the 2026-12-10 02:06-02:12 Auberdine ship). Not a test module (unittest discover only collects test*.py): run it by hand
from the project root,
    python decide/tests/mutations_small3.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: i1 the walk to a ship's pier ends at the land wait point, the wait moves to the walk's last dry checkpoint
when that point is in the water, and those the ship docked around board with board_transport once it docked
(longmove/engine.py _ship_wait_cut, _track_dry, _land_check, _carried)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

E = "longmove/engine.py"
SW = ["longmove.tests.test_engine.ShipWaitPoint"]
RD = ["longmove.tests.test_engine.ShipWaitPoint", "longmove.tests.test_engine.Riding"]   # and the rules from before

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item 1: the walk ends at the wait point
    ("i1 no cut: the walk to the pier as before", E, "        self._ship_wait_cut(seg, mp)                # small-3",
     "        pass                                        # small-3", SW),
    ("i1 the cut keeps the 40 yd tolerance", E, "w.update(path=cut, target=wp, tol=SHIP_WAIT_TOL_YD,",
     "w.update(path=cut, target=wp, tol=40.0,", SW),
    ("i1 the cut keeps the pier as the target", E, "w.update(path=cut, target=wp, tol=SHIP_WAIT_TOL_YD,",
     "w.update(path=cut, target=w[\"target\"], tol=SHIP_WAIT_TOL_YD,", SW),
    ("i1 past the path's end: the ring point off the route", E,
     "        cut = list(path) if k == 0 else path[:keep + 1] + [wp]", "        cut = path[:keep + 1] + [wp]", SW),
    ("i1 the cut one checkpoint short", E, "        cut = list(path) if k == 0 else path[:keep + 1] + [wp]",
     "        cut = list(path) if k == 0 else path[:keep] + [wp]", SW),
    ("i1 a zeppelin cut too", E, '        return "飞艇" not in name and "zeppelin" not in name.lower()',
     "        return True", SW),
    # the last dry checkpoint
    ("i1 no dry checkpoint kept", E, "        self._track_dry(mm)                       # small-3",
     "        pass                                      # small-3", SW),
    ("i1 dry checkpoint: any height", E,
     "                and abs(path[k][2] - d[\"pos\"][2]) <= DRY_DZ_YD]", "                ]", SW),
    ("i1 dry checkpoint: past the one it walks to", E, "        near = [k for k in range(i + 1) if",
     "        near = [k for k in range(len(path)) if", SW),
    ("i1 dry checkpoint: the first, not the last", E, '            w["dry_pt"] = {"at": list(path[near[-1]]), "t": d["t"]}',
     '            w["dry_pt"] = {"at": list(path[near[0]]), "t": d["t"]}', SW),
    ("i1 dry checkpoint: another map counts", E,
     '        if not path or not d or d.get("map") is None or d.get("map") != mm.get("map") or not self._ship_seg(nxt):',
     '        if not path or not d or not self._ship_seg(nxt):', SW),
    # the water check at the wait point
    ("i1 no water check", E, "            self._land_check(v, mem, mp, now)                  # small-3",
     "            pass                                               # small-3", SW),
    ("i1 the water check with a stale status", E,
     "            if d3(mp, land) > 12.0 or self._air(mm) is None:", "            if d3(mp, land) > 12.0:", SW),
    ("i1 the water check on a status from before the stage", E,
     '            if num(v.get("ts"), now) - num(mm.get("status_age_s"), 0.0) < r["t0"]:', "            if False:", SW),
    ("i1 a dry spot moves too", E, '            if not mm.get("swimming"):\n                return',
     '            if False:\n                return', SW),
    ("i1 no 80 yd cap", E, "        if dry_yd is not None and dry_yd <= cap:", "        if dry_yd is not None:", SW),
    ("i1 cap 40 yd", E, "SHIP_WAIT_TOL_YD, DRY_DZ_YD, DRY_MAX_WAITS = 5.0, 3.0, 2.0",
     "SHIP_WAIT_TOL_YD, DRY_DZ_YD, DRY_MAX_WAITS = 5.0, 3.0, 1.0", SW),
    ("i1 no walk back to a dry wait point", E,
     '        if r.get("land_how") == "dry" and not main_deck and r.get("land") is not None and d3(mp, r["land"]) > 3.0:',
     "        if False:", SW),
    # docked around: wait until it docked, then all board
    ("i1 no wait while it comes in", E, "        if arriving:                                   # small-3",
     "        if False:                                      # small-3", SW),
    ("i1 the carried ones not boarded again", E, "                walked = [n for n in stable if n not in carried]",
     "                walked = list(stable)", SW),
    ("i1 a flag just after it sailed counts as carried", E,
     "            if n not in carried and flags[n][1] == now and not docked and now - last > settle:",
     "            if n not in carried and flags[n][1] == now and not docked:", SW),
    ("i1 the docking not kept", E, "        if docked:\n            seen[cid] = now\n            return []",
     "        if docked:\n            return []", SW),
    ("i1 a tram / zeppelin carried too", E, '        if car is None or car.get("type") != "ship":\n            return []',
     "        if car is None:\n            return []", SW),
    ("i1 all refused: their flags do not count", E,
     '                if not r["boarded"] and aboard:                # all refused',
     '                if False:                                      # all refused', SW),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small3-"))
