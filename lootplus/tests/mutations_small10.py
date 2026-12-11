"""Mutation check for small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd): loot+'s Y3 switches y3_end_still
(a) and y3_regroup (b), and Y3 (b) left alone (not a test module: unittest discover skips it). Each mutation breaks
one rule by changing one line (or a few); lootplus.tests.test_small10 must fail.

    python lootplus/tests/mutations_small10.py [LABEL ...]     # from the repository root

The harness is lootplus/tests/mutations_run.py's (copy_tree, run_tests, the same table format): a throw-away copy
(`git archive HEAD | tar -x -C <tmp>`, then the working tree's lootplus/, longmove/ and route/ over it),
PYTHONDONTWRITEBYTECODE=1 and __pycache__ removed before each run, the original bytes put back in a finally; the
working tree is never written. The baseline (the unmutated copy) runs first; exit 2 when it fails, 1 when one
mutation survives.

Left out as equivalent: the yield_s bound under y3_end_still (Looter.yielding() ends a Y3 at its until whatever
_yield_signs does); REGROUP_S's boundary as "<" (the record at the window's end is then the base of what counts
after it, and it is the last one judged inside it)."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lootplus.tests import mutations_run as MR  # noqa: E402

MR.TARGETS["s10"] = ["-m", "unittest", "lootplus.tests.test_small10"]
R, C = "lootplus/runner.py", "lootplus/config.py"

# (label, file, old text (exactly once), new text, target)
MUTATIONS = [
    # a: y3_end_still
    ("a1 the switch never ends a Y3", R, '"Y3" and self.cfg["y3_end_still"] \\', '"Y3" and False \\', "s10"),
    ("a2 the switch always on", R, '"Y3" and self.cfg["y3_end_still"] \\', '"Y3" and True \\', "s10"),
    ("a3 2 s still", R, "Y3_STILL_S = 3.0 ", "Y3_STILL_S = 2.0 ", "s10"),
    ("a4 4 s still", R, "Y3_STILL_S = 3.0 ", "Y3_STILL_S = 4.0 ", "s10"),
    ("a5 still by his first and last record (Y2's way)", R, "        here = h[-1][1]\n",
     "        here = h[-1][1]\n        return self._moved(n, ts, s) < MAIN_MOVED_YD and ts - h[0][0] >= s - 0.01\n",
     "s10"),
    ("a6 his newest record need not be this one", R, "        if not h or h[-1][0] != ts:\n", "        if not h:\n", "s10"),
    ("a7 his records need not reach back 3 s", R,
     "            if ts - t >= s - 0.01:\n                return True\n        return False\n",
     "            if ts - t >= s - 0.01:\n                return True\n        return True\n", "s10"),
    ("a8 no end line", R, '            self._log("yield", kind="Y3", end=True, who=self.yield_["who"], still_s=Y3_STILL_S)\n',
     "", "s10"),
    # b: y3_regroup
    ("b1 the switch never lets a move through", R, "            if regroup and self._regrouping(n, rec, main, ts, now):",
     "            if False:", "s10"),
    ("b2 the switch always on", R,
     '        if not self.cfg["y3_regroup"] or self.fight_seq < 1 or self.calm_t is None:',
     "        if self.fight_seq < 1 or self.calm_t is None:", "s10"),
    ("b3 no fight needed (the service start's calm)", R,
     '        if not self.cfg["y3_regroup"] or self.fight_seq < 1 or self.calm_t is None:',
     '        if not self.cfg["y3_regroup"] or self.calm_t is None:', "s10"),
    ("b4 15 s after the calm", R, "REGROUP_S = 10.0 ", "REGROUP_S = 15.0 ", "s10"),
    ("b5 5 s after the calm", R, "REGROUP_S = 10.0 ", "REGROUP_S = 5.0 ", "s10"),
    ("b6 within 15 yd", R, "REGROUP_YD = 10.0 ", "REGROUP_YD = 15.0 ", "s10"),
    ("b7 within 5 yd", R, "REGROUP_YD = 10.0 ", "REGROUP_YD = 5.0 ", "s10"),
    ("b8 the window's moves judged again after it", R, "        return (True, None) if ts <= end else (False, end)",
     "        return (True, None) if ts <= end else (False, None)", "s10"),
    ("b9 after the window, without his last record in it", R,
     "            h = [x for x in h if x[0] <= since][-1:] + [x for x in h if x[0] > since]",
     "            h = [x for x in h if x[0] > since]", "s10"),
    ("b10 a move onto a planned corpse is regrouping too", R,
     '        if any(plan.d3(end, c) <= self.cfg["reach_yd"] for c in self._loot_spots(rec, main, now)):',
     "        if False:", "s10"),
    ("b11 'at a corpse' within 10 yd of it", R, '<= self.cfg["reach_yd"] for c in self._loot_spots(',
     "<= REGROUP_YD for c in self._loot_spots(", "s10"),
    ("b12 not the run's corpses", R,
     '        out = [cs["pos"] for cs in ((self.run or {}).get("corpses") or {}).values()\n'
     '               if cs["planned"] and not cs["closed"]]\n',
     "        out = []\n", "s10"),
    ("b13 not the corpses the next run would plan", R,
     '        out += [c["pos"] for c in plan.filter_corpses(rec, main, self.cfg, done, self._recent(now))[0]]\n', "",
     "s10"),
    ("b14 no waiting while he walks in", R,
     "        return walking and plan.d3(h[0][1], mp) - d_end >= MAIN_MOVED_YD", "        return False", "s10"),
    ("b15 waits while closer, standing or not", R,
     "        return walking and plan.d3(h[0][1], mp) - d_end >= MAIN_MOVED_YD",
     "        return plan.d3(h[0][1], mp) - d_end >= MAIN_MOVED_YD", "s10"),
    ("b16 waits while he walks, closer or not", R,
     "        return walking and plan.d3(h[0][1], mp) - d_end >= MAIN_MOVED_YD", "        return walking", "s10"),
    # Y3 (b) untouched, Y3 (a) never on loot+'s own walker
    ("i1 regrouping lets Y3 (b) through too", R,
     "            if dev and (n == main or not self.guard_moved(n, now)):",
     "            if dev and (n == main or not self.guard_moved(n, now)) and not (\n"
     "                    regroup and self._regrouping(n, rec, main, ts, now)):", "s10"),
    ("i2 no Y3 (b) for a walker", R, "            if dev and (n == main or not self.guard_moved(n, now)):",
     "            if dev and n == main:", "s10"),
    ("i3 Y3 (a) judges loot+'s own walker", R,
     "            if self._since(n, now) or self.guard_moved(n, now) or self._ordered(n) or not main_still:",
     "            if self._since(n, now) or self.guard_moved(n, now) or not main_still:", "s10"),
    # config
    ("c1 y3_end_still on by default", C, '"y3_end_still": False,', '"y3_end_still": True,', "s10"),
    ("c2 y3_regroup on by default", C, '"y3_regroup": False}', '"y3_regroup": True}', "s10"),
    ("c3 the config line without yield_s", R, '"tick_budget_s",\n                                             "yield_s")}}',
     '"tick_budget_s")}}', "s10"),
    ("c4 the config line without the switches", R,
     '                "y3_end_still": c["y3_end_still"], "y3_regroup": c["y3_regroup"],      # small-10 (3.4 Y3)\n', "",
     "s10"),
]


def main():
    only = set(sys.argv[1:])
    todo = [m for m in MUTATIONS if not only or m[0] in only]
    tmp = Path(tempfile.mkdtemp(prefix="lootplus-mut10-"))
    try:
        MR.copy_tree(tmp)
        for target in sorted({m[4] for m in todo}):
            code, tail = MR.run_tests(tmp, target)
            print(f"baseline {target}: {'ok' if code == 0 else 'FAILED'} ({tail})", flush=True)
            if code != 0:
                return 2
        survived = 0
        for label, fname, old, new, target in todo:
            path = tmp / fname
            orig = path.read_bytes()
            text = orig.decode("utf-8")
            n = text.count(old)
            if n != 1:
                print(f"BAD   {label}: {fname} has the text {n} times")
                survived += 1
                continue
            try:
                path.write_bytes(text.replace(old, new).encode("utf-8"))
                code, tail = MR.run_tests(tmp, target)
            finally:
                path.write_bytes(orig)
            killed = code != 0
            survived += not killed
            print(f"{'killed  ' if killed else 'SURVIVED'} {label} ({fname}, {target}): {tail}", flush=True)
        caches = list(tmp.rglob("__pycache__"))
        print(f"{len(todo)} mutations, {len(todo) - survived} killed, {survived} survived; "
              f"__pycache__ folders in the copy: {len(caches)}")
        return 1 if survived else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
