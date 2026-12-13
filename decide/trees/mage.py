"""Owenfrost (mage) decision tree: v2 of 决策树/Owenfrost-法师-决策树.md, part one (ported 2026-12-04 from the old
teamfight frost guard). One action a pass (since 2026-12-06 the guard may run a second pass and send a second one, decide/pairing.py).

  [A0] under water, 20 s of breath or less (30 s when stuck out of a fight or in a travel hold; with the switch
       breath_main_above on, default off: any time when stuck under a main that breathes above it) -> stop_follow,
       then surface (breath.py TABLE; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  [B] out of combat                                -> 回蓝 (rest, 2026-12-08, Supervisor msg_d1a875f0464e /
                                                       msg_91055706efa4): below 40 % mana (or a drink on, below full):
                                                       stop the follow, drink the best water it carries, none: Conjure
                                                       Water (then more, to 12, while it pays and the main stands),
                                                       too little mana for that: stand; no cast, no follow until full,
                                                       a fight, or the main 40 yd off with 70 % mana;
                                                    -> a missing Frost Armor on itself, or Arcane Intellect on
                                                       Owenheal / Owenlight / itself (mana >= 70 %, not drinking;
                                                       2026-12-08) -> buff; water below 12 at 90 % mana, the main
                                                       standing near -> one Conjure Water; Owenheal / Owenlight
                                                       below 2 drinks -> hand him 4 by trade (water hand-off, off by
                                                       default: decide/config.json water_handoff; GIVE_START); else
                                                       follow the main (within 5 yd)
  [W] a hand-off it started (W_handoff, before everything but surfacing): cancel (GIVE_CANCEL) / offer the water /
      accept after the check / confirm it closed / wait (handoff.py, docs/design-water-handoff-20261208.md)
  [C] in combat
      C0 casting (a cast bar is running)           -> nothing; only its own emergency cuts it (C0_self_save: C2
                                                       survive's Frost Nova on a mob hitting it in melee, after the
                                                       global cooldown; C, Supervisor msg_93b5c09eaa35, 2026-12-09;
                                                       the same rows first in ROOTED; R_retreat does not wait for
                                                       a bar of the retreat's start: its Frost Nova and walk go at
                                                       once, msg_d1208f0117a9; a ROOTED row's bar is read out once
                                                       the root is over, R_retreat/rooted_bar, msg_b6ee00c67622)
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
      C5 魔杖 nothing it can pay to cast (every cast is judged by its spellbook cost against its mana: one it cannot
         pay is never sent, 2026-12-08): Shoot the mob on Owenheal / its target with the wand (skill file Shoot
         enabled), again every 3 s; no wand, out of its range or walking: stand and wait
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
  - opened on by the tank (its "woken" mark, decide/marks.py: the only sheep left, the tank's attack on it landing;
    Supervisor msg_b282b61c5973 G1): withdrawn at once (broken_at), in view or not; no refresh on it either
    (refresh_wanted wants another mob fighting the party, and it is the tank's lock: the focus mark)
  - out of every look: kept to its end; while it is kept no second sheep (one Polymorph at a time)
  - a cast bar that would end inside the refresh window is not started (instants only)
Other fixes that day: no cast in the global cooldown (issue 4, shared.no_cast_in_gcd); step-in, survive and walk-off
spots from shared.clear_spot / spot_ok, no spot -> no walk (issue 5); no Frost Nova with an idle mob within its
radius + 2 yd (issue 6); walk_off / save / save_void (since 2026-12-08 walk_off_go too) forgotten when a fight starts or
ends (issue 20); no Polymorph or
Flamestrike while walking, a due refresh stops the walk first."""
import math

from collector import drinks as drinks_mod
from decide.tree import HOLD, Group, Rule
from . import breath
from . import handoff as H
from . import shared as S
from . import realspots as RS
from . import spotlog
from .shared import dist, go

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

# ---------- mana (Supervisor for the user 2026-12-08, msg_d1a875f0464e: "法师回蓝：脱战时蓝低于 40% 就喝水（包里有水就喝，
# 没有就先用 Conjure Water 造水再喝，造水本身也要蓝，蓝太少时先坐下回）。喝水时等喝满或进入战斗再停。战斗中蓝不够放任何法术时，
# 不要每轮把四个法术都试一遍：有魔杖就 Shoot，没有就站着等，并且按法术消耗判断，不发明知会被拒的施法。另外法师造水时多造一些，
# 给牧师和骑士也备一份。"; msg_91055706efa4: "手动走的时候，法师留在原地喝。但主力离开 40 码以上、法师的蓝已经到 70% 以上时，
# 就停下不喝了，去跟上". Why: Shadowfang Keep 11:30:43-11:33:27 UTC, 45 rounds with "ERR not enough power" (39 refused
# outright), each trying Fire
# Blast / Scorch / Fireball / Frostbolt in turn (107 refused tries).)
CONJURE, SHOOT = "Conjure Water", "Shoot"
DRINK_PCT, FULL_PCT = 40, 100        # out of combat below this: rest (drink, conjure, stand); until full
GO_FOLLOW_YD, GO_FOLLOW_PCT = 40.0, 70   # the main this far and mana this high: stop drinking, follow
DRINK_SEEN_S, DRINK_MISS_MAX_S = 4.0, 60.0   # a drink taken: its aura within this long, else a miss (waits double)
DRINK_TRIES = 3                      # nothing known of its bags: try this many of the best drinks its level allows
# how many waters to keep (no inventory read was possible for this change; from the facts at hand): 1.12 Conjure Water
# makes 2 a cast (ranks 1-6), a conjured water stacks to 20, Owenfrost (level 28, 1701 mana) refills with 2 Purified
# Waters (835 each) and its bags had 1-5 free slots on 2026-12-08: its own 4 (two refills) + 4 each for Owenheal and
# Owenlight (one trade each, part 3) = 12 = 6 casts, one stack, one bag slot at most
WATER_OWN, WATER_SHARE, WATER_FOR = H.KEEP, H.GIVE_MAX, H.TO   # the water hand-off's numbers (handoff.py): 4, 4, both
WATER_GOAL = WATER_OWN + WATER_SHARE * len(WATER_FOR)
WATER_STACK = 20
RESTOCK_PCT = 90                     # out of the rest: one more conjure while mana is this high (the regen pays it)
CONJURE_RESERVE = 105.0              # conjuring more keeps this much (Frost Nova + a nuke) when the book has no costs
WATER_LOG_S = 900.0                  # its own drinks / conjures kept this long for the count (bags_s is 300 s)
WAND_RESEND_S, NO_WAND_S = 3.0, 600.0   # Shoot again on the same mob after this long; refused for no wand: this long
NO_WAND_ERR = ("ranged weapon", "wand", "equip", "requires")
# built-in Conjure Water numbers (decide/skills/Owenfrost.json "makes" / "count" first): 1.12, classicdb.ch
CONJURE_COUNT = {1: 2, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 10}

# built-in numbers, used only when decide/skills/Owenfrost.json lacks them (classic 1.12)
DAMAGE = {"Fireball": {1: 18, 2: 41, 3: 69, 4: 111, 5: 163, 6: 216, 7: 272, 8: 335},
          "Frostbolt": {1: 19, 2: 33, 3: 54, 4: 78, 5: 104, 6: 130, 7: 162},
          "Fire Blast": {1: 28, 2: 64, 3: 85, 4: 117, 5: 151}, "Scorch": {1: 62, 2: 85, 3: 109}}
CAST_S = {"Fireball": {1: 1.5, 2: 2.0, 3: 2.5, 4: 3.0, 5: 3.5}, "Frostbolt": {1: 1.5, 2: 1.8, 3: 2.2, 4: 2.6, 5: 3.0},
          "Fire Blast": 0.0, "Scorch": 1.5, "Polymorph": 1.5, "Flamestrike": 3.0, "Frost Nova": 0.0,
          "Conjure Water": 3.0, "Shoot": 0.0}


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


# ---------- what it can pay (Supervisor 2026-12-08: "按法术消耗判断，不发明知会被拒的施法") ----------
def mana_now(c):
    """-> (mana %, mana points, max) from this round's record; (None, None, None) when not read."""
    p = c.me.get("power") or {}
    if p.get("type") != "mana":
        return None, None, None
    return p.get("pct"), p.get("cur"), p.get("max")


def pays(c, entry):
    """It has the mana this spellbook entry costs (the spellbook's cost, mana): a cast it cannot pay is never sent.
    No cost listed, another power, or its mana not read: True (the server answers; a power refusal still marks the
    spell 3 s in the executor, wow-cast-fallback-on-failure)."""
    cost = (entry or {}).get("cost")
    _p, cur, _m = mana_now(c)
    if (entry or {}).get("power") not in (None, "mana") or not isinstance(cost, (int, float)) \
            or isinstance(cost, bool) or not isinstance(cur, (int, float)):
        return True
    return cur >= cost


