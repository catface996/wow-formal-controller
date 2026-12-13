"""Read-only gear comparison: is anything in a member's bags better than what it wears, and can it be worn?

Only the read tools in ALLOWED_TOOLS are ever called (inventory, equipment, item_info, skills, status). Nothing here
equips, sells, moves or destroys anything: the result is a list of suggestions for a human to act on.

Flow:
  1. read_member(): per member, status (level), inventory, equipment, skills (weapon skills / armor proficiencies).
     inventory and equipment are required; a member whose server cannot be reached or answers badly is reported as
     unreadable and the others go on. A failed status leaves the level unknown (no level filter for it); failed
     skills fall back to the classic class rules (CLASS_RULES).
  2. item_info for every item id seen, cached in data/gear/items.json (ItemCache): the reply of a known id is not
     asked again (--refresh asks again).
  3. analyze(): pure. Scores every usable bag item for every member that can get it (the holder; other members only
     when it is not bind-on-pickup), against the same slot it wears now, and picks the swaps.
  4. format_text() / the report dict (--json).

Reply shapes seen live (2026-07, 1.12 core): see README.md "返回结构"."""
import json
import os
import re
import threading
from pathlib import Path

ALLOWED_TOOLS = frozenset({"inventory", "equipment", "item_info", "skills", "status"})

REPO = Path(__file__).resolve().parents[1]
CACHE_PATH = REPO / "data" / "gear" / "items.json"
CACHE_SCHEMA = 1

# The party (config.json has no class); a member not in here: its class is told from its class skill lines.
MEMBER_CLASS = {"Owentank": "warrior", "Owenlight": "paladin", "Owenheal": "priest", "Owenfrost": "mage",
                "Owenblade": "rogue"}
CLASS_LINES = {"Arms": "warrior", "Fury": "warrior", "Retribution": "paladin", "Discipline": "priest",
               "Shadow Magic": "priest", "Frost": "mage", "Fire": "mage", "Arcane": "mage",
               "Assassination": "rogue", "Combat": "rogue", "Subtlety": "rogue"}
CLASS_ZH = {"warrior": "战士", "paladin": "骑士", "rogue": "盗贼", "mage": "法师", "priest": "牧师"}

# Score = sum(stat value x weight) + weapon DPS x the factor of how the weapon is used. Tune here (README.md).
#   armor: per point (0.1 = 10 armor is 1 point); block: a shield's block value
#   spell_damage: all schools; spell_damage_<school>: one school (Owenfrost is frost); healing: +healing
#   melee_dps: main hand / one hand / two hand; offhand_dps: a weapon in the off hand; ranged_dps: bow, gun,
#   crossbow, thrown; wand_dps: a wand
WEIGHTS = {
    "warrior": {"stats": {"strength": 1.0, "stamina": 1.0, "agility": 0.5, "armor": 0.1, "block": 0.2,
                          "defense": 1.0, "attack_power": 0.5},
                "melee_dps": 3.0, "offhand_dps": 1.5, "ranged_dps": 0.5, "wand_dps": 0.0},
    "paladin": {"stats": {"strength": 1.0, "stamina": 1.0, "agility": 0.3, "intellect": 0.4, "spirit": 0.1,
                          "armor": 0.1, "block": 0.2, "defense": 0.8, "attack_power": 0.5, "spell_damage": 0.5,
                          "spell_damage_holy": 0.5, "healing": 0.3},
                "melee_dps": 3.0, "offhand_dps": 0.0, "ranged_dps": 0.0, "wand_dps": 0.0},
    "rogue": {"stats": {"agility": 1.0, "strength": 0.6, "stamina": 0.4, "armor": 0.02, "attack_power": 0.5},
              "melee_dps": 3.0, "offhand_dps": 1.5, "ranged_dps": 0.5, "wand_dps": 0.0},
    "mage": {"stats": {"intellect": 1.0, "spirit": 0.6, "stamina": 0.6, "spell_damage": 1.0,
                       "spell_damage_frost": 1.0, "spell_damage_fire": 0.4, "spell_damage_arcane": 0.4},
             "melee_dps": 0.0, "offhand_dps": 0.0, "ranged_dps": 0.0, "wand_dps": 0.5},
    "priest": {"stats": {"intellect": 1.0, "spirit": 1.0, "stamina": 0.6, "healing": 0.6, "spell_damage": 0.6,
                         "spell_damage_holy": 0.4, "spell_damage_shadow": 0.4},
               "melee_dps": 0.0, "offhand_dps": 0.0, "ranged_dps": 0.0, "wand_dps": 0.5},
}
MIN_DELTA = 1.0   # a swap must gain at least this many points (smaller gains are noise)

