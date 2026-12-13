"""Owenblade (rogue) decision tree: the current (v1) behaviour of 决策树/Owenblade-盗贼-决策树.md, part two (ported
2026-12-04 from the old teamfight/lib/rogueguard.py and its shell watch/rogue_guard.py). One action a pass (since 2026-12-06 the guard may run a second pass and send a second one, decide/pairing.py).

  [A0] under water, 20 s of breath or less (30 s when stuck out of a fight or in a travel hold; with the switch
       breath_main_above on, default off: any time when stuck under a main that breathes above it) -> stop_follow,
       then surface (breath.py TABLE; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  [R] the party retreats (shared.retreat_group): its way back, no attack; held in place (Supervisor for the user
      2026-12-08, msg_1f58903c6869, shared.holding: a root / stun debuff by name; switch retreat_rooted, off by
      default): rooted -> auto-attack the nearest
      mob attacking it within shared.HIT_BACK_YD (shared.r_hit_back; no Kick, Gouge or combo cast), stunned ->
      nothing; the leg is walked again once the hold ends
  [B] out of combat                                 -> nothing (v1: no follow, no back-off)
  [C] in combat
      C0 auto-attacking a sheep / gouged mob         -> stop_attack
      C0 stop_chase: its attack order is on a fleeing mob with a hostile mob that has not started within 20 yd of
         its path ahead, out of melee -> stop_attack (shared.b_stop_chase, the same for all melee; user 2026-12-05
         "追的前提是前方没有更多的怪"); nothing ahead: chased as before
      C1 survive: a mob on it, hp < 35 %, no Evasion aura -> Evasion
      C2 interrupt: interruptible casts at Owenheal > at other members > heals / buffs on mobs, the shortest cast
         first. Within 5 yd: ONE cast Kick -> Kidney Shot (only with 1+ combo points on that mob: a finisher, the count
         goes to 0) -> Gouge (only when the cast ends within 1.5 s, the mob is not controlled and it faces the rogue:
         record facing, the front half); Supervisor msg_01d4ec619ba4 batch 1 R. Only the spells the energy last read
         pays (since 2026-12-11, review-skill-fallback-batch1-20261211 item 5). An accepted Kidney Shot writes a stun
         mark (data/marks/Owenblade.json: 1 s per combo point spent, less STUN_MARGIN_S; taken back when the server
         reports it failed, kidney_failed), as the paladin's Hammer of Justice does. Kick cooling: the rest alone;
         none ready: hold, the caster owns the round as in v1. Farther: walk to it when it can get there in
         time (yd / 7 yd/s + 0.4 s < left) and the caster is within 30 yd of the anchor (the tank, else the main,
         else itself)
      C3 protect Owenheal: the nearest mob on Owenheal that is not asleep: hit it ([hit]: attack, the server walks
         there). No Gouge on it any more, and no leash (2026-12-04)
      C4 threat: a mob on it and the tank alive: Feint in melee; else walk to the tank (when > 4 yd away): a real
         point of the tank's trail or where it stands, not nearer the mob than the tank (realspots)
      C5 assist the main: the main's own target while it fights the party (tank dead: Owenlight's target at once,
         its target no good: its own pick; both dead: its own pick). The tank's target: wait until the mob is on
         the tank and 2.5 s, once per mob. Never past 30 yd from the main
  [hit] (C3 and C5): attack it when not engaged on it (the server walks into melee; still out of melee 4 s later:
        attack again) > one combo cast: Slice and Dice at 2-3 cp on an elite / rare / boss mob without its aura,
        Eviscerate at 4 cp (2+ cp on a mob < 25 %), Backstab when it happens to stand behind (only while its skill
        file enables it: Backstab needs a dagger in the main hand; off 2026-12-08 for a mace, on again 2026-12-10
        with Meteor Shard, a dagger), Sinister
        Strike, as ONE cast with that fallback order, only the spells the energy pays > nothing. It no longer walks behind the mob
        (user 2026-12-04 "盗贼不再绕背": that point was computed, and walk destinations are real points only).

One action a round (user rule): v1 sent a move, an attack and a cast together. Here the hit sends attack first,
then the cast, one per round. move_to supersedes the server's attack order (the attack tool: "a new
attack/move_to/follow supersedes it"), so after a move (interrupt run, to the tank) the hit sends attack again. memory["attacking"] (shared.learn_common) is "auto-attack may be on": only
stop_attack clears it, so nothing that breaks on damage is hit by a swing still going. memory["engaged"] is the
standing attack order: an attack sets it, a move, follow or stop_attack clears it.

Combo points are counted here (status has none): +1 per builder the server accepted, 0 after a finisher (Eviscerate,
Slice and Dice, Kidney Shot) or on a new target; since 2026-12-11 (Supervisor msg_01d4ec619ba4 batch 1 R) a builder
the server reports failed after all (events, e.g. Backstab not_behind) gives its point back, and a refusal "needs
combo points" sets the count to 0. An accepted Gouge counts +1 too (CP_BUILDERS; 1.12 "Awards 1 combo point", not
verified on this server; review-skill-fallback-batch1-20261211 item 3), so the next interrupt on that mob may carry
Kidney Shot.

Changes of 2026-12-04 (user rules and reviews/review-trees-20261204.md):
  - user: "打治疗的怪...否则，让法师攻击" with the follow-up default the user accepted: Owenblade no longer Gouges the
    mob on Owenheal (the mage's damage would break it), it hits it (C3 is [hit] only, the server walks to it).
  - issue 12: the interrupt Gouge writes no gouge mark (its own swing wakes the mob anyway; a 4 s mark froze the
    paladin and the rogue on the main's target). Owenblade writes no gouge marks at all now.
  - issue 7: a cast at a mob (a heal / buff on their side) is interrupted only when the caster itself fights the
    party or its cast target does; an idle caster buffing itself is left alone (it would be pulled).
  - issue 5: the walk to a farther caster goes only when its spot keeps SPOT_IDLE_YD from idle / controlled mobs and
    the straight walk SPOT_PATH_YD from them (shared.spot_ok; melee spot, so no fighting-mob distance).
  - issue 14: a cast on a mob refused for a target reason (facing, range, sight): within TARGET_REFUSED_S the round
    goes to attack on it first (the attack turns it to the mob and the server walks in), then casts again.
  - issue 4: no cast inside the global cooldown (shared.gcd): the attack and the moves still go.
  - a mob called dead by the server is no target (shared.drop_dead); since 2026-12-11 a mob read with hp 0 is alive
    and hit as usual (Supervisor msg_a988fd77cfd8 F1: the record lists no corpses).

Rotation of 2026-12-05 (user "优化技能组合", "先从盗贼和坦克开始"; today's logs since 00:00 UTC: 261 accepted Slice and
Dice at 1 cp, 24 at 2 cp, 4 Eviscerates in all):
  - Slice and Dice never landed: cast with no target, the server said "OK queued" and nothing happened (Rhahk'Zor
    13:08:20-13:08:52: 9 accepted, no aura on the next reads, no energy spent), the Blessing of Might self-cast story
    of 2026-12-03. It went to the rogue's own id at first (87999bb); that missed too (13:43-13:58, 8 accepted on elite
    Goblin Craftsmen, none in its auras), so now it goes to the mob's id, the combo points' holder.
    shared.self_buff_check judges every accepted one on the next
    status reads: not there 1.5 s later -> it missed: the combo points are given back (nothing was spent) and Slice
    and Dice waits 30 s, twice as long each miss in a row (up to 240 s); log lines {"rotation": "buff_landed" /
    "buff_missed"}.
  - Slice and Dice only at 2-3 cp and only on an elite / rare / boss mob above EXECUTE_HP %: a normal mob dies before a
    buff pays (Deadmines trash: normal, level 18); the points go to Eviscerate.
  - a combo spell the energy last read does not pay is left out (a refusal for power kept the spell off 3 s)."""