def top(c, name):
    """The highest rank of a spell when it is known, ready (shared.top) and it can pay it (pays)."""
    s = S.top(c, name)
    return s if s and pays(c, s) else None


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
    walk_state did not end this one (refused). Taken over during the watch after a cast on a mob it fought there
    (watch_ids, review-mage-mana item 7) was refused for sight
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
            and any(refused_since(c, mid, since) for mid in wo.get("watch_ids") or ()):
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
    best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), test, rank=rank, retreat=True)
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


def nuke_options(c, x):
    """-> (usable spellbook entries best first, skipped ["name:why"]) of its nukes on x: why not_ready / mana (it
    cannot pay it, pays) / range / walking (a cast bar) / sheep_refresh (a bar into a sheep's refresh window)."""
    d = dist(c.my["pos"], x["pos"])
    usable, skipped = [], []
    for _dps, _dmg, s, cs in nukes(c):
        if not c.ready(s["name"]):
            skipped.append(f"{s['name']}:not_ready")
        elif not pays(c, s):
            skipped.append(f"{s['name']}:mana")
        elif d > float(s.get("range") or 30):
            skipped.append(f"{s['name']}:range")
        elif cs > 0 and c.flags.get("walking"):
            skipped.append(f"{s['name']}:walking")
        elif bar_blocked(c, cs):
            skipped.append(f"{s['name']}:sheep_refresh")
        else:
            usable.append(s)
    return usable, skipped


def hit(c, x, why, hold=True):
    """[D] the best ready nuke on x it can pay (damage per second; no cast bar while walking or when it would end
    inside a sheep's refresh window); the ones it can pay all out of range: step in to a clear spot (none: no walk).
    Nothing to cast because of mana (a ready one is too dear, none in reach it can pay): None, the wand rule below
    decides (C5_wand). Nothing else to do: HOLD, or None with hold=False (the next rule may act)."""
    usable, skipped = nuke_options(c, x)
    nothing = HOLD if hold else None
    if usable:
        return cast(usable[0], x["id"], usable[1:], why=f"{why} {x['name']}")
    # out of range for what it can pay (the dear ones aside, 2026-12-08): step in
    if any(k.endswith(":range") for k in skipped) and all(k.endswith((":range", ":mana")) for k in skipped):
        spot = step_in_spot(c, x)
        rule = "C3_rescue/step_in" if str(why).startswith("rescue") else "C4_step_in"  # review: name the caller
        if spot is None:
            spotlog.none(c, rule, c.flags.get("walk_cands"), "no walk", why=f"{why} {x['name']}: out of range")
            return nothing  # no clear real point in reach of it: no walk (issue 5)
        spotlog.pick(c, rule, spot, RS.source(c.flags["walk_cands"]), why=f"{why} {x['name']}: out of range",
                     cands=c.flags["walk_cands"], target=spotlog.mob_ref(c, x, spot))
        return go(c, spot, f"{why}: step in") or nothing
    if any(k.endswith(":mana") for k in skipped):
        return None  # 2026-12-08: no futile cast (SFK 11:30-11:33, 45 rounds refused for power); the wand rule below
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


def sheep_back(c, k):
    """A Polymorph on k that did not happen (refused, or accepted and then failed: sheep_failed): a refresh of a held
    sheep goes back to its real end, a new sheep's pending mark goes."""
    i = sheep_info(c).get(k)
    if i and i.get("accepted") and i.get("held_until"):
        c.memory.setdefault("sheep", {})[k] = i["held_until"]  # a refresh: back to the real end
    else:
        c.memory.setdefault("sheep", {}).pop(k, None)          # a new sheep: the pending mark goes
        sheep_info(c).pop(k, None)


def sheep_failed(c):
    """prepare, right after shared.undo_failed_cast (Supervisor msg_5cce61623b71 "Polymorph 失败清羊标记"; review-events-d
    item 3): its accepted Polymorph failed after all (events: interrupted, out of sight, ...; not a bounce). As a refused
    one (sheep_back): a new sheep's mark goes, a refresh goes back to the held sheep's real end; published this round
    (sheep_update's publish_sheep, later in the same prepare: data/marks), so from their next pass the others hit that
    mob / count it as fighting again, and it may sheep another (MAX_SHEEP). The failed cast is the newest accepted one,
    its acceptance learnt in this same prepare: sheep_info[k] is its own."""
    f = S.failed_cast(c, POLY)
    if not f or f.get("target") is None:
        return
    k = str(f["target"])
    i = sheep_info(c).get(k)
    if not i:
        return
    if i.get("before"):    # a refresh: the held sheep as it was before it
        i.update(held_until=i["before"]["held_until"], landed_t=i["before"]["landed_t"])
    else:                  # a new sheep: never held
        i["accepted"] = False
    i.pop("before", None)
    sheep_back(c, k)
    S.undo_note(c, "sheep_mark")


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
    """Every pass: expired sheep dropped; one the tank opened on (its woken mark, G1) withdrawn; one out of every look
    kept to its end (issue 11); one that landed (cast end + SHEEP_LAND_S) and lost hp since the cast, casts, or runs
    counts as woken: mark withdrawn (issue 1)."""
    now, sheep, info = c.now, c.memory.setdefault("sheep", {}), sheep_info(c)
    seen = {x["id"]: x for x in c.mobs}
    for k, until in list(sheep.items()):
        i = info.setdefault(k, {"accepted": True, "landed_t": now - SHEEP_LAND_S, "hp0": None, "pos": None})
        if until <= now:
            drop_sheep(c, k)
            continue
        if k in c.marked("woken"):
            drop_sheep(c, k, "woken")  # the tank opened on it, the only sheep left (Supervisor msg_b282b61c5973 G1)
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
    S.undo_failed_cast(c)  # the server reported an accepted cast failed (events): its waits end (decide/castwatch.py)
    sheep_failed(c)  # ... and a failed Polymorph's sheep mark goes (Supervisor msg_5cce61623b71)
    S.follow_cast_bar(c)  # its cast bar's wait follows the server's bar as the teammates see it (A, 2026-12-09)
    S.held_end(c)  # a hold of the retreat-rooted rules is over: its rooted_end line (switch retreat_rooted)
    S.drop_dead(c)
    S.fleeing(c)  # every pass, so the mobs' tracks have no gaps
    _f, started, ended = S.fight_clock(c)
    if started or ended:
        for k in ("walk_off", "walk_off_go", "save", "save_void", "wand", "mana_short_log"):
            m.pop(k, None)  # issue 20: nothing of the last fight carries over (the wand, its mana line: 2026-12-08)
    rest_update(c)  # out of combat: the rest (drink / conjure / stand), its start and end lines (2026-12-08)
    give_prepare(c)  # the water hand-off: where each stood the round before, the receiver's "opened" (2026-12-08)
    S.main_track(c)  # the main's run of rounds here: b_follow after a "no main" stop_follow (msg_1a21e54db47f B)
    S.follow_watch(c)  # where it and the main stood the last seconds: B_out_of_combat/follow_stalled (msg_e36503f2ceac B)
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
    S.bar_learn(c, last, do, ok, entry, t, "root")  # a ROOTED row's cast bar (R_retreat/rooted_bar, msg_b6ee00c67622)?
    mana_learn(c, last, do, ok, entry, tid, t, r)  # drinks, conjures, the wand (2026-12-08)
    give_learn(c, last)  # the water hand-off's trade actions (2026-12-08)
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
        # a refresh of a held sheep: its real end and landing kept, for a failure the server reports later (sheep_failed)
        i["before"] = {"held_until": i.get("held_until"), "landed_t": i.get("landed_t")} if i.get("accepted") else None
        i.update(accepted=True, landed_t=t + cs, held_until=until)
    if ok and name == NOVA:
        m["walk_off"] = t
    if name == FLAMESTRIKE or any(tr.get("spell") == FLAMESTRIKE for tr in r.get("tried") or []):
        m["flamestrike_t"] = t  # cast, or refused (range / sight to the point): not again for FS_EVERY_S
    for tr in r.get("tried") or []:
        if tr.get("spell") != POLY or tr.get("ok") is not False or tr.get("why") == "transport":
            continue  # (a transport error: the server may have taken it, the pending mark runs out by itself)
        tgt = str(tr.get("target") or (last.get("action") or {}).get("target") or "")
        sheep_back(c, tgt)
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
    ids = wo.setdefault("watch_ids", [])
    ids += [x["id"] for x in fight_targets(c) if x["id"] not in ids]   # its targets during the watch (walk_off_end)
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
        wo["watch_ids"] = [x["id"] for x in fight_targets(c)]   # the mobs whose sight refusals count (review item 7)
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


BLINK, MANA_SHIELD = "Blink", "Mana Shield"
CHASED_YD = 5.0            # r_chased: a mob fighting the party, its target this mage, this close: it is being hit
NOVA_HOLD_S = 1.5          # ... Frost Nova this long ago and the mob still that close: it did not hold (resisted)
SHIELD_HP_PCT = 50.0       # ... Mana Shield below this much health, mana enough for it, not on already


