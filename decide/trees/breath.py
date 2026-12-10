"""Under water: watch the breath bar and surface before drowning, in all five guards (user 2026-12-05: "guard中，增加
是否在水下的监控，如果是，并且快要溺水死亡，主动浮出水面，否则，不做操作，无法呼吸时，从正常提示，到重要提示，到警告，三阶段
输出日志"; ontology rule surface-before-drowning:v1). Since 2026-12-09 also the drowning fixes W1-W3 (Supervisor
msg_9405d7109706, after the incident of 2026-12-09 12:09-12:11 UTC in Hillsbrad: Owenheal and Owenfrost stood under
water at (-777.6, -280.8, 12.6) for 75 s while their guards sent the server follow again every 3 s ("Owentank 8 yd, not
moving 3 s", 15 times, OK); at 20 s of breath ten moves straight up answered "OK queued" and rose 0.0 yd, the last
point with air was within 2 yd, and both drowned at 12:11:04 / 12:11:06).

Data: the collector reads the status fields swimming and breath (every status_s): the member's collected `swimming`
(in water) and `breath` ({remaining_sec, max_sec, state "draining" / "recovering"}; None while the bar is not shown,
i.e. it breathes). While the bar drains, the seconds left are counted down by the age of that status (status_age_s
plus the time since its collector round): a status read 2 s ago with 25 s left counts 23 s. A status older than
STALE_S (or never read) is not used at all: no stage change, no surfacing, no "ok"; the episode is kept.

The group A_breath is the first node of every tree (the paladin's self_save goes before it, never with 10 s of breath
or less: Supervisor 2026-12-08). Its prepare keeps the bookkeeping every pass (the stages and their log lines, where
it last breathed, its positions, its dry points); its rows (TABLE) decide only while surfacing is due (due()):
  stage 1  notice     提示  the bar drains: under water, no air, more than IMPORTANT_S left   -> nothing
  stage 2  important  重要  IMPORTANT_S (30 s) or less left                                    -> nothing, unless stuck
  stage 3  warning    警告  WARN_S (20 s) or less left: about to drown                         -> surface
Stages 1 and 2 change nothing (user "否则，不做操作"): the tree decides as usual. Except:

Stuck under water (W3): in water, the bar draining, and it moved less than STUCK_YD over the last STUCK_S (stuck():
memory["breath_track"], its positions of the last STUCK_S, one a round) -> shared.b_follow sends no follow any more
(the follow is A_breath's business now), in a fight too: b_follow also runs in module 2's travel hold (T_travel's
follow_main), where flags["fight"] is on (review-breath-w1-w5-followup-20261209 low 2: 7e163c6 judged stuck out of a
fight only, and a healer stuck under water while the party ran on was sent the follow every 3 s until 20 s). Unless it
stands in a fight (standing_fight(): the tree's flags["fight"], not a travel hold) also one "stuck" line, and from
stage 2 on it surfaces at once ("卡住提前"), not at WARN_S. In a fight standing still is no sign of being stuck: the
tank holding a mob in place, the healer reading a cast bar surface at WARN_S as before W3 (the fix round of
review-breath-w1-w5-20261209, item 6, Supervisor: "卡住提前" only out of a fight); in a travel hold nobody fights (no
attack, no cast bar, the healer and mage follow the main), so a stand there is stuck as out of a fight, as 1412b7a
did. Once surfacing began it goes on until it breathes again, also when it moves again, a fight starts or a longer
bar (a potion) takes it from stage 3 back to stage 2; only a bar longer than IMPORTANT_S (stage 1) ends it.

The main above (W6a item 4, review-breath-w6a-20261209, Supervisor msg_73b10123f57e decision 4), behind the switch
breath_main_above (decide/config.json, per character, DEFAULT false: missing or anything but true = off; Supervisor
msg_92a96be42322; main_above_on): stuck the same way (not in a standing fight) while the main breathes in the water
above it (main_above(): its own fresh status says swimming, its bar not draining, alive, this map, within SHORE_MAX_YD,
RISE_MIN_YD or more higher) surfaces from stage 1 on ("main_up", logged early with main_up): longmove's W5 wait halts
the main on the water's surface and waits for all to breathe, and the healer / mage within FOLLOW_MAX_YD of it get no
follow, so they stood until stage 2 (30 s). Begun so, it goes on until it breathes (a stage-1 bar does not end it)
while the switch stays on. Off: as W3 before it (2d0ffcb), the stage-1 stuck waits for stage 2. Switched off during a
main_up surfacing: at stage 1 the next pass ends it, as a stage-1 bar ends any surfacing (the tree decides again); at
stage 2 or 3 it goes on until it breathes, as W3's surfacings do.

Surfacing (the rows, in order; the guard logs <Member>/A_breath/<case>):
  - first stop_follow (W1), whether or not this guard knows of a follow: the server follow held them under water, and
    a follow may also come from longmove (Owenlight, Owenblade) or another hand; the move comes the next round (a
    stop_follow and a move in one round are two movement orders, decide/pairing.py). No follow after it until it
    breathes: the rows hold every round between the moves, and b_follow holds while it is stuck;
  - then the ways in WAYS order, each until it makes no progress (rose / came closer less than RISE_MIN_YD in RESEND_S)
    or the server refuses it, then the next way that has a point now (a skipped way is named in the line):
      "up"     move_to its own x, y with z + UP_YD. The game server's tool documentation gives this as the way up for
               air ("move_to your own x, y with a z well above the surface (z + 30 is fine)"). It is the one computed
               walk point of the guards (realspots.py: walk only to real points): straight up from where it is.
      "air"    the last point where it could breathe (memory["breath_air"]: where it really was while the bar did not
               drain), when it is more than ARRIVE_YD away (a ceiling, a cave).
      "shore_main"  (W2) out of the water: where the main stands, when the main is alive, on this map, not in water
               (its own status, not older than STALE_S, says swimming false) and more than ARRIVE_YD, at most
               SHORE_MAX_YD away (a real point: the main stands there).
      "shore_own"   (W2) the nearest point where its own fresh status said it was not swimming (memory["breath_dry"],
               kept by prepare; on this map, none recorded while the map was not known) in that range. Not the trail
               of data/guards/<member>.json: module 2's trail points do not say whether a point was in water.
    up -> air -> shore_main -> shore_own -> up ... (W2 had one "shore" way that always took the main when it qualified:
    on 12-09 the main stood 7.8 yd away, 2.5 yd across and 7.4 yd above, nearly the "up" direction, and the way it
    had walked in was never tried: review-breath-w1-w5-20261209 item 1.) Progress is judged only on a status read RESEND_S
    after the way began (an older one may still say "draining" although it is up already); before that the same way is
    sent again.
  - the move is sent again every RESEND_S (the shore_main one to where the main stands now); the rounds between HOLD:
    nothing else is sent (a cast bar stops the swim, a follow or an attack would pull it back down).
  Once the bar no longer drains (it surfaced: "recovering", or the bar is gone) the tree decides as usual again.

After surfacing (review-breath-w1-w5-20261209 item 2): when A_breath took over in the episode (its stop_follow went
out) and it is not yet out of the water with the bar gone or full, memory["breath_after"] holds until its own fresh
status says swimming false and the bar is gone or full (surfaced_lately()): shared.b_follow sends no server follow
meanwhile (on 12-09 the follow is what held the two under water at the main's feet; a follow at once would lead them
back) and walks to where the main stands instead (a real point, as after a refused follow), not while the main's own
status says its bar drains. longmove does the same for Owenlight / Owenblade (engine.py _follow).

Log, logs/decide_<member>.jsonl, {"breath": event, ...} (decide/runner.py writes ctx.flags["breath_log"] after the
pass; console key kind 「水下呼吸」):
  notice / important / warning  the stage is reached (a skipped stage is not logged; a stage going down, a potion or
            buff lengthening the bar, is logged too, with "from"); the warning again every WARN_EVERY_S while the bar
            still drains, with how far it rose. Each: seconds left, the bar's length, the status age, how long since
            this guard saw the bar start draining, where it is.
  stuck     stuck under water (W3; not while it stands in a fight, standing_fight), once an episode: how long it
            stood, how far it moved, seconds left, stage.
  unfollow  the stop_follow before surfacing (W1): early (true: stuck, surfacing at stage 2), following (this guard
            knew of a follow), seconds left.
  surface   the way chosen or changed (first try, refused, no progress): how (up / air / shore_main / shore_own; older
            lines: shore), why (first / refused / no_progress), from, to; early on the first one of a stuck episode;
            to_ref for the shore ways (the main or its own dry point, how far); skipped (a way with no point now and
            why: none / here).
  ok        it breathes again: how long it had no air, the lowest seconds left, whether it surfaced, the last way,
            how far it rose, whether it surfaced early, follow_wait (the follow waits until it is out of the water).
  dry       the follow wait is over (out of the water, the bar gone or full): how long it lasted, how many walks to
            the main b_follow sent meanwhile.
  aboard    (written by the no-action gate's transport check, decide/gate.py, not by this tree; small-3 item 3) its
            bar drains while it is aboard a ship / zeppelin / tram / elevator, where the guard never moves: one line
            an episode (the bar draining again later, or the next ride, is a new one), no action: seconds left, the
            bar's length, the status age, swimming, where it is, gate "transport".
  log_error a log line failed; never changes the decision."""