import math
import re

from decide.tree import HOLD, Group, Rule
from . import breath
from . import farfollow
from . import shared as S
from . import realspots as RS
from . import spotlog
from .shared import dist, go, top

SELF, TANK, PALADIN, HEALER = "Owenblade", "Owentank", "Owenlight", "Owenheal"
SS, BACKSTAB, EVISCERATE, SND = "Sinister Strike", "Backstab", "Eviscerate", "Slice and Dice"
KICK, GOUGE, FEINT, EVASION = "Kick", "Gouge", "Feint", "Evasion"
SPRINT, VANISH = "Sprint", "Vanish"
VANISH_HP = 40       # in a retreat (wow commander 2026-12-12 msg_143ab8e4e5f9): a mob on it and hp below this: Vanish
#                      (it drops the fight; the walk goes on next round), else Sprint while it is hit
KIDNEY = "Kidney Shot"
BUILDERS = (BACKSTAB, SS)
# what an accepted cast adds a combo point for: the builders, and Gouge (1.12: "Awards 1 combo point", classicdb.ch
# spell 1776; not verified on this server; review-skill-fallback-batch1-20261211 item 3, Supervisor msg_dd11195372cd)
CP_BUILDERS = BUILDERS + (GOUGE,)
FINISHERS = (EVISCERATE, SND, KIDNEY)   # an accepted one: the count goes to 0 (Kidney Shot: msg_01d4ec619ba4 batch 1 R)
# an accepted Kidney Shot stuns this long per combo point it spent (rank 1: "1 point: 1 second ... 5 points: 5
# seconds", classicdb.ch spell 408; the skill file's note says the same; rank 2, level 50, adds a second: not learnt)
KIDNEY_S_PER_CP = 1.0
STUN_MARGIN_S = 0.5          # its stun mark ends this much before the stun (as paladin.STUN_MARGIN_S: short, not long)
MAX_CP, FINISH_CP, EXECUTE_HP = 5, 4, 25
SND_MIN_CP = 2               # Slice and Dice at 2-3 cp (12-15 s), never at 1 (9 s)
LONG_FIGHT_RANKS = ("elite", "rare", "rare_elite", "boss")   # Slice and Dice only on these: a normal mob dies first
MELEE_YD = 5.0
RUN_YD_S = 7.0
INTERRUPT_SLACK_MS = 400     # walk to a caster only when yd / RUN_YD_S + this < the cast left
GOUGE_INTERRUPT_MS = 1500    # Gouge as the interrupt fallback only when the cast ends sooner than this
GOUGE_FRONT_DEG = 90.0       # ... and only when the rogue stands within this of straight ahead of the mob (1.12: the
                             # target must face the caster, the front half; 2026-12-11: 19 of 44 accepted interrupt
                             # Gouges then failed "facing": a caster faces whom it casts at)
