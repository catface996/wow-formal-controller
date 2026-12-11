"""Mutation check for small-10 (Supervisor msg_c784e1577409 / msg_05e9d91e37fd): loot+'s Y3 switches y3_end_still
(a) and y3_regroup (b), and Y3 (b) left alone; item c (Supervisor msg_0cf42666e8ec, option A): auto_retry_after_yield
(r); the follow-up (Supervisor msg_0a2247774d4f, review-small10-20261211 medium 1 / low 3 / low 4): y3_end_still's
3 s from the yield's start on, readable records covering it (a9-a17), a hold drops the pending retry (h) (not a test
module: unittest discover skips it). Each mutation breaks one rule by changing one line (or a few);
lootplus.tests.test_small10 must fail.

    python lootplus/tests/mutations_small10.py [LABEL ...]     # from the repository root

The harness is lootplus/tests/mutations_run.py's (copy_tree, run_tests, the same table format): a throw-away copy
(`git archive HEAD | tar -x -C <tmp>`, then the working tree's lootplus/, longmove/ and route/ over it),
PYTHONDONTWRITEBYTECODE=1 and __pycache__ removed before each run, the original bytes put back in a finally; the
working tree is never written. The baseline (the unmutated copy) runs first; exit 2 when it fails, 1 when one
mutation survives.

Left out as equivalent: the yield_s bound under y3_end_still (Looter.yielding() ends a Y3 at its until whatever
_yield_signs does); REGROUP_S's boundary as "<" (the record at the window's end is then the base of what counts
after it, and it is the last one judged inside it); _stood's "after - t > Y3_GAP_S" as ">=" (the fake world's records
are whole seconds apart, never 2.5 s) and "t <= lo" as "t < lo" (he has no record in hist at the ts of one he was
unreadable in); a6 of 4c21525 (_stood without "his newest record is this one": a record he is not in is one he was
unreadable in, so unread_ts already rules it out). Item c: _retry_after's "not first_done and not closed" (a
corpse loot+ looted or closed is in the done set at the run's end, so _auto_ok's filter_corpses leaves it out
anyway); _begin's `self.retry = None` (_end sets self.retry again for every run; it only matters when _end itself
raises)."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lootplus.tests import mutations_run as MR  # noqa: E402

MR.TARGETS["s10"] = ["-m", "unittest", "lootplus.tests.test_small10"]
R, C, P = "lootplus/runner.py", "lootplus/config.py", "lootplus/plan.py"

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
    ("a7 his records need not reach back 3 s", R,
     "            if ts - t >= s - 0.01:\n                return True\n            after = t\n        return False\n",
     "            if ts - t >= s - 0.01:\n                return True\n            after = t\n        return True\n", "s10"),
    ("a8 no end line", R, '            self._log("yield", kind="Y3", end=True, who=self.yield_["who"], still_s=Y3_STILL_S)\n',
     "", "s10"),
    # a, review-small10-20261211 medium 1 (Supervisor msg_0a2247774d4f): the 3 s from the yield's start on
    ("a9 the 3 s from before the yield too", R, "            if t < since or (lo is not None and t <= lo) or",
     "            if (lo is not None and t <= lo) or", "s10"),
    ("a10 from the record after the yield's", R, "            if t < since or (lo is not None and t <= lo) or",
     "            if t <= since or (lo is not None and t <= lo) or", "s10"),
    ("a11 the yield's start by loot+'s clock, not the record's ts", R, '"since": now, "since_ts": ts,',
     '"since": now, "since_ts": now,', "s10"),
    # a, low 3: readable records covering it
    ("a12 records before an unreadable one count", R, " or (lo is not None and t <= lo) or ", " or ", "s10"),
    ("a13 an unreadable record not noted", R, "                self.unread_ts[n] = ts\n", "", "s10"),
    ("a14 no gap bound", R, " or after - t > Y3_GAP_S:\n", ":\n", "s10"),
    ("a15 gap bound 1.5 s (a record not seen breaks it)", R, "Y3_GAP_S = 2.5 ", "Y3_GAP_S = 1.5 ", "s10"),
    ("a16 gap bound 4.5 s", R, "Y3_GAP_S = 2.5 ", "Y3_GAP_S = 4.5 ", "s10"),
    ("a17 the gap from this record, not the one after it", R, "                return True\n            after = t\n",
     "                return True\n", "s10"),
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
    ("c2 y3_regroup on by default", C, '"y3_regroup": False,', '"y3_regroup": True,', "s10"),
    ("c3 the config line without yield_s", R, '"tick_budget_s",\n                                             "yield_s")}}',
     '"tick_budget_s")}}', "s10"),
    ("c4 the config line without the switches", R,
     '                "y3_end_still": c["y3_end_still"], "y3_regroup": c["y3_regroup"],      # small-10 (3.4 Y3)\n', "",
     "s10"),
    # item c: auto_retry_after_yield (Supervisor msg_0cf42666e8ec, option A)
    ("r1 the switch never starts a retry", R,
     '        if r is None or not self.cfg["auto_retry_after_yield"] or r["end_t"] is None:', "        if True:", "s10"),
    ("r2 the switch always on", R,
     '        if r is None or not self.cfg["auto_retry_after_yield"] or r["end_t"] is None:',
     '        if r is None or r["end_t"] is None:', "s10"),
    ("r3 three retries a fight", R, "AUTO_RETRY_MAX = 2 ", "AUTO_RETRY_MAX = 3 ", "s10"),
    ("r4 one retry a fight", R, "AUTO_RETRY_MAX = 2 ", "AUTO_RETRY_MAX = 1 ", "s10"),
    ("r5 the window short of corpse_s", R,
     '        return r if now - r["end_t"] <= self.cfg["corpse_s"] else None',
     '        return r if now - r["end_t"] < self.cfg["corpse_s"] else None', "s10"),
    ("r6 no window", R, '        return r if now - r["end_t"] <= self.cfg["corpse_s"] else None', "        return r", "s10"),
    ("r7 the window 12 s, not corpse_s", R, '        return r if now - r["end_t"] <= self.cfg["corpse_s"] else None',
     '        return r if now - r["end_t"] <= 12.0 else None', "s10"),
    ("r8 the window from the run's stop", R,
     '        return {"run": run["n"], "kind": run["yield"], "n": n, "corpses": corpses, "end_t": None}',
     '        return {"run": run["n"], "kind": run["yield"], "n": n, "corpses": corpses, "end_t": self.clock()}', "s10"),
    ("r9 the yield's end watched only with the switch on", R,
     '        if r is not None and r["end_t"] is None and not self.yielding(now):',
     '        if r is not None and r["end_t"] is None and not self.yielding(now) and self.cfg["auto_retry_after_yield"]:',
     "s10"),
    ("r10 the end taken while the yield lasts", R,
     '        if r is not None and r["end_t"] is None and not self.yielding(now):',
     '        if r is not None and r["end_t"] is None:', "s10"),
    ("r11 Y4 retried too", R, 'run.get("yield") not in ("Y2", "Y3"):', 'run.get("yield") not in ("Y2", "Y3", "Y4"):', "s10"),
    ("r12 Y2 not retried", R, 'run.get("yield") not in ("Y2", "Y3"):', 'run.get("yield") not in ("Y3",):', "s10"),
    ("r13 a request's run retried", R, '        if how != "yield" or run["why"] not in AUTO_WHYS or run["dry"] or',
     '        if how != "yield" or run["dry"] or', "s10"),
    ("r14 a retry's own yield gets none", R, 'AUTO_WHYS = ("auto", "auto_retry")', 'AUTO_WHYS = ("auto",)', "s10"),
    ("r15 a loot by hand ignored", R, "        if r is not None and any(plan.hand_looted(",
     "        if False and any(plan.hand_looted(", "s10"),
    ("r16 any corpse brings the retry, not only the stopped run's", R,
     '            return "auto_retry" if any(c["id"] in retry["corpses"] for c in found) else False',
     '            return "auto_retry" if found else False', "s10"),
    ("r17 the retry without the usual start gates", R,
     "                return False                     # once a fight (small-10 c: and its retries)\n",
     "                return False                     # once a fight (small-10 c: and its retries)\n"
     '            return "auto_retry"\n', "s10"),
    ("r18 an off keeps the retry", R,
     "                self.retry = None      # small-10 c: no retry from before an off (its yield's end not watched "
     "meanwhile)\n", "                pass\n", "s10"),
    ("r19 the run's yield not noted", R, '            self.run["yield"] = kind ', "            pass ", "s10"),
    ("r20 the start line without the retry", R,
     '                  retry=run["retry"],                 # small-10 c: {"n", "max", "after_run", "after_yield"}\n',
     "", "s10"),
    ("r21 the summary line without the retry", R, '"corpses_from": run["source"], "retry": run["retry"]}',
     '"corpses_from": run["source"]}', "s10"),
    ("r22 the summary text without the retry", P, "    if isinstance(r, dict):\n        head = [", "    if False:\n        head = [",
     "s10"),
    ("r23 no label for auto_retry", P, '"api": "按请求", "auto_retry": "自动重试"}', '"api": "按请求"}', "s10"),
    ("r24 auto_retry_after_yield on by default", C, '"auto_retry_after_yield": False}', '"auto_retry_after_yield": True}',
     "s10"),
    ("r25 the config line without it", R,
     '                "auto_retry_after_yield": c["auto_retry_after_yield"],                 # small-10 c (3.2 / 3.4)\n',
     "", "s10"),
    ("r26 every retry counted as the first", R, '        n = (run["retry"] or {}).get("n", 0) + 1', "        n = 1", "s10"),
    ("r27 the yield it follows always Y3", R, '"after_run": retry["run"], "after_yield": retry["kind"]}',
     '"after_run": retry["run"], "after_yield": "Y3"}', "s10"),
    # item c, review-small10-20261211 low 4 (Supervisor msg_0a2247774d4f): a hold drops the pending retry
    ("h1 a hold keeps the pending retry (only its start waits)", R,
     "        r = self._retry_pending(now)\n        self.retry = None\n", "        r = self._retry_pending(now)\n", "s10"),
    ("h2 the hold line without retry_dropped", R,
     '                  retry_dropped=None if r is None else {"n": r["n"], "after_run": r["run"], "after_yield": r["kind"]})',
     "                  retry_dropped=None)", "s10"),
    ("h3 retry_dropped with the switch off too", R,
     '        if r is not None and self.cfg["auto_retry_after_yield"] and r["end_t"] is None:',
     '        if r is not None and r["end_t"] is None:', "s10"),
    ("h4 retry_dropped for a retry whose window is over", R, "        return self._retry_due(now)\n",
     '        return r if self.cfg["auto_retry_after_yield"] else None\n', "s10"),
    ("h5 retry_dropped only while its yield lasts", R, "        return self._retry_due(now)\n", "        return None\n",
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
