"""The one shared record, built from the five members' look / status replies.

Pure functions: no game calls, no files, so every rule here is testable offline. All five members read this same
record (see collector/README.md for the format).

Rules:
  - mobs: every living hostile or neutral creature, every living hostile NPC, and every living neutral NPC on a member
    in combat (then kept NEUTRAL_KEEP_S whatever its target: keep_npcs), that ANY member's look shows, merged
    by id; a mob keeps the sighting of its nearest viewer (most exact position) plus the distance from every viewer
    (seen_by). The record lists the ones within range_yd of at least one member, nearest first. Each carries its look
    kind ("creature" / "npc"); an NPC also its look roles ([] when none: a guard has none or gossip alone).
  - hostile NPCs (Supervisor 2026-12-08, "敌对 NPC 进守护的怪物列表：做。每轮 look 加上 npc，只收 reaction=hostile 的；
    打队员或盯着队员的敌对 NPC，按普通怪处理"): Deathstalker Adamant (level 18, a hostile NPC with gossip in Shadowfang
    Keep) hit Owenheal for ~100 s at 10:51-10:53 UTC and nobody attacked him: kind npc never reached the mobs, only
    Owenheal's status attackers knew him. A neutral NPC is a mob while its look target is a party member who is in
    combat by its own look (Supervisor 2026-12-08: "正在打队员或者盯着队员的中立 NPC 也收进怪物列表，按普通怪处理；没在打人的
    中立 NPC 照旧不收"; the combat condition keeps a vendor that faces a member who talks to it out, review neutral 2),
    and for NEUTRAL_KEEP_S after that while it lives (keep_npcs: one that flees or is stunned has no target, review
    neutral 1); a friendly NPC (vendors, trainers, a town's guards of the party's own side) never.
  - attackers of a member: mobs whose look target is that member (seen: true), plus mobs its own status lists
    that nobody's look shows (behind a wall: seen: false), while that status is at most keep_s old and the mob is
    not evading (running home). A mob somebody sees counts only for the member its look target names.
  - vitals (pos, hp, power, combat, level) come from each member's own look.self, which is read every round.
  - a member as the others see it (2026-12-04): seen_by = the members whose look shows it (look is line-of-sight
    filtered, so this says who has it in sight); target = its own current target {id, name} from their looks (None
    when nobody sees it or it targets nothing).
  - its own cast bar as the others see it (2026-12-08, add-only; Supervisor msg_93b5c09eaa35 "A：collector 记队友 look
    里看到的读条，守护按服务器读条等"): a character's own bar is in neither its look.self nor its status, only in the
    teammates' look entities for it (Southshore, live: Owentank's look 2.5 yd away showed Owenheal's Heal 6063 at
    left_ms 2269 -> 1770 -> 1200 -> 707 of total_ms 2500), and only while it is in their sight. cast = the mob shape
    (_cast) plus total_ms, viewer (the member whose look it came from) and read_ts (when that viewer's look arrived: left_ms
    counts from then), from the freshest look that shows it casting (latest read_ts; an unknown one counts as the
    oldest, then by viewer name): left_ms is a countdown and a hit pushes the bar back, so the latest reading is the
    closest to now. None when no viewer's look shows it casting, and so also when nobody sees it: cast_seen (=
    somebody's look shows it this round) tells "not casting" (True) from "unknown" (False). cast_idle_ts = the latest
    read_ts (ms) of a look that showed it NOT casting (None: none did, or none had a read time): viewers do not always
    agree (old teamfight looks: of 410 near-simultaneous pairs 25 disagreed, and in 12 the bar went on counting down
    after the "not casting" one, 8 of them at the bar's start), so the record reports both and leaves the judgement to
    the reader (review-castbar-a-collector-followup item 1). The member's own look never lists itself (and is never
    used for it).
  - hostile_aoe: the hostile ground areas (Blizzard, a fire / poison cloud ...) a member stands in, from its own
    look's area_effects.
  - swimming / breath (2026-12-05): from the member's own last status, like auras: in water, and the underwater-breath
    bar (remaining_sec as read, status_age_s old; None while it breathes). decide/trees/breath.py surfaces with it.
  - transports (2026-12-06, add-only): the ships, zeppelins, tram cars and elevators the member's own look lists
    ({id, name, type, pos, state docked / moving, departs_in_sec, distance}), for the long move (longmove/) to board
    and leave them without polling the game itself.
  - corpses (loot+ phase 0, docs/design-loot-plus-20261209.md 3.6 and 11.1 item 2, add-only): only in a round with
    the runner's corpse window open (build_record(corpses=<the members whose every-round look went without alive:
    true>)); then each member also has corpse_view (its look went without alive and came back usable: only those
    looks count; a member not viewing says nothing about a corpse, review-lootplus-design-20261209 item 3). (While
    loot_window_s > 0 the runner gives every record, the window open or not, each member's corpse_view, false outside
    the window, and look_full: review-lootplus-p0-20261209 items 2 and 7; with loot_window_s 0 the record has
    neither.) Every
    dead creature or NPC (alive: false; a dead NPC of any reaction too: it may hold loot) that a viewing member's
    look shows, merged by id: {id, entry (sightings.entry_of), name, pos, map, level, rank, loot_owner, can, looted,
    seen_by}; the fields of the nearest viewer's sighting (map: its last status; loot_owner "" is None), can /
    looted / seen_by the viewers (sorted) whose look shows it with can ['loot'] / looted true / at all: can is per
    viewer ("can:['loot'] only while it holds money or an item you can take now"), so who still sees it after the
    first one looted it has a share of his own (a quest item). Everything else in that round's record is built from
    the looks without their alive: false units (alive_only), as the server's alive: true would have sent them: the
    corpses never reach the mobs (is_mob leaves them out anyway), nor the party (party_sightings: a party member the
    look marked alive: false would be dropped as alive: true drops it; dead members seen so far were alive: true,
    hp 0), what the guards read stays the same.
  - fight_sign: when the corpse window's time counts from (11.1 item 2 a): a member in combat or attacked, or a mob
    on a member. (The window itself also needs everyone read: the runner's self.fighting empty.)
"""
import math

