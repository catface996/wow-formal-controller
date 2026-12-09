"""Mutation check for loot+'s runner, its longmove host and Live.call_once / the outside-the-lock waits (not a test
module: unittest discover skips it). Each mutation breaks one rule by changing one line (one or two for a move of a
wait into the lock); at least one test of its target must fail.

    python lootplus/tests/mutations_run.py            # from the repository root

As lootplus/tests/mutations.py: a throw-away copy (`git archive HEAD | tar -x -C <tmp>`, then the working tree's
lootplus/, longmove/ and route/ over it), PYTHONDONTWRITEBYTECODE=1 and __pycache__ removed before each run, the
original bytes put back in a finally; the working tree is never written. Exits 1 when one survives."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGETS = {
    "lp": ["-m", "unittest", "discover", "-s", "lootplus/tests", "-t", "."],
    "live": ["-m", "unittest", "longmove.tests.test_http.Backoff"],   # its pacing / call_once tests (the rest of the
                                                                  # module has a timing test that fails under load)
    "host": ["-m", "unittest", "longmove.tests.test_lootplus_host", "lootplus.tests.test_http"],
}
R, E, L, M = "lootplus/runner.py", "longmove/engine.py", "longmove/live.py", "longmove/__main__.py"

# (label, file, old text (exactly once), new text, target)
MUTATIONS = [
    # 3.3 A: zero calls
    ("A: a fight ends the run", R, '        if fight_of(rec, view):\n            return "fighting", "有人在战斗"',
     '        if False:\n            return "fighting", "有人在战斗"', "lp"),
    ("A: a big retreat ends the run", R, '        if (view or {}).get("retreat"):\n            return "retreat", "大撤退"',
     '        if False:\n            return "retreat", "大撤退"', "lp"),
    ("A: travel hold / released / fight / error", R,
     '        if (view or {}).get("travel") not in ("idle", "travelling"):', "        if False:", "lp"),
    ("A: no call at all", R, "                return self._end(why[0], why[1], halt=False)",
     "                return self._end(why[0], why[1], halt=True)", "lp"),
    ("A: stop(longmove ...) sends nothing", R, "        self._end(key, why, halt=halt)",
     "        self._end(key, why, halt=True)", "lp"),
    ("A: a stale record ends the run", R, '        if not fresh or not view:\n            return "stale"',
     '        if not view:\n            return "stale"', "lp"),
    # 3.3 B
    ("B: timeout stops the walkers", R, """            return self._end("timeout", f"超过 {run['max_s']:.0f} 秒", halt=True)""",
     """            return self._end("timeout", f"超过 {run['max_s']:.0f} 秒", halt=False)""", "lp"),
    ("B: never the main", R, '                    if n == run["main"] or not o:', "                    if not o:", "lp"),
    ("B: not one already there", R, "                        continue                         # already there: not walking",
     "                        pass", "lp"),
    ("B: A and B at once is A", R, "            if view and not self._a_now(rec, view):          # A and B at once: A (no call)",
     "            if view:", "lp"),
    ("B: a lowered switch", R, '            if run["level"] == "live" and self.level("loot") != "live":', "            if False:",
     "lp"),
    # 3.4 yields
    ("Y1: a hold ends the run", R, '        if self.run is not None:\n            self._end("held", f"{by} 锁住了", halt=False)',
     '        if False:\n            self._end("held", f"{by} 锁住了", halt=False)', "lp"),
    ("Y1: no start while held", R, '        if self.held(now) or self.yielding(now) or (self.hand_until and now < self.hand_until):',
     '        if self.yielding(now) or (self.hand_until and now < self.hand_until):', "lp"),
    ("Y2 (a): travelling, the main moved by someone", R,
     'if main in MEMBERS and view.get("travel") == "travelling" and main_moved and not self._since(main, now) \\',
     'if main in MEMBERS and view.get("travel") == "never" and main_moved and not self._since(main, now) \\', "lp"),
    ("Y2 (b): the main off its step point", R, "            if dev and (n == main or not self.guard_moved(n, now)):",
     "            if dev and n != main and not self.guard_moved(n, now):", "lp"),
    ("Y3 (a): 3 yd in 3 s", R, "            if self._moved(n, ts, Y3_WINDOW_S) < Y3_YD:\n                continue",
     "            if True:\n                continue", "lp"),
    ("Y3 (a): his guard's own move", R,
     "            if self._since(n, now) or self.guard_moved(n, now) or self._ordered(n) or not main_still:",
     "            if self._since(n, now) or self._ordered(n) or not main_still:", "lp"),
    ("Y3 (b): a walker off his corpse", R, "            if dev and (n == main or not self.guard_moved(n, now)):",
     "            if dev and n == main:", "lp"),
    ("Y4: by hand after he saw can", R,
     "                if plan.hand_looted(cid, n, rec, self.can_seen.get((cid, n)), self.loot_t.get(cid)):",
     "                if False:", "lp"),
    ("Y4: the saw-can baseline", R, "            self.can_seen.setdefault((cid, n), ts)", "            pass", "lp"),
    ("yield: ends the run, no call", R, '        y = self.yielding(now)\n        if y:\n            return "yield"',
     '        y = self.yielding(now)\n        if False:\n            return "yield"', "lp"),
    ("run clears Y2-Y4", R, "            self.yield_, self.hand_until, self.y4_hit = None, None, None   # 3.1",
     "            pass   # 3.1", "lp"),
    ("guard log: a shorter file from its start", R, "                if size < off:\n                    off = 0",
     "                if size < off:\n                    pass", "lp"),
    # 3.7 the escort in steps
    ("escort: the pair in one tick", R,
     '        st = self._move(n, t, point, fp, now, kind="step", budget=False)\n        if st == "ok":\n            e["sent"][n] = now',
     '        st = "held"\n        if st == "ok":\n            e["sent"][n] = now', "lp"),
    ("escort: one pace not due, neither", R, "        if self._held(main) or self._held(n):", "        if self._held(main):",
     "lp"),
    ("escort: the main's failed, not the follower's", R,
     "            return                                          # the main's failed: not the follower's either",
     "            pass", "lp"),
    ("escort: both at the point before the next step", R,
     '        both = e["point"] is not None and main in e["arrived"] and n in e["arrived"]',
     '        both = e["point"] is not None and main in e["arrived"]', "lp"),
    ("escort: only the late one again", R, '            late = [k for k in (main, n) if k not in e["arrived"]]',
     "            late = [main, n]", "lp"),
    ("escort: the follower far: his guard first", R, "            if plan.d3(mp, fp) > FOLLOW_MAX_YD:", "            if False:",
     "lp"),
    ("escort: the follower's deferred: him alone next tick", R,
     '            if n in e["pending"]:\n                st = self._move(n, t, e["point"], fp, now, kind="step", budget=True)',
     '            if False:\n                st = self._move(n, t, e["point"], fp, now, kind="step", budget=True)', "lp"),
    # corpses
    ("closed corpse (remaining)", R, '            if r["closed"]:\n                cs["after"] = set()',
     '            if False:\n                cs["after"] = set()', "lp"),
    ("closed corpse (bags_full)", R, "        if capped:\n            forgone = plan.forgone_shares(",
     "        if False:\n            forgone = plan.forgone_shares(", "lp"),
    ("frozen without corpse_view", R,
     '            if run["source"] == "record" and m.get("corpse_view") is not True:\n                return',
     '            if False:\n                return', "lp"),
    ("look_full waits", R, "            if self.look_full(rec):\n                return                                       # 3.7",
     "            if False:\n                return                                       # 3.7", "lp"),
    ("gone after 3 counted records", R, '            if cs["gone"] >= plan.GONE_ROUNDS:', "            if False:", "lp"),
    ("old collector: the sightings", R,
     '        source = "record" if any("corpse_view" in (m or {}) for m in members.values()) else "sightings"',
     '        source = "record"', "lp"),
    ("corpse_request written at the end", R, """            self._write_request(now, f"run {run['n']} {how}", run["n"])""",
     "            pass", "lp"),
    ("done ids kept 15 minutes", R,
     "        self.done_ids = {k: t for k, t in self.done_ids.items() if now - t < DONE_KEEP_S}",
     "        self.done_ids = {}", "lp"),
    # caps, clearing, gear
    ("11.4: rare BoP to people, not loot_assign", R, '        if r["irreversible"] or r["to"] is None:',
     '        if r["to"] is None:', "lp"),
    ("11.4: clearing capped", R, '        lv, capped = config.effective(self.cfg, "clear")\n        if lv == "live" and self.run["clear"] is None:',
     '        lv, capped = config.part_level(self.cfg, "clear"), None\n        if lv == "live" and self.run["clear"] is None:', "lp"),
    ("no clearing in the backoff", R, '        if (rec or {}).get("backoff") is not None:\n            return end("退避中不清理", "backoff")',
     '        if False:\n            return end("退避中不清理", "backoff")', "lp"),
    ("clearing: a Deferred destroy ends it", R, '                if st in ("deferred", "held"):\n                    return end(',
     '                if st in ("held",):\n                    return end(', "lp"),
    ("clearing: the check of that slot", R, "            if why:\n                return end(f\"格子变了：{why}\", \"slot_changed\")",
     "            if False:\n                return end(f\"格子变了：{why}\", \"slot_changed\")", "lp"),
    ("clearing: quests unread fail closed", R,
     "                    return end(f\"{k} 的任务日志读不到：{ans}\", \"quests_unread\")",
     "                    continue", "lp"),
    ("gear: not live is a dry-run line", R, '        if lv != "live":\n            run["gear_q"].pop(0)',
     '        if False:\n            run["gear_q"].pop(0)', "lp"),
    # 3.5 switches, 2.2 budget
    ("off: nothing at all", R, '            if self.cfg["mode"] == "off" or self.auto_off:', "            if self.auto_off:", "lp"),
    ("dryrun: no call", R, '        if run["dry"]:\n            for t in p["tasks"]:', '        if False:\n            for t in p["tasks"]:',
     "lp"),
    ("auto off after 3", R, '            if self.errors >= 3 and not self.auto_off:', '            if self.errors >= 4 and not self.auto_off:',
     "lp"),
    ("auto off: only mode brings it back", R, '        if self.cfg["mode"] != self.mode_seen:', "        if True:", "lp"),
    ("the tick's budget", R, '        return self.mono() - self.tick_m0 < self.cfg["tick_budget_s"]', "        return True", "lp"),
    ("pace_wait before a call", R, '        if self._held(m):\n            self.stats["held"] += 1\n            return "held", None',
     '        if False:\n            self.stats["held"] += 1\n            return "held", None', "lp"),
    ("a lost move_to not sent again at once", R,
     '            self.acted.add(n)\n            t["sent"] = now                                   # judged afresh',
     '            self.acted.add(n)\n            t["sent"] = None                                  # judged afresh', "lp"),
    # method 2 (lootplus side)
    ("method 2: refuse in the backoff", R, '            if rec.get("backoff") is not None:\n                return "backoff"',
     '            if False:\n                return "backoff"', "lp"),
    ("method 2: refuse while yielding", R, '            if self.yielding(now):\n                return "yielding"',
     '            if False:\n                return "yielding"', "lp"),
    ("method 2: delegate switch", R,
     '        if self.level("loot") != "live" or (reason == "longmove" and not self.cfg["longmove_delegate"]):',
     '        if self.level("loot") != "live":', "lp"),
    # method 2 (walker side), host
    ("walker: not delegating, as before", E, "        if self._lp_delegating():", "        if self.looter is not None:", "host"),
    ("walker: refused, it loots itself", E, '            if r.get("accepted"):\n                self.lp =',
     '            if True:\n                self.lp =', "host"),
    ("walker: loot_max_s + 5 s", E, '        if done is None and now - lp["t0"] < self.cfg["loot_max_s"] + 5.0:',
     '        if done is None and now - lp["t0"] < self.cfg["loot_max_s"] + 500.0:', "host"),
    ("walker: a pause stops loot+", E,
     '            if self.lp is not None:\n                self._lp_end(now, f"longmove pause: {key}")',
     '            if False:\n                self._lp_end(now, f"longmove pause: {key}")', "host"),
    ("walker: a stop stops loot+", E, '        if self.lp is not None:\n            self._lp_end(self.deps.clock(), "longmove stop")',
     '        if False:\n            self._lp_end(self.deps.clock(), "longmove stop")', "host"),
    ("walker: a start stops loot+", E, '        self._lp_stop("longmove start")', "        pass", "host"),
    ("exit: loot+ stops with halt", M, '            looter.stop("exit", halt=True)', '            looter.stop("exit")', "host"),
    ("tick: loot+ after the walker", M, "    if looter is not None:\n        try:\n            looter.tick()",
     "    if False:\n        try:\n            looter.tick()", "host"),
    # Live.call_once, the waits outside the lock (review-lows1-followup-20261209 items 1, 2)
    ("call_once: never waits", L, '            if w > 0:\n                raise Deferred(member, tool, "pace", w)',
     '            if w > 0:\n                self.sleep(w)', "live"),
    ("call_once: never sends twice", L,
     '                    mcp.discard(c)\n                raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None',
     '                    mcp.discard(c)\n                return self.client_factory(self.members[member]).call(tool, **args)', "live"),
    ("call_once: the lock without waiting", L, "        if not lock.acquire(blocking=False):",
     "        if not (lock.acquire(blocking=False) or True):", "live"),
    ("_send: the wait outside the lock", L,
     "            if not unpaced:\n                self._pace_unlocked(member, tool, cancelled)\n            lock.acquire()\n",
     "            lock.acquire()\n            if not unpaced:\n                self._pause(self.pace_wait(member), cancelled)\n", "live"),
    ("_pace_unlocked: look again after the sleep (MH)", L,
     "                raise GameError(f\"{tool}: not sent: a stop was asked for while it waited for the collector's backoff\")\n\n    def flight_masters",
     "                raise GameError(f\"{tool}: not sent: a stop was asked for while it waited for the collector's backoff\")\n            return\n\n    def flight_masters",
     "live"),
]


def copy_tree(dest):
    """git archive HEAD | tar -x -C dest, then the working tree's lootplus/, longmove/ and route/ over it."""
    arc = subprocess.Popen(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(dest)], stdin=arc.stdout, check=True)
    arc.stdout.close()
    if arc.wait() != 0:
        raise SystemExit("git archive failed")
    for d in ("lootplus", "longmove", "route"):
        shutil.rmtree(dest / d, ignore_errors=True)
        shutil.copytree(ROOT / d, dest / d, ignore=shutil.ignore_patterns("__pycache__"))


