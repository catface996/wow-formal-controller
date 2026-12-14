"""Pieces every character's tree uses (moved out of healer.py on 2026-12-04 when the mage tree came).

  geometry       dist, toward, same_map, rank_no, seg_dist
  what is around fighting_ids, mob_spots / mob_groups (fighting / idle positions), controlled, idle_near,
                 drop_dead, drinking, mana
  spells         top (highest rank, ready), rank_table (a skill-file table at an entry's own rank), gcd
  buffs          self_buff_* (did a buff on itself land), party_buff_* / self_buff_todo / buff_action (missing
                 buffs on the party out of combat: the healer's Fortitude, the mage's Arcane Intellect, 2026-12-08)
  moving         go: a move, re-sent only every MOVE_RESEND_S while walking to about the same place;
                 walk_state (walking, judged by position too), stop_here, spot_ok / clear_spot (where it may walk)
  fight clock    fight_clock: in a fight while anyone near fights; over after FIGHT_CALM_S of calm
  danger         people / dangers: who is below DANGER_HP now or in DANGER_AHEAD_S (moved from healer.py on
                 2026-12-08 for the paladin's emergency heal, unchanged)
  travelling     travel / travel_hold / t_stop_attack / travel_group: module 2's "hold fire while travelling"
                 (common/travel.py, user 2026-12-06), one T_travel group per tree
  bookkeeping    learn_common: what the previous action did (moves, follow, cast bars, the global cooldown, sight
                 failures, mobs the server called dead); undo_failed_cast: an accepted cast the server reported failed
                 (events, decide/castwatch.py) gives its waits back, failed_cast / undo_note: what a tree takes back of
                 its own for it; follow_cast_bar: the cast bar's wait follows the server's bar as the teammates' looks
                 show it (pushed back / ended / unseen; 2026-12-09, A); bar_drop_mark / drop_cast_bar: the retreat's
                 walk drops a running bar (msg_d1208f0117a9); bar_mark / bar_learn / bar_busy: a bar one of the
                 retreat's own rows started (撤退 b's, the ROOTED rows'), which the walk waits for (msg_b6ee00c67622)
  rules          b_follow (out of combat: within FOLLOW_MAX_YD of the main), stop_follow (in a fight),
                 unfollow_first, no_cast_in_gcd, bar_marked (rule wrappers); rooted_bar_group (R_retreat/rooted_bar)
The fight-start back-off along the trail (retreat_yd) was dropped on 2026-12-04 (user: v2 needs no back-off; the
healer's safe spot and the mage's survive rule handle danger).
A tree keeps its own rules and imports these.

Fixes of 2026-12-04 (reviews/review-trees-20261204.md):
  - issue 4: every accepted cast, instants too, starts GCD_S of no casting (memory["gcd_until"], as the paladin tree
    and v1 did); moves and HOLD go on meanwhile.
  - issue 3: walking is judged by position as well: a move after which the character advanced less than
    WALK_STILL_YD in each of the last WALK_STILL_ROUNDS rounds is over (move_to answers OK and reports "no path" /
    a stop only in events).
  - issue 5: walk destinations come from clear_spot / spot_ok (v1 healguard.clear_spot): >= SPOT_FIGHT_YD from mobs
    fighting the party, >= SPOT_IDLE_YD from hostile mobs that have not started (crowd-controlled mobs count as such:
    they wake up), the straight walk >= SPOT_PATH_YD from them; no such spot -> no walk (never a straight fallback).
  - issue 6: idle_near: an AoE must not reach a mob that has not started (radius + AOE_IDLE_MARGIN_YD).
  - dead mobs: a mob the server called dead is left out of the pass (drop_dead). Since 2026-12-11 (Supervisor
    msg_a988fd77cfd8 F1) a mob read with hp 0 is no longer one of them: the record lists only living units, so 0 %
    is a living mob with less than 1 % left."""
import math
import re

from decide import skills as skills_mod
from decide.tree import HOLD, Group, Rule

MOVE_RESEND_S = 3.0
MOVE_SAME_YD = 4.0           # a new destination this close to the last one is the same walk (no re-send before 3 s)
TICK_SLACK_S = 0.5           # rounds come once a second, a little late: "every 3 s" means the round at about 3 s
ARRIVE_YD, WALK_MAX_S = 3.0, 12.0
WALK_STILL_YD, WALK_STILL_ROUNDS = 1.0, 2   # advanced less than 1 yd in each of the last 2 rounds: not walking
STUCK_SKIP_S = 6.0           # a walk found stuck: the same destination is not sent again for this long
FIGHT_RANGE_YD, FIGHT_CALM_S = 300.0, 3.0
FOLLOW_MAX_YD, REFOLLOW_S, FOLLOW_STAND_YD, FOLLOW_REFUSED_S, FOLLOW_MOVE_S = 5.0, 3.0, 2.5, 10.0, 1.5
STOP_FOLLOW_GIVE_UP = 2      # stop_follow refused this many times in a row: count the follow as over
# fewer follow re-sends (user 2026-12-04 "减少重复跟随"): while the server follow is on, it lags 5-8 yd behind a
# walking main (live: each follower re-sent follow ~4.4 times a minute). Within FOLLOW_RESEND_YD it is sent again only
# when the character has not moved FOLLOW_STILL_YD for REFOLLOW_S (the follow broke); farther, every REFOLLOW_S as before.
FOLLOW_RESEND_YD, FOLLOW_STILL_YD = 10.0, 1.0
# a server follow the guard believes on that does not move the character (Supervisor msg_e36503f2ceac B; live
# 2026-12-10 00:39:42 "Owentank 6 yd, not moving 447 s": the follow had ended without a word): the main walked
# FOLLOW_STALL_MAIN_YD in the last FOLLOW_STALL_S and the character less than FOLLOW_STALL_ME_YD -> follow again at once
# (follow_stalled), not only after the REFOLLOW_S stand within FOLLOW_RESEND_YD. The main must have walked that far
# FOLLOW_REACT_S before now already: a working server follow starts the follower within about a second, so a main who
# set off only just now proves nothing yet (the replay of a normal walk, see follow_stalled). Samples of the last
# FOLLOW_WATCH_KEEP_S (follow_watch).
FOLLOW_STALL_S, FOLLOW_STALL_MAIN_YD, FOLLOW_STALL_ME_YD, FOLLOW_REACT_S = 2.0, 2.0, 0.5, 1.0
FOLLOW_WATCH_KEEP_S = 4.0
# ... and when those re-sends do not move it either (Supervisor msg_533b728c48fc; review-small2-20261210 item 2: live
# 2026-12-10 00:39:42, 00:39:55 and 00:41:35 at Thunder Axe Fortress three server follows never moved Owenheal from a
# spot where move_to walked): stalled once more after FOLLOW_STALL_TRIES re-sends in a row without a step of
# FOLLOW_STALL_ME_YD, the follow counts as refused and b_follow's refused branch walks to where the main stands
FOLLOW_STALL_TRIES = 2
# ... and once the follow was counted as refused so in this out-of-combat stretch, every later stall walks at once,
# wherever it is, without the FOLLOW_STALL_TRIES re-sends (Supervisor msg_7336a6783da6 (1) for
# review-small2-followup2-20261210; before it, msg_19a5fe3bbf60 for review-small2-followup-20261210 item 2 had this
# within 20 yd of where it was refused, which never held on a 600 yd walk where the follow never moves the character:
# each refusal there was 71-91 yd from the last). memory["follow_refused_once"] = {"at", "t"}, the last refusal; it
# goes when a fight is on, or when the server follow is seen to move the character again (follow_moved_again: under
# the follow on the main it stood FOLLOW_STALL_S still and then moved FOLLOW_STALL_ME_YD from there)
DRINK_AURAS = ("Drink", "Food", "Refreshment")
GCD_S = 1.5                  # the global cooldown: no cast for this long after any accepted cast (instants too)
# warrior and rogue: 1 s (classic; live 2026-12-04: the tank's casts 8 of 8 and the rogue's 86 of 87 were accepted
# about 1 s after the previous one, fix-round review item 3). Casters keep 1.5 s.
GCD_BY_MEMBER = {"Owentank": 0.8, "Owenblade": 0.8}  # 1 s less the jitter of once-a-second rounds


def gcd_s(c):
    return GCD_BY_MEMBER.get(getattr(c, "name", None), GCD_S)
SPOT_FIGHT_YD, SPOT_IDLE_YD, SPOT_PATH_YD = 12.0, 15.0, 10.0   # clear_spot (issue 5)
SPOT_SPREAD_DEG, SPOT_ANGLES = 75.0, 13   # candidate spots: +-75 deg around the side the walker comes from (v1)
AOE_IDLE_MARGIN_YD = 2.0     # an AoE of radius r is not cast with a mob that has not started within r + 2 yd
DEAD_FORGET_S = 60.0         # a mob the server called dead is left out this long
CONTROL_KINDS = ("sheep", "gouge", "stun")


# ---------- geometry ----------
def dist(a, b):
    if not a or not b:
        return math.inf
    dz = a[2] - b[2] if len(a) > 2 and len(b) > 2 and a[2] is not None and b[2] is not None else 0.0
    return math.hypot(a[0] - b[0], a[1] - b[1], dz)


def rank_no(entry):
    digits = "".join(ch if ch.isdigit() else " " for ch in str((entry or {}).get("rank") or "")).split()
    return int(digits[0]) if digits else 0


def toward(frm, to, yd):
    """The point `yd` yards from `frm` in the direction of `to` (z of frm)."""
    d = math.hypot(to[0] - frm[0], to[1] - frm[1])
    if d < 1e-6:
        return list(frm)
    return [frm[0] + (to[0] - frm[0]) / d * yd, frm[1] + (to[1] - frm[1]) / d * yd, frm[2]]


def same_map(a, b):
    return a is None or b is None or a == b


def seg_dist(p, a, b):
    """Shortest distance from point p to the segment a-b (2D)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    u = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - (a[0] + u * dx), p[1] - (a[1] + u * dy))


# ---------- what is around ----------
def fighting_ids(c):
    """Ids of the mobs fighting the party: a member is their look target, or a member's status lists them."""
    ids = {m["id"] for m in c.mobs if m.get("attacking")}
    away = getattr(c, "away", ())  # members not here (context.AREA_YD): their attackers are elsewhere
    for n, m in c.collected.items():
        if n not in away and isinstance(m, dict) and m.get("ok"):
            ids |= {str(a.get("id")) for a in m.get("attackers") or []}
    return ids - set(c.flags.get("dead") or ())


def controlled(c):
    """Mob ids under anyone's crowd control (sheep, gouge, stun marks)."""
    return c.marked(*CONTROL_KINDS)


def mob_spots(c):
    """-> (fight, idle): [(id, pos)] of the mobs fighting the party, and of the hostile mobs that have not started
    plus the crowd-controlled ones (a sheep keeps its last victim as target, and a controlled mob wakes up: keep the
    distance of an idle mob from it, issue 8)."""
    fight, ctl, dead = fighting_ids(c), controlled(c), set(c.flags.get("dead") or ())
    f, idle = [], []
    for m in c.mobs:
        if not m.get("pos"):
            continue
        if m["id"] in ctl:
            idle.append((m["id"], m["pos"]))
        elif m["id"] in fight:
            f.append((m["id"], m["pos"]))
        elif m.get("reaction") == "hostile":
            idle.append((m["id"], m["pos"]))
    seen = {m["id"] for m in c.mobs} | dead
    away = getattr(c, "away", ())
    for mm in (v for k, v in c.collected.items() if k not in away):  # attackers from a status, behind a wall
        if isinstance(mm, dict) and mm.get("ok"):
            for a in mm.get("attackers") or []:
                aid = str(a.get("id"))
                if a.get("pos") and aid not in seen:
                    seen.add(aid)
                    (idle if aid in ctl else f).append((aid, a["pos"]))
    return f, idle


def mob_groups(c):
    """-> (positions of mobs fighting the party, positions of hostile mobs that have not started or are controlled)."""
    f, idle = mob_spots(c)
    return [p for _, p in f], [p for _, p in idle]


def idle_near(c, center, radius, margin=AOE_IDLE_MARGIN_YD):
    """Hostile mobs that have not started within radius + margin of center: an AoE there would pull them (issue 6)."""
    fight = fighting_ids(c)
    return [x for x in c.mobs if x["id"] not in fight and x.get("reaction") == "hostile" and x.get("pos")
            and dist(x["pos"], center) <= radius + margin]


def drop_dead(c):
    """Leave dead mobs out of this pass: the server answered "target is (already) dead" to an attack / cast on it
    within DEAD_FORGET_S (memory["dead"], learn_common). -> the ids left out (also flags["dead"]).
    A mob read with hp 0 stays (Supervisor msg_a988fd77cfd8 F1): the record lists living units only (the collector's
    look asks alive: true, collector/runner.py LOOK_ARGS; record.is_mob leaves alive: false out, the corpse window's
    looks go through record.alive_only), so 0 % is a living mob with less than 1 % left. Gnomeregan 2026-12-11
    03:55:28-03:57:03: a fleeing Caverndeep Burrower (elite 27) read 0 % and hit Owentank for ~95 s while all five
    guards left it out here and idled (tank C_fight/no_target, rogue C5_assist/no_target, mage C6_nothing, paladin
    assist/idle)."""
    dead = c.memory.setdefault("dead", {})
    for k in [k for k, t in dead.items() if c.now - t > DEAD_FORGET_S]:
        del dead[k]
    out = {x["id"] for x in c.mobs if x["id"] in dead}
    if out:
        c.info["collected"]["mobs"] = [x for x in c.mobs if x["id"] not in out]
    c.flags["dead"] = out
    return out


def drinking(c):
    return any((a.get("name") or "") in DRINK_AURAS for a in c.me.get("auras") or [])


def mana(c):
    """-> (mana %, mana points) or (None, None)."""
    p = c.me.get("power") or {}
    if p.get("type") != "mana":
        return None, None
    return p.get("pct"), p.get("cur")


def top(c, name):
    """The highest rank of a spell, when it is known and ready."""
    s = c.spell(name)
    return s if s and c.ready(name) else None


def rank_table(c, entry, table, default=None):
    """A skill-file rank table (cast_s, damage, heal, duration_s ...) at THIS spellbook entry's own rank (issue 18: a
    downranked Lesser Heal casts faster than the top rank); None / default when the file does not list it."""
    e = c.skill((entry or {}).get("name"))
    if table not in e:
        return default
    return skills_mod.rank_value(e[table], skills_mod.rank_num(entry), default)


REPORTED_GCD_MAX_S = 2.0   # a refusal's "global cooldown (N ms left)" holds the casts at most this long (=
                           # decide.execute.GCD_HOLD_MAX_S, test_decide checks it)
_REPORTED_GCD = re.compile(r"global cooldown \((\d+)\s*ms left\)", re.IGNORECASE)
# an accepted cast the server then reports failed (events, undo_failed_cast), Supervisor msg_b58c6bbc6e8c item 2:
REPEAT_FAIL_S = 10.0       # the same spell on the same target failing again within this long: the second in a row
REPEAT_WAIT_S = 3.0        # ... then a tree's own timer on him ends this long after it (repeat_wait), not at once


def gcd(c):
    """Inside the global cooldown of the last accepted cast, or of the time a refusal reported (learn_common sets
    memory["gcd_until"]: "global cooldown (N ms left)", or casting something with left_ms N, why "busy")."""
    return c.now < c.memory.get("gcd_until", 0.0)


# ---------- did a buff on itself land ----------
# "OK queued" only says the server took the cast: a buff can silently not land, nothing spent and no event (Blessing of
# Might cast with no target, 2026-12-03; the rogue's Slice and Dice with no target, 2026-12-05: 9 accepted casts on
# Rhahk'Zor, no aura, no energy spent). A buff a guard casts on itself is judged on its own status reads after the
# cast; a miss keeps the spell off for a while, twice as long each miss in a row. Log lines go to
# flags["rotation_log"] ({"rotation": "buff_landed" / "buff_missed"}, written by the runner after the action).
SELF_BUFF_SEEN_S = 0.2       # a status read at least this long after the cast may show the aura
SELF_BUFF_MISS_S = 1.5       # a read this long after the cast without it: it did not land
SELF_BUFF_FORGET_S = 15.0    # no status read this long after the cast: drop the check
SELF_BUFF_BACKOFF_S, SELF_BUFF_BACKOFF_MAX_S = 30.0, 240.0


def rotation_log(c, line):
    c.flags.setdefault("rotation_log", []).append(line)


