"""High-level mobs a long move must not walk into (Supervisor 2026-12-08, deciding for the user: "终点或路线经过的怪比
队伍主力高 5 级以上，就拒绝或绕开", e.g. the level 56 Sky Shadow in Deadwind Pass, Mor'Ladim's graveyard in Duskwood).
How many levels count depends on the kind (Supervisor 2026-12-08 16:12, after Highland Thrasher, a level 34 normal
beast, stopped a move of a level 29 main in Arathi Highlands where 30-35 normal mobs are no trouble for the five:
"精英、稀有、敌对 NPC 比主力高 3 级以上就拒绝或停下（Mor'Ladim、Samantha、Brumn 这类）；普通怪要高 7 级以上才拦"):
Levels(normal, big), big = an elite / rare / boss rank (BIG_RANKS) or a hostile NPC. Since 2026-12-08 10:15 (the Tarren
Mill Deathguards, level 55 hostile NPCs patrolling the road, killed Owentank and Owenheal; Supervisor: "敌对阵营城镇（Tarren
Mill 这类）的守卫一律算危险，用更大的范围（例如 80 码）"; then, after the review: "危险 NPC 只算守卫类，也就是敌对、而且除了
gossip 没有任何服务角色的。另外，其他敌对 NPC 照旧按比主力高 3 级算。80 码只在主力还在 80 码外时用"): a guard (is_guard: a
hostile NPC whose roles are gossip alone or none, the Tarren Mill Deathguard [gossip], the Southshore Guard []) counts
whatever its level with guards_all; every other hostile NPC keeps the 3-level line; hits / live_hits judge a guard with
npc_radius (80 yd) while the main is still farther than npc_radius from it, with the usual radius once it is within
(so a main inside a town gets out as before: review 2026-12-08 npc 2 / 3).

Memory: hostile mobs seen at least `levels` above the main at the time (the five's every-round look, from the
collector's record, and the sightings cache and the saved fixed NPCs every 15 s, every 3 s while a move runs: a
hostile NPC such as Samantha Swifthoof, level 40 by the road in Stranglethorn Vale, came in the every-round look only
since 2026-12-08, when the hostile NPCs became the record's mobs with kind npc and roles; the cache still brings the
ones no every-round look shows), kept in data/longmove/danger.json across moves and restarts. Per map and name it keeps up to
points_max places at least merge_yd apart, so a patrol leaves a trail of them; the oldest place goes first. A check
compares with the main's level now: a mob the party has outgrown no longer counts. Distances are 2-D (x, y): a patrol
on a slope still counts.

How long a place counts (W-D, Supervisor msg_33f9aaf2a8cc; 2026-12-09 STV: Samantha Swifthoof's places seen 34 hours
before shut the road to Nesingwary for 30 minutes, nobody's look had shown her for hours): hits takes since / before,
the walker only refuses or stops for places seen within danger_fresh_s (120 s); the older ones go into the brief
(describe_old: "35 小时前在这附近见过 ...，现在不挡路"), latest=True there names the mob's latest such place. And a place
a fresh look finds empty is dropped (forget_unseen: a member within danger_seen_yd of it whose look this round was
read and not cut at 40 units, no mob of that name in the record's mobs); what is dropped is kept as a "gone" place,
so an atlas or cache sighting no newer than that look does not bring it back (learn); a newer one does.
The W-D fix round (review-danger-fresh-20261209; Supervisor msg_fdda1f22866f, msg_6a79c9cf5c7f): a guard (the
guard flag) and an elite / rare / boss mob of the seed (the seed flag: seed_longmove_danger.py sets it, a file without
it gets it from SEED_NAMES; BIG_RANKS) count however long ago they were seen (always: posts that stand, Mor'Ladim's
graveyard); a normal-rank one of the seed (Plains Creeper, Highland Strider, Sky Shadow: everywhere in Arathi, they
would shut every road) has the 120 s like any other (Supervisor msg_2aa2bbba7b6f); dropping still applies to them. forget_unseen keeps an NPC's place seen since keep_npc_since (the walker's 30 s of NPC places counted
as in view while walking: review 1), and says when a place was dropped there before (again_s: the walker logs it once
in a while only, review 4).

Only a route that gets nearer to a mob than the main stands now counts (APPROACH_YD), judged per mob: a main already
within range of one of its places (inside Mor'Ladim's patrol, as after the wipe) is held back only by an end nearer to
the mob than it stands, so every way out works (review 2026-12-08 1: judged per place, all 16 ways out were refused).

Friendly capitals (Capitals; Supervisor 2026-12-08, msg_1c5743da3e30: Sewer Beast, a level 50 rare crocolisk that
swims in Stormwind's canals and never comes ashore, refused every move to node:Stormwind, the flight point 57 yd from
it: "游泳类、只在水里的怪 ... 只在路线本身经过水的时候才算危险；或者在友方主城（Stormwind、Ironforge、Darnassus）范围内，
稀有怪的半径缩小。你看哪种好就用哪种"): neither the look, the record nor the sightings cache says a mob swims, and a route
does not say where it crosses water, so the second way: a rare / elite / boss creature's place seen in a friendly
capital (the zone of its nearest viewer, as the sightings cache keeps it, stored with the place) is judged with
Capitals.yd (15) when that is smaller than the usual radius, inside-its-range included; hostile NPCs and guards keep
their rules. The place alone decides, not where the main or the route point is: a move to Stormwind starts outside it.

Packs (wow commander 2026-12-12, user confirmed, msg_c68c1cb72e3b plan 3; 09:47 the five walked into a camp of level
38-39 Thundering Exiles in Arathi with a level 35 main and all died): a normal-rank hostile creature (no NPC, no
elite / rare / boss: those have their own line) at least pack_levels above the main counts when at least pack_n such
mobs (itself included) stand within pack_yd of it in one view; one alone does not. Its memory entry gets the pack flag
and then counts at pack_levels like the view did (its places keep the 120 s like every other normal mob).

Crowds (wow commander 2026-12-12 msg_d65f7a852fe8, after the 17:42 wipe at a Mirefin murloc nest: ~10 normal murlocs
at 35-38 for a level 35 main, none 3 above it, so no pack): the same, with crowd_n mobs (itself included) within
crowd_yd at crowd_levels or more above the main (may be below 0: -2 = two levels below it); crowd_n 0: off. Its
entry gets the crowd flag (and the pack flag, for the text) and counts at crowd_levels.

path_plan cannot avoid an area, so "绕开" is left to the executor: the walker refuses or stops and names the mob."""
import math

