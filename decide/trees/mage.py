"""Owenfrost (mage) decision tree: v2 of 决策树/Owenfrost-法师-决策树.md, part one (ported 2026-12-04 from the old
teamfight frost guard). One action a pass (since 2026-12-06 the guard may run a second pass and send a second one, decide/pairing.py).

  [A0] under water, 20 s of breath or less -> surface (breath.py; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  [B] out of combat                                -> a missing Frost Armor on itself, or Arcane Intellect on
                                                       Owenheal / Owenlight / itself (mana >= 70 %, not drinking;
                                                       2026-12-08) -> buff; else follow the main (within 5 yd)
  [C] in combat
      C0 casting (a cast bar is running)           -> nothing
      (C1, the fight-start back-off, was dropped 2026-12-04: user, v2 needs none)
      C2 保命: hp < 50 % (walking: < 60 %), out of Owenheal's 30 yd or sight
                                                    -> Frost Nova when a mob hits it in melee (next round: walk);
                                                       walk to a trail point 15-30 yd from Owenheal, clear of mobs,
                                                       none (the circle around Owenheal is gone): Frost Nova / Fire Blast
                                                       where it stands; Fire Blast while walking
      C3 后撤点视线 at the end of the walk-off (arrived and standing, 12 s, stuck) its own look shows neither the main
         nor a mob it fights, or in the next 4 s casts on that mob are refused for sight there in 2 rounds or 2 looks in
         a row show neither (Supervisor for the
         user 2026-12-08: "退开点必须能看见主力或目标，看不见就少退"): the spot is voided and it walks off less, to a
         walked point 5+ yd nearer where it cast Frost Nova than that spot, by a straight walk 12+ yd clear of the mobs
         fighting there (no 15 yd minimum from
         Owenheal, 8 yd while a mob is on the mage); none: fight on from there
      C3 group mode: 2+ enemies (its own sheep counts)
         群控  2+ mobs within 10 yd of it, none on the main, no idle mob within 12 yd -> Frost Nova, then walk off
               (a walked point 15-30 yd from Owenheal; near a place with sight to the main / its target first)
         续羊  its sheep in its last 3 s -> Polymorph it again (the mark is extended the same round)
      C3 解救 a mob hits Owenheal and it is not the tank's lock (focus mark): nuke it at once (no threat wait, no
         sheep; sheep / gouged ones left out, stunned ones hit). User 2026-12-04: "打治疗的怪，如果是tank主抗的，tank
         自己抢回来，否则，让法师攻击"; "不需要等怪的目标是tank再开火，就是要解救heal的"
      C3 group mode, control and AoE:
         控制  sheep a mob nobody in the party attacks and that is not on Owenheal (mage's attacker > most hp); a pack
               of 4+ around the main: only one outside it
         群攻  Flamestrike on the centre of the pack around the main (2+ mobs, 2+ of them on the main 3 s, no sheep /
               gouged / idle mob within 11 yd, hp >= 70 %, mana >= 35 %, 8 s apart)
      C4 逃跑 a fleeing mob (shared.fleeing: <= 30 % hp, no target, running from the party; user 2026-12-05 "对于有其他
         怪的情况，只能让远程攻击"): Fire Blast > Frostbolt > Fireball from where it stands, never a walk toward it;
         one no melee chases (a mob ahead of it) first
      C4 高输出 on the main's target (tank: once it held it 2 s), best damage per second first; blocked sight twice:
         walk to a spot that sees it; all out of range: step in to 28 yd (a clear spot only)
      C6 otherwise                                  -> nothing
      (C5, the old rescue only when C4 could not hit, is gone: the rescue above replaced it.)

One action a round (user rule): where v2 says "同轮附带" (Frost Nova and a move, a move and Fire Blast), the move is
sent again only every 3 s and the rounds in between cast the instant; after Frost Nova the next round walks.
Spell numbers (damage, cast time, sheep time, radius) come from decide/skills/Owenfrost.json; Owenfrost publishes its
sheep in data/marks (decide/marks.py) so nobody hits them.

Sheep marks (2026-12-04, reviews/review-trees-20261204.md issues 1, 10, 11):
  - the round a Polymorph is chosen, its mark goes out "pending" (until = now + cast + SHEEP_PENDING_S): the runner
    publishes marks before it executes, so the teammates keep off it from the next round; accepted -> the full time
    from the end of the cast (t + cast + duration); refused -> withdrawn
  - a refresh extends the mark the round it is due (above the tank's 2 s re-engage window), even if that round waits
  - woken: from the end of the cast (plus SHEEP_LAND_S) the mob counts as awake when its hp is below the hp at the
    cast, it casts, or it runs (>= SHEEP_AWAKE_YD_S); then the mark is withdrawn (broken_at)
  - out of every look: kept to its end; while it is kept no second sheep (one Polymorph at a time)
  - a cast bar that would end inside the refresh window is not started (instants only)
Other fixes that day: no cast in the global cooldown (issue 4, shared.no_cast_in_gcd); step-in, survive and walk-off
spots from shared.clear_spot / spot_ok, no spot -> no walk (issue 5); no Frost Nova with an idle mob within its
radius + 2 yd (issue 6); walk_off / save / save_void (since 2026-12-08 walk_off_go too) forgotten when a fight starts or
ends (issue 20); no Polymorph or
Flamestrike while walking, a due refresh stops the walk first."""
import math

from decide.tree import HOLD, Group, Rule
from . import breath
from . import shared as S
from . import realspots as RS
from . import spotlog
from .shared import dist, go, top

SELF, TANK, HEALER = "Owenfrost", "Owentank", "Owenheal"
POLY, NOVA, BLAST, FLAMESTRIKE = "Polymorph", "Frost Nova", "Fire Blast", "Flamestrike"
# buffs out of combat (Supervisor for the user 2026-12-08, audit M1): only missing ones, never a refresh
ARCANE_INTELLECT, FROST_ARMOR = "Arcane Intellect", "Frost Armor"
SELF_BUFFS = (FROST_ARMOR,)                              # range 0: on itself, no target (shared.self_buff_todo)
PARTY_BUFFS = ((HEALER, ARCANE_INTELLECT), ("Owenlight", ARCANE_INTELLECT), (SELF, ARCANE_INTELLECT))  # the mana users
BUFF_MANA = 70                                           # mana % at least (Arcane Intellect rank 2: 185 of ~1476)
GCD_S = S.GCD_S
ASSIST_HOLD_S = 2.0
THREAT_FORGET_S = 30.0
MAX_SHEEP, MIN_FIGHTING_FOR_SHEEP = 1, 2
SHEEP_DEFAULT_S, RESHEEP_GAP_S, RESHEEP_LEFT_S, SHEEP_LOS_SKIP_S = 20.0, 6.0, 3.0, 6.0
NO_SHEEP_NAME_AFTER = 2   # Polymorph refused "invalid target" / "immune" this often on mobs of one name: not that kind
SHEEP_PENDING_S = 1.0        # a chosen Polymorph's mark: until the end of its cast + this, until the server accepts it
SHEEP_REFRESH_HOLD_S = 2.0   # a due refresh keeps the mark this much above the end of its cast (tank re-engages at 2 s)
SHEEP_LAND_S = 0.5           # break checks start this long after the cast ends
SHEEP_AWAKE_YD_S = 4.0       # a sheep wanders; a mob running this fast is awake
SURVIVE_HP, SURVIVE_EXIT_HP = 50, 60
SAVE_MIN_YD, SAVE_MAX_YD, SAVE_FIGHT_CLEAR_YD, SAVE_IDLE_CLEAR_YD = 15.0, 30.0, 12.0, 15.0
SAVE_VOID_YD = 4.0
# the walk-off spot must see the main or its target (Supervisor for the user 2026-12-08: "退开点必须能看见主力或目标，看不见就
# 少退"; live 10:42:37 Shadowfang Keep: arrived 24.7 yd off, saw nothing, 13 casts refused for sight in 15 s): reached
# without sight -> voided, the next one at least WALK_OFF_LESS_YD nearer where it cast Frost Nova than the voided one
# (never past that spot; WALK_OFF_LESS_MIN_YD from Owenheal while a mob is on the mage); a walked point within
# WALK_OFF_SEEN_YD of a place known to see (where it saw on this walk-off, where a teammate who sees stands) ranks first;
# the last WALK_OFF_SEEN_MAX places it saw from are kept. Judged where it stands: within WALK_OFF_THERE_YD of the spot
# or still, at most WALK_OFF_SETTLE_S after walk_state's "arrived"; seen there, it is watched WALK_OFF_WATCH_S more:
# casts on its target refused for sight in LOS_FAILS rounds count as not seen (review-mage-walkoff-sight items 3, 4),
# and so do WALK_OFF_BLIND_ROUNDS rounds in a row whose look shows neither the main nor a mob it fights at that
# moment (the tank's new target after a switch; one such round is a flicker: follow-up review item 1, 5 of 23
# arrivals that day switched target within 4.5 s). The walk off less never crosses the fight: its straight walk keeps
# SAVE_FIGHT_CLEAR_YD from every mob fighting the party that it stands that far from (follow-up review item 2)
WALK_OFF_LESS_YD, WALK_OFF_SEEN_YD, WALK_OFF_SEEN_MAX, WALK_OFF_LESS_MIN_YD = 5.0, 3.0, 20, 8.0
WALK_OFF_THERE_YD, WALK_OFF_SETTLE_S, WALK_OFF_WATCH_S, WALK_OFF_BLIND_ROUNDS = 1.0, 2.0, 4.0, 2
NOVA_YD, NOVA_CC_CLEAR_YD = 10.0, 12.0
GROUP_MIN = 2
PACK_FROM_MAIN_YD, PACK_RADIUS_YD, PACK_CLEAR_YD, PACK_SHEEP_LIMIT = 10.0, 8.0, 11.0, 4
FS_MIN_PACK, FS_MIN_ON_MAIN, FS_ON_MAIN_S, FS_HP, FS_MANA, FS_EVERY_S = 2, 2, 3.0, 70, 35, 8.0
APPROACH_YD, APPROACH_MOB_GAP_YD = 28.0, 12.0
LOS_FAILS, LOS_WINDOW_S, LOS_MIN_YD, LOS_MAX_YD, LOS_FIGHT_CLEAR_YD = 2, 8.0, 12.0, 28.0, 8.0

