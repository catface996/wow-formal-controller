"""Shared fixtures for the lootplus tests (not a test module)."""
from pathlib import Path

from lootplus import config, gear, items as items_mod

FIX = Path(__file__).resolve().parent / "fixtures"
ITEMS = items_mod.load_orca(FIX / "item_info_cache.json")
PROFILES = gear.load_profiles(FIX / "stat_profiles.json")
ORCA_CACHE = Path(r"C:\Users\Administrator\Desktop\orca\item_info_cache.json")
NAMES = ("Owentank", "Owenlight", "Owenheal", "Owenfrost", "Owenblade")
FOUR_BAGS = (("bag1", 5573, 8), ("bag2", 856, 8), ("bag3", 5573, 8), ("bag4", 804, 10))
T0 = 100000.0          # when the fixture inventories and quest logs were read


def cfg(**kw):
    c = config.parse({})[0]
    c.update(kw)
    return c


def stack(iid, slot=0, container="backpack", count=1, quality=None, name=None):
    info = ITEMS.get(iid) or {}
    q = items_mod.quality_of(info) if quality is None else quality
    return {"id": iid, "count": count, "quality": q, "container": container, "slot": slot,
            "name": name or info.get("name")}


def inventory(*stacks, bags=FOUR_BAGS, free=0, t=T0):
    inv = {"t": t, "free": free, "items": list(stacks)}
    if bags is not None:
        inv["containers"] = [{"container": c, "id": i, "size": s} for c, i, s in bags]
    return inv


def objective(quest, item, have, need, done=False, name="x", title="t"):
    return {"quest": quest, "title": title, "item": item, "name": name, "have": have, "need": need, "done": done,
            "status": "complete" if done else "incomplete"}


def quests(t=T0, ages=None, **by_member):
    """The five members' quest data read at t (each empty unless given; a value None leaves that member out; ages:
    {member: seconds before t})."""
    out = {n: {"t": t - (ages or {}).get(n, 0), "collect": []} for n in NAMES}
    for n, coll in by_member.items():
        if coll is None:
            out.pop(n)
        else:
            out[n]["collect"] = list(coll)
    return out


def permissive():
    """A materials table holding every fixture id: the forbidden list alone must keep things out."""
    return {i: {"name": v.get("name"), "sell": 1} for i, v in ITEMS.items()}
