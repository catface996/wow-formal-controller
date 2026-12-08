"""What the five have seen in the last minutes (user 2026-12-05: "每秒扫描一次，把看到的所有怪物，矿石，宝箱等等，记录到一个
缓存中，保留最近10分钟看到的，可以通过名称来检索，返回结果带坐标，以及状态"; then "直接放在内存中，不放json，不放Redis，但是，
要做一个展示界面，能查看，那时间先后倒序查看，要把物品种类聚合成下拉，可以根据下拉选择查看").

Kept in the collector's memory only: no file, no Redis. Every round's looks go in, merged by entity id (one entry per
spawned creature, object or NPC: two boars are two entries, a corpse keeps the id of the living mob), with the state
of its last sighting. An entry not seen for KEEP_S (600 s) is dropped; at most MAX_ENTRIES are kept (the longest
unseen go first). Players are left out (the party is in the record anyway).

Sources (collector/runner.py): every member's every-round look (living creatures of every reaction; since 2026-12-08
NPCs of every reaction too, the record keeps the hostile ones as mobs) and, one member a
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
threads read, under one lock.

Added 2026-12-05 for the orca supervisor's sub-agents (reviews/sightings-optimization-proposal-20261205.md; the user:
"可以保存到文件，也要在内存中，加速查询，其他的你自行判断"; every addition leaves the old answers as they were, the API is
frozen add-only):
  - compact / fields / summary views (an item was ~530 characters; compact ~110; summary one line per name);
  - entry= (template numbers: quest_log objectives give the same numbers), role=;
  - the fixed NPCs also go to the atlas (collector/atlas.py: memory + data/atlas.json); atlas="also" adds those not in
    the 10-minute cache, atlas="only" asks the atlas alone; every item says its source ("cache" / "atlas") and age_s;
  - marker_hint {member: {"marker", "seen_t"}}: the quest marker over an NPC's head as each member saw it. A hint
    only: the server gives it for one character, and a marker does not mean there is something to hand in
    (Darkmoon Faire's ticket quests). Whether a quest can be handed in is the sub-agent's call, per character, by
    interact (quests_completable) or the quest's complete state in quest_log. The old state.quest_status (the last
    viewer's) stays for the page; compact and summary leave it out.

Added 2026-12-08 (Supervisor: "今天交任务慢，一个大原因是找任务 NPC 太费时间。南海镇花了 30 多分钟，一个个去问 NPC"):
  - every member's marker reaches the atlas too, not only the nearest viewer's (a farther viewer's went to the cache
    alone); each member's NPC-only look (collector/runner.py QUEST_LOOK_ARGS, at least every third round) brings
    the markers in, and every NPC near the member of every reaction, the same way as the wide look (the hostile ones
    are longmove's early warning, Supervisor 2026-12-08 after the Tarren Mill Deathguards);
  - quest_givers(): the NPCs, cache and atlas together (one item per NPC), whose marker for at least one member is one
    of the asked statuses (default available), with that member list and each member's marker and its age: GET
    /api/quests/givers. A marker is still a hint (see above): "available" means the server's yellow ! for that member
    when it looked, age_s ago."""
import math
import threading

from . import atlas as atlas_mod

KEEP_S = 600.0
MAX_ENTRIES = 20000
# compact view: the fields an agent needs to find and go to a thing (top level or state)
COMPACT_FIELDS = ("id", "name", "entry", "category", "pos", "zone", "level", "alive", "hp_pct", "roles", "age_s",
                  "near_yd", "source", "marker_hint")
CATEGORIES = (("mob_hostile", "敌对怪"), ("mob_neutral", "中立怪"), ("corpse", "尸体"), ("quest", "任务物品"),
              ("herb", "草药"), ("ore", "矿"), ("chest", "宝箱 / 可开启"), ("object", "其他物件"), ("npc", "NPC / 友好"))
