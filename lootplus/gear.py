"""Master-loot gear for loot+ (docs/design-loot-plus-20261209.md 5.5, with section 11.1 item 4 replacing its items 5, 7
and 8, 11.4, and the design review review-lootplus-design-20261209 items 7, 8, 17, 18 with the Supervisor's answers
msg_87c366e22745). Pure functions: no game calls; load_profiles is the one small file reader.

- usable: may this member use the item: armor type, the class's weapon types AND the weapon skill trained (value > 0);
  Owentank never takes a two-hand weapon nor anything that only goes in the off hand except a shield; level.
- score / stat_points: as orca gear_optimizer.score (weights from stat_profiles.json; the item's armor value times the
  "armor" weight counts).
- gain_of: score in the item's slot minus what that slot scores now ("cur"): a two-hand weapon against main hand + off
  hand; a one-hand weapon for Owenblade the better of main and off hand (his off-hand dps weight), for the others the
  main hand; rings and trinkets against the worse of the two; an empty slot scores 0.
- assign: who gets one master_loot item.
  Bind on pickup (11.1 item 4): somebody can use it and gains > 0 -> the biggest gain; gains within tie_pct (10 %) of
  the bigger one -> the lower cur; still level -> Owenheal > Owenfrost > Owenlight > Owenblade > Owentank. Somebody can
  use it but nobody gains -> the same pick among them, marked spare (msg_87c366e22745). A random-suffix one (the loot
  name differs from the base name) -> the lowest cur among those who can use it, then the order (review item 6/17).
  Nobody can use it / data missing -> Owentank, unsure.
  Bind on equip (5.5 item 6): the biggest gain however small (no gain: still the biggest, spare); a random-suffix one
  by 5.5 item 7's type table when that member can use it; nobody can use it -> Owentank.
  A two-hand weapon nobody can use (any binding) -> the member with the most free slots, for_sale (msg_87c366e22745:
  "the tank takes no two-hand weapon" is about equipping it). Not gear, and quest items nobody needs -> the most free
  slots; a quest item somebody needs -> the lowest have / need.
  Quality or binding not known -> nobody (to None, "待人工分配"), treated as capped (review item 7).
  irreversible: capped_item (bind on pickup and rare or better, or not known); config.assign_level keeps those at
  dryrun until the iron rule wow:rule:irreversible-ops-human-approval:v1 changes (Supervisor msg_3df0b54b540b), and
  manual_entry gives the "待人工分配：物品、尸体、建议给谁" line.

PROF, SKILL_SUBCLASS, SLOT_MAP, stat_points and score are copied from C:\\Users\\Administrator\\Desktop\\orca\\
gear_optimizer.py (2026-12-09); SLOT_MAP adds the slot names item_info uses for shields and off-hand items
(off_hand_shield, held_in_off_hand), which the orca map lacks."""
import json
from pathlib import Path

from lootplus.items import info_of, item_id, quality_of

MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
ORDER = ("Owenheal", "Owenfrost", "Owenlight", "Owenblade", "Owentank")   # 11.1 item 4: the last tie-break
TANK = "Owentank"                     # the master looter: what nobody can use, and "unsure"
FOR_SALE_SLOTS = ("two_hand",)        # nobody can use one: the most free slots take it to sell

