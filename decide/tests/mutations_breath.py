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
water_air", is the low 1 fix itself: "low1 a resume clears water_air again" is its reverse). The "w6a" ones (W6a, swim at
the surface, reviews/review-breath-w6a-20261209.md): the reviewer's mutations that still apply (its survivors M10, M13,
M16, M21 among them) and one or more for each item of its fix round (Supervisor msg_73b10123f57e). The "bpa" ones: the
three lows of reviews/review-breath-w1-w5-postapproval-20261209.md (its survivors y2, y5, y7 among them). The "fu" ones:
the W6a post-approval round (reviews/review-breath-w6a-followup-20261209.md): the switch breath_main_above (Supervisor
msg_92a96be42322), its lows 1 and 2, and the 15 mutants of its item 4 that no test killed on e80213f (x26 there is
low 1's fix itself; "fu low1 the entry forgotten far again" is its reverse). The "pa" ones: the four survivors of the
W6a post-approval review (reviews/review-breath-w6a-postapproval-20261209.md: p1, p3, p4, q1), small batch item 8. The
"s3" ones: shore_main takes no main aboard a transport (small-3 fix round 4, review-small3-followup3-20261210 item 4;
after the merge with small-4 the rule is on_dry_ground's). The "deck" ones: no dry or air point on a deck, docked or
sailing (merge-s34 item 2, Supervisor msg_314d55adc34e / msg_3cd1b82ea22a); the "map" ones: the air point carries its
map and counts on its own map only (Supervisor msg_8cbe952e2525)."""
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
LW = ["longmove.tests.test_water", "longmove.tests.test_engine"]
B, S = "decide/trees/breath.py", "decide/trees/shared.py"
E, V = "longmove/engine.py", "longmove/live.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item 1 (the main's place and its own dry points as two ways, shore_main / shore_own): replaced by small-4 A's dry
    # ways (decide/tests/mutations_small4.py, its a-rows), the three mutations of them taken out with the code
    # item 2: no follow after a surfacing until out of the water with the bar gone or full
    # (small-4 B moved these three lines: the wait's start also asks whether the main is in the water, b_follow's
    # branch begins with it, and "a main without air" is part of breath.main_wet now)
    ("fix2 no follow wait set", B, '            wait = bool(ep.get("unfollowed")) and (not _dry_again(c, r) or wet)',
     "            wait = False", D),
    ("fix2 b_follow ignores the wait", S, "    if after:\n        if breath.main_wet(", "    if False:\n        if breath.main_wet(", D),
    ("fix2 walks to a main without air", B, '(col.get("swimming") is True or drains(c, name))',
     '(col.get("swimming") is True)', D),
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
    ("fix3 the main stops in the water", E, "        to = self._main_air_point(mm, mp)\n        return (to, \"air\")",
     "        to = None\n        return (to, \"air\")", LE),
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
    ("fix3 the stop halts in the water", E, '                                      halt_at=to, air_from=mp, floor=how == "floor")',
     '                                      halt_at=None, air_from=mp, floor=how == "floor")', LE),
    ("fix3(a) follows during the water wait", E, "        if wet:\n            main_wet = any(",
     "        if wet:\n            self._follow(mem, mp, now)\n            main_wet = any(", LE),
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
     'or age is None or age > DRY_FRESH_S or mp is None or aboard(c):',   # the deck check after it (merge-s34)
     "or age is None or age > DRY_FRESH_S or aboard(c):", D),
    # item 6 (low; Supervisor: "卡住提前" only out of a fight); since low 2 the fight is left out in due() and the
    # stuck line, not in stuck()
    ("fix6 early in a fight", B, "    if stuck(c, r) and not standing_fight(c):\n        if st == 2:",
     "    if stuck(c, r):\n        if st == 2:", D),
    ("fix6 the fight flag ignored", B, "    return bool(f) if f is not None else", "    return False if f is not None else",
     D),
    # the review's 8 survivors (item 9)
    # (three of them were in shore_main / shore_own, which small-4 A replaced: their checks on a member's map, life and
    # a dry point's map are mutations_small4.py's a-rows now)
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
     '        # keeps water_air: review-breath-w1-w5-followup-20261209 low 1). Only when a fresh status says the main\n'
     '        # breathes: one too old says nothing about its air (_under_water leaves it out), and a dive counted again after\n'
     '        # it stopped the move as "这段路线在水下" (review-breath-w1-w5-postapproval-20261209 low 2)\n'
     '        if self._air(mm) == "ok":\n'
     '            w["water_air"] = None\n',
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
    # W6a (breath-w d2526c9 / 28bcfcf, cherry-picked): the reviewer's mutations (review-breath-w6a-20261209, its
    # %TEMP%/2/w6a-review/mutate.py M01-M22) that still apply, the four survivors M10, M13, M16, M21 among them (item 11)
    ("w6a M01 the step is not raised", E,
     "out = carrot if floor is None or carrot[2] >= floor else [carrot[0], carrot[1], floor]", "out = carrot", LE),
    ("w6a M02 walk_pos is mp", E, '        if w.get("swim_floor") is None or not path:\n            return mp',
     "        if True:\n            return mp", LE),
    ("w6a M05 no margin", E, 'seen = {"z": p[2], "floor": p[2] - c["surface_margin_yd"],', 'seen = {"z": p[2], "floor": p[2],', LE),
    ("w6a M06 never forgotten far off", E,
     '(not swim or (s["how"] == "seen" and d3(mp, s["at"]) > c["surface_forget_yd"]))', "(not swim)", LE),
    ("w6a M07 no confirmation", E, 's["at"] = list(p)   # someone breathes', "pass   # someone breathes", LE),
    ("w6a M10 the step's at is the path's depth", E, "at = mp if floor is None else (self.last_mp or mp)", "at = mp", LE),
    ("w6a M11 at_floor is mp", E, "if mp is None or floor is None or mp[2] >= floor or swimming is False:", "if True:", LE),
    ("w6a M13 the swim text in any phase", E, 'if floor is None or not s or self.phase != "moving":',
     "if floor is None or not s:", LE),
    ("w6a M16 a re-plan without walk_pos", E,
     "mp = self._walk_pos(mp)                     # W6a: under a swim floor, the new path", "pass  # ", LE),
    ("w6a M18 the walk without walk_pos", E, '        mp = self._walk_pos(mp)\n        if w["path"] is None:',
     '        if w["path"] is None:', LE),
    ("w6a M19 W5 halts the main short of air in the water", E, '        if up is not mp:\n            return up, "floor"',
     '        if False:\n            return up, "floor"', LE),
    ("w6a M21 a line for every raise", E, 'new["z"] - s["z"] >= SURFACE_LOG_YD', 'new["z"] - s["z"] >= 0.0', LE),
    ("w6a M22 no swim key", E, '**({"swim": self._swim_text()} if self._swim_text() else {}),', "", LE),
    # the W6a fix round (review-breath-w6a-20261209 items 1-10, Supervisor msg_73b10123f57e)
    ("w6a fix1a the entry is the main's z", E,
     'if d and d.get("map") == mm.get("map") and d2(d["pos"], mp) <= c["surface_near_yd"]:', "if False:", LE),
    ("w6a fix1a the dry z without the margin", E, 's = {"z": z, "floor": z - c["surface_margin_yd"], "src": "dry"}',
     's = {"z": z, "floor": z, "src": "dry"}', LE),
    ("w6a fix1a the dry point is where it stands now", E,
     "            at_read = [x for x in tr if x[0] <= ts - age]", "            at_read = list(tr)", LE),
    ("w6a fix1a a dry point of another map", E, 'if d and d.get("map") == mm.get("map") and d2(',
     "if d and d2(", LE),
    ("w6a fix1b no lift", E, 'lift = bool(w.get("swim_start") and floor', 'lift = bool(False and floor', LE),
    ("w6a fix1b the lift ignores the backoff", E,
     "        if new or again or lift:\n            if self._held(self.main):",
     '        if lift and not new:\n            return self._send_step(mp, w["sent"], again=True, lift=True)\n'
     "        if new or again or lift:\n            if self._held(self.main):", LE),
    ("w6a fix1b the lift again and again", E, '        if floor is not None:\n            w.pop("swim_start", None)',
     '        if False:\n            w.pop("swim_start", None)', LE),
    ("w6a fix2 old samples count", E,
     "and not short_of_air(m) and age is not None and age <= SURFACE_FRESH_S", "and not short_of_air(m)", LE),
    ("w6a fix2 no cap above the main", E, "cap = mp[2] + SURFACE_ABOVE_YD if fresh(mem.get(self.main) or {}) else None",
     "cap = None", LE),
    ("w6a fix2 a cap also over a main short of air", E,
     "cap = mp[2] + SURFACE_ABOVE_YD if fresh(mem.get(self.main) or {}) else None",
     "cap = mp[2] + SURFACE_ABOVE_YD", LE),
    ("w6a fix8 a lower sample replaces the entry at once", E,
     "if last and last[0] == n and abs(last[1] - p[2]) <= SURFACE_CONFIRM_YD and ts > last[2]:", "if True:", LE),
    ("w6a fix8 any lower one twice", E,
     "if last and last[0] == n and abs(last[1] - p[2]) <= SURFACE_CONFIRM_YD and ts > last[2]:",
     "if last and ts > last[2]:", LE),
    ("w6a fix3 no raise in the wait", E, "                self._water_raise(mp, w, swims, main_wet)", "                pass", LE),
    ("w6a fix3 a raise for every small rise", E,
     "        if last is not None and floor < last + SURFACE_RAISE_YD:\n            return",
     "        if False:\n            return", LE),
    ("w6a fix5 other halts in the water", E, "                if up is not mp:\n                    mp, air_from, floor = up, mp, True",
     "                if False:\n                    mp, air_from, floor = up, mp, True", LE),
    ("w6a fix5 a floor halt for one ashore", E, "up = self._at_floor(mp, self.w, swimming=bool(swimming))",
     "up = self._at_floor(mp, self.w, swimming=True)", LE),
    ("w6a fix6 no deep-end stop", E, "        if deep:\n            return self._stop(deep)",
     "        if False:\n            return self._stop(deep)", LE),
    ("w6a fix7 stuck at the path's depth", E, 'self.log("stuck", at=r1(self._real(mp)),', 'self.log("stuck", at=r1(mp),', LE),
    ("w6a fix7 the re-plan's path at the path's depth", E, "at=r1(self._real(mp)))                # W6a item 7",
     "at=r1(mp))                # W6a item 7", LE),
    ("w6a fix10 the swim text in pauses", E,
     "        if (self.wait and self.wait[0] in SWIM_QUIET) or self.lt is not None or self.lp is not None:\n"
     "            return None", "        if False:\n            return None", LE),
    ("w6a fix4 no main_up", B, '        if main_above_on(c) and main_above(c):\n            return "main_up"',
     '        if False:\n            return "main_up"', D),
    ("w6a fix4 main_up ends at stage 1", B,
     '    if began and (st == 2 or (began == "main_up" and main_above_on(c))):', "    if began and st == 2:", D),
    ("w6a fix4 the stage 1 reset ends main_up", B,
     '    if st == 1 and not (ep.get("surfacing") == "main_up" and main_above_on(c)):', "    if st == 1:", D),
    ("w6a fix4 a main below counts", B, "and mine is not None and its is not None and its - mine >= RISE_MIN_YD",
     "and mine is not None and its is not None", D),
    ("w6a fix4 a main short of air counts", B, '            and (col.get("breath") or {}).get("state") != "draining"\n',
     "", D),
    ("w6a fix4 a main ashore counts", B, '            and col.get("swimming") is True and age is not None',
     "            and age is not None", D),
    ("w6a fix4 main_up while it moves", B, "    if stuck(c, r) and not standing_fight(c):\n        if st == 2:",
     "    if not standing_fight(c):\n        if st == 2 and stuck(c, r):", D),
    # the three lows of review-breath-w1-w5-postapproval-20261209 (its mutate_extra.py y2, y5, y7 survived on 2aa120e)
    ("bpa low1 no send-up in a new wait of the same dive", E,
     '                elif w.get("water_air") is not None:\n                    # the main still short of air in a new wait',
     '                elif False:\n                    # the main still short of air in a new wait', LE),
    ("bpa low2 a stale status clears water_air", E, '        if self._air(mm) == "ok":\n            w["water_air"] = None',
     '        if True:\n            w["water_air"] = None', LE),
    ("bpa low3 y2 air_walk ignores the backoff", E,
     "                elif main_ok and self._air_walk_due(n, mp, now) and not self._held(n):",
     "                elif main_ok and self._air_walk_due(n, mp, now):", LE),
    ("bpa low3 y5 a follow every round", E, "                        self.follow_t[n] = now\n",
     "                        pass\n", LE),
    ("bpa low3 y7 a travel hold is stuck for the healer / mage only", B, "    return fighting(c) and not travel_hold(c)",
     '    return fighting(c) and not (travel_hold(c) and c.name in ("Owenheal", "Owenfrost"))', D),
    # the W6a post-approval round (reviews/review-breath-w6a-followup-20261209.md): Supervisor msg_92a96be42322's
    # switch breath_main_above (default off), lows 1 and 2, and the review's surviving mutants of its item 4 (its
    # %TEMP%/2/w6a-fu/tools/mutate_fu.py x1-x25, d1-d6; x26 is low 1's fix itself: "fu low1 ..." is its reverse)
    ("fu switch: main_up without the switch", B, "        if main_above_on(c) and main_above(c):",
     "        if main_above(c):", D),
    ("fu switch: read as truthy, not true", B, "    return c.setting(MAIN_ABOVE_SWITCH, False) is True",
     "    return bool(c.setting(MAIN_ABOVE_SWITCH, False))", D),
    ("fu switch: off keeps a stage-1 main_up", B,
     '    if st == 1 and not (ep.get("surfacing") == "main_up" and main_above_on(c)):',
     '    if st == 1 and ep.get("surfacing") != "main_up":', D),
    ("fu switch: on by default", B, "    return c.setting(MAIN_ABOVE_SWITCH, False) is True",
     "    return c.setting(MAIN_ABOVE_SWITCH, True) is True", D),
    ("fu low1 the entry forgotten far again", E,
     '(not swim or (s["how"] == "seen" and d3(mp, s["at"]) > c["surface_forget_yd"]))',
     '(not swim or d3(mp, s["at"]) > c["surface_forget_yd"])', LE),
    ("fu low1 the step kept when the floor goes", E,
     '            w["sent"] = None    # follow-up low 1', '            pass    # follow-up low 1', LE),
    ("fu low1 the step cleared ashore too", E,
     '        if swim and floor_was is not None and w["swim_floor"] is None:',
     '        if floor_was is not None and w["swim_floor"] is None:', LE),
    ("fu low2 ticks, not records", E,
     "abs(last[1] - p[2]) <= SURFACE_CONFIRM_YD and ts > last[2]:", "abs(last[1] - p[2]) <= SURFACE_CONFIRM_YD:", LE),
    ("fu low2 the view's ts ignored", E, '        ts = num((self.view_now or {}).get("ts"), self.deps.clock())',
     "        ts = self.deps.clock()", LE),
    ("fu x1 seen_low kept across records (two ever, not two in a row)", E, '        w["seen_low"] = low\n',
     '        w["seen_low"] = low or w.get("seen_low")\n', LE),
    ("fu x2 lift also when the walked step is above the floor", E,
     'w["sent"] is not None and w["sent"][2] < floor)', 'w["sent"] is not None)', LE),
    ("fu x4 main_dry also when swimming is unknown", E,   # merge-s34: the aboard check after it
     'if mm.get("swimming") is False and age is not None and not aboard:',
     'if not mm.get("swimming") and age is not None and not aboard:', LE),
    ("fu x5 entry dry point at any distance", E,
     'if d and d.get("map") == mm.get("map") and d2(d["pos"], mp) <= c["surface_near_yd"]:',
     'if d and d.get("map") == mm.get("map"):', LE),
    ("fu x6 deep end before the last path point", E,
     'if floor is None or t is None or not path or not w.get("final") or w.get("i", 0) < len(path) - 1:',
     'if floor is None or t is None or not path or not w.get("final"):', LE),
    ("fu x8 water_raise up to the floor itself", E,
     'if floor is None or not swims or mp[2] >= floor - SURFACE_RAISE_YD:',
     'if floor is None or not swims or mp[2] >= floor:', LE),
    ("fu x11 swim text during loot", E,
     'if (self.wait and self.wait[0] in SWIM_QUIET) or self.lt is not None or self.lp is not None:',
     'if (self.wait and self.wait[0] in SWIM_QUIET):', LE),
    ("fu x12 swim text during rest", E,
     'SWIM_QUIET = ("fight", "retreat", "rest", "rest_start", "loot", "grace", "transport", "sheep")',
     'SWIM_QUIET = ("fight", "retreat", "loot", "grace", "transport", "sheep")', LE),
    ("fu x25 no halt in a new wait when nothing is found (W6a deviation 6)", E,
     '                    if to:\n                        self._halt_main(to, air_from=mp, floor=how == "floor")\n'
     '                    else:\n                        self._halt_main(mp)\n'
     '            if w.get("water_air") is None and main_wet:',
     '                    if to:\n                        self._halt_main(to, air_from=mp, floor=how == "floor")\n'
     '            if w.get("water_air") is None and main_wet:', LE),
    ("fu d1 main_above at any distance", B, '            and dist(c.my.get("pos"), i["pos"]) <= SHORE_MAX_YD):',
     "            ):", D),
    ("fu d2 main_above on another map", B,
     '    if (isinstance(i, dict) and i.get("state") == "alive" and same_map(i.get("map"), c.my.get("map"))\n',
     '    if (isinstance(i, dict) and i.get("state") == "alive"\n', D),
    ("fu d3 main_above with a dead main", B,
     '    if (isinstance(i, dict) and i.get("state") == "alive" and same_map(',
     '    if (isinstance(i, dict) and same_map(', D),
    ("fu d4 main_above with an old status", B,
     '            and col.get("swimming") is True and age is not None and age <= STALE_S\n',
     '            and col.get("swimming") is True\n', D),
    ("fu d6 main_up not in a travel hold", B, "        if main_above_on(c) and main_above(c):",
     "        if main_above_on(c) and main_above(c) and not fighting(c):", D),
    # "pa": the four survivors of reviews/review-breath-w6a-postapproval-20261209.md (p1, p3, p4, q1; small batch
    # item 8), killed by the tests the review asked for
    ("pa p1 a src here entry forgotten far", E,
     'if s is not None and (not swim or (s["how"] == "seen" and d3(mp, s["at"]) > c["surface_forget_yd"])):',
     'if s is not None and (not swim or ((s["how"] == "seen" or s.get("src") == "here")'
     ' and d3(mp, s["at"]) > c["surface_forget_yd"])):', LE),
    ("pa p3 the step cleared in every tick without a floor", E,
     'if swim and floor_was is not None and w["swim_floor"] is None:', 'if swim and w["swim_floor"] is None:', LE),
    ("pa p4 the step cleared when the floor changes", E,
     'if swim and floor_was is not None and w["swim_floor"] is None:', 'if swim and floor_was != w["swim_floor"]:', LE),
    ("pa q1 a started main_up goes on with the switch off", B,
     'if began and (st == 2 or (began == "main_up" and main_above_on(c))):',
     'if began and (st == 2 or began == "main_up"):', D),
    # "s3": small-3 fix round 4 (review-small3-followup3-20261210 item 4, Supervisor msg_314d55adc34e): a main aboard a
    # transport (docked or sailing) is no shore for shore_main; after the merge with small-4 (its dry ways replaced
    # shore_main) the rule is on_dry_ground's (dry_member: the main's place is a member's)
    ("s3 on_dry_ground: a main aboard by the indicators is dry ground", B,
     'and not i.get("transport") and not col.get("transport")\n            and col.get("swimming") is False',
     'and not col.get("transport")\n            and col.get("swimming") is False', D),
    ("s3 on_dry_ground: a main aboard by its own status is dry ground", B,
     'and not i.get("transport") and not col.get("transport")\n            and col.get("swimming") is False',
     'and not i.get("transport")\n            and col.get("swimming") is False', D),
    # "deck": the hard rule after the merge of small-3 and small-4 (Supervisor msg_314d55adc34e / msg_3cd1b82ea22a): a
    # ship's deck never counts as dry land, no dry or air point is kept while aboard (test_breath.DeckNoDryLand)
    ("deck its own dry point on a deck", B, " or mp is None or aboard(c):\n        return\n    _add_dry(c, DRY,",
     " or mp is None:\n        return\n    _add_dry(c, DRY,", D),
    ("deck its air point on a deck", B, "        if pos and not aboard(c):     # no air point on a deck",
     "        if pos:     # no air point on a deck", D),
    ("deck the main's trail on a deck", B, "    if aboard(c, name):\n        return\n    age = status_age(c, name)\n",
     "    age = status_age(c, name)\n", D),
    ("deck the wait ashore on a deck", B, '"ashore": c.me.get("swimming") is False and not aboard(c), "at"',
     '"ashore": c.me.get("swimming") is False, "at"', D),
    ("deck aboard: not its own status", B,
     '.get("transport") or (getattr(c, "me", None) or {}).get("transport"))', '.get("transport"))', D),
    ("deck aboard: not its indicators", B,
     'return bool((getattr(c, "my", None) or {}).get("transport") or (getattr(c, "me", None)',
     'return bool((getattr(c, "me", None)', D),
    ("deck aboard: not a member's status", B,
     'return bool((isinstance(i, dict) and i.get("transport")) or (c.collected.get(name) or {}).get("transport"))',
     'return bool(isinstance(i, dict) and i.get("transport"))', D),
    ("deck aboard: not a member's indicators", B,
     'return bool((isinstance(i, dict) and i.get("transport")) or (c.collected.get(name) or {}).get("transport"))',
     'return bool((c.collected.get(name) or {}).get("transport"))', D),
    # small-3's group 5 (test_breath.BesideTheShip): what keeps the deck out for the one beside the ship is Context's
    # away (decide/context.py _area); without it the main on the deck leads him back to the ship
    ("deck group5 a member aboard is here", "decide/context.py",
     'elif n != self.name and isinstance(i, dict) and (i.get("flying") or i.get("transport")):',
     'elif n != self.name and isinstance(i, dict) and i.get("flying"):', D),
    # "map" (Supervisor msg_8cbe952e2525, test_breath.AirPointMap): the air point carries its map, air / air_far and the
    # dry trails take only a point of the member's current map, both known
    ("map the air point without its map", B, '"map": c.my.get("map"), "t": c.now}', '"t": c.now}', D),
    ("map an air point of another map counts", B,
     '        if air.get("map") is None or air["map"] != c.my.get("map"):\n', '        if False:\n', D),
    ("map an air point without a map counts", B,
     '        if air.get("map") is None or air["map"] != c.my.get("map"):\n',
     '        if air.get("map") is not None and air["map"] != c.my.get("map"):\n', D),
    ("map an air point counts while this map is not known", B,
     '        if air.get("map") is None or air["map"] != c.my.get("map"):\n',
     '        if air.get("map") is None or (c.my.get("map") is not None and air["map"] != c.my.get("map")):\n', D),
    ("map a dry trail while this map is not known", B, "    if mymap is None:\n        return []\n", "", D),
    # ... longmove's side (merge-s34 item 3; test_water.DeckIsNoPoint / ShoreBackAboard): W5's main_air and W6a's
    # main_dry take no reading aboard, _shore_back neither starts for nor arrives with a main aboard
    ("deck longmove main_air read aboard", E, 'if self._air(mm) == "ok" and age is not None and not aboard:',
     'if self._air(mm) == "ok" and age is not None:', LW),
    ("deck longmove main_air at a position seen aboard", E,
     "if seen and seen[-1][2] is not None and not seen[-1][3]:", "if seen and seen[-1][2] is not None:", LW),
    ("deck longmove main_dry read aboard", E, 'if mm.get("swimming") is False and age is not None and not aboard:',
     'if mm.get("swimming") is False and age is not None:', LW),
    ("deck longmove main_dry at a position seen aboard", E,
     "if at_read and at_read[-1][2] is not None and not at_read[-1][3]:", "if at_read and at_read[-1][2] is not None:",
     LW),
    ("deck longmove shore_back for a main aboard", E,
     'if not far or mm.get("swimming") is not True or mm.get("transport"):',
     'if not far or mm.get("swimming") is not True:', LW),
    ("deck longmove aboard is there", E, '        there = not mm.get("transport") and (d2(mp, to)',
     '        there = (d2(mp, to)', LW),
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


def main(argv, all_muts=None, prefix="mut-breath-"):
    """all_muts / prefix: another script's table and its copy's folder name (decide/tests/mutations_small1.py)."""
    keep = "--keep" in argv
    only = {a for a in argv if not a.startswith("--")}
    muts = [m for m in (MUTS if all_muts is None else all_muts) if not only or m[0] in only]
    work = pathlib.Path(tempfile.mkdtemp(prefix=prefix))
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