from decide.tree import HOLD, Group, Rule
from .shared import ARRIVE_YD, TICK_SLACK_S, dist, same_map, travel_hold

IMPORTANT_S = 30.0
WARN_S = 20.0
WARN_EVERY_S = 5.0
UP_YD = 30.0
RESEND_S = 3.0
RISE_MIN_YD = 1.0
STALE_S = 10.0
# W3 (Supervisor msg_9405d7109706): moved less than STUCK_YD over STUCK_S while the bar drains = stuck. 10 s: ten
# rounds, more than three follow re-sends and three surfacing windows; the 12-09 pair stood 46 s still before the
# warning. 1 yd: the same yard as RISE_MIN_YD and shared.FOLLOW_STILL_YD (a character the server moves at all moves
# more).
STUCK_S, STUCK_YD = 10.0, 1.0
# W2: the shore at most this far. Swimming (4.7 yd/s in classic) 40 yd takes ~8.5 s: from stage 3 (20 s) after a failed
# "up" window and a failed "air" window (3 s each) 14 s are left, so it fits with ~5 s to spare; farther points are
# unlikely to be reached in time (2026-12-05 Loch Modan: the air point 50 yd away). 40 yd is also the guards' spell
# range, so a main within it is one the healer still reaches. The incident's main stood 7.8 yd away, 7.4 yd above
# (review-breath-w1-w5-20261209 item 1).
SHORE_MAX_YD = 40.0
# its own dry points (W2): a status this fresh saying "not swimming" marks where it stands now (a run of 1.5 s is ~10
# yd: a point taken right as it walked into the water can lie that far in; the progress check then moves on); one point
# every DRY_SPACING_YD, the newest DRY_KEEP, none older than DRY_FORGET_S; none while its map is not known
DRY_FRESH_S, DRY_SPACING_YD, DRY_KEEP, DRY_FORGET_S = 1.5, 5.0, 20, 600.0
# the ways in turn (W2; since review-breath-w1-w5-20261209 item 1 the main's place and its own dry points are two ways:
# a main right above it is nearly the "up" direction, its own way in is another)
WAYS = ("up", "air", "shore_main", "shore_own")
LEVEL = {1: ("notice", "提示"), 2: ("important", "重要"), 3: ("warning", "警告")}
EARLY = ("stuck", "main_up")   # due()'s early surfacings (W3; W6a item 4): logged early
MAIN_ABOVE_SWITCH = "breath_main_above"   # decide/config.json: main_up on for this character (default off)
EPISODE, AIR, TRACK, DRY = "breath", "breath_air", "breath_track", "breath_dry"     # memory keys
AFTER = "breath_after"   # memory key: the follow wait after a surfacing (review-breath-w1-w5-20261209 item 2)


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