KIDNEY_MIN_CP = 1            # Kidney Shot as the interrupt's second spell only with this many points on that mob
EVASION_HP = 35
ASSIST_HOLD_S = 2.5
BEHIND_DEG = 60.0            # within this of straight behind the mob: Backstab (it no longer walks there)
MOVE_EVERY_S = 1.5
LEASH_YD = 30.0
TANK_NEAR_YD, TANK_SPOT_YD = 4.0, 3.0
ATTACK_RETRY_S = 3.0         # an attack the server refused is not sent again on that mob for this long
ATTACK_RESEND_S = 4.0        # engaged but still out of melee (the server chasing, or it gave up): attack again
TARGET_REFUSED_S = 3.0       # a cast on a mob refused for facing / range / sight: attack it first for this long
TARGET_REASONS = ("facing", "range", "sight")
# "cast: ERR that ability needs combo points on your target (build them with a combo-builder first, ..." (2026-12-11)
NO_CP = re.compile(r"needs? combo points?", re.IGNORECASE)


# ---------- what the rules look at ----------
def member_id(c, name):
    return (c.members.get(name) or {}).get("id")


def alive_pos(c, name):
    i = c.members.get(name) or {}
    return i.get("pos") if i.get("state") == "alive" else None


def tank_pos(c):
    """The tank's position while it is alive, else None."""
    return alive_pos(c, TANK)


def anchor(c):
    """How far it may run off to interrupt: the living tank, else the main, else itself."""
    tp = tank_pos(c)
    if tp:
        return tp
    if c.main and c.main["name"] != SELF and c.main.get("pos"):
        return c.main["pos"]
    return c.my["pos"]


def asleep(c):
    """Mob ids that damage wakes: anyone's sheep and gouge marks."""
    return S.asleep(c)


def controlled(c):
    """Mob ids under crowd control (sheep, gouge, stun): no Gouge on top."""
    return S.controlled(c)


def tid_of(x):
    return (x.get("target") or {}).get("id")


def on_me(c):
    """Mobs whose target is Owenblade, nearest first; controlled ones left out (a sheep keeps its last victim)."""
    ctl, me = controlled(c), c.my["id"]
    out = [x for x in c.mobs if tid_of(x) == me and x["id"] not in ctl and x.get("pos")]
    return sorted(out, key=lambda x: (dist(x["pos"], c.my["pos"]), x["id"]))


def my_auras(c):
    return {a.get("name") for a in c.me.get("auras") or []}


def energy(c):
    """Energy now, or None when the record does not say."""
    p = c.me.get("power") or {}
    cur = p.get("cur")
    return float(cur) if p.get("type") == "energy" and isinstance(cur, (int, float)) and not isinstance(cur, bool) \
        else None


def affordable(c, s):
    """The spell's energy cost is paid by the energy last read (a cast the server refuses for power marks the spell
    off for 3 s, longer than the energy takes to come back)."""
    e = energy(c)
    return e is None or float(s.get("cost") or 0) <= e


def is_behind(me, x):
    """Within BEHIND_DEG of straight behind the mob (its facing known)."""
    f = x.get("facing")
    if f is None:
        return False
    a = math.atan2(me[1] - x["pos"][1], me[0] - x["pos"][0])
    off = abs(((a - (f + math.pi)) + math.pi) % (2 * math.pi) - math.pi)
    return math.degrees(off) <= BEHIND_DEG


