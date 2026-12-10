"""W-D danger memory freshness: the mutation check (not a test module: unittest discover does not pick it up).

    python longmove/tests/mutations_danger.py [work dir, default %TEMP%\\wd-fix-mut]

Works on a copy only: the repository this file is in (SRC) is read, never written; the copy (under %TEMP%) is made
afresh, every mutation breaks one line there, runs the danger tests (PYTHONDONTWRITEBYTECODE=1) and is undone in a
finally. Steps: 1. the copy, 2. the baseline (all pass), 3. the new tests on the old code (git show OLD: the code
before W-D) and the fix round's tests on W-D's first version (git show WD), for the record, 4. each mutation: killed
when a test fails, 5. the copy's files are checked to be SRC's again. Exit 1 when a mutation survives or a snippet is
not found exactly once.

Mutations F / S / B: W-D's own (fresh places, dropping the unseen, the brief; cc7b8a1); R: the review's
(review-danger-fresh-20261209); X: the fix round's (review items 1-7, Supervisor msg_fdda1f22866f, msg_6a79c9cf5c7f);
Y: Supervisor msg_2aa2bbba7b6f (only an elite / rare seed mob always counts; POST /plan takes ignore_danger); Z: the
follow-up review's lows 1-4 (review-danger-fresh-followup-20261209, Supervisor msg_63e20558edd1: the seed re-run, the
plan's first-walk note, the notes first, its survivors Z3 / Z4 / Z7)."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]
os.chdir(SRC)                                   # read only (Supervisor msg_b3ad6ef05219: no relative path elsewhere)
TEMP = Path(os.environ["TEMP"]).resolve()
WORK = (Path(sys.argv[1]) if len(sys.argv) > 1 else TEMP / "wd-fix-mut").resolve()
OLD = "27d8975"    # before W-D
WD = "cc7b8a1"     # W-D as reviewed (review-danger-fresh-20261209)

D, E, L, C = "longmove/danger.py", "longmove/engine.py", "longmove/live.py", "longmove/config.py"
H, SEED = "longmove/http.py", "scripts/seed_longmove_danger.py"
CODE = (D, E, L, C, H, SEED)
TESTS = ["longmove.tests.test_danger",
         "longmove.tests.test_engine.Danger", "longmove.tests.test_engine.DangerByKind",
         "longmove.tests.test_engine.DangerNpc", "longmove.tests.test_engine.DangerCapital",
         "longmove.tests.test_engine.DangerFresh", "longmove.tests.test_engine.DangerFreshFix",
         "longmove.tests.test_engine.DirectWalk", "longmove.tests.test_engine.KnownNodes",
         "longmove.tests.test_http.Api.test_plan_start_stop_reach_the_walker",
         "longmove.tests.test_http.Api.test_walk_only_reaches_plan_and_start",
         "longmove.tests.test_http.DangerPlan"]
NEW = ["longmove.tests.test_danger.Fresh", "longmove.tests.test_danger.FreshFix", "longmove.tests.test_danger.LiveView",
       "longmove.tests.test_danger.SeedScript", "longmove.tests.test_engine.DangerFresh",
       "longmove.tests.test_engine.DangerFreshFix", "longmove.tests.test_http.DangerPlan"]
FIX = ["longmove.tests.test_danger.FreshFix", "longmove.tests.test_danger.SeedScript",
       "longmove.tests.test_engine.DangerFreshFix", "longmove.tests.test_http.DangerPlan"]
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")

MUTS = [
    # W-D rule 1: places count danger_fresh_s after they were seen
    ("F1", "fresh", D, "(since is None or always or q[3] >= since)", "(True)"),
    ("F2", "fresh", D, "(since is None or always or q[3] >= since)", "(since is None or always or q[3] > since)"),
    ("F3", "fresh", D, "and (before is None or q[3] < before)]", "and (True)]"),
    ("F4", "fresh", E, "return self.deps.clock() - s if s else None", "return None"),
    ("F5", "fresh", E, "found = self._danger_places(plan, v, main, ignore, short_yd, since=self._fresh_since())",
     "found = self._danger_places(plan, v, main, ignore, short_yd)"),
    ("F6", "fresh", E, "self._danger_capitals(), since=since)", "self._danger_capitals())"),
    ("F7", "fresh", E, "return since if fresh is None else max(since, fresh)", "return since"),
    ("F8", "fresh", C, '"danger_fresh_s": (120.0, 0.0, 86400.0),', '"danger_fresh_s": (0.0, 0.0, 86400.0),'),
    ("F9", "fresh", D, '"fresh_places": sum(1 for q in e["pts"] if since is None or self.always(e) or q[3] >= since),',
     '"fresh_places": len(e["pts"]),'),
    # W-D rule 2: a place a fresh look sees empty is dropped
    ("S1", "seen", E, "            self._forget_unseen(v, now)\n", "            pass\n"),
    ("S2", "seen", E, 'm.get("look_full") is not False', 'm.get("look_full") is True'),
    ("S3", "seen", E, 'm.get("look_ok") is not True or ', ""),
    ("S4", "seen", E, 'now - ts > self.cfg["snapshot_max_age_s"]', "False"),
    # S5 / S6 end with the colon: D''s _start_hold has the same words followed by "or m.get("transport")" (review-
    # small2-20261210 item 4: the shorter snippet was found twice, SNIPPET x2)
    ("S5", "seen", E, 'or m.get("life") != ALIVE or m.get("flying"):', 'or m.get("flying"):'),
    ("S6", "seen", E, 'or m.get("life") != ALIVE or m.get("flying"):', 'or m.get("life") != ALIVE:'),
    ("S7", "seen", E, "yd = min(yd, cap) if cap is not None and cap > 0 else yd", "yd = yd"),
    ("S8", "seen", D, 'if e["map"] != map_ or e["name"].strip().lower() in seen:', 'if e["map"] != map_:'),
    ("S9", "seen", D, "by[0] <= seen_yd:", "by[0] <= 2 * seen_yd:"),
    ("S10", "seen", D, "elif q[3] < ts and by", "elif q[3] <= ts and by"),
    ("S11", "seen", D, "by = min(((d3(q, p), n)", "by = min(((d2(q, p), n)"),
    ("S12", "seen", D, "by = min(((d3(q, p), n)", "by = max(((d3(q, p), n)"),
    ("S13", "seen", D, "if gone and e is not None and self._buried(e, p, t):", "if False:"),
    ("S14", "seen", D, "and t < g[3] for g in", "and t <= g[3] for g in"),
    ("S15", "seen", D, "if near is not None and d2(q, near) < self.merge_yd:\n            before = near[3]",
     "if False:\n            before = near[3]"),
    ("S16", "seen", D, "gone.remove(min(gone, key=lambda g: g[3]))", "gone.pop()"),
    ("S17", "seen", D, 'self.entries[key]["gone"] = gone[-self.points_max:]', "pass"),
    ("S18", "seen", C, '"danger_seen_yd": (60.0, 0.0, 100.0),', '"danger_seen_yd": (30.0, 0.0, 100.0),'),
    ("S19", "seen", L, '"look_ok": m.get("ok") is True,', '"look_ok": True,'),
    ("S20", "seen", L, '"look_full": m.get("look_full") if isinstance(m.get("look_full"), bool) else None}',
     '"look_full": m.get("look_full")}'),
    ("S21", "seen", L, '"range_yd": rec.get("range_yd"),', '"range_yd": None,'),
    # W-D rule 3: the old places only in the brief
    ("B1", "brief", E, 'if h["name"] not in fresh and h["name"] not in {o["name"] for o in out}:',
     'if h["name"] not in {o["name"] for o in out}:'),
    ("B2", "brief", E, '[w for w in plan.get("warnings") or [] if w not in before]', 'list(plan.get("warnings") or [])'),
    ("B3", "brief", E, "                plan = self._with_danger_brief(plan, v, main, ignore, note=refuse_note)\n",
     "                plan = plan\n"),   # small-4 C moved the line (make_plan adds the water note after it)
    ("B4", "brief", E, "plan = self._with_danger_brief(plan, v0, main, ignore, float(stop_short_yd or 0.0))",
     "plan = plan"),
    ("B5", "brief", E, '            if plan.get("danger_old"):\n                refused = dict(',
     '            if False:\n                refused = dict('),
    ("B6", "brief", E, '{o["name"] for o in self.plan.get("danger_old") or []} | {x["name"] for x in hits}',
     '{o["name"] for o in self.plan.get("danger_old") or []}'),
    ("B7", "brief", E, '{o["name"] for o in self.plan.get("danger_old") or []} | {x["name"] for x in hits}',
     '{x["name"] for x in hits}'),
    ("B8", "brief", E, "        self._note_old_path(m, [mp] + path, lv, ign, mp, hits, since)\n", ""),
    ("B9", "brief", E, "if at_main and not from_main and not main_walk:", "if at_main and not main_walk:"),
    ("B10", "brief", E, "short_yd, True, before=since, latest=True):", "short_yd, True, before=since):"),
    ("B11", "brief", E, "self._danger_capitals(), before=since, latest=True) if", "self._danger_capitals(), before=since) if"),
    ("B12", "brief", D, "d, q = max(cand, key=lambda x: x[1][3]) if latest", "d, q = min(cand, key=lambda x: x[1][3]) if latest"),
    ("B13", "brief", D, "self._hit(e, g, r, radius, pts, levels, here, npc_radius, latest)",
     "self._hit(e, g, r, radius, pts, levels, here, npc_radius)"),
    ("B14", "brief", D, 'if s >= 3600 else f"{s / 60:.0f} 分钟"', 'if s > 3600 else f"{s / 60:.0f} 分钟"'),
    ("B15", "brief", D, "现在不挡路（在 {h['at']} 附近，", "现在不挡路（在 {h['at']}，"),
    # the review's (review-danger-fresh-20261209: R1-R3 and R6 survived at cc7b8a1, R5, R7, R8 were killed)
    ("R1", "seen", E, 'viewers.setdefault(m.get("map"), []).append((n, p))', 'viewers.setdefault(0, []).append((n, p))'),
    ("R2", "seen", E, "yd, min(ts, now), keep)]", "yd, now, keep)]"),
    ("R3", "brief", E, 'if not main or (frm and str(frm).strip().lower() != f"char:{main}".lower()):', 'if not main or frm:'),
    ("R5", "seen", D, "if gone and e is not None and self._buried(e, p, t):",
     "if gone and e is not None and self._buried(e, p, now):"),
    ("R6", "brief", E, "if note and not refused else None\n        except Exception as x:",
     "if note and not refused else None\n        except ZeroDivisionError as x:"),
    ("R7", "fresh", E, "self._danger_capitals(), since=since)\n        hits += danger_mod.live_hits",
     "self._danger_capitals(), since=None)\n        hits += danger_mod.live_hits"),
    ("R8", "seen", E, "if not yd or ts is None or now - ts > self.cfg[\"snapshot_max_age_s\"]:",
     "if not yd or ts is None:"),
    # fix round, review 1: an NPC's place of the walk's last 30 s is not dropped
    ("X1", "keep", D, 'if e.get("npc") and keep_npc_since is not None and q[3] >= keep_npc_since:', "if False:"),
    ("X2", "keep", D, 'if e.get("npc") and keep_npc_since is not None', "if keep_npc_since is not None"),
    ("X3", "keep", E, "for d in self.danger.forget_unseen(map_, who, names, yd, min(ts, now), keep)]",
     "for d in self.danger.forget_unseen(map_, who, names, yd, min(ts, now), None)]"),
    ("X4", "keep", E, "keep = self._recent_since(now)", "keep = now"),
    # review 2 / Supervisor msg_fdda1f22866f, msg_6a79c9cf5c7f: guards and the seed's mobs always count
    ("X5", "always", D, 'return "guard" if e.get("guard") else "seed" if e.get("seed") and big_rank(e.get("rank")) else None',
     'return "seed" if e.get("seed") and big_rank(e.get("rank")) else None'),
    ("X6", "always", D, 'return "guard" if e.get("guard") else "seed" if e.get("seed") and big_rank(e.get("rank")) else None',
     'return "guard" if e.get("guard") else None'),
    ("X7", "always", D, "(since is None or always or q[3] >= since)", "(since is None or q[3] >= since)"),
    ("X8", "always", D, "if always and before is not None:\n                continue", "if False:\n                continue"),
    ("X9", "always", D, 'if always and since is not None and h["seen_t"] < since:', "if False:"),
    ("X10", "always", E, "{far}{kept}{more}", "{far}{more}"),
    ("X11", "always", D, "（{ago_text(ago_s)}前见过；{kind}看到过就一直拦）", "（{kind}看到过就一直拦）"),
    ("X12", "always", D, 'if e.get("seed") is True or seeded(e["name"]):', 'if e.get("seed") is True:'),
    ("X13", "always", D, 'if e.get("seed") is True or seeded(e["name"]):', 'if seeded(e["name"]):'),
    ("X14", "always", D, '(seed or seeded(e["name"])) and e.get("seed") is not True',
     '(seeded(e["name"])) and e.get("seed") is not True'),
    ("X15", "always", SEED, '        mem.entries[k]["seed"] = True', "        pass"),
    ("X16", "always", D, "(\"Mor'Ladim\", \"Sky Shadow\",", "(\"Sky Shadow\","),
    ("X17", "always", D, '"seed": bool(e.get("seed")), "always": self.always(e),', ""),
    ("X18", "always", D, "if since is None or self.always(e) or q[3] >= since", "if since is None or q[3] >= since"),
    # Supervisor msg_fdda1f22866f 3: POST /plan says a start would be refused
    ("X19", "note", E, "refused = self._danger_start(plan, v, main, ignore, short_yd) if note else None", "refused = None"),
    ("X20", "note", E, 'before.append(plan["would_refuse"].get("text"))', "pass"),
    ("X21", "note", E, 'out["would_refuse"] = {"text": say, "danger": refused["danger"]}', "pass"),
    ("X22", "note", E, "plan = self._with_danger_brief(plan, v, main, ignore, note=refuse_note)",
     "plan = self._with_danger_brief(plan, v, main, ignore, note=False)"),
    ("X23", "note", H, "refuse_note=True, **wo,", "**wo,"),
    ("X24", "note", E, '("按现在的危险记忆，出发会被拒（"', '("出发会被拒（"'),
    ("X25", "note", E, 'refused["error"].removeprefix("没有出发：") + "）") if refused', 'refused["error"] + "）") if refused'),
    # review 3: danger_fresh_s 0 and danger_seen_yd 0 are the way before W-D
    ("X26", "rollback", E, 'gone=bool(self.cfg["danger_seen_yd"])):', "gone=True):"),
    ("X27", "rollback", D, "if gone and e is not None and self._buried(e, p, t):",
     "if e is not None and self._buried(e, p, t):"),
    # review 4: one danger_dropped line for a place dropped again soon after
    ("X28", "quiet", E, 'if d["again_s"] is None or d["again_s"] >= DANGER_DROP_QUIET_S:', "if True:"),
    ("X29", "quiet", E, "DANGER_DROP_QUIET_S = 300.0", "DANGER_DROP_QUIET_S = 30.0"),
    ("X30", "quiet", D, "            near[3] = max(near[3], ts)\n            return before",
     "            near[3] = max(near[3], ts)\n            return None"),
    # review 5: one view, the memory under danger_lock
    ("X31", "lock", E, "plan = self._make_plan(v, to, frm, avoid=avoid, walk_only=walk_only, allow=allow)",
     "plan = self._make_plan(self.deps.view(), to, frm, avoid=avoid, walk_only=walk_only, allow=allow)"),
    ("X32", "lock", E, "            with self.danger_lock:\n                plan = self._with_danger_brief(",
     "            if True:\n                plan = self._with_danger_brief("),
    ("X33", "lock", E, "        with self.danger_lock:          # read outside the service's lock (http.py)",
     "        if True:"),
    ("X34", "lock", E, "            with self.danger_lock:     # the record's mobs carry no",
     "            if True:     # the record's mobs carry no"),
    ("X35", "lock", E, "            with self.danger_lock:\n                for m, mobs in got.items():",
     "            if True:\n                for m, mobs in got.items():"),
    ("X36", "lock", E, "        with self.danger_lock:\n            dropped = [", "        if True:\n            dropped = ["),
    # review 7: the brief's latest place is one the rules take
    ("X37", "latest", D, "d, q = max(cand, key=lambda x: x[1][3]) if latest else min(cand, key=lambda x: x[0])",
     "d, q = min(cand, key=lambda x: x[0])"),
    # Supervisor msg_2aa2bbba7b6f: only an elite / rare / boss mob of the seed counts however old
    ("Y1", "seed-rank", D, '"seed" if e.get("seed") and big_rank(e.get("rank")) else None', '"seed" if e.get("seed") else None'),
    ("Y2", "seed-rank", D, 'return str(rank or "").lower() in BIG_RANKS', 'return str(rank or "") in BIG_RANKS'),
    ("Y3", "seed-rank", D, 'BIG_RANKS = frozenset({"elite", "rare", "rare_elite", "rareelite", "boss", "worldboss"})',
     'BIG_RANKS = frozenset({"elite", "rare", "rare_elite", "rareelite", "boss", "worldboss", "normal"})'),
    # Supervisor msg_2aa2bbba7b6f: POST /plan takes ignore_danger, the note leaves those mobs out
    ("Y4", "plan-ignore", H, 'ignore = req.get("ignore_danger")   # start, and plan',
     'ignore = req.get("ignore_danger") if path.endswith("/start") else None  #'),
    ("Y5", "plan-ignore", H, '**({"ignore_danger": [x.strip() for x in ignore]}\n'
     '                                                           if ignore else {}),\n', ""),   # small-4 C: ignore_water after it
    ("Y6", "plan-ignore", E, "plan = self._with_danger_brief(plan, v, main, ignore, note=refuse_note)",
     "plan = self._with_danger_brief(plan, v, main, note=refuse_note)"),
    ("Y7", "plan-ignore", E, "            ignore = [str(x) for x in ignore_danger or []]\n            with self.danger_lock:",
     "            ignore = []\n            with self.danger_lock:"),
    ("X38", "latest", D, 'h = max(found, key=lambda h: h["seen_t"]) if latest else min(found, key=lambda h: h["yd"])',
     'h = min(found, key=lambda h: h["yd"])'),
    # review-danger-fresh-followup-20261209 (small batch item 4, Supervisor msg_63e20558edd1): low 1 the seed flag only
    # for the seed's new entries and SEED_NAMES; low 2 option a: the plan's note on the walk from the main; low 3 the
    # notes first; low 4 the review's survivors Z3, Z4, Z7. Left out as equivalent: the end check also for main_walk
    # and main_walk also for the other walks (a hit there makes _danger_start refuse, and then no first-walk note)
    ("Z1", "seed-rerun", SEED, "    new = [k for k in mem.entries if k not in before]", "    new = list(mem.entries)"),
    ("Z1b", "seed-rerun", SEED, "    before = set(mem.entries)", "    before = set()"),
    ("Z2", "first-walk", E, "stop = self._danger_first_walk(plan, v, main, ignore, short_yd) if note and not refused else None",
     "stop = None"),
    ("Z2b", "first-walk", E, "stop = self._danger_first_walk(plan, v, main, ignore, short_yd) if note and not refused else None",
     "stop = self._danger_first_walk(plan, v, main, ignore, short_yd) if note else None"),
    ("Z2c", "first-walk", E, 'before.append(plan["would_stop"].get("text"))', "pass"),
    ("Z2d", "first-walk", E, 'out["would_stop"] = {"text": halt, "danger": stop[1]}', "pass"),
    ("Z2e", "first-walk", E, "found = self._danger_places(plan, v, main, ignore, short_yd, main_walk=True, since=self._fresh_since())",
     "found = self._danger_places(plan, v, main, ignore, short_yd, main_walk=True)"),
    ("Z2f", "first-walk", E, "found = self._danger_places(plan, v, main, ignore, short_yd, main_walk=True, since=self._fresh_since())",
     "found = self._danger_places(plan, v, main, (), short_yd, main_walk=True, since=self._fresh_since())"),
    ("Z3", "quiet-dirty", E,
     '        for d in dropped:\n            self.danger_dirty = True\n'
     '            if d["again_s"] is None or d["again_s"] >= DANGER_DROP_QUIET_S:\n',
     '        for d in dropped:\n'
     '            if d["again_s"] is None or d["again_s"] >= DANGER_DROP_QUIET_S:\n                self.danger_dirty = True\n'),
    ("Z4", "full-look", E, '        names = [x.get("name") for x in v.get("mobs") or [] if isinstance(x, dict) and x.get("name")]\n'
     '        keep = self._recent_since(now)',
     '        if any(isinstance(m, dict) and m.get("look_full") is True for m in (v.get("members") or {}).values()):\n'
     '            return\n'
     '        names = [x.get("name") for x in v.get("mobs") or [] if isinstance(x, dict) and x.get("name")]\n'
     '        keep = self._recent_since(now)'),
    ("Z7", "note-first", E, "        out = dict(plan, warnings=[x for x in (say, halt) if x]\n"
     "                   + [w for w in plan.get(\"warnings\") or [] if w not in before] + [o[\"text\"] for o in old])",
     "        out = dict(plan, warnings=[w for w in plan.get(\"warnings\") or [] if w not in before]\n"
     "                   + [x for x in (say, halt) if x] + [o[\"text\"] for o in old])"),
]


def run(tests, verbose=False):
    p = subprocess.run([sys.executable, "-m", "unittest", *(["-v"] if verbose else []), *tests], cwd=WORK, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = re.findall(r"^(?:FAIL|ERROR): (\S+) \(([^)]+)\)", p.stderr, re.M)
    ran = re.search(r"Ran (\d+) tests?", p.stderr)
    return p.returncode, [c.replace("longmove.tests.", "") for _t, c in bad], int(ran.group(1)) if ran else 0, p.stderr


def git_show(rev, f):
    return subprocess.run(["git", "-C", str(SRC), "show", f"{rev}:{f}"], capture_output=True, check=True).stdout


def copy():
    """WORK afresh from SRC (its files as they are now, committed or not), never anywhere but under %TEMP%."""
    assert WORK.is_relative_to(TEMP) and WORK != TEMP, WORK
    assert not WORK.is_relative_to(SRC) and "wow-formal-control" not in str(WORK).lower(), WORK
    if WORK.exists():
        shutil.rmtree(WORK)
    shutil.copytree(SRC, WORK, ignore=shutil.ignore_patterns(".git", "__pycache__", "logs"))


def on_code(rev, tests):
    """tests on rev's code (the test files stay the new ones) -> (ran, failing, passing)."""
    keep = {f: (WORK / f).read_bytes() for f in CODE}
    try:
        for f in CODE:
            (WORK / f).write_bytes(git_show(rev, f))
        _rc, bad, n, err = run(tests, verbose=True)
        every = {c.replace("longmove.tests.", "") for c in re.findall(r"^\w+ \(([\w.]+)\)", err, re.M)}
        return n, bad, sorted(every - set(bad))
    finally:
        for f, b in keep.items():
            (WORK / f).write_bytes(b)


