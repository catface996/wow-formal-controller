"""Mutation runs for the "guards did not fight back" fix (Supervisor msg_a988fd77cfd8, Gnomeregan 2026-12-11
03:55:28-03:57:03: a 0 % Caverndeep Burrower hit Owentank ~95 s while all five guards idled). Not a test module
(unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_hp0.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: f1 a mob read with hp 0 is alive (decide/trees/shared.py drop_dead, afebd9a); f2 the no-target watch
(decide/notarget.py and its call in decide/runner.py, 7098481); f3 the tank locks an attacker only a member's status
lists (decide/trees/tank.py status_only / hidden_lock / FAR_LOCK row unseen, 081e864). Fix round of
review-guard-hp0-20261211 (Supervisor msg_172a340b7198): f3y a hidden lock gives way the round a mob of the record
fights the party (item 1); f3u the far-lock rows with the status's distance from the member it attacks: in an
instance by id only within 8 yd of that member (hidden_on_member, never G2), on a continent without a position
30 yd and the 4 s wait (unseen after in_instance) (item 2); f3k a status read no later than the round the tank
saw its lock die does not lock that corpse again (read_before_kill, low 1); f3d no "inf yd" in a why (yd_text,
detail 4). Left out as equivalent: f3k taking
c.now for the record's ts (the Sims' records carry ts = the guard's clock); f3
dropping `name in away` from status_only's member check (decide/context.py gives an away member the state "away",
which the state check already leaves out); in decide/notarget.py the same check is pinned by its unit test's fake
context, which does not do that."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

F1 = ["decide.tests.test_shared", "decide.tests.test_party.DeadMobs", "decide.tests.test_flee",
      "decide.tests.test_tank.Marks", "decide.tests.test_second"]
F2 = ["decide.tests.test_notarget"]
F3 = ["decide.tests.test_tank.StatusOnly", "decide.tests.test_tank.FarLock"]
S, N, R, T = "decide/trees/shared.py", "decide/notarget.py", "decide/runner.py", "decide/trees/tank.py"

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
    # f3: the tank locks an attacker only a member's status lists
    ("f3 no hidden lock", T, "        x, why = hidden_lock(c, sleep, ended)", "        x, why = None, ended", F3),
    ("f3 a hidden one before the record's", T,
     '    cands = [y for y in c.mobs if victim(y) and y.get("pos") and usable(c, y, sleep)]\n    if lk:',
     '    cands = [] if status_only(c) else [y for y in c.mobs if victim(y) and y.get("pos") and usable(c, y, sleep)]\n'
     '    if lk:', F3),
    ("f3 a status-only lock not looked up", T, '        elif lk.get("status_only"):\n            x = next(',
     '        elif False:\n            x = next(', F3),
    ("f3 the flag kept once a look shows it", T, '            lk.pop("status_only", None)   # somebody',
     "            pass   # somebody", F3),
    ("f3 seen attackers taken too", T,
     '            if aid is None or a.get("seen") is not False or aid in listed',
     '            if aid is None or aid in listed', F3),
    ("f3 a dead member's attackers", T,
     '        if name in away or not isinstance(rec, dict) or not rec.get("ok") or ind.get("state") != "alive":',
     '        if name in away or not isinstance(rec, dict) or not rec.get("ok"):', F3),
    # left out as equivalent: dropping `name in away` from that line, since decide/context.py gives an away member
    # the state "away" (Context.members), which the state check already leaves out
    ("f3 the server's word on an unlisted one ignored", T,
     ' | {str(k) for k in c.memory.get("dead") or {}}\n', "\n", F3),
    ("f3 a dead status-only lock is only gone", T,
     '(lk.get("status_only") and lk["id"] in (c.memory.get("dead") or {}))', "False", F3),
    ("f3 the farthest", T, '        min(hidden, key=lambda y: (dist(y.get("pos"), me), y["id"]))',
     '        max(hidden, key=lambda y: (dist(y.get("pos"), me), y["id"]))', F3),
    ("f3 not the one it attacks", T, "    x = next((y for y in hidden if y[\"id\"] == cur), None) or \\",
     "    x = None or \\", F3),
    ("f3 no unseen row", T, '    return bool(x.get("status_only")) and not x.get("pos")', "    return False", F3),
    ("f3 unseen also with a position", T, '    return bool(x.get("status_only")) and not x.get("pos")',
     '    return bool(x.get("status_only"))', F3),
    ("f3 unseen every round", T,
     "    if t is not None and c.now - t < ATTACK_REFRESH_S - S.TICK_SLACK_S:\n        return HOLD",
     "    if False:\n        return HOLD", F3),
    ("f3 unseen every 2 s", T, "    if t is not None and c.now - t < ATTACK_REFRESH_S - S.TICK_SLACK_S:",
     "    if t is not None and c.now - t < 2.0 - S.TICK_SLACK_S:", F3),
    ("f3 the unseen row last", T,
     '    ("unseen",        unseen,          wait_unseen),', '    ("unseen_x",      lambda c: False, wait_unseen),', F3),
    # f3 fix round (review-guard-hp0-20261211 item 1, Supervisor msg_172a340b7198 1): a hidden lock gives way at once
    ("f3y a hidden lock kept while a record mob fights", T, '        elif x.get("status_only") and cands:',
     "        elif False:", F3),
    ("f3y out of the statuses: the 3 s wait first", T, '            elif lk.get("status_only") and cands:',
     "            elif False:", F3),
    ("f3y the yield counted as a kill", T,
     '            ended = "hidden_yield"\n        elif not usable(c, x, sleep) and not (lk.get("sheep_only") and sheep_kept(',
     '            ended = "dead"\n        elif not usable(c, x, sleep) and not (lk.get("sheep_only") and sheep_kept(', F3),
    ("f3y an asleep record mob ends it", T, '        elif x.get("status_only") and cands:',
     '        elif x.get("status_only") and any(victim(y) for y in c.mobs):', F3),
    ("f3y after a yield pick_lock, not the mob it attacks", T, '(not lk or ended == "hidden_yield")', "not lk", F3),
    # f3 fix round, item 2 (Supervisor msg_172a340b7198 2): the far-lock rules with the status's distance
    ("f3u G2 takes a hidden lock", T, "    return in_instance(c) and not x.get(\"status_only\") and victim(x)",
     "    return in_instance(c) and victim(x)", F3),
    ("f3u instance 10 yd", T, "HIDDEN_AT_MEMBER_YD = 8.0 ", "HIDDEN_AT_MEMBER_YD = 10.0 ", F3),
    ("f3u instance below 8 yd only", T, "d is not None and d <= HIDDEN_AT_MEMBER_YD and",
     "d is not None and d < HIDDEN_AT_MEMBER_YD and", F3),
    ("f3u instance no distance is near", T, "d is not None and d <= HIDDEN_AT_MEMBER_YD and",
     "(d is None or d <= HIDDEN_AT_MEMBER_YD) and", F3),
    ("f3u instance no walk check", T, " and spot is not None and walk_clear(c, {\"pos\": spot})", "", F3),
    ("f3u instance the lock's own position only", T,
     '    return x.get("pos") or (c.members.get(victim(x)) or {}).get("pos")', '    return x.get("pos")', F3),
    ("f3u hidden_on_member on continents too", T,
     '    if not in_instance(c) or not x.get("status_only"):\n        return False\n    d, spot',
     '    if not x.get("status_only"):\n        return False\n    d, spot', F3),
    ("f3u continents 40 yd", T, "HIDDEN_OPEN_YD = HEALER_REACH_YD ", "HIDDEN_OPEN_YD = 40.0 ", F3),
    ("f3u continents below 30 yd only", T, "    if d is None or d > HIDDEN_OPEN_YD:",
     "    if d is None or d >= HIDDEN_OPEN_YD:", F3),
    ("f3u continents no distance goes", T, "    if d is None or d > HIDDEN_OPEN_YD:",
     "    if d is not None and d > HIDDEN_OPEN_YD:", F3),
    ("f3u continents no 4 s wait", T, "    return HOLD if waited < TANK_WAIT_S - S.TICK_SLACK_S else go_unseen(c)",
     "    return go_unseen(c)", F3),
    ("f3u continents the wait runs on while far", T, '        lk.pop("unseen_wait", None)\n        return HOLD',
     "        return HOLD", F3),
    ("f3u a bool is a distance", T, "    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and",
     "    ok = isinstance(v, (int, float)) and", F3),
    ("f3u a negative distance", T, "and math.isfinite(v) and v >= 0", "and math.isfinite(v)", F3),
    ("f3u the status distance not read", T, '"member_yd": yards(a.get("distance"))', '"member_yd": None', F3),
    ("f3u the unseen row before the instance rows", T,
     '    ("outranked",     outranked_far,   go_outranked),',
     '    ("unseen0",       unseen,          wait_unseen),\n    ("outranked",     outranked_far,   go_outranked),', F3),
    # f3 fix round, low 1 (Supervisor msg_172a340b7198 3): a status read before the kill does not lock the corpse
    ("f3k a stale status locks a kill again", T, "                    or read_before_kill(c, aid, rec):",
     "                    or False:", F3),
    ("f3k a status read in the death round counts", T, '        return record_ts(c) - float(age) <= k["src"]',
     '        return record_ts(c) - float(age) < k["src"]', F3),
    ("f3k a status read after the kill left out too", T, '        return record_ts(c) - float(age) <= k["src"]',
     "        return True", F3),
    ("f3k unknown age: never left out", T, '    return c.now - k["t"] < STATUS_LAG_S', "    return False", F3),
    ("f3k unknown age: always left out", T, '    return c.now - k["t"] < STATUS_LAG_S', "    return True", F3),
    ("f3k 5 s", T, "STATUS_LAG_S = 3.0 ", "STATUS_LAG_S = 5.0 ", F3),
    ("f3k any lock end", T, '    k = (c.memory.get("killed") or {}).get(aid)',
     '    k = next(({"t": e["t"], "src": e["t"]} for e in c.memory.get("lock_ended") or []\n'
     '              if str(e["id"]) == aid), None)', F3),
    ("f3k only the last kill kept", T, 'if c.now - v["t"] <= S.DEAD_FORGET_S}', "if False}", F3),
    # f3 fix round, detail 4: no "inf yd" in a why
    ("f3d inf yd again", T, '    return f"{d:{spec}} yd" if math.isfinite(d) else "no position"',
     '    return f"{d:{spec}} yd"', F3),
    ("f3d the chase without yd_text", T, '"why": f"chase {x[\'name\']} {yd_text(d)}: attack again"}',
     '"why": f"chase {x[\'name\']} {d:.0f} yd: attack again"}', F3),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-hp0-"))