def faces(me, x):
    """The mob faces this point: within GOUGE_FRONT_DEG of straight ahead of it (its facing known), the record's facing
    read as is_behind reads it (radians, the direction it looks in). Facing not known: no."""
    f = x.get("facing")
    if f is None:
        return False
    a = math.atan2(me[1] - x["pos"][1], me[0] - x["pos"][0])
    off = abs(((a - f) + math.pi) % (2 * math.pi) - math.pi)
    return math.degrees(off) <= GOUGE_FRONT_DEG


def cp_on(c, x):
    """The combo points this guard counts on mob x (0 on any other mob than the one they were built on)."""
    m = c.memory
    return m.get("cp", 0) if m.get("cp_target") == x["id"] else 0


def tank_spot(c, tpos, mob_pos):
    """Where to stand by the tank: a REAL point (realspots: the tank's trail, where it stands; user 2026-12-04
    "优先用真实的点位，不要自己算") at most TANK_NEAR_YD - 0.5 yd from it (so that, once there, C4 no longer walks:
    review-real-points item 2, a point 4-5 yd off made it move_to its own feet every round) and not nearer the mob
    than the tank; the shortest walk (the tank's own position always qualifies). -> (point, candidate counts)."""
    def test(pt):
        pos = pt["pos"]
        if dist(pos, tpos) > TANK_NEAR_YD - 0.5:
            return "far_from_target"
        if dist(pos, mob_pos) < dist(tpos, mob_pos) - 0.5:
            return "mob_side"
        return None

    best, cands = RS.choose(c, RS.gather(c, ("trail", "member"), members={TANK}), test)
    return (best["pos"] if best else list(tpos)), cands


def casters(c):
    """[(priority, mob, cast)] of the mobs casting something interruptible: at Owenheal 0, at another member (or no
    cast target while the mob fights the party) 1, at a mob (a heal / buff on their side) 2, but only when the caster
    or that mob fights the party (issue 7: an idle caster buffing itself would be pulled); the shortest cast first."""
    party = {i["id"] for i in c.members.values() if i.get("id")}
    healer = member_id(c, HEALER)
    mob_ids = {x["id"] for x in c.mobs}
    fight = S.fighting_ids(c)
    out = []
    for x in c.mobs:
        cst = x.get("cast") or {}
        if not cst or not cst.get("interruptible") or not x.get("pos"):
            continue
        if x.get("reaction") != "hostile" and not x.get("attacking"):
            continue
        tgt = str((cst.get("target") or {}).get("id") or "")
        if tgt and tgt == healer:
            pri = 0
        elif tgt in party:
            pri = 1
        elif tgt in mob_ids:
            if not (x.get("attacking") or x["id"] in fight or tgt in fight):
                continue
            pri = 2
        elif x.get("attacking"):
            pri = 1
        else:
            continue
        out.append((pri, x, cst))
    out.sort(key=lambda t: (t[0], t[2].get("left_ms") if t[2].get("left_ms") is not None else 99999, t[1]["id"]))
    return out


def refused_at(c, mid):
    """When a cast on mid was last refused for a target reason (facing / range / sight), within TARGET_REFUSED_S and
    with no attack on it accepted since; else None (issue 14)."""
    t = (c.memory.get("cast_refused") or {}).get(mid)
    if t is None or c.now - t >= TARGET_REFUSED_S:
        return None
    return t if c.memory.get("engaged_t", -1e9) < t or c.memory.get("engaged") != mid else None


# ---------- actions ----------
def cast(options, why):
    """One cast action from [(spellbook entry, target id or None)], the first is sent, the rest are its fallback."""
    (s, t), rest = options[0], options[1:]
    a = {"do": "cast", "spell": s["id"]}
    if t is not None:
        a["target"] = t
    if rest:
        a["fallback"] = [{"spell": fs["id"], **({"target": ft} if ft is not None else {})} for fs, ft in rest]
    a["why"] = why
    return a


def snd_wanted(c, x, cp):
    """Slice and Dice (2026-12-05): only on a mob that lasts (elite / rare / boss) and is not nearly dead, at 2-3 cp,
    without its aura, not waiting to see whether the last one landed and not backing off after one that did not."""
    hp = x.get("hp_pct")
    return (SND_MIN_CP <= cp < FINISH_CP and (x.get("rank") or "normal") in LONG_FIGHT_RANKS
            and (hp is None or hp >= EXECUTE_HP) and SND not in my_auras(c)
            and not S.self_buff_pending(c, SND) and not S.self_buff_off(c, SND))


def combo(c, x, behind):
    """The one combo cast on x: Slice and Dice (snd_wanted; on the mob's id, the combo points' holder: with no target
    and with its own id it never landed) / Eviscerate at 4+ cp (2+ on a mob below EXECUTE_HP %), then Backstab (from
    behind), Sinister Strike; only spells that are ready and that the energy pays. None when none is."""
    cp, hp = c.memory.get("cp", 0), x.get("hp_pct")
    want = []
    if snd_wanted(c, x, cp):
        want.append((SND, x["id"]))
    if cp >= FINISH_CP or (cp >= 2 and hp is not None and hp < EXECUTE_HP):
        want.append((EVISCERATE, x["id"]))
    want += [(b, x["id"]) for b in (BUILDERS if behind else (SS,))]
    opts = [(top(c, n), t) for n, t in want if top(c, n) and affordable(c, top(c, n))]
    return cast(opts, f"combo {cp} cp on {x['name']}") if opts else None


