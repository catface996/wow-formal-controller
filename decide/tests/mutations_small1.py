"""Mutation runs for the small batch small-1 (next_small_batch.md items 1-6; item 8, the W6a test gaps, is in
mutations_breath.py). Not a test module (unittest discover only collects test*.py): run it by hand from the project
root,
    python decide/tests/mutations_small1.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: 1 the cast bar's false pushback (Supervisor msg_4671cefcdf99); 2 follow hysteresis B (msg_1a21e54db47f; an
equivalent mutant left out: FOLLOW_BACK_ROUNDS 1, since FOLLOW_BACK_S > 0 already needs a second round)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

CB = ["decide.tests.test_castbar"]
FF = ["decide.tests.test_follow_flip"]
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
     '        m["follow_lost"] = c.now\n        return {"do": "stop_follow", "why": "no main"}',
     '        return {"do": "stop_follow", "why": "no main"}', FF),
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
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small1-"))
