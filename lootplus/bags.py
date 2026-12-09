"""Bag space and clearing for loot+ (docs/design-loot-plus-20261209.md 5.3, 5.4, 7.5, section 11.1 item 7, 11.4, and
the design review review-lootplus-design-20261209 items 4-7 with the Supervisor's answers msg_87c366e22745). Pure
functions: no game calls, no files except the two package tables read once at import (materials.json,
bag_sizes.json).

- free_slots / need_free / partial_stack / freed: the free slots a member has now (only stacks really destroyed count:
  a dry run's "would destroy" never does) and the slots a loot needs (5.3).
- keep_rule: the forbidden list N1-N12, checked FIRST; allow_rule: which allowed kind (A1 gray, A2 spare bag, A3
  material) a stack is after it. Both judge by item id and the item cache's fields for that id; a name is only ever
  written into logs, never matched.
- clear_plan: the stacks to destroy so a loot has the slots it needs. Every allowed stack is tiered by the item
  cache's sell price (review item 4, 11.1 item 7, gray items and bags too): its unit below cheap_copper (100) the
  cheap tier, the cheapest unit first whatever the kind (then the whole stack's price, then the id: 5.4, to be
  confirmed by the Supervisor, 12.4); at or above it the "sell" tier, destroyed only for purpose "quest" or "blue"
  (slots for a quest item or a rare-or-better item not bound on pickup) and only once the cheap tier is used up; the
  plan lists the rest as sellable. A price the cache does not have: N10, never destroyed. At most destroy_max_run
  stacks per member a run, destroy_max_day a day. Fail closed (review item 6): a member's quest log missing ->
  nothing; older than quest_fresh_s (120 s) -> nothing in live, a dry-run plan marked stale_inputs; a dry-run plan
  whose inputs are all within dryrun_fresh_s (600 s) is "counted" toward the Supervisor's 30 (7.5).
- destroy_args / recheck / check_destroy_reply: destroy_item always gets the inventory's from + slot, never an id alone
  (review item 5); right before it, recheck wants the inventory read in this tick and the five quest logs, and the
  stack at from / slot must still be the planned id and count; after it the reply must name the planned id.

Inventories come in two shapes, both accepted (inventory_of): the collector's data/party_items.json form (design 4:
{t, free, items [{id, count, quality, container, slot}], containers [{container, id, size}]}) and the inventory tool's
reply ({containers [{container, id, size, free, items [{id, count, quality, slot}]}]})."""
import json
from pathlib import Path

from lootplus.items import info_of, item_id, quality_of, sell_price

HERE = Path(__file__).resolve().parent
MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
BAG_SLOTS = ("bag1", "bag2", "bag3", "bag4")
BAG_CONTAINERS = ("backpack",) + BAG_SLOTS   # the inventory's bag contents: the only places a plan takes from

CLOTH_IDS = frozenset({2589, 2592, 4306, 4338, 14047, 14256})        # N4: Linen, Wool, Silk, Mageweave, Runecloth, Felcloth
GEM_IDS = frozenset({818, 1529, 3864, 5500, 7971})                   # N5: Tigerseye, Jade, Citrine, Iridescent / Black Pearl
HEARTHSTONE = 6948                                                   # N7
THIEVES_TOOLS = 5060                                                 # N7
LOCKBOX_IDS = frozenset({4632, 4633, 4634, 4636, 4637, 4638, 5758, 5759, 5760,   # N7: locked boxes (a rogue opens them)
                         6354, 6355, 16882, 16883, 16884, 16885})
MASTER_FREE = 2                                                      # 5.3: Owentank as master looter
PURPOSES = ("other", "quest", "blue")  # why slots are cleared (5.3): only "quest" / "blue" may take the sell tier
KIND_LABEL = {"A1": "灰", "A2": "空包", "A3": "材料"}


def _table(path, key):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return None


def load_materials(path=HERE / "materials.json"):
    """materials.json -> {id: {"name", "kind"}} (A3)."""
    out = {}
    for e in _table(path, "items") or []:
        iid = item_id((e or {}).get("id")) if isinstance(e, dict) else None
        if iid is not None:
            out[iid] = {"name": e.get("name"), "kind": e.get("kind")}
    return out


