"""Under water: watch the breath bar and surface before drowning, in all five guards (user 2026-12-05: "guard中，增加
是否在水下的监控，如果是，并且快要溺水死亡，主动浮出水面，否则，不做操作，无法呼吸时，从正常提示，到重要提示，到警告，三阶段
输出日志"; ontology rule surface-before-drowning:v1).

Data: the collector reads the status fields swimming and breath (every status_s): the member's collected `swimming`
(in water) and `breath` ({remaining_sec, max_sec, state "draining" / "recovering"}; None while the bar is not shown,
i.e. it breathes). While the bar drains, the seconds left are counted down by the age of that status (status_age_s
plus the time since its collector round): a status read 2 s ago with 25 s left counts 23 s. A status older than
STALE_S (or never read) is not used at all: no stage change, no surfacing, no "ok"; the episode is kept.

The rule A_breath is the first node of every tree (the paladin's self_save goes before it, never with 10 s of breath
or less: Supervisor 2026-12-08). It decides only at stage 3:
  stage 1  notice     提示  the bar drains: under water, no air, more than IMPORTANT_S left   -> nothing
  stage 2  important  重要  IMPORTANT_S (30 s) or less left                                    -> nothing
  stage 3  warning    警告  WARN_S (20 s) or less left: about to drown                         -> surface
Stages 1 and 2 change nothing (user "否则，不做操作"): the tree decides as usual.

Surfacing (stage 3 while the bar drains):
  - "up": move_to its own x, y with z + UP_YD. The game server's tool documentation gives this as the way up for air
    ("move_to your own x, y with a z well above the surface (z + 30 is fine)"). It is the one computed walk point of
    the guards (realspots.py: walk only to real points): straight up from where the character is.
  - "air": the last point where it could breathe (memory["breath_air"]: where it really was while the bar did not
    drain) when "up" was refused or it rose less than RISE_MIN_YD in RESEND_S (a ceiling, a cave); then "up" again
    when that made no progress either, and so on, each change logged. No such point (a guard started under water):
    "up" again. Progress is judged only on a status read RESEND_S after the send (an older one may still say
    "draining" although it is up already); before that the same way is sent again.
  - the move is sent again every RESEND_S; the rounds between HOLD: nothing else is sent (a cast bar stops the swim,
    a follow or an attack would pull it back down).
  Once the bar no longer drains (it surfaced: "recovering", or the bar is gone) the tree decides as usual again.

Log, logs/decide_<member>.jsonl, {"breath": event, ...} (decide/runner.py writes ctx.flags["breath_log"] after the
pass; console key kind 「呼吸」):
  notice / important / warning  the stage is reached (a skipped stage is not logged; a stage going down, a potion or
            buff lengthening the bar, is logged too, with "from"); the warning again every WARN_EVERY_S while the bar
            still drains, with how far it rose. Each: seconds left, the bar's length, the status age, how long since
            this guard saw the bar start draining, where it is.
  surface   the way up chosen or changed (first try, refused, no progress): how, from, to.
  ok        it breathes again: how long it had no air, the lowest seconds left, whether it surfaced, how far it rose.
  log_error a log line failed; never changes the decision."""
from decide.tree import HOLD, Rule
from .shared import ARRIVE_YD, TICK_SLACK_S, dist

IMPORTANT_S = 30.0
WARN_S = 20.0
WARN_EVERY_S = 5.0
UP_YD = 30.0
RESEND_S = 3.0
RISE_MIN_YD = 1.0
STALE_S = 10.0
LEVEL = {1: ("notice", "提示"), 2: ("important", "重要"), 3: ("warning", "警告")}
EPISODE, AIR = "breath", "breath_air"     # memory keys


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _p(pos):
    return [round(float(v), 1) for v in pos[:3] if v is not None] if pos else None


def _z(pos):
    return float(pos[2]) if pos and len(pos) > 2 and _num(pos[2]) else None


def stage_of(left_s):
    if left_s <= WARN_S:
        return 3
    if left_s <= IMPORTANT_S:
        return 2
    return 1


def reading(c):
    """The breath bar now: {"left_s", "raw_s", "max_s", "draining", "swimming", "age_s", "read_t"} (read_t: about when
    the status was read); None when the bar is not shown (it breathes); {"stale": True, "age_s"} when the status is
    older than STALE_S or was never read."""
    me = c.me
    age = me.get("status_age_s")
    if not _num(age):
        return {"stale": True, "age_s": None}
    src = (c.info.get("source") or {}).get("ts")
    age_s = float(age) + (max(0.0, c.now - float(src)) if _num(src) else 0.0)
    if age_s > STALE_S:
        return {"stale": True, "age_s": round(age_s, 1)}
    b = me.get("breath")
    if not isinstance(b, dict) or not _num(b.get("remaining_sec")):
        return None
    raw = float(b["remaining_sec"])
    draining = b.get("state") == "draining"
    return {"left_s": round(max(0.0, raw - age_s) if draining else raw, 1), "raw_s": raw,
            "max_s": b.get("max_sec"), "draining": draining, "swimming": me.get("swimming"),
            "age_s": round(age_s, 1), "read_t": c.now - age_s}


def log(c, event, build=dict):
    """One {"breath": event, ...} line; build() gives the rest. Never raises: a failure becomes a log_error line."""
    try:
        c.flags.setdefault("breath_log", []).append({"breath": event, **build()})
    except Exception as e:  # noqa: BLE001  the log must never change a decision
        try:
            c.flags.setdefault("breath_log", []).append(
                {"breath": "log_error", "event": event, "error": f"{type(e).__name__}: {str(e)[:160]}"})
        except Exception:  # noqa: BLE001
            pass