def status_read_t(c, name=None):
    """When a member's status (its auras) was read: the record's ts less status_age_s; None when never read."""
    col = c.collected.get(name or c.name) or {}
    age = col.get("status_age_s")
    if age is None or not col.get("ok") or not isinstance(col.get("auras"), list):
        return None
    src = (c.info.get("source") or {}).get("ts")
    return float(src if src is not None else c.now) - float(age)


def self_buff_cast(c, spell, t, **extra):
    """The server accepted a cast of `spell` (a buff on this character) at t: check it on the next status reads."""
    c.memory.setdefault("self_buff", {})[spell] = {"t": t, **extra}


def self_buff_pending(c, spell):
    return spell in (c.memory.get("self_buff") or {})


def self_buff_off(c, spell):
    """The buff missed lately: not cast again until its back-off ends."""
    return c.now < (c.memory.get("self_buff_off") or {}).get(spell, 0.0)


def self_buff_check(c, spell):
    """prepare: judge a pending cast of `spell` -> None (nothing to judge yet), ("landed", entry) or ("missed", entry)
    with the extra fields self_buff_cast was given."""
    pend = c.memory.get("self_buff") or {}
    p = pend.get(spell)
    if not p:
        return None
    rt, since = status_read_t(c), c.now - p["t"]
    names = {a.get("name") for a in c.me.get("auras") or []} if rt is not None else set()
    if rt is not None and rt >= p["t"] + SELF_BUFF_SEEN_S and spell in names:
        pend.pop(spell)
        n0 = (c.memory.get("self_buff_misses") or {}).pop(spell, 0)
        rotation_log(c, {"rotation": "buff_landed", "spell": spell, **({"after_misses": n0} if n0 else {})})
        return "landed", p
    if rt is None or rt < p["t"] + SELF_BUFF_MISS_S:
        if since > SELF_BUFF_FORGET_S:
            pend.pop(spell)  # never read again (the status keeps failing): stop checking
        return None
    pend.pop(spell)
    misses = c.memory.setdefault("self_buff_misses", {})
    n = misses[spell] = misses.get(spell, 0) + 1
    wait = min(SELF_BUFF_BACKOFF_MAX_S, SELF_BUFF_BACKOFF_S * 2 ** (n - 1))
    c.memory.setdefault("self_buff_off", {})[spell] = c.now + wait
    rotation_log(c, {"rotation": "buff_missed", "spell": spell, "misses": n, "retry_in_s": wait})
    return "missed", p


def self_buff_todo(c, spells):
    """[(this member, spellbook entry, target)] of the buffs in `spells` (on itself only: Inner Fire, Frost Armor) to
    cast now: known and ready, its own status read and the buff not in it (missing; never a refresh), not waiting for
    its landing check (self_buff_pending) or its back-off (self_buff_off). target: its own id when the spellbook range
    is > 0 (without a target such a buff never lands, 2026-12-03 Blessing of Might), else None (range 0 takes none)."""
    if status_read_t(c) is None:
        return []
    out = []
    for sp in spells:
        s = c.spell(sp)
        if not s or not c.ready(sp) or has_aura(c, c.name, sp) or self_buff_pending(c, sp) or self_buff_off(c, sp):
            continue
        out.append((c.name, s, c.my["id"] if float(s.get("range") or 0) > 0 else None))
    return out


# ---------- missing buffs on the party, out of combat (Supervisor for the user, 2026-12-08) ----------
# The healer's Power Word: Fortitude and the mage's Arcane Intellect, after the paladin's pattern (paladin.py
# buff_needs / r_buffs / verify_buffs): only a MISSING buff (none of it on him: never a refresh), on a member alive and
# here whose status was read, within PARTY_BUFF_RANGE_YD; one cast a round, the others needed as its fallbacks, each
# with its own target. A spell with a spellbook range > 0 always carries the member's id, its own id on itself. The
# cast the server accepted is not sent again on him before its landing check: the first status of that member read
# after the cast; the buff not on him -> it did not land: not again for PARTY_BUFF_VERIFY_S, twice as long each miss
# in a row, up to PARTY_BUFF_BACKOFF_MAX_S. A member a buff could not reach (sight, range) is skipped
# PARTY_BUFF_SKIP_S. Lines {"rotation": "buff_landed" / "buff_missed", "spell", "target"} (flags["rotation_log"]).
# The trees call party_buff_learn in learn and party_buff_verify in prepare; the rule's own conditions (out of combat,
# its mana floor, not drinking) stay in the tree.
PARTY_BUFF_RANGE_YD = 30.0
PARTY_BUFF_VERIFY_S, PARTY_BUFF_BACKOFF_MAX_S = 10.0, 60.0
PARTY_BUFF_SEEN_S = 0.2      # a status read this soon after the cast may not show it yet (the paladin's VERIFY_MARGIN_S)
PARTY_BUFF_SKIP_S = 10.0


def member_auras(c, name):
    """A member's auras from its last status read, or None when its status was never read."""
    col = c.collected.get(name) or {}
    a = col.get("auras")
    return a if col.get("ok") and isinstance(a, list) else None


def has_aura(c, name, spell):
    return any(a.get("name") == spell for a in member_auras(c, name) or [])


def member_name(c, mid):
    """The member whose unit id this is, or None."""
    return next((n for n, i in c.members.items() if mid is not None and isinstance(i, dict) and i.get("id") == str(mid)),
                None)


def party_buff_todo(c, plan):
    """plan: ((member, spell), ...) in priority order -> [(member, spellbook entry, target id or None)] of the buffs to
    cast now: the spell known and ready; the member alive and here (c.members), its status read, the buff not on him;
    within PARTY_BUFF_RANGE_YD (itself always); not waiting for a landing check (pending until his next status, at
    most PARTY_BUFF_BACKOFF_MAX_S) or a back-off; not skipped after a sight / range refusal. A range-0 spell only
    on itself (no target)."""
    m, now = c.memory, c.now
    wait, skip = m.get("party_buff_wait") or {}, m.get("party_buff_skip") or {}
    pend = m.get("party_buff_pending") or {}
    out = []
    for name, sp in plan:
        s = c.spell(sp)
        info = c.members.get(name) or {}
        if not s or not c.ready(sp) or info.get("state") != "alive":
            continue
        if member_auras(c, name) is None or has_aura(c, name, sp):
            continue  # never read, or on (missing only: no refresh)
        rng = float(s.get("range") or 0)
        if name != c.name and (rng <= 0 or dist(info.get("pos"), c.my["pos"]) > PARTY_BUFF_RANGE_YD):
            continue
        tid = (c.my["id"] if name == c.name else info.get("id")) if rng > 0 else None
        if rng > 0 and tid is None:
            continue
        if f"{name}|{sp}" in pend:
            continue  # its landing check is not done (his status not read since): no second cast meanwhile
        if wait.get(f"{name}|{sp}", 0.0) > now or (tid is not None and skip.get(str(tid), 0.0) > now):
            continue
        out.append((name, s, tid))
    return out


def buff_action(c, opts):
    """opts: [(member, spellbook entry, target id or None)] -> one cast action: the first, the rest as its fallbacks
    (each with its own target). Its why starts with "buff" (party_buff_learn finds the buff actions by it)."""
    (name, s0, t0), rest = opts[0], opts[1:]
    a = {"do": "cast", "spell": s0["id"]}
    if t0 is not None:
        a["target"] = str(t0)
    fb = [{"spell": s["id"], **({"target": str(t)} if t is not None else {})} for _n, s, t in rest]
    if fb:
        a["fallback"] = fb
    m = c.memory
    miss = (m.get("party_buff_misses") or {}).get(f"{name}|{s0['name']}") or \
        ((m.get("self_buff_misses") or {}).get(s0["name"]) if name == c.name else None)
    text = f"buff {s0['name']} -> {name} (missing{f', did not land {miss}x before' if miss else ''})"
    if rest:
        nxt = ", ".join(f"{n}:{s['name']}" for n, s, _t in rest)
        text += f"; then {nxt}"
    a["why"] = text
    return a


def party_buff_learn(c, ok, entry, tid, t, result, action, spells):
    """learn (after learn_common): an accepted cast of one of `spells` (the party buffs) -> its landing check is pending
    on that member and it is not cast on him again before it; a sight / range refusal in a buff action (why "buff
    ...") -> that member skipped PARTY_BUFF_SKIP_S."""
    m = c.memory
    if ok and entry.get("name") in spells:
        who = member_name(c, tid) or c.name
        k = f"{who}|{entry['name']}"
        m.setdefault("party_buff_pending", {})[k] = t
        wait = m.setdefault("party_buff_wait", {})
        wait[k] = max(wait.get(k, 0.0), t + PARTY_BUFF_VERIFY_S)
    if str((action or {}).get("why") or "").startswith("buff"):
        for tr in (result or {}).get("tried") or []:
            if tr.get("ok") is False and tr.get("why") == "target" and tr.get("target"):
                m.setdefault("party_buff_skip", {})[str(tr["target"])] = t + PARTY_BUFF_SKIP_S


def party_buff_verify(c):
    """prepare: judge each pending party buff on the first status of that member read PARTY_BUFF_SEEN_S or more after
    its cast: on him -> landed (misses and back-off cleared); not on him -> missed: not again for PARTY_BUFF_VERIFY_S x
    2^(misses - 1), at most PARTY_BUFF_BACKOFF_MAX_S. A member never read again within PARTY_BUFF_BACKOFF_MAX_S: the
    check is dropped. Expired waits and skips are forgotten."""
    m, now = c.memory, c.now
    pend, wait = m.setdefault("party_buff_pending", {}), m.setdefault("party_buff_wait", {})
    misses = m.setdefault("party_buff_misses", {})
    for k, cast_t in list(pend.items()):
        who, spell = k.split("|", 1)
        rt = status_read_t(c, who)
        if rt is None or rt < cast_t + PARTY_BUFF_SEEN_S:
            if now - cast_t > PARTY_BUFF_BACKOFF_MAX_S:
                pend.pop(k)  # never read again (member gone): stop checking
            continue
        pend.pop(k)
        if has_aura(c, who, spell):
            n0 = misses.pop(k, 0)
            wait.pop(k, None)
            rotation_log(c, {"rotation": "buff_landed", "spell": spell, "target": who,
                             **({"after_misses": n0} if n0 else {})})
            continue
        n = misses[k] = misses.get(k, 0) + 1
        w = min(PARTY_BUFF_BACKOFF_MAX_S, PARTY_BUFF_VERIFY_S * 2 ** (n - 1))
        wait[k] = now + w
        rotation_log(c, {"rotation": "buff_missed", "spell": spell, "target": who, "misses": n, "retry_in_s": w})
    for d in (wait, m.setdefault("party_buff_skip", {})):
        for kk in [kk for kk, until in d.items() if until <= now]:
            del d[kk]


# ---------- fleeing mobs (user 2026-12-05) ----------
# User: "当怪物残血，会逃跑，此时近战要不要跟上去，如果跟上去，可能就拉到其他怪的仇恨，要有算法判断。对于有其他怪的情况，
# 只能让远程攻击", then "所有近战，都要是一样的逻辑，追的前提是前方没有更多的怪；治疗不攻击逃跑的怪；没别的就照常追".
# A mob flees when, at FLEE_HP % or less and having fought the party within FLEE_FOUGHT_S, it has no target and got
# FLEE_AWAY_YD farther from the centre of the party within FLEE_TRACK_S (seen live: Defias Watchman 7 %, Defias Evoker
# 5 %, Goblin Craftsman 3 %, all with no target; a low mob with no target that stands still is not fleeing, live
# 14:06-14:14 Defias Squallshapers at 4-12 % showed no target for 1-3 rounds without moving). Its path ahead is the segment from where it is to where it will be FLEE_AHEAD_S
# later at its own speed; a hostile mob that has not started within FLEE_DANGER_YD of that path is "a mob ahead":
# then no melee chases it (b_stop_chase: the server's attack order would walk them after it), the mage shoots it.
# Only the mobs the five looks show count (one behind a corner does not). Log lines {"flee": start / chase / no_chase /
# end} go to flags["flee_log"] (written by the runner after the action).
FLEE_HP = 30
FLEE_FOUGHT_S = 10.0
FLEE_AWAY_YD = 1.5
FLEE_TRACK_S = 2.5
FLEE_AHEAD_S = 3.0
FLEE_DANGER_YD = 20.0
MELEE_REACH_YD = 5.0


def _party_gap(c, pos):
    """Yards from pos to the centre of the members alive here (their positions now). The centre, not the nearest
    member: a melee the server's attack walks after the mob stays next to it (live 14:08:38-40, Goblin Shipbuilder:
    4.6 yd/s away, the tank 2.2-2.4 yd from it all along)."""
    pts = [i["pos"] for i in c.members.values() if isinstance(i, dict) and i.get("state") == "alive" and i.get("pos")]
    if not pts:
        return math.inf
    centre = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
    return math.hypot(pos[0] - centre[0], pos[1] - centre[1])


def _flee_log(c, kind, mid, f=None, **extra):
    line = {"flee": kind, "mob": mid}
    if f:
        x = f["mob"]
        line.update(name=x.get("name"), hp=x.get("hp_pct"), yd=round(dist(c.my["pos"], x["pos"]), 1),
                    speed=f["speed"], chase=f["chase"], ahead=[round(v, 1) for v in f["ahead"]],
                    danger=[{"name": n, "id": i, "yd": d} for n, i, d in f["danger"][:3]])
    line.update(extra)
    c.flags.setdefault("flee_log", []).append(line)


def fleeing(c):
    """{mob id: {"mob", "speed" (yd/s), "ahead" (where it will be in FLEE_AHEAD_S), "danger" [(name, id, yd from its
    path)], "chase" (no mob ahead)}} of the mobs fleeing now; once a pass (flags), keeping memory["flee"] = {"track":
    {id: [(t, pos)]}, "fought": {id: t}, "on": {id: chase}} and logging start / chase / no_chase / end."""
    if "fleeing" in c.flags:
        return c.flags["fleeing"]
    c.flags["fleeing"] = out = {}
    if not c.my.get("pos"):
        return out
    st, now = c.memory.setdefault("flee", {}), c.now
    track, fought, on = (st.setdefault(k, {}) for k in ("track", "fought", "on"))
    party = {i.get("id") for i in c.members.values() if isinstance(i, dict) and i.get("id")}
    here = {x["id"]: x for x in c.mobs if x.get("pos")}
    for k in [k for k in track if k not in here]:
        del track[k]
    for k in [k for k, t in fought.items() if now - t > FLEE_FOUGHT_S]:
        del fought[k]
    ctl = controlled(c)
    for mid, x in here.items():
        tgt = str((x.get("target") or {}).get("id") or "")
        if tgt and tgt in party:
            fought[mid] = now
        pts = [(t, p) for t, p in track.get(mid, []) if now - t <= FLEE_TRACK_S] + [(now, list(x["pos"]))]
        track[mid] = pts
        hp = x.get("hp_pct")
        if tgt or mid not in fought or mid in ctl or not isinstance(hp, (int, float)) or hp > FLEE_HP:
            continue
        t0, p0 = pts[0]
        away = _party_gap(c, x["pos"]) - _party_gap(c, p0)
        if mid not in on and (now - t0 < 0.5 or away < FLEE_AWAY_YD):
            continue
        older = [(t, p) for t, p in pts[:-1] if now - t >= 0.5]
        tv, pv = older[-1] if older else (t0, p0)   # its speed now: from the latest point at least 0.5 s old
        dt = max(now - tv, 1e-6)
        v = [(x["pos"][i] - pv[i]) / dt for i in (0, 1)]
        speed = math.hypot(*v) if older else 0.0
        ahead = [x["pos"][0] + v[0] * FLEE_AHEAD_S, x["pos"][1] + v[1] * FLEE_AHEAD_S] + list(x["pos"][2:3])
        out[mid] = {"mob": x, "speed": round(speed, 1), "ahead": ahead, "danger": []}
    fight = fighting_ids(c)
    for mid, f in out.items():
        x = f["mob"]
        for y in c.mobs:
            if y["id"] == mid or y["id"] in out or y["id"] in fight or y["id"] in ctl or not y.get("pos"):
                continue
            if y.get("reaction") != "hostile" or str((y.get("target") or {}).get("id") or "") in party:
                continue
            gap = seg_dist(y["pos"], x["pos"], f["ahead"])
            if gap <= FLEE_DANGER_YD:
                f["danger"].append((y.get("name"), y["id"], round(gap, 1)))
        f["danger"].sort(key=lambda d: d[2])
        f["chase"] = not f["danger"]
        if mid not in on:
            _flee_log(c, "start", mid, f)
        elif on[mid] != f["chase"]:
            _flee_log(c, "chase" if f["chase"] else "no_chase", mid, f)
        on[mid] = f["chase"]
    for k in [k for k in on if k not in out]:
        x = here.get(k)
        if x is None:
            why = "gone"          # dead or out of every look
        elif (x.get("target") or {}).get("id"):
            why = "target"        # it has a target again: a normal mob
        elif k in ctl:
            why = "controlled"
        elif not isinstance(x.get("hp_pct"), (int, float)) or x["hp_pct"] > FLEE_HP:
            why = "hp"
        else:
            why = "fought_long_ago"  # no party target for FLEE_FOUGHT_S: no longer counted as this fight's
        _flee_log(c, "end", k, why=why, name=(x or {}).get("name"))
        del on[k]
    return out