def main():
    copy()
    os.chdir(WORK)
    rc, bad, n, err = run(TESTS)
    print(f"baseline: rc={rc} ran={n} failing={bad}")
    if rc:
        print(err[-3000:])
        return 1
    n, bad, good = on_code(OLD, NEW)
    print(f"the new tests on {OLD} (before W-D): ran={n} failing={len(bad)}; passing: {good}")
    n, bad, good = on_code(WD, FIX)
    print(f"the fix round's tests on {WD} (W-D as reviewed): ran={n} failing={len(bad)}; passing: {good}")
    rows = []
    for mid, rule, f, old, new in MUTS:
        path = WORK / f
        orig = path.read_bytes()
        text = orig.decode("utf-8")
        if text.count(old) != 1:
            rows.append((mid, rule, f, f"SNIPPET x{text.count(old)}", []))
            continue
        try:
            path.write_bytes(text.replace(old, new).encode("utf-8"))
            rc, bad, n, err = run(TESTS)
            import_error = "ImportError" in err or "SyntaxError" in err
            rows.append((mid, rule, f, ("killed (import)" if import_error else "killed") if rc else "SURVIVED", bad))
        finally:
            path.write_bytes(orig)
    for f in CODE:                                         # restored exactly
        assert (WORK / f).read_bytes() == (SRC / f).read_bytes(), f
    for mid, rule, f, res, bad in rows:
        print(f"{mid}\t{rule}\t{f}\t{res}\t{len(bad)}\t{', '.join(bad[:3])}")
    rc, bad, n, _err = run(TESTS)
    print(f"after: rc={rc} ran={n}")
    left = [r for r in rows if not r[3].startswith("killed")]
    print(f"{len(rows) - len(left)} of {len(rows)} killed" + (f"; not: {[r[0] for r in left]}" if left else ""))
    return 1 if left or rc else 0


if __name__ == "__main__":
    sys.exit(main())
