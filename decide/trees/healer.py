"""Owenheal (healer) decision tree: v2 of 决策树/Owenheal-治疗-决策树.md, part one. One action a pass (since 2026-12-06 the guard may run a second pass and send a second one, decide/pairing.py).

  [A0] under water, 20 s of breath or less (30 s when stuck out of a fight or in a travel hold; with the switch
       breath_main_above on, default off: any time when stuck under a main that breathes above it) -> stop_follow,
       then surface (breath.py TABLE; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  [R] the party retreats (shared.retreat_group): its way back, instants between the legs only for someone in danger
      (r_heal); someone within 40 yd with 3 or more mobs on him below 50 % (撤退 b, Supervisor msg_55b3a13596e0 for
      the user, scorecard 2026-12-08 #4, and msg_f64cda038366; mobbed_track, MOBBED) -> before the walk, for the
      mobbed teammates only (lowest hp first): self-save / casting hold, C2_danger, C4_heal as in a fight, cast
      bars included (a stop first while it walks), walking to nobody, only while Owenheal itself is not mobbed
      nor hit by any mob
      (msg_fc2927e4bdde), the main is within 30 yd and it has stood less than 8 s in this retreat; else (and
      Owenheal itself mobbed or hit) instants on the mobbed between the legs (mobbed_instant, after instant_heal);
      its own cast bar running: one a MOBBED row started (b_busy) is read out, only its self-save cuts it
      (mobbed_heal's self_save / casting rows; instant_heal, self_guard and mobbed_instant never cast into it; C,
      2026-12-09); one of the retreat's start on a mobbed teammate while it may stand is adopted as 撤退 b's
      (adopt_bar, Supervisor msg_b6ee00c67622); any other (one started before the retreat) does not hold the walk:
      the walk's move drops it (Supervisor msg_d1208f0117a9 "撤退例外——大撤退开始时马上走，丢掉正在读的条";
      shared.bar_drop_mark, 2026-12-09);
      held in place (Supervisor for the user 2026-12-08,
      msg_1f58903c6869, shared.holding: a root / stun
      debuff by name; switch retreat_rooted, off by default): rooted -> ROOTED: self-save / casting hold,
      C2_danger, C4_heal as in a fight, cast bars included, walking
      and following nobody (flags["no_walk"]: the next one it can heal from where it stands); stunned -> nothing;
      a bar a ROOTED row started is read out once the root is over, then the walk (rooted_bar, msg_b6ee00c67622
      "定身结束时，按定身表读的条读完再走")
  [B] out of combat: someone < 70 % -> Lesser Heal (downranked) / Renew on the lowest (drinking: only < 40 %);
                     Owenfrost hands it water (its file offers some, handoff.py, 2026-12-08; off by default) ->
                     W_handoff: interact back / accept after the check / wait (no buff, no follow meanwhile);
                     a missing Power Word: Fortitude on one of the five (Owentank, Owenheal, Owenlight, Owenfrost,
                     Owenblade), or Inner Fire on itself -> buff (mana >= 60 %, not drinking; 2026-12-08);
                     else follow the main
  [C] in combat
      C0 casting (a cast bar is running)           -> nothing (moving would break it); only its own self-save
                                                       cuts it (C0_self_save: Owenheal itself in danger by C2's line
                                                       -> Desperate Prayer / Power Word: Shield on itself, after the
                                                       global cooldown; C, Supervisor msg_93b5c09eaa35, 2026-12-09)
      C1 following someone out of sight (C2 / C4 start that follow after two sight failures on him, user
         2026-12-05 "看不到人，就跟随") -> stop_follow once its own look shows him, within 5 yd, after 10 s
      C2 someone in danger                          -> emergency heal (main -> self -> others); while the server
                                                       follow is still on, a cast-bar heal becomes stop_follow first;
                                                       while walking (not to the safe spot): an instant, else stop
                                                       here, the bar next round
      C2 mana <= 30 % and the potions' 2 min cooldown over -> drink a mana potion (use_item; the biggest that wastes
         none first, the others as fallback; user 2026-12-05 "增加使用法力药水的逻辑")
      C3 attacked (crowd-controlled mobs left out) or targeted by a mob's cast -> safe spot from the trail
         (then: leave the server follow if it is still on: a move above ends it anyway, a cast bar needs it off)
      (C1, the fight-start back-off, was dropped 2026-12-04: user, v2 needs none; C3 handles danger)
      C4 someone below the Renew line               -> regular heal (no walk for anyone while someone is in danger,
                                                       Owenheal is attacked or it settled on a safe spot < 6 s ago)
      C5 Shadow Word: Pain on a mob hitting the main (mana >= 70 %, the mob >= 50 %, nobody below the Renew line;
         tightened 2026-12-08, skills audit H2: it took 31 % of the mana)
      C6 otherwise                                  -> nothing

One action a round (user rule): where v2 says "同轮附带" (an instant in the same round as a move), the move is sent
again only every 3 s, and the rounds in between, while the character walks, cast that instant.

Data (2026-12-04, the merge): the collector says who sees whom (a safe spot without line of sight to the main is
dropped), the hostile ground areas Owenheal stands in (they count as being hit by a spell, like a mob casting at it),
each member's own target (Shadow Word: Pain takes the main's target first); the marks of the other guards
(decide/marks.py: no DoT on a sheep or a gouged mob; Owenheal marks its DoTs so the mage does not sheep them).
Heal amounts and cast times per rank come from decide/skills/Owenheal.json (built-in values when it lacks them).

Fixes of 2026-12-04 (reviews/review-trees-20261204.md, issue numbers there):
  3  walking (by position too, shared.walk_state) no longer keeps the big heal from a person in danger: a walk that
     is not the safe spot's is ended first (shared.stop_here); nobody is walked to while someone is in danger
  4  no cast inside the global cooldown (shared.no_cast_in_gcd), instants included
  5  every walk destination (to a person out of range, beside a person out of sight) comes from shared.clear_spot;
     none qualifies -> no walk (an instant from here, or the next person)
  8  mobs under crowd control (sheep, gouge, stun marks) do not count as attackers (C3, Fade), and a safe spot keeps
     the idle-mob distance from them
  9  attacked, or settled on a safe spot less than SAFE_SETTLE_S ago: C4 walks to nobody (Renew on who is 36-40 yd
     off); a walk-in spot also keeps the safe spot's rules (<= 30 yd from the anchor, the mob distances, the path)
  17 drinking out of combat: heal only below OOC_DRINK_HEAL_HP
  18 cast times by the entry's own rank (a downranked Lesser Heal is shorter)"""
from decide.tree import HOLD, Group, Rule
from . import breath
from . import handoff as H
from . import shared as S
from . import realspots as RS
from . import spotlog
from .shared import (dist, rank_no, mana, go, top, b_follow, los_fails)

# ---------- numbers (md part one, section 2) ----------
DANGER_HP, DANGER_AHEAD_S = S.DANGER_HP, S.DANGER_AHEAD_S   # in shared.py since 2026-12-08 (the paladin uses them too)
HEAL_LINE = {"main": 75, "self": 70, "mate": 65}
RENEW_LINE = {"main": 90, "self": 85, "mate": 80}
RENEW_EVERY_S = 15.0
SHIELD_EVERY_S = 15.0        # Weakened Soul
CAST_RANGE_YD, APPROACH_OVER_YD, APPROACH_TO_YD, APPROACH_MOB_GAP_YD = 40.0, 36.0, 28.0, 12.0
LOS_FAILS, LOS_WINDOW_S, LOS_STAND_YD = 2, 8.0, 3.0
# out of sight (user 2026-12-05 "看不到人，就跟随，不就过去了吗"; live 05:33:10-05:34:21 the walk to real points bounced 30
# times between two of the tank's trail points 6 yd apart, neither with sight: 0 of 15 casts landed, tank 89% -> 23%):
# follow him until Owenheal's own look shows him (after LOS_FOLLOW_SEEN_S of following when its look showed him at the
# start already), or within LOS_FOLLOW_CLOSE_YD, or for LOS_FOLLOW_MAX_S; a refused or timed-out one on him is not tried
# again for LOS_FOLLOW_RETRY_S. Since 2026-12-10 "follow" is a walk to where he stands (move_to his position, re-sent as
# he moves), no longer the server follow on his unit id (Supervisor msg_e36503f2ceac A: live 00:39:55 and 00:41:35 the
# server follow did not move it at all; sight_follow)
LOS_FOLLOW_CLOSE_YD, LOS_FOLLOW_MAX_S, LOS_FOLLOW_RETRY_S, LOS_FOLLOW_SEEN_S = LOS_STAND_YD + 2, 10.0, 8.0, 2.0
SIGHT_WALK_WHY = "walk to him"   # how every move of that walk's why ends (sight_follow): its own moves (sight_walk_lost)
# a cap on the walks to him one after another (Supervisor msg_7336a6783da6 (2), review-small2-followup2-20261210: a walk
# ended "arrived" at its point while he went on, the next one began in the same round, each with its own 10 s, and the
# reviewer's probe walked 59 s in a row without ever seeing him): LOS_CHASE_MAX_S since the chase began, carried into a
# new walk to the same man that starts within LOS_CHASE_GAP_S of an "arrived" end, started again whenever Owenheal's own
# look shows him; then C1 ends the walk "gave up", LOS_FOLLOW_RETRY_S without a walk to him as after a timeout. The
# walks of C2_danger and of C4_heal alike
LOS_CHASE_MAX_S, LOS_CHASE_GAP_S = 20.0, 3.0
SAFE_ANCHOR_YD, SAFE_FIGHT_MOB_YD, SAFE_IDLE_MOB_YD = 30.0, 12.0, 15.0
SAFE_VOID_YD, AOE_MARGIN_YD = 4.0, 2.0   # a spot without sight to the main voids its neighbours too
SAFE_REPICK_S = 6.0
SAFE_SETTLE_S = 6.0          # after reaching a safe spot: C4 walks to nobody this long (issue 9)
ARRIVE_YD, MOVE_RESEND_S, WALK_MAX_S = S.ARRIVE_YD, S.MOVE_RESEND_S, S.WALK_MAX_S
FADE_MAIN_YD = 10.0
LOW_MANA, OOM = 35, 15
RESERVE_SPELL = "Lesser Heal"
DOWNRANK_COVER = 0.85
OOC_HEAL_HP, OOC_DRINK_HEAL_HP = 70, 40
# Shadow Word: Pain: mana and mob hp floors raised 50 -> 70 % and 25 -> 50 % (Supervisor for the user 2026-12-08, skills
# audit H2: it took 31 % of the healer's mana in 4.5 days while heals were refused ~300 times for mana; a mob below
# half dies before the DoT has ticked out)
SWP_MANA, SWP_MOB_HP, SWP_ON_MAIN_S, SWP_EVERY_S, SWP_NEAR_MAIN_YD = 70, 50, 3.0, 18.0, 10.0
FIGHT_RANGE_YD = S.FIGHT_RANGE_YD
# mana potions (user 2026-12-05 "增加使用法力药水的逻辑"): (name, level needed, mana restored min, max), classic 1.12
MANA_POTIONS = (("Major Mana Potion", 49, 1350, 2250), ("Superior Mana Potion", 41, 900, 1500),
                ("Greater Mana Potion", 31, 700, 900), ("Mana Potion", 22, 455, 585),
                ("Lesser Mana Potion", 14, 280, 360), ("Minor Mana Potion", 5, 140, 180))
POTION_MANA_PCT = 30         # in a fight, mana at or below this: drink one
POTION_CD_S = 120.0          # the potions' shared cooldown after one was used

