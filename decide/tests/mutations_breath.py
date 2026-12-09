"""Mutation runs for the drowning fixes W1-W3 / W5 fix round (reviews/review-breath-w1-w5-20261209.md: 3 medium, 6
low) and its post-approval round (reviews/review-breath-w1-w5-followup-20261209.md: lows 1, 2, 3, 5). Not a test
module (unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_breath.py [--keep] [NAME ...]
It copies the tracked files of this working tree (git ls-files, as they are on disk; heal-guard-app left out) to a
fresh folder under %TEMP%, runs the test modules of the selected mutations once on the unmutated copy (the baseline:
any failure there stops the run with exit code 2 before any mutation, as every mutation would otherwise show "killed";
review-breath-w1-w5-followup-20261209 low 5), then for each mutation alone: changes one line (or block) in the copy,
runs the named test modules there in a subprocess with PYTHONDONTWRITEBYTECODE=1, and puts the file back (finally). A
mutation is killed when the run fails. At the end: the table, how many were killed, how many __pycache__ folders the
copy has (0 expected), and the copy is deleted (--keep keeps it). NAME: run only the mutations with these names. Exit
code 0 when the baseline passed and every mutation that applied was killed.

Each "fix" mutation breaks one line of one change of the fix round (the item numbers of the review); the "survivor"
ones are the 8 of the review's 31 that no test killed on 3f4d9e6 (its %TEMP%/rev-breath-w/mutate.py), here against the
new code. The "low" ones break the post-approval changes (the follow-up review's lows 1-3); "survivor2" are the 4 of
the follow-up review's own 8 (its mutate_extra.py) that no test killed on 27f8c11 (the fifth of them, "a resume keeps
water_air", is the low 1 fix itself: "low1 a resume clears water_air again" is its reverse)."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
D = ["decide.tests.test_breath", "decide.tests.test_paladin", "decide.tests.test_shared_follow",
     "decide.tests.test_follow_resend", "decide.tests.test_second", "decide.tests.test_travel"]
LE = ["longmove.tests.test_engine"]
LH = ["longmove.tests.test_engine", "longmove.tests.test_http"]
B, S = "decide/trees/breath.py", "decide/trees/shared.py"
E, V = "longmove/engine.py", "longmove/live.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item 1: the main's place and its own dry points are two ways in turn
    ("fix1 shore_own way dropped", B, 'WAYS = ("up", "air", "shore_main", "shore_own")',
     'WAYS = ("up", "air", "shore_main")', D),
    ("fix1 own dry point before the main", B, 'WAYS = ("up", "air", "shore_main", "shore_own")',
     'WAYS = ("up", "air", "shore_own", "shore_main")', D),
    ("fix1 shore_own answers the main's place", B, "    return shore_own(c, pos)\n", "    return shore_main(c, pos)\n", D),
    # item 2: no follow after a surfacing until out of the water with the bar gone or full
    ("fix2 no follow wait set", B, '            wait = bool(ep.get("unfollowed")) and not _dry_again(c, r)',
     "            wait = False", D),
    ("fix2 b_follow ignores the wait", S, "    if after:\n        if d <= FOLLOW_MAX_YD", "    if False:\n        if d <= FOLLOW_MAX_YD", D),
    ("fix2 walks to a main without air", S, 'if d <= FOLLOW_MAX_YD or breath.drains(c, main["name"]):',
     "if d <= FOLLOW_MAX_YD:", D),
    ("fix2 dry while still swimming", B, '    return c.me.get("swimming") is False and (r is None or',
     "    return (r is None or", D),
    ("fix2 a full bar is not dry", B, 'and r["raw_s"] >= float(r["max_s"])))', 'and r["raw_s"] > float(r["max_s"])))', D),
    ("fix2 longmove follows the just surfaced", E, "                if n not in self.surfaced:",
     "                if True:", LE),
    ("fix2 longmove: no walk to the main", E, "                elif main_ok and self._air_walk_due(",
     "                elif False and self._air_walk_due(", LE),
    ("fix2 longmove dry while swimming", E, '    if not isinstance(m, dict) or m.get("swimming"):',
     "    if not isinstance(m, dict):", LE),
    # item 3: the main short of air goes back to its last point with air; the second dive stops
    ("fix3 the main stops in the water", E, "                to = self._main_air_point(mm, mp)", "                to = None",
     LE),
    ("fix3 no water_air_yd limit", E, 'return list(a["pos"]) if 2.0 < d <= self.cfg["water_air_yd"] else None',
     'return list(a["pos"]) if 2.0 < d else None', LE),
    ("fix3 an air point of another map", E,
     'if not a or mm.get("map") is None or a.get("map") != mm.get("map"):', "if not a:", LE),
    ("fix3 the air point is where it stands now", E, "            seen = [x for x in tr if x[0] <= ts - age]",
     "            seen = list(tr)", LE),
    ("fix3 dives never stop", E, '                if n_dive >= c["water_dives_max"]:', "                if False:", LE),
    ("fix3 a far dive still counts on", E,
     'n_dive = dive["n"] + 1 if dive and d3(dive["at"], mp) <= c["stuck_reset_yd"] else 1',
     'n_dive = dive["n"] + 1 if dive else 1', LE),
    ("fix3 the stop halts in the water", E, "                                      halt_at=to, air_from=mp)",
     "                                      halt_at=None, air_from=mp)", LE),
    ("fix3(a) follows during the water wait", E, "        if wet:\n            if w.get(\"water_since\") is None:",
     "        if wet:\n            self._follow(mem, mp, now)\n            if w.get(\"water_since\") is None:", LE),
    # items 4, 5, 7, 8 (low)
    ("fix4 a fight keeps the water timer", E, '            self.w["water_since"] = None\n', "            pass\n", LE),
    ("fix5 the straggler timer counts the water wait", E,
     "                self.far_since = None               # the straggler timer does not count the water wait (item 5): it\n",
     "                pass\n", LE),
    ("fix7 an old status counts", E, "    if age is None or age + extra_s > max_age_s:", "    if age is None:", LE),
    ("fix7 the view's age ignored", E, '        self.view_age_s = max(0.0, now - num(v.get("ts"), now))',
     "        self.view_age_s = 0.0", LE),
    ("fix7 member_view drops the status age", V, '            "status_age_s": m.get("status_age_s"),',
     '            "status_age_s": 0.0,', LH),
    ("fix8 a dry point without its map", B,
     'or age is None or age > DRY_FRESH_S or mp is None:', "or age is None or age > DRY_FRESH_S:", D),
    # item 6 (low; Supervisor: "卡住提前" only out of a fight); since low 2 the fight is left out in due() and the
    # stuck line, not in stuck()
    ("fix6 early in a fight", B, "        if stuck(c, r) and not standing_fight(c):", "        if stuck(c, r):", D),
    ("fix6 the fight flag ignored", B, "    return bool(f) if f is not None else", "    return False if f is not None else",
     D),
    # the review's 8 survivors (item 9)
    ("survivor: main on another map", B, '                and same_map(i.get("map"), c.my.get("map"))\n', "", D),
    ("survivor: a dead main", B, 'isinstance(i, dict) and i.get("state") == "alive" and i.get("pos")',
     'isinstance(i, dict) and i.get("pos")', D),
    ("survivor: own dry point of another map", B, 'if p.get("map") != mymap or c.now - p["t"] > DRY_FORGET_S:',
     'if c.now - p["t"] > DRY_FORGET_S:', D),
    ("survivor: dry points never forgotten", B,
     "DRY_FRESH_S, DRY_SPACING_YD, DRY_KEEP, DRY_FORGET_S = 1.5, 5.0, 20, 600.0",
     "DRY_FRESH_S, DRY_SPACING_YD, DRY_KEEP, DRY_FORGET_S = 1.5, 5.0, 20, 1e9", D),
    ("survivor: stuck() ignores swimming false", B, 'not r["draining"] or r.get("swimming") is False or not pos',
     'not r["draining"] or not pos', D),
    ("survivor: the second pass adds a track point", B, "if pos and not (tr and tr[-1][0] >= c.now):", "if pos:", D),
    ("survivor: short_of_air ignores swimming", E, 'return bool(m.get("swimming")) and isinstance(b, dict)',
     "return isinstance(b, dict)", LE),
    ("survivor: member_view breath None", V,
     '"breath": m.get("breath") if isinstance(m.get("breath"), dict) else None,', '"breath": None,', LH),
    # post-approval, review-breath-w1-w5-followup-20261209 low 1: a resume keeps the main's dive counted (water_air)
    ("low1 a resume clears water_air again", E, '            self.w["water_since"] = None\n',
     '            self.w["water_since"] = self.w["water_air"] = None\n', LE),
    ("low1 a new water wait clears water_air", E,
     '                w["water_since"] = now              # water_air stays',
     '                w["water_since"], w["water_air"] = now, None  # water_air stays', LE),
    ("low1 water_air cleared only when a water wait ends", E,
     '            w["water_since"] = None\n'
     '            if self.wait and self.wait[0] == "water":\n'
     '                self.wait = None\n'
     '        # nobody short of air: the main\'s next one is a new dive, also after a wait that a resume cut short (_resumed\n'
     '        # keeps water_air: review-breath-w1-w5-followup-20261209 low 1)\n'
     '        w["water_air"] = None\n',
     '            w["water_since"] = w["water_air"] = None\n'
     '            if self.wait and self.wait[0] == "water":\n'
     '                self.wait = None\n', LE),
    # low 2: stuck() in a fight too (b_follow's hold in a travel hold); early surfacing / stuck line not in a standing
    # fight, a travel hold is none
    ("low2 stuck() leaves fights out again", B, 'or r.get("swimming") is False or not pos:\n',
     'or r.get("swimming") is False or not pos or fighting(c):\n', D),
    ("low2 a travel hold is a standing fight", B, "    return fighting(c) and not travel_hold(c)",
     "    return fighting(c)", D),
    ("low2 the stuck line in a standing fight", B, "    s = stuck(c, r) if not standing_fight(c) else None",
     "    s = stuck(c, r)", D),
    ("low2 b_follow ignores stuck", S, "    if breath.stuck(c):\n        return HOLD", "    if False:\n        return HOLD",
     D),
    # low 3: a just-surfaced member's air_walk again after AIR_WALK_YD or AIR_WALK_S
    ("low3 air_walk every follow_every_s again", E,
     'return last is None or now - last["t"] >= AIR_WALK_S or d3(last["to"], mp) > AIR_WALK_YD',
     'return last is None or now - last["t"] >= self.cfg["follow_every_s"]', LE),
    ("low3 no resend when the main walks on", E,
     'return last is None or now - last["t"] >= AIR_WALK_S or d3(last["to"], mp) > AIR_WALK_YD',
     'return last is None or now - last["t"] >= AIR_WALK_S', LE),
    ("low3 air_walk every round", E,
     'return last is None or now - last["t"] >= AIR_WALK_S or d3(last["to"], mp) > AIR_WALK_YD', "return True", LE),
    # low 5: the follow-up review's survivors (its mutate_extra.py x2, x5, x7)
    ("survivor2: air_walk while the main's air is not known", E, "                elif main_ok and self._air_walk_due(",
     "                elif True and self._air_walk_due(", LE),
    ("survivor2: an air point 0-2 yd counts", E,
     'return list(a["pos"]) if 2.0 < d <= self.cfg["water_air_yd"] else None',
     'return list(a["pos"]) if 0.0 < d <= self.cfg["water_air_yd"] else None', LE),
    ("survivor2: an old status ends the follow delay", E,
     '            elif n in self.surfaced and a == "ok" and dry_again(m):',
     '            elif n in self.surfaced and a != "short" and dry_again(m):', LE),
]


def copy_tree(dst):
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    for rel in files.decode("utf-8").split("\0"):
        if not rel or rel.startswith("heal-guard-app/"):
            continue
        src = ROOT / rel
        if not src.is_file():
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)


def run_tests(work, env, mods):
    return subprocess.run([sys.executable, "-m", "unittest", *mods], cwd=work, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=900)


def baseline(work, env, muts):
    """The selected mutations' test modules (each once, in order) on the unmutated copy -> (ok, modules, the last
    lines of the run). A failure here would make every mutation look killed (review-breath-w1-w5-followup-20261209
    low 5)."""
    mods = []
    for _name, _rel, _old, _new, ms in muts:
        mods += [m for m in ms if m not in mods]
    r = run_tests(work, env, mods)
    tail = (r.stderr.strip().splitlines() or [""])[-1]
    fails = [ln for ln in r.stderr.splitlines() if ln.startswith(("FAIL:", "ERROR:"))]
    return r.returncode == 0, mods, fails or [tail]


def main(argv):
    keep = "--keep" in argv
    only = {a for a in argv if not a.startswith("--")}
    muts = [m for m in MUTS if not only or m[0] in only]
    work = pathlib.Path(tempfile.mkdtemp(prefix="mut-breath-"))
    print("copy:", work, flush=True)
    copy_tree(work)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    rows, killed, applied = [], 0, 0
    try:
        ok, mods, what = baseline(work, env, muts)
        print(f"baseline {'passed' if ok else 'FAILED'}: {' '.join(mods)}", flush=True)
        if not ok:
            for ln in what[:20]:
                print("  ", ln)
            print("the unmutated copy fails its tests: no mutation run (each would show killed)")
            return 2
        for name, rel, old, new, mods in muts:
            f = work / rel
            src = f.read_bytes()
            text = src.decode("utf-8")
            o, n = (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")) if "\r\n" in text else (old, new)
            if text.count(o) != 1:
                rows.append((name, rel, f"NOT APPLIED ({text.count(o)} matches)", ""))
                continue
            applied += 1
            f.write_bytes(text.replace(o, n).encode("utf-8"))
            try:
                r = run_tests(work, env, mods)
            finally:
                f.write_bytes(src)
            fails = [ln for ln in r.stderr.splitlines() if ln.startswith(("FAIL:", "ERROR:"))]
            ok = r.returncode != 0
            killed += ok
            last = (r.stderr.strip().splitlines() or [""])[-1]
            rows.append((name, rel, "killed" if ok else "SURVIVED", (fails[0] if fails else last)[:140]))
            print(f"{rows[-1][2]:9} {name}", flush=True)
    finally:
        caches = [p for p in work.rglob("__pycache__")]
        if keep:
            print("kept:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)
    print()
    for row in rows:
        print(" | ".join(row))
    print(f"killed {killed} of {applied} applied ({len(rows)} listed)")
    print("__pycache__ folders in the copy:", len(caches))
    return 0 if killed == applied == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
