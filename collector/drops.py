"""Who drops an item (wow commander 2026-12-13 msg_ca18b11a0fe1: check before changing zones; the operator's web_fetch
cannot read Wowhead's script pages, so the Green Hills of Stranglethorn pages' droppers were not known).

  python3 -m collector.drops --item 2725 --item "Green Hills of Stranglethorn - Page 4" [--quest 339]
                             [--zone "Stranglethorn Vale"] [--top 8] [--all] [--no-npc] [--json] [--cache-only] [--refresh]

From Wowhead Classic (public pages, no game call):
  - an item's page (/classic/item=<id>) carries its "dropped-by" list: each NPC's id, name, levels, classification
    (elite / rare / boss), zones (location area ids) and the kills seen with the drop (count / outof: the drop rate);
  - each NPC's page (/classic/npc=<id>): its spawn points (g_mapperData) -> how many and in which zone, and how many
    stand together (a spawn with PACK_MIN - 1 or more others within PACK_YD: "成群").
A name is looked up with Wowhead's search suggestions (the item whose name matches, any case). --quest N: the items
that quest asks to hand in (its page's list; collector/quests.py parse_quest). Pages are cached in
data/wowhead/drops/ (git-ignored); the fetches go one a second and stop for the run once Wowhead keeps refusing
(collector/quests.py _get: at most 5 s a wait, the user's no-sleep-over-5s rule).

Drop rates are Wowhead's (players' recorded kills, Classic Era). The rows sort by the rate's 95% lower bound (Wilson),
and the rows with fewer than FEW kills (marked 样本少) after all the others, so a rare seen killed twice with one drop
(50%) does not come before a common mob at 1% over 50,000 kills. A line before the rows says how many normal mobs drop it at a similar rate
(a zone-wide drop: any mob of the zone will do)."""
import argparse
import hashlib
import json
import math
import re
import statistics
import sys
import urllib.parse
from pathlib import Path

from . import quests, wowhead
from .mapcoord import Zones

CACHE = quests.CACHE / "drops"
SEARCH = "https://www.wowhead.com/classic/search/suggestions-template?q={}"
PACK_YD = 15.0     # spawns this close (2-D) stand together
PACK_MIN = 3       # ... a typical (median) group this big or bigger: "成群"
TOP = 8            # NPCs per item whose spawn pages are read (--all: every one)
CLASS_ZH = {0: "", 1: "精英", 2: "稀有精英", 3: "首领", 4: "稀有"}
FEW = 100          # kills seen: fewer is a small sample
ITEM_V = 1
NPC_V = 1
_DROPPED = re.compile(r"id:\s*'dropped-by'.*?data:\s*", re.S)
_TITLE = re.compile(r"<title>\s*([^<]*?)\s+-\s+Item\b")


def parse_item(page):
    """An item page -> {"name", "dropped_by": [{"id", "name", "levels", "class", "zones", "count", "outof",
    "pct"}], "_v"}."""
    out = {"name": None, "dropped_by": [], "_v": ITEM_V}
    t = _TITLE.search(page or "")
    if t:
        out["name"] = t.group(1).strip()
    m = _DROPPED.search(page or "")
    if not m:
        return out
    try:
        rows, _end = json.JSONDecoder().raw_decode(page, m.end())
    except ValueError:
        return out
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("id"), int):
            continue
        count, outof = r.get("count"), r.get("outof")
        pct = round(100.0 * count / outof, 2) if isinstance(count, (int, float)) and isinstance(outof, (int, float)) \
            and outof > 0 else None
        lo, hi = r.get("minlevel"), r.get("maxlevel")
        out["dropped_by"].append({"id": r["id"], "name": r.get("name"), "levels": [lo, hi] if lo else None,
                                  "class": r.get("classification") or 0,
                                  "zones": [z for z in r.get("location") or [] if isinstance(z, int)],
                                  "count": count, "outof": outof, "pct": pct})
    return out


def wilson(count, outof, z=1.96):
    """The 95% lower bound of count / outof (0 when not known)."""
    if not isinstance(count, (int, float)) or not isinstance(outof, (int, float)) or outof <= 0:
        return 0.0
    p = min(1.0, max(0.0, count / outof))       # a page's count can exceed its outof (stacks)
    d = 1 + z * z / outof
    c = p + z * z / (2 * outof)
    m = z * math.sqrt(p * (1 - p) / outof + z * z / (4 * outof * outof))
    return max(0.0, (c - m) / d)


