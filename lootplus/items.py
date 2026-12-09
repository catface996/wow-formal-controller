"""Item attributes by id (design 4: data/lootplus/items.json, the base fields of item_info), the pure part: import the
orca cache, look an item up, add one item_info reply. No game calls here (the runner calls item_info for an id it
has not seen).

The orca cache (C:\\Users\\Administrator\\Desktop\\orca\\item_info_cache.json, read only) is {"<alias>:<id>": item_info
reply}: the same item once per character; the viewer's own fields (usable_by_you, usable_reason: they do not check
weapon skills or armor types) are dropped, the rest is the same for all five."""
import json
from pathlib import Path

VIEWER_KEYS = ("usable_by_you", "usable_reason")
QUALITY_NAMES = {"poor": 0, "common": 1, "uncommon": 2, "rare": 3, "epic": 4, "legendary": 5, "artifact": 6}


def base_of(reply):
    """One item_info reply -> its base fields (a new dict), or None when it is not a good reply."""
    if not isinstance(reply, dict):
        return None
    if isinstance(reply.get("result"), dict):
        reply = reply["result"]
    iid = item_id(reply.get("id"))
    if iid is None or reply.get("ok") is False:
        return None
    out = {k: v for k, v in reply.items() if k not in VIEWER_KEYS}
    out["id"] = iid
    return out


def from_orca(raw):
    """The orca cache (dict) -> {id: base fields}; the first good reply per id wins."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for key in sorted(raw, key=str):
        b = base_of(raw[key])
        if b is not None and b["id"] not in out:
            out[b["id"]] = b
    return out


def load_orca(path):
    """Read the orca cache file -> {id: base fields}; {} when it is missing or unreadable."""
    try:
        return from_orca(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def item_id(v):
    """An item id given as int or digits -> int; anything else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip()) or None
    return None


def info_of(items, iid):
    """The base fields of one item id (int or digits), or None when not known."""
    i = item_id(iid)
    return (items or {}).get(i) if i is not None else None


def with_reply(items, reply):
    """-> a new {id: base fields} with one more item_info reply (a bad reply changes nothing)."""
    out = dict(items or {})
    b = base_of(reply)
    if b is not None:
        out[b["id"]] = b
    return out


def quality_of(info, fallback=None):
    """An item's quality as a number (quality_id, or the quality name), else fallback."""
    if isinstance(info, dict):
        q = info.get("quality_id")
        if isinstance(q, int) and not isinstance(q, bool):
            return q
        q = info.get("quality")
        if isinstance(q, int) and not isinstance(q, bool):
            return q
        if isinstance(q, str) and q in QUALITY_NAMES:
            return QUALITY_NAMES[q]
    return fallback


def sell_price(info):
    """Its vendor price in copper, or None when not known."""
    v = (info or {}).get("sell_price")
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