def no_chase(c):
    """Ids of the fleeing mobs no melee may chase: a mob ahead of them."""
    return {k for k, f in fleeing(c).items() if not f["chase"]}


def b_stop_chase(c):
    """All melee (tank, rogue, paladin; user "所有近战，都要是一样的逻辑"): its attack order is on a fleeing mob with
    a mob ahead and that mob is out of melee reach: stop_attack, or the server walks it after the mob into the others.
    Still in reach: nothing here (it may be hit this round). A fleeing mob with nothing ahead is chased as before."""
    a = c.memory.get("attacking")
    f = fleeing(c).get(a) if a else None
    if not f or f["chase"]:
        return None
    x = f["mob"]
    d = dist(c.my["pos"], x["pos"])
    if d <= MELEE_REACH_YD:
        return None
    n, _i, yd = f["danger"][0]
    return {"do": "stop_attack", "why": f"{x.get('name')} flees ({x.get('hp_pct')} %, {d:.0f} yd): {n} {yd:.0f} yd "
                                        f"from its path ahead, no chase (ranged only)"}


# ---------- travelling, hold fire (user 2026-12-06) ----------
# User: "如果是在做任务，需要跑到目的地，但是经常会被怪物打断 ... 只要没有低于50%且在运动中，就不发起攻击，这个是可以做统一
# 判断的". Module 2 judges it once for all five (common/travel.py: the main was walking before the fight, every attacked
# member at 50 % or more, fewer than 3 mobs on the party, no elite, the main still walking); every tree's T_travel group
# then keeps its guard out of the fight: no attack, taunt, damage, sheep or walk to a spot. The healer and mage keep following
# the main, the healer casts instants only (Renew, Power Word: Shield: a cast bar would stop it), the paladin keeps its
# buffs up (instants). Once module 2 releases it, the fight is fought as before.
def travel(c):
    """Module 2's travel judgement (data/guards/<member>.json "travel"): {"hold", "state", "since", "why", ...}, or {}."""
    t = c.info.get("travel")
    return t if isinstance(t, dict) else {}


def travel_hold(c):
    return bool(travel(c).get("hold"))


def travel_why(c):
    w = travel(c).get("why")
    return f"travelling, hold fire ({w})" if w else "travelling, hold fire"


def t_stop_attack(c):
    """An attack order of this guard is still on a mob that is not one of this fight's (the server walks a melee after
    its target, off the way): stop it, once a hold. An order on a mob that fights the party now is left alone (an
    agent's own attack; review-travel-hold-20261206 item 2)."""
    since, a = travel(c).get("since"), c.memory.get("attacking")
    if not a or c.memory.get("travel_stopped") == since:
        return None
    if a in fighting_ids(c) or not any(x["id"] == a for x in c.mobs):
        return None
    c.memory["travel_stopped"] = since
    return {"do": "stop_attack", "why": travel_why(c)}


def travel_group(*middle):
    """Every tree's T_travel group: stop an attack order, then the tree's own allowed rules, else HOLD."""
    return Group("T_travel",
                 Rule("stop_attack", lambda c: True, t_stop_attack),
                 *middle,
                 Rule("hold", lambda c: True, lambda c: HOLD),
                 when=travel_hold)


# ---------- the whole party retreats (user 2026-12-06) ----------
# User: "增加另外一个机制，就是整个team大撤退，发现有大量怪物朝队伍跑过来 ... 决定是否大撤退，如果[确定]大撤退，就要使用队列里的
# 点位，自动move到对应的下一个点位，直到脱离战斗，或者[没]有位置可选". Module 2 decides it and gives every member its way back
# (common/retreat.py: info["retreat"] {"on", "since", "why", "routes": {member: [points, newest first]}}); each tree's
# R_retreat group then walks it point by point: no attack (an attack order is stopped once), the mage roots 2+ melee
# mobs with Frost Nova first, the healer casts instants between the legs. Lines {"retreat": "leg" / "stuck_skip" /
# "stuck_to" / "stuck_to_arrived" / "stuck_to_end" / "done" / "frost_nova" / "rooted" / "rooted_end"} go to
# flags["retreat_log"] (written by the runner after the action). A tree may name a member to walk toward once a leg of
# its way back is stuck (retreat_group(stuck_to=...);
# the tank: Owenheal, Supervisor 2026-12-08 "撤退时坦克卡住就改为朝治疗方向走"): from then on, for the rest of this
# retreat, it walks to that member instead of its next point; that member gone (stuck_target: dead, another map,
# flying, no longer in this retreat, too far): back to its own way from where it stands; not read for a round: it waits
# STUCK_TO_UNREAD_S first. Lines stuck_skip / stuck_to carry hp, attackers, debuffs and the last steps (stuck_facts).
RETREAT_ARRIVE_YD = 4.0      # this near a route point: on to the next one (the walk never stops at a point)
STUCK_TO_MAX_YD = 200.0      # a stuck walk heads for a member at most this far off (a split party: never 11 km away)
STUCK_TO_UNREAD_S = 3.0      # that member not read: keep heading for it this long, then back to its own way
STUCK_TO_LEFT_YD = 10.0      # this far from the member again after an arrival: the next arrival is logged again
# Held in place in a retreat (Supervisor for the user 2026-12-08, msg_1f58903c6869: "撤退中身上有定身类 debuff（Frost Nova
# 等 root/stun）时，不跳点、不换路，原地反击身边在打自己的怪，定身结束再接着撤；所有职业都适用（治疗定身时照常读条治疗）"). At
# 17:42 that day Owentank died in a retreat in Hillsbrad: its walk was found stuck and the leg skipped (stuck_skip); a
# passive aura recording afterwards showed Torn Fin Tidehunters' Frost Nova (8 s) on four members at once. Behind the
# switch retreat_rooted (decide/config.json, per character, false for all five until the user answers: Supervisor
# msg_1d63b9bd5104; off = the retreat of before, rooted_on). While held, R_retreat's first child, the rooted group
# (retreat_group(rooted=...)), takes the round: stunned -> nothing; rooted ->
# the tree's own rows (melee: hit back, HIT_BACK; the mage: Frost Nova, a nuke; the healer: its fight heals, no walk),
# else HOLD; the leg is neither judged stuck nor skipped and is walked again once the hold ends. The status gives
# each aura's name / type / remaining_sec only, no rooted / stunned flag: a hold is judged by the debuff's NAME. The
# lists are seeds, matched by the server's English names; they grow from the logs (stuck_skip / stuck_to lines carry
# the member's debuff names). "Dazed" (a 4 s slow) is no root: it still walks.
ROOT_AURAS = frozenset({"Frost Nova", "Frostbite", "Entangling Roots", "Encasing Webs", "Web", "Web Spray", "Net",
                        "Improved Hamstring", "Entrapment"})           # rooted: it can still attack / cast, not move
STUN_AURAS = frozenset({"Hammer of Justice", "Bash", "Kidney Shot", "Cheap Shot", "Charge Stun", "Intercept Stun",
                        "War Stomp", "Concussion Blow", "Knockdown", "Stun", "Gouge", "Sap", "Sleep",
                        "Polymorph"})                                  # stunned: it can do nothing
HELD_FRESH_S = 3.0           # a status older than this (its age in the record + the round's age) says nothing of a hold
HIT_BACK_YD = 6.0            # rooted melee hit back a mob on it this close (melee 5 yd + 1, the tank's TAUNT_REACH_YD)


def retreat(c):
    r = c.info.get("retreat")
    return r if isinstance(r, dict) else {}


def retreat_on(c):
    r = retreat(c)
    return bool(r.get("on")) and bool((r.get("routes") or {}).get(c.name))


def retreat_log(c, line):
    c.flags.setdefault("retreat_log", []).append(line)


def r_stop_attack(c):
    """Retreating: an attack order still on (the server would walk it back after the mob): stop it, once."""
    since = retreat(c).get("since")
    if not c.memory.get("attacking") or c.memory.get("retreat_stopped") == since:
        return None
    c.memory["retreat_stopped"] = since
    return {"do": "stop_attack", "why": f"retreat: {retreat(c).get('why') or ''}".rstrip(": ")}


def stuck_target(c, name):
    """Can a stuck retreat walk head for member `name`? -> (its position, None) when it can, else (None, why):
    "missing" (not in the record), "dead", "ghost", "not_in_retreat" (module 2 gave it no way back in this retreat:
    not near the party when the retreat began), "unread" (its status or position not read this round: the only case
    the walk waits for, STUCK_TO_UNREAD_S), "flying", "transport", "map" (another map), "far" (farther than
    STUCK_TO_MAX_YD: a split party)."""
    i = c.members.get(name) if name else None
    if not isinstance(i, dict):
        return None, "missing"
    state = i.get("state")
    if state in ("dead", "ghost"):
        return None, state
    if name not in (retreat(c).get("routes") or {}):
        return None, "not_in_retreat"
    if state not in ("alive", "away") or not i.get("pos"):
        return None, "unread"
    if i.get("flying"):
        return None, "flying"
    if i.get("transport"):
        return None, "transport"
    if i.get("map") is not None and c.my.get("map") is not None and i["map"] != c.my["map"]:
        return None, "map"
    if dist(c.my["pos"], i["pos"]) > STUCK_TO_MAX_YD:
        return None, "far"
    return i["pos"], None


def debuffs(c):
    """The names of the debuffs on this member in its last status read (a root shows here: Frost Nova ...)."""
    return [a.get("name") for a in c.me.get("auras") or [] if a.get("type") == "debuff" and a.get("name")]


def stuck_facts(c, st):
    """What a stuck_skip / stuck_to line carries so the cause can be read later (review-tank-healer-reach item 3):
    hp, attackers, debuffs, the last rounds' steps (walk_track) and how far this leg got in how long."""
    here, track = c.my["pos"], c.memory.get("walk_track") or []
    out = {"hp": c.my.get("hp_pct"), "hit_by": len(c.me.get("attackers") or []), "debuffs": debuffs(c),
           "steps": [round(dist(a[1], b[1]), 1) for a, b in zip(track, track[1:])]}
    if st.get("leg_t") is not None:
        out["leg_s"] = round(c.now - st["leg_t"], 1)
        out["moved_yd"] = round(dist(st.get("leg_from"), here), 1)
    return out


def r_to_member(c, st, pos):
    """The walk toward member st["to"] after a stuck leg (a member point: a real point). Re-sent every MOVE_RESEND_S,
    and at once when the member moved more than MOVE_SAME_YD (go): while it walks on, that is about every round, so
    this walk is never judged stuck then; it is judged stuck (and waits STUCK_SKIP_S) only while the member stands.
    None within RETREAT_ARRIVE_YD of it (one {"retreat": "stuck_to_arrived"} line the first time) and between re-sends."""
    name = st["to"]
    if st.get("arrived") and dist(c.my["pos"], pos) > STUCK_TO_LEFT_YD:
        st["arrived"] = False   # it walked off from the member: the next arrival is logged again
    if dist(c.my["pos"], pos) <= RETREAT_ARRIVE_YD:
        if not st.get("arrived"):
            st["arrived"] = True
            retreat_log(c, {"retreat": "stuck_to_arrived", "member": name, "after_s": round(c.now - st["t0"], 1),
                            "hp": c.my.get("hp_pct"), "hit_by": len(c.me.get("attackers") or [])})
        return None
    act = go(c, pos, f"retreat: stuck, to {name}")
    c.flags.pop("stuck", None)
    return act


def r_walk(c, stuck_to=None):
    """The next point of its way back: points it has reached (RETREAT_ARRIVE_YD) or already passed (it is nearer to
    the one after than that point is) are skipped; a point whose walk got stuck is skipped too, or, with stuck_to (a
    member's name) that can be walked to (stuck_target), the rest of this retreat walks toward that member
    (r_to_member); that member not read: the walk waits up to STUCK_TO_UNREAD_S; gone otherwise: back to its own way
    from where it stands. The walk is re-sent every MOVE_RESEND_S (go); None in between (the round is free for an
    instant), and None once every point is done (it waits there: the group's HOLD)."""
    if not c.flags.get("walk_state_ran"):
        walk_state(c)  # the tank and the paladin never walk otherwise
    r = retreat(c)
    route, since = r["routes"][c.name], r.get("since")
    st = c.memory.get("retreat_walk")
    if not st or st.get("since") != since:
        st = c.memory["retreat_walk"] = {"since": since, "i": 0, "n": len(route), "t0": c.now, "done": False,
                                         "leg": None, "to": None}
    here, i = c.my["pos"], st["i"]
    hold = r.get("hold_for") if isinstance(r.get("hold_for"), dict) else None
    if hold and hold.get("member") != c.name and isinstance(hold.get("pos"), list) and len(hold["pos"]) >= 2:
        # common/retreat.py hold_for (wow commander 2026-12-13 msg_a9c2fea8663b, never abandon the chased): a member
        # held in place (rooted / stunned) and hit: nobody walks on farther than HOLD_FOR_YD from him; one already
        # farther walks back to HOLD_BACK_YD from him (a real point: on the line to where he stands), the leg waits
        hp = hold["pos"]
        d = dist(here, hp)
        if d > HOLD_FOR_YD:
            k = HOLD_BACK_YD / d
            to = [hp[0] + (here[0] - hp[0]) * k, hp[1] + (here[1] - hp[1]) * k,
                  hp[2] if len(hp) > 2 and hp[2] is not None else here[2]]
            if st.get("hold_log") != hold.get("since"):
                st["hold_log"] = hold.get("since")
                retreat_log(c, {"retreat": "hold_back", "member": hold["member"], "yd": round(d, 1),
                                "to": [round(v, 1) for v in to], "at": [round(v, 1) for v in here if v is not None]})
            return go(c, to, f"retreat: wait for {hold['member']} ({hold.get('aura')})")
    else:
        hold = None
    if st.get("to"):
        pos, why = stuck_target(c, st["to"]) if st["to"] == stuck_to else (None, "off")  # the switch turned off
        if pos is not None:
            st.pop("unread_t", None)
            return r_to_member(c, st, pos)
        if why == "unread" and c.now - st.setdefault("unread_t", c.now) < STUCK_TO_UNREAD_S - TICK_SLACK_S:
            return None  # not read this round: keep heading for it (its last walk goes on)
        retreat_log(c, {"retreat": "stuck_to_end", "member": st["to"], "why": why,
                        "at": [round(v, 1) for v in here if v is not None], "hp": c.my.get("hp_pct"),
                        "hit_by": len(c.me.get("attackers") or [])})
        st["to"] = None  # the member is gone (dead, another map, flying ...): back to its own way from here
        st.pop("unread_t", None)
    while i < len(route):
        if dist(here, route[i]) <= RETREAT_ARRIVE_YD or \
                (i + 1 < len(route) and dist(here, route[i + 1]) < dist(route[i], route[i + 1])):
            i += 1
            continue
        break
    act = None
    while i < len(route):
        if hold and dist(route[i], hold["pos"]) > HOLD_FOR_YD:
            st["i"] = i
            return None                      # hold_for: the next point is farther than HOLD_FOR_YD from him: wait
        act = go(c, route[i], f"retreat {i + 1}/{len(route)}")
        if act is None and c.flags.pop("stuck", None):
            pos, why_not = stuck_target(c, stuck_to) if stuck_to else (None, None)
            facts = stuck_facts(c, st)
            if pos is not None:
                st["i"], st["to"] = i, stuck_to
                retreat_log(c, {"retreat": "stuck_to", "leg": i + 1, "legs": len(route), "to": route[i],
                                "member": stuck_to, "member_yd": round(dist(here, pos), 1),
                                "at": [round(v, 1) for v in here if v is not None], **facts})
                return r_to_member(c, st, pos)
            retreat_log(c, {"retreat": "stuck_skip", "leg": i + 1, "legs": len(route), "to": route[i],
                            "at": [round(v, 1) for v in here if v is not None], **facts,
                            **({"not_to": {"member": stuck_to, "why": why_not}} if stuck_to else {})})
            i += 1
            continue
        break
    st["i"] = i
    if i >= len(route):
        if not st["done"]:
            st["done"] = True
            retreat_log(c, {"retreat": "done", "legs": len(route), "after_s": round(c.now - st["t0"], 1),
                            "at": [round(v, 1) for v in here if v is not None], "hp": c.my.get("hp_pct"),
                            "hit_by": len(c.me.get("attackers") or [])})
        return None
    if act and st["leg"] != i:
        st["leg"], st["leg_t"], st["leg_from"] = i, c.now, list(here)
        retreat_log(c, {"retreat": "leg", "leg": i + 1, "legs": len(route), "from": [round(v, 1) for v in here if v is not None],
                        "to": [round(v, 1) for v in route[i] if v is not None], "yd": round(dist(here, route[i]), 1),
                        "hp": c.my.get("hp_pct"), "hit_by": len(c.me.get("attackers") or []),
                        "after_s": round(c.now - st["t0"], 1)})
    return act