# average heal per rank (classic 1.12; the spellbook has ranks and costs but no amounts) and cast times
HEAL_AMOUNT = {"Lesser Heal": {1: 52, 2: 84, 3: 154}, "Heal": {1: 318, 2: 460, 3: 604, 4: 758}}
# Heal 2.5 s: Divine Fury 5/5 takes 0.5 s off (2026-12-08, skills audit H3: the guard waited 3.0 s after every Heal)
CAST_TIME_S = {"Lesser Heal": {1: 1.5, 2: 2.0, 3: 2.5}, "Heal": 2.5, "Greater Heal": 3.0, "Flash Heal": 1.5}
PWS, RENEW, DP, FADE, SWP = "Power Word: Shield", "Renew", "Desperate Prayer", "Fade", "Shadow Word: Pain"
# party buffs out of combat (Supervisor for the user 2026-12-08, audit H1 / H6): only missing ones, never a refresh
FORTITUDE, INNER_FIRE = "Power Word: Fortitude", "Inner Fire"
BUFF_ORDER = ("Owentank", "Owenheal", "Owenlight", "Owenfrost", "Owenblade")
PARTY_BUFFS = tuple((n, FORTITUDE) for n in BUFF_ORDER)   # (member, spell), in this order (shared.party_buff_todo)
SELF_BUFFS = (INNER_FIRE,)                               # range 0: on itself, no target (shared.self_buff_todo)
BUFF_MANA = 60                                           # mana % at least (Fortitude rank 2: 155 of ~1444)
# 撤退 b (Supervisor msg_55b3a13596e0 for the user, scorecard orca/scorecard-guard-changes-20261208.md #4): in a retreat,
# someone within CAST_RANGE_YD with this many mobs on him and below this hp % -> heal as in a fight (MOBBED rows)
MOBBED_MOBS = 3
MOBBED_HP = 50


# ---------- small helpers ----------
def cast_time(entry, c=None):
    """Cast seconds of this spellbook entry: decide/skills/Owenheal.json's cast_s at the entry's own rank (issue 18),
    else built in."""
    name, rank = (entry or {}).get("name"), rank_no(entry)
    if c is not None:
        v = S.rank_table(c, entry, "cast_s")
        if v is not None:
            return float(v)
    t = CAST_TIME_S.get(name)
    if isinstance(t, dict):
        return t.get(rank, max(t.values()))
    return t or 0.0


def heal_amounts(c, name):
    """{rank: average heal} of a heal: the skill file's "heal" table, else the built-in classic values."""
    tab = c.skill(name).get("heal")
    if isinstance(tab, dict) and tab:
        return {int(k): v for k, v in tab.items()}
    return HEAL_AMOUNT.get(name, {})


# ---------- what the rules look at (computed once a pass, in ctx.flags) ----------
# people(c): every living member on Owenheal's map with a position (name, id, role main / self / mate, hp, loss,
# predicted hp, distance, max hp); dangers(c): those below DANGER_HP now or in DANGER_AHEAD_S, main -> self -> others.
# Moved to shared.py on 2026-12-08 (unchanged) for the paladin's emergency heal.
people = S.people
dangers = S.dangers


def attackers(c):
    """Ids of the mobs attacking Owenheal (its record's attackers, any mob whose target it is), crowd-controlled ones
    left out: a sheep keeps its last victim as target (issue 8)."""
    if "attackers" not in c.flags:
        ids = {str(a.get("id")) for a in c.me.get("attackers") or [] if a.get("id") is not None}
        ids |= {x["id"] for x in c.mobs if (x.get("target") or {}).get("id") == c.my["id"]}
        c.flags["attackers"] = ids - S.controlled(c) - set(c.flags.get("dead") or ())
    return c.flags["attackers"]


def hit_by_cast(c):
    """Hit by an enemy spell: a mob is casting at Owenheal, or it stands in a hostile ground area (its own look)."""
    mid = c.my["id"]
    if c.me.get("hostile_aoe"):
        return True
    return any((m.get("cast") or {}).get("target") and m["cast"]["target"]["id"] == mid for m in c.mobs)


def main_seen(c):
    """Does Owenheal's own look show the main (line of sight)? None when the record does not say."""
    if not c.main:
        return None
    sb = (c.collected.get(c.main["name"]) or {}).get("seen_by")
    return None if sb is None else c.name in sb


def weakened(c, tid):
    """Weakened Soul: a shield of ours on him within 15 s, or the debuff on his last status."""
    if c.now - c.memory.get("shield", {}).get(tid, -1e9) < SHIELD_EVERY_S:
        return True
    m = next((x for x in c.collected.values() if isinstance(x, dict) and x.get("id") == tid), None)
    return bool(m) and any(a.get("name") == "Weakened Soul" for a in m.get("auras") or [])


def renewed(c, tid):
    return c.now - c.memory.get("renew", {}).get(tid, -1e9) < RENEW_EVERY_S


def anchor(c):
    """The safe spot's anchor: the main, else the nearest living teammate; None."""
    if c.main and c.main.get("pos"):
        return c.main["pos"]
    mates = [p for p in people(c) if p["role"] != "self"]
    return min(mates, key=lambda p: p["dist"])["pos"] if mates else None


def anchor_name(c):
    """Who the safe spot's anchor is (the positioning log): the main, else the nearest living teammate; None."""
    if c.main and c.main.get("pos"):
        return c.main["name"]
    mates = [p for p in people(c) if p["role"] != "self"]
    return min(mates, key=lambda p: p["dist"])["name"] if mates else None


def safe_walk(c):
    """Walking to the C3 safe spot (that walk is not stopped for a cast bar)."""
    s, mv = c.memory.get("safe"), c.memory.get("move")
    return bool(c.flags.get("walking") and s and not s["arrived"] and mv and dist(mv["to"], s["to"]) <= S.MOVE_SAME_YD)


def settling(c):
    """It reached a safe spot less than SAFE_SETTLE_S ago (issue 9)."""
    s = c.memory.get("safe")
    return bool(s and s["arrived"] and c.now - s.get("arrived_t", -1e9) < SAFE_SETTLE_S)


# ---------- actions ----------
def cast(spell, target=None, fallback=(), why=None):
    """One cast action. spell: an entry from the spellbook; target: a unit id, None = self."""
    a = {"do": "cast", "spell": spell["id"]}
    if target is not None:
        a["target"] = target
    fb = [{"spell": s["id"], **({"target": target} if target is not None else {})} for s in fallback]
    if fb:
        a["fallback"] = fb
    if why:
        a["why"] = why
    return a


def downrank(c, name, p):
    """The cheapest rank whose heal covers 85 % of what p is missing; the top rank when nothing covers it or the
    max hp is unknown. None when the spell is not ready."""
    if not c.ready(name):
        return None
    ranks = c.ranks(name)
    amounts = heal_amounts(c, name)
    if p.get("max_hp") and ranks:
        deficit = p["max_hp"] * (100 - p["hp"]) / 100.0
        for s in ranks:
            if amounts.get(rank_no(s), 0) >= deficit * DOWNRANK_COVER:
                return s
    return c.spell(name)


def target_of(c, p):
    return None if p["role"] == "self" else p["id"]


def approach_spot(c, p, anchored=False):
    """Where to walk to heal p: a REAL point (realspots: its own trail, the others' trails, where they stand; user
    2026-12-04 "优先用真实的点位，不要自己算") at most APPROACH_TO_YD from him, clear of mobs (>= 12 yd from fighting
    mobs, >= 15 yd from idle / controlled ones, the straight walk >= 10 yd from those, issue 5); anchored (C4, issue
    9): also within SAFE_ANCHOR_YD of the anchor, like a safe spot. The shortest walk wins. None: no walk.
    flags["walk_cands"]: the candidate counts for the positioning log."""
    a = anchor(c) if anchored else None
    spots, here = S.mob_spots(c), c.my["pos"]

    def test(pt):
        pos = pt["pos"]
        if dist(pos, p["pos"]) > APPROACH_TO_YD:
            return "far_from_target"
        if a is not None and dist(pos, a) > SAFE_ANCHOR_YD:
            return "anchor_far"
        if dist(pos, here) <= ARRIVE_YD:
            return "here"
        if RS.other_level(pos, here, p["pos"]):
            return "other_level"
        return S.spot_ok(c, pos, spots=spots, fight_yd=APPROACH_MOB_GAP_YD, idle_yd=SAFE_IDLE_MOB_YD)

    best, c.flags["walk_cands"] = RS.choose(c, RS.gather(c, RS.ANY), test)
    return best["pos"] if best else None


def sees(c, p):
    """Owenheal's own look shows him (the collector's seen_by; look is line-of-sight filtered like a client)."""
    return c.name in ((c.collected.get(p["name"]) or {}).get("seen_by") or [])


def los_following(c):
    """memory["los_follow"]: the walk to someone out of sight (sight_follow) is on, else None. prepare ends it when
    the server refused its move, another action moved Owenheal (sight_walk_lost) or the fight ended; C1 when it sees
    him, is close, after LOS_FOLLOW_MAX_S, has got to the point it walked to while he is still farther, or he is
    gone."""
    return c.memory.get("los_follow")


def walk_point(c, pos):
    """A move destination from a member's position (a real point): his x, y, z (its own z when his is not read),
    rounded as shared.go sends it."""
    z = pos[2] if len(pos) > 2 and pos[2] is not None else c.my["pos"][2]
    return [round(v, 2) for v in (pos[0], pos[1], z)]


def sight_follow(c, rule, p, why):
    """p is out of sight (LOS_FAILS sight failures): walk to where he stands, a move_to to his position (a member's
    position, a real point), re-sent here while he moves, until it sees him (user 2026-12-05 "看不到人，就跟随，不就过去了吗").
    It was the server follow on his unit id until 2026-12-10 (Supervisor msg_e36503f2ceac A): live 2026-12-10
    00:39:55 (Thunder Axe Fortress) the follow on Owentank 31 yd off did not move Owenheal for 6 s, at 00:41:35 the
    one on Owenblade 6.6 yd off for 3 s, while move_to from the same spot walked (00:41:29 8 yd, 00:41:50 26 yd in
    5 s). It ends as the follow did: C1 (sees him, close, timeout, gone; since 2026-12-10 also arrived and gave up),
    prepare (refused, broken, fight over). A walk to the same man that starts within LOS_CHASE_GAP_S of an "arrived"
    end goes on with that chase's clock (lf["since"], memory["los_chase"]; LOS_CHASE_MAX_S, Supervisor
    msg_7336a6783da6 (2)).
    Already walking to him: the walk keeps up with him, a move to where he stands now once he moved MOVE_SAME_YD from
    where it was sent, or every MOVE_RESEND_S (shared.go); HOLD in between (no cast bar now, it would stop the walk).
    The re-send is this rule's, in its own place of the tree (C2_danger's or C4_heal's), not C1's: in C1, before
    C2_danger and C3_safe_spot, a target who kept moving took their rounds for up to LOS_FOLLOW_MAX_S (review-small2-
    20261210 item 1: no Desperate Prayer for a healer at 15 %, no safe spot for a hit one); C4 does not walk to anyone
    while someone is in danger or Owenheal is hit (stay), so C3's move ends the walk the next round, as it ended the
    follow. None: not again yet (a walk to him was refused or timed out less than LOS_FOLLOW_RETRY_S ago)."""
    lf = los_following(c)
    if lf and lf["id"] == p["id"]:
        act = go(c, walk_point(c, p["pos"]), f"{p['name']} out of sight, {p['dist']:.0f} yd: walk to him")
        if act:
            lf["to"] = act["pos"]
        return act or HOLD
    if c.now - (c.memory.get("los_follow_fail") or {}).get(p["id"], -1e9) < LOS_FOLLOW_RETRY_S:
        return None
    to = walk_point(c, p["pos"])
    if lf:
        end_sight_follow(c, f"switch to {p['name']}")
    chase = c.memory.pop("los_chase", None)   # the walk to him before ended "arrived" lately: the chase goes on
    since = chase["since"] if chase and chase["id"] == p["id"] else c.now
    c.memory["los_follow"] = {"id": p["id"], "name": p["name"], "t": c.now, "rule": rule, "seen0": sees(c, p),
                              "to": to, "since": since}
    spotlog.follow(c, rule, p["name"], f"{why}: no line of sight", p["dist"], how="walk", to=to)
    return {"do": "move", "pos": to, "why": f"{why}: no line of sight, walk to him"}