def load_bag_sizes(path=HERE / "bag_sizes.json"):
    """bag_sizes.json -> {id: slots} (A2 / N12)."""
    out = {}
    for k, v in (_table(path, "sizes") or {}).items():
        iid, n = item_id(k), (v or {}).get("slots") if isinstance(v, dict) else v
        if iid is not None and isinstance(n, int) and not isinstance(n, bool) and n > 0:
            out[iid] = n
    return out


MATERIALS = load_materials()
BAG_SIZES = load_bag_sizes()


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ---------------------------------------------------------------- inventories and quest logs

def inventory_of(inv):
    """Either inventory shape -> {"items": [stack dicts with id, count, quality, container, slot, name],
    "bags": {bag1..bag4: {"id", "size"}} or None when the equipped bags are not known, "free": n or None,
    "t": its read time or None}; None when it is neither shape."""
    if not isinstance(inv, dict):
        return None
    t = _num(inv.get("t"))
    if isinstance(inv.get("result"), dict):
        inv = inv["result"]
        t = t if t is not None else _num(inv.get("t"))
    conts = inv.get("containers")
    items, bags = [], None
    if isinstance(inv.get("items"), list):                 # data/party_items.json
        for it in inv["items"]:
            if isinstance(it, dict) and item_id(it.get("id")) is not None:
                items.append(dict(it, id=item_id(it["id"])))
        if isinstance(conts, list):
            bags = {c["container"]: {"id": item_id(c.get("id")), "size": _int(c.get("size"))}
                    for c in conts if isinstance(c, dict) and c.get("container") in BAG_SLOTS}
    elif isinstance(conts, list):                          # the inventory tool's reply
        bags = {}
        for c in conts:
            if not isinstance(c, dict):
                continue
            where = c.get("container")
            if where in BAG_SLOTS:
                bags[where] = {"id": item_id(c.get("id")), "size": _int(c.get("size"))}
            for it in c.get("items") or []:
                if isinstance(it, dict) and item_id(it.get("id")) is not None:
                    items.append(dict(it, id=item_id(it["id"]), container=where))
    else:
        return None
    free = _int(inv.get("free"))
    if free is None and isinstance(conts, list) and conts and all(isinstance(c, dict) and _int(c.get("free")) is not None
                                                                  for c in conts):
        free = sum(c["free"] for c in conts)
    return {"items": items, "bags": bags, "free": free, "t": t}


def collect_of(q):
    """One member's quest data (party_items {"t", "collect": [...]}, or the collect list itself) -> the list, or None
    when not known."""
    if isinstance(q, dict):
        q = q.get("collect")
    return [c for c in q if isinstance(c, dict)] if isinstance(q, list) else None


def quest_item_ids(quests, members=MEMBERS):
    """N8: the item id of every collect objective in the five quest logs, done or not (a full objective not handed in
    yet loses its progress when deleted: 12-08 Q92) -> a set; None when one member's log is not known (then nothing
    may be deleted)."""
    out = set()
    for n in members:
        coll = collect_of((quests or {}).get(n))
        if coll is None:
            return None
        out |= {i for i in (item_id(c.get("item")) for c in coll) if i is not None}
    return out


def input_ages(inv, quests, now, members=MEMBERS):
    """Review item 6: how old each input of a clearing is -> {"inventory": s or None, "quests": {member: s or None}}
    (None: no read time, counts as too old)."""
    def age(t):
        return round(now - t, 1) if _num(t) is not None and _num(now) is not None else None
    qs = {}
    for n in members:
        q = (quests or {}).get(n)
        qs[n] = age(q.get("t")) if isinstance(q, dict) else None
    return {"inventory": age((inv or {}).get("t")), "quests": qs}


def stale_of(ages, max_age_s):
    """The inputs older than max_age_s (or of unknown age): ["inventory", "quests:Owenfrost", ...]."""
    out = [] if ages["inventory"] is not None and ages["inventory"] <= max_age_s else ["inventory"]
    out += [f"quests:{n}" for n, a in ages["quests"].items() if a is None or a > max_age_s]
    return out