def common(rows):
    """The normal mobs with a fair sample -> (how many, the median rate %), or None (fewer than 3)."""
    ok = [r["pct"] for r in rows if r["class"] == 0 and r["pct"] is not None and (r["outof"] or 0) >= FEW]
    return (len(ok), statistics.median(ok)) if len(ok) >= 3 else None


def parse_npc(page):
    """An NPC page -> wowhead.parse's {"name", "levels", "zones": {area id: [[x_pct, y_pct]]}} and "_v"."""
    p = wowhead.parse(page)
    return {"name": p["name"], "levels": p["levels"], "zones": {str(k): v for k, v in p["zones"].items()}, "_v": NPC_V}


def groups(points, yd=PACK_YD):
    """World points -> each one's group size (itself and the others within yd)."""
    return [1 + sum(1 for j, q in enumerate(points) if j != i and math.hypot(p[0] - q[0], p[1] - q[1]) <= yd)
            for i, p in enumerate(points)]


def spawns_of(npc, zones):
    """A parsed NPC page -> [{"area", "zone", "map", "spawns", "group", "pack"}] per zone, most spawns first
    (group: the median group size; pack: group >= PACK_MIN)."""
    out = []
    for area, pts in (npc.get("zones") or {}).items():
        try:
            row, world = wowhead.to_world(zones, area, pts)
        except (ValueError, KeyError):
            continue
        g = statistics.median(groups(world)) if world else 0
        out.append({"area": int(area), "zone": (row or {}).get("zone"), "map": (row or {}).get("map_id"),
                    "spawns": len(world), "group": g, "pack": g >= PACK_MIN})
    return sorted(out, key=lambda x: -x["spawns"])


class Finder:
    def __init__(self, cache=None, zones=None, fetch=None, log=None):
        self.cache = cache or quests.Cache(CACHE)
        self.zones = zones or Zones()
        self.fetch = fetch or quests._get
        self.log = log or (lambda m: None)

    def search(self, name):
        """An item name -> its id (the search suggestion whose name matches, any case), or a ValueError naming the
        close ones."""
        key = hashlib.sha1(name.strip().lower().encode("utf-8")).hexdigest()[:16]
        path = Path(self.cache.root) / f"search-{key}.json"
        try:
            got = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if self.cache.offline:
                raise ValueError(f"没有缓存，也不取新页：{name}") from None
            got = json.loads(self.fetch(SEARCH.format(urllib.parse.quote(name.strip()))))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        items = [r for r in (got or {}).get("results") or [] if r.get("type") == 3 and isinstance(r.get("id"), int)]
        exact = [r for r in items if str(r.get("name", "")).lower() == name.strip().lower()]
        if exact:
            return exact[0]["id"]
        if len(items) == 1:
            return items[0]["id"]
        close = "、".join("{}（{}）".format(r.get("name"), r["id"]) for r in items[:8])
        raise ValueError(f"找不到物品 {name!r}" + (f"；相近的：{close}" if items else ""))

    def quest_items(self, qid):
        q = self.cache.get("quest", qid, quests.parse_quest, quests.QUEST_V)
        return [r for r in q.get("requires") or [] if not r.get("provided")]

    def item(self, iid, zone=None, top=TOP, npc=True):
        """-> {"id", "name", "npcs": [... with "spawns" per zone when read], "total", "shown"}."""
        it = self.cache.get("item", iid, parse_item, ITEM_V)
        rows = list(it.get("dropped_by") or [])
        area = None
        if zone is not None:
            area = self.zones.find(zone)["area_id"]
            rows = [r for r in rows if area in r["zones"]]
        rows.sort(key=lambda r: ((r["outof"] or 0) < FEW, -wilson(r["count"], r["outof"]), r["name"] or ""))
        shown = rows if top is None else rows[:top]
        for r in shown:
            r["zone_names"] = [self._zone_name(z) for z in r["zones"]]
            if not npc:
                continue
            try:
                n = self.cache.get("npc", r["id"], parse_npc, NPC_V)
            except quests.Offline:
                r["spawns"] = None
                continue
            except Exception as e:  # noqa: BLE001  one NPC page that fails: the row stays without spawns
                self.log(f"npc {r['id']}: {type(e).__name__}: {str(e)[:100]}")
                r["spawns"] = None
                continue
            sp = spawns_of(n, self.zones)
            r["spawns"] = [s for s in sp if area is None or s["area"] == area] or sp
        return {"id": iid, "name": it.get("name"), "total": len(rows), "shown": len(shown), "npcs": shown,
                "common": common(rows)}

    def _zone_name(self, area):
        try:
            return self.zones.find(str(area))["zone"]
        except ValueError:
            return str(area)