from .sightings import entry_of

SCHEMA = 1
REACTIONS = ("hostile", "neutral")       # creatures kept as mobs
NPC_REACTIONS = ("hostile",)             # NPCs kept as mobs: the hostile ones (Supervisor 2026-12-08) ...
NPC_ON_PARTY_REACTIONS = ("neutral",)    # ... and these while their look target is a party member in combat ...
NEUTRAL_KEEP_S = 10.0                    # ... and this long after (fleeing / stunned: no target; shared.FLEE_FOUGHT_S)
MOB_REACTIONS = {"creature": REACTIONS, "npc": NPC_REACTIONS}   # look kind -> the reactions that make it a mob
LOOK_REACTIONS = REACTIONS + ("friendly",)  # the look also lists friendly units: the party's players
MEMBER_KEYS = ("server", "id", "ok", "error", "level", "map", "zone", "pos", "hp", "power", "alive", "life",
               "combat", "attacked", "attackers", "auras", "status_age_s", "target", "seen_by", "hostile_aoe", "read_ts",
               "flying", "transport", "swimming", "breath", "transports", "cast", "cast_seen", "cast_idle_ts",
               "bags")   # bags: filled in by runner.py (the last bag read, kept when this round's read failed)
BREATH_STATES = ("draining", "recovering")


def _aboard(st):
    """status.transport.on (a ship, zeppelin, tram or elevator carries the character) -> True / False; None when the
    status reply did not say."""
    tr = st.get("transport") if isinstance(st, dict) else None
    return bool(tr.get("on")) if isinstance(tr, dict) else None


def _swimming(st):
    """status.swimming (in water) -> True / False; None when the status reply did not say."""
    return bool(st.get("swimming")) if isinstance(st, dict) and st.get("swimming") is not None else None


def _breath(st):
    """status.breath, the underwater-breath bar -> {"remaining_sec", "max_sec", "state"}; None while the bar is not
    shown (it breathes) or the reply did not say. remaining_sec is as the status read it (status_age_s tells how old)."""
    b = st.get("breath") if isinstance(st, dict) else None
    if not isinstance(b, dict):
        return None
    left, mx, state = b.get("remaining_sec"), b.get("max_sec"), b.get("state")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if not num(left):
        return None
    return {"remaining_sec": left, "max_sec": mx if num(mx) else None,
            "state": state if state in BREATH_STATES else None}


def xyz(pos):
    """[x, y, z] from a position given as a list or as {x, y, z}; None when it is missing."""
    if isinstance(pos, dict):
        pos = [pos.get("x"), pos.get("y"), pos.get("z")]
    if not isinstance(pos, (list, tuple)) or len(pos) < 2 or pos[0] is None or pos[1] is None:
        return None
    return [pos[0], pos[1], pos[2] if len(pos) > 2 else None]


