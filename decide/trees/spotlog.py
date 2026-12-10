"""Safe-positioning log (user 2026-12-04: "所有角色的安全站位的日志，都要打印出来，方便复盘也验证").

Every safe-spot decision of every guard becomes one line of its log, logs/decide_<member>.jsonl, {"spot": event, ...}:
  pick     a spot was chosen: the rule, why (trigger: who hits it, a cast at it, a ground area, its hp), from / to, the
           walk, where the point came from (source, see below), the anchor and its distance from the spot, the nearest mob
           fighting the party from the spot, and the candidates: how many points were looked at, how many qualified,
           and why the others were dropped. The same spot again (a re-send) is not logged twice.
  none     no spot qualified: trigger, candidates, what it does instead (fallback). Again only when the reasons change
           or after NONE_EVERY_S.
  arrived  the tracked spot was reached ("arrived"), or the walk gave up ("stuck", "timeout" after WALK_MAX_S): after
           how long, who still hits it, hp, the anchor's distance and whether it sees the anchor.
  check    CHECK_S after "arrived": the same facts again, so a review can tell whether the spot helped.
  void     a spot was dropped (no sight to the anchor, walk stuck): the next pick takes another one.
  away     the walk goes AWAY from its spot: AWAY_YD farther than the closest it got (live 2026-12-04 17:43:52: the
           healer's computed line-of-sight spot was off the navmesh, path_plan "partial", and the server walked it 37 yd
           west, 25 yd past the tank, toward the nearest reachable point); once per spot. Another map or a jump of
           more than JUMP_YD in one round ends the spot instead (why "map changed" / "teleported").
  end      the tracked spot is over without arriving: the fight ended, or the character now walks elsewhere / not at
           all (another rule's walk, a stop to cast, a refused move), or a travel hold took over (the mage's walk-off,
           end()); why says which.
  resume   a rule walks on to a spot it chose before (the healer's safe spot after a line-of-sight walk): tracked
           again, no new pick line.
  follow   no walk point picked: the healer goes after the person it cannot see (user 2026-12-05 "看不到人，就跟随";
           rules C2_danger/los and C4_heal/los): whom, why, how far, the trigger. Since 2026-12-10 (Supervisor
           msg_e36503f2ceac A) a walk to where he stands, re-sent as he moves: how "walk", to (his position); before,
           the server follow on him (no how).
  follow_end  that follow is over: why (sees him, close, timeout, refused, broken by another walk, gone, fight over,
           switch to someone else), after how long, how far he is, whether its look shows him; how "walk" as above.
  log_error  one of these functions failed: the error, and the tracking is dropped. The log never changes a
           decision (review-spotlog-20261204.md item 1): every entry is guarded and track() runs last in prepare.

Which rules: the safe spots, Owenheal C3_safe_spot, Owenfrost C2_survive and C3_walk_off, Owenblade C4_threat (to the
tank); and the other positioning walks that pick a point: Owenheal C2_danger/approach, C4_heal/approach (to reach the
one it heals; to see him it follows him since 2026-12-05, walking to where he stands since 2026-12-10: follow / follow_end lines), Owenfrost C4_los, C4_step_in, C3_rescue/step_in and
C5_wand/step_in (to see / reach its target; the last one into wand range with no mana for a spell, 2026-12-08). Owentank and Owenlight never pick a point (they only attack; the server walks them into melee).
Every point is a real one (decide/trees/realspots.py): source "own" (its own trail), "trail" (another member's
trail), "member" (where a member stands); candidates["picked"] names whose point, the n-th of that trail. The trees call pick / none / void in the rule and track() in prepare (after
walk_state); the runner writes ctx.flags["spot_log"] after the pass (decide/runner.py)."""
from .shared import (ARRIVE_YD, MOVE_SAME_YD, TICK_SLACK_S, WALK_MAX_S, controlled, dist, mob_spots, stuck_on)

CHECK_S = 3.0
NONE_EVERY_S = 5.0
AWAY_YD = 5.0
JUMP_YD = 60.0       # moved this far between two rounds: a teleport (instance portal, hearthstone), not a walk
TRACK = "spot_track"