def status_age(c, name=None):
    """How old a member's last status is now (its status_age_s plus the time since its collector round), or None when
    it was never read."""
    col = c.me if name is None else (c.collected.get(name) or {})
    age = col.get("status_age_s")
    if not _num(age):
        return None
    src = (c.info.get("source") or {}).get("ts")
    return float(age) + (max(0.0, c.now - float(src)) if _num(src) else 0.0)


def reading(c):
    """The breath bar now: {"left_s", "raw_s", "max_s", "draining", "swimming", "age_s", "read_t"} (read_t: about when
    the status was read); None when the bar is not shown (it breathes); {"stale": True, "age_s"} when the status is
    older than STALE_S or was never read."""
    return bar(c.me, c.info, c.now)


def bar(me, info, now):
    """reading() for a member as collected (me) in this round's guard file (info) at now: also for the no-action gate,
    before any Context (decide/gate.py transport, small-3 item 3)."""
    age = me.get("status_age_s")
    if not _num(age):
        return {"stale": True, "age_s": None}
    src = (info.get("source") or {}).get("ts")
    age_s = float(age) + (max(0.0, now - float(src)) if _num(src) else 0.0)
    if age_s > STALE_S:
        return {"stale": True, "age_s": round(age_s, 1)}
    b = me.get("breath")
    if not isinstance(b, dict) or not _num(b.get("remaining_sec")):
        return None
    raw = float(b["remaining_sec"])
    draining = b.get("state") == "draining"
    return {"left_s": round(max(0.0, raw - age_s) if draining else raw, 1), "raw_s": raw,
            "max_s": b.get("max_sec"), "draining": draining, "swimming": me.get("swimming"),
            "age_s": round(age_s, 1), "read_t": now - age_s}