def sight_walk_lost(c, lf):
    """Is the walk to him (memory["los_follow"]) over by the last action, learnt this pass? "refused": the server
    refused its own move (the one to lf["to"]); "broken": an action after the walk began moved Owenheal otherwise
    (another rule's accepted move: the safe spot, a stop to cast; or a follow), as another rule's move or stop_follow
    ended the server follow before. None: it goes on (the last action is its own move, a cast, nothing new).
    Its own move is a move to lf["to"] whose why is the walk's (ends with SIGHT_WALK_WHY, sight_follow's): C2's stop
    where it stands (shared.stop_here, "stop walking for Heal") is a move to the same point once Owenheal stands on
    lf["to"], and kept the walk on before, flags["walking"] with it, so no Heal until LOS_FOLLOW_MAX_S
    (review-small2-followup-20261210 item 1, Supervisor msg_19a5fe3bbf60)."""
    last = c.last or {}
    a, r, t = last.get("action") or {}, last.get("result") or {}, last.get("t")
    if not isinstance(t, (int, float)) or t < lf["t"] or a.get("do") not in ("move", "follow"):
        return None
    took = r.get("ok") is True or (r.get("ok") is None and bool(r.get("dry_run")))   # a dry run counts as accepted
    mine = a.get("do") == "move" and a.get("pos") is not None and dist(a["pos"], lf["to"]) <= 0.01 \
        and str(a.get("why") or "").endswith(SIGHT_WALK_WHY)
    if mine:
        return "refused" if r.get("ok") is False else None
    return "broken" if took else None


def end_sight_follow(c, why, p=None):
    """The walk to him out of sight is over (one positioning line). Seen / close: his sight failures were from where
    it stood before, so they no longer count; refused / timed out / gave up: no new walk to him for
    LOS_FOLLOW_RETRY_S; arrived (at the point it walked to, he farther on): neither, a new walk to him may start at
    once, and one that starts within LOS_CHASE_GAP_S goes on with this chase's clock (memory["los_chase"] = {"id",
    "name", "since", "t"}; any other end drops it). "gave up" (LOS_CHASE_MAX_S of the chase, c1_sight_follow): its
    line has chase_s, how long the chase went."""
    m = c.memory
    lf = m.pop("los_follow", None)
    if not lf:
        return None
    since = lf.get("since", lf["t"])
    m.pop("los_chase", None)
    if why == "arrived":
        m["los_chase"] = {"id": lf["id"], "name": lf["name"], "since": since, "t": c.now}
    if why in ("sees him", "close"):
        (m.get("los") or {}).pop(lf["id"], None)
    if why in ("refused", "timeout", "gave up"):
        m.setdefault("los_follow_fail", {})[lf["id"]] = c.now
    extra = {"chase_s": round(c.now - since, 1)} if why == "gave up" else {}
    spotlog.follow_end(c, lf["rule"], lf["name"], why, c.now - lf["t"], p["dist"] if p else None,
                       sees(c, p) if p else None, how="walk", **extra)
    return lf


def chase_watch(c, ended):
    """prepare, after the walk's own checks: Owenheal's own look shows the man it walks to (or, between an "arrived"
    end and the next walk, the man it chased): the chase's clock starts again (los_follow["since"]; the hand-over
    memory["los_chase"] is dropped, a new walk is a new chase). The hand-over is over after LOS_CHASE_GAP_S, or when
    the fight is over."""
    m = c.memory
    lf, chase = m.get("los_follow"), m.get("los_chase")
    if lf and sees(c, lf):
        lf["since"] = c.now
    if chase and (ended or sees(c, chase) or c.now - chase["t"] >= LOS_CHASE_GAP_S + S.TICK_SLACK_S):
        m.pop("los_chase")


# ---------- prepare: bookkeeping before the rules, every pass ----------
def prepare(c):
    m, now = c.memory, c.now
    last = c.last
    if last and last.get("t") != m.get("last_t"):
        m["last_t"] = last.get("t")
        learn(c, last)
    S.undo_failed_cast(c)  # the server reported an accepted cast failed (events): its waits end (decide/castwatch.py)
    hot_failed(c)  # ... and a failed Renew / shield's timer on him goes (Supervisor msg_5cce61623b71)
    dot_failed(c)  # ... and a failed Shadow Word: Pain's dot mark and timer (Supervisor msg_777e679c135d)
    S.follow_cast_bar(c)  # its cast bar's wait follows the server's bar as the teammates see it (A, 2026-12-09)
    S.held_end(c)  # a hold of the retreat-rooted rules is over: its rooted_end line (switch retreat_rooted)
    S.drop_dead(c)
    # fight clock (in combat, a mob on a member, or a living member within 300 yd in combat; over after 3 s of none)
    _fight, started, ended = S.fight_clock(c)
    if started or ended:
        m.pop("safe", None)
        m.pop("safe_void", None)
    H.take_prepare(c)  # the water hand-off: Owenfrost's offer seen / over (2026-12-08)
    S.main_track(c)  # the main's run of rounds here: b_follow after a "no main" stop_follow (msg_1a21e54db47f B)
    S.follow_watch(c)  # where it and the main stood the last seconds: B_out_of_combat/follow_stalled (msg_e36503f2ceac B)
    S.walk_state(c)  # walking: a move sent lately and not arrived (and the character really advances)
    s = m.get("safe")
    if s and not s["arrived"] and (dist(c.my["pos"], s["to"]) <= ARRIVE_YD or now - s["picked"] > WALK_MAX_S
                                   or S.stuck_on(c, s["to"])):
        s["arrived"], s["arrived_t"] = True, now  # 12 s and not there, or stuck: counts as there
    lf = m.get("los_follow")
    if lf:
        lost = "fight over" if ended else sight_walk_lost(c, lf)   # refused, or broken by another rule's walk
        if lost:
            end_sight_follow(c, lost)
        else:
            c.flags["walking"] = True  # it walks to him: no cast bar (C2 / C4 cast instants or stop)
    chase_watch(c, ended)  # seen him: the cap on walks to him one after another counts again (msg_7336a6783da6 (2))
    # mobs on the main: since when (Shadow Word: Pain waits SWP_ON_MAIN_S)
    main = c.main["name"] if c.main else None
    on_main = m.setdefault("on_main", {})
    hitting = {x["id"] for x in c.mobs if main and x.get("attacking") == main}
    for k in list(on_main):
        if k not in hitting:
            del on_main[k]
    for k in hitting:
        on_main.setdefault(k, now)
    for tid in list(m.get("los", {})):
        m["los"][tid] = [t for t in m["los"][tid] if now - t <= LOS_WINDOW_S]
    S.party_buff_verify(c)  # did the Fortitude it cast land (the member's next status read)
    for sp in SELF_BUFFS:
        S.self_buff_check(c, sp)
    mobbed_track(c)  # 撤退 b: someone mobbed in a retreat (flags["mobbed_on"], its mobbed / mobbed_end lines)
    spotlog.track(c, ended=ended)  # the positioning log, last: arrived / check / away / end (never raises)


def learn(c, last):
    """Update the memory from the previous action and what the server answered (shared.learn_common: moves, follow,
    cast bars, the global cooldown, sight failures; a dry run counts as accepted), plus the healer's own timers:
    Renew, the shield, its Shadow Word: Pain (also published as a dot mark, so the mage does not sheep that mob)."""
    do, ok, entry, tid, t, _r = S.learn_common(c, last, lambda e: cast_time(e, c))
    b_learn(c, last, do, ok, entry, t)  # 撤退 b: was it a MOBBED row's cast bar (b_busy)?
    S.bar_learn(c, last, do, ok, entry, t, "root")  # ... or a ROOTED row's (rooted_bar, msg_b6ee00c67622)?
    H.take_learn(c, last)  # the water hand-off's trade actions (2026-12-08)
    if do == "use_item" and ok:
        c.memory["potion_t"] = t  # the potions' shared cooldown starts
        return
    if do == "cast":  # the buffs: their landing checks (shared.party_buff_learn / self_buff_cast)
        S.party_buff_learn(c, ok, entry, tid, t, _r, last.get("action"), {FORTITUDE})
        if ok and entry.get("name") in SELF_BUFFS:
            S.self_buff_cast(c, entry["name"], t)
    if do != "cast" or not ok:
        return
    m, name = c.memory, entry.get("name")
    if name == RENEW:
        m.setdefault("renew", {})[tid] = t
    elif name == PWS:
        m.setdefault("shield", {})[tid] = t
    elif name == SWP:
        m.setdefault("swp", {})[tid] = t
        m.setdefault("marks", {}).setdefault("dot", {})[tid] = t + SWP_EVERY_S


def hot_failed(c):
    """prepare, right after shared.undo_failed_cast (Supervisor msg_5cce61623b71: "治疗 Renew/盾因射程外失败也一起修（15 秒
    不再给这个人放，在硬仗里等于不救人）"): its accepted Renew / Power Word: Shield failed after all (events) for any reason
    but a bounce (out of range, out of sight, ...): the timer the acceptance set on him (learn) goes, so the next rule
    may give it to him again at once; for the shield that is also its Weakened Soul assumption (weakened: a shield of
    ours within SHIELD_EVERY_S; no shield landed, so no debuff on him either). A bounce (a more powerful one on him):
    the timer stays, he has one. The second failure in a row of it on him (failed_cast "repeat", Supervisor
    msg_b58c6bbc6e8c item 2, review-events-d-followup F2): the timer ends shared.REPEAT_WAIT_S from now instead, so C2
    heals him with Heal meanwhile rather than replaying a shield the server keeps failing every round."""
    f = S.failed_cast(c, RENEW, PWS)
    if not f or f.get("target") is None:
        return
    key = "renew" if f["spell"] == RENEW else "shield"
    # the timer learn set on him for this cast (the newest accepted one: nothing set it again since)
    timers = c.memory.setdefault(key, {})
    if f.get("repeat"):
        S.repeat_wait(c, timers, f["target"], RENEW_EVERY_S if key == "renew" else SHIELD_EVERY_S, f"{key}_timer")
    elif timers.pop(f["target"], None) is not None:
        S.undo_note(c, f"{key}_timer")


def dot_failed(c):
    """prepare, after hot_failed (Supervisor msg_777e679c135d, review-events-d-followup F3): its accepted Shadow Word:
    Pain failed after all, not a bounce: the dot mark its acceptance published goes (data/marks: the mage may sheep
    that mob again), and so does its own SWP_EVERY_S timer on the mob (c5_swp may dot it again). The second failure in
    a row on that mob: the mark goes all the same (it is not dotted), the timer ends shared.REPEAT_WAIT_S from now."""
    f = S.failed_cast(c, SWP)
    if not f or f.get("target") is None:
        return
    m, tid = c.memory, f["target"]
    if ((m.get("marks") or {}).get("dot") or {}).pop(tid, None) is not None:
        S.undo_note(c, "dot_mark")
    timers = m.setdefault("swp", {})
    if f.get("repeat"):
        S.repeat_wait(c, timers, tid, SWP_EVERY_S, "swp_timer")
    elif timers.pop(tid, None) is not None:
        S.undo_note(c, "swp_timer")


# ---------- [B] out of combat ----------
def b_heal(c):
    line = OOC_DRINK_HEAL_HP if S.drinking(c) else OOC_HEAL_HP  # issue 17: a cast ends the drink
    low = [p for p in people(c) if p["hp"] < line and p["dist"] <= CAST_RANGE_YD]
    if not low:
        return None
    p = min(low, key=lambda x: (x["hp"], x["name"]))
    lh = downrank(c, "Lesser Heal", p) if not c.flags.get("walking") else None  # no cast bar while walking
    rn = top(c, RENEW) if not renewed(c, p["id"]) else None
    spells = [s for s in (lh, rn) if s]
    if not spells:
        return None
    return cast(spells[0], target_of(c, p), spells[1:], why=f"out of combat {p['name']} {p['hp']}%")


