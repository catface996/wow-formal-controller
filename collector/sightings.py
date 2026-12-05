"""What the five have seen in the last minutes (user 2026-12-05: "每秒扫描一次，把看到的所有怪物，矿石，宝箱等等，记录到一个
缓存中，保留最近10分钟看到的，可以通过名称来检索，返回结果带坐标，以及状态"; then "直接放在内存中，不放json，不放Redis，但是，
要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉，可以根据下拉选择查看").

Kept in the collector's memory only: no file, no Redis. Every round's looks go in, merged by entity id (one entry per
spawned creature, object or NPC: two boars are two entries, a corpse keeps the id of the living mob), with the state
of its last sighting. An entry not seen for KEEP_S (600 s) is dropped; at most MAX_ENTRIES are kept (the longest
unseen go first). Players are left out (the party is in the record anyway).

Sources (collector/runner.py): every member's every-round look (living creatures of every reaction) and, one member a
round in turn, a wide look (objects, NPCs and corpses too: herbs, ore, chests, quest objects ...). The state is as
last seen: an entry not seen for a while may have walked off, be behind a wall (looks are line-of-sight filtered),
or be dead / gathered by now; age_s says how long ago.

Category (the page's first drop-down): quest (a quest objective object, the client's sparkle) > herb > ore (gather_skill)
> chest (a chest-type object, go_type 3, or one that can be opened / looted) > object (any other object); a creature
is mob_hostile / mob_neutral while alive, corpse when dead; kind npc and friendly creatures are npc.

entry: the creature / object template number, decoded from the id (high 16 bits 0xF130 unit / 0xF110 game object,
the next 24 bits the entry: checked 2026-12-05 against Mo'grosh Ogre 1178, Raging Reef Crawler 2236, Briarthorn 1621).
The server's tool docs call the id opaque, so this can break with a server change; None when it does not decode.

Read over HTTP by the page and by agents: collector/sightings_http.py. Thread-safe: the collector writes, the HTTP
threads read, under one lock."""
import math
import threading

KEEP_S = 600.0
MAX_ENTRIES = 20000
CATEGORIES = (("mob_hostile", "敌对怪"), ("mob_neutral", "中立怪"), ("corpse", "尸体"), ("quest", "任务物品"),
              ("herb", "草药"), ("ore", "矿"), ("chest", "宝箱 / 可开启"), ("object", "其他物件"), ("npc", "NPC / 友好"))
LABEL = dict(CATEGORIES)
GUID_TYPES = {0xF130: "unit", 0xF110: "gameobject", 0xF140: "pet"}
CHEST_GO_TYPE = 3


def entry_of(eid):
    """The template number in an entity id, or None (a player's id, an id that does not decode)."""
    try:
        g = int(str(eid))
    except (TypeError, ValueError):
        return None
    if (g >> 48) not in GUID_TYPES:
        return None
    return (g >> 24) & 0xFFFFFF or None


def category(e):
    """The category of one look entity, or None when it is not kept (players, unknown kinds)."""
    kind = e.get("kind")
    if kind == "object":
        if e.get("quest_objective"):
            return "quest"
        skill = str(e.get("gather_skill") or "").lower()
        if skill == "herbalism":
            return "herb"
        if skill == "mining":
            return "ore"
        can = e.get("can") or []
        if e.get("go_type") == CHEST_GO_TYPE or "loot" in can:
            return "chest"
        return "object"
    if kind == "npc":
        return "npc"
    if kind == "creature":
        if e.get("alive") is False:
            return "corpse"
        return {"hostile": "mob_hostile", "neutral": "mob_neutral"}.get(e.get("reaction"), "npc")
    return None


def _xyz(pos):
    if isinstance(pos, dict):
        pos = [pos.get("x"), pos.get("y"), pos.get("z")]
    if not isinstance(pos, (list, tuple)) or len(pos) < 2 or pos[0] is None or pos[1] is None:
        return None
    return [round(float(v), 1) for v in pos[:3] if v is not None]


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def state_of(e, viewer):
    """The fields of one sighting that describe what it is and how it was."""
    hp = e.get("hp") if isinstance(e.get("hp"), dict) else {}
    tgt = e.get("target") if isinstance(e.get("target"), dict) else None
    if tgt and tgt.get("name") == "you":
        tgt = {"id": tgt.get("id"), "name": viewer}
    out = {"name": e.get("name"), "kind": e.get("kind"), "level": e.get("level"), "rank": e.get("rank"),
           "reaction": e.get("reaction"), "difficulty": e.get("difficulty"), "aggressive": e.get("aggressive"),
           "alive": e.get("alive"), "hp_pct": hp.get("pct"),
           "target": {"id": tgt.get("id"), "name": tgt.get("name")} if tgt else None,
           "casting": e.get("casting"), "can": list(e.get("can") or []), "gather_skill": e.get("gather_skill"),
           "quest_objective": e.get("quest_objective"), "go_type": e.get("go_type"),
           "loot_owner": e.get("loot_owner"), "looted": e.get("looted"), "skinnable": e.get("skinnable"),
           "quest_status": e.get("quest_status"), "roles": list(e.get("roles") or [])}
    return {k: v for k, v in out.items() if v not in (None, [], "")}