def fighting(c):
    """The tree's fight (flags["fight"], shared.fight_clock in every tree's prepare); before that ran: this character
    in combat or attacked."""
    f = c.flags.get("fight")
    return bool(f) if f is not None else bool(c.my.get("combat") or c.my.get("attacked"))


def standing_fight(c):
    """In a fight (fighting()) where standing still is no sign of being stuck: the tank holding a mob in place, the
    healer reading a cast bar (Supervisor's decision in the fix round of review-breath-w1-w5-20261209 item 6:
    "卡住提前" only out of a fight). Not in module 2's travel hold: nobody fights back then, the healer and mage follow
    the main (T_travel), and one standing under water while the party runs on is stuck
    (review-breath-w1-w5-followup-20261209 low 2)."""
    return fighting(c) and not travel_hold(c)


def stuck(c, r=None):
    """W3: in water with the bar draining (a fresh status) and it moved less than STUCK_YD over the last STUCK_S: its
    positions in memory["breath_track"] (kept by prepare, one a round) and where it is now, so the paladin's self_save
    (before A_breath) and b_follow (after it) judge the same. -> {"still_s", "moved_yd"} or None. In a fight too:
    b_follow holds on it also in a travel hold, where flags["fight"] is on (review-breath-w1-w5-followup-20261209 low
    2); the early surfacing and the stuck line skip a standing fight themselves (due(), prepare: standing_fight)."""
    r = reading(c) if r is None else r
    pos = c.my.get("pos")
    if not r or r.get("stale") or not r["draining"] or r.get("swimming") is False or not pos:
        return None
    pts = [x for x in c.memory.get(TRACK) or [] if 0.0 <= c.now - x[0] <= STUCK_S + TICK_SLACK_S]
    if not pts or c.now - pts[0][0] < STUCK_S - TICK_SLACK_S:
        return None
    moved = max(dist(p, pos) for _t, p in pts)
    return None if moved >= STUCK_YD else {"still_s": round(c.now - pts[0][0], 1), "moved_yd": round(moved, 2)}


def due(c, r=None):
    """Whether A_breath surfaces this round: "warning" (stage 3), "stuck" (stage 2 and stuck: W3, not while it stands
    in a fight: standing_fight, review-breath-w1-w5-followup-20261209 low 2), "main_up" (stage 1, stuck the same way and
    the main breathes in the water above it: main_above, review-breath-w6a-20261209 item 4; only with the switch
    breath_main_above on, main_above_on), "on" (surfacing began earlier this episode: stage 2, or stage 1 begun as
    main_up while the switch is on); None: the tree decides as usual (a stale status, the bar not draining, stage 1
    otherwise, no position)."""
    r = reading(c) if r is None else r
    if not r or r.get("stale") or not r["draining"] or _z(c.my.get("pos")) is None:
        return None
    st = stage_of(r["left_s"])
    if st == 3:
        return "warning"
    began = (c.memory.get(EPISODE) or {}).get("surfacing")
    if began and (st == 2 or (began == "main_up" and main_above_on(c))):
        return "on"
    if stuck(c, r) and not standing_fight(c):
        if st == 2:
            return "stuck"
        if main_above_on(c) and main_above(c):
            return "main_up"
    return None


def main_above_on(c):
    """This character's switch breath_main_above is on (decide/config.json; Supervisor msg_92a96be42322: main_up waits
    behind a switch, default off; missing or anything but true = off). Off: due() as W3 before W6a (2d0ffcb)."""
    return c.setting(MAIN_ABOVE_SWITCH, False) is True