KEEP_NAMES = 500   # entries kept at most (the ones seen longest ago go first)
APPROACH_YD = 5.0  # the route must come this much nearer to a mob than the main is now to count
LOCAL_YD = 120.0   # "inside its range": only a mob's places this close to the main (follow-up review 1: Samantha's
#                    5 places span 464 yd; one 40 yd away made a route pass the other four unchecked)
# the mobs scripts/seed_longmove_danger.py learnt from module 2's logs of 2026-12-08 (longmove/README.md, 初始数据):
# a file written before the seed flag existed gets it for these names (Supervisor msg_6a79c9cf5c7f: "旧文件读进来时按
# 种子名录补上"); a later seed run sets the flag itself
SEED_NAMES = frozenset(n.lower() for n in ("Mor'Ladim", "Sky Shadow", "Plains Creeper", "Highland Strider",
                                           "Ursol'lok"))


def seeded(name):
    """A mob of the seed list (SEED_NAMES, any case)."""
    return str(name or "").strip().lower() in SEED_NAMES


def d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def d3(a, b):
    return math.dist(a[:3], b[:3])


def seg_d2(p, a, b):
    """2-D distance from p to the segment a-b."""
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    if ll <= 1e-9:
        return d2(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / ll))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def line_d2(p, pts):
    """2-D distance from p to the polyline pts (one point: to that point). None without points."""
    pts = [q for q in pts or [] if q is not None]
    if not pts:
        return None
    if len(pts) == 1:
        return d2(p, pts[0])
    return min(seg_d2(p, pts[k], pts[k + 1]) for k in range(len(pts) - 1))


def cut_short(path, short_yd):
    """The polyline up to the point short_yd (straight line) before its last point: where a move with
    stop_short_yd ends (follow-up review 5)."""
    if not path or short_yd <= 0:
        return path
    end = path[-1]
    out = []
    for k, q in enumerate(path):
        if d2(q, end) > short_yd:
            out.append(q)
            continue
        if out:                       # the boundary on the segment from the last kept point
            a = out[-1]
            lo, hi = 0.0, 1.0
            for _ in range(30):
                mid = (lo + hi) / 2
                p = [a[i] + (q[i] - a[i]) * mid for i in range(len(a))]
                if d2(p, end) > short_yd:
                    lo = mid
                else:
                    hi = mid
            out.append([a[i] + (q[i] - a[i]) * lo for i in range(len(a))])
        break
    return out or path[:1]


BIG_RANKS = frozenset({"elite", "rare", "rare_elite", "rareelite", "boss", "worldboss"})


def big_rank(rank):
    """An elite / rare / boss rank (BIG_RANKS, any case)."""
    return str(rank or "").lower() in BIG_RANKS

GUARD_ROLES = frozenset({"gossip"})   # a hostile NPC with no other role: a guard (quest givers, vendors, trainers have one)


def roles_guard(m):
    """True / False when m (a view mob or sighting) says its roles as an NPC: a guard has gossip alone or no role;
    None when it does not say (no kind npc, or no roles list)."""
    r = m.get("roles") if isinstance(m, dict) else None
    if not isinstance(m, dict) or m.get("kind") != "npc" or not isinstance(r, list):
        return None
    return {str(x) for x in r} <= GUARD_ROLES


