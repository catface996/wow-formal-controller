"""Bag space for loot+ (docs/design-loot-plus-20261209.md 5.3) and the kinds of item worth a second looter (5.2).
Pure functions: no game calls, no files.

loot+ never destroys an item (the user's decision, Supervisor msg_6391c15f140f; ontology rule
wow:team:owen-five:rule:loot-never-destroy:v1): the clearing of 5.4 (its plan, its tiers, its caps, the reads before
it and the re-check) is gone, in every mode. A member without room is skipped and his loot goes to one with room
(runner.py); when nobody has room, loot+ says the party needs a vendor ("需要卖店").

- free_slots / need_free / partial_stack: the free slots a member has now and the slots a loot needs (5.3).
- kept_kind: the kind of item worth looting by someone else when the first looter left it (5.2's leftover rule,
  5.3's bags_full): the old forbidden list's labels N1-N8, N10-N12, by item id and the item cache's fields for that
  id (a name is only ever written into logs, never matched); None for gray items and plain materials.
- inventory_of / quest_item_ids: an inventory in either shape (partial_stack), the item ids of the five quest logs'
  collect objectives (the collector's data/party_items.json: N8).

Inventories come in two shapes, both accepted (inventory_of): the collector's data/party_items.json form (design 4:
{t, free, items [{id, count, quality, container, slot}], containers [{container, id, size}]}) and the inventory tool's
reply ({containers [{container, id, size, free, items [{id, count, quality, slot}]}]})."""
from lootplus.items import info_of, item_id, quality_of, sell_price

MEMBERS = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
BAG_SLOTS = ("bag1", "bag2", "bag3", "bag4")

CLOTH_IDS = frozenset({2589, 2592, 4306, 4338, 14047, 14256})        # N4: Linen, Wool, Silk, Mageweave, Runecloth, Felcloth
GEM_IDS = frozenset({818, 1529, 3864, 5500, 7971})                   # N5: Tigerseye, Jade, Citrine, Iridescent / Black Pearl
HEARTHSTONE = 6948                                                   # N7
THIEVES_TOOLS = 5060                                                 # N7
LOCKBOX_IDS = frozenset({4632, 4633, 4634, 4636, 4637, 4638, 5758, 5759, 5760,   # N7: locked boxes (a rogue opens them)
                         6354, 6355, 16882, 16883, 16884, 16885})
MASTER_FREE = 2                                                      # 5.3: Owentank as master looter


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
    """N8: the item id of every collect objective in the five quest logs, done or not -> a set; None when one
    member's log is not known."""
    out = set()
    for n in members:
        coll = collect_of((quests or {}).get(n))
        if coll is None:
            return None
        out |= {i for i in (item_id(c.get("item")) for c in coll) if i is not None}
    return out


# ---------------------------------------------------------------- the kinds worth a second looter

def kept_kind(iid, items, quest_ids=()):
    """The kind an item found on a corpse falls under when it is worth looting by someone else (5.2: what the first
    looter left; 5.3: what did not fit his bags) -> the old forbidden list's label, or None (gray, a plain material).
    N1 rare or better, N2 quest item, N3 consumable, N4 cloth, N5 gem / trade goods of quality 2+, N6 recipe, N7 key /
    hearthstone / lockbox / bound misc, N8 someone's quest objective (quest_ids None: not known, kept), N10 not in
    the cache or without a sell price, N11 white / green gear, N12 a bag."""
    i = item_id(iid)
    info = info_of(items, i)
    info = info if isinstance(info, dict) else None
    cls = (info or {}).get("class")
    bind = (info or {}).get("bind")
    q = quality_of(info)
    if q is not None and q >= 3:
        return "N1"
    if cls == "quest" or bind == "quest":
        return "N2"
    if cls == "consumable":
        return "N3"
    if i in CLOTH_IDS:
        return "N4"
    if (cls == "trade_goods" and q is not None and q >= 2) or i in GEM_IDS:
        return "N5"
    if cls == "recipe":
        return "N6"
    if cls == "key" or i in (HEARTHSTONE, THIEVES_TOOLS) or i in LOCKBOX_IDS or \
            (cls == "misc" and bind in ("on_pickup", "on_use")):
        return "N7"
    if quest_ids is None or i in set(quest_ids):
        return "N8"
    if info is None or info.get("ok") is False:
        return "N10"
    if cls in ("weapon", "armor") and q != 0:
        return "N11"
    if cls == "container":
        return "N12"
    if sell_price(info) is None:
        return "N10"
    return None


# ---------------------------------------------------------------- space

def free_slots(bags, max_age_s=300.0, gained_ids=(), had_ids=None):
    """5.3: a member's free slots now = the record's bags.free (read within max_age_s) - one slot per item id loot+
    made him pick up since that he did not have (had_ids None: not known, every new id counts). None when not
    known."""
    if not isinstance(bags, dict):
        return None
    free, age = _int(bags.get("free")), bags.get("age_s")
    if free is None or (isinstance(age, (int, float)) and not isinstance(age, bool) and age > max_age_s):
        return None
    new = {i for i in (item_id(g) for g in gained_ids or ()) if i is not None}
    if had_ids is not None:
        new -= {i for i in (item_id(h) for h in had_ids) if i is not None}
    return free - len(new)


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
