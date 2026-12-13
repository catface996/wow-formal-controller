"""Owenlight (paladin) decision tree: the current (v1) behaviour of the old teamfight paladin guard
(wow/teamfight/lib/paladinguard.py + watch/paladin_guard.py; 决策树/Owenlight-圣骑士-决策树.md part two), ported
2026-12-04. Part one of that file (v2) is a proposal nobody has confirmed: not implemented. One action a round.

  [A0] under water, 20 s of breath or less (30 s when stuck out of a fight or in a travel hold; with the switch
       breath_main_above on, default off: any time when stuck under a main that breathes above it) -> stop_follow,
       then surface (breath.py TABLE; logs 提示 / 重要 / 警告)
  (no position, dead, unreadable, flying, aboard, stale data: the gate stops the round before this tree, decide/gate.py)
  drop_controlled   auto-attacking a sheep / a gouged mob -> stop_attack
  stop_chase        its attack order is on a fleeing mob with a hostile mob that has not started within 20 yd of its
                    path ahead, out of melee -> stop_attack (shared.b_stop_chase, the same for all melee; user
                    2026-12-05 "追的前提是前方没有更多的怪"); nothing ahead: chased as before
  self_save         (Supervisor for the user 2026-12-08, after Owenlight died in the 09:17 retreat at 12 % while it
                    only walked; then msg_67d193f88234) the tree's FIRST node: its own hp below SELF_SAVE_HP now or
                    in 3 s at its loss rate, while hit (an attacker within HIT_YD, or its hp falling within
                    HP_FALL_S) or in a retreat: Divine Protection, else Lay on Hands on itself (its own id), never
                    under Forbearance nor within FORBEARANCE_S of its own Divine Protection; both instant, so the
                    walk / surface move goes out in the same round as the second action (or the next); not while
                    surfacing is urgent (SELF_SAVE_BREATH_S of breath); outside a retreat, a travel hold and
                    surfacing (WARN_S) not while Owenheal needs one of its saves (they go first: the user's
                    rescue-first rule; save_healer's cast then carries its Divine Protection after his saves, never
                    its own Lay on Hands); in the global cooldown the next rule acts
  rescue            a mob hits Owenheal (not a sheep / gouged), Owenheal alive: the one nearest Owenheal
                    save_healer         Lay on Hands (Owenheal < 15 %, 40 yd), Blessing of Protection (< 25 %, 30 yd,
                                        no Forbearance); its own Divine Protection when its self_save is due;
                                        Hammer of Justice / Judgement as the last fallbacks
                    hammer_of_justice   within 10 yd, the mob not stunned / gouged (Judgement as fallback when the
                                        seal is on)
                    casting             its own Holy Light / Flash of Light bar ON OWENHEAL runs -> hold (the saves
                                        above may still break it; a stun or an attack's walk would); a bar on
                                        someone else (the emergency heal) is broken by the rescue as before
                    attack              when it is not attacking that mob yet (the server's attack walks into melee)
                    heal_healer         (Supervisor for the user 2026-12-08, review item 5) Owenheal below
                                        RESCUE_HEAL_HP, Lay on Hands cooling or Forbearance on him, within 40 yd and
                                        not out of sight lately; the paladin standing and no bar of its own running,
                                        Owenheal and his attacker both standing since the last round (an attack
                                        order would walk the paladin after them), nothing hitting it in melee that
                                        is not stunned / controlled, the mana paying it -> Flash of Light when
                                        learnt, else Holy Light, on his id; in the global cooldown: hold
                    hold                nothing else happens while Owenheal is hit
  W_handoff         out of combat, Owenfrost hands it water (its file offers some, handoff.py, 2026-12-08; off by
                    default): interact back / accept after the check / wait (no buffs meanwhile); comes after the
                    rescue and the emergency heal
  emergency_heal    (Supervisor for the user 2026-12-08, skills audit L1; v2's C3) someone in danger (shared.dangers:
                    below 20 % now or in 3 s at his hp loss; main -> self -> others) whom Owenheal cannot help (dead /
                    away / not readable, mana < 15 %, or he is more than 40 yd from Owenheal), within 40 yd of the
                    paladin and not out of its sight lately
                    casting             its Holy Light's cast bar runs (busy_until) -> hold (also first in T_travel)
                    heal                the paladin stands (not moved 1 yd within 0.5 s, not chasing a mob out of
                                        melee) -> Flash of Light when learnt, else Holy Light (top rank), on his id
                                        (its own id on itself); in the global cooldown: hold
  buffs             every member's paladin buff in BUFF_ORDER, in and out of combat; ONE cast whose fallbacks are
                    the other buffs needed (each with its own target). Skipped: on with > 30 s left (or permanent),
                    member dead / out of 30 yd / its status never read, a member a buff could not reach lately (10 s, doubling per refusal in a row up to 60 s),
                    a buff waiting for its landing check; mana < 15 %: no buffs
  assist            the main's target (the tank: once the mob targets the tank and has been its target 2 s, counted
                    once per mob; Owenlight itself is the main: its own pick, at once); never a sheep / gouged mob,
                    never a mob that does not fight the party
                    attack > Seal of Righteousness (not on) > Judgement (seal on, 10 yd) > hold

Bookkeeping (prepare, every pass):
  - the global cooldown: no spell for shared.GCD_S after a cast the server accepted (v1 busy; since 2026-12-04 kept
    by shared.learn_common for every tree, memory["gcd_until"])
  - landing check (v1 verify_buffs): a buff / Devotion Aura / the seal the server accepted is not cast again on that
    member for BUFF_VERIFY_S; the first status of that member read after the cast decides: still missing (or <= 30 s
    left; the seal: <= 1 s) -> it did not land: wait BUFF_VERIFY_S, twice as long each time, up to
    BUFF_BACKOFF_MAX_S (memory["buff_not_landed"], and the next cast of it says so in its why)
  - Hammer of Justice accepted -> memory["marks"]["stun"][mob] = t + duration - STUN_MARGIN_S (data/marks/
    Owenlight.json; short rather than long, 2026-12-04 issue 1); withdrawn early when that mob casts or moves, or when
    the server reports the Hammer failed after all (events, cast_failed_marks; a Divine Protection that failed so also
    gives its Forbearance window back, a Lay on Hands its cooldown record loh_t)
Out of combat the paladin follows nobody (v1).
In a retreat (shared.retreat_group, after self_save): held in place (Supervisor for the user 2026-12-08,
msg_1f58903c6869, shared.holding: a root / stun debuff by name; switch retreat_rooted, off by default), rooted: auto-attack the nearest mob attacking it within
shared.HIT_BACK_YD (shared.r_hit_back; no seal, Judgement or Hammer of Justice), stunned: nothing; the leg is walked
again once the hold ends. self_save stays first: it is cast while rooted too, not while stunned (the cast would be
refused; shared.stunned_in_retreat), at once when the stun ends.

Changes of 2026-12-04: the attack is sent again when the mob is still farther than MELEE_YD ATTACK_RESEND_S after the
last one (the server's chase can stop, issue 15); a mob called dead by the server is no target (shared.drop_dead;
since 2026-12-11 a mob read with hp 0 is alive and assisted as usual, Supervisor msg_a988fd77cfd8 F1). The rescue
stays as it was (user: "骑士照旧救治疗"); a mob on the mage is not rescued (the
rescue is only for Owenheal: "怪在打法师，血量不低的时候，不需要tank或者骑士救")."""
from decide.tree import HOLD, Group, Rule
from . import breath
from . import farfollow
from . import handoff as H
from . import shared as S
from .shared import dist, top