def context(inv, quest_ids, keep_ids=(), bag_sizes=None):
    """The facts keep_rule / allow_rule need besides the item: N8's ids (None: a quest log is not known), the
    configured keep_ids, the bag table, the smallest equipped bag and the empty bag slots (None: not known)."""
    bags = (inv or {}).get("bags")
    sizes = [b.get("size") for b in bags.values()] if isinstance(bags, dict) else None
    smallest = min(sizes) if sizes and all(isinstance(s, int) for s in sizes) else None
    return {"quest_ids": None if quest_ids is None else set(quest_ids),
            "keep_ids": {i for i in (item_id(k) for k in keep_ids or ()) if i is not None},
            "bag_sizes": BAG_SIZES if bag_sizes is None else bag_sizes,
            "smallest_bag": smallest,
            "empty_bag_slots": (len(BAG_SLOTS) - len(bags)) if isinstance(bags, dict) else None}


# ---------------------------------------------------------------- the forbidden and the allowed list

def _n12(iid, ctx):
    """Why a bag must be kept (N12), or None when it may go."""
    size = (ctx.get("bag_sizes") or {}).get(iid)
    if size is None:
        return "包的格数不知道"
    if ctx.get("empty_bag_slots") is None or ctx.get("smallest_bag") is None:
        return "身上的包不知道"
    if ctx["empty_bag_slots"] > 0:
        return "可以装包"
    if size > ctx["smallest_bag"]:
        return "可以换包"
    return None


def keep_rule(stack, info, ctx):
    """The first forbidden rule (N1-N12) this stack hits, or None. Checked before any allowed rule."""
    iid = item_id((stack or {}).get("id"))
    info = info if isinstance(info, dict) else None
    cls = (info or {}).get("class")
    bind = (info or {}).get("bind")
    q_bag, q_info = quality_of(stack), quality_of(info)
    if (q_bag is not None and q_bag >= 3) or (q_info is not None and q_info >= 3):
        return "N1"                                        # rare / epic, whatever it is
    if cls == "quest" or bind == "quest":
        return "N2"
    if cls == "consumable":
        return "N3"                                        # food, water, potions, scrolls, bandages
    if iid in CLOTH_IDS:
        return "N4"
    if (cls == "trade_goods" and q_info is not None and q_info >= 2) or iid in GEM_IDS:
        return "N5"                                        # gems and pearls
    if cls == "recipe":
        return "N6"
    if cls == "key" or iid in (HEARTHSTONE, THIEVES_TOOLS) or iid in LOCKBOX_IDS or \
            (cls == "misc" and bind in ("on_pickup", "on_use")):
        return "N7"
    qids = ctx.get("quest_ids")
    if qids is None or iid in qids or iid in ctx.get("keep_ids", ()):
        return "N8"                                        # someone's quest objective, done or not; keep_ids
    if stack.get("container") not in BAG_CONTAINERS or _int(stack.get("slot")) is None or stack.get("equipped"):
        return "N9"                                        # only slots the inventory lists in the bags; never worn gear
    if info is None or info.get("ok") is False:
        return "N10"
    if cls in ("weapon", "armor") and q_info != 0:
        return "N11"                                       # white / green gear: sold at a vendor, only reported
    if cls == "container" and _n12(iid, ctx) is not None:
        return "N12"
    if sell_price(info) is None:
        return "N10"                                       # no sell price: its tier cannot be told (review item 4)
    return None


def allow_rule(stack, info, ctx, materials=None):
    """The allowed kind (A1 gray, A2 spare bag no bigger than the smallest worn one, A3 material of the hand-checked
    table) this stack falls under, or None. Only meaningful after keep_rule found nothing."""
    iid = item_id((stack or {}).get("id"))
    info = info if isinstance(info, dict) else {}
    mats = MATERIALS if materials is None else materials
    if quality_of(info, quality_of(stack)) == 0:
        return "A1"
    if info.get("class") == "container":
        size = (ctx.get("bag_sizes") or {}).get(iid)
        if size is not None and ctx.get("smallest_bag") is not None and ctx.get("empty_bag_slots") == 0 \
                and size <= ctx["smallest_bag"]:
            return "A2"
        return None
    if iid in mats and info.get("class") in ("trade_goods", "misc") and quality_of(info) == 1:
        return "A3"
    return None


def tier_of(info, cheap_copper):
    """5.4 / 11.1 item 7 / review item 4: "cheap" when its unit sells below cheap_copper, "sell" at or above it, None
    without a price."""
    price = sell_price(info)
    if price is None:
        return None
    return "cheap" if price < cheap_copper else "sell"