def b_buffs(c):
    """[B] out of combat, after the heal below 70 % (Supervisor for the user 2026-12-08, audit H1 / H6): Power Word:
    Fortitude on whoever of the five lacks it (BUFF_ORDER: alive, within 30 yd, status read; by his id, its own id on
    itself), then Inner Fire on itself (range 0, no target); only a missing buff, never a refresh; mana >= BUFF_MANA %,
    not drinking (a cast ends the drink). One cast, the others needed as its fallbacks. An accepted buff that did not
    land waits (party: 10 s doubling to 60 s; Inner Fire: shared.self_buff_check, 30 s doubling to 240 s)."""
    pct, _cur = mana(c)
    if pct is None or pct < BUFF_MANA or S.drinking(c):
        return None
    opts = S.party_buff_todo(c, PARTY_BUFFS) + S.self_buff_todo(c, SELF_BUFFS)
    return S.buff_action(c, opts) if opts else None


# ---------- [C] in combat ----------
def c2_danger(c):
    """Emergency heal on ONE person: the main in danger, else Owenheal, else the teammate whose hp in 3 s is lowest.
    One cast action whose fallbacks follow the md's order, so a spell that fails hands over in the same round:
    self: Desperate Prayer -> Power Word: Shield (no Weakened Soul) -> Heal -> Lesser Heal -> Renew (top ranks);
    others: Power Word: Shield (no Weakened Soul) -> Heal -> Lesser Heal -> Renew.
    Walking to the safe spot: instants only. Walking for anything else (issue 3): an instant when one is ready, else
    stop here (one action) so the next round casts the bar.
    Held in place in a retreat (flags["no_walk"], shared.r_held; Supervisor 2026-12-08, msg_1f58903c6869 "治疗定身时照常
    读条治疗"): no walk and no follow to anybody; the first in danger (same order) it can heal from where it stands."""
    ds = dangers(c)
    if not ds:
        return None
    if not c.flags.get("no_walk"):
        return danger_heal(c, ds[0])
    for p in ds:
        act = danger_heal(c, p)
        if act is not None:
            return act
    return None


def danger_heal(c, p):
    """c2_danger's heal on p (an entry of dangers()): an action, HOLD, or None (the rules below / the next one)."""
    no_walk = bool(c.flags.get("no_walk"))
    why = f"danger {p['name']} {p['hp']}% (3 s: {p['ahead']:.0f}%)"
    tgt = target_of(c, p)
    shield = top(c, PWS) if not weakened(c, p["id"]) else None
    renew = top(c, RENEW) if not renewed(c, p["id"]) else None
    bars = [s for s in (top(c, "Heal"), top(c, "Lesser Heal")) if s]
    if p["role"] != "self":
        if los_fails(c, p["id"]) >= LOS_FAILS and p["dist"] > LOS_STAND_YD + 2:
            if no_walk:
                return None  # held: no follow; no casts into the wall either
            act = sight_follow(c, "C2_danger/los", p, why)
            if act is not None:
                return act
            spotlog.none(c, "C2_danger/los", None, "the rules below", why=f"{why}: no line of sight",
                         anchor=p["name"], follow="refused or timed out lately")
            return None  # no follow now: no casts into the wall, the rules below go on (fix review 2)
        if p["dist"] > APPROACH_OVER_YD:
            spot = None if no_walk else approach_spot(c, p)
            if spot:
                spotlog.pick(c, "C2_danger/approach", spot, RS.source(c.flags["walk_cands"]), anchor=p["name"],
                             why=f"{why}: out of range", cands=c.flags["walk_cands"])
            elif not no_walk:
                spotlog.none(c, "C2_danger/approach", c.flags.get("walk_cands"), "no walk", why=f"{why}: out of range",
                             anchor=p["name"])
            act = go(c, spot, f"{why}: out of range") if spot else None
            if act:
                return act
            if p["dist"] <= CAST_RANGE_YD:
                inst = [s for s in (shield, renew) if s]  # 36-40 yd: the shield, else Renew (fix review 2)
                if inst:
                    return cast(inst[0], p["id"], inst[1:],
                                why=why + (" (walking in)" if spot else " (held, no walk)" if no_walk
                                           else " (no clear spot to walk to)"))
            # walking in: keep walking (the round is the walk's); no clear spot: the rules below go on (fix review 2:
            # a HOLD here left the tank 5 yd away unhealed and the healer standing in melee for rounds)
            return HOLD if spot else None
    instants = [s for s in ([top(c, DP)] if p["role"] == "self" else []) + [shield] if s]
    walking = bool(c.flags.get("walking"))
    if walking and not safe_walk(c):
        if instants and not S.gcd(c):
            return cast(instants[0], tgt, instants[1:] + ([renew] if renew else []), why=why + " (walking)")
        if bars:
            return S.stop_here(c, f"{why}: stop walking for {bars[0]['name']}")
        return cast(renew, tgt, why=why + " (walking)") if renew else None
    spells = instants + ([] if walking else bars) + ([renew] if renew else [])
    # nothing castable (all cooling): the rules below go on, so a hit healer still walks to its safe spot (fix review 2)
    return cast(spells[0], tgt, spells[1:], why=why) if spells else None


def safe_candidates(c):
    """The safe spot: a WALKED point, its own trail or a teammate's (realspots.RETREAT; user 2026-12-04 "后退只能用
    走过的，队友的也算"), at most 30 yd from the anchor, 12 yd from every mob fighting the party and 15 yd from every
    hostile mob that has not started or is crowd-controlled (issue 8), reached by a straight walk 10 yd clear of those
    (issue 5), out of hostile ground areas, not voided, not where it stands, not on another floor; the shortest walk.
    -> [that point] or []. flags["safe_cands"]: the candidate counts (picked: whose trail, which point)."""
    spots = S.mob_spots(c)
    anc = anchor(c)
    void = c.memory.get("safe_void") or []
    aoe = [(a["center"], float(a.get("radius") or 0)) for a in c.me.get("hostile_aoe") or [] if a.get("center")]
    here = c.my["pos"]

    def test(pt):
        pos = pt["pos"]
        if anc is not None and dist(pos, anc) > SAFE_ANCHOR_YD:
            return "anchor_far"
        if any(dist(pos, v) < SAFE_VOID_YD for v in void):
            return "void"
        if any(dist(pos, ctr) <= r + AOE_MARGIN_YD for ctr, r in aoe):
            return "ground_aoe"
        if RS.other_level(pos, here, anc):
            return "other_level"
        bad = S.spot_ok(c, pos, spots=spots, fight_yd=SAFE_FIGHT_MOB_YD, idle_yd=SAFE_IDLE_MOB_YD)
        if bad:
            return bad
        return "here" if dist(pos, here) <= ARRIVE_YD else None  # hit where it stands: that spot is not safe

    best, cands = RS.choose(c, RS.gather(c, RS.RETREAT), test, retreat=True)
    if best and best["source"] == "own":
        cands["trail_n"] = best["n"]
    c.flags["safe_cands"] = cands
    return [best["pos"]] if best else []


def safe_why(c, attacked, repick=False):
    if repick:
        return "still attacked 6 s after the last pick"
    if attacked:
        return "attacked"
    return "a mob casts at it" if not c.me.get("hostile_aoe") else "in a hostile ground area"


def c3_safe(c):
    attacked = bool(attackers(c))
    if not (attacked or hit_by_cast(c)) or c.flags.get("mode"):
        return None
    m, s = c.memory, c.memory.get("safe")
    if s and not s["arrived"]:
        spotlog.resume(c, "C3_safe_spot", s["to"], anchor_name(c))
        act = go(c, s["to"], "safe spot")
        if act:
            return act
        c.flags["mode"] = "safe"  # on the way: only Renew on C4's first this round
        return None
    repick = False
    if s and s["arrived"]:
        if main_seen(c) is False:
            m.setdefault("safe_void", []).append(s["to"])  # no line of sight to the main from there: the next spot
            spotlog.void(c, "C3_safe_spot", s["to"], "no line of sight to the main from there")
        elif not (attacked and c.now - s["picked"] >= SAFE_REPICK_S):
            return None  # there: heal standing (C4)
        else:
            repick = True
    spots = safe_candidates(c)
    main = c.main
    why = safe_why(c, attacked, repick)
    if spots:
        m["safe"] = {"to": spots[0], "picked": c.now, "arrived": False}
        spotlog.pick(c, "C3_safe_spot", spots[0], RS.source(c.flags["safe_cands"]), anchor=anchor_name(c), why=why,
                     cands=c.flags["safe_cands"])
        return go(c, spots[0], "safe spot") or None
    fade = attacked and main and dist(c.my["pos"], main.get("pos")) <= FADE_MAIN_YD and top(c, FADE)
    spotlog.none(c, "C3_safe_spot", c.flags.get("safe_cands"), "Fade" if fade else "heal where it stands", why=why,
                 anchor=anchor_name(c))
    if fade:
        return cast(top(c, FADE), None, why="attacked, no safe spot, main near")
    return None


def c4_order(c):
    """Below the Heal line first, then below the Renew line; in each: main -> self -> others (lowest hp, then the
    fastest loss)."""
    role = {"main": 0, "self": 1, "mate": 2}
    out = []
    for p in people(c):
        if p["hp"] >= RENEW_LINE[p["role"]]:
            continue
        tier = 0 if p["hp"] < HEAL_LINE[p["role"]] else 1
        out.append((tier, role[p["role"]], p["hp"], -p["loss"], p["name"], p))
    return [x[-1] for x in sorted(out, key=lambda x: x[:5])]


def c4_heal(c, order=None):
    """C4's regular heal on the people of c4_order (order: only these, in this order: 撤退 b's mobbed teammates)."""
    pct, cur = mana(c)
    if pct is not None and pct < OOM:
        return None  # mana only for emergencies
    order = c4_order(c) if order is None else order
    mode = c.flags.get("mode")
    instant = bool(mode or c.flags.get("walking"))
    if mode == "safe":
        order = order[:1]  # walking to the safe spot: Renew on the first only
    # issue 3 / 9: no walking to anybody while someone is in danger, Owenheal is attacked or it just settled; held in
    # place in a retreat either (flags["no_walk"], Supervisor 2026-12-08 msg_1f58903c6869: the next one in reach)
    stay = bool(dangers(c)) or bool(attackers(c)) or settling(c) or bool(c.flags.get("no_walk"))
    for p in order:
        tid, why = target_of(c, p), f"{p['name']} {p['hp']}%"
        renew = top(c, RENEW) if not renewed(c, p["id"]) else None
        if p["role"] != "self" and not mode:  # mode: C3 owns the walking this round
            if los_fails(c, p["id"]) >= LOS_FAILS and p["dist"] > LOS_STAND_YD + 2:
                act = None if stay else sight_follow(c, "C4_heal/los", p, why)
                if act is not None:
                    return act
                if not stay:
                    spotlog.none(c, "C4_heal/los", None, "the next one", why=f"{why}: no line of sight",
                                 anchor=p["name"], follow="refused or timed out lately")
                continue  # blocked from here and no follow to him now: the next one
            if p["dist"] > APPROACH_OVER_YD:
                spot = None if stay else approach_spot(c, p, anchored=True)
                if spot:
                    spotlog.pick(c, "C4_heal/approach", spot, RS.source(c.flags["walk_cands"]), anchor=p["name"],
                                 why=f"{why}: out of range", cands=c.flags["walk_cands"])
                elif not stay:
                    spotlog.none(c, "C4_heal/approach", c.flags.get("walk_cands"), "no walk",
                                 why=f"{why}: out of range", anchor=p["name"])
                act = go(c, spot, f"{why}: out of range") if spot else None
                if act:
                    return act
                if renew and p["dist"] <= CAST_RANGE_YD:
                    return cast(renew, tid, why=why + (" (walking in)" if spot else " (no walk)"))
                if spot and c.flags.get("walking"):
                    return HOLD  # walking in to him
                continue
        if instant:  # walking: no cast bar, only Renew
            if renew and p["dist"] <= CAST_RANGE_YD:
                return cast(renew, tid, why=why + " (walking)")
            continue
        if p["hp"] < HEAL_LINE[p["role"]]:
            names = ("Lesser Heal", "Heal") if pct is not None and pct < LOW_MANA else ("Heal", "Lesser Heal")
            reserve = (c.spell(RESERVE_SPELL) or {}).get("cost") or 0
            spells = [s for s in (downrank(c, n, p) for n in names) if s]
            if cur is not None:
                spells = [s for s in spells if cur - (s.get("cost") or 0) >= reserve]
            if renew:
                spells.append(renew)
            if spells:
                return cast(spells[0], tid, spells[1:], why=why)
            continue
        if renew:
            return cast(renew, tid, why=why)
    return None