def attack_refused(c, mid):
    r = c.memory.get("attack_refused")
    return bool(r) and r[0] == mid and c.now - r[1] < ATTACK_RETRY_S


def hit(c, x, why):
    """[hit] one action on x: attack (not engaged on it, or a cast on it was just refused for facing / range / sight)
    > the combo cast (not inside the global cooldown) > HOLD. No walk behind it (user 2026-12-04 "盗贼不再绕背")."""
    m = c.memory
    if m.get("cp_target") != x["id"]:
        m["cp_target"], m["cp"] = x["id"], 0  # a new target: its combo points start at 0
    d = dist(c.my["pos"], x["pos"])
    behind = is_behind(c.my["pos"], x)
    if not c.flags.get("to_tank"):  # walking to the tank (C4): an attack or a move would supersede that walk
        resend = d > MELEE_YD and c.now - m.get("attack_t", -1e9) >= ATTACK_RESEND_S - S.TICK_SLACK_S
        turn = refused_at(c, x["id"]) is not None
        if (m.get("engaged") != x["id"] or resend or turn) and not attack_refused(c, x["id"]):
            return {"do": "attack", "target": x["id"],
                    "why": f"{why}: {x['name']} {d:.0f} yd" + (" (a cast was refused: face it)" if turn else "")}
    if d <= MELEE_YD and not S.gcd(c):
        act = combo(c, x, behind)
        if act:
            return act
    return HOLD


# ---------- prepare / learn ----------
def prepare(c):
    m = c.memory
    if c.last and c.last.get("t") != m.get("last_t"):
        m["last_t"] = c.last.get("t")
        learn(c, c.last)
    S.undo_failed_cast(c)  # the server reported an accepted cast failed (events): its waits end (decide/castwatch.py)
    give_back_cp(c)        # ... a builder that failed so: its point goes again
    kidney_failed(c)       # ... a Kidney Shot that failed so: its stun mark goes (ended ones: runner publish_marks)
    S.held_end(c)  # a hold of the retreat-rooted rules is over: its rooted_end line (switch retreat_rooted)
    check = S.self_buff_check(c, SND)
    if check and check[0] == "missed" and m.get("cp_target") == check[1].get("target"):
        m["cp"] = min(MAX_CP, m.get("cp", 0) + int(check[1].get("cp") or 0))  # it did not land: the points are there
    S.drop_dead(c)
    S.fleeing(c)  # every pass, so the mobs' tracks have no gaps
    _f, _started, ended = S.fight_clock(c)
    S.walk_state(c)
    m.setdefault("marks", {}).pop("gouge", None)  # no gouge marks any more (2026-12-04)
    spotlog.track(c, ended=ended)  # the positioning log, last: arrived / check / away / end (never raises)


def learn(c, last):
    do, ok, entry, tid, t, r = S.learn_common(c, last)
    m, a = c.memory, last.get("action") or {}
    if do == "attack":
        if ok:
            m["engaged"], m["engaged_t"], m["attack_refused"] = str(a.get("target")), t, None
        else:
            m["attack_refused"] = (str(a.get("target")), t)
    elif do in ("move", "follow", "stop_attack") and ok:
        m["engaged"] = None  # move_to / follow supersede the attack order
    elif do == "cast":
        if any(tr.get("ok") is False and NO_CP.search(str(tr.get("error") or "")) for tr in r.get("tried") or []):
            # "that ability needs combo points on your target": the server counts none there, so neither does this
            # guard (a builder accepted that never landed, Backstab not_behind: 14 such refusals on 2026-12-11)
            m["cp"] = 0
            m.pop("cp_gain", None)
        if ok:
            name = entry.get("name")
            if name in CP_BUILDERS:
                if m.get("cp_target") != tid:
                    m["cp_target"], m["cp"] = tid, 0
                before = m.get("cp", 0)
                m["cp"] = min(MAX_CP, before + 1)
                # what it added, so a failure the server reports later (events) gives it back (prepare)
                m["cp_gain"] = {"t": t, "target": tid, "n": m["cp"] - before}
            elif name in FINISHERS:
                if name == SND:  # judged on the next status reads; a miss gives the points back (nothing was spent)
                    S.self_buff_cast(c, SND, t, cp=m.get("cp", 0), target=m.get("cp_target"))
                if name == KIDNEY and tid:
                    # stunned for the points it spent (at least 1: the server took it), so nobody stacks another stun
                    # on it (the paladin's rescue skips Hammer of Justice on a stun mark, paladin.py stun_opts; the
                    # mage's controlled): as the paladin's Hammer of Justice mark, data/marks (review item 2)
                    spent = m.get("cp", 0) if m.get("cp_target") == tid else 0
                    secs = max(1, spent) * KIDNEY_S_PER_CP
                    m.setdefault("marks", {}).setdefault("stun", {})[str(tid)] = t + max(0.0, secs - STUN_MARGIN_S)
                m["cp"] = 0
                m.pop("cp_gain", None)
        else:
            tried = [tr for tr in r.get("tried") or [] if tr.get("ok") is False]
            if tried and all(tr.get("why") == "target" and tr.get("detail") in TARGET_REASONS for tr in tried):
                tgt = str(tried[0].get("target") or a.get("target") or "")
                if tgt:
                    m.setdefault("cast_refused", {})[tgt] = t