def is_guard(m):
    """A hostile NPC that is a guard (Supervisor 2026-12-08: "敌对、而且除了 gossip 没有任何服务角色的"): its own roles
    when it has them, else a guard flag it carries (a memory place, a view mob the memory knows as one)."""
    g = roles_guard(m)
    return g if g is not None else bool(isinstance(m, dict) and m.get("guard") is True)


class Levels:
    """How many levels above the main a hostile mob must be to count, by kind: `big` for an elite / rare / boss rank
    or a hostile NPC, `normal` for the rest; 0 turns that kind off (Supervisor 2026-12-08: 3 and 7). guards_all: a
    hostile NPC guard (is_guard) counts whatever its level. All three off: the whole check is off."""

    def __init__(self, normal, big, guards_all=False, pack_levels=0, pack_n=3, pack_yd=30.0, crowd_n=0,
                 crowd_levels=-2, crowd_yd=30.0):
        self.normal, self.big, self.guards_all = normal, big, bool(guards_all)
        self.pack_levels, self.pack_n, self.pack_yd = pack_levels, int(pack_n), float(pack_yd)   # 0: no packs
        self.crowd_n, self.crowd_levels, self.crowd_yd = int(crowd_n), crowd_levels, float(crowd_yd)  # 0: no crowds

    def of(self, rank=None, npc=False):
        return self.big if npc or str(rank or "").lower() in BIG_RANKS else self.normal

    def __bool__(self):
        return bool(self.normal or self.big or self.guards_all or self.pack_levels or self.crowd_n)

    def to_json(self):
        return {"normal": self.normal, "elite_rare_npc": self.big, "every_hostile_guard": self.guards_all,
                "pack": {"levels": self.pack_levels, "n": self.pack_n, "yd": self.pack_yd},
                "crowd": {"n": self.crowd_n, "levels": self.crowd_levels, "yd": self.crowd_yd}}


def counts(level, main_level, levels, rank=None, npc=False, guard=False):
    """A mob of this level (rank, NPC or not, guard or not) is a danger for a main of main_level. levels: a Levels, or
    one number for every kind (0: the check is off)."""
    if guard and isinstance(levels, Levels) and levels.guards_all:
        return isinstance(main_level, (int, float))      # a hostile NPC guard (a town's), whatever its level
    n = levels.of(rank, npc or guard) if isinstance(levels, Levels) else levels
    return (bool(n) and isinstance(level, (int, float)) and not isinstance(level, bool)
            and isinstance(main_level, (int, float)) and level >= main_level + n)


def pack_counts(level, main_level, levels):
    """A pack mob of this level counts for a main of main_level (Levels.pack_levels above it; 0: packs off)."""
    return (isinstance(levels, Levels) and bool(levels.pack_levels) and isinstance(level, (int, float))
            and not isinstance(level, bool) and isinstance(main_level, (int, float))
            and level >= main_level + levels.pack_levels)


def crowd_counts(level, main_level, levels):
    """A crowd mob of this level counts for a main of main_level (Levels.crowd_levels above it; crowd_n 0: off)."""
    return (isinstance(levels, Levels) and bool(levels.crowd_n) and isinstance(level, (int, float))
            and not isinstance(level, bool) and isinstance(main_level, (int, float))
            and level >= main_level + levels.crowd_levels)


def _grouped(mobs, ok, n, yd):
    cand = [m for m in hostile_mobs(mobs) if m.get("kind") != "npc" and not is_guard(m)
            and str(m.get("rank") or "").lower() not in BIG_RANKS and ok(m["level"])]
    if len(cand) < n:
        return set()
    return {id(m) for m in cand if sum(1 for o in cand if d2(m["pos"], o["pos"]) <= yd) >= n}


def in_crowds(mobs, main_level, levels):
    """The id()s of the view's hostile mobs that count as a crowd (see the module's text)."""
    if not isinstance(levels, Levels) or not levels.crowd_n:
        return set()
    return _grouped(mobs, lambda lv: crowd_counts(lv, main_level, levels), levels.crowd_n, levels.crowd_yd)


def in_packs(mobs, main_level, levels):
    """The id()s of the view's hostile mobs that count as a pack (see the module's text): normal-rank creatures, no
    NPC or guard, pack_counts, with at least pack_n of them (itself included) within pack_yd (2-D); a crowd's too."""
    if not isinstance(levels, Levels):
        return set()
    out = in_crowds(mobs, main_level, levels)
    if levels.pack_levels:
        out |= _grouped(mobs, lambda lv: pack_counts(lv, main_level, levels), levels.pack_n, levels.pack_yd)
    return out


def entry_counts(e, main_level, levels):
    """A memory entry counts for the main now: by its kind's line, or as a pack mob (its pack flag)."""
    return (counts(e["level"], main_level, levels, e.get("rank"), e.get("npc"), e.get("guard"))
            or (bool(e.get("pack")) and pack_counts(e["level"], main_level, levels))
            or (bool(e.get("crowd")) and crowd_counts(e["level"], main_level, levels)))