SELF, TANK, HEALER = "Owenlight", "Owentank", "Owenheal"
BUFF_ORDER = ("Owentank", "Owenheal", "Owenlight", "Owenfrost", "Owenblade")
BLESSING_FOR = {"Owentank": "Blessing of Might", "Owenheal": "Blessing of Wisdom", "Owenlight": "Blessing of Might",
                "Owenfrost": "Blessing of Wisdom", "Owenblade": "Blessing of Might"}
AURA, SEAL, JUDGE = "Devotion Aura", "Seal of Righteousness", "Judgement"
HOJ, LOH, BOP, FORBEARANCE = "Hammer of Justice", "Lay on Hands", "Blessing of Protection", "Forbearance"
DIVINE_PROTECTION = "Divine Protection"
HOLY_LIGHT, FLASH_OF_LIGHT = "Holy Light", "Flash of Light"
TRACKED = frozenset(BLESSING_FOR.values()) | {AURA, SEAL}   # casts whose effect shows in the member's auras

REFRESH_S, SEAL_FRESH_S = 30.0, 1.0
BUFF_RANGE_YD = 30.0
BUFF_VERIFY_S, BUFF_BACKOFF_MAX_S = 10.0, 60.0
VERIFY_MARGIN_S = 0.2       # a status read this soon after the cast may not show it yet (v1)
BUFF_LOS_SKIP_S = 10.0      # a member a buff could not reach (sight, range) is skipped this long, twice as long each
BUFF_LOS_MAX_S = 60.0       # refusal in a row, up to this (Supervisor 2026-12-08: "按人退避 ... 10 秒起，翻倍到 60 秒")
BUFF_LOS_N_MAX = 8          # the count stops here (2^7 * 10 s is far past the 60 s cap; no overflow, review 2)
BUFF_MIN_MANA_PCT = 15
ASSIST_HOLD_S = 2.0
HOJ_YD, JUDGE_YD = 10.0, 10.0
JUDGE_MARGIN_S = 0.5        # Judgement again only its cooldown + this after the last one: the server's cooldown runs a
                            # little longer (live 2026-12-06: refused 10.0-10.05 s after, cast 1-4 s later; user "可以加")
LOH_HP, LOH_YD, BOP_HP, BOP_YD = 15, 40.0, 25, 30.0
LOH_COOLDOWN_DEFAULT_S = 3600.0   # Lay on Hands' cooldown when the spellbook gives none
FORBEARANCE_S = 60.0        # Divine Protection's Forbearance (1.12)
SELF_SAVE_BREATH_S = 10.0   # under water with this little breath left: surfacing before its own save
HIT_YD = 10.0               # an attacker this close counts as hitting it (farther: only a falling hp does)
HP_FALL_S = 2.0             # its hp fell within this long: a ranged mob hits it
SELF_SAVE_HP = 20           # its own hp below this, hit or retreating: Divine Protection / Lay on Hands on itself
RESCUE_HEAL_HP = 50         # Owenheal hit below this, Lay on Hands cooling or Forbearance on him: heal him (2026-12-08)
STUN_DEFAULT_S = 3.0
STUN_MARGIN_S = 0.5         # the stun mark ends this much before the stun itself (short rather than long)
STUN_MOVED_YD = 3.0         # a "stunned" mob this far from where it was: the stun did not hold, mark withdrawn
# emergency heal (Supervisor for the user 2026-12-08, skills audit L1)
EMERGENCY_YD = 40.0         # the member in danger within this of the paladin (Holy Light's range)
HEALER_OOM_PCT = 15         # Owenheal's mana below this: it cannot help
HEALER_REACH_YD = 40.0      # the member in danger farther than this from Owenheal: it cannot help
STILL_S = 0.5               # stood (moved < shared.FOLLOW_STILL_YD) at least this long: not moving, a cast bar holds
EMERGENCY_LOS_FAILS = 2     # sight failures on him within 8 s: not him (no casts into a wall)
CAST_S = {HOLY_LIGHT: 2.5, FLASH_OF_LIGHT: 1.5}   # built in, when decide/skills/Owenlight.json lacks cast_s
GCD_S = S.GCD_S
MELEE_YD = 5.0
ATTACK_RESEND_S = 4.0       # attacking but still out of melee this long after the last attack: attack again
NOTES_KEEP = 20


# ---------- small helpers ----------
def member_id(c, name):
    return (c.members.get(name) or {}).get("id")


def name_of_id(c, mid):
    return next((n for n, i in c.members.items() if mid is not None and i.get("id") == str(mid)), None)


def auras_of(c, name):
    """A member's auras from its last status read, or None when its status was never read."""
    col = c.collected.get(name) or {}
    a = col.get("auras")
    return a if col.get("ok") and isinstance(a, list) else None