def distance(a, b):
    """Yards between two [x, y, z] (z ignored when either one lacks it), one decimal; None when one is missing."""
    if not a or not b:
        return None
    dz = a[2] - b[2] if a[2] is not None and b[2] is not None else 0.0
    return round(math.hypot(a[0] - b[0], a[1] - b[1], dz), 1)


def look_error(look):
    """Why this look reply cannot be used, or None when it can."""
    if not isinstance(look, dict):
        return "no reply"
    if "_error" in look:
        return str(look["_error"])[:200]
    if not isinstance(look.get("self"), dict) or not isinstance(look.get("entities"), list):
        return "bad look reply"
    if look["self"].get("level") == 0:
        return "loading"  # while the world loads, look.self reads level 0 at 0, 0, 0
    return None


def _target(t, viewer, viewer_id):
    """A unit's target as {id, name}; a look names its own viewer "you"."""
    if not isinstance(t, dict):
        return None
    tid, name = t.get("id"), t.get("name")
    if name == "you":
        tid, name = viewer_id, viewer
    if tid is None:
        return None
    return {"id": str(tid), "name": name}


def _cast(c, viewer, viewer_id):
    """What a mob is casting right now: {spell_id, name, target {id, name} or None, target_pos, left_ms, channel,
    interruptible}, or None."""
    if not isinstance(c, dict):
        return None
    return {"spell_id": c.get("spell_id"), "name": c.get("name"), "target": _target(c.get("target"), viewer, viewer_id),
            "target_pos": c.get("target_pos"), "left_ms": c.get("left_ms"), "channel": bool(c.get("channel")),
            "interruptible": bool(c.get("interruptible"))}


def _auras(status):
    """Own buff / debuff bar from the last status: [{name, type, remaining_sec}], or None when never read."""
    auras = (status or {}).get("auras")
    if not isinstance(auras, list):
        return None
    return [{"name": a.get("name"), "type": a.get("type"), "remaining_sec": a.get("remaining_sec")}
            for a in auras if isinstance(a, dict)]


def is_mob(e, party_ids=(), viewer_id=None, combat_ids=(), keep_npcs=()):
    """A look entity the record keeps as a mob: a living creature that is hostile or neutral, a living NPC that is
    hostile (MOB_REACTIONS), or a living neutral NPC whose look target is a party member (party_ids; the viewer's own
    "you" is viewer_id) in combat (combat_ids), or one of keep_npcs (on such a member lately, kept NEUTRAL_KEEP_S by
    the runner). Players, objects, friendly creatures, friendly NPCs, other neutral NPCs and corpses are not."""
    kind = e.get("kind")
    if e.get("alive") is False or not isinstance(kind, str):
        return False
    if e.get("reaction") in MOB_REACTIONS.get(kind, ()):
        return True
    if kind == "npc" and e.get("reaction") in NPC_ON_PARTY_REACTIONS:
        if str(e.get("id")) in keep_npcs:
            return True
        t = _target(e.get("target"), None, viewer_id)
        return bool(t) and t["id"] in party_ids and t["id"] in combat_ids
    return False


def neutral_on_party(body):
    """The ids of the neutral NPCs among a record body's mobs that are on a party member in combat this round (not the
    ones only kept): the runner keeps them NEUTRAL_KEEP_S (keep_npcs)."""
    members = body.get("members") or {}
    return {m["id"] for m in body.get("mobs") or []
            if m.get("kind") == "npc" and m.get("reaction") in NPC_ON_PARTY_REACTIONS and m.get("attacking")
            and (members.get(m["attacking"]) or {}).get("combat")}


def roles_of(e):
    """An NPC's look roles (gossip, questgiver, vendor, trainer ...) as a list of text; [] when the look gives none."""
    r = e.get("roles")
    return [str(x) for x in r] if isinstance(r, list) else []