def usable(c, name):
    """Known, ready, paid for and enabled in the skill file (enabled false: never)."""
    return top(c, name) if c.skill(name).get("enabled", True) is not False else None


def r_chased(c):
    """Retreating and chased (wow commander 2026-12-13 msg_266b31f88c5c; 15:55 Badlands, Anathemus, a rare elite 45,
    killed Owenfrost in 11 s of walking, nothing cast: r_nova wants 2 mobs, Blink and Mana Shield were off): a mob
    fighting the party whose target is this mage within CHASED_YD -> Frost Nova (one mob is enough: nova_ok, not
    within its cooldown); Frost Nova cooling or cast NOVA_HOLD_S ago with the mob still on it (it did not hold) ->
    Blink (the walk faces the way back: it jumps along it); below SHIELD_HP_PCT -> Mana Shield. One a round, not in the
    global cooldown; else None (the walk). Each logs a retreat line (chased_save)."""
    if S.gcd(c):
        return None
    me_id = c.my["id"]
    on = [x for x in fighting(c) if (x.get("target") or {}).get("id") == me_id and dist(x["pos"], c.my["pos"]) <= CHASED_YD]
    if not on:
        return None
    names = [x.get("name") for x in on]
    hp = c.my.get("hp_pct")
    nova = usable(c, NOVA)
    if nova and nova_ok(c, need_on_me=True):
        c.memory["chased_nova_t"] = c.now
        S.retreat_log(c, {"retreat": "chased_save", "how": "frost_nova", "mobs": names, "hp": hp})
        return cast(nova, why=f"retreat, chased by {', '.join(str(n) for n in names)}: Frost Nova")
    held_ok = c.now - c.memory.get("chased_nova_t", -1e9) < NOVA_HOLD_S
    blink = usable(c, BLINK)
    if blink and not held_ok:
        S.retreat_log(c, {"retreat": "chased_save", "how": "blink", "mobs": names, "hp": hp,
                          "nova": "cooling" if not nova else "did not hold"})
        return cast(blink, why=f"retreat, chased by {', '.join(str(n) for n in names)}: Blink")
    shield = usable(c, MANA_SHIELD)
    if shield and hp is not None and hp < SHIELD_HP_PCT and not S.has_aura(c, c.name, MANA_SHIELD):
        S.retreat_log(c, {"retreat": "chased_save", "how": "mana_shield", "mobs": names, "hp": hp})
        return cast(shield, why=f"retreat, chased, {hp}%: Mana Shield")
    return None


ROOTED_NUKES = (BLAST, "Frostbolt", "Fireball")   # instant first (as FLEE_NUKES); the bars are fine, it cannot move


def r_rooted_nuke(c):
    """Rooted in a retreat (Supervisor for the user 2026-12-08, msg_1f58903c6869 "原地反击身边在打自己的怪"): the nearest
    mob attacking it (shared.my_attackers: its status' attackers, mobs whose target it is; no sheep / gouged one), shot
    from where it stands: Fire Blast > Frostbolt > Fireball, those ready that it can pay (top) and that reach it, one
    cast with the rest as fallback. None (the group's hold): nothing on it, or nothing that reaches it."""
    near = S.my_attackers(c)
    if not near:
        return None
    d, x = near[0]
    opts = [s for s in (top(c, n) for n in ROOTED_NUKES) if s and d <= float(s.get("range") or 30)]
    if not opts:
        return None
    return cast(opts[0], x["id"], opts[1:], why=f"rooted ({S.holding(c)[1]}): hit back {x.get('name')} {d:.0f} yd")


def rooted_casting(c):
    """Its cast bar runs (memory busy_until, as C0_casting)."""
    return c.now < c.memory.get("busy_until", 0)


def c0_survive_nova(c):
    """During its own cast bar (Frostbolt, Fireball, Polymorph, Flamestrike, Conjure Water) only its own emergency may
    cut it (C, Supervisor for the user msg_93b5c09eaa35, the healer's principle "读条中只有 C2_danger 救自己 ... 可以在 GCD
    过后顶掉读条，其他都等读条结束", "法师 ... 也按同样原则检查一遍"): C2_survive's Frost Nova, the part of its 保命 that
    saves it at once. C2_survive's conditions (hp below SURVIVE_HP, SURVIVE_EXIT_HP while its survive walk is on;
    Owenheal, else the main, farther than SAVE_MAX_YD or out of its sight; not right after its own Frost Nova, which
    walks next) and a mob hitting it in melee with nothing Frost Nova would pull or wake (nova_ok need_on_me). The
    survive walk and Fire Blast wait for the bar: a walk helps only seconds later and the bar ends within them, Fire
    Blast is damage. Blink, Ice Block, Ice Barrier, Mana Shield: not in its skill file. Read-only: c2_survive keeps the
    bookkeeping. The server takes it only after the global cooldown and then cancels the bar (Southshore 2026-12-08):
    the rows wrap it in no_cast_in_gcd(hold=False), inside the global cooldown the casting row holds. None: it holds."""
    m = c.memory
    hp = c.my["hp_pct"] if c.my["hp_pct"] is not None else 100
    if hp >= (SURVIVE_EXIT_HP if m.get("save") else SURVIVE_HP):
        return None
    _name, anchor, seen = heal_anchor(c)
    if not anchor or (dist(c.my["pos"], anchor) <= SAVE_MAX_YD and seen is not False):
        return None   # in Owenheal's reach and sight: no emergency of its own
    if m.get("walk_off") or not nova_ok(c, need_on_me=True):
        return None
    return cast(top(c, NOVA), why=f"survive during its cast bar: hp {hp}%, freeze the mob on me")


# its own cast bar (C, Supervisor msg_93b5c09eaa35): the self-save row first (Frost Nova after the global cooldown, else
# None), then the hold; C_fight names them C0_self_save / C0_casting, ROOTED and R_retreat/rooted_bar (a ROOTED row's
# bar once the root is over, msg_b6ee00c67622) self_save / casting (R_retreat has no general ones since
# msg_d1208f0117a9: the retreat's Frost Nova and walk go at once, the walk drops a bar of the retreat's start)
SELF_SAVE_IN_BAR = S.no_cast_in_gcd(c0_survive_nova, hold=False)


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
    # the executor's mark too (Polymorph is "type_restricted" in the skill file, Supervisor msg_dd11195372cd option B):
    # it outlives this memory (cleared when the mage dies) and skips such a Polymorph without a call
    skip |= {x["id"] for x in c.mobs if not c.usable_on(POLY, x["id"])}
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
    opts = [o for o in S.self_buff_todo(c, SELF_BUFFS) + S.party_buff_todo(c, PARTY_BUFFS) if pays(c, o[1])]
    return S.buff_action(c, opts) if opts else None


# ---------- mana: the rest out of combat, conjuring, the wand in a fight (Supervisor 2026-12-08, see MANA above) ----
def main_far(c):
    """The main (not itself) is GO_FOLLOW_YD or more away: with GO_FOLLOW_PCT % mana it stops drinking and follows."""
    m = c.main
    return bool(m and m.get("pos") and m["name"] != c.name and dist(c.my["pos"], m["pos"]) >= GO_FOLLOW_YD)


def main_walking(c):
    """The main walks (module 2's travel state "travelling", or its speed 1.5 yd/s or more): no conjuring then except
    the one it needs to drink (it stays and drinks, Supervisor msg_91055706efa4 "手动走的时候，法师留在原地喝")."""
    t = S.travel(c)
    v = t.get("main_speed_yd_s")
    return t.get("state") == "travelling" or (isinstance(v, (int, float)) and v >= 1.5)


def bag_read(c):
    """(drinks {name: count}, when read) of the collector's last bag read of this character (collector/drinks.py; every
    bags_s, never in a fight), or (None, None) when it has none with an item list."""
    b = c.me.get("bags") or {}
    d, age = b.get("drinks"), b.get("age_s")
    if not isinstance(d, dict) or not isinstance(age, (int, float)):
        return None, None
    src = (c.info.get("source") or {}).get("ts")
    return d, float(src if src is not None else c.now) - float(age)


def water(c):
    """{drink name: count} it is believed to carry now, for the drinks its level allows (collector/drinks.py), best
    first; count None = unknown. From the bag read (bag_read), then its own drinks (-1) and conjures (+count at the
    end of the cast bar) since (memory water_log); a "not in the bags" refusal (memory water_zero) counts as 0 from then."""
    bag, t_bag = bag_read(c)
    log, zero = c.memory.get("water_log") or [], c.memory.get("water_zero") or {}
    out = {}
    for name, *_ in drinks_mod.usable(c.me.get("level")):
        base, t0 = (bag.get(name, 0), t_bag) if bag is not None else (None, None)
        z = zero.get(name)
        if z is not None and (t0 is None or z >= t0):
            base, t0 = 0, z
        if base is None:
            out[name] = None   # never read nor refused: unknown (its own drinks / conjures do not tell the rest)
            continue
        out[name] = max(0, base + sum(e[2] for e in log if e[1] == name and e[0] > t0))
    return out


