"""Mutation check for lootplus (not a test module: unittest discover skips it). Each mutation breaks one rule by
changing one line; at least one lootplus test must fail for it.

    python lootplus/tests/mutations.py            # from the repository root

Works on a throw-away copy: `git archive HEAD | tar -x -C <tmp>`, then the working tree's lootplus/ copied over it;
each mutation is written into the copy, the tests run there (PYTHONDONTWRITEBYTECODE=1 and __pycache__ removed
first, so a stale .pyc never stands in for the mutated source), and the original bytes are put back in a finally.
The working tree is never written. Prints one line per mutation and exits 1 when one survives."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# (label, file, old text (must occur exactly once), new text)
MUTATIONS = [
    # bags.py: the forbidden list, one rule each
    ("N1 rare+", "bags.py", 'return "N1"', "pass"),
    ("N2 quest", "bags.py", 'return "N2"', "pass"),
    ("N3 consumable", "bags.py", 'return "N3"', "pass"),
    ("N4 cloth", "bags.py", 'return "N4"', "pass"),
    ("N5 gems", "bags.py", 'return "N5"', "pass"),
    ("N6 recipes", "bags.py", 'return "N6"', "pass"),
    ("N7 keys / hearthstone / lockboxes", "bags.py", 'return "N7"', "pass"),
    ("N8 quest objectives", "bags.py", 'return "N8"', "pass"),
    ("N9 bag slots only", "bags.py", 'return "N9"', "pass"),
    ("N10 unknown item", "bags.py", '        return "N10"\n    if cls in ("weapon", "armor")',
     '        pass\n    if cls in ("weapon", "armor")'),
    ("N10 no sell price", "bags.py", 'if sell_price(info) is None:\n        return "N10"',
     'if sell_price(info) is None:\n        pass'),
    ("N11 white / green gear", "bags.py", 'return "N11"', "pass"),
    ("N12 bags", "bags.py", 'return "N12"', "pass"),
    # bags.py: the allowed kinds, tiers, purpose, caps
    ("A1 gray", "bags.py", 'return "A1"', "pass"),
    ("A2 spare bag", "bags.py", 'return "A2"', "pass"),
    ("A3 materials", "bags.py", '        return "A3"\n    return None', '        pass\n    return None'),
    ("tier: 100 copper is valuable", "bags.py", 'return "cheap" if price < cheap_copper else "sell"',
     'return "cheap" if price <= cheap_copper else "sell"'),
    ("tier: no sell tier", "bags.py", 'return "cheap" if price < cheap_copper else "sell"', 'return "cheap"'),
    ("cheap tier: whole stack's price second", "bags.py",
     'return price, price * count, stack["id"], cont, _int(stack.get("slot")) or 0',
     'return price, stack["id"], cont, _int(stack.get("slot")) or 0'),
    ("purpose blue: not bound on pickup", "bags.py",
     'blue = blue or bool(info and quality_of(info, 0) >= 3 and info.get("bind") != "on_pickup")',
     'blue = blue or bool(info and quality_of(info, 0) >= 3)'),
    ("dry run counted only within 600 s", "bags.py",
     'out["counted"] = bool(dry_run) and fresh_for_review(out["ages"], cfg["dryrun_fresh_s"])',
     'out["counted"] = bool(dry_run)'),
    ("dry run counted: dry runs only", "bags.py",
     'out["counted"] = bool(dry_run) and fresh_for_review(out["ages"], cfg["dryrun_fresh_s"])',
     'out["counted"] = fresh_for_review(out["ages"], cfg["dryrun_fresh_s"])'),
    ("valuable only for quest / blue", "bags.py",
     'pool = [e for _, e in cheap] + ([e for _, e in dear] if purpose in ("quest", "blue") else [])',
     'pool = [e for _, e in cheap] + [e for _, e in dear]'),
    ("valuable only after the cheap tier", "bags.py",
     'pool = [e for _, e in cheap] + ([e for _, e in dear] if purpose in ("quest", "blue") else [])',
     'pool = ([e for _, e in dear] if purpose in ("quest", "blue") else []) + [e for _, e in cheap]'),
    ("cheapest first across kinds", "bags.py", "    cheap.sort(key=lambda t: t[0])\n", "    pass\n"),
    ("cap 4 a run", "bags.py", 'room_run = cfg["destroy_max_run"] - (_int(used_run) or 0)', "room_run = 999"),
    ("cap 30 a day", "bags.py", 'room_day = cfg["destroy_max_day"] - (_int(used_day) or 0)', "room_day = 999"),
    ("fail closed: quest log missing", "bags.py", '    if qids is None:\n        out["why"] = "任务日志不全：不删"',
     '    if False:\n        out["why"] = "任务日志不全：不删"'),
    ("fail closed: inputs > 120 s in live", "bags.py", '    elif out["stale_inputs"] and not dry_run:', "    elif False:"),
    ("dry run marks stale_inputs", "bags.py",
     'out["stale_inputs"] = stale_of(out["ages"], cfg["quest_fresh_s"])', 'out["stale_inputs"] = []'),
    ("no clearing in a water hand-off", "bags.py", "    elif trading:", "    elif False:"),
    ("recheck: inventory of this tick", "bags.py",
     'if _num(read_t) is None or _num(now) is None or not 0 <= now - read_t <= cfg["recheck_max_s"]:', "if False:"),
    ("recheck: same id at from / slot", "bags.py", '    if st["id"] != iid:', "    if False:"),
    ("recheck: same count", "bags.py", '    if st.get("count") != entry.get("count"):', "    if False:"),
    ("recheck: forbidden list again", "bags.py", '    if rule is not None:\n        return f"禁止名单 {rule}"',
     '    if False:\n        return f"禁止名单 {rule}"'),
    ("destroy reply id", "bags.py", '    if got != item_id((entry or {}).get("id")):', "    if False:"),
    ("destroy args need from / slot", "bags.py",
     'if iid is None or entry.get("from") not in BAG_CONTAINERS or _int(entry.get("slot")) is None:', "if iid is None:"),
    ("free slots: new ids take a slot", "bags.py", "return free - len(new) + max(0, _int(destroyed) or 0)",
     "return free + max(0, _int(destroyed) or 0)"),
    ("dry run frees no slots", "bags.py",
     'return len((plan or {}).get("destroy") or []) if level == "live" else 0',
     'return len((plan or {}).get("destroy") or [])'),
    # plan.py: first looter, later looters, drinking, escort, trades
    ("first looter 1: the corpse's owner (not a free for all)", "plan.py",
     "    if owner:\n        if owner not in MEMBERS:", "    if False:\n        if owner not in MEMBERS:"),
    ("first looter 2: single-drop quest item", "plan.py", "        if hits:\n            picks.append((tier, 0,",
     "        if False:\n            picks.append((tier, 0,"),
    ("first looter 2: lowest have / need", "plan.py",
     "picks.append((tier, 0, min(_ratio(e) for e in hits), d, MEMBERS.index(n), n))",
     "picks.append((tier, 0, d, min(_ratio(e) for e in hits), MEMBERS.index(n), n))"),
    ("first looter 3: tank side first", "plan.py", "picks.append((tier, 1, 0 if n in STILL else 1, d, MEMBERS.index(n), n))",
     "picks.append((tier, 1, 0, d, MEMBERS.index(n), n))"),
    ("first looter 3: room first (switch before clearing)", "plan.py",
     "        tier = 1 if f is None else 0 if f >= need else 2", "        tier = 0"),
    ("first looter 3: not drinking", "plan.py", "        if not drinking(members.get(n)):", "        if True:"),
    ("first looter: only who sees can", "plan.py",
     "        if n not in can or _looter_reason(n, corpse, record, main, cfg, recent) is not None:",
     "        if _looter_reason(n, corpse, record, main, cfg, recent) is not None:"),
    # Supervisor msg_bba252347100 (design 12.6): the loot method from the config, a free for all's first looter by
    # can, switch before clearing
    ("12.6 FFA: never by the loot_owner", "plan.py", "    if method == FFA:\n        return None",
     "    if False:\n        return None"),
    ("12.6 room: not known before short", "plan.py", "        tier = 1 if f is None else 0 if f >= need else 2",
     "        tier = 2 if f is None else 0 if f >= need else 2"),
    ("12.6 room: the rule after the tier", "plan.py", "    best = min(picks)", "    best = min(picks, key=lambda p: p[1:])"),
    ("12.6 room: max_tier (the switch at the corpse)", "plan.py",
     "        picks = [p for p in picks if p[0] <= max_tier]", "        pass"),
    ("12.6 room: the runner's free slots", "plan.py", "    if free is not None and n in free:\n        return free[n]",
     "    if False:\n        return free[n]"),
    ("12.6 plan_run: the run's method", "plan.py",
     "        h = first_looter(c, record, main, cfg, needs, drops, recent, method=method, free=free)",
     "        h = first_looter(c, record, main, cfg, needs, drops, recent, free=free)"),
    ("12.6 reply: master_loot is master", "plan.py", '    if r.get("master_loot"):\n        return "master"',
     '    if False:\n        return "master"'),
    ("12.6 reply: rolling is group", "plan.py", '    if r.get("rolling"):\n        return "group"',
     '    if False:\n        return "group"'),
    ("12.6 reply: a round_robin leftover", "plan.py",
     '    if any(isinstance(x, dict) and x.get("reason") == "round_robin" for x in r.get("remaining") or ()):',
     "    if False:"),
    ("12.6 reply: below the threshold is no conflict", "plan.py",
     '               "round_robin": ("round_robin", "group", "need_before_greed", "master"),',
     '               "round_robin": ("round_robin",),'),
    ("12.6 config: loot_method read", "config.py", '                    cfg["loot_method"][p] = m', "                    pass"),
    ("12.6 config: a bad loot method keeps the default", "config.py", "                elif m not in LOOT_METHODS:",
     "                elif False:"),
    ("12.6 config: maps 0 / 1 are the continent", "config.py",
     '    place = "continent" if map_id in (0, 1) and not isinstance(map_id, bool) else "instance"',
     '    place = "continent"'),
    # review-lootplus-1b-20261209 item 2 (Supervisor msg_b3ad6ef05219): master loot's first looter is the config's
    # master looter, not the loot_owner
    ("R1b master: the master looter, not the loot_owner", "plan.py",
     '    if method == MASTER:\n        return (cfg or {}).get("master_looter") or None',
     '    if False:\n        return (cfg or {}).get("master_looter") or None'),
    ("R1b master: the rule says master", "plan.py", '"master" if method == MASTER else "owner"', '"owner"'),
    ("R1b config: master_looter read", "config.py", '                cfg["master_looter"] = v.strip()',
     "                pass"),
    ("R1b config: an empty master_looter keeps the default", "config.py",
     '            if isinstance(v, str) and v.strip():\n                cfg["master_looter"]',
     '            if isinstance(v, str):\n                cfg["master_looter"]'),
    ("R1b config: Owentank by default", "config.py", 'DEFAULTS["master_looter"] = "Owentank"',
     'DEFAULTS["master_looter"] = "Owenlight"'),
    ("later looters: purpose quest only with proof", "plan.py", "quest = any(i in proof for i in (nd or {}))",
     "quest = bool(nd)"),
    ("later looters: remaining is proof", "plan.py", 'proof = drop_ids(drops, corpse.get("entry")) | set(left)',
     'proof = drop_ids(drops, corpse.get("entry"))'),
    ("later looters: wait for item_info", "plan.py", "    if waiting:\n        out[\"wait\"] = waiting", "    if False:\n        out[\"wait\"] = waiting"),
    ("closed corpse: forgone shares", "plan.py", 'out.append({"who": n, "items": sorted(i for i in nd if i in known)})', "pass"),
    ("closed corpse: suggested receiver", "plan.py", '"suggest": suggest(i) if suggest else None', '"suggest": None'),
    ("closed corpse: flag", "plan.py", '        out["closed"] = True\n', '        pass\n'),
    ("step point: the corpse within step_yd", "plan.py", "    if d <= step_yd:\n        return [b[0], b[1], b[2]], True",
     "    if d < step_yd:\n        return [b[0], b[1], b[2]], True"),
    ("step point: z interpolated", "plan.py", "z = a[2] + (b[2] - a[2]) * f if a[2] is not None and b[2] is not None else None",
     "z = a[2]"),
    ("step point: step_yd along the line", "plan.py", "    f = step_yd / d\n", "    f = 1.0\n"),
    ("at the step point: 2 yd", "plan.py", "ARRIVE_YD = 2.0 ", "ARRIVE_YD = 1.0 "),
    ("deviation: two records farther", "plan.py", "if any(farther[k] and farther[k + 1] for k in range(len(farther) - 1)):",
     "if any(farther):"),
    ("deviation: 2 yd farther", "plan.py", "AWAY_YD = 2.0 ", "AWAY_YD = 1.0 "),
    ("deviation: stopped after the expected time", "plan.py", "if t2 >= t_due and d3(p1, p2) < STILL_YD and ds[-1] > cfg[\"reach_yd\"]:",
     "if d3(p1, p2) < STILL_YD and ds[-1] > cfg[\"reach_yd\"]:"),
    ("deviation: stopped outside reach_yd", "plan.py", "if t2 >= t_due and d3(p1, p2) < STILL_YD and ds[-1] > cfg[\"reach_yd\"]:",
     "if t2 >= t_due and d3(p1, p2) < STILL_YD:"),
    ("gone: only records with a viewer near count", "plan.py", "            return count + 1\n    return count",
     "            return count + 1\n    return count + 1"),
    ("gone: a sighting resets", "plan.py", "    if any(str((c or {}).get(\"id\")) == cid for c in (record or {}).get(\"corpses\") or []):\n        return 0",
     "    if False:\n        return 0"),
    ("Y4: saw can before", "plan.py", "    if seen_can_t is None or (our_loot_t is not None and our_loot_t >= seen_can_t):",
     "    if our_loot_t is not None and our_loot_t >= (seen_can_t or 0):"),
    ("Y4: not after loot+ looted it", "plan.py", "    if seen_can_t is None or (our_loot_t is not None and our_loot_t >= seen_can_t):",
     "    if seen_can_t is None:"),
    ("Y4: his own corpse_view", "plan.py", "    if m.get(\"corpse_view\") is not True:\n        return False", "    pass"),
    ("Y4: he sees the corpse", "plan.py", "    if c is None or who not in (c.get(\"seen_by\") or []):", "    if c is None:"),
    ("saw can: corpse_view looks only", "plan.py", "            if (members.get(n) or {}).get(\"corpse_view\") is True:", "            if True:"),
    ("later looters: only with needs", "plan.py", "        if nd is None or nd:", "        if True:"),
    ("later looters: unknown needs go", "plan.py", "        if nd is None or nd:", "        if nd:"),
    ("later looters: rest only for forbidden kinds", "plan.py",
     "    if idle and any(bags.kept_kind(i, items, quest_ids) for i in left):", "    if idle:"),
    ("later looters: rest at all", "plan.py",
     "    if idle and any(bags.kept_kind(i, items, quest_ids) for i in left):", "    if False:"),
    ("later looters: rest by most free", "plan.py",
     "n = max(idle, key=lambda k: (free[k] if free[k] is not None else -1, -MEMBERS.index(k)))", "n = idle[0]"),
    ("later looters: capped leftovers", "plan.py", "    if locked:", "    if False:"),
    ("drinkers last", "plan.py", '    tasks.sort(key=lambda t: t["drinking"])', "    pass"),
    ("drink cut only for quest items", "plan.py", 'return "go" if task.get("quest") else "skip"', 'return "go"'),
    ("drinker waits for the others", "plan.py", 'if others_busy or waited_s < cfg["drink_wait_s"]:',
     'if waited_s < cfg["drink_wait_s"]:'),
    ("drinker waits drink_wait_s", "plan.py", 'if others_busy or waited_s < cfg["drink_wait_s"]:',
     "if others_busy:"),
    ("escort > 4 yd", "plan.py", 'return main if d3(mp, cp) > cfg["escort_yd"] else None', "return None"),
    ("escort's walk checked", "plan.py", "    if esc:\n        em = members.get(esc)",
     "    if False:\n        em = members.get(esc)"),
    ("not sent in a water hand-off", "plan.py", '    if m.get("trading"):\n        return "在交水"',
     '    if False:\n        return "在交水"'),
    ("hand-off: the other side too", "plan.py",
     'out |= {t[k] for k in ("to", "from") if isinstance(t.get(k), str)}', "pass"),
    # plan.py: 3.6 / 3.7
    ("3.7 enemy near the corpse", "plan.py", "if d3(p, pos) <= r:", "if False:"),
    ("3.7 elite x2", "plan.py", "        r = base * (2 if big else 1)", "        r = base"),
    ("3.7 after a retreat x2", "plan.py", 'base = cfg["enemy_retreat_yd"] if recent else cfg["enemy_yd"]',
     'base = cfg["enemy_yd"]'),
    ("3.7 hostile NPCs count", "plan.py",
     'if not isinstance(m, dict) or m.get("reaction") != "hostile" or m.get("alive") is False:',
     'if not isinstance(m, dict) or m.get("reaction") != "hostile" or m.get("alive") is False '
     'or m.get("kind") != "creature":'),
    ("3.7 mobs on a member left out", "plan.py",
     'if m.get("attacking") in MEMBERS or ((m.get("target") or {}).get("name") in MEMBERS):\n            continue',
     "if False:\n            continue"),
    ("3.7 line check", "plan.py", "if seg_dist(p, start, end) <= r:", "if False:"),
    ("3.7 line elite x2", "plan.py", 'r = cfg["line_yd"] * (2 if big else 1) * (2 if recent else 1)',
     'r = cfg["line_yd"] * (2 if recent else 1)'),
    ("3.7 line after a retreat x2", "plan.py", 'r = cfg["line_yd"] * (2 if big else 1) * (2 if recent else 1)',
     'r = cfg["line_yd"] * (2 if big else 1)'),
    ("3.6 walk_yd", "plan.py", 'if d > cfg["walk_yd"]:', "if False:"),
    ("3.6 height difference", "plan.py",
     'if mp[2] is not None and cp[2] is not None and abs(mp[2] - cp[2]) > cfg["max_dz_yd"]:', "if False:"),
    ("3.6 loot_yd", "plan.py", 'elif d3(cp, mp) > cfg["loot_yd"]:', "elif False:"),
    ("3.6 done set", "plan.py", "        if cid in done:\n            continue", "        if False:\n            continue"),
    ("3.6 other map", "plan.py",
     'elif c.get("map") is not None and mm.get("map") is not None and c.get("map") != mm.get("map"):', "elif False:"),
    ("needs: done objectives left out", "plan.py", 'if not isinstance(c, dict) or c.get("done") is not False:',
     "if not isinstance(c, dict):"),
    ("needs: older than 20 min unknown", "plan.py", "if not isinstance(t, (int, float)) or now - t > max_age_s:",
     "if not isinstance(t, (int, float)):"),
    ("summary: have→after/need", "plan.py", 'return f"{name}（Q{quest} {have}→{after}/{need}）"',
     'return f"{name}（Q{quest} {after}/{need}）"'),
    # gear.py: who can use it
    ("gear: weapon skill trained", "gear.py", '        if sub not in subs:\n            return f"没练 weapon {sub}"',
     '        if False:\n            return f"没练 weapon {sub}"'),
    ("gear: skills unknown", "gear.py", '        if subs is None:\n            return "读不到武器技能"',
     '        if False:\n            return "读不到武器技能"'),
    ("gear: class weapon types", "gear.py", '        if sub not in PROF[name]["weapon"]:', "        if False:"),
    ("gear: armor types", "gear.py", '        if sub not in PROF[name]["armor"]:', "        if False:"),
    ("gear: tank no two-hand", "gear.py", '        if name in NO_TWO_HAND and slot == "two_hand":', "        if False:"),
    ("gear: tank no off-hand-only weapon", "gear.py",
     '        if name in SHIELD_ONLY_OFF_HAND and SLOT_MAP[slot] == ["off_hand"]:\n            return "坦克不拿只能副手的武器"',
     '        if False:\n            return "坦克不拿只能副手的武器"'),
    ("gear: tank keeps the shield", "gear.py",
     '        if name in SHIELD_ONLY_OFF_HAND and SLOT_MAP[slot] == ["off_hand"] and sub != SHIELD:', "        if False:"),
    ("gear: level", "gear.py",
     "    if isinstance(need, int) and need > 0 and (not isinstance(lv, int) or lv < need):", "    if False:"),
    # gear.py: scores and gains
    ("gear: armor counted", "gear.py", '    if info.get("armor"):\n        pts["armor"]',
     '    if False:\n        pts["armor"]'),
    ("gear: two-hand against main + off", "gear.py", "            cur = None if off is None else round(cur + off, 2)",
     "            cur = cur"),
    ("gear: Owenblade both hands", "gear.py",
     '    if info["slot"] == "one_hand" and profiles[name].get("dps", {}).get("off_hand", 0) == 0:',
     '    if info["slot"] == "one_hand":'),
    ("gear: ring / trinket against the worse", "gear.py", '    slots = SLOT_MAP[info["slot"]]\n',
     '    slots = SLOT_MAP[info["slot"]][:1]\n'),
    # gear.py: who gets it
    ("gear: 10 % tie", "gear.py",
     '    group = [c for c in cands if r2(c["gain"]) >= edge]',
     '    group = [c for c in cands if r2(c["gain"]) >= g0]'),
    ("gear: 10 % of the first gain's size", "gear.py",
     '    edge = r2(g0 - abs(g0) * tie_pct / 100.0)',
     '    edge = r2(g0 * (1 - tie_pct / 100.0))'),
    ("gear: the tie edge at 2 decimals", "gear.py",
     '    edge = r2(g0 - abs(g0) * tie_pct / 100.0)',
     '    edge = g0 - abs(g0) * tie_pct / 100.0'),
    ("gear: 2 decimals", "gear.py", "    return round(float(x), 2)", "    return float(x)"),
    ("gear: not-BoP ties at tie_pct", "gear.py", '    c, how = pick(ok, cfg["tie_pct"])\n    up =', '    c, how = pick(ok, 0.0)\n    up ='),
    ("gear: BoE suffix, owner no candidate -> lower slot", "gear.py",
     '            c, how = lower_slot(ok)\n            out.update(to=c["who"], rule=pre + "suffix_" + how)',
     '            c, how = pick(ok, cfg["tie_pct"])\n            out.update(to=c["who"], rule=pre + "suffix_" + how)'),
    ("gear: tie -> lower slot score", "gear.py", '    if len(lows) == 1:\n        return lows[0], "tie_lower_slot"',
     '    if False:\n        return lows[0], "tie_lower_slot"'),
    ("gear: tie -> order", "gear.py", '    return min(lows, key=lambda c: ORDER.index(c["who"])), "tie_order"',
     '    return max(lows, key=lambda c: ORDER.index(c["who"])), "tie_order"'),
    ("gear: the order itself", "gear.py",
     'ORDER = ("Owenheal", "Owenfrost", "Owenlight", "Owenblade", "Owentank")',
     'ORDER = ("Owenfrost", "Owenheal", "Owenlight", "Owenblade", "Owentank")'),
    ("gear: BoP needs gain > 0 (else spare)", "gear.py",
     '        pos = [c for c in ok if r2(c["gain"]) > 0]\n        c, how = pick(pos or ok, cfg["tie_pct"])',
     '        pos = ok\n        c, how = pick(pos or ok, cfg["tie_pct"])'),
    ("gear: spare flag", "gear.py", '        if not pos:\n            out.update(spare=True, why="能用但没有提升（备用）")',
     '        if False:\n            out.update(spare=True, why="能用但没有提升（备用）")'),
    ("gear: suffix by name difference", "gear.py",
     "    return isinstance(loot_name, str) and bool(loot_name.strip()) and isinstance(base, str) and loot_name != base",
     "    return False"),
    ("gear: suffix not by \"of\"", "gear.py",
     "    return isinstance(loot_name, str) and bool(loot_name.strip()) and isinstance(base, str) and loot_name != base",
     '    return isinstance(loot_name, str) and " of " in loot_name'),
    ("gear: BoP suffix -> lowest slot", "gear.py", "        if suffix:\n            c, how = lower_slot(ok)",
     "        if False:\n            c, how = lower_slot(ok)"),
    ("gear: BoE suffix by type", "gear.py", '        if owner in [c["who"] for c in ok]:', "        if False:"),
    ("gear: unsure only when data is missing", "gear.py", '        if missing:\n            out.update(rule="unsure"',
     '        if False:\n            out.update(rule="unsure"'),
    ("gear: data missing -> unsure, not for sale", "gear.py", '        if missing:\n            out.update(rule="unsure"',
     '        if True:\n            out.update(rule="unsure"'),
    ("gear: unknown quality / binding -> manual", "gear.py",
     '    if info is None or quality_of(info) is None or not isinstance(info.get("bind"), str) or not info.get("bind"):',
     "    if info is None:"),
    ("gear: manual goes to nobody", "gear.py", '        out.update(to=None, rule="manual", why="品质或绑定读不到：待人工分配")',
     '        out.update(rule="manual", why="品质或绑定读不到：待人工分配")'),
    ("gear: BoP rare+ irreversible", "gear.py", '    return bind == "on_pickup" and q >= 3', "    return False"),
    ("gear: unknown is irreversible", "gear.py",
     "    if q is None or not isinstance(bind, str) or not bind:\n        return True",
     "    if q is None or not isinstance(bind, str) or not bind:\n        return False"),
    ("gear: nobody can use -> most free, for sale", "gear.py", "            to = most_free(party)\n", "            to = TANK\n"),
    ("gear: most free slots", "gear.py", "    return max(ok, key=lambda n: (free(n), -ORDER.index(n)))",
     "    return ok[0]"),
    ("gear: most free ties by order", "gear.py", "    return max(ok, key=lambda n: (free(n), -ORDER.index(n)))",
     "    return max(ok, key=lambda n: (free(n), ORDER.index(n)))"),
    ("gear: not gear -> most free", "gear.py", '        out.update(to=most_free(party), rule="most_free", why="不是装备")',
     '        out.update(rule="most_free", why="不是装备")'),
    ("gear: quest item lowest have / need", "gear.py",
     "wants.append((min(_ratio(e) for e in hits), MEMBERS.index(n), n))",
     "wants.append((MEMBERS.index(n), min(_ratio(e) for e in hits), n))"),
    ("gear: min_gain labels upgrade / spare", "gear.py", '    up = r2(c["gain"]) > cfg["min_gain"]', '    up = r2(c["gain"]) > 0'),
    # config.py: levels and the 11.4 cap
    ("config: clear capped", "config.py", "    if irreversible or part in IRREVERSIBLE_PARTS:", "    if irreversible:"),
    ("config: BoP rare+ capped", "config.py", "    if irreversible or part in IRREVERSIBLE_PARTS:",
     "    if part in IRREVERSIBLE_PARTS:"),
    ("config: cap is dryrun", "config.py", 'IRREVERSIBLE_CAP = "dryrun"', 'IRREVERSIBLE_CAP = "live"'),
    ("config: the lower of mode and part", "config.py",
     "return LEVELS[min(LEVELS.index(level_of(a)), LEVELS.index(level_of(b)))]",
     "return LEVELS[max(LEVELS.index(level_of(a)), LEVELS.index(level_of(b)))]"),
    ("config: unknown level is off", "config.py", '    return v if v in LEVELS else "off"',
     '    return v if v in LEVELS else "live"'),
    # config.py / http.py (review-lootplus-code-20261209 items 4, 10)
    ("config: an unreadable file is None (the last good values kept)", "config.py",
     '        return None, [f"{path}: {e}"]', '        return parse({})[0], [f"{path}: {e}"]'),
    ("config: no JSON object is unreadable too", "config.py",
     '    if not isinstance(raw, dict):\n        return None, [f"{path}: a JSON object is expected"]',
     '    if False:\n        return None, [f"{path}: a JSON object is expected"]'),
    ("http: GET /api/loot under the lock", "http.py", "    with lock:\n        return 200, looter.state()",
     "    if True:\n        return 200, looter.state()"),
]


def copy_tree(dest):
    """git archive HEAD | tar -x -C dest, then the working tree's lootplus/ over it."""
    arc = subprocess.Popen(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(dest)], stdin=arc.stdout, check=True)
    arc.stdout.close()
    if arc.wait() != 0:
        raise SystemExit("git archive failed")
    shutil.rmtree(dest / "lootplus", ignore_errors=True)
    shutil.copytree(ROOT / "lootplus", dest / "lootplus", ignore=shutil.ignore_patterns("__pycache__"))