LABEL = dict(CATEGORIES)
GUID_TYPES = {0xF130: "unit", 0xF110: "gameobject", 0xF140: "pet"}
CHEST_GO_TYPE = 3
# the quest_status values the look gives a quest giver (its icon for the member that looked): yellow !, yellow ?,
# grey ?, grey !, nothing
QUEST_MARKERS = ("available", "completable", "accepted", "unavailable", "none")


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


def _yd2(a, b):
    """2-D yards between two positions; inf when one is missing."""
    return math.hypot(a[0] - b[0], a[1] - b[1]) if a and b else math.inf


def _npc_key(entry, name, map_id):
    """The atlas's identity of an NPC kind on a map: its template entry, or its name without one."""
    return (entry if entry is not None else ("name", name), map_id)


def _seen(h):
    return _num((h or {}).get("seen_t")) or 0.0


def _take_newer(into, hints):
    """Each member's marker of `hints` into `into` where it is newer (seen_t) than the one there. -> into."""
    for m, h in (hints or {}).items():
        if m not in into or _seen(h) > _seen(into[m]):
            into[m] = dict(h)
    return into


def fold_atlas(records):
    """Atlas records -> one per NPC: the records of one id on one map (an NPC that walked more than atlas.SAME_YD
    between two sightings got a record at each place) are one, with the newest record's fields (last_seen) and each
    member's newest marker; a record without an id stays as it is. The atlas itself (its file, /api/atlas) is left
    as it is."""
    out = {}
    for r in records:
        k = ("id", str(r["id"]), r.get("map")) if r.get("id") is not None else ("key", r.get("key"))
        f = out.get(k)
        if f is None:
            out[k] = dict(r, marker_hint=dict(r.get("marker_hint") or {}))
            continue
        new, old = (r, f) if (r.get("last_seen") or 0.0) > (f.get("last_seen") or 0.0) else (f, r)
        out[k] = dict(new, marker_hint=_take_newer(dict(old.get("marker_hint") or {}), new.get("marker_hint")))
    return list(out.values())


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


def compact(item, fields=None):
    """One query item cut down to `fields` (default COMPACT_FIELDS), each read from the item or its state; empty
    values left out."""
    st = item.get("state") or {}
    out = {}
    for k in fields or COMPACT_FIELDS:
        v = item[k] if k in item and k != "state" else st.get(k)
        if v not in (None, [], {}, ""):
            out[k] = v
    return out


def summarize(items, by_near, fields=None):
    """Query items (sorted newest first) -> one line per name: {"name", "entry" (when one), "count", "alive",
    "sources" {cache, atlas}, "pick" (compact without the name and entry the line has: the nearest when by_near, else
    the newest)}, nearest / newest first."""
    groups = {}
    for it in items:
        nm = (it.get("state") or {}).get("name") or "?"
        g = groups.setdefault(nm, {"name": nm, "entries": set(), "count": 0, "alive": 0, "sources": {}, "_pick": None})
        g["count"] += 1
        alive = (it.get("state") or {}).get("alive") is not False and it.get("category") != "corpse"
        g["alive"] += 1 if alive else 0
        g["sources"][it.get("source")] = g["sources"].get(it.get("source"), 0) + 1
        if it.get("entry") is not None:
            g["entries"].add(it["entry"])
        p = g["_pick"]
        if p is None or (by_near and it.get("near_yd", math.inf) < p.get("near_yd", math.inf)):
            g["_pick"] = it   # items come newest first: the first one is the newest
    out = []
    for g in groups.values():
        pick = compact(g["_pick"], fields)
        if not fields:
            pick.pop("name", None)   # the line says it already
            pick.pop("entry", None)
        line = {"name": g["name"], "count": g["count"], "alive": g["alive"], "sources": g["sources"], "pick": pick}
        if len(g["entries"]) == 1:
            line["entry"] = next(iter(g["entries"]))
        out.append((line, g["_pick"]))
    if by_near:
        out.sort(key=lambda t: (t[1].get("near_yd", math.inf), t[0]["name"]))
    else:
        out.sort(key=lambda t: (t[1].get("age_s", math.inf), t[0]["name"]))
    return [line for line, _raw in out]