def _r(v):
    return None if v is None or v == float("inf") else round(v, 1)


def _p(pos):
    return [round(float(v), 1) for v in pos[:3] if v is not None] if pos else None


def emit(c, event, **kw):
    c.flags.setdefault("spot_log", []).append({"spot": event, **kw})


def _guarded(fn):
    """A spotlog entry point: an exception becomes a log_error line and drops the tracking; never raises."""
    def wrapped(c, *args, **kw):
        try:
            return fn(c, *args, **kw)
        except Exception as e:  # noqa: BLE001  the positioning log must never change a decision
            try:
                c.memory.pop(TRACK, None)
                emit(c, "log_error", where=fn.__name__, error=f"{type(e).__name__}: {str(e)[:160]}")
            except Exception:  # noqa: BLE001
                pass
            return None
    wrapped.__name__, wrapped.__doc__ = fn.__name__, fn.__doc__
    return wrapped


# ---------- facts ----------
def mob_name(c, mid):
    x = next((m for m in c.mobs if m.get("id") == mid), None)
    if x:
        return x.get("name")
    a = next((a for a in c.me.get("attackers") or [] if str(a.get("id")) == mid), None)
    return (a or {}).get("name")


def hitters(c):
    """[{"id", "name"}] of the mobs attacking this character (its status attackers, any mob whose target it is),
    crowd-controlled and dead ones left out."""
    me = c.my.get("id")
    ids = {str(a.get("id")) for a in c.me.get("attackers") or [] if a.get("id") is not None}
    ids |= {x["id"] for x in c.mobs if (x.get("target") or {}).get("id") == me}
    ids -= set(controlled(c)) | set(c.flags.get("dead") or ())
    return [{"id": i, "name": mob_name(c, i)} for i in sorted(ids)]


def casting_at(c):
    me = c.my.get("id")
    return [{"id": x["id"], "name": x.get("name"), "spell": x["cast"].get("name")} for x in c.mobs
            if (x.get("cast") or {}).get("target") and x["cast"]["target"].get("id") == me]


def trigger(c):
    out = {"hit_by": hitters(c), "hp": c.my.get("hp_pct")}
    ca = casting_at(c)
    if ca:
        out["cast_at_me"] = ca
    if c.me.get("hostile_aoe"):
        out["ground_aoe"] = True
    return out


def member_pos(c, name):
    return (c.members.get(name) or {}).get("pos") if name else None


def sees(c, name):
    """Does this character's own look show `name` (line of sight)? None when the record does not say."""
    sb = (c.collected.get(name) or {}).get("seen_by")
    return None if sb is None else c.name in sb


def nearest_fight_mob(c, pos):
    fight, _ = mob_spots(c)
    best = min(fight, key=lambda f: dist(pos, f[1]), default=None)
    return {"id": best[0], "name": mob_name(c, best[0]), "yd": _r(dist(pos, best[1]))} if best else None


def state(c, anchor):
    out = {"hit_by": hitters(c), "hp": c.my.get("hp_pct")}
    if anchor:
        apos = member_pos(c, anchor)
        out["anchor"] = {"name": anchor, "yd": _r(dist(c.my["pos"], apos)) if apos else None, "sees": sees(c, anchor)}
    mob = nearest_fight_mob(c, c.my["pos"])
    if mob:
        out["nearest_fight_mob"] = mob
    return out


def candidates(looked, ok, dropped, **extra):
    """The candidate counts of a pick / none line: {"looked", "ok", "dropped": {reason: n}, ...}."""
    return {"looked": looked, "ok": ok, "dropped": dict(dropped), **extra}


def mob_ref(c, x, to):
    """A mob as the thing a spot is chosen for: id, name, its distance from the spot."""
    return {"id": x.get("id"), "name": x.get("name"), "yd_from_spot": _r(dist(to, x.get("pos")))}


