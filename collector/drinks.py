"""Drinks: the bag items that restore mana while seated (classic 1.12, cmangos), and their counts in an inventory
reply. The collector keeps these counts from each member's bag read (runner.learn_bags, every bags_s); the mage's
guard reads them to drink and to conjure (decide/trees/mage.py, Supervisor 2026-12-08 msg_d1a875f0464e "法师回蓝").

DRINKS: (item name as inventory writes it, level needed, mana restored, seconds), best first. Numbers from the 1.12
item data (classicdb.ch): Conjured Water 151 mana / 18 s ... Conjured Crystal Water 4200 / 30 s; the vendor waters
the same tiers. Every conjured one is made by a rank of Conjure Water (ranks 1-7 in order).

The record also keeps each drink's item id and its stacks (stacks(), bags.drink_stacks): the mage hands water to
Owenheal and Owenlight by trade_offer_item, which takes that id (2026-12-08, docs/design-water-handoff-20261208.md)."""

DRINKS = (
    ("Conjured Crystal Water", 55, 4200, 30), ("Morning Glory Dew", 45, 2934, 30),
    ("Conjured Sparkling Water", 45, 2934, 30), ("Moonberry Juice", 35, 1992, 30),
    ("Conjured Mineral Water", 35, 1992, 30), ("Sweet Nectar", 25, 1344, 27),
    ("Conjured Spring Water", 25, 1344, 27), ("Melon Juice", 15, 835, 24),
    ("Conjured Purified Water", 15, 835, 24), ("Ice Cold Milk", 5, 436, 21),
    ("Conjured Fresh Water", 5, 436, 21), ("Refreshing Spring Water", 1, 151, 18),
    ("Conjured Water", 1, 151, 18),
)
NAMES = frozenset(d[0] for d in DRINKS)
# Conjure Water rank -> the water it makes (1.12: two bottles a cast at ranks 1-6, ten at rank 7)
CONJURED = {1: "Conjured Water", 2: "Conjured Fresh Water", 3: "Conjured Purified Water", 4: "Conjured Spring Water",
            5: "Conjured Mineral Water", 6: "Conjured Sparkling Water", 7: "Conjured Crystal Water"}


def counts(reply):
    """An inventory reply -> {drink name: count} (every stack summed; a drink it does not carry is left out), or None
    when the reply lists no items (an error, or a reply without an items list: nothing is known)."""
    items = reply.get("items") if isinstance(reply, dict) else None
    if not isinstance(items, list):
        return None
    out = {}
    for it in items:
        if not isinstance(it, dict) or it.get("name") not in NAMES:
            continue
        n = it.get("count", 1)
        n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1
        out[it["name"]] = out.get(it["name"], 0) + n
    return out


def stacks(reply):
    """An inventory reply -> {drink name: {"id": its item id, "stacks": [count of each stack, in bag order]}}, or None
    when the reply lists no items. For the water hand-off (decide/trees/mage.py, docs/design-water-handoff-20261208.md):
    trade_offer_item takes an item by this id, and splitting a stack needs to know the stacks. The id is the item's
    "id" in the reply, the item TEMPLATE id (one id for every stack of a name: Hearthstone 6948, Wool Cloth 2592 in the
    old teamfight inventory logs of 2026-11-30, and that id handed to trade_offer_item traded the item 20+ times, lib/gear.py),
    not a bag slot; None when the reply gives none (the first id of a name is kept)."""
    items = reply.get("items") if isinstance(reply, dict) else None
    if not isinstance(items, list):
        return None
    out = {}
    for it in items:
        if not isinstance(it, dict) or it.get("name") not in NAMES:
            continue
        n = it.get("count", 1)
        n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1
        iid = it.get("id")
        e = out.setdefault(it["name"], {"id": None, "stacks": []})
        if e["id"] is None and isinstance(iid, int) and not isinstance(iid, bool) and iid > 0:
            e["id"] = iid
        e["stacks"].append(n)
    return out


def usable(level):
    """The drinks a character of this level can use, best first (level unknown: all)."""
    ok = isinstance(level, int) and not isinstance(level, bool)
    return [d for d in DRINKS if not ok or d[1] <= level]