def main_above(c):
    """W6a item 4 (review-breath-w6a-20261209, Supervisor msg_73b10123f57e decision 4): the main (another member) breathes
    in the water above this one: alive, on this map, its own status at most STALE_S old says swimming and its bar does
    not drain, at most SHORE_MAX_YD away and RISE_MIN_YD or more higher. longmove's W5 wait halts the main on the
    water's surface (its W6a floor) and waits for everyone to breathe; the healer and the mage within FOLLOW_MAX_YD of
    it get no follow from their guards, so a stuck one waited for stage 2 (30 s). -> the main's name or None."""
    name = (c.main or {}).get("name")
    if not name or name == c.name:
        return None
    i = c.members.get(name) or {}
    col = c.collected.get(name) or {}
    age = status_age(c, name)
    mine, its = _z(c.my.get("pos")), _z(i.get("pos") if isinstance(i, dict) else None)
    if (isinstance(i, dict) and i.get("state") == "alive" and same_map(i.get("map"), c.my.get("map"))
            and col.get("swimming") is True and age is not None and age <= STALE_S
            and (col.get("breath") or {}).get("state") != "draining"
            and mine is not None and its is not None and its - mine >= RISE_MIN_YD
            and dist(c.my.get("pos"), i["pos"]) <= SHORE_MAX_YD):
        return name
    return None


def drains(c, name):
    """Another member's own status, at most STALE_S old, says its breath bar drains (under water, no air)."""
    col = c.collected.get(name) or {}
    age, b = status_age(c, name), col.get("breath")
    return age is not None and age <= STALE_S and isinstance(b, dict) and b.get("state") == "draining"


def surfaced_lately(c):
    """After a surfacing (A_breath took over this episode) until its own fresh status says it is out of the water with
    the bar gone or full (memory["breath_after"], kept by prepare): shared.b_follow sends no server follow (review-
    breath-w1-w5-20261209 item 2: the follow that held it under water would lead it back there) and walks to where the
    main stands instead. -> that memory or None."""
    return c.memory.get(AFTER) or None


def _dry_again(c, r):
    """Its own fresh status says not swimming and the bar is gone (r None) or full."""
    return c.me.get("swimming") is False and (r is None or (not r["draining"] and _num(r.get("max_s"))
                                                             and r["raw_s"] >= float(r["max_s"])))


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


# ---------- bookkeeping (the group's prepare, every pass) ----------
def _track(c, pos):
    """Its positions of the last STUCK_S (+ slack), one a round (the second pass has the same time: none added)."""
    tr = c.memory.setdefault(TRACK, [])
    if pos and not (tr and tr[-1][0] >= c.now):
        tr.append([c.now, [float(v) for v in pos[:3]]])
    tr[:] = [x for x in tr if c.now - x[0] <= STUCK_S + TICK_SLACK_S]


def _keep_dry(c, pos):
    """W2: where its own status, at most DRY_FRESH_S old, says it is not in water: memory["breath_dry"] [{"pos", "map",
    "t"}], newest last, one every DRY_SPACING_YD (still near the newest: only its time is renewed), at most DRY_KEEP,
    none older than DRY_FORGET_S. None while its map is not known (review-breath-w1-w5-20261209 item 8: such a point
    would count on any map)."""
    age = status_age(c)
    mp = c.my.get("map")
    if not pos or c.me.get("swimming") is not False or age is None or age > DRY_FRESH_S or mp is None:
        return
    pts = [p for p in c.memory.get(DRY) or [] if c.now - p["t"] <= DRY_FORGET_S]
    if pts and pts[-1].get("map") == mp and dist(pts[-1]["pos"], pos) < DRY_SPACING_YD:
        pts[-1]["t"] = c.now
    else:
        pts.append({"pos": [round(float(v), 2) for v in pos[:3]], "map": mp, "t": c.now})
    c.memory[DRY] = pts[-DRY_KEEP:]