def any_level(levels, guard):
    """This guard counts whatever its level (describe says so only then)."""
    return bool(guard) and isinstance(levels, Levels) and levels.guards_all


CAPITALS = ("Stormwind City", "Ironforge", "Darnassus")   # the Alliance party's friendly capitals (status zone names)


def place_zone(q):
    """A memory place [x, y, z, t, zone] -> its zone (where it was seen from), None when not known."""
    return q[4] if len(q) > 4 and isinstance(q[4], str) and q[4] else None


class Capitals:
    """Friendly capitals (zone names, any case) where a rare / elite / boss creature counts only within yd (Supervisor
    2026-12-08: Sewer Beast in Stormwind's canals). Off (falsy) without zones or with yd 0."""

    def __init__(self, zones=CAPITALS, yd=15.0):
        self.names = [str(z).strip() for z in zones or () if str(z).strip()]
        self.zones = frozenset(n.lower() for n in self.names)
        self.yd = float(yd or 0.0)

    def __bool__(self):
        return bool(self.zones) and self.yd > 0

    def has(self, zone):
        return bool(self) and isinstance(zone, str) and zone.strip().lower() in self.zones

    @staticmethod
    def kind(rank, npc=False, guard=False):
        """The kinds the capital radius is for: a creature of an elite / rare / boss rank. A hostile NPC or a guard
        keeps its rules, a normal creature (the 7-level line) the usual radius."""
        return not npc and not guard and str(rank or "").lower() in BIG_RANKS

    def radius(self, r, zone, rank, npc=False, guard=False):
        """-> the radius for a mob / place of this kind seen in zone (r: the usual one): the smaller one in a capital."""
        return min(r, self.yd) if self.kind(rank, npc, guard) and self.has(zone) else r

    def to_json(self):
        return {"yd": self.yd, "zones": list(self.names)}


def ignored(name, ignore):
    n = str(name or "").strip().lower()
    return any(n == str(x).strip().lower() for x in ignore or ())


def hostile_mobs(mobs):
    """The view's mobs that may attack: hostile, alive, with a name, a level and a position."""
    out = []
    for m in mobs or []:
        if not isinstance(m, dict) or m.get("reaction") != "hostile" or m.get("alive") is False:
            continue
        p, lv = m.get("pos"), m.get("level")
        if not isinstance(m.get("name"), str) or not isinstance(lv, (int, float)) or isinstance(lv, bool):
            continue
        if not (isinstance(p, (list, tuple)) and len(p) >= 2 and all(isinstance(c, (int, float)) for c in p[:3])):
            continue
        out.append(m)
    return out


def describe(h, main, main_level):
    """One hit -> '<name>（<level> 级精英，比主力 <main> 高 <n> 级）'; a guard: '... NPC 守卫，比主力 <main> 低 <n> 级，
    守卫不论等级都算）'; one judged with the capital radius: '...，主城 <zone> 里只算 <yd> 码内）'."""
    rank = {"elite": "精英", "rare_elite": "稀有精英", "rareelite": "稀有精英", "rare": "稀有", "boss": "首领",
            "worldboss": "首领"}.get(h.get("rank") or "", "")
    if h.get("guard") and not rank:
        rank = " NPC 守卫"
    elif h.get("npc") and not rank:
        rank = " NPC"
    if not isinstance(main_level, (int, float)):
        rel = f"比主力 {main} 高 ? 级"
    else:
        over = int(round(h["level"] - main_level))
        rel = (f"比主力 {main} 高 {over} 级" if over > 0 else f"比主力 {main} 低 {-over} 级" if over < 0
               else f"和主力 {main} 同级")
    tail = "，守卫不论等级都算" if h.get("any_level") else ""
    if h.get("pack"):
        tail += "，成群出现，几只聚在一起才算"
    if h.get("capital_yd") is not None:
        tail += f"，主城 {h.get('zone')} 里只算 {h['capital_yd']:g} 码内"
    return f"{h['name']}（{h['level']:g} 级{rank}，{rel}{tail}）"


def ago_text(s):
    """Seconds -> '35 小时' / '3 分钟' / '40 秒'."""
    s = max(0.0, float(s))
    return f"{s / 3600:.0f} 小时" if s >= 3600 else f"{s / 60:.0f} 分钟" if s >= 60 else f"{s:.0f} 秒"


def describe_old(h, where, ago_s, fresh_s):
    """A hit on places seen longer than fresh_s ago (the brief, W-D) -> '<where>：<ago>前在这附近见过 <name>（<level>
    级），现在不挡路（在 <at> 附近，离路线 <yd> 码；只有 <fresh_s> 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪
    除外）'."""
    return (f"{where}：{ago_text(ago_s)}前在这附近见过 {h['name']}（{h['level']:g} 级），现在不挡路（在 {h['at']} 附近，"
            f"离路线 {h['yd']} 码；只有 {fresh_s:g} 秒内见过的位置才拦，守卫和种子名录里的精英 / 稀有怪除外）")