def aura(c, name, spell):
    return next((a for a in auras_of(c, name) or [] if a.get("name") == spell), None)


def read_t(c, name):
    """When that member's status (its auras) was read: record ts - status_age_s; None when never read."""
    age = (c.collected.get(name) or {}).get("status_age_s")
    if age is None:
        return None
    src = (c.info.get("source") or {}).get("ts")
    return float(src if src is not None else c.now) - float(age)


def left_s(c, name, a):
    """Seconds an aura has left now (its remaining_sec less the time since the read); None: no end (permanent)."""
    rem = a.get("remaining_sec")
    if rem is None:
        return None
    rt = read_t(c, name)
    return float(rem) - (max(0.0, c.now - rt) if rt is not None else 0.0)


def key_of(member, spell):
    return f"{member}|{spell}"


def gcd(c):
    return S.gcd(c)


def asleep(c):
    """Sheep and gouged mobs: damage would wake them."""
    return S.asleep(c)


def cast_time(c, entry):
    """Cast seconds of a spellbook entry: the skill file's cast_s at its rank, else CAST_S, else 0 (instant). Also
    decide/trees CAST_TIME["Owenlight"] (the second action, decide/pairing.py)."""
    v = S.rank_table(c, entry, "cast_s")
    if v is not None:
        return float(v)
    return CAST_S.get((entry or {}).get("name"), 0.0)


def stun_secs(c):
    v = c.skill_value(HOJ, "duration_s")
    return float(v) if v else STUN_DEFAULT_S


def seal_on(c):
    """Seal of Righteousness on Owenlight: in its last status, read after the last Judgement (which uses it up), with
    time left."""
    a = aura(c, SELF, SEAL)
    if not a:
        return False
    rt = read_t(c, SELF)
    if rt is not None and rt <= c.memory.get("judged_t", -1e9):
        return False
    left = left_s(c, SELF, a)
    return left is None or left > 0


def cast(opts, why):
    """opts: [(spellbook entry, target id or None)] in priority order -> one cast action, the rest as fallbacks."""
    (s0, t0), rest = opts[0], opts[1:]
    a = {"do": "cast", "spell": s0["id"]}
    if t0 is not None:
        a["target"] = str(t0)
    fb = [{"spell": s["id"], **({"target": str(t)} if t is not None else {})} for s, t in rest]
    if fb:
        a["fallback"] = fb
    a["why"] = why
    return a


def attack(x, why):
    return {"do": "attack", "target": x["id"], "why": f"{why} {x.get('name')}"}


def attack_due(c, x):
    """Not attacking x yet, or still out of melee ATTACK_RESEND_S after the last attack (the server's chase stopped:
    "can't reach" comes only in events, issue 15)."""
    m = c.memory
    if m.get("attacking") != x["id"]:
        return True
    return dist(c.my["pos"], x["pos"]) > MELEE_YD and c.now - m.get("attack_t", -1e9) >= ATTACK_RESEND_S - S.TICK_SLACK_S


# ---------- prepare / learn ----------
def prepare(c):
    m = c.memory
    if c.last and c.last.get("t") != m.get("last_t"):
        m["last_t"] = c.last.get("t")
        learn(c, c.last)
    S.undo_failed_cast(c)  # the server reported an accepted cast failed (events): its waits end (decide/castwatch.py)
    cast_failed_marks(c)   # ... and a failed Hammer of Justice's stun mark / Divine Protection's Forbearance / Lay on
    #                        Hands' cooldown record go
    S.follow_cast_bar(c)   # its Holy Light / Flash of Light bar's wait follows the server's bar (A, 2026-12-09)
    S.held_end(c)  # a hold of the retreat-rooted rules is over: its rooted_end line (switch retreat_rooted)
    S.drop_dead(c)
    # the fight clock: the paladin's rules run in and out of combat alike, but a fight's end must still forget its
    # attack order (review-travel-hold-20261206 item 2; the docs sub-agent found the paladin never ran it)
    S.fight_clock(c)
    H.take_prepare(c)  # the water hand-off: Owenfrost's offer seen / over (2026-12-08)
    S.fleeing(c)  # every pass, so the mobs' tracks have no gaps
    check_stuns(c)
    verify_buffs(c)
    for k in ("buff_wait", "buff_skip"):
        d = m.setdefault(k, {})
        for kk in [kk for kk, t in d.items() if t <= c.now]:
            del d[kk]
    c.flags["rescue"] = rescue_target(c)
    track_rescue(c)
    S.still_since(c)  # where it stands since when, sampled every pass (the emergency heal waits until it stands)
    track_hp(c)       # its own hp readings (self_save: a falling hp counts as hit)
    c.flags["emergency"] = emergency_target(c)


def check_stuns(c):
    """Its own stun marks: withdrawn when the mob casts or is STUN_MOVED_YD from where it was (not stunned after all)."""
    stun, where = c.memory.setdefault("marks", {}).setdefault("stun", {}), c.memory.setdefault("stun_pos", {})
    for k in list(stun):
        x = S.mob(c, k)
        if stun[k] <= c.now:
            stun.pop(k)
            where.pop(k, None)
        elif x and x.get("pos"):
            p0 = where.setdefault(k, x["pos"])
            if x.get("cast") or dist(p0, x["pos"]) > STUN_MOVED_YD:
                stun.pop(k)
                where.pop(k, None)
    for k in [k for k in where if k not in stun]:
        where.pop(k)