SLOT_MAP = {
    "finger": ["finger1", "finger2"], "trinket": ["trinket1", "trinket2"],
    "one_hand": ["main_hand", "off_hand"], "main_hand": ["main_hand"], "two_hand": ["main_hand"],
    "off_hand": ["off_hand"], "holdable": ["off_hand"], "shield": ["off_hand"],
    "ranged": ["ranged"], "thrown": ["ranged"], "wand": ["ranged"], "relic": ["ranged"],
    "robe": ["chest"], "chest": ["chest"], "head": ["head"], "neck": ["neck"],
    "shoulder": ["shoulders"], "shoulders": ["shoulders"], "back": ["back"], "wrist": ["wrists"],
    "wrists": ["wrists"], "hands": ["hands"], "waist": ["waist"], "legs": ["legs"], "feet": ["feet"],
    # item_info's names (orca item_info_cache.json) that gear_optimizer's map does not have
    "off_hand_shield": ["off_hand"], "held_in_off_hand": ["off_hand"], "ranged_right": ["ranged"],
}
# armor subclass: 0 misc (rings, necks, cloaks, trinkets), 1 cloth, 2 leather, 3 mail, 4 plate, 6 shield
# weapon subclass: 0 axe, 1 axe2h, 2 bow, 3 gun, 4 mace, 5 mace2h, 6 polearm, 7 sword, 8 sword2h,
#                  10 staff, 13 fist, 15 dagger, 16 thrown, 18 crossbow, 19 wand
PROF = {
    "Owentank": {"armor": {0, 1, 2, 3, 6}, "weapon": {0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 13, 15, 16, 18}},
    "Owenlight": {"armor": {0, 1, 2, 3, 6}, "weapon": {0, 1, 4, 5, 6, 7, 8}},
    "Owenheal": {"armor": {0, 1}, "weapon": {4, 10, 15, 19}},
    "Owenfrost": {"armor": {0, 1}, "weapon": {7, 10, 15, 19}},
    "Owenblade": {"armor": {0, 1, 2}, "weapon": {2, 3, 4, 7, 13, 15, 16, 18}},
}
# Weapon skill name (the `skills` tool) -> weapon subclass ids; counts only when trained (value > 0)
SKILL_SUBCLASS = {
    "Axes": {0}, "Two-Handed Axes": {1}, "Bows": {2}, "Guns": {3}, "Maces": {4},
    "Two-Handed Maces": {5}, "Polearms": {6}, "Swords": {7}, "Two-Handed Swords": {8},
    "Staves": {10}, "Fist Weapons": {13}, "Daggers": {15}, "Thrown": {16},
    "Crossbows": {18}, "Wands": {19},
}
NO_TWO_HAND = {"Owentank"}            # keeps a shield
SHIELD_ONLY_OFF_HAND = {"Owentank"}   # ... so nothing else that only goes in the off hand
SHIELD = 6
# 5.5 item 7 (wow-loot-method-free-for-all): a random-suffix item by its type: cloth -> Owenheal, leather ->
# Owenblade, mail / shield -> Owenlight; rings, cloaks, weapons by the suffix's main stat
ARMOR_TYPE_OWNER = {1: "Owenheal", 2: "Owenblade", 3: "Owenlight", 6: "Owenlight"}
STAT_OWNER = {"intellect": "Owenheal", "agility": "Owenblade", "strength": "Owenlight", "defense": "Owentank"}
SUFFIX_STAT = {
    "of intellect": "intellect", "of the owl": "intellect", "of the eagle": "intellect",
    "of agility": "agility", "of the monkey": "agility", "of the wolf": "agility",
    "of strength": "strength", "of the bear": "strength", "of the boar": "strength", "of the gorilla": "strength",
    "of defense": "defense", "of blocking": "defense",
}