ALWAYS_TEXT = {"guard": "守卫", "seed": "种子名录里的精英 / 稀有怪"}


def describe_kept(h, ago_s):
    """A hit on a place older than danger_fresh_s that counts because its mob always does (h["always"]) -> the words
    for the refusal / stop text, '' for any other hit."""
    kind = ALWAYS_TEXT.get(h.get("always"))
    return f"（{ago_text(ago_s)}前见过；{kind}看到过就一直拦）" if kind else ""


class Memory:
    def __init__(self, raw=None, merge_yd=25.0, points_max=20):
        self.merge_yd, self.points_max = float(merge_yd), int(points_max)
        self.entries = {}       # "map|name" -> {"name", "map", "level", "rank", "t", "pts": [[x, y, z, t, zone], ...],
        #                         "gone"?: [[x, y, z, t dropped], ...] (forget_unseen)}
        entries = raw.get("entries") if isinstance(raw, dict) else None
        for e in entries if isinstance(entries, list) else []:   # review 6: {"entries": null} must not crash
            try:
                key = f"{int(e['map'])}|{str(e['name'])}"
                pts = [[float(q[0]), float(q[1]), float(q[2]), float(q[3]), place_zone(q)] for q in e.get("pts") or []]
                self.entries[key] = {"name": str(e["name"]), "map": int(e["map"]), "level": float(e["level"]),
                                     "rank": e.get("rank"), "t": float(e.get("t") or 0), "pts": pts,
                                     "npc": bool(e.get("npc")), "guard": bool(e.get("guard"))}
                if e.get("pack") is True:
                    self.entries[key]["pack"] = True
                if e.get("crowd") is True:
                    self.entries[key]["crowd"] = True
            except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                continue                    # one bad entry does not cost the rest
            if e.get("seed") is True or seeded(e["name"]):
                self.entries[key]["seed"] = True    # the fix round: a file written before the flag, by SEED_NAMES
            try:
                gone = [[float(q[0]), float(q[1]), float(q[2]), float(q[3])] for q in e.get("gone") or []]
            except (KeyError, TypeError, ValueError, IndexError):
                gone = []                   # a bad "gone" list costs only itself
            if gone:
                self.entries[key]["gone"] = gone[-self.points_max:]

    def to_json(self):
        return {"entries": [dict(e) for e in sorted(self.entries.values(), key=lambda e: -e["t"])]}

    def learn(self, mobs, map_, main_level, levels, now, gone=True, seed=False):
        """The hostile mobs of one view (all on map_) that count for the main now -> the memory; a mob's "t" (when it
        was seen, e.g. a sightings entry's last_seen) is used instead of now, its "zone" (where it was seen from: the
        nearest viewer's status zone) is kept with the place, a later sighting's zone replaces it. gone: a sighting
        a fresh look has found empty since (_buried) is not learnt (False: the walker with danger_seen_yd 0, as before
        W-D; the gone places stay in the file). seed: the mobs are the seed's (seed_longmove_danger.py): their entries
        get the seed flag, as a new entry of a SEED_NAMES name does. -> True when a new mob, a new place or a place's
        new zone was added (worth saving soon)."""
        if map_ is None or not levels or not isinstance(main_level, (int, float)):
            return False
        changed = False
        packs = in_packs(mobs, main_level, levels)
        crowds = in_crowds(mobs, main_level, levels)
        for m in hostile_mobs(mobs):
            key = f"{int(map_)}|{m['name']}"
            e = self.entries.get(key)
            npc = m.get("kind") == "npc" or bool(e and e.get("npc"))   # a known NPC stays one
            g = roles_guard(m)                     # its roles say; else a known guard stays one
            guard = g if g is not None else bool(m.get("guard") is True or (e and e.get("guard")))
            if e is not None and g is not None and bool(e.get("guard")) != g:
                e["guard"], changed = g, True      # its roles say so: also when it does not count now (follow-up
                #                                    review: a quest NPC below the main once read without roles stayed
                #                                    a guard, every later ["questgiver"] reading skipped before this)
            if not counts(m["level"], main_level, levels, m.get("rank") or (e or {}).get("rank"), npc, guard) \
                    and id(m) not in packs:
                continue
            p = [float(m["pos"][0]), float(m["pos"][1]), float(m["pos"][2]) if len(m["pos"]) > 2 else 0.0]
            t = m.get("t") if isinstance(m.get("t"), (int, float)) and not isinstance(m.get("t"), bool) else now
            zone = m.get("zone") if isinstance(m.get("zone"), str) and m.get("zone") else None
            if gone and e is not None and self._buried(e, p, t):
                continue     # W-D: an atlas / cache sighting older than the fresh look that found this place empty
            if e is None:
                e = self.entries[key] = {"name": m["name"], "map": int(map_), "level": float(m["level"]),
                                         "rank": m.get("rank"), "t": t, "pts": [], "npc": False, "guard": False}
                changed = True
            if (seed or seeded(e["name"])) and e.get("seed") is not True:
                e["seed"], changed = True, True
            if m.get("kind") == "npc" and not e.get("npc"):
                e["npc"], changed = True, True
            if id(m) in packs and e.get("pack") is not True:
                e["pack"], changed = True, True
            if id(m) in crowds and e.get("crowd") is not True:
                e["crowd"], changed = True, True
            if bool(e.get("guard")) != guard:
                e["guard"], changed = guard, True
            e["level"], e["rank"], e["t"] = max(e["level"], float(m["level"])), m.get("rank") or e.get("rank"), \
                max(e["t"], t)
            near = min(e["pts"], key=lambda q: d2(p, q), default=None)
            if near is not None and d2(p, near) < self.merge_yd:
                near[3] = max(near[3], t)
                if zone and place_zone(near) != zone:   # e.g. a place learnt before zones were kept (Sewer Beast)
                    near[4:] = [zone]
                    changed = True
                continue
            e["pts"].append(p + [t, zone])
            if len(e["pts"]) > self.points_max:
                e["pts"].remove(min(e["pts"], key=lambda q: q[3]))
            changed = True
        if len(self.entries) > KEEP_NAMES:
            for k in sorted(self.entries, key=lambda k: self.entries[k]["t"])[:len(self.entries) - KEEP_NAMES]:
                del self.entries[k]
        return changed

    def hits(self, map_, pts, radius, main_level, levels, ignore=(), here=None, npc_radius=None, capitals=None,
             since=None, before=None, latest=False):
        """Remembered mobs on map_ that count for the main now, with a place within radius yd (2-D) of the
        polyline pts. When here (the main's position on this map) is itself within radius of one of the mob's places,
        the main is inside its range already: of its places within LOCAL_YD of here only pts' last point (the end)
        APPROACH_YD nearer than here counts (every way out works), its places farther away are judged by the route
        as usual. A guard is judged with npc_radius (when larger) while here is farther than npc_radius from all its
        places (or unknown), with radius once here is within it (Supervisor 2026-12-08: "80 码只在主力还在 80 码外时用";
        review npc 2: a main 41-80 yd from one was "inside" and a route through it passed). capitals (a Capitals): a
        rare / elite creature's places seen in a friendly capital are judged apart, all of the above with
        capitals.yd when it is smaller (Supervisor 2026-12-08: Sewer Beast, 57 yd from the Stormwind flight point);
        its other places as usual, as a group of their own: "inside its range" is per group, so a main beside a
        capital place is not inside for a place of the other group beyond radius (stricter than one group,
        review-longmove-capital-rares 2). since / before (W-D): only the places seen at or after since / before before
        count, the others are as if not kept (danger_fresh_s: the walker refuses and stops for since = now - 120 s, the
        brief reads before = that); a mob that always counts (always: a guard, an elite / rare mob of the seed; the
        fix round, Supervisor msg_2aa2bbba7b6f) keeps
        every place with since and has none with before (it is never "old"), its hit on a place older than since says
        so (always: "guard" / "seed"). latest: the hit then names the mob's most recently seen place among the ones
        the rules above take (_hit: the brief says when it was last seen near; review 7). -> [{name, level, rank, npc,
        guard, at, yd, seen_t, zone, capital_yd (the capital radius used, else absent), always (see above)}] one per
        mob, nearest first."""
        if map_ is None or not radius or not levels or not isinstance(main_level, (int, float)) or not pts:
            return []
        out = []
        for e in list(self.entries.values()):
            if e["map"] != map_ or not entry_counts(e, main_level, levels) or ignored(e["name"], ignore):
                continue
            always = self.always(e)
            if always and before is not None:
                continue                            # never old: not in the brief
            places = [q for q in e["pts"] if (since is None or always or q[3] >= since)
                      and (before is None or q[3] < before)]
            if not places:
                continue
            groups = [(places, radius)]
            if capitals and capitals.kind(e.get("rank"), e.get("npc"), e.get("guard")):
                inside = [q for q in places if capitals.has(place_zone(q))]
                rest = [q for q in places if not capitals.has(place_zone(q))]
                groups = [(g, r) for g, r in ((inside, min(radius, capitals.yd)), (rest, radius)) if g]
            found = [h for g, r in groups for h in [self._hit(e, g, r, radius, pts, levels, here, npc_radius, latest)]
                     if h]
            if found:
                h = max(found, key=lambda h: h["seen_t"]) if latest else min(found, key=lambda h: h["yd"])
                if always and since is not None and h["seen_t"] < since:
                    h["always"] = always
                if e.get("pack") and not counts(e["level"], main_level, levels, e.get("rank"), e.get("npc"),
                                                e.get("guard")):
                    h["pack"] = True                # it counts only as a pack mob
                out.append(h)
        return sorted(out, key=lambda h: h["yd"])

    @staticmethod
    def always(e):
        """A mob whose places count however long ago they were seen (Supervisor msg_fdda1f22866f: a guard stands at
        its post; msg_6a79c9cf5c7f: a mob of the seed, Mor'Ladim's graveyard; msg_2aa2bbba7b6f: only an elite / rare /
        boss one of the seed, BIG_RANKS: Mor'Ladim, Ursol'lok; the normal ones are everywhere in Arathi and have the
        120 s, the live look still stops a walk for them) -> "guard" / "seed", else None."""
        return "guard" if e.get("guard") else "seed" if e.get("seed") and big_rank(e.get("rank")) else None

    @staticmethod
    def _hit(e, places, base, usual, pts, levels, here, npc_radius, latest=False):
        """hits for one mob's places judged with radius base (usual: the radius asked for; a smaller base is the
        capital radius) -> its hit or None: of the places the rules take, the nearest one, or with latest the one seen
        last (review 7: the brief names only a place that would have counted)."""
        d_here = min(d2(q, here) for q in places) if here is not None and places else None
        wide = bool(e.get("guard")) and (npc_radius or 0.0) > base
        radius = npc_radius if wide and (d_here is None or d_here > npc_radius) else base

        def hit(cand):
            d, q = max(cand, key=lambda x: x[1][3]) if latest else min(cand, key=lambda x: x[0])
            h = {"name": e["name"], "level": e["level"], "rank": e.get("rank"), "npc": e.get("npc"),
                 "guard": e.get("guard"), "any_level": any_level(levels, e.get("guard")),
                 "at": [round(c, 1) for c in q[:3]], "yd": round(d), "seen_t": q[3], "zone": place_zone(q)}
            if base < usual:
                h["capital_yd"] = base
            return h
        # per place (follow-up review: one name holds the places of many guards): a place the main is still
        # farther than npc_radius from is judged with npc_radius, a nearer one with the usual radius
        far = places
        if d_here is not None:
            if d_here <= radius:          # inside its range already: near here only going deeper counts
                near = [q for q in places if d2(q, here) <= max(LOCAL_YD, radius)]
                far = [q for q in places if d2(q, here) > max(LOCAL_YD, radius)]
                deeper = [(d2(q, pts[-1]), q) for q in near]
                deeper = [(d, q) for d, q in deeper if d <= radius and d < d_here - APPROACH_YD]
                if deeper:
                    return hit(deeper)
        on = []
        for q in far:
            d = line_d2(q, pts)
            r = npc_radius if wide and (here is None or d2(q, here) > npc_radius) else radius
            if d is not None and d <= r:
                on.append((d, q))
        return hit(on) if on else None

    def forget_unseen(self, map_, viewers, in_view, seen_yd, ts, keep_npc_since=None):
        """W-D (Supervisor msg_33f9aaf2a8cc: "看得到却不在就删"): viewers [(member, [x, y, z])] on map_ whose look this
        round (the record of round ts) was read and not cut at 40 units; in_view: the names (any case) of the record's
        mobs. A place on map_ seen before ts within seen_yd (3-D) of a viewer, of a mob with no name in in_view, is
        dropped and kept as a gone place (_bury: learn does not take it back from a sighting older than ts); an NPC's
        place seen at or after keep_npc_since is kept (review-danger-fresh 1: the walker counts the NPC places of the
        last 30 s as in view, an NPC behind a rock that only an NPC-only look sees). -> [{name, map, at, seen_t, by,
        by_yd, again_s (seconds since a place there was dropped before, None the first time)}] one per dropped place."""
        out = []
        if map_ is None or not viewers or not seen_yd:
            return out
        seen = {str(n).strip().lower() for n in in_view or ()}
        for e in list(self.entries.values()):
            if e["map"] != map_ or e["name"].strip().lower() in seen:
                continue
            keep = []
            for q in e["pts"]:
                by = min(((d3(q, p), n) for n, p in viewers), default=None)
                if e.get("npc") and keep_npc_since is not None and q[3] >= keep_npc_since:
                    keep.append(q)
                elif q[3] < ts and by is not None and by[0] <= seen_yd:
                    before = self._bury(e, q, ts)
                    out.append({"name": e["name"], "map": e["map"], "at": [round(c, 1) for c in q[:3]],
                                "seen_t": q[3], "by": by[1], "by_yd": round(by[0]),
                                "again_s": None if before is None else round(ts - before, 1)})
                else:
                    keep.append(q)
            e["pts"] = keep
        return out

    def _bury(self, e, q, ts):
        """A dropped place -> e's gone places [x, y, z, ts] (one within merge_yd of another: its ts updated), at most
        points_max (the oldest goes first). -> when that gone place was dropped before, None for a new one."""
        gone = e.setdefault("gone", [])
        near = min(gone, key=lambda g: d2(q, g), default=None)
        if near is not None and d2(q, near) < self.merge_yd:
            before = near[3]
            near[3] = max(near[3], ts)
            return before
        gone.append([q[0], q[1], q[2], ts])
        if len(gone) > self.points_max:
            gone.remove(min(gone, key=lambda g: g[3]))
        return None

    def _buried(self, e, p, t):
        """A sighting at p seen at t is one a fresh look has found empty since (a gone place within merge_yd, dropped
        after t): the atlas keeps Samantha's old places for good, the cache its for 10 minutes."""
        return any(d2(p, g) < self.merge_yd and t < g[3] for g in e.get("gone") or ())

    def recent(self, map_, since):
        """The NPC places on map_ seen at or after since, as view mobs (live_hits): an NPC nobody's every-round look
        sees now (behind a wall: the record's mobs have the hostile NPCs in sight since 2026-12-08) is still checked
        walking, the sightings cache brings its place every 15 s, every 3 s while a move runs (follow-up review:
        walking, nothing checked an NPC that came along the road). Creatures are left out: the record has them, and a
        killed one's last place must not stop the walk at its corpse."""
        return [{"name": e["name"], "level": e["level"], "rank": e.get("rank"), "reaction": "hostile",
                 "pos": q[:3], "recent": True, "kind": "npc", "guard": bool(e.get("guard"))}
                for e in list(self.entries.values()) if e["map"] == map_ and e.get("npc")
                for q in e["pts"] if q[3] >= since]

    def state(self, main_level, levels, capitals=None, since=None):
        """GET /api/longmove/danger: what is remembered, and whether it counts for the main now; zone: where its
        latest place was seen from; capital_places: how many of its places are judged with the capital radius;
        fresh_places: how many were seen at or after since (W-D: the ones that refuse / stop; every place of a mob that
        always counts, always: guard / seed), gone_places: how many a fresh look found empty (forget_unseen)."""
        def last(e):
            return max(e["pts"], key=lambda q: q[3]) if e["pts"] else None
        return [{"name": e["name"], "map": e["map"], "level": e["level"], "rank": e.get("rank"),
                 "npc": e.get("npc"), "guard": e.get("guard"), "seed": bool(e.get("seed")), "always": self.always(e),
                 "pack": bool(e.get("pack")), "counts_now": entry_counts(e, main_level, levels),
                 "places": len(e["pts"]),
                 "fresh_places": sum(1 for q in e["pts"] if since is None or self.always(e) or q[3] >= since),
                 "gone_places": len(e.get("gone") or ()),
                 "zone": place_zone(last(e)) if e["pts"] else None,
                 "capital_places": sum(1 for q in e["pts"] if capitals and capitals.has(place_zone(q))
                                       and capitals.kind(e.get("rank"), e.get("npc"), e.get("guard"))),
                 "last_seen_t": round(e["t"]),
                 "last_at": [round(c, 1) for c in last(e)[:3]] if e["pts"] else None}
                for e in sorted(list(self.entries.values()), key=lambda e: -e["t"])]