HOLD_FOR_YD, HOLD_BACK_YD = 30.0, 20.0   # r_walk: common/retreat.py's hold_for radius; one farther walks back to this


STUCK_TO_SWITCH = "retreat_stuck_to"   # decide/config.json: the stuck_to walk on for this character (default off)


def stuck_to_on(c, stuck_to):
    """The member a stuck leg turns the walk toward: `stuck_to` while this character's switch retreat_stuck_to is
    on (Supervisor msg_1d63b9bd5104: it changes the retreat, which the user said to leave as it is for now), else
    None (a stuck leg is skipped, as before)."""
    return stuck_to if stuck_to and c.setting(STUCK_TO_SWITCH, False) is True else None


ROOTED_SWITCH = "retreat_rooted"   # decide/config.json: the held-in-place rules on for this character (default off)


def rooted_on(c):
    """This character's switch retreat_rooted is on (Supervisor msg_1d63b9bd5104: the held-in-place rules change the
    retreat, which the user said to leave as it is for now: off until he answers). Off: no rooted group, none of its
    bookkeeping (memory move / move_stuck kept, no flags no_walk) and no rooted / rooted_end lines, as before."""
    return c.setting(ROOTED_SWITCH, False) is True


def retreat_group(*middle, before=(), stuck_to=None, rooted=()):
    """Every tree's R_retreat group: held in place (`holding`) with the switch retreat_rooted on (rooted_on): the
    rooted group first (stunned: nothing; the status not read this pass but the last one's hold not run out: nothing,
    "unread"; else the tree's own rows, `rooted`; else HOLD), else stop an attack order, `before` (the healer's and the
    mage's rooted_bar group: a ROOTED row's bar read out once the root is over; the mage's Frost Nova, the healer's
    撤退 b rows), the walk back (a stuck leg: toward member `stuck_to` when given and its switch is on, stuck_to_on;
    its own cast bar running: the walk goes all the same and drops it, bar_drop_mark), `middle` (the healer's instants
    between the legs), else HOLD. The end of a hold is logged by held_end (every tree's prepare)."""
    return Group("R_retreat",
                 Group("rooted",
                       Rule("stunned", lambda c: holding(c)[0] == "stun", lambda c: HOLD),
                       Rule("unread", lambda c: held(c) is None, lambda c: HOLD),
                       *rooted,
                       Rule("hold", lambda c: True, lambda c: HOLD),
                       when=lambda c: rooted_on(c) and holding(c) is not None, prepare=r_held),
                 Rule("stop_attack", lambda c: True, r_stop_attack),
                 *before,
                 Rule("walk", lambda c: True, lambda c: bar_drop_mark(c, r_walk(c, stuck_to_on(c, stuck_to)))),
                 *middle,
                 Rule("hold", lambda c: True, lambda c: HOLD),
                 when=retreat_on)


def bar_drop_mark(c, act, why=None):
    """The retreat's walk sends a move while its own cast bar's wait still runs (memory["busy_until"]: a bar that ran
    when the retreat began; the rows before the walk hold the bars a row of the retreat started: 撤退 b's, the ROOTED
    rows', see bar_busy). Supervisor msg_d1208f0117a9: "撤退例外——大撤退开始时马上走，丢掉正在读的条（撤退是保命，晚
    1.5-3 秒起步比丢一个读条代价大）；撤退 b 允许的站着读条照旧". The move cancels that bar on the server (a move_to
    breaks a cast bar, Southshore 2026-12-08); it is marked here (memory["bar_drop"]: the move's pos, the decision time,
    why), and learn_common ends the bar's wait once the server accepted this very move (drop_cast_bar). why, unless
    given: "retreat" (its walk's first move of the retreat), "root_end" (a hold of this retreat is over, held_end, and
    the bar began before that hold: the bar of the retreat's start that the ROOTED rows' casting row kept, its walk's
    first move after the root; msg_b6ee00c67622 / review-castbar-retreat-exception item 1: the console said "大撤退
    开始" there) with "held": that hold's kind ("root" / "stun": the console says 定身结束 / 昏迷结束). A bar that began
    in the hold (a ROOTED row's, its switch turned off once the hold was over) or after it is "retreat"
    (review-castbar-followups-20261209 item 1). -> act"""
    if isinstance(act, dict) and act.get("do") == "move" and c.now < c.memory.get("busy_until", 0.0):
        held_kind = None
        if why is None:
            why = "retreat"
            since, f, cb = retreat(c).get("since"), c.memory.get("held_freed"), c.memory.get("cast_bar")
            if since is not None and isinstance(f, dict) and f.get("since") == since and isinstance(cb, dict) \
                    and _num(cb.get("t")) and _num(f.get("t0")) and cb["t"] < f["t0"] and not bar_busy(c, "root"):
                why, held_kind = "root_end", f.get("kind")   # (a ROOTED row's bar of an earlier hold: "retreat")
        c.memory["bar_drop"] = {"t": c.now, "pos": [float(v) for v in act.get("pos") or ()], "why": why,
                                **({"held": held_kind} if held_kind else {})}
    return act


# ---------- whose cast bar runs in a retreat (2026-12-09) ----------
# In a retreat only a bar one of the retreat's own rows started holds the walk; a bar that ran when the retreat began
# the walk drops (bar_drop_mark). Supervisor msg_d1208f0117a9: "撤退例外——大撤退开始时马上走，丢掉正在读的条……撤退 b
# 允许的站着读条照旧"; msg_b6ee00c67622 (review-castbar-retreat-exception-20261209 item 1): "定身结束时，按定身表读的条
# 读完再走（和 C 的原则一致，只有'大撤退开始那一刻'丢读条）". Two kinds: "b" (the healer's MOBBED rows, 撤退 b:
# healer.b_mark / b_learn / b_busy) and "root" (the healer's and the mage's ROOTED rows, switch retreat_rooted:
# bar_marked, rooted_bar_group). Known in two steps: bar_mark (where the row decides: memory[kind + "_cast"]) and
# bar_learn (the tree's learn, right after learn_common: the server accepted that very cast and it has a bar, the
# cast's own record memory["cast_wait"] and the wait busy_until agree: memory[kind + "_bar"] = {"t", "spell",
# "since"}); bar_busy then asks whether the bar whose wait runs (memory["cast_bar"], follow_cast_bar's record of the
# running bar) is that one, in this retreat.
def bar_mark(c, act, kind):
    """A row of kind `kind` decided `act`: a cast (its fallbacks included) is marked for bar_learn with the decision
    time, the spell, the target and this retreat's since; a HOLD, a stop or None marks nothing (a mark of a cast not
    sent goes with the next action learnt; a second pass that is not sent leaves none). -> act"""
    if isinstance(act, dict) and act.get("do") == "cast":
        c.memory[kind + "_cast"] = {"t": c.now, "spell": act.get("spell"), "target": act.get("target"),
                                    "since": retreat(c).get("since")}
    return act


def bar_learn(c, last, do, ok, entry, t, kind):
    """The tree's learn, right after learn_common: the action learnt is the cast bar_mark marked (same spell and target,
    sent at or after the mark), the server accepted it (the spell it took may be a fallback: `entry`) and it has a
    cast bar: learn_common's record of it (memory["cast_wait"]: this time, this spell, its bar's end) matches the wait
    (memory["busy_until"]) -> memory[kind + "_bar"]. The mark goes with every action learnt (refused, an instant,
    another action: no record)."""
    mark = c.memory.pop(kind + "_cast", None)
    if not isinstance(mark, dict) or do != "cast" or not ok:
        return
    a = last.get("action") or {}
    if a.get("spell") != mark.get("spell") or a.get("target") != mark.get("target") or t < mark.get("t", t):
        return
    m, w = c.memory, c.memory.get("cast_wait") or {}
    end = w.get("busy")
    if w.get("t") == t and w.get("spell") == entry.get("name") and end is not None and end > t \
            and m.get("busy_until") == end:
        m[kind + "_bar"] = {"t": t, "spell": entry.get("name"), "since": mark.get("since")}


def bar_busy(c, kind):
    """Its cast bar runs (memory busy_until) and a row of kind `kind` started it in this retreat: memory[kind + "_bar"]
    (bar_learn) is the bar follow_cast_bar keeps the wait of (memory["cast_bar"]: same cast time and spell; it goes
    once the wait is over, cut, dropped or given back), and this retreat's since."""
    if not c.now < c.memory.get("busy_until", 0.0):
        return False
    bb, cb = c.memory.get(kind + "_bar"), c.memory.get("cast_bar")
    return isinstance(bb, dict) and isinstance(cb, dict) and cb.get("t") == bb.get("t") \
        and cb.get("spell") == bb.get("spell") and bb.get("since") == retreat(c).get("since")


def bar_marked(rule, kind):
    """`rule` (a row's then) with its casts marked as kind `kind`'s (bar_mark): the trees build their ROOTED rows with
    it (kind "root")."""
    def wrapped(c):
        return bar_mark(c, rule(c), kind)
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped


def rooted_bar_on(c):
    """A bar the ROOTED rows started still runs (bar_busy "root") while the switch retreat_rooted is on (off, also when
    switched off during that bar: as before msg_b6ee00c67622, the walk drops it)."""
    return rooted_on(c) and bar_busy(c, "root")


def rooted_bar_group(self_save):
    """R_retreat/rooted_bar, the first of the healer's and the mage's `before` rows (Supervisor msg_b6ee00c67622,
    review-castbar-retreat-exception-20261209 item 1: "定身结束时，按定身表读的条读完再走"): the root is over (the
    rooted group no longer decides) and a bar its ROOTED rows started still runs (rooted_bar_on): self_save
    (`self_save`, the tree's SELF_SAVE_IN_BAR: its self-save after the global cooldown cuts it, else None; C) ->
    casting (HOLD: nothing else, no walk, no Frost Nova, no instant), then the walk goes on. Not counted in 撤退 b's
    8 s (a hold in place is no stand: healer.stand_track)."""
    return Group("rooted_bar",
                 Rule("self_save", lambda c: True, self_save),
                 Rule("casting", lambda c: True, lambda c: HOLD),
                 when=rooted_bar_on)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def held(c):
    """Is this character held in place, by its own fresh status? ("stun", aura name): a debuff of STUN_AURAS (it can
    do nothing); ("root", aura name): one of ROOT_AURAS (it can still attack and cast, not walk); None. Only a debuff
    with time left (its remaining_sec counted down by the status' age, or none given) from a status at most
    HELD_FRESH_S old (the age in the record plus the round's own age, as breath.py counts it); a stun wins over a
    root. Once a pass (flags["held"]; flags["held_fresh"]: the status was fresh enough to judge; flags["held_until"]:
    when the chosen debuff runs out, None when no end is given)."""
    if "held" in c.flags:
        return c.flags["held"]
    c.flags.update(held=None, held_fresh=False, held_until=None)
    me = c.me
    age, auras = me.get("status_age_s"), me.get("auras")
    if not _num(age) or not isinstance(auras, list):
        return None
    src = (c.info.get("source") or {}).get("ts")
    age_s = float(age) + (max(0.0, c.now - float(src)) if _num(src) else 0.0)
    if age_s > HELD_FRESH_S:
        return None
    c.flags["held_fresh"] = True
    root = stun = None   # (name, until)
    for a in auras:
        if not isinstance(a, dict) or a.get("type") != "debuff":
            continue
        left = a.get("remaining_sec")
        if left is not None and (not _num(left) or float(left) - age_s <= 0):
            continue
        name = a.get("name")
        until = None if left is None else c.now + float(left) - age_s
        if name in STUN_AURAS:
            stun = stun or (name, until)
        elif name in ROOT_AURAS:
            root = root or (name, until)
    kind, pick = ("stun", stun) if stun else ("root", root) if root else (None, None)
    if pick:
        c.flags.update(held=(kind, pick[0]), held_until=pick[1])
    return c.flags["held"]


def hold_kept(c):
    """No fresh status this pass (held() could not judge: review-retreat-rooted item 4, a status not read for 3 s let
    the leg be judged stuck and skipped), but the hold the last fresh one showed has not run out (memory["rooted"]
    ["until"]: its read time + remaining_sec): that hold, (kind, aura); else None. A hold with no end given is not
    kept. memory["rooted"] is always this retreat's here: held_end (the tree's prepare, before) ends one of an earlier
    retreat."""
    held(c)
    st = c.memory.get("rooted")
    if c.flags.get("held_fresh") or not st:
        return None
    until = st.get("until")
    return tuple(st["last"]) if until is not None and c.now < until else None


def holding(c):
    """Held in place this pass: by the fresh status (held), else the last one's hold kept (hold_kept); None."""
    return held(c) or hold_kept(c)


def stunned_in_retreat(c):
    """Stunned in a retreat with the switch on: the paladin's self_save waits (a cast while stunned is refused, and
    the refusal would keep Divine Protection / Lay on Hands off 2 s after the stun; review item 5)."""
    return rooted_on(c) and retreat_on(c) and (holding(c) or (None,))[0] == "stun"


def r_held(c):
    """The rooted group's prepare, every pass while held in a retreat: the walk of the current leg is not judged
    (memory["move"] / ["move_stuck"] cleared: no stuck_skip, no stuck_to because of the hold; once it ends r_walk sends
    the same leg again), it does not walk (flags["walking"] False: cast bars are fine; flags["no_walk"]: the healer's
    rules walk to nobody) and an attack order of the hold is stopped once more afterwards (memory["retreat_stopped"]
    cleared: the server would walk it after the mob). memory["rooted"] = {"since", "kind", "aura", "t0" (of the first
    read), "last" [kind, aura] and "until" (of the latest fresh read)}; the line {"retreat": "rooted", "kind",
    "aura", "leg", "legs", "to" (the member a stuck walk heads for, or None), "hp", "hit_by"} once, when a hold
    begins (a second pass of the round finds it in memory: no second line; a hold of an earlier retreat was ended by
    held_end in the tree's prepare, before)."""
    m, (kind, aura) = c.memory, holding(c)
    since = retreat(c).get("since")
    st = m.get("rooted")
    if not st:
        st = m["rooted"] = {"since": since, "kind": kind, "aura": aura, "t0": c.now, "last": [kind, aura],
                            "until": None}
        w, legs = m.get("retreat_walk") or {}, len((retreat(c).get("routes") or {}).get(c.name) or [])
        mine = w.get("since") == since
        retreat_log(c, {"retreat": "rooted", "kind": kind, "aura": aura,
                        "leg": min(w["i"] + 1, legs) if mine else 1, "legs": legs,
                        "to": w.get("to") if mine else None,
                        "hp": c.my.get("hp_pct"), "hit_by": len(c.me.get("attackers") or [])})
    if held(c) is not None:
        st["last"], st["until"] = [kind, aura], c.flags.get("held_until")
    m.pop("move", None)
    m.pop("move_stuck", None)
    m.pop("retreat_stopped", None)
    c.flags["walking"] = False
    c.flags["no_walk"] = True


def held_end(c):
    """Every tree's prepare, every pass: the hold in memory["rooted"] is over -> {"retreat": "rooted_end", "aura",
    "after_s", "why"} once: "free" (a pass of the same retreat with no hold, neither a fresh one nor one kept from the
    last status), "retreat_over" (the retreat ended, or another began, while it was held; review item 3). The switch
    turned off meanwhile: dropped without a line. A free end also lets the next move log its leg again
    (retreat_walk["leg"] = None: a new leg line, its leg_t / leg_from from there, so a later stuck line does not count
    the hold as walking time; review item 8). The second pass of the round finds it gone: no second line. A free end
    also notes this hold in memory["held_freed"] = {"since" (this retreat), "t0" (its first read), "kind" (what held
    it last: "root" / "stun")}: bar_drop_mark calls a bar dropped after it "root_end" only when the bar began before
    that hold (review-castbar-followups-20261209 item 1)."""
    st = c.memory.get("rooted")
    if not st:
        return
    if not rooted_on(c):
        c.memory.pop("rooted")
        return
    same = retreat_on(c) and retreat(c).get("since") == st.get("since")
    if same and holding(c) is not None:
        return
    c.memory.pop("rooted")
    w = c.memory.get("retreat_walk") or {}
    if same and w.get("since") == st.get("since"):
        w["leg"] = None
    if same:
        c.memory["held_freed"] = {"since": st.get("since"), "t0": st.get("t0"),
                                  "kind": (st.get("last") or [st.get("kind")])[0]}
    retreat_log(c, {"retreat": "rooted_end", "aura": st.get("aura"), "after_s": round(c.now - st["t0"], 1),
                    "why": "free" if same else "retreat_over"})