def run_tests(dest):
    for p in dest.rglob("__pycache__"):
        shutil.rmtree(p, ignore_errors=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "lootplus/tests", "-t", "."], cwd=dest,
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [ln for ln in r.stderr.splitlines() if ln.startswith(("FAILED", "OK", "Ran "))]
    return r.returncode, " ".join(tail)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="lootplus-mut-"))
    try:
        copy_tree(tmp)
        code, tail = run_tests(tmp)
        print(f"baseline: {'ok' if code == 0 else 'FAILED'} ({tail})")
        if code != 0:
            return 2
        survived = 0
        for label, fname, old, new in MUTATIONS:
            path = tmp / "lootplus" / fname
            orig = path.read_bytes()
            text = orig.decode("utf-8")
            n = text.count(old)
            if n != 1:
                print(f"BAD   {label}: {fname} has the text {n} times")
                survived += 1
                continue
            try:
                path.write_bytes(text.replace(old, new).encode("utf-8"))
                code, tail = run_tests(tmp)
            finally:
                path.write_bytes(orig)
            killed = code != 0
            survived += not killed
            print(f"{'killed  ' if killed else 'SURVIVED'} {label} ({fname}): {tail}")
        print(f"{len(MUTATIONS)} mutations, {len(MUTATIONS) - survived} killed, {survived} survived")
        return 1 if survived else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