# built-in numbers, used only when decide/skills/Owenfrost.json lacks them (classic 1.12)
DAMAGE = {"Fireball": {1: 18, 2: 41, 3: 69, 4: 111, 5: 163, 6: 216, 7: 272, 8: 335},
          "Frostbolt": {1: 19, 2: 33, 3: 54, 4: 78, 5: 104, 6: 130, 7: 162},
          "Fire Blast": {1: 28, 2: 64, 3: 85, 4: 117, 5: 151}, "Scorch": {1: 62, 2: 85, 3: 109}}
CAST_S = {"Fireball": {1: 1.5, 2: 2.0, 3: 2.5, 4: 3.0, 5: 3.5}, "Frostbolt": {1: 1.5, 2: 1.8, 3: 2.2, 4: 2.6, 5: 3.0},
          "Fire Blast": 0.0, "Scorch": 1.5, "Polymorph": 1.5, "Flamestrike": 3.0, "Frost Nova": 0.0}


def _at_rank(table, rank):
    if isinstance(table, (int, float)):
        return float(table)
    lower = [k for k in table if k <= rank]
    return float(table[max(lower)]) if lower else None


# ---------- spell numbers ----------
def cast_time(c, entry):
    """Cast seconds at the entry's own rank: the skill file's cast_s, else built in, else 0 (instant)."""
    name, rank = (entry or {}).get("name"), S.rank_no(entry)
    v = S.rank_table(c, entry, "cast_s")
    if v is not None:
        return float(v)
    t = CAST_S.get(name)
    return (_at_rank(t, rank) or 0.0) if t is not None else 0.0


def nukes(c):
    """[(damage per second, damage, spellbook entry, cast s)] of the nukes it knows, best first. A nuke = an enabled
    skill with use "nuke" and a damage table in the skill file (built in: DAMAGE)."""
    names = [n for n, e in (c.skills.get("skills") or {}).items()
             if e.get("use") == "nuke" and e.get("enabled", True) and isinstance(e.get("damage"), dict)] or list(DAMAGE)
    out = []
    for n in names:
        s = c.spell(n)
        if not s:
            continue
        dmg = c.skill_value(n, "damage")
        if dmg is None:
            dmg = _at_rank(DAMAGE.get(n, {}), S.rank_no(s)) or 0.0
        cs = cast_time(c, s)
        out.append((dmg / max(cs, GCD_S), float(dmg), s, cs))
    out.sort(key=lambda x: (-x[0], -x[1]))
    return out


def sheep_secs(c):
    v = c.skill_value(POLY, "duration_s")
    return float(v) if v else SHEEP_DEFAULT_S


# ---------- what the rules look at ----------
def own_sheep(c):
    """{mob id: mark until} of its own sheep, pending ones included (one Polymorph at a time)."""
    return {k: t for k, t in (c.memory.get("sheep") or {}).items() if t > c.now}


def sheep_info(c):
    return c.memory.setdefault("sheep_info", {})


def controlled(c):
    """Mob ids under crowd control: anyone's sheep, gouge or stun marks, and its own sheep."""
    return c.marked("sheep", "gouge", "stun") | set(own_sheep(c))


def asleep(c):
    """Mob ids that damage would wake: sheep and gouged mobs."""
    return c.marked("sheep", "gouge") | set(own_sheep(c))


def fighting(c):
    """Mobs fighting the party, crowd-controlled ones left out (a sheep keeps its last victim as target)."""
    ctl = controlled(c)
    return [x for x in c.mobs if x.get("attacking") and x["id"] not in ctl and x.get("pos")]


def member_id(c, name):
    return (c.members.get(name) or {}).get("id")


def target_of(c, name):
    return ((c.collected.get(name) or {}).get("target") or {}).get("id")


def mob(c, mid):
    return next((x for x in c.mobs if x["id"] == mid), None)


def attacked_by_party(c):
    """被我方攻击: a living member's target, the tank's lock (focus mark), a DoT on it (dot mark), its own target."""
    ids = {target_of(c, n) for n, i in c.members.items() if i["state"] == "alive"} - {None}
    ids |= c.marked("focus", "dot")
    if c.flags.get("tgt"):
        ids.add(c.flags["tgt"]["id"])
    return ids


def held_sheep(c):
    """{mob id: real until} of its own sheep the server accepted (a due refresh's extension left out)."""
    info = sheep_info(c)
    return {k: info[k].get("held_until", t) for k, t in own_sheep(c).items() if (info.get(k) or {}).get("accepted")}


def refresh_wanted(c, k):
    """Another mob still fights the party: the sheep k is worth keeping."""
    return any(o["id"] != k for o in fighting(c))


def bar_blocked(c, cs):
    """A cast bar of cs seconds would end inside a sheep's refresh window: not started (issue 10)."""
    return cs > 0 and any(until - c.now <= RESHEEP_LEFT_S + cs and refresh_wanted(c, k)
                          for k, until in held_sheep(c).items())


def on_me(c):
    """A mob fighting the party that hits the mage itself (a sheep / gouged one left out): the lowest hp, then the
    nearest. pick_target takes it while the tank has no target that fights the party. Live 2026-12-06 15:33:14-32
    (Blackfathom Deeps): the tank's lock had died and it waited for the next one to come (dungeon rule), a Fallenroot
    Shadowstalker beat Owenfrost from 28 % to dead and the mage held C6_nothing (tank_target_not_fighting) for 18 s.
    It is on the mage already: hitting it takes no threat away from the tank."""
    me_id, sleep = c.my["id"], asleep(c)
    on = [x for x in c.mobs if (x.get("target") or {}).get("id") == me_id and x.get("attacking")
          and x["id"] not in sleep and x.get("pos")]
    return min(on, key=lambda x: (x.get("hp_pct") if x.get("hp_pct") is not None else 100,
                                  dist(x["pos"], c.my["pos"]), x["id"])) if on else None