def prepare(c):
    """The bookkeeping of every pass that reaches A_breath (never decides): positions (stuck), dry points, the last
    point with air, the episode with its stage lines, the "stuck" and "ok" lines; flags["breath"] = {"r": the reading,
    "due": due()} for the rows."""
    m = c.memory
    pos = c.my.get("pos")
    _track(c, pos)
    r = reading(c)
    c.flags["breath"] = {"r": r, "due": None}
    if r is not None and r.get("stale"):
        return   # nothing known about its air now; the episode is kept
    _keep_dry(c, pos)
    ep = m.get(EPISODE)
    aft = m.get(AFTER)
    if aft and _dry_again(c, r):
        m[AFTER] = None
        log(c, "dry", lambda: {"after_s": round(c.now - aft["t"], 1), "walks": aft.get("walks", 0), "at": _p(pos)})
    if r is None or not r["draining"]:
        if pos:
            m[AIR] = {"pos": [round(float(v), 2) for v in pos], "t": c.now}
        if ep:
            m[EPISODE] = None
            # A_breath took over (stop_follow, surfacing): no server follow until it is out of the water with the bar
            # gone or full (surfaced_lately, review-breath-w1-w5-20261209 item 2)
            wait = bool(ep.get("unfollowed")) and not _dry_again(c, r)
            if wait:
                m[AFTER] = {"t": c.now, "walks": 0}
            log(c, "ok", lambda: {"no_air_s": round(c.now - ep["since"], 1), "low_s": ep["low"],
                                  "surfaced": ep.get("surface_z") is not None, "sends": ep.get("sends", 0),
                                  "how": (ep.get("up") or {}).get("how"), "early": ep.get("surfacing") in EARLY,
                                  **({"main_up": True} if ep.get("surfacing") == "main_up" else {}),
                                  "risen_yd": _risen(pos, ep), "left_s": r["left_s"] if r else None, "at": _p(pos),
                                  "follow_wait": wait})
        return
    left, st = r["left_s"], stage_of(r["left_s"])
    if not ep:
        ep = m[EPISODE] = {"since": c.now, "stage": 0, "low": left, "warn_t": None, "up": None, "surface_z": None,
                           "sends": 0, "unfollowed": None, "surfacing": None, "stuck_t": None}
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
    if st == 1 and not (ep.get("surfacing") == "main_up" and main_above_on(c)):
        # more than IMPORTANT_S left (a potion of Underwater Breathing): not about to drown, the tree decides; a later
        # drop to stage 3 starts over with its stop_follow. Not a surfacing begun at stage 1 because the main breathes
        # above it (main_up, W6a item 4) while the switch breath_main_above is on: that goes on until it breathes
        ep["up"] = ep["unfollowed"] = ep["surfacing"] = None
    s = stuck(c, r) if not standing_fight(c) else None   # no stuck line while it stands in a fight (low 2)
    if s and ep.get("stuck_t") is None:
        ep["stuck_t"] = c.now
        log(c, "stuck", lambda: {"still_s": s["still_s"], "moved_yd": s["moved_yd"], "left_s": left, "stage": st,
                                 "at": _p(pos)})
    c.flags["breath"]["due"] = due(c, r)


# ---------- the ways up ----------
def shore_main(c, pos=None):
    """W2 "shore_main": where the main stands -> (point, {"to_ref": ...}) or (None, "none"), when it is another member,
    alive, on this map, not in water by its own status (swimming false, at most STALE_S old), more than ARRIVE_YD and
    at most SHORE_MAX_YD away (a real point: the main stands there). Not a main aboard a transport, docked or sailing
    (its transport flag, the indicators' or its status's: review-small3-followup3-20261210 item 4, Supervisor
    msg_314d55adc34e: a ship's deck is no dry land; Context counts such a main away, this says it here too)."""
    pos = pos or c.my.get("pos")
    name = (c.main or {}).get("name")
    if name and name != c.name:
        i = c.members.get(name) or {}
        col = c.collected.get(name) or {}
        age = status_age(c, name)
        if (isinstance(i, dict) and i.get("state") == "alive" and i.get("pos")
                and same_map(i.get("map"), c.my.get("map"))
                and not i.get("transport") and not col.get("transport")
                and (c.collected.get(name) or {}).get("swimming") is False and age is not None and age <= STALE_S):
            d = dist(pos, i["pos"])
            if ARRIVE_YD < d <= SHORE_MAX_YD:
                return ([round(float(v), 2) for v in i["pos"][:3]],
                        {"to_ref": {"source": "main", "member": name, "yd": round(d, 1)}})
    return None, "none"


def shore_own(c, pos=None):
    """W2 "shore_own": the nearest of its own dry points (memory["breath_dry"]) on this map (a known one: item 8),
    not older than DRY_FORGET_S, more than ARRIVE_YD and at most SHORE_MAX_YD away -> (point, {"to_ref": ...}) or
    (None, "none")."""
    pos = pos or c.my.get("pos")
    mymap = c.my.get("map")
    best = None
    for p in c.memory.get(DRY) or []:
        if p.get("map") != mymap or c.now - p["t"] > DRY_FORGET_S:   # never None (_keep_dry): its map not known, none
            continue
        d = dist(pos, p["pos"])
        if ARRIVE_YD < d <= SHORE_MAX_YD and (best is None or d < best[0]):
            best = (d, p)
    if best:
        d, p = best
        return list(p["pos"]), {"to_ref": {"source": "own_dry", "yd": round(d, 1), "age_s": round(c.now - p["t"], 1)}}
    return None, "none"