def load_profiles(path):
    """stat_profiles.json -> {name: profile}; {} when missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("weights"), dict)}


def stat_points(info, suffix=None):
    pts = {}
    for s in info.get("stats", []) or []:
        pts[s["stat"]] = pts.get(s["stat"], 0) + s["value"]
    if info.get("armor"):
        pts["armor"] = pts.get("armor", 0) + info["armor"]
    if suffix:
        for s in suffix.get("stats", []) or []:
            pts[s["stat"]] = pts.get(s["stat"], 0) + s["value"]
        for b in suffix.get("bonuses", []) or []:
            key = "resistance" if b.get("type") == "resistance" else b.get("type")
            pts[key] = pts.get(key, 0) + b.get("value", 0)
    return pts


def score(profiles, name, info, slot, suffix=None):
    prof = profiles[name]
    w = prof["weights"]
    v = sum(w.get(k, 0) * n for k, n in stat_points(info, suffix).items())
    if info.get("dps"):
        v += prof.get("dps", {}).get(slot, 0) * info["dps"]
    return round(v, 2)


def trained(skills):
    """The weapon subclasses a member has trained (skill value > 0) -> a set; None when his skills are not known.
    skills: data/party_items.json's {"weapons": {"Swords": 150}} or the skills tool's {"skills": [{name, value}]}."""
    if not isinstance(skills, dict):
        return None
    if isinstance(skills.get("result"), dict):
        skills = skills["result"]
    if isinstance(skills.get("weapons"), dict):
        pairs = skills["weapons"].items()
    elif isinstance(skills.get("skills"), list):
        pairs = [(s.get("name"), s.get("value")) for s in skills["skills"] if isinstance(s, dict)]
    else:
        return None
    out = set()
    for n, v in pairs:
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 and n in SKILL_SUBCLASS:
            out |= SKILL_SUBCLASS[n]
    return out


def is_gear(info):
    return isinstance(info, dict) and info.get("class") in ("armor", "weapon") and info.get("slot") in SLOT_MAP


def usable(name, info, member):
    """None when `name` may use this item (5.5 item 2), else why not."""
    if not is_gear(info):
        return "不是装备"
    cls, sub, slot = info.get("class"), info.get("subclass_id"), info.get("slot")
    if name not in PROF:
        return "不是队员"
    if cls == "armor":
        if sub not in PROF[name]["armor"]:
            return f"不能穿 armor {sub}"
        if name in SHIELD_ONLY_OFF_HAND and SLOT_MAP[slot] == ["off_hand"] and sub != SHIELD:
            return "坦克副手留盾"
    else:
        if name in NO_TWO_HAND and slot == "two_hand":
            return "坦克不拿双手武器"
        if name in SHIELD_ONLY_OFF_HAND and SLOT_MAP[slot] == ["off_hand"]:
            return "坦克不拿只能副手的武器"
        if sub not in PROF[name]["weapon"]:
            return f"职业不能用 weapon {sub}"
        subs = trained((member or {}).get("skills"))
        if subs is None:
            return "读不到武器技能"
        if sub not in subs:
            return f"没练 weapon {sub}"
    lv, need = (member or {}).get("level"), info.get("required_level")
    if isinstance(need, int) and need > 0 and (not isinstance(lv, int) or lv < need):
        return f"等级不够（{lv} < {need}）"
    return None


def _worn(member):
    eq = (member or {}).get("equipment")
    if isinstance(eq, dict) and isinstance(eq.get("result"), dict):
        eq = eq["result"]
    return eq.get("slots") if isinstance(eq, dict) and isinstance(eq.get("slots"), dict) else None


def slot_score(profiles, name, member, slot, items):
    """What `name` wears in this equipment slot scores now (empty: 0); None when his equipment or that item's data
    is not known."""
    worn = _worn(member)
    if worn is None:
        return None
    it = worn.get(slot)
    iid = item_id((it or {}).get("id")) if isinstance(it, dict) else None
    if iid is None:
        return 0.0
    info = info_of(items, iid)
    if info is None:
        return None
    return score(profiles, name, info, slot, it.get("suffix") if isinstance(it.get("suffix"), dict) else None)


def gain_of(profiles, name, info, member, items, suffix=None):
    """-> {"gain", "slot", "cur"} (the best slot for it; cur: what that slot scores now, both hands for a two-hand
    weapon) or {"why"} when it cannot be worked out."""
    if name not in profiles:
        return {"why": "没有属性权重"}
    slots = SLOT_MAP[info["slot"]]
    if info["slot"] == "one_hand" and profiles[name].get("dps", {}).get("off_hand", 0) == 0:
        slots = ["main_hand"]
    best = None
    for s in slots:
        cur = slot_score(profiles, name, member, s, items)
        if cur is not None and info["slot"] == "two_hand":
            off = slot_score(profiles, name, member, "off_hand", items)
            cur = None if off is None else round(cur + off, 2)
        if cur is None:
            return {"why": "读不到装备"}
        g = round(score(profiles, name, info, s, suffix) - cur, 2)
        if best is None or g > best["gain"]:
            best = {"gain": g, "slot": s, "cur": cur}
    return best


def is_random_suffix(info, loot_name=None):
    """A random-suffix item (review item 17): the name master_loot gives differs from the cache's base name (the
    cache only has the base: "Bandit Cinch" for "Bandit Cinch of the Monkey"); never judged by "of the" in a name."""
    base = (info or {}).get("name")
    return isinstance(loot_name, str) and bool(loot_name.strip()) and isinstance(base, str) and loot_name != base


def suffix_owner(info, loot_name=None):
    """5.5 item 7's type table for a bind-on-equip random-suffix item -> a member name, or None when it does not say:
    cloth -> Owenheal, leather -> Owenblade, mail / shield -> Owenlight; rings, necks, cloaks, trinkets and weapons by
    the suffix's main stat (SUFFIX_STAT: the part of the loot name after the base name)."""
    if info.get("class") == "armor" and info.get("subclass_id") in ARMOR_TYPE_OWNER:
        return ARMOR_TYPE_OWNER[info["subclass_id"]]
    base = info.get("name") or ""
    if isinstance(loot_name, str) and base and loot_name.startswith(base):
        return STAT_OWNER.get(SUFFIX_STAT.get(loot_name[len(base):].strip().lower()))
    return None