def _facts(c, r, ep):
    """What every stage line carries."""
    return {"left_s": r["left_s"], "max_s": r["max_s"], "age_s": r["age_s"], "swimming": r["swimming"],
            "no_air_s": round(c.now - ep["since"], 1), "at": _p(c.my.get("pos"))}


def _risen(pos, ep):
    z = _z(pos)
    return round(z - ep["surface_z"], 1) if z is not None and ep.get("surface_z") is not None else None


def rule(c):
    """A_breath: None (the tree goes on) unless the character is about to drown; then the surfacing move or HOLD."""
    m = c.memory
    r = reading(c)
    if r is not None and r.get("stale"):
        return None   # nothing known about its air now; the episode is kept
    pos = c.my.get("pos")
    ep = m.get(EPISODE)
    if r is None or not r["draining"]:
        if pos:
            m[AIR] = {"pos": [round(float(v), 2) for v in pos], "t": c.now}
        if ep:
            m[EPISODE] = None
            log(c, "ok", lambda: {"no_air_s": round(c.now - ep["since"], 1), "low_s": ep["low"],
                                  "surfaced": ep.get("surface_z") is not None, "sends": ep.get("sends", 0),
                                  "risen_yd": _risen(pos, ep), "left_s": r["left_s"] if r else None, "at": _p(pos)})
        return None
    left, st = r["left_s"], stage_of(r["left_s"])
    if not ep:
        ep = m[EPISODE] = {"since": c.now, "stage": 0, "low": left, "warn_t": None, "up": None, "surface_z": None,
                           "sends": 0}
    ep["low"] = min(ep["low"], left)
    if st != ep["stage"]:
        was = ep["stage"]
        log(c, LEVEL[st][0], lambda: {"level": LEVEL[st][1], "stage": st, **({"from": was} if was else {}),
                                      **_facts(c, r, ep)})
        ep["stage"] = st
        if st == 3:
            ep["warn_t"] = c.now
    elif st == 3 and c.now - ep["warn_t"] >= WARN_EVERY_S - TICK_SLACK_S:
        log(c, "warning", lambda: {"level": LEVEL[3][1], "stage": 3, "again": True,
                                   "how": (ep.get("up") or {}).get("how"), "sends": ep["sends"],
                                   "risen_yd": _risen(pos, ep), **_facts(c, r, ep)})
        ep["warn_t"] = c.now
    if st < 3:
        ep["up"] = None   # not about to drown (any more): the tree decides
        return None
    return surface(c, ep, pos, r)


def surface(c, ep, pos, r):
    """Stage 3: the move up (or to the last air point), sent again every RESEND_S; HOLD in between. Progress is
    judged over a window: from up["since"] (where it was then: up["from"]) to now, once a status read at least
    RESEND_S after the window began says the bar still drains."""
    if _z(pos) is None:
        return None   # where it is is not known (the gate stops such a round before the tree: decide/gate.py)
    up = ep.get("up")
    if up is None:
        return _send(c, ep, pos, r, "up", "first")
    last = c.last or {}
    a, res = last.get("action") or {}, last.get("result") or {}
    if (a.get("do") == "move" and a.get("pos") == up["to"] and (last.get("t") or 0.0) >= up["t"]
            and res.get("ok") is False and not up.get("refused")):
        up["refused"] = True
        err = str(res.get("error") or "")[:160]
        return _send(c, ep, pos, r, _other(c, up["how"], pos), "refused", error=err)
    if c.now - up["t"] < RESEND_S - TICK_SLACK_S:
        return HOLD
    if r["read_t"] < up["since"] + RESEND_S - TICK_SLACK_S:
        return _send(c, ep, pos, r, up["how"], None, keep=True)   # the status predates the swim: no verdict yet
    if up["how"] == "up":
        progress = _z(pos) - up["from"][2]
    else:
        progress = dist(up["from"], up["to"]) - dist(pos, up["to"])
    if progress < RISE_MIN_YD:
        return _send(c, ep, pos, r, _other(c, up["how"], pos), "no_progress", progress_yd=round(progress, 1))
    return _send(c, ep, pos, r, up["how"], None)


def _other(c, how, pos):
    """The other way up: the last air point after "up" (when there is one, not where it is now), else "up"."""
    air = (c.memory.get(AIR) or {}).get("pos")
    if how == "up" and air and dist(pos, air) > ARRIVE_YD:
        return "air"
    return "up"


def _send(c, ep, pos, r, how, why, keep=False, **kw):
    """The move of this way (an "air" way without a usable air point becomes "up"); a new progress window unless
    keep (the same way sent again before a verdict)."""
    air = c.memory.get(AIR) or {}
    if how == "air" and air.get("pos") and dist(pos, air["pos"]) > ARRIVE_YD:
        to = list(air["pos"])
    else:
        how, to = "up", [round(float(pos[0]), 2), round(float(pos[1]), 2), round(_z(pos) + UP_YD, 2)]
    old = ep.get("up")
    if why is not None or old is None or old["how"] != how:
        log(c, "surface", lambda: {"how": how, "why": why, "from": _p(pos), "to": _p(to), "left_s": r["left_s"], **kw,
                                   **({"air_age_s": round(c.now - air["t"], 1)} if how == "air" else {})})
    here = [float(pos[0]), float(pos[1]), _z(pos)]
    same = keep and old is not None and old["how"] == how
    ep["up"] = {"how": how, "to": to, "t": c.now, "since": old["since"] if same else c.now,
                "from": old["from"] if same else here}
    ep["sends"] = ep.get("sends", 0) + 1
    if ep.get("surface_z") is None:
        ep["surface_z"] = _z(pos)
    return {"do": "move", "pos": to, "why": f"breath {r['left_s']:.0f} s left: surface ({how})"}


RULE = Rule("A_breath", lambda c: True, rule)   # first node of every tree (the paladin: after its self_save)