def _target(c, how, pos):
    """-> (point, extra log fields) for a way that has a point now, else (None, why not: "none" / "here")."""
    if how == "up":
        return [round(float(pos[0]), 2), round(float(pos[1]), 2), round(_z(pos) + UP_YD, 2)], {}
    if how == "air":
        air = c.memory.get(AIR) or {}
        if not air.get("pos"):
            return None, "none"
        if dist(pos, air["pos"]) <= ARRIVE_YD:
            return None, "here"
        return list(air["pos"]), {"air_age_s": round(c.now - air["t"], 1)}
    if how == "shore_main":
        return shore_main(c, pos)
    return shore_own(c, pos)


def _next_way(c, how, pos):
    """The way after `how` in WAYS (up -> air -> shore_main -> shore_own -> up ...) that has a point now -> (way,
    {skipped way: why})."""
    i = WAYS.index(how) if how in WAYS else -1
    skipped = {}
    for k in range(1, len(WAYS) + 1):
        way = WAYS[(i + k) % len(WAYS)]
        to, why = _target(c, way, pos)
        if to is not None:
            return way, skipped
        skipped[way] = why
    return "up", skipped


def _send(c, how, why, keep=False, **kw):
    """The move of this way (one without a point now becomes "up"); a "surface" line when the way is chosen or changes
    (why not None, or another way); a new progress window unless keep (the same way sent again before a verdict)."""
    ep, r, pos = _ep(c), _r(c), c.my["pos"]
    to, extra = _target(c, how, pos)
    if to is None:
        how, (to, extra) = "up", _target(c, "up", pos)
    old = ep.get("up")
    if why is not None or old is None or old["how"] != how:
        log(c, "surface", lambda: {"how": how, "why": why, "from": _p(pos), "to": _p(to), "left_s": r["left_s"], **kw,
                                   **extra})
    here = [float(pos[0]), float(pos[1]), _z(pos)]
    same = keep and old is not None and old["how"] == how
    ep["up"] = {"how": how, "to": to, "t": c.now, "since": old["since"] if same else c.now,
                "from": old["from"] if same else here}
    ep["sends"] = ep.get("sends", 0) + 1
    if ep.get("surface_z") is None:
        ep["surface_z"] = _z(pos)
    return {"do": "move", "pos": to, "why": f"breath {r['left_s']:.0f} s left: surface ({how})"}


# ---------- the rows' conditions and thens ----------
def _ep(c):
    return c.memory.get(EPISODE) or {}


def _r(c):
    return (c.flags.get("breath") or {}).get("r") or {}


def _due(c):
    """prepare's verdict for this pass (due()); None when prepare did not run or failed."""
    return (c.flags.get("breath") or {}).get("due")


def progress(c):
    """Yards of progress in the current window: risen (up), or come closer to the point (air, shore)."""
    up, pos = _ep(c)["up"], c.my["pos"]
    if up["how"] == "up":
        return _z(pos) - up["from"][2]
    return dist(up["from"], up["to"]) - dist(pos, up["to"])


def w_unfollow(c):
    """Surfacing is due and this episode's stop_follow was not sent yet (W1)."""
    return bool(_due(c)) and not _ep(c).get("unfollowed")


def w_first(c):
    """Surfacing is due and no way was tried yet (the round after the stop_follow)."""
    return bool(_due(c)) and _ep(c).get("up") is None


def w_refused(c):
    """The server refused the last surfacing move (this way's, sent at or after its window began)."""
    if not _due(c):
        return False
    up, last = _ep(c)["up"], c.last or {}
    a, res = last.get("action") or {}, last.get("result") or {}
    return (a.get("do") == "move" and a.get("pos") == up["to"] and (last.get("t") or 0.0) >= up["t"]
            and res.get("ok") is False and not up.get("refused"))


def w_wait(c):
    """Less than RESEND_S since the last surfacing move."""
    return bool(_due(c)) and c.now - _ep(c)["up"]["t"] < RESEND_S - TICK_SLACK_S


def w_unjudged(c):
    """The status predates RESEND_S of this way: no verdict on its progress yet."""
    return bool(_due(c)) and _r(c)["read_t"] < _ep(c)["up"]["since"] + RESEND_S - TICK_SLACK_S


def w_stalled(c):
    """This way made less than RISE_MIN_YD of progress in its window."""
    return bool(_due(c)) and progress(c) < RISE_MIN_YD