def pick_target(c):
    """[C4] whom to hit: the main's target while it fights the party; the main is the tank and that target is no good:
    the mob on the mage itself (on_me), else nothing; the main is not the tank and that target is no good: its own
    pick (its last one while it fights, else the mob on Owenheal, else the nearest fighting).
    -> (mob or None, why it cannot be hit now or None)."""
    main = c.main
    if not main:
        return None, "no_main"
    mt = mob(c, target_of(c, main["name"]))
    if mt and mt.get("attacking"):
        tgt = mt
    elif main["name"] == TANK:
        tgt = on_me(c)   # the tank has nothing fighting the party: only the mob on the mage itself
        if not tgt:
            return None, "tank_target_not_fighting"
    else:
        fight = [x for x in c.mobs if x.get("attacking") and x["id"] not in asleep(c) and x.get("pos")]
        cur = next((x for x in fight if x["id"] == c.memory.get("own_target")), None)
        healer = member_id(c, HEALER)
        tgt = cur or (min(fight, key=lambda x: ((x.get("target") or {}).get("id") != healer,
                                                 dist(x["pos"], c.my["pos"]), x["id"])) if fight else None)
        if tgt:
            c.memory["own_target"] = tgt["id"]
    if not tgt:
        return None, "idle"
    c.flags["tgt"] = tgt
    if tgt["id"] in asleep(c):
        return tgt, "target_controlled"
    if main["name"] == TANK and mt is tgt:
        held = c.memory.setdefault("threat_held", {})
        first = held.get(tgt["id"], (c.now, c.now))[0]
        held[tgt["id"]] = (first, c.now)
        if c.now - first < ASSIST_HOLD_S:
            return tgt, "wait_threat"
    return tgt, None


def pack(c):
    """(centre [x, y, z], [mobs within PACK_RADIUS_YD of it]) of the mobs fighting near the main; (None, [])."""
    if not c.main or not c.main.get("pos"):
        return None, []
    fight = fighting(c)
    near = [x for x in fight if dist(x["pos"], c.main["pos"]) <= PACK_FROM_MAIN_YD]
    if not near:
        return None, []
    z = c.main["pos"][2] if c.main["pos"][2] is not None else near[0]["pos"][2]
    ctr = [sum(x["pos"][0] for x in near) / len(near), sum(x["pos"][1] for x in near) / len(near), z]
    return ctr, [x for x in fight if dist(x["pos"], ctr) <= PACK_RADIUS_YD]


def heal_anchor(c):
    """[C2] whom to walk toward: Owenheal alive, else the main. -> (name, pos, seen: its own look shows it / None)."""
    h = c.members.get(HEALER)
    name = HEALER if h and h["state"] == "alive" and h["pos"] else (c.main["name"] if c.main else None)
    if not name or name == SELF:
        return None, None, None
    pos = c.members[name]["pos"]
    sb = (c.collected.get(name) or {}).get("seen_by")
    return name, pos, (None if sb is None else SELF in sb)


def fight_targets(c):
    """The mobs it fights now: its target (flags["tgt"], set in prepare) and the mob on Owenheal it would rescue
    (rescue_target; review-mage-walkoff-sight item 8)."""
    out = []
    for x in (c.flags.get("tgt"), rescue_target(c)):
        if x is not None and all(x["id"] != y["id"] for y in out):
            out.append(x)
    return out


def refused_since(c, mid, since):
    """Rounds since `since` in which a cast on mob `mid` was refused for sight (memory["los"], shared.learn_common)."""
    return len({t for t in (c.memory.get("los") or {}).get(mid, []) if t >= since})


def sight_now(c, since=None):
    """What its own look shows from where it stands (the collector's seen_by; look is line-of-sight filtered, no tool
    tells sight from a point it does not stand on): "main" (the main), "target" (a mob it fights now, fight_targets:
    after a target switch the new one), "refused" (only mobs whose casts were refused for sight in LOS_FAILS rounds
    since `since`: the server's answer from this spot, review item 4; the main in view wins over refusals), "blind"
    (neither), None (the record says nothing about any of them)."""
    known, refused = False, False
    main = c.main
    if main and main["name"] != c.name:
        sb = (c.collected.get(main["name"]) or {}).get("seen_by")
        if sb is not None:
            if c.name in sb:
                return "main"
            known = True
    for x in fight_targets(c):
        if x.get("seen_by") is None:
            continue
        known = True
        if c.name in x["seen_by"]:
            if since is not None and refused_since(c, x["id"], since) >= LOS_FAILS:
                refused = True
                continue
            return "target"
    return "refused" if refused else "blind" if known else None


def sees_fight(c, since=None):
    """Does it see the main or a mob it fights (fight_targets) from where it stands (sight_now)? True / False; None
    when the record says nothing about any of them."""
    s = sight_now(c, since)
    return None if s is None else s in ("main", "target")


def sight_hints(c, seen=()):
    """Places known to see the main or a mob it fights, for ranking the walk-off spots (a hint, not proof: 2026-12-04 a
    cast failed for sight on a mob its look showed): `seen` (where it stood on this walk-off while its own look showed
    one of them: the Frost Nova spot and the way, walk_off_track), and where a living teammate stands whose look shows
    the main or one of those mobs now. Only a rank: the spots themselves stay walked points."""
    out = [list(p) for p in seen]
    main = c.main
    msb = set((c.collected.get(main["name"]) or {}).get("seen_by") or []) if main else set()
    tsb = set()
    for x in fight_targets(c):
        tsb |= set(x.get("seen_by") or {})
    for n, i in c.members.items():
        if n != c.name and isinstance(i, dict) and i.get("state") == "alive" and i.get("pos") and (n in msb or n in tsb):
            out.append(list(i["pos"]))
    return out


def walk_off_track(c):
    """prepare, after pick_target: on a walk-off (memory walk_off_go) the place where it stands joins
    walk_off_go["seen"] when its own look shows the main or a mob it fights (the walk off less ranks points near it
    first); the last WALK_OFF_SEEN_MAX are kept."""
    wo = c.memory.get("walk_off_go")
    if not wo or sees_fight(c) is not True:
        return
    seen, here = wo.setdefault("seen", []), list(c.my["pos"])
    if not seen or dist(seen[-1], here) > 1.0:
        seen.append(here)
        del seen[:-WALK_OFF_SEEN_MAX]


def walk_off_end(c):
    """prepare, after walk_state: forget the walk-off (memory walk_off_go) once it is no longer this character's walk,
    so it is never judged later from somewhere else (review-mage-walkoff-sight item 1: a travel hold's follow leaves
    memory["move"] as it was, and 12 s later walk_state's timeout read as the end of the walk-off, 48 yd off): a
    travel hold takes the rounds (T_travel: its follow does not touch memory["move"]), another move heads elsewhere
    (survive, step in, C4_los, a stop, surfacing, R_retreat's walk), or, before it was judged, no move goes on and
    walk_state did not end this one (refused). Taken over during the watch after a cast was refused for sight there
    (C4_los walks off on the first such round, before the watch counts two; follow-up review item 3): the spot is
    voided first, unless its look shows the main. A travel hold ends the tracked spot's positioning log too (its
    follow leaves memory["move"] as it was: else "arrived (timeout)" 12 s later, 50 yd off; follow-up item 5d)."""
    wo = c.memory.get("walk_off_go")
    if not wo:
        return
    mv = c.memory.get("move")
    hold = S.travel_hold(c)
    if not (hold or (mv is not None and dist(mv["to"], wo["to"]) > S.MOVE_SAME_YD)
            or (mv is None and wo.get("judged_t") is None and walk_end(c, wo["to"], wo["t0"]) is None)):
        return
    c.memory.pop("walk_off_go", None)
    since = wo.get("judged_t")
    if since is not None and not wo.get("voided") and sight_now(c) != "main" \
            and any(refused_since(c, mid, since) for mid in (c.memory.get("los") or {})):
        c.memory.setdefault("save_void", []).append(list(wo["to"]))
        spotlog.void(c, "C3_walk_off", wo["to"], "casts refused for sight there")
    if hold:
        spotlog.end(c, "C3_walk_off", wo["to"], "travel hold")