def r_heal(c):
    """Retreating (common/retreat.py). User 2026-12-07: "撤退时，除非救急，否则不加血" — only someone in danger (C2's line:
    below DANGER_HP now or in DANGER_AHEAD_S, the dangers() order main -> self -> others) gets a heal, and only an
    instant (a cast bar would stop the run): himself Desperate Prayer -> Power Word: Shield -> Renew, the others the
    shield -> Renew. Any other heal draws the chasers: 2026-12-06 20:54 and 2026-12-07 00:33 it renewed / shielded the
    tank (85 %, 73 %) while running, the mobs turned on it and it died both times. (Someone mobbed, 撤退 b: the
    MOBBED rows before the walk heal a mobbed teammate standing, mobbed_instant after this rule gives the mobbed
    instants.)"""
    pct, _cur = mana(c)
    if pct is not None and pct < OOM:
        return None
    for p in dangers(c):
        if p["dist"] > CAST_RANGE_YD or (p["role"] != "self" and los_fails(c, p["id"]) >= LOS_FAILS):
            continue
        dp = top(c, DP) if p["role"] == "self" else None
        shield = top(c, PWS) if not weakened(c, p["id"]) else None
        renew = top(c, RENEW) if not renewed(c, p["id"]) else None
        spells = [s for s in (dp, shield, renew) if s]
        if spells:
            return cast(spells[0], target_of(c, p), spells[1:],
                        why=f"retreat, danger {p['name']} {p['hp']}% (3 s: {p['ahead']:.0f}%)")
    return None


def self_hit(c):
    """Owenheal itself is hit this round: STAND_HIT_MOBS or more mobs on it (attackers(), as mobbed() counts them)."""
    return len(attackers(c)) >= STAND_HIT_MOBS


def r_self_guard(c):
    """Retreating and hit (Supervisor 2026-12-08, msg_06232534b4a9: "撤退中治疗只要正在被打（1 只以上），就提前护自己——没有
    Weakened Soul 且血 <80% 放盾，血 <70% 补 Renew，绝望祷言照旧只在 <20% 救急。救急线 20% 太晚，挨着打的治疗应该先上盾"):
    Power Word: Shield on itself below SELF_SHIELD_HP with no Weakened Soul, else Renew below SELF_RENEW_HP when its
    own has run out; instants only (the run goes on: in the rounds the walk leaves free, after instant_heal's
    emergencies, before mobbed_instant); mana below OOM: nothing (as r_heal). Desperate Prayer is not here: it stays
    r_heal's emergency (below DANGER_HP)."""
    pct, _cur = mana(c)
    if pct is not None and pct < OOM:
        return None
    hp = c.my.get("hp_pct")
    if not isinstance(hp, (int, float)) or isinstance(hp, bool):
        return None
    me = c.my["id"]
    shield = top(c, PWS) if hp < SELF_SHIELD_HP and not weakened(c, me) else None
    renew = top(c, RENEW) if hp < SELF_RENEW_HP and not renewed(c, me) else None
    spells = [s for s in (shield, renew) if s]
    if spells:
        return cast(spells[0], None, spells[1:], why=f"retreat, hit by {len(attackers(c))}: itself {hp}%")
    return None


def t_heal(c, why=None):
    """Travelling, hold fire (module 2, user 2026-12-06: "治疗只用瞬发"): instants only, a cast bar would stop the walk.
    In c4_order (below the Heal line first; main -> self -> others), in cast range and in sight: Power Word: Shield on
    an attacked one below his Heal line (no Weakened Soul), else Renew when his has run out."""
    pct, _cur = mana(c)
    if pct is not None and pct < OOM:
        return None
    for p in c4_order(c):
        if p["dist"] > CAST_RANGE_YD or (p["role"] != "self" and los_fails(c, p["id"]) >= LOS_FAILS):
            continue
        hit = bool((c.members.get(p["name"]) or {}).get("attacked"))
        shield = top(c, PWS) if hit and p["hp"] < HEAL_LINE[p["role"]] and not weakened(c, p["id"]) else None
        renew = top(c, RENEW) if not renewed(c, p["id"]) else None
        spells = [s for s in (shield, renew) if s]
        if spells:
            return cast(spells[0], target_of(c, p), spells[1:], why=f"{why or S.travel_why(c)}: {p['name']} {p['hp']}%")
    return None


def potion_order(c, missing):
    """The mana potions to try, in order: the level allows them; the biggest whose least mana fits in what is missing
    first (none wasted), then the smaller ones, then the bigger ones (some wasted, better than none)."""
    lvl = c.me.get("level")
    lvl = lvl if isinstance(lvl, int) and not isinstance(lvl, bool) else None
    usable = [p for p in MANA_POTIONS if lvl is None or p[1] <= lvl]
    fits = [p for p in usable if p[2] <= missing]            # biggest first (the table is biggest first)
    big = [p for p in reversed(usable) if p[2] > missing]    # smallest of the too-big ones first
    return [p[0] for p in fits + big]


def c2_mana_potion(c):
    """In a fight, mana at or below POTION_MANA_PCT % and the potions' cooldown over: drink a mana potion (user
    2026-12-05 "增加使用法力药水的逻辑"). One use_item action, the other potions as its fallback; one not in the bags is
    left out for a while by the executor (ctx.item_ready). After C2_danger: a heal for someone in danger comes first."""
    pct, cur = mana(c)
    if pct is None or pct > POTION_MANA_PCT:
        return None
    if c.now - c.memory.get("potion_t", -1e9) < POTION_CD_S:
        return None
    mx = (c.me.get("power") or {}).get("max")
    missing = (float(mx) - float(cur)) if isinstance(mx, (int, float)) and isinstance(cur, (int, float)) else 0.0
    names = [n for n in potion_order(c, missing) if c.item_ready(n)]
    if not names:
        return None
    a = {"do": "use_item", "item": names[0], "why": f"mana {pct}% ({cur}/{mx}): {names[0]}"}
    if len(names) > 1:
        a["fallback"] = [{"item": n} for n in names[1:]]
    return a


def c5_swp(c):
    """Shadow Word: Pain on a mob hitting the main 3 s or more (not a sheep / gouged mob, hp >= SWP_MOB_HP, not cast on
    it within 18 s, in range where it stands): the main's own target first, else the nearest to the main within 10 yd.
    Only with mana >= SWP_MANA and nobody below the Renew line (c4_order empty: the mana is for heals; 2026-12-08)."""
    if c.flags.get("mode") or not c.main or not c.main.get("pos"):
        return None
    pct, _ = mana(c)
    s = top(c, SWP)
    if s is None or pct is None or pct < SWP_MANA:
        return None
    if c4_order(c):
        return None  # someone below the Renew line (C4 had nothing to cast on him this round): no DoT
    rng = s.get("range") or 30
    since, done = c.memory.get("on_main", {}), c.memory.get("swp", {})
    asleep = c.marked("sheep", "gouge")  # damage would wake them
    main_target = ((c.collected.get(c.main["name"]) or {}).get("target") or {}).get("id")
    cands = []
    for x in c.mobs:
        if x.get("attacking") != c.main["name"] or not x.get("pos") or x["id"] in asleep:
            continue
        if c.now - since.get(x["id"], c.now) < SWP_ON_MAIN_S or (x.get("hp_pct") or 0) < SWP_MOB_HP:
            continue
        if c.now - done.get(x["id"], -1e9) < SWP_EVERY_S or dist(c.my["pos"], x["pos"]) > rng:
            continue
        d_main = dist(x["pos"], c.main["pos"])
        if x["id"] == main_target:
            cands.append((0, 0.0, x["id"], x))          # the main's own target first
        elif d_main <= SWP_NEAR_MAIN_YD:
            cands.append((1, d_main, x["id"], x))       # else another mob on the main, nearest to it
    if not cands:
        return None
    x = min(cands)[3]
    return cast(s, x["id"], why=f"{x['name']} on {c.main['name']}")


def fight(c):
    return c.flags.get("fight")


def c1_sight_follow(c):
    """While walking to someone out of sight (sight_follow): it is over once Owenheal's own look shows him in cast
    range (it heals him next round), within LOS_FOLLOW_CLOSE_YD, after LOS_CHASE_MAX_S of walks to him one after
    another without seeing him ("gave up", lf["since"]: Supervisor msg_7336a6783da6 (2), review-small2-followup2-
    20261210; before the timeout, which a walk taken over at an "arrived" end may reach in the same round, and before
    "arrived", which would let the rules below start the next walk at once), after LOS_FOLLOW_MAX_S, within ARRIVE_YD
    of the point it walked to (lf["to"], the last one sent) while he is still beyond LOS_FOLLOW_CLOSE_YD ("arrived": he
    moved on and nobody re-sent the walk, review-small2-followup-20261210 item 1, Supervisor msg_19a5fe3bbf60:
    C2_danger walks only to whom it heals, C4_heal to nobody while someone is in danger or Owenheal is hit, so it stood
    there "walking" up to LOS_FOLLOW_MAX_S), or when he is gone (dead, away): a stop where it stands (shared.stop_here,
    as the follow's stop_follow before) while its walk still goes, else nothing (the rules below act at once; after
    "arrived" they may start a new walk to him). Otherwise None: the rules below go on (they hold, cast instants, or
    re-send the walk as he moves: sight_follow in C2_danger / C4_heal; review-small2-20261210 item 1)."""
    lf = los_following(c)
    if not lf:
        return None
    p = next((x for x in people(c) if x["id"] == lf["id"]), None)
    if p is None:
        why = "gone"
    elif sees(c, p) and p["dist"] <= CAST_RANGE_YD and (not lf["seen0"] or c.now - lf["t"] >= LOS_FOLLOW_SEEN_S):
        why = "sees him"
    elif p["dist"] <= LOS_FOLLOW_CLOSE_YD:
        why = "close"
    elif c.now - lf.get("since", lf["t"]) >= LOS_CHASE_MAX_S:
        why = "gave up"
    elif c.now - lf["t"] >= LOS_FOLLOW_MAX_S:
        why = "timeout"
    elif dist(c.my["pos"], lf["to"]) <= ARRIVE_YD:
        why = "arrived"
    else:
        return None
    end_sight_follow(c, why, p)
    mv = c.memory.get("move")
    if mv and dist(mv["to"], lf["to"]) <= 0.01:
        return S.stop_here(c, f"walked to {lf['name']} out of sight: {why}")
    return None


def c_stop_follow(c):
    """In a fight: leave the server follow (it drags the healer into melee, breaks cast bars). The walk to someone
    out of sight is a move, which ends a server follow anyway."""
    return None if los_following(c) else S.stop_follow(c)


def bar_s(c, e):
    return cast_time(e, c)


def busy(c):
    """Its cast bar runs (memory busy_until, as C0_casting)."""
    return c.now < c.memory.get("busy_until", 0)


def c0_self_save(c):
    """During its own cast bar only its self-save may cut it (C, Supervisor for the user msg_93b5c09eaa35, a bug fix:
    "读条中只有 C2_danger 救自己（Desperate Prayer、Shield）可以在 GCD 过后顶掉读条，其他都等读条结束"): Owenheal itself in
    danger by C2's line (dangers(): below DANGER_HP now or in DANGER_AHEAD_S at its loss rate) -> Desperate Prayer, else
    Power Word: Shield on itself (no Weakened Soul), top ranks, one cast with the other as its fallback (C2_danger's
    self order without its bars and Renew). The server takes a cast during the bar only after the global cooldown
    and then cancels the bar (Southshore 2026-12-08), so the rows wrap this in no_cast_in_gcd(hold=False): inside the
    global cooldown the casting row below holds. Else None: the casting row holds (no heal on anyone else, no Renew,
    no walk, follow, stop_follow or potion while the bar runs)."""
    me = next((p for p in dangers(c) if p["role"] == "self"), None)
    if me is None:
        return None
    shield = top(c, PWS) if not weakened(c, me["id"]) else None
    spells = [s for s in (top(c, DP), shield) if s]
    if not spells:
        return None
    return cast(spells[0], None, spells[1:],
                why=f"self-save during its cast bar: {me['hp']}% (3 s: {me['ahead']:.0f}%)")