def live_hits(mobs, mp, ahead, path_yd, main_level, levels, ignore=(), npc_radius=None, capitals=None):
    """Mobs of the view now that count for the main and lie within path_yd of the path ahead (polyline from mp),
    APPROACH_YD nearer to it than to the main now; a guard (is_guard) within npc_radius (when larger) while the main
    is still farther than npc_radius from it (review npc 3: leaving a town between two guards 42 yd off each was
    stopped); a rare / elite creature seen in a friendly capital (its "zone": the nearest viewer's, live.compose)
    within capitals.yd when smaller (Capitals). -> [{name, level, rank, npc, guard, at, yd (to the path),
    from_main_yd, zone, capital_yd (when used)}] nearest to the path first."""
    if not levels or not isinstance(main_level, (int, float)) or mp is None or not ahead:
        return []
    out = []
    packs = in_packs(mobs, main_level, levels)
    for m in hostile_mobs(mobs):
        guard = is_guard(m)
        npc = m.get("kind") == "npc" or guard
        if not (counts(m["level"], main_level, levels, m.get("rank"), npc, guard) or id(m) in packs) \
                or ignored(m["name"], ignore):
            continue
        p = m["pos"]
        d_main, d_path = d2(p, mp), line_d2(p, [mp] + list(ahead))
        r = npc_radius if guard and (npc_radius or 0.0) > path_yd and d_main > npc_radius else path_yd
        zone = m.get("zone") if isinstance(m.get("zone"), str) else None
        small = capitals.radius(r, zone, m.get("rank"), npc, guard) if capitals else r
        if d_path <= small and d_path < d_main - APPROACH_YD:
            h = {"name": m["name"], "level": m["level"], "rank": m.get("rank"), "npc": npc, "guard": guard,
                 "any_level": any_level(levels, guard), "at": [round(float(c), 1) for c in p[:3]], "yd": round(d_path),
                 "from_main_yd": round(d_main), "in_view": True, "zone": zone}
            if id(m) in packs:
                h["pack"] = True
            if small < r:
                h["capital_yd"] = small
            out.append(h)
    return sorted(out, key=lambda h: h["yd"])