# ---------- events ----------
@_guarded
def pick(c, rule, to, source, anchor=None, why=None, cands=None, **extra):
    """A spot chosen by `rule`; starts tracking it (arrived / check). The same spot again is not logged."""
    tr = c.memory.get(TRACK)
    if tr and tr["rule"] == rule and not tr["done"] and dist(tr["to"], to) <= MOVE_SAME_YD:
        return
    here = c.my["pos"]
    rec = {"rule": rule, "why": why, "trigger": trigger(c), "from": _p(here), "to": _p(to),
           "walk_yd": _r(dist(here, to)), "source": source}
    if anchor:
        apos = member_pos(c, anchor)
        rec["anchor"] = {"name": anchor, "yd_from_spot": _r(dist(to, apos)) if apos else None,
                         "yd_now": _r(dist(here, apos)) if apos else None}
    mob = nearest_fight_mob(c, to)
    if mob:
        rec["nearest_fight_mob"] = mob
    if cands is not None:
        rec["candidates"] = cands
    rec.update(extra)
    if tr and not tr["done"]:
        rec["replaces"] = {"rule": tr["rule"], "to": _p(tr["to"]), "after_s": _r(c.now - tr["t0"]),
                           "arrived": tr["arrived_t"] is not None}
    emit(c, "pick", **rec)
    c.memory[TRACK] = {"rule": rule, "to": list(to), "t0": c.now, "anchor": anchor, "arrived_t": None, "done": False,
                       "best": dist(here, to), "away": False, "map": c.my.get("map"), "last": list(here)}


@_guarded
def none(c, rule, cands=None, fallback=None, why=None, **extra):
    """No spot qualified for `rule`; logged again only when the drop reasons or the fallback change, or after
    NONE_EVERY_S."""
    sig = "|".join([rule, str(fallback), ",".join(sorted(((cands or {}).get("dropped") or {}).keys()))])
    last = c.memory.get("spot_none") or {}
    if last.get("sig") == sig and c.now - last.get("t", -1e9) < NONE_EVERY_S - TICK_SLACK_S:
        return
    c.memory["spot_none"] = {"sig": sig, "t": c.now}
    emit(c, "none", rule=rule, why=why, trigger=trigger(c), at=_p(c.my["pos"]), candidates=cands,
         fallback=fallback, **extra)


@_guarded
def void(c, rule, to, why):
    """A spot dropped: the next pick will not take it."""
    emit(c, "void", rule=rule, to=_p(to), why=why, at=_p(c.my["pos"]))


@_guarded
def resume(c, rule, to, anchor=None):
    """`rule` walks on to a spot it picked before: track it again (one short line) unless it is the tracked one."""
    tr = c.memory.get(TRACK)
    if tr and tr["rule"] == rule and not tr["done"] and dist(tr["to"], to) <= MOVE_SAME_YD:
        return
    here = c.my["pos"]
    if tr and not tr["done"]:  # the spot it replaces gets its closing line (review-real-points: none before)
        emit(c, "end", rule=tr["rule"], to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]),
             arrived=tr["arrived_t"] is not None, why="replaced", at=_p(here))
    emit(c, "resume", rule=rule, to=_p(to), at=_p(here), gap_yd=_r(dist(here, to)))
    c.memory[TRACK] = {"rule": rule, "to": list(to), "t0": c.now, "anchor": anchor, "arrived_t": None, "done": False,
                       "best": dist(here, to), "away": False, "map": c.my.get("map"), "last": list(here)}


@_guarded
def end(c, rule, to, why):
    """`rule` gave up its tracked spot before reaching it in a way track() cannot see (the mage's walk-off taken over
    by a travel hold, whose follow leaves memory["move"] as it was): one "end" line, the tracking is over."""
    tr = c.memory.get(TRACK)
    if not tr or tr["done"] or tr["rule"] != rule or tr["arrived_t"] is not None or dist(tr["to"], to) > MOVE_SAME_YD:
        return
    tr["done"] = True
    here = c.my.get("pos")
    emit(c, "end", rule=rule, to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]), arrived=False, why=why, at=_p(here),
         gap_yd=_r(dist(here, tr["to"])))