# its own cast bar (C, Supervisor msg_93b5c09eaa35): the self-save row first (an action after the global cooldown, else
# None), then the hold; C_fight names them C0_self_save / C0_casting, ROOTED and R_retreat's MOBBED (only for 撤退 b's
# own bars there, b_busy) and rooted_bar (only for a ROOTED row's bar once the root is over) self_save / casting
SELF_SAVE_IN_BAR = S.no_cast_in_gcd(c0_self_save, hold=False)


# Held in place in a retreat, rooted (shared.retreat_group(rooted=...); a stun sends nothing, before these rows;
# Supervisor for the user 2026-12-08, msg_1f58903c6869 "治疗定身时照常读条治疗"): its fight heals with cast bars, as in
# C_fight, walking to nobody (flags["no_walk"]: c2_danger / c4_heal go on to the next one in reach). The retreat's
# "除非救急，否则不加血" (user 2026-12-07) is for the run: while rooted it cannot run. The first row that decides wins,
# else the group's hold. Then-functions: HOLD (wait), SELF_SAVE_IN_BAR (its self-save during its bar after the global
# cooldown, else None), the C_fight rules wrapped as there (no cast in the global cooldown: HOLD; a cast bar while the
# server follow is on: stop_follow first). The TREE builds every row's then with shared.bar_marked(kind "root"): a bar
# one of them started, still running when the root is over, is read out before the walk (R_retreat/rooted_bar;
# Supervisor msg_b6ee00c67622 "定身结束时，按定身表读的条读完再走").
ROOTED = (
    # row          condition        then
    ("self_save",  busy,            SELF_SAVE_IN_BAR),   # 读条中只救自己（绝望祷言、盾），GCD 过后可顶掉读条（Supervisor 改动 C）
    ("casting",    busy,            lambda c: HOLD),                                           # 读条中：不打断
    ("C2_danger",  lambda c: True,  S.no_cast_in_gcd(S.unfollow_first(c2_danger, bar_s))),     # 濒危救治（含自己的
                                                                                               # 绝望祷言、盾）
    ("C4_heal",    lambda c: True,  S.no_cast_in_gcd(S.unfollow_first(c4_heal, bar_s))),       # 常规治疗，照常读条
)


# ---------- 撤退 b: someone mobbed in a retreat ----------
# Supervisor msg_55b3a13596e0 for the user, who decided by the scorecard orca/scorecard-guard-changes-20261208.md #4
# ("撤退中有人被 ≥3 只追打且血 <50% → 治疗照常加血（不只救急）"; it overrides his earlier "暂时不需要优化撤退方案" and, for
# this case, his "撤退时，除非救急，否则不加血" of 2026-12-07). 2026-12-08 18:44:56 Owenheal itself was at 42 % with 3 mobs
# on it (5 at 27 %), 19:11:17 Owenfrost at 39 % with 5 on him 2-12 yd away; between the legs it cast only instants
# (Desperate Prayer, Shield, Renew) and both died. The case (mobbed_track, prepare): someone within CAST_RANGE_YD has
# MOBBED_MOBS or more mobs on him and is below MOBBED_HP %. Then, after review-retreat-ab-20261208 and the
# Supervisor's msg_f64cda038366:
#   - the cast bars are for the mobbed teammates only, lowest hp first (review item 1: C4's fight order healed the
#     main first; my reading of "照常加血", the Supervisor may overrule): R_retreat/mobbed_heal (the MOBBED rows,
#     before the walk) stands to cast for them as C_fight would (C2's emergency heal, C4's heal);
#   - it stands only while stand_why() is None: Owenheal itself is not mobbed (decision 1: then it walks its way back
#     as its rule "hit -> move away first" says and casts instants only) and not hit at all (Supervisor
#     msg_fc2927e4bdde no. 1: one mob on it, attackers() as mobbed() counts them, is enough: it walks its way back
#     with instants, as when it is mobbed itself), the main is within MOBBED_MAIN_YD (30, as
#     C3 / C4 keep to the main in a fight: review item 2, so the party never runs far from a healer that stopped), it
#     has stood less than MOBBED_STAND_MAX_S (8) in this retreat (decision 2, counted from the stop until the walk's
#     next move: stand_track), and nobody else comes first in C2's danger order (his emergency instant is the
#     retreat's instant_heal, between the walk's moves, as before);
#   - walking, the mobbed people get instants between the walk's moves (mobbed_instant, after instant_heal): Owenheal
#     itself Power Word: Shield -> Renew -> Desperate Prayer (decision 1), a teammate the shield -> Renew;
#   - in the global cooldown the rows hold only while it stands; walking they leave the round to the walk (item 4).
# After review-retreat-ab-followup-20261208 and the Supervisor's msg_2bc12abbf6b8: a stop (and a HOLD in the global
# cooldown) only when the cast can still go out next round, the main within 30 yd after a round's walk (item 3);
# walking, the C4 row's instants wait for mobbed_instant after the walk, C2's emergency instant still goes out at once
# (item 4); mobbed_cap only when the 8 s are really used up (item 5); a hold in place (retreat_rooted on) is no stand
# (item 6); a bar a MOBBED row started before a mob turned on it runs out (casting row, as C0 in a fight), then it
# walks; a bar of before the retreat holds nothing (msg_d1208f0117a9, b_busy below), unless it is on a mobbed
# teammate and it may stand: then it is adopted as 撤退 b's (msg_b6ee00c67622, adopt_bar).
# Everybody else keeps the retreat's instant_heal (r_heal: only an emergency, only instants).
MOBBED_STAND_MAX_S = 8.0     # decision 2: per retreat, 撤退 b stands to cast at most this long in all
MOBBED_MAIN_YD = SAFE_ANCHOR_YD  # review item 2: it stands only while the main is this close (C3 / C4's 30 yd)
MOBBED_ROUND_S = 1.0         # a round: the stop before a bar, and the round after it until the walk's move goes out
MOBBED_RUN_YD_S = 7.0        # follow-up review item 3: how far the main may walk on in a round (the party's run speed)
STAND_HIT_MOBS = 1           # msg_fc2927e4bdde no. 1: Owenheal itself hit by this many mobs never stands to cast
SELF_SHIELD_HP = 80          # msg_06232534b4a9: retreating and hit, Owenheal shields itself below this hp % ...
SELF_RENEW_HP = 70           # ... and renews itself below this one (Desperate Prayer stays the < DANGER_HP emergency)


def attacker_ids(c, p):
    """Ids of the mobs attacking member p (an entry of people()): for Owenheal itself attackers(); for a teammate his
    record's attackers and any mob whose target he is, crowd-controlled and dead ones left out (as attackers())."""
    if p["role"] == "self":
        return attackers(c)
    rec = c.collected.get(p["name"]) or {}
    ids = {str(a.get("id")) for a in rec.get("attackers") or [] if a.get("id") is not None}
    ids |= {x["id"] for x in c.mobs if (x.get("target") or {}).get("id") == p["id"]}
    return ids - S.controlled(c) - set(c.flags.get("dead") or ())


def mobbed(c):
    """The people within CAST_RANGE_YD with MOBBED_MOBS or more mobs on them (attacker_ids) and below MOBBED_HP %,
    lowest hp first (then the name; "most urgent first"): [(p, mobs)]; once a pass (flags["mobbed"])."""
    if "mobbed" not in c.flags:
        out = []
        for p in people(c):
            if p["dist"] <= CAST_RANGE_YD and p["hp"] < MOBBED_HP:
                k = len(attacker_ids(c, p))
                if k >= MOBBED_MOBS:
                    out.append((p, k))
        c.flags["mobbed"] = sorted(out, key=lambda x: (x[0]["hp"], x[0]["name"]))
    return c.flags["mobbed"]


def mobbed_mates(c):
    """The mobbed teammates (mobbed() without Owenheal), lowest hp first: the ones 撤退 b stands to cast for."""
    return [p for p, _k in mobbed(c) if p["role"] != "self"]


def main_yd(c):
    """How far the main is from Owenheal; None without a main (or its position)."""
    return round(dist(c.my["pos"], c.main["pos"]), 1) if c.main and c.main.get("pos") else None


def stand(c):
    """撤退 b's stand in this retreat: memory["mobbed_stand"] = {"since" (the retreat's), "s" (seconds of the stands
    that are over), "t" (when the current one began, None while it walks), "at" (where), "act" (the last action that
    kept it there), "capped" (the cap line written)}; a new retreat starts it anew."""
    since = S.retreat(c).get("since")
    st = c.memory.get("mobbed_stand")
    if not st or st.get("since") != since:
        st = c.memory["mobbed_stand"] = {"since": since, "s": 0.0, "t": None, "at": None, "act": None,
                                         "capped": False}
    return st


def stood_s(c):
    """Seconds 撤退 b has kept Owenheal standing in this retreat, the current stand included."""
    st = stand(c)
    return st["s"] + (c.now - st["t"] if st["t"] is not None else 0.0)


def room_s(c, before):
    """Seconds a cast bar may take (decision 2) when it starts after `before` more rounds (0: now; 1: after the stop
    while it walks, or after a HOLD in the global cooldown): what is left of MOBBED_STAND_MAX_S in this retreat less
    those rounds and the round after the bar until the walk's move."""
    return MOBBED_STAND_MAX_S - stood_s(c) - MOBBED_ROUND_S * (1 + before)


def main_near_next(c):
    """Follow-up review item 3: will the main still be within MOBBED_MAIN_YD next round, when it walks on a round at
    MOBBED_RUN_YD_S (the stop or the global cooldown's HOLD is for a bar that starts next round; with the main beyond
    30 yd by then, stand_why says main_far and that round was stood for nothing)? Unknown main: False."""
    yd = main_yd(c)
    return yd is not None and yd + MOBBED_RUN_YD_S * MOBBED_ROUND_S <= MOBBED_MAIN_YD


def cap_note(c, member):
    """The cap line, once a retreat (decision 2: "log ... the cap being reached")."""
    st = stand(c)
    if st["capped"]:
        return
    st["capped"] = True
    since = S.retreat(c).get("since")
    S.retreat_log(c, {"retreat": "mobbed_cap", "member": member, "stood_s": round(stood_s(c), 1),
                      "cap_s": MOBBED_STAND_MAX_S, "main_yd": main_yd(c),
                      "after_s": round(c.now - since, 1) if isinstance(since, (int, float)) else None})


def stand_why(c):
    """Why 撤退 b may not stand to cast this pass, None when it may: "self" (Owenheal itself mobbed, decision 1),
    "hit" (Owenheal itself hit by STAND_HIT_MOBS or more mobs, not mobbed: attackers(), the way mobbed() counts them;
    Supervisor msg_fc2927e4bdde no. 1), "no_mate" (no mobbed teammate), "no_main", "main_far" (the main beyond
    MOBBED_MAIN_YD, review item 2), "cap" (no round left of MOBBED_STAND_MAX_S in this retreat, decision 2),
    "danger_first" (someone not mobbed comes first in C2's danger order among the ones it can heal from here, within
    CAST_RANGE_YD and in sight: the retreat's instant_heal heals him between the walk's moves)."""
    mob = mobbed(c)
    if any(p["role"] == "self" for p, _k in mob):
        return "self"
    if len(attackers(c)) >= STAND_HIT_MOBS:
        return "hit"
    mates = mobbed_mates(c)
    if not mates:
        return "no_mate"
    yd = main_yd(c)
    if yd is None:
        return "no_main"
    if yd > MOBBED_MAIN_YD:
        return "main_far"
    if stood_s(c) + MOBBED_ROUND_S > MOBBED_STAND_MAX_S:
        return "cap"
    ds = [p for p in dangers(c) if p["dist"] <= CAST_RANGE_YD
          and (p["role"] == "self" or los_fails(c, p["id"]) < LOS_FAILS)]
    if ds and ds[0]["name"] not in {p["name"] for p in mates}:
        return "danger_first"
    return None