# item_info subclass_id -> the skill the skills tool names (1.12 ItemSubclass)
ARMOR_SKILL = {1: "Cloth", 2: "Leather", 3: "Mail", 4: "Plate Mail", 6: "Shield"}
WEAPON_SKILL = {0: "Axes", 1: "Two-Handed Axes", 2: "Bows", 3: "Guns", 4: "Maces", 5: "Two-Handed Maces",
                6: "Polearms", 7: "Swords", 8: "Two-Handed Swords", 10: "Staves", 13: "Fist Weapons", 15: "Daggers",
                16: "Thrown", 18: "Crossbows", 19: "Wands"}
WEAPON_ZH = {"Axes": "单手斧", "Two-Handed Axes": "双手斧", "Bows": "弓", "Guns": "枪", "Maces": "单手锤",
             "Two-Handed Maces": "双手锤", "Polearms": "长柄武器", "Swords": "单手剑", "Two-Handed Swords": "双手剑",
             "Staves": "法杖", "Fist Weapons": "拳套", "Daggers": "匕首", "Thrown": "投掷武器", "Crossbows": "弩",
             "Wands": "魔杖"}
ARMOR_ZH = {"Cloth": "布甲", "Leather": "皮甲", "Mail": "锁甲", "Plate Mail": "板甲", "Shield": "盾牌"}
# Classic class rules: what a class can learn (used when skills cannot be read, and to tell "not trained yet" from
# "this class can never use it"). Plate: warrior / paladin from level 40.
_ALL_MELEE = ("Axes", "Two-Handed Axes", "Maces", "Two-Handed Maces", "Swords", "Two-Handed Swords", "Polearms")
CLASS_RULES = {
    "warrior": {"armor": ("Cloth", "Leather", "Mail", "Shield"), "plate_at": 40, "dual_wield_at": 20,
                "weapons": _ALL_MELEE + ("Staves", "Daggers", "Fist Weapons", "Bows", "Crossbows", "Guns",
                                         "Thrown")},
    "paladin": {"armor": ("Cloth", "Leather", "Mail", "Shield"), "plate_at": 40, "weapons": _ALL_MELEE},
    "rogue": {"armor": ("Cloth", "Leather"), "dual_wield_at": 1,
              "weapons": ("Daggers", "Fist Weapons", "Maces", "Swords", "Bows", "Crossbows", "Guns", "Thrown")},
    "mage": {"armor": ("Cloth",), "weapons": ("Daggers", "Swords", "Staves", "Wands")},
    "priest": {"armor": ("Cloth",), "weapons": ("Daggers", "Maces", "Staves", "Wands")},
}

# item_info slot -> the equipment slots it can go in. two_hand also empties off_hand. Slots not here (none, bag,
# ammo, quiver, shirt, tabard, ...) are not gear for this tool.
ITEM_SLOTS = {"head": ("head",), "neck": ("neck",), "shoulders": ("shoulders",), "shoulder": ("shoulders",),
              "back": ("back",), "cloak": ("back",), "chest": ("chest",), "robe": ("chest",), "waist": ("waist",),
              "legs": ("legs",), "feet": ("feet",), "wrists": ("wrists",), "wrist": ("wrists",), "hands": ("hands",),
              "finger": ("finger1", "finger2"), "trinket": ("trinket1", "trinket2"),
              "main_hand": ("main_hand",), "two_hand": ("main_hand",), "one_hand": ("main_hand", "off_hand"),
              "off_hand": ("off_hand",), "off_hand_shield": ("off_hand",), "shield": ("off_hand",),
              "held_in_off_hand": ("off_hand",), "holdable": ("off_hand",),
              "ranged": ("ranged",), "thrown": ("ranged",), "ranged_right": ("ranged",), "relic": ("ranged",)}
# slots where the armor subclass does not limit who can wear it (a cloak is "cloth" for everyone)
NO_ARMOR_TYPE = {"back", "cloak", "neck", "finger", "trinket", "held_in_off_hand", "holdable"}
SLOT_ZH = {"head": "头部", "neck": "颈部", "shoulders": "肩部", "back": "背部", "chest": "胸部", "waist": "腰部",
           "legs": "腿部", "feet": "脚", "wrists": "手腕", "hands": "手", "finger1": "戒指1", "finger2": "戒指2",
           "trinket1": "饰品1", "trinket2": "饰品2", "main_hand": "主手", "off_hand": "副手", "ranged": "远程"}
STAT_ZH = {"strength": "力量", "agility": "敏捷", "stamina": "耐力", "intellect": "智力", "spirit": "精神",
           "armor": "护甲", "block": "格挡值", "defense": "防御", "attack_power": "攻强", "spell_damage": "法伤",
           "healing": "治疗", "spell_damage_frost": "冰法伤", "spell_damage_fire": "火法伤",
           "spell_damage_arcane": "奥法伤", "spell_damage_holy": "神圣法伤", "spell_damage_shadow": "暗影法伤",
           "spell_damage_nature": "自然法伤", "dps": "DPS"}