def give_back_cp(c):
    """prepare, right after shared.undo_failed_cast: the server reported the last accepted builder (Backstab /
    Sinister Strike) failed after all (events: not_behind, out of range ...): the point it added goes again
    (Supervisor msg_01d4ec619ba4 batch 1 R; 16 Backstabs not_behind on 2026-12-11 left the count too high and
    Eviscerate / Slice and Dice were refused for no combo points). Only that cast's own point (memory cp_gain, learn),
    on the mob it was built on; logged with the runner's cast_failed line (cancelled "combo_point"). Gouge counts as a
    builder here (CP_BUILDERS): a Gouge that failed after all (facing) gives its point back too."""
    m = c.memory
    f, g = S.failed_cast(c, *CP_BUILDERS), m.get("cp_gain")
    if not f or not g or g.get("t") != f.get("t") or m.get("cp_target") != g.get("target"):
        return
    m.pop("cp_gain")
    if g.get("n"):
        m["cp"] = max(0, m.get("cp", 0) - g["n"])
        S.undo_note(c, "combo_point")


def kidney_failed(c):
    """prepare, right after shared.undo_failed_cast: the server reported the accepted Kidney Shot failed after all
    (events): the stun mark its acceptance wrote (learn) goes, so the others no longer take that mob for stunned (as
    paladin.cast_failed_marks does for Hammer of Justice; review-skill-fallback-batch1-20261211 item 2). Its combo points
    stay counted as spent (the count only goes back up with builders: at worst Kidney Shot / Eviscerate wait for one
    more). Logged with the runner's cast_failed line (cancelled "stun_mark")."""
    f = S.failed_cast(c, KIDNEY)
    if not f or f.get("target") is None:
        return
    stun = (c.memory.get("marks") or {}).get("stun") or {}
    if stun.pop(str(f["target"]), None) is not None:
        S.undo_note(c, "stun_mark")


# ---------- [C] rules ----------
def c0_drop_controlled(c):
    a = c.memory.get("attacking")
    if a and a in asleep(c):
        return {"do": "stop_attack", "why": f"auto-attack on {a}: asleep (sheep / gouge)"}
    return None


def r_escape(c):
    """The retreat's first step for the rogue (wow commander 2026-12-12 msg_143ab8e4e5f9: 22:34 Owenblade, 135 yd from
    the main, died alone): hit by a mob and below VANISH_HP: Vanish; hit: Sprint (not already running); else None (the
    walk). Neither in the global cooldown."""
    if not on_me(c) or S.gcd(c):
        return None
    hp = c.my["hp_pct"] if c.my["hp_pct"] is not None else 100
    v = top(c, VANISH)
    if v and hp < VANISH_HP:
        return cast([(v, None)], f"retreat: vanish, hp {hp}%")
    s = top(c, SPRINT)
    if s and SPRINT not in my_auras(c):
        return cast([(s, None)], "retreat: sprint")
    return None


def c1_survive(c):
    hp = c.my["hp_pct"] if c.my["hp_pct"] is not None else 100
    s = top(c, EVASION)
    if s and hp < EVASION_HP and on_me(c) and EVASION not in my_auras(c) and not S.gcd(c):
        return cast([(s, None)], f"survive: hp {hp}%")
    return None