def cast_failed_marks(c):
    """prepare, right after shared.undo_failed_cast: its accepted cast failed after all (events) for a reason other
    than a bounce. Hammer of Justice (Supervisor msg_5cce61623b71 "制裁之锤失败清眩晕标记"): the stun mark on that mob goes
    (data/marks: the others no longer take it for stunned, it may be stunned again). Divine Protection (msg_47c5b9dc2542):
    the FORBEARANCE_S window its acceptance set goes, so its self save (Divine Protection, Lay on Hands on itself) is
    there again when it falls below SELF_SAVE_HP (a Forbearance aura its status shows still counts). Lay on Hands
    (msg_777e679c135d, review-events-d-followup F3): its hour-long cooldown record goes back to what it was before
    (memory["loh_t"], learn keeps "loh_before"), so loh_cooling no longer lets r_heal_healer spend Holy Light on
    Owenheal below 50 % while Lay on Hands is there for his last 15 % (the user's rule)."""
    f = S.failed_cast(c, HOJ, DIVINE_PROTECTION, LOH)
    if not f:
        return
    m = c.memory
    if f["spell"] == HOJ and f.get("target") is not None:
        stun = (m.get("marks") or {}).get("stun") or {}
        if stun.pop(str(f["target"]), None) is not None:   # the newest cast: no later Hammer set it again
            m.get("stun_pos", {}).pop(str(f["target"]), None)
            S.undo_note(c, "stun_mark")
    elif f["spell"] == DIVINE_PROTECTION and m.pop("forbearance_until", None) is not None:   # learn set it just now
        S.undo_note(c, "forbearance")
    elif f["spell"] == LOH and "loh_t" in m:   # learn set it just now (the newest accepted cast)
        before = m.pop("loh_before", None)
        if before is None:
            m.pop("loh_t")
        else:
            m["loh_t"] = before
        S.undo_note(c, "loh_cooldown")


def learn(c, last):
    # cast_time: an accepted Holy Light / Flash of Light sets memory["busy_until"] (the emergency heal's casting rule)
    do, ok, entry, tid, t, r = S.learn_common(c, last, lambda e: cast_time(c, e))
    H.take_learn(c, last)  # the water hand-off's trade actions (2026-12-08)
    if do != "cast":
        return
    m, a = c.memory, last.get("action") or {}
    if ok:
        name = entry.get("name")
        if name in TRACKED:  # not again before the member's next status shows whether it landed
            who = name_of_id(c, tid) or SELF   # Devotion Aura / the seal: no target, on Owenlight
            k = key_of(who, name)
            m.setdefault("buff_pending", {})[k] = t
            wait = m.setdefault("buff_wait", {})
            wait[k] = max(wait.get(k, 0.0), t + BUFF_VERIFY_S)
        if name == HOJ and tid:  # stunned: it does not break on damage, but nobody stacks another stun on it
            m.setdefault("marks", {}).setdefault("stun", {})[str(tid)] = t + max(0.0, stun_secs(c) - STUN_MARGIN_S)
            m.setdefault("stun_pos", {}).pop(str(tid), None)
        if name == JUDGE:
            m["judged_t"] = t
        if name == DIVINE_PROTECTION:  # its Forbearance lasts 60 s: no Lay on Hands on itself meanwhile, even before
            m["forbearance_until"] = t + FORBEARANCE_S   # its own status shows the aura (review 2026-12-08 3)
        if name == LOH:  # its hour-long cooldown starts: the rescue's Holy Light may heal Owenheal meanwhile
            m["loh_before"] = m.get("loh_t")   # back to this if the server reports it failed (cast_failed_marks)
            m["loh_t"] = t
        if name in (HOLY_LIGHT, FLASH_OF_LIGHT):  # whose heal the cast bar is (the rescue holds only for Owenheal's)
            m["bar_on"] = str(tid) if tid else None
    for tr in r.get("tried") or []:
        if tr.get("spell") == LOH and tr.get("ok") is False and tr.get("why") == "cooldown":
            m["loh_t"] = t  # its own cooldown runs (cast before a guard restart): count it from now, the safe side
    if str(a.get("why") or "").startswith("buff"):
        refused = m.setdefault("buff_skip_n", {})   # target refusals in a row per member (kept past the skip)
        for tr in r.get("tried") or []:
            if tr.get("ok") is False and tr.get("why") == "target" and tr.get("target"):
                k = str(tr["target"])
                n = refused[k] = min(BUFF_LOS_N_MAX, refused.get(k, 0) + 1)
                m.setdefault("buff_skip", {})[k] = t + min(BUFF_LOS_MAX_S, BUFF_LOS_SKIP_S * 2 ** (n - 1))
        if ok and tid:
            refused.pop(str(tid), None)             # it reached him: the next refusal waits BUFF_LOS_SKIP_S again


def verify_buffs(c):
    """Did each accepted buff show up? Decided on the first status of that member read after the cast."""
    m, now = c.memory, c.now
    pend, wait = m.setdefault("buff_pending", {}), m.setdefault("buff_wait", {})
    misses = m.setdefault("buff_misses", {})
    for k, cast_t in list(pend.items()):
        who, spell = k.split("|", 1)
        rt = read_t(c, who)
        if auras_of(c, who) is None or rt is None or rt < cast_t + VERIFY_MARGIN_S:
            if now - cast_t > BUFF_BACKOFF_MAX_S:
                pend.pop(k)  # never read again (member gone): stop checking
            continue
        pend.pop(k)
        a = aura(c, who, spell)
        rem = a.get("remaining_sec") if a else None
        fresh = SEAL_FRESH_S if spell == SEAL else REFRESH_S  # a seal lasts only 30 s
        if a and (rem is None or rem > fresh):
            misses.pop(k, None)
            wait.pop(k, None)
            continue
        n = misses[k] = misses.get(k, 0) + 1
        w = min(BUFF_BACKOFF_MAX_S, BUFF_VERIFY_S * 2 ** (n - 1))
        wait[k] = now + w
        notes = m.setdefault("buff_not_landed", [])
        notes.append({"t": round(now, 2), "target": who, "spell": spell, "misses": n, "retry_in_s": w,
                      "remaining_sec": rem,
                      "text": f"{spell} -> {who}: accepted, not in its status (miss {n}"
                              f"{f', old one {rem} s left' if rem else ''}), retry in {w:.0f} s"})
        del notes[:-NOTES_KEEP]


# ---------- rescue Owenheal ----------
def rescue_target(c):
    """The mob hitting Owenheal nearest to it (sheep and gouged mobs left out), while Owenheal is alive."""
    h = c.members.get(HEALER)
    if not h or h["state"] != "alive":
        return None
    sleep = asleep(c)
    on = [x for x in c.mobs if x.get("pos") and x["id"] not in sleep
          and ((x.get("target") or {}).get("id") == h["id"] or x.get("attacking") == HEALER)]
    return min(on, key=lambda x: (dist(x["pos"], h["pos"]), x["id"])) if on else None


