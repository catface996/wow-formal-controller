"""Mutation runs for Supervisor msg_01d4ec619ba4 batch 1 (the user's rule: every attack decision carries at least two
spells; decide/execute.py's reply classes A1-A4, the rogue's interrupt chain and combo points R, the tank's taunt
chain T). Not a test module (unittest discover only collects test*.py): run it by hand from the project root,
    python decide/tests/mutations_fallback.py [--keep] [NAME ...]
The harness is mutations_breath.py's (main): a copy of the tracked files under %TEMP%, a baseline run of the selected
mutations' test modules first (a failure there stops with exit code 2), then each mutation alone with
PYTHONDONTWRITEBYTECODE=1; a mutation is killed when its test modules fail. Exit code 0 when the baseline passed and
every mutation that applied was killed.

Items: a1 casting something (why busy: the chain ends, nothing locked, its left_ms held through the executor's
backstop and shared.learn_common, never ready()); a2 the same-target skip after sight / invalid (range and facing
not in it, other targets / untargeted spells tried; a skip after sight still counts as a sight failure on him in
learn_common's "los", so the healer's / mage's / paladin's los_fails stay as before); a3 the school lock-out's own
ms; a4 server_busy marks nothing;
r the rogue (Kick -> Kidney Shot at 1+ combo points on that mob -> Gouge when it faces the rogue; FINISHERS; a failed
builder's point back; "needs combo points" -> 0); t the tank (Taunt -> Sunder Armor at 15+ rage -> Heroic Strike,
not held to the dump line, on the lock; taunt_t / taunt_far after a fallback went).
The fix round (review-skill-fallback-batch1-20261211, Supervisor msg_dd11195372cd): o option B (a "type_restricted"
spell's "invalid target for that spell" marks that mob, by name after INVALID_NAME_AFTER mobs still alive the next
round, and the chain goes on at it; unflagged spells and the other invalid texts keep the same-target skip; the
runner's see_mobs, ctx.usable_on, the mage's sheep pick, mage.py's own learning from detail "invalid", the skill file's
flag and validate); s the school lock-out's same-school skip; i use_item's busy / server busy / school; k the Kidney
Shot stun mark and its take-back; g Gouge's combo point; e the interrupt chain's energy filter; t rage not read.
Left out as equivalent: in rogue.give_back_cp the cast-time and target checks of cp_gain (undo_failed_cast matches
only the newest accepted cast, and the builder's learn of that same cast wrote cp_gain with the cp_target it just
set, so neither can differ there); the renderer's texts (heal-guard-app/test/check.js covers them); decide/__main__.py
setting type_restricted / schools from the skill file (no test runs main; decide/tests/party.py does the same and the
skill-file rows above cover what it reads); see_mobs emptying invalid_pending (the names hold sets of ids, so a
refusal looked up twice counts once)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from decide.tests import mutations_breath as MB  # noqa: E402

D = ["decide.tests.test_decide"]
R = ["decide.tests.test_rogue"]
T = ["decide.tests.test_tank"]
EX, SH, RO, TK = "decide/execute.py", "decide/trees/shared.py", "decide/trees/rogue.py", "decide/trees/tank.py"

# (name, file, the line(s) as they are, the broken line(s), test modules)
MUTS = [
    # a1: casting something
    ("a1 classify: casting is other again", EX, '    if _CASTING.search(txt):\n        return "busy", None',
     '    if False:\n        return "busy", None', D),
    ("a1 classify: only the code, not the casting key", EX,
     "_CASTING = re.compile(r\"spell_in_progress|['\\\"]casting['\\\"]\\s*:\", re.IGNORECASE)",
     '_CASTING = re.compile(r"spell_in_progress", re.IGNORECASE)', D),
    ("a1 classify: a casting spell named Bloodrage reads as power", EX, '    if _CASTING.search(txt):\n        return "busy"',
     '    if _CASTING.search(txt) and "rage" not in txt:\n        return "busy"', D),
    ("a1 the chain goes on after casting", EX,
     '                              "error": _short(reply, 120)})\n                break\n            if why == "gcd" and',
     '                              "error": _short(reply, 120)})\n                continue\n            if why == "gcd" and', D),
    ("a1 casting locks the spell", EX, '                    self._hold(now, left / 1000.0, "busy")\n',
     '                    self._hold(now, left / 1000.0, "busy")\n                self.unavailable[name] = now + OTHER_WAIT_S\n', D),
    ("a1 no backstop hold", EX, '                    self._hold(now, left / 1000.0, "busy")', "                    pass", D),
    ("a1 the hold uncapped", EX, "        until = now + min(secs, GCD_HOLD_MAX_S)", "        until = now + secs", D),
    ("a1 the hold's kind not kept", EX, "            self.gcd_hold_until, self.hold_why = until, why",
     "            self.gcd_hold_until = until", D),
    ("a1 left_ms not in the tried entry", EX, '**({"left_ms": left} if left is not None else {}),', "", D),
    ("a1 the busy hold in ready()", EX,
     '        return bool(s) and self.enabled(s["name"]) and self.unavailable.get(s["name"], 0.0) <= now',
     '        return bool(s) and self.enabled(s["name"]) and self.unavailable.get(s["name"], 0.0) <= now'
     ' and (self.hold_why != "busy" or self.gcd_hold_until <= now)', D),
    ("a1 learn_common: no hold for casting", SH,
     '            if tr.get("why") == "busy" and isinstance(tr.get("left_ms"), (int, float)) \\',
     '            if False and isinstance(tr.get("left_ms"), (int, float)) \\', D),
    ("a1 learn_common: the casting hold not kept", SH,
     '                m["gcd_kept"] = max(m.get("gcd_kept", 0.0), hold)\n', "                pass\n", D),
    ("a1 learn_common: the casting hold uncapped", SH,
     'hold = t + min(max(float(tr["left_ms"]), 0.0) / 1000.0, REPORTED_GCD_MAX_S)',
     'hold = t + max(float(tr["left_ms"]), 0.0) / 1000.0', D),
    # a2: the same target skipped after sight / invalid
    ("a2 no same-target skip", EX, "            if args.get(\"target\") in refused_on:", "            if False:", D),
    ("a2 every later spell skipped (other targets too)", EX, "            if args.get(\"target\") in refused_on:",
     "            if refused_on:", D),
    ("a2 the refusal not recorded", EX, "                refused_on[args[\"target\"]] = detail", "                pass", D),
    ("a2 out of range skips too", EX, 'SAME_TARGET_DETAILS = ("sight", "invalid")',
     'SAME_TARGET_DETAILS = ("sight", "invalid", "range")', D),
    ("a2 facing skips too", EX, 'SAME_TARGET_DETAILS = ("sight", "invalid")',
     'SAME_TARGET_DETAILS = ("sight", "invalid", "facing")', D),
    ("a2 invalid / dead not skipped", EX, 'SAME_TARGET_DETAILS = ("sight", "invalid")', 'SAME_TARGET_DETAILS = ("sight",)', D),
    ("a2 the tank's Sunder / Heroic Strike after a Taunt out of sight", EX, "            if args.get(\"target\") in refused_on:",
     "            if False:", T),
    ("a2 the rogue's Kidney Shot / Gouge after a Kick out of sight", EX, "            if args.get(\"target\") in refused_on:",
     "            if False:", R),
    ("a2 a skip after sight not counted as a sight failure (the healer's sight walk)", SH,
     '                or (tr.get("skip") == "same_target" and tr.get("after") == "sight")', "                or False",
     ["decide.tests.test_healer", "decide.tests.test_sight_walk"]),
    ("a2 the skip entry without its target", EX, ' "after": refused_on[args["target"]],\n                              "target": opt.get("target")})',
     ' "after": refused_on[args["target"]]})', D + ["decide.tests.test_healer"]),
    # a3: the school lock-out
    ("a3 classify: school is other again", EX, '    if "school is locked" in txt:\n        return "school", None\n', "", D),
    ("a3 the school lock 2 s", EX,
     "                lock = min(left / 1000.0, SCHOOL_LOCK_MAX_S) if left is not None else OTHER_WAIT_S",
     "                lock = OTHER_WAIT_S", D),
    ("a3 the school lock uncapped", EX,
     "                lock = min(left / 1000.0, SCHOOL_LOCK_MAX_S) if left is not None else OTHER_WAIT_S",
     "                lock = left / 1000.0 if left is not None else OTHER_WAIT_S", D),
    ("a3 no ms: the cap instead of 2 s", EX,
     "                lock = min(left / 1000.0, SCHOOL_LOCK_MAX_S) if left is not None else OTHER_WAIT_S",
     "                lock = min(left / 1000.0, SCHOOL_LOCK_MAX_S) if left is not None else SCHOOL_LOCK_MAX_S", D),
    # a4: server busy
    ("a4 classify: server busy is other again", EX,
     '    if "server_busy" in txt or "server busy" in txt:\n        return "server_busy", None\n', "", D),
    ("a4 server busy locks the spell", EX,
     "            # server_busy (A4): the server did not run it, nothing is marked; the next spell is tried",
     '            if why == "server_busy":\n                self.unavailable[name] = now + OTHER_WAIT_S', D),
    ("a4 server busy ends the chain", EX,
     "            # server_busy (A4): the server did not run it, nothing is marked; the next spell is tried",
     '            if why == "server_busy":\n                break', D),
    # r: the rogue's interrupt chain
    ("r Kidney Shot at 0 combo points", RO, "            if cp_on(c, x) >= KIDNEY_MIN_CP:", "            if cp_on(c, x) >= 0:", R),
    ("r KIDNEY_MIN_CP 2", RO, "KIDNEY_MIN_CP = 1 ", "KIDNEY_MIN_CP = 2 ", R),
    ("r Kidney Shot on points of another mob", RO,
     '    return m.get("cp", 0) if m.get("cp_target") == x["id"] else 0', '    return m.get("cp", 0)', R),
    ("r no Kidney Shot", RO, "                opts.append((top(c, KIDNEY), x[\"id\"]))", "                pass", R),
    ("r Kidney Shot not in FINISHERS", RO, "FINISHERS = (EVISCERATE, SND, KIDNEY)", "FINISHERS = (EVISCERATE, SND)", R),
    ("r Gouge without the facing check", RO, ' and x["id"] not in controlled(c) and faces(here, x):',
     ' and x["id"] not in controlled(c):', R),
    ("r Gouge facing reversed", RO, "    return math.degrees(off) <= GOUGE_FRONT_DEG",
     "    return math.degrees(off) > GOUGE_FRONT_DEG", R),
    ("r Gouge from behind (is_behind)", RO, ' and x["id"] not in controlled(c) and faces(here, x):',
     ' and x["id"] not in controlled(c) and is_behind(here, x):', R),
    ("r GOUGE_FRONT_DEG 60", RO, "GOUGE_FRONT_DEG = 90.0 ", "GOUGE_FRONT_DEG = 60.0 ", R),
    ("r GOUGE_FRONT_DEG 120", RO, "GOUGE_FRONT_DEG = 90.0 ", "GOUGE_FRONT_DEG = 120.0 ", R),
    ("r facing not known counts as facing", RO,
     "    if f is None:\n        return False\n    a = math.atan2(me[1] - x[\"pos\"][1], me[0] - x[\"pos\"][0])\n"
     "    off = abs(((a - f) + math.pi)",
     "    if f is None:\n        return True\n    a = math.atan2(me[1] - x[\"pos\"][1], me[0] - x[\"pos\"][0])\n"
     "    off = abs(((a - f) + math.pi)", R),
    ("r GOUGE_INTERRUPT_MS no longer looked at", RO, "            if left < GOUGE_INTERRUPT_MS and x[\"id\"] not in controlled(c)",
     "            if x[\"id\"] not in controlled(c)", R),
    # r: combo points
    ("r 'needs combo points' does not reset", RO,
     '            m["cp"] = 0\n            m.pop("cp_gain", None)\n        if ok:',
     '            pass\n            m.pop("cp_gain", None)\n        if ok:', R),
    ("r 'needs combo points' not recognised", RO, 'NO_CP = re.compile(r"needs? combo points?", re.IGNORECASE)',
     'NO_CP = re.compile(r"needs? no combo points?", re.IGNORECASE)', R),
    ("r a refusal of another kind resets too", RO,
     '        if any(tr.get("ok") is False and NO_CP.search(str(tr.get("error") or "")) for tr in r.get("tried") or []):',
     '        if any(tr.get("ok") is False for tr in r.get("tried") or []):', R),
    ("r the failed builder's point not given back", RO, "    give_back_cp(c)        # ...", "    pass        # ...", R),
    ("r a failed builder takes all the points", RO, '        m["cp"] = max(0, m.get("cp", 0) - g["n"])',
     '        m["cp"] = 0', R),
    ("r a builder's gain always 1", RO, '"n": m["cp"] - before}', '"n": 1}', R),
    # t: the tank's taunt chain
    ("t no fallback behind the taunt", TK, "    return cast(names + taunt_backup(c), x[\"id\"],",
     "    return cast(names, x[\"id\"],", T),
    ("t TAUNT_SUNDER_RAGE 140", TK, "TAUNT_SUNDER_RAGE = 150 ", "TAUNT_SUNDER_RAGE = 140 ", T),
    ("t TAUNT_SUNDER_RAGE 160", TK, "TAUNT_SUNDER_RAGE = 150 ", "TAUNT_SUNDER_RAGE = 160 ", T),
    ("t 15 rage itself not enough", TK, "r < TAUNT_SUNDER_RAGE)]", "r <= TAUNT_SUNDER_RAGE)]", T),
    ("t Sunder rage not looked at", TK,
     "            if not (n == SUNDER and r is not None and r < TAUNT_SUNDER_RAGE)]", "            if True]", T),
    ("t Heroic Strike held to the 45-rage dump", TK,
     "            if not (n == SUNDER and r is not None and r < TAUNT_SUNDER_RAGE)]",
     "            if not (n == SUNDER and r is not None and r < TAUNT_SUNDER_RAGE)"
     " and not (n == HEROIC_STRIKE and (r is None or r < HS_DUMP_RAGE))]", T),
    ("t no Heroic Strike", TK, "castable(c, (SUNDER, HEROIC_STRIKE), c.flags[\"yd\"])", "castable(c, (SUNDER,), c.flags[\"yd\"])", T),
    ("t Heroic Strike before Sunder Armor", TK, "castable(c, (SUNDER, HEROIC_STRIKE), c.flags[\"yd\"])",
     "castable(c, (HEROIC_STRIKE, SUNDER), c.flags[\"yd\"])", T),
    ("t the fallbacks not on the lock", TK, '        a["fallback"] = [{"spell": n, "target": target} for n in names[1:]]',
     '        a["fallback"] = [{"spell": n} for n in names[1:]]', T),
    ("t Sunder / Heroic Strike as a taunt alone", TK, "    names = castable(c, TAUNTS, c.flags[\"yd\"])\n    if not names:\n",
     "    names = castable(c, TAUNTS, c.flags[\"yd\"])\n    if not names and not taunt_backup(c):\n", T),
    ("t taunt_t not given back after a fallback went", TK,
     "    if ok and not taunted and (last.get(\"action\") or {}).get(\"spell\") in TAUNTS:", "    if False:", T),
    ("t taunt_t given back after a taunt went too", TK,
     "    if ok and not taunted and (last.get(\"action\") or {}).get(\"spell\") in TAUNTS:",
     "    if ok and (last.get(\"action\") or {}).get(\"spell\") in TAUNTS:", T),
    ("t no taunt_far when a fallback went", TK, "    if taunted:\n        return\n", "    if ok:\n        return\n", T),
    ("t taunt_far after a taunt went too", TK, "    if taunted:\n        return\n", "    if False:\n        return\n", T),
    # ---- the fix round (review-skill-fallback-batch1-20261211, Supervisor msg_dd11195372cd) ----
    # o: option B, a type-restricted spell's "invalid target" is the mob's kind
    ("o flagged invalid skips the same target again", EX,
     '            if why == "target" and detail == "invalid" and name in self.type_restricted \\',
     '            if False and why == "target" and detail == "invalid" and name in self.type_restricted \\', D),
    ("o every spell read as type-restricted", EX,
     '            if why == "target" and detail == "invalid" and name in self.type_restricted \\',
     '            if why == "target" and detail == "invalid" \\', D),
    ("o any invalid text marks (already dead, no such target)", EX,
     '                    and args.get("target") is not None and _TYPE_REFUSAL.search(str(reply)):',
     '                    and args.get("target") is not None:', D),
    ("o a flagged refusal also skips the rest at that mob", EX, '                extra = {"marked": "type"}',
     '                extra = {"marked": "type"}\n                refused_on[args["target"]] = detail', D),
    ("o no per-mob mark", EX, '                self.invalid_on.setdefault(name, {})[args["target"]] = now', "                pass", D),
    ("o the refusal never goes to the name learning", EX,
     '                self.invalid_pending.append((name, args["target"]))', "                pass", D),
    ("o the executor sends a marked spell", EX, "            if marked:   # a type-restricted", "            if False:   # a type-restricted", D),
    ("o the id mark not read", EX, '        if tid in self.invalid_on.get(name, {}):\n            return "id"',
     '        if False:\n            return "id"', D),
    ("o no name ban", EX, "        if nm and len(self.invalid_names.get(name, {}).get(nm, ())) >= INVALID_NAME_AFTER:",
     "        if False:", D),
    ("o INVALID_NAME_AFTER 1", EX, "INVALID_NAME_AFTER = 2 ", "INVALID_NAME_AFTER = 1 ", D),
    ("o INVALID_NAME_AFTER 3", EX, "INVALID_NAME_AFTER = 2 ", "INVALID_NAME_AFTER = 3 ", D),
    ("o a mob gone the next round counts for its name", EX,
     "            if mid in names:\n                self.invalid_names.setdefault(spell, {}).setdefault(names[mid], set()).add(mid)",
     "            nm = names.get(mid) or self.mob_names.get(mid)\n            if nm:\n"
     "                self.invalid_names.setdefault(spell, {}).setdefault(nm, set()).add(mid)", D),
    ("o the runner never shows the executor the mobs", "decide/runner.py",
     '                    see((info.get("collected") or {}).get("mobs") or [])', "                    pass",
     D + ["decide.tests.test_mage"]),
    ("o ctx.usable_on always true", "decide/context.py", "        return True if fn is None else bool(fn(name, target))",
     "        return True", ["decide.tests.test_mage"]),
    ("o the mage's sheep pick ignores the executor's mark", "decide/trees/mage.py",
     '    skip |= {x["id"] for x in c.mobs if not c.usable_on(POLY, x["id"])}', "    pass", ["decide.tests.test_mage"]),
    ("o mage.py learns no sheep kind from detail invalid", "decide/trees/mage.py",
     '        if "immune" in str(tr.get("error")).lower() or tr.get("detail") == "invalid":',
     '        if "immune" in str(tr.get("error")).lower():', ["decide.tests.test_mage"]),
    ("o Polymorph not flagged in the skill file", "decide/skills/Owenfrost.json",
     '      "type_restricted": true,\n      "school": "arcane",', '      "school": "arcane",', D + ["decide.tests.test_mage"]),
    ("o validate takes any type_restricted", "decide/skills.py",
     '        if not isinstance(e.get("type_restricted", False), bool):', "        if False:", D),
    ("o validate takes any school", "decide/skills.py", '        if "school" in e and e["school"] not in SCHOOLS:',
     "        if False:", D),
    # s: a school lock-out skips the chain's same-school spells (review item 4)
    ("s no same-school skip", EX, "            if school in locked:   # its school", "            if False:   # its school", D),
    ("s every later spell skipped after a lock-out", EX, "            if school in locked:   # its school",
     "            if locked:   # its school", D),
    ("s the locked school not recorded", EX, "                    locked[school] = now + lock", "                    pass", D),
    ("s a skipped same-school spell not locked", EX,
     "                self.unavailable[name] = max(self.unavailable.get(name, 0.0), locked[school])\n", "", D),
    # i: use_item's busy / server busy / school (review item 1)
    ("i busy locks the item 5 min again", EX, '            if why in ("gcd", "busy"):', '            if why == "gcd":', D),
    ("i busy tries the next item", EX,
     '                              "error": _short(reply, 120)})\n                break\n            if why == "server_busy":',
     '                              "error": _short(reply, 120)})\n                continue\n            if why == "server_busy":', D),
    ("i server busy locks the item", EX,
     '                tried.append({"item": item, "ok": False, "why": "server_busy", "error": _short(reply, 120)})',
     '                self.unavailable[f"item:{item}"] = now + ITEM_MISSING_S\n'
     '                tried.append({"item": item, "ok": False, "why": "server_busy", "error": _short(reply, 120)})', D),
    ("i server busy ends the items", EX,
     '"why": "server_busy", "error": _short(reply, 120)})\n                continue',
     '"why": "server_busy", "error": _short(reply, 120)})\n                break', D),
    ("i an item's school lock 5 min", EX,
     "                wait = OTHER_WAIT_S if left is None else min(left / 1000.0, SCHOOL_LOCK_MAX_S)",
     "                wait = ITEM_MISSING_S", D),
    ("i an item's school lock ends the items", EX,
     "                              \"error\": _short(reply, 120)})\n                continue\n            if why == \"cooldown\":",
     "                              \"error\": _short(reply, 120)})\n                break\n            if why == \"cooldown\":", D),
    # k: the Kidney Shot stun mark (review item 2)
    ("k no stun mark", RO,
     '                    m.setdefault("marks", {}).setdefault("stun", {})[str(tid)] = t + max(0.0, secs - STUN_MARGIN_S)',
     "                    pass", R),
    ("k the mark not from the points spent", RO,
     '                    spent = m.get("cp", 0) if m.get("cp_target") == tid else 0', "                    spent = 1", R),
    ("k no one-point minimum", RO, "                    secs = max(1, spent) * KIDNEY_S_PER_CP",
     "                    secs = spent * KIDNEY_S_PER_CP", R),
    ("k no margin", RO, "t + max(0.0, secs - STUN_MARGIN_S)", "t + secs", R),
    ("k 2 s a point", RO, "KIDNEY_S_PER_CP = 1.0", "KIDNEY_S_PER_CP = 2.0", R),
    ("k every finisher marks", RO, "                if name == KIDNEY and tid:", "                if tid:", R),
    ("k a failed Kidney Shot keeps its mark", RO, "    kidney_failed(c)       # ...", "    pass       # ...", R),
    ("k kidney_failed finds no mark", RO,
     '    stun = (c.memory.get("marks") or {}).get("stun") or {}\n    if stun.pop(str(f["target"]), None) is not None:\n'
     '        S.undo_note(c, "stun_mark")',
     '    stun = {}\n    if stun.pop(str(f["target"]), None) is not None:\n        S.undo_note(c, "stun_mark")', R),
    # g: Gouge's combo point (review item 3)
    ("g Gouge counts no point", RO, "CP_BUILDERS = BUILDERS + (GOUGE,)", "CP_BUILDERS = BUILDERS", R),
    ("g learn counts the builders only", RO, "            if name in CP_BUILDERS:", "            if name in BUILDERS:", R),
    ("g a failed Gouge keeps its point", RO, '    f, g = S.failed_cast(c, *CP_BUILDERS), m.get("cp_gain")',
     '    f, g = S.failed_cast(c, *BUILDERS), m.get("cp_gain")', R),
    # e: the interrupt chain's energy filter (review item 5)
    ("e the interrupt chain not energy-filtered", RO, "            opts = [(s, t) for s, t in opts if s and affordable(c, s)]",
     "            opts = [(s, t) for s, t in opts if s]", R),
    # t: rage not read (review item 6)
    ("t rage not read: no Sunder behind the taunt", TK,
     "            if not (n == SUNDER and r is not None and r < TAUNT_SUNDER_RAGE)]",
     "            if not (n == SUNDER and (r is None or r < TAUNT_SUNDER_RAGE))]", T),
]


if __name__ == "__main__":
    sys.exit(MB.main(sys.argv[1:], MUTS, "mut-fallback-"))
