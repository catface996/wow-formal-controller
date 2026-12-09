"""Mutation runs for the small batch small-1 (next_small_batch.md items 1-6; item 8, the W6a test gaps, is in
mutations_breath.py). Not a test module (unittest discover only collects test*.py): run it by hand from the project
root,
    python decide/tests/mutations_small1.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: 1 the cast bar's false pushback (Supervisor msg_4671cefcdf99)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

CB = ["decide.tests.test_castbar"]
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
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small1-"))