def healer_saves(c):
    """[(spell, Owenheal's id)]: Lay on Hands below LOH_HP, Blessing of Protection below BOP_HP (no Forbearance)."""
    h = c.members[HEALER]
    hp = h["hp_pct"] if h["hp_pct"] is not None else 100
    d = dist(c.my["pos"], h["pos"])
    out = []
    if hp < LOH_HP and d <= LOH_YD and top(c, LOH):
        out.append((top(c, LOH), h["id"]))
    forbearance = any(a.get("name") == FORBEARANCE for a in auras_of(c, HEALER) or [])
    if hp < BOP_HP and d <= BOP_YD and not forbearance and top(c, BOP):
        out.append((top(c, BOP), h["id"]))
    return out


def stun_opts(c, x):
    """Hammer of Justice on x within HOJ_YD when it is not stunned / gouged / a sheep; Judgement as its fallback while
    the seal is on (v1)."""
    d = dist(c.my["pos"], x["pos"])
    if d > HOJ_YD or x["id"] in c.marked("sheep", "gouge", "stun"):
        return []
    out = [(top(c, HOJ), x["id"])]
    if seal_on(c) and d <= JUDGE_YD:
        out.append((judge(c), x["id"]))
    return [(s, t) for s, t in out if s]


def r_save(c):
    """Owenheal's saves, then its own Divine Protection when its save is due (self_save_opts: his refused for sight /
    range would otherwise keep it waiting, review 2026-12-08; its Lay on Hands never: that is his), then the stun."""
    saves = healer_saves(c)
    if not saves:
        return None
    x = c.flags["rescue"]
    hp = c.members[HEALER]["hp_pct"]
    # only its Divine Protection rides along (it spends nothing Owenheal needs); Lay on Hands on itself stays out of
    # his cast: one refusal for sight must not hand his Lay on Hands to the paladin (follow-up review 2 item 1)
    own = [(s, t) for s, t in self_save_opts(c) if s.get("name") == DIVINE_PROTECTION]
    return cast(saves + own + stun_opts(c, x),
                f"save {HEALER} ({hp} %) from {x.get('name')}" + (" (then itself)" if own else ""))


def r_stun(c):
    x = c.flags["rescue"]
    opts = stun_opts(c, x)
    return cast(opts, f"stun {x.get('name')} on {HEALER}") if opts else None


def r_attack(c):
    x = c.flags["rescue"]
    return attack(x, f"rescue {HEALER} from") if attack_due(c, x) else None


def loh_cooling(c):
    """Lay on Hands cannot be cast now: not learnt, marked unavailable by a refusal, or accepted (or refused for its
    own cooldown) less than its spellbook cooldown ago (memory["loh_t"], learn; memory only: after a guard restart
    the first refusal starts it again, review 2026-12-08 item 2)."""
    s = c.spell(LOH)
    if not s or not c.ready(LOH):
        return True
    cd = float(s.get("cooldown_ms") or 0) / 1000.0 or LOH_COOLDOWN_DEFAULT_S
    return c.now - c.memory.get("loh_t", -1e9) < cd


def melee_on_me(c):
    """Mobs hitting the paladin in melee (its id their target, within MELEE_YD) that no stun / sheep / gouge holds:
    their hits would push a cast bar back."""
    held = c.marked("stun", "sheep", "gouge") | {k for k, until in ((c.memory.get("marks") or {}).get("stun") or {}).items()
                                                  if until > c.now}
    me = c.my["id"]
    return [x for x in c.mobs if x.get("pos") and (x.get("target") or {}).get("id") == me
            and dist(c.my["pos"], x["pos"]) <= MELEE_YD and x["id"] not in held]


def healer_bar(c):
    """Its own heal bar runs and it is on Owenheal (memory["bar_on"], learn)."""
    h = c.members.get(HEALER) or {}
    return casting(c) and h.get("id") is not None and c.memory.get("bar_on") == str(h["id"])


def track_rescue(c):
    """prepare: flags["rescue_still"] = Owenheal and the mob on him (flags["rescue"]) each moved less than
    shared.FOLLOW_STILL_YD since the sample of an earlier round (a second pass at the same time compares with that
    same earlier sample). A heal bar then holds: a walking Owenheal, the mob after him and the paladin's attack order
    after the mob would break it (review 2026-12-08 item 3)."""
    m, x, h = c.memory, c.flags.get("rescue"), c.members.get(HEALER) or {}
    cur = ({"t": c.now, "mob": x["id"], "mob_pos": x["pos"], "healer_pos": h["pos"]}
           if x and x.get("pos") and h.get("pos") else None)
    seen = m.get("rescue_seen")
    if seen and seen.get("t") == c.now:
        prev = m.get("rescue_prev")
    else:
        prev = m["rescue_prev"] = seen
    m["rescue_seen"] = cur
    c.flags["rescue_still"] = bool(cur and prev and prev["mob"] == cur["mob"]
                                  and dist(prev["mob_pos"], cur["mob_pos"]) < S.FOLLOW_STILL_YD
                                  and dist(prev["healer_pos"], cur["healer_pos"]) < S.FOLLOW_STILL_YD)


