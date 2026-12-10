"""Mutation runs for the small batch small-1 (next_small_batch.md items 1-6; item 8, the W6a test gaps, is in
mutations_breath.py). Not a test module (unittest discover only collects test*.py): run it by hand from the project
root,
    python decide/tests/mutations_small1.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: 1 the cast bar's false pushback (Supervisor msg_4671cefcdf99); 2 follow hysteresis B (msg_1a21e54db47f; an
equivalent mutant left out: FOLLOW_BACK_ROUNDS 1, since FOLLOW_BACK_S > 0 already needs a second round); 3 the
position-flip alert D (same message; left out as equivalent: dropping "len(ch) < CHANGES" while CHANGES is 2, since
one change cannot go back); 5 the bounded_run test (a test fix: what it still pins of longmove/live.py bounded_run);
6 snapshot.write's default retries (review-lootplus-p0-followup-20261209 low 1). Item 4's mutations are in
longmove/tests/mutations_danger.py (Z1-Z7).
The fix round for review-small1-20261210: f1 its item 1 (a main there, only not read this round, starts no wait;
left out as equivalent: dropping `main["name"] == c.name` from the follow_lost condition, since no healer or mage is
in the lead chain, so b_follow never has itself as the main), r4-r6 its low 3 (the reviewer's survivors), f2 its
issue 2 (Supervisor msg_69aed679c9ad a: a flip only when the other map was held at most STAY_MAX_S 5 s)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

CB = ["decide.tests.test_castbar"]
FF = ["decide.tests.test_follow_flip"]
CM = ["common.tests.test_flips"]
BR = ["longmove.tests.test_http.Live.test_bounded_run_passes_the_body_file_and_stops_at_the_limit_even_with_a_grandchild"]
PI = ["collector.tests.test_party_items"]
FL = "common/flips.py"
S = "decide/trees/shared.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item 1: a pushback up to the reading's look latency + 0.1 s is latency
    ("i1 the latency not counted (0.2 s as before)", S, 'if end > b["until"] + bar_slack(lag) and b["until"] < b["max"]:',
     'if end > b["until"] + BAR_PUSH_MIN_S and b["until"] < b["max"]:', CB),
    ("i1 no 0.2 s floor", S, "return BAR_PUSH_MIN_S if lag is None else max(BAR_PUSH_MIN_S, lag + BAR_LAG_PAD_S)",
     "return BAR_PUSH_MIN_S if lag is None else lag + BAR_LAG_PAD_S", CB),
    ("i1 no 0.1 s pad", S, "return BAR_PUSH_MIN_S if lag is None else max(BAR_PUSH_MIN_S, lag + BAR_LAG_PAD_S)",
     "return BAR_PUSH_MIN_S if lag is None else max(BAR_PUSH_MIN_S, lag)", CB),
    ("i1 pad 0.2 s", S, "BAR_LAG_PAD_S = 0.1 ", "BAR_LAG_PAD_S = 0.2 ", CB),
    ("i1 latency from the decision time", S, "    return max(0.0, float(at) - float(ts))",
     "    return max(0.0, c.now - float(at))", CB),
    ("i1 a negative latency kept", S, "    return max(0.0, float(at) - float(ts))", "    return float(at) - float(ts)", CB),
    ("i1 no source.ts counts as 0", S, "    if not _num(ts) or not _num(at):\n        return None",
     "    if not _num(ts) or not _num(at):\n        return 0.0", CB),
    # item 2: after a "no main" stop_follow, a follow only once the main has been here 2 rounds and 1.5 s
    ("i2 no wait after a no-main stop", S, '    if not f and "follow_lost" in m:', '    if False and "follow_lost" in m:', FF),
    ("i2 the no-main stop not remembered", S,
     '        if not main or main["name"] == c.name:\n            m["follow_lost"] = c.now',
     '        if False:\n            m["follow_lost"] = c.now', FF),
    ("i2 three rounds", S, "FOLLOW_BACK_ROUNDS, FOLLOW_BACK_S = 2, 1.5", "FOLLOW_BACK_ROUNDS, FOLLOW_BACK_S = 3, 1.5", FF),
    ("i2 1 s is enough", S, "FOLLOW_BACK_ROUNDS, FOLLOW_BACK_S = 2, 1.5", "FOLLOW_BACK_ROUNDS, FOLLOW_BACK_S = 2, 1.0", FF),
    ("i2 more than 1.5 s", S, 'and c.now - run["since"] >= FOLLOW_BACK_S)', 'and c.now - run["since"] > FOLLOW_BACK_S)', FF),
    ("i2 the second pass counts as a round", S, '    if run and c.now <= run["t"]:\n        return run',
     '    if run and c.now < run["t"]:\n        return run', FF),
    ("i2 a round without the main keeps the run", S,
     '        m.pop("main_run", None)\n        return None\n    if not run or run["id"] != main["id"]:',
     '        return None\n    if not run or run["id"] != main["id"]:', FF),
    ("i2 another main keeps the run", S, '    if not run or run["id"] != main["id"]:\n        run = m["main_run"]',
     '    if not run:\n        run = m["main_run"]', FF),
    ("i2 the wait kept after the follow", S, '        m.pop("follow_lost")\n', "        pass\n", FF),
    ("i2 the healer does not track", "decide/trees/healer.py", "    S.main_track(c)  # the main's run", "    # the main's run", FF),
    ("i2 the mage does not track", "decide/trees/mage.py", "    S.main_track(c)  # the main's run", "    # the main's run", FF),
    # review-small1-20261210 item 1: a main that is there, only not read this round, starts no wait
    ("f1 an unread main starts the wait", S, '        if not main or main["name"] == c.name:\n            m["follow_lost"]',
     '        if True:\n            m["follow_lost"]', FF),
    ("f1 an unread round ends the run", S,
     '    if run and main and not main.get("pos") and run["id"] == main["id"]:\n        return run',
     '    if False:\n        return run', FF),
    ("f1 an unread round counts", S,
     '    if run and main and not main.get("pos") and run["id"] == main["id"]:\n        return run',
     '    if run and main and not main.get("pos") and run["id"] == main["id"]:\n        run["n"] += 1\n        return run', FF),
    ("f1 another unread main keeps the run", S,
     '    if run and main and not main.get("pos") and run["id"] == main["id"]:', '    if run and main and not main.get("pos"):', FF),
    # review-small1-20261210 low 3: the reviewer's survivors r4, r5, r6
    ("r4 a no-main round without a follow also waits", S,
     '        if not f:\n            return HOLD\n        if not main or main["name"] == c.name:\n            m["follow_lost"] = c.now',
     '        if not main or main["name"] == c.name:\n            m["follow_lost"] = c.now\n        if not f:\n            return HOLD',
     FF),
    ("r5 the wait also with the follow on", S, '    if not f and "follow_lost" in m:', '    if "follow_lost" in m:', FF),
    ("r6 back only to the window's first map", FL, "back = back or (to in left and", "back = back or (to == ch[0][1] and to in left and",
     CM),
    # review-small1-20261210 issue 2, Supervisor msg_69aed679c9ad a): the other map held at most 5 s
    ("f2 no stay limit", FL, "back = back or (to in left and t - left[to] <= STAY_MAX_S)", "back = back or (to in left)", CM),
    ("f2 a 5 s stay is not a flip", FL, "t - left[to] <= STAY_MAX_S)", "t - left[to] < STAY_MAX_S)", CM),
    ("f2 10 s", FL, "STAY_MAX_S = 5.0 ", "STAY_MAX_S = 10.0 ", CM),
    ("f2 4 s", FL, "STAY_MAX_S = 5.0 ", "STAY_MAX_S = 4.0 ", CM),
    ("f2 the stay from the first time it left", FL, "                left[frm] = t\n",
     "                left.setdefault(frm, t)\n", CM),
    ("f2 the stay from the window's first change", FL, "t - left[to] <= STAY_MAX_S)", "t - ch[0][0] <= STAY_MAX_S)", CM),
    # item 3: one map_flip line an episode in module 2 (common/flips.py)
    ("i3 three changes", FL, "CHANGES = 2\n", "CHANGES = 3\n", CM),
    ("i3 any two changes (no back and forth)", FL, "            if not back:\n                continue",
     "            if False:\n                continue", CM),
    ("i3 the window's end left out", FL, "if ts - c[0] <= WINDOW_S]", "if ts - c[0] < WINDOW_S]", CM),
    ("i3 the window never pruned", FL, "ch = [c for c in self.changes.get(name, []) if ts - c[0] <= WINDOW_S]",
     "ch = list(self.changes.get(name, []))", CM),
    ("i3 a line every round", FL, "            if name in self.on or len(ch) < CHANGES:",
     "            if len(ch) < CHANGES:", CM),
    ("i3 the episode never ends", FL, "                self.on.discard(name)       # WINDOW_S",
     "                pass       # WINDOW_S", CM),
    ("i3 a missing map counts", FL, "            if mp is not None:\n                was", "            if True:\n                was", CM),
    ("i3 the line not logged", "common/runner.py", '+ (res.get("flip_lines") or []) + (res.get("retreat_lines")',
     '+ (res.get("retreat_lines")', CM),
    ("i3 a failure does not start over", "common/pipeline.py",
     '            failed["map_flip"] = failure(e)\n            self.flips = flips.MapFlips()\n',
     '            failed["map_flip"] = failure(e)\n', CM),
    # item 5: the bounded_run test (a test fix): it still pins what bounded_run does with the body file
    ("i5 the body file left behind", "longmove/live.py", "            os.unlink(path)\n", "            pass\n", BR),
    ("i5 the body file not UTF-8", "longmove/live.py", '            f.write(body.encode("utf-8"))',
     '            f.write(body.encode("cp1252", "replace"))', BR),
    # item 6: snapshot.write's default retries (review-lootplus-p0-followup-20261209 low 1; its survivor N23 first)
    ("i6 N23 the default one try", "collector/snapshot.py", "def write(rec, path=SNAPSHOT, tries=6):",
     "def write(rec, path=SNAPSHOT, tries=1):", PI),
    ("i6 the default five tries", "collector/snapshot.py", "def write(rec, path=SNAPSHOT, tries=6):",
     "def write(rec, path=SNAPSHOT, tries=5):", PI),
    ("i6 a flat sleep", "collector/snapshot.py", "time.sleep(0.03 * (i + 1))", "time.sleep(0.03)", PI),
    ("i6 the temp file kept after a failure", "collector/snapshot.py", "        tmp.unlink(missing_ok=True)",
     "        pass", PI),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small1-"))