def my_attackers(c, reach=None):
    """[(yd, mob)] of the mobs attacking this character, nearest first: the ids its status lists as attackers (at
    their positions in the looks) and the mobs whose target it is; sheeped / gouged ones (marks) left out; reach given:
    only those within that many yards."""
    ids = {str(a.get("id")) for a in c.me.get("attackers") or [] if a.get("id") is not None}
    me_id, here, sleep = str(c.my.get("id")), c.my["pos"], asleep(c)
    out = []
    for x in c.mobs:
        if not x.get("pos") or x["id"] in sleep:
            continue
        if x["id"] in ids or str((x.get("target") or {}).get("id")) == me_id:
            d = dist(here, x["pos"])
            if reach is None or d <= reach:
                out.append((d, x))
    out.sort(key=lambda t: (t[0], t[1]["id"]))
    return out


def r_hit_back(c):
    """Rooted in a retreat, the melee (tank, paladin, rogue; auto-attack only, no class abilities): the nearest mob
    attacking it within HIT_BACK_YD gets its attack order; the order already on a mob that still hits it in reach:
    HOLD (the swings go on, no switch between two of them). None in reach: None (the group's hold)."""
    near = my_attackers(c, HIT_BACK_YD)
    if not near:
        return None
    if any(x["id"] == c.memory.get("attacking") for _d, x in near):
        return HOLD
    d, x = near[0]
    return {"do": "attack", "target": x["id"], "why": f"rooted ({holding(c)[1]}): hit back {x.get('name')} {d:.1f} yd"}


HIT_BACK = Rule("hit_back", lambda c: True, r_hit_back)   # the melee trees' rooted row


# ---------- moving ----------
def stuck_on(c, to):
    """The walk to (about) `to` was found stuck less than STUCK_SKIP_S ago."""
    st = c.memory.get("move_stuck")
    return bool(st) and c.now - st["t"] < STUCK_SKIP_S and dist(st["to"], to) <= MOVE_SAME_YD


def go(c, to, why, resend_s=MOVE_RESEND_S):
    """A move to `to`, unless the character is already walking to (about) there and sent it less than resend_s ago:
    then None, and the round is free for an instant. A destination more than MOVE_SAME_YD from the last one (the
    teammate moved, another purpose) is sent at once. A destination whose walk was just found stuck: None too, with
    flags["stuck"] (it is not walking)."""
    to = [to[0], to[1], to[2] if len(to) > 2 and to[2] is not None else c.my["pos"][2]]
    if stuck_on(c, to):
        c.flags["stuck"] = True
        return None
    mv = c.memory.get("move")
    if mv and dist(mv["to"], to) <= MOVE_SAME_YD and c.now - mv["sent"] < resend_s - TICK_SLACK_S:
        c.flags["walking"] = True
        return None
    return {"do": "move", "pos": [round(v, 2) for v in to], "why": why}


def stop_here(c, why):
    """A move to where the character stands: ends a walk in one action, so the next round can cast a bar (issue 3)."""
    return {"do": "move", "pos": [round(v, 2) for v in c.my["pos"]], "why": why}


def walk_state(c):
    """A move sent lately and not arrived (memory["move"]) sets flags["walking"]. Judged by position too (issue 3):
    once two rounds were read after the walk began and the character advanced less than WALK_STILL_YD in each of the
    last WALK_STILL_ROUNDS rounds, it is not walking (blocked, no path, rooted): memory["move"] is cleared and
    memory["move_stuck"] keeps the destination for STUCK_SKIP_S (go() does not send the same walk again at once)."""
    m, pos = c.memory, c.my.get("pos")
    c.flags["walk_state_ran"] = True
    track = m.setdefault("walk_track", [])
    if pos and not (track and track[-1][0] >= c.now):   # one reading a round (the second pass has the same time)
        track.append((c.now, list(pos)))
    del track[:-(WALK_STILL_ROUNDS + 1)]
    mv = m.get("move")
    if mv and (dist(pos, mv["to"]) <= ARRIVE_YD or c.now - mv["started"] > WALK_MAX_S):
        # why it ended, for the positioning log (spotlog.track: arrived / timeout rather than a false "end")
        m["move_done"] = {"to": mv["to"], "t": c.now,
                          "why": "arrived" if dist(pos, mv["to"]) <= ARRIVE_YD else "timeout"}
        m["move"] = mv = None
    if mv and len(track) == WALK_STILL_ROUNDS + 1 and track[1][0] > mv["started"]:
        steps = [dist(a[1], b[1]) for a, b in zip(track, track[1:])]
        if all(s < WALK_STILL_YD for s in steps):
            m["move_stuck"] = {"to": mv["to"], "t": c.now}
            m["move"] = mv = None
    c.flags["walking"] = mv is not None


def spot_ok(c, pt, frm=None, spots=None, fight_yd=SPOT_FIGHT_YD, idle_yd=SPOT_IDLE_YD, path_yd=SPOT_PATH_YD,
            skip=()):
    """None when a walk from `frm` (default: where it stands) to `pt` is allowed, else why not: "fight_mob" (closer
    than fight_yd to a mob fighting the party), "idle_mob" (closer than idle_yd to a hostile mob that has not started,
    or a controlled one), "idle_path" (the straight walk passes one closer than path_yd). skip: mob ids not counted
    (the walker's own target)."""
    fight, idle = spots if spots is not None else mob_spots(c)
    frm = frm or c.my["pos"]
    if fight_yd and any(dist(pt, p) < fight_yd for k, p in fight if k not in skip):
        return "fight_mob"
    if any(dist(pt, p) < idle_yd for k, p in idle if k not in skip):
        return "idle_mob"
    if frm and any(seg_dist(p, frm, pt) < path_yd for k, p in idle if k not in skip):
        return "idle_path"
    return None


def clear_spot(c, center, yd, frm=None, near=None, near_yd=None, skip=(), min_walk=0.0, **limits):
    """Where to stand `yd` from `center` (v1 healguard.clear_spot, issue 5): on the circle around it, +-SPOT_SPREAD_DEG
    around the side `frm` (default: where it stands) is on, every spot spot_ok(**limits), within near_yd of `near`
    when given (the healer's anchor) and at least min_walk from `frm`; the shortest walk wins. None when no spot
    qualifies: then nobody walks there (never a straight-line fallback). flags["spot_why"] counts why spots were
    dropped."""
    frm = frm or c.my["pos"]
    spots = mob_spots(c)
    base = math.atan2(frm[1] - center[1], frm[0] - center[0])
    z = center[2] if len(center) > 2 and center[2] is not None else frm[2]
    best, best_d, why = None, None, {}
    for i in range(SPOT_ANGLES):
        off = math.radians(-SPOT_SPREAD_DEG + i * 2 * SPOT_SPREAD_DEG / (SPOT_ANGLES - 1))
        pt = [center[0] + math.cos(base + off) * yd, center[1] + math.sin(base + off) * yd, z]
        d = dist(frm, pt)
        if near is not None and dist(pt, near) > near_yd:
            bad = "anchor"
        elif d < min_walk:
            bad = "here"
        else:
            bad = spot_ok(c, pt, frm, spots, skip=skip, **limits)
        if bad:
            why[bad] = why.get(bad, 0) + 1
            continue
        if best_d is None or d < best_d:
            best, best_d = pt, d
    c.flags["spot_why"] = why
    return best


# ---------- the fight clock ----------
def fight_clock(c):
    """In a fight: this character in combat, a mob on a member, or a living member within FIGHT_RANGE_YD in combat;
    over after FIGHT_CALM_S of none. Sets flags["fight"]. -> (fight, started, ended)."""
    m, now, me = c.memory, c.now, c.my
    near = [i for n, i in c.members.items() if i["state"] == "alive" and i["pos"] and same_map(i["map"], me["map"])
            and dist(me["pos"], i["pos"]) <= FIGHT_RANGE_YD]
    # members here only (context.AREA_YD): one 11 000 yd away being hit is no fight for this guard (live 14:30)
    attacked = any(i.get("attacked") for i in c.members.values() if isinstance(i, dict) and i.get("state") == "alive")
    on = bool(me["combat"]) or attacked or bool(fighting_ids(c)) or any(i["combat"] for i in near)
    if on:
        m["fight_t"] = now
    fight = m.get("fight_t") is not None and now - m["fight_t"] < FIGHT_CALM_S
    started, ended = fight and not m.get("in_fight"), (not fight) and bool(m.get("in_fight"))
    m["in_fight"] = fight
    if ended:
        # the fight is over: its attack order is no longer this guard's business (review-travel-hold-20261206 item 2:
        # the stale id made the next travel hold send stop_attack and cancel an agent's fresh attack)
        m.pop("attacking", None)
    c.flags["fight"] = fight
    return fight, started, ended


# ---------- what the previous action did ----------
def learn_common(c, last, cast_time=lambda entry: 0.0):
    """Moves, follow, cast bars (memory["busy_until"]), the global cooldown (memory["gcd_until"], any accepted cast),
    sight failures (memory["los"][target]) and mobs the server called dead (memory["dead"]) from the previous action
    and the server's answer; a dry run counts as accepted, so a dry run decides like a live one. An accepted cast with
    a bar also records it for follow_cast_bar (memory["cast_bar"]); an accepted cast while its own bar's wait still
    ran ends that wait (the server cancelled the bar: cut_cast_bar); so does the retreat walk's move bar_drop_mark
    marked, once accepted (the move cancelled the bar: drop_cast_bar). The mark goes with every action learnt.
    -> (do, ok, spell entry or {}, target id, t, result) for the tree's own bookkeeping."""
    m, a, r, t = c.memory, last.get("action") or {}, dict(last.get("result") or {}), last.get("t") or c.now
    drop = m.pop("bar_drop", None)   # bar_drop_mark's, for this action only
    if r.get("ok") is None and r.get("dry_run"):
        r["ok"] = True
        if a.get("do") == "cast" and "spell_id" not in r:
            r["spell_id"] = (r.get("args") or {}).get("spell")
    do, entry, tid = a.get("do"), {}, None
    if do == "cast":
        if r.get("ok"):
            entry = c.spell(r.get("spell_id")) or {}
            tid = (r.get("args") or {}).get("target") or c.my["id"]
            bar = cast_time(entry)
            # its own bar's wait still ran: the server took this cast after the global cooldown, so it cancelled that
            # bar (Southshore 2026-12-08, "cast failed: Heal (interrupted)"; A, msg_93b5c09eaa35): that wait ends here
            before = m.get("busy_until")
            cut = before is not None and before > t
            if cut:
                cut_cast_bar(c, before, t, entry.get("name"))
            # what this cast's waits replace, so a failure the server reports later (events, undo_failed_cast) can
            # give them back; "prev": the previous accepted cast of this spell on this target (the repeat rule).
            # An instant that cut a bar: its "busy" is the cut (t), so a failure of it gives the bar's wait back
            key = _cast_key(entry.get("name"), tid)
            last_ok = m.setdefault("cast_last", {})
            m["cast_wait"] = {"t": t, "spell": entry.get("name"), "target": tid, "gcd_before": m.get("gcd_until", 0.0),
                              "busy_before": before, "busy": t + bar if bar else (t if cut else None),
                              "prev": last_ok.get(key)}
            last_ok[key] = t
            for k in [k for k, v in last_ok.items() if v < t - REPEAT_FAIL_S]:   # too old to make a repeat
                del last_ok[k]
            m["gcd_until"] = max(m.get("gcd_until", 0.0), t + gcd_s(c))  # instants too (issue 4)
            if bar:
                m["busy_until"] = t + bar
                # the server's bar, as the teammates see it, may move this wait (follow_cast_bar)
                m["cast_bar"] = {"t": t, "spell": entry.get("name"), "id": entry.get("id"), "own": t + bar,
                                 "max": t + bar + BAR_PUSH_MAX_S, "until": t + bar}
            elif cut:
                m["busy_until"] = t
        for tr in r.get("tried") or []:
            # a spell the executor skipped because one before it on the same target was refused for sight (A2,
            # Supervisor msg_01d4ec619ba4) counts as refused for sight too, as when every spell of the chain was
            # sent and refused: the sight counts (los_fails) stay what they were before the skip
            sight = (tr.get("why") == "target" and tr.get("detail") == "sight") \
                or (tr.get("skip") == "same_target" and tr.get("after") == "sight")
            if sight and tr.get("target"):
                m.setdefault("los", {}).setdefault(str(tr["target"]), []).append(t)
            if tr.get("ok") is False and _says_dead(tr.get("error")) and tr.get("target"):
                m.setdefault("dead", {})[str(tr["target"])] = t
            if tr.get("why") == "gcd":   # the server says how long (not "gcd_stuck": that reading is not trusted)
                left = _REPORTED_GCD.search(str(tr.get("error") or ""))
                if left:  # the cast rules wait the whole round until then (Supervisor msg_4588656a789f)
                    hold = t + min(int(left.group(1)) / 1000.0, REPORTED_GCD_MAX_S)
                    m["gcd_until"] = max(m.get("gcd_until", 0.0), hold)
                    m["gcd_kept"] = max(m.get("gcd_kept", 0.0), hold)   # no failed cast takes this one back
            if tr.get("why") == "busy" and isinstance(tr.get("left_ms"), (int, float)) \
                    and not isinstance(tr.get("left_ms"), bool):
                # casting something for left_ms more (Supervisor msg_01d4ec619ba4 A1): the cast rules wait the whole
                # round like the reported global cooldown, the same hold (never ready(): rules would take their
                # "nothing ready" branches); no left_ms: no hold
                hold = t + min(max(float(tr["left_ms"]), 0.0) / 1000.0, REPORTED_GCD_MAX_S)
                m["gcd_until"] = max(m.get("gcd_until", 0.0), hold)
                m["gcd_kept"] = max(m.get("gcd_kept", 0.0), hold)
        if not r.get("ok") and r.get("why") == "transport":
            m["gcd_until"] = max(m.get("gcd_until", 0.0), t + gcd_s(c))  # the server may have taken it
            m["gcd_kept"] = max(m.get("gcd_kept", 0.0), t + gcd_s(c))
    elif do == "move":
        if r.get("ok"):
            to = a["pos"]
            old = m.get("move")
            started = old["started"] if old and dist(old["to"], to) <= MOVE_SAME_YD else t
            m["move"] = {"to": to, "sent": t, "started": started}
            m["follow"] = None  # any move_to breaks a server follow
            before = m.get("busy_until")
            if isinstance(drop, dict) and drop.get("pos") == [float(v) for v in to or ()] and t >= drop.get("t", t) \
                    and before is not None and before > t:
                drop_cast_bar(c, before, t, drop.get("why"), drop.get("held"))   # the retreat's walk cut its bar
        else:
            m["move"] = None
    elif do == "follow":
        if r.get("ok"):
            old = m.get("follow")
            m["follow"] = {"id": a.get("target"), "sent": t}
            # once refused in this out-of-combat stretch a re-send to the same one proves nothing: B's window starts at
            # the first send of this follow, kept as "window" (follow_stalled; review-small2-postapproval3-20261210 F3)
            if old and old.get("id") == a.get("target") and m.get("follow_refused_once"):
                m["follow"]["window"] = old.get("window", old["sent"])
        else:
            m["follow"], m["follow_refused"] = None, t
    elif do == "stop_follow":
        if r.get("ok"):
            m["follow"], m["stop_follow_fails"] = None, 0
        else:
            # refused (not following any more, target gone...): the follow is over as far as anyone can tell; without
            # this every later round would send stop_follow again and unfollow_first would hold back every cast bar
            n = m.get("stop_follow_fails", 0) + 1
            if n >= STOP_FOLLOW_GIVE_UP or "not follow" in str(r.get("error") or "").lower():
                m["follow"], n = None, 0
            m["stop_follow_fails"] = n
    elif do == "attack" and r.get("ok"):
        m["attacking"], m["attack_t"] = str(a.get("target")), t   # auto-attack on (the server chases the mob)
    elif do == "attack" and _says_dead(r.get("error")):
        m.setdefault("dead", {})[str(a.get("target"))] = t      # "ERR target is already dead": never again
    elif do == "stop_attack" and r.get("ok"):
        m["attacking"] = None
    return do, bool(r.get("ok")), entry, tid, t, r


