"""Mutation runs for the small batch small-4 (Supervisor msg_5486c43a8f97, after 2026-12-10 08:39-08:43 UTC in the
Duskwood river). Not a test module (unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_small4.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: a the guards' surfacing walks to a dry point 8 yd off first, "up" at most once (decide/trees/breath.py); b just
surfaced, no follow or walk back into the water while the main swims: ashore, then wait (breath.py, shared.b_follow);
c longmove's water memory: W5's "这段路线在水下" stop remembered, a later start near it refused (longmove/water.py,
engine.py, http.py, live.py).
Left out as equivalent or not worth a test: reach_yd from the raw bar instead of the counted-down one (0.2 s of age,
under a yard of reach); _keep_main_dry after the own stale-status return (only while its own status is older than
10 s); b: _main_wet without its "not itself" (only b_follow reads the wait, and no healer or mage is in the lead chain,
so b_follow never has itself as the main); c: the first walk's start moved to where the main stands (_water_lines:
the plans start their first walk at the main anyway), the 2-D distance (line_d2 is danger.py's, tested there).
Fix round of review-small4-20261210 (the rows below their item's: medium 1 the air point's reach; low 3 surface_there;
low 4 the 4 yd height cap; low 6 the water.json writes; low 7 the text's place id; low 8 the reviewer's m3, m6, m7, m8;
Supervisor msg_a7f6798a3bf4 (2) the main_wait key line; low 5 the water radii 40 / 15; medium 2 the main walks back
beside one waiting ashore, Supervisor msg_ce1b1a40d89b).
Fix round 2 of review-small4-followup-20261210 (the rows at the end): medium 1 only the healer's and the mage's wait
ashore counts (b_follow publishes it, longmove trusts only follow_skip members); medium 2 the air point out of reach
is the last way (air_far), not dropped; low 3 (Supervisor msg_b573c176f050 (1) as refined in msg_f00e1f36899d) the
height cap by the point's source, a teammate's point 8 yd in every tier (the rows after low 4's).
merge-s34 fix round of review-merge-s34-20261210 (Supervisor msg_f15b3db74045 (1), the last rows): the start of a walk
segment (D') hands one waiting ashore for a swimming main to _shore_back, its wait cleared, no lift in that tick.
Left out as equivalent: _seen_t's collector time replaced by now (the Party fixture's source ts is its now); there_t
also kept for "up" (w_there_unread leaves "up" out itself); main_wait's clock from the shore wait's ashore_t (set in the
same pass as wet_t, never before: the shore wait also needs the main in the water)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

D = ["decide.tests.test_breath"]
DB = ["decide.tests.test_breath", "decide.tests.test_shared_follow", "decide.tests.test_follow_resend"]
LW = ["longmove.tests.test_water"]
B, S = "decide/trees/breath.py", "decide/trees/shared.py"
E, WM, H, V = "longmove/engine.py", "longmove/water.py", "longmove/http.py", "longmove/live.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # item a: a dry point 8 yd off in 2-D that it can reach first; up at most once
    ("a up first again", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any", "air_far")',
     'WAYS = ("up",) + DRY_WAYS + ("air", "dry_any", "air_far")', D),
    ("a members before its own trail", B, 'DRY_WAYS = ("dry_own", "dry_member", "dry_main")',
     'DRY_WAYS = ("dry_member", "dry_own", "dry_main")', D),
    ("a the main's trail before the members", B, 'DRY_WAYS = ("dry_own", "dry_member", "dry_main")',
     'DRY_WAYS = ("dry_own", "dry_main", "dry_member")', D),
    ("a no dry_any", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any", "air_far")', 'WAYS = DRY_WAYS + ("up", "air", "air_far")',
     D),
    ("a straight above counts", B, "MIN_AWAY_YD = 8.0\n", "MIN_AWAY_YD = 0.0\n", D),
    ("a 7 yd", B, "MIN_AWAY_YD = 8.0\n", "MIN_AWAY_YD = 7.0\n", D),
    ("a 8 yd in 3-D", B, "        if _d2(pos, p) < MIN_AWAY_YD:", "        if dist(pos, p) < MIN_AWAY_YD:", D),
    ("a no reach check", B, "        elif dist(pos, p) > reach:", "        elif False:", D),
    ("a reach without the spare seconds", B,
     "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S) / REACH_DETOUR)",
     "return max(0.0, SWIM_YD_S * float(left_s) / REACH_DETOUR)", D),
    ("a reach without the detour", B, "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S) / REACH_DETOUR)",
     "return max(0.0, SWIM_YD_S * (float(left_s) - REACH_SPARE_S))", D),
    ("a up unlimited", B, "UP_TRIES = 1   #", "UP_TRIES = 99  #", D),
    ("a up never", B, "UP_TRIES = 1   #", "UP_TRIES = 0   #", D),
    ("a up not counted", B, '    if how == "up":\n        ep["up_n"] = ep.get("up_n", 0) + 1\n', "", D),
    ("a up's count kept from stage 1", B, '        ep["failed"], ep["up_n"] = [], 0\n', "", D),
    ("a its own trail oldest first", B, "for p in reversed(c.memory.get(key) or [])", "for p in (c.memory.get(key) or [])", D),
    ("a members farthest first", B,
     '    near = sorted((dist(pos, i["pos"]), n, i["pos"]) for n, i in c.members.items() if on_dry_ground(c, n))',
     '    near = sorted(((dist(pos, i["pos"]), n, i["pos"]) for n, i in c.members.items() if on_dry_ground(c, n)),'
     ' reverse=True)', D),
    ("a a swimming member is on dry ground", B, '            and col.get("swimming") is False and age',
     '            and col.get("swimming") is not True and age', D),   # the merge with small-3 moved the line
    ("a a member's old status counts", B, " and age is not None and age <= MEMBER_DRY_FRESH_S)",
     " and age is not None)", D),
    ("a 10 s fresh", B, "MEMBER_DRY_FRESH_S = 3.0\n", "MEMBER_DRY_FRESH_S = 10.0\n", D),
    ("a a dead member counts", B, 'return (name != c.name and isinstance(i, dict) and i.get("state") == "alive" and',
     'return (name != c.name and isinstance(i, dict) and', D),
    ("a itself counts as a member", B, 'return (name != c.name and isinstance(i, dict)', 'return (isinstance(i, dict)', D),
    ("a a member on another map counts", B,
     '            and same_map(i.get("map"), c.my.get("map")) and not i.get("transport")',
     '            and not i.get("transport")', D),
    ("a the main's trail of any main", B, '{"source": "main_dry", "member": name}, who=name)',
     '{"source": "main_dry", "member": name}, who=None)', D),
    ("a the main's trail without a fresh status", B,
     '    if (c.collected.get(name) or {}).get("swimming") is not False or age is None or age > DRY_FRESH_S:',
     '    if (c.collected.get(name) or {}).get("swimming") is not False:', D),
    ("a the main's trail while it swims", B,
     '    if (c.collected.get(name) or {}).get("swimming") is not False or age is None or age > DRY_FRESH_S:',
     '    if (c.collected.get(name) or {}).get("swimming") is True or age is None or age > DRY_FRESH_S:', D),
    ("a the main's trail not kept", B, "    _keep_main_dry(c)        #", "    pass        #", D),
    ("a no who filter when kept", B, "           and all(p.get(k) == v for k, v in tag.items())]", "           ]", D),
    ("a a failed point taken again", B, "        elif _failed(ep, p):\n", "        elif False:\n", D),
    ("a a refused point not failed", B, '    _fail(ep)\n    return _go(c, "refused"', '    return _go(c, "refused"', D),
    ("a a stalled point not failed", B, '    _fail(ep)\n    return _go(c, "no_progress"', '    return _go(c, "no_progress"',
     D),
    ("a no second pass when all failed", B, "        if again or not ep.get(\"failed\"):", "        if True:", D),
    ("a there without air is progress", B, "    if _d2(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n", "", D),
    ("a there judged in 3-D", B, "    if _d2(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n",
     "    if dist(pos, up[\"to\"]) <= ARRIVE_YD:\n        return 0.0\n", D),
    ("a dry_any takes a point straight above", B, "            if _d2(pos, p) > ARRIVE_YD and not _failed(ep, p)",
     "            if not _failed(ep, p)", D),
    ("a dry_any takes a failed point", B, "            if _d2(pos, p) > ARRIVE_YD and not _failed(ep, p)",
     "            if _d2(pos, p) > ARRIVE_YD", D),
    ("a nothing known: up", B, "        return HOLD    # nothing known to swim to",
     '        return {"do": "move", "pos": _up_point(pos), "why": "x"}    # nothing known to swim to', D),
    ("a nothing known: a line every look", B, '        if old is None or old["how"] != "none" or why == "first":',
     "        if True:", D),
    ("a found after none not said", B, '        why = "found"\n', "        pass\n", D),
    ("a a failed air point again", B, '        if _failed(ep, air["pos"]):\n            return None, "failed"\n', "", D),
    # the fix round of review-small4-20261210 (medium 1): the air point out of reach is skipped like a dry point
    ("a air out of reach taken", B, '        if how == "air" and dist(pos, air["pos"]) > reach_yd(r["left_s"]):\n',
     "        if False:\n", D),
    # low 4 (Supervisor msg_ce1b1a40d89b): a dry point at most 4 yd above it, in every tier; since fix round 2 the cap
    # by the point's source (Supervisor msg_b573c176f050 (1) / msg_f00e1f36899d): a teammate's point 8 yd
    ("a no height cap (930baf1)", B, "    return me is not None and its is not None and its - me > up_cap(ref)\n",
     "    return False\n", D),
    ("a a 5 yd cap", B, "DRY_MAX_UP_YD = 4.0\n", "DRY_MAX_UP_YD = 5.0\n", D),
    ("a 4 yd up itself is too high", B, "its - me > up_cap(ref)\n", "its - me >= up_cap(ref)\n", D),
    ("a the cap in 3-D", B, "    return me is not None and its is not None and its - me > up_cap(ref)\n",
     "    return me is not None and its is not None and dist(pos, p) > up_cap(ref) * 7\n", D),
    ("a dry_any without the cap", B, "            if _high(pos, p, ref):\n                continue", "            pass", D),
    ("a high reported as near", B, '        elif _high(pos, p, ref):\n            seen.add("high")',
     '        elif _high(pos, p, ref):\n            seen.add("near")', D),
    ("a a teammate's point 4 yd too (77c5a1d)", B,
     '    return DRY_MEMBER_MAX_UP_YD if (ref or {}).get("source") == "member" else DRY_MAX_UP_YD\n',
     "    return DRY_MAX_UP_YD\n", D),
    ("a 8 yd from every source", B,
     '    return DRY_MEMBER_MAX_UP_YD if (ref or {}).get("source") == "member" else DRY_MAX_UP_YD\n',
     "    return DRY_MEMBER_MAX_UP_YD\n", D),
    ("a the main's trail counted as a teammate's point", B, '(ref or {}).get("source") == "member" else',
     '(ref or {}).get("source") in ("member", "main_dry") else', D),
    ("a dry_any's teammate points 4 yd (dry_member 8 only)", B,
     "            if _high(pos, p, ref):\n                continue", "            if _high(pos, p, {}):\n                continue",
     D),
    ("a dry_member's points 4 yd (dry_any 8 only)", B, '        elif _high(pos, p, ref):\n            seen.add("high")',
     '        elif _high(pos, p, {}):\n            seen.add("high")', D),
    ("a a 9 yd teammate cap", B, "DRY_MEMBER_MAX_UP_YD = 8.0\n", "DRY_MEMBER_MAX_UP_YD = 9.0\n", D),
    ("a 8 yd up itself too high for a teammate", B, "its - me > up_cap(ref)\n",
     "its - me > up_cap(ref) - (0.05 if (ref or {}).get('source') == 'member' else 0.0)\n", D),
    # low 3: "there without air" only on a status read after it first got there (the row surface_there)
    ("a there judged on a status from before (930baf1)", B, '    ("surface_there",    w_there_unread, t_hold),',
     '    ("surface_there",    lambda c: False, t_hold),', D),
    ("a there_t never set", B, '        up["there_t"] = _seen_t(c)\n', "        pass\n", D),
    ("a there_t renewed every round", B, 'and up.get("to") and pos and up.get("there_t") is None\n',
     'and up.get("to") and pos\n', D),
    ("a there_t not kept on a resend", B, '        ep["up"]["there_t"] = old["there_t"]', "        pass", D),
    ("a the resend picks again", B, '    to = _up_point(c.my["pos"]) if up["how"] == "up" else up["to"]\n',
     '    return _go(c, None)\n', D),
    # item b: just surfaced, no follow / walk back into the water while the main swims; ashore, then wait
    ("b the main in the water ignored", S, '        if breath.main_wet(c, main["name"]):', "        if False:", DB),
    ("b only a draining main counts (8d24529)", B,
     '    return age is not None and age <= STALE_S and (col.get("swimming") is True or drains(c, name))',
     "    return drains(c, name)", DB),
    ("b an old status says the main swims", B,
     '    return age is not None and age <= STALE_S and (col.get("swimming") is True or drains(c, name))',
     '    return age is not None and (col.get("swimming") is True or drains(c, name))', DB),
    ("b no step ashore", S, '            to, ref = breath.ashore_point(c) if c.me.get("swimming") is True else (None, None)',
     "            to, ref = None, None", DB),
    ("b a step ashore also on dry ground", S,
     '            to, ref = breath.ashore_point(c) if c.me.get("swimming") is True else (None, None)',
     "            to, ref = breath.ashore_point(c)", DB),
    ("b ashore to where it stands", B, "if ARRIVE_YD < dist(pos, p) <= SHORE_MAX_YD)", "if 0 < dist(pos, p) <= SHORE_MAX_YD)", DB),
    ("b ashore however far", B, "if ARRIVE_YD < dist(pos, p) <= SHORE_MAX_YD)", "if ARRIVE_YD < dist(pos, p))", DB),
    ("b ashore to a member first", B, "    for pts in (dry_own(c, pos), dry_member(c, pos)):",
     "    for pts in (dry_member(c, pos), dry_own(c, pos)):", DB),
    ("b ashore the farthest", B, "            d, k = near[0]\n", "            d, k = near[-1]\n", DB),
    ("b no wait ashore once dry", B, "        if _main_wet(c):\n            # out of the water itself",
     "        if False:\n            # out of the water itself", DB),
    ("b ok ashore with the main in the water: no wait", B,
     '            wait = bool(ep.get("unfollowed")) and (not _dry_again(c, r) or wet)',
     '            wait = bool(ep.get("unfollowed")) and not _dry_again(c, r)', DB),
    ("b a shore_wait line every round", B, '            if aft.get("ashore_t") is None:', "            if True:", DB),
    ("b the wait ashore counted from the ok", B, '{"main_wait_s": round(c.now - aft["ashore_t"], 1)}',
     '{"main_wait_s": round(c.now - aft["t"], 1)}', DB),
    ("b no ashore line", B, '        after["ashore_to"] = list(to)\n        log(c, "ashore",',
     '        after["ashore_to"] = list(to)\n        (lambda *a: None)(c, "ashore",', DB),
    ("b an ashore line every send", B, '    if after.get("ashore_to") != to:', "    if True:", DB),
    ("b the ashore step re-sent every 1.5 s", S,
     """onto dry ground ({ref['source']})") if to else None""",
     """onto dry ground ({ref['source']})", FOLLOW_MOVE_S) if to else None""", DB),
    # Supervisor msg_a7f6798a3bf4 (2): the wait's key event "main_wait" after 60 s, then at most one every 60 s
    ("b main_wait every round", B,
     '    if waited < MAIN_WAIT_EVERY_S or c.now - after.get("long_t", -1e9) < MAIN_WAIT_EVERY_S:',
     "    if waited < MAIN_WAIT_EVERY_S:", D),
    ("b main_wait counted from the ok", B, '    waited = c.now - after["wet_t"]\n', '    waited = c.now - after["t"]\n', D),
    ("b main_wait only the first", B,
     '    if waited < MAIN_WAIT_EVERY_S or c.now - after.get("long_t", -1e9) < MAIN_WAIT_EVERY_S:',
     '    if waited < MAIN_WAIT_EVERY_S or after.get("long_t") is not None:', D),
    ("b main_wait never", B, '    log(c, "main_wait", lambda:', '    (lambda *a: None)(c, "main_wait", lambda:', D),
    ("b main_wait again in the same pass's time (a slack)", B,
     '    if waited < MAIN_WAIT_EVERY_S or c.now - after.get("long_t", -1e9) < MAIN_WAIT_EVERY_S:',
     '    if waited < MAIN_WAIT_EVERY_S - TICK_SLACK_S or c.now - after.get("long_t", -1e9) < 0.0:', D),
    ("b main_wait while its own bar drains", B,
     '    if after and not ep and _main_wet(c) and (r is None or not r["draining"]):',
     "    if after and _main_wet(c):", D),
    ("b main_wait without the main in the water", B,
     '    if after and not ep and _main_wet(c) and (r is None or not r["draining"]):',
     '    if after and not ep and (r is None or not r["draining"]):', D),
    # item c: longmove's water memory (longmove/water.py, engine.py, http.py, live.py)
    ("c the stop not remembered", E, '                    self._water_learn(mm.get("map"), [r1(q) for q in pts],',
     '                    (lambda *a: None)(mm.get("map"), [r1(q) for q in pts],', LW),
    ("c only the last dive point", E,
     '                pts = (list(dive.get("pts") or [dive["at"]]) if n_dive > 1 else []) + [list(mp)]',
     "                pts = [list(mp)]", LW),
    ("c the start not refused", E, "        wet = None if ignore_water else self._water_start(plan, v0, main)",
     "        wet = None", LW),
    ("c ignore_water not heard at the start", E, "        wet = None if ignore_water else self._water_start(plan, v0, main)",
     "        wet = self._water_start(plan, v0, main)", LW),
    ("c any distance refuses", E, "                for h in self.water.hits(m, [line], line_yd):",
     "                for h in self.water.hits(m, [line], 1e9):", LW),
    ("c water_memory_yd 0 not off", E, "        if not yd or not isinstance(plan, dict):", "        if not isinstance(plan, dict):",
     LW),
    ("c the route not checked", E,   # the merge with small-3: on the cut route (_ship_wait_cut), w["path"]
     '        bad = self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])',
     '        bad = self._danger_path(mp, w["path"], seg)', LW),
    ("c the route check without ignore_water", E,
     '        if not yd or (self.req or {}).get("ignore_water") or not path:', "        if not yd or not path:", LW),
    ("c ignore_water not kept for the move", E, '                                          "ignore_water": bool(ignore_water)}',
     '                                          "ignore_water": False}', LW),
    ("c no plan note", E, "        if refuse_note and not ignore_water:", "        if False:", LW),
    ("c a plan note despite ignore_water", E, "        if refuse_note and not ignore_water:", "        if refuse_note:", LW),
    ("c no plan note while the danger check is off", E,
     "        if self._danger_levels():\n            ignore = [str(x) for x in ignore_danger or []]",
     "        if not self._danger_levels():\n            return plan\n        if True:\n"
     "            ignore = [str(x) for x in ignore_danger or []]", LW),
    ("c the water note before the danger's", E, '            k = 1 if warns and warns[0] == wr.get("text") else 0',
     "            k = 0", LW),
    ("c a stop not written", E, '            self._save_water()\n            self.log("water_learned"',
     '            self.log("water_learned"', LW),
    ("c a forget not written", E, "        if gone:\n            self._save_water()", "        if gone:\n            pass", LW),
    ("c merge within 20 yd", WM, "MERGE_YD = 10.0 ", "MERGE_YD = 20.0 ", LW),
    ("c never merged", WM, '            if p["map"] == map_ and any(math.dist(a, b) <= self.merge_yd',
     '            if False and any(math.dist(a, b) <= self.merge_yd', LW),
    ("c merged across maps", WM, '            if p["map"] == map_ and any(math.dist(a, b) <= self.merge_yd',
     "            if any(math.dist(a, b) <= self.merge_yd", LW),
    ("c hits across maps", WM, '            if p["map"] != map_:\n                continue\n            best = None',
     "            best = None", LW),
    ("c the bound drops the newest", WM, '            self.places.sort(key=lambda x: x["last_t"])',
     '            self.places.sort(key=lambda x: -x["last_t"])', LW),
    ("c forget on every map", WM, '(map_ is None or p["map"] == map_)', "True", LW),
    ("c bad entries kept", WM, "            if p is None:\n                bad.append(e)\n                continue",
     "            if p is None:\n                bad.append(e)\n                p = dict(e) if isinstance(e, dict) else {}", LW),
    ("c hours from one hour", WM, 'if s >= 7200 else', 'if s >= 3600 else', LW),
    ("c 0 minutes", WM, 'f"{max(1.0, s / 60):.0f} 分钟"', 'f"{s / 60:.0f} 分钟"', LW),
    ("c ignore_water not passed on", H,
     ',\n                                   **({"ignore_water": True} if ignore_water else {}))', ")", LW),
    ("c ignore_water's type not checked", H, "            if not isinstance(ignore_water, bool):", "            if False:", LW),
    ("c plan does not take ignore_water", H, ',\n                                                        **({"ignore_water": True} '
     'if ignore_water else {})))', "))", LW),
    ("c forget's yd not checked", H, "or not 0 <= yd <= MAX_FORGET_YD:", "or False:", LW),
    ("c water.json written in place", V,
     '        tmp = self.water_path.with_name(f"{self.water_path.stem}.{os.getpid()}-{threading.get_ident()}.tmp")',
     "        tmp = self.water_path", LW),
    ("c one try", V, "            for i in range(tries):\n                try:\n                    os.replace(tmp, self.water_path)",
     "            for i in range(1):\n                try:\n                    os.replace(tmp, self.water_path)", LW),
    # the fix round of review-small4-20261210 (low 6): one writer's temp file, the snapshot under the lock, forget
    # under the service lock
    ("c one shared water.tmp (930baf1)", V,
     '        tmp = self.water_path.with_name(f"{self.water_path.stem}.{os.getpid()}-{threading.get_ident()}.tmp")',
     '        tmp = self.water_path.with_suffix(".tmp")', LW),
    ("c a failed write leaves its temp file", V,
     "            try:\n                tmp.unlink()\n            except OSError:\n                pass\n            raise",
     "            raise", LW),
    ("c the snapshot outside the lock (930baf1)", E,
     "                with self.water_lock:\n                    d = self.water.to_json()\n",
     "                d = self.water.to_json()\n", LW),
    ("c the write without the save lock", E, "            with self.water_save_lock:\n                with self.water_lock:",
     "            if True:\n                with self.water_lock:", LW),
    ("c forget outside the service lock (930baf1)", H, "            with lock:   # the tick writes the memory under it",
     "            if True:   # the tick writes the memory under it", LW),
    # low 7: the refusal / stop text names the place and how to forget it
    ("c the text without the place (930baf1)", E,
     '                f"（水下记忆第 {h[\'id\']} 处{also}；确定那里能走可以 POST /api/longmove/water/forget {forget}）")',
     '                "")', LW),
    ("c the other places not named", E, "        also = f\"；另外还经过第 {'、'.join(more)} 处\" if more else \"\"",
     '        also = ""', LW),
    ("c the forget body names no id", E, '        forget = json.dumps({"id": h["id"]})', "        forget = '{}'", LW),
    # low 8: the reviewer's surviving mutants m3, m6, m7, m8 (their tests: Dry.test_dry_any_takes_the_nearest_of_two_not_
    # the_first, test_water.Gaps)
    ("a m3 dry_any the first, not the nearest", B,
     "and not _failed(ep, p) and (best is None or dist(pos, p) < best[0]):", "and not _failed(ep, p) and best is None:", D),
    ("c m6 the file's next_id ignored", WM,
     "        first = int(nid) if isinstance(nid, int) and not isinstance(nid, bool) else 1\n", "        first = 1\n", LW),
    ("c m7 a new move keeps the last water_hit", E, "        self.danger_hit = self.water_hit = None\n",
     "        self.danger_hit = None\n", LW),
    ("c m8 the start check counts a flight", E,
     '            if s.get("kind") != "walk":\n                continue\n'
     '            a, b = pt((s.get("from") or {}).get("pos")), pt((s.get("to") or {}).get("pos"))\n'
     '            m = (s.get("to") or {}).get("map", (s.get("from") or {}).get("map", here_map))',
     '            a, b = pt((s.get("from") or {}).get("pos")), pt((s.get("to") or {}).get("pos"))\n'
     '            m = (s.get("to") or {}).get("map", (s.get("from") or {}).get("map", here_map))', LW),
    # low 5 (Supervisor msg_ce1b1a40d89b): 40 yd where the main sets off, 15 yd for the lines and the routes
    ("c the lines at 40 (930baf1)", E,
     '        near_yd, route_yd = self.cfg["water_memory_yd"], self.cfg["water_route_yd"]',
     '        near_yd = route_yd = self.cfg["water_memory_yd"]', LW),
    ("c the routes at 40 (930baf1)", E,
     '        yd = self.cfg["water_route_yd"] if self.cfg["water_memory_yd"] else 0.0',
     '        yd = self.cfg["water_memory_yd"]', LW),
    ("c the routes on with water_memory_yd 0", E,
     '        yd = self.cfg["water_route_yd"] if self.cfg["water_memory_yd"] else 0.0',
     '        yd = self.cfg["water_route_yd"]', LW),
    ("c where it sets off at 15", E, "                out.append((where, m, [here], near_yd))",
     "                out.append((where, m, [here], route_yd))", LW),
    ("c where it sets off not checked", E, "                out.append((where, m, [here], near_yd))",
     "                pass", LW),
    ("c the lines at 0", E, '        near_yd, route_yd = self.cfg["water_memory_yd"], self.cfg["water_route_yd"]',
     '        near_yd, route_yd = self.cfg["water_memory_yd"], 0.0', LW),
    # medium 2 (Supervisor msg_ce1b1a40d89b, decision b): a member waiting ashore for the main: the main walks back
    # beside him, stop, the place remembered; the guard publishes the wait in its decision record
    ("c shore_back never (930baf1)", E, "        if self._shore_back(mm, mp, now, far):", "        if False:", LW),
    ("c shore_back without the guard's word", E,
     '            ashore = [(n, d, p) for n, d, p in far if (waits.get(n) or {}).get("ashore") is True]',
     "            ashore = list(far)", LW),
    ("c shore_back for one still floating", E,
     '            ashore = [(n, d, p) for n, d, p in far if (waits.get(n) or {}).get("ashore") is True]',
     "            ashore = [(n, d, p) for n, d, p in far if n in waits]", LW),
    ("c shore_back with the main on land", E,   # merge-s34: the transport check after it
     '            if not far or mm.get("swimming") is not True or mm.get("transport"):',
     '            if not far or mm.get("transport"):', LW),
    ("c shore_back not remembered", E, "        place = self._water_learn(mp_map, [r1(q) for q in pts], why)",
     "        place = None", LW),
    ("c shore_back stops at once", E,   # merge-s34: the transport check before it
     '        there = not mm.get("transport") and (d2(mp, to) <= SHORE_BACK_THERE_YD',
     '        there = not mm.get("transport") and (True', LW),
    ("c shore_back never sent again", E, 'now - sb["sent_t"] >= SHORE_BACK_RESEND_S) and not', 'False) and not', LW),
    ("c shore_back's halt where it stands", E, '        self._stop(why, halt_at=list(sb["at"]))', "        self._stop(why)",
     LW),
    ("c shore_back without its timeout", E, '        if there or now - sb["t"] > c["straggle_max_s"]:',
     "        if there:", LW),
    ("c an old guard record counts", V, "0.0 <= now - ts <= SHORE_WAIT_FRESH_S", "0.0 <= now - ts", LW),
    ("c a dry run's record counts", V, 'if not isinstance(rec, dict) or rec.get("dry_run") or rec.get("state")',
     'if not isinstance(rec, dict) or rec.get("state")', LW),
    ("b the wait not in the decision record", "decide/runner.py", '            rec["shore_wait"] = ctx.flags["shore_wait"]',
     "            pass", D),
    ("b the record says ashore while it floats", B, '"ashore": c.me.get("swimming") is False and not aboard(c), "at": _p(pos)}',   # merge-s34: the deck check
     '"ashore": True, "at": _p(pos)}', D),
    # review-small4-followup-20261210 medium 1: only the healer and the mage (b_follow's waiting branch; longmove's
    # follow_skip) say they wait ashore, and longmove trusts only them
    ("b the wait published from every tree (b683005)", B, '        c.flags["breath"]["shore_wait"] = {"main":',
     '        c.flags["shore_wait"] = c.flags["breath"]["shore_wait"] = {"main":', D),
    ("b the wait never published", S, "            breath.publish_shore_wait(c)\n", "", D),
    ("c shore_back trusts any member's wait (b683005)", E,
     '            waits = {n: x for n, x in self._shore_waits().items() if n in c["follow_skip"]}',
     "            waits = self._shore_waits()", LW),
    ("c shore_back names a waiter it does not trust", E,
     '            waits = {n: x for n, x in self._shore_waits().items() if n in c["follow_skip"]}\n'
     '            ashore = [(n, d, p) for n, d, p in far if (waits.get(n) or {}).get("ashore") is True]',
     "            waits = self._shore_waits()\n"
     '            ashore = [(n, d, p) for n, d, p in far if (waits.get(n) or {}).get("ashore") is True\n'
     '                      and n in c["follow_skip"]]', LW),
    # medium 2: "far" only orders the ways; the air point out of reach is the last way (air_far)
    ("a no air_far (b683005)", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any", "air_far")',
     'WAYS = DRY_WAYS + ("up", "air", "dry_any")', D),
    ("a air_far before dry_any", B, 'WAYS = DRY_WAYS + ("up", "air", "dry_any", "air_far")',
     'WAYS = DRY_WAYS + ("up", "air", "air_far", "dry_any")', D),
    ("a air_far with the reach check", B, '        if how == "air" and dist(pos, air["pos"]) > reach_yd(r["left_s"]):\n',
     '        if dist(pos, air["pos"]) > reach_yd(r["left_s"]):\n', D),
    ("a air_far takes a failed air point", B, '        if _failed(ep, air["pos"]):\n            return None, "failed"\n',
     '        if how == "air" and _failed(ep, air["pos"]):\n            return None, "failed"\n', D),
    # review-merge-s34-20261210 (Supervisor msg_f15b3db74045 (1)): at a walk's start (D') one waiting ashore for a
    # swimming main goes to _shore_back before the start's wait (test_water.ShoreBack with D' on, ShoreBackAtTheStart)
    ("c the start does not hand over (8866109)", E,
     '        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):\n            w["start_wait"] = None\n'
     '            return True\n', "", LW),
    ("c the start's wait kept at the handover", E,
     '        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):\n            w["start_wait"] = None\n',
     '        if self._shore_back(mem.get(self.main) or {}, mp, now, loose):\n', LW),
    ("c the lift over the start's handover", E, '            if w.get("shore_back"):\n                return\n', "", LW),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-small4-"))
