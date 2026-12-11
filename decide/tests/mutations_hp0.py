"""Mutation runs for the "guards did not fight back" fix (Supervisor msg_a988fd77cfd8, Gnomeregan 2026-12-11
03:55:28-03:57:03: a 0 % Caverndeep Burrower hit Owentank ~95 s while all five guards idled). Not a test module
(unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_hp0.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: f1 a mob read with hp 0 is alive (decide/trees/shared.py drop_dead, afebd9a); f2 the no-target watch
(decide/notarget.py and its call in decide/runner.py, 7098481). F1 and F2 only (branch guard-hp0-f12, Supervisor
msg_172a340b7198 option A); the tank's status-only lock (F3, 081e864) and its rows ship later. f2 "an away member's
attackers" (dropping `name in away` from decide/notarget.py's member check) is pinned by its unit test's fake context,
which, unlike decide/context.py, does not give an away member the state "away"."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

F1 = ["decide.tests.test_shared", "decide.tests.test_party.DeadMobs", "decide.tests.test_flee",
      "decide.tests.test_tank.Marks", "decide.tests.test_second"]
F2 = ["decide.tests.test_notarget"]
S, N, R = "decide/trees/shared.py", "decide/notarget.py", "decide/runner.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # f1: only the server's word makes a mob dead
    ("f1 hp 0 dropped again", S, '    out = {x["id"] for x in c.mobs if x["id"] in dead}',
     '    out = {x["id"] for x in c.mobs if x["id"] in dead or x.get("hp_pct") == 0}', F1),
    ("f1 hp 0 dropped while it attacks nobody (the narrow version)", S,
     '    out = {x["id"] for x in c.mobs if x["id"] in dead}',
     '    out = {x["id"] for x in c.mobs if x["id"] in dead or (x.get("hp_pct") == 0 and not x.get("attacking"))}', F1),
    ("f1 hp 0 dropped while it is on a member", S, '    out = {x["id"] for x in c.mobs if x["id"] in dead}',
     '    out = {x["id"] for x in c.mobs if x["id"] in dead or (x.get("hp_pct") == 0 and x.get("attacking"))}', F1),
    ("f1 the server's word ignored", S, '    out = {x["id"] for x in c.mobs if x["id"] in dead}', "    out = set()", F1),
    ("f1 the server's word never forgotten", S,
     "    for k in [k for k, t in dead.items() if c.now - t > DEAD_FORGET_S]:\n        del dead[k]",
     "    for k in []:\n        del dead[k]", F1),
    # f2: the no-target watch (a log line only)
    ("f2 4 s", N, "WATCH_S = 5.0\n", "WATCH_S = 4.0\n", F2),
    ("f2 6 s", N, "WATCH_S = 5.0\n", "WATCH_S = 6.0\n", F2),
    ("f2 a line every 5 s", N, "EVERY_S = 10.0\n", "EVERY_S = 5.0\n", F2),
    ("f2 a line every 15 s", N, "EVERY_S = 10.0\n", "EVERY_S = 15.0\n", F2),
    ("f2 5 s is not yet", N, "        if age < WATCH_S or", "        if age <= WATCH_S or", F2),
    ("f2 no limit between lines", N, "(self.logged is not None and now - self.logged < EVERY_S)", "False", F2),
    ("f2 any other round clears it", N, "        elif has_target(ctx, actions, tflag):", "        else:", F2),
    ("f2 no round clears it", N, "        elif has_target(ctx, actions, tflag):", "        elif False:", F2),
    ("f2 its own fight not needed", N, '        if not (my.get("combat") or my.get("attacked")) or not att:',
     "        if not att:", F2),
    ("f2 attackers not needed", N, '        if not (my.get("combat") or my.get("attacked")) or not att:',
     '        if not (my.get("combat") or my.get("attacked")):', F2),
    ("f2 combat alone, being hit not enough", N, '        if not (my.get("combat") or my.get("attacked")) or not att:',
     '        if not my.get("combat") or not att:', F2),
    ("f2 the idle node with a target", N, "        if by == node and ctx.flags.get(tflag) is None:",
     "        if by == node:", F2),
    ("f2 the target flag ignored", N, "    if target_flag and ctx.flags.get(target_flag) is not None:\n        return True",
     "    if False:\n        return True", F2),
    ("f2 a cast on a member is a target", N,
     '        if a.get("do") == "cast" and a.get("target") is not None and str(a["target"]) not in party:',
     '        if a.get("do") == "cast" and a.get("target") is not None:', F2),
    ("f2 a cast at a mob is no target", N,
     '        if a.get("do") == "cast" and a.get("target") is not None and str(a["target"]) not in party:',
     "        if False:", F2),
    ("f2 an attack is no target", N, '        if a.get("do") == "attack":\n            return True',
     '        if False:\n            return True', F2),
    ("f2 auto-attack on an unlisted mob", N, "    return att is not None and str(att) in mobs", "    return att is not None",
     F2),
    ("f2 no auto-attack counts", N, "    return att is not None and str(att) in mobs", "    return False", F2),
    ("f2 the second action not looked at", R, '[res["action"], (second or {}).get("action")]', '[res["action"]]', F2),
    ("f2 a dead member's attackers", N,
     '        if ((ctx.members.get(name) or {}).get("state")) != "alive":\n            continue',
     "        if False:\n            continue", F2),
    ("f2 an away member's attackers", N, '        if name in away or not isinstance(m, dict) or not m.get("ok"):',
     '        if not isinstance(m, dict) or not m.get("ok"):', F2),
    ("f2 a mob twice", N, '            if not isinstance(a, dict) or a.get("id") is None or str(a["id"]) in ids:',
     '            if not isinstance(a, dict) or a.get("id") is None:', F2),
    ("f2 dead: drop_dead's flags only", N,
     ' | {str(k) for k in ctx.memory.get("dead") or {}}', "", F2),
    ("f2 the healer watched", N, '    "Owentank": ("Owentank/C_fight/no_target", "lock", "lock_why"),',
     '    "Owentank": ("Owentank/C_fight/no_target", "lock", "lock_why"),\n'
     '    "Owenheal": ("Owenheal/C_fight/C6_nothing", None, None),', F2),
    ("f2 the runner never asks", R, "        idle = self.no_target(ctx if stop is None else None, res, second, now0)",
     "        idle = None", F2),
    ("f2 a gate stop keeps the clock", R,
     "            if ctx is None:\n                self.notarget.reset()\n                return None",
     "            if ctx is None:\n                return None", F2),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-hp0-"))