def stand_ok(c):
    return stand_why(c) is None


def stand_mark(c, act):
    """A MOBBED row keeps Owenheal in place this pass (its stop, a cast bar, an instant or the global cooldown's HOLD
    while it stands): the stand begins now unless it has already (stand)."""
    st = stand(c)
    if st["t"] is None:
        st["t"], st["at"] = c.now, list(c.my["pos"])
    if isinstance(act, dict):
        st["act"] = act   # a HOLD keeps the last one (the stop), which stand_track must not take for the walk's move


def stand_track(c):
    """Every pass of a retreat (mobbed_track): the stand is over once an action after its start moved Owenheal (the
    walk's move, any move or follow but the stop itself, its last action, c.last): its seconds up to that action go
    into stand()["s"]; also once it is held in place with the switch retreat_rooted on (its rooted group decides
    then: the hold is no stand of 撤退 b, a later stop or bar starts a new one). While it lasts, the walk will log its
    leg anew when it goes on (its leg_t from there, so a stuck line does not count the stand as walking time)."""
    st = c.memory.get("mobbed_stand")
    if not st or st.get("since") != S.retreat(c).get("since") or st.get("t") is None:
        return
    if S.rooted_on(c) and S.holding(c) is not None:
        stand_end(c)   # follow-up review item 6: held in place it cannot walk anyway; that time is not 撤退 b's stand
        return
    last = c.last or {}
    a, lt = last.get("action"), last.get("t")
    if isinstance(a, dict) and isinstance(lt, (int, float)) and lt >= st["t"] and a != st.get("act") \
            and a.get("do") in ("move", "follow"):
        st["s"] += max(0.0, lt - st["t"])
        st["t"], st["at"], st["act"] = None, None, None
        return
    w = c.memory.get("retreat_walk") or {}
    if w.get("since") == st["since"]:
        w["leg"] = None


def stand_end(c):
    """The case is over while it stands: the stand ends now (the walk goes on this pass, or the retreat is over)."""
    st = c.memory.get("mobbed_stand")
    if st and st.get("t") is not None:
        st["s"] += max(0.0, c.now - st["t"])
        st["t"], st["at"], st["act"] = None, None, None


# 撤退 b's own cast bars (Supervisor msg_d1208f0117a9: "撤退例外——大撤退开始时马上走，丢掉正在读的条（撤退是保命，晚
# 1.5-3 秒起步比丢一个读条代价大）；撤退 b 允许的站着读条照旧"; reviews/review-retreat-ab-final-20261208.md item 1: a
# fight's bar running at the retreat's start was read out standing while Owenheal was hit, not counted in the 8 s).
# Only a bar a MOBBED row started (or adopted, b_adopt) holds the retreat in its self_save / casting rows; the ROOTED
# rows' bars the rooted_bar group before it holds (msg_b6ee00c67622); any other bar the walk drops
# (shared.bar_drop_mark). Kind "b" of shared.bar_mark / bar_learn / bar_busy: b_mark (b_row, when the row casts:
# memory["b_cast"]), b_learn (the next learn: memory["b_bar"] = {"t", "spell", "since"}), b_busy.
def b_mark(c, act):
    """b_row: a MOBBED row casts `act` -> marked for b_learn (shared.bar_mark, kind "b")."""
    S.bar_mark(c, act, "b")


def b_learn(c, last, do, ok, entry, t):
    """learn, right after shared.learn_common: was it the cast b_mark marked, accepted, with a bar -> memory["b_bar"]
    (shared.bar_learn, kind "b"); the mark goes with every action learnt."""
    S.bar_learn(c, last, do, ok, entry, t, "b")


def b_busy(c):
    """Its cast bar runs and a MOBBED row started (or adopted) it in this retreat (shared.bar_busy, kind "b"). Any
    other bar is not 撤退 b's: a ROOTED row's the rooted_bar group holds, one of the retreat's start the walk drops
    unless adopt_bar takes it."""
    return S.bar_busy(c, "b")


# 撤退 b adopts a bar of the retreat's start (Supervisor msg_b6ee00c67622, review-castbar-retreat-exception-20261209
# item 2: "撤退开始时治疗正在读、目标恰好被围且治疗能站，就把这个旧读条当作撤退 b 的读条读完，不重读"): its running bar
# (not 撤退 b's: the casting row above did not hold it) is on a mobbed teammate and it may stand (stand_ok): instead of
# the walk dropping it, or C4 cutting it with a new Heal on the same man (the first heal 1.6 s later), it is read out
# as 撤退 b's (b_bar from follow_cast_bar's record), its stand begins now and its rest counts in the 8 s. A bar of the
# retreat's start that a root kept is adopted the same way once the root is over; a ROOTED row's bar never is
# (adoptable; review-castbar-followups-20261209 item 2).
def adopt_mate(c):
    """The mobbed teammate (mobbed_mates) its running bar is on: its wait runs (busy), follow_cast_bar's record of it
    (memory["cast_bar"]) and the cast's own record (memory["cast_wait"], learn_common: its target id) are of the same
    cast. -> his entry of people(), else None."""
    cb, w = c.memory.get("cast_bar"), c.memory.get("cast_wait")
    if not busy(c) or not isinstance(cb, dict) or not isinstance(w, dict) or w.get("t") != cb.get("t"):
        return None
    tid = str(w.get("target"))
    return next((p for p in mobbed_mates(c) if str(p["id"]) == tid), None)


def adoptable(c):
    """MOBBED's adopt_bar: it may stand (stand_ok), its bar is on a mobbed teammate (adopt_mate) and what is left of
    it by the cast time (memory["cast_bar"]["own"]; a pushback is not counted, Supervisor msg_7f8ca3161ddc) fits in
    what is left of the 8 s (room_s, as a new bar of 撤退 b would). Its scope (review-castbar-followups-20261209 item
    2): a bar of the retreat's start, also one the root kept while rooted (adopted once the root is over, instead of
    the walk dropping it); never a bar a ROOTED row started (bar_busy "root", the switch not asked): with the switch on
    rooted_bar holds that one before these rows, and with the switch turned off once the root is over it goes as
    before msg_b6ee00c67622 (the walk drops it, or C4 decides): it is not a bar of the retreat's start."""
    if adopt_mate(c) is None or S.bar_busy(c, "root") or not stand_ok(c):
        return False
    return max(0.0, c.memory["cast_bar"].get("own", c.now) - c.now) <= room_s(c, 0)


def b_adopt(c):
    """MOBBED's adopt_bar: the running bar becomes 撤退 b's (memory["b_bar"] = its cast time, spell and this retreat:
    b_busy from now on, so the casting row holds it to its end and mobbed_track keeps the case on for it), its stand
    begins now (stand_mark: its rest counts in the 8 s), one {"cast_bar": "adopted", "spell", "member", "hp",
    "left_s", "after_s"} line (console 「读条」). -> HOLD (nothing sent: no new bar, no walk)."""
    p, m = adopt_mate(c), c.memory
    cb = m["cast_bar"]
    m["b_bar"] = {"t": cb["t"], "spell": cb.get("spell"), "since": S.retreat(c).get("since")}
    stand_mark(c, HOLD)
    S.cast_bar_log(c, {"cast_bar": "adopted", "spell": cb.get("spell"), "member": p["name"], "hp": p["hp"],
                       "left_s": round(m["busy_until"] - c.now, 2), "after_s": round(c.now - cb["t"], 2)})
    return HOLD


def mobbed_why(c, name):
    """Why the case is over for member `name`: "gone" (dead, away, not read), "far" (out of CAST_RANGE_YD), "hp" (at
    MOBBED_HP % or more), "mobs" (fewer than MOBBED_MOBS on him)."""
    p = next((x for x in people(c) if x["name"] == name), None)
    if p is None:
        return "gone"
    if p["dist"] > CAST_RANGE_YD:
        return "far"
    return "hp" if p["hp"] >= MOBBED_HP else "mobs"


def mobbed_track(c):
    """Every pass (prepare): is the 撤退 b case on? flags["mobbed_on"] while in a retreat someone is mobbed (mobbed()),
    and after that while the cast bar a MOBBED row started runs out (b_busy: the walk would break it; any other bar
    does not keep it on). memory["mobbed"] = {"since"
    (the retreat's), "t0", "member" (the lowest one now), "stood0" (stood_s at its start)}; one line {"retreat":
    "mobbed", "member", "hp", "mobs", "yd", "main_yd", "stand" ("yes" or stand_why's reason), "after_s" (into the
    retreat)} when it begins, one {"retreat": "mobbed_end", "member", "why" (mobbed_why, or "retreat_over": the
    retreat ended or another began), "after_s", "hp", "main_yd", "stood_s" (this case's standing seconds),
    "retreat_stood_s" (this retreat's)} when it ends; the stand is tracked first (stand_track). The second pass of the
    round finds it in memory: no second line."""
    m = c.memory
    st = m.get("mobbed")
    since = S.retreat(c).get("since") if S.retreat_on(c) else None
    if st and st["since"] != since:
        m.pop("mobbed")
        p = next((x for x in people(c) if x["name"] == st["member"]), None)
        old = m.get("mobbed_stand") or {}
        if old.get("since") == st["since"] and old.get("t") is not None:
            old["s"] += max(0.0, c.now - old["t"])
            old["t"] = None
        total = old.get("s", 0.0) if old.get("since") == st["since"] else 0.0
        S.retreat_log(c, {"retreat": "mobbed_end", "member": st["member"], "why": "retreat_over",
                          "after_s": round(c.now - st["t0"], 1), "hp": p["hp"] if p else None, "main_yd": main_yd(c),
                          "stood_s": round(total - st.get("stood0", 0.0), 1), "retreat_stood_s": round(total, 1)})
        st = None
    if since is None:
        return
    stand_track(c)
    cur = mobbed(c)
    if cur:
        p, k = cur[0]
        if not st:
            st = m["mobbed"] = {"since": since, "t0": c.now, "member": p["name"], "stood0": stood_s(c)}
            S.retreat_log(c, {"retreat": "mobbed", "member": p["name"], "hp": p["hp"], "mobs": k,
                              "yd": round(p["dist"], 1), "main_yd": main_yd(c), "stand": stand_why(c) or "yes",
                              "after_s": round(c.now - since, 1) if isinstance(since, (int, float)) else None})
        st["member"] = p["name"]
        c.flags["mobbed_on"] = True
        if stand_why(c) == "cap":
            cap_note(c, (mobbed_mates(c) or [p])[0]["name"])   # its 8 s are used up: the cap line, once a retreat
    elif st:
        if b_busy(c):
            c.flags["mobbed_on"] = True  # its 撤退 b bar runs out first
            return
        m.pop("mobbed")
        stand_end(c)
        p = next((x for x in people(c) if x["name"] == st["member"]), None)
        total = stood_s(c)
        S.retreat_log(c, {"retreat": "mobbed_end", "member": st["member"], "why": mobbed_why(c, st["member"]),
                          "after_s": round(c.now - st["t0"], 1), "hp": p["hp"] if p else None, "main_yd": main_yd(c),
                          "stood_s": round(total - st.get("stood0", 0.0), 1), "retreat_stood_s": round(total, 1)})
        w = m.get("retreat_walk") or {}
        if w.get("since") == since:
            w["leg"] = None


