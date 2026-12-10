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
    "api": ["-m", "unittest", "longmove.tests.test_http.Api"],     # the long move's own API (its stop's exit field)
}
R, E, L, M, H = "lootplus/runner.py", "longmove/engine.py", "longmove/live.py", "longmove/__main__.py", "longmove/http.py"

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
    ("closed corpse (what a loot left is capped)", R,
     "        if capped:\n            self._close_capped(cs, w, capped, rec, now)\n            return True",
     "        if False:\n            self._close_capped(cs, w, capped, rec, now)\n            return True", "lp"),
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
    # the 11.4 cap, gear
    ("11.4: rare BoP to people, not loot_assign", R, '        if r["irreversible"] or r["to"] is None:',
     '        if r["to"] is None:', "lp"),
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
     '                    mcp.discard(c)\n                raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None\n            err = answer_error(tool, out)\n            if err is not None:\n                raise GameError(err)\n            return out\n        finally:\n            lock.release()\n\n    def plan(',
     '                    mcp.discard(c)\n                return self.client_factory(self.members[member]).call(tool, **args)\n            err = answer_error(tool, out)\n            if err is not None:\n                raise GameError(err)\n            return out\n        finally:\n            lock.release()\n\n    def plan(', "live"),
    ("call_once: the lock without waiting", L, "        if not lock.acquire(blocking=False):",
     "        if not (lock.acquire(blocking=False) or True):", "live"),
    ("_send: the wait outside the lock", L,
     "            if not unpaced:\n                self._pace_unlocked(member, tool, cancelled)\n            lock.acquire()\n",
     "            lock.acquire()\n            if not unpaced:\n                self._pause(self.pace_wait(member), cancelled)\n", "live"),
    ("_pace_unlocked: look again after the sleep (MH)", L,
     "                raise GameError(f\"{tool}: not sent: a stop was asked for while it waited for the collector's backoff\")\n\n    def flight_masters",
     "                raise GameError(f\"{tool}: not sent: a stop was asked for while it waited for the collector's backoff\")\n            return\n\n    def flight_masters",
     "live"),
    # review-lootplus-code-20261209 (Supervisor msg_50a4f69a2f1f, msg_3dd6f82ec015)
    ("1: every leftover is checked, not only bags_full", R,
     '        capped = plan.capped_left(ids, self.items) + [None for x in w["left"] if x.get("id") is None]',
     '        capped = plan.capped_left([x["id"] for x in w["left"] if x.get("reason") == "bags_full"], self.items)',
     "lp"),
    ("1: a leftover not in the cache waits for item_info", R, "        if todo:\n            for i in todo:",
     "        if False:\n            for i in todo:", "lp"),
    ("1: nobody loots while a leftover waits", R, '        if n in self.acted or cs.get("rem_wait"):',
     "        if n in self.acted:", "lp"),
    ("1: the wait judged again each tick", R,
     '            if cs.get("rem_wait") and not cs["closed"]:\n                self._leftover_check(cs, rec, now)',
     '            if False:\n                self._leftover_check(cs, rec, now)', "lp"),
    ("2: a map change needs both maps read", R,
     '        if m.get("map") is not None and mm.get("map") is not None and m["map"] != mm["map"]:',
     '        if m.get("map") is not None and m["map"] != mm.get("map"):', "lp"),
    ("2: the main unread under 3 s: the tick waits", R,
     '            if self._unread((rec.get("members") or {}).get(run["main"])):\n                return',
     '            if False:\n                return', "lp"),
    ("2: the main unread 3 s: A", R,
     '        if self._unread((rec.get("members") or {}).get(main)) and now - self.unread_t.get(main, now) >= UNREAD_S:',
     "        if False:", "lp"),
    ("2: a later looter unread under 3 s is waited for", R,
     "                    if now - self.unread_t.get(k, now) < UNREAD_S:\n                        continue",
     "                    if False:\n                        continue", "lp"),
    ("3: a living mob's id is a respawn", R, '                self._respawned(str(x["id"]))', "                pass", "lp"),
    ("3: a respawn forgets the done set", R, "        self.done_ids.pop(cid, None)", "        pass", "lp"),
    ("3: a respawn forgets loot+'s loot time", R, "        self.loot_t.pop(cid, None)", "        pass", "lp"),
    ("3: a respawn forgets the saw-can baseline", R,
     "        for k in [k for k in self.can_seen if k[0] == cid]:", "        for k in []:", "lp"),
    ("3: a respawn during the run", R, '            cs["respawned"] = True', "            pass", "lp"),
    ("3: no done set for a respawned one", R,
     '        if not cs.get("respawned"):\n            self.done_ids.setdefault(cs["id"], t)',
     '        if True:\n            self.done_ids.setdefault(cs["id"], t)', "lp"),
    ("3: the baseline tables bounded", R,
     "        self.can_seen = {k: t for k, t in self.can_seen.items() if now - t < DONE_KEEP_S}   # the tables' bound",
     "        pass", "lp"),
    ("4: an unreadable config keeps the last good values", R, "        if cfg is None:\n            # 3.5",
     "        if False:\n            # 3.5", "lp"),
    ("7: a corpse not in the record stays open", R,
     '            cs.setdefault("refirst_t", now)\n            if now - cs["refirst_t"] >= self.cfg["corpse_s"]:',
     '            cs.setdefault("refirst_t", now)\n            if True:', "lp"),
    ("7: the next record that shows it", R, '            if "refirst_t" in cs:', "            if False:", "lp"),
    ("7: corpse_s without it closes it", R,
     '            if now - cs["refirst_t"] >= self.cfg["corpse_s"]:', "            if False:", "lp"),
    ("8: not next to it: walk again", R, '                    t["order"], t["sent"], t["again"] = None, None, True',
     '                    t["order"], t["sent"], t["again"] = None, None, False', "lp"),
    ("8: no loot before that walk", R, '        if d <= self.cfg["reach_yd"] and not t.get("again"):',
     '        if d <= self.cfg["reach_yd"]:', "lp"),
    ("9: loot_assign gets the item id", R,
     '        st, ans = self._call(master, "loot_assign", target=cs["id"], item=iid, player=r["to"])',
     '        st, ans = self._call(master, "loot_assign", target=cs["id"], item=it.get("slot"), player=r["to"])', "lp"),
    ("9: loot_assign's reply checked", R, '            if item_id(a.get("item")) != iid or a.get("to") != r["to"]:',
     "            if False:", "lp"),
    ("11: the sightings fall-back by age", R, "            if age is None or age > SIGHTING_MAX_AGE_S:",
     "            if False:", "lp"),
    ("12: start: the loot method", R, '                  free=free, method=run["method"],',
     '                  free=free, method=None,', "lp"),
    ("12: summary waits for the escort_hit delay", R,
     '        if run["escort_hit"] and w and w.get("run") == run["n"] and how != "exit":', "        if False:", "lp"),
    ("12: escort_hit max_s", R, '                s["escort_hit"]["max_s"] = max(s["escort_hit"]["max_s"] or 0, d)',
     "                pass", "lp"),
    ("12: auto_off names its runs", R, '                          runs=[x["run"] for x in self.err_runs] or None,',
     "                          runs=None,", "lp"),
    ("14a: one action a member a tick", R, "        if n in self.acted:\n            return\n        mp = pos_of(m)",
     "        mp = pos_of(m)", "lp"),
    ("14b: another map drops him", R,
     '        if m.get("map") is not None and mm.get("map") is not None and m["map"] != mm["map"]:', "        if False:",
     "lp"),
    ("14c: bags_full: the one with room", R, "        if room:\n            k = max(room,",
     "        if False:\n            k = max(room,", "lp"),
    ("14d: loot_assign failed: the next receiver", R, "            party[k] = dict(party[k], eligible=False)",
     "            pass", "lp"),
    ("host 3/4: the exit's 1 s", R, "                    if left is not None and left <= 0:", "                    if False:",
     "lp"),
    ("host 3/4: the exit's stop once (call_now_once)", R,
     "                    (stopped if self._halt(n, view, limit=left) else failed).append(n)",
     "                    (stopped if self._halt(n, view) else failed).append(n)", "lp"),
    ("host 3/4: the 1 s only at the exit", R, '            t_end = self.mono() + EXIT_HALT_S if how in EXIT_HOWS else None',
     '            t_end = None', "lp"),
    ("host 3/4: _halt with a limit sends once", R,
     '                self.live.call_now_once(m, "move_to", limit_s=limit, **args)',
     '                self.live.call_now(m, "move_to", **args)', "lp"),
    ("host 9: run_done's looted ids", R,
     '        looted = sorted(cid for cid, cs in run["corpses"].items() if cs.get("looted"))', "        looted = []",
     "lp"),
    # review-lootplus-host-20261209 (Supervisor msg_50a4f69a2f1f)
    ("X1: a busy pause under the lock", L,
     "error=err[:200]) is not False) and self._pause(waits[busy], cancelled):",
     "error=err[:200]) is not False) and (lock.acquire() or True) and (self._pause(waits[busy], cancelled), lock.release())[0]:",
     "live"),
    ("X2: no second look under the lock", L, "                due = unpaced or self.pace_wait(member) <= 0",
     "                due = True", "live"),
    ("host 2: pace_wait raising lets go of the lock", L,
     "                lock.release()      # review-lootplus-host-20261209 item 2: a pace_wait that raises never keeps the lock\n",
     "                pass\n", "live"),
    ("host 3: call_now_once never sends twice", L,
     '                raise GameError(f"{member} {tool}: {str(e)[:160]}", lost=True) from None\n            err = answer_error(tool, out)\n            if err is not None:\n                raise GameError(err)\n            return out\n        finally:\n            lock.release()\n\n    def call_patient',
     '                return self.client_factory(self.members[member]).call(tool, **args)\n            err = answer_error(tool, out)\n            if err is not None:\n                raise GameError(err)\n            return out\n        finally:\n            lock.release()\n\n    def call_patient',
     "live"),
    ("host 3: call_now_once opens no session at the exit", L, "            if c is None and limit_s is not None:",
     "            if False:", "live"),
    ("host 3: call_now_once lowers the session's timeout", L,
     "                    c.timeout = max(0.05, min(float(old), float(limit_s)))", "                    pass", "live"),
    ("host 3: call_now_once waits limit_s for the lock", L,
     "lock.acquire(timeout=max(0.0, float(limit_s)))", "lock.acquire()", "live"),
    ("host 3: the exit stops loot+ before the walker", M,
     '    if looter is not None:\n        try:\n            looter.stop("exit", halt=True)\n        except Exception:  # noqa: BLE001\n            pass\n    stop_or_abort(walker, why)\n',
     '    stop_or_abort(walker, why)\n    if looter is not None:\n        try:\n            looter.stop("exit", halt=True)\n        except Exception:  # noqa: BLE001\n            pass\n',
     "host"),
    ("host 5: main's finally is shutdown", M, '            shutdown(walker, looter, f"长途移动程序退出（{why}）")',
     '            stop_or_abort(walker, f"长途移动程序退出（{why}）")', "host"),
    ("X3: _resumed keeps the fight time while loot+ runs", E,
     "        if replan or (self.lt is None and self.lp is None):", "        if replan or self.lt is None:", "host"),
    ("X8: refused with no corpses: loot_scan", E, "        if todo or skipped or refused:", "        if todo or skipped:",
     "host"),
    ("X9: retreat / transport stop loot+ too", E,
     '            if self.lp is not None:\n                self._lp_end(now, f"longmove pause: {key}")',
     '            if self.lp is not None and key == "fight":\n                self._lp_end(now, f"longmove pause: {key}")',
     "host"),
    ("host 7: start_run not a dict", E, '            if not isinstance(r, dict):\n                r = {"accepted": False',
     '            if False:\n                r = {"accepted": False', "host"),
    ("host 7: run_done not a dict", E, "        if done is not None and not isinstance(done, dict):", "        if False:",
     "host"),
    ("host 7: /api/loot* 503 without lootplus.http", H,
     '    if loot_http is None:\n        return 503, {"ok": False, "error": f"loot+ 没有加载：{LOOT_HTTP_ERROR}"}\n    return loot_http.get(',
     "    return loot_http.get(", "host"),
    ("host 7: the import of lootplus.http guarded", H,
     "except Exception as e:  # noqa: BLE001  loot+'s trouble never stops the long move",
     "except SyntaxError as e:  # noqa: BLE001  loot+'s trouble never stops the long move", "host"),
    ("host 9: loot+'s corpses count as looted", E,
     "        self.looted_ids |= ids\n        self.looted = len(self.looted_ids)\n        return len(ids)",
     "        return len(ids)", "host"),
    ("host 9: ... after a stop too", E,
     '        self.log("loot_done", how=why, lootplus_run=lp["run"], took_s=round(now - lp["t0"], 1),\n                 looted=self._lp_looted(done))',
     '        self.log("loot_done", how=why, lootplus_run=lp["run"], took_s=round(now - lp["t0"], 1))', "host"),
    # review-lootplus-code-followup-20261209 and loot+ before 1b (Supervisor msg_bba252347100, design 12.6)
    ("F1 console exit: request_stop keeps the exit", E, "        if exit:\n            self.exit_req = how",
     "        if False:\n            self.exit_req = how", "host"),
    ("F1 console exit: loot+'s B stop before the walker's", E,
     "        if self.exit_req:\n            self._lp_exit()             # the console's quit",
     "        if False:\n            self._lp_exit()             # the console's quit", "host"),
    ("F1 console exit: with halt", E,
     '            self.looter.stop(how, halt=True)\n        except Exception:  # noqa: BLE001\n            pass\n\n    def _lp_end',
     '            self.looter.stop(how)\n        except Exception:  # noqa: BLE001\n            pass\n\n    def _lp_end',
     "host"),
    ("F1 console exit: the walker idle, loot+'s own run", E, "            if self.exit_req:\n                self._lp_exit()\n",
     "            if False:\n                self._lp_exit()\n", "host"),
    ("F1 console exit: once", E, '        how, self.exit_req = self.exit_req or "exit", None\n        if self.looter is None:',
     '        how = self.exit_req or "exit"\n        if self.looter is None:', "host"),
    ("F1 http: the exit field reaches the walker", H,
     "                return self._send(200, walker.request_stop(exit=True, how=how) if ex else walker.request_stop())",
     "                return self._send(200, walker.request_stop())", "api"),
    ("F1 http: a bad exit refused", H, "                if not isinstance(ex, bool):", "                if False:", "api"),
    ("F2 the run's end: what waits for item_info is manual", R,
     '            if cs.get("rem_wait") and not cs["closed"]:\n                try:',
     '            if False:\n                try:', "lp"),
    ("F2 ... marked as not known", R, '"why": self.UNKNOWN_WHY if i in unknown else why, "forgone": forgone',
     '"why": why, "forgone": forgone', "lp"),
    ("F3 E1: a leftover without an id is capped", R,
     '        capped = plan.capped_left(ids, self.items) + [None for x in w["left"] if x.get("id") is None]',
     "        capped = plan.capped_left(ids, self.items)", "lp"),
    ("F3 E11: a deferred walk again keeps again", R,
     '            if self._move(n, t, t["pos"], mp, now, kind="corpse") in ("ok", "lost", "error"):',
     '            if self._move(n, t, t["pos"], mp, now, kind="corpse") or True:', "lp"),
    ("F3 E18: the exit writes a waiting summary first", R, '        if why == "exit":\n            self._flush_summary()',
     '        if False:\n            self._flush_summary()', "lp"),
    ("F3 E19: mode off writes a waiting summary first", R,
     "                self._flush_summary()\n                return\n            self._tick(now)",
     "                return\n            self._tick(now)", "lp"),
    ("F3 E20: a second escort hit writes the first's summary", R,
     "                self._flush_summary()                     # an older run's summary still waiting: out first",
     "                pass", "lp"),
    ("F3 E13 (95f5663): the exit reads no view", R, "                view, rec = self.last_view, self.live.record()",
     "                view, rec = self.live.view(), self.live.record()", "lp"),
    ("F3 E5 (95f5663): the last tick's view kept", R,
     "        self.last_view = view         # the exit's B stop", "        pass                          # the exit's B stop",
     "lp"),
    ("F4 method: from the config by the main's map", R,
     '        method, place = config.loot_method(c, (members.get(view["main"]) or {}).get("map"))',
     '        method, place = "free_for_all", "continent"', "lp"),
    ("F4 method: the plan by the run's method", R, '                          method=run["method"], free=free)',
     '                          method=None, free=free)', "lp"),
    ("F4 method: each reply checked", R, '        if plan.method_conflict(run["method"], shown):', "        if False:", "lp"),
    ("F4 method: the run goes on by the reply's", R, '            run["method"], run["method_from"] = shown, "reply"',
     '            run["method_from"] = "reply"', "lp"),
    ("F4 method: the first looters not on their way picked again", R, "            self._repick(rec, now)",
     "            pass", "lp"),
    ("F4 method: a new first looter by the run's method", R,
     '                                   for k in MEMBERS}, self.drops, run["recent"], method=run["method"],',
     '                                   for k in MEMBERS}, self.drops, run["recent"], method=None,', "lp"),
    ("F4 not FFA: the owner tried, the corpse closed", R, "        if owner and owner in tried:", "        if False:", "lp"),
    ("F5 at the corpse: another one with room", R, "            if self._pick_first(cs, rec, now, switch=True):",
     "            if False:", "lp"),
    ("F5 the plan's free slots are the runner's", R, '                          method=run["method"], free=free)',
     '                          method=run["method"], free=None)', "lp"),
    ("F5 bags_full: one who sees can", R, "        room = [k for k in MEMBERS if k != n and k in can",
     "        room = [k for k in MEMBERS if k != n", "lp"),
    # review-lootplus-1b-20261209 (Supervisor msg_b3ad6ef05219)
    ("G1 stop all: http passes the how", H,
     "walker.request_stop(exit=True, how=how) if ex", "walker.request_stop(exit=True) if ex", "api"),
    ("G1 stop all: http refuses a bad how", H,
     '                if not isinstance(how, str) or how not in EXIT_HOWS or (how != "exit" and not ex):',
     "                if False:", "api"),
    ("G1 stop all: http, a how only with exit", H,
     'how not in EXIT_HOWS or (how != "exit" and not ex):', "how not in EXIT_HOWS:", "api"),
    ("G1 stop all: the walker passes the how to loot+", E, "            self.looter.stop(how, halt=True)",
     '            self.looter.stop("exit", halt=True)', "host"),
    ("G1 stop all: loot+'s stop line says it", R, "        key = why if why in EXIT_HOWS else (",
     '        key = why if why == "exit" else (', "lp"),
    ("G1 stop all: the exit's 1 s too", R, '            t_end = self.mono() + EXIT_HALT_S if how in EXIT_HOWS else None',
     '            t_end = self.mono() + EXIT_HALT_S if how == "exit" else None', "lp"),
    ("G1 stop all: the last tick's view too", R,
     "            if how in EXIT_HOWS:    # Supervisor msg_da4ee6e50882", '            if how == "exit":    # Supervisor msg_da4ee6e50882',
     "lp"),
    ("G1 stop all: no flush of a waiting summary (the service goes on)", R,
     '        if why == "exit":\n            self._flush_summary()', "        if why in EXIT_HOWS:\n            self._flush_summary()",
     "lp"),
    ("G2 start: a pending exit stop first", E, "        if self.exit_req:\n            # review-lootplus-1b item 1",
     "        if False:\n            # review-lootplus-1b item 1", "host"),
    ("G3 master: the owner tried is the master looter", R, '        owner = plan.corpse_owner(x, run["method"], self.cfg)',
     '        owner = x.get("loot_owner") if run["method"] != plan.FFA else None', "lp"),
    ("G3 master: the corpse line's master_checked", R,
     '        checked = n == self.cfg["master_looter"] if r["master_loot"] else None', "        checked = None", "lp"),
    ("G3 master: the method line names the master looter", R,
     '                      master_looter=self.cfg["master_looter"] if shown == plan.MASTER else None,',
     "                      master_looter=None,", "lp"),
    ("G3 master: the start line names the master looter", R,
     '                  master_looter=self.cfg["master_looter"] if run["method"] == plan.MASTER else None,',
     "                  master_looter=None,", "lp"),
    ("G4 start line: the free slots the plan used", R, '                  free=free, method=run["method"],',
     '                  free={n: plan._free((rec2.get("members") or {}).get(n), self.cfg) for n in MEMBERS}, '
     'method=run["method"],', "lp"),
    ("X3 (review-lootplus-1b): a free for all's switch never by the loot_owner", R,
     '        owner = plan.corpse_owner(x, run["method"], self.cfg)',
     '        owner = plan.corpse_owner(x, run["method"], self.cfg) if run["method"] != plan.FFA else x.get("loot_owner")',
     "lp"),
    ("X8 (review-lootplus-1b): the switch by the runner's free slots", R,
     "                                  free=self._free_all(rec))", "                                  free=None)", "lp"),
    # Supervisor msg_37f4bd51eda8: item 1 "nothing to loot", item 2 the walker's loots of the last 10 s (item 3, the
    # clearing's reads, went with the clearing: msg_6391c15f140f)
    ("S1 nothing: as an error's text", R, '            if st == "error" and NOTHING_RE.search(str(ans)):',
     "            if False:", "lp"),
    ("S1 nothing: as the reply's note", R, '                and NOTHING_RE.search(str(r["note"] or "")):',
     "                and False:", "lp"),
    ("S1 nothing: \"nothing to loot\" is one", R, 'NOTHING_RE = re.compile(r"nothing to loot|already looted|been looted", re.I)',
     'NOTHING_RE = re.compile(r"already looted|been looted", re.I)', "lp"),
    ("S1 nothing: a bare text answer is its note", R, "    if isinstance(a, str):\n        a = {\"note\": a[:160]}",
     "    if False:\n        a = {\"note\": a[:160]}", "lp"),
    # review-lootplus-1b-postapproval item 1: the answer ends the corpse for the one who answered only
    ("P1 nothing: the corpse not closed to the rest", R,
     '        if not run["gear_q"]:\n            self._mark_done(cs, now)\n\n    def _leftover_check',
     '        self._close(cs, "没东西可拾", log=False)\n\n    def _leftover_check', "lp"),
    ("P1 nothing: the first looter's lets the later looters go (5.2)", R,
     '            cs["remaining"] = []\n            cs["after"] = {k for k in MEMBERS if k != n} if run["source"] == "record" else set()',
     '            cs["remaining"] = []\n            cs["after"] = set()', "lp"),
    ("P1 nothing: the first looter's is first_done (no switch)", R,
     '        if t["kind"] == "first" and not cs["first_done"]:\n            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n'
     '            cs["remaining"] = []',
     '        if False:\n            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n            cs["remaining"] = []',
     "lp"),
    ("S1 nothing: run_done names it looted", R,
     '        run["cur"].pop(n, None)\n        cs["looted"] = True\n        if t["kind"] == "first" and not cs["first_done"]:\n'
     '            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n            cs["remaining"] = []',
     '        run["cur"].pop(n, None)\n        if t["kind"] == "first" and not cs["first_done"]:\n'
     '            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n            cs["remaining"] = []', "lp"),
    ("S2 walker: each loot noted", E, "        finally:\n            self._loot_seen(cur[\"id\"])",
     "        finally:\n            pass", "host"),
    ("S2 walker: only those within within_s", E,
     "        return {k: round(now - t, 2) for k, t in self.loot_seen.items() if now - t <= within_s}",
     "        return {k: round(now - t, 2) for k, t in self.loot_seen.items()}", "host"),
    ("S2 walker: kept 60 s", E,
     "        self.loot_seen = {k: t for k, t in self.loot_seen.items() if now - t <= LOOT_SEEN_KEEP_S}", "        pass",
     "host"),
    ("S2 loot+: left out of the plan", R, "                          done_ids=set(self.done_ids) | set(lm),",
     "                          done_ids=set(self.done_ids),", "lp"),
    ("S2 loot+: 10 s", R, "            d = f(LONGMOVE_LOOT_S)", "            d = f(60.0)", "lp"),
    ("S2 loot+: the start line names them", R,
     '                  longmove_looted=sorted(i for i in lm if i in {str((x or {}).get("id"))',
     '                  longmove_looted=None and sorted(i for i in lm if i in {str((x or {}).get("id"))', "lp"),
    ("S2 loot+: a failing walker leaves the plan alone", R,
     "        except Exception:  # noqa: BLE001  the walker's trouble never stops a run\n            return {}",
     "        except ZeroDivisionError:  # noqa: BLE001  the walker's trouble never stops a run\n            return {}",
     "lp"),
    # review-lootplus-1b-postapproval-20261209: items 2-4, and its own mutants that survived (item 5: Y1-Y4, Y7-Y9, Y14)
    ("P2 auto: the walker's loots of the last 10 s keep the automatic run waiting", R,
     "        done = set(self.done_ids) | set(self._walker_loots())", "        done = set(self.done_ids)", "lp"),
    ("Y2 nothing: a reply with money or items is no nothing", R,
     '        if not (r["gold"] or r["items"] or r["remaining"] or r["master_loot"] or r["rolling"]) \\',
     '        if not (r["remaining"] or r["master_loot"] or r["rolling"]) \\', "lp"),
    ("Y3 nothing: a reply with a leftover is no nothing", R,
     '        if not (r["gold"] or r["items"] or r["remaining"] or r["master_loot"] or r["rolling"]) \\',
     '        if not (r["gold"] or r["items"] or r["master_loot"] or r["rolling"]) \\', "lp"),
    ("Y4 walker: a loot that fails is noted too", E, "        finally:\n            self._loot_seen(cur[\"id\"])",
     "        else:\n            self._loot_seen(cur[\"id\"])", "host"),
    # review-lootplus-1b-fixround-20261209 low 3 (Supervisor msg_d99ac460c2b6): the review's own mutants that survived
    # (Z9, Z13; Z5, busy counted per member and tool, went with the clearing's reads: msg_6391c15f140f)
    ("Z9 nothing: a later looter's answer does not reopen the later looters", R,
     '        cs["looted"] = True\n        if t["kind"] == "first" and not cs["first_done"]:\n'
     '            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n            cs["remaining"] = []',
     '        cs["looted"] = True\n        if True:\n'
     '            cs["first_done"], cs["first_t"] = True, rec.get("ts") or now\n            cs["remaining"] = []', "lp"),
    ("Z13 nothing: no later looters from the sightings cache", R,
     '            cs["remaining"] = []\n            cs["after"] = {k for k in MEMBERS if k != n} if run["source"] == "record" else set()',
     '            cs["remaining"] = []\n            cs["after"] = {k for k in MEMBERS if k != n}', "lp"),
    # Supervisor msg_6391c15f140f (rule wow:team:owen-five:rule:loot-never-destroy:v1): loot+ never destroys an item:
    # the send layer refuses the tool; one short of room is skipped (his loot to one with room); nobody with room:
    # need_vendor (the line, the state, the summary)
    ("V1 never destroy: the send layer refuses it", R, "            if tool in FORBIDDEN_TOOLS:\n                if self._on_refuse",
     "            if False:\n                if self._on_refuse", "lp"),
    ("V1 never destroy: every send goes through the layer", R,
     "        self.live, self.walker = NeverDestroy(live, self._refused), walker", "        self.live, self.walker = live, walker",
     "lp"),
    ("V1 never destroy: a refusal is no call", R, '            if getattr(e, "refused", False):',
     "            if False:", "lp"),
    ("V2 room: one short is skipped", R, "        if free is None or free >= need:\n            return True\n        run = self.run",
     "        if True:\n            return True\n        run = self.run", "lp"),
    ("V2 room: a stack not full needs no slot", R,
     '        need = bags.need_free(t["kind"], self.cfg, bool(t.get("partial")))',
     '        need = bags.need_free(t["kind"], self.cfg)', "lp"),
    ("V2 room: the runner's task keeps partial", R, '"quest": t.get("quest"), "partial": t.get("partial"),',
     '"quest": t.get("quest"), "partial": None,', "lp"),
    ("V2 room: the plan's full corpses get a skip line", R,
     '                    self._log("skip", run=run["n"], corpse=s.get("name"), id=s.get("id"), why=s["why"])',
     "                    pass", "lp"),
    ("V3 vendor: only when everyone is short", R,
     "        if any(f is None or f >= need for f in free.values()):\n            return False",
     "        if False:\n            return False", "lp"),
    ("V3 vendor: one line while it stands", R, "        if self.vendor is None:\n            text = (",
     "        if True:\n            text = (", "lp"),
    ("V3 vendor: it ends once one has room", R, "        if self.vendor is not None:\n            self._vendor_end(rec, now)",
     "        if False:\n            self._vendor_end(rec, now)", "lp"),
    ("V3 vendor: the plan's full skips ask", R, '            self._vendor("first", rec2, now)', "            pass", "lp"),
    ("V3 vendor: what did not fit asks too", R, '        self._vendor("own", rec, now)', "        pass", "lp"),
    ("V3 vendor: in the state", R, '"need_vendor": None if self.vendor is None else',
     '"need_vendor": None if True else', "lp"),
    ("V3 vendor: in the summary", R, '"skipped": run["skipped"], "vendor": run["vendor"]})',
     '"skipped": run["skipped"], "vendor": None})', "lp"),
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