NOT_TRADEABLE = {"on_pickup", "quest"}   # soulbound once looted: only the holder can use it

_SPELL_PATTERNS = (
    (re.compile(r"^Increase (?:Spell )?Dam(?:age)?\s+(\d+)$", re.I), "spell_damage"),
    (re.compile(r"^Increase (Frost|Fire|Arcane|Shadow|Nature|Holy) Dam(?:age)?\s+(\d+)$", re.I), "school"),
    (re.compile(r"^Increase(?:d)? Healing\s+(\d+)$", re.I), "healing"),
    (re.compile(r"^(?:Increased? )?Attack Power\s+(\d+)$", re.I), "attack_power"),
    (re.compile(r"^Increased? Defense\s*\+?(\d+)$", re.I), "defense"),
)


# ---------------------------------------------------------------- reading the game (read tools only)

def _call(client, tool, **arguments):
    """The only way this package talks to a game server: a read tool from ALLOWED_TOOLS, nothing else."""
    if tool not in ALLOWED_TOOLS:
        raise ValueError(f"gear: {tool!r} is not a read tool this package may call")
    return client.call(tool, **arguments)


def _err(e):
    s = f"{type(e).__name__}: {e}"
    return s[:200]


def _ok_dict(reply):
    return isinstance(reply, dict) and reply.get("ok") is not False and not reply.get("_error")


def parse_level(reply):
    if not isinstance(reply, dict):
        return None
    n = reply.get("level_num")
    if isinstance(n, int) and not isinstance(n, bool):
        return n
    m = re.match(r"\s*(?:level\s+)?(\d+)", str(reply.get("level") or ""))
    return int(m.group(1)) if m else None


def parse_inventory(reply):
    """-> [{id, name, count, quality, container, slot, suffix}]; None when the reply has no item list."""
    if not isinstance(reply, dict):
        return None
    items = reply.get("items")
    if not isinstance(items, list):   # the flat list is missing: take the containers' own lists
        conts = reply.get("containers")
        if not isinstance(conts, list):
            return None
        items = [dict(it, container=c.get("container")) for c in conts if isinstance(c, dict)
                 for it in c.get("items") or [] if isinstance(it, dict)]
    out = []
    for it in items:
        if isinstance(it, dict) and isinstance(it.get("id"), int):
            out.append({"id": it["id"], "name": it.get("name"), "count": it.get("count"),
                        "quality": it.get("quality"), "container": it.get("container"), "slot": it.get("slot"),
                        "suffix": it.get("suffix") if isinstance(it.get("suffix"), dict) else None})
    return out


def parse_equipment(reply):
    """-> {slot: {id, name, quality, suffix, durability}}; None when the reply has no slots."""
    if not _ok_dict(reply) or not isinstance(reply.get("slots"), dict):
        return None
    out = {}
    for slot, it in reply["slots"].items():
        if isinstance(it, dict) and isinstance(it.get("id"), int):
            out[slot] = {"id": it["id"], "name": it.get("name"), "quality": it.get("quality"),
                         "suffix": it.get("suffix") if isinstance(it.get("suffix"), dict) else None,
                         "durability": it.get("durability")}
    return out


def parse_skills(reply):
    """-> (weapon skill names, armor proficiency names, class line names); None when unusable. Category 6 =
    weapon skills (also Defense, Dual Wield, Unarmed), 8 = armor proficiencies, 7 = class lines (Arms, Frost ...)."""
    if not _ok_dict(reply) or not isinstance(reply.get("skills"), list):
        return None
    weapons, armor, lines = set(), set(), set()
    for s in reply["skills"]:
        if not isinstance(s, dict) or not s.get("name"):
            continue
        if s.get("value", 1) in (0, None):
            continue
        cat = s.get("category")
        {6: weapons, 8: armor, 7: lines}.get(cat, set()).add(str(s["name"]))
    return weapons, armor, lines


def class_rule_skills(cls, level):
    """(weapon skills, armor proficiencies) a class has by the classic rules at this level."""
    rule = CLASS_RULES.get(cls) or {"armor": ("Cloth",), "weapons": ()}
    armor = set(rule["armor"])
    if rule.get("plate_at") and (level or 0) >= rule["plate_at"]:
        armor.add("Plate Mail")
    weapons = set(rule["weapons"])
    if rule.get("dual_wield_at") and (level or 0) >= rule["dual_wield_at"]:
        weapons.add("Dual Wield")
    return weapons, armor