def undo_failed_cast(c):
    """prepare, every tree, right after its learn: this round's events read found that an accepted cast failed after
    all (ctx.cast_failed, decide/castwatch.py; Supervisor msg_93b5c09eaa35): its waits end, the next rule may cast at
    once. The global cooldown goes back to what it was before this cast (a hold a refusal reported, or one after a
    transport error, stays: memory["gcd_kept"]), its cast bar (busy_until) back to the one before. Only the cast
    learn_common recorded at that time (memory["cast_wait"]); nothing else is touched: whatever a tree keeps for "he has
    it" (Renew / shield timers, buff landing checks) stays as the acceptance set it, so a buff that bounced (a more
    powerful one is on him) is not cast again at once; what a tree must take back for a failed cast of its own (the
    sheep / stun marks, Forbearance, the healer's Renew / shield timers) it reads from failed_cast in its prepare right
    after this. An interrupted cast bar (kind "interrupted", review-events-d item 4): the bar began, the global cooldown
    ran from its start: only the cast bar goes. -> names of the waits that were still running ("gcd", "cast_bar"), also
    in flags["cast_undone"]; the cast itself in flags["cast_undo"] ({"spell", "target", "t", "kind", "repeat"}).
    "repeat" (Supervisor msg_b58c6bbc6e8c item 2, review-events-d-followup F2): not a bounce, and the previous accepted
    cast of this spell on this target (learn_common's cast_wait "prev": nothing of it was accepted between) failed too,
    not a bounce either, at most REPEAT_FAIL_S before this one. An accepted cast whose failure was never read counts
    as landed and ends the row; a refusal in between does not (nothing was accepted)."""
    f, m = getattr(c, "cast_failed", None), c.memory
    w = m.get("cast_wait")
    if not f or not isinstance(w, dict) or w.get("t") != f.get("t"):
        return []
    m.pop("cast_wait")
    out = []
    gcd0 = max(float(w.get("gcd_before") or 0.0), float(m.get("gcd_kept") or 0.0))
    if f.get("kind") != "interrupted" and m.get("gcd_until", 0.0) > gcd0:
        if c.now < m["gcd_until"]:
            out.append("gcd")
        m["gcd_until"] = gcd0
    if w.get("busy") is not None and m.get("busy_until") == w["busy"]:
        if c.now < w["busy"]:
            out.append("cast_bar")
        if w.get("busy_before") is None:
            m.pop("busy_until", None)
        else:
            m["busy_until"] = w["busy_before"]
    c.flags["cast_undone"] = out
    spell = w.get("spell") or f.get("spell")
    repeat = False
    if f.get("kind") != "bounced":
        key, fails = _cast_key(spell, w.get("target")), m.setdefault("cast_fails", {})
        before = fails.get(key)   # the cast time of this spell's last failure on him (not a bounce)
        repeat = before is not None and before == w.get("prev") and w["t"] - before <= REPEAT_FAIL_S
        fails[key] = w["t"]
        for k in [k for k, v in fails.items() if v < w["t"] - REPEAT_FAIL_S]:
            del fails[k]
    c.flags["cast_undo"] = {"spell": spell, "target": w.get("target"), "t": w["t"], "kind": f.get("kind"),
                            "repeat": repeat}
    return out


def failed_cast(c, *names):
    """In a tree's prepare after undo_failed_cast: its accepted cast of one of `names` failed after all (events), for
    a reason other than a bounce (a more powerful one is on the target: it counts as on) -> {"spell", "target", "t"
    (the cast's time), "kind", "repeat"}, else None. The tree then takes back what the acceptance set for it
    (Supervisor msg_5cce61623b71 / msg_47c5b9dc2542 / msg_777e679c135d) and names it with undo_note; on a "repeat" a
    timer of its own instead waits REPEAT_WAIT_S (repeat_wait)."""
    u = c.flags.get("cast_undo")
    if not u or u.get("kind") == "bounced" or u.get("spell") not in names:
        return None
    return u


def undo_note(c, what):
    """One more thing a failed cast took back (failed_cast), for the runner's cast_failed line ("cancelled")."""
    c.flags.setdefault("cast_undone", []).append(what)


def repeat_wait(c, timers, tid, every_s, what):
    """The second failure in a row (failed_cast "repeat", Supervisor msg_b58c6bbc6e8c item 2): a tree's own "cast it on
    him again after every_s" timer (timers[tid], the cast's time; the acceptance of this cast set it) is not taken back
    but ends REPEAT_WAIT_S from now, so the rule after it gets the next rounds (the healer's Heal instead of the shield
    every round). Named for the runner's cast_failed line ("waited", with "wait_s")."""
    timers[tid] = c.now - every_s + REPEAT_WAIT_S
    c.flags.setdefault("cast_waited", []).append(what)


# ---------- its own cast bar as the server shows it (A, 2026-12-09) ----------
# Supervisor for the user (msg_93b5c09eaa35): "A：collector 记队友 look 里看到的读条，守护按服务器读条等". The guard times
# its own bar from the spell's cast time after "OK queued" (learn_common: memory["busy_until"]; the trees' casting /
# C0_casting rules hold meanwhile). Measured 2026-12-08 in Southshore: hits push a bar back, so a pushed-back bar was
# believed over too early; and a cast sent after the global cooldown while its own bar runs CANCELS that bar ("cast
# failed: Heal (interrupted)", no Heal mana spent) and goes off at once. Since 2026-12-09 01:00 UTC the collector
# gives every member its own bar as the teammates' looks show it (collector/README.md "队员自己的读条": c.me["cast"]
# {spell_id, name, left_ms, total_ms, viewer, read_ts, ...}, c.me["cast_seen"], c.me["cast_idle_ts"]). follow_cast_bar
# (the healer's, mage's and paladin's prepare, right after undo_failed_cast; the tank and the rogue have no cast bars)
# makes the wait follow it, once a round:
#   pushed  a teammate sees the same spell still running and ending (read_ts + left_ms / 1000) more than
#           bar_slack after the wait: the wait goes to that end, never past the cast time + BAR_PUSH_MAX_S. The
#           slack is that reading's look latency (bar_lag: read_ts minus the collector round's start, when it sent
#           the looks) + BAR_LAG_PAD_S, at least BAR_PUSH_MIN_S (Supervisor msg_4671cefcdf99: 2026-12-09 03:47-09:01
#           Owenfrost logged 238 pushbacks, 211 of them 0.2-0.4 s, the size of the look latency, median 0.26 s:
#           left_ms counts from when the server built the reply, read_ts is when it arrived, so every reading ends
#           late by about its own latency)
#   ended   two rounds in a row, each with a later reading, show it not running that bar: no bar seen and a look
#           showing it idle (cast_idle_ts) more than BAR_START_GRACE_S after the cast, or another spell's bar, or this
#           one read finished (left_ms 0): the wait ends now. One round is not enough: viewers disagree (old teamfight
#           looks: 12 of 25 disagreeing pairs had the bar go on, 8 of them at its start); a round that sees the bar
#           running, or sees nothing, starts the count again
#   unseen  nobody sees it (cast_seen False): the guard's own timing, as before (one line a bar); a pushback seen
#           earlier stays (the bar only ends later than seen)
#   cut     learn_common: a cast of its own the server accepted while the wait ran (after the global cooldown: inside
#           it the server refuses and nothing is cut): the server cancelled that bar, its wait ends there
#   dropped learn_common: the retreat's walk (bar_drop_mark) sent a move the server accepted while the wait ran: the
#           move cancelled the bar, its wait ends there (Supervisor msg_d1208f0117a9, 2026-12-09)
#   adopted the healer's MOBBED row adopt_bar: a bar that ran when the retreat began, on a mobbed teammate, is kept as
#           撤退 b's (Supervisor msg_b6ee00c67622, healer.b_adopt): the wait is not changed
# A record without cast_seen (an older collector) changes nothing. Lines {"cast_bar": "pushed" / "ended" / "unseen" /
# "cut" / "dropped" / "adopted", ...} go to flags["cast_bar_log"] (the runner writes them after the round's action;
# console 「读条」).
BAR_PUSH_MAX_S = 2.0      # a seen bar holds the wait at most the cast time + this after the cast (the Supervisor's cap:
                          # two more rounds; a reading gone wrong cannot hold the guard longer)
BAR_PUSH_MIN_S = 0.2      # a seen end less than this after the wait is the reading's own lag (the reply's way back,
                          # the cast's way out): no change, also when the reading's latency is shorter or not known
BAR_LAG_PAD_S = 0.1       # a seen end up to the reading's look latency + this after the wait is that latency, not a
                          # pushback (Supervisor msg_4671cefcdf99)
BAR_START_GRACE_S = 0.5   # an idle look read this soon after the cast may predate its bar: it says nothing of its end


def cast_bar_log(c, line):
    c.flags.setdefault("cast_bar_log", []).append(line)


def bar_lag(c, at):
    """The look latency of a reading of its bar that arrived at `at` (c.me["cast"]["read_ts"]): `at` minus the start
    of the collector round this guard file was made from (source.ts: the collector sends every member's look at the
    round's start and keeps only replies of that round, collector/runner.py read_one), never below 0; None when the
    guard file does not say (no source.ts)."""
    ts = (c.info.get("source") or {}).get("ts")
    if not _num(ts) or not _num(at):
        return None
    return max(0.0, float(at) - float(ts))


def bar_slack(lag):
    """How much later than the wait a seen end must be to count as a pushback: the reading's latency + BAR_LAG_PAD_S,
    at least BAR_PUSH_MIN_S (a latency not known: BAR_PUSH_MIN_S, as before msg_4671cefcdf99)."""
    return BAR_PUSH_MIN_S if lag is None else max(BAR_PUSH_MIN_S, lag + BAR_LAG_PAD_S)


def _same_bar(cast, b):
    """The bar a teammate's look shows is the spell it cast (by spell id or by name; only one bar runs at a time)."""
    sid, bid = cast.get("spell_id"), b.get("id")
    if _num(sid) and _num(bid) and int(sid) == int(bid):
        return True
    name = str(cast.get("name") or "").strip().lower()
    return bool(name) and name == str(b.get("spell") or "").strip().lower()


def bar_reading(c, b):
    """This round's word on bar b (memory["cast_bar"]) from c.me: ("running", read time, its end, the cast seen),
    ("over", read time, None, the cast seen or None) with how ("idle" / "other" / "done"), ("unseen", ...) or
    ("none", ...): nothing to judge (no field, or only looks from before the cast / too soon after it). -> (kind, at,
    end, cast, how)"""
    me = c.me
    seen = me.get("cast_seen")
    if seen is None:
        return "none", None, None, None, None    # the record does not say (an older collector)
    if seen is False:
        return "unseen", None, None, None, None
    cast = me.get("cast") if isinstance(me.get("cast"), dict) else None
    rt = cast.get("read_ts") if cast else None
    if cast is not None and _num(rt) and rt > b["t"]:
        left = cast.get("left_ms")
        if _same_bar(cast, b) and _num(left) and left > 0:
            return "running", float(rt), float(rt) + float(left) / 1000.0, cast, None
        if rt > b["t"] + BAR_START_GRACE_S:
            return "over", float(rt), None, cast, "done" if _same_bar(cast, b) else "other"
        return "none", None, None, None, None
    idle = me.get("cast_idle_ts")
    if _num(idle) and idle > b["t"] + BAR_START_GRACE_S:
        return "over", float(idle), None, None, "idle"
    return "none", None, None, None, None


def _set_bar_wait(c, b, until):
    """The bar's wait (memory["busy_until"]) moves to `until`; the cast's own record of it too (memory["cast_wait"]
    "busy"), so a failure the events report later still gives it back (undo_failed_cast)."""
    m = c.memory
    b["until"] = m["busy_until"] = until
    w = m.get("cast_wait")
    if isinstance(w, dict) and w.get("t") == b["t"] and w.get("busy") is not None:
        w["busy"] = until


def follow_cast_bar(c):
    """prepare, every tree with cast bars, right after undo_failed_cast (and the tree's own take-backs): its bar's wait
    follows the server's bar as the teammates' looks show it (the section above). Once a round: the second pass of the
    round (the same time) changes nothing. The record goes when the wait is over, was taken back (events) or another
    cast replaced it. -> the reading's kind, or None."""
    m, b = c.memory, c.memory.get("cast_bar")
    if not isinstance(b, dict):
        return None
    if m.get("busy_until") != b.get("until"):
        m.pop("cast_bar", None)   # undo_failed_cast gave the wait back, or a newer cast's wait replaced it
        return None
    if c.now <= b.get("checked", -math.inf):
        return None
    b["checked"] = c.now
    kind, at, end, cast, how = bar_reading(c, b)
    base = {"spell": b.get("spell"), "after_s": round(c.now - b["t"], 2)}
    if kind == "running":
        b["over"] = None
        lag = bar_lag(c, at)
        if end > b["until"] + bar_slack(lag) and b["until"] < b["max"]:
            new = min(end, b["max"])
            cast_bar_log(c, {"cast_bar": "pushed", **base, "left_ms": cast.get("left_ms"),
                             "total_ms": cast.get("total_ms"), "viewer": cast.get("viewer"),
                             "read_age_s": round(c.now - at, 2), "by_s": round(new - b["until"], 2),
                             "wait_s": round(new - c.now, 2), "capped": end > b["max"],
                             **({"lag_s": round(lag, 2)} if lag is not None else {})})
            _set_bar_wait(c, b, new)
    elif kind == "over":
        prev = b.get("over")
        if prev is not None and at > prev["at"] and c.now < b["until"]:
            cast_bar_log(c, {"cast_bar": "ended", **base, "early_s": round(b["until"] - c.now, 2),
                             "how": [prev["how"], how], "reads_s": [round(prev["at"] - b["t"], 2), round(at - b["t"], 2)],
                             **({"other": cast.get("name")} if how == "other" and cast else {})})
            _set_bar_wait(c, b, c.now)
        elif prev is None or at > prev["at"]:
            b["over"] = {"at": at, "how": how}
    else:
        b["over"] = None
        if kind == "unseen" and not b.get("unseen") and c.now < b["until"]:
            b["unseen"] = True
            cast_bar_log(c, {"cast_bar": "unseen", **base, "left_s": round(b["until"] - c.now, 2)})
    if c.now >= m.get("busy_until", 0.0):
        m.pop("cast_bar", None)
    return kind


def cut_cast_bar(c, before, t, by):
    """learn_common: a cast of its own the server accepted at t while its bar's wait ran until `before`: the server
    cancelled that bar (Southshore 2026-12-08); the bar's record goes, one {"cast_bar": "cut"} line."""
    b = c.memory.pop("cast_bar", None) or {}
    cast_bar_log(c, {"cast_bar": "cut", "spell": b.get("spell"), "by": by, "left_s": round(before - t, 2),
                     **({"after_s": round(t - b["t"], 2)} if "t" in b else {})})


def drop_cast_bar(c, before, t, why, held_kind=None):
    """learn_common: the move bar_drop_mark marked (the retreat's walk), accepted at t while its bar's wait ran until
    `before`: the move cancelled that bar (Supervisor msg_d1208f0117a9: at a retreat's start it walks at once and
    drops the bar). As cut_cast_bar: the wait ends here (memory["busy_until"] = t: no casting row holds for it) and the
    bar's record goes (follow_cast_bar follows it no more: no "ended" / "pushed" for a bar that is gone). The cast's
    own record (memory["cast_wait"]) keeps the bar's old end, so the failure the events report for that cast later
    ("cast failed: Heal (interrupted)", decide/castwatch.py) gives no wait back (undo_failed_cast restores a bar's wait
    only while it is still that cast's). One {"cast_bar": "dropped", "why", "spell", "left_s", "after_s"} line, with
    "held" (the hold's kind, "root" / "stun") for a "root_end"."""
    b = c.memory.pop("cast_bar", None) or {}
    c.memory["busy_until"] = t
    cast_bar_log(c, {"cast_bar": "dropped", "why": why, "spell": b.get("spell"), "left_s": round(before - t, 2),
                     **({"after_s": round(t - b["t"], 2)} if "t" in b else {}),
                     **({"held": held_kind} if held_kind else {})})


def _cast_key(spell, target):
    """One key per spell and target (the repeat rule's records, memory["cast_last"] / ["cast_fails"])."""
    return f"{spell}|{target}"


def _says_dead(err):
    txt = str(err or "").lower()
    return "target" in txt and "dead" in txt


