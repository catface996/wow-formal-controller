"""Mutation runs for small-11 (Supervisor msg_93d1da71e80d, after 2026-12-10 22:11-22:14 UTC in Silverpine: the swing
between two step points with stale waits; the analyst's osc22 report). Not a test module (unittest discover only
collects test*.py): run it by hand from the project root,
    python longmove/tests/mutations_small11.py [--keep] [NAME ...]
The harness is decide/tests/mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of
the selected mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: A the path index catches up with the main after a data gap (engine.py Walker._caught_up, seg_near,
CARROT_AHEAD_YD); B a data gap pauses the no-progress clock (_wait, _restart_progress, _resumed, _walk); C the stale
wait on the 3rd tick in a row (STALE_TICKS), live.view's own snapshot age and /api/party's last answer; D the
collector's minute summary: gap_ms_max, post_ms_avg / post_ms_max (collector/runner.py).
Fix round (review-small11-20261210), f: the backoff's record freshness by the walker's snapshot_max_age_s too
(live.backoff_fresh, Live.backoff); the record's age checked again after /api/party (Live.view, _record_age) and
the walker's clock read after the view (Walker.tick); snapshot_max_age_s 2-5 s and the walk's record at most
stuck_s - 1 old (config.py, Walker.tick); the look-ahead of _caught_up the longer of CARROT_AHEAD_YD and step_yd
(Walker._carrot). Left out as equivalent in the test world: the walk's limit at stuck_s
itself (the tick before a frozen record is still in the stuck_s + 1.5 s history and lies a step away).
Left out as equivalent: b the gap's seconds as 0 (the same as not moving the clock on: b3); _restart_progress() in the
pause branch (a fight / retreat / transport pause always ends in the rest's _resumed with replan, which restarts the
clock too); a the leg's yards into it as 0 (the same as a4). Not tested on their own (the same pattern as the
group wait's row b2, each needs a data gap right after a rare state): _restart_progress() at the held step's stand
(the collector backing off) and in _plan_walk (a truncated plan's end held for the backoff); D: post_done before
the summary (which minute the summary round's own tail falls in), read_end not cleared at a round's start (only a
round that fails before its reads end). The console's line (heal-guard-app renderer.js roundTiming) is checked by
check.js; heal-guard-app is not in the harness's copy."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

LG = ["longmove.tests.test_gaps"]
CR = ["collector.tests.test_runner.RoundTiming"]
E, L, R = "longmove/engine.py", "longmove/live.py", "collector/runner.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # A: the index catches up (Walker._caught_up)
    ("a1 no catch-up (6669913)", E,
     '        i = self._caught_up(mp, path, w["i"], reach, max(CARROT_AHEAD_YD, self.cfg["step_yd"]))\n',
     '        i = w["i"]\n', LG),
    ("a2 not kept on the leg to path[i]", E, "        for k in (i - 1, i):\n", "        for k in (i,):\n", LG),
    ("a3 not kept on the leg after path[i]", E, "        for k in (i - 1, i):\n", "        for k in (i - 1,):\n", LG),
    ("a4 the 40 yd to the leg's start", E, "            if off <= reach and along + into <= ahead:\n",
     "            if off <= reach:\n", LG),
    ("a5 no 40 yd at all", E, "CARROT_AHEAD_YD = 40.0\n", "CARROT_AHEAD_YD = 1e9\n", LG),
    ("a6 35 yd", E, "CARROT_AHEAD_YD = 40.0\n", "CARROT_AHEAD_YD = 35.0\n", LG),
    ("a7 50 yd", E, "CARROT_AHEAD_YD = 40.0\n", "CARROT_AHEAD_YD = 50.0\n", LG),
    ("a8 10 yd beside a leg counts", E, "            if off <= reach and along + into",
     "            if off <= reach + 4.0 and along + into", LG),
    ("a9 the nearest leg, not the first (the analyst's draft)", E,
     "        along = d3(path[i], path[i + 1])\n"
     "        for j in range(i + 1, len(path) - 1):\n"
     "            if along > ahead:\n"
     "                break\n"
     "            off, into = seg_near(mp, path[j], path[j + 1])\n"
     "            if off <= reach and along + into <= ahead:\n"
     "                return j\n"
     "            along += d3(path[j], path[j + 1])\n"
     "        return i\n",
     "        along, best = d3(path[i], path[i + 1]), None\n"
     "        for j in range(i + 1, len(path) - 1):\n"
     "            if along > ahead:\n"
     "                break\n"
     "            off, into = seg_near(mp, path[j], path[j + 1])\n"
     "            if off <= reach and along + into <= ahead and (best is None or off < best[1]):\n"
     "                best = (j, off)\n"
     "            along += d3(path[j], path[j + 1])\n"
     "        return best[0] if best else i\n", LG),
    ("a10 the leg as a line (no clamp)", E,
     "max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / ll))\n"
     "    return d3(p, [a[i] + ab[i] * f for i in range(3)]), f * math.sqrt(ll)",
     "(sum((p[i] - a[i]) * ab[i] for i in range(3)) / ll)\n"
     "    return d3(p, [a[i] + ab[i] * f for i in range(3)]), f * math.sqrt(ll)", LG),
    # B: a data gap pauses the no-progress clock
    ("b1 a gap restarts the clock (6669913)", E,
     '            if key in GAP_KEYS:\n'
     '                self.w.setdefault("gap_t", self.deps.clock())   # small-11 B: the no-progress clock pauses\n'
     '            else:\n'
     '                self._restart_progress()\n',
     '            self._restart_progress()\n', LG),
    ("b2 another wait leaves the clock", E,
     '            else:\n                self._restart_progress()\n\n    def _restart_progress',
     '            else:\n                pass\n\n    def _restart_progress', LG),
    ("b3 the gap's seconds counted", E, '                w["prog"]["t"] += gap             # small-11 B',
     '                pass             # small-11 B', LG),
    ("b4 the gap not handed on by _resumed", E, "            if gap and not replan and gap_t is not None:\n",
     "            if False:\n", LG),
    ("b5 the gap from its last dark tick", E, '                self.w.setdefault("gap_t", self.deps.clock())',
     '                self.w["gap_t"] = self.deps.clock()', LG),
    # C: stale tolerance, the walker's snapshot age, /api/party's last answer
    ("c1 the wait on the 1st tick (6669913)", E, "STALE_TICKS = 3\n", "STALE_TICKS = 1\n", LG),
    ("c2 the wait on the 2nd tick", E, "STALE_TICKS = 3\n", "STALE_TICKS = 2\n", LG),
    ("c3 the wait on the 4th tick", E, "STALE_TICKS = 3\n", "STALE_TICKS = 4\n", LG),
    ("c4 the count kept over a fresh view", E, "        self.stale_since, self.stale_n = None, 0\n",
     "        self.stale_since = None\n", LG),
    ("c5 the stop 2 s later", E, '            if now - self.stale_since > c["stale_max_s"]:\n',
     '            if now - self.stale_since > c["stale_max_s"] + 2:\n', LG),
    ("c6 live: snapshot.is_stale's 3 s again (6669913)", L,
     '        if age is None or age > self.cfg["snapshot_max_age_s"] or age < -snapshot.FUTURE_S:\n',
     "        if age is None or snapshot.is_stale(rec, self.clock()):\n", LG),
    ("c7 live: no future check", L, " or age < -snapshot.FUTURE_S:\n", ":\n", LG),
    ("c8 live: no reuse (6669913)", L,
     "            party = self._party_again()\n            if party is None:\n                return None\n",
     "            return None\n", LG),
    ("c9 live: the reused answer does not age", L,
     'return dict(party, age_s=float(party["age_s"]) + max(0.0, self.mono() - t))',
     'return dict(party, age_s=float(party["age_s"]))', LG),
    ("c10 live: an ok: false answer kept", L,
     '            if isinstance(party, dict) and party.get("ok") and isinstance(party.get("age_s"), (int, float)):\n',
     "            if isinstance(party, dict):\n", LG),
    ("c11 live: the first answer kept for good", L, "                self.party_last = (party, self.mono())\n",
     "                self.party_last = self.party_last or (party, self.mono())\n", LG),
    # D: the minute summary's round timing
    ("d1 no gap", R, '            self.stats["gap_ms_max"] = max(gap, self.stats["gap_ms_max"] or 0)\n',
     "            pass\n", CR),
    ("d2 the last gap, not the longest", R, 'max(gap, self.stats["gap_ms_max"] or 0)', "gap", CR),
    ("d3 the round's start not kept", R, "        self.last_t0, self.read_end = t0, None\n",
     "        self.read_end = None\n", CR),
    ("d4 post from the round's start", R, "        self.read_end = now\n", "        self.read_end = t0\n", CR),
    ("d5 post_done never called", R, "                self.post_done()\n", "", CR),
    ("d6 post_done counts a round twice", R,
     '            self.stats["post_ms"].append(round((self.clock() - self.read_end) * 1000))\n'
     "            self.read_end = None\n",
     '            self.stats["post_ms"].append(round((self.clock() - self.read_end) * 1000))\n', CR),
    ("d7 gap_ms_max null in a minute without one", R,
     '**({"gap_ms_max": st["gap_ms_max"]} if st["gap_ms_max"] is not None else {}),',
     '"gap_ms_max": st["gap_ms_max"],', CR),
    ("d8 post_ms_avg is the max", R, '{"post_ms_avg": round(sum(post) / len(post)), "post_ms_max": max(post)}',
     '{"post_ms_avg": max(post), "post_ms_max": max(post)}', CR),
    # fix round (review-small11-20261210). Medium: the backoff judges the record by the walker's limit too
    ("f1 the backoff by is_stale's 3 s alone (ea211a4)", L,
     "    return max_age_s is not None and age is not None and -snapshot.FUTURE_S <= age <= max_age_s\n",
     "    return False\n", LG),
    ("f2 Live.backoff without the walker's limit", L,
     '        return backoff_of(self.bo_rec, self.clock(), self.cfg.get("snapshot_max_age_s"))\n',
     "        return backoff_of(self.bo_rec, self.clock())\n", LG),
    ("f3 the backoff: no future bound", L, "-snapshot.FUTURE_S <= age <= max_age_s", "age <= max_age_s", LG),
    ("f4 the backoff: is_stale's standard dropped", L,
     "    if not snapshot.is_stale(rec, now):\n        return True\n    age = snapshot.age_s(rec, now)\n",
     "    age = snapshot.age_s(rec, now)\n", LG),
    # low 1: the record's age once /api/party has answered
    ("f5 live: the age not checked again after /api/party (ea211a4)", L,
     "        if self._record_age(rec) is None:\n            return None\n        return compose(",
     "        return compose(", LG),
    ("f6 the walker's clock before the view (ea211a4)", E,
     "        c = self.cfg\n        v = self.deps.view()\n        now = self.deps.clock()   # review-small11 low 1:",
     "        c, now = self.cfg, self.deps.clock()\n        v = self.deps.view()\n        # review-small11 low 1:", LG),
    # low 3: snapshot_max_age_s 2-5 s, the walk's record at most stuck_s - 1 old
    ("f7 the setting up to 30 s again (ea211a4)", "longmove/config.py", '"snapshot_max_age_s": (5.0, 2.0, 5.0),',
     '"snapshot_max_age_s": (5.0, 2.0, 30.0),', LG),
    ("f8 the setting up to 6 s", "longmove/config.py", '"snapshot_max_age_s": (5.0, 2.0, 5.0),',
     '"snapshot_max_age_s": (5.0, 2.0, 6.0),', LG),
    ("f9 the walk's limit not held below stuck_s (ea211a4)", E,
     '> min(c["snapshot_max_age_s"], c["stuck_s"] - 1.0):\n', '> c["snapshot_max_age_s"]:\n', LG),
    # low 4: the look-ahead the longer of CARROT_AHEAD_YD and step_yd
    ("f10 the look-ahead 40 yd whatever step_yd (ea211a4)", E, 'reach, max(CARROT_AHEAD_YD, self.cfg["step_yd"]))\n',
     "reach, CARROT_AHEAD_YD)\n", LG),
    ("f11 the look-ahead step_yd alone", E, 'reach, max(CARROT_AHEAD_YD, self.cfg["step_yd"]))\n',
     'reach, self.cfg["step_yd"])\n', LG),
    ("f12 the look-ahead by this tick's step", E, 'reach, max(CARROT_AHEAD_YD, self.cfg["step_yd"]))\n',
     "reach, max(CARROT_AHEAD_YD, step))\n", LG),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small11-"))