def r_heal_healer(c):
    """[heal_healer] (Supervisor for the user 2026-12-08: "Lay on Hands 冷却中或有 Forbearance 时，如果治疗血量低于
    50%，骑士蓝够、站得住（不在被打断的近战里或已经 Hammer of Justice 控住），就给治疗读 Holy Light（训练后有 Flash of
    Light 就优先用 Flash of Light）"; the rescue's run-in and Hammer of Justice stay before it): Owenheal below
    RESCUE_HEAL_HP, Lay on Hands cooling (loh_cooling) or Forbearance on him, within EMERGENCY_YD and without
    EMERGENCY_LOS_FAILS sight failures on him; the paladin not moving and no bar of its own running, Owenheal and
    his attacker standing since the last round (track_rescue), nothing hitting it in melee (melee_on_me);
    the mana paying the spell -> Flash of Light when learnt, else Holy Light (top rank), on his id. Else None."""
    h = c.members.get(HEALER) or {}
    hp = h.get("hp_pct")
    if hp is None or hp >= RESCUE_HEAL_HP or not h.get("id"):
        return None
    cooling = loh_cooling(c)
    if not cooling and not any(a.get("name") == FORBEARANCE for a in auras_of(c, HEALER) or []):
        return None  # Lay on Hands is there for the last 15 %
    if dist(c.my["pos"], h["pos"]) > EMERGENCY_YD or S.los_fails(c, h["id"]) >= EMERGENCY_LOS_FAILS:
        return None
    if moving(c) or casting(c) or not c.flags.get("rescue_still") or melee_on_me(c):
        return None  # walking, a bar running, Owenheal or his attacker on the move, or hit in melee itself
    _pct, cur = S.mana(c)
    spells = [s for s in (top(c, FLASH_OF_LIGHT), top(c, HOLY_LIGHT))
              if s and (cur is None or float(s.get("cost") or 0) <= float(cur))]
    if not spells:
        return None
    x = c.flags.get("rescue") or {}
    return cast([(s, h["id"]) for s in spells],
                f"heal {HEALER} {hp}% under {x.get('name')} "
                f"({'Lay on Hands cooling' if cooling else 'Forbearance on him'})")


# ---------- its own save (Supervisor for the user 2026-12-08) ----------
def breath_urgent(c):
    """Under water with SELF_SAVE_BREATH_S or less of breath left: surfacing goes first (Supervisor 2026-12-08)."""
    r = breath.reading(c)
    return bool(r and r.get("draining") and isinstance(r.get("left_s"), (int, float)) and
                r["left_s"] <= SELF_SAVE_BREATH_S)


def breath_acting(c):
    """A_breath (the next node) surfaces this round, not the rescue: under water with breath.WARN_S or less left, or
    from breath.IMPORTANT_S on when stuck under water or already surfacing (breath.due, W3 2026-12-09)."""
    return breath.due(c) is not None


def hp_falling(c):
    """Its own hp fell within the last HP_FALL_S (a ranged mob hits it): memory["hp_seen"] (track_hp, prepare)."""
    hp = c.my.get("hp_pct")
    return hp is not None and any(h > hp for t, h in c.memory.get("hp_seen") or [] if c.now - t <= HP_FALL_S)


def track_hp(c):
    """prepare: its own hp readings of the last HP_FALL_S + 1 s, one per time (a second pass adds none)."""
    hp, seen = c.my.get("hp_pct"), c.memory.setdefault("hp_seen", [])
    seen[:] = [x for x in seen if c.now - x[0] <= HP_FALL_S + 1.0 and x[0] != c.now]
    if hp is not None:
        seen.append([c.now, hp])


def being_hit(c):
    """Supervisor 2026-12-08: "有攻击者在 10 码以内，或者最近 2 秒内血量在下降（远程怪在打他）。30 码外只是盯着他的不算":
    a mob that targets it or is in its status attackers within HIT_YD, or its hp falling (hp_falling)."""
    me = c.me or {}
    ids = {str(a.get("id")) for a in me.get("attackers") or [] if isinstance(a, dict) and a.get("id") is not None}
    for a in me.get("attackers") or []:   # the record gives each one's distance (one nobody's look sees too)
        d = a.get("distance") if isinstance(a, dict) else None
        if isinstance(d, (int, float)) and not isinstance(d, bool) and d <= HIT_YD:
            return True
    for x in c.mobs:
        on = (x.get("target") or {}).get("id") == c.my["id"] or str(x.get("id")) in ids
        if on and x.get("pos") and dist(c.my["pos"], x["pos"]) <= HIT_YD:
            return True
    return hp_falling(c)


def in_danger(c):
    """Its own hp below SELF_SAVE_HP now or in shared.DANGER_AHEAD_S at its loss rate (the emergency heal's line,
    shared.dangers; Supervisor 2026-12-08)."""
    return any(q["role"] == "self" and min(q["hp"], q["ahead"]) < SELF_SAVE_HP for q in S.dangers(c))


def r_self_save(c):
    """[self_save] Supervisor 2026-12-08: "撤退中（或者任何时候被打），骑士血量低于 20%，先放 Divine Protection；没有或者
    冷却中，就对自己放 Lay on Hands（有 Forbearance 时不放）。都是瞬发，不耽误走路。"; then (msg_67d193f88234): hit = an
    attacker within 10 yd or its hp falling, the line now or in 3 s at its loss rate. In danger (in_danger) and hit
    (being_hit) or the party retreats; no Forbearance on itself and not within FORBEARANCE_S of its own Divine
    Protection -> Divine Protection (range 0, no target) with Lay on Hands on its own id as the fallback, only the ones
    known and ready. Else None."""
    opts = self_save_opts(c)
    if breath_acting(c) and c.flags.get("rescue") is not None and healer_saves(c):
        # surfacing, Owenheal needs his saves too: only its Divine Protection; his Lay on Hands waits for the rescue
        # once it is up (follow-up review 3 item 1, the same reason as save_healer's cast)
        opts = [(s, t) for s, t in opts if s.get("name") == DIVINE_PROTECTION]
    hp = c.my.get("hp_pct")
    return cast(opts, f"save itself at {hp}%") if opts else None


def self_save_opts(c):
    """[(spell, target)] of its own save now (r_self_save's conditions), else []: Divine Protection, then Lay on Hands
    on its own id. Also the tail of save_healer's cast (review 2026-12-08 follow-up 1: Owenheal's saves refused for
    sight or range every round must not keep its own save waiting)."""
    if not in_danger(c):
        return []
    if not (S.retreat_on(c) or being_hit(c)):
        return []
    if any(a.get("name") == FORBEARANCE for a in auras_of(c, SELF) or []) \
            or c.now < c.memory.get("forbearance_until", 0.0):
        return []
    return [(s, t) for s, t in ((top(c, DIVINE_PROTECTION), None), (top(c, LOH), c.my["id"])) if s]