def merge_mobs(members, looks, keep_npcs=()):
    """-> {mob id: mob} of every living hostile or neutral creature, every living hostile NPC and every living neutral
    NPC on a party member that any member sees (no range filter; is_mob)."""
    member_of = {m["id"]: name for name, m in members.items()}
    combat_ids = {str(m["id"]) for name, m in members.items()
                  if not look_error(looks.get(name)) and (looks[name].get("self") or {}).get("combat")}
    keep = {str(k) for k in keep_npcs or ()}
    mobs = {}
    for name, m in members.items():
        lk = looks.get(name)
        if look_error(lk):
            continue
        me = xyz(lk["self"].get("pos"))
        for e in lk["entities"]:
            if not isinstance(e, dict) or e.get("id") is None:
                continue
            if not is_mob(e, member_of, m["id"], combat_ids, keep):
                continue
            eid = str(e["id"])  # opaque 64-bit ids: kept as text
            pos = xyz(e.get("pos"))
            d = e.get("distance")
            if not isinstance(d, (int, float)) or isinstance(d, bool):
                d = distance(me, pos)
            cur = mobs.get(eid)
            seen_by = dict(cur["seen_by"]) if cur else {}
            seen_by[name] = d
            if cur is None or (d is not None and (cur["distance"] is None or d < cur["distance"])):
                hp = e.get("hp")
                target = _target(e.get("target"), name, m["id"])
                mobs[eid] = {"id": eid, "name": e.get("name"), "level": e.get("level"), "rank": e.get("rank"),
                             "reaction": e.get("reaction"), "pos": pos,
                             "hp_pct": hp.get("pct") if isinstance(hp, dict) else None,
                             "target": target, "attacking": member_of.get(target["id"]) if target else None,
                             "cast": _cast(e.get("cast"), name, m["id"]),
                             "facing": e.get("facing"),  # radians: the rogue's Backstab needs its back
                             "distance": d, "nearest": name, "kind": e["kind"]}
                if e["kind"] == "npc":
                    mobs[eid]["roles"] = roles_of(e)   # longmove's danger check: a guard has none or gossip alone
            mobs[eid]["seen_by"] = seen_by
    return mobs


def _member_cast(e, viewer, viewer_id, read_ts):
    """A party member's own cast bar as one teammate's look entity for it shows it: the mob shape (_cast) plus total_ms,
    viewer (that teammate: one name; not the member's seen_by list, review-castbar-a-collector item 2) and read_ts
    (when that viewer's look reply arrived, None when unknown); None when it casts
    nothing. left_ms 0 is a spell already flying, kept as 0."""
    c = _cast(e.get("cast"), viewer, viewer_id)
    if c is None:
        return None
    c.update(total_ms=e["cast"].get("total_ms"), viewer=viewer,
             read_ts=round(read_ts, 3) if isinstance(read_ts, (int, float)) else None)
    return c


def _freshest(c):
    """Sort key of the casts the viewers saw of one member: the latest read_ts first (an unknown one counts as the
    oldest), then by viewer name (the module docstring)."""
    return (-(c["read_ts"] or 0.0), c["viewer"])


def party_sightings(members, looks, read_ts=None):
    """-> {member: {"seen_by": [viewer, ...], "target": {id, name} or None, "cast": its cast bar or None, "cast_seen":
    somebody's look shows it, "cast_idle_ts": the latest read_ts (ms) of a look showing it not casting or None}} from
    the players in every look (read_ts: viewer -> when its look arrived)."""
    by_id = {m["id"]: name for name, m in members.items()}
    out = {name: {"seen_by": [], "target": None} for name in members}
    casts = {name: [] for name in members}
    idle = {name: None for name in members}   # the latest read_ts of a look that showed it NOT casting
    for viewer, m in members.items():
        lk = looks.get(viewer)
        if look_error(lk):
            continue
        for e in lk["entities"]:
            if not isinstance(e, dict) or e.get("kind") != "player" or str(e.get("id")) not in by_id:
                continue
            who = by_id[str(e["id"])]
            if who == viewer:
                continue
            out[who]["seen_by"].append(viewer)
            if out[who]["target"] is None:
                out[who]["target"] = _target(e.get("target"), viewer, m["id"])
            c = _member_cast(e, viewer, m["id"], (read_ts or {}).get(viewer))
            if c is not None:
                casts[who].append(c)
            else:
                t = (read_ts or {}).get(viewer)
                if isinstance(t, (int, float)) and not isinstance(t, bool):
                    t = round(t, 3)   # the same precision as the cast's read_ts (followup item 2)
                    if idle[who] is None or t > idle[who]:
                        idle[who] = t
    for name, s in out.items():
        s["seen_by"].sort()
        s["cast"] = min(casts[name], key=_freshest) if casts[name] else None
        s["cast_seen"] = bool(s["seen_by"])
        s["cast_idle_ts"] = idle[name]   # a later one than cast.read_ts: the bar may have ended / been cut off since
    return out