def c2_interrupt(c):
    """Kick -> Kidney Shot (1+ combo points on it) -> Gouge (ends within GOUGE_INTERRUPT_MS, not controlled, it faces
    the rogue) on a caster in melee; a cast on it just refused for facing / range / sight: attack it first
    (issue 14); inside the global cooldown: wait (it owns the round, v1). A farther caster: walk to it when in time,
    within LEASH_YD of the anchor, and the spot and the walk keep clear of idle mobs (issue 5)."""
    here, anc, walking = c.my["pos"], anchor(c), None
    spots = None
    for _pri, x, cst in casters(c):
        d, left = dist(here, x["pos"]), cst.get("left_ms") or 0
        what = f"{x['name']} {cst.get('name')} {left} ms"
        if d <= MELEE_YD:
            if refused_at(c, x["id"]) is not None and not attack_refused(c, x["id"]):
                return {"do": "attack", "target": x["id"], "why": f"interrupt {what}: a cast was refused, face it"}
            if S.gcd(c):
                return HOLD
            # Kick -> Kidney Shot (a finisher: only with points on this mob) -> Gouge (the cast ends within
            # GOUGE_INTERRUPT_MS, the mob not controlled, and it faces the rogue: Gouge fails from beside or behind);
            # Supervisor msg_01d4ec619ba4 batch 1 R
            opts = [(top(c, KICK), x["id"])]
            if cp_on(c, x) >= KIDNEY_MIN_CP:
                opts.append((top(c, KIDNEY), x["id"]))
            if left < GOUGE_INTERRUPT_MS and x["id"] not in controlled(c) and faces(here, x):
                opts.append((top(c, GOUGE), x["id"]))
            # only what the energy last read pays, as the combo cast (review item 5: Kick 25, Kidney Shot 25, Gouge 45;
            # each refused for power was one more call and a 3 s lock)
            opts = [(s, t) for s, t in opts if s and affordable(c, s)]
            return cast(opts, f"interrupt {what}") if opts else HOLD  # v1: the caster in melee owns the round
        if d / RUN_YD_S * 1000 + INTERRUPT_SLACK_MS < left and dist(x["pos"], anc) <= LEASH_YD:
            spots = spots if spots is not None else S.mob_spots(c)
            if S.spot_ok(c, x["pos"], spots=spots, fight_yd=0, skip={x["id"]}):
                continue  # an idle mob near it or on the way: no run (it would pull)
            mv = go(c, x["pos"], f"to interrupt {what}", MOVE_EVERY_S)
            if mv:
                return mv
            walking = walking or x
    return HOLD if walking else None  # walking to a caster: anything else would stop the walk


def protect_plan(c):
    """[C3] -> (mob on Owenheal, "hit") or (None, None); kept in flags for this pass. User 2026-12-04: the mob on
    Owenheal is the tank's (its lock) or the mage's; Owenblade hits it too and no longer Gouges it (the mage's damage
    would break the Gouge)."""
    if "protect" in c.flags:
        return c.flags["protect"]
    healer, sl = member_id(c, HEALER), asleep(c)
    on = [x for x in c.mobs if healer and tid_of(x) == healer and x.get("attacking") and x["id"] not in sl
          and x.get("pos")]
    plan = (None, None)
    if on:
        plan = (min(on, key=lambda m: (dist(m["pos"], c.my["pos"]), m["id"])), "hit")
    c.flags["protect"] = plan
    return plan


def c3_hit(c):
    x, _ = protect_plan(c)
    return hit(c, x, "protect Owenheal")


# wow commander 2026-12-13 msg_c80c16075d5c (2): 19:27:44-47 STV, one Jungle Stalker on Owenblade, C4_threat moved
# him four times in 3 s (each move it followed and hit again; hp 95 -> 79): C4_MOVES_MAX moves within C4_WINDOW_S with
# the same mob on him -> he stays and fights C4_HOLD_S (the tank taunts it), then may move again; below C4_HOLD_HP %
# hp none of that (he moves or retreats as before)
C4_WINDOW_S, C4_MOVES_MAX, C4_HOLD_S, C4_HOLD_HP = 3.0, 2, 5.0, 40
C4_MOVES, C4_HOLD = "c4_moves", "c4_hold"   # memory keys


def c4_held(c, x):
    """C4_threat's stand (msg_c80c16075d5c (2)): True while a hold for mob x runs, or when it starts now (moves
    within C4_WINDOW_S with x on him >= C4_MOVES_MAX, hp >= C4_HOLD_HP: one "hold" spot line); False below C4_HOLD_HP
    (and the hold is over then)."""
    m = c.memory
    hp = c.my["hp_pct"] if c.my.get("hp_pct") is not None else 100
    if hp < C4_HOLD_HP:
        m.pop(C4_HOLD, None)
        return False
    h = m.get(C4_HOLD)
    if h and c.now < h["until"] and h["mob"] == x["id"]:
        return True
    if h and c.now >= h["until"]:
        m.pop(C4_HOLD, None)
        m[C4_MOVES] = []                      # the stand is over: moves count afresh
        return False
    moves = [e for e in m.get(C4_MOVES) or [] if c.now - e[0] <= C4_WINDOW_S and e[1] == x["id"]]
    m[C4_MOVES] = moves
    if len(moves) < C4_MOVES_MAX:
        return False
    m[C4_HOLD] = {"until": c.now + C4_HOLD_S, "mob": x["id"]}
    spotlog.emit(c, "hold", rule="C4_threat", why=f"{x['name']} on me", mob=x.get("name"), moves=len(moves),
                 window_s=C4_WINDOW_S, hold_s=C4_HOLD_S, hp=hp, at=[round(float(v), 1) for v in c.my["pos"]])
    return True