def kept_kind(iid, items, quest_ids=(), keep_ids=()):
    """The forbidden rule an item found on a corpse falls under (5.2: what is left is worth a second looter), or None.
    A bag counts as kept (its use here is not known)."""
    ctx = context(None, quest_ids, keep_ids)
    return keep_rule({"id": iid, "container": "backpack", "slot": 0}, info_of(items, iid), ctx)


# ---------------------------------------------------------------- space

def free_slots(bags, max_age_s=300.0, gained_ids=(), had_ids=None, destroyed=0):
    """5.3: a member's free slots now = the record's bags.free (read within max_age_s) - one slot per item id loot+
    made him pick up since that he did not have (had_ids None: not known, every new id counts) + the stacks REALLY
    destroyed since (a dry run's never: freed). None when not known."""
    if not isinstance(bags, dict):
        return None
    free, age = _int(bags.get("free")), bags.get("age_s")
    if free is None or (isinstance(age, (int, float)) and not isinstance(age, bool) and age > max_age_s):
        return None
    new = {i for i in (item_id(g) for g in gained_ids or ()) if i is not None}
    if had_ids is not None:
        new -= {i for i in (item_id(h) for h in had_ids) if i is not None}
    return free - len(new) + max(0, _int(destroyed) or 0)


def freed(plan, level):
    """The slots a clearing plan frees: its stacks when it runs live, 0 in a dry run (review item 7: counting a dry
    run's stacks would send a looter into bags_full again and again)."""
    return len((plan or {}).get("destroy") or []) if level == "live" else 0


def partial_stack(inventory, ids, items):
    """He already has a stack that is not full of every one of these ids (then his own share needs no free slot)."""
    inv = inventory_of(inventory)
    ids = [i for i in (item_id(x) for x in ids or ()) if i is not None]
    if inv is None or not ids:
        return False
    for iid in ids:
        cap = _int((info_of(items, iid) or {}).get("stackable"))
        if not cap or cap < 2 or not any(s["id"] == iid and (_int(s.get("count")) or 1) < cap for s in inv["items"]):
            return False
    return True


def need_free(kind, cfg, partial=False):
    """5.3: the free slots a loot needs: "first" looter min_free, "own" share 1 (0 with a stack not full of it),
    "master" (Owentank in a dungeon) 2, "receiver" of a loot_assign 1."""
    if kind == "first":
        return cfg["min_free"]
    if kind == "own":
        return 0 if partial else 1
    if kind == "master":
        return MASTER_FREE
    if kind == "receiver":
        return 1
    raise ValueError(kind)


def worth_space(iid, items, quest_ids=()):
    """5.3: something left for bags_full that is worth clearing a slot for: a quest item, rare or better, green gear,
    cloth, a gem, a potion / food / water / scroll, a recipe (also an item not in the cache: it may be any of these).
    Gray items and materials are not."""
    i = item_id(iid)
    info = info_of(items, i)
    if info is None or i in set(quest_ids or ()):
        return True
    cls, q = info.get("class"), quality_of(info, 0)
    return (cls == "quest" or info.get("bind") == "quest" or q >= 3 or (cls in ("weapon", "armor") and q == 2)
            or i in CLOTH_IDS or i in GEM_IDS or (cls == "trade_goods" and q >= 2) or cls in ("consumable", "recipe"))


def purpose_of(ids, items, quest_ids=()):
    """Why slots are cleared for these items (5.3): "quest" (a quest item: its class, or someone's objective), "blue"
    (rare or better and NOT bound on pickup: a corpse holding a rare+ bind-on-pickup item is closed, 5.2), else
    "other"."""
    blue = False
    for iid in ids or ():
        i = item_id(iid)
        info = info_of(items, i)
        if i in set(quest_ids or ()) or (info and (info.get("class") == "quest" or info.get("bind") == "quest")):
            return "quest"
        blue = blue or bool(info and quality_of(info, 0) >= 3 and info.get("bind") != "on_pickup")
    return "blue" if blue else "other"


# ---------------------------------------------------------------- the plan