def hostile_aoe(look):
    """The hostile ground areas this look's viewer stands in: [{name, spell_id, center, radius, left_ms}]."""
    return [{"name": a.get("name"), "spell_id": a.get("spell_id"), "center": xyz(a.get("center")),
             "radius": a.get("radius"), "left_ms": a.get("left_ms")}
            for a in (look or {}).get("area_effects") or [] if isinstance(a, dict) and a.get("hostile") and a.get("inside")]


def transports_of(look):
    """The transports this look lists: [{id, name, type, pos, state, departs_in_sec, distance}] ([] when none)."""
    out = []
    for t in (look or {}).get("transports") or []:
        if not isinstance(t, dict) or t.get("id") is None:
            continue
        state = t.get("state") if t.get("state") in ("docked", "moving") else ("docked" if t.get("docked") else "moving")
        out.append({"id": str(t["id"]), "name": t.get("name"), "type": t.get("type"), "pos": xyz(t.get("pos")),
                    "state": state, "departs_in_sec": t.get("departs_in_sec"), "distance": t.get("distance")})
    return out


def attackers_of(name, member, me_pos, mobs, status, status_age, keep_s):
    """The mobs attacking one member, nearest first (see the module docstring for the rule)."""
    out = [{"id": mob["id"], "name": mob["name"], "level": mob["level"], "pos": mob["pos"],
            "distance": mob["seen_by"].get(name) if mob["seen_by"].get(name) is not None else distance(me_pos, mob["pos"]),
            "seen": True}
           for mob in mobs.values() if mob["target"] and mob["target"]["id"] == member["id"]]
    if isinstance(status, dict) and status_age is not None and status_age <= keep_s:
        for a in status.get("attacker_details") or []:
            if not isinstance(a, dict) or a.get("id") is None or a.get("evading"):
                continue
            aid = str(a["id"])
            if aid in mobs:
                continue  # somebody sees it: its look target (read this round) decides whom it attacks
            out.append({"id": aid, "name": a.get("name"), "level": a.get("level"), "pos": xyz(a.get("pos")),
                        "distance": a.get("distance"), "seen": False})
    out.sort(key=lambda a: (a["distance"] is None, a["distance"] or 0.0, a["id"]))
    return out


def _life(alive, status):
    state = ((status or {}).get("life") or {}).get("state")
    if alive:
        return "alive"  # look.self is read every round: fresher than a status a few seconds old
    if alive is False:
        return state if state in ("dead", "ghost") else "dead"  # a corpse and a ghost both read hp 0
    return state


CORPSE_KINDS = ("creature", "npc")   # the dead units the corpse window keeps (players are the party: never corpses)


def alive_only(look):
    """A look reply without its alive: false units: what the same look with alive: true would have brought (the tool:
    "pass alive:true to drop all corpses from the result"). A reply that cannot be used is returned as it is."""
    if look_error(look):
        return look
    return {**look, "entities": [e for e in look["entities"] if not (isinstance(e, dict) and e.get("alive") is False)]}


def corpses_of(members, looks, statuses=None):
    """-> [{id, entry, name, pos, map, level, rank, loot_owner, can, looted, seen_by}] of every dead creature / NPC
    any member's look shows, merged by id, nearest first (see the module docstring)."""
    out = {}
    for name in members:
        lk = looks.get(name)
        if look_error(lk):
            continue
        me = xyz(lk["self"].get("pos"))
        st = (statuses or {}).get(name)
        for e in lk["entities"]:
            if (not isinstance(e, dict) or e.get("id") is None or e.get("alive") is not False
                    or e.get("kind") not in CORPSE_KINDS):
                continue
            eid = str(e["id"])
            pos = xyz(e.get("pos"))
            d = e.get("distance")
            if not isinstance(d, (int, float)) or isinstance(d, bool):
                d = distance(me, pos)
            c = out.get(eid)
            if c is None:
                c = out[eid] = {"id": eid, "entry": entry_of(eid), "can": [], "looted": [], "seen_by": [], "_d": None}
            c["seen_by"].append(name)
            if "loot" in (e.get("can") or []):
                c["can"].append(name)
            if e.get("looted") is True:
                c["looted"].append(name)
            if "name" not in c or (d is not None and (c["_d"] is None or d < c["_d"])):
                c.update(name=e.get("name"), pos=pos, map=st.get("map") if isinstance(st, dict) else None,
                         level=e.get("level"), rank=e.get("rank"), loot_owner=e.get("loot_owner") or None, _d=d)
    keys = ("id", "entry", "name", "pos", "map", "level", "rank", "loot_owner", "can", "looted", "seen_by")
    near = sorted(out.values(), key=lambda c: (c["_d"] is None, c["_d"] or 0.0, c["id"]))
    return [{k: sorted(c[k]) if k in ("can", "looted", "seen_by") else c[k] for k in keys} for c in near]