def self_save_now(c):
    """The self_save rule's condition (it is the tree's first node): not while surfacing is urgent (breath_urgent;
    above that the surface move goes out in the same round as the second action, or the next one); in a retreat, a
    travel hold or while A_breath surfaces always (the rescue cannot run there); otherwise only while Owenheal needs
    none of its saves (review 2026-12-08 1: both in danger, Lay on Hands goes to Owenheal first, the user's rescue-first
    rule; once his saves are spent or cooling, healer_saves is empty). While his saves are only refused (sight, range)
    its own Divine Protection rides in save_healer's cast; with Divine Protection cooling it waits (its own Lay on Hands
    is his), as long as healer_saves offers him one. Stunned in a retreat with the switch retreat_rooted on
    (shared.stunned_in_retreat): not now (review-retreat-rooted item 5), at once when the stun ends."""
    if breath_urgent(c):
        return False
    if S.stunned_in_retreat(c):
        return False  # stunned (switch retreat_rooted): the cast would be refused; the rooted group sends nothing
    # in a retreat, a travel hold or while A_breath surfaces (breath_acting: WARN_S of breath or less, IMPORTANT_S when
    # stuck under water or already surfacing) the rescue group never runs:
    # nothing to yield to (follow-up reviews 2 / 2-2)
    return S.retreat_on(c) or S.travel_hold(c) or breath_acting(c) or \
        not (c.flags.get("rescue") is not None and healer_saves(c))


SELF_SAVE = Rule("self_save", self_save_now, S.no_cast_in_gcd(r_self_save, hold=False))


# ---------- emergency heal (Supervisor for the user 2026-12-08, skills audit L1) ----------
def casting(c):
    """Its own cast bar runs (learn: an accepted Holy Light / Flash of Light, shared.learn_common's busy_until)."""
    return c.now < c.memory.get("busy_until", 0.0)


def healer_cannot_help(c, p):
    """Why Owenheal cannot heal p, or None: not alive here (dead, ghost, away, unreadable), mana below HEALER_OOM_PCT,
    or p farther than HEALER_REACH_YD from it."""
    h = c.members.get(HEALER) or {}
    if h.get("state") != "alive":
        return f"{HEALER} {h.get('state') or 'missing'}"
    mp = h.get("power_pct")
    if h.get("power_type") == "mana" and isinstance(mp, (int, float)) and not isinstance(mp, bool) and mp < HEALER_OOM_PCT:
        return f"{HEALER} mana {mp}%"
    d = dist(h.get("pos"), p["pos"])
    if d > HEALER_REACH_YD:
        return f"{HEALER} {d:.0f} yd from him"
    return None


def emergency_target(c):
    """prepare: whom to heal, or None. The first of shared.dangers (below 20 % now or in 3 s; main -> self -> others)
    within EMERGENCY_YD of the paladin, without EMERGENCY_LOS_FAILS sight failures on him in 8 s, whom Owenheal cannot
    help (healer_cannot_help) -> that person's dict plus "why"."""
    for p in S.dangers(c):
        if p["dist"] > EMERGENCY_YD or (p["role"] != "self" and S.los_fails(c, p["id"]) >= EMERGENCY_LOS_FAILS):
            continue
        why = healer_cannot_help(c, p)
        if why:
            return dict(p, why=why)
    return None


def moving(c):
    """Moving, so a cast bar would break: it moved shared.FOLLOW_STILL_YD or more within the last STILL_S (sampled in
    prepare every pass), or its attack order, sent less than ATTACK_RESEND_S ago, is on a mob out of melee (the
    server walks it there; later its own position tells: a chase that stopped is no walk, review 2026-12-08)."""
    m = c.memory
    if c.now - S.still_since(c) < STILL_S:
        return True
    x = S.mob(c, m.get("attacking"))
    return bool(x and x.get("pos") and dist(c.my["pos"], x["pos"]) > MELEE_YD
                and c.now - m.get("attack_t", -1e9) < ATTACK_RESEND_S)


def r_heal(c):
    """The emergency heal: Flash of Light when learnt (1.5 s), else Holy Light (top rank, 2.5 s), the other as its
    fallback, on his id (its own id on itself: range 40). Moving: None (the rules below go on)."""
    p = c.flags.get("emergency")
    if not p or moving(c):
        return None
    spells = [s for s in (top(c, FLASH_OF_LIGHT), top(c, HOLY_LIGHT)) if s]
    if not spells:
        return None
    return cast([(s, p["id"]) for s in spells],
                f"emergency heal {p['name']} {p['hp']}% (3 s: {p['ahead']:.0f}%): {p['why']}")


# ---------- buffs ----------
def buff_needs(c):
    """[(member, spell, target id or None, why)] in BUFF_ORDER. why: missing / expiring, or skip_not_read / skip_dead /
    skip_out_of_range (then no target). A buff on with more than REFRESH_S left, or permanent, is not listed."""
    out = []
    for name in BUFF_ORDER:
        wanted = ([AURA] if name == SELF else []) + [BLESSING_FOR[name]]
        info = c.members.get(name) or {}
        for sp in wanted:
            if not c.spell(sp):
                continue
            if auras_of(c, name) is None:
                out.append((name, sp, None, "skip_not_read"))
                continue
            a = aura(c, name, sp)
            if a:
                left = left_s(c, name, a)
                if left is None or left > REFRESH_S:
                    continue
            if info.get("state") != "alive":
                out.append((name, sp, None, "skip_dead"))
                continue
            if name != SELF and dist(info.get("pos"), c.my["pos"]) > BUFF_RANGE_YD:
                out.append((name, sp, None, "skip_out_of_range"))
                continue
            tid = None if sp == AURA else (c.my["id"] if name == SELF else info.get("id"))
            out.append((name, sp, tid, "expiring" if a else "missing"))
    return out