def stock(c):
    """How many drinks it carries as far as it knows (water; unknown ones count 0)."""
    return sum(v for v in water(c).values() if v)


def drink_choice(c):
    """The drinks to try, best first: the ones it carries (water > 0), then, only when its bags were never read, the
    DRINK_TRIES first of the ones no refusal ruled out, its own conjured water first (the water each rank of Conjure
    Water it knows makes, highest first; review-mage-mana-20261208 item 2: at level 28 the three best of the table are
    vendor / higher waters it never has), then the best its level allows; each not held back by a recent refusal
    (ctx.item_ready)."""
    w = water(c)
    have = [n for n, k in w.items() if k]
    unknown = []
    if bag_read(c)[0] is None:
        own = [conjure_makes(c, s)[0] for s in reversed(c.ranks(CONJURE))]
        unknown = [n for n in dict.fromkeys(own + list(w)) if n in w and w[n] is None][:DRINK_TRIES]
    return [n for n in have + unknown if c.item_ready(n)]


def water_held(c):
    """It carries water (or may: bags never read and some not ruled out) that it cannot drink now: none to drink, but
    no reason to conjure either (review item 5: a refusal for another reason held its water back 300 s and it conjured
    540 mana of water)."""
    w = water(c)
    return any(w.values()) or (bag_read(c)[0] is None and any(v is None for v in w.values()))


def conjure_spell(c):
    """Conjure Water's top rank when known, ready (skill file enabled) and paid (pays), else None."""
    return top(c, CONJURE)


def conjure_makes(c, entry):
    """(water name, count) one cast of this rank makes: the skill file's "makes" / "count", else collector/drinks.py
    CONJURED and CONJURE_COUNT."""
    rank = S.rank_no(entry) or 1
    name = S.rank_table(c, entry, "makes") or drinks_mod.CONJURED.get(rank)
    n = S.rank_table(c, entry, "count")
    if n is None:
        n = CONJURE_COUNT.get(rank, 2)
    return name, int(n)


def bag_room(c, name):
    """The water it makes fits: a free slot in the last bag read, or a stack of it not full yet (bags never read:
    yes). A conjure into full bags is taken by the server and makes nothing."""
    b = c.me.get("bags") or {}
    free = b.get("free")
    if not isinstance(free, int) or isinstance(free, bool) or free > 0:
        return True
    k = water(c).get(name) or 0
    return k % WATER_STACK != 0


def conjure_cast(c, why):
    """The Conjure Water action: "makes" tells the executor the water is in the bags again (its "not in the bags"
    back-off ends once the server accepts the cast)."""
    s = conjure_spell(c)
    name, n = conjure_makes(c, s)
    a = cast(s, why=f"{why} ({name} x{n}, {stock(c)}/{WATER_GOAL})")
    if name:
        a["makes"] = [name]
    return a


def drinking_now(c):
    """A drink aura on it, or a drink the server took whose aura no status read has shown yet (memory drink_t, judged
    by rest_update), or the wait after a drink that did not show (drink_wait_until): no second drink, no cast, no
    follow."""
    if S.drinking(c) or c.memory.get("drink_t") is not None:
        return True
    return c.now < c.memory.get("drink_wait_until", 0.0)


def rest_on(c):
    return bool(c.memory.get("rest")) and not fight(c)


def rest_update(c):
    """prepare, after fight_clock: the rest out of combat (memory rest {"t0", "why"}). Starts below DRINK_PCT % mana, or
    with a drink aura on below full (unless that drink was let go: memory rest_go); ends at full mana (FULL_PCT), when
    a fight starts, or when the main is GO_FOLLOW_YD away and mana is GO_FOLLOW_PCT % or more (msg_91055706efa4: then
    it follows; rest_go keeps that drink let go until its aura is gone). Also judges a drink the server took (drink_t):
    no aura on a status read DRINK_SEEN_S after it (or none read in DRINK_MISS_MAX_S) -> a miss: the next try waits
    DRINK_SEEN_S, twice as long each miss in a row, at most DRINK_MISS_MAX_S (drink_wait_until). Lines
    {"rotation": "rest_start" / "rest_end" / "drink_missed"}."""
    m, now = c.memory, c.now
    pct, cur, mx = mana_now(c)
    rest = m.get("rest")

    def end(why):
        m.pop("rest", None)
        m.pop("conjure_more", None)
        S.rotation_log(c, {"rotation": "rest_end", "why": why, "after_s": round(now - rest["t0"], 1), "mana": pct,
                           "water": stock(c)})

    if fight(c):
        for k in ("drink_t", "drink_wait_until", "rest_go"):  # a fight ends a drink; nothing of it is judged
            m.pop(k, None)
        if rest:
            end("combat")
        return
    aura = S.drinking(c)
    dt = m.get("drink_t")
    if aura:
        m["drink_misses"] = 0             # it landed (also a late aura after a miss: its wait is over)
        m.pop("drink_t", None)
        m.pop("drink_wait_until", None)
    elif dt is not None and now - dt >= DRINK_SEEN_S and \
            ((S.status_read_t(c) or -1e9) >= dt + DRINK_SEEN_S - S.TICK_SLACK_S or now - dt >= DRINK_MISS_MAX_S):
        n = m["drink_misses"] = m.get("drink_misses", 0) + 1
        wait = min(DRINK_MISS_MAX_S, DRINK_SEEN_S * 2 ** (n - 1))
        m.pop("drink_t", None)
        m["drink_wait_until"] = now + wait
        S.rotation_log(c, {"rotation": "drink_missed", "misses": n, "mana": pct, "retry_in_s": wait})
    if not aura:
        m.pop("rest_go", None)
    full = pct is not None and (pct >= FULL_PCT or (isinstance(cur, (int, float)) and isinstance(mx, (int, float))
                                                    and mx > 0 and cur >= mx))
    if rest:
        if full:
            end("full")
        elif main_far(c) and pct is not None and pct >= GO_FOLLOW_PCT:
            end("main_far")
            m["rest_go"] = True
        return
    if pct is None or full:
        return
    why = "mana" if pct < DRINK_PCT else "drinking" if aura and not m.get("rest_go") else None
    if why:
        m["rest"] = {"t0": now, "why": why}
        main = c.main
        S.rotation_log(c, {"rotation": "rest_start", "why": why, "mana": pct, "cur": cur, "max": mx,
                           "water": stock(c), "known": bag_read(c)[0] is not None,
                           "main_yd": round(dist(c.my["pos"], main["pos"]), 1) if main and main.get("pos") else None})


def rest_unfollow(c):
    return {"do": "stop_follow", "why": "rest: drink where it stands (a follow ends a drink)"}


def rest_drink(c):
    """use_item on the best drink it carries, the others as fallbacks (the executor tries them in order)."""
    names = drink_choice(c)
    pct, cur, mx = mana_now(c)
    a = {"do": "use_item", "item": names[0], "why": f"rest: mana {pct}% ({cur}/{mx}): {names[0]}"}
    if len(names) > 1:
        a["fallback"] = [{"item": n} for n in names[1:]]
    return a


def rest_conjure_more(c):
    """The conjuring it started this rest goes on to WATER_GOAL (msg_d1a875f0464e "造水时多造一些，给牧师和骑士也备一份"),
    while it can pay it and keep conjure_reserve after it (review-mage-mana-20261208 item 3: from 35 % it used to
    conjure down to 3 % before its first drink), there is room, and the main stands (never while the main walks)."""
    s = conjure_spell(c)
    if not c.memory.get("conjure_more") or s is None or stock(c) >= WATER_GOAL or main_walking(c):
        return False
    _p, cur, _m = mana_now(c)
    cost = s.get("cost")
    if isinstance(cur, (int, float)) and isinstance(cost, (int, float)) and cur - cost < conjure_reserve(c):
        return False
    return bag_room(c, conjure_makes(c, s)[0])