def pick(cands, tie_pct):
    """11.1 item 4 among candidates [{"who", "gain", "cur"}]: the biggest gain; a gain within tie_pct % of the bigger
    one (review item 8: its size is the base, so -1.05 ties with -1.0 at 10 %) is a tie, won by the lower score in
    that slot now (cur), then by ORDER. -> (candidate, how)."""
    top = max(cands, key=lambda c: (c["gain"], -ORDER.index(c["who"])))
    group = [c for c in cands if c["gain"] >= top["gain"] - abs(top["gain"]) * tie_pct / 100.0 - 1e-9]
    if len(group) == 1:
        return group[0], "max"
    low = min(c["cur"] for c in group)
    lows = [c for c in group if c["cur"] == low]
    if len(lows) == 1:
        return lows[0], "tie_lower_slot"
    return min(lows, key=lambda c: ORDER.index(c["who"])), "tie_order"


def lower_slot(cands):
    """Review item 6 for a bind-on-pickup random-suffix item: the one whose slot scores lowest now, then ORDER."""
    c = min(cands, key=lambda c: (c["cur"], ORDER.index(c["who"])))
    return c, "lower_slot"


def _ok_member(m):
    if not isinstance(m, dict):
        return "不在队伍里"
    if m.get("life", "alive" if m.get("alive") else None) != "alive":
        return "不在 / 死了"
    if m.get("eligible") is False:
        return "不能分（不在附近）"
    free = m.get("free")
    if isinstance(free, int) and not isinstance(free, bool) and free < 1:
        return "包满"
    return None


def most_free(party):
    """The member who can take an item (alive, eligible, a free slot) with the most free slots; a tie (or free not
    known: counts least) goes by ORDER (Supervisor msg_87c366e22745). None when nobody can take it."""
    ok = [n for n in ORDER if _ok_member((party or {}).get(n)) is None]
    if not ok:
        return None

    def free(n):
        f = party[n].get("free")
        return f if isinstance(f, int) and not isinstance(f, bool) else -1
    return max(ok, key=lambda n: (free(n), -ORDER.index(n)))


def _ratio(e):
    have, need = e.get("have"), e.get("need")
    return have / need if isinstance(have, (int, float)) and isinstance(need, (int, float)) and need > 0 else 1.0


def capped_item(info):
    """11.4 / review item 7: an item whose handing out is irreversible: bind on pickup and rare or better, or its
    quality or binding not known (then it is treated as such)."""
    if not isinstance(info, dict):
        return True
    q, bind = quality_of(info), info.get("bind")
    if q is None or not isinstance(bind, str) or not bind:
        return True
    return bind == "on_pickup" and q >= 3