def r_buffs(c):
    pct, _ = S.mana(c)
    if pct is not None and pct < BUFF_MIN_MANA_PCT:
        return None
    m, now = c.memory, c.now
    needs = buff_needs(c)
    c.flags["buff_needs"] = needs
    skip = {k for k, t in (m.get("buff_skip") or {}).items() if t > now}
    waiting = {k for k, t in (m.get("buff_wait") or {}).items() if t > now}
    todo = [n for n in needs if n[3] in ("missing", "expiring") and (n[2] is None or str(n[2]) not in skip)
            and key_of(n[0], n[1]) not in waiting and c.ready(n[1])]
    if not todo:
        return None
    name, sp, _tid, why = todo[0]
    miss = (m.get("buff_misses") or {}).get(key_of(name, sp))
    text = f"buff {sp} -> {name} ({why}{f', did not land {miss}x before' if miss else ''})"
    if len(todo) > 1:
        text += f"; then {', '.join(f'{n}:{s}' for n, s, _, _ in todo[1:])}"
    return cast([(c.spell(s), t) for _, s, t, _ in todo], text)


# ---------- assist the main ----------
def assist_target(c):
    """-> (mob or None, hold reason or None). The main's target while it fights the party (no sheep / gouged mob);
    Owenlight is the main: its own pick (its current target while it fights, else the mob on Owenheal, else the
    nearest fighting the party), at once. The tank: hold until the mob targets the tank and has been its target
    ASSIST_HOLD_S, counted once per mob."""
    main, sleep = c.main, asleep(c)
    if not main:
        return None, "no_main"
    if main["name"] == SELF:
        if c.memory.get("attacking"):
            c.memory["own_target"] = c.memory["attacking"]   # v1: its current target is the one it attacks
        x = S.own_pick(c, skip=sleep)
        return (x, None) if x else (None, "idle")
    x = S.mob(c, S.target_of(c, main["name"]))
    if not x or not x.get("attacking") or x["id"] in sleep or not x.get("pos"):
        return None, "idle"
    if main["name"] == TANK:
        on_tank = (x.get("target") or {}).get("id") == main["id"]
        if S.threat_wait(c, x["id"], ASSIST_HOLD_S, on_tank) > 0:  # once per mob: later it may turn to anyone
            return x, "wait_threat"
    return x, None


def assist_prepare(c):
    c.flags["tgt"], c.flags["tgt_hold"] = assist_target(c)


def a_attack(c):
    x = c.flags["tgt"]
    return attack(x, f"assist {c.main['name']}:") if attack_due(c, x) else None


def a_seal(c):
    s = top(c, SEAL)
    if not s or seal_on(c) or c.memory.get("buff_wait", {}).get(key_of(SELF, SEAL), 0.0) > c.now:
        return None
    return cast([(s, None)], "seal up")


def judge(c):
    """Judgement's spellbook entry when it may be cast: ready, and its cooldown + JUDGE_MARGIN_S past the last one."""
    s = top(c, JUDGE)
    if not s:
        return None
    cd = float(s.get("cooldown_ms") or 0) / 1000.0
    return s if c.now - c.memory.get("judged_t", -1e9) >= cd + JUDGE_MARGIN_S else None


def a_judgement(c):
    x, s = c.flags["tgt"], judge(c)
    if not s or not seal_on(c) or dist(c.my["pos"], x["pos"]) > JUDGE_YD:
        return None
    return cast([(s, x["id"])], f"judgement {x.get('name')}")


TREE = Group(
    "Owenlight",
    SELF_SAVE,    # its own save first (2026-12-08): instant; urgent surfacing (10 s of breath) still goes first
    breath.RULE,  # under water and about to drown: surface first (all five guards, 2026-12-05)
    S.retreat_group(rooted=(S.HIT_BACK,)),  # the party retreats (module 2 decides, user 2026-12-06): walk the way
                                            # back, no attack; rooted: hit back the nearest mob on it, a stun:
                                            # nothing (Supervisor 2026-12-08, msg_1f58903c6869)
    # travelling, hold fire (module 2 judges it, user 2026-12-06): no attack, buffs (instants) go on; a running
    # emergency heal's cast bar is not broken by a buff (2026-12-08)
    S.travel_group(Rule("casting", casting, lambda c: HOLD),
                   Rule("buffs", lambda c: not gcd(c), r_buffs)),
    Rule("drop_controlled", lambda c: c.memory.get("attacking") in asleep(c),
         lambda c: {"do": "stop_attack", "why": f"target {c.memory.get('attacking')} is a sheep / gouged"}),
    Rule("stop_chase", lambda c: True, S.b_stop_chase),
    Group("rescue",
          Rule("save_healer", lambda c: not gcd(c), r_save),
          Rule("casting", healer_bar, lambda c: HOLD),   # its heal bar on Owenheal: only the saves above break it
          Rule("hammer_of_justice", lambda c: not gcd(c), r_stun),
          Rule("attack", lambda c: True, r_attack),
          Rule("heal_healer", lambda c: True, S.no_cast_in_gcd(r_heal_healer)),   # 2026-12-08, review item 5
          Rule("hold", lambda c: True, lambda c: HOLD),
          when=lambda c: c.flags.get("rescue") is not None),
    # someone in danger whom Owenheal cannot help (Supervisor for the user 2026-12-08, skills audit L1): heal him;
    # while the cast bar runs nothing below may act (a buff, a seal or an attack's walk would break it)
    Group("emergency_heal",
          Rule("casting", casting, lambda c: HOLD),
          Rule("heal", lambda c: True, S.no_cast_in_gcd(r_heal)),
          when=lambda c: casting(c) or c.flags.get("emergency") is not None),
    # Owenfrost hands it water out of combat (2026-12-08): the trade takes the rounds, no buffs meanwhile
    H.take_group(when=lambda c: not c.flags.get("fight")),
    farfollow.GROUP,  # out of combat > 40 yd from the main, loot+ idle: walk to him (commander 2026-12-13 msg_89a4076ab030)
    Rule("buffs", lambda c: not gcd(c), r_buffs),
    Group("assist",
          Rule("idle", lambda c: c.flags.get("tgt") is None, lambda c: HOLD),
          Rule("wait_threat", lambda c: c.flags.get("tgt_hold") == "wait_threat", lambda c: HOLD),
          Rule("attack", lambda c: True, a_attack),
          Rule("seal", lambda c: not gcd(c), a_seal),
          Rule("judgement", lambda c: not gcd(c), a_judgement),
          Rule("hold", lambda c: True, lambda c: HOLD),
          prepare=assist_prepare),
    prepare=prepare,
)