class Sightings:
    def __init__(self, keep_s=KEEP_S, max_entries=MAX_ENTRIES):
        self.keep_s, self.max_entries = keep_s, max_entries
        self.items = {}            # id -> entry
        self.lock = threading.Lock()
        self.rounds = 0
        self.last_ts = None

    # ---- writing (the collector, once a round) ---------------------------------------------------------------
    def add_round(self, ts, looks, where=None):
        """looks: [(viewer, look reply)], several per viewer allowed (its every-round look and its wide look);
        where: viewer -> {"map", "zone"} (from its last status). Unusable replies are skipped. -> entries updated."""
        where = where or {}
        n = 0
        with self.lock:
            for viewer, lk in looks:
                if not isinstance(lk, dict) or not isinstance(lk.get("entities"), list) or "_error" in lk:
                    continue
                me = lk.get("self") if isinstance(lk.get("self"), dict) else {}
                if me.get("level") == 0:
                    continue  # loading: look.self reads level 0 at 0, 0, 0
                w = where.get(viewer) or {}
                for e in lk["entities"]:
                    if not isinstance(e, dict) or e.get("id") is None:
                        continue
                    cat = category(e)
                    if cat is None:
                        continue
                    self._merge(ts, str(e["id"]), cat, e, viewer, w)
                    n += 1
            self.rounds += 1
            self.last_ts = ts
            self._expire(ts)
        return n

    def _merge(self, ts, eid, cat, e, viewer, where):
        d = _num(e.get("distance"))
        cur = self.items.get(eid)
        if cur is None:
            cur = self.items[eid] = {"id": eid, "entry": entry_of(eid), "first_seen": ts, "rounds": 0,
                                     "last_seen": None}
        same_round = cur["last_seen"] == ts
        if not same_round:
            cur["rounds"] += 1
            cur["seen_by"] = {}
        cur["seen_by"][viewer] = d
        # the nearest viewer of this round describes it (most exact position)
        if same_round and cur.get("distance") is not None and d is not None and d >= cur["distance"]:
            return
        cur.update(category=cat, last_seen=ts, pos=_xyz(e.get("pos")), distance=d, viewer=viewer,
                   map=where.get("map"), zone=where.get("zone"), state=state_of(e, viewer))

    def _expire(self, now):
        old = [k for k, v in self.items.items() if now - v["last_seen"] > self.keep_s]
        for k in old:
            del self.items[k]
        extra = len(self.items) - self.max_entries
        if extra > 0:
            for k, _ in sorted(self.items.items(), key=lambda kv: kv[1]["last_seen"])[:extra]:
                del self.items[k]

    # ---- reading (the HTTP threads) ---------------------------------------------------------------------------
    def _now(self, now):
        return now if now is not None else (self.last_ts or 0.0)

    @staticmethod
    def _match(v, cat=None, name=None, exact=None, alive=None):
        if cat and v["category"] != cat:
            return False
        nm = str(v["state"].get("name") or "")
        if exact is not None and nm != exact:
            return False
        if name and name.lower() not in nm.lower():
            return False
        if alive is not None and bool(v["state"].get("alive", v["category"] not in ("corpse",))) != alive:
            return False
        return True

    def query(self, cat=None, name=None, exact=None, alive=None, sort="last", limit=500, now=None, near=None):
        """Entries matching (category, a name fragment (any case), an exact name, alive), newest first: by last_seen
        (sort "last") or first_seen ("first"); near = [x, y, z]: also each entry's distance from there.
        -> {"now", "total" (matching), "count" (returned), "items"}."""
        now = self._now(now)
        key = "first_seen" if sort == "first" else "last_seen"
        with self.lock:
            hits = [v for v in self.items.values() if self._match(v, cat, name, exact, alive)]
            hits.sort(key=lambda v: (v[key], v["last_seen"], v["id"]), reverse=True)
            out = []
            for v in hits[:max(0, int(limit))]:
                item = {**v, "seen_by": dict(v.get("seen_by") or {}), "state": dict(v["state"]),
                        "age_s": round(now - v["last_seen"], 1), "first_age_s": round(now - v["first_seen"], 1),
                        "label": LABEL.get(v["category"], v["category"])}
                if near and v.get("pos"):
                    item["near_yd"] = round(math.dist(near[:2], v["pos"][:2]), 1)
                out.append(item)
        return {"now": now, "total": len(hits), "count": len(out), "items": out}

    def names(self, cat=None, now=None):
        """The names seen (for the second drop-down), one per name: [{"name", "count", "alive", "by_category":
        {category: n}, "labels": {category: label}, "last_seen", "age_s"}], newest first. A name in several categories
        (a living Mo'grosh Ogre and a corpse of one) is one entry."""
        now = self._now(now)
        agg = {}
        with self.lock:
            for v in self.items.values():
                if cat and v["category"] != cat:
                    continue
                nm = v["state"].get("name") or "?"
                a = agg.setdefault(nm, {"name": nm, "count": 0, "alive": 0, "by_category": {}, "labels": {},
                                        "last_seen": v["last_seen"]})
                a["count"] += 1
                a["alive"] += 1 if v["state"].get("alive") is not False and v["category"] != "corpse" else 0
                a["by_category"][v["category"]] = a["by_category"].get(v["category"], 0) + 1
                a["labels"][v["category"]] = LABEL.get(v["category"], v["category"])
                a["last_seen"] = max(a["last_seen"], v["last_seen"])
        out = sorted(agg.values(), key=lambda a: (a["last_seen"], a["name"]), reverse=True)
        for a in out:
            a["age_s"] = round(now - a["last_seen"], 1)
        return out

    def categories(self):
        """[{"category", "label", "count"}] in CATEGORIES order, every category listed (count 0 included)."""
        with self.lock:
            counts = {}
            for v in self.items.values():
                counts[v["category"]] = counts.get(v["category"], 0) + 1
        return [{"category": c, "label": lab, "count": counts.get(c, 0)} for c, lab in CATEGORIES]

    def stats(self):
        with self.lock:
            return {"entries": len(self.items), "rounds": self.rounds, "last_ts": self.last_ts,
                    "keep_s": self.keep_s}