def fight_sign(body):
    """A sign of a fight in a record body (the corpse window's guard, docs/design-loot-plus-20261209.md 11.1 item 2 a):
    a member in combat or attacked (attacked: it has attackers) by its read this round, or a mob whose target is a
    member (its look target: also one on a member whose own read failed)."""
    if any(m.get("combat") or m.get("attacked") for m in body["members"].values()):
        return True
    return any(mob.get("attacking") for mob in body.get("mobs") or [])


def build_record(members, looks, statuses, status_ages, range_yd, keep_s, read_ts=None, keep_npcs=(), corpses=None):
    """members: name -> {"server", "id"}; looks: name -> look reply (or {"_error": ...});
    statuses: name -> the last good status reply or None; status_ages: name -> its age in seconds or None;
    read_ts: name -> when its look reply arrived (None: not read this round); corpses: None, or the members whose
    every-round look went without alive: true this round (the corpse window, even an empty one): then the body also
    has "corpses" (from their looks alone), each member "corpse_view" (its look went without alive and came back),
    and the rest is built from alive_only(looks).
    -> {"ok", "failed", "members", "mobs"} (+ "corpses"): the body of the shared record."""
    raw = looks
    if corpses is not None:
        looks = {n: alive_only(lk) for n, lk in looks.items()}
    mobs = merge_mobs(members, looks, keep_npcs)
    seen = party_sightings(members, looks, read_ts)
    out, ok, failed = {}, [], []
    for name, m in members.items():
        lk = looks.get(name)
        st = statuses.get(name) if isinstance(statuses.get(name), dict) else None
        age = status_ages.get(name)
        rec = dict.fromkeys(MEMBER_KEYS)
        rec.update(server=m["server"], id=m["id"], error=look_error(lk), attackers=[],
                   status_age_s=round(age, 1) if age is not None else None)
        rec["ok"] = rec["error"] is None
        if rec["ok"]:
            ok.append(name)
            t = (read_ts or {}).get(name)
            rec["read_ts"] = round(t, 3) if isinstance(t, (int, float)) else None
            me = lk["self"]
            pos = xyz(me.get("pos"))
            pct = me.get("hp_pct")
            hp = me.get("hp") if isinstance(me.get("hp"), dict) else {}
            alive = pct > 0 if isinstance(pct, (int, float)) else None
            attackers = attackers_of(name, m, pos, mobs, st, age, keep_s)
            rec.update(level=me.get("level"), map=(st or {}).get("map"), zone=(st or {}).get("zone"), pos=pos,
                       hp={"cur": hp.get("cur"), "max": hp.get("max"), "pct": pct}, power=me.get("power"),
                       alive=alive, life=_life(alive, st), combat=bool(me.get("combat")),
                       attacked=bool(attackers), attackers=attackers, auras=_auras(st), hostile_aoe=hostile_aoe(lk),
                       flying=(bool(st.get("flying")) if isinstance(st, dict) and "flying" in st else None),
                       transport=_aboard(st), swimming=_swimming(st), breath=_breath(st), transports=transports_of(lk))
        else:
            failed.append(name)
        # what the others see of it (also when its own read failed): seen_by, target, its cast bar
        rec.update(seen_by=seen[name]["seen_by"], target=seen[name]["target"], cast=seen[name]["cast"],
                   cast_seen=seen[name]["cast_seen"], cast_idle_ts=seen[name]["cast_idle_ts"])
        out[name] = rec
    near = [mob for mob in mobs.values() if mob["distance"] is not None and mob["distance"] <= range_yd]
    near.sort(key=lambda mob: (mob["distance"], mob["id"]))
    body = {"ok": ok, "failed": failed, "members": out, "mobs": near}
    if corpses is not None:
        viewers = {n for n in corpses if n in out and out[n]["ok"]}
        for n, m in out.items():
            m["corpse_view"] = n in viewers
        body["corpses"] = corpses_of(members, {n: raw.get(n) for n in viewers}, statuses)
    return body