def text(r):
    head = f"{r['name'] or '?'}（{r['id']}）：{r['total']} 种怪掉" + (f"，列出掉率最高的 {r['shown']} 种"
                                                                    if r["shown"] < r["total"] else "")
    lines = [head]
    if r.get("common"):
        n, med = r["common"]
        lines.append(f"  {n} 种普通怪都掉（样本 {FEW} 次以上，掉率中位数 {med:g}%）：是这一带的通用掉落，打哪种都行")
    for n in r["npcs"]:
        lv = n["levels"]
        lvt = (f"{lv[0]}-{lv[1]} 级" if lv[1] and lv[1] != lv[0] else f"{lv[0]} 级") if lv else "? 级"
        kind = CLASS_ZH.get(n["class"], str(n["class"]))
        rate = f"掉率 {n['pct']:g}%（{n['count']}/{n['outof']}{'，样本少' if (n['outof'] or 0) < FEW else ''}）" \
            if n["pct"] is not None else "掉率未知"
        sp = n.get("spawns")
        if sp:
            where = "；".join(f"{s['zone']} 刷新点 {s['spawns']}，" + (f"成群（常见 {s['group']:g} 只一起）" if s["pack"]
                                                                   else f"多为单只（常见 {s['group']:g} 只）")
                             for s in sp[:3])
        elif sp is None and "spawns" in n:
            where = "刷新点没取到（" + "、".join(n.get("zone_names") or []) + "）"
        else:
            where = "、".join(n.get("zone_names") or []) or "区域未知"
        lines.append(f"  {n['name']}（{n['id']}）{lvt}{(' ' + kind) if kind else ''}  {rate}  {where}")
    if not r["npcs"]:
        lines.append("  没有怪掉（或这个区里没有）")
    return "\n".join(lines)


def main(argv=None, finder=None):
    ap = argparse.ArgumentParser(prog="python3 -m collector.drops", description=__doc__.split("\n\n")[0])
    ap.add_argument("--item", action="append", default=[], help="物品 id 或名字，可以写多次")
    ap.add_argument("--quest", action="append", type=int, default=[], help="任务号：查它要交的物品")
    ap.add_argument("--zone", help="只看这个区（名字或 area id）")
    ap.add_argument("--top", type=int, default=TOP, help=f"每个物品列几种怪（默认 {TOP}）")
    ap.add_argument("--all", action="store_true", help="列出全部掉落的怪")
    ap.add_argument("--no-npc", action="store_true", help="不读怪的页面（不给刷新点和成群）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--cache-only", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    if not a.item and not a.quest:
        ap.error("--item 或 --quest 至少写一个")
    f = finder or Finder(quests.Cache(CACHE, refresh=a.refresh, offline=a.cache_only),
                         log=lambda m: print(f"drops: {m}", file=sys.stderr))
    ids, errors = [], []
    for q in a.quest:
        try:
            ids += [(r["id"], f"Q{q}") for r in f.quest_items(q)]
        except Exception as e:  # noqa: BLE001
            errors.append(f"Q{q}: {e}")
    for x in a.item:
        try:
            ids.append((int(x), None) if str(x).strip().isdigit() else (f.search(x), None))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{x}: {e}")
    out = []
    for iid, why in dict.fromkeys(ids):
        try:
            r = f.item(iid, a.zone, None if a.all else a.top, not a.no_npc)
            r["for"] = why
            out.append(r)
        except quests.Offline as e:
            errors.append(f"{iid}: {e}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{iid}: {type(e).__name__}: {str(e)[:120]}")
    if a.json:
        print(json.dumps({"items": out, "errors": errors}, ensure_ascii=False, indent=1))
    else:
        print("\n\n".join(text(r) for r in out))
        for e in errors:
            print(f"drops: {e}", file=sys.stderr)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