def save_point(c, anchor, less=None, hints=None):
    """A WALKED point, its own trail or a teammate's (realspots.RETREAT; user 2026-12-04 "后退只能用走过的，队友的也算"),
    SAVE_MIN_YD-SAVE_MAX_YD from the anchor, not voided, clear of mobs, reached by a clear walk (shared.spot_ok), not on
    another floor; the shortest walk -> (point, "own" / "trail"); none -> (None, None): no walk (no computed fallback:
    the circle around Owenheal is gone). flags["save_cands"]: the candidate counts for the positioning log.
    The walk-off (C3) only: less = {"from": where it cast Frost Nova, "yd", "lo"}: only points at most yd from there
    ("not_less") and reached by a straight walk that keeps SAVE_FIGHT_CLEAR_YD from every mob fighting the party it
    stands that far from now ("path_fight": the way through the fight; the ones already near it do not count, it is
    next to them anyway; follow-up review item 2: the old "no farther to walk to than the Frost Nova spot" dropped
    ~60 % of a ring, both sides included), lo-SAVE_MAX_YD from the anchor ("anchor_near" / "anchor_out"; no 15 yd
    minimum: Owenheal often stands at the Frost Nova spot and would leave nothing to walk off less to); hints = places
    known to see the main / its targets (sight_hints): a point within WALK_OFF_SEEN_YD of one ranks first, then the
    shortest walk (cands["sight_hint"]: how many qualified)."""
    spots, here = S.mob_spots(c), c.my["pos"]
    void = c.memory.get("save_void") or []
    hinted = [0]
    far_fight = [p for _k, p in spots[0] if dist(p, here) >= SAVE_FIGHT_CLEAR_YD] if less is not None else []

    def near_hint(pos):
        return any(dist(pos, h) <= WALK_OFF_SEEN_YD for h in hints or ())

    def test(pt):
        pos = pt["pos"]
        d = dist(pos, anchor)
        if less is None and not SAVE_MIN_YD <= d <= SAVE_MAX_YD:
            return "anchor_range"
        if less is not None:
            if d > SAVE_MAX_YD:
                return "anchor_out"
            if d < less["lo"]:
                return "anchor_near"
            if dist(pos, less["from"]) > less["yd"]:
                return "not_less"
            if any(S.seg_dist(p, here, pos) < SAVE_FIGHT_CLEAR_YD for p in far_fight):
                return "path_fight"
        if any(dist(pos, v) < SAVE_VOID_YD for v in void):
            return "void"
        if RS.other_level(pos, here, anchor):
            return "other_level"
        bad = S.spot_ok(c, pos, spots=spots, fight_yd=SAVE_FIGHT_CLEAR_YD, idle_yd=SAVE_IDLE_CLEAR_YD)
        if bad is None and near_hint(pos):
            hinted[0] += 1
        return bad

    rank = (lambda p: 0 if near_hint(p["pos"]) else 1) if hints else None
    best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), test, rank=rank)
    if best and best["source"] == "own":
        cands["trail_n"] = best["n"]
    if hints is not None:
        cands["sight_hint"] = hinted[0]
    c.flags["save_cands"] = cands
    return (best["pos"], best["source"]) if best else (None, None)


def nova_ok(c, need_on_me):
    s = top(c, NOVA)
    if not s:
        return False
    ctl = controlled(c)
    if any(x["id"] in ctl and dist(x["pos"], c.my["pos"]) < NOVA_CC_CLEAR_YD for x in c.mobs if x.get("pos")):
        return False
    if S.idle_near(c, c.my["pos"], float(S.rank_table(c, s, "radius_yd") or NOVA_YD)):
        return False  # issue 6: it would pull them
    me_id = c.my["id"]
    return not need_on_me or any((x.get("target") or {}).get("id") == me_id and dist(x["pos"], c.my["pos"]) <= NOVA_YD
                                 for x in c.mobs if x.get("pos"))


# ---------- actions ----------
def cast(spell, target=None, fallback=(), why=None, pos=None):
    a = {"do": "cast", "spell": spell["id"]}
    if pos is not None:
        a["target_pos"] = [round(float(v), 2) for v in pos]
    elif target is not None:
        a["target"] = target
    fb = [{"spell": s["id"], **({"target": target} if target is not None else {})} for s in fallback]
    if fb:
        a["fallback"] = fb
    if why:
        a["why"] = why
    return a


def step_in_spot(c, x):
    """Out of range of x: a REAL point (realspots: its own trail, the others' trails, where they stand; user
    2026-12-04 "优先用真实的点位，不要自己算") LOS_MIN_YD-APPROACH_YD from x (never in its melee), clear of the other mobs
    (shared.spot_ok), not where it stands, not on another floor; the shortest walk. None: no walk.
    flags["walk_cands"]: counts for the positioning log."""
    spots, here = S.mob_spots(c), c.my["pos"]

    def test(pt):
        pos = pt["pos"]
        if dist(pos, x["pos"]) > APPROACH_YD:
            return "far_from_target"
        if dist(pos, x["pos"]) < LOS_MIN_YD:
            return "near_target"  # review-real-points item 3: not into its melee (the tank's spot is a real point)
        if dist(pos, here) <= S.ARRIVE_YD:
            return "here"
        if RS.other_level(pos, here, x["pos"]):
            return "other_level"
        return S.spot_ok(c, pos, spots=spots, fight_yd=APPROACH_MOB_GAP_YD, idle_yd=SAVE_IDLE_CLEAR_YD, skip={x["id"]})

    best, c.flags["walk_cands"] = RS.choose(c, RS.gather(c, RS.ANY), test)
    return best["pos"] if best else None


def hit(c, x, why, hold=True):
    """[D] the best ready nuke on x (damage per second; no cast bar while walking or when it would end inside a
    sheep's refresh window); all out of range: step in to a clear spot (none: no walk). Nothing to do: HOLD, or None
    with hold=False (the next rule may act)."""
    d = dist(c.my["pos"], x["pos"])
    usable, skipped = [], []
    for _dps, _dmg, s, cs in nukes(c):
        if not c.ready(s["name"]):
            skipped.append(f"{s['name']}:not_ready")
        elif d > float(s.get("range") or 30):
            skipped.append(f"{s['name']}:range")
        elif cs > 0 and c.flags.get("walking"):
            skipped.append(f"{s['name']}:walking")
        elif bar_blocked(c, cs):
            skipped.append(f"{s['name']}:sheep_refresh")
        else:
            usable.append(s)
    nothing = HOLD if hold else None
    if usable:
        return cast(usable[0], x["id"], usable[1:], why=f"{why} {x['name']}")
    if skipped and all(k.endswith(":range") for k in skipped):
        spot = step_in_spot(c, x)
        rule = "C3_rescue/step_in" if str(why).startswith("rescue") else "C4_step_in"  # review: name the caller
        if spot is None:
            spotlog.none(c, rule, c.flags.get("walk_cands"), "no walk", why=f"{why} {x['name']}: out of range")
            return nothing  # no clear real point in reach of it: no walk (issue 5)
        spotlog.pick(c, rule, spot, RS.source(c.flags["walk_cands"]), why=f"{why} {x['name']}: out of range",
                     cands=c.flags["walk_cands"], target=spotlog.mob_ref(c, x, spot))
        return go(c, spot, f"{why}: step in") or nothing
    return nothing


# ---------- sheep marks ----------
def publish_sheep(c):
    c.memory.setdefault("marks", {})["sheep"] = dict(own_sheep(c))  # data/marks: nobody hits them


def drop_sheep(c, k, broke=None):
    c.memory.setdefault("sheep", {}).pop(k, None)
    sheep_info(c).pop(k, None)
    if broke:
        c.memory.setdefault("broken_at", {})[k] = c.now
        c.memory["broke_why"] = {"id": k, "why": broke, "t": c.now}