def _key(stack, info):
    """5.4: the unit price (cheapest first), then the whole stack's price, then the id, then where it is."""
    price = sell_price(info)
    count = _int(stack.get("count")) or 1
    cont = BAG_CONTAINERS.index(stack["container"]) if stack["container"] in BAG_CONTAINERS else 9
    return price, price * count, stack["id"], cont, _int(stack.get("slot")) or 0


def fresh_for_review(ages, max_age_s):
    """5.4 / 7.5 (msg_14ef9eec177f item 1): a dry-run "would destroy" line counts toward the 30 the Supervisor reads
    when every input (his inventory, the five quest logs) is at most max_age_s (dryrun_fresh_s 600) old."""
    if not ages or ages.get("inventory") is None or ages["inventory"] > max_age_s:
        return False
    qs = ages.get("quests") or {}
    return bool(qs) and all(a is not None and a <= max_age_s for a in qs.values())


def clear_plan(who, inventory, quests, items, need, cfg, purpose="other", now=None, dry_run=False, materials=None,
               bag_sizes=None, used_run=0, used_day=0, skip_ids=(), trading=False):
    """5.4: the stacks to destroy so that `need` more slots are free.
    -> {"who", "need", "purpose", "destroy": [{"id", "name", "count", "from", "slot", "rule", "tier", "sell"}],
        "short": slots still missing, "capped": None / "run" / "day", "sell": [{"id", "name", "count", "why"}],
        "notes": [text], "why": None or text, "ages": input_ages(...), "stale_inputs": [...], "counted": bool}
    quests: the five members' quest data {member: {"t", "collect"}}; now: the time the ages are taken at. Nothing is
    planned when a quest log is missing, when he is in a water hand-off (trading), or in live (dry_run False) when an
    input is older than quest_fresh_s; a dry run then still plans, with stale_inputs set (review item 6). counted: a
    dry run's plan counts toward the Supervisor's 30 (every input within dryrun_fresh_s: fresh_for_review).
    purpose (PURPOSES): "quest" / "blue" may take the sell tier after the cheap one. used_run / used_day: stacks this
    member already destroyed this run / today. skip_ids: ids not to touch (a failed destroy keeps its item out for 24
    hours)."""
    if purpose not in PURPOSES:
        raise ValueError(purpose)
    need = max(0, _int(need) or 0)
    out = {"who": who, "need": need, "purpose": purpose, "destroy": [], "short": need, "capped": None, "sell": [],
           "notes": [], "why": None, "ages": None, "stale_inputs": [], "counted": False}
    inv = inventory_of(inventory)
    if inv is None:
        out["why"] = "背包读不到"
        return out
    out["ages"] = input_ages(inv, quests, now)
    out["stale_inputs"] = stale_of(out["ages"], cfg["quest_fresh_s"])
    out["counted"] = bool(dry_run) and fresh_for_review(out["ages"], cfg["dryrun_fresh_s"])
    qids = quest_item_ids(quests)
    ctx = context(inv, qids, cfg.get("keep_ids"), bag_sizes)
    skip = {i for i in (item_id(s) for s in skip_ids or ()) if i is not None}
    cheap, dear = [], []
    for st in inv["items"]:
        info = info_of(items, st["id"])
        rule = keep_rule(st, info, ctx)
        if rule == "N11":
            out["sell"].append({"id": st["id"], "name": st.get("name"), "count": st.get("count"), "why": "白绿装备"})
        if rule == "N12":
            why = _n12(st["id"], ctx)
            if why in ("可以装包", "可以换包"):
                out["notes"].append(f"{why}：{st.get('name') or st['id']}")
        if rule is not None or st["id"] in skip:
            continue
        kind = allow_rule(st, info, ctx, materials)
        if kind is None:
            continue
        tier = tier_of(info, cfg["cheap_copper"])
        entry = {"id": st["id"], "name": st.get("name"), "count": st.get("count"), "from": st["container"],
                 "slot": st["slot"], "rule": kind, "tier": tier, "sell": sell_price(info)}
        (dear if tier == "sell" else cheap).append((_key(st, info), entry))
    cheap.sort(key=lambda t: t[0])
    dear.sort(key=lambda t: t[0])
    pool = [e for _, e in cheap] + ([e for _, e in dear] if purpose in ("quest", "blue") else [])
    if qids is None:
        out["why"] = "任务日志不全：不删"
    elif trading:
        out["why"] = "在交水：不清理"
    elif out["stale_inputs"] and not dry_run:
        out["why"] = f"输入超过 {cfg['quest_fresh_s']:.0f} 秒：不删（{'、'.join(out['stale_inputs'])}）"
    if out["why"]:
        pool = []
    room_run = cfg["destroy_max_run"] - (_int(used_run) or 0)
    room_day = cfg["destroy_max_day"] - (_int(used_day) or 0)
    room = max(0, min(room_run, room_day))
    take = min(need, room, len(pool))
    out["destroy"] = pool[:take]
    out["short"] = need - take
    if take < need and len(pool) > take:
        out["capped"] = "run" if room_run <= room_day else "day"
    taken = {(e["from"], e["slot"]) for e in out["destroy"]}
    for _, e in dear:
        if (e["from"], e["slot"]) not in taken:
            out["sell"].append({"id": e["id"], "name": e["name"], "count": e["count"], "why": "值钱"})
    if out["short"] and out["why"] is None:
        out["why"] = "达到删除上限" if out["capped"] else "能删的都删了"
    return out


