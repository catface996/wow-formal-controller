"""grind v1: the decisions, pure functions (wow commander 2026-12-12 msg_7b69551d12a9 / msg_5fd0df4502a0, user
confirmed). The runner (runner.py) reads the collector's record, the long move's and loot+'s state, and sends ONE
kind of call: the main's attack on the mob picked here (and stop_attack when a pull does not start). The guards fight.

  pick(record, main, cfg, center, skip, zones) -> the mob to pull or None, with why
  ready(record, main, cfg) -> None when the party may pull now, else why not
  fight_trouble(record, main, cfg) -> a list of reasons a fight is abnormal (elites, packs, 2+ mobs, someone low)
  xp_gain(before, after) -> xp gained between two status readings (a level-up included)"""
import math

HEALERS = ("Owenheal", "Owenfrost")   # the healer and the mage: their mana gates the next pull
BIG = {"elite", "rare", "rare_elite", "rareelite", "boss", "worldboss"}

DEFAULTS = {
    "radius_yd": 80.0,        # mobs this close to the centre (2-D)
    "level_above": 2,         # a mob at most this many levels above the main
    "level_below": 5,         # ... and at most this many below (less xp)
    "alone_yd": 20.0,         # no other living hostile this close to it
    "line_yd": 15.0,          # no other living hostile this close to the main's straight line to it
    "pack_max": 2,            # the most mobs one pull may bring (2: alone or a pair; 3: up to three, msg_427f1ebd123b)
    "elite_yd": 60.0,         # no pull while a living hostile elite / rare / boss is this close to the main or the
                              # mob (wow commander msg_8deacd5ac8d6: Desolace's roaming Deepstrider giants)
    "hp_min": 70,             # every member at or above this hp % before a pull
    "mana_min": 60,           # the healer and the mage at or above this mana %
    "low_hp": 30,             # a member below this in a fight: abnormal
    "pull_s": 15.0,           # a pull that has not started a fight by then: stop_attack, the next mob
    "skip_s": 300.0,          # a mob given up is not picked again for this long
    "calm_s": 4.0,            # after a fight: this long out of combat before the next pull (loot+ starts first)
    "loot_wait_s": 20.0,      # ... and until loot+ has written a new run summary (it looted this fight), at most this
    "abnormal_max": 3,        # this many abnormal fights in a row: grind stops
    "xp_every_s": 600.0,      # the xp line
    "minutes": 0.0,           # run this long, 0 = until stopped
    "targets": [],            # mob names (any case) picked first, the nearest of them; then the others ...
    "only_targets": False,    # ... unless only_targets: then only these names
    "quest_targets": False,   # also the mobs the five's quest logs still need (quest_targets(); --quest-targets)
    "quest_s": 300.0,         # ... the quest logs read this often (5 calls; fewer under a busy server)
    "bounds": None,           # [x_min, x_max, y_min, y_max] (None each: open): no mob picked outside
    "centers": [],            # [[map, x, y, z], ...]: rotate (the long move walks there) when one runs dry
    "empty_s": 60.0,          # ... no mob to pick for this long, the party ready, nobody fighting
    "near_center_yd": 30.0,   # the main this close to a centre counts as there
    "center_dz_yd": 30.0,     # ... and this far above / below its z: a warning line (center z_far)
    "water_ok": False,        # True (--water-ok): mobs below the water are pulled too (under_water)
    "elite_ok": [],           # --elite-ok: elite / rare names pulled too, one alone, <= main + ELITE_OK_ABOVE (msg_9e4a4e5dc2e3)
}
# wow commander 2026-12-13 msg_0b6b1de2af6c (23:15-23:30 STV: grind pulled Snapjaw Crocolisks in the river, the five
# dived again and again, down to 15.5 s of breath): a mob within WET_NEAR_YD (2-D) of a point someone was under water
# at (or the long move dived at) and at most WET_DZ above it lies below the surface: not pulled
WET_NEAR_YD, WET_DZ = 25.0, 1.0   # 1: the swimmers lose breath at z ~8.0 there, the bank is 10.2 (review-grind-water 9)


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def seg_dist(c, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 <= 1e-9:
        return d2(c, a)
    t = max(0.0, min(1.0, ((c[0] - a[0]) * dx + (c[1] - a[1]) * dy) / L2))
    return math.hypot(c[0] - (a[0] + t * dx), c[1] - (a[1] + t * dy))


def _pos(x):
    p = (x or {}).get("pos")
    return p if isinstance(p, (list, tuple)) and len(p) >= 2 and all(isinstance(c, (int, float)) for c in p[:2]) else None


def _pct(v):
    if isinstance(v, dict):
        v = v.get("pct")
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def hostile_alive(mobs):
    """The record's mobs that may attack: hostile and with a position (the record keeps only living ones)."""
    return [m for m in mobs or [] if isinstance(m, dict) and m.get("reaction") == "hostile" and _pos(m)
            and m.get("alive") is not False]


def alive_mobs(mobs):
    """Hostile and neutral mobs with a position: a neutral one (Mudrock Spikeshell, 2026-12-12) fights back once hit."""
    return [m for m in mobs or [] if isinstance(m, dict) and m.get("reaction") in ("hostile", "neutral") and _pos(m)
            and m.get("alive") is not False]


def fighting(record):
    """Any member in combat, or a mob attacking a member."""
    ms = (record or {}).get("members") or {}
    if any(m.get("combat") for m in ms.values() if isinstance(m, dict)):
        return True
    return any(m.get("attacking") or ((m.get("target") or {}).get("id") in {x.get("id") for x in ms.values()})
               for m in alive_mobs((record or {}).get("mobs")))


def ready(record, main, cfg):
    """None when the party may pull now, else why not (Chinese text)."""
    ms = (record or {}).get("members") or {}
    if main not in ms:
        return "没有主力的读数"
    for n, m in ms.items():
        if not m.get("ok", True):
            return f"{n} 读不到"
        if m.get("alive") is False or m.get("life") not in (None, "alive"):
            return f"{n} 不是活着（{m.get('life')}）"
    if fighting(record):
        return "在战斗"
    for n, m in ms.items():
        hp = _pct(m.get("hp"))
        if hp is None or hp < cfg["hp_min"]:
            return f"{n} 血量 {hp}% < {cfg['hp_min']}%"
    for n in HEALERS:
        p = (ms.get(n) or {}).get("power") or {}
        if p.get("type") == "mana" and (_pct(p) is None or _pct(p) < cfg["mana_min"]):
            return f"{n} 蓝 {_pct(p)}% < {cfg['mana_min']}%"
    return None


def inside_zone(p, zones):
    return next((z for z in zones or () if d2(p, (z["x"], z["y"])) <= z["r"]), None)


def line_zone(a, b, zones):
    return next((z for z in zones or () if seg_dist((z["x"], z["y"]), a, b) <= z["r"]
                 and d2(a, (z["x"], z["y"])) > z["r"]), None)


# wow commander 2026-12-13 msg_79054a65455f: after PAIR_AFTER_S with no single mob to pull (runner: empty_t), a pair
# may be pulled: the mob and one companion within PAIR_YD, no third hostile within alone_yd of either, both normal and
# at most the main's level, the companion untouched; a non-target companion is fine (it dies too)
PAIR_AFTER_S, PAIR_YD = 60.0, 10.0
ELITE_OK_ABOVE = 3   # wow commander msg_9e4a4e5dc2e3: an --elite-ok one at most the main's level + 3


def _elite_pickable(m, eok, lv):
    """An --elite-ok one grind could pull: named, a creature, a known level at most lv + ELITE_OK_ABOVE."""
    return (str(m.get("name") or "").lower() in eok and m.get("kind") in (None, "creature")
            and isinstance(m.get("level"), (int, float)) and isinstance(lv, (int, float))
            and m["level"] <= lv + ELITE_OK_ABOVE)


def elite_ok_names(cfg):
    """--elite-ok's names, lower case."""
    return {str(x).strip().lower() for x in (cfg or {}).get("elite_ok") or [] if str(x).strip()}
PACK_YD = 10.0   # a pack's companion within this of the mob itself (review-pack 2, review-pack2 4: the assist radius)


def _pair_of(m, others, lv, cfg):
    """msg_79054a65455f: m's only neighbour within alone_yd, when the two may be pulled together -> its info, else
    None (more than one neighbour, it farther than PAIR_YD, a third hostile within alone_yd of it, elite / rare, above
    the main's level, or already fighting)."""
    p = _pos(m)
    near = [o for o in others if d2(_pos(o), p) <= cfg["alone_yd"]]
    if len(near) != 1:
        return None
    o = near[0]
    q = _pos(o)
    if d2(p, q) > PAIR_YD:
        return None
    if any(d2(_pos(x), q) <= cfg["alone_yd"] for x in others if x is not o):
        return None
    for x in (m, o):
        if str(x.get("rank") or "normal").lower() in BIG or x.get("kind") not in (None, "creature"):
            return None
        if not isinstance(x.get("level"), (int, float)) or x["level"] > lv:
            return None
    if o.get("target") or o.get("attacking") or (_pct(o.get("hp_pct")) or 100) < 100:
        return None
    return {"id": o.get("id"), "name": o.get("name"), "level": o.get("level"), "pos": [round(c, 1) for c in q[:3]],
            "yd": round(d2(p, q), 1)}


def _pack_of(m, others, lv, cfg):
    """wow commander msg_427f1ebd123b (the Shadowforge Tunneler / Darkweaver camp, all in groups of 3+): with pack_max
    3 or more, m and its neighbours within alone_yd pulled together when there are 1 .. pack_max - 1 of them, each a
    normal creature at most the main's level + 1, untouched, and no other hostile within alone_yd of any of them (no
    pack_max + 1-th) -> the pair info of the nearest one with "pack": every companion, else None."""
    p = _pos(m)
    near = [o for o in others if d2(_pos(o), p) <= cfg["alone_yd"]]
    if not near or len(near) > cfg["pack_max"] - 1:
        return None
    if len(near) == 1:
        return _pair_of(m, others, lv, cfg)      # review-pack 1: two are a pair, by the pair rule (10 yd, <= main)
    # review-pack 2: each companion within PACK_YD of the mob or of another one (the server's assist radius is ~10 yd:
    # one 40 yd off would not come); a spread group is no pack
    group = [m] + near
    if any(d2(_pos(o), p) > PACK_YD for o in near):
        return None
    rest = [x for x in others if x not in near]
    if any(d2(_pos(x), _pos(g)) <= cfg["alone_yd"] for g in group for x in rest):
        return None
    for x in group:
        if str(x.get("rank") or "normal").lower() in BIG or x.get("kind") not in (None, "creature"):
            return None
        if not isinstance(x.get("level"), (int, float)) or x["level"] > lv + min(1, cfg["level_above"]):
            return None   # review-pack 5: + 1 at most, never above --level-above
    if any(o.get("target") or o.get("attacking") or (_pct(o.get("hp_pct")) or 100) < 100 for o in near):
        return None
    info = [{"id": o.get("id"), "name": o.get("name"), "level": o.get("level"),
             "pos": [round(c, 1) for c in _pos(o)[:3]], "yd": round(d2(p, _pos(o)), 1)} for o in near]
    info.sort(key=lambda x: x["yd"])
    return dict(info[0], pack=info)


def grey_level(lv):
    """wow commander msg_762a6ef1b546: the highest mob level that is grey (no xp) for a character of level lv, the
    server's own line (MaNGOS / CMaNGOS XP::GetGrayLevel, the 1.12 rule): 0 up to level 5; level - 5 - level // 10
    up to 39; level - 1 - level // 5 up to 59; level - 9 at 60. Level 36: 28 (L30 River Crocolisk: green). The look's
    "difficulty" field is not used: the server says "trivial" for L30-32 mobs to a L36 too."""
    lv = int(lv)
    if lv <= 5:
        return 0
    if lv <= 39:
        return lv - 5 - lv // 10
    if lv <= 59:
        return lv - 1 - lv // 5
    return lv - 9


def under_water(p, wet):
    """p ([x, y, z]) within WET_NEAR_YD (2-D) of an under-water point of wet and at most WET_DZ above it."""
    try:
        return p is not None and len(p) >= 3 and any(
            d2(p, q) <= WET_NEAR_YD and float(p[2]) <= float(q[2]) + WET_DZ
            for q in wet or () if q is not None and len(q) >= 3)
    except (TypeError, ValueError):                   # review-grind-water 10: a bad number is no water
        return False


def pick(record, main, cfg, center, skip=(), zones=(), pairs=False, wet=()):
    """The mob to pull -> (mob, why) or (None, why not). A hostile (or, named in targets, neutral) normal creature within radius_yd of center (2-D),
    level main-level_below .. main+level_above, untouched (no target, full hp), no other living hostile within
    alone_yd of it nor within line_yd of the main's straight line to it, not in / behind a no-go zone; a mob named in
    targets (a kill quest's, any case) before any other, then the nearest to the main; only_targets: no other. wet:
    under-water points (msg_0b6b1de2af6c): a mob below the water there is not picked (unless water_ok)."""
    names = {str(x).strip().lower() for x in cfg.get("targets") or [] if str(x).strip()} | set(cfg.get("_quest") or ())
    ms = (record or {}).get("members") or {}
    mm = ms.get(main) or {}
    mp, lv = _pos(mm), mm.get("level")
    if mp is None or not isinstance(lv, (int, float)):
        return None, "主力位置或等级读不到"
    mobs = hostile_alive((record or {}).get("mobs"))
    # msg_8deacd5ac8d6 (1): a living hostile elite / rare / boss within elite_yd of the main: no pull at all (it may
    # walk into the fight); one within elite_yd of a mob: not that mob
    eok = elite_ok_names(cfg)
    bigs = [m for m in mobs if str(m.get("rank") or "normal").lower() in BIG]
    ey = cfg.get("elite_yd", DEFAULTS["elite_yd"])
    # msg_9e4a4e5dc2e3, review-grind-elite-ok 1: an --elite-ok one grind may pull itself (a creature at most
    # main + ELITE_OK_ABOVE) is no reason to hold off near the main; it still keeps other mobs within elite_yd of it
    # (and of the way to them) from being pulled, and any other elite holds off as before
    pickable = {id(b) for b in bigs if _elite_pickable(b, eok, lv)}
    near_main = [(d2(_pos(b), mp), b) for b in bigs if id(b) not in pickable and d2(_pos(b), mp) <= ey] if ey else []
    named = [m for m in alive_mobs((record or {}).get("mobs")) if m.get("reaction") == "neutral"
             and str(m.get("name") or "").lower() in names]       # a neutral one only when it is a target
    out, why = [], {}
    for m in mobs + named:
        p, mlv = _pos(m), m.get("level")
        wanted = str(m.get("name") or "").lower() in names
        if names and cfg.get("only_targets") and not wanted:
            continue
        if m.get("id") in skip:
            why["skip"] = why.get("skip", 0) + 1
            continue
        big = str(m.get("rank") or "normal").lower() in BIG
        ok_big = big and str(m.get("name") or "").lower() in eok and m.get("kind") in (None, "creature")
        if m.get("kind") not in (None, "creature") or (big and not ok_big):
            why["big"] = why.get("big", 0) + 1
            continue
        top = lv + (ELITE_OK_ABOVE if ok_big else cfg["level_above"])
        if not isinstance(mlv, (int, float)) or not lv - cfg["level_below"] <= mlv <= top \
                or mlv <= grey_level(lv):                     # never a grey one (msg_762a6ef1b546)
            why["level"] = why.get("level", 0) + 1
            continue
        if d2(p, center) > cfg["radius_yd"]:
            why["far"] = why.get("far", 0) + 1
            continue
        b = cfg.get("bounds")
        if b and not all(lim is None or ok for lim, ok in ((b[0], p[0] >= (b[0] or 0)), (b[1], p[0] <= (b[1] or 0)),
                                                         (b[2], p[1] >= (b[2] or 0)), (b[3], p[1] <= (b[3] or 0)))):
            why["bounds"] = why.get("bounds", 0) + 1
            continue
        if m.get("target") or m.get("attacking") or (_pct(m.get("hp_pct")) or 100) < 100:
            why["busy"] = why.get("busy", 0) + 1
            continue
        others = [o for o in mobs if o is not m]
        pair = None
        if any(d2(_pos(o), p) <= cfg["alone_yd"] for o in others):
            if pairs and not ok_big:                        # an --elite-ok one only alone
                pair = (_pack_of if cfg.get("pack_max", 2) >= 3 else _pair_of)(m, others, lv, cfg)
            if pair is None:
                why["not_alone"] = why.get("not_alone", 0) + 1
                continue
            mates = pair.get("pack") or [pair]
            if wet and not cfg.get("water_ok") and any(under_water(x.get("pos"), wet) for x in mates):
                why["water"] = why.get("water", 0) + 1          # review-grind-water 1: its companion in the water
                continue
            ids = {x["id"] for x in mates}
            others = [o for o in others if o.get("id") not in ids]   # its companions are no mobs in the way
        if any(seg_dist(_pos(o), mp, p) <= cfg["line_yd"] for o in others):
            why["line"] = why.get("line", 0) + 1
            continue
        if inside_zone(p, zones) or line_zone(mp, p, zones):
            why["zone"] = why.get("zone", 0) + 1
            continue
        # review-elite 3: near the mob, or near the main's way to it (the walk there passes it)
        pack_pts = [x["pos"] for x in ((pair or {}).get("pack") or ([pair] if pair else []))]
        if ey and any(d2(_pos(b), p) <= ey or seg_dist(_pos(b), mp, p) <= ey
                      or any(d2(_pos(b), q) <= ey for q in pack_pts)        # review-pack 3: near a companion too
                      for b in bigs if b is not m):
            why["elite_near"] = why.get("elite_near", 0) + 1
            continue
        if wet and not cfg.get("water_ok") and under_water(p, wet):
            why["water"] = why.get("water", 0) + 1
            continue
        out.append(((0 if wanted else 1) + (2 if pair else 0), d2(mp, p), dict(m, pair=pair) if pair else m))
    disp = {str(x).strip().lower(): str(x).strip() for x in cfg.get("targets") or [] if str(x).strip()}
    if near_main:
        d, b = min(near_main, key=lambda t: t[0])    # review-elite 1: by distance only (two at one distance)
        # the distance after "；视野里的怪" (the runner logs a new line only when the part before it changes); the
        # missing targets after it too (review-elite 5)
        rest = empty_why(why, names, mobs + named, center, cfg, disp).lstrip("：")
        return None, (f"没有合适的怪：精英 {b.get('name')}（{b.get('level')} 级 {b.get('rank')}）在主力 {ey:g} 码内，"
                      f"不拉怪，等它走开；视野里的怪：精英在 {d:.0f} 码外" + (f"；{rest}" if rest else ""))
    if not out:
        return None, "没有合适的怪" + empty_why(why, names, mobs + named, center, cfg, disp)
    w, d, m = min(out, key=lambda x: (x[0], x[1]))
    pr = m.get("pair")
    tail = f"，和 {pr['name']}（{pr['level']} 级，{pr['yd']:g} 码）一起拉" if pr else ""
    return m, f"{m.get('name')}（{m.get('level')} 级，离主力 {d:.0f} 码{'，任务目标' if names and not w % 2 else ''}{tail}）"


WHY_ZH = (("far", "在半径外"), ("level", "等级不合适"), ("big", "精英 / 稀有 / 首领 / 非生物"), ("busy", "已被别人打"),
          ("not_alone", "旁边还有怪"), ("line", "路上有怪"), ("zone", "在禁行区"), ("bounds", "在范围外"),
          ("skip", "刚放弃过"), ("water", "在水下"), ("elite_near", "60 码内有精英"))


def empty_why(why, names, mobs, center, cfg, disp=None):
    """No mob to pull -> why, in words (wow commander msg_acadce7ef10c: grind ran on finding no target and said
    nothing useful): the target names that are not within radius_yd of the centre ("半径 80 码内没有 X（视野里
    最近的在中心 N 码外）" / "视野里没有 X"), then how many mobs in view each rule left out."""
    parts = []
    r = cfg["radius_yd"]
    for n in sorted(names):
        seen = [d2(_pos(m), center) for m in mobs if str(m.get("name") or "").lower() == n and _pos(m)]
        inside = [d for d in seen if d <= r]
        nm = (disp or {}).get(n, n)
        if not inside:
            parts.append(f"半径 {r:g} 码内没有 {nm}（视野里最近的在中心 {min(seen):.0f} 码外）" if seen
                         else f"半径 {r:g} 码内没有 {nm}（视野里也没有）")
    counts = "、".join(f"{zh} {why[k]} 只" for k, zh in WHY_ZH if why.get(k))
    if counts:
        parts.append(f"视野里的怪：{counts}")
    elif not mobs:
        parts.append("视野里没有敌对的怪")
    return "：" + "；".join(parts) if parts else ""


def fight_trouble(record, main, cfg, expect=1):
    """What makes this fight abnormal now: an elite / rare / boss or NPC on the party, more mobs on the party than the
    pull brought (expect: 1, a pair 2, a pack its size; msg_427f1ebd123b), a member below low_hp, a member dead.
    -> [text]"""
    ms = (record or {}).get("members") or {}
    ids = {str(m.get("id")): n for n, m in ms.items() if isinstance(m, dict)}
    on = [m for m in alive_mobs((record or {}).get("mobs"))
          if m.get("attacking") in ms or str((m.get("target") or {}).get("id")) in ids]
    out = []
    if len(on) > max(1, expect):
        out.append(f"{len(on)} 只怪在打队伍")
    eok = elite_ok_names(cfg)
    lv = (ms.get(main) or {}).get("level")
    for m in on:
        # msg_9e4a4e5dc2e3, review-grind-elite-ok 2: an --elite-ok one is no abnormal fight only when grind could
        # have pulled it (its level) and it is the only mob on the party
        ok_big = _elite_pickable(m, eok, lv) and len(on) == 1
        if m.get("kind") == "npc" or (str(m.get("rank") or "").lower() in BIG and not ok_big):
            out.append(f"{m.get('name')}（{m.get('rank') or m.get('kind')}）在打队伍")
    for n, m in ms.items():
        hp = _pct(m.get("hp"))
        if m.get("alive") is False or m.get("life") not in (None, "alive"):
            out.append(f"{n} 死了")
        elif hp is not None and hp < cfg["low_hp"]:
            out.append(f"{n} 血量 {hp}%")
    return out


def xp_gain(before, after):
    """Two status xp readings {level, cur, max} -> xp gained (a level-up: the rest of the old level plus the new
    cur); None when either is not known."""
    try:
        if after["level"] == before["level"]:
            return max(0, after["cur"] - before["cur"])
        if after["level"] == before["level"] + 1:
            return (before["max"] - before["cur"]) + after["cur"]
    except (KeyError, TypeError):
        return None
    return None


def xp_of(status):
    """A status answer -> {level, cur, max} or None ("xp": {"cur", "next"} and "level_num")."""
    if not isinstance(status, dict):
        return None
    x, lv = status.get("xp"), status.get("level_num")
    if not isinstance(x, dict) or not isinstance(lv, int):
        return None
    cur, mx = x.get("cur"), x.get("next", x.get("max"))   # the server: {"cur", "next"} (xp to the next level)
    if not isinstance(cur, int) or not isinstance(mx, int):
        return None
    return {"level": lv, "cur": cur, "max": mx}


def zone_filter(targets, mob_zones, here):
    """wow commander 2026-12-13 msg_1b34a830e981: a quest target is kept only when it is known to live in the zone the
    main is in (mob_zones: {name (lower case): [zones it was seen in]}), or when nothing is known of it (never seen
    anywhere, or the zone here not known). -> (kept {name: why}, dropped {name: [its zones]}). 19:12 STV: Badlands'
    buzzard and lesser rock elemental were still targets and filled every "没有合适的怪" line."""
    kept, dropped = {}, {}
    for name, why in (targets or {}).items():
        zs = sorted((mob_zones or {}).get(name) or [])
        if here and zs and here not in zs:
            dropped[name] = zs
        else:
            kept[name] = why
    return kept, dropped


def quest_targets(logs, drops=None, entry_names=None):
    """What the five's quest logs still need -> {mob name (lower case): why}: a kill objective's name (have < need,
    its quest not complete), and for a collect objective's item the mobs the learnt drop table (loot+'s
    data/lootplus/drops.json: {entry: {item id: ...}}) has seen drop it, named by entry_names ({entry: name}, from
    loot+'s corpse lines). logs: {member: quest_log reply}."""
    out = {}
    need_items = {}
    for n, r in (logs or {}).items():
        qs = r.get("quests") if isinstance(r, dict) else r
        for q in qs or []:
            if not isinstance(q, dict) or q.get("status") == "complete":
                continue
            for o in q.get("objectives_progress") or []:
                if not isinstance(o, dict) or o.get("done"):
                    continue
                have, need = o.get("have"), o.get("need")
                if isinstance(have, int) and isinstance(need, int) and have >= need:
                    continue
                if o.get("type") == "kill" and isinstance(o.get("name"), str):
                    out.setdefault(o["name"].strip().lower(),
                                   f"{n}：{q.get('title')} 杀 {o['name']} {have}/{need}")
                elif o.get("type") == "collect" and o.get("item") is not None:
                    need_items.setdefault(str(o["item"]), f"{n}：{q.get('title')} {o.get('name')} {have}/{need}")
    for entry, items in (drops or {}).items():
        if not isinstance(items, dict):
            continue
        hit = next((need_items[i] for i in items if i in need_items), None)
        name = (entry_names or {}).get(str(entry))
        if hit and isinstance(name, str):
            out.setdefault(name.strip().lower(), f"掉 {hit}")
    return out