def c4_threat(c):
    tp, mobs = tank_pos(c), on_me(c)
    if not tp or not mobs:
        return None
    x = mobs[0]
    s = top(c, FEINT)
    if s and dist(c.my["pos"], x["pos"]) <= MELEE_YD and not S.gcd(c):
        return cast([(s, x["id"])], f"threat: Feint {x['name']}")
    if dist(c.my["pos"], tp) > TANK_NEAR_YD and c4_held(c, x):
        return hit(c, x, f"threat: stand and fight {x['name']} (moved {C4_MOVES_MAX}x in {C4_WINDOW_S:g} s; the tank "
                         f"taunts)")
    if dist(c.my["pos"], tp) > TANK_NEAR_YD:
        to, cands = tank_spot(c, tp, x["pos"])
        spotlog.pick(c, "C4_threat", to, RS.source(cands) or "member", anchor=TANK, why=f"{x['name']} on me",
                     cands=cands)
        mv = go(c, to, f"threat: to the tank ({x['name']} on me)", MOVE_EVERY_S)
        if mv:
            c.memory.setdefault(C4_MOVES, []).append((c.now, x["id"]))
            return mv
        c.flags["to_tank"] = True  # walking there: the hit below may cast, not attack or move
    return None


def assist_pick(c):
    """[C5] the target: the main's own target while it fights the party; the main is not the tank and that one is
    no good (none, not fighting), or the main is itself: its own pick. Sets flags["assist"] (mob or None)."""
    main, tgt = c.main, None
    if main and main["name"] != SELF:
        mt = S.mob(c, S.target_of(c, main["name"]))
        if mt and mt.get("attacking") and mt.get("pos"):
            tgt = mt  # controlled or not: a controlled one is held on, not switched from (v1)
        elif main["name"] != TANK:
            tgt = S.own_pick(c, asleep(c))
    elif main:
        tgt = S.own_pick(c, asleep(c))
    c.flags["assist"] = tgt


def assist(c):
    return c.flags.get("assist")


def c5_wait_threat(c):
    """The tank leads: wait until its target is on the tank and ASSIST_HOLD_S passed since it first was its target
    (once per mob)."""
    if not c.main or c.main["name"] != TANK:
        return False
    x = assist(c)
    # once per mob: after it was on the tank ASSIST_HOLD_S it is hit on, whoever it turns to later
    return S.threat_wait(c, x["id"], ASSIST_HOLD_S, tid_of(x) == c.main["id"]) > 0


def c5_leash(c):
    return c.main["name"] != SELF and dist(assist(c)["pos"], c.main.get("pos")) > LEASH_YD


def fight(c):
    return c.flags.get("fight")


TREE = Group(
    "Owenblade",
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05)
    S.retreat_group(rooted=(S.HIT_BACK,), before=(Rule("escape", lambda c: True, r_escape),)),  # the party retreats (module 2 decides, user 2026-12-06): walk the way
                                            # back, no attack; rooted: hit back the nearest mob on it, a stun:
                                            # nothing (Supervisor 2026-12-08, msg_1f58903c6869)
    S.travel_group(),  # travelling, hold fire (module 2 judges it, user 2026-12-06): no attack
    farfollow.GROUP,  # out of combat > 40 yd from the main, loot+ idle: walk to him (commander 2026-12-13 msg_89a4076ab030)
    Rule("B_out_of_combat", lambda c: not fight(c), lambda c: HOLD),
    Group("C_fight",
          Rule("C0_drop_controlled", lambda c: True, c0_drop_controlled),
          Rule("C0_stop_chase", lambda c: True, S.b_stop_chase),
          Rule("C1_survive", lambda c: True, c1_survive),
          Rule("C2_interrupt", lambda c: True, c2_interrupt),
          Group("C3_protect_healer",
                Rule("hit", lambda c: True, c3_hit),
                when=lambda c: protect_plan(c)[0] is not None),
          Rule("C4_threat", lambda c: True, c4_threat),
          Group("C5_assist",
                Rule("no_target", lambda c: assist(c) is None, lambda c: HOLD),
                Rule("target_asleep", lambda c: assist(c)["id"] in asleep(c), lambda c: HOLD),
                Rule("wait_threat", c5_wait_threat, lambda c: HOLD),
                Rule("leash", c5_leash, lambda c: HOLD),
                Rule("hit", lambda c: True, lambda c: hit(c, assist(c), "assist")),
                prepare=assist_pick),
          when=fight),
    prepare=prepare,
)