def asleep(c):
    """Mob ids that damage would wake: anyone's sheep or gouge marks."""
    return c.marked("sheep", "gouge")


def target_of(c, name):
    """A member's own current target id (from the others' looks), or None."""
    return ((c.collected.get(name) or {}).get("target") or {}).get("id")


def mob(c, mid):
    return next((x for x in c.mobs if x["id"] == mid), None) if mid else None


def threat_wait(c, mob_id, hold_s, on_tank=True, forget_s=30.0):
    """Seconds still to wait before hitting the tank's target (> 0: wait). The wait ends once the mob is on the tank
    and hold_s have passed since it first was the tank's target; after that it is over for good, once per mob: a mob
    that later turns to someone else (a boss on the mage) is hit on (live 15:26-15:27, Rhahk'Zor: the paladin and
    the rogue stopped twice, 6 rounds; user rule "等坦克拉住仇恨 2-2.5 秒，每只怪只等一次").
    memory["threat_held"] = {mob: (first seen as the tank's target, last seen[, cleared])}."""
    held = c.memory.setdefault("threat_held", {})
    for k in [k for k, v in held.items() if c.now - v[1] > forget_s]:
        del held[k]
    ent = held.get(mob_id)
    first = ent[0] if ent else c.now
    done = bool(ent[2]) if ent and len(ent) > 2 else False
    if not done and on_tank and c.now - first >= hold_s:
        done = True
    held[mob_id] = (first, c.now, done)
    if done:
        return 0.0
    left = hold_s - (c.now - first)
    return left if on_tank else max(left, 0.1)  # not on the tank yet: wait, however long it was its target


def own_pick(c, skip=()):
    """A guard's own target: its last pick while that mob fights the party, else the mob on Owenheal, else the
    nearest mob fighting the party; never one in skip."""
    fight = [x for x in c.mobs if x.get("attacking") and x["id"] not in skip and x.get("pos")]
    cur = next((x for x in fight if x["id"] == c.memory.get("own_target")), None)
    if cur or not fight:
        return cur
    healer = (c.members.get("Owenheal") or {}).get("id")
    x = min(fight, key=lambda m: ((m.get("target") or {}).get("id") != healer, dist(m["pos"], c.my["pos"]), m["id"]))
    c.memory["own_target"] = x["id"]
    return x


def los_fails(c, tid, window_s=8.0):
    return len([t for t in c.memory.get("los", {}).get(tid, []) if c.now - t <= window_s])


# ---------- who is in danger (moved from healer.py on 2026-12-08, unchanged: the healer's C2 line, which the
# paladin's emergency heal uses too) ----------
DANGER_HP, DANGER_AHEAD_S = 20, 3


def people(c):
    """Every living member on this character's map with a position: name, id, role (main / self / mate), hp, loss,
    predicted hp, distance, max hp."""
    me = c.my
    out = []
    for name, i in c.members.items():
        if i["state"] != "alive" or not i["pos"] or not same_map(i["map"], me["map"]):
            continue
        role = "self" if name == c.name else ("main" if c.main and name == c.main["name"] else "mate")
        loss = i.get("hp_loss_per_s") or 0.0
        hp = i["hp_pct"] if i["hp_pct"] is not None else 100
        mx = ((c.collected.get(name) or {}).get("hp") or {}).get("max")
        out.append({"name": name, "id": i["id"], "role": role, "hp": hp, "loss": loss,
                    "ahead": hp - loss * DANGER_AHEAD_S, "pos": i["pos"], "dist": dist(me["pos"], i["pos"]),
                    "max_hp": mx})
    return out


def dangers(c):
    """The people below DANGER_HP now or in DANGER_AHEAD_S at their hp loss, main -> self -> mates, then the lowest in
    3 s, then the name; once a pass (flags["dangers"])."""
    if "dangers" not in c.flags:
        d = [p for p in people(c) if p["hp"] < DANGER_HP or p["ahead"] < DANGER_HP]
        order = {"main": 0, "self": 1, "mate": 2}
        c.flags["dangers"] = sorted(d, key=lambda p: (order[p["role"]], p["ahead"], p["name"]))
    return c.flags["dangers"]


# ---------- rules ----------
FOLLOW_BACK_ROUNDS, FOLLOW_BACK_S = 2, 1.5   # after a "no main" stop_follow: no new follow until the main has been
                                             # here this many rounds in a row, this long (Supervisor msg_1a21e54db47f B)


def main_track(c):
    """prepare, the trees with b_follow (the healer's and the mage's), once a round (the second pass changes nothing):
    the main's unbroken run of rounds here, memory["main_run"] = {"id", "since" (the run's first round), "n" (its
    rounds), "t" (its last round)}; a round without a main (none, itself, another main without a position) ends it,
    another main starts a new one.
    A round where the run's main is there but its position was not read (its look failed: common/lead.py keeps it
    the main, the indicators give pos None) is not a round of the run and does not end it (review-small1-20261210
    item 1: live 2026-12-09 33 of Owenheal's 35 "no main" were such rounds, "Too many open files"). b_follow reads
    it after a "no main" stop_follow (main_steady). -> the run or None."""
    m, main = c.memory, c.main
    run = m.get("main_run")
    if run and c.now <= run["t"]:
        return run
    if run and main and not main.get("pos") and run["id"] == main["id"]:
        return run   # the main is there, only its look failed: no round of the run, not its end either
    if not main or not main.get("pos") or main["name"] == c.name:
        m.pop("main_run", None)
        return None
    if not run or run["id"] != main["id"]:
        run = m["main_run"] = {"id": main["id"], "since": c.now, "n": 0, "t": c.now}
    run["n"] += 1
    run["t"] = c.now
    return run


def main_steady(c):
    """The main of this round has been here FOLLOW_BACK_ROUNDS rounds in a row and FOLLOW_BACK_S since the first of
    them (memory["main_run"], main_track). Supervisor msg_1a21e54db47f B: 2026-12-09 16:28-16:32 UTC Owenfrost's own
    reported position flipped between map 90 (Gnomeregan) and map 0 (its exit, where the four others stood): every
    one-round flip to map 0 sent "follow Owentank 0 yd", the next round "stop_follow no main"."""
    run, main = c.memory.get("main_run"), c.main
    return bool(run and main and run["id"] == main["id"] and run["n"] >= FOLLOW_BACK_ROUNDS
                and c.now - run["since"] >= FOLLOW_BACK_S)


def still_since(c):
    """Since when the character has stood (moved less than FOLLOW_STILL_YD), as far as the rounds that called this saw:
    memory["still"] = {"pos", "t"}, moved on whenever it is FOLLOW_STILL_YD or more from there."""
    pos, st = c.my.get("pos"), c.memory.get("still")
    if pos and (not st or dist(st["pos"], pos) >= FOLLOW_STILL_YD):
        st = c.memory["still"] = {"pos": list(pos), "t": c.now}
    return st["t"] if st else c.now


def follow_watch(c):
    """prepare, the trees with b_follow (the healer's and the mage's), every round, fights too (the second pass has
    the same time and adds nothing): where this character and its main stood, memory["follow_watch"] =
    [{"t", "me", "id", "main"}] of the last FOLLOW_WATCH_KEEP_S (positions None when not read; id / main None
    without a main). follow_stalled reads it. Also ends a stall seen before (memory["follow_stall"], refollow) once
    the follow is over (no follow memory, or on someone else: a stop_follow, a move, a refusal) or the character
    moved FOLLOW_STALL_ME_YD from where it stood at the stall's first re-send (the follow works after all). The
    refusal of this out-of-combat stretch (memory["follow_refused_once"], refollow) goes when a fight is on
    (fight_clock ran before: memory["in_fight"]) or when the follow moves the character again (follow_moved_again)."""
    m, main, pos = c.memory, c.main, c.my.get("pos")
    k, f = m.get("follow_stall"), m.get("follow")
    if m.get("in_fight"):
        m.pop("follow_refused_once", None)   # this out-of-combat stretch is over
    if k and (not f or f.get("id") != k["id"] or (pos and dist(pos, k["at"]) >= FOLLOW_STALL_ME_YD)):
        m.pop("follow_stall")
    w = m.setdefault("follow_watch", [])
    if w and w[-1]["t"] >= c.now:
        return w
    follow_moved_again(c, w, f, main, pos)
    w.append({"t": c.now, "me": list(pos) if pos else None, "id": main["id"] if main else None,
              "main": list(main["pos"]) if main and main.get("pos") else None})
    w[:] = [x for x in w if c.now - x["t"] <= FOLLOW_WATCH_KEEP_S]
    return w


def follow_moved_again(c, w, f, main, pos):
    """follow_watch, once a round, while the follow was refused in this out-of-combat stretch (memory
    ["follow_refused_once"]): has the server follow moved the character again? Under the follow on the main (one send
    of it, f["sent"]) the character stood still FOLLOW_STALL_S (follow_stalled's window, its first sample w no older
    than that send, a step of less than FOLLOW_STALL_ME_YD since): where it stands then is memory["follow_still"] =
    {"sent", "at"}; once it is FOLLOW_STALL_ME_YD from there under that same send, the follow moved it and the refusal
    is forgotten. From a stand, not from the send (Supervisor msg_7336a6783da6 (1), review-small2-followup2-20261210):
    the refused walk's move_to goes every FOLLOW_MOVE_S, and the follow sent FOLLOW_REFUSED_S later often finds the
    character still walking the rest of it (learn_common keeps memory["move"] for a follow); taken for the follow,
    that step forgot the refusal at once, and the 600 yd walk where the follow never moves it took 125 s again, not
    101 s. A follow on someone else than the main (the main changed) says nothing of this one."""
    m = c.memory
    st = m.get("follow_still")
    if not m.get("follow_refused_once") or not f or (st and f.get("sent") != st["sent"]):
        m.pop("follow_still", None)   # nothing to forget, or that send of the follow is over
        st = None
    if not m.get("follow_refused_once") or not f or not pos or not main or f.get("id") != main["id"]:
        return
    a = _sample_by(w, c.now - FOLLOW_STALL_S + TICK_SLACK_S)
    if a and a["me"] and a["t"] >= f["sent"] - TICK_SLACK_S and dist(a["me"], pos) < FOLLOW_STALL_ME_YD:
        m["follow_still"] = {"sent": f["sent"], "at": list(pos)}
    elif st and dist(pos, st["at"]) >= FOLLOW_STALL_ME_YD:
        m.pop("follow_still")
        m.pop("follow_refused_once")   # the server follow moves it again


def _sample_by(w, t):
    """The latest follow_watch sample taken at t or before, else None."""
    return next((x for x in reversed(w) if x["t"] <= t), None)


def follow_stalled(c):
    """[B] out of combat, the row before follow_main (Supervisor msg_e36503f2ceac B): the guard believes its server
    follow on the main (memory["follow"] on the main's id since the window's start, so a follow sent inside it had
    its time), yet the main walked at least FOLLOW_STALL_MAIN_YD within the last FOLLOW_STALL_S, FOLLOW_REACT_S before
    now already, while this character moved less than FOLLOW_STALL_ME_YD in those FOLLOW_STALL_S (memory
    ["follow_watch"]): the follow does not work (live 2026-12-10 00:39:42, Thunder Axe Fortress: it had silently
    ended, 447 s without a step). Not while drinking / eating, stuck under water or just surfaced (b_follow's own
    cases), nor within FOLLOW_MAX_YD of a main that stands (moved less than FOLLOW_STILL_YD since FOLLOW_REACT_S ago:
    the user's "no re-send within 5 yd"). -> {"main_yd", "me_yd", "s", "yd"} or None. The window's samples are the
    rounds' (about once a second): "within the last 2 s" is the sample at least 1.5 s old, FOLLOW_REACT_S the one at
    least 0.5 s old (TICK_SLACK_S). Once refollow sent it again and the character has not moved since, the stall goes
    on also while the main stands beyond FOLLOW_MAX_YD (_stall_goes_on; review-small2-20261210 item 2), so the
    FOLLOW_STALL_TRIES re-sends and then the walk come there too; so does the walk at the first stall once the follow
    was refused in this out-of-combat stretch (review-small2-postapproval-20261210 item 1). Once refused so, a re-send
    of the follow to the same one (b_follow's every REFOLLOW_S, often in the round the main sets off) does not restart
    the window: it starts at the first send of that follow (memory["follow"]["window"], learn_common), so the walk
    comes the round after he set off, not a round later (review-small2-postapproval3-20261210 F3). A new main, a
    follow on someone else, a move / stop_follow / refusal in between, or the refusal forgotten: from that send."""
    from . import breath   # here, not at the top: breath imports this module
    m, main, f, pos = c.memory, c.main, c.memory.get("follow"), c.my.get("pos")
    if not f or not pos or not main or not main.get("pos") or main["name"] == c.name or f.get("id") != main["id"]:
        return None
    if drinking(c) or breath.stuck(c) or breath.surfaced_lately(c) or breath.main_surface(c, main):
        return None
    w = m.get("follow_watch") or []
    a = _sample_by(w, c.now - FOLLOW_STALL_S + TICK_SLACK_S)
    on = _stall_goes_on(c, a, f, main, pos)
    if on:
        return on
    b = _sample_by(w, c.now - FOLLOW_REACT_S + TICK_SLACK_S) if FOLLOW_REACT_S > 0 else None
    b = b or {"t": c.now, "me": list(pos), "id": main["id"], "main": list(main["pos"])}
    if a is None or a["t"] < f.get("window", f["sent"]) - TICK_SLACK_S or not a["me"] or not a["main"] \
            or not b["main"] or a["id"] != main["id"] or b["id"] != main["id"]:
        return None
    me_yd, main_yd, d = dist(a["me"], pos), dist(a["main"], b["main"]), dist(pos, main["pos"])
    if me_yd >= FOLLOW_STALL_ME_YD or main_yd < FOLLOW_STALL_MAIN_YD:
        return None
    if d <= FOLLOW_MAX_YD and dist(b["main"], main["pos"]) < FOLLOW_STILL_YD:
        return None   # within 5 yd of a main that stands: never (user 2026-12-04 "减少重复跟随")
    return {"main_yd": main_yd, "me_yd": me_yd, "s": c.now - a["t"], "yd": d}


def _stall_goes_on(c, a, f, main, pos):
    """follow_stalled once a stall was seen (memory["follow_stall"] on this main: refollow sent the follow again, and
    the character has not moved FOLLOW_STALL_ME_YD since, follow_watch), or once the follow was counted as refused in
    this out-of-combat stretch (memory["follow_refused_once"], refollow; on whichever main): still stalled while the
    follow (sent again) has had its FOLLOW_STALL_S (the window's first sample a no older than it; after a refusal than
    its first send to him, F3 below), the character moved
    less than FOLLOW_STALL_ME_YD in that window and the main is farther than FOLLOW_MAX_YD, whether he still walks or
    stands now (review-small2-20261210 item 2: longmove's start stands the main at its first 15 yd step and waits for
    the follower; a stall that needed a walking main never came again there, and the follow went every REFOLLOW_S for
    the start's whole 40 s). After a refusal the same (review-small2-postapproval-20261210 item 1): refollow walks at
    the first stall, so no follow_stall count is built, and a follow that found the main standing (longmove waiting
    for this character: group_yd, or D' with its 8 yd at a walk's start) was sent again every REFOLLOW_S without a
    step until longmove stopped the move after straggle_max_s 40 s; now it walks after FOLLOW_STALL_S. Only on the
    refusal (no follow_stall count) the main also stands since the FOLLOW_REACT_S sample (moved less than
    FOLLOW_STILL_YD, follow_stalled's stand within 5 yd; review-small2-postapproval2-20261210): a main who just set
    off is the first rule's, whose FOLLOW_REACT_S gives a working follow its round to start (8eb6c37 took a follow
    that moved the character a round after the main set off for refused, walked, and noted the refusal again; once
    he walked on FOLLOW_REACT_S and it still stood, the first rule walks the round after he set off, also when
    b_follow re-sent the follow in that round: its window from the first send, review-small2-postapproval3-20261210
    F3, as here). Within FOLLOW_MAX_YD: the rule above (the user's "no re-send within 5 yd" of a main who stands).
    -> follow_stalled's dict (with "again": the re-sends so far, only with a follow_stall count) or None."""
    k = c.memory.get("follow_stall")
    k = k if k and k["id"] == main["id"] else None
    if (not k and not c.memory.get("follow_refused_once")) or a is None \
            or a["t"] < f.get("window", f["sent"]) - TICK_SLACK_S or not a["me"] or a["id"] != main["id"]:
        return None
    me_yd, d = dist(a["me"], pos), dist(pos, main["pos"])
    if me_yd >= FOLLOW_STALL_ME_YD or d <= FOLLOW_MAX_YD:
        return None
    if not k:   # on the refusal only: a main who stands (review-small2-postapproval2-20261210)
        b = _sample_by(c.memory.get("follow_watch") or [], c.now - FOLLOW_REACT_S + TICK_SLACK_S)
        if not b or not b["main"] or b["id"] != main["id"] or dist(b["main"], main["pos"]) >= FOLLOW_STILL_YD:
            return None   # he just set off: the first rule's, with its FOLLOW_REACT_S for a follow a round late
    out = {"main_yd": dist(a["main"], main["pos"]) if a["main"] else 0.0, "me_yd": me_yd, "s": c.now - a["t"],
           "yd": d}
    if k:
        out["again"] = k["n"]
    return out