def read_member(name, client, cls=None):
    """One member's readings -> a member dict. ok False (with error) when inventory or equipment cannot be read."""
    m = {"name": name, "class": cls or MEMBER_CLASS.get(name), "level": None, "ok": False, "error": None,
         "notes": [], "bags": [], "equipped": {}, "weapon_skills": set(), "armor_skills": set(),
         "skills_from": None}
    replies = {}
    for tool in ("inventory", "equipment", "status", "skills"):
        try:
            replies[tool] = _call(client, tool)
        except Exception as e:  # noqa: BLE001  an unreachable server, a timeout, a tool error: reported, not fatal
            replies[tool] = None
            m["notes"].append(f"{tool} 读取失败: {_err(e)}")
            if tool == "inventory":   # the server is down: the other reads would only wait for it again
                m["error"] = m["notes"][-1]
                return m
    bags, eq = parse_inventory(replies["inventory"]), parse_equipment(replies["equipment"])
    if bags is None or eq is None:
        m["error"] = "inventory/equipment 返回无法解析" if not m["notes"] else "; ".join(m["notes"])
        return m
    m.update(ok=True, bags=bags, equipped=eq, level=parse_level(replies["status"]))
    if m["level"] is None:
        m["notes"].append("等级未知：不按等级过滤")
    sk = parse_skills(replies["skills"])
    if sk is not None:
        m["weapon_skills"], m["armor_skills"], lines = sk
        m["skills_from"] = "skills"
        if not m["class"]:
            m["class"] = next((CLASS_LINES[x] for x in sorted(lines) if x in CLASS_LINES), None)
    if not m["class"]:
        m["notes"].append("职业未知：按法师规则算")   # the most limited rules: never suggests what it cannot wear
        m["class"] = "mage"
    if sk is None:
        m["weapon_skills"], m["armor_skills"] = class_rule_skills(m["class"], m["level"])
        m["skills_from"] = "class_rules"
        m["notes"].append("技能未读到：按职业规则判断护甲/武器")
    return m


# ---------------------------------------------------------------- item_info cache

class ItemCache:
    """item_info replies by item id, kept in a JSON file (only good replies). The directory gets a .gitignore of
    its own ("*"): runtime data is never committed."""

    def __init__(self, path=CACHE_PATH):
        self.path = Path(path) if path else None
        self.items = {}
        self.dirty = False
        if self.path and self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("schema") == CACHE_SCHEMA and isinstance(raw.get("items"), dict):
                    self.items = {int(k): v for k, v in raw["items"].items() if isinstance(v, dict)}
            except (OSError, ValueError):
                self.items = {}   # a broken cache is read again from the game

    def get(self, item_id):
        return self.items.get(item_id)

    def put(self, item_id, info):
        if _ok_dict(info) and info.get("class"):
            self.items[item_id] = info
            self.dirty = True

    def save(self):
        if not self.path or not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ignore = self.path.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"schema": CACHE_SCHEMA, "items": {str(k): v for k, v in sorted(self.items.items())}},
                                  ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, self.path)
        self.dirty = False