@_guarded
def follow(c, rule, target, why, yd, **extra):
    """`rule` goes after `target` instead of walking to a point it picked (the healer out of his sight): since
    2026-12-10 a walk to where he stands, how="walk" and to (his position it walks to); before, the server follow."""
    emit(c, "follow", rule=rule, target=target, why=why, at=_p(c.my.get("pos")), yd=_r(yd), trigger=trigger(c),
         **{k: (_p(v) if k == "to" else v) for k, v in extra.items()})


@_guarded
def follow_end(c, rule, target, why, after_s, yd=None, sees_him=None, **extra):
    """That follow is over: why, after how long, how far he is now, whether its own look shows him (how="walk": the
    walk to him)."""
    emit(c, "follow_end", rule=rule, target=target, why=why, after_s=_r(after_s), yd=_r(yd), sees=sees_him,
         at=_p(c.my.get("pos")), hp=c.my.get("hp_pct"), **extra)


@_guarded
def track(c, ended=False):
    """Every pass, LAST in the tree's prepare (after walk_state and learn): "arrived" once at the tracked spot (or the
    walk gave up), "check" CHECK_S later; "end" when the fight ended first, or when the walk going on (memory["move"],
    learnt from the last action) no longer heads for the tracked spot (review item 2: another rule's walk, a stop to
    cast, a refused move); only then "away" (walking away from it while still heading there)."""
    tr = c.memory.get(TRACK)
    if not tr or tr["done"]:
        return
    if ended:
        tr["done"] = True
        emit(c, "end", rule=tr["rule"], to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]),
             arrived=tr["arrived_t"] is not None, why="fight over")
        return
    here = c.my.get("pos")
    if not here:
        return
    last, tr["last"] = tr.get("last"), list(here)
    if tr.get("map") != c.my.get("map") or (last and dist(last, here) > JUMP_YD):
        tr["done"] = True  # another map or a teleport (live 18:45:35: into the instance), not a walk going away
        emit(c, "end", rule=tr["rule"], to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]),
             arrived=tr["arrived_t"] is not None,
             why="map changed" if tr.get("map") != c.my.get("map") else "teleported", at=_p(here))
        return
    if tr["arrived_t"] is None:
        gap = dist(here, tr["to"])
        done = c.memory.get("move_done") or {}
        ended = (done.get("why") if done.get("t", -1e9) > tr["t0"] and done.get("to") is not None
                 and dist(done["to"], tr["to"]) <= MOVE_SAME_YD else None)  # walk_state judged that walk over
        how = ("arrived" if gap <= ARRIVE_YD or ended == "arrived" else "stuck" if stuck_on(c, tr["to"])
               else "timeout" if c.now - tr["t0"] > WALK_MAX_S or ended == "timeout" else None)
        if how:
            tr["arrived_t"] = c.now
            emit(c, "arrived", rule=tr["rule"], how=how, to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]),
                 gap_yd=_r(gap), **state(c, tr["anchor"]))
            return
        mv = c.memory.get("move")
        # a later round than the pick (prepare runs before the rules, so memory["move"] has learnt the pick round's
        # action by now)
        if c.now > tr["t0"] and (mv is None or dist(mv["to"], tr["to"]) > MOVE_SAME_YD):
            tr["done"] = True
            emit(c, "end", rule=tr["rule"], to=_p(tr["to"]), after_s=_r(c.now - tr["t0"]), arrived=False,
                 why="walking elsewhere" if mv else "not walking there any more", at=_p(here), gap_yd=_r(gap))
            return
        best = min(tr.get("best", gap), gap)
        tr["best"] = best
        if not tr.get("away") and gap > best + AWAY_YD:
            tr["away"] = True
            emit(c, "away", rule=tr["rule"], to=_p(tr["to"]), at=_p(here), gap_yd=_r(gap), closest_yd=_r(best),
                 after_s=_r(c.now - tr["t0"]), **state(c, tr["anchor"]))
        return
    if c.now - tr["arrived_t"] >= CHECK_S - TICK_SLACK_S:
        tr["done"] = True
        emit(c, "check", rule=tr["rule"], to=_p(tr["to"]), after_arrival_s=_r(c.now - tr["arrived_t"]),
             **state(c, tr["anchor"]))
