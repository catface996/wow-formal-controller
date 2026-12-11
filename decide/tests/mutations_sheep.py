"""Mutation runs for Supervisor msg_b282b61c5973 G1 + G2 (the user's rule via msg_15b81ba90095: "当还有被变羊后的怪没有击杀的
时候，不能向下一个目标移动，要把变羊后的怪物也击杀"). Not a test module (unittest discover only collects test*.py): run it by
hand from the project root,
    python decide/tests/mutations_sheep.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: g1 the tank opens on the only sheep left (decide/trees/tank.py sheep_left / sheep_lock / sheep_kept /
sheep_woken, the rule C_fight/sheep_only and the FAR_LOCK row sheep_only; the woken kind and read_all's strip,
decide/marks.py; the mage drops its sheep on woken, decide/trees/mage.py; item 6, no refresh with only the sheep);
g2 longmove and loot+ wait while a live sheep mark exists (longmove/sheep.py SheepWatch: expiry, the read-failure
fallback; longmove/live.py Live.sheep: data/marks only, never data/marks-dry; longmove/engine.py the pause "sheep";
lootplus/runner.py the refusal, the automatic run, the A stop). The fix round of review-sheep-only-20261211
(Supervisor msg_fd7c2db38d93): low 1, the far rows sheep_only / sheep_blocked ask the walk themselves (sheep_walk_ok)
and need the sheep mark still on (sheep_far); low 2, a busy marks file is a read problem for Live.sheep only
(decide/marks.py _read's BUSY, read_all busy=True); nit 3, SWIM_QUIET has "sheep"; nit 5, a farther clear sheep is
taken when the nearest is not clear.
Left out as equivalent: in sheep_blocked, "not sheep_walk_ok" (the row sheep_only before it takes every clear walk);
in sheep_left, "not fighting" (with no fighting mob the candidates are empty anyway); in
sheep_lock_on, the mob id check (the tank never auto-attacks one sheep while another is its only-sheep lock); the
woken mark dropped at fight over (it runs out in FOCUS_S 4 s, and the fight ends FIGHT_CALM_S 3 s after the last sign,
with the lock kept LOCK_GONE_S 3 s out of view before: no test can tell the two apart). Item 6 is guarded twice in
the mage (group_mode needs 2 too, so refresh_sheep never runs with only the sheep): the row "refreshes with only the
sheep left" is killed by the unit test on refresh_wanted (bar_blocked reads it outside group mode)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

T = ["decide.tests.test_tank.SheepOnly", "decide.tests.test_tank.FarLock.test_the_table_order"]
PT = ["decide.tests.test_party.SheepOnlyParty"]
MG = ["decide.tests.test_mage.Control.test_the_tanks_woken_mark_withdraws_its_sheep_at_once",
      "decide.tests.test_mage.Control.test_only_its_sheep_left_no_refresh",
      "decide.tests.test_mage.Control.test_refresh_wanted_needs_another_mob_fighting"]
G1 = T + PT + MG
LM = ["longmove.tests.test_sheep"]
LP = ["lootplus.tests.test_sheep"]
G2 = LM + LP
INF = ["decide.tests.test_infra.BadMarks"]
TK, MK, MA = "decide/trees/tank.py", "decide/marks.py", "decide/trees/mage.py"
SH, LV, EN, LR = "longmove/sheep.py", "longmove/live.py", "longmove/engine.py", "lootplus/runner.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # g1: the case itself (sheep_left)
    ("g1 no only-sheep lock at all", TK,
     "        return (x, why) if x is not None else sheep_lock(c, sleep, ended)", "        return x, why", G1),
    ("g1 a gouge mark does not stop it", TK, '    if c.marked("gouge"):\n        return []\n    fighting =',
     "    if False:\n        return []\n    fighting =", T),
    ("g1 every fighting mob asleep not needed", TK,
     '    if not fighting or any(y["id"] not in sleep for y in fighting) or any(usable(c, y, sleep) for y in status_only(c)):',
     "    if not fighting or any(usable(c, y, sleep) for y in status_only(c)):", T),
    ("g1 a hittable status-only attacker does not stop it", TK,
     '    if not fighting or any(y["id"] not in sleep for y in fighting) or any(usable(c, y, sleep) for y in status_only(c)):',
     '    if not fighting or any(y["id"] not in sleep for y in fighting):', T),
    ("g1 walk_clear not asked (an idle mob near it / on the way)", TK,
     '    ok = [y for y in fighting if y.get("pos") and walk_clear(c, y) and not healer_far_at(c, y["pos"])]',
     '    ok = [y for y in fighting if y.get("pos") and not healer_far_at(c, y["pos"])]', T),
    ("g1 the idle radius 14.5 yd", TK, "PICK_IDLE_YD = 15.0", "PICK_IDLE_YD = 14.5", T),
    ("g1 the idle radius 16 yd", TK, "PICK_IDLE_YD = 15.0", "PICK_IDLE_YD = 16.0", T),
    ("g1 an idle mob 15 yd off itself is not near", TK,
     '    return next((z for z in idle_hostiles(c) if dist(z["pos"], x["pos"]) <= PICK_IDLE_YD), None)',
     '    return next((z for z in idle_hostiles(c) if dist(z["pos"], x["pos"]) < PICK_IDLE_YD), None)', T),
    ("g1 the heal reach not asked", TK,
     '    ok = [y for y in fighting if y.get("pos") and walk_clear(c, y) and not healer_far_at(c, y["pos"])]',
     '    ok = [y for y in fighting if y.get("pos") and walk_clear(c, y)]', T),
    # g1: which sheep
    ("g1 two sheep: the farthest", TK, '    return sorted(ok, key=lambda y: (dist(y["pos"], me), y["id"]))',
     '    return sorted(ok, key=lambda y: (-dist(y["pos"], me), y["id"]))', T),
    ("g1 two sheep as near: the highest id", TK, '    return sorted(ok, key=lambda y: (dist(y["pos"], me), y["id"]))',
     '    return sorted(ok, key=lambda y: (dist(y["pos"], me), [-ord(ch) for ch in y["id"]]))', T),
    ("g1 the lock not marked sheep_only", TK, '    c.memory["lock"]["sheep_only"] = True', "    pass", G1),
    # g1: until it is opened, judged every round (sheep_kept); the end reasons
    ("g1 never judged again", TK,
     '    return bool(lk.get("opened")) or (not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep)))',
     "    return True", T),
    ("g1 a new mob fighting does not end it", TK,
     '    return bool(lk.get("opened")) or (not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep)))',
     '    return bool(lk.get("opened")) or any(y["id"] == x["id"] for y in sheep_left(c, sleep))', T),
    ("g1 the case not judged again (a mob near it later)", TK,
     '    return bool(lk.get("opened")) or (not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep)))',
     '    return bool(lk.get("opened")) or not cands', T),
    ("g1 opened on: still judged every round", TK,
     '    return bool(lk.get("opened")) or (not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep)))',
     '    return not cands and any(y["id"] == x["id"] for y in sheep_left(c, sleep))', T),
    ("g1 a gouge on the opened lock does not end it", TK,
     '    if x["id"] in c.marked("gouge"):\n        return False\n    return bool(lk.get("opened"))',
     '    return bool(lk.get("opened"))', T),
    ("g1 sheep_yield called controlled", TK,
     '            ended = "sheep_yield" if lk.get("sheep_only") and x["id"] not in c.marked("gouge") else "controlled"',
     '            ended = "controlled"', T),
    ("g1 a gouged one ends sheep_yield", TK,
     '            ended = "sheep_yield" if lk.get("sheep_only") and x["id"] not in c.marked("gouge") else "controlled"',
     '            ended = "sheep_yield" if lk.get("sheep_only") else "controlled"', T),
    ("g1 a kept one ends at once (no exception for it)", TK,
     '        elif not usable(c, x, sleep) and not (lk.get("sheep_only") and sheep_kept(c, lk, x, sleep, cands)):',
     "        elif not usable(c, x, sleep):", T),
    # g1: the actions
    ("g1 drop_sheep stops the only-sheep lock", TK,
     '    if until is None or usable(c, {"id": a}, asleep(c)) or sheep_lock_on(c, a):',
     '    if until is None or usable(c, {"id": a}, asleep(c)):', T),
    ("g1 no rule in melee reach", TK, '          Rule("sheep_only", sheep_open_due, open_sheep),  # only sheep left, one in reach: open on it (G1)\n',
     "", T),
    ("g1 the rule in reach again once the tank is on it", TK,
     "    return sheep_lock_on(c) and in_reach(c) and not on_lock(c)", "    return sheep_lock_on(c) and in_reach(c)", T),
    ("g1 no far-lock row", TK,
     '    ("sheep_only",    sheep_go,        go_sheep),          # 只剩被变羊的怪、走过去不惊怪：马上过去打它，副本里也一样\n',
     "", T),
    ("g1 the far row for an opened one too", TK,
     '    return sheep_lock_on(c) and not lk.get("opened") and lock(c)["id"] in asleep(c)',
     '    return sheep_lock_on(c) and lock(c)["id"] in asleep(c)', T),
    # g1, review-sheep-only-20261211 low 1: the far rows ask the walk themselves; the mark still on; sheep_blocked
    ("g1 low 1: the far row does not ask walk_clear", TK, "    return walk_clear(c, lock(c)) and not healer_far(c)",
     "    return not healer_far(c)", T),
    ("g1 low 1: the far row does not ask the heal reach", TK, "    return walk_clear(c, lock(c)) and not healer_far(c)",
     "    return walk_clear(c, lock(c))", T),
    ("g1 low 1: the far row once its sheep mark is gone (awake)", TK,
     '    return sheep_lock_on(c) and not lk.get("opened") and lock(c)["id"] in asleep(c)',
     '    return sheep_lock_on(c) and not lk.get("opened")', T),
    ("g1 low 1: no row sheep_blocked", TK,
     '    ("sheep_blocked", sheep_blocked,   hold),              # 同一只羊，走过去会惊怪（或离治疗太远）：原地等，不发命令\n',
     "", T),
    ("g1 low 1: sheep_blocked walks there", TK, '    ("sheep_blocked", sheep_blocked,   hold),',
     '    ("sheep_blocked", sheep_blocked,   go_sheep),', T),
    # g1, review-sheep-only-20261211 nit 5: the nearest sheep not clear, a farther clear one
    ("g1 nit 5: only the nearest sheep is tried", TK,
     '    return sorted(ok, key=lambda y: (dist(y["pos"], me), y["id"]))',
     '    near = sorted([y for y in fighting if y.get("pos")], key=lambda y: (dist(y["pos"], me), y["id"]))[:1]\n'
     "    return [y for y in near if y in ok]", T),
    # g1: opened, the woken mark, read_all, the mage
    ("g1 opened at any distance", TK,
     '        if not lk.get("opened") and on_lock(c) and c.flags["yd"] <= TAUNT_REACH_YD:',
     '        if not lk.get("opened") and on_lock(c):', T),
    ("g1 opened before its attack is on it", TK,
     '        if not lk.get("opened") and on_lock(c) and c.flags["yd"] <= TAUNT_REACH_YD:',
     '        if not lk.get("opened") and c.flags["yd"] <= TAUNT_REACH_YD:', T),
    ("g1 no woken mark", TK, '            marks["woken"] = {x["id"]: c.now + FOCUS_S}', "            pass", G1),
    ("g1 the woken mark not dropped with the lock", TK,
     '            return\n    marks.pop("woken", None)\n\n\ndef sheep_why', '            return\n\n\ndef sheep_why', T),
    ("g1 the woken mark dropped while behind a pillar", TK,
     '    if why == "kept_out_of_view":\n        return\n    lk, x = c.memory.get("lock") or {}, lock(c)',
     '    lk, x = c.memory.get("lock") or {}, lock(c)', T),
    ("g1 read_all keeps a woken sheep a sheep", MK, "    return awake(out)", "    return out", G1 + ["longmove.tests.test_sheep.LiveSheep"]),
    ("g1 the woken kind unknown (clean drops it)", MK, 'KINDS = ("sheep", "gouge", "stun", "dot", "focus", "woken")',
     'KINDS = ("sheep", "gouge", "stun", "dot", "focus")', G1),
    ("g1 the mage keeps its sheep on a woken mark", MA, '        if k in c.marked("woken"):', "        if False:", PT + MG),
    ("g1 item 6: the mage refreshes with only the sheep left", MA,
     '    return any(o["id"] != k for o in fighting(c))', "    return True", PT + MG),
    # g2: SheepWatch (expiry, the read-failure fallback)
    ("g2 READ_TRIES 2", SH, "READ_TRIES = 3", "READ_TRIES = 2", G2),
    ("g2 READ_TRIES 4", SH, "READ_TRIES = 3", "READ_TRIES = 4", G2),
    ("g2 the last of READ_TRIES no wait", SH, "        unknown = error is not None and not live and self.fails <= self.tries",
     "        unknown = error is not None and not live and self.fails < self.tries", G2),
    ("g2 a read failure never waits", SH, "        unknown = error is not None and not live and self.fails <= self.tries",
     "        unknown = False", G2),
    ("g2 a read failure waits for ever", SH, "        unknown = error is not None and not live and self.fails <= self.tries",
     "        unknown = error is not None and not live", G2),
    ("g2 gave_up one read early", SH, "            gave_up = self.fails == self.tries + 1",
     "            gave_up = self.fails == self.tries", LM),
    ("g2 a failed read forgets the last good sheep", SH,
     "            live = {**{k: v for k, v in self.last.items() if v > now}, **live}", "            live = dict(live)", G2),
    ("g2 the last good sheep kept past their end", SH,
     "            live = {**{k: v for k, v in self.last.items() if v > now}, **live}",
     "            live = {**dict(self.last), **live}", LM),
    ("g2 a file read_all could not use is no failure", SH, "            if problems:\n", "            if False:\n", LM),
    ("g2 expired marks count", SH, "        live = {k: v for k, v in got.items() if v > now}", "        live = dict(got)", G2),
    ("g2 a mark ending now still counts", SH, "        live = {k: v for k, v in got.items() if v > now}",
     "        live = {k: v for k, v in got.items() if v >= now}", LM),
    ("g2 a good read does not end the failure streak", SH, "            self.fails, self.last = 0, dict(live)",
     "            self.last = dict(live)", LM),
    ("g2 read twice in one tick", SH, "        if self.seen_t == now and self.seen is not None:\n            return self.seen",
     "        if False:\n            return self.seen", LM),
    # g2: Live.sheep (data/marks only)
    ("g2 Live reads data/marks-dry too", LV,
     "        got = guard_marks.read_all(now=self.clock(), base=self.marks_dir, problems=problems, busy=True)",
     '        got = guard_marks.read_all(now=self.clock(), base=[self.marks_dir, self.marks_dir.with_name("marks-dry")], '
     "problems=problems, busy=True)", G2),
    ("g2 Live on data/marks-dry", LV, '        self.marks_dir = ROOT / "data" / "marks"   #',
     '        self.marks_dir = ROOT / "data" / "marks-dry"   #', LM),
    ("g2 Live keeps expired marks", LV,
     "        got = guard_marks.read_all(now=self.clock(), base=self.marks_dir, problems=problems, busy=True)",
     "        got = guard_marks.read_all(now=0.0, base=self.marks_dir, problems=problems, busy=True)", G2),
    # g2, review-sheep-only-20261211 low 2: a busy marks file is a read problem for Live.sheep, not for the guards
    ("g2 low 2: Live.sheep takes a busy file as read", LV,
     "        got = guard_marks.read_all(now=self.clock(), base=self.marks_dir, problems=problems, busy=True)",
     "        got = guard_marks.read_all(now=self.clock(), base=self.marks_dir, problems=problems)", G2),
    ("g2 low 2: _read gives a busy file as gone", MK, "    return BUSY\n", "    return None\n", G2 + INF),
    ("g2 low 2: a busy file is a problem for the guards too", MK, "                    if busy and problems is not None:",
     "                    if problems is not None:", INF),
    ("g2 Live hides the unusable files", LV, '        return {"sheep": dict(got.get("sheep") or {}), "problems": problems}',
     '        return {"sheep": dict(got.get("sheep") or {}), "problems": {}}', LM),
    # g2: the walker (longmove/engine.py)
    ("g2 walker: no sheep pause", EN, "        return why if why is not None else self._sheep_reason(now)",
     "        return why", LM),
    ("g2 walker: the sheep before the fight", EN,
     "        why = self._fight_reason(v, mem, seg, now)\n        return why if why is not None else self._sheep_reason(now)",
     "        why = self._sheep_reason(now)\n        return why if why is not None else self._fight_reason(v, mem, seg, now)",
     LM),
    ("g2 walker: no wait while the marks cannot be read", EN, '        if got["unknown"]:\n            return ("sheep",',
     '        if False:\n            return ("sheep",', LM),
    ("g2 walker: on at once after the sheep (no calm)", EN,
     '        if self.wait and self.wait[0] in ("fight", "retreat", "transport", "sheep"):',
     '        if self.wait and self.wait[0] in ("fight", "retreat", "transport"):', LM),
    ("g2 walker: the sheep pause no fight time", EN, 'FIGHT_KEYS = ("fight", "retreat", "sheep")',
     'FIGHT_KEYS = ("fight", "retreat")', LM),
    ("g2 walker: the main halted for a sheep", EN,
     '                if key == "fight" and v.get("travel") not in ("released", "fight") and not main_hit:',
     '                if key in ("fight", "sheep") and v.get("travel") not in ("released", "fight") and not main_hit:', LM),
    ("g2 walker: no sheep_read failed line", EN, '        if got["error"] and got["fails"] == 1:\n            self.log(',
     '        if False:\n            self.log(', LM),
    ("g2 nit 3: the swim text in the sheep pause", EN,
     'SWIM_QUIET = ("fight", "retreat", "rest", "rest_start", "loot", "grace", "transport", "sheep")',
     'SWIM_QUIET = ("fight", "retreat", "rest", "rest_start", "loot", "grace", "transport")', LM),
    ("g2 walker: no sheep_read gave_up line", EN, '        if got["gave_up"]:\n            self.log(',
     '        if False:\n            self.log(', LM),
    # g2: loot+ (lootplus/runner.py)
    ("g2 loot+: the automatic run starts with a sheep", LR,
     "        if self._sheep_why(now):\n            return False", "        if False:\n            return False", LP),
    ("g2 loot+: a request with a sheep accepted", LR,
     '        if self._sheep_why(now):\n            return "sheep"', '        if False:\n            return "sheep"', LP),
    ("g2 loot+: a running run goes on with a sheep", LR, "        sheep = self._sheep_why(now)\n        if sheep:",
     "        sheep = self._sheep_why(now)\n        if False:", LP),
    ("g2 loot+: NeverDestroy closes the sheep read", LR,
     '    READS = ("record", "view", "pace_wait", "mono", "sent_t", "sheep")',
     '    READS = ("record", "view", "pace_wait", "mono", "sent_t")', LP),
    ("g2 loot+: no wait while the marks cannot be read", LR,
     '        if got["unknown"]:\n            return f"读不到变羊标记', '        if False:\n            return f"读不到变羊标记', LP),
    ("g2 loot+: no sheep_read lines", LR, '        if got["error"] and got["fails"] == 1:\n            self._log(',
     '        if False:\n            self._log(', LP),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-sheep-"))