def fetch_items(members, clients, cache, refresh=False):
    """item_info for every id the readable members carry or wear and the cache does not have yet: each id is asked
    on the server of the first member that has it, one thread per server. -> {id: error} of the ids that failed."""
    wanted = {}
    for m in members:
        if not m["ok"]:
            continue
        ids = [it["id"] for it in m["bags"]] + [it["id"] for it in m["equipped"].values()]
        for i in ids:
            if (refresh or cache.get(i) is None) and not any(i in v for v in wanted.values()):
                wanted.setdefault(m["name"], []).append(i)
    failed, lock = {}, threading.Lock()

    def run(name, ids):
        for i in ids:
            try:
                info = _call(clients[name], "item_info", item=i)
            except Exception as e:  # noqa: BLE001
                with lock:
                    failed[i] = _err(e)
                continue
            with lock:
                if _ok_dict(info) and info.get("class"):
                    cache.put(i, info)
                else:
                    failed[i] = "item_info 返回无法解析"

    threads = [threading.Thread(target=run, args=(n, ids), daemon=True) for n, ids in wanted.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return failed


# ---------------------------------------------------------------- scoring (pure)

def item_stats(info, suffix=None):
    """All the numbers of one item: item_info stats + armor + block + the spells' bonuses + the random suffix
    ("of the Bear": its stats and bonuses are only in the inventory / equipment entry, not in item_info)."""
    out = {}

    def add(k, v):
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v:
            out[k] = out.get(k, 0) + v

    for s in (info or {}).get("stats") or []:
        if isinstance(s, dict) and s.get("stat"):
            add(str(s["stat"]).lower(), s.get("value"))
    add("armor", (info or {}).get("armor"))
    add("block", (info or {}).get("block"))
    for sp in (info or {}).get("spells") or []:
        if not isinstance(sp, dict) or sp.get("trigger") not in (None, "on_equip"):
            continue
        name = str(sp.get("name") or "").strip()
        for pat, key in _SPELL_PATTERNS:
            mt = pat.match(name)
            if mt:
                if key == "school":
                    add("spell_damage_" + mt.group(1).lower(), int(mt.group(2)))
                else:
                    add(key, int(mt.group(1)))
                break
    if isinstance(suffix, dict):
        for s in suffix.get("stats") or []:
            if isinstance(s, dict) and s.get("stat"):
                add(str(s["stat"]).lower(), s.get("value"))
        for b in suffix.get("bonuses") or []:
            if isinstance(b, dict):
                key = b.get("stat") or b.get("skill")
                if key:
                    add(str(key).lower().replace(" ", "_"), b.get("value"))
    return out


def dps_kind(info, target_slot):
    """How a weapon's DPS counts in this slot: wand / ranged / offhand / melee; None for a non-weapon."""
    if (info or {}).get("class") != "weapon":
        return None
    if info.get("subclass_id") == 19:
        return "wand"
    if info.get("slot") in ("ranged", "thrown", "ranged_right") or target_slot == "ranged":
        return "ranged"
    return "offhand" if target_slot == "off_hand" else "melee"


def score(cls, info, suffix=None, target_slot=None):
    """-> (points, stats) of one item for one class in one slot."""
    w = WEIGHTS.get(cls) or WEIGHTS["mage"]
    stats = item_stats(info, suffix)
    pts = sum(w["stats"].get(k, 0.0) * v for k, v in stats.items())
    kind = dps_kind(info, target_slot)
    dps = (info or {}).get("dps")
    if kind and isinstance(dps, (int, float)):
        stats["dps"] = round(float(dps), 1)
        pts += w.get(kind + "_dps", 0.0) * float(dps)
    return round(pts, 1), stats


def is_gear(info):
    return isinstance(info, dict) and info.get("class") in ("armor", "weapon") and info.get("slot") in ITEM_SLOTS


def usable(member, info):
    """Can this member wear this item now? -> (True, None) or (False, (kind, text)); kind: level / class /
    untrained (the class can learn the weapon skill but has not)."""
    lvl, req = member.get("level"), info.get("required_level") or 0
    sub, slot, cls = info.get("subclass_id"), info.get("slot"), member["class"]
    if info.get("class") == "armor" and slot not in NO_ARMOR_TYPE and sub not in (0, None):
        skill = ARMOR_SKILL.get(sub)
        if skill is None:
            return False, ("class", "不是这些职业能用的护甲类型")
        if skill not in member["armor_skills"] and not (skill == "Plate Mail" and "Plate" in member["armor_skills"]):
            _, rule_a = class_rule_skills(cls, 60)
            if skill in rule_a and skill == "Plate Mail":
                return False, ("level", f"{ARMOR_ZH[skill]}要 40 级")
            return False, ("class", f"不能穿{ARMOR_ZH.get(skill, skill)}")
    if info.get("class") == "weapon" and sub not in (14,):
        skill = WEAPON_SKILL.get(sub)
        if skill is None:
            return False, ("class", "不是可用的武器")
        if skill not in member["weapon_skills"]:
            if skill in CLASS_RULES.get(cls, {}).get("weapons", ()):
                return False, ("untrained", f"未学{WEAPON_ZH[skill]}（可找训练师学）")
            return False, ("class", f"不能用{WEAPON_ZH[skill]}")
    if lvl is not None and req > lvl:
        return False, ("level", f"等级不够（需 {req} 级）")
    return True, None


def _equipped_scores(member, items):
    """-> {slot: (points, stats, entry)} of what it wears now; points None when its item_info is missing (that slot
    is not compared: anything would look better than an unknown item)."""
    out = {}
    for slot, e in member["equipped"].items():
        info = items.get(e["id"])
        pts, st = score(member["class"], info, e.get("suffix"), slot) if info else (None, {})
        out[slot] = (pts, st, e)
    return out


def options(member, info, suffix, cur):
    """Every way to wear this item -> [(target slots it takes, new points, old points, new stats, what it replaces)]."""
    cls, slot = member["class"], info.get("slot")
    main = cur.get("main_hand")
    main_is_2h = bool(main and main[2].get("_slot") == "two_hand")
    dual = "Dual Wield" in member["weapon_skills"]
    out = []
    for target in ITEM_SLOTS.get(slot, ()):
        if target == "off_hand":
            if main_is_2h:
                continue   # the main hand holds a two-hand weapon: nothing goes in the off hand
            if slot in ("one_hand", "off_hand"):
                off = cur.get("off_hand")
                if not dual or (off and off[2].get("_class") != "weapon"):
                    continue   # no dual wield, or the off hand holds a shield / an off-hand item
        if cur.get(target, (0.0,))[0] is None or (slot == "two_hand" and cur.get("off_hand", (0.0,))[0] is None):
            continue   # what it wears there is unknown
        new_pts, st = score(cls, info, suffix, target)
        taken, old_pts, old = (target,), cur.get(target, (0.0, {}, None))[0], [cur.get(target)]
        if slot == "two_hand" and cur.get("off_hand"):
            taken = ("main_hand", "off_hand")
            old_pts += cur["off_hand"][0]
            old.append(cur["off_hand"])
        out.append((taken, new_pts, round(old_pts, 1), st, [o for o in old if o]))
    return out


def _key_stats(cls, stats):
    """The stats that count for this class (and DPS), biggest first, as text."""
    w = WEIGHTS.get(cls, WEIGHTS["mage"])
    keys = [k for k in stats if k == "dps" or w["stats"].get(k)]
    keys.sort(key=lambda k: -(stats[k] * (w["stats"].get(k, 0) or 1)))
    return " ".join(f"{STAT_ZH.get(k, k)}{'+' if k != 'dps' else ''}{stats[k]:g}" for k in keys) or "无相关属性"


def _full_name(entry):
    sfx = entry.get("suffix") or {}
    return sfx.get("full_name") or entry.get("name") or f"#{entry.get('id')}"


def best_option(member, info, suffix, cur):
    opts = options(member, info, suffix, cur)
    return max(opts, key=lambda o: o[1] - o[2]) if opts else None


def analyze(members, items, min_delta=MIN_DELTA):
    """members: read_member() dicts; items: {id: item_info}. -> the report dict (see README.md)."""
    readable = [m for m in members if m["ok"]]
    cur = {}
    for m in readable:
        cur[m["name"]] = _equipped_scores(m, items)
        for slot, (pts, _, e) in cur[m["name"]].items():
            info = items.get(e["id"]) or {}
            e["_slot"], e["_class"] = info.get("slot"), info.get("class")
            if pts is None:
                m["notes"].append(f"{SLOT_ZH.get(slot, slot)}（{_full_name(e)}）资料缺失：该槽位不比较")

    # every gear item in every readable bag, judged for every member that could get it
    pieces = []
    for h in readable:
        for it in h["bags"]:
            info = items.get(it["id"])
            if not is_gear(info):
                continue
            tradeable = info.get("bind") not in NOT_TRADEABLE
            p = {"holder": h["name"], "id": it["id"], "name": _full_name(it), "where": f"{it['container']}:{it['slot']}",
                 "slot": info.get("slot"), "quality": info.get("quality"), "bind": info.get("bind"),
                 "tradeable": tradeable, "required_level": info.get("required_level") or 0,
                 "sell_price": info.get("sell_price"), "suffix": it.get("suffix"), "for": {}}
            for m in readable:
                if m["name"] != h["name"] and not tradeable:
                    continue
                ok, why = usable(m, info)
                if not ok:
                    p["for"][m["name"]] = {"usable": False, "reason_kind": why[0], "reason": why[1]}
                    continue
                o = best_option(m, info, it.get("suffix"), cur[m["name"]])
                if o is None:
                    p["for"][m["name"]] = {"usable": False, "reason_kind": "slot",
                                           "reason": "主手是双手武器/无双持，副手放不了"}
                    continue
                taken, new_pts, old_pts, st, old = o
                p["for"][m["name"]] = {
                    "usable": True, "slots": list(taken), "new": new_pts, "old": old_pts,
                    "delta": round(new_pts - old_pts, 1), "upgrade": new_pts - old_pts >= min_delta,
                    "new_stats": _key_stats(m["class"], st),
                    "old_items": [_full_name(x[2]) for x in old] or ["（空）"],
                    "old_stats": " / ".join(_key_stats(m["class"], x[1]) for x in old) or "-"}
            pieces.append(p)

    report = {"members": [], "unreadable": [], "sellable": [], "level_locked": [], "unknown_items": []}
    for m in members:
        if not m["ok"]:
            report["unreadable"].append({"name": m["name"], "error": m["error"]})
            continue
        report["members"].append(_member_section(m, pieces, cur[m["name"]], min_delta))
    for p in pieces:
        fits = [v for v in p["for"].values() if v.get("usable") and v["upgrade"]]
        if fits:
            continue
        later = [n for n, v in p["for"].items() if not v.get("usable") and v["reason_kind"] == "level"]
        entry = {"holder": p["holder"], "where": p["where"], "id": p["id"], "name": p["name"],
                 "slot": p["slot"], "sell_price": p["sell_price"], "bind": p["bind"]}
        if later:
            report["level_locked"].append(dict(entry, members=later))
            continue
        nobody = not any(v.get("usable") for v in p["for"].values())
        reasons = {n: v["reason"] for n, v in p["for"].items() if not v.get("usable")}
        report["sellable"].append(dict(entry, why="无人可用" if nobody else "对谁都不是升级", reasons=reasons))
    seen = set()
    for m in readable:
        for it in list(m["bags"]) + list(m["equipped"].values()):
            if it["id"] not in items and it["id"] not in seen:
                seen.add(it["id"])
                report["unknown_items"].append({"id": it["id"], "name": it.get("name")})
    return report


def _member_section(m, pieces, cur, min_delta):
    name = m["name"]
    own = [p for p in pieces if p["holder"] == name]
    # own swaps: the biggest gains first; a slot and a bag item are used once (two rings: one per finger)
    cands = [p for p in own if p["for"].get(name, {}).get("usable") and p["for"][name]["upgrade"]]
    cands.sort(key=lambda p: -p["for"][name]["delta"])
    taken_slots, swaps, alternates = set(), [], []
    for p in cands:
        v = p["for"][name]
        slots = v["slots"]
        if set(slots) & taken_slots:
            # a ring / trinket / one-hand weapon may still fit the other slot of its family
            alt = _other_slot(m, p, cur, taken_slots, min_delta)
            if alt:
                v = alt
                slots = v["slots"]
            else:
                alternates.append(_swap_row(p, v))
                continue
        taken_slots.update(slots)
        swaps.append(_swap_row(p, v))
    from_mates = []
    for p in pieces:
        if p["holder"] == name:
            continue
        v = p["for"].get(name)
        if v and v.get("usable") and v["upgrade"]:
            from_mates.append(dict(_swap_row(p, v), holder=p["holder"]))
    from_mates.sort(key=lambda r: -r["delta"])
    bag_items = []
    for p in own:
        bag_items.append({"where": p["where"], "id": p["id"], "name": p["name"], "slot": p["slot"],
                          "tradeable": p["tradeable"], "for": p["for"]})
    return {"name": name, "class": m["class"], "level": m["level"], "notes": m["notes"],
            "skills_from": m["skills_from"], "swaps": swaps, "alternates": alternates,
            "from_mates": from_mates, "bag_items": bag_items}


def _other_slot(m, p, cur, taken, min_delta):
    """A ring / trinket / one-hand weapon whose best slot is taken by a better swap: the other slot of its family."""
    fam = ITEM_SLOTS.get(p["slot"], ())
    rest = [s for s in fam if s not in taken]
    if not rest or p["slot"] == "two_hand":
        return None
    best = None
    for s in rest:
        if s == "off_hand" and p["slot"] in ("one_hand", "off_hand"):
            off = cur.get("off_hand")
            if "Dual Wield" not in m["weapon_skills"] or (off and off[2].get("_class") != "weapon"):
                continue
        old = cur.get(s, (0.0, {}, None))
        if old[0] is None:
            continue
        new_pts = p["for"][m["name"]]["new"]
        delta = round(new_pts - old[0], 1)
        if delta >= min_delta and (best is None or delta > best["delta"]):
            best = dict(p["for"][m["name"]], slots=[s], old=old[0], delta=delta,
                        old_items=[_full_name(old[2])] if old[2] else ["（空）"],
                        old_stats=_key_stats(m["class"], old[1]) if old[2] else "-")
    return best


def _swap_row(p, v):
    return {"slots": v["slots"], "slot_zh": "+".join(SLOT_ZH.get(s, s) for s in v["slots"]),
            "old": " + ".join(v["old_items"]), "new": p["name"], "id": p["id"], "where": p["where"],
            "delta": v["delta"], "new_score": v["new"], "old_score": v["old"],
            "new_stats": v["new_stats"], "old_stats": v["old_stats"]}


# ---------------------------------------------------------------- text

def money(c):
    if not isinstance(c, int) or c <= 0:
        return "-"
    g, s, cc = c // 10000, c // 100 % 100, c % 100
    return "".join(f"{v}{u}" for v, u in ((g, "金"), (s, "银"), (cc, "铜")) if v) or "0铜"


def format_text(report, only=None):
    """The report as text; only: one member's name (its section and the sellable items it holds)."""
    lines = []
    for sec in report["members"]:
        if only and sec["name"] != only:
            continue
        lvl = sec["level"] if sec["level"] is not None else "?"
        lines.append(f"== {sec['name']}（{CLASS_ZH.get(sec['class'], sec['class'])} {lvl}级）==")
        for n in sec["notes"]:
            lines.append(f"  注意: {n}")
        lines.append("  建议更换（自己包里）:")
        if not sec["swaps"]:
            lines.append("    无")
        for r in sec["swaps"]:
            lines.append(f"    {r['slot_zh']}: {r['old']} → {r['new']}  分差 +{r['delta']:g}"
                         f"（{r['old_score']:g}→{r['new_score']:g}）")
            lines.append(f"        新: {r['new_stats']} | 旧: {r['old_stats']}")
        for r in sec["alternates"]:
            lines.append(f"    （备选）{r['slot_zh']}: {r['new']} 也比现在好 +{r['delta']:g}，但上面那件更好")
        if sec["from_mates"]:
            lines.append("  队友包里对你更好的（可交易）:")
            for r in sec["from_mates"]:
                lines.append(f"    {r['slot_zh']}: {r['old']} → {r['new']}（在 {r['holder']} {r['where']}）"
                             f"  分差 +{r['delta']:g}  新: {r['new_stats']}")
        gives = []
        for b in sec["bag_items"]:
            mates = [f"{n} +{v['delta']:g}" for n, v in b["for"].items()
                     if n != sec["name"] and v.get("usable") and v["upgrade"]]
            if mates:
                gives.append(f"    {b['name']}（{b['where']}）→ 对 {', '.join(mates)} 是升级")
        if gives:
            lines.append("  包里对队友有用的:")
            lines.extend(gives)
        lines.append("")
    for u in report["unreadable"]:
        if only and u["name"] != only:
            continue
        lines.append(f"== {u['name']}：无法读取，已跳过 ==")
        lines.append(f"  {u['error']}")
        lines.append("")
    sell = [s for s in report["sellable"] if not only or s["holder"] == only]
    lines.append("== 可卖（无人可用 / 对谁都不是升级）==")
    if not sell:
        lines.append("  无")
    for s in sell:
        why = s["why"]
        rs = sorted(set(s["reasons"].values()))
        if rs and s["why"] == "无人可用":
            why += "：" + "；".join(rs)
        bind = "，拾取绑定" if s["bind"] in NOT_TRADEABLE else ""
        lines.append(f"  {s['holder']} {s['where']} {s['name']}（{s['slot']}{bind}）卖价 {money(s['sell_price'])}"
                     f" — {why}")
    lock = [s for s in report["level_locked"] if not only or s["holder"] == only]
    if lock:
        lines.append("== 等级不够，先留着（到级后再比）==")
        for s in lock:
            lines.append(f"  {s['holder']} {s['where']} {s['name']} — 以后 {', '.join(s['members'])} 能用")
    if report["unknown_items"]:
        lines.append(f"（{len(report['unknown_items'])} 件物品 item_info 没读到，未参与比较: "
                     + ", ".join(str(u["name"] or u["id"]) for u in report["unknown_items"][:10]) + "）")
    return "\n".join(lines).rstrip() + "\n"


def to_json(report):
    return json.dumps(report, ensure_ascii=False, indent=1, default=sorted)


# ---------------------------------------------------------------- the whole run

def run(member="all", client_factory=None, cache=None, refresh=False, names=None):
    """Read every member (all of them: cross-member suggestions need every bag), fetch item_info, analyze.
    client_factory(name) -> a client with .call(); names: the member names (default: config.json's)."""
    if names is None or client_factory is None:
        from collector import config, mcp
        conf = config.load()
        names = names or list(conf["members"])
        if client_factory is None:
            def client_factory(n, _c=conf):
                return mcp.Client(_c["members"][n]["server"], _c["mcp_config"], timeout=5.0)
    if member not in (None, "all") and member not in names:
        raise SystemExit(f"gear: no member {member!r} (members: {', '.join(names)})")
    cache = cache if cache is not None else ItemCache()
    clients, members, lock = {}, {}, threading.Lock()

    def read(n):
        try:
            cl = client_factory(n)
        except Exception as e:  # noqa: BLE001  e.g. the server is not in mcp.json
            res = {"name": n, "ok": False, "error": f"连接失败: {_err(e)}", "notes": []}
        else:
            res = read_member(n, cl)
            with lock:
                clients[n] = cl
        with lock:
            members[n] = res

    threads = [threading.Thread(target=read, args=(n,), daemon=True) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ordered = [members[n] for n in names]
    live = {n: c for n, c in clients.items() if members[n]["ok"]}
    fetch_items(ordered, live, cache, refresh=refresh)
    try:
        cache.save()
    except OSError:
        pass   # the cache is only a speed-up
    for cl in clients.values():
        close = getattr(cl, "close", None)
        if close:
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    return analyze(ordered, cache.items)