def run_tests(dest, target):
    for p in dest.rglob("__pycache__"):
        shutil.rmtree(p, ignore_errors=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    try:
        r = subprocess.run([sys.executable] + TARGETS[target], cwd=dest, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        return 124, "timeout (counts as killed)"
    tail = [ln for ln in r.stderr.splitlines() if ln.startswith(("FAILED", "OK", "Ran "))]
    return r.returncode, " ".join(tail)


def main():
    only = set(sys.argv[1:])
    tmp = Path(tempfile.mkdtemp(prefix="lootplus-mutrun-"))
    try:
        copy_tree(tmp)
        for target in sorted({m[4] for m in MUTATIONS}):
            code, tail = run_tests(tmp, target)
            print(f"baseline {target}: {'ok' if code == 0 else 'FAILED'} ({tail})")
            if code != 0:
                return 2
        survived = 0
        todo = [m for m in MUTATIONS if not only or m[0] in only]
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
                code, tail = run_tests(tmp, target)
            finally:
                path.write_bytes(orig)
            killed = code != 0
            survived += not killed
            print(f"{'killed  ' if killed else 'SURVIVED'} {label} ({fname}, {target}): {tail}", flush=True)
        print(f"{len(todo)} mutations, {len(todo) - survived} killed, {survived} survived")
        return 1 if survived else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