def pending_sheep(c, k, entry):
    """The round a Polymorph on k is chosen (issue 1): its mark goes out at once. A new sheep: until the end of the cast
    + SHEEP_PENDING_S, hp baseline taken now. A refresh of a held sheep: the mark kept SHEEP_REFRESH_HOLD_S above the
    end of the cast, at most that much past its real end (issue 10)."""
    sheep, info, now = c.memory.setdefault("sheep", {}), sheep_info(c), c.now
    cs = cast_time(c, entry)
    i = info.get(k)
    if i and i.get("accepted") and sheep.get(k, 0) > now:
        real = i.get("held_until", sheep[k])
        i["held_until"] = real
        sheep[k] = max(sheep[k], min(now, real) + cs + SHEEP_PENDING_S + SHEEP_REFRESH_HOLD_S)
    else:
        x = mob(c, k) or {}
        sheep[k] = now + cs + SHEEP_PENDING_S
        info[k] = {"t0": now, "hp0": x.get("hp_pct"), "accepted": False, "landed_t": now + cs, "pos": None}
    publish_sheep(c)


def sheep_pick(rule):
    """Outermost wrapper of the new-sheep rule: when the round's action is a Polymorph, its pending mark goes out."""
    def wrapped(c):
        act = rule(c)
        if isinstance(act, dict) and act.get("do") == "cast" and act.get("target") is not None:
            s = c.spell(act.get("spell"))
            if s and s.get("name") == POLY:
                pending_sheep(c, str(act["target"]), s)
        return act
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped


def sheep_update(c):
    """Every pass: expired sheep dropped; one out of every look kept to its end (issue 11); one that landed (cast end +
    SHEEP_LAND_S) and lost hp since the cast, casts, or runs counts as woken: mark withdrawn (issue 1)."""
    now, sheep, info = c.now, c.memory.setdefault("sheep", {}), sheep_info(c)
    seen = {x["id"]: x for x in c.mobs}
    for k, until in list(sheep.items()):
        i = info.setdefault(k, {"accepted": True, "landed_t": now - SHEEP_LAND_S, "hp0": None, "pos": None})
        if until <= now:
            drop_sheep(c, k)
            continue
        x = seen.get(k)
        if x is None:
            continue  # behind a pillar: kept to its end, and no second sheep meanwhile
        if not i.get("accepted") or now < i["landed_t"] + SHEEP_LAND_S:
            i["pos"] = None  # not landed yet: movement before it does not count
            # nor does damage taken during the cast bar: the baseline is the last read before it landed (fix-round
            # review item 4: a hit during the 1.5 s bar read as a broken sheep, and the mage sheeped a second mob)
            i["hp0"] = x.get("hp_pct")
            continue
        hp = x.get("hp_pct")
        if i.get("hp0") is None:
            i["hp0"] = hp
        woke = None
        if hp is not None and i["hp0"] is not None and hp < i["hp0"]:
            woke = "hp"
        elif x.get("cast"):
            woke = "casting"
        elif i.get("pos") and x.get("pos") and now - i["pos_t"] >= 0.5 \
                and dist(i["pos"], x["pos"]) / (now - i["pos_t"]) >= SHEEP_AWAKE_YD_S:
            woke = "running"
        if woke:
            drop_sheep(c, k, woke)
            continue
        i["pos"], i["pos_t"] = x.get("pos"), now
    publish_sheep(c)


# ---------- prepare / learn ----------
def prepare(c):
    m, now = c.memory, c.now
    if c.last and c.last.get("t") != m.get("last_t"):
        m["last_t"] = c.last.get("t")
        learn(c, c.last)
    S.drop_dead(c)
    S.fleeing(c)  # every pass, so the mobs' tracks have no gaps
    _f, started, ended = S.fight_clock(c)
    if started or ended:
        for k in ("walk_off", "walk_off_go", "save", "save_void"):  # issue 20: nothing of the last fight carries over
            m.pop(k, None)
    S.walk_state(c)
    walk_off_end(c)  # the walk-off is over once another walk / a follow / a travel hold or retreat takes over
    sheep_update(c)
    # mobs on the main: since when (Flamestrike waits for the tank)
    on = m.setdefault("on_main", {})
    hitting = {x["id"] for x in c.mobs if c.main and x.get("attacking") == c.main["name"]}
    for k in [k for k in on if k not in hitting]:
        del on[k]
    for k in hitting:
        on.setdefault(k, now)
    held = m.setdefault("threat_held", {})
    for k in [k for k, (_, seen) in held.items() if now - seen > THREAT_FORGET_S]:
        del held[k]
    c.flags["tgt_hold"] = None
    tgt, hold = pick_target(c) if c.flags.get("fight") else (None, "idle")
    c.flags["tgt"], c.flags["tgt_hold"] = tgt, hold
    walk_off_track(c)  # on a walk-off: the places it saw the main / its target from (after the target is known)
    S.party_buff_verify(c)  # did the Arcane Intellect it cast land (the member's next status read)
    for sp in SELF_BUFFS:
        S.self_buff_check(c, sp)
    spotlog.track(c, ended=ended)  # the positioning log, last: arrived / check / away / end (never raises)


def learn(c, last):
    do, ok, entry, tid, t, r = S.learn_common(c, last, lambda e: cast_time(c, e))
    m = c.memory
    if do != "cast":
        return
    name = entry.get("name")
    # the buffs: their landing checks (shared.party_buff_learn / self_buff_cast)
    S.party_buff_learn(c, ok, entry, tid, t, r, last.get("action"), {ARCANE_INTELLECT})
    if ok and name in SELF_BUFFS:
        S.self_buff_cast(c, name, t)
    if ok and name == POLY and tid:
        cs = cast_time(c, entry)
        i = sheep_info(c).setdefault(tid, {"t0": t, "hp0": None, "pos": None})
        until = t + cs + sheep_secs(c)
        m.setdefault("sheep", {})[tid] = until
        i.update(accepted=True, landed_t=t + cs, held_until=until)
    if ok and name == NOVA:
        m["walk_off"] = t
    if name == FLAMESTRIKE or any(tr.get("spell") == FLAMESTRIKE for tr in r.get("tried") or []):
        m["flamestrike_t"] = t  # cast, or refused (range / sight to the point): not again for FS_EVERY_S
    for tr in r.get("tried") or []:
        if tr.get("spell") != POLY or tr.get("ok") is not False or tr.get("why") == "transport":
            continue  # (a transport error: the server may have taken it, the pending mark runs out by itself)
        tgt = str(tr.get("target") or (last.get("action") or {}).get("target") or "")
        i = sheep_info(c).get(tgt)
        if i and i.get("accepted") and i.get("held_until"):
            m.setdefault("sheep", {})[tgt] = i["held_until"]  # a refused refresh: back to the real end
        else:
            m.setdefault("sheep", {}).pop(tgt, None)          # a refused new sheep: the pending mark goes
            sheep_info(c).pop(tgt, None)
        if "immune" in str(tr.get("error")).lower() or tr.get("detail") == "invalid":
            # this server answers Polymorph on a mob it cannot change (undead, golem, elemental) with "invalid target
            # for that spell", not "immune" (live 2026-12-06: 77 such refusals, up to 6 on one mob, 35 on Remote-
            # Controlled Golems): that mob is not tried again, and after NO_SHEEP_NAME_AFTER refusals no mob of that
            # name either (one refusal may be a mob that died just then)
            m.setdefault("immune", []).append(tgt)
            x = next((x for x in c.mobs if x["id"] == tgt), None)
            if x and x.get("name"):
                names = m.setdefault("no_sheep_names", {})
                names[x["name"]] = names.get(x["name"], 0) + 1
        elif tr.get("detail") == "sight":
            m.setdefault("sheep_los", {})[tgt] = t + SHEEP_LOS_SKIP_S
    publish_sheep(c)