def conjure_reserve(c):
    """Mana kept back while it conjures more than it needs: a Frost Nova and its cheapest nuke (spellbook costs; a
    patrol during the rest), CONJURE_RESERVE when the book does not say."""
    nova = (c.spell(NOVA) or {}).get("cost")
    cheap = min((v for v in (x[2].get("cost") for x in nukes(c)) if isinstance(v, (int, float))), default=None)
    parts = [v for v in (nova, cheap) if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return float(sum(parts)) if parts else CONJURE_RESERVE


def rest_can_conjure(c):
    """No water at all (water_held: none it carries or may carry), Conjure Water ready and paid, room in the bags."""
    s = conjure_spell(c)
    return s is not None and not water_held(c) and bag_room(c, conjure_makes(c, s)[0])


def regen_why(c):
    """Why it stands in the rest (review item 8): "held" (water it cannot drink now), "no_spell" (no Conjure Water),
    "not_ready" (the skill file turns it off, or a refusal marked it), "mana" (it cannot pay it), "bags_full"."""
    if water_held(c):
        return "held"
    s = c.spell(CONJURE)
    if not s:
        return "no_spell"
    if not c.ready(CONJURE):
        return "not_ready"
    if not pays(c, s):
        return "mana"
    return "bags_full" if not bag_room(c, conjure_makes(c, s)[0]) else "other"


def rest_regen(c):
    """Nothing to drink and no conjuring now: stand and regain (no tool sits it down; no cast, no follow). One line each
    time the reason changes (memory rest regen)."""
    rest = c.memory.get("rest") or {}
    why = regen_why(c)
    if rest.get("regen") != why:
        rest["regen"] = why
        _p, cur, _m = mana_now(c)
        S.rotation_log(c, {"rotation": "rest_regen", "why": why, "mana": cur,
                           "conjure_cost": (c.spell(CONJURE) or {}).get("cost"), "water": stock(c)})
    return HOLD


# The rest out of combat (rest_on), first row that applies. Then-functions: HOLD (stand: no cast, no follow), stop_follow,
# use_item (drink), cast (Conjure Water). Whose rule: Supervisor for the user 2026-12-08 msg_d1a875f0464e /
# msg_91055706efa4 (see MANA above).
REST = (
    # 服务器跟随还开着：先停下（一走就断喝水、断读条）
    ("stop_follow", lambda c: bool(c.memory.get("follow")), rest_unfollow),
    # 正在喝（身上有 Drink，或刚喝下光环还没读到）：不施法、不跟随，等喝满（"喝水时等喝满或进入战斗再停"）
    ("drinking", drinking_now, lambda c: HOLD),
    # 这次造水还没到 12 瓶、蓝够、主力没在走：接着造（"造水时多造一些，给牧师和骑士也备一份"）
    ("conjure_more", rest_conjure_more, S.no_cast_in_gcd(lambda c: conjure_cast(c, "conjure more"))),
    # 包里有水：喝最好的（"包里有水就喝"）
    ("drink", lambda c: bool(drink_choice(c)), rest_drink),
    # 确实没水（包里一瓶都没有，不是被挡住）、蓝够造水、包里有地方：先造（"没有就先用 Conjure Water 造水再喝"；主力在走也造，它留在原地喝）
    ("conjure", rest_can_conjure, S.no_cast_in_gcd(lambda c: conjure_cast(c, "no water: conjure"))),
    # 没水可喝也不能造（蓝不够、包满、技能没就绪、水被挡住）：站着回蓝（"蓝太少时先坐下回"；没有坐下的工具，只站着，不施法）
    ("regen", lambda c: True, rest_regen),
)


def restock(c):
    """[B] out of the rest: its water below WATER_GOAL (bags read: the count is known), mana RESTOCK_PCT % or more,
    not drinking, within the 5 yd follow of the main, the main standing, room in the bags: one Conjure Water (the
    regen pays it back; the share for Owenheal and Owenlight builds up). None otherwise (the follow goes on)."""
    pct, _cur, _mx = mana_now(c)
    if pct is None or pct < RESTOCK_PCT or S.drinking(c) or bag_read(c)[0] is None or stock(c) >= WATER_GOAL:
        return None
    m = c.main
    if not m or not m.get("pos") or m["name"] == c.name or dist(c.my["pos"], m["pos"]) > S.FOLLOW_MAX_YD \
            or main_walking(c):
        return None
    s = conjure_spell(c)
    if s is None or not bag_room(c, conjure_makes(c, s)[0]):
        return None
    return conjure_cast(c, "restock")


def wand_target(c):
    """Whom the wand shoots: the mob on Owenheal it would rescue, else its target (not while it waits for the tank)."""
    x = rescue_target(c)
    if x is None and not c.flags.get("tgt_hold"):
        x = c.flags.get("tgt")
    return x


def mana_short(c, x):
    """Nothing to cast on x because of mana (nuke_options: none usable, one too dear) -> the cheapest such nuke (its
    spellbook entry), else None."""
    usable, skipped = nuke_options(c, x)
    if usable or not any(k.endswith(":mana") for k in skipped):
        return None
    dear = [s for _d, _g, s, _c in nukes(c) if f"{s['name']}:mana" in skipped]
    return min(dear, key=lambda s: (s.get("cost") or 0, s["name"])) if dear else None


def wand_state(c):
    """-> "ok" (Shoot it), "none" (no Shoot spell, the skill file turns it off, or refused for no wand lately)."""
    s = c.spell(SHOOT)
    if not s or not c.ready(SHOOT) or c.now < c.memory.get("no_wand_until", 0.0):
        return "none"
    return "ok"


def wand_step_in(c, x):
    """[C5] the wand cannot reach x: walk to a real point LOS_MIN_YD-APPROACH_YD (28, inside the wand's 30) from it
    (step_in_spot, like hit()), logged as C5_wand/step_in; none: HOLD (stand and wait)."""
    spot = step_in_spot(c, x)
    why = f"wand {x['name']}: out of range"
    if spot is None:
        spotlog.none(c, "C5_wand/step_in", c.flags.get("walk_cands"), "stay", why=why)
        return HOLD
    spotlog.pick(c, "C5_wand/step_in", spot, RS.source(c.flags["walk_cands"]), why=why, cands=c.flags["walk_cands"],
                 target=spotlog.mob_ref(c, x, spot))
    return go(c, spot, f"wand {x['name']}: step in") or HOLD


def c5_wand(c):
    """[C5] in a fight, nothing to cast because of mana (Supervisor 2026-12-08: "战斗中蓝不够放任何法术时，不要每轮把四个法术
    都试一遍：有魔杖就 Shoot，没有就站着等"): Shoot (the wand; skill file Shoot enabled = it carries one) on wand_target
    within Shoot's range, once per WAND_RESEND_S on the same mob (a wand keeps shooting until a move or another cast;
    unverified on this server whether one Shoot repeats); out of its range: step in (wand_step_in); no wand or walking:
    HOLD (stand and wait for mana). One line {"rotation": "mana_short"} each time what it does changes. None: not a
    mana problem."""
    x = wand_target(c)
    if x is None:
        return None
    dear = mana_short(c, x)
    if dear is None:
        return None
    _p, cur, mx = mana_now(c)
    s = c.spell(SHOOT)
    state = wand_state(c)
    if state == "ok" and c.flags.get("walking"):
        state = "walking"       # a wand does not shoot on the move
    elif state == "ok" and dist(c.my["pos"], x["pos"]) > float(s.get("range") or 30):
        state = "out_of_range"
    key = (state, x["id"])
    if c.memory.get("mana_short_log") != key:
        c.memory["mana_short_log"] = key
        S.rotation_log(c, {"rotation": "mana_short", "mana": cur, "max": mx,
                           "cheapest": {"spell": dear["name"], "cost": dear.get("cost")},
                           "target": x.get("name"), "wand": state})
    if state == "out_of_range":   # step in to a real point within reach (review item 4), none: stand
        return wand_step_in(c, x)
    if state != "ok":
        return HOLD
    w = c.memory.get("wand") or {}
    if w.get("target") == x["id"] and c.now - w.get("t", -1e9) < WAND_RESEND_S - S.TICK_SLACK_S:
        return HOLD  # it shoots on
    return cast(s, x["id"], why=f"mana {cur}/{mx}, {dear['name']} costs {dear.get('cost')}: wand {x['name']}")


def mana_learn(c, last, do, ok, entry, tid, t, r):
    """learn: its drinks (-1 at t; drink_t: the aura is awaited), the drinks the server says are not in the bags
    (water_zero), Conjure Water (+count at the end of the bar; conjure_more: the rest's conjuring goes on), Shoot (memory
    wand: the mob it shoots; another accepted cast, a move or a follow stops a wand), a Shoot refused for no wand
    (no_wand_until, one line)."""
    m = c.memory
    log = m.setdefault("water_log", [])
    names = drinks_mod.NAMES
    if do == "use_item":
        tried = r.get("tried") or []
        for tr in tried:
            if tr.get("why") == "absent" and tr.get("item") in names:
                m.setdefault("water_zero", {})[tr["item"]] = t
        if not ok and tried and all(tr.get("why") == "absent" for tr in tried) and bag_read(c)[0] is None \
                and all(tr.get("item") in names for tr in tried):
            for name, *_ in drinks_mod.usable(c.me.get("level")):   # bags never read and none of the best: no water
                m.setdefault("water_zero", {}).setdefault(name, t)
        item = r.get("item") or (r.get("args") or {}).get("item")
        if ok and item in names:
            log.append([t, item, -1])
            m["drink_t"] = t
            m.pop("conjure_more", None)  # it drinks: this rest's conjuring is over
    elif do == "cast":
        name = entry.get("name")
        if ok and name == CONJURE:
            water_name, n = conjure_makes(c, entry)
            if water_name:
                log.append([t + cast_time(c, entry), water_name, n])
            if m.get("rest"):
                m["conjure_more"] = True  # the rest's conjuring goes on to WATER_GOAL (rest_conjure_more)
        if ok and name == SHOOT:
            m["wand"] = {"target": tid, "t": t}
        elif ok:
            m.pop("wand", None)
        for tr in r.get("tried") or []:
            if tr.get("spell") == SHOOT and tr.get("ok") is False \
                    and any(k in str(tr.get("error") or "").lower() for k in NO_WAND_ERR):
                m["no_wand_until"] = t + NO_WAND_S
                S.rotation_log(c, {"rotation": "no_wand", "error": str(tr.get("error"))[:120], "retry_in_s": NO_WAND_S})
    elif ok and do in ("move", "follow", "stop_follow"):
        m.pop("wand", None)
    m["water_log"] = [e for e in log if c.now - e[0] <= WATER_LOG_S]


# ---------- the water hand-off: the giver's side (2026-12-08, handoff.py; docs/design-water-handoff-20261208.md,
# approved by the Supervisor for the user in msg_91887208d47a; off by default, decide/config.json water_handoff) -------
def give_part(c):
    """Its own hand-off (memory trade, published to data/trade/Owenfrost.json by the runner), or None."""
    g = c.memory.get("trade")
    return g if isinstance(g, dict) else None


def give_active(c):
    return (give_part(c) or {}).get("state") in H.GIVE_ACTIVE


def give_state(c):
    return (give_part(c) or {}).get("state")


def give_reply(c):
    """The receiver's state for this hand-off (his file, the same id), else None."""
    g, r = give_part(c), None
    if g:
        r = H.part(c, g.get("to"))
    return r.get("state") if r and g and r.get("id") == g.get("id") else None


def give_prepare(c):
    """prepare: since when this memory exists (give_since: a death, 6 s unreadable or a restart wiped what it gave and
    when, GIVE_START after_reset), where it and each receiver stood the pass before (flags give_moved: yards since;
    GIVE_START moving), and the receiver's "opened" (one line)."""
    m = c.memory
    m.setdefault("give_since", c.now)
    prev, now_pos, moved = m.get("give_pos") or {}, {}, {}
    for n in (c.name,) + H.TO:
        pos = (c.members.get(n) or {}).get("pos")
        if pos:
            now_pos[n] = list(pos)
            if n in prev:
                moved[n] = dist(prev[n], pos)
    m["give_pos"] = now_pos
    c.flags["give_moved"] = moved
    g = give_part(c)
    if g and g.get("state") == "opening" and give_reply(c) == "opened" and m.get("give_opened") != g["id"]:
        m["give_opened"] = g["id"]
        H.trade_log(c, {"trade": "opened", "id": g["id"], "to": g["to"], "after_s": round(c.now - g["t0"], 1)})


def end_give(c, kind, why=None, detail=None):
    """The hand-off is over: done (its water -count, no gift to him before his next bag read: GIVE_START after_gift) or
    cancel / timeout (that receiver off BACKOFF_S, twice as long each failure in a row, at most BACKOFF_MAX_S). A
    cancel / timeout after its own accept went out (accept_sent: the server took it, or the call failed in transport
    and the server may have taken it) is booked like done, marked unsure (review-water-handoff-20261208 item 1: the trade had
    completed, a cancel row that round booked it as nothing given, and 60 s later it gave him 4 more; erring this way
    costs him one bag read's wait and it a conjure)."""
    m, g = c.memory, give_part(c)
    was = g["state"]
    unsure = kind != "done" and bool(g.get("accept_sent"))
    g.update(state=kind, t=c.now, **({"why": why} if why else {}), **({"unsure": True} if unsure else {}))
    line = {"trade": kind, "id": g["id"], "to": g["to"], "name": g["name"], "count": g["count"],
            "after_s": round(c.now - g["t0"], 1)}
    if unsure:
        line.update(why=why, detail=detail, step=was, given="unsure")
    if kind == "done" or unsure:
        n = g.get("given") or g["count"]   # what its side of the window held when it accepted (at most the count)
        line["count"] = n
        m.setdefault("give_done", {})[g["to"]] = c.now
        m.setdefault("give_fail", {}).pop(g["to"], None)
        m.setdefault("water_log", []).append([c.now, g["name"], -n])   # water(): its own count drops
    else:
        f = m.setdefault("give_fail", {}).setdefault(g["to"], {"n": 0, "until": 0.0})
        f["n"] += 1
        wait = min(H.BACKOFF_MAX_S, H.BACKOFF_S * 2 ** (f["n"] - 1))
        f["until"] = c.now + wait
        line.update(why=why, detail=detail, step=was, failures=f["n"], retry_in_s=wait)
    H.trade_log(c, line)


def give_learn(c, last):
    """learn: what the server answered to its trade actions for the running hand-off (the same trade_id)."""
    a, r = (last or {}).get("action") or {}, (last or {}).get("result") or {}
    g = give_part(c)
    if a.get("do") not in H.TRADE_DOS or not g or a.get("trade_id") != g.get("id") or g.get("state") not in H.GIVE_ACTIVE:
        return
    ok, why, err = H.ok_result(last), r.get("why"), r.get("error")
    if a["do"] == "trade_open":
        if not ok:
            end_give(c, "cancel", "open_failed", err or why)
    elif a["do"] == "trade_offer":
        if ok:
            g.update(state="offered", t=c.now)
            H.trade_log(c, {"trade": "offered", "id": g["id"], "to": g["to"], "name": g["name"], "count": g["count"],
                            "whole": g.get("whole"), "after_s": round(c.now - g["t0"], 1)})
        elif why != "not_open":   # the window not open yet: again next round (OPEN_S)
            end_give(c, "cancel", "offer_failed", err or why)
    elif a["do"] == "trade_accept_if":
        if a.get("step") == "accept" and (ok or why == "transport"):
            g["accept_sent"] = True   # from here on the server may have traded: any end is booked as given
        if a.get("step") == "confirm" and why == "closed":
            end_give(c, "done")   # it had accepted after him, and the window is gone: traded
        elif ok:
            if g["state"] == "offered":
                g.update(state="accepted", t=c.now)
            mine = ((r.get("status") or {}).get("mine") or {}).get("items") or []
            given = sum(i[2] for i in mine if isinstance(i, list) and len(i) == 3 and isinstance(i[2], int))
            if given:
                g["given"] = given   # the split may have given fewer than asked (the check allows at most the count)
        else:
            end_give(c, "cancel", "check_failed" if why == "declined" else f"accept_{why or 'failed'}",
                     "; ".join(r.get("reasons") or []) or err)


def give_plan(c, to):
    """What a hand-off to `to` would be now, or None when he does not need water (his last bag read with items shows
    NEED_BELOW or more drinks his level allows; none read: unknown, no hand-off). The water: the best his level allows
    that it carries now (water) with an item id in its own bag read (bags.drink_stacks); count = GIVE_MAX at most, what
    it has above KEEP at most. whole: its only stack of that water (the read still current) is exactly the count:
    offered whole, no split; split: else offered with count (the stack is split into a free slot: one free slot in its
    last bag read needed); neither: nothing to offer (GIVE_START split)."""
    have = H.usable_water(c, to)
    if have is None or have >= H.NEED_BELOW:
        return None
    w, stacks = water(c), (c.me.get("bags") or {}).get("drink_stacks") or {}
    lvl = (c.collected.get(to) or {}).get("level")
    name = next((n for n, *_ in drinks_mod.usable(lvl) if (w.get(n) or 0) > 0), None)
    st = stacks.get(name) if isinstance(stacks.get(name), dict) else {}
    n_name, mine = (w.get(name) or 0) if name else 0, stock(c)
    count = max(0, min(H.GIVE_MAX, mine - H.KEEP, n_name))
    piles = [k for k in st.get("stacks") or [] if isinstance(k, int)]
    current = bool(piles) and sum(piles) == n_name
    free = H.free_slots(c, c.name)
    whole = split = False
    if count >= 1:
        if current and len(piles) == 1 and piles[0] == count:
            whole = True                       # exactly one stack of that size: offered whole, no split
        elif free is not None and free > 0:
            split = True
        # else: no free slot and no single stack of exactly that size: nothing (trade_offer_item takes an item by its
        # template id, so which of several stacks goes whole cannot be chosen; a single smaller stack cannot occur:
        # count is at most what it has of that water, review-water-handoff-20261208 item 9)
    return {"to": to, "to_id": (c.members.get(to) or {}).get("id"), "have": have, "free": H.free_slots(c, to),
            "name": name, "item": st.get("id") if isinstance(st.get("id"), int) else None, "n_name": n_name,
            "mine": mine, "count": count, "my_free": free, "split": split, "whole": whole, "stacks": piles}


def _here(c, name):
    i = c.members.get(name) or {}
    return i.get("state") == "alive" and bool(i.get("pos")) and i.get("id") is not None


def _hp_low(c):
    """A living member here below HP_OK % (the healer heals out of combat first)."""
    low = [n for n, i in c.members.items() if isinstance(i, dict) and i.get("state") == "alive"
           and isinstance(i.get("hp_pct"), (int, float)) and i["hp_pct"] < H.HP_OK]
    return ", ".join(sorted(low)) or None


def _standing(c, p):
    mv = c.flags.get("give_moved") or {}
    bad = [f"{n} {mv[n]:.1f} yd" if n in mv else f"{n} not seen the round before" for n in (c.name, p["to"])
           if mv.get(n) is None or mv[n] >= H.STILL_YD]
    return ", ".join(bad) or None


def _after_gift(c, p):
    done, read = (c.memory.get("give_done") or {}).get(p["to"]), H.bag_read_t(c, p["to"])
    if done is not None and (read is None or read <= done):
        return f"gave him water {c.now - done:.0f} s ago, no bag read of his since"
    return None


def _after_reset(c, p):
    """Its memory is newer than his or its own last bag read (a death, 6 s unreadable or a restart wiped the gifts and
    water it booked, review-water-handoff-20261208 item 2): wait for both to be read again (every bags_s, 300 s)."""
    since = c.memory.get("give_since")
    late = [n for n in (p["to"], c.name) if since is None or (H.bag_read_t(c, n) or -1e18) <= since]
    return f"its memory is from {c.now - since:.0f} s ago; no bag read since of {', '.join(late)}" if late else None


def _backoff(c, p):
    f = (c.memory.get("give_fail") or {}).get(p["to"])
    return f"{f['n']} failures, again in {f['until'] - c.now:.0f} s" if f and c.now < f["until"] else None


# When a hand-off starts (all rows hold; checked for Owenheal, then Owenlight, each only while he has fewer than
# NEED_BELOW usable drinks by his last bag read; the first row that fails is logged as a skip, once a minute). The
# fight, the retreat, the travel hold, the rest, a running cast bar and a running hand-off never reach here (the tree:
# W_handoff, R_retreat, T_travel and B_out_of_combat's casting / rest come first). Whose rule: the design approved by
# the Supervisor for the user, msg_91887208d47a ("每次给 4 瓶、收方 <2 瓶触发、法师自留 4 瓶").
GIVE_START = (
    # 成交后，在他下一次（晚于成交的）包读数出来之前，不再给他（包 300 秒读一次）
    ("after_gift", _after_gift),
    # 记忆清空（死亡、连续 6 秒读不到、守护重启）后，等他和法师自己的包读数都比清空的时候新（之前给过的账没了）
    ("after_reset", _after_reset),
    # 对他失败过：60 秒内不再试，连续失败翻倍，最多 10 分钟
    ("backoff", _backoff),
    # 主力站着：模块 2 的 travel 是 idle，主力也没在走（长途移动等休息时站着，可以）
    ("main_walking", lambda c, p: None if S.travel(c).get("state") == "idle" and not main_walking(c)
     else f"travel {S.travel(c).get('state')}, main {S.travel(c).get('main_speed_yd_s')} yd/s"),
    # 收方活着、在附近（不是 away）
    ("receiver_here", lambda c, p: None if _here(c, p["to"]) else f"{p['to']} {(c.members.get(p['to']) or {}).get('state')}"),
    # 收方没在喝水
    ("receiver_drinking", lambda c, p: f"{p['to']} drinks" if H.drinking(c, p["to"]) else None),
    # 双方都站着：比上一轮移动 < 1 码
    ("moving", _standing),
    # 双方距离 <= 8 码（引擎的交易距离约 11 码，留余量；不为交易走位）
    ("distance", lambda c, p: None if dist(c.my["pos"], c.members[p["to"]]["pos"]) <= H.TRADE_YD
     else f"{dist(c.my['pos'], c.members[p['to']]['pos']):.1f} yd"),
    # 没人掉血：附近活着的队友都 >= 70%（治疗脱战先补血）
    ("party_hp", lambda c, p: _hp_low(c)),
    # 收方包里至少 1 个空格
    ("receiver_bags", lambda c, p: None if (p["free"] or 0) >= 1 else f"{p['to']} free slots {p['free']}"),
    # 法师有这种水，它的包读数里有物品 id（trade_offer_item 按 id 放）
    ("item", lambda c, p: None if p["name"] and p["item"] else
     (f"no id for {p['name']} in its bag read" if p["name"] else "no water he can use")),
    # 法师有余量：自留 4 瓶以上的才给，给 min(4, 多出来的)
    ("spare", lambda c, p: None if p["count"] >= 1 else f"it has {p['mine']}, keeps {H.KEEP}"),
    # 要拆叠时法师包里至少 1 个空格；没有空格就只在只有一叠、而且正好是要给的数时整叠给
    ("split", lambda c, p: None if p["split"] or p["whole"] else f"no free slot to split {p['stacks']}"),
    # 他的守护在真实运行（决策文件 5 秒内、不是演练）：演练或停着的守护不会回应，不对他开交易窗口
    ("receiver_live", lambda c, p: None if H.peer_live(c, p["to"]) else f"{p['to']}'s guard is not running live"),
)


def skip_log(c, to, rule, detail):
    """One skip line per receiver and rule in SKIP_LOG_S."""
    seen = c.memory.setdefault("give_skip", {})
    key = f"{to}:{rule}"
    if c.now - seen.get(key, -1e9) >= H.SKIP_LOG_S:
        seen[key] = c.now
        H.trade_log(c, {"trade": "skip", "to": to, "rule": rule, "detail": detail})
    for k in [k for k, t in seen.items() if c.now - t > 10 * H.SKIP_LOG_S]:
        del seen[k]


def give_open(c, p):
    """Start: its file "opening" (published before the action goes out) and interact with him."""
    tid = f"{c.name}-{int(round(c.now * 1000))}"
    prev = give_part(c)
    c.memory["trade"] = {"id": tid, "to": p["to"], "to_id": p["to_id"], "item": p["item"], "name": p["name"],
                         "count": p["count"], "whole": p["whole"], "state": "opening", "t0": c.now, "t": c.now}
    if prev and prev.get("state") not in H.GIVE_ACTIVE and prev.get("id"):
        # how the previous one ended stays in the file: its receiver may not have read it yet (review item 6)
        c.memory["trade"]["last"] = {k: prev[k] for k in ("id", "to", "state", "count", "name", "why", "unsure")
                                     if k in prev}
    c.memory["give_from"] = {c.name: list(c.my["pos"]), p["to"]: list(c.members[p["to"]]["pos"])}
    H.trade_log(c, {"trade": "start", "id": tid, "to": p["to"], "name": p["name"], "item": p["item"],
                    "count": p["count"], "split": p["split"], "whole": p["whole"], "his_water": p["have"],
                    "his_free": p["free"], "my_water": p["mine"], "my_free": p["my_free"],
                    "yd": round(dist(c.my["pos"], c.members[p["to"]]["pos"]), 1),
                    "why": f"{p['to']} has {p['have']} drinks (< {H.NEED_BELOW}), it has {p['mine']} (keeps {H.KEEP})"})
    return {"do": "trade_open", "target": p["to_id"], "trade_id": tid,
            "why": f"water for {p['to']}: {p['count']} {p['name']}"}


def give_start(c):
    """[B] the water hand-off (switch on): the first receiver in TO order who needs water and for whom every GIVE_START
    row holds -> trade_open; a failing row -> its skip line, the next receiver. None: nothing to give (follow on)."""
    for to in H.TO:
        p = give_plan(c, to)
        if p is None:
            continue
        for rule, check in GIVE_START:
            why = check(c, p)
            if why:
                skip_log(c, to, rule, why)
                break
        else:
            return give_open(c, p)
    return None


def _moved(c):
    g, frm = give_part(c), c.memory.get("give_from") or {}
    out = []
    for n in (c.name, g["to"]):
        pos = (c.members.get(n) or {}).get("pos")
        if n in frm and pos and dist(frm[n], pos) >= H.MOVED_YD:
            out.append(f"{n} {dist(frm[n], pos):.1f} yd")
    return ", ".join(out) or None


def _drinks_now(c):
    g = give_part(c)
    if S.drinking(c) or rest_on(c):
        return "it drinks / rests"
    return f"{g['to']} drinks" if H.drinking(c, g["to"]) else None


# A running hand-off is cancelled at once by the first row that holds (trade_cancel: the executor cancels only a trade
# with that receiver). Whose rule: the design approved in msg_91887208d47a (section 4 "取消：进入战斗、任何一方移动 3 码以上、
# 主力开始走、有人开始喝水 / 读条 → 立刻 trade_cancel"; "超时 ... 10 秒 ... 20 秒"); the switch: msg_91887208d47a item 4.
GIVE_CANCEL = (
    # 开关关了（演练前、出问题时）：停下这次交接
    ("switch_off", lambda c: None if H.switch_on(c) else "water_handoff is off"),
    # 进入战斗
    ("fight", lambda c: "fight" if fight(c) else None),
    # 大撤退、赶路不还手
    ("retreat", lambda c: "retreat" if S.retreat_on(c) else None),
    ("travel_hold", lambda c: "travel hold" if S.travel_hold(c) else None),
    # 主力开始走
    ("main_walking", lambda c: f"main {S.travel(c).get('main_speed_yd_s')} yd/s" if main_walking(c) else None),
    # 收方死了、离开了
    ("receiver_gone", lambda c: None if _here(c, give_part(c)["to"])
     else f"{give_part(c)['to']} {(c.members.get(give_part(c)['to']) or {}).get('state')}"),
    # 收方拒绝了（核对没过 / 开不了窗）或者结束了
    ("declined", lambda c: f"{give_part(c)['to']}: {give_reply(c)}" if give_reply(c) in ("declined", "end") else None),
    # 任何一方移动 3 码以上
    ("moved", _moved),
    # 有人开始喝水（法师自己回蓝也算）
    ("drinking", _drinks_now),
    # 发出 interact 后 10 秒对方没打开、放进去后 10 秒对方没接受、整笔 20 秒没成
    ("open_timeout", lambda c: "no window" if give_state(c) == "opening" and c.now - give_part(c)["t"] >= H.OPEN_S
     else None),
    ("accept_timeout", lambda c: "not accepted" if give_state(c) == "offered" and c.now - give_part(c)["t"] >= H.ACCEPT_S
     else None),
    ("timeout", lambda c: f"{c.now - give_part(c)['t0']:.0f} s" if c.now - give_part(c)["t0"] >= H.TOTAL_S else None),
)


def give_cancel_why(c):
    for rule, check in GIVE_CANCEL:
        why = check(c)
        if why:
            c.flags["give_cancel"] = (rule, why)
            return True
    return False


def give_cancel(c):
    rule, why = c.flags["give_cancel"]
    g = give_part(c)
    end_give(c, "timeout" if rule.endswith("timeout") else "cancel", rule, why)
    return {"do": "trade_cancel", "partner": g["to_id"], "trade_id": g["id"], "why": f"water hand-off: {rule} ({why})"}


def give_offer(c):
    g = give_part(c)
    a = {"do": "trade_offer", "partner": g["to_id"], "item": g["item"], "trade_id": g["id"],
         "why": f"water for {g['to']}: {g['count']} {g['name']}" + (" (whole stack)" if g.get("whole") else "")}
    if not g.get("whole"):
        a["count"] = g["count"]
    return a


def give_accept_if(c, step):
    """The check of its own side before it accepts (and again after: step confirm): him by id, its side only that water,
    at most the count, nothing on his side, no gold."""
    g = give_part(c)
    return {"do": "trade_accept_if", "trade_id": g["id"], "step": step,
            "expect": {"partner": g["to_id"], "partner_name": g["to"], "get": [],
                       "give": [{"item": g["item"], "name": g["name"], "count": g["count"]}]},
            "why": f"water for {g['to']}: {g['count']} {g['name']}, " + ("he accepted" if step == "accept"
                                                                       else "both accepted: has it closed")}


# The running hand-off (W_handoff, when: give_active), first row that applies. Then-functions: trade_cancel, trade_offer,
# trade_accept_if, HOLD. Whose rule: the design approved by the Supervisor for the user, msg_91887208d47a.
GIVE = (
    # 任何一条取消条件：立刻 trade_cancel
    ("cancel", give_cancel_why, give_cancel),
    # 收方开了窗（他的文件 opened）：放水（要拆叠带 count）
    ("offer", lambda c: give_state(c) == "opening" and give_reply(c) == "opened", give_offer),
    # 收方核对后接受了：自己也核对后接受（他接受在先）
    ("accept", lambda c: give_state(c) == "offered" and give_reply(c) == "accepted", lambda c: give_accept_if(c, "accept")),
    # 双方都接受了：再读一次窗口，关了就是成交
    ("confirm", lambda c: give_state(c) == "accepted", lambda c: give_accept_if(c, "confirm")),
    # 其余（等对方开窗、等对方核对）：站着等，不跟随、不施法
    ("wait", lambda c: True, lambda c: HOLD),
)


def casts(rule, new_sheep=False):
    """A fight rule that casts: no cast inside the global cooldown (the round waits), a cast bar while the server
    follow is on becomes stop_follow; new_sheep: its Polymorph's pending mark goes out (outermost)."""
    r = S.no_cast_in_gcd(S.unfollow_first(rule, cast_time))
    return sheep_pick(r) if new_sheep else r


# Held in place in a retreat, rooted (shared.retreat_group(rooted=...); a stun sends nothing, before these rows;
# Supervisor for the user 2026-12-08, msg_1f58903c6869; switch retreat_rooted, off by default): the first row that decides wins, else the group's hold.
# Then-functions: HOLD (wait), SELF_SAVE_IN_BAR (its Frost Nova during its bar after the global cooldown, else None),
# r_nova (an instant; logs frost_nova; None in the global cooldown), casts(...) (no cast in the global cooldown: HOLD;
# a cast bar while the server follow is on: stop_follow first). The TREE builds every row's then with
# shared.bar_marked(kind "root"): a bar one of them started (Frostbolt, Fireball), still running when the root is over,
# is read out before the walk (R_retreat/rooted_bar; Supervisor msg_b6ee00c67622).
ROOTED = (
    # row           condition         then
    ("self_save",   rooted_casting,   SELF_SAVE_IN_BAR),       # 读条中只救自己：保命的冰霜新星，GCD 过后可顶掉读条（改动 C）
    ("casting",     rooted_casting,   lambda c: HOLD),         # 读条中：不打断（同 C0_casting）
    ("frost_nova",  lambda c: True,   r_nova),                 # 10 码内 2 只以上在打队伍的怪：先冰霜新星（r_nova 的条件）
    ("nuke",        lambda c: True,   casts(r_rooted_nuke)),   # 最近的在打它的怪：火焰冲击 > 寒冰箭 > 火球，原地读条也行
)


TREE = Group(
    "Owenfrost",
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05)
    # the water hand-off it started (2026-12-08, off by default): cancel / offer / accept / confirm / wait
    Group("W_handoff", *(Rule(n, w, t) for n, w, t in GIVE), when=give_active),
    # the party retreats (module 2 decides, user 2026-12-06): Frost Nova on 2+ melee mobs first, then the way back;
    # held in place: the ROOTED rows (a stun: nothing; Supervisor 2026-12-08, msg_1f58903c6869); a bar a ROOTED row
    # started is read out once the root is over, only its survive Frost Nova cuts it (rooted_bar; Supervisor
    # msg_b6ee00c67622 "定身结束时，按定身表读的条读完再走"); its own cast bar of the retreat's start holds neither: the
    # Frost Nova cuts it, the walk's move drops it (Supervisor msg_d1208f0117a9 "撤退例外——大撤退开始时马上走，丢掉
    # 正在读的条"; shared.bar_drop_mark)
    S.retreat_group(before=(S.rooted_bar_group(SELF_SAVE_IN_BAR),   # 定身时读的条，定身结束后读完再走
                            Rule("frost_nova", lambda c: True, r_nova),
                            Rule("chased", lambda c: True, r_chased)),     # 被追：冰霜新星 → 闪现 → 法力护盾
                    rooted=tuple(Rule(n, w, S.bar_marked(t, "root")) for n, w, t in ROOTED)),
    # travelling, hold fire (module 2 judges it, user 2026-12-06): no cast, keep following the main
    S.travel_group(Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
                   Rule("follow_main", lambda c: True, S.b_follow)),
    Group("B_out_of_combat",
          Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
          # mana below 40 % or a drink on: drink / conjure / stand where it is until full (2026-12-08, REST above)
          Group("rest", *(Rule(n, w, t) for n, w, t in REST), when=rest_on),
          # missing Frost Armor / Arcane Intellect (2026-12-08); in the global cooldown: the follow below goes on
          Rule("buffs", lambda c: True, S.no_cast_in_gcd(b_buffs, hold=False)),
          # water below 12 at 90 % mana, the main standing near: one more Conjure Water (2026-12-08)
          Rule("restock", lambda c: True, S.no_cast_in_gcd(S.unfollow_first(restock, cast_time), hold=False)),
          # Owenheal / Owenlight below 2 drinks: hand him 4 (2026-12-08; decide/config.json water_handoff, off by default)
          Rule("handoff", H.switch_on, give_start),
          # the follow believed on does not move it while the main walks off: follow again at once (msg_e36503f2ceac B)
          S.FOLLOW_STALLED,
          # the rest above decides about drinking (it lets a drink go when the main is 40 yd off at 70 % mana)
          Rule("follow_main", lambda c: True, lambda c: S.b_follow(c, drink_hold=False)),
          when=lambda c: not fight(c)),
    Group("C_fight",
          Rule("C0_self_save", rooted_casting, SELF_SAVE_IN_BAR),   # 读条中只救自己：保命的冰霜新星，GCD 过后可顶掉读条（改动 C）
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
          # nothing to cast for mana: the wand, else stand and wait (2026-12-08; SFK 11:30-11:33, 45 refused rounds)
          Rule("C5_wand", lambda c: True, casts(c5_wand)),
          Rule("C6_nothing", lambda c: True, lambda c: HOLD),
          when=fight),
    prepare=prepare,
)