def destroy_args(entry):
    """destroy_item's arguments for one plan entry: always the inventory's from + slot with the id (review item 5:
    never an id alone). Raises ValueError when the entry lacks them."""
    iid = item_id((entry or {}).get("id"))
    if iid is None or entry.get("from") not in BAG_CONTAINERS or _int(entry.get("slot")) is None:
        raise ValueError(f"destroy entry without id / from / slot: {entry!r}")
    return {"item": iid, "from": entry["from"], "slot": entry["slot"]}


def recheck(entry, inventory_now, read_t, now, quests_now, items, cfg, materials=None, bag_sizes=None):
    """7.5 / review item 5: right before destroy_item, the plan entry again on the inventory read in this tick
    (read_t within recheck_max_s of now) and the five quest logs just read: the stack at from / slot must still be
    the planned id with the planned count, no forbidden rule, the same allowed kind and tier.
    -> None (go on) or why not."""
    if _num(read_t) is None or _num(now) is None or not 0 <= now - read_t <= cfg["recheck_max_s"]:
        return "背包不是这一轮刚读的"
    inv = inventory_of(inventory_now)
    if inv is None:
        return "背包读不到"
    iid = item_id((entry or {}).get("id"))
    st = next((s for s in inv["items"] if s.get("container") == entry.get("from") and s.get("slot") == entry.get("slot")),
              None)
    if st is None:
        return f"{entry.get('from')}:{entry.get('slot')} 空了"
    if st["id"] != iid:
        return f"{entry.get('from')}:{entry.get('slot')} 是 {st['id']}，不是计划的 {iid}"
    if st.get("count") != entry.get("count"):
        return f"{entry.get('from')}:{entry.get('slot')} 有 {st.get('count')} 个，计划是 {entry.get('count')} 个"
    ctx = context(inv, quest_item_ids(quests_now), cfg.get("keep_ids"), bag_sizes)
    info = info_of(items, iid)
    rule = keep_rule(st, info, ctx)
    if rule is not None:
        return f"禁止名单 {rule}"
    kind, tier = allow_rule(st, info, ctx, materials), tier_of(info, cfg["cheap_copper"])
    if (kind, tier) != (entry.get("rule"), entry.get("tier")):
        return f"允许名单变了：{kind} / {tier}（计划 {entry.get('rule')} / {entry.get('tier')}）"
    return None


def check_destroy_reply(entry, reply):
    """After destroy_item: None when the reply names the planned id, else the error (stop clearing, error line)."""
    if not isinstance(reply, dict):
        return f"destroy_item 回复不对：{str(reply)[:120]}"
    if reply.get("ok") is False or reply.get("error"):
        return f"destroy_item 失败：{str(reply.get('error') or reply)[:120]}"
    body = reply["result"] if isinstance(reply.get("result"), dict) else reply
    got = body.get("item")
    got = item_id(got.get("id")) if isinstance(got, dict) else item_id(got)
    if got is None:
        got = item_id(body.get("item_id")) or item_id(body.get("id"))
    if got is None:
        return "destroy_item 回复里没有物品 id"
    if got != item_id((entry or {}).get("id")):
        return f"destroy_item 删的是 {got}，不是计划的 {entry.get('id')}"
    return None