def assign(item, items, party, profiles, cfg, needs=None):
    """One master_loot item ({slot, id, name, count}) -> {"id", "name", "to", "rule", "unsure", "spare", "for_sale",
    "why", "bind", "quality", "suffix", "irreversible", "candidates": [{"who", "ok", "why", "gain", "slot", "cur"}]}.
    to None: nobody gets it automatically (待人工分配 / nobody can take it). irreversible: capped_item (config.
    assign_level keeps it at dryrun until the iron rule changes; manual_entry gives the line for people).
    party: {member: {"life", "level", "eligible", "free", "skills", "equipment"}} (party_items' skills / equipment
    shapes); needs: {member: plan.needs_of(...)} for quest items."""
    iid = item_id((item or {}).get("id"))
    loot_name = (item or {}).get("name")
    info = info_of(items, iid)
    out = {"id": iid, "name": loot_name or (info or {}).get("name"), "to": TANK, "rule": None, "unsure": False,
           "spare": False, "for_sale": False, "why": None, "bind": (info or {}).get("bind"),
           "quality": quality_of(info), "suffix": False, "irreversible": capped_item(info), "candidates": []}
    if info is None or quality_of(info) is None or not isinstance(info.get("bind"), str) or not info.get("bind"):
        out.update(to=None, rule="manual", why="品质或绑定读不到：待人工分配")
        return out
    if info.get("class") == "quest" or info.get("bind") == "quest":
        wants = []
        for n in MEMBERS:
            hits = ((needs or {}).get(n) or {}).get(iid) or []
            if hits and _ok_member((party or {}).get(n)) is None:
                wants.append((min(_ratio(e) for e in hits), MEMBERS.index(n), n))
        if wants:
            out.update(to=min(wants)[2], rule="quest")
        else:
            out.update(to=most_free(party), rule="quest_most_free", why="没人要这个任务物品")
        return out
    if not is_gear(info):
        out.update(to=most_free(party), rule="most_free", why="不是装备")
        return out
    suffix = is_random_suffix(info, loot_name)
    out["suffix"] = suffix
    ok, missing = [], False
    for n in ORDER:
        m = (party or {}).get(n)
        why = _ok_member(m) or usable(n, info, m)
        row = {"who": n, "ok": False, "why": why, "gain": None, "slot": None, "cur": None}
        if why is None:
            g = gain_of(profiles, n, info, m, items)
            if "why" in g:
                row["why"] = g["why"]
            else:
                row.update(ok=True, **g)
                ok.append(row)
        if row["why"] in ("读不到武器技能", "读不到装备", "没有属性权重"):
            missing = True
        out["candidates"].append(row)
    bind = info.get("bind")
    if not ok:
        why = "读不到数据" if missing else "没人能用"
        if info.get("slot") in FOR_SALE_SLOTS and not missing:
            out.update(to=most_free(party), rule="for_sale", for_sale=True, unsure=bind == "on_pickup",
                       why="没人能用：给空格最多的人拿去卖")
        else:
            out.update(rule="bop_nobody" if bind == "on_pickup" else "nobody", unsure=bind == "on_pickup", why=why)
        return out
    if bind == "on_pickup":
        if suffix:
            c, how = lower_slot(ok)
            out.update(to=c["who"], rule="suffix_" + how)
            return out
        pos = [c for c in ok if c["gain"] > 0]
        c, how = pick(pos or ok, cfg["tie_pct"])
        out.update(to=c["who"], rule=("bop_gain" if pos else "bop_spare") + ("" if how == "max" else ":" + how))
        if not pos:
            out.update(spare=True, why="能用但没有提升（备用）")
        return out
    if bind == "on_equip":
        owner = suffix_owner(info, loot_name) if suffix else None
        if owner in [c["who"] for c in ok]:
            out.update(to=owner, rule="suffix_type")
            return out
        pos = [c for c in ok if c["gain"] > 0]
        c, how = pick(pos or ok, 0.0)
        out.update(to=c["who"], rule=("boe_gain" if pos else "boe_spare") + ("" if how == "max" else ":" + how))
        if not pos:
            out.update(spare=True, why="能用但没有提升（备用，可交易）")
        return out
    pos = [c for c in ok if c["gain"] > cfg["min_gain"]]
    if pos:
        c, how = pick(pos, 0.0)
        out.update(to=c["who"], rule="gain" + ("" if how == "max" else ":" + how))
    else:
        out.update(to=most_free(party), rule="for_sale", for_sale=True, why=f"提升不到 {cfg['min_gain']}：拿去卖")
    return out


def manual_entry(result, corpse=None):
    """Review item 7: the "待人工分配" line for an item nobody may hand out automatically (a capped one, or one without
    a receiver): {"item", "name", "corpse", "suggest", "why"}."""
    why = result.get("why") or ("铁律 irreversible-ops-human-approval 未改：只演练" if result.get("irreversible") else None)
    return {"item": result.get("id"), "name": result.get("name"), "corpse": corpse, "suggest": result.get("to"),
            "why": why}