def refused_before(c):
    """The follow counted as refused before in this out-of-combat stretch (memory["follow_refused_once"], refollow;
    on whichever main): that entry {"at", "t"} with "yd" (how far from here) and "s" (how long ago), else None."""
    r, pos = c.memory.get("follow_refused_once"), c.my.get("pos")
    if not r or not pos:
        return None
    return dict(r, yd=dist(pos, r["at"]), s=c.now - r["t"])


def refollow(c):
    """[B] follow_stalled's row: the follow again, at once, FOLLOW_STALL_TRIES times in a row at most (memory
    ["follow_stall"] = {"id", "at", "n"}: the main's id, where the character stood at the first of them, how many;
    follow_watch drops it once the character moved FOLLOW_STALL_ME_YD from there or the follow is over). Stalled
    once more after those: the follow counts as refused (Supervisor msg_533b728c48fc; review-small2-20261210 item 2:
    live 2026-12-10 00:39:42 / 00:39:55 / 00:41:35, Thunder Axe Fortress, three server follows never moved Owenheal
    from where move_to walked): memory["follow_refused"] now and the follow memory cleared, and b_follow's refused
    branch takes over, this round already (walk_to_main: a move to where the main stands, a real point, re-sent
    every FOLLOW_MOVE_S) and for FOLLOW_REFUSED_S, then the follow again.
    That refusal is kept for the rest of this out-of-combat stretch (memory["follow_refused_once"]: where and when;
    follow_watch forgets it in a fight or once the follow moves the character again): every later stall counts as
    refused at once, wherever it is, without the re-sends (refused_before; Supervisor msg_7336a6783da6 (1) for
    review-small2-followup2-20261210, after msg_19a5fe3bbf60 for review-small2-followup-20261210 item 2: after
    FOLLOW_REFUSED_S the follow went again and needed two more re-sends, about 6 s standing, before the next walk),
    also a follow that has not moved it while the main stands beyond FOLLOW_MAX_YD (_stall_goes_on;
    review-small2-postapproval-20261210 item 1)."""
    st, main, m = follow_stalled(c), c.main, c.memory
    if st is None:
        return None
    k = m.get("follow_stall")
    before = refused_before(c)
    if (k and k["n"] >= FOLLOW_STALL_TRIES) or before:
        m.pop("follow_stall", None)
        m["follow"], m["follow_refused"] = None, c.now
        m["follow_refused_once"] = {"at": list(c.my["pos"]), "t": c.now}
        if before:
            why = (f"{main['name']} {st['yd']:.0f} yd: it {st['me_yd']:.1f} yd in {st['s']:.0f} s, the follow was "
                   f"refused {before['s']:.0f} s ago in this out-of-combat stretch ({before['yd']:.0f} yd from here), "
                   f"as refused: walk to the main")
        else:
            why = (f"{main['name']} {st['yd']:.0f} yd: the follow sent again {k['n']} times did not move it "
                   f"({st['me_yd']:.1f} yd in {st['s']:.0f} s), as refused: walk to the main")
        return walk_to_main(c, main, st["yd"], why)
    if not k:
        k = m["follow_stall"] = {"id": main["id"], "at": list(c.my["pos"]), "n": 0}
    k["n"] += 1
    if "again" in st:
        why = (f"{main['name']} {st['yd']:.0f} yd: it {st['me_yd']:.1f} yd in {st['s']:.0f} s since the follow went "
               f"again (the follow does not move it)")
    else:
        why = (f"{main['name']} {st['yd']:.0f} yd: walked {st['main_yd']:.1f} yd, it {st['me_yd']:.1f} yd in "
               f"{st['s']:.0f} s (the follow does not move it)")
    return {"do": "follow", "target": main["id"], "why": why}


FOLLOW_STALLED = Rule("follow_stalled", lambda c: follow_stalled(c) is not None, refollow)   # the healer's / mage's B row


def walk_to_main(c, main, d, why):
    """b_follow's walk after a refused follow (and refollow's, the follow counted as refused): to where the main
    stands (a real point; user 2026-12-04 "不要自己算", not a point computed beside it), re-sent every FOLLOW_MOVE_S
    (shared.go); within FOLLOW_MAX_YD of him nothing (HOLD). d: how far the main is."""
    if d <= FOLLOW_MAX_YD:
        return HOLD
    return go(c, main["pos"], why, FOLLOW_MOVE_S) or HOLD


def b_follow(c, drink_hold=True):
    """[B] out of combat (and in a travel hold, T_travel): never farther than FOLLOW_MAX_YD from the main (server
    follow; refused: walk there).
    While the follow is on and the character walks behind the main within FOLLOW_RESEND_YD, it is not sent again.
    drink_hold: drinking stops the follow and waits; False when the tree's own rule decides that (the mage's rest,
    2026-12-08: it lets a drink go to follow a main 40 yd off once it has 70 % mana).
    Stuck under water (breath.stuck: in water, the bar draining, moved < 1 yd in 10 s; in a fight too, as b_follow
    also runs in module 2's travel hold (T_travel's follow_main of the healer and mage), where flags["fight"] is on:
    review-breath-w1-w5-followup-20261209 low 2): HOLD, no follow and no walk
    to the main (W3, Supervisor msg_9405d7109706: 2026-12-09 Hillsbrad, 15 follows in 75 s held Owenheal and Owenfrost
    under water until they drowned); A_breath stops the follow and surfaces.
    Just surfaced (breath.surfaced_lately: A_breath took over and it is not out of the water with the bar gone or
    full yet; review-breath-w1-w5-20261209 item 2): no server follow, it would lead back to where the follow held it
    under water; beyond FOLLOW_MAX_YD it walks to where the main stands (a real point, as after a refused follow).
    While the main is in the water (breath.main_wet: its own status says it swims or its bar drains; small-4 B,
    Supervisor msg_5486c43a8f97, 2026-12-10 08:40:49 "just surfaced: walk to Owentank 6 yd" took the healer and the
    mage back into the river) neither a follow nor that walk: still swimming itself it walks onto dry ground
    (breath.ashore_point), on dry ground it waits (HOLD) until the main is out of the water; then as usual. Every pass
    of that branch publishes the wait for longmove (breath.publish_shore_wait: the decision record's shore_wait; only
    here, the healer's and the mage's trees, review-small4-followup-20261210 medium 1).
    Under water below a main on dry ground (breath.under_dry_main: swimming, the bar draining, the main's fresh status
    out of the water, it FOLLOW_HIGH_YD or more higher; wow commander msg_5fc309f1d59c (2), 2026-12-13 17:08 Menethil):
    no follow; it walks to a real dry point (breath.dry_point), none: nothing (a follow still on is stopped once).
    The main swimming at the surface (breath.main_surface: its own fresh status swims and breathes; wow commander
    msg_8adaa2e2ed43, 2026-12-14 05:34 Arathi: the server follow took Owenfrost along the sea floor to z -28): no
    server follow; under water a move_to its own x, y up to the main's z first, then a move_to the main's x, y at its
    z (re-sent every FOLLOW_MOVE_S); within FOLLOW_MAX_YD nothing (a follow still on is stopped). Just surfaced, with
    a dry point ashore_point finds or already on dry ground: small-4 B as above.
    After a "no main" stop_follow (memory["follow_lost"]): no follow and no walk to the main until the main has been
    here FOLLOW_BACK_ROUNDS rounds in a row and FOLLOW_BACK_S (main_steady; Supervisor msg_1a21e54db47f B): HOLD.
    Only when there is really no main (none here, or the main is this character itself): a main that is there
    but whose position was not read this round (its look failed) stops the follow without it, and the next round
    with its position follows again at once, as before (review-small1-20261210 item 1)."""
    from . import breath   # here, not at the top: breath imports this module
    m, main, f = c.memory, c.main, c.memory.get("follow")
    still = still_since(c)
    if breath.stuck(c):
        return HOLD
    if not main or not main.get("pos") or main["name"] == c.name:
        if not f:
            return HOLD
        if not main or main["name"] == c.name:
            m["follow_lost"] = c.now   # nobody to follow (its own map flipped away?): the main must stay first
        return {"do": "stop_follow", "why": "no main"}
    if drink_hold and drinking(c):
        return {"do": "stop_follow", "why": "drinking"} if f else HOLD
    d = dist(c.my["pos"], main["pos"])
    # wow commander msg_8adaa2e2ed43: the main swims at the surface -> no server follow (it goes along the bottom); a
    # move_to at the surface instead (swimming, a move_to goes straight in 3D), and under water first up where it is.
    # Just surfaced (small-4 B, below, as before): onto a dry point ashore_point finds, on dry ground the shore wait;
    # floating in open water (breath.open_water: no dry point within SHORE_MAX_YD) it swims after the main too
    surf = breath.main_surface(c, main)
    if surf and not f and "follow_lost" in m and not main_steady(c):
        return HOLD   # review-surface2 6: after a "no main" stop the main must stay first, as for the follow below
    if surf and breath.surfaced_lately(c) and (c.me.get("swimming") is not True or not breath.open_water(c)):
        surf = None   # review-surface 1: small-4 B keeps it while any dry point is near (no shore / main ping-pong)
    if surf:
        p = c.my["pos"]
        # msg_49e5979142f6 (1): a follow still on drags it down even past a move_to: stopped first; also once when the
        # memory has none (refollow forgets a refused one without a stop; review-surface2 5), once a main-swim stretch
        if f or not m.get("surface_unfollowed"):
            m["surface_unfollowed"] = c.now
            return {"do": "stop_follow", "why": f"{main['name']} swims at the surface {d:.0f} yd: no follow"}
        if surf["under"]:
            act = go(c, [p[0], p[1], surf["z"] + breath.SURFACE_UP_YD],
                     f"under water, {main['name']} swims at the surface: up first (no follow)", FOLLOW_MOVE_S)
            if act or not c.flags.get("stuck"):
                return act or HOLD
            c.flags.pop("stuck", None)   # review-surface 3: the rise is stuck (a pier, a hull): to the main, it has air
            return go(c, [main["pos"][0], main["pos"][1], surf["z"]],
                      f"under water, the way up stuck: to {main['name']} at the surface {d:.0f} yd (no follow)",
                      FOLLOW_MOVE_S) or HOLD
        if d <= FOLLOW_MAX_YD:
            return HOLD
        return go(c, [main["pos"][0], main["pos"][1], surf["z"]],
                  f"{main['name']} swims at the surface {d:.0f} yd: to it at the surface (no follow)",
                  FOLLOW_MOVE_S) or HOLD
    m.pop("surface_unfollowed", None)
    if breath.main_wet(c, main["name"]) and not breath.surfaced_lately(c):
        # review-surface3 1 (live 05:59: Owentank stepped off dry ground straight into a draining read at z -1.9, no
        # breath seen to keep): the main in the water and not known at the surface -> no server follow either (it goes
        # along the bottom); a follow still on is stopped, then it waits where it is (A_breath minds its own air)
        return {"do": "stop_follow", "why": f"{main['name']} in the water, not at the surface: no follow"} if f \
            else HOLD
    after = breath.surfaced_lately(c)
    if after:
        if breath.main_wet(c, main["name"]):
            # small-4 B: not toward a main in the water (a follow or the walk would lead back into it): onto dry ground;
            # the wait goes into the decision record for longmove from here only (review-small4-followup-20261210
            # medium 1: not from the trees without b_follow, whose members longmove follows itself)
            breath.publish_shore_wait(c)
            to, ref = breath.ashore_point(c) if c.me.get("swimming") is True else (None, None)
            act = go(c, to, f"just surfaced, {main['name']} in the water: onto dry ground ({ref['source']})") if to else None
            if act:
                breath.note_ashore(c, after, to, ref)
            return act or HOLD
        if d <= FOLLOW_MAX_YD:
            return HOLD
        act = go(c, main["pos"], f"just surfaced: walk to {main['name']} {d:.0f} yd (no follow until out of the water)",
                 FOLLOW_MOVE_S)
        if act:
            after["walks"] = after.get("walks", 0) + 1
        return act or HOLD
    high = breath.under_dry_main(c, main)
    if high:
        # wow commander 2026-12-13 msg_5fc309f1d59c (2): 17:08 Menethil, Owenheal 11 yd under the pier with his bar
        # draining, the main on it 17 yd above: a follow every 3 s for 40 s held him there. Onto a real dry point
        # instead (breath.dry_point: one A_breath's dry ways would swim to); none: no follow (A_breath surfaces him)
        to, ref = breath.dry_point(c, high)
        breath.note_high(c, high, to, ref)
        if to:
            return go(c, to, f"under water, {main['name']} {high['up_yd']:.0f} yd above on dry ground: no follow, onto "
                             f"dry ground ({ref['source']})") or HOLD
        return {"do": "stop_follow", "why": f"under water, {main['name']} {high['up_yd']:.0f} yd above on dry ground, "
                                            f"no dry point: no follow"} if f else HOLD
    m.pop(breath.HIGH, None)
    if not f and "follow_lost" in m:
        if not main_steady(c):
            return HOLD   # the main may be a one-round flip of its own position: wait for it to stay
        m.pop("follow_lost")
    if f and f["id"] == main["id"]:
        if d <= FOLLOW_MAX_YD or c.now - f["sent"] < REFOLLOW_S - TICK_SLACK_S:
            return HOLD  # the server keeps it trailing
        stood = c.now - max(still, f["sent"])
        if d <= FOLLOW_RESEND_YD and stood < REFOLLOW_S - TICK_SLACK_S:
            return HOLD  # it walks behind the main: the follow works, only lags
        if d <= FOLLOW_RESEND_YD:
            return {"do": "follow", "target": main["id"], "why": f"{main['name']} {d:.0f} yd, not moving {stood:.0f} s"}
    if c.now - m.get("follow_refused", -1e9) < FOLLOW_REFUSED_S:
        return walk_to_main(c, main, d, "follow refused: walk to the main")
    return {"do": "follow", "target": main["id"], "why": f"{main['name']} {d:.0f} yd"}


def stop_follow(c):
    """In a fight: leave the server follow (it would drag the character into melee and break cast bars)."""
    return {"do": "stop_follow", "why": "fight"} if c.memory.get("follow") else None


def unfollow_first(rule, secs):
    """Wrap a fight rule that runs before the stop_follow rule (2026-12-04, with the back-off gone the first fight
    rounds often still have the server follow on): a cast with a cast bar becomes stop_follow, the cast comes next
    round (the follow would move the character and break the bar). Instants and moves pass (a move_to ends the
    follow anyway); cast-bar spells are taken out of an instant's fallback. secs(c, entry) -> cast seconds."""
    def wrapped(c):
        act = rule(c)
        if not (isinstance(act, dict) and act.get("do") == "cast" and c.memory.get("follow")):
            return act

        def bar(o):
            return secs(c, c.spell(o.get("spell")) or {}) > 0

        if bar(act):
            name = (c.spell(act.get("spell")) or {}).get("name") or act.get("spell")
            to = f" on {act['target']}" if act.get("target") is not None else ""
            return {"do": "stop_follow", "why": f"before the cast bar of {name}{to} (next round)"}
        fb = [o for o in act.get("fallback") or [] if not bar(o)]
        out = {k: v for k, v in act.items() if k != "fallback"}
        if fb:
            out["fallback"] = fb
        return out
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped


def no_cast_in_gcd(rule, hold=True):
    """Wrap a rule (issue 4): a cast it chooses inside the global cooldown is not sent (the server would refuse it
    with the same "not ready" as a real cooldown). hold=True: the round waits (HOLD: nothing below may act instead,
    the cast comes next round); hold=False: the rule counts as not deciding (None: the next rule may attack / move).
    Moves, attacks, stop_follow and HOLD pass."""
    def wrapped(c):
        act = rule(c)
        if isinstance(act, dict) and act.get("do") == "cast" and gcd(c):
            c.flags["gcd_held"] = act.get("why") or act.get("spell")
            return HOLD if hold else None
        return act
    wrapped.__name__ = getattr(rule, "__name__", "rule")
    return wrapped