# ---------- [C] rules ----------
def c2_survive(c):
    m, hp = c.memory, c.my["hp_pct"] if c.my["hp_pct"] is not None else 100
    sv = m.get("save")
    if hp >= (SURVIVE_EXIT_HP if sv else SURVIVE_HP):
        m.pop("save", None)
        return None
    name, anchor, seen = heal_anchor(c)
    if not anchor:
        m.pop("save", None)
        return None
    if sv:
        stuck = S.stuck_on(c, sv["to"])
        if dist(c.my["pos"], sv["to"]) > S.ARRIVE_YD and c.now - sv["t0"] <= S.WALK_MAX_S and not stuck:
            spotlog.resume(c, "C2_survive", sv["to"], name)
            act = go(c, sv["to"], f"survive: to {name}")
            if act:
                return act
            bl = blast(c)
            return bl or HOLD
        m.pop("save", None)
        if seen is False or stuck:
            m.setdefault("save_void", []).append(sv["to"])
            spotlog.void(c, "C2_survive", sv["to"], f"no line of sight to {name}" if seen is False else "walk stuck")
    if dist(c.my["pos"], anchor) <= SAVE_MAX_YD and seen is not False:
        return None  # in Owenheal's reach and sight: carry on
    if nova_ok(c, need_on_me=True) and not m.get("walk_off"):
        return cast(top(c, NOVA), why="survive: freeze the mob on me")
    m.pop("walk_off", None)
    to, how = save_point(c, anchor)
    why = (f"hp {hp}%, {name} {dist(c.my['pos'], anchor):.0f} yd away"
           + (", out of its sight" if seen is False else ""))
    if to is None:  # no clear spot (issue 5): stay, Frost Nova / Fire Blast from here, else carry on fighting
        nova = nova_ok(c, need_on_me=True)
        bl = None if nova else blast(c)
        spotlog.none(c, "C2_survive", c.flags.get("save_cands"),
                     "Frost Nova" if nova else "Fire Blast" if bl else "fight on from here", why=why, anchor=name)
        if nova:
            return cast(top(c, NOVA), why="survive: no clear spot, freeze the mob on me")
        return bl
    m["save"] = {"to": to, "t0": c.now, "how": how}
    spotlog.pick(c, "C2_survive", to, how, anchor=name, why=why, cands=c.flags.get("save_cands"))
    act = go(c, to, f"survive: to {name} ({how})")
    if act:
        return act
    if c.flags.get("stuck"):  # that walk was just found stuck: another point next time, fight from here now
        m.pop("save", None)
        m.setdefault("save_void", []).append(to)
        spotlog.void(c, "C2_survive", to, "walk stuck")
        return blast(c)
    return HOLD


def blast(c):
    """Fire Blast (instant) on the current target / the mob on Owenheal while walking, when in reach."""
    x = c.flags.get("tgt") if not c.flags.get("tgt_hold") else rescue_target(c)
    s = top(c, BLAST)
    if x and s and dist(c.my["pos"], x["pos"]) <= float(s.get("range") or 20):
        return cast(s, x["id"], why=f"walking: Fire Blast {x['name']}")
    return None


def group_mode(c):
    alive = {x["id"] for x in c.mobs}
    return len(fighting(c)) + sum(1 for k in own_sheep(c) if k in alive) >= GROUP_MIN


def c3_walk_off(c):
    """The round after a group Frost Nova: walk off (toward Owenheal, on the trail; a point near a place known to see
    the main or its target first; no clear spot: stay). memory walk_off_go: the walk-off C3_walk_off_sight checks."""
    if not c.memory.get("walk_off"):
        return None
    c.memory.pop("walk_off", None)
    name, anchor, _ = heal_anchor(c)
    if not anchor:
        return None
    to, how = save_point(c, anchor, hints=sight_hints(c))
    if to is None:
        spotlog.none(c, "C3_walk_off", c.flags.get("save_cands"), "stay", why="after Frost Nova", anchor=name)
        return None
    here = list(c.my["pos"])
    c.memory["walk_off_go"] = {"to": list(to), "t0": c.now, "from": here, "seen": [here] if sees_fight(c) else []}
    spotlog.pick(c, "C3_walk_off", to, how, anchor=name, why="after Frost Nova", cands=c.flags.get("save_cands"))
    return go(c, to, f"walk off after Frost Nova ({how})")


def walk_end(c, to, t0):
    """How the walk to `to` (picked at t0) ended: ("arrived" / "timeout", t) when walk_state judged it so after t0
    (memory move_done: within ARRIVE_YD, or WALK_MAX_S), ("stuck", t) when it found it stuck; None while it goes on."""
    if S.stuck_on(c, to):
        return "stuck", c.memory["move_stuck"]["t"]
    done = c.memory.get("move_done") or {}
    if done.get("t", -1e9) > t0 and done.get("to") is not None and dist(done["to"], to) <= S.MOVE_SAME_YD:
        return done.get("why") or "arrived", done["t"]
    return None


def settled(c, to):
    """It stands where it is judged: within WALK_OFF_THERE_YD of the spot, or it moved less than WALK_STILL_YD since the
    round before (walk_state's track). walk_state calls a walk arrived at ARRIVE_YD 3 yd, while the server still walks
    the last yards (review item 3: 15 of 41 arrivals that day were 1-3 yd off the point)."""
    if dist(c.my["pos"], to) <= WALK_OFF_THERE_YD:
        return True
    tr = c.memory.get("walk_track") or []
    return len(tr) >= 2 and dist(tr[-2][1], tr[-1][1]) < S.WALK_STILL_YD


def watch_there(c, wo):
    """The WALK_OFF_WATCH_S after it was judged to see from the walk-off spot, each round judged by what it should
    see at that moment (sight_now since the judgement: the main, or a mob it fights now, the tank's new target after a
    switch included) -> the void reason, or None (fine so far):
      "casts refused for sight there"   its look shows only mobs whose casts were refused for sight in LOS_FAILS
                                        rounds since (the main in view wins);
      "no sight to the main or its target there for 2 rounds"   WALK_OFF_BLIND_ROUNDS rounds in a row (wo["blind"]:
                                        their times, one per round, a second pass adds none) whose look shows
                                        neither; one such round is a flicker or a target switch and is judged again
                                        (follow-up review item 1: one round voided the spot "refused for sight" with no
                                        refusal at all). The record saying nothing (None) neither counts nor resets."""
    s = sight_now(c, since=wo["judged_t"])
    if s == "refused":
        return "casts refused for sight there"
    if s is None:
        return None
    if s != "blind":
        wo["blind"] = []
        return None
    blind = wo.setdefault("blind", [])
    if not blind or blind[-1] < c.now:
        blind.append(c.now)
    if len(blind) < WALK_OFF_BLIND_ROUNDS:
        return None
    return f"no sight to the main or its target there for {len(blind)} rounds"


def c3_walk_off_sight(c):
    """[C3] The walk-off spot must see the main or its target (Supervisor for the user 2026-12-08: "退开点必须能看见主力
    或目标，看不见就少退"). Live 2026-12-08 10:42 (Shadowfang Keep): Frost Nova, a walk-off 24.7 yd onto a tank trail
    point, there its look showed neither Owenheal nor the mobs: 13 casts refused "no line of sight" until the fight
    ended 15 s later, C4_los found no seer out of melee. Sight is known only where it stands (look), so it is judged at
    the end of the walk, like the healer's safe spot: arrived (once it stands: settled, at most WALK_OFF_SETTLE_S),
    12 s timeout, or stuck (the spot is voided "walk stuck" either way). Its own look shows the main or a mob it fights
    (or the record does not say) -> watched WALK_OFF_WATCH_S (watch_there): casts on that mob refused for sight in
    LOS_FAILS rounds, or WALK_OFF_BLIND_ROUNDS rounds in a row whose look shows neither the main nor a mob it fights
    then, count as not seen. Not seen -> the spot (and its 4 yd neighbours) is voided (save_void: the survive spots and the
    next walk-off of this fight skip it too) and it walks off less (walk_off_less). On the way: the rules below as
    before (prepare's walk_off_end forgets it when another walk, a follow, a travel hold or a retreat takes over)."""
    m = c.memory
    wo = m.get("walk_off_go")
    if not wo:
        return None
    to = wo["to"]
    if wo.get("judged_t") is not None:  # it saw from there: watched WALK_OFF_WATCH_S (review item 4, follow-up item 1)
        if c.now - wo["judged_t"] > WALK_OFF_WATCH_S:
            m.pop("walk_off_go", None)
            return None
        why = watch_there(c, wo)
        if why is None:
            return None
        m.pop("walk_off_go", None)
        return walk_off_less(c, wo, why)
    end = walk_end(c, to, wo["t0"])
    if end is None:
        return None  # still on the way: the rules below as before
    how, t_end = end
    if how == "arrived" and not settled(c, to) and c.now - t_end < WALK_OFF_SETTLE_S:
        return None  # the last yards: judged where it stops
    if how == "stuck" and not wo.get("voided"):
        m.setdefault("save_void", []).append(list(to))  # it cannot get there: never again this fight (review item 6)
        spotlog.void(c, "C3_walk_off", to, "walk stuck")
        wo["voided"] = True
    if sees_fight(c) is not False:
        wo["judged_t"] = c.now  # it sees the main or a mob it fights there (or the record does not say): fight on
        return None
    m.pop("walk_off_go", None)
    return walk_off_less(c, wo, "no line of sight to the main or its target from there" if how == "arrived"
                         else "not reached in 12 s, no sight to the main or its target")