def t_unfollow(c):
    ep, r, why = _ep(c), _r(c), _due(c)
    ep["unfollowed"], ep["surfacing"] = c.now, why
    early, pos = why in EARLY, c.my.get("pos")
    log(c, "unfollow", lambda: {"early": early, "following": bool(c.memory.get("follow")), "left_s": r["left_s"],
                                "at": _p(pos), **({"main_up": True} if why == "main_up" else {})})
    stuck_note = " (stuck under water)" if early else ""
    return {"do": "stop_follow", "why": f"breath {r['left_s']:.0f} s left{stuck_note}: stop following, then surface"}


def t_first(c):
    began = _ep(c).get("surfacing")
    return _send(c, "up", "first", **({"early": True} if began in EARLY else {}),
                 **({"main_up": True} if began == "main_up" else {}))


def t_refused(c):
    up, res = _ep(c)["up"], (c.last or {}).get("result") or {}
    up["refused"] = True
    way, skipped = _next_way(c, up["how"], c.my["pos"])
    return _send(c, way, "refused", error=str(res.get("error") or "")[:160],
                 **({"skipped": skipped} if skipped else {}))


def t_hold(c):
    return HOLD


def t_resend_keep(c):
    return _send(c, _ep(c)["up"]["how"], None, keep=True)


def t_stalled(c):
    up = _ep(c)["up"]
    way, skipped = _next_way(c, up["how"], c.my["pos"])
    return _send(c, way, "no_progress", progress_yd=round(progress(c), 1), **({"skipped": skipped} if skipped else {}))


def t_resend(c):
    return _send(c, _ep(c)["up"]["how"], None)


# One table (the pattern of tank.py FAR_LOCK, user 2026-12-07 "简单易懂，容易扩展，容易维护"). Read it top to bottom: the
# first case whose condition holds decides; every condition first asks due() (prepare's verdict: stage 3, or stage 2
# stuck / already surfacing), so outside it no row holds and the tree goes on. Tests: decide/tests/test_breath.py Table.
#   then (always HOLD or an action, never None: a None would fall through to the next row)
#         t_unfollow     stop_follow (W1)
#         t_first        the first way: "up"
#         t_refused      the next way at once (the server refused this one)
#         t_hold         nothing this round
#         t_resend_keep  the same way again, the same progress window
#         t_stalled      the next way (no progress)
#         t_resend       the same way again, a new progress window
TABLE = (
    # case               condition    then
    ("unfollow",         w_unfollow,  t_unfollow),     # 上浮第一步先停掉服务器跟随：12-09 两人被跟随按在水下 75 秒；下一轮
                                                       # 再上浮 (Supervisor msg_9405d7109706 W1)
    ("surface_first",    w_first,     t_first),        # 停了跟随的下一轮：先往正上方 z+30，服务器工具说明给的上浮法
                                                       # (用户 2026-12-05 surface-before-drowning)
    ("surface_refused",  w_refused,   t_refused),      # 服务器拒绝了这一步：马上换下一种 (用户 2026-12-05 surface-before-
                                                       # drowning；"主力的位置"、"自己的岸边点"是 Supervisor
                                                       # msg_9405d7109706 W2 加的)
    ("surface_wait",     w_wait,      t_hold),         # 发出不到 3 秒：什么都不发，读条会打断游泳，跟随、攻击会把人拉回
                                                       # 水下 (用户 2026-12-05 surface-before-drowning)
    ("surface_unjudged", w_unjudged,  t_resend_keep),  # status 是这一种开始前读的，还判不了有没有进展：照原样重发
                                                       # (用户 2026-12-05 surface-before-drowning)
    ("surface_stalled",  w_stalled,   t_stalled),      # 3 秒没上升 / 没靠近 1 码：换下一种，正上方 → 最后能呼吸的点 →
                                                       # 主力的位置 → 自己的岸边点，循环 (Supervisor msg_9405d7109706 W2；
                                                       # 主力和自己的点分成两种：review-breath-w1-w5-20261209 第 1 条)
    ("surface_on",       lambda c: bool(_due(c)), t_resend),   # 有进展：照原样每 3 秒重发 (用户 2026-12-05
                                                               # surface-before-drowning)
)

# first node of every tree (the paladin: after its self_save); the group name stays "A_breath" (older log lines)
RULE = Group("A_breath", *(Rule(n, w, t) for n, w, t in TABLE), prepare=prepare)