class Sightings:
    def __init__(self, keep_s=KEEP_S, max_entries=MAX_ENTRIES, atlas=None):
        self.keep_s, self.max_entries = keep_s, max_entries
        self.items = {}            # id -> entry
        self.lock = threading.Lock()
        self.rounds = 0
        self.last_ts = None
        self.atlas = atlas         # collector/atlas.py Atlas, or None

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
        qs = e.get("quest_status")
        if qs not in (None, ""):  # every member's own marker, nearest or not (a hint: see the module docstring)
            cur.setdefault("marker_hint", {})[viewer] = {"marker": qs, "seen_t": ts}
        # the nearest viewer of this round describes it (most exact position)
        if same_round and cur.get("distance") is not None and d is not None and d >= cur["distance"]:
            # a farther viewer this round: its own marker still goes to the atlas (2026-12-08: the atlas kept the
            # nearest viewer's marker alone, so a member that saw a quest giver from farther had none or an old one),
            # with the nearest viewer's position and state
            if self.atlas is not None and qs not in (None, "") and cur.get("category") == "npc" and cat == "npc":
                self.atlas.note(ts, eid, cur["entry"], cur["pos"], cur["map"], cur["zone"],
                                dict(cur["state"], quest_status=qs), viewer)
            return
        cur.update(category=cat, last_seen=ts, pos=_xyz(e.get("pos")), distance=d, viewer=viewer,
                   map=where.get("map"), zone=where.get("zone"), state=state_of(e, viewer))
        if self.atlas is not None and atlas_mod.fixed_npc(cur["state"], cat):
            self.atlas.note(ts, eid, cur["entry"], cur["pos"], cur["map"], cur["zone"], cur["state"], viewer)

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
    def _match(v, cat=None, name=None, exact=None, alive=None, entries=None, role=None):
        if cat and v["category"] != cat:
            return False
        nm = str(v["state"].get("name") or "")
        if exact is not None and nm != exact:
            return False
        if name and name.lower() not in nm.lower():
            return False
        if alive is not None and bool(v["state"].get("alive", v["category"] not in ("corpse",))) != alive:
            return False
        if entries and v.get("entry") not in entries:
            return False
        if role and role not in (v["state"].get("roles") or []):
            return False
        return True

    @staticmethod
    def _atlas_item(r):
        """An atlas record in the shape of a cache entry (category npc, source atlas)."""
        state = {k: r.get(k) for k in ("name", "kind", "level", "reaction")}
        state.update(alive=True, roles=list(r.get("roles") or []))
        return {"id": r.get("id"), "key": r["key"], "entry": r.get("entry"), "category": "npc", "pos": r.get("pos"),
                "map": r.get("map"), "zone": r.get("zone"), "first_seen": r.get("first_seen"),
                "last_seen": r.get("last_seen") or r.get("first_seen") or 0.0, "rounds": r.get("rounds"),
                "state": {k: v for k, v in state.items() if v not in (None, [], "")},
                "marker_hint": r.get("marker_hint") or {}, "source": "atlas"}

    def query(self, cat=None, name=None, exact=None, alive=None, sort="last", limit=500, now=None, near=None,
              entries=None, role=None, atlas=None, view="full", fields=None):
        """Entries matching (category, a name fragment (any case), an exact name, alive, template entries, a role),
        newest first: by last_seen (sort "last") or first_seen ("first"); near = [x, y, z]: also each entry's
        distance from there. atlas: None (the 10-minute cache only, as before), "also" (plus the atlas's NPCs that are
        not in the cache now), "only" (the atlas alone). view: "full" (as before, plus source / marker_hint),
        "compact" (COMPACT_FIELDS), "summary" (one line per name: count, alive, sources, and the nearest to `near`
        or else the newest one in compact form); fields: [names] instead of COMPACT_FIELDS.
        -> {"now", "total" (matching), "count" (returned), "items"}."""
        now = self._now(now)
        key = "first_seen" if sort == "first" else "last_seen"
        with self.lock:
            hits = [] if atlas == "only" else [
                {**v, "seen_by": dict(v.get("seen_by") or {}), "state": dict(v["state"]), "source": "cache",
                 "marker_hint": {k: dict(m) for k, m in (v.get("marker_hint") or {}).items()}}
                for v in self.items.values() if self._match(v, cat, name, exact, alive, entries, role)]
            in_cache = {v["id"] for v in self.items.values()}
        if atlas in ("also", "only") and self.atlas is not None and cat in (None, "npc") and alive is not False:
            for r in self.atlas.records():
                it = self._atlas_item(r)
                if (atlas == "also" and it["id"] in in_cache) or not self._match(it, None, name, exact, None, entries,
                                                                                 role):
                    continue
                hits.append(it)
        for it in hits:
            it["age_s"] = round(now - it["last_seen"], 1)
            it["first_age_s"] = round(now - it["first_seen"], 1) if it.get("first_seen") is not None else None
            it["label"] = LABEL.get(it["category"], it["category"])
            if near and it.get("pos"):
                it["near_yd"] = round(math.dist(near[:2], it["pos"][:2]), 1)
        hits.sort(key=lambda v: (v.get(key) or 0.0, v["last_seen"], str(v.get("id"))), reverse=True)
        if view == "summary":
            groups = summarize(hits, near is not None, fields)
            out = groups[:max(0, int(limit))]
        else:
            out = hits[:max(0, int(limit))]
            if view == "compact" or fields:
                out = [compact(it, fields) for it in out]
        return {"now": now, "total": len(hits), "count": len(out), "items": out}

    def quest_givers(self, status=("available",), member=None, zone=None, map_id=None, near=None, radius_yd=None,
                     max_age_s=None, limit=500, now=None):
        """The quest givers whose quest marker (marker_hint) for at least one member is one of `status`
        (QUEST_MARKERS; default available), the 10-minute cache and the atlas together: GET /api/quests/givers.

        One item per NPC. The atlas records of one id on one map are one NPC (one that walked more than
        atlas.SAME_YD between two sightings got a record at each place): fold_atlas makes them one, the newest
        record's fields and each member's newest marker. A cache entry and an atlas record are the same NPC when they
        have the same id, or else by the atlas's own rule (atlas.note: the same template entry, or name without one,
        on the same map within atlas.SAME_YD: an NPC whose id changed, after a server restart). Such an item takes
        the cache's fields (source "cache") and, member by member, the newer of the two markers; an atlas record the
        cache has nothing for is an item of its own (source "atlas"). Whether the nearest viewer's state.quest_status
        is there does not matter: every member's own marker counts.

        member: only that member's marker counts; max_age_s: a marker seen longer ago does not count; zone: the zone
        where it was seen (the viewer's status zone; exact name, any case); map_id; near [x, y(, z)]: near_yd (2-D)
        and nearest first, radius_yd: only that close (an item without a position is then left out).
        Each item: {name, entry, id, pos, map, zone, roles, source, age_s (since anyone saw it), members (sorted: those
        whose marker is one of status), markers {member: {marker, age_s}} (every marker that counts, matching or
        not), near_yd}; newest first without near. -> {"now", "status", "total" (matching), "count" (returned),
        "items"}."""
        now = self._now(now)
        want = set(status)
        with self.lock:
            cache = [{"id": v["id"], "entry": v.get("entry"), "name": v["state"].get("name"), "pos": v.get("pos"),
                      "map": v.get("map"), "zone": v.get("zone"), "roles": list(v["state"].get("roles") or []),
                      "last_seen": v["last_seen"], "source": "cache", "npc": v["category"] == "npc",
                      "hints": {k: dict(m) for k, m in (v.get("marker_hint") or {}).items()}}
                     for v in self.items.values() if v.get("marker_hint") or v["category"] == "npc"]
        recs = fold_atlas(self.atlas.records()) if self.atlas is not None else []
        by_id = {(str(r["id"]), r.get("map")): r for r in recs if r.get("id") is not None}
        groups = {}   # (entry or name, map) -> the atlas records of such NPCs (for one whose id changed)
        for r in recs:
            groups.setdefault(_npc_key(r.get("entry"), r.get("name"), r.get("map")), []).append(r)
        taken = set()   # id() of the atlas records a cache entry took
        npcs = [c for c in cache if c["npc"]]   # the atlas keeps NPCs only (an object's entry is another table's number)
        for c in npcs:                           # first by id, at any distance ...
            best = by_id.get((str(c["id"]), c["map"]))
            if best is not None and id(best) not in taken:
                taken.add(id(best))
                c["joined"] = True
                _take_newer(c["hints"], best.get("marker_hint"))
        for c in npcs:                           # ... then the position rule for those whose id the atlas lacks
            if c.get("joined"):
                continue
            left = [r for r in groups.get(_npc_key(c["entry"], c["name"], c["map"])) or [] if id(r) not in taken]
            best = min(left, key=lambda r: _yd2(r.get("pos"), c["pos"]), default=None)
            if best is None or _yd2(best.get("pos"), c["pos"]) > atlas_mod.SAME_YD:
                continue
            taken.add(id(best))
            _take_newer(c["hints"], best.get("marker_hint"))
        givers = cache + [{"id": r.get("id"), "entry": r.get("entry"), "name": r.get("name"), "pos": r.get("pos"),
                           "map": r.get("map"), "zone": r.get("zone"), "roles": list(r.get("roles") or []),
                           "last_seen": r.get("last_seen") or r.get("first_seen") or 0.0, "source": "atlas",
                           "hints": r.get("marker_hint") or {}}
                          for r in recs if id(r) not in taken]
        zone = str(zone).lower() if zone is not None else None
        out = []
        for g in givers:
            marks = {}
            for m, h in sorted(g["hints"].items()):
                if member is not None and m != member:
                    continue
                seen = _num(h.get("seen_t"))
                age = round(now - seen, 1) if seen is not None else None
                if max_age_s is not None and (age is None or age > max_age_s):
                    continue
                marks[m] = {"marker": h.get("marker"), "age_s": age}
            members = [m for m, h in marks.items() if h["marker"] in want]
            if not members:
                continue
            if zone is not None and str(g["zone"] or "").lower() != zone:
                continue
            if map_id is not None and g["map"] != map_id:
                continue
            item = {"name": g["name"], "entry": g["entry"], "id": g["id"], "pos": g["pos"], "map": g["map"],
                    "zone": g["zone"], "roles": g["roles"], "source": g["source"],
                    "age_s": round(now - g["last_seen"], 1), "members": members, "markers": marks}
            if near is not None:
                if g["pos"]:
                    item["near_yd"] = round(math.dist(near[:2], g["pos"][:2]), 1)
                if radius_yd is not None and item.get("near_yd", math.inf) > radius_yd:
                    continue
            out.append(item)
        if near is not None:
            out.sort(key=lambda it: (it.get("near_yd", math.inf), str(it["name"])))
        else:
            out.sort(key=lambda it: (it["age_s"], str(it["name"])))
        return {"now": now, "status": sorted(want), "total": len(out), "count": len(out[:max(0, int(limit))]),
                "items": out[:max(0, int(limit))]}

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
            out = {"entries": len(self.items), "rounds": self.rounds, "last_ts": self.last_ts, "keep_s": self.keep_s}
        if self.atlas is not None:
            out["atlas"] = self.atlas.stats()
        return out