def walk_off_less(c, wo, void_why):
    """No sight at the end of the walk-off: void its spot (unless voided already) and walk off less: a walked point
    (save_point less=) at least WALK_OFF_LESS_YD nearer where it cast Frost Nova than the voided spot and than where
    it stands (review item 2: a detour or a timeout leaves it farther off than the spot), by a straight walk clear of
    the fight there (path_fight), at most
    30 yd from the anchor (at least WALK_OFF_LESS_MIN_YD while a mob is on the mage: it would bring it onto Owenheal,
    review item 7), clear of mobs, places known to see first (sight_hints with this walk-off's seen places). Tracked
    again (walk_off_go), so the next spot is judged the same way and each step is shorter; none: fight on from here
    (C4_los and the rest)."""
    m, to = c.memory, wo["to"]
    if not wo.get("voided"):
        m.setdefault("save_void", []).append(list(to))
        spotlog.void(c, "C3_walk_off", to, void_why)
    why = "walk off less: no sight from there"
    name, anchor, _ = heal_anchor(c)
    if not anchor:  # Owenheal gone and the main is itself (follow-up review item 5c): no walk point is looked for
        spotlog.none(c, "C3_walk_off", None, "fight on from here", why="walk off less: no anchor")
        return None
    frm = wo["from"]
    back = min(dist(c.my["pos"], frm), dist(to, frm)) - WALK_OFF_LESS_YD
    lo = WALK_OFF_LESS_MIN_YD if on_me(c) else 0.0
    nxt, how = save_point(c, anchor, less={"from": frm, "yd": back, "lo": lo},
                          hints=sight_hints(c, wo.get("seen") or ()))
    if nxt is None:
        spotlog.none(c, "C3_walk_off", c.flags.get("save_cands"), "fight on from here", why=why, anchor=name)
        return None
    m["walk_off_go"] = {"to": list(nxt), "t0": c.now, "from": frm, "seen": wo.get("seen") or []}
    spotlog.pick(c, "C3_walk_off", nxt, how, anchor=name, why=why, cands=c.flags.get("save_cands"))
    return go(c, nxt, f"{why} ({how})")


def c3_nova(c):
    near = [x for x in fighting(c) if dist(x["pos"], c.my["pos"]) <= NOVA_YD]
    main = c.main["name"] if c.main else None
    if len(near) >= 2 and not any(x.get("attacking") == main for x in near) and nova_ok(c, need_on_me=False):
        return cast(top(c, NOVA), why=f"群控 {', '.join(x['name'] for x in near)}")
    return None


def r_nova(c):
    """Retreating (common/retreat.py): 2+ mobs fighting the party within Frost Nova's reach and no idle / controlled
    mob it would pull or wake: root them, then run (the walk is the next round's). Not inside the global cooldown (the
    walk goes on instead)."""
    if S.gcd(c):
        return None
    near = [x for x in fighting(c) if dist(x["pos"], c.my["pos"]) <= NOVA_YD]
    if len(near) < 2 or not nova_ok(c, need_on_me=False):
        return None
    S.retreat_log(c, {"retreat": "frost_nova", "mobs": [x.get("name") for x in near], "hp": c.my.get("hp_pct")})
    return cast(top(c, NOVA), why=f"retreat: Frost Nova on {', '.join(str(x.get('name')) for x in near)}")


def c3_refresh(c):
    """Its held sheep in the last RESHEEP_LEFT_S (real end): extend the mark now, even if this round waits (GCD); walking:
    stop first (a cast bar); else Polymorph it again."""
    s = top(c, POLY)
    if not s:
        return None
    for k, until in held_sheep(c).items():
        x = mob(c, k)
        if x and until - c.now <= RESHEEP_LEFT_S and refresh_wanted(c, k) \
                and dist(x["pos"], c.my["pos"]) <= float(s.get("range") or 30):
            pending_sheep(c, k, s)
            if c.flags.get("walking"):
                return S.stop_here(c, f"stop for 补羊 {x['name']}")
            return cast(s, k, why=f"补羊 {x['name']}")
    return None


def sheep_candidate(c, ctr=None, pack_n=0):
    s = top(c, POLY)
    if not s or len(own_sheep(c)) >= MAX_SHEEP or len(fighting(c)) < MIN_FIGHTING_FOR_SHEEP:
        return None
    m = c.memory
    skip = attacked_by_party(c) | controlled(c) | set(m.get("immune") or [])
    skip |= {k for k, t in (m.get("broken_at") or {}).items() if c.now - t < RESHEEP_GAP_S}
    skip |= {k for k, t in (m.get("sheep_los") or {}).items() if t > c.now}
    no_names = {n for n, k in (m.get("no_sheep_names") or {}).items() if k >= NO_SHEEP_NAME_AFTER}
    skip |= {x["id"] for x in c.mobs if x.get("name") in no_names}
    healer, me = member_id(c, HEALER), c.my["id"]
    rng = float(s.get("range") or 30)
    cands = []
    for x in c.mobs:
        if x["id"] in skip or not x.get("attacking") or not x.get("pos") or dist(x["pos"], c.my["pos"]) > rng:
            continue
        if ctr is not None and pack_n >= PACK_SHEEP_LIMIT and dist(x["pos"], ctr) < PACK_CLEAR_YD:
            continue
        t = (x.get("target") or {}).get("id")
        if t == healer:
            continue  # user rule 2026-12-04: the mob on Owenheal is the tank's (its lock) or the mage's to kill
        cands.append((0 if t == me else 1, -(x.get("hp_pct") or 0), x["id"], x))
    return min(cands)[3] if cands else None


def c3_polymorph(c):
    if c.flags.get("walking"):
        return None  # a cast bar while walking would fail
    ctr, mobs = pack(c)
    x = sheep_candidate(c, ctr, len(mobs))
    return cast(top(c, POLY), x["id"], why=f"变羊 {x['name']}") if x else None


def flamestrike_check(c):
    """-> (centre, why): centre None when it may not go out (why says what is missing)."""
    s = top(c, FLAMESTRIKE)
    ctr, mobs = pack(c)
    if not s or ctr is None:
        return None, "not_ready"
    if c.flags.get("walking") or bar_blocked(c, cast_time(c, s)):
        return None, "walking_or_sheep_refresh"
    if len(mobs) < FS_MIN_PACK:
        return None, "pack_small"
    on = c.memory.get("on_main") or {}
    if sum(1 for x in mobs if c.now - on.get(x["id"], c.now) >= FS_ON_MAIN_S) < FS_MIN_ON_MAIN:
        return None, "tank_not_holding"
    ctl = controlled(c)
    if any(dist(x["pos"], ctr) < PACK_CLEAR_YD for x in c.mobs if x.get("pos")
           and (x["id"] in ctl or (not x.get("attacking") and x.get("reaction") == "hostile"))):
        return None, "sheep_or_idle_near"
    pct, _ = S.mana(c)
    if (c.my["hp_pct"] or 0) < FS_HP or (pct is not None and pct < FS_MANA):
        return None, "hp_or_mana"
    if c.now - c.memory.get("flamestrike_t", -1e9) < FS_EVERY_S:
        return None, "burning"
    if dist(c.my["pos"], ctr) > float(s.get("range") or 30):
        return None, "out_of_range"
    return ctr, "ok"