def stood(rule, urgent=False):
    """The MOBBED rows: `rule` (a C_fight heal rule) judged as if Owenheal stood and walked to nobody: flags
    ["walking"] False (cast bars allowed) and flags["no_walk"] (no approach walk, no sight follow: the next one it can
    heal from where it stands, as when rooted), both put back after. A cast bar only when it fits in what is left of
    MOBBED_STAND_MAX_S (room_s: the stop round while it walks, the bar, the round until the walk's move: else it is
    dropped, with its fallbacks that do not fit either; nothing left: None, the walk goes on; the cap line is
    mobbed_track's, once stand_why says "cap": follow-up review item 5). Still walking its retreat leg: a cast with a
    cast bar becomes a stop here first (one action, the bar next round, as C2_danger does in a fight; a bar would stop
    the walk half way anyway), only while the main will still be within MOBBED_MAIN_YD next round (main_near_next,
    follow-up item 3); an instant first: None (follow-up item 4: the walk goes first, mobbed_instant after it casts
    the instants in the rounds the walk leaves free), except an `urgent` row's (C2_danger: an emergency instant goes
    out at once, the bars taken out of its fallbacks, as C2 does while walking in a fight; with None there the C4 row
    would stop for a bar first and the emergency would wait a round)."""
    def wrapped(c):
        f = c.flags
        walking, no_walk = f.get("walking"), f.get("no_walk")
        f["walking"], f["no_walk"] = False, True
        try:
            act = rule(c)
        finally:
            f["walking"], f["no_walk"] = walking, no_walk
        if not (isinstance(act, dict) and act.get("do") == "cast"):
            return act

        def secs(o):
            return cast_time(c.spell(o.get("spell")) or {}, c)

        room = room_s(c, 1 if walking else 0)
        spells = [{k: v for k, v in act.items() if k not in ("fallback", "why")}] + list(act.get("fallback") or [])
        fit = [o for o in spells if secs(o) <= 0 or secs(o) <= room]
        if walking and fit and secs(fit[0]) > 0:
            if not main_near_next(c):
                return None
            name = (c.spell(fit[0].get("spell")) or {}).get("name") or fit[0].get("spell")
            return S.stop_here(c, f"{act.get('why') or 'heal'}: stop walking for {name}")
        if walking:
            fit = [o for o in fit if secs(o) <= 0] if urgent else []
        if not fit:
            return None
        out = {"do": "cast", **{k: v for k, v in fit[0].items() if k != "do"}}
        if fit[1:]:
            out["fallback"] = [{k: v for k, v in o.items() if k != "do"} for o in fit[1:]]
        if act.get("why"):
            out["why"] = act["why"]
        return out
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped


def b_row(rule, urgent=False):
    """A MOBBED row's then: `rule` judged standing (stood), a cast bar while the server follow is on: stop_follow
    first (shared.unfollow_first). In the global cooldown a cast is not sent (as shared.no_cast_in_gcd): HOLD while
    撤退 b keeps it standing (its stand, stand()["t"]), or for a bar where it stands between two points of its way
    (the bar comes next round, no stop needed), both only if that cast can still go out next round (follow-up review
    item 3: the main within MOBBED_MAIN_YD after a round's walk, main_near_next, and the cast fits in room_s after the
    HOLD round); else None (review item 4: walking, the walk's move goes on; a HOLD that cannot cast next round: the
    walk goes on now). A stop, a cast bar, or anything while its stand lasts begins or continues the stand
    (stand_mark); an instant while it walks does not. A cast is marked (b_mark), so its bar, once the server took it,
    is known as 撤退 b's (b_learn / b_busy: only such a bar holds the retreat, msg_d1208f0117a9)."""
    inner = S.unfollow_first(stood(rule, urgent), bar_s)

    def wrapped(c):
        walking = bool(c.flags.get("walking"))
        standing = stand(c)["t"] is not None
        act = inner(c)
        bar = isinstance(act, dict) and act.get("do") == "cast" and bar_s(c, c.spell(act.get("spell")) or {}) > 0
        if isinstance(act, dict) and act.get("do") == "cast" and S.gcd(c):
            c.flags["gcd_held"] = act.get("why") or act.get("spell")
            if not (standing or (bar and not walking)):
                return None
            if not main_near_next(c) or bar_s(c, c.spell(act.get("spell")) or {}) > room_s(c, 1):
                return None
            act = HOLD
        stop = isinstance(act, dict) and act.get("do") == "move"
        if act is not None and (standing or stop or bar):
            stand_mark(c, act)
        b_mark(c, act)
        return act
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped


def b_c2(c):
    """撤退 b's emergency heal: C2's (danger_heal, judged standing) on the mobbed teammates in danger, in C2's danger
    order (stand_why made sure nobody else comes first)."""
    names = {p["name"] for p in mobbed_mates(c)}
    for p in dangers(c):
        if p["name"] in names:
            act = danger_heal(c, p)
            if act is not None:
                return act
    return None


def b_c4(c):
    """撤退 b's regular heal: C4's (c4_heal, judged standing) on the mobbed teammates only, lowest hp first (review
    item 1: C4's own order took the main first while he was below his Heal line)."""
    return c4_heal(c, order=mobbed_mates(c))


def b_instant(c):
    """撤退 b while it walks (Owenheal itself mobbed, decision 1, or hit, msg_fc2927e4bdde no. 1; or no standing:
    stand_why): instants on the mobbed people, lowest hp first, in the rounds the walk leaves free, after
    instant_heal's emergencies: itself Power Word: Shield (no Weakened Soul) -> Renew -> Desperate Prayer (decision
    1's three, in its order), a teammate the shield -> Renew; in sight (two sight failures: the next one); mana below
    OOM: nothing (as r_heal)."""
    pct, _cur = mana(c)
    if pct is not None and pct < OOM:
        return None
    for p, k in mobbed(c):
        if p["role"] != "self" and los_fails(c, p["id"]) >= LOS_FAILS:
            continue
        shield = top(c, PWS) if not weakened(c, p["id"]) else None
        renew = top(c, RENEW) if not renewed(c, p["id"]) else None
        dp = top(c, DP) if p["role"] == "self" else None
        spells = [s for s in (shield, renew, dp) if s]
        if spells:
            return cast(spells[0], target_of(c, p), spells[1:],
                        why=f"retreat, mobbed {p['name']} {p['hp']}% ({k} mobs)")
    return None


# The case table of R_retreat/mobbed_heal (before the walk; when: flags["mobbed_on"], mobbed_track). The first row
# that decides wins; none decides: the walk below goes on (then instant_heal, then mobbed_instant). Conditions: b_busy
# (a bar a MOBBED row started or adopted runs; any other bar of its own does not hold: the walk drops it,
# msg_d1208f0117a9), adoptable (a bar of the retreat's start on a mobbed teammate, and it may stand: msg_b6ee00c67622),
# stand_ok (it may stand: not itself mobbed nor hit, the main within 30 yd, 8 s a retreat not used up, nobody else
# first in danger). Then-functions: SELF_SAVE_IN_BAR (its self-save during its own bar after the global
# cooldown, else None: C, msg_93b5c09eaa35), HOLD (wait), b_adopt (that bar becomes 撤退 b's, its stand begins: HOLD),
# b_row(...) (a C_fight heal judged standing on the mobbed
# teammates: a stop first while it walks, only if the main is still within 30 yd next round; a bar only within the
# 8 s; walking, an instant waits for mobbed_instant after the walk, but C2's emergency instant goes out at once
# (urgent); in the global cooldown HOLD standing, only if the cast can still go out next round; None walking).
MOBBED = (
    # row          condition   then
    ("self_save",  b_busy,     SELF_SAVE_IN_BAR),   # 撤退 b 的读条中只救自己（绝望祷言、盾），GCD 过后可顶掉读条（改动 C）
    ("casting",    b_busy,     lambda c: HOLD),   # 撤退 b 读的条不打断，读完再走（评分表 #4）；撤退前的条不算，走路丢掉它
    ("adopt_bar",  adoptable,  b_adopt),          # 撤退开始时正读给被围队友的条、能站：当撤退 b 的条读完，不重读（msg_b6ee00c67622）
    ("C2_danger",  stand_ok,   b_row(b_c2, urgent=True)),  # 被围的队友濒危：同战斗 C2，可停下读条，走路中救急瞬发照放
    ("C4_heal",    stand_ok,   b_row(b_c4)),      # 被围的队友：常规治疗停下读条，只治被围的人；走路中瞬发让给 walk（复查 4）
)


TREE = Group(
    "Owenheal",
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05); it wins over its own
    #               cast bar too (drowning beats a heal; C, msg_93b5c09eaa35)
    # the party retreats (module 2 decides, user 2026-12-06): the way back, instant heals between the legs; someone
    # mobbed (撤退 b, MOBBED): a mobbed teammate's heals standing first (not itself mobbed or hit, within 30 yd of the
    # main, 8 s a retreat), instants on the mobbed between the legs; held in place: the ROOTED rows (a stun: nothing;
    # Supervisor 2026-12-08, msg_1f58903c6869); its own cast bar: a MOBBED row's is read out, only its self-save cuts
    # it (C, msg_93b5c09eaa35); a ROOTED row's is read out once the root is over (rooted_bar, msg_b6ee00c67622); one
    # of the retreat's start on a mobbed teammate while it may stand is adopted as 撤退 b's (adopt_bar); any other the
    # walk drops at once (msg_d1208f0117a9)
    S.retreat_group(Rule("instant_heal", lambda c: True, S.no_cast_in_gcd(r_heal, hold=False)),
                    # hit itself: shield / renew itself early, between the legs (msg_06232534b4a9)
                    Rule("self_guard", self_hit, S.no_cast_in_gcd(r_self_guard, hold=False)),
                    Rule("mobbed_instant", lambda c: bool(c.flags.get("mobbed_on")),
                         S.no_cast_in_gcd(b_instant, hold=False)),
                    before=(S.rooted_bar_group(SELF_SAVE_IN_BAR),   # 定身时读的条，定身结束后读完再走
                            Group("mobbed_heal", *(Rule(n, w, t) for n, w, t in MOBBED),
                                  when=lambda c: bool(c.flags.get("mobbed_on")))),
                    rooted=tuple(Rule(n, w, S.bar_marked(t, "root")) for n, w, t in ROOTED)),
    # travelling, hold fire (module 2 judges it, user 2026-12-06): instant heals only, keep following the main
    S.travel_group(Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
                   Rule("instant_heal", lambda c: True, S.no_cast_in_gcd(t_heal, hold=False)),  # in the GCD: follow
                   Rule("follow_main", lambda c: True, b_follow)),
    Group("B_out_of_combat",
          Rule("casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
          Rule("heal_below_70", lambda c: True, S.no_cast_in_gcd(b_heal)),
          # Owenfrost hands it water (2026-12-08): the heal above first, then the trade takes the rounds
          H.take_group(),
          # missing Fortitude / Inner Fire (2026-12-08); in the global cooldown: the follow below goes on
          Rule("buffs", lambda c: True, S.no_cast_in_gcd(b_buffs, hold=False)),
          # the follow believed on does not move it while the main walks off: follow again at once (msg_e36503f2ceac B)
          S.FOLLOW_STALLED,
          Rule("follow_main", lambda c: True, b_follow),
          when=lambda c: not fight(c)),
    Group("C_fight",
          Rule("C0_self_save", busy, SELF_SAVE_IN_BAR),   # 读条中只救自己（绝望祷言、盾），GCD 过后可顶掉读条（改动 C）
          Rule("C0_casting", lambda c: c.now < c.memory.get("busy_until", 0), lambda c: HOLD),
          Rule("C1_sight_follow", lambda c: True, c1_sight_follow),
          Rule("C2_danger", lambda c: True, S.no_cast_in_gcd(S.unfollow_first(c2_danger, bar_s))),
          Rule("C2_mana_potion", lambda c: True, c2_mana_potion),
          Rule("C3_safe_spot", lambda c: True, S.no_cast_in_gcd(c3_safe, hold=False)),
          Rule("stop_follow", lambda c: True, c_stop_follow),  # a move above ends a follow anyway; casts need it off
          Rule("C4_heal", lambda c: True, S.no_cast_in_gcd(c4_heal)),
          Rule("C5_shadow_word_pain", lambda c: True, S.no_cast_in_gcd(c5_swp)),
          Rule("C6_nothing", lambda c: True, lambda c: HOLD),
          when=fight),
    prepare=prepare,
)