def c3_flamestrike(c):
    ctr, why = flamestrike_check(c)
    c.flags["flamestrike"] = why
    if ctr is None:
        return None
    return cast(top(c, FLAMESTRIKE), pos=ctr, why=f"群攻 {len(pack(c)[1])} mobs")


def c4_los(c):
    """The target blocked by sight LOS_FAILS times within LOS_WINDOW_S: walk to where a member whose look shows it
    stands (a real point, LOS_MIN_YD-LOS_MAX_YD from it: not the tank's melee spot, clear of the other mobs, by a
    walk clear of idle ones, same floor); the shortest walk. None of them: the rules below."""
    x = c.flags.get("tgt")
    if not x or c.flags.get("tgt_hold") or S.los_fails(c, x["id"], LOS_WINDOW_S) < LOS_FAILS:
        return None
    spots, here = S.mob_spots(c), c.my["pos"]
    seers = set(x.get("seen_by") or {}) - {SELF}

    def test(pt):
        pos = pt["pos"]
        if dist(pos, x["pos"]) > LOS_MAX_YD:
            return "far_from_target"
        if dist(pos, x["pos"]) < LOS_MIN_YD:
            return "near_target"  # review-real-points item 3: the tank sees it from its melee, the mage must not go there
        if dist(pos, here) < S.ARRIVE_YD:
            return "here"
        if RS.other_level(pos, here, x["pos"]):
            return "other_level"
        return S.spot_ok(c, pos, spots=spots, fight_yd=LOS_FIGHT_CLEAR_YD, idle_yd=SAVE_IDLE_CLEAR_YD, skip={x["id"]})

    # where a member whose look shows x stands now: a real point (user 2026-12-04 "优先用真实的点位，不要自己算")
    best, cands = RS.choose(c, RS.gather(c, ("member",), members=seers), test)
    if best is None:
        spotlog.none(c, "C4_los", cands, "the rules below", why=f"no sight on {x['name']}")
        return None
    spotlog.pick(c, "C4_los", best["pos"], best["source"], anchor=best["member"], why=f"no sight on {x['name']}",
                 cands=cands, target=spotlog.mob_ref(c, x, best["pos"]))
    return go(c, best["pos"], f"no sight on {x['name']}: to where {best['member']} sees it") or HOLD


def c4_nuke(c):
    x = c.flags.get("tgt")
    if not x or c.flags.get("tgt_hold"):
        return None
    return hit(c, x, "nuke")


FLEE_NUKES = (BLAST, "Frostbolt", "Fireball")   # instant first: the mob runs out of range during a cast bar


def c4_flee(c):
    """A fleeing mob (shared.fleeing; user 2026-12-05 "对于有其他怪的情况，只能让远程攻击"): shot from where the mage
    stands, never a walk toward it: Fire Blast > Frostbolt (it slows) > Fireball, the ones ready and in range (no cast
    bar while walking or into a sheep's refresh window). One that no melee chases (a mob ahead) first, then the
    nearest; a sheep / gouged one or one it lately could not see is left out. None: the rules below."""
    fl = S.fleeing(c)
    if not fl:
        return None
    here, sleep = c.my["pos"], asleep(c)
    for f in sorted(fl.values(), key=lambda f: (f["chase"], dist(here, f["mob"]["pos"]), f["mob"]["id"])):
        x = f["mob"]
        if x["id"] in sleep or S.los_fails(c, x["id"], LOS_WINDOW_S):
            continue
        d, opts = dist(here, x["pos"]), []
        for n in FLEE_NUKES:
            s = top(c, n)
            if not s or d > float(s.get("range") or 30):
                continue
            cs = cast_time(c, s)
            if cs > 0 and (c.flags.get("walking") or bar_blocked(c, cs)):
                continue
            opts.append(s)
        if opts:
            return cast(opts[0], x["id"], opts[1:], why=f"fleeing {x['name']} ({x.get('hp_pct')} %, {d:.0f} yd)"
                                                         + ("" if f["chase"] else ": a mob ahead, ranged only"))
    return None


def rescue_target(c):
    """The mob on Owenheal the mage takes (user 2026-12-04): not the tank's lock (focus mark: the tank taunts it back),
    not a sheep / gouged one (stunned ones are hit); the lowest hp first. None while Owenheal is not alive."""
    h = c.members.get(HEALER) or {}
    if h.get("state") != "alive":
        return None
    healer, skip = h.get("id"), asleep(c) | c.marked("focus")
    on = [x for x in c.mobs if (x.get("target") or {}).get("id") == healer and x["id"] not in skip and x.get("pos")]
    return min(on, key=lambda x: (x.get("hp_pct") if x.get("hp_pct") is not None else 100, x["id"])) if on else None


def c3_rescue(c):
    x = rescue_target(c)
    return hit(c, x, "rescue Owenheal from", hold=False) if x else None


def fight(c):
    return c.flags.get("fight")


def b_buffs(c):
    """[B] out of combat (Supervisor for the user 2026-12-08, audit M1): Frost Armor on itself (range 0, no target),
    then Arcane Intellect on Owenheal, Owenlight and itself (PARTY_BUFFS: alive, within 30 yd, status read; by id, its
    own id on itself); only a missing buff, never a refresh; mana >= BUFF_MANA %, not drinking (a cast ends the
    drink). One cast, the others needed as its fallbacks. An accepted buff that did not land waits (Arcane Intellect:
    10 s doubling to 60 s; Frost Armor: shared.self_buff_check, 30 s doubling to 240 s)."""
    pct, _cur = S.mana(c)
    if pct is None or pct < BUFF_MANA or S.drinking(c):
        return None
    opts = S.self_buff_todo(c, SELF_BUFFS) + S.party_buff_todo(c, PARTY_BUFFS)
    return S.buff_action(c, opts) if opts else None


def casts(rule, new_sheep=False):
    """A fight rule that casts: no cast inside the global cooldown (the round waits), a cast bar while the server
    follow is on becomes stop_follow; new_sheep: its Polymorph's pending mark goes out (outermost)."""
    r = S.no_cast_in_gcd(S.unfollow_first(rule, cast_time))
    return sheep_pick(r) if new_sheep else r


TREE = Group(
    "Owenfrost",
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05)
    # the party retreats (module 2 decides, user 2026-12-06): Frost Nova on 2+ melee mobs first, then the way back
    S.retreat_group(before=(Rule("frost_nova", lambda c: True, r_nova),)),
    # travelling, hold fire (module 2 judges it, user 2026-12-06): no cast, keep following the main
    S.travel_group(Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
                   Rule("follow_main", lambda c: True, S.b_follow)),
    Group("B_out_of_combat",
          Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
          # missing Frost Armor / Arcane Intellect (2026-12-08); in the global cooldown: the follow below goes on
          Rule("buffs", lambda c: True, S.no_cast_in_gcd(b_buffs, hold=False)),
          Rule("follow_main", lambda c: True, S.b_follow),
          when=lambda c: not fight(c)),
    Group("C_fight",
          Rule("C0_casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
          Rule("C2_survive", lambda c: True, casts(c2_survive)),
          # at the walk-off spot without sight to the main or its target: void it, walk off less (2026-12-08)
          Rule("C3_walk_off_sight", lambda c: True, c3_walk_off_sight),
          Group("C3_group",
                Rule("walk_off", lambda c: True, c3_walk_off),
                Rule("frost_nova", lambda c: True, casts(c3_nova)),
                Rule("refresh_sheep", lambda c: True, casts(c3_refresh)),
                when=group_mode),
          Rule("C3_rescue", lambda c: True, casts(c3_rescue)),
          Group("C3_control",
                Rule("polymorph", lambda c: True, casts(c3_polymorph, new_sheep=True)),
                Rule("flamestrike", lambda c: True, casts(c3_flamestrike)),
                when=group_mode),
          Rule("stop_follow", lambda c: True, S.stop_follow),  # before the nukes: a follow drags it and breaks bars
          Rule("C4_flee", lambda c: True, casts(c4_flee)),
          Rule("C4_line_of_sight", lambda c: True, c4_los),
          Rule("C4_nuke", lambda c: True, casts(c4_nuke)),
          Rule("C6_nothing", lambda c: True, lambda c: HOLD),
          when=fight),
    prepare=prepare,
)
